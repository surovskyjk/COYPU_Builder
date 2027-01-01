extends Node
## Autoload `Backend`: owns one [IpcProcessSupervisor] and one [IpcWebSocketClient] and is the only
## object in the client that talks to them (ADR 0003).
##
## Lifecycle: [method start] spawns (or attaches, when `--attach` or `--backend-url` was given) -> connects
## -> `session.hello` -> READY. A [Timer] heartbeats `session.ping` every [constant HEARTBEAT_INTERVAL_SEC]
## once READY; three consecutive misses, a socket close or a supervisor crash all mean the connection is
## lost. Reconnection backs off 1s, 2s, 4s, 8s, 10s, then FAILED — except in attach mode, which retries
## forever at the last step, since the developer may be restarting the backend under a debugger.
##
## Token (ADR 0010): a spawned backend creates its own and reports it on stdout; an attached one is looked
## up in its discovery record (see [IpcDiscovery]) on every attempt, so a restarted backend is picked up.
## The token lives in memory only and is never printed, logged or put on a command line.

enum State { DISCONNECTED, SPAWNING, CONNECTING, HANDSHAKING, READY, RECONNECTING, FAILED }

signal state_changed(state: State)
signal event_received(envelope: IpcEnvelope)       # server-push 'evt' envelopes
## A `document.changed` event (T-166 B1): its `result` is the change's revision, the entity ids added, changed and removed, the
## sources whose cached tiles change, and `full` when the change is not itemised. Emitted after [signal event_received].
signal document_changed(change: Dictionary)
## A `job.progress` event (T-163 Part B) of a request this client sent with a `job_id`: `progress` holds `phase`, `done`
## and `total` (null when unknown). At most 10 a second per job; one may be dropped.
signal job_progress(job_id: String, progress: Dictionary)
## The reply to a request of [method request] (T-190): `method` is the request's method and `envelope` its `res` or `err`, emitted as it
## arrives and before the caller resumes. The checks read the live checks of every design command's reply here, whichever panel sent it.
signal reply_received(method: String, envelope: IpcEnvelope)

const HEARTBEAT_INTERVAL_SEC := 2.0                # ADR 0003
const HEARTBEAT_MISS_LIMIT := 3
const REQUEST_TIMEOUT_SEC := 30.0
## The codes a job's request fails with (T-163 Part B). A cancel is recognised by its code, never by its message.
const CANCELLED_CODE := "E_CANCELLED"
const DEADLINE_CODE := "E_DEADLINE"
const JOB_CANCEL_TIMEOUT_SEC := 5.0

const _CONNECT_TIMEOUT_SEC := 10.0
const _RECONNECT_BACKOFF_SEC: Array[float] = [1.0, 2.0, 4.0, 8.0, 10.0]
const _CLIENT_NAME := "coypu-builder-client"
const _CLIENT_VERSION := "0.1.0"


## What [method request] waits on (T-196): a reply wakes its caller as soon as it is read rather than at the next poll step. The wake is
## raised deferred, so the caller resumes after the envelope's handlers have returned, and on this object rather than on the node, so a
## caller may free the node once it has its reply.
class _Waker extends RefCounted:
	signal settled

	func wake() -> void:
		settled.emit.call_deferred()


## While true, every request names the project this client has open, and the backend refuses a change that would land in another one: a
## second connection, such as an assistant, may have opened it while the request was on its way. The tutorial sets it for what it does itself.
var meant_for_open_project := false

var _state: State = State.DISCONNECTED
var _attach_mode := false
var _attach_url := ""
var _token := ""
var _shutting_down := false
var _reconnect_attempt := 0

var _server_version := ""
var _protocol_version := 0

var _client: IpcWebSocketClient
var _supervisor: IpcProcessSupervisor

var _heartbeat_timer: Timer
var _heartbeat_misses := 0
var _heartbeat_in_flight := false
var _connect_timeout_timer: Timer
var _reconnect_timer: Timer

## request_id (String) -> {"resolved": bool, "envelope": IpcEnvelope, "waker": _Waker}. Checked by [method request]'s
## await loop at each wake of its waker and resolved early by [method _fail_all_pending] on disconnect.
var _pending_requests := {}

## The newest preview `seq` sent (T-199 item 6): every preview sender takes its number from [method next_preview_seq].
var _preview_seq := 0

static var _job_serial := 0


func _ready() -> void:
	_client = IpcWebSocketClient.new()
	add_child(_client)
	_client.connected.connect(_on_client_connected)
	_client.disconnected.connect(_on_client_disconnected)
	_client.envelope_received.connect(_on_envelope_received)

	_heartbeat_timer = Timer.new()
	_heartbeat_timer.wait_time = HEARTBEAT_INTERVAL_SEC
	add_child(_heartbeat_timer)
	_heartbeat_timer.timeout.connect(_on_heartbeat_timeout)

	_connect_timeout_timer = Timer.new()
	_connect_timeout_timer.one_shot = true
	_connect_timeout_timer.wait_time = _CONNECT_TIMEOUT_SEC
	add_child(_connect_timeout_timer)
	_connect_timeout_timer.timeout.connect(_on_connect_timeout)

	_reconnect_timer = Timer.new()
	_reconnect_timer.one_shot = true
	add_child(_reconnect_timer)
	_reconnect_timer.timeout.connect(_on_reconnect_timeout)


## The close request is main.gd's alone (T-145 B): it prompts for unsaved changes, and only a confirmed close shuts the
## backend down. This is the safety net for a quit that never went through main.gd.
func _exit_tree() -> void:
	if _state != State.DISCONNECTED:
		shutdown()


func state() -> State:
	return _state


func server_version() -> String:
	return _server_version


func protocol_version() -> int:
	return _protocol_version


## Test-only hook (`test_connection_lifecycle.gd`): the spawned backend process id, or -1 if none is
## running (attach mode, or spawn mode before/after the process is alive).
func debug_backend_pid() -> int:
	return _supervisor.pid() if _supervisor != null else -1


## Test-only hook (`test_connection_lifecycle.gd`): kills the spawned backend process the same way an
## external crash would, exercising the real crash-recovery path. No-op in attach mode.
func debug_kill_backend_process() -> void:
	if _supervisor != null:
		_supervisor.debug_kill()


## Test-only (`test_token_hygiene.gd`), deliberately underscored: the token of the current session, so a test
## can assert it never shows up in the client's output. It is not API; nothing else may call it, and no mod
## surface may expose it.
func _debug_session_token() -> String:
	return _token


## [param overrides] replace command-line arguments of the same name (a test seam: the tests cannot change
## the command line gdUnit4 was started with).
func start(overrides: Dictionary = {}) -> void:
	if _state != State.DISCONNECTED and _state != State.FAILED:
		return
	_shutting_down = false
	_reconnect_attempt = 0
	var args := CliArgs.from_cmdline()
	args.merge(overrides, true)
	_attach_url = args.get("backend_url", "")
	_attach_mode = bool(args.get("attach", false)) or not _attach_url.is_empty()
	_token = ""
	if _attach_mode:
		_attach_and_connect()
	else:
		_spawn_and_connect()


func shutdown() -> void:
	_shutting_down = true
	_heartbeat_timer.stop()
	_connect_timeout_timer.stop()
	_reconnect_timer.stop()
	_fail_all_pending()
	_client.close()
	if _supervisor != null:
		_supervisor.stop()
	_set_state(State.DISCONNECTED)


## Coroutine. Awaits the matching 'res'/'err' envelope. On timeout or a dead connection it returns a
## locally synthesised 'err' envelope with code "E_TIMEOUT" / "E_DISCONNECTED" so that callers have
## exactly one failure shape to handle and never await forever. The envelope's id tells whether the request left the client: an
## "E_DISCONNECTED" with an empty id was never sent (not connected); one lost after it went out carries the request's id (T-156 B2, fix round 2).
## A request is not sent while the connection is known lost (RECONNECTING, FAILED), even if the old socket still reads open, and a send
## the socket refuses or fails is answered at once (F203, T-248): neither waits out `timeout_sec`.
## `timeout_sec` lets a long call (an import) wait longer.
## [param blobs] are sent with the request as `<u1` blobs (T-146, Part B: a capture's parts).
func request(
		method: String, params: Dictionary = {}, timeout_sec: float = REQUEST_TIMEOUT_SEC, blobs: Dictionary = {}
) -> IpcEnvelope:
	if not _client.is_open() or _state == State.RECONNECTING or _state == State.FAILED:
		return _error_envelope("", method, "E_DISCONNECTED", tr("not connected to backend"))

	var request_id := _client.send_request(method, params, blobs, Session.project_id() if meant_for_open_project else "")
	if request_id.is_empty():
		return _error_envelope("", method, "E_DISCONNECTED", tr("the request could not be sent to the backend"))
	var waker := _Waker.new()
	var pending := {"resolved": false, "envelope": null, "method": method, "waker": waker, "timed_out": false}
	_pending_requests[request_id] = pending

	var expire := func() -> void:
		pending["timed_out"] = true
		waker.wake()
	var timer := get_tree().create_timer(timeout_sec)
	timer.timeout.connect(expire)
	while not bool(pending["resolved"]) and not bool(pending["timed_out"]):
		await waker.settled
	if timer.timeout.is_connected(expire):
		timer.timeout.disconnect(expire)
	_pending_requests.erase(request_id)

	if pending["resolved"]:
		return pending["envelope"]
	if params.has("job_id") and _client.is_open():
		# the server would run on for nobody: its job is cancelled, and its reply, if one comes, is dropped
		_client.send_request("job.cancel", {"job_id": params["job_id"]}, {})
	return _error_envelope(
		request_id, method, "E_TIMEOUT", tr("no reply to '%s' within %ss") % [method, Fmt.number(timeout_sec, 1)]
	)


## The `seq` of the next preview sent on this connection (T-199 item 6). The backend coalesces each preview method by the newest `seq`, so
## every preview of every tool takes its number from this one source: strictly increasing, and never below the monotonic clock's
## microseconds, so a number sent later always outranks one sent earlier, whichever tool sent it.
func next_preview_seq() -> int:
	_preview_seq = maxi(_preview_seq + 1, Time.get_ticks_usec())
	return _preview_seq


## A new `job_id` for a long request (T-163 Part B): unique within this client's run, in the server's job-id alphabet.
static func new_job_id() -> String:
	_job_serial += 1
	return "job-%d-%d" % [Time.get_ticks_usec(), _job_serial]


## Coroutine. Sends `job.cancel` for [param job_id]: the request sent under it then fails with [constant CANCELLED_CODE].
## The reply's `result.cancelled` is false when that request has ended already.
func cancel_job(job_id: String) -> IpcEnvelope:
	return await request("job.cancel", {"job_id": job_id}, JOB_CANCEL_TIMEOUT_SEC)


## True when [param envelope] is the failure of a cancelled job: by its code, never its message.
static func is_cancelled(envelope: IpcEnvelope) -> bool:
	return envelope != null and envelope.type == "err" and str(envelope.error.get("code", "")) == CANCELLED_CODE


func _error_envelope(id: String, method: String, code: String, message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.id = id
	envelope.type = "err"
	envelope.method = method
	envelope.error = {"code": code, "message": message}
	envelope.blobs = {}
	return envelope


func _on_envelope_received(envelope: IpcEnvelope) -> void:
	if envelope.type == "evt":
		event_received.emit(envelope)
		if envelope.method == "document.changed":
			document_changed.emit(envelope.result)
		elif envelope.method == "job.progress" and envelope.result is Dictionary:
			job_progress.emit(str(envelope.result.get("job_id", "")), envelope.result)
		return
	if _pending_requests.has(envelope.id):
		var pending: Dictionary = _pending_requests[envelope.id]
		pending["resolved"] = true
		pending["envelope"] = envelope
		reply_received.emit(String(pending.get("method", "")), envelope)
		(pending["waker"] as _Waker).wake()


func _spawn_and_connect() -> void:
	_set_state(State.SPAWNING)
	if _supervisor == null:
		_supervisor = IpcProcessSupervisor.new()
		add_child(_supervisor)
		_supervisor.backend_ready.connect(_on_backend_ready)
		_supervisor.backend_failed.connect(_on_backend_failed)
		_supervisor.backend_crashed.connect(_on_backend_crashed)

	var uv := _locate_uv()
	if uv.is_empty():
		push_error("Backend: could not locate the 'uv' executable")
		_handle_connection_lost()
		return

	var backend_dir := ProjectSettings.globalize_path("res://").path_join("../backend")
	var args := PackedStringArray(["run", "--project", backend_dir, "coypu-builder-backend", "serve"])
	_supervisor.start(uv, args)


## Attach mode: find the backend's discovery record (the one on `--backend-url`'s port, else the newest
## live one), take the token from it and connect. The URL we connect to is never the caller's: the
## argument is validated strictly ([method IpcDiscovery.parse_attach_url]) and the URL is built from the
## matching record's port, so the token can only ever be sent to 127.0.0.1. A missing record is retried like
## any lost connection (at most once a second, one liveness check per attempt).
func _attach_and_connect() -> void:
	var port := -1
	if not _attach_url.is_empty():
		var parsed := IpcDiscovery.parse_attach_url(_attach_url)
		if parsed.is_empty():
			push_error("Backend: refusing to attach: the URL must be ws://127.0.0.1:<port>")
			_set_state(State.FAILED)
			return
		port = int(parsed["port"])
	var record := IpcDiscovery.find(port)
	if record.is_empty():
		push_warning("Backend: no running backend found to attach to (waiting for its discovery record)")
		_handle_connection_lost()
		return
	_token = record["token"]
	_connect_to("ws://127.0.0.1:%d" % int(record["port"]))


func _on_backend_ready(url: String) -> void:
	_token = _supervisor.session_token()
	_connect_to(url)


func _on_backend_failed(reason: String) -> void:
	push_error("Backend: %s" % reason)
	EventBus.backend_error.emit("E_SPAWN_FAILED", reason)
	_handle_connection_lost()


func _on_backend_crashed() -> void:
	if _shutting_down:
		return
	_handle_connection_lost()


func _connect_to(url: String) -> void:
	_set_state(State.CONNECTING)
	var err := _client.connect_to_url(url)
	if err != OK:
		_handle_connection_lost()
		return
	_connect_timeout_timer.start()


func _on_client_connected() -> void:
	_connect_timeout_timer.stop()
	_set_state(State.HANDSHAKING)
	_do_handshake()


func _on_connect_timeout() -> void:
	if _state != State.CONNECTING:
		return
	_client.close()
	_handle_connection_lost()


func _on_client_disconnected(_code: int, _reason: String) -> void:
	if _shutting_down:
		return
	_handle_connection_lost()


## The hello params of this client. `role: "app"` marks the app's own connection, the one whose session other
## connections may join (ADR 0010, decision 3).
static func hello_params(token: String) -> Dictionary:
	return {"client": _CLIENT_NAME, "client_version": _CLIENT_VERSION, "token": token, "role": "app"}


func _do_handshake() -> void:
	var hello := await request("session.hello", hello_params(_token))
	if _shutting_down:
		return
	if hello.type != "res":
		push_error("Backend: session.hello failed: %s" % str(hello.error))
		EventBus.backend_error.emit(hello.error.get("code", "E_INTERNAL"), Messages.of_error(hello.error))
		_client.close()
		_handle_connection_lost()
		return
	_server_version = hello.result.get("server_version", "")
	_protocol_version = int(hello.result.get("protocol_version", 0))
	Fmt.set_utc_offsets(hello.result.get("utc_offsets", []))
	_reconnect_attempt = 0
	_heartbeat_misses = 0
	_set_state(State.READY)
	_heartbeat_timer.start()


func _on_heartbeat_timeout() -> void:
	if _state != State.READY or _heartbeat_in_flight:
		return
	_heartbeat_in_flight = true
	var reply := await request("session.ping", {"client_time_ms": Time.get_ticks_msec()})
	_heartbeat_in_flight = false
	if _state != State.READY:
		return  # connection already handled elsewhere while we were awaiting the reply
	if reply.type == "res":
		_heartbeat_misses = 0
		return
	_heartbeat_misses += 1
	if _heartbeat_misses >= HEARTBEAT_MISS_LIMIT:
		_handle_connection_lost()


func _handle_connection_lost() -> void:
	# A single real failure can be reported twice (the socket closing and the supervisor's crash
	# watchdog both fire for the same dead process); once we're already retrying, a second report of
	# the same event must not double-count against the backoff/failure budget.
	if _shutting_down or _state == State.FAILED or _state == State.RECONNECTING:
		return
	_heartbeat_timer.stop()
	_connect_timeout_timer.stop()
	_fail_all_pending()

	if not _attach_mode and _supervisor != null:
		_supervisor.stop(_supervisor.is_running())

	if not _attach_mode and _reconnect_attempt >= _RECONNECT_BACKOFF_SEC.size():
		_set_state(State.FAILED)
		return

	_set_state(State.RECONNECTING)
	var idx: int = min(_reconnect_attempt, _RECONNECT_BACKOFF_SEC.size() - 1)
	_reconnect_attempt += 1
	_reconnect_timer.wait_time = _RECONNECT_BACKOFF_SEC[idx]
	_reconnect_timer.start()


func _on_reconnect_timeout() -> void:
	if _shutting_down:
		return
	if _attach_mode:
		_attach_and_connect()
	else:
		_spawn_and_connect()


func _fail_all_pending() -> void:
	for id: String in _pending_requests.keys():
		var pending: Dictionary = _pending_requests[id]
		if not pending["resolved"]:
			pending["resolved"] = true
			pending["envelope"] = _error_envelope(id, "", "E_DISCONNECTED", tr("connection lost"))
			(pending["waker"] as _Waker).wake()


func _set_state(new_state: State) -> void:
	if _state == new_state:
		return
	_state = new_state
	state_changed.emit(new_state)
	EventBus.backend_state_changed.emit(new_state)


## Duplicated from `client/tests/helpers/uv_locator.gd` (test-only, must not be depended on by
## production code) rather than shared, since Deliverables does not include promoting it out of tests/.
func _locate_uv() -> String:
	var probe_cmd := "where" if OS.get_name() == "Windows" else "which"
	var output := []
	if OS.execute(probe_cmd, ["uv"], output) == OK:
		for chunk in output:
			for candidate in String(chunk).split("\n"):
				candidate = candidate.strip_edges()
				if candidate != "" and FileAccess.file_exists(candidate):
					return candidate

	var local_app_data := OS.get_environment("LOCALAPPDATA")
	if local_app_data == "":
		return ""

	var links_path := local_app_data.path_join("Microsoft/WinGet/Links/uv.exe")
	if FileAccess.file_exists(links_path):
		return links_path

	var packages_dir := local_app_data.path_join("Microsoft/WinGet/Packages")
	var dir := DirAccess.open(packages_dir)
	if dir == null:
		return ""
	dir.list_dir_begin()
	var entry := dir.get_next()
	while entry != "":
		if dir.current_is_dir() and entry.begins_with("astral-sh.uv_"):
			var candidate := packages_dir.path_join(entry).path_join("uv.exe")
			if FileAccess.file_exists(candidate):
				dir.list_dir_end()
				return candidate
		entry = dir.get_next()
	dir.list_dir_end()
	return ""

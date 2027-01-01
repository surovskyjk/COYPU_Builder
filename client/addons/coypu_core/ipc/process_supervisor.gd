class_name IpcProcessSupervisor
extends Node
## Spawns and supervises the backend subprocess (ADR 0003): launches it via [method
## OS.execute_with_pipe], reads the `{"port": N, "token": "...", "pid": P, "protocol": "..."}` line it
## prints on startup, and reports if the process exits unexpectedly so the caller can decide whether to
## restart it. The backend creates its own session token (ADR 0010); the token never goes on a command
## line, into a log line or to disk here: it is read from that line and kept in memory only, behind
## [method session_token].
##
## Both pipes are non-blocking and drained every frame (T-159): a backend that writes a lot to stderr or to
## stdout cannot block on a full pipe, and a backend that prints nothing cannot freeze the frame loop. The
## last [constant OUTPUT_RING_BYTES] of its output are kept. When it crashes, fails to start or is stopped
## while it is wedged, they go to `backend-<stamp>-<pid>.log` in [member log_dir], with the session token
## replaced by `<token>`.

signal backend_ready(url: String)
signal backend_failed(reason: String)
signal backend_crashed

@export var host: String = "127.0.0.1"
## The port wait of an instance is [constant PORT_WAIT_DEFAULT_SEC], or the value of `COYPU_BUILDER_PORT_WAIT_SEC` when that holds a number
## from 1 to 3600 when the instance is made (T-160). Assigning this property overrides either.
@export var port_wait_timeout_sec: float = PORT_WAIT_DEFAULT_SEC
## The folder failure logs are written to. Empty means [method default_log_dir]; tests point it at `user://`.
## Never the runtime folder, which holds the token records.
var log_dir := ""

const PORT_WAIT_ENV := "COYPU_BUILDER_PORT_WAIT_SEC"
## Long enough for the first start after the computer's own: the backend reads its libraries from a cold disk, past a virus scanner.
## A backend that ends early is noticed at once, so a long wait delays no failure but that of a hung one.
const PORT_WAIT_DEFAULT_SEC := 45.0
## The range a port-wait value must lie in; anything outside it, or not a finite number, is ignored (T-160).
const PORT_WAIT_MIN_SEC := 1.0
const PORT_WAIT_MAX_SEC := 3600.0
const STARTUP_MARGIN_SEC := 5.0
## How long to wait after SIGTERM before escalating to SIGKILL on POSIX (see [method _kill_process_tree]).
const _POSIX_KILL_GRACE_MSEC := 200
## The most bytes one pipe gives up to the drain in one frame.
const DRAIN_BYTES_PER_FRAME := 65536
## The output a failure log and [method last_output] keep: the newest bytes, raw, both pipes interleaved.
const OUTPUT_RING_BYTES := 65536
## The tail of that output a failure reason carries.
const REASON_TAIL_BYTES := 2048
## How far past a cut the ring looks for a line boundary, so that a cut leaves no fragment of a line.
const LINE_CUT_WINDOW_BYTES := 4096
## How many failure logs are kept; the oldest go first.
const KEPT_LOGS := 5
const _LOG_PREFIX := "backend-"
const _LOG_SUFFIX := ".log"

static var _last_log_stamp_ms := 0

var _pid: int = -1
var _stdio: FileAccess
var _stderr: FileAccess
var _waiting_for_port := false
var _wait_deadline_msec: int = 0
var _confirmed_running := false
var _token := ""
var _output_token := ""  # the token the output is scrubbed of; kept after stop() until the next start()
var _backend_pid: int = -1  # the backend interpreter's own pid from its startup line (not uv's)
var _startup_pending := PackedByteArray()  # stdout bytes not yet ending in a newline, before the startup line
var _output := PackedByteArray()  # the ring: the newest OUTPUT_RING_BYTES of what the backend wrote
var _port_wait_sec := PORT_WAIT_DEFAULT_SEC  # the wait the current start uses, named in its timeout message


func _init() -> void:
	port_wait_timeout_sec = port_wait_from_environment(port_wait_timeout_sec)


## [param default_sec] unless `COYPU_BUILDER_PORT_WAIT_SEC` holds a number from 1 to 3600, which is then the wait
## (T-160: the runner gives every run 60 s, so a loaded machine's slow start does not fail it).
static func port_wait_from_environment(default_sec: float) -> float:
	var raw := OS.get_environment(PORT_WAIT_ENV).strip_edges()
	if not raw.is_valid_float():
		return default_sec
	var seconds := raw.to_float()
	if not is_finite(seconds) or seconds < PORT_WAIT_MIN_SEC or seconds > PORT_WAIT_MAX_SEC:
		return default_sec
	return seconds


## How long a test waits for a backend to be ready: the port wait plus [constant STARTUP_MARGIN_SEC], so the
## supervisor's own timeout (which names the wait) fires first when a start is too slow (T-160). Its default is
## 50 s, and 65 s under the runner.
static func startup_timeout_sec() -> float:
	return port_wait_from_environment(PORT_WAIT_DEFAULT_SEC) + STARTUP_MARGIN_SEC


## `executable` + `args` are the process to launch (e.g. `uv`, ["run", "--project", "<backend dir>",
## "coypu-builder-backend", "serve"]); `--port 0` and `--exit-with-parent` are appended automatically.
func start(executable: String, args: PackedStringArray) -> void:
	stop()
	_output = PackedByteArray()
	_output_token = ""
	var spawned := OS.execute_with_pipe(executable, build_args(args), false)
	if spawned.is_empty():
		backend_failed.emit(tr("failed to spawn '%s'") % executable)
		return
	_stdio = spawned["stdio"]
	_stderr = spawned["stderr"]
	_pid = spawned["pid"]
	_waiting_for_port = true
	_confirmed_running = false
	_port_wait_sec = port_wait_timeout_sec
	_wait_deadline_msec = Time.get_ticks_msec() + int(_port_wait_sec * 1000)


## The arguments the backend is spawned with: the caller's, plus `--port 0`, and this process for it to watch, so that it ends when the
## app is gone however the app ended (T-326). Static so a unit test can assert that no token option is ever among them.
static func build_args(args: PackedStringArray) -> PackedStringArray:
	var full_args := args.duplicate()
	full_args.append_array(["--port", "0", "--exit-with-parent", str(OS.get_process_id())])
	return full_args


## Parses the backend's one startup line. Returns `{"port": int, "token": String, "pid": int}`, or an empty
## [Dictionary] when [param line] is not a startup line. The token is empty when the backend omitted it.
static func parse_startup_line(line: String) -> Dictionary:
	var json := JSON.new()
	if json.parse(line) != OK:
		return {}
	var parsed = json.data
	if typeof(parsed) != TYPE_DICTIONARY or not parsed.has("port"):
		return {}
	return {
		"port": int(parsed["port"]),
		"token": String(parsed.get("token", "")),
		"pid": int(parsed.get("pid", -1)),
	}


## The first complete line of [param pending], up to and including its `\n`, and the bytes after it. `found`
## is false while no newline has arrived; the bytes then stay pending.
static func split_first_line(pending: PackedByteArray) -> Dictionary:
	var end := pending.find(10)
	if end == -1:
		return {"found": false, "line": PackedByteArray(), "rest": pending}
	return {"found": true, "line": pending.slice(0, end + 1), "rest": pending.slice(end + 1)}


## [param ring] with [param bytes] appended, keeping only its last [param limit] bytes.
static func bounded_ring(ring: PackedByteArray, bytes: PackedByteArray, limit: int) -> PackedByteArray:
	var joined: PackedByteArray = ring.duplicate()
	joined.append_array(bytes)
	if joined.size() <= limit:
		return joined
	return tail_bytes(joined, limit)


## The last [param count] bytes of [param bytes]. The cut moves past the first line boundary within
## [constant LINE_CUT_WINDOW_BYTES] of it, so a cut leaves no fragment of a line; without one, it moves past any
## UTF-8 continuation bytes, so it never begins inside a character.
static func tail_bytes(bytes: PackedByteArray, count: int) -> PackedByteArray:
	if bytes.size() <= count:
		return bytes
	var first := bytes.size() - count
	var window_end := mini(bytes.size(), first + LINE_CUT_WINDOW_BYTES)
	for index in range(first, window_end):
		if bytes[index] == 10:
			return bytes.slice(index + 1)
	while first < bytes.size() and (bytes[first] & 0xC0) == 0x80:
		first += 1
	return bytes.slice(first)


## [param bytes] with every occurrence of [param token] replaced by `<token>`. An empty token changes nothing.
## Done on bytes, so a log holds exactly what the backend wrote, scrubbed.
static func scrub_bytes(bytes: PackedByteArray, token: String) -> PackedByteArray:
	var needle := token.to_utf8_buffer()
	if needle.is_empty():
		return bytes
	var replacement := "<token>".to_utf8_buffer()
	var scrubbed := PackedByteArray()
	var index := 0
	while index < bytes.size():
		if _matches_at(bytes, index, needle):
			scrubbed.append_array(replacement)
			index += needle.size()
		else:
			scrubbed.append(bytes[index])
			index += 1
	return scrubbed


## The backend's output as text: its last [constant OUTPUT_RING_BYTES], with the session token replaced by
## `<token>`. For tests and diagnostics.
func last_output() -> String:
	return _text_of(scrub_bytes(_output, _output_token))


## Test-only (T-159 `test_supervisor_pipes.gd`): appends [param bytes] to the output as if the backend had
## written them.
func append_output_for_test(bytes: PackedByteArray) -> void:
	_append_output(bytes)


## The pid the backend reported in its startup line (the Python process, not the `uv` wrapper [member _pid]
## holds), or -1. Not a secret.
func backend_pid() -> int:
	return _backend_pid


## A hard kill (`taskkill /F` here, `SIGKILL` there) never lets the backend remove its own discovery record,
## and the record holds the session token, so the client that killed it removes the record afterwards. It
## only ever touches the file named after the pid the backend itself reported.
func _remove_backend_record() -> void:
	if _backend_pid > 0:
		IpcDiscovery.delete_record(IpcDiscovery.runtime_dir(), _backend_pid)


## The session token the running backend reported, or "" if none has started. Memory only.
func session_token() -> String:
	return _token


## Stops the backend, after one more drain of its output. With [param keep_log] the output is first written to
## a log (a backend that stopped answering keeps its log); a plain stop writes none.
func stop(keep_log: bool = false) -> void:
	if _stdio != null:
		_drain_stderr()
		_read_stdout()
	if keep_log:
		write_output_log(_log_pid())
	if is_running():
		_kill_process_tree(_pid)
	_remove_backend_record()
	_token = ""
	_backend_pid = -1
	_pid = -1
	_stdio = null
	_stderr = null
	_startup_pending = PackedByteArray()
	_waiting_for_port = false
	_confirmed_running = false


## `uv run coypu-builder-backend ...` is itself a process tree (uv → the console-script shim → the
## Python interpreter) on Windows, since Windows has no fork/exec image replacement; [method OS.kill]
## only terminates the one PID we were handed, orphaning its children, so ask the OS to kill the tree.
## POSIX has the same problem — `uv run` forks the interpreter as a child of itself rather than exec'ing
## over it — but no `taskkill /T` equivalent, and Godot never places the spawned process in its own
## process group, so `kill -- -<pgid>` would hit this process too. Instead: find uv's direct children
## before signalling anything (once uv exits they are reparented to init and `pgrep -P <uv_pid>` no
## longer finds them), TERM the whole set, give it a grace period, then KILL whatever is still alive.
func _kill_process_tree(pid: int) -> void:
	if OS.get_name() == "Windows":
		OS.execute("taskkill", ["/F", "/T", "/PID", str(pid)])
		return
	var pids: Array[int] = [pid]
	pids.append_array(_posix_child_pids(pid))
	for p: int in pids:
		OS.execute("kill", ["-TERM", str(p)])
	OS.delay_msec(_POSIX_KILL_GRACE_MSEC)
	for p: int in pids:
		if _is_posix_pid_alive(p):
			OS.execute("kill", ["-KILL", str(p)])


## Direct children of `pid` (one level — the shape ADR 0003 documents for `uv run` on POSIX), via
## `pgrep -P`. Best-effort: an empty result just means there was nothing to find (e.g. `pgrep` missing,
## or `uv` exec'd over itself instead of forking), not an error.
func _posix_child_pids(pid: int) -> Array[int]:
	var output: Array = []
	OS.execute("pgrep", ["-P", str(pid)], output)
	var result: Array[int] = []
	for chunk in output:
		for line: String in String(chunk).split("\n"):
			line = line.strip_edges()
			if line.is_valid_int():
				result.append(int(line))
	return result


## Whether the backend process we spawned is alive. [method OS.is_process_running] is used on every platform:
## it reaps the child when it has exited, whereas a `/proc` entry of an exited, unreaped child (a zombie) would
## still look alive (T-159).
func is_running() -> bool:
	if _pid == -1:
		return false
	return OS.is_process_running(_pid)


## Whether a POSIX pid that Godot did not spawn itself (a grandchild found by [method _posix_child_pids]) still
## exists. Checking for `/proc/<pid>` directly never triggers [method OS.is_process_running]'s "not a child"
## ERROR, which is why it is used here and not for [member _pid]. Note this is a plain existence check, not a
## `stat`-field read: [FileAccess] sizes its buffer from the file's reported length, which procfs pseudo-files
## report as 0, so `get_as_text()` on `/proc/<pid>/stat` reads back empty every time regardless of the real
## content — that cannot be used here.
func _is_posix_pid_alive(pid: int) -> bool:
	if DirAccess.dir_exists_absolute("/proc"):
		return DirAccess.dir_exists_absolute("/proc/%d" % pid)
	return _is_posix_pid_alive_via_signal(pid)


## Fallback for POSIX systems without `/proc` (e.g. macOS, not a current CI target). `kill -0` only
## checks whether the PID exists and is signalable — unlike Godot's own process tracking, it does not
## require the PID to be a direct child, so it cannot produce the "not a child" error either.
func _is_posix_pid_alive_via_signal(pid: int) -> bool:
	return OS.execute("kill", ["-0", str(pid)]) == 0


## Test-only (T-103 `test_connection_lifecycle.gd`): the spawned process id, or -1 if none is running.
func pid() -> int:
	return _pid if is_running() else -1


## Test-only (T-103 `test_connection_lifecycle.gd`): kills the process the same way an external crash
## would, without clearing bookkeeping first — unlike [method stop], so the next [method _process] poll
## still finds it dead and emits [signal backend_crashed] exactly like a real crash.
func debug_kill() -> void:
	if is_running():
		_kill_process_tree(_pid)


func _process(_delta: float) -> void:
	if _stdio == null:
		return
	var alive := is_running()
	_drain_stderr()
	var startup := _read_stdout()
	if not startup.is_empty():
		_accept_startup(startup)
	if _waiting_for_port:
		_check_startup(alive)
	elif _confirmed_running and not alive:
		_confirmed_running = false
		_stdio = null
		_stderr = null
		write_output_log(_log_pid())
		backend_crashed.emit()


## Reads what the backend has written to stderr since the last frame into the ring.
func _drain_stderr() -> void:
	_append_output(_read_pipe(_stderr))


## Reads stdout. Until the startup line is in, the bytes go to the startup accumulator and the completed startup
## line is returned; after it, they are output.
func _read_stdout() -> Dictionary:
	if _stdio == null:
		return {}
	var bytes := _read_pipe(_stdio)
	if not _waiting_for_port:
		_append_output(bytes)
		return {}
	return _take_startup_lines(bytes)


## One frame's read of a non-blocking pipe: reads until a read returns nothing, or the frame's budget is spent.
## On Windows an idle non-blocking read returns nothing at once; an error is read as nothing too, and a short
## read is simply followed by the next one.
static func _read_pipe(pipe: FileAccess) -> PackedByteArray:
	var bytes := PackedByteArray()
	if pipe == null:
		return bytes
	while bytes.size() < DRAIN_BYTES_PER_FRAME:
		var chunk := pipe.get_buffer(DRAIN_BYTES_PER_FRAME - bytes.size())
		if chunk.is_empty():
			break
		bytes.append_array(chunk)
	return bytes


## Adds stdout bytes to the startup accumulator and takes every complete line out of it. The first line that
## parses as the startup line is returned, and the bytes after it are output; other complete lines are output
## too. A line still unfinished is never output: past [constant OUTPUT_RING_BYTES] it is dropped.
func _take_startup_lines(bytes: PackedByteArray) -> Dictionary:
	_startup_pending.append_array(bytes)
	while true:
		var split := split_first_line(_startup_pending)
		if not split["found"]:
			if _startup_pending.size() > OUTPUT_RING_BYTES:
				_startup_pending = PackedByteArray()
			return {}
		var line: PackedByteArray = split["line"]
		var rest: PackedByteArray = split["rest"]
		var startup := parse_startup_line(_text_of(line).strip_edges())
		if startup.is_empty():
			_append_output(line)
			_startup_pending = rest
			continue
		_startup_pending = PackedByteArray()
		_output_token = String(startup["token"])
		_append_output(rest)
		return startup
	return {}


func _accept_startup(startup: Dictionary) -> void:
	_waiting_for_port = false
	_backend_pid = int(startup["pid"])
	if String(startup["token"]).is_empty():
		_fail_startup(tr("the backend did not report a session token"))
		return
	_token = startup["token"]
	_confirmed_running = true
	backend_ready.emit("ws://%s:%d" % [host, int(startup["port"])])


func _check_startup(alive: bool) -> void:
	if not alive:
		_fail_startup(tr("backend process exited before printing its port"))
	elif Time.get_ticks_msec() > _wait_deadline_msec:
		_fail_startup(tr("timed out waiting for the backend to report its port (waited %s s)") % Fmt.number(_port_wait_sec, -1))


## A startup that failed: the process is ended (the final drain goes through [method stop] while the startup is
## still awaited, so a startup line that arrived late is consumed, never output), the output is logged, and the
## reason carries the output's tail.
func _fail_startup(reason: String) -> void:
	var pid := _log_pid()
	stop()
	write_output_log(pid)
	backend_failed.emit(_with_output_tail(reason))


func _with_output_tail(reason: String) -> String:
	var tail := _text_of(scrub_bytes(tail_bytes(_output, REASON_TAIL_BYTES), _output_token))
	tail = tail.strip_edges(false, true)
	if tail.is_empty():
		return reason
	return tr("%s; the calculation service's last output:\n%s") % [reason, tail]


func _log_pid() -> int:
	return _backend_pid if _backend_pid > 0 else _pid


func _append_output(bytes: PackedByteArray) -> void:
	if bytes.is_empty():
		return
	_output = bounded_ring(_output, bytes, OUTPUT_RING_BYTES)


static func _matches_at(bytes: PackedByteArray, index: int, needle: PackedByteArray) -> bool:
	if index + needle.size() > bytes.size():
		return false
	for offset in range(needle.size()):
		if bytes[index + offset] != needle[offset]:
			return false
	return true


## Text for output bytes. Bytes that are not UTF-8 (Python writes its stderr in the ANSI code page on Windows)
## are shown as `?`, so decoding never raises an engine error.
static func _text_of(bytes: PackedByteArray) -> String:
	if _is_utf8(bytes):
		return bytes.get_string_from_utf8()
	var ascii := bytes.duplicate()
	for index in range(ascii.size()):
		if ascii[index] > 127:
			ascii[index] = 63
	return ascii.get_string_from_ascii()


static func _is_utf8(bytes: PackedByteArray) -> bool:
	var index := 0
	while index < bytes.size():
		var lead := bytes[index]
		var extra := 0
		if lead < 0x80:
			extra = 0
		elif (lead & 0xE0) == 0xC0 and lead >= 0xC2:
			extra = 1
		elif (lead & 0xF0) == 0xE0:
			extra = 2
		elif (lead & 0xF8) == 0xF0 and lead <= 0xF4:
			extra = 3
		else:
			return false
		if index + extra >= bytes.size():
			return false
		for offset in range(1, extra + 1):
			if (bytes[index + offset] & 0xC0) != 0x80:
				return false
		index += extra + 1
	return true


## Writes the output ring to `backend-<stamp>-<pid>.log` in [member log_dir] (or the default folder), scrubbed of
## the session token as bytes, keeps the newest [constant KEPT_LOGS] logs, and returns the path. Returns "" when
## there is no folder, no output, or the file cannot be written. Called on a failure and by a stop that keeps its
## log; tests call it directly.
func write_output_log(pid: int) -> String:
	var folder := _log_folder()
	if folder.is_empty() or pid <= 0 or _output.is_empty():
		return ""
	DirAccess.make_dir_recursive_absolute(folder)
	var path := folder.path_join("%s%013d-%d%s" % [_LOG_PREFIX, _next_log_stamp(), pid, _LOG_SUFFIX])
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		push_warning("the backend's output could not be written to its log folder")
		return ""
	file.store_buffer(scrub_bytes(_output, _output_token))
	file.close()
	_prune_logs(folder)
	return path


## The folder failure logs are written to: [member log_dir] when set, else [method default_log_dir].
func _log_folder() -> String:
	if not log_dir.is_empty():
		return log_dir
	return default_log_dir()


## The per-user folder for failure logs (T-159): `COYPU Builder/logs` under `LOCALAPPDATA` on Windows, and
## `coypu-builder/logs` under `XDG_STATE_HOME` (or `~/.local/state`) elsewhere. With `COYPU_BUILDER_HOME` set
## (T-160) it is `logs` under that folder. Empty when the environment does not say where the user's profile is.
## Never the runtime folder, which holds the token records.
static func default_log_dir() -> String:
	var override := IpcDiscovery.coypu_home()
	if not override.is_empty():
		return override.path_join("logs")
	if OS.get_name() == "Windows":
		var local_app_data := OS.get_environment("LOCALAPPDATA")
		if local_app_data.is_empty():
			return ""
		return local_app_data.path_join("COYPU Builder").path_join("logs")
	var state := OS.get_environment("XDG_STATE_HOME")
	if state.is_empty():
		var home := OS.get_environment("HOME")
		if home.is_empty():
			return ""
		state = home.path_join(".local").path_join("state")
	return state.path_join("coypu-builder").path_join("logs")


## A log stamp in Unix milliseconds that never repeats or goes back within this process, so the names of one
## process's logs sort in the order they were written.
static func _next_log_stamp() -> int:
	var stamp := maxi(int(Time.get_unix_time_from_system() * 1000.0), _last_log_stamp_ms + 1)
	_last_log_stamp_ms = stamp
	return stamp


## Deletes all but the newest [constant KEPT_LOGS] backend logs in [param folder]. The names sort by their
## 13-digit stamp, so the order is the write order.
static func _prune_logs(folder: String) -> void:
	var dir := DirAccess.open(folder)
	if dir == null:
		return
	var names: Array[String] = []
	for name: String in dir.get_files():
		if name.begins_with(_LOG_PREFIX) and name.ends_with(_LOG_SUFFIX):
			names.append(name)
	names.sort()
	for name: String in names.slice(0, maxi(0, names.size() - KEPT_LOGS)):
		dir.remove(name)

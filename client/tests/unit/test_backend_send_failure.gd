extends GdUnitTestSuite
## A request whose send fails is answered at once (F203, T-248 contract 2): the socket refuses the frame, so nothing went out and
## no reply will come. The request answers with an "E_DISCONNECTED" envelope with an empty id, as one made while not connected does,
## and a [Session] caller emits [signal EventBus.backend_error] and resolves to null. A request made while the connection is known lost
## (RECONNECTING, FAILED) is not sent even if the old socket still reads open. Fake sockets only: no backend and no network.

const _BACKEND := preload("res://addons/coypu_core/core/backend.gd")
## The bound of an answer "at once": a failed send must never wait for a reply.
const _AT_ONCE_SEC := 1.0
## The timeout given to the requests here: under a mutant they wait this long, which the bound above catches.
const _TIMEOUT_SEC := 3.0


## A socket that reads open and refuses every send, as a peer on a backend that has just died does.
class RefusingSocket extends IpcWebSocketClient:
	var attempts := 0

	func is_open() -> bool:
		return true

	func send_request(_method: String, _params: Dictionary = {}, _blobs: Dictionary = {}, _project := "") -> String:
		attempts += 1
		return ""


## A socket that reads open, takes every send and never answers: the old socket of a lost connection.
class SilentSocket extends IpcWebSocketClient:
	var sent: Array[String] = []

	func is_open() -> bool:
		return true

	func send_request(method: String, _params: Dictionary = {}, _blobs: Dictionary = {}, _project := "") -> String:
		sent.append(method)
		return str(sent.size())


func _backend_with(socket: IpcWebSocketClient) -> Node:
	var backend = _BACKEND.new()
	add_child(backend)
	backend._client.free()
	backend._client = socket
	backend.add_child(socket)
	return backend


func test_a_refused_send_is_answered_at_once_with_e_disconnected() -> void:
	var socket := RefusingSocket.new()
	var backend := _backend_with(socket)
	var started := Time.get_ticks_msec()

	var reply: IpcEnvelope = await backend.request("run.get", {"run_id": "r"}, _TIMEOUT_SEC)

	var elapsed := (Time.get_ticks_msec() - started) / 1000.0
	assert_float(elapsed).is_less(_AT_ONCE_SEC)
	assert_int(socket.attempts).is_equal(1)
	assert_str(reply.type).is_equal("err")
	assert_str(str(reply.error.get("code"))).is_equal("E_DISCONNECTED")
	assert_str(reply.id).is_empty()
	assert_str(reply.method).is_equal("run.get")
	assert_bool(backend._pending_requests.is_empty()).is_true()
	backend.free()


func test_a_refused_send_reaches_backend_error_and_the_caller_gets_null() -> void:
	var real: IpcWebSocketClient = Backend._client
	var socket := RefusingSocket.new()
	Backend._client = socket
	var codes: Array[String] = []
	var on_error := func(code: String, _message: String) -> void: codes.append(code)
	EventBus.backend_error.connect(on_error)
	var started := Time.get_ticks_msec()

	var table := await Session.fetch_run_table("no-such-run-%d" % Time.get_ticks_usec())

	var elapsed := (Time.get_ticks_msec() - started) / 1000.0
	EventBus.backend_error.disconnect(on_error)
	Backend._client = real
	var attempts := socket.attempts
	socket.free()
	assert_that(table).is_null()
	assert_int(attempts).is_equal(1)
	assert_array(codes).contains_exactly(["E_DISCONNECTED"])
	assert_float(elapsed).is_less(_AT_ONCE_SEC)


func test_a_request_while_the_connection_is_known_lost_is_not_sent() -> void:
	for state: int in [Backend.State.RECONNECTING, Backend.State.FAILED]:
		var socket := SilentSocket.new()
		var backend := _backend_with(socket)
		backend._state = state
		var started := Time.get_ticks_msec()

		var reply: IpcEnvelope = await backend.request("run.get", {"run_id": "r"}, _TIMEOUT_SEC)

		var elapsed := (Time.get_ticks_msec() - started) / 1000.0
		assert_float(elapsed).is_less(_AT_ONCE_SEC)
		assert_array(socket.sent).is_empty()
		assert_str(str(reply.error.get("code"))).is_equal("E_DISCONNECTED")
		assert_str(reply.id).is_empty()
		backend.free()


func test_a_request_on_an_open_connection_is_still_sent_and_answered() -> void:
	var socket := SilentSocket.new()
	var backend := _backend_with(socket)
	backend._state = Backend.State.READY
	var answer := func() -> void:
		var reply := IpcEnvelope.new()
		reply.id = "1"
		reply.type = "res"
		reply.result = {"ok": true}
		reply.blobs = {}
		backend._on_envelope_received(reply)
	answer.call_deferred()

	var reply: IpcEnvelope = await backend.request("session.ping", {}, _TIMEOUT_SEC)

	assert_array(socket.sent).contains_exactly(["session.ping"])
	assert_str(reply.type).is_equal("res")
	backend.free()

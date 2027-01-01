extends GdUnitTestSuite
## The app's own connection says `role: "app"` in its `session.hello` (ADR 0010, decision 3), so an MCP link may
## join the session it holds. The test drives `_do_handshake` itself through a fake socket and checks the hello it
## sends. No backend and no network.

const _BACKEND := preload("res://addons/coypu_core/core/backend.gd")


## A socket that records each request instead of sending it. Each request is answered later, with the reply
## the test gives: `request` registers its wait only after `send_request` returns.
class FakeSocket extends IpcWebSocketClient:
	var sent: Array[Dictionary] = []
	var answer: Callable

	func is_open() -> bool:
		return true

	func send_request(method: String, params: Dictionary = {}, blobs: Dictionary = {}, project := "") -> String:
		var id := str(sent.size() + 1)
		sent.append({"id": id, "method": method, "params": params, "blobs": blobs, "project": project})
		if answer.is_valid():
			answer.bind(id).call_deferred()
		return id


func _backend_with_fake_socket(token: String) -> Node:
	var backend = _BACKEND.new()
	add_child(backend)
	backend._client.free()
	backend._client = FakeSocket.new()
	backend.add_child(backend._client)
	backend._token = token
	return backend


func test_the_handshake_sends_the_app_role_in_its_hello() -> void:
	var kept := [Fmt._offsets_since.duplicate(), Fmt._offsets_minutes.duplicate()]
	var backend := _backend_with_fake_socket("token-value")
	var socket: FakeSocket = backend._client
	socket.answer = func(id: String) -> void:
		var reply := IpcEnvelope.new()
		reply.id = id
		reply.type = "res"
		reply.result = {"server_version": "0.0.0", "protocol_version": 2, "utc_offsets": [[0, 60], [1000, 120]]}
		reply.blobs = {}
		backend._on_envelope_received(reply)

	await backend._do_handshake()

	assert_int(socket.sent.size()).is_equal(1)
	assert_str(socket.sent[0]["method"]).is_equal("session.hello")
	var params: Dictionary = socket.sent[0]["params"]
	assert_str(params.get("role")).is_equal("app")
	assert_str(params.get("token")).is_equal("token-value")
	assert_str(params.get("client")).is_equal("coypu-builder-client")
	assert_bool(params.has("join")).is_false()
	# the local time by date comes with the reply (T-400)
	assert_array(Array(Fmt._offsets_since)).is_equal([0, 1000])
	assert_array(Array(Fmt._offsets_minutes)).is_equal([60, 120])
	Fmt._offsets_since = kept[0]
	Fmt._offsets_minutes = kept[1]
	backend.free()


func test_a_request_hands_its_blobs_to_the_socket() -> void:
	var backend := _backend_with_fake_socket("token-value")
	var socket: FakeSocket = backend._client
	var png := PackedByteArray([137, 80, 78, 71, 0, 255])
	socket.answer = func(id: String) -> void:
		var reply := IpcEnvelope.new()
		reply.id = id
		reply.type = "res"
		reply.result = {}
		reply.blobs = {}
		backend._on_envelope_received(reply)

	var reply: IpcEnvelope = await backend.request(
		"view.capture_result", {"request_id": "abc", "part": 0, "parts": 1}, 2.0, {"png": png}
	)

	assert_str(reply.type).is_equal("res")
	assert_int(socket.sent.size()).is_equal(1)
	assert_that(socket.sent[0]["blobs"]).is_equal({"png": png})
	backend.free()


func test_a_request_names_the_open_project_only_while_it_is_told_to() -> void:
	var backend := _backend_with_fake_socket("token-value")
	var socket: FakeSocket = backend._client
	socket.answer = func(id: String) -> void:
		var reply := IpcEnvelope.new()
		reply.id = id
		reply.type = "res"
		reply.result = {}
		reply.blobs = {}
		backend._on_envelope_received(reply)
	Session.set_project_info({"project_id": "p-7", "alignments": []})
	await backend.request("object.add", {})
	backend.meant_for_open_project = true
	await backend.request("object.add", {})
	Session.set_project_info({"project_id": "", "alignments": []})
	assert_array(socket.sent.map(func(entry: Dictionary) -> String: return entry["project"])).is_equal(["", "p-7"])
	backend.free()


func test_the_header_holds_the_project_only_when_one_is_named() -> void:
	for project: String in ["", "p-7"]:
		var frame := IpcEnvelope.encode("1", "req", "object.add", {}, {}, project)
		var header: Dictionary = JSON.parse_string(frame.slice(4, 4 + frame.decode_u32(0)).get_string_from_utf8())
		assert_that(header.get("project", "")).is_equal(project)
		assert_bool(header.has("project")).is_equal(not project.is_empty())

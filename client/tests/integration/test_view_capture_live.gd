extends GdUnitTestSuite
## A live screenshot (T-146, Part B): one real backend, an app connection that answers its capture request with a
## [ViewCapture], and a joined read connection that asks for the screenshot through `view.capture`.
##
## The app's view is replaced by a seam (a headless run has no real image); everything between the two
## connections is the real protocol.

const TIMEOUT_MS := 10000
const IMAGE_SIZE := Vector2i(64, 32)
const NOISE_SIZE := Vector2i(320, 700)  # RGB noise of about 670 KiB: its PNG takes two parts of 512 KiB

var _fixture: BackendFixture
var _app: IpcWebSocketClient
var _caller: IpcWebSocketClient
var _app_inbox: Array = []
var _caller_inbox: Array = []
var _capture: ViewCapture
var _served: Image  # the image the app shows, when it is not the solid one
var _app_parts: Array[int] = []  # the part numbers the app sent, in order


func before() -> void:
	_fixture = await BackendFixture.start()


func after_test() -> void:
	if _app != null:
		_app.close()
		_app.queue_free()
		_app = null
	if _caller != null:
		_caller.close()
		_caller.queue_free()
		_caller = null
	_served = null
	_app_inbox.clear()
	_caller_inbox.clear()


func after() -> void:
	if _fixture != null:
		_fixture.stop()
		_fixture = null


func _image(_include_ui: bool) -> Image:
	if _served != null:
		return _served
	var image := Image.create(IMAGE_SIZE.x, IMAGE_SIZE.y, false, Image.FORMAT_RGBA8)
	image.fill(Color.GREEN)
	return image


func _noise_image() -> Image:
	var bytes := Crypto.new().generate_random_bytes(NOISE_SIZE.x * NOISE_SIZE.y * 3)
	return Image.create_from_data(NOISE_SIZE.x, NOISE_SIZE.y, false, Image.FORMAT_RGB8, bytes)


## The app's side of a request: sent on the app connection, answered by its reply in the app's inbox.
func _app_request(method: String, params: Dictionary, blobs: Dictionary) -> IpcEnvelope:
	if method == "view.capture_result":
		_app_parts.append(int(params["part"]))
	var id := _app.send_request(method, params, blobs)
	var reply: IpcEnvelope = await _reply_in(_app_inbox, id)
	if reply != null:
		return reply
	var missing := IpcEnvelope.new()
	missing.type = "err"
	missing.error = {"code": "E_TIMEOUT", "message": "the app got no answer"}
	return missing


func _no_frame() -> void:
	pass  # a headless run draws no frame to wait for; the wait itself is the app's, not this protocol's


func _window_can_draw() -> bool:
	return true  # a headless run has no window; the window's state is the app's, not this protocol's


func _on_app_envelope(envelope: IpcEnvelope) -> void:
	if envelope.type == "evt" and envelope.method == "view.capture_requested":
		_capture.handle_event(envelope)  # a coroutine: it answers in parts, as the app would


func _open(url: String, inbox: Array) -> IpcWebSocketClient:
	var client := IpcWebSocketClient.new()
	add_child(client)
	client.envelope_received.connect(func(envelope: IpcEnvelope) -> void: inbox.append(envelope))
	client.connect_to_url(url)
	await _until(client.is_open)
	return client


func _find(inbox: Array, request_id: String) -> IpcEnvelope:
	for envelope: IpcEnvelope in inbox:
		if envelope.type != "evt" and envelope.id == request_id:
			return envelope
	return null


func _reply_in(inbox: Array, request_id: String) -> IpcEnvelope:
	var arrived := await _until(func() -> bool: return _find(inbox, request_id) != null)
	return _find(inbox, request_id) if arrived else null


func _until(condition: Callable) -> bool:
	var deadline := Time.get_ticks_msec() + TIMEOUT_MS
	while not condition.call():
		if Time.get_ticks_msec() > deadline:
			return false
		await get_tree().create_timer(0.02).timeout
	return true


func test_a_joined_connection_gets_the_apps_png_over_the_real_backend() -> void:
	if _fixture == null:
		fail("backend fixture unavailable: see test_backend_starts_and_connects in test_backend_roundtrip.gd")
		return
	var token := _fixture.session_token()

	_app = await _open(_fixture.backend_url, _app_inbox)
	_app.envelope_received.connect(_on_app_envelope)
	_capture = auto_free(ViewCapture.new())
	_capture.use_seams(
		Callable(self, "_image"), Callable(self, "_no_frame"), Callable(self, "_app_request"), Callable(self, "_window_can_draw")
	)
	var app_hello := await _app_request_hello(token, {"role": "app"})
	assert_str(app_hello.type).is_equal("res")

	_caller = await _open(_fixture.backend_url, _caller_inbox)
	var joined := await _caller_hello(token, {"join": "app", "scope": "read"})
	assert_str(joined.type).is_equal("res")
	assert_bool(bool(joined.result.get("joined", false))).is_true()

	var reply := await _ask_capture(320)
	assert_that(reply).is_not_null()
	if reply == null:
		return
	assert_str(reply.type).is_equal("res")
	assert_that(Vector2i(int(reply.result["width"]), int(reply.result["height"]))).is_equal(IMAGE_SIZE)
	var png: PackedByteArray = reply.blobs["png"]
	var image := Image.new()
	assert_int(image.load_png_from_buffer(png)).is_equal(OK)
	assert_that(Vector2i(image.get_width(), image.get_height())).is_equal(IMAGE_SIZE)


func test_a_png_of_several_parts_crosses_the_real_websocket_byte_for_byte() -> void:
	if _fixture == null:
		fail("backend fixture unavailable: see test_backend_starts_and_connects in test_backend_roundtrip.gd")
		return
	var token := _fixture.session_token()

	_app = await _open(_fixture.backend_url, _app_inbox)
	_app.envelope_received.connect(_on_app_envelope)
	_capture = auto_free(ViewCapture.new())
	_capture.use_seams(
		Callable(self, "_image"), Callable(self, "_no_frame"), Callable(self, "_app_request"), Callable(self, "_window_can_draw")
	)
	var app_hello := await _app_request_hello(token, {"role": "app"})
	assert_str(app_hello.type).is_equal("res")
	_caller = await _open(_fixture.backend_url, _caller_inbox)
	var joined := await _caller_hello(token, {"join": "app", "scope": "read"})
	assert_bool(bool(joined.result.get("joined", false))).is_true()

	_served = _noise_image()
	var expected := ViewCapture.encode_png(_served, 320)
	assert_int(expected.size()).is_greater(ViewCapture.PART_BYTES)
	var reply := await _ask_capture(320)
	assert_that(reply).is_not_null()
	if reply == null:
		return
	assert_str(reply.type).is_equal("res")
	assert_that(_app_parts.size()).is_greater_equal(2)
	assert_that(_app_parts.slice(0, 2)).is_equal([0, 1])
	assert_that(Vector2i(int(reply.result["width"]), int(reply.result["height"]))).is_equal(NOISE_SIZE)
	assert_bool((reply.blobs["png"] as PackedByteArray) == expected).is_true()


## The caller's `view.capture` at `max_width`, with the app's parts recorded from the start of this capture.
func _ask_capture(max_width: int) -> IpcEnvelope:
	_app_parts.clear()
	var asked := _caller.send_request("view.capture", {"max_width": max_width})
	return await _reply_in(_caller_inbox, asked)


func _app_request_hello(token: String, extra: Dictionary) -> IpcEnvelope:
	var params := {"client": "gdunit-app", "client_version": "0", "token": token}
	params.merge(extra)
	return await _request_on(_app, _app_inbox, "session.hello", params)


func _caller_hello(token: String, extra: Dictionary) -> IpcEnvelope:
	var params := {"client": "gdunit-caller", "client_version": "0", "token": token}
	params.merge(extra)
	return await _request_on(_caller, _caller_inbox, "session.hello", params)


func _request_on(client: IpcWebSocketClient, inbox: Array, method: String, params: Dictionary) -> IpcEnvelope:
	var id := client.send_request(method, params)
	return await _reply_in(inbox, id)

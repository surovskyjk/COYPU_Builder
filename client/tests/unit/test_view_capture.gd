extends GdUnitTestSuite
## Unit tests of [ViewCapture] (T-146, Part B): no backend and no window. The image, the frame wait and the
## request are seams, so each test sees exactly the PNG and the parts the app would send.

var _sent: Array = []  # one [method, params, blobs] per request
var _order: Array = []  # "frame" and "image", in the order they happened
var _refused_part := -1
var _image: Image
var _include_ui_asked := false
var _drawable := true  # what the window's state seam answers


func _frame() -> void:
	_order.append("frame")


func _take(include_ui: bool) -> Image:
	_order.append("image")
	_include_ui_asked = include_ui
	return _image


func _request(method: String, params: Dictionary, blobs: Dictionary) -> IpcEnvelope:
	_sent.append([method, params, blobs])
	var reply := IpcEnvelope.new()
	reply.id = "1"
	reply.type = "err" if int(params.get("part", -2)) == _refused_part else "res"
	reply.result = {}
	reply.error = {"code": "E_BAD_PARAMS", "message": "refused"} if reply.type == "err" else {}
	reply.blobs = {}
	return reply


func _can_draw() -> bool:
	return _drawable


func _capture_with_seams() -> ViewCapture:
	var capture: ViewCapture = auto_free(ViewCapture.new())
	capture.use_seams(Callable(self, "_take"), Callable(self, "_frame"), Callable(self, "_request"), Callable(self, "_can_draw"))
	return capture


func _noise(width: int, height: int) -> Image:
	var bytes := Crypto.new().generate_random_bytes(width * height * 4)
	return Image.create_from_data(width, height, false, Image.FORMAT_RGBA8, bytes)


func _solid(width: int, height: int) -> Image:
	var image := Image.create(width, height, false, Image.FORMAT_RGBA8)
	image.fill(Color.GREEN)
	return image


func _event(request_id: String, max_width: int, include_ui: bool) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "evt"
	envelope.method = "view.capture_requested"
	envelope.result = {"request_id": request_id, "max_width": max_width, "include_ui": include_ui}
	return envelope


func _decoded_size(png: PackedByteArray) -> Vector2i:
	var image := Image.new()
	assert_int(image.load_png_from_buffer(png)).is_equal(OK)
	return Vector2i(image.get_width(), image.get_height())


func test_a_capture_sends_its_png_in_ordered_parts_within_the_part_limit() -> void:
	_sent.clear()
	_order.clear()
	_image = _noise(1600, 800)
	var capture := _capture_with_seams()
	assert_bool(await capture.capture("req-1", 1600, false)).is_true()

	var png := ViewCapture.encode_png(_image, 1600)
	var parts := ceili(float(png.size()) / ViewCapture.PART_BYTES)
	assert_int(parts).is_greater(1)
	assert_int(_sent.size()).is_equal(parts)
	var joined := PackedByteArray()
	for index in _sent.size():
		var sent: Array = _sent[index]
		assert_str(sent[0]).is_equal("view.capture_result")
		var params: Dictionary = sent[1]
		assert_str(params["request_id"]).is_equal("req-1")
		assert_int(int(params["part"])).is_equal(index)
		assert_int(int(params["parts"])).is_equal(parts)
		var chunk: PackedByteArray = (sent[2] as Dictionary)["png"]
		assert_int(chunk.size()).is_less_equal(ViewCapture.PART_BYTES)
		joined.append_array(chunk)
	assert_bool(joined == png).is_true()
	assert_that(_decoded_size(joined)).is_equal(Vector2i(1600, 800))


func test_a_wider_image_is_scaled_to_max_width_and_keeps_its_aspect_ratio() -> void:
	_sent.clear()
	_image = _solid(3000, 1000)
	var capture := _capture_with_seams()
	assert_bool(await capture.capture("req-2", 1200, false)).is_true()
	var chunk: PackedByteArray = (_sent[0][2] as Dictionary)["png"]
	assert_that(_decoded_size(chunk)).is_equal(Vector2i(1200, 400))


func test_a_narrower_image_is_not_scaled_up() -> void:
	_sent.clear()
	_image = _solid(300, 100)
	var capture := _capture_with_seams()
	assert_bool(await capture.capture("req-3", 1600, false)).is_true()
	var chunk: PackedByteArray = (_sent[0][2] as Dictionary)["png"]
	assert_that(_decoded_size(chunk)).is_equal(Vector2i(300, 100))


func test_the_frame_is_waited_for_before_the_image_is_read() -> void:
	_sent.clear()
	_order.clear()
	_image = _solid(8, 8)
	var capture := _capture_with_seams()
	await capture.capture("req-4", 8, false)
	assert_that(_order).is_equal(["frame", "image"])


func test_include_ui_asks_for_the_whole_window_and_its_default_is_the_view() -> void:
	_sent.clear()
	_image = _solid(8, 8)
	var capture := _capture_with_seams()
	await capture.capture("req-5", 8, true)
	assert_bool(_include_ui_asked).is_true()
	await capture.capture("req-6", 8, false)
	assert_bool(_include_ui_asked).is_false()


func test_a_refused_part_stops_the_capture_at_that_part() -> void:
	_sent.clear()
	_image = _noise(1000, 1000)
	_refused_part = 1
	var capture := _capture_with_seams()
	assert_bool(await capture.capture("req-7", 1000, false)).is_false()
	assert_int(_sent.size()).is_equal(2)
	_refused_part = -1


func test_a_capture_request_is_answered_with_its_own_fields() -> void:
	_sent.clear()
	_image = _solid(640, 320)
	var capture := _capture_with_seams()
	await capture.handle_event(_event("abc123", 320, false))
	assert_int(_sent.size()).is_equal(1)
	var params: Dictionary = _sent[0][1]
	assert_str(params["request_id"]).is_equal("abc123")
	var chunk: PackedByteArray = (_sent[0][2] as Dictionary)["png"]
	assert_that(_decoded_size(chunk)).is_equal(Vector2i(320, 160))


func test_other_events_are_ignored() -> void:
	_sent.clear()
	var other := IpcEnvelope.new()
	other.type = "evt"
	other.method = "project.state"
	other.result = {"request_id": "x"}
	var capture := _capture_with_seams()
	await capture.handle_event(other)
	assert_int(_sent.size()).is_equal(0)


func test_no_image_sends_one_failure_part_and_no_blob() -> void:
	_sent.clear()
	_image = null
	var capture := _capture_with_seams()
	assert_bool(await capture.capture("req-8", 320, false)).is_false()
	assert_int(_sent.size()).is_equal(1)
	assert_that(_sent[0][1]).is_equal({"request_id": "req-8", "part": 0, "parts": 1, "failure": "no_image"})
	assert_that(_sent[0][2]).is_equal({})


func test_the_part_limits_are_the_backend_limits() -> void:
	assert_int(ViewCapture.PART_BYTES).is_equal(512 * 1024)
	assert_int(ViewCapture.MAX_PARTS).is_equal(32)
	assert_int(ViewCapture.MAX_PNG_BYTES).is_equal(16 * 1024 * 1024)


func test_a_window_that_cannot_draw_fails_at_once_without_a_frame_or_an_image() -> void:
	_sent.clear()
	_order.clear()
	_image = _solid(8, 8)
	_drawable = false
	var capture := _capture_with_seams()
	var sent := await capture.capture("req-9", 8, false)
	_drawable = true
	assert_bool(sent).is_false()
	assert_that(_order).is_empty()
	assert_int(_sent.size()).is_equal(1)
	assert_that(_sent[0][1]).is_equal({"request_id": "req-9", "part": 0, "parts": 1, "failure": "minimized"})
	assert_that(_sent[0][2]).is_equal({})


func test_a_png_still_over_the_limit_at_the_narrowest_width_fails_as_too_large() -> void:
	_sent.clear()
	_image = _noise(640, 64)
	var capture := _capture_with_seams()
	capture.png_limit = 1000
	assert_bool(await capture.capture("req-10", 640, false)).is_false()
	assert_int(_sent.size()).is_equal(1)
	assert_that(_sent[0][1]).is_equal({"request_id": "req-10", "part": 0, "parts": 1, "failure": "too_large"})


func test_a_png_over_the_limit_is_sent_at_half_the_width_that_fits() -> void:
	_sent.clear()
	_image = _noise(1600, 200)
	var limit := ViewCapture.encode_png(_image, 800).size() + 10
	var capture := _capture_with_seams()
	capture.png_limit = limit
	assert_bool(await capture.capture("req-11", 1600, false)).is_true()
	var sent := _joined_png()
	assert_bool(sent == ViewCapture.encode_png(_image, 800)).is_true()
	assert_int(sent.size()).is_less_equal(limit)


func test_the_halving_runs_down_to_320_and_no_further() -> void:
	_sent.clear()
	_image = _noise(1600, 200)
	var limit := ViewCapture.encode_png(_image, 320).size() + 10
	var capture := _capture_with_seams()
	capture.png_limit = limit
	assert_bool(await capture.capture("req-12", 1600, false)).is_true()
	assert_bool(_joined_png() == ViewCapture.encode_png(_image, 320)).is_true()
	assert_that(_decoded_size(_joined_png())).is_equal(Vector2i(320, 40))


func test_a_wide_image_is_resized_with_lanczos_not_bilinear() -> void:
	var image := _noise(1600, 200)
	var expected := image.duplicate() as Image
	expected.resize(800, 100, Image.INTERPOLATE_LANCZOS)
	expected.convert(Image.FORMAT_RGB8)
	assert_bool(ViewCapture.encode_png(image, 800) == expected.save_png_to_buffer()).is_true()


func test_the_png_is_rgb_without_alpha() -> void:
	var png := ViewCapture.encode_png(_solid(16, 8), 16)
	var decoded := Image.new()
	assert_int(decoded.load_png_from_buffer(png)).is_equal(OK)
	assert_int(decoded.get_format()).is_equal(Image.FORMAT_RGB8)


func test_mipmaps_are_dropped_before_the_png_is_written() -> void:
	var with_mipmaps := _solid(64, 64)
	with_mipmaps.generate_mipmaps()
	assert_bool(with_mipmaps.has_mipmaps()).is_true()
	assert_bool(ViewCapture.encode_png(with_mipmaps, 64) == ViewCapture.encode_png(_solid(64, 64), 64)).is_true()
	assert_that(_decoded_size(ViewCapture.encode_png(with_mipmaps, 64))).is_equal(Vector2i(64, 64))


func _joined_png() -> PackedByteArray:
	var joined := PackedByteArray()
	for sent: Array in _sent:
		joined.append_array((sent[2] as Dictionary)["png"])
	return joined


## F70: a capture the backend took in full says so once in the status bar, of the view or of the window; a refused one says nothing.
func _statuses_of(capture: ViewCapture) -> Array[String]:
	var said: Array[String] = []
	var record := func(text: String) -> void:
		said.append(text)
	EventBus.status_message.connect(record)
	await capture.capture("note-1", 1600, false)
	EventBus.status_message.disconnect(record)
	return said


func test_a_capture_the_backend_takes_in_full_says_it_took_a_screenshot_of_the_view() -> void:
	_refused_part = -1
	_image = _solid(64, 32)
	var said := await _statuses_of(_capture_with_seams())
	assert_int(said.size()).is_equal(1)
	assert_str(said[0]).is_equal("An assistant took a screenshot of the view.")


func test_a_capture_of_the_window_says_it_took_a_screenshot_of_the_window() -> void:
	_refused_part = -1
	_image = _solid(64, 32)
	var said: Array[String] = []
	var record := func(text: String) -> void:
		said.append(text)
	EventBus.status_message.connect(record)
	assert_bool(await _capture_with_seams().capture("note-2", 1600, true)).is_true()
	EventBus.status_message.disconnect(record)
	assert_int(said.size()).is_equal(1)
	assert_str(said[0]).is_equal("An assistant took a screenshot of the window.")


func test_a_refused_part_says_nothing_in_the_status_bar() -> void:
	_refused_part = 1
	_image = _noise(1600, 800)
	var said := await _statuses_of(_capture_with_seams())
	_refused_part = -1
	assert_bool(said.is_empty()).is_true()


func test_a_capture_that_fails_at_once_says_nothing_in_the_status_bar() -> void:
	_refused_part = -1
	_drawable = false
	var said := await _statuses_of(_capture_with_seams())
	_drawable = true
	assert_bool(said.is_empty()).is_true()

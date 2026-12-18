extends GdUnitTestSuite
## A topic's snapshot (T-230, contract 3, acceptance criteria 2 and 7): the picture is read after the frame is drawn, encoded as a PNG
## no wider than 1920 pixels, and sent in parts of at most 512 KiB; the SHA-256 the backend answers is the one of the bytes sent; a PNG
## over the limit is refused before any request. The backend here is a fake that joins the parts and hashes them, as the real one does.

var _sent: Array[Dictionary] = []
var _received := PackedByteArray()
var _refuse_part := -1
var _drawn := false


func before_test() -> void:
	_sent.clear()
	_received = PackedByteArray()
	_refuse_part = -1
	_drawn = false
	SnapshotUpload.use_seams(Callable(), Callable(), _fake)


func after_test() -> void:
	SnapshotUpload.reset_seams()


func _fake(method: String, params: Dictionary, blobs: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params, "bytes": (blobs.get("png", PackedByteArray()) as PackedByteArray).size()})
	await get_tree().process_frame
	if int(params["part"]) == _refuse_part:
		return ChecksFakes.envelope("err", {}, {"code": "E_INVALID", "key": "review.upload_part", "args": {}, "message": "refused"})
	_received.append_array(blobs["png"])
	if int(params["part"]) < int(params["parts"]) - 1:
		return ChecksFakes.envelope("res", {"received": _received.size()})
	return ChecksFakes.envelope("res", {"sha256": _sha256(_received), "bytes": _received.size()})


static func _sha256(bytes: PackedByteArray) -> String:
	var hashing := HashingContext.new()
	hashing.start(HashingContext.HASH_SHA256)
	hashing.update(bytes)
	return hashing.finish().hex_encode()


## Noise: a picture PNG cannot shrink, so it is the largest a view of that size gives.
static func _noise(width: int, height: int) -> Image:
	var bytes := Crypto.new().generate_random_bytes(width * height * 3)
	return Image.create_from_data(width, height, false, Image.FORMAT_RGB8, bytes)


static func _is_uniform(image: Image) -> bool:
	var first := image.get_pixel(0, 0)
	var step := maxi(1, image.get_width() * image.get_height() / 997)
	for index in range(0, image.get_width() * image.get_height(), step):
		if image.get_pixel(index % image.get_width(), index / image.get_width()) != first:
			return false
	return true


# --- acceptance criterion 2 -----------------------------------------------------------------------------------------

## A 1920×1080 picture of noise uploads in at most 32 parts of at most 512 KiB, in order, under one upload id, and the SHA-256 answered
## is the one of the PNG.
func test_a_1920_by_1080_picture_uploads_in_at_most_32_parts_and_its_hash_is_answered() -> void:
	var png := SnapshotUpload.encode(_noise(1920, 1080))
	assert_int(png.size()).is_less_equal(SnapshotUpload.MAX_BYTES)
	var sha := await SnapshotUpload.upload(png)
	assert_str(sha).is_equal(_sha256(png))
	assert_int(_sent.size()).is_equal(SnapshotUpload.part_count(png.size()))
	assert_int(_sent.size()).is_less_equal(SnapshotUpload.MAX_PARTS).is_greater(1)
	var upload_id := String(_sent[0]["params"]["upload_id"])
	for index in _sent.size():
		var params: Dictionary = _sent[index]["params"]
		assert_str(String(_sent[index]["method"])).is_equal("review.attach_snapshot")
		assert_str(String(params["upload_id"])).is_equal(upload_id)
		assert_int(int(params["part"])).is_equal(index)
		assert_int(int(params["parts"])).is_equal(_sent.size())
		assert_int(int(_sent[index]["bytes"])).is_less_equal(SnapshotUpload.PART_BYTES)
	assert_bool(_received == png).is_true()


func test_a_picture_over_the_limit_is_refused_without_a_request() -> void:
	var too_big := PackedByteArray()
	too_big.resize(SnapshotUpload.MAX_BYTES + 1)
	var status := []
	var listener := func(text: String) -> void: status.append(text)
	EventBus.status_message.connect(listener)
	var sha := await SnapshotUpload.upload(too_big)
	EventBus.status_message.disconnect(listener)
	assert_str(sha).is_empty()
	assert_int(_sent.size()).is_equal(0)
	assert_str(SnapshotUpload.last_error()).is_not_empty()
	assert_array(status).contains([SnapshotUpload.last_error()])


func test_a_picture_at_the_limit_is_sent_in_its_32_parts() -> void:
	var at_limit := PackedByteArray()
	at_limit.resize(SnapshotUpload.MAX_BYTES)
	var sha := await SnapshotUpload.upload(at_limit)
	assert_str(sha).is_equal(_sha256(at_limit))
	assert_int(_sent.size()).is_equal(30)


func test_an_empty_picture_sends_nothing() -> void:
	assert_str(await SnapshotUpload.upload(PackedByteArray())).is_empty()
	assert_int(_sent.size()).is_equal(0)


func test_a_refused_part_stops_the_upload_and_says_why() -> void:
	_refuse_part = 1
	var sha := await SnapshotUpload.upload(SnapshotUpload.encode(_noise(1280, 720)))
	assert_str(sha).is_empty()
	assert_int(_sent.size()).is_equal(2)
	assert_str(SnapshotUpload.last_error()).is_not_empty()


# --- the capture (mutant 2) -----------------------------------------------------------------------------------------

## Mutant 2 (the snapshot taken before the frame is drawn): the picture is read only after the frame wait, so it is the drawn one, not
## the black one a viewport holds before; the PNG is no wider than 1920 pixels and keeps the aspect ratio.
func test_the_picture_is_read_after_the_frame_is_drawn_and_is_not_uniform() -> void:
	var drawn := _noise(2560, 1440)
	var black := Image.create(2560, 1440, false, Image.FORMAT_RGB8)
	var reads := []
	var source := func(_viewport: Viewport) -> Image:
		reads.append(_drawn)
		return drawn if _drawn else black
	var wait := func() -> void:
		await get_tree().process_frame
		_drawn = true
	SnapshotUpload.use_seams(source, wait, _fake)
	var png := await SnapshotUpload.capture(null)
	assert_array(reads).is_equal([true])
	var image := Image.new()
	assert_int(image.load_png_from_buffer(png)).is_equal(OK)
	assert_bool(_is_uniform(image)).append_failure_message("the picture was read before the frame was drawn").is_false()
	assert_int(image.get_width()).is_equal(1920)
	assert_int(image.get_height()).is_equal(1080)


func test_a_view_without_a_picture_gives_nothing_and_says_why() -> void:
	var wait := func() -> void: await get_tree().process_frame
	SnapshotUpload.use_seams(func(_viewport: Viewport) -> Image: return null, wait, _fake)
	var png := await SnapshotUpload.capture(null)
	assert_int(png.size()).is_equal(0)
	assert_str(SnapshotUpload.last_error()).is_not_empty()


func test_a_narrow_picture_is_kept_at_its_size_as_rgb() -> void:
	var source := Image.create(640, 360, false, Image.FORMAT_RGBA8)
	source.fill(Color(0.2, 0.4, 0.6, 0.5))
	var image := Image.new()
	image.load_png_from_buffer(SnapshotUpload.encode(source))
	assert_int(image.get_width()).is_equal(640)
	assert_int(image.get_format()).is_equal(Image.FORMAT_RGB8)

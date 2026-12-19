extends GdUnitTestSuite
## The left eye's picture for a VR markup (T-239, contract 2, acceptance 3). A headless run draws no frame, so the layered read and the
## desktop mirror are seams: the layer seam answers a different picture for each eye, so a read of the right eye is caught. The PNG is
## at most 1 920 px wide, RGB, within the 15 MiB a topic holds (F160), and a larger one is made again narrower.

var _layers_read: Array[int] = []
var _mirror_reads := 0
var _left: Image
var _right: Image
var _mirror: Image


func before_test() -> void:
	_layers_read.clear()
	_mirror_reads = 0
	_left = _flat(2400, 1350, Color(0.8, 0.2, 0.1))
	_right = _flat(2400, 1350, Color(0.1, 0.2, 0.8))
	_mirror = _flat(1280, 720, Color(0.2, 0.7, 0.3))


static func _flat(width: int, height: int, colour: Color) -> Image:
	var image := Image.create(width, height, false, Image.FORMAT_RGBA8)
	image.fill(colour)
	return image


## Noise: a PNG of it cannot shrink, so it is the largest a picture of that size gives.
static func _noise(width: int, height: int) -> Image:
	return Image.create_from_data(width, height, false, Image.FORMAT_RGB8, Crypto.new().generate_random_bytes(width * height * 3))


func _layer(layer: int) -> Image:
	_layers_read.append(layer)
	return _left if layer == 0 else _right


func _snapshot(layer_source: Callable) -> EyeSnapshot:
	var snapshot := EyeSnapshot.new()
	snapshot.use_seams(layer_source, func() -> Image:
		_mirror_reads += 1
		return _mirror)
	return snapshot


## Contract 2: the picture is layer 0 of the two-layer target, the left eye; the mirror is not read.
func test_the_capture_is_the_left_eyes_layer() -> void:
	var snapshot := _snapshot(_layer)
	var image := snapshot.capture()
	assert_array(_layers_read).contains_exactly([0])
	assert_object(image).is_same(_left)
	assert_bool(snapshot.fell_back()).is_false()
	assert_int(_mirror_reads).is_equal(0)


## Acceptance 3: when the layered read fails (null, or an empty image), the desktop mirror, which shows the left eye, is taken.
func test_a_failed_layered_read_falls_back_to_the_mirror() -> void:
	for failed: Variant in [null, Image.new()]:
		var snapshot := _snapshot(func(_layer_index: int) -> Image: return failed)
		var image := snapshot.capture()
		assert_object(image).is_same(_mirror)
		assert_bool(snapshot.fell_back()).is_true()
	assert_int(_mirror_reads).is_equal(2)


## With neither picture, the capture gives null.
func test_no_picture_at_all_gives_null() -> void:
	var snapshot := EyeSnapshot.new()
	snapshot.use_seams(func(_layer_index: int) -> Image: return null, func() -> Image: return null)
	assert_object(snapshot.capture()).is_null()


## Without seams and without a viewport or a mirror, nothing is read and nothing fails.
func test_without_a_viewport_or_a_mirror_the_capture_is_null() -> void:
	var snapshot := EyeSnapshot.new()
	snapshot.setup(null, null)
	assert_object(snapshot.capture()).is_null()


## Acceptance 3: the PNG decodes to the picture scaled to 1 920 px wide with its aspect kept, as RGB.
func test_the_png_is_the_picture_scaled_to_1920_px_wide() -> void:
	var picture := _noise(2400, 1350)
	var png := EyeSnapshot.encode(picture)
	var decoded := Image.new()
	assert_int(decoded.load_png_from_buffer(png)).is_equal(OK)
	assert_int(decoded.get_width()).is_equal(SnapshotUpload.DEFAULT_MAX_WIDTH)
	assert_int(decoded.get_height()).is_equal(1080)
	assert_int(decoded.get_format()).is_equal(Image.FORMAT_RGB8)
	var expected := picture.duplicate() as Image
	expected.resize(1920, 1080, Image.INTERPOLATE_BILINEAR)
	assert_bool(decoded.get_data() == expected.get_data()).append_failure_message("the PNG is not the picture scaled").is_true()


## A picture narrower than 1 920 px keeps its width.
func test_a_narrow_picture_keeps_its_width() -> void:
	var png := EyeSnapshot.encode(_flat(800, 600, Color.WHITE))
	var decoded := Image.new()
	decoded.load_png_from_buffer(png)
	assert_int(decoded.get_width()).is_equal(800)


## Contract 2: a PNG over the cap is made again narrower until it fits; one that cannot fit at the narrowest width is not made.
func test_a_png_over_the_cap_is_reduced_until_it_fits() -> void:
	var picture := _noise(1920, 1080)
	var whole := EyeSnapshot.encode(picture)
	var limit := whole.size() / 3
	var reduced := EyeSnapshot.encode(picture, SnapshotUpload.DEFAULT_MAX_WIDTH, limit)
	assert_int(reduced.size()).is_greater(0).is_less_equal(limit)
	var decoded := Image.new()
	decoded.load_png_from_buffer(reduced)
	assert_int(decoded.get_width()).is_equal(960)
	assert_int(EyeSnapshot.encode(picture, SnapshotUpload.DEFAULT_MAX_WIDTH, 1000).size()).is_equal(0)


## The default cap is the 15 MiB a topic holds (F160), the upload's own.
func test_the_default_cap_is_the_uploads() -> void:
	var png := EyeSnapshot.encode(_noise(1920, 1080))
	assert_int(png.size()).is_less_equal(SnapshotUpload.MAX_BYTES)
	assert_int(SnapshotUpload.MAX_BYTES).is_equal(15 * 1024 * 1024)

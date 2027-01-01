class_name SnapshotUpload
extends RefCounted
## A review topic's snapshot (T-230, contract 3): [method capture] takes a viewport's picture after its frame is drawn and encodes it as
## a PNG; [method upload] sends the PNG to the backend in parts through `review.attach_snapshot` and answers the SHA-256 the backend
## computed, which a command then names. The VR markups (T-239) send their pictures through the same two calls.
##
## A PNG over [constant MAX_BYTES] is refused here, before anything is sent: the backend holds a snapshot of at most 15 MiB, so that
## `review.snapshot` can answer it within the client's 16 MiB inbound buffer. The refusal's sentence is [method last_error], and it
## goes to the status bar.
##
## The seams (the frame wait, the picture and the request) are a test's: a headless run draws no frame and has no picture.

const METHOD := "review.attach_snapshot"
const PART_BYTES := 512 * 1024
const MAX_PARTS := 32
const MAX_BYTES := 15 * 1024 * 1024
const DEFAULT_MAX_WIDTH := 1920
const _BYTES_PER_MIB := 1024.0 * 1024.0

static var _frame_wait := Callable()
static var _image_source := Callable()
static var _request := Callable()
static var _last_error := ""
static var _serial := 0


## Test seams; an invalid Callable keeps the default of its step. `image_source` is `(viewport) -> Image`, `frame_wait` is a coroutine
## `() -> void`, `request` is `(method, params, blobs) -> IpcEnvelope`.
static func use_seams(image_source: Callable, frame_wait: Callable, request: Callable) -> void:
	_image_source = image_source
	_frame_wait = frame_wait
	_request = request


static func reset_seams() -> void:
	use_seams(Callable(), Callable(), Callable())
	_last_error = ""


## Why the last [method capture] or [method upload] gave nothing, or "".
static func last_error() -> String:
	return _last_error


## Coroutine. The PNG of what `viewport` shows, read after its next frame is drawn and scaled to at most `max_width` pixels wide with its
## aspect ratio kept. Empty when the viewport has no picture.
static func capture(viewport: Viewport, max_width := DEFAULT_MAX_WIDTH) -> PackedByteArray:
	_last_error = ""
	if _frame_wait.is_valid():
		await _frame_wait.call()
	else:
		await RenderingServer.frame_post_draw
	var image: Image = _image_source.call(viewport) if _image_source.is_valid() else (
		viewport.get_texture().get_image() if viewport != null and viewport.get_texture() != null else null)
	if image == null or image.is_empty():
		_last_error = TranslationServer.translate("The view has no picture to take: is the window minimised?")
		return PackedByteArray()
	return encode(image, max_width)


## The PNG of `image`, scaled down to `max_width` when it is wider, as RGB: a view's picture has no meaningful alpha.
static func encode(image: Image, max_width := DEFAULT_MAX_WIDTH) -> PackedByteArray:
	var picture := image.duplicate() as Image
	if picture.has_mipmaps():
		picture.clear_mipmaps()
	if picture.get_format() != Image.FORMAT_RGB8:
		picture.convert(Image.FORMAT_RGB8)
	if max_width > 0 and picture.get_width() > max_width:
		var height := maxi(1, roundi(float(picture.get_height()) * float(max_width) / float(picture.get_width())))
		picture.resize(max_width, height, Image.INTERPOLATE_BILINEAR)
	return picture.save_png_to_buffer()


## How many parts `size` bytes are sent in.
static func part_count(size: int) -> int:
	return maxi(1, ceili(float(size) / float(PART_BYTES)))


## Coroutine. Sends `png` in parts of at most [constant PART_BYTES], in order, and answers the SHA-256 the backend computed; "" when
## the PNG is empty or over [constant MAX_BYTES] (nothing is sent), or when the backend refuses a part ([method last_error] says why).
static func upload(png: PackedByteArray) -> String:
	_last_error = ""
	if png.is_empty():
		_last_error = TranslationServer.translate("There is no snapshot to send.")
		return ""
	if png.size() > MAX_BYTES:
		_last_error = TranslationServer.translate("The snapshot is %s MiB, more than the %s MiB a topic holds, so it was not sent.") % [
			Fmt.number(float(png.size()) / _BYTES_PER_MIB, 1), Fmt.number(float(MAX_BYTES) / _BYTES_PER_MIB, 0)]
		EventBus.status_message.emit(_last_error)
		return ""
	var parts := part_count(png.size())
	_serial += 1
	var upload_id := "snapshot-%d-%d" % [Time.get_ticks_usec(), _serial]
	var answer := ""
	for part in parts:
		var chunk := png.slice(part * PART_BYTES, mini((part + 1) * PART_BYTES, png.size()))
		var envelope := await _send({"upload_id": upload_id, "part": part, "parts": parts}, {"png": chunk})
		if envelope == null or envelope.type != "res":
			_last_error = Messages.of_error(envelope.error) if envelope != null else TranslationServer.translate("The calculation service did not answer.")
			EventBus.status_message.emit(_last_error)
			return ""
		if part == parts - 1:
			var digest: Variant = envelope.result.get("sha256")
			answer = String(digest) if digest != null else ""
	return answer


static func _send(params: Dictionary, blobs: Dictionary) -> IpcEnvelope:
	if _request.is_valid():
		return await _request.call(METHOD, params, blobs)
	return await Backend.request(METHOD, params, Backend.REQUEST_TIMEOUT_SEC, blobs)

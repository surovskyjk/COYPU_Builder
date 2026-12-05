class_name ViewCapture
extends Node
## Answers the backend's `view.capture_requested` event with a PNG of what the app shows (T-146, Part B).
##
## For each request it checks that the window can draw, waits one drawn frame, reads the 3D view's texture (the whole
## window's with `include_ui`), scales it down to `max_width` keeping its aspect ratio, encodes it as RGB PNG and sends
## the PNG in order, in parts of at most [constant PART_BYTES], each one `view.capture_result`. When it cannot capture,
## it sends one failure part instead, which fails the caller at once. It never moves the camera or changes the interface.
##
## The seams (the window's state, the image, the frame wait and the request) are replaced by the tests, since a headless
## run has no real window or image. Without a seam, the image is read from the viewport given to [method setup], and the
## requests go through the [Backend] autoload.

const EVENT_METHOD := "view.capture_requested"
const RESULT_METHOD := "view.capture_result"
const PART_BYTES := 512 * 1024  # one part: the backend's inbound frame limit is 1 MiB, so a part must fit with its header
const MAX_PARTS := 32  # the backend takes at most 32 parts, so at most 16 MiB of PNG
const MAX_PNG_BYTES := MAX_PARTS * PART_BYTES
const DEFAULT_MAX_WIDTH := 1600
const MIN_WIDTH := 320  # the narrowest image: a PNG still over the limit at this width is too large to send
## The status note of a capture the backend received in full (F70): the view, or the window with its interface.
const NOTE_VIEW := "An assistant took a screenshot of the view."
const NOTE_WINDOW := "An assistant took a screenshot of the window."

var png_limit := MAX_PNG_BYTES  # the most PNG bytes sent; at most MAX_PNG_BYTES, and a test lowers it

var _viewport: SubViewport
var _can_draw := Callable()  # () -> bool; a test replaces the window's state
var _image_source := Callable()  # (include_ui: bool) -> Image; a test replaces the image
var _frame_wait := Callable()  # () -> Variant, awaited before the image is read; a test skips the frame
var _send := Callable()  # (method: String, params: Dictionary, blobs: Dictionary) -> IpcEnvelope, awaited


func _ready() -> void:
	Backend.event_received.connect(handle_event)


## The 3D view whose texture is captured, for a capture without `include_ui`.
func setup(viewport: SubViewport) -> void:
	_viewport = viewport


## Test seams. An invalid Callable keeps the default for that step.
func use_seams(image_source: Callable, frame_wait: Callable, send: Callable, can_draw: Callable = Callable()) -> void:
	_image_source = image_source
	_frame_wait = frame_wait
	_send = send
	_can_draw = can_draw


## Answers a `view.capture_requested` event; other events are ignored. Completes once the capture is sent, or
## refused locally (see [method capture]).
func handle_event(envelope: IpcEnvelope) -> void:
	if envelope.type != "evt" or envelope.method != EVENT_METHOD:
		return
	var params := envelope.result
	await capture(
		String(params.get("request_id", "")),
		int(params.get("max_width", DEFAULT_MAX_WIDTH)),
		bool(params.get("include_ui", false)),
	)


## Captures the view and sends it as the request `request_id`. Returns false when the capture fails: at once, with a
## failure part, when the window cannot draw, when there is no image, or when the PNG is over [member png_limit] even
## at [constant MIN_WIDTH]; or at the part the backend refuses. A capture the backend took in full shows its note once.
func capture(request_id: String, max_width: int, include_ui: bool) -> bool:
	if not _window_can_draw():
		return await _refuse(request_id, "minimized")
	await _await_frame()
	var image := _take_image(include_ui)
	if image == null or image.is_empty():
		return await _refuse(request_id, "no_image")
	var png := encode_within(image, max_width, png_limit)
	if png.is_empty():
		return await _refuse(request_id, "too_large")
	var parts := maxi(1, ceili(float(png.size()) / PART_BYTES))
	for part in parts:
		var start := part * PART_BYTES
		var chunk := png.slice(start, mini(start + PART_BYTES, png.size()))
		var params := {"request_id": request_id, "part": part, "parts": parts}
		var reply: IpcEnvelope = await _send_request(RESULT_METHOD, params, {"png": chunk})
		if reply.type != "res":
			return false
	EventBus.status_message.emit(NOTE_WINDOW if include_ui else NOTE_VIEW)
	return true


## The PNG of `image` at `max_width` when it is wider than that, with its aspect ratio kept, or at its own width when it is
## not. The image is converted to RGB (a window grab has no meaningful alpha) and its mipmaps are dropped.
static func encode_png(image: Image, max_width: int) -> PackedByteArray:
	var scaled := image.duplicate() as Image
	if image.get_width() > max_width:
		var height := maxi(1, roundi(float(image.get_height()) * max_width / image.get_width()))
		scaled.resize(max_width, height, Image.INTERPOLATE_LANCZOS)
	if scaled.has_mipmaps():
		scaled.clear_mipmaps()
	if scaled.get_format() != Image.FORMAT_RGB8:
		scaled.convert(Image.FORMAT_RGB8)
	return scaled.save_png_to_buffer()


## The PNG of `image` at `max_width`; when it is over `limit` bytes, at half that width, and so on down to
## [constant MIN_WIDTH]. Returns an empty array when even that PNG is over `limit`.
static func encode_within(image: Image, max_width: int, limit: int) -> PackedByteArray:
	var width := mini(max_width, image.get_width())
	var png := encode_png(image, width)
	while png.size() > limit and width > MIN_WIDTH:
		width = maxi(MIN_WIDTH, floori(width * 0.5))
		png = encode_png(image, width)
	return png if png.size() <= limit else PackedByteArray()


func _refuse(request_id: String, failure: String) -> bool:
	await _send_request(RESULT_METHOD, {"request_id": request_id, "part": 0, "parts": 1, "failure": failure}, {})
	return false


func _window_can_draw() -> bool:
	if _can_draw.is_valid():
		return bool(_can_draw.call())
	return DisplayServer.window_can_draw()


func _await_frame() -> void:
	if _frame_wait.is_valid():
		await _frame_wait.call()
	else:
		await RenderingServer.frame_post_draw


func _take_image(include_ui: bool) -> Image:
	if _image_source.is_valid():
		return _image_source.call(include_ui)
	if include_ui:
		return get_viewport().get_texture().get_image()
	if _viewport == null:
		return null
	return _viewport.get_texture().get_image()


func _send_request(method: String, params: Dictionary, blobs: Dictionary) -> IpcEnvelope:
	if _send.is_valid():
		return await _send.call(method, params, blobs)
	return await Backend.request(method, params, Backend.REQUEST_TIMEOUT_SEC, blobs)

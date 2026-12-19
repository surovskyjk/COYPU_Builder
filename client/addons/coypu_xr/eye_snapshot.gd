class_name EyeSnapshot
extends RefCounted
## The left eye's picture of the current frame, for a VR markup (T-239, contract 2; ADR 0026 §4).
##
## In VR the 3D view's [SubViewport] draws both eyes into one two-layer target, the left eye in layer 0 ([XrMirror]). [method capture]
## reads layer 0 into an [Image] through [method RenderingServer.texture_2d_layer_get]. When that read gives nothing, it takes the
## desktop mirror instead, which shows the left eye: the window's picture, cut to the mirror's rectangle. The read is of the frame last
## drawn, so a markup keeps the picture of the moment its trigger was pulled.
##
## [method encode] makes the PNG a topic keeps: RGB, at most [constant SnapshotUpload.DEFAULT_MAX_WIDTH] pixels wide with its aspect
## kept, and at most [constant SnapshotUpload.MAX_BYTES]. A larger one is made again at half the width, down to [constant MIN_WIDTH].
##
## The seams are a test's, as [ViewCapture]'s are: a headless run draws no frame, so the layer read and the mirror's picture are
## replaced.

## The narrowest picture [method encode] reduces to: a PNG still over the cap at this width is not made.
const MIN_WIDTH := 320
## The left eye's layer of the two-layer target.
const LEFT_EYE := 0

var _viewport: SubViewport
var _mirror: Control
var _layer_source := Callable()
var _mirror_source := Callable()
var _fell_back := false


## The 3D view's viewport, whose layer 0 is the left eye in VR, and the desktop mirror over the 3D view ([XrMirror]); either may be
## null.
func setup(viewport: SubViewport, mirror: Control) -> void:
	_viewport = viewport
	_mirror = mirror


## Test seams; an invalid Callable keeps the default of its step. `layer_source` is `(layer: int) -> Image` (null when the layered read
## fails), `mirror_source` is `() -> Image`.
func use_seams(layer_source: Callable, mirror_source: Callable) -> void:
	_layer_source = layer_source
	_mirror_source = mirror_source


## The left eye's picture of the frame last drawn, or null when neither the layer nor the mirror can be read.
func capture() -> Image:
	_fell_back = false
	var image := _read_layer(LEFT_EYE)
	if image != null and not image.is_empty():
		return image
	_fell_back = true
	image = _read_mirror()
	return image if image != null and not image.is_empty() else null


## Whether the last [method capture] took the mirror's picture.
func fell_back() -> bool:
	return _fell_back


## The PNG of `image` as a topic keeps it: scaled to at most `max_width` pixels wide, RGB, and within `limit` bytes. Empty when even
## [constant MIN_WIDTH] pixels wide is over `limit`.
static func encode(image: Image, max_width := SnapshotUpload.DEFAULT_MAX_WIDTH, limit := SnapshotUpload.MAX_BYTES) -> PackedByteArray:
	var width := mini(max_width, image.get_width())
	var png := SnapshotUpload.encode(image, width)
	while png.size() > limit and width > MIN_WIDTH:
		width = maxi(MIN_WIDTH, floori(width * 0.5))
		png = SnapshotUpload.encode(image, width)
	return png if png.size() <= limit else PackedByteArray()


func _read_layer(layer: int) -> Image:
	if _layer_source.is_valid():
		return _layer_source.call(layer)
	if _viewport == null or not is_instance_valid(_viewport) or _viewport.get_texture() == null:
		return null
	var rid := _viewport.get_texture().get_rid()
	if not rid.is_valid():
		return null
	return RenderingServer.texture_2d_layer_get(rid, layer)


func _read_mirror() -> Image:
	if _mirror_source.is_valid():
		return _mirror_source.call()
	if _mirror == null or not is_instance_valid(_mirror) or not _mirror.is_visible_in_tree():
		return null
	var window := _mirror.get_viewport()
	if window == null or window.get_texture() == null:
		return null
	var whole := window.get_texture().get_image()
	if whole == null or whole.is_empty():
		return null
	var shown := Rect2i(_mirror.get_global_rect()).intersection(Rect2i(Vector2i.ZERO, whole.get_size()))
	if shown.size.x <= 0 or shown.size.y <= 0:
		return null
	return whole.get_region(shown)

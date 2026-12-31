class_name LabelArt
extends RefCounted
## The one small texture every card, leader and dot of the label layer is drawn from (T-275): as they share it, the renderer draws all of
## them in one batch. It is made in code once, antialiased, and holds the plate of a card, the plate of a selected one, a disc with a dark
## rim, and a white pixel for the leaders.

const PLATE := Rect2(0.0, 0.0, 24.0, 24.0)
const PLATE_SELECTED := Rect2(24.0, 0.0, 24.0, 24.0)
const DISC := Rect2(48.0, 0.0, 16.0, 16.0)
const SOLID := Rect2(50.0, 18.0, 4.0, 4.0)
## The part of a plate that does not stretch, on each side.
const PLATE_MARGIN := Vector2(9.0, 9.0)
const SIZE := Vector2i(64, 24)

const _RADIUS := 6.0
static var _PLATE_FILL := CoypuLook.dark(&"surface", 0.9)
static var _PLATE_EDGE := CoypuLook.dark(&"line")
static var _SELECTED_FILL := CoypuLook.dark(&"soft", 0.95)
static var _SELECTED_EDGE := CoypuLook.dark(&"accent")
const _RIM := Color(0.05, 0.06, 0.08, 0.9)

static var _texture: ImageTexture


static func texture() -> ImageTexture:
	if _texture == null:
		_texture = ImageTexture.create_from_image(image())
	return _texture


static func image() -> Image:
	var out := Image.create_empty(SIZE.x, SIZE.y, false, Image.FORMAT_RGBA8)
	out.fill(Color(1.0, 1.0, 1.0, 0.0))
	_plate(out, PLATE, _PLATE_FILL, _PLATE_EDGE, 1.0)
	_plate(out, PLATE_SELECTED, _SELECTED_FILL, _SELECTED_EDGE, 1.5)
	var centre := DISC.get_center()
	for y in range(int(DISC.position.y), int(DISC.end.y)):
		for x in range(int(DISC.position.x), int(DISC.end.x)):
			var d := centre.distance_to(Vector2(x + 0.5, y + 0.5))
			var rim := clampf(7.5 - d, 0.0, 1.0)
			var fill := clampf(5.5 - d, 0.0, 1.0)
			var colour := _RIM.lerp(Color.WHITE, fill)
			colour.a *= rim
			out.set_pixel(x, y, colour)
	out.fill_rect(Rect2i(SOLID.grow(2.0)), Color.WHITE)
	return out


static func _plate(out: Image, region: Rect2, fill: Color, edge: Color, edge_px: float) -> void:
	var half := region.size * 0.5 - Vector2.ONE * 0.5
	for y in int(region.size.y):
		for x in int(region.size.x):
			var p := (Vector2(x + 0.5, y + 0.5) - region.size * 0.5).abs() - half + Vector2.ONE * _RADIUS
			var d := Vector2(maxf(p.x, 0.0), maxf(p.y, 0.0)).length() + minf(maxf(p.x, p.y), 0.0) - _RADIUS  # below 0 inside
			var inside := clampf(0.5 - d, 0.0, 1.0)
			var border := clampf(d + edge_px + 0.5, 0.0, 1.0)
			var colour := fill.blend(Color(edge, edge.a * border))
			colour.a *= inside
			out.set_pixel(int(region.position.x) + x, int(region.position.y) + y, colour)

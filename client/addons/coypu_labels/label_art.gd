class_name LabelArt
extends RefCounted
## The one small texture every card, leader and dot of the label layer is drawn from (T-275): as they share it, the renderer draws all of
## them in one batch. It is made in code once for a set of colours, antialiased, and holds the plate of a card, the plate of a selected one, a
## disc that takes a colour, and the leader with its dot (T-353).

const PLATE := Rect2(0.0, 0.0, 16.0, 16.0)
const PLATE_SELECTED := Rect2(16.0, 0.0, 16.0, 16.0)
const DISC := Rect2(32.0, 0.0, 16.0, 16.0)
const DOT := Rect2(48.0, 0.0, 16.0, 16.0)
## Across the leader; all its rows are the same. The plates and it keep a row clear of their neighbours.
const LINE := Rect2(64.0, 4.0, 8.0, 8.0)
## The part of a plate that does not stretch, on each side.
const PLATE_MARGIN := Vector2(6.0, 6.0)
const SIZE := Vector2i(72, 16)

const _RADIUS := 3.0
const _RIM := Color(0.05, 0.06, 0.08, 0.9)
## The leader shows on light ballast by its ink and on the dark background by its casing.
static var INK := CoypuLook.light(&"ink")
static var CASING := CoypuLook.light(&"surface", 0.85)

static var _made := {}


static func texture(fill: Color, edge: Color, accent: Color) -> ImageTexture:
	var key := [fill, edge, accent]
	if not _made.has(key):
		_made[key] = ImageTexture.create_from_image(image(fill, edge, accent))
	return _made[key]


static func image(fill: Color, edge: Color, accent: Color) -> Image:
	var out := Image.create_empty(SIZE.x, SIZE.y, false, Image.FORMAT_RGBA8)
	out.fill(Color(1.0, 1.0, 1.0, 0.0))
	_plate(out, PLATE, fill, edge, 1.0)
	_plate(out, PLATE_SELECTED, fill, accent, 2.0)
	for y in 16:
		for x in 16:
			var d := Vector2(x + 0.5, y + 0.5).distance_to(Vector2(8.0, 8.0))
			_ring(out, Vector2i(DISC.position) + Vector2i(x, y), d, Color.WHITE, _RIM, 5.5, 7.5)
			_ring(out, Vector2i(DOT.position) + Vector2i(x, y), d, INK, CASING, 5.0, 7.5)
	for x in 8:
		for y in SIZE.y:
			_ring(out, Vector2i(int(LINE.position.x) + x, y), absf(x + 0.5 - 4.0), INK, CASING, 0.8, 2.0)
	return out


## A pixel `d` from the middle: `inner` up to the radius `r`, `outer` up to `rim`.
static func _ring(out: Image, at: Vector2i, d: float, inner: Color, outer: Color, r: float, rim: float) -> void:
	var colour := outer.lerp(inner, clampf(r + 0.5 - d, 0.0, 1.0))
	colour.a *= clampf(rim + 0.5 - d, 0.0, 1.0)
	out.set_pixelv(at, colour)


static func _plate(out: Image, region: Rect2, fill: Color, edge: Color, edge_px: float) -> void:
	var half := region.size * 0.5 - Vector2.ONE
	for y in int(region.size.y):
		for x in int(region.size.x):
			var p := (Vector2(x + 0.5, y + 0.5) - region.size * 0.5).abs() - half + Vector2.ONE * _RADIUS
			var d := Vector2(maxf(p.x, 0.0), maxf(p.y, 0.0)).length() + minf(maxf(p.x, p.y), 0.0) - _RADIUS  # below 0 inside
			var inside := clampf(0.5 - d, 0.0, 1.0)
			var border := clampf(d + edge_px + 0.5, 0.0, 1.0)
			var colour := fill.blend(Color(edge, edge.a * border))
			colour.a *= inside
			out.set_pixel(int(region.position.x) + x, int(region.position.y) + y, colour)

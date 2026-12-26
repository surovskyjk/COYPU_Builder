class_name TourRing
extends Control
## The ring round what a step points at, and the light shade over the rest of the window (T-323). It takes no pointer and no key, so the
## window under it stays usable.

const SHADE := Color(0.0, 0.0, 0.0, 0.16)
const COLOUR := Color(1.0, 0.62, 0.12)
const EDGE := Color(0.0, 0.0, 0.0, 0.55)
const GROW_PX := 5.0
const WIDTH_PX := 3

var _rect := Rect2()
var _shaded := true


func _init(shaded := true) -> void:
	name = "TourRing"
	_shaded = shaded
	top_level = true
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	focus_mode = Control.FOCUS_NONE


## Points at `rect` in the window's pixels; an empty one shows nothing.
func point_at(rect: Rect2, window: Vector2) -> void:
	if rect == _rect and window == size:
		return
	_rect = rect
	position = Vector2.ZERO
	size = window
	queue_redraw()


func pointed_at() -> Rect2:
	return _rect


func _draw() -> void:
	if not _rect.has_area():
		return
	var ring := _rect.grow(GROW_PX).intersection(Rect2(Vector2.ZERO, size).grow(-1.0))
	if _shaded:
		draw_rect(Rect2(0.0, 0.0, size.x, ring.position.y), SHADE)
		draw_rect(Rect2(0.0, ring.end.y, size.x, size.y - ring.end.y), SHADE)
		draw_rect(Rect2(0.0, ring.position.y, ring.position.x, ring.size.y), SHADE)
		draw_rect(Rect2(ring.end.x, ring.position.y, size.x - ring.end.x, ring.size.y), SHADE)
	for layer: Array in [[ring.grow(1.0), EDGE, WIDTH_PX + 2], [ring, COLOUR, WIDTH_PX]]:
		var box := StyleBoxFlat.new()
		box.draw_center = false
		box.border_color = layer[1]
		box.set_border_width_all(layer[2])
		box.set_corner_radius_all(6)
		draw_style_box(box, layer[0])

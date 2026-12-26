class_name MapButton
extends Button
## A button of the map with a drawn sign (T-328), sharp at the size of the desktop's card and of the panel in VR.

const PLUS := &"plus"
const MINUS := &"minus"
const FOLLOW := &"follow"
const TURNING := &"turning"
const NORTH := &"north"
const HIDE := &"hide"
const CHOOSE := &"choose"
const MAP := &"map"

var glyph := PLUS:
	set(value):
		glyph = value
		queue_redraw()


static func create(button_name: String, drawn: StringName, tip: String, action: Callable) -> MapButton:
	var made := MapButton.new()
	made.name = button_name
	made.glyph = drawn
	made.tooltip_text = tip
	made.accessibility_name = tip
	made.pressed.connect(action)
	return made


## Puts the button on a plate of its own, for one that lies on a map in the colours `paint` ([method NavMap.colours]).
func set_plate(paint: Dictionary, radius_px: int) -> void:
	for state: StringName in [&"normal", &"hover", &"pressed"]:
		var plate := StyleBoxFlat.new()
		plate.bg_color = paint["plate"]
		plate.set_corner_radius_all(radius_px)
		plate.set_border_width_all(1)
		plate.border_color = Color(paint["ink"], 0.2)
		if state != &"normal":
			plate.bg_color = (paint["plate"] as Color).lerp(Color(NavMap.USER, 1.0), 0.25 if state == &"hover" else 0.45)
		add_theme_stylebox_override(state, plate)
	for state: StringName in [&"font_color", &"font_hover_color", &"font_pressed_color"]:
		add_theme_color_override(state, paint["ink"])
	queue_redraw()


func _draw() -> void:
	var ink := get_theme_color(&"font_disabled_color" if disabled else &"font_pressed_color" if is_pressed() else &"font_color")
	var middle := size * 0.5
	var r := minf(size.x, size.y) * 0.26
	var wide := maxf(r * 0.24, 1.5)
	match glyph:
		PLUS, MINUS:
			draw_line(middle - Vector2(r, 0.0), middle + Vector2(r, 0.0), ink, wide, true)
			if glyph == PLUS:
				draw_line(middle - Vector2(0.0, r), middle + Vector2(0.0, r), ink, wide, true)
		HIDE:
			draw_line(middle - Vector2(r, r) * 0.8, middle + Vector2(r, r) * 0.8, ink, wide, true)
			draw_line(middle - Vector2(r, -r) * 0.8, middle + Vector2(r, -r) * 0.8, ink, wide, true)
		FOLLOW:
			draw_arc(middle, r * 0.72, 0.0, TAU, 32, ink, wide, true)
			for way: Vector2 in [Vector2.UP, Vector2.DOWN, Vector2.LEFT, Vector2.RIGHT]:
				draw_line(middle + way * r * 0.72, middle + way * r * 1.25, ink, wide, true)
			draw_circle(middle, r * 0.22, ink, true, -1.0, true)
		NORTH:
			_arrow(middle + Vector2(0.0, -r * 1.15), r, ink, wide)
			_letter(middle + Vector2(0.0, r * 0.72), r * 1.5, ink)
		TURNING:
			draw_arc(middle, r, -PI * 0.25, PI * 1.25, 32, ink, wide, true)
			_arrow(middle + Vector2(0.0, -r * 0.95), r, ink, wide)
		CHOOSE:
			for row in 3:
				var y := middle.y + (row - 1) * r * 0.85
				draw_circle(Vector2(middle.x - r * 0.95, y), wide * 0.8, ink, true, -1.0, true)
				draw_line(Vector2(middle.x - r * 0.45, y), Vector2(middle.x + r * 1.1, y), ink, wide, true)
		MAP:
			var half := Vector2(r * 1.25, r * 0.85)
			var fold := r * 0.3
			var top := PackedVector2Array([middle + Vector2(-half.x, -half.y), middle + Vector2(-half.x / 3.0, -half.y + fold),
				middle + Vector2(half.x / 3.0, -half.y), middle + Vector2(half.x, -half.y + fold)])
			var shape := top.duplicate()
			for index in [3, 2, 1, 0]:
				shape.append(top[index] + Vector2(0.0, half.y * 2.0 - fold))
			shape.append(top[0])
			draw_polyline(shape, ink, wide, true)
			for index in [1, 2]:
				draw_line(top[index], top[index] + Vector2(0.0, half.y * 2.0 - fold), ink, wide * 0.8, true)


func _arrow(tip: Vector2, r: float, ink: Color, wide: float) -> void:
	draw_polyline(PackedVector2Array([tip + Vector2(-r * 0.45, r * 0.5), tip, tip + Vector2(r * 0.45, r * 0.5)]), ink, wide, true)
	draw_line(tip, tip + Vector2(0.0, r), ink, wide, true)


func _letter(centre: Vector2, high: float, ink: Color) -> void:
	var font := get_theme_default_font()
	var pixels := int(high)
	var letter := TranslationServer.translate("N", "north on the map")
	var box := font.get_string_size(letter, HORIZONTAL_ALIGNMENT_LEFT, -1, pixels)
	draw_string(font, centre + Vector2(-box.x * 0.5, font.get_ascent(pixels) - box.y * 0.5), letter, HORIZONTAL_ALIGNMENT_LEFT, -1, pixels, ink)

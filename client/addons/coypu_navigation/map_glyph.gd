class_name MapGlyph
extends Control
## The drawn sign of a button of the map (T-328), sharp at any size: [MapButton]'s on the desktop, and on the panel's own buttons in VR. It
## takes its parent button's colours and lets the pointer through.

var glyph := MapButton.PLUS:
	set(value):
		glyph = value
		queue_redraw()


func _init() -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE


func _ready() -> void:
	var button := get_parent() as Button
	if button != null:
		button.draw.connect(queue_redraw)


func _draw() -> void:
	var button := get_parent() as Button
	if button == null:
		return
	var state := &"font_disabled_color" if button.disabled else &"font_pressed_color" if button.is_pressed() else &"font_color"
	var ink := button.get_theme_color(state)
	var middle := size * 0.5
	var r := minf(size.x, size.y) * 0.26
	var wide := maxf(r * 0.24, 1.5)
	match glyph:
		MapButton.PLUS, MapButton.MINUS:
			draw_line(middle - Vector2(r, 0.0), middle + Vector2(r, 0.0), ink, wide, true)
			if glyph == MapButton.PLUS:
				draw_line(middle - Vector2(0.0, r), middle + Vector2(0.0, r), ink, wide, true)
		MapButton.HIDE:
			draw_line(middle - Vector2(r, r) * 0.8, middle + Vector2(r, r) * 0.8, ink, wide, true)
			draw_line(middle - Vector2(r, -r) * 0.8, middle + Vector2(r, -r) * 0.8, ink, wide, true)
		MapButton.FOLLOW:
			draw_arc(middle, r * 0.72, 0.0, TAU, 32, ink, wide, true)
			for way: Vector2 in [Vector2.UP, Vector2.DOWN, Vector2.LEFT, Vector2.RIGHT]:
				draw_line(middle + way * r * 0.72, middle + way * r * 1.25, ink, wide, true)
			draw_circle(middle, r * 0.22, ink, true, -1.0, true)
		MapButton.NORTH:
			_arrow(middle + Vector2(0.0, -r * 1.15), r, ink, wide)
			_letter(middle + Vector2(0.0, r * 0.72), r * 1.5, ink)
		MapButton.TURNING:
			draw_arc(middle, r, -PI * 0.25, PI * 1.25, 32, ink, wide, true)
			_arrow(middle + Vector2(0.0, -r * 0.95), r, ink, wide)
		MapButton.CHOOSE:
			for row in 3:
				var y := middle.y + (row - 1) * r * 0.85
				draw_circle(Vector2(middle.x - r * 0.95, y), wide * 0.8, ink, true, -1.0, true)
				draw_line(Vector2(middle.x - r * 0.45, y), Vector2(middle.x + r * 1.1, y), ink, wide, true)
		MapButton.MORE:
			for column in 3:
				draw_circle(middle + Vector2((column - 1) * r * 0.95, 0.0), wide * 0.85, ink, true, -1.0, true)
		MapButton.PIN:
			draw_polyline(PackedVector2Array([middle + Vector2(-r * 0.5, -r * 1.1), middle + Vector2(-r * 0.5, -r * 0.1), middle + Vector2(-r * 0.9, r * 0.4),
				middle + Vector2(r * 0.9, r * 0.4), middle + Vector2(r * 0.5, -r * 0.1), middle + Vector2(r * 0.5, -r * 1.1)]), ink, wide, true)
			draw_line(middle + Vector2(-r * 0.75, -r * 1.1), middle + Vector2(r * 0.75, -r * 1.1), ink, wide, true)
			draw_line(middle + Vector2(0.0, r * 0.4), middle + Vector2(0.0, r * 1.25), ink, wide, true)
		MapButton.MAP:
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

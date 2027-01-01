class_name MapButton
extends Button
## A button of the map's card with a drawn sign ([MapGlyph]) (T-328).

const PLUS := &"plus"
const MINUS := &"minus"
const FOLLOW := &"follow"
const TURNING := &"turning"
const NORTH := &"north"
const HIDE := &"hide"
const CHOOSE := &"choose"
const MAP := &"map"
const MORE := &"more"
const PIN := &"pin"

var glyph := PLUS:
	set(value):
		glyph = value
		_sign.glyph = value

var _sign := MapGlyph.new()


func _init() -> void:
	_sign.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(_sign, false, Node.INTERNAL_MODE_FRONT)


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

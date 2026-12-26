class_name XrButtonGlyph
extends Control
## A controller seen from above with one of its buttons lit (T-325, contract 2): the same button, in the same colour, that is lit on the
## controller in the hand. The buttons lie as [constant XrHandModel.PLACES] has them, mirrored for the left hand.

const SIZE_PX := Vector2(150, 150)
const HEAD_AT := Vector2(75, 64)
const HEAD_R := 46.0
const PX_PER_M := 1700.0
const LETTER_PX := 20

var _control: StringName = &""
var _side := XrInput.RIGHT


func _init() -> void:
	name = "Glyph"
	custom_minimum_size = SIZE_PX
	size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	mouse_filter = Control.MOUSE_FILTER_IGNORE


## Lights `control` (one of [XrActions]' CONTROLS, or empty for none) on the controller `side`.
func set_button(control: StringName, side: StringName) -> void:
	if control == _control and side == _side:
		return
	_control = control
	_side = side
	queue_redraw()


func control() -> StringName:
	return _control


func side() -> StringName:
	return _side


func _draw() -> void:
	var mirror := -1.0 if _side == XrInput.LEFT else 1.0
	draw_rect(Rect2(HEAD_AT.x - 20.0, HEAD_AT.y + 34.0, 40.0, 50.0), XrPanelStyle.NORMAL)
	draw_rect(Rect2(HEAD_AT.x - 24.0, HEAD_AT.y - HEAD_R - 14.0, 48.0, 20.0), _colour(XrActions.TRIGGER))
	draw_circle(HEAD_AT, HEAD_R, XrPanelStyle.NORMAL)
	draw_arc(HEAD_AT, HEAD_R, 0.0, TAU, 48, XrPanelStyle.DIM, 3.0)
	draw_rect(Rect2(HEAD_AT.x - mirror * 28.0 - 7.0, HEAD_AT.y + 44.0, 14.0, 32.0), _colour(XrActions.GRIP))
	for part: Array in [[XrActions.STICK, 15.0], [XrActions.LOWER, 12.0], [XrActions.UPPER, 12.0], [XrActions.MENU, 6.0]]:
		var at: Vector3 = XrHandModel.PLACES[part[0]]
		var here := HEAD_AT + Vector2(at.x * mirror, at.z + 0.010) * PX_PER_M
		draw_circle(here, part[1], _colour(part[0]))
		if part[0] == XrActions.LOWER or part[0] == XrActions.UPPER:
			var letter := XrActions.control_name(part[0], _side)
			var font := get_theme_default_font()
			var wide := font.get_string_size(letter, HORIZONTAL_ALIGNMENT_LEFT, -1, LETTER_PX)
			draw_string(font, here + Vector2(-wide.x * 0.5, LETTER_PX * 0.36), letter, HORIZONTAL_ALIGNMENT_LEFT, -1, LETTER_PX, XrPanelStyle.DARK)


func _colour(part: StringName) -> Color:
	return XrPanelStyle.HIGHLIGHT if part == _control else XrPanelStyle.DIM.darkened(0.25)

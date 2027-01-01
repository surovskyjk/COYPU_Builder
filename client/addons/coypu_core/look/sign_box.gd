@tool
class_name SignBox
extends StyleBox
## The ground of a label whose colour says a state (T-354): it draws the state's sign before the first line, so that the colour never stands
## alone. An empty label has to be hidden ([method ThemeText.say]), since a sign never stands without words.

const SIGN_PX := 14
const GAP_PX := 6

var _sign: Texture2D
var _colour := Color.BLACK
var _down := 0.0


## `line_px` is the height of a line of the label's text, in whose middle the sign stands.
func _init(sign_name: StringName = &"", colour := Color.BLACK, line_px := 0.0) -> void:
	_sign = CoypuLook.sign_of(sign_name)
	_colour = colour
	_down = maxf(0.0, (line_px - SIGN_PX) * 0.5)
	content_margin_left = SIGN_PX + GAP_PX
	content_margin_right = 0.0
	content_margin_top = 0.0
	content_margin_bottom = 0.0


func _draw(item: RID, rect: Rect2) -> void:
	if _sign != null:
		RenderingServer.canvas_item_add_texture_rect(item, Rect2(rect.position + Vector2(0.0, _down), Vector2.ONE * SIGN_PX), _sign.get_rid(),
			false, _colour)

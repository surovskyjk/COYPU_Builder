class_name XrPanelStyle
extends RefCounted
## How the panel in VR looks, and how large things on it must be (T-313, contract 4): the sizes in pixels, the states of a button, and the
## angles they give at the panel's distance.
##
## The panel is [constant PANEL_M] wide at [constant READ_M] from the eyes, and grows with its distance when it stands in the room, so a
## pixel always covers the same angle ([method degrees]). A target is at least [constant TARGET_DEG] wide and high, a text at least
## [constant TEXT_DEG] high.

const SIZE_PX := Vector2i(1024, 768)
## The panel on the wrist, in metres, and the distance it is read from.
const PANEL_M := Vector2(0.32, 0.24)
const READ_M := 0.5
const TARGET_DEG := CoypuTokens.VR_TARGET_DEG
## A note may be as small as this; every other text is at least [constant FULL_TEXT_DEG] (T-355).
const TEXT_DEG := CoypuTokens.VR_NOTE_DEG
const FULL_TEXT_DEG := CoypuTokens.VR_TEXT_DEG
const FONT_PX := 34
const NOTE_PX := 29
const TITLE_PX := 46
const BUTTON_PX := Vector2(132, 76)
const MARGIN_PX := 18
const GAP_PX := 10
static var BACKGROUND := CoypuLook.dark(&"ground")
static var NORMAL := CoypuLook.dark(&"hover")
static var HOVER := CoypuLook.dark(&"soft")
static var PRESSED := CoypuLook.dark(&"accent")
static var HIGHLIGHT := CoypuLook.dark(&"accent")
static var DISABLED := CoypuLook.dark(&"sunken")
static var TEXT := CoypuLook.dark(&"ink")
static var DIM := CoypuLook.dark(&"ink_soft")
static var WARNING := CoypuLook.dark(&"warning")
static var FILL := CoypuLook.dark(&"fill")
static var ON_FILL := CoypuLook.dark(&"on_fill")
static var DARK := CoypuLook.dark(&"ground")


## The angle, in degrees, that `pixels` of the panel cover for the eye, at any distance the panel stands at.
static func degrees(pixels: float) -> float:
	return rad_to_deg(2.0 * atan(pixels / SIZE_PX.x * PANEL_M.x * 0.5 / READ_M))


## The theme of everything on the panel: the button's states as plain blocks of colour, read at a glance.
static func theme() -> Theme:
	var made := Theme.new()
	made.default_font = CoypuLook.font()
	made.default_font_size = FONT_PX
	made.set_stylebox(&"normal", &"Button", block(NORMAL))
	made.set_stylebox(&"hover", &"Button", block(NORMAL, TEXT, 3))
	made.set_stylebox(&"pressed", &"Button", block(PRESSED))
	made.set_stylebox(&"hover_pressed", &"Button", block(PRESSED))
	made.set_stylebox(&"disabled", &"Button", block(DISABLED))
	made.set_stylebox(&"focus", &"Button", StyleBoxEmpty.new())
	made.set_color(&"font_color", &"Button", TEXT)
	made.set_color(&"font_hover_color", &"Button", TEXT)
	made.set_color(&"font_pressed_color", &"Button", DARK)
	made.set_color(&"font_hover_pressed_color", &"Button", DARK)
	made.set_color(&"font_disabled_color", &"Button", DIM)
	return made


static func block(fill: Color, border := Color.TRANSPARENT, border_px := 0) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = fill
	box.border_color = border
	box.set_border_width_all(border_px)
	box.set_corner_radius_all(10)
	box.set_content_margin_all(8)
	return box


## Marks `button` as the choice in use, or as one that is not.
static func mark(button: Button, chosen: bool) -> void:
	if button.has_meta(&"chosen") and bool(button.get_meta(&"chosen")) == chosen:
		return
	button.set_meta(&"chosen", chosen)
	if chosen:
		button.add_theme_stylebox_override(&"normal", block(HOVER, HIGHLIGHT, 4))
		button.add_theme_stylebox_override(&"hover", block(HOVER, TEXT, 4))
	else:
		button.remove_theme_stylebox_override(&"normal")
		button.remove_theme_stylebox_override(&"hover")


## Makes `button` the main one of its page: filled, one on a page.
static func main(button: Button) -> void:
	button.add_theme_stylebox_override(&"normal", block(FILL))
	button.add_theme_stylebox_override(&"hover", block(FILL, TEXT, 3))
	button.add_theme_color_override(&"font_color", ON_FILL)
	button.add_theme_color_override(&"font_hover_color", ON_FILL)
	button.add_theme_font_override(&"font", CoypuLook.font(true))


## A button of the panel. A tooltip on it is the reason it is disabled, which the panel's status line shows: the engine's own tooltip
## would open a window that a headset cannot see.
class PanelButton extends Button:
	func _get_tooltip(_at: Vector2) -> String:
		return ""

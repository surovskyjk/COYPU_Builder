class_name XrRibbonGroup
extends HBoxContainer
## "Enter VR" and "Leave VR" in the View group of the Home tab (T-237), added through [method Ribbon.add_group]. One of the two shows at a
## time: Enter VR on the desktop, Leave VR in VR. Enter VR is disabled while VR cannot be entered, and its tooltip then says why
## ([method XrSession.reason_text]). The group owns no behaviour: it calls the session.
##
## The buttons show their icon alone, with the name first in the tooltip, in both ribbon styles, and their side margins are narrower
## than a ribbon button's: the Home tab of the Engineering ribbon has room for no more at 1280 px.

const ICON_DIR := "res://addons/coypu_xr/assets/icons/"
const ICON_PX := 18
## The side margin of the icon-only buttons, in pixels, instead of the theme's.
const SIDE_MARGIN_PX := 5
const STYLES: Array[StringName] = [&"normal", &"hover", &"pressed", &"hover_pressed", &"disabled", &"focus"]

var _session: XrSession
var _enter := Button.new()
var _leave := Button.new()
var _compact := false
var _narrow_pending := false


func _init() -> void:
	name = "Vr"
	add_theme_constant_override(&"separation", 2)
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	for button: Button in [_enter, _leave]:
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.add_theme_constant_override(&"icon_max_width", ICON_PX)
		add_child(button)
	_enter.name = "EnterVr"
	_enter.icon = _icon("vr_enter")
	_leave.name = "LeaveVr"
	_leave.icon = _icon("vr_leave")
	_enter.pressed.connect(_on_enter)
	_leave.pressed.connect(_on_leave)


## Binds the group to `session` and follows its state.
func setup(session: XrSession) -> void:
	_session = session
	session.availability_changed.connect(refresh)
	session.entered.connect(refresh)
	session.left.connect(refresh)
	refresh()


func enter_button() -> Button:
	return _enter


func leave_button() -> Button:
	return _leave


## The ribbon's compact style (Sandbox). The buttons are icons in both styles, so it changes nothing they show.
func set_compact(compact: bool) -> void:
	_compact = compact
	refresh()


func is_compact() -> bool:
	return _compact


## Shows the state of the session: which button, whether Enter VR is enabled, and the tooltips.
func refresh() -> void:
	var in_vr := _session != null and _session.is_in_vr()
	var reason := _session.unavailable_reason() if _session != null else XrSession.NOT_VR_MODE
	_enter.visible = not in_vr
	_leave.visible = in_vr
	_enter.disabled = not reason.is_empty()
	_enter.text = ""
	_leave.text = ""
	var enter_tip := tr("Show the 3D view in the headset, with the controllers and the comfort settings.")
	_enter.tooltip_text = tr("%s\n%s") % [tr("Enter VR"), enter_tip if reason.is_empty() else XrSession.reason_text(reason)]
	_leave.tooltip_text = tr("%s\n%s") % [tr("Leave VR"), tr("Return the 3D view to the desktop camera and look.")]


## The group hears of a theme change before its buttons have entered the tree with it, so the styles are read a moment later.
func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED and not _narrow_pending:
		_narrow_pending = true
		_narrow.call_deferred()


## Gives each button the ribbon button's styles with narrower side margins.
func _narrow() -> void:
	_narrow_pending = false
	if not is_inside_tree():
		return
	for button: Button in [_enter, _leave]:
		for style in STYLES:
			button.remove_theme_stylebox_override(style)
			var box := button.get_theme_stylebox(style)
			if box == null:
				continue
			var narrow := box.duplicate() as StyleBox
			narrow.content_margin_left = minf(box.content_margin_left, SIDE_MARGIN_PX)
			narrow.content_margin_right = minf(box.content_margin_right, SIDE_MARGIN_PX)
			button.add_theme_stylebox_override(style, narrow)


func _on_enter() -> void:
	if _session != null:
		_session.enter()


func _on_leave() -> void:
	if _session != null:
		_session.leave()


static func _icon(icon_name: String) -> Texture2D:
	var path := ICON_DIR + icon_name + ".svg"
	return load(path) as Texture2D if ResourceLoader.exists(path) else null

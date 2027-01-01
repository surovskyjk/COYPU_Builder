class_name XrRibbonGroup
extends HBoxContainer
## "Enter VR" and "Leave VR" at the right end of every tab of the ribbon (T-237, T-347). One of the two shows at a time: Enter VR on the
## desktop, Leave VR in VR. The app gives Enter VR a starter ([method set_starter], T-313), which can start VR from any state or say what is
## missing, so the button is always enabled. Without one it is disabled while VR cannot be entered, and its tooltip says why
## ([method XrSession.reason_text]). The group owns no behaviour: it calls the session or the starter.
##
## T-324: *Connect a headset…* stands in the menu Help ▾; its button here calls the opener ([method set_helper]).

const ICON_DIR := "res://addons/coypu_xr/assets/icons/"

var _session: XrSession
var _enter := Button.new()
var _leave := Button.new()
var _connect := Button.new()
var _starter := Callable()
var _narrow := false


func _init() -> void:
	name = "Vr"
	for button: Button in [_enter, _leave, _connect]:
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		add_child(button)
	_enter.name = "EnterVr"
	_enter.icon = _icon("vr_enter")
	_leave.name = "LeaveVr"
	_leave.icon = _icon("vr_leave")
	_connect.name = "ConnectHeadset"
	_connect.icon = _icon("vr_connect")
	_connect.visible = false
	_enter.pressed.connect(_on_enter)
	_leave.pressed.connect(_on_leave)


## Binds the group to `session` and follows its state.
func setup(session: XrSession) -> void:
	_session = session
	session.availability_changed.connect(refresh)
	session.entered.connect(refresh)
	session.left.connect(refresh)
	refresh()


## What Enter VR calls instead of the session ([method XrDesktop.request_enter]).
func set_starter(starter: Callable) -> void:
	_starter = starter
	refresh()


## Shows *Connect a headset…*, which calls `opener`.
func set_helper(opener: Callable) -> void:
	_connect.pressed.connect(opener)
	_connect.visible = true
	refresh()


func connect_button() -> Button:
	return _connect


func enter_button() -> Button:
	return _enter


func leave_button() -> Button:
	return _leave


## The buttons by the ids of [RibbonRows].
func ribbon_controls() -> Dictionary:
	return {&"vr.enter": _enter, &"vr.leave": _leave, &"vr.connect": _connect}


## The short name, where the row is full.
func set_narrow(narrow: bool) -> void:
	if _narrow != narrow:
		_narrow = narrow
		refresh()


## Shows the state of the session: which button, whether Enter VR is enabled, and the tooltips.
func refresh() -> void:
	var in_vr := _session != null and _session.is_in_vr()
	var reason := _session.unavailable_reason() if _session != null else XrSession.NOT_VR_MODE
	_enter.visible = not in_vr
	_leave.visible = in_vr
	_enter.disabled = not reason.is_empty() and not _starter.is_valid()
	_enter.text = tr("VR…") if _narrow else tr("Enter VR…")
	_leave.text = tr("Leave VR")
	var enter_tip := tr("Show the 3D view in the headset, with the controllers and the comfort settings.")
	_enter.tooltip_text = tr("%s\n%s") % [tr("Enter VR"), enter_tip if not _enter.disabled else XrSession.reason_text(reason)]
	_leave.tooltip_text = tr("%s\n%s") % [tr("Leave VR"), tr("Return the 3D view to the desktop camera and look.")]
	_connect.tooltip_text = tr("%s\n%s") % [tr("Connect a headset…"), tr("Leads you from the headset in its box to VR, tests the connection, and finds the fault when VR does not start.")]


func _on_enter() -> void:
	if _starter.is_valid():
		_starter.call()
	elif _session != null:
		_session.enter()


func _on_leave() -> void:
	if _session != null:
		_session.leave()


static func _icon(icon_name: String) -> Texture2D:
	var path := ICON_DIR + icon_name + ".svg"
	return load(path) as Texture2D if ResourceLoader.exists(path) else null

class_name XrDesktop
extends Node
## VR from the desktop's side (T-313, contract 7): Enter VR works from any start. In VR mode with a headset ready it enters; otherwise it
## says what is missing and what to do; and from a normal start it offers to start the app again in VR mode, with the same project and
## view, after the usual question about unsaved changes. The app started so enters VR by itself once the headset is ready.
##
## While in VR, and while it waits for the headset, a bar stands over the 3D view: Recentre and Leave VR, or Cancel. It also waits when the
## runtime ended VR, with the headset taken off or asleep, and VR goes on by itself where it was. A session that is gone for good, or one
## that has not come for [constant OFFER_RESTART_S], gets Restart in VR mode beside the wait.
##
## When the VR software itself ends (T-326), it ends this process some seconds later. So the app starts again at once as a normal desktop app
## with the same project, view and unsaved work, and this one goes: `hand_over`.
##
## What it needs of the scene comes through [method setup] as Callables, so the tests give their own.

const WAIT_FOR_SCENE_S := 90.0
const DIALOG_W := 560
const OFFER_RESTART_S := 30.0

var _session: XrSession
var _hooks := {}
var _dialog := ConfirmationDialog.new()
var _bar := PanelContainer.new()
var _bar_text := Label.new()
var _recentre := Button.new()
var _leave := Button.new()
var _cancel := Button.new()
var _restart := Button.new()
var _connect := Button.new()
var _helper := Callable()
var _find_out: Button  # the dialog's Connect a headset…
var _view: Control
var _waiting := false
var _waited_s := 0.0
var _resume := {}
var _scene_left_s := 0.0
var _enters := true  # whether VR begins once the view is back
var _handing_over := false


## `view` is the 3D view's container, which the bar stands over (null in a test). `hooks`:
## - `confirm_close`: a coroutine, the question about unsaved changes; false keeps the app open;
## - `project_path`: the project's file, or "";
## - `view_state` and `show_view`: the view as a Dictionary, and showing one ([XrRestart]);
## - `ready`: whether the project is shown;
## - `restart`: starts the app again with the arguments given, and quits this one;
## - `hand_over`: a coroutine, has the unsaved work kept, starts the app with the arguments given, and quits this one, asking nothing.
func setup(session: XrSession, view: Control, hooks: Dictionary) -> void:
	_session = session
	_hooks = hooks
	_view = view
	name = "XrDesktop"
	_dialog.name = "VrDialog"
	_dialog.exclusive = true
	_dialog.dialog_autowrap = true
	_dialog.get_label().custom_minimum_size = Vector2(DIALOG_W - 40, 0)
	_dialog.confirmed.connect(_on_confirmed)
	_build_bar()
	if view != null and view.get_parent() != null:
		view.get_parent().add_child(_bar)
		view.get_parent().add_child(_dialog)  # under the shell, for its theme
		view.get_parent().move_child(_bar, mini(view.get_index() + 2, view.get_parent().get_child_count() - 1))
	else:
		add_child(_bar)
		add_child(_dialog)
	session.entered.connect(_refresh_bar)
	session.entered.connect(_dialog.hide)
	session.left.connect(_on_left)
	session.runtime_quit.connect(_on_runtime_quit)
	_refresh_bar()


## What *Connect a headset…* calls (T-324): it stands in every message that says why VR did not begin, and in the bar once waiting alone may not
## help.
func set_helper(open: Callable) -> void:
	_helper = open
	var button := _dialog.add_button(tr("Connect a headset…"), true)
	button.name = "ConnectHeadset"
	button.pressed.connect(_open_helper)
	_find_out = button
	_refresh_bar()


func _open_helper() -> void:
	_dialog.hide()
	_helper.call()


## Enter VR was pressed. Enters, waits for the headset, or says what is missing.
func request_enter() -> void:
	if _handing_over:
		return
	_session.look_for_runtime()
	var reason := _session.unavailable_reason()
	match reason:
		"":
			_session.enter()
		XrSession.NO_SESSION when XrSession.session_lost(XrSession.xr_interface()):
			_offer_restart()
		XrSession.NO_SESSION:
			wait_for_headset()
		_:
			_ask(reason)


## Enters VR as soon as the headset is ready, and says so on the desktop meanwhile.
func wait_for_headset() -> void:
	_waiting = true
	_waited_s = 0.0
	_refresh_bar()


## The VR software ended, and is about to end this process. Nobody is asked: the unsaved work and the view go to the start that follows.
func _on_runtime_quit() -> void:
	if _handing_over:
		return
	_handing_over = true
	_waiting = false
	_dialog.hide()
	_refresh_bar()
	XrRestart.keep((_hooks["view_state"] as Callable).call())
	var project := String((_hooks["project_path"] as Callable).call())
	var window := DisplayServer.window_get_mode()
	var args := XrRestart.args_for_open_project(OS.get_cmdline_user_args(), XrRestart.is_project_read_only())
	await (_hooks["hand_over"] as Callable).call(XrRestart.desktop_arguments(XrRestart.project_dir(), project, args,
			DisplayServer.window_get_current_screen(), window == DisplayServer.WINDOW_MODE_MAXIMIZED))


func is_handing_over() -> bool:
	return _handing_over


## The runtime ended VR: it goes on when the headset is back. The user's own leave stays one.
func _on_left() -> void:
	if _session.is_suspended() and not _session.has_quit():
		wait_for_headset()
	else:
		_refresh_bar()


func is_waiting() -> bool:
	return _waiting


## The app was started again by Enter VR: the view `view` comes back once the project is shown, then VR begins. With `enters` false it was
## started by the end of the VR software, and only the view comes back.
func resume(view: Dictionary, enters := true) -> void:
	_resume = view
	_enters = enters
	_scene_left_s = WAIT_FOR_SCENE_S


func dialog() -> ConfirmationDialog:
	return _dialog


func bar() -> PanelContainer:
	return _bar


func bar_text() -> String:
	return _bar_text.text


func _process(delta: float) -> void:
	if _scene_left_s > 0.0:
		_scene_left_s -= delta
		if bool((_hooks["ready"] as Callable).call()) or _scene_left_s <= 0.0:
			_scene_left_s = 0.0
			if not _resume.is_empty():
				(_hooks["show_view"] as Callable).call(_resume)
			if not _enters:
				return
			# The camera takes the view in its next frame, and VR begins where the camera is.
			await get_tree().process_frame
			await get_tree().process_frame
			request_enter()
	if _waiting:
		_waited_s += delta
		if _restart.visible != _restart_helps():
			_refresh_bar()
		var reason := _session.unavailable_reason()
		if reason != XrSession.NO_SESSION:
			_waiting = false
			_refresh_bar()
			if reason.is_empty():
				_session.enter()
			else:
				_ask(reason)
	if _bar.visible and _view != null and is_instance_valid(_view):
		_bar.position = _view.position + Vector2(maxf(0.0, (_view.size.x - _bar.size.x) * 0.5), 12.0)


## Says why VR cannot begin. A restart in VR mode is offered where it is what helps.
func _ask(reason: String) -> void:
	var starting := reason == XrSession.NOT_VR_MODE and _session.runtime_installed()
	if reason == XrSession.NOT_VR_MODE and not starting:
		reason = XrSession.NO_RUNTIME
	if starting:
		_offer_restart()
	else:
		_show_dialog(tr("VR cannot start"), XrSession.reason_text(reason), reason != XrSession.NO_RUNTIME)


func _offer_restart() -> void:
	_show_dialog(tr("Start in VR mode"), restart_text(String((_hooks["project_path"] as Callable).call())))


## `restart_helps`: without an OpenXR runtime a restart cannot help, so *Connect a headset…* has the focus and the restart is not offered.
func _show_dialog(title: String, text: String, restart_helps: bool = true) -> void:
	_dialog.title = title
	_dialog.dialog_text = text
	_dialog.ok_button_text = tr("Restart in VR mode")
	_dialog.cancel_button_text = tr("Not now")
	_dialog.get_ok_button().visible = restart_helps or _find_out == null
	if _dialog.is_inside_tree():
		_dialog.reset_size()
		_dialog.popup_centered(Vector2i(DIALOG_W, 0))
		(_dialog.get_ok_button() if _dialog.get_ok_button().visible else _find_out).grab_focus()


## What the restart does, with a word about a project that has no file.
static func restart_text(project: String) -> String:
	var text := TranslationServer.translate("VR needs the app started in VR mode. The app closes and starts again with this project and this view, and VR begins as soon as the headset is ready.\n\nConnect the headset first, and start its streaming if it is wireless. You are asked about unsaved changes next.")
	if project.is_empty():
		text += "\n\n" + TranslationServer.translate("This project has no file yet: save it, or it does not come back.")
	return text


func _on_confirmed() -> void:
	if not await (_hooks["confirm_close"] as Callable).call():
		return
	XrRestart.keep((_hooks["view_state"] as Callable).call())
	var project := String((_hooks["project_path"] as Callable).call())
	(_hooks["restart"] as Callable).call(XrRestart.arguments(XrRestart.project_dir(), project, XrRestart.own_args(OS.get_cmdline_user_args()),
			DisplayServer.window_get_current_screen()))


func _build_bar() -> void:
	_bar.name = "VrBar"
	_bar.theme_type_variation = &"FloatingPanel"
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 10)
	_bar.add_child(row)
	_bar_text.name = "Text"
	row.add_child(_bar_text)
	for button: Array in [[_recentre, "Recentre", tr("Recentre")], [_leave, "LeaveVr", tr("Leave VR")],
			[_restart, "Restart", tr("Restart in VR mode")], [_connect, "ConnectHeadset", tr("Connect a headset…")], [_cancel, "Cancel", tr("Cancel")]]:
		(button[0] as Button).name = button[1]
		(button[0] as Button).text = button[2]
		(button[0] as Button).focus_mode = Control.FOCUS_NONE
		row.add_child(button[0])
	_recentre.tooltip_text = tr("Brings the wearer back to a good position, facing forward")
	_recentre.pressed.connect(func() -> void: _session.rig().recentre())
	_leave.pressed.connect(func() -> void: _session.leave())
	_restart.pressed.connect(_offer_restart)
	_connect.pressed.connect(_open_helper)
	_cancel.pressed.connect(func() -> void:
		_waiting = false
		_session.forget()
		_refresh_bar())


## Whether waiting alone may not help: the runtime gave the session up, or the headset has not come for long.
func _restart_helps() -> bool:
	return _waiting and (XrSession.session_lost(XrSession.xr_interface()) or _waited_s >= OFFER_RESTART_S)


func _refresh_bar() -> void:
	var in_vr := _session.is_in_vr()
	_waiting = _waiting and not in_vr
	_bar.visible = in_vr or _waiting or _handing_over
	_recentre.visible = in_vr
	_leave.visible = in_vr
	_cancel.visible = _waiting
	_restart.visible = _restart_helps()
	_connect.visible = _restart.visible and _helper.is_valid()
	if _handing_over:
		_bar_text.text = tr("The VR software was closed. Builder continues on the desktop with this project.")
	elif in_vr:
		_bar_text.text = tr("The headset's view")
	elif _restart.visible:
		_bar_text.text = tr("The headset does not answer. Check that it is connected, or restart in VR mode.")
	else:
		_bar_text.text = tr("Put the headset on. VR begins when it is ready.")
	_bar.reset_size()

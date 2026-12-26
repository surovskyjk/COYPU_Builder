class_name XrTableGuard
extends Node
## While VR shows the model on its table, the desktop's 3D view takes no clicks (T-325). The scene is drawn at 1 : 500 or so there, and the
## editors' tools count in metres at full scale: a handle dragged across the view would be committed at a five-hundredth of its way. Nothing
## is written, and the user is told why.
##
## It stands last under the scene, so an event reaches it before every tool and the ring of the right click. [XrMirror], which lies over the
## view in VR, takes the pointer's moves then. The panels, the plan and the profile work as ever: they have scales of their own.

## A press or a key was not taken. The scene shows `reason` in the status bar.
signal refused(reason: String)

var _session: XrSession
var _held := false  # the left button went down before the table came up
var _swallowed := {}  # the buttons whose press was not taken: neither is their release


func setup(session: XrSession) -> void:
	name = "XrTableGuard"
	_session = session
	session.rig().mode_changed.connect(func(_mode: XrRig.Mode) -> void: _refresh())
	session.entered.connect(_refresh)
	session.left.connect(_refresh)


## Whether the 3D view takes no design input now.
func is_on() -> bool:
	return _session != null and is_instance_valid(_session) and _session.is_in_vr() and _session.rig().mode == XrRig.Mode.TABLE


static func reason() -> String:
	return TranslationServer.translate("The headset shows the model on a table, so nothing can be drawn or moved in the 3D view. Go to the track or into the cab first.")


func _refresh() -> void:
	var mirror := _session.mirror()
	if mirror != null:
		mirror.set_covering(is_on())
	if is_on():
		if _held or Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT):
			# A drag begun at full scale ends as Esc would end it, and its release is nobody's.
			EventBus.tool_started.emit(self)
			_held = false
		_go_last.call_deferred()  # the scene may be in the middle of a change of its own


func _go_last() -> void:
	if get_parent() != null:
		get_parent().move_child(self, -1)


func _input(event: InputEvent) -> void:
	if takes(event):
		get_viewport().set_input_as_handled()


## Whether `event` is kept from the tools.
func takes(event: InputEvent) -> bool:
	var button := event as InputEventMouseButton
	if button != null and button.button_index == MOUSE_BUTTON_LEFT:
		_held = button.pressed and not is_on()
	if button != null and not button.pressed:
		return _swallowed.erase(button.button_index)
	if not is_on():
		return false
	if button != null:
		if not _is_over_view(button.position):
			return false
		_swallowed[button.button_index] = true
		if button.button_index in [MOUSE_BUTTON_LEFT, MOUSE_BUTTON_RIGHT]:
			refused.emit(reason())
		return true
	var key := event as InputEventKey
	# The keys of the ring, which would open on what the view's middle seems to show.
	if key != null and key.pressed and not key.echo and (key.keycode == KEY_MENU or key.keycode == KEY_F10 and key.shift_pressed):
		refused.emit(reason())
		return true
	return false


## Whether the pointer at `at` is over the 3D view, and not over a panel or a window that lies on it.
func _is_over_view(at: Vector2) -> bool:
	var mirror := _session.mirror()
	if mirror == null or not mirror.is_visible_in_tree() or not mirror.get_global_rect().has_point(at):
		return false
	var under := get_viewport().gui_get_hovered_control()
	return under == null or under == mirror

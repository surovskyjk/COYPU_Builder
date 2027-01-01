class_name MeasureEditor
extends Node
## The measure tool in the app (T-202): the Review tab's Measure command (M), the [MeasureTool], its [MeasureGhost], the running value
## beside the pointer and the [MeasurePanel] with the results. `main.gd` adds it beside the other editors and connects the ribbon to
## [method on_command].
##
## The tool reads the pointer in the 3D view and in the plan view alike (the plan view is the same view with a camera looking straight
## down): its hit is the horizontal plane at the height of the camera's focus, mapped to (E, N, H) through [Origin] in float64; the
## backend snaps it and measures. Measuring changes nothing in the document: no command is sent, and the document's revision stays.

## A measurement finished and its result is in the panel.
signal measured(mode: StringName, reply: Dictionary)

var _main: Node
var _world: SubViewport
var _shell: UiShell
var _request := Callable()
var _tool: MeasureTool
var _ghost := MeasureGhost.new()
var _card := PlacementCard.new()
var _panel := MeasurePanel.new()
var _world_input: Node
var _pick_y := 0.0
var _pick_y_set := false
var _pointer_screen := Vector2.ZERO
var _mode: StringName = MeasureText.DISTANCE
## T-235 B, contract 9: more rectangles over the view the panel keeps clear of, `() -> Array[Rect2]` in the view's pixels (the scene
## passes the Output mode's panel while it is open).
var _extra_blocked := Callable()
## T-314: the scan's point under the pointer, `(camera, screen) -> PackedFloat64Array` (a coroutine, empty for none), and whether there is a
## scan in the view, `() -> bool`.
var _point_pick := Callable()
var _points_shown := Callable()
var _picking := false
var _pick_again := Vector2.INF
var _project_id := ""


func _init() -> void:
	name = "MeasureEditor"
	_card.add_theme_stylebox_override(&"panel", MeasurePanel.card_style())
	# The card only reads out and trails the pointer: a click on it is a click on the view.
	_card.mouse_filter = Control.MOUSE_FILTER_IGNORE


## Wires the tool in: the ghost, the running value and the panel join the 3D view; `main` gives the camera, `shell` the ribbon.
func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	_request = Callable(Backend, "request")
	_project_id = Session.project_id()
	_tool = MeasureTool.new(_request)
	_tool.ghost_updated.connect(_on_ghost_updated)
	_tool.progress_changed.connect(_on_progress_changed)
	_tool.measured.connect(_on_measured)
	_tool.refused.connect(func(sentence: String) -> void: EventBus.status_message.emit(sentence))
	_tool.ended.connect(_on_tool_ended)
	EventBus.tool_started.connect(_on_tool_started)
	_ghost.set_camera_source(Callable(self, "active_camera"))
	_panel.bind(_tool)
	_panel.mode_chosen.connect(set_mode)
	_panel.settings_changed.connect(func() -> void: _tool.snap_changed())
	_panel.clear_requested.connect(clear_results)
	if _world != null:
		_world.add_child(_ghost)
		_world.add_child(_card)
		_world.add_child(_panel)
		_world_input = _WorldInput.new(self)
		_world.add_child(_world_input)
		_world.size_changed.connect(_place_panel)
	if _shell != null:
		_shell.preset_changed.connect(func(_id: StringName) -> void: _place_panel.call_deferred())
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.alignments_changed.connect(_refresh_designs)
	EventBus.selection_changed.connect(_refresh_designs)
	_refresh_ribbon()


## Test seam: the Callable `(method, params) -> IpcEnvelope` the tool sends through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")
	_tool.set_request(_request)


func tool() -> MeasureTool:
	return _tool


func ghost() -> MeasureGhost:
	return _ghost


func card() -> PlacementCard:
	return _card


func panel() -> MeasurePanel:
	return _panel


func is_active() -> bool:
	return _tool.is_active()


## The Godot height of the plane the pointer is read on (a test or the capture puts it on the track). Otherwise the camera's focus.
func set_pick_height(y: float) -> void:
	_pick_y = y
	_pick_y_set = true


func active_camera() -> Camera3D:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return (manager as CameraManager).active_camera()
	return _world.get_camera_3d() if _world != null else null


func on_command(id: StringName) -> void:
	if id != Ribbon.CMD_MEASURE:
		return
	if _tool.is_active():
		end_tool()
	else:
		start(_mode)


## Starts the tool in `mode` (a [MeasureText] mode).
func start(mode: StringName = MeasureText.DISTANCE) -> void:
	_mode = mode
	EventBus.tool_started.emit(self)
	_tool.begin(mode)
	_refresh_designs()
	_panel.sync_from_tool()
	refresh_points()
	_panel.visible = true
	_place_panel()
	_on_progress_changed()
	_refresh_ribbon()


func end_tool() -> void:
	_tool.end()


## Another tool started: this one ends, as Esc would (T-199 item 18).
func _on_tool_started(owner: Object) -> void:
	if owner != self and is_active():
		end_tool()


## The mode the panel chose: the measurement in progress is dropped.
func set_mode(mode: StringName) -> void:
	_mode = mode
	if _tool.is_active():
		_tool.set_mode(mode)
	else:
		start(mode)
	_panel.sync_from_tool()
	_on_progress_changed()


func clear_results() -> void:
	_panel.clear_results()
	_panel.visible = _tool.is_active()


## The pointer's hit at `screen` (pixels of the view): (E, N, H) in float64, or an empty array where the ray misses the plane.
func pointer_hit(screen: Vector2) -> PackedFloat64Array:
	var camera := active_camera()
	if camera == null:
		return PackedFloat64Array()
	var y := _pick_y if _pick_y_set else _focus_height()
	var at: Variant = PointerRay.plane_hit(camera, screen, Origin.local_y(y))
	if at == null:
		return PackedFloat64Array()
	return Origin.from_render(at as Vector3)


## A pointer event of the view. True when the tool used it. An event over the panel or the card is theirs: the view's input comes
## before the GUI's, so the tool leaves it alone.
func handle_world_event(event: InputEvent) -> bool:
	if not _tool.is_active():
		return false
	var mouse := event as InputEventMouse
	if mouse != null and over_own_controls(mouse.position):
		return false
	if event is InputEventMouseMotion:
		_on_motion((event as InputEventMouseMotion).position)
		return false
	if not (event is InputEventMouseButton):
		return false
	var button := event as InputEventMouseButton
	if button.button_index != MOUSE_BUTTON_LEFT or not button.pressed:
		return false
	if _picks_points():
		_click_point(button.position, button.double_click)
		return true
	_on_motion(button.position)
	if button.double_click:
		_tool.finish()
	else:
		_tool.click()
	return true


## T-314: the scan to snap to: `pick` gives its point under the pointer, `shown` whether there is one in the view.
func set_point_source(pick: Callable, shown: Callable) -> void:
	_point_pick = pick
	_points_shown = shown
	refresh_points()


## Offers the scan's points while there is a scan in the view.
func refresh_points() -> void:
	_panel.set_points_offered(_points_shown.is_valid() and bool(_points_shown.call()))


func _picks_points() -> bool:
	return _tool.snap_points and _point_pick.is_valid() and _points_shown.is_valid() and bool(_points_shown.call())


## Coroutine. A click while the scan's points are snapped to: the point under it is asked for first, so what is measured is that point.
func _click_point(screen: Vector2, ends: bool) -> void:
	if ends:
		while _picking:
			await get_tree().process_frame
		_tool.finish()
		return
	await _move_to_point(screen)
	if _tool.is_active():
		_tool.click()


## Coroutine. The pointer goes to the scan's point under `screen`, or to where it would be without a scan. One pick is in flight at a
## time; the newest place asked for meanwhile is next.
func _move_to_point(screen: Vector2) -> void:
	while _picking:
		await get_tree().process_frame
	_picking = true
	var at: PackedFloat64Array = await _point_pick.call(active_camera(), screen)
	_picking = false
	if not is_inside_tree() or not _tool.is_active():
		return
	if at.size() == 3:
		_ghost.set_pointer(Origin.local_of(Origin.to_base64(at[0], at[1], at[2])))
		_tool.set_pointer(at[0], at[1], at[2], true)
		return
	_set_plane_pointer(screen)


func _follow_points(screen: Vector2) -> void:
	_pick_again = screen
	if _picking:
		return
	while _pick_again != Vector2.INF:
		var next := _pick_again
		_pick_again = Vector2.INF
		await _move_to_point(next)
		if not is_inside_tree():
			return


## Whether `screen` (the view's pixels) is over the panel. The running value's card is not counted.
func over_own_controls(screen: Vector2) -> bool:
	return _panel.is_visible_in_tree() and _panel.get_global_rect().has_point(screen)


## A key, from the app's input before the GUI. True when the tool used it.
func handle_key(key: InputEventKey) -> bool:
	if not _tool.is_active() or not key.pressed or key.echo:
		return false
	match key.keycode:
		KEY_ESCAPE:
			_tool.escape()
			return true
		KEY_ENTER, KEY_KP_ENTER:
			if _tool.has_typed():
				_tool.click()
			else:
				_tool.finish()
			return true
		KEY_BACKSPACE:
			return _tool.erase()
		KEY_TAB:
			if not _tool.can_type():
				return false
			_tool.switch_field()
			return true
	if key.ctrl_pressed or key.alt_pressed or key.meta_pressed:
		return false
	return _tool.type_character(typed_character(key))


## The character a key types into a number: its unicode, else the digit, point, comma or minus of its keycode; "" for another key.
static func typed_character(key: InputEventKey) -> String:
	if key.unicode > 0:
		return char(key.unicode)
	if key.keycode >= KEY_0 and key.keycode <= KEY_9:
		return char(key.keycode)
	if key.keycode >= KEY_KP_0 and key.keycode <= KEY_KP_9:
		return str(key.keycode - KEY_KP_0)
	match key.keycode:
		KEY_PERIOD, KEY_KP_PERIOD:
			return "."
		KEY_COMMA:
			return ","
		KEY_MINUS, KEY_KP_SUBTRACT:
			return "-"
	return ""


func _input(event: InputEvent) -> void:
	if not (event is InputEventKey) or _text_field_has_focus():
		return
	if handle_key(event as InputEventKey):
		get_viewport().set_input_as_handled()


func _on_motion(screen: Vector2) -> void:
	_pointer_screen = screen
	if _picks_points():
		_follow_points(screen)
	else:
		_set_plane_pointer(screen)
	_follow_card(screen)


func _set_plane_pointer(screen: Vector2) -> void:
	var hit := pointer_hit(screen)
	if hit.size() == 3:
		_ghost.set_pointer(Origin.local_of(Origin.to_base64(hit[0], hit[1], hit[2])))
		_tool.set_pointer(hit[0], hit[1], hit[2])


func _on_ghost_updated(reply: Dictionary) -> void:
	_ghost.show_points(_tool.ghost_points(), _tool.mode() == MeasureText.AREA)
	_show_card(reply)


func _show_card(reply: Dictionary) -> void:
	var lines := MeasureText.running_lines(_tool.mode(), reply)
	if _tool.has_typed():
		lines.append(typed_line())
	_card.show_lines(MeasureText.running_title(_tool.mode(), reply), lines)
	_follow_card(_pointer_screen)


func _follow_card(screen: Vector2) -> void:
	var extra: Array[Rect2] = []
	if _panel.is_visible_in_tree():
		extra.append(_view_local(_panel.get_global_rect()))
	_card.follow(screen, _world_size(), extra)


## A window-coordinate rectangle in the 3D view's own pixels.
func _view_local(rect: Rect2) -> Rect2:
	var origin := _shell.view_rect().position if _shell != null else Vector2.ZERO
	return Rect2(rect.position - origin, rect.size)


## The typed length and angle, the field being typed marked.
func typed_line() -> String:
	var length_text := _tool.typed_text(MeasureTool.LENGTH_FIELD)
	var angle_text := _tool.typed_text(MeasureTool.ANGLE_FIELD)
	if _tool.typed_field() == MeasureTool.LENGTH_FIELD:
		length_text += "▏"
	else:
		angle_text += "▏"
	return tr("Typed: length %s m, angle %s°") % [length_text, angle_text]


func _on_progress_changed() -> void:
	if not _tool.is_active():
		return
	EventBus.status_message.emit(_tool.prompt())
	if _tool.point_count() == 0 and not _tool.has_typed():
		_ghost.show_points(_tool.ghost_points(), false)
	elif not _tool.reply().is_empty():
		_show_card(_tool.reply())


func _on_measured(mode: StringName, reply: Dictionary) -> void:
	_panel.add_result(mode, reply, _design_names())
	_panel.visible = true
	_place_panel()
	EventBus.status_message.emit(MeasureText.title(mode, reply))
	measured.emit(mode, reply)


func _on_tool_ended() -> void:
	_ghost.hide_ghost()
	_card.hide_card()
	_panel.visible = _panel.result_count() > 0
	EventBus.status_message.emit(tr("Measure ended."))
	_refresh_ribbon()


## Another project: the measurement and the results belong to the one that was open. The same project read again (an import) keeps them.
func _on_project_changed() -> void:
	if Session.project_id() == _project_id:
		return
	_project_id = Session.project_id()
	end_tool()
	clear_results()


## The Offset mode's design list, read while the tool is on (starting it reads it afresh).
func _refresh_designs() -> void:
	if not _tool.is_active():
		return
	var designs: Array = []
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)):
			designs.append({"id": String(entry.get("alignment_id", "")), "name": String(entry.get("name", ""))})
	var selected := Session.selection().id() if Session.selection().kind() == SelectionState.KIND_ALIGNMENT else ""
	_panel.set_designs(designs, selected)


func _design_names() -> Dictionary:
	var names := {}
	for entry: Dictionary in Session.alignments():
		names[String(entry.get("alignment_id", ""))] = String(entry.get("name", ""))
	return names


func _place_panel() -> void:
	if _world != null:
		_panel.place_in(_world_size(), view_blocked())


## The floating panels and ribbon over the view, in its pixels: the measure panel keeps clear of them (in Sandbox they float over it).
func view_blocked() -> Array[Rect2]:
	var blocked: Array[Rect2] = []
	if _shell == null:
		return blocked
	blocked.append_array(_shell.view_exclusions())
	var view := _shell.view_rect()
	var ribbon := _shell.ribbon().get_global_rect().intersection(view)
	if ribbon.has_area():
		blocked.append(Rect2(ribbon.position - view.position, ribbon.size))
	var bar := _shell.ribbon().view_bar()
	if bar.is_visible_in_tree():  # the panel stands under the cameras, not beside them, where other panels open
		blocked.append(Rect2(0.0, bar.get_global_rect().position.y - view.position.y, view.size.x, bar.size.y))
	if _extra_blocked.is_valid():
		for rect: Rect2 in _extra_blocked.call():
			blocked.append(rect)
	return blocked


## T-235 B, contract 9 (see [member _extra_blocked]). An invalid Callable removes them.
func set_extra_blocked(source: Callable) -> void:
	_extra_blocked = source


func _refresh_ribbon() -> void:
	if _shell == null or _shell.ribbon() == null:
		return
	_shell.ribbon().set_checked(Ribbon.CMD_MEASURE, _tool.is_active())


## The height of the focus, base-relative: the plane a pointer is read on until a height is set.
func _focus_height() -> float:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return float((manager as CameraManager).focus_point64()[1])
	return 0.0


func _world_size() -> Vector2:
	return Vector2(_world.size) if _world != null else Vector2.ZERO


## Whether a text field has the keyboard: in the app's window, or in the view, where the panel's station step is.
func _text_field_has_focus() -> bool:
	for viewport: Viewport in [get_viewport(), _world]:
		if viewport == null:
			continue
		var focus := viewport.gui_get_focus_owner()
		if focus is LineEdit or focus is TextEdit:
			return true
	return false


## Reads the pointer in the view's own tree, as the placement tools do, and hands it to the editor.
class _WorldInput:
	extends Node

	var _editor: MeasureEditor

	func _init(editor: MeasureEditor) -> void:
		name = "MeasureWorldInput"
		_editor = editor

	func _input(event: InputEvent) -> void:
		if _editor.handle_world_event(event):
			get_viewport().set_input_as_handled()

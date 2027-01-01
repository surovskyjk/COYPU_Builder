class_name CableEditor
extends Node
## The cables in the app (T-282, contract 8, ADR 0031): the Cables group on the Model tab, the Draw route tool with its card, the Connect
## dialog, the table of the cables, their meshes in the 3D view and their section in the Inspector. `main.gd` adds it after the systems
## editor and joins [signal scheme_requested] to the sheets.
##
## `cable.list` and `cable.scene` are read again after every `document.changed`: a design the routes follow, a placed object or an undo
## changes them as a cable command does. The Cables layer exists while the project has a route or the tool runs; what lies in the ground
## is drawn while the layer is on, and always in X-ray.

## The newest `cable.list` was read.
signal listed_changed()
## Scheme was chosen: the composition root shows the wiring scheme's sheet.
signal scheme_requested()
signal _refresh_ended()

## How far beside the pointer a route is still met, in pixels, the nearest first (F435).
const PICK_RINGS_PX: Array[float] = [0.0, 3.0, 6.0]
const ROUTE_CARD := &"cable_route"
const TABLE_CARD := &"cable_table"
const CARD_ORDER := 3
const ROUTE_CARD_SIZE := Vector2(320.0, 330.0)
const TABLE_CARD_SIZE := Vector2(430.0, 460.0)
const TABLE_DOCKED_W := 420.0

var _main: Node
var _world: SubViewport
var _shell: UiShell
var _request := Callable()
var _group := CablesGroup.new()
var _meshes := CableMeshes.new()
var _tool := CableRouteTool.new()
var _dialog := CableConnectDialog.new()
var _table := CableTable.new()
var _table_dock: DockPanel
var _route_dock: DockPanel
var _world_input: Node
var _section: CableInspectorSection
var _listed := {}
var _refreshing := false
var _refresh_again := false
var _refreshes := 0
var _table_shown := false
var _pick_y := 0.0
var _pick_y_known := false
var _pick_y_held := false
var _designs_override: Variant = null
var _name := CableForm.text("")
var _type := CableForm.option()
var _crossing := CableForm.option()
var _progress := CableForm.note("")
var _finish := Button.new()
var _back := Button.new()


func _init() -> void:
	name = "CableEditor"


func _notification(what: int) -> void:
	if what != NOTIFICATION_PREDELETE:
		return
	for part: Variant in [_group, _meshes, _tool, _dialog, _table]:
		if is_instance_valid(part) and (part as Node).get_parent() == null:
			(part as Node).free()


func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	_request = Callable(Backend, "request")
	_tool.setup(_request)
	_meshes.set_request(_request)
	_world.add_child(_meshes)
	_world.add_child(_tool)
	_world_input = _WorldInput.new(self)
	_world.add_child(_world_input)
	(_shell if _shell != null else self as Node).add_child(_dialog)  # a window takes the app's theme from a Control above it
	_dialog.visible = false
	_dialog.requester = _send
	_dialog.connected.connect(_on_connected)
	_build_cards()
	_group.chosen.connect(on_command)
	_table.chosen.connect(select_cable)
	_tool.created.connect(_on_route_made)
	_tool.refused.connect(func(sentence: String) -> void: EventBus.status_message.emit(sentence))
	_tool.changed.connect(_show_progress)
	_tool.ended.connect(_on_tool_ended)
	if _shell == null:
		_group.visible = false
		add_child(_group)
	else:
		_shell.ribbon().add_group(Ribbon.CABLES_GROUP, _group)
		_shell.side_cards().add(ROUTE_CARD, _route_dock, SideCards.Column.LEFT, {"order": CARD_ORDER, "size": ROUTE_CARD_SIZE})
		_shell.side_cards().add(TABLE_CARD, _table_dock, SideCards.Column.LEFT,
			{"order": CARD_ORDER + 1, "size": TABLE_CARD_SIZE, "docked_width": TABLE_DOCKED_W})
		_shell.inspector_panel().rebuilt.connect(_on_inspector_rebuilt)
	Backend.document_changed.connect(func(_change: Dictionary) -> void: refresh())
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.tool_started.connect(_on_tool_started)
	EventBus.selection_changed.connect(_on_selection_changed)
	Session.layers().layer_changed.connect(func(_layer_id: String) -> void: _show_underground())
	Session.view().changed.connect(_show_underground)


func _build_cards() -> void:
	var form := VBoxContainer.new()
	form.add_theme_constant_override(&"separation", 6)
	form.add_child(CableForm.caption(tr("Name"), _name, tr("Empty: the next free name.")))
	form.add_child(CableForm.caption(tr("Route"), _type, tr("How the cables are laid along the track and over open ground.")))
	form.add_child(CableForm.caption(tr("Crossings"), _crossing, tr("How they pass under a track, when two points lie on its two sides.")))
	form.add_child(_progress)
	var actions := HBoxContainer.new()
	actions.alignment = BoxContainer.ALIGNMENT_END
	_back.text = tr("Remove last point")
	_back.pressed.connect(_tool.remove_last)
	_finish.text = tr("Finish")
	_finish.pressed.connect(func() -> void: finish_route())
	actions.add_child(_back)
	actions.add_child(_finish)
	form.add_child(actions)
	_route_dock = DockPanel.create(ROUTE_CARD, tr("Cable route"), "")
	_table_dock = DockPanel.create(TABLE_CARD, tr("Cables"), "")
	for dock: DockPanel in [_route_dock, _table_dock]:
		dock.placeholder_label().visible = false
		dock.visible = false
		add_child(dock)
	_route_dock.body().add_child(form)
	_table_dock.body().add_child(_table)
	_table_dock.bound_width()
	_route_dock.bound_width()
	_type.item_selected.connect(func(_index: int) -> void: _take_form())
	_crossing.item_selected.connect(func(_index: int) -> void: _take_form())
	_name.text_changed.connect(func(_text: String) -> void: _take_form())


## Test seam: the Callable `(method, params) -> IpcEnvelope` the editor sends through. Empty restores [method Backend.request].
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")
	_tool.set_request(_request)
	_meshes.set_request(_request)


## Test seam: the designs the dialog lists, instead of [method Session.alignments].
func set_designs_override(designs: Array) -> void:
	_designs_override = designs


## The Godot height of the plane the pointer is read on (a test or the capture puts it on the track).
func set_pick_height(y: float) -> void:
	_pick_y = y
	_pick_y_held = true


func _send(method: String, params: Dictionary) -> IpcEnvelope:
	return await _request.call(method, params)


func group() -> CablesGroup:
	return _group


func meshes() -> CableMeshes:
	return _meshes


func tool() -> CableRouteTool:
	return _tool


func dialog() -> CableConnectDialog:
	return _dialog


func table() -> CableTable:
	return _table


func section() -> CableInspectorSection:
	return _section if _section != null and is_instance_valid(_section) else null


## The newest `cable.list` result.
func listed() -> Dictionary:
	return _listed


func refresh_count() -> int:
	return _refreshes


func designs() -> Array:
	return _designs_override if _designs_override != null else Session.alignments()


# --- commands --------------------------------------------------------------------------------------------------------

func on_command(command: StringName) -> void:
	match command:
		CablesGroup.ROUTE:
			if _tool.is_active():
				_tool.cancel()
			else:
				await start_route()
		CablesGroup.CONNECT:
			await open_connect()
		CablesGroup.SCHEME:
			if (_listed.get("routes", []) as Array).is_empty():
				EventBus.status_message.emit(tr("Draw a cable route first: the scheme shows what its cables join."))
			else:
				scheme_requested.emit()
		CablesGroup.TABLE:
			show_table(not _table_shown)


## Coroutine. Starts the Draw route tool.
func start_route() -> void:
	if (_listed.get("types", []) as Array).is_empty():
		await refresh()
	EventBus.tool_started.emit(self)
	_name.text = ""
	_fill_types()
	_pick_y_known = _pick_y_held
	_tool.begin()
	_define_layer()
	Session.layers().set_visible(CableMeshes.LAYER_ID, true)
	_group.set_on(CablesGroup.ROUTE, true)
	if _shell != null:
		_shell.side_cards().set_shown(ROUTE_CARD, true)
	EventBus.status_message.emit(tr("Click the points of the route. Enter finishes, Backspace removes the last point, Esc cancels."))


func _fill_types() -> void:
	var types: Array = _listed.get("types", [])
	var sha := {}
	for type: Dictionary in types:
		sha[String(type["name"])] = String(type["sha256"])
	CableForm.fill(_type, CableForm.type_entries(types, [], ["under_track"]),
		CableForm.chosen(_type) if _type.selected >= 0 else String(sha.get("trench_cable", "")))
	CableForm.fill(_crossing, CableForm.type_entries(types, ["under_track"]), CableForm.chosen(_crossing))
	_take_form()


func _take_form() -> void:
	_tool.route_type = CableForm.chosen(_type)
	_tool.crossing_type = CableForm.chosen(_crossing)
	_tool.route_name = _name.text.strip_edges()


func _show_progress() -> void:
	var count := _tool.stops().size()
	var lines := PackedStringArray([tr_n("%d point", "%d points", count) % count])
	var pointer := _tool.pointer()
	if not String(pointer.get("track", "")).is_empty():
		lines.append(tr("Beside the track, %s, %s from its centre") % [Fmt.station(float(pointer["s"])), Fmt.length_m(float(pointer["y"]), 1)])
	elif not pointer.is_empty():
		lines.append(tr("On open ground"))
	_progress.text = "\n".join(lines)
	_finish.disabled = count < 2
	_back.disabled = count == 0


## Coroutine. Finishes the route.
func finish_route() -> IpcEnvelope:
	_take_form()
	return await _tool.finish()


func _on_route_made(id: String) -> void:
	EventBus.status_message.emit(tr("Cable route added. Connect… puts cables in it."))
	await refresh()
	select_cable(id)


func _on_tool_ended() -> void:
	_group.set_on(CablesGroup.ROUTE, false)
	if _shell != null:
		_shell.side_cards().set_shown(ROUTE_CARD, false)
	_define_layer()


## Another tool started: this one ends, as Esc would (T-199 item 18).
func _on_tool_started(owner: Object) -> void:
	if owner != self and _tool.is_active():
		_tool.cancel()


## Coroutine. Opens Connect…, on `route_id` when it is given.
func open_connect(route_id := "") -> void:
	await refresh()
	var selected := route_id
	if selected.is_empty() and Session.selection().kind() == SelectionState.KIND_CABLE:
		selected = Session.selection().id()
	_dialog.open(_listed, designs(), selected)


func _on_connected(ids: Array) -> void:
	if ids.is_empty():
		EventBus.status_message.emit(tr("Every object on the range was already connected."))
	else:
		EventBus.status_message.emit(tr_n("%d cable added.", "%d cables added.", ids.size()) % ids.size())
		show_table(true)


func show_table(shown: bool) -> void:
	_table_shown = shown
	_group.set_on(CablesGroup.TABLE, shown)
	if _shell != null:
		_shell.side_cards().set_shown(TABLE_CARD, shown)


func is_table_shown() -> bool:
	return _table_shown


## The pick of a click in the 3D view (F435), as [method ContextPicker.add_source] takes it: the route under the ray, or the nearest one
## within a few pixels of it, since a trench seen from afar is thinner than a pixel. The Cables layer or X-ray shows the routes in the ground.
func pick(from: Vector3, direction: Vector3) -> Dictionary:
	for ring: float in PICK_RINGS_PX:
		var best := {}
		for ray: Array in _rays(from, direction, ring):
			var hit := _meshes.pick_ray(ray[0], ray[1])
			if not hit.is_empty() and (best.is_empty() or float(hit["t"]) < float(best["t"])):
				best = hit
		if not best.is_empty():
			var id := String(best["id"])
			return {"t": best["t"], "on_top": best["on_top"], "select": func() -> void: select_cable(id)}
	return {}


## The ray itself for a ring of nought pixels, else eight around it. A perspective camera turns them, an orthogonal one moves them.
func _rays(from: Vector3, direction: Vector3, ring_px: float) -> Array:
	var camera := _world.get_camera_3d() if _world != null else null
	if ring_px <= 0.0 or camera == null:
		return [[from, direction]] if ring_px <= 0.0 else []
	var height_px := maxf(float(_world.size.y), 1.0)
	var flat := camera.projection == Camera3D.PROJECTION_ORTHOGONAL
	var step := ring_px * (camera.size if flat else 2.0 * tan(deg_to_rad(camera.fov) * 0.5)) / height_px
	var out: Array = []
	for index in 8:
		var turn := index * TAU / 8.0
		var aside := (camera.global_basis.x * cos(turn) + camera.global_basis.y * sin(turn)) * step
		out.append([from + aside, direction] if flat else [from, (direction + aside).normalized()])
	return out


## Selects the route or the cable `id`: the Inspector shows it.
func select_cable(id: String) -> void:
	Session.selection().select(SelectionState.KIND_CABLE, id)


## The cable or the route that `ids`, the objects of an issue, name: the last of them that is in the project, or "".
func element_in(ids: Array) -> String:
	for index in range(ids.size() - 1, -1, -1):
		for kind: String in ["cables", "routes"]:
			for row: Dictionary in _listed.get(kind, []):
				if String(row["id"]) == String(ids[index]):
					return String(ids[index])
	return ""


## Where the route `id`, or that of the cable `id`, is drawn: `{at, size_m}`, or empty when nothing of it is.
func place_of(id: String) -> Dictionary:
	var route_id := id
	for row: Dictionary in _listed.get("cables", []):
		if String(row["id"]) == id:
			route_id = String(row["cable"]["route_id"])
	var box := _meshes.bounds_of(route_id)
	return {"at": Origin.render_to_base(box.get_center()), "size_m": box.get_longest_axis_size()} if box.has_surface() else {}


## Coroutine. Deletes a route with its cables, or a cable.
func delete_cable(id: String) -> void:
	var envelope: IpcEnvelope = await _send("cable.delete", {"ids": [id]})
	if envelope == null or envelope.type != "res":
		EventBus.status_message.emit(Messages.of_error(envelope.error) if envelope != null else tr("It could not be deleted."))
		return
	EventBus.status_message.emit(tr("Deleted. Undo brings it back."))


# --- the state read from the backend ---------------------------------------------------------------------------------

## Coroutine. Reads `cable.list`, and the meshes when there is or was a route. While another refresh runs, that one reads again and
## this one waits for it, so the caller always goes on with a list that holds its own change.
func refresh() -> void:
	if _refreshing:
		_refresh_again = true
		await _refresh_ended
		return
	_refreshing = true
	while true:
		_refresh_again = false
		await _refresh_once()
		if not is_instance_valid(self) or not _refresh_again:
			break
	_refreshing = false
	_refresh_ended.emit()


func _refresh_once() -> void:
	var envelope: IpcEnvelope = await _send("cable.list", {})
	if not is_instance_valid(self) or envelope == null or envelope.type != "res":
		return
	_refreshes += 1
	_listed = envelope.result
	_define_layer()
	_table.show_list(_listed)
	_on_selection_changed()
	if section() != null:
		_fill_section()
	listed_changed.emit()
	if (_listed.get("routes", []) as Array).is_empty():
		_meshes.clear()
	else:
		await _meshes.refresh()
	_show_underground()


func _define_layer() -> void:
	var wanted := _tool.is_active() or not (_listed.get("routes", []) as Array).is_empty()
	var there := false
	for layer: Dictionary in Session.layers().layers():
		there = there or String(layer.get("layer_id", "")) == CableMeshes.LAYER_ID
	if wanted and not there:
		Session.layers().define(CableMeshes.LAYER_ID, "Cables", false)
	elif there and not wanted:
		Session.layers().undefine(CableMeshes.LAYER_ID)


func _show_underground() -> void:
	var on := false
	for layer: Dictionary in Session.layers().layers():
		if String(layer.get("layer_id", "")) == CableMeshes.LAYER_ID:
			on = bool(layer.get("visible", false))
	_meshes.set_underground(on or Session.view().mode() == ViewState.XRAY)


## Whether the view is taken inside the train. The meshes and the tool's line, drawn without a depth test, are left out there; the layer
## keeps its state.
func set_inside_train(inside: bool) -> void:
	_meshes.set_inside_train(inside)
	_tool.visible = _tool.is_active() and not inside


func _on_project_changed(_info: Variant = null) -> void:
	_tool.cancel()
	_dialog.hide()
	_listed = {}
	_table.show_list(_listed)
	_meshes.clear()
	_define_layer()
	if Backend.state() == Backend.State.READY:
		await refresh()


func _on_selection_changed(_selection: Variant = null) -> void:
	_table.select(Session.selection().id() if Session.selection().kind() == SelectionState.KIND_CABLE else "")


func _on_inspector_rebuilt(kind: StringName, id: String) -> void:
	_section = null
	if kind != InspectorPanel.SUBJECT_CABLE or _shell == null or _shell.inspector_panel().content() == null:
		return
	show_section(_shell.inspector_panel().content(), id)


## Shows the section of `id` in `parent` (the Inspector's column, or a test's).
func show_section(parent: Node, id: String) -> CableInspectorSection:
	_section = CableInspectorSection.new()
	_section.requester = _send
	_section.set_meta(&"cable", id)
	_section.delete_requested.connect(delete_cable)
	_section.connect_requested.connect(open_connect)
	_section.select_requested.connect(select_cable)
	parent.add_child(_section)
	_fill_section()
	return _section


func _fill_section() -> void:
	if not _section.show_subject(String(_section.get_meta(&"cable")), _listed) and not _listed.is_empty() \
			and Session.selection().is_selected(SelectionState.KIND_CABLE, String(_section.get_meta(&"cable"))):
		Session.selection().clear()
	if _shell != null and not _section.title.is_empty():
		_shell.inspector_panel().set_subject_title(_section.title)


# --- the pointer -----------------------------------------------------------------------------------------------------

func active_camera() -> Camera3D:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return (manager as CameraManager).active_camera()
	return _world.get_camera_3d() if _world != null else null


## The pointer's hit at `screen` (pixels of the view) on the plane at the camera focus' height: (E, N, H) in 64 bits, or empty.
func pointer_hit(screen: Vector2) -> PackedFloat64Array:
	var camera := active_camera()
	if camera == null:
		return PackedFloat64Array()
	if not _pick_y_known:
		_pick_y = _focus_height()
	var at: Variant = PointerRay.plane_hit(camera, screen, Origin.local_y(_pick_y))
	return PackedFloat64Array() if at == null else Origin.from_render(at as Vector3)


func _focus_height() -> float:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return float((manager as CameraManager).focus_point64()[1])
	return 0.0


## A pointer event of the 3D view. True when the tool used it.
func handle_world_event(event: InputEvent) -> bool:
	if not _tool.is_active() or not event is InputEventMouse:
		return false
	var hit := pointer_hit((event as InputEventMouse).position)
	if event is InputEventMouseMotion:
		if hit.size() == 3:
			_tool.set_pointer(hit[0], hit[1], hit[2])
		return false
	var button := event as InputEventMouseButton
	if button == null or button.button_index != MOUSE_BUTTON_LEFT or not button.pressed:
		return false
	if button.double_click:
		finish_route()
	else:
		_tool.click()
	return true


## A key from the app's input. True when the tool used it.
func handle_key(key: InputEventKey) -> bool:
	if not key.pressed or key.echo or not _tool.is_active():
		return false
	match key.keycode:
		KEY_ESCAPE:
			_tool.cancel()
			return true
		KEY_ENTER, KEY_KP_ENTER:
			finish_route()
			return true
		KEY_BACKSPACE:
			_tool.remove_last()
			return true
	return false


func _input(event: InputEvent) -> void:
	if not event is InputEventKey or not is_inside_tree():
		return
	var owner_control := get_viewport().gui_get_focus_owner()
	var typing := owner_control is LineEdit or owner_control is TextEdit
	if typing and (event as InputEventKey).keycode != KEY_ESCAPE:
		return
	if handle_key(event as InputEventKey):
		get_viewport().set_input_as_handled()


## Reads the pointer in the 3D view's own tree, as the library's tools do, and hands it to the editor.
class _WorldInput:
	extends Node

	var _editor: CableEditor

	func _init(editor: CableEditor) -> void:
		name = "CableWorldInput"
		_editor = editor

	func _input(event: InputEvent) -> void:
		if _editor.handle_world_event(event):
			get_viewport().set_input_as_handled()

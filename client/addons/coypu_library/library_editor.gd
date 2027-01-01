class_name LibraryEditor
extends Node
## The library and placement in the app (T-193): the Model tab's commands, the library panel, the three placement tools, the placed
## objects, their gizmo and their Inspector section. `main.gd` adds it beside the alignment editor and connects the ribbon to
## [method on_command].
##
## The library panel docks below the Layers panel in the Engineering preset, and is a card right of the Layers card in the Sandbox
## one. The tools read the pointer in the 3D view: its hit is the nearest placed object under it, else the horizontal plane at the
## height of the camera's focus when the tool starts (the client has no terrain ray cast); the backend snaps it to a track, a height
## reference and an attach point,
## and returns the transforms the ghost draws. Every commit is one command, so Ctrl+Z undoes it; the objects layer patches what the
## command changed when `document.changed` names it, a follow after a track edit included. Import model… opens the
## [ModelImportDialog]; the item it makes is chosen in the library. New assembly… and Edit assembly… in the library open the
## [AssemblyEditor] (T-194); an assembly it saves is chosen in the library. Import pack…, on the Project tab and in the library, opens the
## [PackImportDialog] (T-261). The library's second page is the project's materials (T-278): the editor owns [TexturedMaterials], which
## draws them, the [MaterialsPage] and its [MaterialDialog].

## A commit's reply was drawn: its time from the click or the Enter to the patched layer [ms].
signal commit_drawn(method: String, milliseconds: float)

const PANEL_ID := &"library"
const LAYER_ID := "objects"
## The share of the left dock the Layers panel keeps while the library is open below it.
const DOCK_SPLIT := 0.45
const POPOVER_SIZE := Vector2(320.0, 460.0)
const PLACE := &"place"
const ARRAY := &"array"
const SCATTER := &"scatter"
const CORNER_COLOUR := Color(1.0, 0.85, 0.3)
## How far, horizontally in metres, an object's hit may lie from the pointer's ground hit and still be the object under the pointer
## (T-199 item 11). A tall object is hit above its base, so the allowance covers a crown seen at a shallow angle.
const PICK_NEAR_M := 40.0

var _main: Node
var _world: SubViewport
var _layers_defined := false
var _shell: UiShell
var _request := Callable()
var _meshes := ObjectMeshes.new()
var _layer := ObjectLayer.new()
var _signals := PlaybackSignals.new()  # T-281
var _ghost := PlacementGhost.new()
var _gizmo: ObjectGizmo
var _card := PlacementCard.new()
var _catalogue: LibraryCatalogue
var _thumbnails: LibraryThumbnails
var _dock: DockPanel
var _panel := LibraryPanel.new()
var _place: PlaceTool
var _array: ArrayTool
var _scatter: ScatterTool
var _world_input: Node
var _corners := MeshInstance3D.new()
var _corner_mesh := ImmediateMesh.new()
var _chosen := ""
var _tool: StringName = &""
var _pick_y := 0.0
var _pick_y_known := false
var _pointer := Vector2.ZERO
var _section: ObjectInspectorSection
var _panel_shown := false
var _pending_commit := {}  # {method, usec, revision}
var _last_commit_ms := -1.0
var _snap_track := true
var _snap_attach := false
var _catalogue_loaded := false
var _import_dialog: ModelImportDialog
var _pack_dialog: PackImportDialog
var _assembly_editor: AssemblyEditor
var _materials := TexturedMaterials.new()
var _material_tiles := MaterialTiles.new()
var _materials_page := MaterialsPage.new()
var _material_dialog: MaterialDialog
var _pages: LibraryPages


func _init() -> void:
	name = "LibraryEditor"


func _notification(what: int) -> void:
	# The Objects group and its kinds leave the Layers panel with the editor that defined them.
	if what != NOTIFICATION_PREDELETE:
		return
	# Not `_world != null`: a world freed before the editor compares equal to null, and the group would stay behind.
	if _layers_defined:
		for layer: Dictionary in Session.layers().layers():
			var layer_id := String(layer["layer_id"])
			if layer_id == LAYER_ID or layer_id.begins_with(ObjectLayer.KIND_LAYER_PREFIX):
				Session.layers().undefine(layer_id)


## Wires the editor in: the layer, the ghost, the gizmo and the card join the 3D view, the panel the shell, and the Inspector and the
## backend's changes report to it. `main` gives the camera; `shell` gives the ribbon, the panels and the settings.
func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	_request = Callable(Backend, "request")
	_catalogue = LibraryCatalogue.new(shell.settings() if shell != null else null)
	EventBus.tool_started.connect(_on_tool_started)
	_thumbnails = LibraryThumbnails.new(_meshes)
	add_child(_thumbnails)
	_meshes.set_request(_request)
	Session.layers().define(LAYER_ID, "Objects")
	_layers_defined = true
	_layer.setup(_request, _meshes, Callable(self, "kind_of"), Session.layers())
	_world.add_child(_layer)
	_signals.setup(_layer, _meshes, Session.layers(), func() -> PlaybackController:
		return _main.playback() if _main != null and _main.has_method(&"playback") else null)
	_world.add_child(_signals)
	_ghost.set_meshes(_meshes)
	_world.add_child(_ghost)
	_gizmo = ObjectGizmo.new(_request, Callable(self, "_on_gizmo_ghost"))
	_gizmo.set_camera_source(Callable(self, "active_camera"))
	_world.add_child(_gizmo)
	_corners.name = "ScatterCorners"
	_corners.mesh = _corner_mesh
	var line_material := StandardMaterial3D.new()
	line_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	line_material.albedo_color = CORNER_COLOUR
	line_material.no_depth_test = true
	_corners.material_override = line_material
	_world.add_child(_corners)
	_world.add_child(_card)
	_world_input = _WorldInput.new(self)
	_world.add_child(_world_input)
	_place = PlaceTool.new(_request, Callable(self, "_on_place_ghost"))
	_array = ArrayTool.new(_request, Callable(self, "_on_array_ghost"))
	_scatter = ScatterTool.new(_request, Callable(self, "_on_scatter_ghost"))
	_place.ended.connect(_on_tool_ended.bind(PLACE))
	_array.ended.connect(_on_tool_ended.bind(ARRAY))
	_scatter.ended.connect(_on_tool_ended.bind(SCATTER))
	_place.placed.connect(func(_id: String, envelope: IpcEnvelope) -> void: _await_commit("object.place", envelope))
	_array.created.connect(func(_id: String, envelope: IpcEnvelope) -> void: _await_commit("generator.create", envelope))
	_scatter.created.connect(func(_id: String, envelope: IpcEnvelope) -> void: _await_commit("generator.create", envelope))
	_scatter.corners_changed.connect(func(_count: int) -> void: _draw_corners())
	_card.spacing_submitted.connect(_on_spacing_submitted)
	_card.density_edited.connect(func(v: float) -> void: _scatter.set_density(v))
	_card.min_distance_edited.connect(func(v: float) -> void: _scatter.set_min_distance(v))
	_card.seed_edited.connect(func(v: int) -> void: _scatter.set_seed(v))
	_layer.patched.connect(_on_layer_patched)
	_gizmo.drag_ended.connect(_on_gizmo_drag_ended)
	_panel.entry_chosen.connect(choose)
	_panel.entry_activated.connect(func(sha: String) -> void:
		choose(sha)
		start_tool(PLACE))
	_import_dialog = ModelImportDialog.new()
	(_shell if _shell != null else self as Node).add_child(_import_dialog)
	_import_dialog.imported.connect(_on_model_imported)
	_pack_dialog = PackImportDialog.new()
	(_shell if _shell != null else self as Node).add_child(_pack_dialog)
	_pack_dialog.imported.connect(_on_pack_imported)
	_panel.import_pack_requested.connect(func() -> void:
		end_tool()
		_pack_dialog.open())
	_panel.new_assembly_requested.connect(func() -> void: open_assembly_editor(""))
	_panel.edit_assembly_requested.connect(func(sha: String) -> void:
		open_assembly_editor(String(_catalogue.entry(sha).get("text", ""))))
	_dock = DockPanel.create(PANEL_ID, tr("Library"), "")
	_dock.placeholder_label().visible = false
	_setup_materials()
	_pages = LibraryPages.new(_panel, _materials_page)
	_dock.body().add_child(_pages)
	_dock.visible = false
	# Parked, hidden, under the editor until the shell's layout places it: never a node outside the tree.
	add_child(_dock)
	_panel.bind(_catalogue, _thumbnails)
	if _shell != null:
		_shell.inspector_panel().rebuilt.connect(_on_inspector_rebuilt)
		_shell.side_cards().add(PANEL_ID, _dock, SideCards.Column.LEFT, {"order": 0, "keep": DOCK_SPLIT, "size": POPOVER_SIZE})
	Backend.document_changed.connect(_on_document_changed)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.selection_changed.connect(_on_selection_changed)
	_refresh_ribbon()


## The project's materials (T-278): the list and what is drawn with it, the page, and the dialog.
func _setup_materials() -> void:
	_materials.setup(_request)
	add_child(_materials)
	_material_tiles.set_request(_request)
	add_child(_material_tiles)
	_material_dialog = MaterialDialog.new()
	_material_dialog.requester = _request
	(_shell if _shell != null else self as Node).add_child(_material_dialog)
	_materials_page.bind(_request, _materials, _material_tiles)
	_materials_page.import_requested.connect(func() -> void:
		end_tool()
		_material_dialog.open_import())
	_materials_page.edit_requested.connect(func(sha: String) -> void: _material_dialog.open_edit(_materials.definition(sha)))
	_material_dialog.saved.connect(func(sha: String) -> void:
		await _materials.refresh()
		_materials_page.choose(sha))


func materials() -> TexturedMaterials:
	return _materials


func materials_page() -> MaterialsPage:
	return _materials_page


func material_dialog() -> MaterialDialog:
	return _material_dialog


func pages() -> LibraryPages:
	return _pages


## Test seam: the Callable `(method, params) -> IpcEnvelope` the editor sends through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")
	_meshes.set_request(_request)
	_layer.set_request(_request)
	_gizmo.set_request(_request)
	_place.set_request(_request)
	_array.set_request(_request)
	_scatter.set_request(_request)
	_materials.set_request(_request)
	_material_tiles.set_request(_request)
	_materials_page.set_request(_request)
	if _material_dialog != null:
		_material_dialog.requester = _request
	if _import_dialog != null:
		_import_dialog.requester = override if override.is_valid() else Callable(_import_dialog, "_backend_request")
	if _assembly_editor != null:
		_assembly_editor.requester = _request


func catalogue() -> LibraryCatalogue:
	return _catalogue


func thumbnails() -> LibraryThumbnails:
	return _thumbnails


func panel() -> LibraryPanel:
	return _panel


func dock() -> DockPanel:
	return _dock


func layer() -> ObjectLayer:
	return _layer


func playback_signals() -> PlaybackSignals:
	return _signals


func meshes() -> ObjectMeshes:
	return _meshes


func ghost() -> PlacementGhost:
	return _ghost


func gizmo() -> ObjectGizmo:
	return _gizmo


func card() -> PlacementCard:
	return _card


func place_tool() -> PlaceTool:
	return _place


func array_tool() -> ArrayTool:
	return _array


func scatter_tool() -> ScatterTool:
	return _scatter


func pack_dialog() -> PackImportDialog:
	return _pack_dialog


func import_dialog() -> ModelImportDialog:
	return _import_dialog


## The assembly editor's window, made the first time it opens; null before.
func assembly_editor() -> AssemblyEditor:
	return _assembly_editor


## Coroutine. Opens the assembly editor on `text` (an assembly's), or on a new assembly when it is empty.
func open_assembly_editor(text: String) -> AssemblyEditor:
	end_tool()
	if _assembly_editor == null:
		_assembly_editor = AssemblyEditor.new(_meshes, _catalogue)
		_assembly_editor.requester = _request
		(_shell if _shell != null else self as Node).add_child(_assembly_editor)
		_assembly_editor.saved.connect(_on_assembly_saved)
	if not _catalogue_loaded:
		await refresh_catalogue()
	if text.is_empty():
		await _assembly_editor.open_new()
	else:
		await _assembly_editor.open_text(text)
	return _assembly_editor


func section() -> ObjectInspectorSection:
	return _section


## The active tool: &"place", &"array", &"scatter", or &"".
func active_tool() -> StringName:
	return _tool


## Another tool started: this one ends, as Esc would (T-199 item 18).
func _on_tool_started(owner: Object) -> void:
	if owner != self and _gizmo.is_dragging():
		_gizmo.cancel()
		_ghost.hide_ghost()
	if owner != self and _tool != &"":
		end_tool()
		_refresh_ribbon()


func chosen() -> String:
	return _chosen


## The time of the last commit from its click or Enter to the patched layer [ms]; -1 before one.
func last_commit_ms() -> float:
	return _last_commit_ms


## The Godot height of the plane the pointer is read on until a ghost gives one (a test or the capture puts it on the track).
func set_pick_height(y: float) -> void:
	_pick_y = y
	_pick_y_known = true


func is_panel_shown() -> bool:
	return _panel_shown


func active_camera() -> Camera3D:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return (manager as CameraManager).active_camera()
	return _world.get_camera_3d() if _world != null else null


## The catalogue kind of a definition's SHA-256, for the layer's groups.
func kind_of(ref: String) -> String:
	return String(_catalogue.entry(ref).get("kind", ""))


## What the interface calls a placed object (T-289): its own name, or its item's title.
func title_of_object(object: Dictionary) -> String:
	return ItemTitle.of_object(object, _catalogue.entry(String(object.get("ref", ""))))


## Coroutine. Reads the catalogue again.
func refresh_catalogue() -> void:
	var envelope: IpcEnvelope = await _request.call("catalogue.list", {})
	if envelope != null and envelope.type == "res":
		_catalogue.set_entries(envelope.result.get("entries", []))
		_catalogue_loaded = true


## Coroutine. Reads the catalogue if it was not read yet, then the objects.
func refresh() -> void:
	if not _catalogue_loaded:
		await refresh_catalogue()
	await _layer.refresh()


func on_command(id: StringName) -> void:
	match id:
		Ribbon.CMD_LIBRARY:
			show_panel(not _panel_shown)
		Ribbon.CMD_PLACE:
			start_tool(PLACE)
		Ribbon.CMD_ARRAY:
			start_tool(ARRAY)
		Ribbon.CMD_SCATTER:
			start_tool(SCATTER)
		Ribbon.CMD_IMPORT_MODEL:
			end_tool()
			_import_dialog.open()
		Ribbon.CMD_IMPORT_PACK:
			end_tool()
			_pack_dialog.open()
		Ribbon.CMD_SNAP_TRACK:
			set_snap_track(not _snap_track)
		Ribbon.CMD_SNAP_HEIGHT:
			_place.cycle_height()
			_refresh_ribbon()
		Ribbon.CMD_SNAP_ATTACH:
			set_snap_attach(not _snap_attach)


func set_snap_track(on: bool) -> void:
	_snap_track = on
	_place.snap_track = on
	_place.snap_changed()
	_refresh_ribbon()


func set_snap_attach(on: bool) -> void:
	_snap_attach = on
	_place.snap_attach = on
	_place.snap_changed()
	_refresh_ribbon()


## Shows or hides the library panel, docked or as a pop-over by the preset.
func show_panel(on: bool) -> void:
	_panel_shown = on
	if on and not _catalogue_loaded:
		refresh_catalogue()
	_place_panel()
	_refresh_ribbon()


## Coroutine. A model was imported and its item made (T-193 Part B): the catalogue is read again, the library opens, and the new item
## is chosen in it, so its row shows with its thumbnail and the tools place it.
func _on_model_imported(item_sha256: String, _item_name: String) -> void:
	await refresh_catalogue()
	show_panel(true)
	choose(item_sha256)


## Coroutine. A pack was imported (T-261): the catalogue is read again, and the status bar names what came in. The panels stay as they
## were (T-268, F377): the import does not open the library, whose rows a pack's items may not even be among.
func _on_pack_imported(result: Dictionary) -> void:
	EventBus.status_message.emit(tr("Imported the pack %s: %s") % [String(result.get("name", "")), PackImportDialog.summary_lines(result)[0]])
	await refresh_catalogue()


## Coroutine. The assembly editor saved an assembly into the project: the catalogue is read again and the assembly is chosen, so the
## tools place it.
func _on_assembly_saved(sha256: String, _assembly_name: String) -> void:
	await refresh_catalogue()
	show_panel(true)
	choose(sha256)


## Picks the item the tools place.
func choose(sha256: String) -> void:
	_chosen = sha256
	if _panel.chosen() != sha256:
		_panel.choose(sha256)


## Starts a tool with the chosen item. Without one, the library opens and the status line says to choose.
func start_tool(tool: StringName) -> bool:
	end_tool()
	var entry := _catalogue.entry(_chosen)
	if entry.is_empty():
		EventBus.status_message.emit(tr("Choose an item in the library first."))
		show_panel(true)
		_refresh_ribbon()
		return false
	if not _pick_y_known:
		_pick_y = _focus_height()
	EventBus.tool_started.emit(self)
	_tool = tool
	match tool:
		PLACE:
			_place.begin(entry)
			_card.set_fields(PlacementCard.Fields.NONE)
		ARRAY:
			_array.begin(entry)
			_card.set_fields(PlacementCard.Fields.NONE)
			_card.set_spacing_text(_array.spacing_text())
		SCATTER:
			_scatter.begin(entry)
			_card.set_fields(PlacementCard.Fields.NONE)
			_card.set_scatter_values(_scatter.density(), _scatter.min_distance(), _scatter.seed_value())
	_update_card()
	_refresh_ribbon()
	return true


## Coroutine. Sends one request as the editor's own, through the test seam: the radial menu's commands (T-274).
func send(method: String, params: Dictionary) -> IpcEnvelope:
	return await _request.call(method, params)


## Picks the selected object up (T-274): it follows the pointer, from where the pointer is now, until a click puts it down or Esc leaves
## it. False when no object is bound or the pointer misses the plane it moves on.
func start_move() -> bool:
	end_tool()
	_sync_selection()
	EventBus.tool_started.emit(self)
	var from := _world.get_mouse_position() if _world != null else _pointer
	return _gizmo.begin_drag(ObjectGizmo.MOVE if _gizmo.is_lrs() else ObjectGizmo.PLANE, from)


func end_tool() -> void:
	var was := _tool
	_tool = &""
	match was:
		PLACE:
			_place.end()
		ARRAY:
			_array.end()
		SCATTER:
			_scatter.end()
	_ghost.hide_ghost()
	_card.hide_card()
	_corner_mesh.clear_surfaces()
	_refresh_ribbon()


## The hit of the pointer at `screen` (3D view pixels): (E, N, H) in 64 bits, or an empty array. A placed object under the pointer
## is hit first when it lies near the pointer's ground hit ([method _near_ground]); otherwise the horizontal plane at the pick height.
func pointer_hit(screen: Vector2) -> PackedFloat64Array:
	var camera := active_camera()
	if camera == null:
		return PackedFloat64Array()
	var ground: Variant = ray_plane_hit(camera, screen, Origin.local_y(_pick_y))
	var picked := _near_ground(_layer.pick(camera, screen), ground)
	var at: Variant = picked["point"] if not picked.is_empty() else ground
	if at == null:
		return PackedFloat64Array()
	return Origin.from_render(at)


## The object [method ObjectLayer.pick] found, kept only when its hit lies within [constant PICK_NEAR_M] of the pointer's ground hit (T-199
## item 11): on a project without terrain a tree at H 0 would otherwise catch clicks far from where the user points. Empty when the
## pointer hits no ground, or no object is near it.
static func _near_ground(picked: Dictionary, ground: Variant) -> Dictionary:
	if picked.is_empty() or ground == null:
		return {}
	var at: Vector3 = picked["point"]
	var across := Vector2(at.x - (ground as Vector3).x, at.z - (ground as Vector3).z)
	return picked if across.length() <= PICK_NEAR_M else {}


## Where the ray of `camera` through `screen` meets the horizontal plane at Godot height `y`: a [Vector3], or null when it runs
## along the plane, away from it, or past the far plane. A perspective and an orthographic (plan) camera alike.
static func ray_plane_hit(camera: Camera3D, screen: Vector2, y: float) -> Variant:
	return PointerRay.plane_hit(camera, screen, y)


## A pointer event of the 3D view, from the view's own input. True when the editor used it.
func handle_world_event(event: InputEvent) -> bool:
	if event is InputEventMouseMotion:
		return _on_motion((event as InputEventMouseMotion).position)
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index != MOUSE_BUTTON_LEFT:
			return false
		if button.pressed:
			return _on_press(button.position, button.ctrl_pressed)
		return _on_release(button.position)
	return false


## A key, from the app's input before the GUI. True when the editor used it.
func handle_key(key: InputEventKey) -> bool:
	if not key.pressed or key.echo:
		return false
	if _gizmo.is_dragging():
		if key.keycode == KEY_ESCAPE:
			_gizmo.cancel()
			_ghost.hide_ghost()
			return true
		return false
	match _tool:
		PLACE:
			match key.keycode:
				KEY_R:
					_place.turn(key.shift_pressed)
					return true
				KEY_H:
					_place.cycle_height()
					_refresh_ribbon()
					return true
				KEY_ESCAPE:
					end_tool()
					return true
		ARRAY:
			match key.keycode:
				KEY_ENTER, KEY_KP_ENTER:
					_commit_array()
					return true
				KEY_ESCAPE:
					end_tool()
					return true
		SCATTER:
			match key.keycode:
				KEY_ENTER, KEY_KP_ENTER:
					_enter_scatter()
					return true
				KEY_BACKSPACE:
					_scatter.remove_last()
					_update_card()
					return true
				KEY_ESCAPE:
					end_tool()
					return true
	return false


func _input(event: InputEvent) -> void:
	if not (event is InputEventKey) or _text_field_has_focus():
		return
	if handle_key(event as InputEventKey):
		get_viewport().set_input_as_handled()


func _on_motion(screen: Vector2) -> bool:
	_pointer = screen
	if _gizmo.is_dragging():
		_gizmo.drag_to(screen)
		return true
	if _tool.is_empty():
		return false
	var hit := pointer_hit(screen)
	if hit.size() == 3:
		match _tool:
			PLACE:
				_place.set_pointer(hit[0], hit[1], hit[2])
			ARRAY:
				_array.set_pointer(hit[0], hit[1], hit[2])
	_card.follow(screen, _world_size())
	return false


func _on_press(screen: Vector2, ctrl: bool) -> bool:
	_pointer = screen
	if _gizmo.is_dragging():
		return true  # an object picked up by start_move: this click's release puts it down
	match _tool:
		PLACE:
			_commit_place(ctrl)
			return true
		ARRAY:
			if _array.click() and _array.stage() == ArrayTool.Stage.ADJUST:
				_card.set_fields(PlacementCard.Fields.SPACING)
			_update_card()
			return true
		SCATTER:
			var hit := pointer_hit(screen)
			if hit.size() == 3:
				_scatter.add_corner(hit[0], hit[1])
			_update_card()
			return true
	var handle := _gizmo.pick(screen)
	if not handle.is_empty():
		_gizmo.begin_drag(handle, screen)
		return true
	var camera := active_camera()
	var picked := {}
	if camera != null:
		var ground_y := _pick_y if _pick_y_known else _focus_height()
		picked = _near_ground(_layer.pick(camera, screen), ray_plane_hit(camera, screen, Origin.local_y(ground_y)))
	if not picked.is_empty():
		Session.selection().select(SelectionState.KIND_OBJECT, String(picked["id"]))
		return true
	return false


func _on_release(_screen: Vector2) -> bool:
	if not _gizmo.is_dragging():
		return false
	_release_gizmo()
	return true


## Coroutine. A click of the Place tool: places where the ghost stands; Ctrl keeps the tool.
func _commit_place(keep: bool) -> void:
	_pending_commit = {"method": "object.place", "usec": Time.get_ticks_usec(), "revision": -1}
	var envelope := await _place.click(keep)
	if envelope == null or envelope.type != "res":
		_pending_commit = {}
		if envelope != null:
			EventBus.status_message.emit(Messages.of_error(envelope.error))


func _commit_array() -> void:
	_pending_commit = {"method": "generator.create", "usec": Time.get_ticks_usec(), "revision": -1}
	var envelope := await _array.commit()
	if envelope == null or envelope.type != "res":
		_pending_commit = {}
		_update_card()


func _enter_scatter() -> void:
	if not _scatter.is_closed():
		if _scatter.close():
			_card.set_fields(PlacementCard.Fields.SCATTER)
		_update_card()
		return
	_pending_commit = {"method": "generator.create", "usec": Time.get_ticks_usec(), "revision": -1}
	var envelope := await _scatter.commit()
	if envelope == null or envelope.type != "res":
		_pending_commit = {}
		_update_card()


func _release_gizmo() -> void:
	_pending_commit = {"method": "object.move", "usec": Time.get_ticks_usec(), "revision": -1}
	var envelope := await _gizmo.release()
	_ghost.hide_ghost()
	if envelope == null or envelope.type != "res":
		_pending_commit = {}
		if envelope != null:
			EventBus.status_message.emit(Messages.of_error(envelope.error))


func _await_commit(method: String, envelope: IpcEnvelope) -> void:
	if _pending_commit.is_empty():
		_pending_commit = {"method": method, "usec": Time.get_ticks_usec()}
	_pending_commit["revision"] = int(envelope.result.get("revision", 0))
	if _layer.revision() >= int(_pending_commit["revision"]):
		_on_layer_patched(0)


func _on_layer_patched(_changed: int) -> void:
	if _pending_commit.is_empty() or int(_pending_commit.get("revision", -1)) < 0:
		_sync_selection()
		return
	if _layer.revision() < int(_pending_commit["revision"]):
		return
	_last_commit_ms = float(Time.get_ticks_usec() - int(_pending_commit["usec"])) / 1000.0
	var method := String(_pending_commit["method"])
	_pending_commit = {}
	commit_drawn.emit(method, _last_commit_ms)
	_sync_selection()


func _on_gizmo_drag_ended(_handle: StringName, envelope: IpcEnvelope) -> void:
	if envelope != null and envelope.type == "res":
		_await_commit("object.move", envelope)


func _on_place_ghost(reply: Dictionary, envelope: IpcEnvelope) -> void:
	var transforms: PackedFloat32Array = envelope.blobs.get("transforms", PackedFloat32Array())
	if reply.get("placement") == null or transforms.is_empty():
		_ghost.hide_ghost()
	else:
		_ghost.show_keyed(reply.get("mesh_keys", []), transforms, not bool(reply.get("height_available", true)))
	_update_card()


func _on_array_ghost(stage: StringName, reply: Dictionary, envelope: IpcEnvelope) -> void:
	var transforms: PackedFloat32Array = envelope.blobs.get("transforms", PackedFloat32Array())
	match stage:
		&"snap":
			if reply.get("placement") == null or transforms.is_empty():
				_ghost.hide_ghost()
			else:
				_ghost.show_keyed(reply.get("mesh_keys", []), transforms)
		&"array":
			_ghost.show_groups(reply.get("groups", []), transforms)
		_:
			pass
	_update_card()


func _on_scatter_ghost(reply: Dictionary, envelope: IpcEnvelope) -> void:
	_ghost.show_groups(reply.get("groups", []), envelope.blobs.get("transforms", PackedFloat32Array()))
	_update_card()


func _on_gizmo_ghost(reply: Dictionary, envelope: IpcEnvelope) -> void:
	var transforms: PackedFloat32Array = envelope.blobs.get("transforms", PackedFloat32Array())
	if reply.get("placement") == null or transforms.is_empty():
		_ghost.hide_ghost()
		return
	_ghost.show_keyed(reply.get("mesh_keys", []), transforms, not bool(reply.get("height_available", true)))


func _on_spacing_submitted(text: String) -> void:
	if not _array.set_spacing_text(text):
		EventBus.status_message.emit(tr("Type a spacing in metres, such as 60, or a table, such as 0: 45; 2000: 60."))
	_update_card()


func _on_tool_ended(tool: StringName) -> void:
	if _tool == tool:
		_tool = &""
		_ghost.hide_ghost()
		_card.hide_card()
		_corner_mesh.clear_surfaces()
		_refresh_ribbon()


## The placement card's title: what the tool does with the chosen item, by the item's title (T-289).
static func card_title(tool_id: StringName, entry: Dictionary) -> String:
	var title := ItemTitle.of_entry(entry)
	match tool_id:
		PLACE:
			return TranslationServer.translate("Place %s") % title
		ARRAY:
			return TranslationServer.translate("Array of %s") % title
		SCATTER:
			return TranslationServer.translate("Scatter %s") % title
	return ""


func _update_card() -> void:
	var title := card_title(_tool, _catalogue.entry(_chosen))
	match _tool:
		PLACE:
			_card.show_lines(title, _place.readout())
		ARRAY:
			_card.show_lines(title, _array.readout())
		SCATTER:
			_card.show_lines(title, _scatter.readout())
		_:
			_card.hide_card()


## The scatter's footprint, drawn tile-local: the node is placed at its first corner, and every vertex is a small offset from it (T-233).
func _draw_corners() -> void:
	_corner_mesh.clear_surfaces()
	var corners := _scatter.corners()
	if corners.size() < 4:
		return
	var h := float(Origin.base_point().z) + _pick_y
	var origin := Origin.to_base64(corners[0], corners[1], h)
	Origin.place(_corners, origin)
	_corner_mesh.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
	for index in corners.size() / 2:
		_corner_mesh.surface_add_vertex(Origin.vector_of(Origin.diff64(Origin.to_base64(corners[2 * index], corners[2 * index + 1], h), origin)))
	_corner_mesh.surface_add_vertex(Origin.vector_of(Origin.diff64(origin, origin)))
	_corner_mesh.surface_end()


## The height of the focus, base-relative (the plane a pointer is read on until a ghost gives one).
func _focus_height() -> float:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return float((manager as CameraManager).focus_point64()[1])
	return 0.0


func _on_document_changed(change: Dictionary) -> void:
	if int(change.get("revision", -1)) > _materials.revision() or bool(change.get("full", false)):
		_materials.refresh()
	if int(change.get("revision", -1)) <= _layer.revision() and not bool(change.get("full", false)):
		return
	await _layer.refresh()


func _on_project_changed(_info: Variant = null) -> void:
	end_tool()
	_gizmo.clear()
	_catalogue_loaded = false
	if Backend.state() == Backend.State.READY:
		_materials.refresh()
		await refresh()
	else:
		_materials.clear()


func _on_selection_changed() -> void:
	_sync_selection()


## Binds the gizmo to the selected object, or clears it.
func _sync_selection() -> void:
	var selection := Session.selection()
	if selection.kind() != SelectionState.KIND_OBJECT or _layer.object(selection.id()).is_empty():
		if not _gizmo.is_dragging():
			_gizmo.clear()
		return
	if _gizmo.is_dragging():
		return
	var transforms := _layer.transforms_of(selection.id())
	_gizmo.bind(_layer.object(selection.id()), transforms[0] if not transforms.is_empty() else Transform3D.IDENTITY, _layer.anchor_of(selection.id()))
	if _section != null and is_instance_valid(_section) and _section.object_id() == selection.id():
		_show_section()


func _on_inspector_rebuilt(kind: StringName, id: String) -> void:
	_section = null
	if kind != InspectorPanel.SUBJECT_OBJECT or _shell == null:
		return
	var content := _shell.inspector_panel().content()
	if content == null or _layer.object(id).is_empty():
		return
	_section = ObjectInspectorSection.new()
	_section.bind(func(method: String, params: Dictionary) -> IpcEnvelope:
		_pending_commit = {"method": method, "usec": Time.get_ticks_usec(), "revision": -1}
		var envelope: IpcEnvelope = await _request.call(method, params)
		if envelope != null and envelope.type == "res" and envelope.result.has("revision"):
			_await_commit(method, envelope)
		else:
			_pending_commit = {}
		return envelope)
	content.add_child(_section)
	_show_section()


func _show_section() -> void:
	var object := _layer.object(Session.selection().id())
	if object.is_empty() or _section == null:
		return
	var generator := {}
	if object.get("generator") != null:
		generator = _layer.generator(String(object["generator"]))
	_section.show_object(object, _catalogue.entry(String(object.get("ref", ""))), generator)
	_shell.inspector_panel().set_subject_title(_section.heading_text())
	_section.show_materials(_materials.definitions(), _layer.material_names_of(String(object.get("id", ""))))


## The shell's placer puts the panel beside the Layers panel (T-214 B, contract 10): docked below it, or in the floating column of cards
## right of the Layers card.
func _place_panel() -> void:
	if _shell == null:
		return
	_shell.side_cards().set_shown(PANEL_ID, _panel_shown)


func _refresh_ribbon() -> void:
	if _shell == null:
		return
	var ribbon := _shell.ribbon()
	ribbon.set_checked(Ribbon.CMD_LIBRARY, _panel_shown)
	ribbon.set_checked(Ribbon.CMD_PLACE, _tool == PLACE)
	ribbon.set_checked(Ribbon.CMD_ARRAY, _tool == ARRAY)
	ribbon.set_checked(Ribbon.CMD_SCATTER, _tool == SCATTER)
	ribbon.set_checked(Ribbon.CMD_SNAP_TRACK, _snap_track)
	ribbon.set_checked(Ribbon.CMD_SNAP_ATTACH, _snap_attach)
	var reference := _place.height_ref if _place != null else ""
	ribbon.relabel(Ribbon.CMD_SNAP_HEIGHT, tr("Height"), height_tip(reference))


## The Height command's tooltip: what it does, and the reference it gives now.
static func height_tip(reference: String) -> String:
	return TranslationServer.translate("The height an object is placed at: the item's own, the top of rail, the formation, the ground, or the pointer's. H changes it.") \
		+ "\n" + TranslationServer.translate("Now: %s") % PlaceTool.height_ref_text(reference)


func _world_size() -> Vector2:
	return Vector2(_world.size) if _world != null else Vector2.ZERO


func _text_field_has_focus() -> bool:
	var focus := get_viewport().gui_get_focus_owner()
	return focus is LineEdit


## Reads the pointer in the 3D view's own tree, as the PI handles do, and hands it to the editor.
class _WorldInput:
	extends Node

	var _editor: LibraryEditor

	func _init(editor: LibraryEditor) -> void:
		name = "LibraryWorldInput"
		_editor = editor

	func _input(event: InputEvent) -> void:
		if _editor.handle_world_event(event):
			get_viewport().set_input_as_handled()

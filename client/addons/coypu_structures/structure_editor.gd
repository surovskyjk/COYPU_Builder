class_name StructureEditor
extends Node
## The structures of the Construct tab (T-195): the Structure… command, its family menu and [StructureTool], the placed structures'
## meshes ([StructureMeshes]) and the Inspector's Structures section under a design ([StructureInspectorSection]).
##
## The rows come from `structure.list`, read again after every `document.changed`: a placement, a change, a deletion, an undo, and a
## design edit the structures followed. [signal structures_changed] names each design whose structures moved, so the composition root
## can tell the profile to read its ground profile and bands again (the structures are drawn there from the backend's layout).

## The structures on the design `alignment_id` changed: placed, moved, deleted or flagged.
signal structures_changed(alignment_id: String)

const TABLE_SPACING_M := 1.0

var _main: Node
var _world: SubViewport
var _shell: UiShell
var _request := Callable()
var _tool := StructureTool.new()
var _meshes := StructureMeshes.new()
var _menu: PopupMenu
var _families: Array = []
var _menu_families: Array = []
var _menu_design := ""
var _rows: Array = []
var _fingerprints: Dictionary = {}
var _refreshing := false
var _refresh_again := false
var _section: StructureInspectorSection
var _refreshes := 0


func _init() -> void:
	name = "StructureEditor"


## Wires the structures into the scene: the tool and the meshes join the 3D view, the Inspector and the ribbon report here.
func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	_request = Callable(Backend, "request")
	_tool.setup(_request, Callable(self, "_active_camera"))
	_meshes.set_request(_request)
	if _world != null:
		_world.add_child(_tool)
		_world.add_child(_meshes)
	_menu = PopupMenu.new()
	_menu.name = "StructureFamilies"
	_menu.id_pressed.connect(_on_family_chosen)
	(_shell as Node if _shell != null else self as Node).add_child(_menu)
	_tool.placed.connect(_on_placed)
	_tool.refused.connect(func(sentence: String) -> void: EventBus.status_message.emit(sentence))
	_tool.cancelled.connect(_refresh_ribbon)
	if _shell != null:
		_shell.inspector_panel().rebuilt.connect(_on_inspector_rebuilt)
	Backend.document_changed.connect(_on_document_changed)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.selection_changed.connect(_refresh_ribbon)
	EventBus.tool_started.connect(_on_tool_started)
	_refresh_ribbon()


## Test seam: the Callable `(method, params) -> IpcEnvelope` the structures send through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")
	_tool.set_request(_request)
	_meshes.set_request(_request)


func tool() -> StructureTool:
	return _tool


func meshes() -> StructureMeshes:
	return _meshes


func family_menu() -> PopupMenu:
	return _menu


## The rows of the last `structure.list`.
func rows() -> Array:
	return _rows


## The families of the last `structure.list`.
func families() -> Array:
	return _families


func refresh_count() -> int:
	return _refreshes


func on_command(id: StringName) -> void:
	if id != Ribbon.CMD_PLACE_STRUCTURE:
		return
	if _tool.is_active():
		_tool.cancel()
		_refresh_ribbon()
		return
	await open_family_menu()


## Coroutine. Opens the menu of the families that serve the target design's mode. Without a design, says how to get one.
func open_family_menu() -> void:
	var design := target_design()
	if design.is_empty():
		EventBus.status_message.emit(tr("Select a design to place a structure on: derive or draw one first."))
		_refresh_ribbon()
		return
	await refresh()
	_menu.clear()
	_menu_families.clear()
	_menu_design = design
	var mode := _mode_of(design)
	for family: Dictionary in _families:
		if not mode.is_empty() and not (family.get("modes", []) as Array).has(mode):
			continue
		var kind := StructureInspectorSection.kind_text(String(family.get("kind", "")))
		_menu.add_item(tr("%s — %s", "kind and family") % [kind, String(family.get("name", ""))], _menu_families.size())
		_menu.set_item_tooltip(_menu_families.size(), String(family.get("description", "")))
		_menu_families.append(family)
	if _menu_families.is_empty():
		EventBus.status_message.emit(tr("No structure family serves this design's mode."))
		_refresh_ribbon()
		return
	_menu.reset_size()
	_menu.position = Vector2i(get_viewport().get_mouse_position()) if get_viewport() != null else Vector2i.ZERO
	_menu.popup()


## Coroutine. Starts the tool on `design_id` (the target design when empty) with the family `family` (its SHA-256 or name).
func start(family: String, design_id: String = "") -> bool:
	var design := design_id if not design_id.is_empty() else target_design()
	if design.is_empty():
		return false
	var table: AlignmentTable = await Session.fetch_alignment_table(design, TABLE_SPACING_M)
	if table == null:
		EventBus.status_message.emit(tr("The design's track could not be read."))
		return false
	var name_of := family
	for entry: Dictionary in _families:
		if String(entry.get("sha256", "")) == family or String(entry.get("name", "")) == family:
			name_of = String(entry.get("name", family))
	EventBus.tool_started.emit(self)
	_tool.begin(design, family, table, name_of)
	EventBus.status_message.emit(_tool.prompt())
	_refresh_ribbon()
	return true


## Another tool started: this one ends, as Esc would (T-199 item 18).
func _on_tool_started(owner: Object) -> void:
	if owner != self and _tool.is_active():
		_tool.cancel()
		_refresh_ribbon()


## The design a structure goes on: the selected design, else the only design of the project.
func target_design() -> String:
	var designs: Array[String] = []
	var selected := Session.selection().id() if Session.selection().kind() == SelectionState.KIND_ALIGNMENT else ""
	for entry: Dictionary in Session.alignments():
		if not bool(entry.get("design", false)):
			continue
		var id := String(entry.get("alignment_id", ""))
		designs.append(id)
		var source: Variant = entry.get("source_alignment_id")
		if id == selected or not selected.is_empty() and source is String and source == selected:
			return id
	return designs[0] if designs.size() == 1 else ""


## Coroutine. Reads `structure.list` again, shows its meshes, and names the designs whose structures changed.
func refresh() -> void:
	if _refreshing:
		_refresh_again = true
		return
	_refreshing = true
	while true:
		_refresh_again = false
		await _refresh_once()
		if not _refresh_again or not is_instance_valid(self):
			break
	_refreshing = false


func _refresh_once() -> void:
	var envelope: IpcEnvelope = await _request.call("structure.list", {})
	if not is_instance_valid(self) or envelope == null or envelope.type != "res":
		return
	_refreshes += 1
	_rows = envelope.result.get("structures", [])
	_families = envelope.result.get("families", [])
	var prints := {}
	for row: Dictionary in _rows:
		var aid := String(row.get("alignment_id", ""))
		prints[aid] = String(prints.get(aid, "")) + JSON.stringify(row)
	var changed: Array[String] = []
	for aid: String in prints:
		if prints[aid] != _fingerprints.get(aid, ""):
			changed.append(aid)
	for aid: String in _fingerprints:
		if not prints.has(aid):
			changed.append(aid)
	_fingerprints = prints
	_refresh_section()
	for aid in changed:
		structures_changed.emit(aid)
	await _meshes.show_structures(_shown_rows())


## The rows laid out in the 3D view: those on a track and not flagged.
func _shown_rows() -> Array:
	var shown: Array = []
	for row: Dictionary in _rows:
		if (row.get("flags", []) as Array).is_empty():
			shown.append(row)
	return shown


func _on_document_changed(change: Dictionary) -> void:
	await refresh()
	# A design edit that left its structures' rows as they were (a vertical edit under a bridge) still moves their meshes.
	for id: Variant in change.get("changed", []):
		if _fingerprints.has(String(id)):
			await _meshes.refetch_on(String(id))


func _on_project_changed() -> void:
	_tool.cancel()
	_fingerprints.clear()
	_meshes.clear()
	await refresh()


func _on_placed(structure_id: String) -> void:
	EventBus.status_message.emit(tr("Structure placed. Undo removes it."))
	_refresh_ribbon()
	await refresh()
	if not structure_id.is_empty():
		Session.selection().select(SelectionState.KIND_ALIGNMENT, _tool.design_id())


func _on_family_chosen(index: int) -> void:
	if index < 0 or index >= _menu_families.size():
		return
	var family: Dictionary = _menu_families[index]
	await start(String(family.get("sha256", "")), _menu_design)


func _on_inspector_rebuilt(kind: StringName, id: String) -> void:
	_section = null
	if kind != &"alignment" or _shell == null:
		return
	var design := ""
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)) and String(entry.get("alignment_id", "")) == id:
			design = id
	if design.is_empty():
		return
	var content := _shell.inspector_panel().content()
	if content == null:
		return
	_section = StructureInspectorSection.new()
	_section.set_meta(&"design", design)
	_section.delete_requested.connect(_on_delete_requested)
	content.add_child(_section)
	_refresh_section()


func _refresh_section() -> void:
	if _section == null or not is_instance_valid(_section):
		return
	var design := String(_section.get_meta(&"design", ""))
	var on_design: Array = []
	for row: Dictionary in _rows:
		if String(row.get("alignment_id", "")) == design:
			on_design.append(row)
	_section.show_rows(on_design)


func section() -> StructureInspectorSection:
	return _section if _section != null and is_instance_valid(_section) else null


func _on_delete_requested(structure_id: String) -> void:
	var envelope: IpcEnvelope = await _request.call("structure.delete", {"ids": [structure_id]})
	if envelope == null or envelope.type != "res":
		var message := tr("The structure could not be deleted.")
		if envelope != null:
			message = Messages.of_error(envelope.error) if envelope.error.has("message") else message
		EventBus.status_message.emit(message)


func _mode_of(design: String) -> String:
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == design:
			return String(entry.get("mode", ""))
	return ""


func _refresh_ribbon() -> void:
	if _shell == null or _shell.ribbon() == null:
		return
	_shell.ribbon().set_checked(Ribbon.CMD_PLACE_STRUCTURE, _tool.is_active())


func _active_camera() -> Camera3D:
	if _main != null and _main.has_method("camera_manager"):
		var manager: Variant = _main.call("camera_manager")
		if manager != null:
			return (manager as CameraManager).active_camera()
	return null

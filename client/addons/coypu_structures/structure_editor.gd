class_name StructureEditor
extends Node
## The structures of the Model tab (T-195): the Structure… command, its family menu and [StructureTool], the placed structures'
## meshes ([StructureMeshes]) and the Inspector's Structures section under a design ([StructureInspectorSection]).
##
## The rows come from `structure.list`, read again after every `document.changed`: a placement, a change, a deletion, an undo, and a
## design edit the structures followed. [signal structures_changed] names each design whose structures moved, so the composition root
## can tell the profile to read its ground profile and bands again (the structures are drawn there from the backend's layout).
##
## T-257: while the tool runs, its card shows the chosen family's parameters ([StructureParameterForm]), which the previews and the
## placement carry. The family menu lists the project's own families under "Imported" and ends with "Import family…", which sends a
## family file through `catalogue.import`. Edit on an Inspector row opens [StructureEditForm]: the tool shows the edit's ghost, and
## Apply sends `structure.set`, one history entry.
##
## A click on a structure in the 3D view selects it (T-260, contract 6: [method pick], joined to the view's clicks by the composition
## root): the Inspector shows the Structures section with that structure's row, and its edit opens there ([method edit_structure]).

## The structures on the design `alignment_id` changed: placed, moved, deleted or flagged.
signal structures_changed(alignment_id: String)
## A family file was imported (`message` empty) or refused (`message` the sentence shown).
signal family_imported(message: String)

const TABLE_SPACING_M := 1.0
const PANEL_ID := &"structure_parameters"
const CARD_ORDER := 2
const DOCK_SPLIT := 0.45
const CARD_SIZE := Vector2(320.0, 420.0)
## The family menu's item that opens the import dialog: far above any family's index.
const IMPORT_ID := 100000
const FAMILY_FILTERS := "*.yaml, *.yml"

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
var _form := StructureParameterForm.new()
var _dock: DockPanel
var _card_shown := false
var _file_dialog: FileDialog
var _import_message := ""
var _editing := ""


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
	Session.layers().define(StructureMeshes.LAYER_ID, "Structures")
	if _world != null:
		_world.add_child(_tool)
		_world.add_child(_meshes)
	_menu = PopupMenu.new()
	_menu.name = "StructureFamilies"
	_menu.id_pressed.connect(_on_family_chosen)
	(_shell as Node if _shell != null else self as Node).add_child(_menu)
	_file_dialog = FileDialog.new()
	_file_dialog.name = "ImportStructureFamily"
	_file_dialog.title = tr("Import structure family")
	_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.filters = PackedStringArray(["%s ; %s" % [FAMILY_FILTERS, tr("Structure families")]])
	_file_dialog.file_selected.connect(func(path: String) -> void: import_family_file(path))
	add_child(_file_dialog)
	_form.changed.connect(_on_form_changed)
	_dock = DockPanel.create(PANEL_ID, tr("Structure"), "")
	_dock.placeholder_label().visible = false
	_dock.body().add_child(_form)
	_dock.visible = false
	# Parked, hidden, under the editor until the shell's layout places it: never a node outside the tree.
	add_child(_dock)
	_tool.placed.connect(_on_placed)
	_tool.refused.connect(func(sentence: String) -> void: EventBus.status_message.emit(sentence))
	_tool.cancelled.connect(_on_tool_cancelled)
	if _shell != null:
		_shell.side_cards().add(PANEL_ID, _dock, SideCards.Column.LEFT, {"order": CARD_ORDER, "keep": DOCK_SPLIT, "size": CARD_SIZE})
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


## The tool's parameter form (T-257): the chosen family's parameters while the tool runs.
func parameter_form() -> StructureParameterForm:
	return _form


func parameter_card() -> DockPanel:
	return _dock


func card_shown() -> bool:
	return _card_shown


func import_dialog() -> FileDialog:
	return _file_dialog


## The id of the structure being edited, or "".
func editing() -> String:
	return _editing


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
	if _tool.is_active() and not _tool.is_editing():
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
	for group: Array in menu_groups(_families, mode):
		if group.is_empty():
			continue
		if String((group[0] as Dictionary).get("source", "")) == "project":
			_menu.add_separator(tr("Imported"))
		for family: Dictionary in group:
			_menu.add_item(family_title(family), _menu_families.size())
			_menu.set_item_tooltip(_menu.item_count - 1, String(family.get("description", "")))
			_menu_families.append(family)
	if _menu_families.is_empty():
		EventBus.status_message.emit(tr("No structure family serves this design's mode."))
	_menu.add_separator()
	_menu.add_item(tr("Import family…"), IMPORT_ID)
	_menu.set_item_tooltip(_menu.item_count - 1, tr("Add a structure family file to the project: it is listed under Imported."))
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
	_end_edit()
	EventBus.tool_started.emit(self)
	_tool.begin(design, family, table, name_of)
	_form.show_specs(family_of(family).get("specs", []) as Array, {}, true)
	_tool.set_parameters(_form.overrides(), _form.side_from_click())
	_set_card_shown(true)
	EventBus.status_message.emit(_tool.prompt())
	_refresh_ribbon()
	return true


## A family's name with its kind, as the menus list it.
static func family_title(family: Dictionary) -> String:
	return String(TranslationServer.translate("%s — %s", "kind and family")) % [
		StructureInspectorSection.kind_text(String(family.get("kind", ""))), String(family.get("name", ""))]


## The families of `families` that serve `mode` (all when it is empty), as the menu groups them: the built-in ones, then the project's
## own (imported) ones.
static func menu_groups(families: Array, mode: String) -> Array:
	var builtin: Array = []
	var imported: Array = []
	for family: Dictionary in families:
		if not mode.is_empty() and not (family.get("modes", []) as Array).has(mode):
			continue
		(imported if String(family.get("source", "")) == "project" else builtin).append(family)
	return [builtin, imported]


## The family whose SHA-256 or name is `family` among the last `structure.list`'s, or {}.
func family_of(family: String) -> Dictionary:
	for entry: Dictionary in _families:
		if String(entry.get("sha256", "")) == family or String(entry.get("name", "")) == family:
			return entry
	return {}


## Coroutine. Sends the family file at `path` through `catalogue.import`; the family is then listed under Imported.
func import_family_file(path: String) -> void:
	var text := FileAccess.get_file_as_string(path)
	if text.is_empty() and FileAccess.get_open_error() != OK:
		_import_message = tr("The file could not be read.")
		EventBus.status_message.emit(_import_message)
		family_imported.emit(_import_message)
		return
	await import_family_text(text)


## Coroutine. Sends the family file `text` through `catalogue.import`.
func import_family_text(text: String) -> void:
	var envelope: IpcEnvelope = await _request.call("catalogue.import", {"text": text})
	if envelope == null or envelope.type != "res":
		_import_message = Messages.of_error(envelope.error) if envelope != null else tr("The family could not be imported.")
		EventBus.status_message.emit(_import_message)
		family_imported.emit(_import_message)
		return
	_import_message = ""
	await refresh()
	EventBus.status_message.emit(tr("Imported the structure family “%s”. Structure… lists it under Imported.") % String(envelope.result.get("name", "")))
	family_imported.emit("")


func _set_card_shown(shown: bool) -> void:
	_card_shown = shown
	if _shell != null:
		_shell.side_cards().set_shown(PANEL_ID, shown)


func _on_form_changed() -> void:
	if _tool.is_active() and not _tool.is_editing():
		_tool.set_parameters(_form.overrides(), _form.side_from_click())


func _on_tool_cancelled() -> void:
	_set_card_shown(false)
	if not _editing.is_empty():
		_editing = ""
		if section() != null:
			section().close_edit()
	_refresh_ribbon()


## Coroutine. Opens the edit of the structure `structure_id` (a row of the last `structure.list`): its form in the Inspector, and the
## tool's ghost of the edit.
func edit_structure(structure_id: String) -> bool:
	var row := {}
	for entry: Dictionary in _rows:
		if String(entry.get("id", "")) == structure_id:
			row = entry
	var family_ref: Variant = row.get("family")
	if row.is_empty() or not family_ref is String:
		return false
	var family := family_of(String(family_ref))
	var design := String(row.get("alignment_id", ""))
	var table: AlignmentTable = await Session.fetch_alignment_table(design, TABLE_SPACING_M)
	if table == null:
		EventBus.status_message.emit(tr("The design's track could not be read."))
		return false
	if _tool.is_active():
		_tool.cancel()
	EventBus.tool_started.emit(self)
	_editing = structure_id
	_tool.begin_edit(design, String(family_ref), table, String(row.get("family_name", "")), float(row.get("s_from", 0.0)),
		float(row.get("s_to", 0.0)), row.get("parameters", {}) as Dictionary)
	if section() != null:
		section().open_edit(row, family)
	EventBus.status_message.emit(_tool.prompt())
	_refresh_ribbon()
	return true


## Coroutine. Sends the edit as one `structure.set`: its range and its parameters (the values that differ from the family's).
func apply_edit(s_from: float, s_to: float, parameters: Dictionary) -> IpcEnvelope:
	if _editing.is_empty():
		return null
	var envelope: IpcEnvelope = await _request.call("structure.set", {
		"id": _editing, "s_from": s_from, "s_to": s_to, "parameters": parameters,
	})
	if envelope == null or envelope.type != "res":
		var message := Messages.of_error(envelope.error) if envelope != null else tr("The structure could not be changed.")
		if section() != null:
			section().edit_form().show_error(message)
		EventBus.status_message.emit(message)
		return envelope
	_end_edit()
	EventBus.status_message.emit(tr("Structure changed. Undo brings the old one back."))
	await refresh()
	return envelope


func _end_edit() -> void:
	if _editing.is_empty():
		return
	_editing = ""
	_tool.end_edit()
	if section() != null:
		section().close_edit()
	_refresh_ribbon()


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
	_editing = ""
	_fingerprints.clear()
	_meshes.clear()
	await refresh()


func _on_placed(structure_id: String) -> void:
	_set_card_shown(false)
	Session.layers().set_visible(StructureMeshes.LAYER_ID, true)
	EventBus.status_message.emit(tr("Structure placed. Undo removes it."))
	_refresh_ribbon()
	await refresh()
	if not structure_id.is_empty():
		Session.selection().select(SelectionState.KIND_ALIGNMENT, _tool.design_id())


func _on_family_chosen(index: int) -> void:
	if index == IMPORT_ID:
		_file_dialog.popup_centered_ratio(0.6)
		return
	if index < 0 or index >= _menu_families.size():
		return
	var family: Dictionary = _menu_families[index]
	await start(String(family.get("sha256", "")), _menu_design)


## The pick of a click in the 3D view (T-260): the ray from `from` along `direction` (global space) on the structures shown, as
## [method ContextPicker.add_source] takes it: `{t, select}`, or `{}`.
func pick(from: Vector3, direction: Vector3) -> Dictionary:
	var hit := _meshes.pick_ray(from, direction)
	if hit.is_empty():
		return {}
	var id := String(hit["id"])
	return {"t": float(hit["t"]), "select": func() -> void: select_structure(id)}


## Selects the picked structure and opens its edit (T-257's [method edit_structure]). The Inspector's Structures section of the
## structure comes with the rebuild the selection queues, which keeps the edit and opens its form there. A click on a structure in the
## cross-section selects it through this too (T-262).
func select_structure(id: String) -> void:
	Session.selection().select(SelectionState.KIND_STRUCTURE, id)
	await edit_structure(id)


func _on_inspector_rebuilt(kind: StringName, id: String) -> void:
	_section = null
	var kept := kind == SelectionState.KIND_STRUCTURE and _editing == id
	if not _editing.is_empty() and not kept:
		_end_edit()
	if kind == SelectionState.KIND_STRUCTURE and _shell != null and _shell.inspector_panel().content() != null:
		var picked := StructureInspectorSection.new()
		picked.set_meta(&"structure", id)
		picked.hide_title()
		_shell.inspector_panel().content().add_child(picked)
		attach_section(picked, String(_row_of(id).get("alignment_id", "")))
		var shown := _row_of(id)
		_shell.inspector_panel().set_subject_title(InspectorPanel.titled(StructureInspectorSection.kind_text(String(shown.get("kind", ""))), String(shown.get("name", ""))))
		if kept:
			_reopen_edit()
		return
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
	var added := StructureInspectorSection.new()
	content.add_child(added)
	attach_section(added, design)


## Makes `added` the Inspector's Structures section of the design `design`: its rows, its deletions and its edits come here. The
## Inspector's rebuild calls it; a test calls it with a section of its own.
func attach_section(added: StructureInspectorSection, design: String) -> void:
	_section = added
	_section.set_meta(&"design", design)
	_section.delete_requested.connect(_on_delete_requested)
	_section.edit_requested.connect(func(structure_id: String) -> void: edit_structure(structure_id))
	var form := _section.edit_form()
	form.edited.connect(func(s_from: float, s_to: float, parameters: Dictionary) -> void: _tool.edit_to(s_from, s_to, parameters))
	form.applied.connect(func(s_from: float, s_to: float, parameters: Dictionary) -> void: apply_edit(s_from, s_to, parameters))
	form.cancelled.connect(_end_edit)
	_refresh_section()


## The row of the structure `structure_id` in the last `structure.list`, or `{}`.
func _row_of(structure_id: String) -> Dictionary:
	for entry: Dictionary in _rows:
		if String(entry.get("id", "")) == structure_id:
			return entry
	return {}


## The edit in progress, its form opened again in the Inspector's new Structures section (the picked structure's, T-260).
func _reopen_edit() -> void:
	var row := _row_of(_editing)
	if row.is_empty() or section() == null:
		return
	section().open_edit(row, family_of(String(row.get("family", ""))))


func _refresh_section() -> void:
	if _section == null or not is_instance_valid(_section):
		return
	var design := String(_section.get_meta(&"design", ""))
	var picked := String(_section.get_meta(&"structure", ""))
	var on_design: Array = []
	for row: Dictionary in _rows:
		var shown := (String(row.get("id", "")) == picked) if not picked.is_empty() else (String(row.get("alignment_id", "")) == design)
		if shown:
			on_design.append(row)
	_section.show_rows(on_design)


func section() -> StructureInspectorSection:
	return _section if _section != null and is_instance_valid(_section) else null


## Coroutine. Deletes the structure `structure_id`: one `structure.delete`, one history entry (T-274: the radial menu's Delete).
func delete_structure(structure_id: String) -> void:
	await _on_delete_requested(structure_id)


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

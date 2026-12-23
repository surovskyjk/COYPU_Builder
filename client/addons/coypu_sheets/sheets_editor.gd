class_name SheetsEditor
extends Node
## The Sheets feature (T-221 A): the node `main.gd` adds. It holds the [SheetsSession], adds the [SheetsPage] to the shell as the page
## `sheets` ([method UiShell.add_view_page]), and routes the Drawings group's commands from the ribbon's `command_invoked`:
## - **Sheets** shows the page in the 3D view's place, or the view again; its check follows the page shown;
## - **Generate set…** opens the [SetGenerationDialog], then shows the first sheet of the set; the sheet list's Regenerate… opens it for
##   a set that is generated again in place (T-268);
## - **New sheet** opens the page's New sheet dialog for the current set;
## - **Export…** opens the [DrawingExportDialog] with the list's selection and its set;
## - **Import template…** opens the [TemplateImport]'s file dialog;
## - **Model as DXF…** opens the [ModelDxfDialog] (T-283).

const PAGE_ID := &"sheets"
const COMMANDS: Array[StringName] = [
	Ribbon.CMD_SHEETS, Ribbon.CMD_SHEETS_GENERATE, Ribbon.CMD_SHEETS_NEW_SHEET, Ribbon.CMD_SHEETS_EXPORT, Ribbon.CMD_SHEETS_IMPORT_TEMPLATE,
	Ribbon.CMD_MODEL_DXF,
]

var _shell: UiShell
var _session := SheetsSession.new()
var _page := SheetsPage.new()
var _generate := SetGenerationDialog.new()
var _export := DrawingExportDialog.new()
var _import := TemplateImport.new()
var _model_dxf := ModelDxfDialog.new()


func _init() -> void:
	name = "SheetsEditor"


func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE:
		for node: Variant in [_page, _generate, _export, _model_dxf]:
			if is_instance_valid(node) and not (node as Node).is_inside_tree():
				(node as Node).free()


## `main` and `world` are taken as the other editors take them; the sheets need neither.
func setup(_main: Node, _world: SubViewport, shell: UiShell) -> void:
	_shell = shell
	add_child(_session)
	add_child(_import)
	_page.setup(_session)
	_page.sheet_requested.connect(show_sheet)
	_page.regenerate_requested.connect(open_regenerate)
	_page.list_width_chosen.connect(_on_list_width_chosen)
	_generate.setup(_session)
	_generate.generated.connect(_on_generated)
	_export.exported.connect(func(_files: PackedStringArray, summary: String) -> void: EventBus.status_message.emit(summary))
	_export.sheet_chosen.connect(show_sheet)
	_import.imported.connect(func(_result: Dictionary, summary: String) -> void: EventBus.status_message.emit(summary))
	# A design made while the Generate set dialog is open is offered at once.
	EventBus.alignments_changed.connect(_on_alignments_changed)
	var host := _shell as Node if _shell != null else self as Node
	host.add_child(_generate)
	host.add_child(_export)
	_model_dxf.exported.connect(func(_path: String, summary: String) -> void: EventBus.status_message.emit(summary))
	host.add_child(_model_dxf)
	_import.setup(_session, host)
	if _shell != null:
		_shell.add_view_page(PAGE_ID, _page)
		_page.set_free_area(_page_free_area)
		if _shell.settings() != null:
			_page.set_list_width(_shell.settings().sheet_list_width())
		_shell.view_page_changed.connect(_on_view_page_changed)
	else:
		add_child(_page)


func session() -> SheetsSession:
	return _session


func page() -> SheetsPage:
	return _page


func generation_dialog() -> SetGenerationDialog:
	return _generate


func export_dialog() -> DrawingExportDialog:
	return _export


func model_dxf_dialog() -> ModelDxfDialog:
	return _model_dxf


func template_import() -> TemplateImport:
	return _import


## The windows this feature opens; while one is shown it holds the keys.
func windows() -> Array[Window]:
	var found: Array[Window] = [_generate, _export, _model_dxf]
	found.append_array(_import.windows())
	found.append_array(_page.windows())
	return found


func is_page_shown() -> bool:
	return _shell != null and _shell.shown_view_page() == PAGE_ID


## Shows the Sheets page (`on`) in the 3D view's place, or the 3D view again.
func show_page(on: bool) -> void:
	if _shell == null:
		_session.set_page_shown(on)
		return
	_shell.show_view_page(PAGE_ID if on else UiShell.WORLD_PAGE)


## Shows `sheet_id` on the page, showing the page first.
func show_sheet(sheet_id: String) -> void:
	if sheet_id.is_empty():
		return
	_page.show_sheet(sheet_id)
	if is_page_shown() or _shell == null:
		_session.show_sheet(sheet_id)
		return
	# Showing the page composes the shown sheet, so the sheet is only chosen here: one compose, not one cancelled by the next.
	_session.show_sheet(sheet_id, false)
	show_page(true)


func on_command(id: StringName) -> void:
	match id:
		Ribbon.CMD_SHEETS:
			show_page(not is_page_shown())
		Ribbon.CMD_SHEETS_GENERATE:
			_generate.open(Session.alignments(), _active_alignment())
		Ribbon.CMD_SHEETS_NEW_SHEET:
			if not is_page_shown():
				show_page(true)
			_page.open_new_sheet("")
		Ribbon.CMD_SHEETS_EXPORT:
			var set_id := _page.sheet_list().current_set()
			_export.sheet_names = _sheet_names()
			_export.open(_page.sheet_list().selected_sheet_ids(), set_id, String(_session.sheet_set(set_id).get("name", "")))
		Ribbon.CMD_SHEETS_IMPORT_TEMPLATE:
			_import.open()
		Ribbon.CMD_MODEL_DXF:
			_model_dxf.open(Session.alignments())


## Every sheet's label in the list by its id, as the export's issues name it (T-291).
func _sheet_names() -> Dictionary:
	var names := {}
	for entry: Dictionary in _session.sets():
		for summary: Variant in entry.get("sheets", []):
			if summary is Dictionary:
				names[String((summary as Dictionary).get("id", ""))] = SheetList.sheet_label(summary)
	return names


## Coroutine (T-282). Shows the wiring scheme's sheet: the first sheet with such a viewport, or a new one that holds nothing else, in the
## current set, or in a set of its own when the project has none.
func open_wiring_scheme() -> void:
	await WiringSheet.new(_session, _page.sheet_list().current_set()).open(show_sheet)


## Opens the Generate set dialog to generate the set `set_id` again in place (T-268), its name, codes and title block kept.
func open_regenerate(set_id: String) -> void:
	var listed := _session.sheet_set(set_id)
	if listed.is_empty():
		return
	_generate.open_regenerate(Session.alignments(), _active_alignment(), set_id, String(listed.get("name", "")))


## The page's area that no panel or card covers: the shell's free view rectangle, in the page's own pixels.
func _page_free_area() -> Rect2:
	if _shell == null:
		return Rect2()
	var free := _shell.free_view_rect()
	var origin := _shell.view_rect().position - _page.get_global_rect().position
	return Rect2(free.position + origin, free.size)


## The selected alignment, when the selection is one: the dialog chooses it first.
func _active_alignment() -> String:
	var selection := Session.selection()
	return selection.id() if selection.kind() == SelectionState.KIND_ALIGNMENT else ""


## The width the user dragged the sheet list to is kept for the next session (T-284).
func _on_list_width_chosen(width: float) -> void:
	if _shell != null and _shell.settings() != null:
		_shell.settings().set_sheet_list_width(width)
		_shell.settings().save()


func _on_generated(result: Dictionary) -> void:
	var ids: Array = result.get("sheet_ids", [])
	if not ids.is_empty():
		show_sheet(String(ids[0]))


func _on_alignments_changed() -> void:
	if _generate.visible:
		_generate.update_alignments(Session.alignments())


func _on_view_page_changed(id: StringName) -> void:
	var shown := id == PAGE_ID
	_session.set_page_shown(shown)
	if _shell.ribbon() != null:
		_shell.ribbon().set_checked(Ribbon.CMD_SHEETS, shown)
	if shown and not _page.shown_sheet().is_empty():
		_page.show_sheet(_page.shown_sheet())

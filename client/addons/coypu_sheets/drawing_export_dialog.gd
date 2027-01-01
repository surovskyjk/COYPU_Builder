class_name DrawingExportDialog
extends ConfirmationDialog
## "Export…" of the Drawings tab (T-221 A, contract 6): writes the selected sheets, or the whole set, as PDF, DXF, SVG and PNG files with
## `drawing.export`, one job per format in turn, and lists the files written and the issues of the sheets in them ([ExportIssues], T-291).
##
## Rules this dialog enforces, as the IFC export does (T-227):
## - The path is checked before anything is sent: absolute, and neither `res://` nor `user://` ([method build_params]). Each format writes
##   the path with its own extension; several SVG or PNG sheets write one file per sheet beside it. A PNG has its own resolution.
## - Existing files are replaced only with the overwrite box ticked; `overwrite: true` is never assumed.
## - Each export is a job: its `job.progress` events update the progress line, and Cancel sends `job.cancel` and stops the formats left.
## - A refusal is shown in the dialog as its key's sentence ([Messages]), and the dialog stays open.
## - "Open folder" opens the folder of the files through [member folder_opener], which a test replaces.

## The exports have finished. `files` lists every file written, `summary` is the status-bar line.
signal exported(files: PackedStringArray, summary: String)
## A sheet was chosen in the list of the issues.
signal sheet_chosen(sheet_id: String)

const FORMATS: Array[String] = ["pdf", "dxf", "svg", "png"]
## The formats that write one file per sheet, and the resolutions of a PNG in dots per inch.
const PER_SHEET_FORMATS: Array[String] = ["svg", "png"]
const RESOLUTIONS: Array[int] = [150, 300, 600]
const DEFAULT_RESOLUTION := 300
const SCOPE_SELECTION := "selection"
const SCOPE_SET := "set"
## The scenario set (20 to 25 sheets) is written in at most 60 s (ADR 0023 §11); the wait is a backstop.
const EXPORT_TIMEOUT_SEC := 900.0
const CANCELLED_CODE := "E_CANCELLED"
const WIDTH_PX := 640
const FILES_HEIGHT_PX := 140.0

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	if method == "job.cancel":
		return await Backend.cancel_job(String(params.get("job_id", "")))
	return await Backend.request(method, params, EXPORT_TIMEOUT_SEC)
## `func() -> String`: a new job id. Tests replace it.
var job_ids: Callable = func() -> String: return Backend.new_job_id()
## `func(folder: String) -> void`: opens a folder in the system's file manager. Tests replace it, so no test opens one.
var folder_opener: Callable = func(folder: String) -> void: OS.shell_open(folder)
## The names of the sheets by id, for the list of the issues.
var sheet_names := {}

var _selection := PackedStringArray()
var _set_id := ""
var _set_name := ""
var _scope: OptionButton
var _formats := {}  # format -> CheckBox
var _resolution: OptionButton
var _path: LineEdit
var _browse: Button
var _overwrite: CheckBox
var _note: Label
var _error: Label
var _progress: Label
var _cancel_job: Button
var _files: ItemList
var _open_folder: Button
var _issues: ExportIssues
var _file_dialog: FileDialog
var _busy := false
var _cancelled := false
var _job_id := ""
var _format := ""
var _written := PackedStringArray()


func _init() -> void:
	name = "DrawingExportDialog"
	title = tr("Export drawings")
	ok_button_text = tr("Export")
	cancel_button_text = tr("Close")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(func() -> void: run_export())


func _ready() -> void:
	if not Backend.job_progress.is_connected(_on_job_progress):
		Backend.job_progress.connect(_on_job_progress)


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## `path` with the extension of `format`, replacing the one it has.
static func path_for(path: String, format: String) -> String:
	var base := path.get_basename() if not path.get_extension().is_empty() else path
	return "%s.%s" % [base, format]


## Checks `form` and turns it into one `drawing.export` params dictionary per format, in the order of [constant FORMATS]. Keys of
## `form`: `path`, `formats` (an array of format names), `scope` (selection or set), `sheet_ids`, `sheet_set_id`, `overwrite` and `dpi`
## (a PNG's resolution).
## Returns `{"ok": true, "jobs": [params, ...]}` or `{"ok": false, "error": sentence}`.
static func build_params(form: Dictionary) -> Dictionary:
	var path := String(form.get("path", "")).strip_edges()
	if path.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose where to save the drawings first.")}
	if not path.is_absolute_path() or path.begins_with("res://") or path.begins_with("user://"):
		return {"ok": false, "error": TranslationServer.translate("Enter the full path of the file, including its folder.")}
	var chosen: Array = form.get("formats", [])
	var formats: Array[String] = []
	for format: String in FORMATS:
		if chosen.has(format):
			formats.append(format)
	if formats.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose at least one format.")}
	var scope := String(form.get("scope", SCOPE_SELECTION))
	var sheet_ids := PackedStringArray(form.get("sheet_ids", PackedStringArray()))
	var set_id := String(form.get("sheet_set_id", ""))
	if scope == SCOPE_SELECTION and sheet_ids.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Select the sheets to export in the list, or export the whole set.")}
	if scope == SCOPE_SET and set_id.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose a sheet set to export.")}
	var jobs: Array[Dictionary] = []
	for format in formats:
		var params := {"path": path_for(path, format), "format": format, "overwrite": bool(form.get("overwrite", false))}
		if scope == SCOPE_SELECTION:
			params["sheet_ids"] = Array(sheet_ids)
		else:
			params["sheet_set_id"] = set_id
		if format == "png":
			params["dpi"] = int(form.get("dpi", DEFAULT_RESOLUTION))
		jobs.append(params)
	return {"ok": true, "jobs": jobs}


## The note under the path: the files each format writes. Several SVG or PNG sheets write one file per sheet beside the path.
static func files_note(path: String, formats: Array, sheets: int) -> String:
	if path.strip_edges().is_empty():
		return ""
	var parts := PackedStringArray()
	for format: String in FORMATS:
		if formats.has(format):
			parts.append(path_for(path.strip_edges(), format).get_file())
	var note := TranslationServer.translate("Writes %s.") % ", ".join(parts)
	for format: String in PER_SHEET_FORMATS:
		if formats.has(format) and sheets > 1:
			var stem := path_for(path.strip_edges(), format).get_file().get_basename()
			note += " " + TranslationServer.translate("%s writes one file per sheet beside the path: %s-1.%s, %s-2.%s and so on.") % [
				format.to_upper(), stem, format, stem, format]
	return note


# --- dialog -----------------------------------------------------------------------------------------------

func scope_choice() -> OptionButton:
	return _scope


func format_check(format: String) -> CheckBox:
	return _formats.get(format) as CheckBox


func resolution_choice() -> OptionButton:
	return _resolution


func path_field() -> LineEdit:
	return _path


func overwrite_check() -> CheckBox:
	return _overwrite


func note_text() -> String:
	return _note.text


func error_text() -> String:
	return _error.text if _error.visible else ""


func progress_text() -> String:
	return _progress.text if _progress.visible else ""


func cancel_job_button() -> Button:
	return _cancel_job


func files_list() -> ItemList:
	return _files


func issues_list() -> ExportIssues:
	return _issues


func open_folder_button() -> Button:
	return _open_folder


func is_busy() -> bool:
	return _busy


## The id of the job running now, or "".
func job_id() -> String:
	return _job_id


## Fills the form: the selected sheets, and the set `set_id` named `set_name`; opens the window centred.
func open(selection: PackedStringArray, set_id: String, set_name: String) -> void:
	prepare(selection, set_id, set_name)
	popup_centered(Vector2i(WIDTH_PX, 0))


## [method open] without showing the window (tests and the capture driver).
func prepare(selection: PackedStringArray, set_id: String, set_name: String) -> void:
	_selection = selection
	_set_id = set_id
	_set_name = set_name
	_show_error("")
	_show_files(PackedStringArray())
	_issues.show_issues([])
	_scope.clear()
	_scope.add_item(tr_n("The selected sheet (%s)", "The selected sheets (%s)", selection.size()) % Fmt.count(selection.size(), true))
	_scope.set_item_metadata(0, SCOPE_SELECTION)
	_scope.set_item_disabled(0, selection.is_empty())
	_scope.add_item(tr("The whole set: %s") % set_name if not set_name.is_empty() else tr("The whole set"))
	_scope.set_item_metadata(1, SCOPE_SET)
	_scope.set_item_disabled(1, set_id.is_empty())
	_scope.select(0 if not selection.is_empty() else 1)
	if _path.text.is_empty():
		_path.text = OS.get_system_dir(OS.SYSTEM_DIR_DOCUMENTS).path_join("drawings.pdf")
	_refresh()


## The form as the widgets hold it ([method build_params] takes it).
func collect_form() -> Dictionary:
	var formats: Array[String] = []
	for format: String in FORMATS:
		if (_formats[format] as CheckBox).button_pressed:
			formats.append(format)
	return {
		"path": _path.text,
		"formats": formats,
		"scope": String(_scope.get_item_metadata(_scope.selected)) if _scope.selected >= 0 else SCOPE_SELECTION,
		"sheet_ids": _selection,
		"sheet_set_id": _set_id,
		"overwrite": _overwrite.button_pressed,
		"dpi": int(_resolution.get_item_metadata(_resolution.selected)),
	}


## Coroutine: checks the form and runs one `drawing.export` job per format in turn. A refusal or a Cancel stops the formats left. Resolves
## to `{"ok", "cancelled", "message", "files"}`.
func run_export() -> Dictionary:
	if _busy:
		return _outcome(false, false, "")
	_show_error("")
	var built := build_params(collect_form())
	if not bool(built["ok"]):
		_show_error(String(built["error"]))
		return _outcome(false, false, String(built["error"]))
	_written = PackedStringArray()
	_cancelled = false
	_show_files(_written)
	_issues.show_issues([])
	var found: Array = []
	for params: Dictionary in built["jobs"]:
		_set_busy(true, String(params["format"]))
		var reply := await _job("drawing.export", params)
		_set_busy(false, "")
		if reply == null or reply.type != "res":
			_show_files(_written)
			return _refused(reply)
		for file: Variant in reply.result.get("files", []):
			_written.append(String(file))
		found.append_array(reply.result.get("issues", []))
		_issues.show_issues(ExportIssues.of_drawings(found, sheet_names))
		if _cancelled:
			break
	_show_files(_written)
	var summary := tr_n("%s drawing file written", "%s drawing files written", _written.size()) % Fmt.count(_written.size(), true)
	exported.emit(_written, summary)
	var outcome := _outcome(true, false, summary)
	outcome["files"] = _written
	return outcome


## Coroutine: sends `job.cancel` for the export running now; the formats left are not started. Nothing when none runs.
func cancel_running() -> void:
	if _job_id.is_empty():
		return
	_cancelled = true
	await requester.call("job.cancel", {"job_id": _job_id})


## Opens the folder of the first file written.
func open_folder() -> void:
	if _written.is_empty():
		return
	folder_opener.call(_written[0].get_base_dir())


func _outcome(ok: bool, cancelled: bool, message: String) -> Dictionary:
	return {"ok": ok, "cancelled": cancelled, "message": message, "files": PackedStringArray()}


func _refused(reply: IpcEnvelope) -> Dictionary:
	if reply != null and String(reply.error.get("code", "")) == CANCELLED_CODE:
		var stopped := tr("Cancelled: the export of the format in progress wrote nothing.")
		_show_error(stopped)
		var outcome := _outcome(false, true, stopped)
		outcome["files"] = _written
		return outcome
	var sentence := Messages.of_error(reply.error) if reply != null else tr("No answer from the calculation service.")
	_show_error(sentence)
	var refused := _outcome(false, false, sentence)
	refused["files"] = _written
	return refused


func _job(method: String, params: Dictionary) -> IpcEnvelope:
	var sent := params.duplicate(true)
	_job_id = String(job_ids.call())
	sent["job_id"] = _job_id
	var reply: IpcEnvelope = await requester.call(method, sent)
	_job_id = ""
	return reply


func _on_job_progress(job_id: String, progress: Dictionary) -> void:
	if job_id != _job_id or job_id.is_empty():
		return
	var total: Variant = progress.get("total")
	var done := int(progress.get("done", 0))
	var text := tr("Exporting %s…") % _format.to_upper()
	if total != null and int(total) > 0:
		text = tr("%s %s of %s") % [text, Fmt.count(done, true), Fmt.count(int(total), true)]
	_progress.text = text


func _set_busy(busy: bool, format: String) -> void:
	_busy = busy
	_format = format
	get_ok_button().disabled = busy
	get_cancel_button().disabled = busy
	_cancel_job.visible = busy
	_progress.visible = busy
	if busy:
		_progress.text = tr("Exporting %s…") % format.to_upper()
	for control: Control in [_scope, _path, _browse, _overwrite]:
		if control is LineEdit:
			(control as LineEdit).editable = not busy
		elif control is BaseButton:
			(control as BaseButton).disabled = busy
	for check: CheckBox in _formats.values():
		check.disabled = busy
	_refresh()


func _show_error(sentence: String) -> void:
	_error.text = sentence
	_error.visible = not sentence.is_empty()


func _show_files(files: PackedStringArray) -> void:
	_files.clear()
	for file in files:
		_files.add_item(file)
	_files.visible = not files.is_empty()
	_open_folder.visible = not files.is_empty()


func _refresh() -> void:
	var form := collect_form()
	var sheets := _selection.size() if String(form["scope"]) == SCOPE_SELECTION else maxi(2, _selection.size())
	_resolution.disabled = _busy or not (form["formats"] as Array).has("png")
	_note.text = files_note(_path.text, form["formats"], sheets)


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 10)
	add_child(column)
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 12)
	grid.add_theme_constant_override(&"v_separation", 8)
	column.add_child(grid)

	_add_label(grid, tr("Sheets"))
	_scope = OptionButton.new()
	_scope.name = "Scope"
	_scope.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scope.item_selected.connect(func(_index: int) -> void: _refresh())
	grid.add_child(_scope)

	_add_label(grid, tr("Formats"))
	var formats_row := HBoxContainer.new()
	formats_row.add_theme_constant_override(&"separation", 12)
	var names := {"pdf": tr("PDF"), "dxf": tr("DXF"), "svg": tr("SVG"), "png": tr("PNG")}
	for format: String in FORMATS:
		var check := CheckBox.new()
		check.name = format.to_upper()
		check.text = String(names[format])
		check.button_pressed = format == "pdf"
		check.toggled.connect(func(_on: bool) -> void: _refresh())
		formats_row.add_child(check)
		_formats[format] = check
	_resolution = OptionButton.new()
	_resolution.name = "Resolution"
	_resolution.tooltip_text = tr("The resolution of the PNG pictures, in dots per inch.")
	for dpi: int in RESOLUTIONS:
		_resolution.add_item(tr("%s dpi") % Fmt.count(dpi, true))
		_resolution.set_item_metadata(_resolution.item_count - 1, dpi)
	_resolution.select(RESOLUTIONS.find(DEFAULT_RESOLUTION))
	_resolution.disabled = true
	formats_row.add_child(_resolution)
	grid.add_child(formats_row)

	_add_label(grid, tr("Save to"))
	var path_row := HBoxContainer.new()
	path_row.add_theme_constant_override(&"separation", 6)
	path_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path = LineEdit.new()
	_path.name = "Path"
	_path.placeholder_text = tr("The full path of the file to write; each format takes its own extension")
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path.text_changed.connect(func(_text: String) -> void: _refresh())
	path_row.add_child(_path)
	_browse = Button.new()
	_browse.text = tr("Browse…")
	_browse.pressed.connect(_on_browse_pressed)
	path_row.add_child(_browse)
	grid.add_child(path_row)

	_add_label(grid, tr("Existing files"))
	_overwrite = CheckBox.new()
	_overwrite.name = "Overwrite"
	_overwrite.text = tr("Replace existing files")
	_overwrite.button_pressed = false
	grid.add_child(_overwrite)

	_note = Label.new()
	_note.name = "Note"
	_note.theme_type_variation = &"HintLabel"
	_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_note.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	column.add_child(_note)

	var progress_row := HBoxContainer.new()
	progress_row.add_theme_constant_override(&"separation", 8)
	_progress = Label.new()
	_progress.name = "Progress"
	_progress.visible = false
	_progress.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	progress_row.add_child(_progress)
	_cancel_job = Button.new()
	_cancel_job.name = "CancelJob"
	_cancel_job.text = tr("Cancel")
	_cancel_job.tooltip_text = tr("Stop the export; the formats not yet written are not started.")
	_cancel_job.visible = false
	_cancel_job.pressed.connect(cancel_running)
	progress_row.add_child(_cancel_job)
	column.add_child(progress_row)

	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_error.visible = false
	column.add_child(_error)

	_files = ItemList.new()
	_files.name = "Files"
	_files.custom_minimum_size = Vector2(0, FILES_HEIGHT_PX)
	_files.visible = false
	column.add_child(_files)
	_open_folder = Button.new()
	_open_folder.name = "OpenFolder"
	_open_folder.text = tr("Open folder")
	_open_folder.tooltip_text = tr("Open the folder of the files in the system's file manager.")
	_open_folder.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_open_folder.visible = false
	_open_folder.pressed.connect(open_folder)
	column.add_child(_open_folder)
	_issues = ExportIssues.new()
	_issues.entity_chosen.connect(func(_kind: String, id: String) -> void: sheet_chosen.emit(id))
	column.add_child(_issues)

	_file_dialog = FileDialog.new()
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.file_mode = FileDialog.FILE_MODE_SAVE_FILE
	_file_dialog.use_native_dialog = true
	_file_dialog.title = tr("Save the drawings")
	_file_dialog.add_filter("*.pdf", "PDF")
	_file_dialog.add_filter("*.dxf", "DXF")
	_file_dialog.add_filter("*.svg", "SVG")
	_file_dialog.add_filter("*.png", "PNG")
	_file_dialog.file_selected.connect(func(picked: String) -> void:
		_path.text = picked
		_refresh())
	add_child(_file_dialog)


func _add_label(grid: GridContainer, text: String) -> void:
	var label := Label.new()
	label.text = text
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	grid.add_child(label)


func _on_browse_pressed() -> void:
	var current := _path.text.strip_edges()
	if not current.is_empty():
		_file_dialog.current_dir = current.get_base_dir()
		_file_dialog.current_file = current.get_file()
	_file_dialog.popup_centered_ratio(0.6)

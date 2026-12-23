class_name CheckReportExportDialog
extends ConfirmationDialog
## Export report… of the checks (T-293): the check report as an Excel workbook or a PDF through `checks.export_report`, in the app's
## language. The write is a job: the dialog shows its progress, and **Cancel export** ends it with no file written. An existing file is
## replaced only after a confirmation: the file dialog's own, or this dialog's when the path was typed or the backend refuses with
## `report.overwrite_refused`.

## The report was written: the backend's `ChecksExportReportResult`.
signal exported(result: Dictionary)

const FORMATS: Array[String] = ["xlsx", "pdf"]
const EXPORT_TIMEOUT_SEC := 600.0
const SIZE := Vector2i(520, 0)
const PATH_W := 280.0
const OVERWRITE_REFUSED := "report.overwrite_refused"
const ERROR_COLOUR := Color(0.9, 0.4, 0.35)

var _view: CheckReportView
var _format := OptionButton.new()
var _path := LineEdit.new()
var _browse := Button.new()
var _status := Label.new()
var _progress := ProgressBar.new()
var _cancel := Button.new()
var _open_folder := Button.new()
var _file_dialog := FileDialog.new()
var _confirm := ConfirmationDialog.new()
var _confirmed_path := ""
var _written := ""
var _job_id := ""


func _init() -> void:
	name = "CheckReportExportDialog"
	title = tr("Export the check report")
	ok_button_text = tr("Export")
	cancel_button_text = tr("Close")
	dialog_hide_on_ok = false
	exclusive = false
	visible = false
	_build()


func _ready() -> void:
	get_ok_button().pressed.connect(func() -> void: submit())
	Backend.job_progress.connect(_on_job_progress)


func setup(view: CheckReportView) -> void:
	_view = view


func format_choice() -> OptionButton:
	return _format


func path_field() -> LineEdit:
	return _path


func status_label() -> Label:
	return _status


func progress_bar() -> ProgressBar:
	return _progress


func cancel_export_button() -> Button:
	return _cancel


func overwrite_dialog() -> ConfirmationDialog:
	return _confirm


func open_folder_button() -> Button:
	return _open_folder


## The windows the dialog opens: while one is shown the keys are its own.
func windows() -> Array[Window]:
	return [self, _file_dialog, _confirm]


func is_busy() -> bool:
	return not _job_id.is_empty()


func open() -> void:
	if not is_busy():
		_status.visible = false
		_open_folder.visible = false
	popup_centered(SIZE)


func chosen_format() -> String:
	return FORMATS[maxi(_format.selected, 0)]


## The language of the report's labels: Czech when the app is in Czech, else English.
static func language() -> String:
	return "cs" if TranslationServer.get_locale().to_lower().begins_with("cs") else "en"


## Coroutine. Export: a typed path to an existing file asks first. Returns the reply, or null when nothing was sent.
func submit() -> IpcEnvelope:
	if is_busy() or _view == null:
		return null
	var path := _path.text.strip_edges()
	if path.is_empty() or not path.is_absolute_path():
		_say(tr("Choose where to write the report: an absolute path"), true)
		return null
	if FileAccess.file_exists(path) and path != _confirmed_path:
		_ask_overwrite(path)
		return null
	return await _send(path, path == _confirmed_path)


## Coroutine. The overwrite was confirmed: the request is sent with `overwrite`.
func confirm_overwrite() -> IpcEnvelope:
	_confirmed_path = _path.text.strip_edges()
	_confirm.hide()
	return await _send(_confirmed_path, true)


## Coroutine. Cancels the export going: it ends with `E_CANCELLED`, and no file is written.
func cancel_export() -> void:
	if is_busy():
		_cancel.disabled = true
		await _view.send("job.cancel", {"job_id": _job_id})


func _send(path: String, overwrite: bool) -> IpcEnvelope:
	_job_id = Backend.new_job_id()
	_set_busy(true)
	_say(tr("Writing the report…"), false)
	var params := {"path": path, "format": chosen_format(), "language": language(), "overwrite": overwrite, "job_id": _job_id}
	var envelope := await _view.send("checks.export_report", params, EXPORT_TIMEOUT_SEC)
	_job_id = ""
	_set_busy(false)
	if envelope == null:
		_say(tr("The backend did not answer."), true)
		return null
	if envelope.type != "res":
		if String(envelope.error.get("key", "")) == OVERWRITE_REFUSED:
			_status.visible = false
			_ask_overwrite(path)
		elif String(envelope.error.get("code", "")) == Backend.CANCELLED_CODE:
			_say(tr("The export was cancelled; no file was written."), false)
		else:
			_say(Messages.of_error(envelope.error), true)
		return envelope
	_written = String(envelope.result.get("path", path))
	var lines := PackedStringArray([tr("Report written: %s") % _written])
	for ref: Variant in envelope.result.get("warning_refs", []):
		if ref is Dictionary:
			lines.append(Messages.ref_text(ref))
	_say("\n".join(lines), false)
	_open_folder.visible = true
	exported.emit(envelope.result)
	return envelope


func _set_busy(busy: bool) -> void:
	get_ok_button().disabled = busy
	_format.disabled = busy
	_path.editable = not busy
	_browse.disabled = busy
	_progress.visible = busy
	_progress.value = 0.0
	_cancel.visible = busy
	_cancel.disabled = false
	if busy:
		_open_folder.visible = false


func _ask_overwrite(path: String) -> void:
	_confirm.dialog_text = tr("%s exists. Replace it?") % path.get_file()
	_confirm.popup_centered()


func _say(text: String, is_problem: bool) -> void:
	_status.text = text
	if is_problem:
		_status.add_theme_color_override(&"font_color", ERROR_COLOUR)
	else:
		_status.remove_theme_color_override(&"font_color")
	_status.visible = true


## The build is the first half of the bar and the write the second.
func _on_job_progress(job_id: String, progress: Dictionary) -> void:
	if job_id != _job_id or job_id.is_empty():
		return
	var share := float(progress.get("done", 0)) / maxf(float(progress.get("total", 1)) if progress.get("total") != null else 1.0, 1.0)
	_progress.value = maxf(_progress.value, (share if String(progress.get("phase", "")) == "build" else 1.0 + share) * 50.0)


func _on_format_selected(_index: int) -> void:
	var suffix := "." + chosen_format()
	var path := _path.text.strip_edges()
	for other: String in FORMATS:
		if path.to_lower().ends_with("." + other) and "." + other != suffix:
			_path.text = path.get_basename() + suffix
			_confirmed_path = ""
	_file_dialog.filters = PackedStringArray(["*%s ; %s" % [suffix, tr("Excel workbooks") if chosen_format() == "xlsx" else tr("PDF files")]])


func _on_file_chosen(path: String) -> void:
	_path.text = path
	_confirmed_path = path  # the file dialog asked before choosing an existing file


func _build() -> void:
	var margin := MarginContainer.new()
	margin.name = "Margin"
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, 12)
	add_child(margin)
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 8)
	margin.add_child(column)
	var grid := GridContainer.new()
	grid.name = "Grid"
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 12)
	grid.add_theme_constant_override(&"v_separation", 6)
	column.add_child(grid)
	_caption(grid, tr("Format"))
	_format.name = "Format"
	_format.add_item(tr("XLSX (Excel)"))
	_format.add_item(tr("PDF"))
	_format.tooltip_text = tr("XLSX has a summary and a sheet for each discipline; PDF is a table on A4 pages")
	_format.item_selected.connect(_on_format_selected)
	grid.add_child(_format)
	_caption(grid, tr("File"))
	var path_row := HBoxContainer.new()
	path_row.name = "PathRow"
	grid.add_child(path_row)
	_path.name = "Path"
	_path.custom_minimum_size.x = PATH_W
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path.placeholder_text = tr("Where to write the report")
	_path.text_changed.connect(func(_text: String) -> void: _confirmed_path = "")
	path_row.add_child(_path)
	_browse.name = "Browse"
	_browse.text = tr("Browse…")
	_browse.pressed.connect(func() -> void: _file_dialog.popup_centered_ratio(0.6))
	path_row.add_child(_browse)
	_progress.name = "Progress"
	_progress.visible = false
	column.add_child(_progress)
	_cancel.name = "CancelExport"
	_cancel.text = tr("Cancel export")
	_cancel.visible = false
	_cancel.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_cancel.pressed.connect(func() -> void: cancel_export())
	column.add_child(_cancel)
	_status.name = "Status"
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.visible = false
	column.add_child(_status)
	_open_folder.name = "OpenFolder"
	_open_folder.text = tr("Open folder")
	_open_folder.tooltip_text = tr("Open the folder the report was written to")
	_open_folder.visible = false
	_open_folder.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_open_folder.pressed.connect(func() -> void: OS.shell_open(_written.get_base_dir()))
	column.add_child(_open_folder)
	_file_dialog.name = "ReportFile"
	_file_dialog.title = tr("Write the report to")
	_file_dialog.file_mode = FileDialog.FILE_MODE_SAVE_FILE
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.overwrite_warning_enabled = true
	_file_dialog.file_selected.connect(_on_file_chosen)
	add_child(_file_dialog)
	_confirm.name = "ConfirmOverwrite"
	_confirm.title = tr("Replace the file?")
	_confirm.ok_button_text = tr("Replace")
	_confirm.confirmed.connect(func() -> void: confirm_overwrite())
	add_child(_confirm)
	_on_format_selected(0)


func _caption(grid: GridContainer, text: String) -> void:
	var label := Label.new()
	label.text = text
	label.theme_type_variation = &"MutedLabel"
	grid.add_child(label)

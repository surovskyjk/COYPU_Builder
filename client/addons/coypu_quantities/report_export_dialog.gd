class_name ReportExportDialog
extends ConfirmationDialog
## Export report… (T-214 B, contract 9): the quantity and cost report as CSV or XLSX through `report.export`. The dialog chooses the
## format, the sections (quantities and estimate ticked at first), and the file through a file dialog or typed; the grouping and the
## variant compared with are the panel's and shown as such. An existing file is replaced only after a confirmation: the file dialog's own,
## or this dialog's when the path was typed or the backend refuses with `report.overwrite_refused`. The answer lists the paths written,
## with **Open folder**; a refusal or a warning is shown through [Messages]. The labels of the report follow the app's language.

## The report was written: the backend's `ReportExportResult`.
signal exported(result: Dictionary)

const FORMATS: Array[String] = ["csv", "xlsx"]
const SECTIONS: Array[String] = ["summary", "quantities", "estimate", "unpriced", "compare", "records", "parcels"]
const DEFAULT_SECTIONS: Array[String] = ["quantities", "estimate"]
const EXPORT_TIMEOUT_SEC := 600.0
const SIZE := Vector2i(520, 0)
const PATH_W := 280.0
const OVERWRITE_REFUSED := "report.overwrite_refused"

var _session: QuantitiesSession
var _format := OptionButton.new()
var _checks := {}  # section -> CheckBox
var _group_by := Label.new()
var _compare := Label.new()
var _path := LineEdit.new()
var _browse := Button.new()
var _status := Label.new()
var _files := VBoxContainer.new()
var _open_folder := Button.new()
var _file_dialog := FileDialog.new()
var _confirm := ConfirmationDialog.new()
var _confirmed_path := ""
var _busy := false
var _last_result := {}
var _last_error := {}
var _requests := 0


func _init() -> void:
	name = "ReportExportDialog"
	title = tr("Export report")
	ok_button_text = tr("Export")
	dialog_hide_on_ok = false
	exclusive = false
	visible = false
	_build()


func _ready() -> void:
	get_ok_button().pressed.connect(func() -> void: submit())


func setup(session: QuantitiesSession) -> void:
	_session = session


func format_choice() -> OptionButton:
	return _format


## The section's checkbox, or null.
func section_box(section: String) -> CheckBox:
	return _checks.get(section)


func path_field() -> LineEdit:
	return _path


func status_label() -> Label:
	return _status


func files_box() -> VBoxContainer:
	return _files


func open_folder_button() -> Button:
	return _open_folder


func file_dialog() -> FileDialog:
	return _file_dialog


func overwrite_dialog() -> ConfirmationDialog:
	return _confirm


func group_by_label() -> Label:
	return _group_by


func compare_label() -> Label:
	return _compare


## The windows the dialog opens: while one is shown the keys are its own.
func windows() -> Array[Window]:
	return [self, _file_dialog, _confirm]


## How many `report.export` requests the dialog sent.
func requests() -> int:
	return _requests


func last_result() -> Dictionary:
	return _last_result


## Opens the dialog with the panel's grouping and comparison; the format, the sections and the path stay as they were.
func open() -> void:
	refresh()
	_status.text = ""
	_status.visible = false
	_show_files([])
	popup_centered(SIZE)


## Shows the panel's grouping and comparison, and enables the comparison's section only when there is one.
func refresh() -> void:
	if _session == null:
		return
	var keys := PackedStringArray()
	for key: String in _session.group_by():
		keys.append(QuantitiesSession.key_title(key))
	_group_by.text = " › ".join(keys) if not keys.is_empty() else tr("None: the totals only")
	var other := _session.compare_with()
	DataText.show(_compare, String(Session.variant_by_id(other).get("name", other.left(8))) if not other.is_empty() else tr("None", "variant"))
	var box: CheckBox = _checks["compare"]
	box.disabled = other.is_empty()
	if other.is_empty():
		box.button_pressed = false
	box.tooltip_text = tr("The comparison with the variant the panel compares with") if not other.is_empty() \
		else tr("Choose a variant in the panel's Compare with first")


func chosen_format() -> String:
	return FORMATS[maxi(_format.selected, 0)]


## The sections ticked, in the report's order.
func chosen_sections() -> PackedStringArray:
	var out := PackedStringArray()
	for section: String in SECTIONS:
		var box: CheckBox = _checks[section]
		if box.button_pressed and not box.disabled:
			out.append(section)
	return out


## The language of the report's labels: Czech when the app is in Czech, else English.
static func language() -> String:
	return "cs" if TranslationServer.get_locale().to_lower().begins_with("cs") else "en"


## The `report.export` params for `path`, replacing an existing file only with `overwrite`: the variant the panel shows, its grouping
## and its comparison.
func params(path: String, overwrite: bool) -> Dictionary:
	var other := _session.compare_with() if _session != null else ""
	var shown := _session.variant_id() if _session != null else ""
	return {"path": path, "format": chosen_format(), "sections": Array(chosen_sections()),
		"group_by": Array(_session.group_by()) if _session != null else [], "variant": shown if not shown.is_empty() else null,
		"compare_with": other if not other.is_empty() else null, "language": language(), "overwrite": overwrite, "job_id": Backend.new_job_id()}


## Coroutine. Export: a typed path to an existing file asks first; the request is sent once confirmed. Returns the reply, or null when
## nothing was sent.
func submit() -> IpcEnvelope:
	if _busy or _session == null:
		return null
	var path := _path.text.strip_edges()
	if path.is_empty() or not path.is_absolute_path():
		_show_problem(tr("Choose where to write the report: an absolute path"))
		return null
	if chosen_sections().is_empty():
		_show_problem(tr("Tick at least one section"))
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


func _send(path: String, overwrite: bool) -> IpcEnvelope:
	_busy = true
	get_ok_button().disabled = true
	_status.text = tr("Writing the report…")
	_status.theme_type_variation = &""
	_status.visible = true
	_show_files([])
	_requests += 1
	var envelope := await _session.send("report.export", params(path, overwrite), EXPORT_TIMEOUT_SEC)
	_busy = false
	get_ok_button().disabled = false
	if envelope == null:
		_show_problem(tr("The calculation service did not answer."))
		return null
	if envelope.type != "res":
		_last_error = envelope.error
		if String(envelope.error.get("key", "")) == OVERWRITE_REFUSED:
			_status.visible = false
			_ask_overwrite(path)
		else:
			_show_problem(Messages.of_error(envelope.error))
		return envelope
	_last_error = {}
	_last_result = envelope.result
	var lines := PackedStringArray()
	for ref: Variant in envelope.result.get("warning_refs", []):
		if ref is Dictionary:
			lines.append(Messages.ref_text(ref))
	_status.text = tr("Report written.") if lines.is_empty() else tr("Report written. %s") % " ".join(lines)
	_status.theme_type_variation = &"SuccessLabel" if lines.is_empty() else &"WarningLabel"
	_show_files(envelope.result.get("files", []))
	exported.emit(envelope.result)
	return envelope


func _ask_overwrite(path: String) -> void:
	_confirm.dialog_text = tr("%s exists. Replace it?") % path.get_file()
	_confirm.popup_centered()


func _show_problem(text: String) -> void:
	_status.text = text
	_status.theme_type_variation = &"ErrorLabel"
	_status.visible = true


## A written file as the dialog lists it: its path and its size.
static func file_text(path: String, bytes: int) -> String:
	return TranslationServer.translate_plural("%s (%s byte)", "%s (%s bytes)", bytes) % [path, Fmt.count(bytes, true)]


func _show_files(files: Array) -> void:
	for child: Node in _files.get_children():
		_files.remove_child(child)
		child.queue_free()
	for file: Variant in files:
		if not file is Dictionary:
			continue
		var line := Label.new()
		line.text = file_text(String(file.get("path", "")), int(file.get("bytes", 0)))
		line.autowrap_mode = TextServer.AUTOWRAP_ARBITRARY
		_files.add_child(line)
	_files.visible = _files.get_child_count() > 0
	_open_folder.visible = _files.visible


## The folder of the first file written, or "".
func written_folder() -> String:
	var files: Array = _last_result.get("files", [])
	if files.is_empty() or not files[0] is Dictionary:
		return ""
	return String((files[0] as Dictionary).get("path", "")).get_base_dir()


func _on_format_selected(_index: int) -> void:
	var path := _path.text.strip_edges()
	var suffix := "." + chosen_format()
	if not path.is_empty() and not path.to_lower().ends_with(suffix):
		for other: String in FORMATS:
			if path.to_lower().ends_with("." + other):
				_path.text = path.get_basename() + suffix
	_file_dialog.filters = PackedStringArray(["*%s ; %s" % [suffix, tr("CSV files") if chosen_format() == "csv" else tr("Excel workbooks")]])


func _on_file_chosen(path: String) -> void:
	_path.text = path
	# The file dialog asked before choosing an existing file.
	_confirmed_path = path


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
	_format.add_item(tr("CSV"))
	_format.add_item(tr("XLSX (Excel)"))
	_format.tooltip_text = tr("CSV writes one file with every section; XLSX one workbook with a sheet per section")
	_format.item_selected.connect(_on_format_selected)
	grid.add_child(_format)
	_caption(grid, tr("Sections", "report"))
	var sections := GridContainer.new()
	sections.name = "Sections"
	sections.columns = 2
	grid.add_child(sections)
	var titles := {"summary": tr("Summary"), "quantities": tr("Quantities"), "estimate": tr("Estimate"), "unpriced": tr("Unpriced"),
		"compare": tr("Comparison"), "records": tr("Records"), "parcels": tr("Parcels")}
	for section: String in SECTIONS:
		var box := CheckBox.new()
		box.name = "Section_" + section
		box.text = String(titles[section])
		box.button_pressed = DEFAULT_SECTIONS.has(section)
		sections.add_child(box)
		_checks[section] = box
	_caption(grid, tr("Group by"))
	_group_by.name = "GroupBy"
	_group_by.tooltip_text = tr("The Quantities panel's grouping")
	grid.add_child(_group_by)
	_caption(grid, tr("Compare with"))
	_compare.name = "CompareWith"
	_compare.tooltip_text = tr("The variant the Quantities panel compares with")
	grid.add_child(_compare)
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
	_status.name = "Status"
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.visible = false
	column.add_child(_status)
	_files.name = "Files"
	_files.visible = false
	column.add_child(_files)
	_open_folder.name = "OpenFolder"
	_open_folder.text = tr("Open folder")
	_open_folder.tooltip_text = tr("Open the folder the report was written to")
	_open_folder.visible = false
	_open_folder.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_open_folder.pressed.connect(func() -> void:
		if not written_folder().is_empty():
			OS.shell_open(written_folder()))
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

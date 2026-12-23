class_name ModelDxfDialog
extends ConfirmationDialog
## "Model as DXF…" of the Drawings tab (T-283, contract 3): writes the model in true coordinates as one DXF with `export.model_dxf`, one
## job, and shows what was written by layer and what was left out, with the reason.
##
## The layers are a small map the user edits: a tick, a name and a colour for each kind of content. The defaults come from
## `export.model_dxf_layers`, and the map is kept while the app runs. The rules of [DrawingExportDialog] hold: a checked path, a file
## replaced only with the box ticked, a Cancel that sends `job.cancel`, and a refusal shown in the dialog.

## The file is written. `summary` is the status-bar line.
signal exported(path: String, summary: String)

const EXPORT_TIMEOUT_SEC := 900.0
const CANCELLED_CODE := "E_CANCELLED"
const DIMENSIONS: Array[String] = ["2d", "3d"]
const WIDTH_PX := 720
const LAYERS_HEIGHT_PX := 220.0
const REPORT_HEIGHT_PX := 96.0
const COLOUR_W_PX := 48.0
const STATION_DECIMALS := 3

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	if method == "job.cancel":
		return await Backend.cancel_job(String(params.get("job_id", "")))
	return await Backend.request(method, params, EXPORT_TIMEOUT_SEC)
## `func() -> String`: a new job id. Tests replace it.
var job_ids: Callable = func() -> String: return Backend.new_job_id()
## `func(folder: String) -> void`: opens a folder in the system's file manager. Tests replace it.
var folder_opener: Callable = func(folder: String) -> void: OS.shell_open(folder)

var _designs: Array[Dictionary] = []
var _rows := {}  # layer key -> {"on": CheckBox, "name": LineEdit, "colour": ColorPickerButton}
var _keys := PackedStringArray()
var _dimension: OptionButton
var _alignment: OptionButton
var _range_row: HBoxContainer
var _range_caption: Label  # empty; hidden with the row, so the grid keeps its two columns
var _range_check: CheckBox
var _from: NumberField
var _to: NumberField
var _layer_grid: GridContainer
var _path: LineEdit
var _browse: Button
var _overwrite: CheckBox
var _progress_row: HBoxContainer
var _progress: Label
var _error: Label
var _report: RichTextLabel
var _open_folder: Button
var _file_dialog: FileDialog
var _job_id := ""
var _busy := false
var _written := ""


func _init() -> void:
	name = "ModelDxfDialog"
	title = tr("Model as DXF")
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

## What each layer key holds, in the words of the form.
static func content_titles() -> Dictionary:
	return {
		"alignment": TranslationServer.translate("Alignments"),
		"imported": TranslationServer.translate("Imported alignments"),
		"stationing": TranslationServer.translate("Stationing"),
		"track_centre": TranslationServer.translate("Track centre lines"),
		"rail": TranslationServer.translate("Rails"),
		"corridor": TranslationServer.translate("Corridor break lines"),
		"toe": TranslationServer.translate("Earthwork toes"),
		"junction": TranslationServer.translate("Junction points"),
		"junction_rail": TranslationServer.translate("Junction rails"),
		"structure": TranslationServer.translate("Structure outlines"),
		"object": TranslationServer.translate("Objects as blocks"),
		"label": TranslationServer.translate("Names"),
		"contour": TranslationServer.translate("Contours"),
		"contour_index": TranslationServer.translate("Index contours"),
		"terrain": TranslationServer.translate("Terrain triangles (3D)"),
	}


## Checks `form` and turns it into the `export.model_dxf` params. Keys of `form`: `path`, `dimension`, `alignment_id` ("" for all),
## `range` ([from, to] or null), `bounds` (the design's own [from, to]), `layers`, `overwrite` and `language`. Returns
## `{"ok": true, "params": {...}}` or `{"ok": false, "error": sentence}`.
static func build_params(form: Dictionary) -> Dictionary:
	var path := String(form.get("path", "")).strip_edges()
	if path.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose where to save the file first.")}
	if not path.is_absolute_path() or path.begins_with("res://") or path.begins_with("user://"):
		return {"ok": false, "error": TranslationServer.translate("Enter the full path of the file, including its folder.")}
	if path.get_extension().to_lower() != "dxf":
		path += ".dxf"
	var layers: Array = form.get("layers", [])
	if not layers.any(func(layer: Dictionary) -> bool: return bool(layer.get("on", false))):
		return {"ok": false, "error": TranslationServer.translate("Tick at least one layer.")}
	for layer: Dictionary in layers:
		if bool(layer.get("on", false)) and String(layer.get("name", "")).strip_edges().is_empty():
			return {"ok": false, "error": TranslationServer.translate("Every ticked layer needs a name.")}
	var params := {
		"path": path, "dimension": String(form.get("dimension", "2d")), "layers": layers,
		"overwrite": bool(form.get("overwrite", false)), "language": String(form.get("language", "en")),
	}
	var alignment_id := String(form.get("alignment_id", ""))
	if not alignment_id.is_empty():
		params["alignment_id"] = alignment_id
		var stations: Variant = form.get("range")
		if stations != null:
			var limits: Array = Array(stations)
			if not (is_finite(float(limits[0])) and is_finite(float(limits[1])) and float(limits[0]) < float(limits[1])):
				return {"ok": false, "error": TranslationServer.translate("The range must start before it ends.")}
			params["station_from"] = float(limits[0])
			params["station_to"] = float(limits[1])
	return {"ok": true, "params": params}


## The report of a reply as lines: what each layer holds, then what is not in the file and why.
static func report_lines(result: Dictionary) -> PackedStringArray:
	var titles := content_titles()
	var lines := PackedStringArray()
	for row: Dictionary in result.get("written", []):
		lines.append("%s (%s): %s" % [titles.get(String(row.get("key", "")), String(row.get("key", ""))), String(row.get("name", "")), Fmt.count(int(row.get("entities", 0)), true)])
	for row: Dictionary in result.get("left_out", []):
		var reason := Messages.text(String(row.get("key", "")), row.get("args", {}), String(row.get("message", "")))
		var entity := String(row.get("name", ""))
		var count := int(row.get("count", 1))
		var line := TranslationServer.translate("Not written: %s") % (reason if entity.is_empty() else "%s: %s" % [entity, reason])
		lines.append(line if count <= 1 else "%s (%s)" % [line, Fmt.count(count, true)])
	return lines


# --- dialog -----------------------------------------------------------------------------------------------

func path_field() -> LineEdit:
	return _path


func dimension_choice() -> OptionButton:
	return _dimension


func alignment_choice() -> OptionButton:
	return _alignment


func range_check() -> CheckBox:
	return _range_check


func range_fields() -> Array[NumberField]:
	return [_from, _to]


func overwrite_check() -> CheckBox:
	return _overwrite


## The row of a layer key: its `on`, `name` and `colour` controls; empty for an unknown key.
func layer_row(key: String) -> Dictionary:
	return _rows.get(key, {})


func layer_keys() -> PackedStringArray:
	return _keys


func error_text() -> String:
	return _error.text if _error.visible else ""


func report_text() -> String:
	return _report.get_parsed_text() if _report.visible else ""


func is_busy() -> bool:
	return _busy


func job_id() -> String:
	return _job_id


## Fills the form with the project's designs and opens the window centred. `alignments` are `Session.alignments()` entries.
func open(alignments: Array[Dictionary]) -> void:
	popup_centered(Vector2i(WIDTH_PX, 0))
	await prepare(alignments)


## [method open] without showing the window (tests and the capture driver).
func prepare(alignments: Array[Dictionary]) -> void:
	_designs = SetGenerationDialog.designs_of(alignments)
	_show_error("")
	_show_report(PackedStringArray())
	var chosen := _alignment_id()
	_alignment.clear()
	_alignment.add_item(tr("The whole variant"))
	_alignment.set_item_metadata(0, "")
	for design in _designs:
		_alignment.add_item(String(design.get("name", "")))
		_alignment.set_item_metadata(_alignment.item_count - 1, String(design.get("alignment_id", "")))
		if String(design.get("alignment_id", "")) == chosen:
			_alignment.select(_alignment.item_count - 1)
	_show_range()
	if _path.text.is_empty():
		_path.text = OS.get_system_dir(OS.SYSTEM_DIR_DOCUMENTS).path_join("model.dxf")
	if _keys.is_empty():
		var reply: IpcEnvelope = await requester.call("export.model_dxf_layers", {"language": _language()})
		if reply == null or reply.type != "res":
			_show_error(Messages.of_error(reply.error) if reply != null else tr("No answer from the backend."))
			return
		_fill_layers(reply.result.get("layers", []))


## The form as the widgets hold it ([method build_params] takes it).
func collect_form() -> Dictionary:
	var layers: Array[Dictionary] = []
	for key in _keys:
		var row: Dictionary = _rows[key]
		layers.append({
			"key": key, "name": (row["name"] as LineEdit).text.strip_edges(), "on": (row["on"] as CheckBox).button_pressed,
			"colour": "#" + (row["colour"] as ColorPickerButton).color.to_html(false),
		})
	return {
		"path": _path.text, "dimension": DIMENSIONS[_dimension.selected], "alignment_id": _alignment_id(),
		"range": [_from.value(), _to.value()] if _range_check.button_pressed else null,
		"layers": layers, "overwrite": _overwrite.button_pressed, "language": _language(),
	}


## Coroutine: checks the form and runs the export. Resolves to `{"ok", "cancelled", "message", "path"}`.
func run_export() -> Dictionary:
	if _busy:
		return _outcome(false, false, "")
	_show_error("")
	_show_report(PackedStringArray())
	if _range_check.button_pressed and not (_from.is_valid() and _to.is_valid()):
		_show_error(tr("Give the range as two stations in metres."))
		return _outcome(false, false, error_text())
	var built := build_params(collect_form())
	if not bool(built["ok"]):
		_show_error(String(built["error"]))
		return _outcome(false, false, String(built["error"]))
	var params: Dictionary = built["params"]
	_job_id = String(job_ids.call())
	params["job_id"] = _job_id
	_set_busy(true)
	var reply: IpcEnvelope = await requester.call("export.model_dxf", params)
	_job_id = ""
	_set_busy(false)
	if reply == null or reply.type != "res":
		if reply != null and String(reply.error.get("code", "")) == CANCELLED_CODE:
			_show_error(tr("Cancelled: no file was written."))
			return _outcome(false, true, error_text())
		_show_error(Messages.of_error(reply.error) if reply != null else tr("No answer from the backend."))
		return _outcome(false, false, error_text())
	_written = String(reply.result.get("path", ""))
	var entities := int(reply.result.get("entities", 0))
	var summary := tr_n("%s entity written to %s", "%s entities written to %s", entities) % [Fmt.count(entities, true), _written.get_file()]
	var lines := PackedStringArray([summary])
	lines.append_array(report_lines(reply.result))
	_show_report(lines)
	exported.emit(_written, summary)
	var outcome := _outcome(true, false, summary)
	outcome["path"] = _written
	return outcome


## Coroutine: sends `job.cancel` for the export running now; nothing when none runs.
func cancel_running() -> void:
	if not _job_id.is_empty():
		await requester.call("job.cancel", {"job_id": _job_id})


func _outcome(ok: bool, cancelled: bool, message: String) -> Dictionary:
	return {"ok": ok, "cancelled": cancelled, "message": message, "path": ""}


func _language() -> String:
	return "cs" if TranslationServer.get_locale().begins_with("cs") else "en"


func _alignment_id() -> String:
	return String(_alignment.get_item_metadata(_alignment.selected)) if _alignment.selected >= 0 else ""


func _show_range() -> void:
	var id := _alignment_id()
	_range_row.visible = not id.is_empty()
	_range_caption.visible = _range_row.visible
	if id.is_empty():
		_range_check.button_pressed = false
	for design in _designs:
		if String(design.get("alignment_id", "")) == id:
			var limits := SetGenerationDialog.range_of(design)
			_from.set_value(limits[0])
			_to.set_value(limits[1])
	for field: NumberField in [_from, _to]:
		field.editable = _range_check.button_pressed


func _fill_layers(layers: Array) -> void:
	for child: Node in _layer_grid.get_children():
		child.queue_free()
	_rows.clear()
	_keys.clear()
	var titles := content_titles()
	for layer: Dictionary in layers:
		var key := String(layer.get("key", ""))
		var on := CheckBox.new()
		on.name = "On_" + key
		on.text = String(titles.get(key, key))
		on.button_pressed = bool(layer.get("on", true))
		on.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_layer_grid.add_child(on)
		var layer_name := LineEdit.new()
		layer_name.name = "Name_" + key
		layer_name.text = String(layer.get("name", ""))
		var coded := key == "corridor"
		layer_name.tooltip_text = tr("The name of the DXF layer. A corridor's break lines add the point's code to it.") if coded else tr("The name of the DXF layer.")
		layer_name.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_layer_grid.add_child(layer_name)
		var colour := ColorPickerButton.new()
		colour.name = "Colour_" + key
		colour.color = Color.from_string(String(layer.get("colour", "")), Color.WHITE)
		colour.edit_alpha = false
		colour.custom_minimum_size = Vector2(COLOUR_W_PX, 0)
		colour.tooltip_text = tr("The colour of the DXF layer.")
		_layer_grid.add_child(colour)
		_rows[key] = {"on": on, "name": layer_name, "colour": colour}
		_keys.append(key)


func _on_job_progress(job: String, progress: Dictionary) -> void:
	if job.is_empty() or job != _job_id:
		return
	var writing := String(progress.get("stage", "")) == "write"
	_progress.text = tr("Writing the file…") if writing else tr("Collecting the model…")


func _set_busy(busy: bool) -> void:
	_busy = busy
	get_ok_button().disabled = busy
	get_cancel_button().disabled = busy
	_progress_row.visible = busy
	_progress.text = tr("Collecting the model…") if busy else ""
	_browse.disabled = busy
	_path.editable = not busy


func _show_error(sentence: String) -> void:
	_error.text = sentence
	_error.visible = not sentence.is_empty()


func _show_report(lines: PackedStringArray) -> void:
	_report.clear()
	_report.add_text("\n".join(lines))
	_report.visible = not lines.is_empty()
	_open_folder.visible = not lines.is_empty()


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 10)
	add_child(column)
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 12)
	grid.add_theme_constant_override(&"v_separation", 8)
	column.add_child(grid)

	_add_label(grid, tr("Drawing"))
	_dimension = _choice("Dimension")
	_dimension.add_item(tr("2D plan: every height is 0"))
	_dimension.add_item(tr("3D model: true heights"))
	grid.add_child(_dimension)

	_add_label(grid, tr("Content"))
	_alignment = _choice("Alignment")
	_alignment.item_selected.connect(func(_index: int) -> void: _show_range())
	grid.add_child(_alignment)

	_range_caption = Label.new()
	grid.add_child(_range_caption)
	_range_row = HBoxContainer.new()
	_range_row.name = "Range"
	_range_row.add_theme_constant_override(&"separation", 8)
	_range_check = CheckBox.new()
	_range_check.name = "RangeCheck"
	_range_check.text = tr("Only stations from")
	_range_check.toggled.connect(func(on: bool) -> void:
		_from.editable = on
		_to.editable = on)
	_range_row.add_child(_range_check)
	_from = NumberField.new()
	_to = NumberField.new()
	for field: NumberField in [_from, _to]:
		field.display_decimals = STATION_DECIMALS
		field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_range_row.add_child(_from)
	var until := Label.new()
	until.text = tr("to", "station range")
	_range_row.add_child(until)
	_range_row.add_child(_to)
	var unit := Label.new()
	unit.text = tr("m")
	_range_row.add_child(unit)
	grid.add_child(_range_row)

	_add_label(grid, tr("Save to"))
	var path_row := HBoxContainer.new()
	path_row.add_theme_constant_override(&"separation", 6)
	path_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path = LineEdit.new()
	_path.name = "Path"
	_path.placeholder_text = tr("The full path of the DXF file to write")
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	path_row.add_child(_path)
	_browse = Button.new()
	_browse.text = tr("Browse…")
	_browse.pressed.connect(_on_browse_pressed)
	path_row.add_child(_browse)
	grid.add_child(path_row)

	_add_label(grid, tr("Existing file"))
	_overwrite = CheckBox.new()
	_overwrite.name = "Overwrite"
	_overwrite.text = tr("Replace the existing file")
	grid.add_child(_overwrite)

	var caption := Label.new()
	caption.text = tr("Layers of the file: what each holds, its name and its colour")
	column.add_child(caption)
	var scroll := ScrollContainer.new()
	scroll.custom_minimum_size = Vector2(0, LAYERS_HEIGHT_PX)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	column.add_child(scroll)
	_layer_grid = GridContainer.new()
	_layer_grid.name = "Layers"
	_layer_grid.columns = 3
	_layer_grid.add_theme_constant_override(&"h_separation", 10)
	_layer_grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(_layer_grid)

	_progress_row = HBoxContainer.new()
	_progress_row.visible = false
	_progress = Label.new()
	_progress.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_progress_row.add_child(_progress)
	var cancel := Button.new()
	cancel.name = "CancelJob"
	cancel.text = tr("Cancel")
	cancel.tooltip_text = tr("Stop the export; no file is written.")
	cancel.pressed.connect(cancel_running)
	_progress_row.add_child(cancel)
	column.add_child(_progress_row)

	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_error.visible = false
	column.add_child(_error)

	_report = RichTextLabel.new()
	_report.name = "Report"
	_report.custom_minimum_size = Vector2(0, REPORT_HEIGHT_PX)
	_report.selection_enabled = true
	_report.visible = false
	column.add_child(_report)
	_open_folder = Button.new()
	_open_folder.name = "OpenFolder"
	_open_folder.text = tr("Open folder")
	_open_folder.tooltip_text = tr("Open the folder of the files in the system's file manager.")
	_open_folder.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_open_folder.visible = false
	_open_folder.pressed.connect(func() -> void: folder_opener.call(_written.get_base_dir()))
	column.add_child(_open_folder)

	_file_dialog = FileDialog.new()
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.file_mode = FileDialog.FILE_MODE_SAVE_FILE
	_file_dialog.use_native_dialog = true
	_file_dialog.title = tr("Save the model as DXF")
	_file_dialog.add_filter("*.dxf", "DXF")
	_file_dialog.file_selected.connect(func(picked: String) -> void: _path.text = picked)
	add_child(_file_dialog)


func _choice(node_name: String) -> OptionButton:
	var choice := OptionButton.new()
	choice.name = node_name
	choice.fit_to_longest_item = false
	choice.clip_text = true
	choice.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	return choice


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

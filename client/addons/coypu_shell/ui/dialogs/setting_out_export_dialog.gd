class_name SettingOutExportDialog
extends ConfirmationDialog
## "Setting-out table…" (T-309): writes the setting-out table of a track of the variant shown with `design.export_setting_out`, a job with
## its Cancel: its main points, points at an interval or both, for the axis, the rails and lines at level offsets, as CSV, XLSX or PDF.
##
## The rules of [GltfExportDialog] hold: the form is checked before anything is sent, a file is replaced only with the box ticked, a refusal
## is shown in the dialog as its key's sentence, and the dialog stays open. The backend computes and writes the table (ADR 0001).

## The file is written. `summary` is the status-bar line.
signal exported(result: Dictionary, summary: String)

const EXPORT_TIMEOUT_SEC := 600.0
const CANCELLED_CODE := "E_CANCELLED"
const FORMATS: Array[String] = ["xlsx", "csv", "pdf"]
const POINTS: Array[String] = ["both", "main", "interval"]
const LINES: Array[String] = ["axis", "left_rail", "right_rail"]
const ORDERS: Array[String] = ["EN", "YX"]
## The codes of the Křovák grid, whose coordinates alone are written as positive Y and X (`coypu_kernel.crs.KROVAK_EPSG`).
const KROVAK_CODES: Array[String] = ["EPSG:2065", "EPSG:5221", "EPSG:5513", "EPSG:5514", "EPSG:8352", "EPSG:8353"]
const INTERVAL_MIN_M := 0.1
const INTERVAL_MAX_M := 10000.0
const INTERVAL_DEFAULT_M := 20.0
const DECIMALS_MAX := 6
const DECIMALS_DEFAULT := 3
const WIDTH_PX := 640

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	if method == "job.cancel":
		return await Backend.cancel_job(String(params.get("job_id", "")))
	return await Backend.request(method, params, EXPORT_TIMEOUT_SEC)
## `func() -> String`: a new job id. Tests replace it.
var job_ids: Callable = func() -> String: return Backend.new_job_id()

var _track: OptionButton
var _points: OptionButton
var _interval: NumberField
var _lines := {}  # line -> CheckBox
var _offsets: LineEdit
var _order: OptionButton
var _decimals: SpinBox
var _format: OptionButton
var _language: OptionButton
var _path: LineEdit
var _browse: Button
var _overwrite: CheckBox
var _error: Label
var _summary: Label
var _progress_row: HBoxContainer
var _file_dialog: FileDialog
var _busy := false
var _job_id := ""


func _init() -> void:
	name = "SettingOutExportDialog"
	title = tr("Setting-out table")
	ok_button_text = tr("Export")
	cancel_button_text = tr("Close")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(func() -> void: run_export())


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## The offsets of a text such as "-2.5; 3": numbers in metres between semicolons. Null when it is not such a list; an empty text is none.
static func parse_offsets(text: String) -> Variant:
	var found: Array[float] = []
	for part: String in text.split(";", false):
		var token := part.strip_edges()
		if token.is_empty():
			continue
		var plain := NumberField.plain(token)
		if not plain.is_valid_float():
			return null
		found.append(plain.to_float())
	return found


## The orders of the coordinates that fit the project's `crs`: Y and X, both positive, only for the Křovák grid.
static func orders_of(crs: String) -> Array[String]:
	var krovak := KROVAK_CODES.has(crs.to_upper()) or (not crs.to_upper().begins_with("EPSG:") and crs.to_lower().contains("krovak"))
	var fitting: Array[String] = ["EN"]
	if krovak:
		fitting.append("YX")
	return fitting


## Checks `form` and turns it into the `design.export_setting_out` params, before anything is sent. Keys of `form`: `design_id`, `points`,
## `interval_m` (NAN for a field that holds no number), `lines` (the ticked ones), `offsets` (the text), `order`, `decimals`, `format`,
## `language`, `path` and `overwrite`. Returns `{"ok": true, "params": {...}}` or `{"ok": false, "error": sentence}`.
static func build_params(form: Dictionary) -> Dictionary:
	if String(form.get("design_id", "")).is_empty():
		return _refusal(TranslationServer.translate("Choose the track first."))
	var points := String(form.get("points", "both"))
	var interval := float(form.get("interval_m", INTERVAL_DEFAULT_M))
	if points != "main" and (is_nan(interval) or interval < INTERVAL_MIN_M or interval > INTERVAL_MAX_M):
		return _refusal(TranslationServer.translate("The interval must be from %s to %s m.") % [Fmt.number(INTERVAL_MIN_M, 1), Fmt.number(INTERVAL_MAX_M, 0)])
	var offsets: Variant = parse_offsets(String(form.get("offsets", "")))
	if offsets == null:
		return _refusal(TranslationServer.translate("Type the offsets as numbers in metres between semicolons, such as -2.5; 3."))
	var lines: Array = form.get("lines", [])
	if lines.is_empty() and (offsets as Array).is_empty():
		return _refusal(TranslationServer.translate("Tick the axis or a rail, or type an offset."))
	var path := String(form.get("path", "")).strip_edges()
	if path.is_empty():
		return _refusal(TranslationServer.translate("Choose where to save the file first."))
	if not path.is_absolute_path() or path.begins_with("res://") or path.begins_with("user://"):
		return _refusal(TranslationServer.translate("Enter the full path of the file, including its folder."))
	var format := String(form.get("format", FORMATS[0]))
	var params := {
		"design_id": String(form["design_id"]), "points": points, "lines": lines, "offsets": offsets, "order": String(form.get("order", "EN")),
		"decimals": int(form.get("decimals", DECIMALS_DEFAULT)), "format": format, "language": String(form.get("language", "en")),
		"path": with_suffix(path, format), "overwrite": bool(form.get("overwrite", false)),
	}
	if points != "main":
		params["interval_m"] = interval
	return {"ok": true, "params": params}


static func _refusal(sentence: String) -> Dictionary:
	return {"ok": false, "error": sentence}


## `path` ending in the format's suffix: another table suffix is replaced, any other name keeps its own.
static func with_suffix(path: String, format: String) -> String:
	if path.get_extension().to_lower() == format:
		return path
	var stem := path.get_basename() if FORMATS.has(path.get_extension().to_lower()) else path
	return stem + "." + format


## The status-bar line of a finished export.
static func summary_of(result: Dictionary) -> String:
	var rows := int(result.get("rows", 0))
	return TranslationServer.translate("Setting-out table written: %s, %s") % [String(result.get("path", "")).get_file(),
		TranslationServer.translate_plural("%s point", "%s points", rows) % Fmt.count(rows, true)]


# --- dialog -----------------------------------------------------------------------------------------------

func track_choice() -> OptionButton:
	return _track


func points_choice() -> OptionButton:
	return _points


func interval_field() -> NumberField:
	return _interval


func line_check(line: String) -> CheckBox:
	return _lines.get(line) as CheckBox


func offsets_field() -> LineEdit:
	return _offsets


func order_choice() -> OptionButton:
	return _order


func format_choice() -> OptionButton:
	return _format


func path_field() -> LineEdit:
	return _path


func overwrite_check() -> CheckBox:
	return _overwrite


func error_text() -> String:
	return _error.text if _error.visible else ""


func summary_text() -> String:
	return _summary.text if _summary.visible else ""


func is_busy() -> bool:
	return _busy


## Fills the form (`alignments` as [method Session.alignments] gives them; `chosen` the one to start with; `crs` the project's) and opens
## the window centred.
func open(alignments: Array[Dictionary], chosen: String = "", crs: String = "") -> void:
	prepare(alignments, chosen, crs)
	popup_centered(Vector2i(WIDTH_PX, 0))


## [method open] without showing the window (tests).
func prepare(alignments: Array[Dictionary], chosen: String = "", crs: String = "") -> void:
	_show_error("")
	_offer_orders(orders_of(crs))
	_summary.visible = false
	_track.clear()
	for entry in alignments:
		var shown := String(entry.get("name", "")).strip_edges()
		_track.add_item(shown if not shown.is_empty() else tr("Unnamed alignment"))
		_track.set_item_metadata(_track.item_count - 1, String(entry.get("alignment_id", "")))
		if String(entry.get("alignment_id", "")) == chosen:
			_track.select(_track.item_count - 1)
	if _path.text.is_empty():
		_path.text = OS.get_system_dir(OS.SYSTEM_DIR_DOCUMENTS).path_join("setting_out." + _chosen(_format))
	_refresh()


func _offer_orders(orders: Array[String]) -> void:
	var held := _chosen(_order)
	var titles := {"EN": tr("E, N of the project"), "YX": tr("Y, X, both positive")}
	_order.clear()
	for order: String in orders:
		_order.add_item(String(titles[order]))
		_order.set_item_metadata(_order.item_count - 1, order)
		if order == held:
			_order.select(_order.item_count - 1)


## The form as the widgets hold it ([method build_params] takes it).
func collect_form() -> Dictionary:
	var lines: Array[String] = []
	for line: String in LINES:
		if (_lines[line] as CheckBox).button_pressed:
			lines.append(line)
	return {
		"design_id": _chosen(_track), "points": _chosen(_points), "interval_m": _interval.value() if _interval.is_valid() else NAN,
		"lines": lines, "offsets": _offsets.text, "order": _chosen(_order), "decimals": int(_decimals.value), "format": _chosen(_format),
		"language": _chosen(_language), "path": _path.text, "overwrite": _overwrite.button_pressed,
	}


## Coroutine: checks the form, writes the table and shows the outcome in the dialog, which stays open. Resolves to
## `{"ok", "cancelled", "message", "result"}`.
func run_export() -> Dictionary:
	if _busy:
		return _outcome(false, false, "")
	_show_error("")
	_summary.visible = false
	var built := build_params(collect_form())
	if not bool(built["ok"]):
		_show_error(String(built["error"]))
		return _outcome(false, false, String(built["error"]))
	var params: Dictionary = built["params"]
	_path.text = String(params["path"])
	_job_id = String(job_ids.call())
	params["job_id"] = _job_id
	_set_busy(true)
	var reply: IpcEnvelope = await requester.call("design.export_setting_out", params)
	_job_id = ""
	_set_busy(false)
	if reply == null or reply.type != "res":
		var cancelled := reply != null and String(reply.error.get("code", "")) == CANCELLED_CODE
		var sentence := tr("No answer from the calculation service.")
		if cancelled:
			sentence = tr("Cancelled: no file was written.")
		elif reply != null:
			sentence = Messages.of_error(reply.error)
		_show_error(sentence)
		return _outcome(false, cancelled, sentence)
	var summary := summary_of(reply.result)
	var lines := PackedStringArray([summary])
	for ref: Variant in reply.result.get("warning_refs", []):
		if ref is Dictionary:
			lines.append(Messages.ref_text(ref))
	_summary.text = "\n".join(lines)
	_summary.visible = true
	_fit.call_deferred()
	exported.emit(reply.result, summary)
	var outcome := _outcome(true, false, summary)
	outcome["result"] = reply.result
	return outcome


## Coroutine: sends `job.cancel` for the export running now; nothing when none runs.
func cancel_running() -> void:
	if not _job_id.is_empty():
		await requester.call("job.cancel", {"job_id": _job_id})


func _outcome(ok: bool, cancelled: bool, message: String) -> Dictionary:
	return {"ok": ok, "cancelled": cancelled, "message": message, "result": {}}


static func _chosen(choice: OptionButton) -> String:
	return String(choice.get_item_metadata(choice.selected)) if choice.selected >= 0 else ""


func _refresh() -> void:
	_interval.editable = not _busy and _chosen(_points) != "main"


func _set_busy(busy: bool) -> void:
	_busy = busy
	get_ok_button().disabled = busy
	get_cancel_button().disabled = busy
	_progress_row.visible = busy
	for field: LineEdit in [_path, _offsets]:
		field.editable = not busy
	_decimals.editable = not busy
	for button: BaseButton in [_track, _points, _order, _format, _language, _browse, _overwrite] + _lines.values():
		button.disabled = busy
	_refresh()
	_fit.call_deferred()


func _show_error(sentence: String) -> void:
	_error.text = sentence
	_error.visible = not sentence.is_empty()
	_fit.call_deferred()


## Shrinks the dialog to its rows at its fixed width after a row is shown or hidden, and centres it again.
func _fit() -> void:
	if not visible:
		return
	size = Vector2i(WIDTH_PX, 0)
	reset_size()
	var area := Vector2i(get_tree().root.get_visible_rect().size)
	position = Vector2i(maxi((area.x - size.x) / 2, 0), maxi((area.y - size.y) / 2, 0))


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 10)
	add_child(column)
	column.add_child(_wrapped("Hint", &"HintLabel",
		tr("Writes the points to set out on the ground: station, coordinates, height, bearing, radius and cant. Distances are map lengths; the head of the table says how they differ from the ground.")))

	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 12)
	grid.add_theme_constant_override(&"v_separation", 8)
	column.add_child(grid)

	_track = _add_choice(grid, tr("Track"), "Track", [], [])
	_points = _add_choice(grid, tr("Points"), "Points", POINTS,
		[tr("Main points and an interval"), tr("Main points"), tr("At an interval")])
	_points.item_selected.connect(func(_index: int) -> void: _refresh())
	_add_label(grid, tr("Interval [m]"))
	_interval = NumberField.new()
	_interval.name = "Interval"
	_interval.display_decimals = -1
	_interval.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_interval.set_value(INTERVAL_DEFAULT_M)
	_interval.tooltip_text = tr("The points lie at whole multiples of the interval of the shown chainage.")
	grid.add_child(_interval)

	_add_label(grid, tr("Lines", "setting out"))
	var line_row := HBoxContainer.new()
	line_row.add_theme_constant_override(&"separation", 16)
	var titles := {"axis": tr("Axis"), "left_rail": tr("Left rail"), "right_rail": tr("Right rail")}
	for line: String in LINES:
		var check := CheckBox.new()
		check.name = "On_" + line
		check.text = String(titles[line])
		check.button_pressed = line == "axis"
		line_row.add_child(check)
		_lines[line] = check
	grid.add_child(line_row)
	_add_label(grid, tr("Offsets [m]"))
	_offsets = LineEdit.new()
	_offsets.name = "Offsets"
	_offsets.placeholder_text = tr("None, or such as -2.5; 3 (left is positive)")
	_offsets.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.add_child(_offsets)

	_order = _add_choice(grid, tr("Coordinates"), "Order", [], [])
	_offer_orders(orders_of(""))
	_order.tooltip_text = tr("Y and X, both positive, is how the Křovák grid is written in the field; the bearing is then from the +X axis. Other grids have only E and N.")
	_add_label(grid, tr("Decimals"))
	_decimals = SpinBox.new()
	_decimals.max_value = DECIMALS_MAX
	_decimals.value = DECIMALS_DEFAULT
	grid.add_child(_decimals)
	_format = _add_choice(grid, tr("Format"), "Format", FORMATS, [tr("Workbook (.xlsx)"), tr("Text table (.csv)"), tr("Document (.pdf)")])
	_format.item_selected.connect(func(_index: int) -> void: _on_format_selected())
	_language = _add_choice(grid, tr("Language"), "Language", ["en", "cs"], ["English", "Čeština"])
	_language.select(1 if TranslationServer.get_locale().begins_with("cs") else 0)

	_add_label(grid, tr("Save to"))
	var path_row := HBoxContainer.new()
	path_row.add_theme_constant_override(&"separation", 6)
	path_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path = LineEdit.new()
	_path.name = "Path"
	_path.placeholder_text = tr("Choose a file; it must be outside the project folder")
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

	_progress_row = HBoxContainer.new()
	_progress_row.visible = false
	var progress := Label.new()
	progress.text = tr("Writing the file…")
	progress.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_progress_row.add_child(progress)
	var cancel := Button.new()
	cancel.name = "CancelJob"
	cancel.text = tr("Cancel")
	cancel.tooltip_text = tr("Stop the export; no file is written.")
	cancel.pressed.connect(cancel_running)
	_progress_row.add_child(cancel)
	column.add_child(_progress_row)
	_error = _wrapped("Error", &"ErrorLabel", "")
	_error.visible = false
	column.add_child(_error)
	_summary = _wrapped("Summary", &"", "")
	_summary.visible = false
	column.add_child(_summary)

	_file_dialog = FileDialog.new()
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.file_mode = FileDialog.FILE_MODE_SAVE_FILE
	_file_dialog.use_native_dialog = true
	_file_dialog.title = tr("Save the setting-out table")
	_file_dialog.file_selected.connect(func(picked: String) -> void: _path.text = with_suffix(picked, _chosen(_format)))
	add_child(_file_dialog)


func _wrapped(node_name: String, variation: StringName, text: String) -> Label:
	var label := Label.new()
	label.name = node_name
	label.text = text
	label.theme_type_variation = variation
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	return label


func _add_choice(grid: GridContainer, caption: String, node_name: String, values: Array, titles: Array) -> OptionButton:
	_add_label(grid, caption)
	var choice := OptionButton.new()
	choice.name = node_name
	choice.fit_to_longest_item = false
	choice.clip_text = true
	choice.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for index in values.size():
		choice.add_item(String(titles[index]))
		choice.set_item_metadata(index, String(values[index]))
	grid.add_child(choice)
	return choice


func _add_label(grid: GridContainer, text: String) -> void:
	var label := Label.new()
	label.text = text
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	grid.add_child(label)


func _on_format_selected() -> void:
	if not _path.text.strip_edges().is_empty():
		_path.text = with_suffix(_path.text.strip_edges(), _chosen(_format))


func _on_browse_pressed() -> void:
	var current := _path.text.strip_edges()
	if not current.is_empty():
		_file_dialog.current_dir = current.get_base_dir()
		_file_dialog.current_file = current.get_file()
	_file_dialog.clear_filters()
	_file_dialog.add_filter("*." + _chosen(_format))
	_file_dialog.popup_centered_ratio(0.6)

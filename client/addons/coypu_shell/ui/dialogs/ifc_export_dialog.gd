class_name IfcExportDialog
extends ConfirmationDialog
## "Export IFC…" (T-227, contract 3): writes the IFC 4.3 file of a variant with `ifc.export`, then validates it with
## `ifc.validate`, and shows the result: the products written, the kinds left unmapped with their counts, and the findings
## grouped by layer, each a translated sentence from its key and arguments, with its GlobalId to copy.
##
## Rules this dialog enforces:
## - The path is checked before anything is sent: it must be absolute and end in `.ifc` ([method build_params]).
## - An existing file is replaced only after a second, explicit yes; `overwrite: true` is never assumed. A file that
##   appears between the check and the export is caught by the backend's `ifc.overwrite_refused` and goes through the
##   same question once.
## - Both requests are jobs: their `job.progress` events update the progress line, and Cancel sends `job.cancel`.
## - A refusal is shown in the dialog as its key's sentence (Messages), and the dialog stays open.
## - The backend writes the file and validates it; the client builds nothing (ADR 0001).

## Emitted when an export has finished (validated or not). `summary` is the status-bar line.
signal exported(result: Dictionary, summary: String)

const SLEEPERS_NONE := "none"
const SLEEPERS_INSTANCES := "instances"
const BUFFER_MIN_M := 1.0
const BUFFER_MAX_M := 5000.0
const BUFFER_DEFAULT_M := 50.0
const LAYERS: Array[int] = [1, 2, 3]
## The export and the validation of a scenario take up to a minute and two (ADR 0024 §12); the wait is a backstop.
const EXPORT_TIMEOUT_SEC := 900.0
const VALIDATE_TIMEOUT_SEC := 900.0
const OVERWRITE_KEY := "ifc.overwrite_refused"
const IFC_EXTENSION := "ifc"
const EXPORT_PHASE := "export"
const CANCELLED_CODE := "E_CANCELLED"
const WIDTH_PX := 720
const RESULT_HEIGHT_PX := 220.0

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	var timeout := EXPORT_TIMEOUT_SEC if method == "ifc.export" else VALIDATE_TIMEOUT_SEC
	if method == "job.cancel":
		return await Backend.cancel_job(String(params.get("job_id", "")))
	return await Backend.request(method, params, timeout)

## Optional `func(path: String) -> bool` (a coroutine allowed) that answers the overwrite question; tests set it.
var overwrite_decider: Callable
## `func() -> String`: a new job id. Tests replace it.
var job_ids: Callable = func() -> String: return Backend.new_job_id()

var _variants: Array[Dictionary] = []
var _path: LineEdit
var _browse: Button
var _variant: OptionButton
var _terrain: CheckBox
var _buffer: SpinBox
var _sleepers: OptionButton
var _validate: CheckBox
var _error: Label
var _progress: Label
var _cancel_job: Button
var _result_box: VBoxContainer
var _result_summary: Label
var _unmapped: Label
var _notes: Label  # the export's info notes (T-265)
var _findings: Tree
var _file_dialog: FileDialog
var _overwrite_dialog: ConfirmationDialog
var _overwrite_answer := 0  # 0 pending, 1 yes, -1 no
var _busy := false
var _job_id := ""
var _phase := ""
var _last_result: Dictionary = {}


func _init() -> void:
	name = "IfcExportDialog"
	title = tr("Export IFC 4.3")
	ok_button_text = tr("Export")
	cancel_button_text = tr("Close")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(_on_confirmed)


func _ready() -> void:
	if not Backend.job_progress.is_connected(_on_job_progress):
		Backend.job_progress.connect(_on_job_progress)


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## Checks `form` and turns it into `ifc.export` params, before anything is sent. Keys of `form`: `path`, `variant` ("" is
## the preferred one), `terrain`, `buffer_m`, `sleepers`, `overwrite`. Returns `{"ok": true, "params": {...}}` or
## `{"ok": false, "error": sentence}`.
static func build_params(form: Dictionary) -> Dictionary:
	var path := String(form.get("path", "")).strip_edges()
	if path.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose where to save the IFC file first.")}
	if not path.is_absolute_path() or path.begins_with("res://") or path.begins_with("user://"):
		return {"ok": false, "error": TranslationServer.translate("Enter the full path of the file, including its folder.")}
	if path.get_extension().to_lower() != "ifc":
		return {"ok": false, "error": TranslationServer.translate("The file name must end in .ifc.")}
	var buffer_m := float(form.get("buffer_m", BUFFER_DEFAULT_M))
	var terrain := bool(form.get("terrain", false))
	if terrain and not (buffer_m >= BUFFER_MIN_M and buffer_m <= BUFFER_MAX_M):
		return {"ok": false, "error": TranslationServer.translate("The terrain buffer must be between %s and %s m.") % [
			Fmt.number(BUFFER_MIN_M, 0), Fmt.number(BUFFER_MAX_M, 0)]}
	var sleepers := String(form.get("sleepers", SLEEPERS_NONE))
	var options := {"terrain": terrain, "sleepers": sleepers}
	if terrain:
		options["terrain_buffer_m"] = buffer_m
	var params := {"path": path, "options": options, "overwrite": bool(form.get("overwrite", false))}
	var variant := String(form.get("variant", ""))
	if not variant.is_empty():
		params["variant"] = variant
	return {"ok": true, "params": params}


## The findings of an `ifc.validate` result by layer: `{1: [finding, ...], 2: [...], 3: [...]}`, each list in the
## backend's order. A finding of a layer outside 1 to 3 goes with layer 2.
static func findings_by_layer(result: Dictionary) -> Dictionary:
	var grouped := {}
	for layer in LAYERS:
		grouped[layer] = []
	for item: Variant in result.get("findings", []):
		if not item is Dictionary:
			continue
		var layer := int((item as Dictionary).get("layer", 2))
		(grouped[layer if LAYERS.has(layer) else 2] as Array).append(item)
	return grouped


## The sentence of one finding: the translation of its key with its arguments, else the backend's English.
static func finding_text(finding: Dictionary) -> String:
	var args: Variant = finding.get("args")
	return Messages.text(String(finding.get("key", "")), args if args is Dictionary else {}, String(finding.get("message", "")))


## The heading of a layer's group, with its count.
static func layer_heading(layer: int, count: int) -> String:
	var names := {
		1: TranslationServer.translate("Layer 1: the schema's rules"),
		2: TranslationServer.translate("Layer 2: the structural rules"),
		3: TranslationServer.translate("Layer 3: the alignments read back"),
	}
	return TranslationServer.translate("%s (%s)") % [String(names.get(layer, "")), Fmt.count(count, true)]


## The unmapped kinds of an `ifc.export` result as one line, "kind × count" joined by commas, or "" when none.
static func unmapped_text(result: Dictionary) -> String:
	var parts := PackedStringArray()
	for item: Variant in result.get("unmapped", []):
		if item is Dictionary:
			parts.append(TranslationServer.translate("%s × %s") % [String(item.get("kind", "")), Fmt.count(int(item.get("count", 0)), true)])
	return ", ".join(parts)


## The info notes of an `ifc.export` result (T-265: the drawings left out, the tiny segments merged), one per line, each the translation
## of its key with its arguments, else the backend's English; "" when there are none.
static func notes_text(result: Dictionary) -> String:
	var parts := PackedStringArray()
	for ref: Variant in result.get("note_refs", []):
		if ref is Dictionary:
			parts.append(finding_text(ref))
	return "\n".join(parts)


static func products_text(count: int) -> String:
	return TranslationServer.translate_plural("%s product", "%s products", count) % Fmt.count(count, true)


## The status-bar line of a finished export.
static func summary_of(result: Dictionary, validation: Variant) -> String:
	var line := TranslationServer.translate("IFC written: %s, %s") % [
		String(result.get("path", "")).get_file(), products_text(int(result.get("products", 0)))]
	if validation is Dictionary:
		var found := ((validation as Dictionary).get("findings", []) as Array).size()
		if found == 0:
			line += " | " + TranslationServer.translate("valid")
		else:
			line += " | " + TranslationServer.translate_plural("%s finding", "%s findings", found) % Fmt.count(found, true)
	return line


# --- dialog -----------------------------------------------------------------------------------------------

func path_field() -> LineEdit:
	return _path


func variant_choice() -> OptionButton:
	return _variant


func terrain_check() -> CheckBox:
	return _terrain


func buffer_field() -> SpinBox:
	return _buffer


func sleepers_choice() -> OptionButton:
	return _sleepers


func validate_check() -> CheckBox:
	return _validate


func error_text() -> String:
	return _error.text if _error.visible else ""


func progress_text() -> String:
	return _progress.text if _progress.visible else ""


func cancel_job_button() -> Button:
	return _cancel_job


func findings_tree() -> Tree:
	return _findings


func result_text() -> String:
	return _result_summary.text if _result_box.visible else ""


func unmapped_label() -> Label:
	return _unmapped


func notes_label() -> Label:
	return _notes


func is_busy() -> bool:
	return _busy


## The id of the job running now, or "".
func job_id() -> String:
	return _job_id


## Fills the form (`variants` as `variant.list` gives them) and opens the window centred.
func open(variants: Array[Dictionary]) -> void:
	prepare(variants)
	popup_centered(Vector2i(WIDTH_PX, 0))


## [method open] without showing the window (tests, and the capture driver which shows it itself).
func prepare(variants: Array[Dictionary]) -> void:
	_variants = variants
	_show_error("")
	_show_result({}, null)
	_variant.clear()
	var preferred := 0
	for entry in variants:
		var index := _variant.item_count
		var label := String(entry.get("name", ""))
		if bool(entry.get("preferred", false)):
			label = tr("%s (preferred)") % label
			preferred = index
		_variant.add_item(label)
		_variant.set_item_metadata(index, String(entry.get("id", "")))
	if _variant.item_count == 0:
		_variant.add_item(tr("The preferred variant"))
		_variant.set_item_metadata(0, "")
	_variant.select(preferred)
	if _path.text.is_empty():
		_path.text = OS.get_system_dir(OS.SYSTEM_DIR_DOCUMENTS).path_join("project.ifc")
	_refresh_enabled()


## The form as the widgets hold it ([method build_params] takes it).
func collect_form() -> Dictionary:
	return {
		"path": _path.text,
		"variant": _selected_variant(),
		"terrain": _terrain.button_pressed,
		"buffer_m": _buffer.value,
		"sleepers": String(_sleepers.get_item_metadata(_sleepers.selected)),
		"overwrite": false,
	}


## Coroutine: checks the form, asks about an existing file, runs the export and, when asked, the validation, and shows
## the result in the dialog, which stays open. Resolves to `{"ok", "cancelled", "message", "result", "validation"}`.
func run_export() -> Dictionary:
	if _busy:
		return _outcome(false, true, "")
	_show_error("")
	var built := build_params(collect_form())
	if not bool(built["ok"]):
		_show_error(String(built["error"]))
		return _outcome(false, false, String(built["error"]))
	var params: Dictionary = built["params"]
	if FileAccess.file_exists(String(params["path"])):
		if not await _ask_overwrite(String(params["path"])):
			return _outcome(false, true, "")
		params["overwrite"] = true

	_set_busy(true, "export")
	var reply := await _job("ifc.export", params)
	if reply.type != "res" and not bool(params["overwrite"]) and String(reply.error.get("key", "")) == OVERWRITE_KEY:
		_set_busy(false, "")
		if not await _ask_overwrite(String(params["path"])):
			return _outcome(false, true, "")
		params["overwrite"] = true
		_set_busy(true, "export")
		reply = await _job("ifc.export", params)
	if reply.type != "res":
		_set_busy(false, "")
		return _refused(reply, "export")
	var result: Dictionary = reply.result
	var validation: Variant = null
	if _validate.button_pressed:
		_set_busy(true, "validate")
		var checked := await _job("ifc.validate", {"path": String(result.get("path", params["path"]))})
		if checked.type != "res":
			_set_busy(false, "")
			_show_result(result, null)
			return _refused(checked, "validate")
		validation = checked.result
	_set_busy(false, "")
	_show_result(result, validation)
	var summary := summary_of(result, validation)
	exported.emit(result, summary)
	var outcome := _outcome(true, false, summary)
	outcome["result"] = result
	outcome["validation"] = validation
	return outcome


## Coroutine: sends `job.cancel` for the job running now. Nothing when none runs.
func cancel_running() -> void:
	if _job_id.is_empty():
		return
	await requester.call("job.cancel", {"job_id": _job_id})


## Shows the result of an export and its validation (`validation` null when it did not run); an empty `result` hides it.
func show_result(result: Dictionary, validation: Variant) -> void:
	_show_result(result, validation)


func _outcome(ok: bool, cancelled: bool, message: String) -> Dictionary:
	return {"ok": ok, "cancelled": cancelled, "message": message, "result": {}, "validation": null}


## A refusal of `phase` ("export" or "validate"), shown in the dialog as its key's sentence.
func _refused(reply: IpcEnvelope, phase: String) -> Dictionary:
	if String(reply.error.get("code", "")) == CANCELLED_CODE:
		var stopped := tr("Cancelled: nothing was written.") if phase == "export" else tr("Cancelled: the file was written but not validated.")
		_show_error(stopped)
		return _outcome(false, true, stopped)
	var sentence := Messages.of_error(reply.error)
	_show_error(sentence)
	return _outcome(false, false, sentence)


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
	var step := String(progress.get("phase", progress.get("stage", "")))
	var text := tr("Exporting…") if _phase == "export" else tr("Validating…")
	if total != null and int(total) > 0:
		text = tr("%s %s of %s") % [text, Fmt.count(done, true), Fmt.count(int(total), true)]
	elif not step.is_empty():
		text = tr("%s (%s)") % [text, step]
	_progress.text = text


func _on_confirmed() -> void:
	run_export()


## Asks "replace?" for `path`; true only on an explicit yes.
func _ask_overwrite(path: String) -> bool:
	if overwrite_decider.is_valid():
		return bool(await overwrite_decider.call(path))
	_overwrite_dialog.dialog_text = tr("This file already exists:\n\n%s\n\nReplace it?") % path
	_overwrite_answer = 0
	_overwrite_dialog.popup_centered()
	while _overwrite_answer == 0:
		await get_tree().process_frame
	return _overwrite_answer > 0


func _selected_variant() -> String:
	if _variant.selected < 0:
		return ""
	return String(_variant.get_item_metadata(_variant.selected))


func _refresh_enabled() -> void:
	_buffer.editable = _terrain.button_pressed and not _busy
	for control: Control in [_path, _browse, _variant, _terrain, _sleepers, _validate]:
		if control is LineEdit:
			(control as LineEdit).editable = not _busy
		elif control is BaseButton:
			(control as BaseButton).disabled = _busy


func _set_busy(busy: bool, phase: String) -> void:
	_busy = busy
	_phase = phase
	get_ok_button().disabled = busy
	get_cancel_button().disabled = busy
	_cancel_job.visible = busy
	_progress.visible = busy
	if busy:
		var exporting := phase == EXPORT_PHASE
		_progress.text = tr("Exporting…") if exporting else tr("Validating…")
	_refresh_enabled()


func _show_error(sentence: String) -> void:
	_error.text = sentence
	_error.visible = not sentence.is_empty()
	_fit.call_deferred()


## Shrinks the dialog to its rows at its fixed width after a row is shown or hidden, and centres it again in the window, so the
## result's rows never push its buttons past the window's bottom edge.
func _fit() -> void:
	if not visible:
		return
	size = Vector2i(WIDTH_PX, 0)
	reset_size()
	var area := Vector2i(get_tree().root.get_visible_rect().size)
	position = Vector2i(maxi((area.x - size.x) / 2, 0), maxi((area.y - size.y) / 2, 0))


func _show_result(result: Dictionary, validation: Variant) -> void:
	_fill_result(result, validation)
	_fit.call_deferred()


func _fill_result(result: Dictionary, validation: Variant) -> void:
	_last_result = result
	_findings.clear()
	if result.is_empty():
		_result_box.visible = false
		return
	_result_box.visible = true
	_result_summary.text = tr("%s written to %s.") % [products_text(int(result.get("products", 0))), String(result.get("path", ""))]
	var unmapped := unmapped_text(result)
	_unmapped.text = tr("Unmapped kinds: %s") % unmapped if not unmapped.is_empty() else tr("Every kind is mapped.")
	_notes.text = notes_text(result)
	_notes.visible = not _notes.text.is_empty()
	var root := _findings.create_item()
	if not validation is Dictionary:
		var skipped := _findings.create_item(root)
		skipped.set_text(0, tr("Not validated."))
		return
	var grouped := findings_by_layer(validation)
	for layer in LAYERS:
		var items: Array = grouped[layer]
		var heading := _findings.create_item(root)
		heading.set_text(0, layer_heading(layer, items.size()))
		heading.set_selectable(0, false)
		heading.set_selectable(1, false)
		for finding: Dictionary in items:
			var row := _findings.create_item(heading)
			row.set_text(0, finding_text(finding))
			row.set_tooltip_text(0, finding_text(finding))
			var gid: Variant = finding.get("global_id")
			if gid != null and not String(gid).is_empty():
				row.set_text(1, String(gid))
				row.set_metadata(1, String(gid))
				row.add_button(1, _copy_icon(), 0, false, tr("Copy the GlobalId"))
	if ((validation as Dictionary).get("findings", []) as Array).is_empty():
		var clean := _findings.create_item(root)
		clean.set_text(0, tr("No findings: the file is valid."))


## Copies the GlobalId of `item` to the clipboard; returns it ("" when the row has none).
func copy_global_id(item: TreeItem) -> String:
	var gid: Variant = item.get_metadata(1)
	if gid == null or String(gid).is_empty():
		return ""
	DisplayServer.clipboard_set(String(gid))
	return String(gid)


func _on_tree_button(item: TreeItem, _column: int, _id: int, _mouse_button: int) -> void:
	copy_global_id(item)


func _copy_icon() -> Texture2D:
	return Ribbon.load_icon("copy")


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 10)
	add_child(column)

	var hint := Label.new()
	hint.text = tr("Writes the IFC 4.3 file of a variant: its georeferencing, its spatial structure, the alignments, the track, the structures and the placed objects. The file is then checked offline.")
	hint.theme_type_variation = &"HintLabel"
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	column.add_child(hint)

	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 12)
	grid.add_theme_constant_override(&"v_separation", 8)
	column.add_child(grid)

	_add_label(grid, tr("Save to"))
	var path_row := HBoxContainer.new()
	path_row.add_theme_constant_override(&"separation", 6)
	path_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path = LineEdit.new()
	_path.name = "Path"
	_path.placeholder_text = tr("The full path of the .ifc file to write")
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	path_row.add_child(_path)
	_browse = Button.new()
	_browse.text = tr("Browse…")
	_browse.pressed.connect(_on_browse_pressed)
	path_row.add_child(_browse)
	grid.add_child(path_row)

	_add_label(grid, tr("Variant"))
	_variant = OptionButton.new()
	_variant.name = "Variant"
	_variant.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_variant.tooltip_text = tr("One variant per file: the preferred one unless you choose another.")
	grid.add_child(_variant)

	_add_label(grid, tr("Terrain"))
	var terrain_row := HBoxContainer.new()
	terrain_row.add_theme_constant_override(&"separation", 8)
	_terrain = CheckBox.new()
	_terrain.name = "Terrain"
	_terrain.text = tr("Export the terrain inside the corridor, widened by")
	_terrain.button_pressed = false
	_terrain.toggled.connect(func(_on: bool) -> void: _refresh_enabled())
	terrain_row.add_child(_terrain)
	_buffer = SpinBox.new()
	_buffer.name = "Buffer"
	_buffer.min_value = BUFFER_MIN_M
	_buffer.max_value = BUFFER_MAX_M
	_buffer.step = 1.0
	_buffer.value = BUFFER_DEFAULT_M
	_buffer.suffix = "m"
	terrain_row.add_child(_buffer)
	grid.add_child(terrain_row)

	_add_label(grid, tr("Sleepers"))
	_sleepers = OptionButton.new()
	_sleepers.name = "Sleepers"
	_sleepers.add_item(tr("None"))
	_sleepers.set_item_metadata(0, SLEEPERS_NONE)
	_sleepers.add_item(tr("Each sleeper as an element"))
	_sleepers.set_item_metadata(1, SLEEPERS_INSTANCES)
	_sleepers.select(0)
	_sleepers.tooltip_text = tr("Sleepers as elements make the file much larger.")
	grid.add_child(_sleepers)

	_add_label(grid, tr("Check"))
	_validate = CheckBox.new()
	_validate.name = "Validate"
	_validate.text = tr("Validate after export")
	_validate.button_pressed = true
	grid.add_child(_validate)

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
	_cancel_job.tooltip_text = tr("Stop the export or the validation.")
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

	_result_box = VBoxContainer.new()
	_result_box.name = "Result"
	_result_box.add_theme_constant_override(&"separation", 6)
	_result_box.visible = false
	column.add_child(_result_box)
	_result_summary = Label.new()
	_result_summary.name = "Summary"
	_result_summary.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_result_summary.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_result_box.add_child(_result_summary)
	_unmapped = Label.new()
	_unmapped.name = "Unmapped"
	_unmapped.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_unmapped.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_result_box.add_child(_unmapped)
	_notes = Label.new()
	_notes.name = "Notes"
	_notes.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_notes.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_notes.visible = false
	_result_box.add_child(_notes)
	_findings = Tree.new()
	_findings.name = "Findings"
	_findings.columns = 2
	_findings.hide_root = true
	_findings.column_titles_visible = true
	_findings.set_column_title(0, tr("Finding"))
	_findings.set_column_title(1, tr("GlobalId"))
	_findings.set_column_expand(0, true)
	_findings.set_column_expand(1, false)
	_findings.set_column_custom_minimum_width(1, 230)
	_findings.custom_minimum_size = Vector2(0, RESULT_HEIGHT_PX)
	_findings.button_clicked.connect(_on_tree_button)
	_result_box.add_child(_findings)

	_file_dialog = FileDialog.new()
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.file_mode = FileDialog.FILE_MODE_SAVE_FILE
	_file_dialog.use_native_dialog = true
	_file_dialog.title = tr("Save the IFC file")
	_file_dialog.add_filter("*.ifc", "IFC")
	_file_dialog.file_selected.connect(_on_file_picked)
	add_child(_file_dialog)

	_overwrite_dialog = ConfirmationDialog.new()
	_overwrite_dialog.title = tr("Replace existing file?")
	_overwrite_dialog.ok_button_text = tr("Replace")
	_overwrite_dialog.cancel_button_text = tr("Keep the existing file")
	_overwrite_dialog.confirmed.connect(func() -> void: _overwrite_answer = 1)
	_overwrite_dialog.canceled.connect(func() -> void: _overwrite_answer = -1)
	add_child(_overwrite_dialog)


func _add_label(grid: GridContainer, text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	grid.add_child(label)
	return label


func _on_browse_pressed() -> void:
	var current := _path.text.strip_edges()
	if not current.is_empty():
		_file_dialog.current_dir = current.get_base_dir()
		_file_dialog.current_file = current.get_file()
	_file_dialog.popup_centered_ratio(0.6)


func _on_file_picked(picked: String) -> void:
	_path.text = with_extension(picked)


## `path` ending in `.ifc`: as it is when it does, else with `.ifc` added (a native picker may leave the extension out).
static func with_extension(path: String) -> String:
	if path.get_extension().to_lower() == IFC_EXTENSION:
		return path
	return "%s.%s" % [path, IFC_EXTENSION]

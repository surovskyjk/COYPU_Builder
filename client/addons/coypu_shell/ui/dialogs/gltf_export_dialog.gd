class_name GltfExportDialog
extends ConfirmationDialog
## "Export glTF…" (T-291, F308): writes a variant, or the stretch of one alignment, as one binary glTF file with `gltf.export`, a job with
## its progress and Cancel, and lists what the file leaves out ([ExportIssues]).
##
## The rules of [IfcExportDialog] hold: the path is checked before anything is sent, a file is replaced only with the box ticked, a
## refusal is shown in the dialog as its key's sentence, and the dialog stays open. The backend writes the file (ADR 0001).

## The file is written. `summary` is the status-bar line.
signal exported(result: Dictionary, summary: String)

const EXPORT_TIMEOUT_SEC := 900.0
const CANCELLED_CODE := "E_CANCELLED"
const GLTF_EXTENSION := "glb"
const TERRAIN := "terrain"
## The layers in the backend's order, each with whether it starts ticked.
const LAYERS := {
	"tracks": true, "junctions": true, "corridors": true, "structures": true, "objects": true, "systems": true, "context": true, TERRAIN: false,
}
const LAYER_COLUMNS := 4
const MARGIN_MAX_M := 5000.0
const MARGIN_DEFAULT_M := 200.0
const WIDTH_PX := 720
const ISSUES_HEIGHT_PX := 200.0

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	if method == "job.cancel":
		return await Backend.cancel_job(String(params.get("job_id", "")))
	return await Backend.request(method, params, EXPORT_TIMEOUT_SEC)
## `func() -> String`: a new job id. Tests replace it.
var job_ids: Callable = func() -> String: return Backend.new_job_id()

var _active_variant := ""
var _designs: Array[Dictionary] = []
var _path: LineEdit
var _browse: Button
var _overwrite: CheckBox
var _variant: OptionButton
var _range: OptionButton
var _stretch_caption: Label  # empty; hidden with the row, so the grid keeps its two columns
var _stretch: HBoxContainer
var _from: NumberField
var _to: NumberField
var _margin: NumberField
var _layers := {}  # layer -> CheckBox
var _error: Label
var _progress_row: HBoxContainer
var _progress: Label
var _cancel_job: Button
var _summary: Label
var _issues: ExportIssues
var _file_dialog: FileDialog
var _busy := false
var _job_id := ""


func _init() -> void:
	name = "GltfExportDialog"
	title = tr("Export glTF")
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

## What each layer holds, in the words of the form.
static func layer_titles() -> Dictionary:
	return {
		"tracks": TranslationServer.translate("Tracks"),
		"junctions": TranslationServer.translate("Junctions"),
		"corridors": TranslationServer.translate("Corridors"),
		"structures": TranslationServer.translate("Structures"),
		"objects": TranslationServer.translate("Objects"),
		"systems": TranslationServer.translate("Systems"),
		"context": TranslationServer.translate("Surroundings"),
		TERRAIN: TranslationServer.translate("Terrain"),
	}


## Checks `form` and turns it into the `gltf.export` params, before anything is sent. Keys of `form`: `path`, `variant` ("" is the
## preferred one), `alignment_id` ("" for the whole variant), `station_from`, `station_to` and `margin_m` (NAN for a field that holds no
## number), `layers` (the ticked ones) and `overwrite`. Returns `{"ok": true, "params": {...}}` or `{"ok": false, "error": sentence}`.
static func build_params(form: Dictionary) -> Dictionary:
	var path := String(form.get("path", "")).strip_edges()
	if path.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose where to save the file first.")}
	if not path.is_absolute_path() or path.begins_with("res://") or path.begins_with("user://"):
		return {"ok": false, "error": TranslationServer.translate("Enter the full path of the file, including its folder.")}
	if path.get_extension().to_lower() != GLTF_EXTENSION:
		return {"ok": false, "error": TranslationServer.translate("The file name must end in .glb.")}
	var layers: Array = form.get("layers", [])
	if layers.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Tick at least one layer.")}
	var params := {"path": path, "layers": layers, "terrain": layers.has(TERRAIN), "overwrite": bool(form.get("overwrite", false))}
	var variant := String(form.get("variant", ""))
	if not variant.is_empty():
		params["variant"] = variant
	var alignment_id := String(form.get("alignment_id", ""))
	if alignment_id.is_empty():
		return {"ok": true, "params": params}
	var from := float(form.get("station_from", NAN))
	var to := float(form.get("station_to", NAN))
	if is_nan(from) or is_nan(to):
		return {"ok": false, "error": TranslationServer.translate("Give the range as two stations, such as 13.306 and 13.850.")}
	if from >= to:
		return {"ok": false, "error": TranslationServer.translate("The range must start before it ends.")}
	var margin := float(form.get("margin_m", MARGIN_DEFAULT_M))
	if is_nan(margin) or margin < 0.0 or margin > MARGIN_MAX_M:
		return {"ok": false, "error": TranslationServer.translate("The width beside the alignment must be from 0 to %s m.") % Fmt.number(MARGIN_MAX_M, 0)}
	params["extent"] = {"along": {"alignment_id": alignment_id, "station_from": from, "station_to": to, "margin_m": margin}}
	return {"ok": true, "params": params}


## The status-bar line of a finished export.
static func summary_of(result: Dictionary) -> String:
	var triangles := int(result.get("triangles", 0))
	return TranslationServer.translate("glTF written: %s, %s") % [String(result.get("path", "")).get_file(),
		TranslationServer.translate_plural("%s triangle", "%s triangles", triangles) % Fmt.count(triangles, true)]


# --- dialog -----------------------------------------------------------------------------------------------

func path_field() -> LineEdit:
	return _path


func overwrite_check() -> CheckBox:
	return _overwrite


func variant_choice() -> OptionButton:
	return _variant


func range_choice() -> OptionButton:
	return _range


## The two stations and the width beside the alignment.
func stretch_fields() -> Array[NumberField]:
	return [_from, _to, _margin]


func stretch_row() -> Control:
	return _stretch


func layer_check(layer: String) -> CheckBox:
	return _layers.get(layer) as CheckBox


func issues_list() -> ExportIssues:
	return _issues


func error_text() -> String:
	return _error.text if _error.visible else ""


func progress_text() -> String:
	return _progress.text if _progress_row.visible else ""


func summary_text() -> String:
	return _summary.text if _summary.visible else ""


func cancel_job_button() -> Button:
	return _cancel_job


func is_busy() -> bool:
	return _busy


## The id of the job running now, or "".
func job_id() -> String:
	return _job_id


## Fills the form (`variants` as `variant.list` gives them, `active` the one shown, `alignments` as [method Session.alignments] gives them)
## and opens the window centred.
func open(variants: Array[Dictionary], active: String, alignments: Array[Dictionary]) -> void:
	prepare(variants, active, alignments)
	popup_centered(Vector2i(WIDTH_PX, 0))


## [method open] without showing the window (tests, and the capture driver which shows it itself).
func prepare(variants: Array[Dictionary], active: String, alignments: Array[Dictionary]) -> void:
	_active_variant = active
	_designs.clear()
	for entry in alignments:
		if bool(entry.get("design", false)):
			_designs.append(entry)
	_show_error("")
	show_result({})
	_variant.clear()
	var shown := 0
	for entry in variants:
		if String(entry.get("id", "")) == active:
			shown = _variant.item_count
		DataText.add_item(_variant, String(entry.get("name", "")))
		_variant.set_item_metadata(_variant.item_count - 1, String(entry.get("id", "")))
	if _variant.item_count == 0:
		_variant.add_item(tr("The preferred variant"))
		_variant.set_item_metadata(0, "")
	_variant.select(shown)
	_fill_range()
	if _path.text.is_empty():
		_path.text = OS.get_system_dir(OS.SYSTEM_DIR_DOCUMENTS).path_join("project.glb")


## The form as the widgets hold it ([method build_params] takes it).
func collect_form() -> Dictionary:
	var layers: Array[String] = []
	for layer: String in LAYERS:
		if (_layers[layer] as CheckBox).button_pressed:
			layers.append(layer)
	return {
		"path": _path.text, "variant": _chosen(_variant), "alignment_id": _chosen(_range), "layers": layers,
		"station_from": _number(_from), "station_to": _number(_to), "margin_m": _number(_margin), "overwrite": _overwrite.button_pressed,
	}


## Coroutine: checks the form, runs the export and shows its result in the dialog, which stays open. Resolves to
## `{"ok", "cancelled", "message", "result"}`.
func run_export() -> Dictionary:
	if _busy:
		return _outcome(false, false, "")
	_show_error("")
	show_result({})
	var built := build_params(collect_form())
	if not bool(built["ok"]):
		_show_error(String(built["error"]))
		return _outcome(false, false, String(built["error"]))
	var params: Dictionary = built["params"]
	_job_id = String(job_ids.call())
	params["job_id"] = _job_id
	_set_busy(true)
	var reply: IpcEnvelope = await requester.call("gltf.export", params)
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
	show_result(reply.result)
	var summary := summary_of(reply.result)
	exported.emit(reply.result, summary)
	var outcome := _outcome(true, false, summary)
	outcome["result"] = reply.result
	return outcome


## Coroutine: sends `job.cancel` for the export running now; nothing when none runs.
func cancel_running() -> void:
	if not _job_id.is_empty():
		await requester.call("job.cancel", {"job_id": _job_id})


## Shows the result of an export and its issues; an empty one hides them.
func show_result(result: Dictionary) -> void:
	_summary.visible = not result.is_empty()
	var found: Array = result.get("issues", [])
	if not result.is_empty():
		var triangles := int(result.get("triangles", 0))
		_summary.text = tr("%s written to %s.") % [tr_n("%s triangle", "%s triangles", triangles) % Fmt.count(triangles, true), String(result.get("path", ""))]
		if found.is_empty():
			_summary.text += " " + tr("Nothing was left out.")
	_issues.show_issues(found)
	_fit.call_deferred()


func _outcome(ok: bool, cancelled: bool, message: String) -> Dictionary:
	return {"ok": ok, "cancelled": cancelled, "message": message, "result": {}}


static func _chosen(choice: OptionButton) -> String:
	return String(choice.get_item_metadata(choice.selected)) if choice.selected >= 0 else ""


static func _number(field: NumberField) -> float:
	return field.value() if field.is_valid() else NAN


## The range choice: the whole variant, then the alignments of the variant shown, which are the ones the client holds.
func _fill_range() -> void:
	var chosen := _chosen(_range)
	_range.clear()
	_range.add_item(tr("The whole variant"))
	_range.set_item_metadata(0, "")
	_range.select(0)
	if _chosen(_variant) == _active_variant:
		for design in _designs:
			var design_name := String(design.get("name", "")).strip_edges()
			_range.add_item(tr("Along %s") % (design_name if not design_name.is_empty() else tr("Unnamed alignment")))
			_range.set_item_metadata(_range.item_count - 1, String(design.get("alignment_id", "")))
			if String(design.get("alignment_id", "")) == chosen:
				_range.select(_range.item_count - 1)
	_show_stretch()


func _show_stretch() -> void:
	var id := _chosen(_range)
	_stretch.visible = not id.is_empty()
	_stretch_caption.visible = _stretch.visible
	for design in _designs:
		if String(design.get("alignment_id", "")) == id:
			_from.set_value(float(design.get("station_start", 0.0)))
			_to.set_value(float(design.get("station_end", 0.0)))
	_fit.call_deferred()


func _on_job_progress(job: String, progress: Dictionary) -> void:
	if job.is_empty() or job != _job_id:
		return
	var writing := String(progress.get("phase", progress.get("stage", ""))) == "write"
	_progress.text = tr("Writing the file…") if writing else tr("Collecting the model…")


func _set_busy(busy: bool) -> void:
	_busy = busy
	get_ok_button().disabled = busy
	get_cancel_button().disabled = busy
	_progress_row.visible = busy
	if busy:
		_progress.text = tr("Collecting the model…")
	_path.editable = not busy
	for field: NumberField in stretch_fields():
		field.editable = not busy
	var buttons: Array = [_browse, _overwrite, _variant, _range]
	for button: BaseButton in buttons + _layers.values():
		button.disabled = busy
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
		tr("Writes the 3D model with the colours of the app, for a viewer or another 3D program. Cables, place labels, trees and shrubs, and the imagery on the ground are never in the file.")))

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
	_path.placeholder_text = tr("The full path of the .glb file to write")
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

	_add_label(grid, tr("Variant"))
	_variant = _choice("Variant")
	_variant.item_selected.connect(func(_index: int) -> void: _fill_range())
	grid.add_child(_variant)

	_add_label(grid, tr("Range"))
	_range = _choice("Range")
	_range.tooltip_text = tr("The whole variant with its surroundings, or what lies beside a stretch of one alignment of the variant shown.")
	_range.item_selected.connect(func(_index: int) -> void: _show_stretch())
	grid.add_child(_range)

	_stretch_caption = Label.new()
	grid.add_child(_stretch_caption)
	_stretch = HBoxContainer.new()
	_stretch.name = "Stretch"
	_stretch.add_theme_constant_override(&"separation", 8)
	_from = StationField.new()
	_to = StationField.new()
	for field: NumberField in [_from, _to]:
		field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_margin = _number_field(0)
	_margin.set_value(MARGIN_DEFAULT_M)
	for part: Variant in [tr("Stations from"), _from, tr("to", "station range"), _to, tr("widened by"), _margin, tr("m")]:
		if part is Control:
			_stretch.add_child(part)
		else:
			var word := Label.new()
			word.text = String(part)
			_stretch.add_child(word)
	grid.add_child(_stretch)

	_add_label(grid, tr("Content"))
	var layer_grid := GridContainer.new()
	layer_grid.name = "Layers"
	layer_grid.columns = LAYER_COLUMNS
	layer_grid.add_theme_constant_override(&"h_separation", 16)
	var titles := layer_titles()
	for layer: String in LAYERS:
		var check := CheckBox.new()
		check.name = "On_" + layer
		check.text = String(titles[layer])
		check.button_pressed = bool(LAYERS[layer])
		layer_grid.add_child(check)
		_layers[layer] = check
	(_layers[TERRAIN] as CheckBox).tooltip_text = tr("The ground at its finest level. It makes the file much larger.")
	grid.add_child(layer_grid)

	_progress_row = HBoxContainer.new()
	_progress_row.visible = false
	_progress = Label.new()
	_progress.name = "Progress"
	_progress.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_progress_row.add_child(_progress)
	_cancel_job = Button.new()
	_cancel_job.name = "CancelJob"
	_cancel_job.text = tr("Cancel")
	_cancel_job.tooltip_text = tr("Stop the export; no file is written.")
	_cancel_job.pressed.connect(cancel_running)
	_progress_row.add_child(_cancel_job)
	column.add_child(_progress_row)

	_error = _wrapped("Error", &"ErrorLabel", "")
	_error.visible = false
	column.add_child(_error)
	_summary = _wrapped("Summary", &"", "")
	_summary.visible = false
	column.add_child(_summary)
	_issues = ExportIssues.new()
	_issues.custom_minimum_size.y = ISSUES_HEIGHT_PX
	column.add_child(_issues)

	_file_dialog = FileDialog.new()
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.file_mode = FileDialog.FILE_MODE_SAVE_FILE
	_file_dialog.use_native_dialog = true
	_file_dialog.title = tr("Save the glTF file")
	_file_dialog.add_filter("*.glb", "glTF")
	_file_dialog.file_selected.connect(func(picked: String) -> void:
		_path.text = picked if picked.get_extension().to_lower() == GLTF_EXTENSION else picked + "." + GLTF_EXTENSION)
	add_child(_file_dialog)


func _number_field(decimals: int) -> NumberField:
	var field := NumberField.new()
	field.display_decimals = decimals
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	return field


func _wrapped(node_name: String, variation: StringName, text: String) -> Label:
	var label := Label.new()
	label.name = node_name
	label.text = text
	label.theme_type_variation = variation
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	return label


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

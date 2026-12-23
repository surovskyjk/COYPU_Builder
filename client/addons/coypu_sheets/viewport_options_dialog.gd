class_name ViewportOptionsDialog
extends ConfirmationDialog
## "Viewport options…" (T-258, contract 8; T-221 B, contract 9): the viewport inspector. One viewport of a sheet, edited and sent by
## `viewport.set`.
##
## - [method open] reads the sheet with `sheet.get`; the viewport is chosen in the dialog's list (the one asked for first).
## - **The view** (left): the **kind**, for a viewport without model content only (legend or notes; a frame of another kind is changed by
##   deleting it and adding another); the **target**, an alignment and its range in absolute metres with each end shown by `Fmt.station`
##   beside it, as Generate set enters them, or one station for a single section or a detail; **Fit range**, offered only while the
##   sheet's composition lists the viewport's `drawing.viewport_overflow`, takes its `fits_to` as the range's end (the client computes
##   nothing); the **orientation** of a plan or a detail (along the alignment, north up, or an angle in degrees); the **scale** 1:N with
##   its presets, warned when N is off EN ISO 5455's series (1, 2 or 5 times a power of ten, never refused); a profile's **vertical
##   scale**; and a notes viewport's **text** (at most [constant MAX_NOTE_CHARS] characters).
## - **A table** (T-284) has its own options ([TableOptionsPanel]) on the right. Its target is a track and a range when what it lists needs
##   one, and none otherwise.
## - **The content** (right): the base map and the context kinds of a plan and a plan detail; whether the viewport is in the sheet's
##   legend; the **layer filter**, a check list of the sheet style's layers from `drawing.templates` (all ticked is no filter); the
##   **status filter**; the **stage filter** (`stage.list`, only that stage or up to it); and the viewport's **hidden labels**, each with
##   **Show**, sent at once.
## Apply sends one partial `viewport.set` holding only the members that changed, so one step of the history; the options it does not show
## are kept. A refusal keeps the dialog open with its reason.

## `viewport.set` was answered for the viewport `viewport_id` of `sheet_id`.
signal applied(sheet_id: String, viewport_id: String)

const WIDTH_PX := 860
const COLUMN_W_PX := 400.0
const MAX_NOTE_CHARS := 4000
const MAX_SCALE := 1000000
const NOTES_HEIGHT_PX := 220.0
const LAYERS_HEIGHT_PX := 120.0
const HIDDEN_HEIGHT_PX := 80.0
const CHOICE_W_PX := 220.0
const STATION_DECIMALS := 3
const MAX_ANGLE_DEG := 360.0
const SCALED_KINDS: Array[String] = ["plan", "profile", "cross_section", "detail"]
const MAP_KINDS: Array[String] = ["plan", "detail"]
const CONTEXT_KINDS: Array[String] = ["buildings", "vegetation", "water"]
const UNLEGENDED_KINDS: Array[String] = ["legend", "notes", "table", "key_plan"]
## The kinds without model content, whose kind may be changed here.
const MODEL_LESS_KINDS: Array[String] = ["legend", "notes"]
const TARGETED_KINDS: Array[String] = ["plan", "profile", "cross_section", "detail", "table"]
const ORIENTED_KINDS: Array[String] = ["plan", "detail"]
const FILTERED_KINDS: Array[String] = ["plan", "profile", "cross_section", "detail", "schematic", "wiring_scheme"]
const SCALE_PRESETS: Array[int] = [50, 100, 200, 250, 500, 1000, 2000, 2500, 5000]
const VERTICAL_PRESETS: Array[int] = [50, 100, 200, 500]
const STATUSES: Array[String] = ["existing", "new", "modified", "to_be_removed"]
const ORIENTATIONS: Array[String] = ["along_alignment", "north_up", "angle"]
const STAGE_MODES: Array[String] = ["only", "up_to"]
const OVERFLOW_KEY := "drawing.viewport_overflow"

## `func() -> Array[Dictionary]`: the project's alignments as `Session.alignments()` gives them (the default when empty).
var alignments := Callable()

var _session: SheetsSession
var _sheet_id := ""
var _sheet: Dictionary = {}
var _designs: Array[Dictionary] = []
var _stages: Array[Dictionary] = []
var _style_layers := PackedStringArray()
var _target_touched := false
var _layers_touched := false
var _viewport_choice: OptionButton
var _kind_row: HBoxContainer
var _kind_choice: OptionButton
var _target_box: VBoxContainer
var _alignment_row: HBoxContainer
var _alignment_choice: OptionButton
var _range_rows: Control
var _from: NumberField
var _to: NumberField
var _from_station: Label
var _to_station: Label
var _station_row: Control
var _station: NumberField
var _station_text: Label
var _stations_label: Label
var _fit: Button
var _fit_note: Label
var _orientation_row: HBoxContainer
var _orientation_choice: OptionButton
var _angle: SpinBox
var _scale_row: HBoxContainer
var _scale: SpinBox
var _scale_preset: OptionButton
var _scale_warning: Label
var _vertical_row: HBoxContainer
var _vertical_choice: OptionButton
var _base_map: CheckBox
var _underlay: UnderlayOptions
var _context_row: HBoxContainer
var _context := {}  # kind -> CheckBox
var _legend: CheckBox
var _filters_box: VBoxContainer
var _layer_list: VBoxContainer
var _layer_checks := {}  # layer -> CheckBox
var _layers_note: Label
var _status_checks := {}  # status -> CheckBox
var _stage_choice: OptionButton
var _stage_mode: OptionButton
var _hidden_box: VBoxContainer
var _hidden_list: VBoxContainer
var _hidden_rows: Array[Dictionary] = []
var _notes_caption: Label
var _notes: TextEdit
var _notes_count: Label
var _error: Label
var _table: TableOptionsPanel


func _init() -> void:
	name = "ViewportOptionsDialog"
	title = tr("Viewport options")
	ok_button_text = tr("Apply")
	cancel_button_text = tr("Cancel")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(func() -> void: apply())


func setup(session: SheetsSession) -> void:
	_session = session


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## Whether 1:`scale_n` is on EN ISO 5455's series of preferred scales: 1, 2 or 5 times a power of ten.
static func preferred_scale(scale_n: int) -> bool:
	if scale_n < 1:
		return false
	var value := scale_n
	while value % 10 == 0:
		@warning_ignore("integer_division")
		value = value / 10
	return value == 1 or value == 2 or value == 5


## The kinds of a context option: comma-separated text, or a list.
static func context_kinds(value: Variant) -> PackedStringArray:
	var found := PackedStringArray()
	if value is String:
		for part: String in (value as String).split(","):
			if not part.strip_edges().is_empty():
				found.append(part.strip_edges())
	elif value is Array:
		for part: Variant in value:
			found.append(String(part))
	return found


## A view kind's name.
static func kind_name(kind: String) -> String:
	match kind:
		"plan":
			return TranslationServer.translate("Plan")
		"profile":
			return TranslationServer.translate("Profile")
		"cross_section":
			return TranslationServer.translate("Cross-sections")
		"detail":
			return TranslationServer.translate("Detail")
		"schematic":
			return TranslationServer.translate("Schematic")
		"wiring_scheme":
			return TranslationServer.translate("Wiring scheme")
		"legend":
			return TranslationServer.translate("Legend")
		"notes":
			return TranslationServer.translate("Notes")
		"table":
			return TranslationServer.translate("Table")
		"key_plan":
			return TranslationServer.translate("Key plan")
	return kind


## A status's name in the status filter.
static func status_name(status: String) -> String:
	match status:
		"existing":
			return TranslationServer.translate("Existing")
		"new":
			return TranslationServer.translate("New")
		"modified":
			return TranslationServer.translate("Modified")
		"to_be_removed":
			return TranslationServer.translate("To be removed")
	return status


## Whether `layer` passes the layer filter `patterns` (globs; an empty filter passes every layer), as the backend reads it.
static func layer_selected(layer: String, patterns: Array) -> bool:
	if patterns.is_empty():
		return true
	for pattern: Variant in patterns:
		if layer.match(String(pattern)):
			return true
	return false


## The `fits_to` of the viewport `viewport_id`'s `drawing.viewport_overflow` among a composition's `issues`, or NAN when it lists none.
static func fits_to(issues: Array, viewport_id: String) -> float:
	for issue: Variant in issues:
		if not issue is Dictionary:
			continue
		var entry := issue as Dictionary
		if String(entry.get("key", "")) != OVERFLOW_KEY or String(entry.get("viewport_id", "")) != viewport_id:
			continue
		var value: Variant = (entry.get("args", {}) as Dictionary).get("fits_to")
		if value is float or value is int:
			return float(value)
	return NAN


## The `viewport.set` params of `viewport` (a `sheet.get` viewport) from the dialog's `form`, holding only what changed. Keys of `form`,
## each only for the kinds that show it: `kind`; `target` (a target dictionary) with `range` (the design's [start, end] as a
## PackedFloat64Array, or null); `orientation` (`along_alignment`, `north_up`, or the angle in degrees); `scale_n` and `vertical_n`
## (ints); `layers` and `statuses` (Arrays; empty is no filter); `stage` (`{stage_id, mode}`, or empty for none); `base_map` (bool),
## `context` (PackedStringArray), `legend` (bool), `text` (String) and `table` (all of a table's options). The options the form does not
## hold are kept. Returns `{"ok": true, "params": {...}}` or `{"ok": false, "error": sentence}`.
static func build_params(sheet_id: String, viewport: Dictionary, form: Dictionary) -> Dictionary:
	var kind := String(viewport.get("kind", ""))
	var stored_options: Dictionary = viewport.get("options", {})
	var options: Dictionary = stored_options.duplicate()
	var params := {"sheet_id": sheet_id, "viewport_id": String(viewport.get("id", ""))}
	if kind in MODEL_LESS_KINDS and form.has("kind"):
		var wanted := String(form["kind"])
		if wanted in MODEL_LESS_KINDS and wanted != kind:
			params["kind"] = wanted
	if kind in TARGETED_KINDS and form.has("target"):
		var target: Dictionary = form["target"]
		var checked := _check_target(target, form.get("range"))
		if not checked.is_empty():
			return {"ok": false, "error": checked}
		if target != (viewport.get("target", {}) as Dictionary):
			params["target"] = target
	if kind in ORIENTED_KINDS and form.has("orientation"):
		var orientation: Variant = form["orientation"]
		if orientation is float or orientation is int:
			if not is_finite(float(orientation)) or absf(float(orientation)) > MAX_ANGLE_DEG:
				return {"ok": false, "error": TranslationServer.translate("Give the angle in degrees, from -360 to 360.")}
			orientation = float(orientation)
		if not _same_orientation(orientation, viewport.get("orientation", "along_alignment")):
			params["orientation"] = orientation
	if kind in SCALED_KINDS and form.has("scale_n"):
		var scale_n := int(form["scale_n"])
		if scale_n < 1 or scale_n > MAX_SCALE:
			return {"ok": false, "error": TranslationServer.translate("Give the scale as 1:N, N from 1 to %d.") % MAX_SCALE}
		if scale_n != int(viewport.get("scale_n", 0)):
			params["scale_n"] = scale_n
	if kind == "profile" and form.has("vertical_n"):
		var vertical := int(form["vertical_n"])
		var stored: Variant = viewport.get("vertical_n")
		if vertical >= 1 and (stored == null or vertical != int(stored)):
			params["vertical_n"] = vertical
	if kind in FILTERED_KINDS:
		if form.has("layers") and Array(form["layers"]) != Array(viewport.get("layers", [])):
			params["layers"] = Array(form["layers"])
		if form.has("statuses") and Array(form["statuses"]) != Array(viewport.get("statuses", [])):
			params["statuses"] = Array(form["statuses"])
		if form.has("stage"):
			var stage: Dictionary = form["stage"]
			var stored_stage: Variant = viewport.get("stage")
			if stage.is_empty():
				if stored_stage != null:
					params["clear_stage"] = true
			elif not stored_stage is Dictionary or stage != (stored_stage as Dictionary):
				params["stage"] = stage
	if kind in MAP_KINDS:
		if form.has("base_map") and bool(form["base_map"]) != bool(stored_options.get("base_map", false)):
			options["base_map"] = bool(form["base_map"])
		if form.has("context"):
			var kinds := PackedStringArray()
			for wanted: String in CONTEXT_KINDS:
				if wanted in (form["context"] as PackedStringArray):
					kinds.append(wanted)
			if kinds.is_empty():
				options.erase("context")
			else:
				options["context"] = ",".join(kinds)
	if kind == "plan" and form.has("underlay"):
		options = UnderlayOptions.merged(options, form["underlay"])
	if kind not in UNLEGENDED_KINDS and form.has("legend"):
		if bool(form["legend"]):
			options.erase("legend")
		else:
			options["legend"] = false
	if kind == "notes" and form.has("text"):
		var text := String(form["text"])
		if text.length() > MAX_NOTE_CHARS:
			return {"ok": false, "error": TranslationServer.translate("The notes hold %d characters; at most %d fit.") % [text.length(), MAX_NOTE_CHARS]}
		options["text"] = text
	if kind == "table" and form.has("table"):
		options = (form["table"] as Dictionary).duplicate()
	if options != stored_options:
		params["options"] = options
	return {"ok": true, "params": params}


## The refusal of `target` within the design's `bounds` ([start, end], or null), or "".
static func _check_target(target: Dictionary, bounds: Variant) -> String:
	var kind := String(target.get("kind", ""))
	if kind in ["alignment_range", "stations"] and String(target.get("alignment_id", "")).is_empty():
		return TranslationServer.translate("Choose the alignment the viewport draws.")
	var stations: Array[float] = []
	if kind == "alignment_range":
		var s_from := float(target.get("s_from", NAN))
		var s_to := float(target.get("s_to", NAN))
		if is_nan(s_from) or is_nan(s_to):
			return TranslationServer.translate("Enter both ends of the range in metres.")
		if s_to <= s_from:
			return TranslationServer.translate("The end of the range must lie after its start.")
		stations = [s_from, s_to]
	elif kind == "stations":
		for station: Variant in target.get("stations", []):
			if not is_finite(float(station)):
				return TranslationServer.translate("Enter the station in metres.")
			stations.append(float(station))
	if bounds is PackedFloat64Array and (bounds as PackedFloat64Array).size() == 2:
		var whole := bounds as PackedFloat64Array
		for station: float in stations:
			if station < whole[0] or station > whole[1]:
				return TranslationServer.translate("The range must lie within the alignment, %s to %s.") % [
					Fmt.station(whole[0], STATION_DECIMALS), Fmt.station(whole[1], STATION_DECIMALS)]
	return ""


static func _same_orientation(a: Variant, b: Variant) -> bool:
	var a_text := a is String or a is StringName
	var b_text := b is String or b is StringName
	if a_text or b_text:
		return a_text and b_text and String(a) == String(b)
	return float(a) == float(b)


## The label of a viewport in the dialog's list: its id, its kind and, for a scaled one, its scale.
static func viewport_label(viewport: Dictionary) -> String:
	var kind := String(viewport.get("kind", ""))
	var label := "%s · %s" % [String(viewport.get("id", "")), kind_name(kind)]
	if kind in SCALED_KINDS:
		label += " 1:%d" % int(viewport.get("scale_n", 0))
	return label


# --- dialog -----------------------------------------------------------------------------------------------

## Coroutine: reads `sheet_id` and shows the options of `viewport_id` (the first viewport when empty or unknown).
func open(sheet_id: String, viewport_id := "") -> void:
	_sheet_id = sheet_id
	_show_error("")
	if _session == null or sheet_id.is_empty():
		return
	var reply := await _session.send("sheet.get", {"sheet_id": sheet_id})
	if reply == null or reply.type != "res":
		_show_error(Messages.of_error(reply.error) if reply != null else tr("The sheet could not be read."))
		popup_centered(Vector2i(WIDTH_PX, 0))
		return
	_sheet = reply.result
	if _session.templates("drawing_style").is_empty():
		await _session.refresh_templates()
	_style_layers = _layers_of_style(String(_sheet.get("style", "")))
	var stages := await _session.send("stage.list", {})
	_stages.clear()
	if stages != null and stages.type == "res":
		for stage: Variant in stages.result.get("stages", []):
			if stage is Dictionary:
				_stages.append(stage)
	_designs = SetGenerationDialog.designs_of(_listed_alignments())
	_viewport_choice.clear()
	var chosen := 0
	var viewports: Array = _sheet.get("viewports", [])
	for index in viewports.size():
		var viewport: Dictionary = viewports[index]
		_viewport_choice.add_item(viewport_label(viewport))
		_viewport_choice.set_item_metadata(index, String(viewport.get("id", "")))
		if String(viewport.get("id", "")) == viewport_id:
			chosen = index
	if not viewports.is_empty():
		_viewport_choice.select(chosen)
	_show_viewport()
	popup_centered(Vector2i(WIDTH_PX, 0))


func viewport_choice() -> OptionButton:
	return _viewport_choice


func kind_choice() -> OptionButton:
	return _kind_choice


func alignment_choice() -> OptionButton:
	return _alignment_choice


func from_field() -> NumberField:
	return _from


func to_field() -> NumberField:
	return _to


func station_field() -> NumberField:
	return _station


func fit_button() -> Button:
	return _fit


func orientation_choice() -> OptionButton:
	return _orientation_choice


func angle_box() -> SpinBox:
	return _angle


func scale_box() -> SpinBox:
	return _scale


func scale_preset_choice() -> OptionButton:
	return _scale_preset


func scale_warning() -> Label:
	return _scale_warning


func vertical_choice() -> OptionButton:
	return _vertical_choice


func base_map_box() -> CheckBox:
	return _base_map


func underlay_block() -> UnderlayOptions:
	return _underlay


func context_box(kind: String) -> CheckBox:
	return _context.get(kind) as CheckBox


func legend_box() -> CheckBox:
	return _legend


## The check box of the style's layer `layer`, or null.
func layer_check(layer: String) -> CheckBox:
	return _layer_checks.get(layer) as CheckBox


func status_check(status: String) -> CheckBox:
	return _status_checks.get(status) as CheckBox


func stage_choice() -> OptionButton:
	return _stage_choice


func stage_mode_choice() -> OptionButton:
	return _stage_mode


## The hidden labels listed: each `key` and its Show `button`.
func hidden_rows() -> Array[Dictionary]:
	return _hidden_rows


func table_options() -> TableOptionsPanel:
	return _table


func notes_edit() -> TextEdit:
	return _notes


func error_label() -> Label:
	return _error


## The chosen viewport as `sheet.get` gives it.
func chosen_viewport() -> Dictionary:
	if _viewport_choice.selected < 0:
		return {}
	var wanted := String(_viewport_choice.get_item_metadata(_viewport_choice.selected))
	for viewport: Variant in _sheet.get("viewports", []):
		if viewport is Dictionary and String((viewport as Dictionary).get("id", "")) == wanted:
			return viewport
	return {}


## The dialog's form for the chosen viewport, as [method build_params] reads it.
func form() -> Dictionary:
	var viewport := chosen_viewport()
	var kind := String(viewport.get("kind", ""))
	var found := {}
	if kind in MODEL_LESS_KINDS:
		found["kind"] = _metadata(_kind_choice)
	if kind in TARGETED_KINDS and _target_touched:
		found["target"] = _target_form(viewport)
		var design := _design(_metadata(_alignment_choice))
		found["range"] = SetGenerationDialog.range_of(design) if not design.is_empty() else null
	if kind in ORIENTED_KINDS:
		var orientation := _metadata(_orientation_choice)
		if orientation == "angle":
			found["orientation"] = _angle.value
		else:
			found["orientation"] = orientation
	if kind in SCALED_KINDS:
		found["scale_n"] = int(_scale.value)
	if kind == "profile" and _vertical_choice.selected >= 0:
		found["vertical_n"] = int(_vertical_choice.get_item_metadata(_vertical_choice.selected))
	if kind in FILTERED_KINDS:
		if _layers_touched:
			found["layers"] = _checked_layers()
		var statuses: Array = []
		for status: String in STATUSES:
			if (_status_checks[status] as CheckBox).button_pressed:
				statuses.append(status)
		found["statuses"] = [] if statuses.size() == STATUSES.size() else statuses
		var stage_id := _metadata(_stage_choice)
		found["stage"] = {} if stage_id.is_empty() else {"stage_id": stage_id, "mode": _metadata(_stage_mode)}
	if kind in MAP_KINDS:
		found["base_map"] = _base_map.button_pressed
		var kinds := PackedStringArray()
		for wanted: String in CONTEXT_KINDS:
			if (_context[wanted] as CheckBox).button_pressed:
				kinds.append(wanted)
		found["context"] = kinds
	if kind == "plan":
		found["underlay"] = _underlay.form()
	if kind not in UNLEGENDED_KINDS:
		found["legend"] = _legend.button_pressed
	if kind == "notes":
		found["text"] = _notes.text
	if kind == "table":
		found["table"] = _table.options_with(viewport.get("options", {}))
	return found


## Coroutine: sends `viewport.set` with what changed in the chosen viewport. With nothing changed nothing is sent.
func apply() -> IpcEnvelope:
	var viewport := chosen_viewport()
	if viewport.is_empty():
		_show_error(tr("The sheet has no viewport."))
		return null
	var built := build_params(_sheet_id, viewport, form())
	if not bool(built.get("ok", false)):
		_show_error(String(built.get("error", "")))
		return null
	var params: Dictionary = built["params"]
	if params.size() <= 2:
		hide()
		return null
	var reply := await _session.send("viewport.set", params)
	if reply == null or reply.type != "res":
		_show_error(Messages.of_error(reply.error) if reply != null else tr("The backend did not answer."))
		return reply
	hide()
	applied.emit(_sheet_id, String(viewport.get("id", "")))
	return reply


## Fit range: the range's end becomes the `fits_to` the composition's overflow issue gives; Apply sends it.
func fit_range() -> void:
	var value := fits_to(_issues(), String(chosen_viewport().get("id", "")))
	if is_nan(value):
		return
	_to.set_value(value)
	_target_touched = true
	_update_stations()
	_fit_note.text = tr("The range now ends at %s, where the content fits the frame. Apply sends it.") % Fmt.station(value, STATION_DECIMALS)
	_fit_note.visible = true


## Coroutine: shows the hidden label `key` of the chosen viewport again (`viewport.set {label_overrides}`), at once.
func show_label(key: String) -> IpcEnvelope:
	var viewport := chosen_viewport()
	if viewport.is_empty():
		return null
	var overrides := LabelTool.shown(viewport.get("label_overrides", {}), key)
	var reply := await _session.send("viewport.set", LabelTool.params(_sheet_id, String(viewport.get("id", "")), overrides))
	if reply == null or reply.type != "res":
		_show_error(Messages.of_error(reply.error) if reply != null else tr("The backend did not answer."))
		return reply
	viewport["label_overrides"] = overrides
	_fill_hidden(viewport)
	return reply


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func _listed_alignments() -> Array[Dictionary]:
	if not alignments.is_valid():
		return Session.alignments()
	var listed: Array[Dictionary] = []
	var given: Variant = alignments.call()
	if given is Array:
		for entry: Variant in given:
			if entry is Dictionary:
				listed.append(entry)
	return listed


func _layers_of_style(style: String) -> PackedStringArray:
	for entry: Dictionary in _session.templates("drawing_style"):
		if String(entry.get("hash", "")) == style or String(entry.get("name", "")) == style:
			return PackedStringArray(entry.get("layers", []))
	return PackedStringArray()


func _issues() -> Array:
	if _session == null:
		return []
	var held := _session.composition(_sheet_id)
	return (held.get("result", {}) as Dictionary).get("issues", []) if not held.is_empty() else []


func _design(alignment_id: String) -> Dictionary:
	for design: Dictionary in _designs:
		if String(design.get("alignment_id", "")) == alignment_id:
			return design
	return {}


static func _metadata(choice: OptionButton) -> String:
	if choice.selected < 0 or choice.item_count == 0:
		return ""
	return String(choice.get_item_metadata(choice.selected))


func _target_form(viewport: Dictionary) -> Dictionary:
	var stored := _shown_target(viewport)
	var kind := String(stored.get("kind", ""))
	var alignment := _metadata(_alignment_choice)
	if kind == "alignment_range":
		return {"kind": kind, "alignment_id": alignment, "s_from": _from.value() if _from.is_valid() else NAN,
			"s_to": _to.value() if _to.is_valid() else NAN}
	if kind == "stations":
		var stations: Array = stored.get("stations", [])
		if stations.size() <= 1:
			return {"kind": kind, "alignment_id": alignment, "stations": [_station.value() if _station.is_valid() else NAN]}
		return {"kind": kind, "alignment_id": alignment, "stations": stations.duplicate()}
	return stored.duplicate(true)


func _checked_layers() -> Array:
	var checked: Array = []
	for layer: String in _style_layers:
		if (_layer_checks[layer] as CheckBox).button_pressed:
			checked.append(layer)
	return [] if checked.size() == _style_layers.size() else checked


func _show_viewport() -> void:
	var viewport := chosen_viewport()
	var kind := String(viewport.get("kind", ""))
	var options: Dictionary = viewport.get("options", {})
	_target_touched = false
	_layers_touched = false
	_kind_row.visible = kind in MODEL_LESS_KINDS
	_select_metadata(_kind_choice, kind)
	_table.visible = kind == "table"
	if kind == "table":
		_table.show_options(options, String((viewport.get("target", {}) as Dictionary).get("kind", "")) == "alignment_range")
	_show_target(viewport)
	_orientation_row.visible = kind in ORIENTED_KINDS
	var orientation: Variant = viewport.get("orientation", "along_alignment")
	if orientation is float or orientation is int:
		_select_metadata(_orientation_choice, "angle")
		_angle.set_value_no_signal(float(orientation))
	else:
		_select_metadata(_orientation_choice, String(orientation))
		_angle.set_value_no_signal(0.0)
	_angle.visible = _metadata(_orientation_choice) == "angle"
	_scale_row.visible = kind in SCALED_KINDS
	_scale.set_value_no_signal(float(viewport.get("scale_n", 1)))
	_update_scale_warning(_scale.value)
	_vertical_row.visible = kind == "profile"
	_fill_vertical(viewport.get("vertical_n"))
	_base_map.visible = kind in MAP_KINDS
	_context_row.visible = kind in MAP_KINDS
	_underlay.visible = kind == "plan"
	_underlay.show_options(options, Session.sources())
	_base_map.button_pressed = bool(options.get("base_map", false))
	var kinds := context_kinds(options.get("context", ""))
	for wanted: String in CONTEXT_KINDS:
		(_context[wanted] as CheckBox).button_pressed = wanted in kinds
	_legend.visible = kind not in UNLEGENDED_KINDS
	var legend: Variant = options.get("legend", true)
	_legend.button_pressed = not (legend is bool and not bool(legend))
	_filters_box.visible = kind in FILTERED_KINDS
	_fill_layers(viewport.get("layers", []))
	var statuses: Array = viewport.get("statuses", [])
	for status: String in STATUSES:
		(_status_checks[status] as CheckBox).button_pressed = statuses.is_empty() or status in statuses
	_fill_stages(viewport.get("stage"))
	_fill_hidden(viewport)
	_notes_caption.visible = kind == "notes"
	_notes.visible = kind == "notes"
	_notes_count.visible = kind == "notes"
	_notes.text = String(options.get("text", ""))
	_update_notes_count()


## The target the dialog edits: the viewport's own, but for a table the one what it lists needs, over the whole first design when the
## viewport has none yet.
func _shown_target(viewport: Dictionary) -> Dictionary:
	var stored: Dictionary = viewport.get("target", {})
	if String(viewport.get("kind", "")) != "table":
		return stored
	if not _table.needs_range():
		return {"kind": "none"}
	if String(stored.get("kind", "")) == "alignment_range" or _designs.is_empty():
		return stored
	var whole := SetGenerationDialog.range_of(_designs[0])
	return {"kind": "alignment_range", "alignment_id": String(_designs[0].get("alignment_id", "")), "s_from": whole[0], "s_to": whole[1]}


func _show_target(viewport: Dictionary) -> void:
	var kind := String(viewport.get("kind", ""))
	var target := _shown_target(viewport)
	var target_kind := String(target.get("kind", ""))
	_target_box.visible = kind in TARGETED_KINDS and target_kind in ["alignment_range", "stations", "world_box"]
	_fit_note.visible = false
	_alignment_choice.clear()
	var wanted := String(target.get("alignment_id", "")) if target.get("alignment_id") != null else ""
	var chosen := -1
	for design: Dictionary in _designs:
		_alignment_choice.add_item(SetGenerationDialog.design_label(design))
		var index := _alignment_choice.item_count - 1
		_alignment_choice.set_item_metadata(index, String(design.get("alignment_id", "")))
		_alignment_choice.set_item_tooltip(index, SetGenerationDialog.design_label(design))
		if String(design.get("alignment_id", "")) == wanted:
			chosen = index
	if chosen < 0 and not wanted.is_empty():
		_alignment_choice.add_item(tr("Alignment %s") % wanted.left(8))
		_alignment_choice.set_item_metadata(_alignment_choice.item_count - 1, wanted)
		chosen = _alignment_choice.item_count - 1
	if chosen >= 0:
		_alignment_choice.select(chosen)
	_alignment_row.visible = target_kind != "world_box"
	_range_rows.visible = target_kind == "alignment_range"
	var stations: Array = target.get("stations", []) if target.get("stations") != null else []
	_station_row.visible = target_kind == "stations" and stations.size() <= 1
	_stations_label.visible = target_kind == "stations" and stations.size() > 1 or target_kind == "world_box"
	if target_kind == "alignment_range":
		_from.set_value(float(target.get("s_from", 0.0)))
		_to.set_value(float(target.get("s_to", 0.0)))
	elif target_kind == "stations" and stations.size() <= 1:
		_station.set_value(float(stations[0]) if not stations.is_empty() else 0.0)
	if target_kind == "stations" and stations.size() > 1:
		var texts := PackedStringArray()
		for station: Variant in stations:
			texts.append(Fmt.station(float(station), STATION_DECIMALS))
		_stations_label.text = tr("Stations: %s") % ", ".join(texts)
	elif target_kind == "world_box":
		_stations_label.text = tr("A box of the world, drawn by its corners; it is not edited here.")
	_update_stations()
	_fit.visible = target_kind == "alignment_range" and not is_nan(fits_to(_issues(), String(viewport.get("id", ""))))


func _fill_vertical(stored: Variant) -> void:
	_vertical_choice.clear()
	var current := int(stored) if stored != null else 0
	if current not in VERTICAL_PRESETS:
		_vertical_choice.add_item(tr("1:%d") % current if current > 0 else tr("Not set"))
		_vertical_choice.set_item_metadata(0, current)
	for preset: int in VERTICAL_PRESETS:
		_vertical_choice.add_item(tr("1:%d") % preset)
		_vertical_choice.set_item_metadata(_vertical_choice.item_count - 1, preset)
	for index in _vertical_choice.item_count:
		if int(_vertical_choice.get_item_metadata(index)) == current:
			_vertical_choice.select(index)


func _fill_layers(patterns: Array) -> void:
	for child: Node in _layer_list.get_children():
		child.free()
	_layer_checks.clear()
	for layer: String in _style_layers:
		var box := CheckBox.new()
		box.text = layer
		box.tooltip_text = layer
		box.button_pressed = layer_selected(layer, patterns)
		box.toggled.connect(func(_on: bool) -> void: _layers_touched = true)
		_layer_list.add_child(box)
		_layer_checks[layer] = box
	_layers_note.visible = _style_layers.is_empty()


func _fill_stages(stored: Variant) -> void:
	_stage_choice.clear()
	_stage_choice.add_item(tr("Every stage"))
	_stage_choice.set_item_metadata(0, "")
	var wanted := String((stored as Dictionary).get("stage_id", "")) if stored is Dictionary else ""
	for stage: Dictionary in _stages:
		_stage_choice.add_item(String(stage.get("name", "")))
		var index := _stage_choice.item_count - 1
		_stage_choice.set_item_metadata(index, String(stage.get("id", "")))
		_stage_choice.set_item_tooltip(index, String(stage.get("name", "")))
	if not wanted.is_empty() and not _stages.any(func(stage: Dictionary) -> bool: return String(stage.get("id", "")) == wanted):
		_stage_choice.add_item(tr("Stage %s") % wanted.left(8))
		_stage_choice.set_item_metadata(_stage_choice.item_count - 1, wanted)
	_select_metadata(_stage_choice, wanted)
	_select_metadata(_stage_mode, String((stored as Dictionary).get("mode", "only")) if stored is Dictionary else "only")
	_stage_mode.disabled = wanted.is_empty()


func _fill_hidden(viewport: Dictionary) -> void:
	for child: Node in _hidden_list.get_children():
		child.free()
	_hidden_rows.clear()
	var keys := LabelTool.hidden_keys(viewport)
	_hidden_box.visible = not keys.is_empty() and String(viewport.get("kind", "")) in FILTERED_KINDS
	for key: String in keys:
		var row := HBoxContainer.new()
		var caption := Label.new()
		caption.text = key
		caption.tooltip_text = key
		caption.mouse_filter = Control.MOUSE_FILTER_PASS
		caption.clip_text = true
		caption.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_child(caption)
		var button := Button.new()
		button.text = tr("Show")
		button.tooltip_text = tr("Draw this label again where the composer places it, or where it was moved to.")
		button.pressed.connect(func() -> void: show_label(key))
		row.add_child(button)
		_hidden_list.add_child(row)
		_hidden_rows.append({"key": key, "button": button})


static func _select_metadata(choice: OptionButton, wanted: Variant) -> void:
	for index in choice.item_count:
		if choice.get_item_metadata(index) == wanted:
			choice.select(index)
			return


func _update_scale_warning(value: float) -> void:
	var preferred := preferred_scale(int(value))
	_scale_warning.visible = not preferred
	_scale_warning.text = tr("1:%d is not a preferred scale (1, 2 or 5 times a power of ten); the sheet says so too.") % int(value)
	var matched := 0
	for index in _scale_preset.item_count:
		if int(_scale_preset.get_item_metadata(index)) == int(value):
			matched = index
	_scale_preset.select(matched)


func _update_notes_count() -> void:
	_notes_count.text = tr("%d of %d characters") % [_notes.text.length(), MAX_NOTE_CHARS]


func _update_stations() -> void:
	_from_station.text = Fmt.station(_from.value(), STATION_DECIMALS) if _from.is_valid() else ""
	_to_station.text = Fmt.station(_to.value(), STATION_DECIMALS) if _to.is_valid() else ""
	_station_text.text = Fmt.station(_station.value(), STATION_DECIMALS) if _station.is_valid() else ""


func _build() -> void:
	var outer := VBoxContainer.new()
	outer.add_theme_constant_override(&"separation", 8)
	add_child(outer)
	var picker := HBoxContainer.new()
	outer.add_child(picker)
	var picker_caption := Label.new()
	picker_caption.text = tr("Viewport")
	picker.add_child(picker_caption)
	_viewport_choice = OptionButton.new()
	_viewport_choice.name = "Viewport"
	_viewport_choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_viewport_choice.item_selected.connect(func(_index: int) -> void: _show_viewport())
	picker.add_child(_viewport_choice)
	var columns := HBoxContainer.new()
	columns.add_theme_constant_override(&"separation", 20)
	outer.add_child(columns)
	var left := VBoxContainer.new()
	left.add_theme_constant_override(&"separation", 8)
	left.custom_minimum_size = Vector2(COLUMN_W_PX, 0)
	columns.add_child(left)
	var right := VBoxContainer.new()
	right.add_theme_constant_override(&"separation", 8)
	right.custom_minimum_size = Vector2(COLUMN_W_PX, 0)
	columns.add_child(right)
	_build_view(left)
	_build_content(right)
	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_error.visible = false
	outer.add_child(_error)


func _build_view(column: VBoxContainer) -> void:
	_kind_row = HBoxContainer.new()
	_kind_row.name = "KindRow"
	column.add_child(_kind_row)
	_kind_row.add_child(_caption(tr("Kind")))
	_kind_choice = _choice("Kind")
	for kind: String in MODEL_LESS_KINDS:
		_kind_choice.add_item(kind_name(kind))
		_kind_choice.set_item_metadata(_kind_choice.item_count - 1, kind)
	_kind_choice.tooltip_text = tr("A legend or notes viewport may become the other; a frame of another kind is changed by deleting it and adding a new one.")
	_kind_row.add_child(_kind_choice)

	_target_box = VBoxContainer.new()
	_target_box.name = "Target"
	column.add_child(_target_box)
	_alignment_row = HBoxContainer.new()
	_target_box.add_child(_alignment_row)
	_alignment_row.add_child(_caption(tr("Alignment")))
	_alignment_choice = _choice("TargetAlignment")
	_alignment_choice.item_selected.connect(func(_index: int) -> void: _target_touched = true)
	_alignment_row.add_child(_alignment_choice)
	var range_rows := VBoxContainer.new()
	_range_rows = range_rows
	_target_box.add_child(range_rows)
	var from_row := _station_row_of(tr("From station"))
	_from = from_row[0]
	_from_station = from_row[1]
	range_rows.add_child(from_row[2])
	var to_row := _station_row_of(tr("To station"))
	_to = to_row[0]
	_to_station = to_row[1]
	range_rows.add_child(to_row[2])
	var station_row := _station_row_of(tr("Station"))
	_station = station_row[0]
	_station_text = station_row[1]
	_station_row = station_row[2]
	_target_box.add_child(_station_row)
	_stations_label = Label.new()
	_stations_label.name = "Stations"
	_stations_label.theme_type_variation = &"HintLabel"
	_stations_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_stations_label.custom_minimum_size = Vector2(COLUMN_W_PX, 0)
	_target_box.add_child(_stations_label)
	_fit = Button.new()
	_fit.name = "FitRange"
	_fit.text = tr("Fit range")
	_fit.tooltip_text = tr("End the range where the composer says the content still fits the frame.")
	_fit.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_fit.pressed.connect(fit_range)
	_target_box.add_child(_fit)
	_fit_note = Label.new()
	_fit_note.name = "FitNote"
	_fit_note.theme_type_variation = &"HintLabel"
	_fit_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_fit_note.custom_minimum_size = Vector2(COLUMN_W_PX, 0)
	_fit_note.visible = false
	_target_box.add_child(_fit_note)

	_orientation_row = HBoxContainer.new()
	_orientation_row.name = "OrientationRow"
	column.add_child(_orientation_row)
	_orientation_row.add_child(_caption(tr("Orientation")))
	_orientation_choice = _choice("Orientation")
	var names := {"along_alignment": tr("Along the alignment"), "north_up": tr("North up"), "angle": tr("At an angle")}
	for orientation: String in ORIENTATIONS:
		_orientation_choice.add_item(String(names[orientation]))
		_orientation_choice.set_item_metadata(_orientation_choice.item_count - 1, orientation)
	_orientation_choice.item_selected.connect(func(_index: int) -> void: _angle.visible = _metadata(_orientation_choice) == "angle")
	_orientation_row.add_child(_orientation_choice)
	_angle = SpinBox.new()
	_angle.name = "Angle"
	_angle.min_value = -MAX_ANGLE_DEG
	_angle.max_value = MAX_ANGLE_DEG
	_angle.step = 0.1
	_angle.suffix = tr("°")
	_angle.tooltip_text = tr("The angle in degrees the plan is turned by, counter-clockwise.")
	_orientation_row.add_child(_angle)

	_scale_row = HBoxContainer.new()
	_scale_row.name = "ScaleRow"
	column.add_child(_scale_row)
	_scale_row.add_child(_caption(tr("Scale 1:")))
	_scale = SpinBox.new()
	_scale.name = "Scale"
	_scale.min_value = 1
	_scale.max_value = MAX_SCALE
	_scale.step = 1
	_scale.rounded = true
	_scale.value_changed.connect(_update_scale_warning)
	_scale_row.add_child(_scale)
	_scale_preset = OptionButton.new()
	_scale_preset.name = "ScalePreset"
	_scale_preset.add_item(tr("Custom"))
	_scale_preset.set_item_metadata(0, 0)
	for preset: int in SCALE_PRESETS:
		_scale_preset.add_item(tr("1:%d") % preset)
		_scale_preset.set_item_metadata(_scale_preset.item_count - 1, preset)
	_scale_preset.tooltip_text = tr("The usual scales; the field beside it takes any other.")
	_scale_preset.item_selected.connect(func(index: int) -> void:
		var preset := int(_scale_preset.get_item_metadata(index))
		if preset > 0:
			_scale.value = preset)
	_scale_row.add_child(_scale_preset)
	_scale_warning = Label.new()
	_scale_warning.name = "ScaleWarning"
	_scale_warning.theme_type_variation = &"ErrorLabel"
	_scale_warning.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	# A wrapping label needs a width, or its minimum height grows a line per word.
	_scale_warning.custom_minimum_size = Vector2(COLUMN_W_PX, 0)
	column.add_child(_scale_warning)
	_vertical_row = HBoxContainer.new()
	_vertical_row.name = "VerticalRow"
	column.add_child(_vertical_row)
	_vertical_row.add_child(_caption(tr("Vertical scale")))
	_vertical_choice = _choice("VerticalScale")
	_vertical_choice.tooltip_text = tr("The profile's heights are drawn at this scale, its stations at the scale above.")
	_vertical_row.add_child(_vertical_choice)

	_notes_caption = Label.new()
	_notes_caption.text = tr("Notes: paragraphs on blank lines, lists on lines that start with \"- \" or \"1. \"")
	_notes_caption.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_notes_caption.custom_minimum_size = Vector2(COLUMN_W_PX, 0)
	column.add_child(_notes_caption)
	_notes = TextEdit.new()
	_notes.name = "Notes"
	_notes.custom_minimum_size = Vector2(0, NOTES_HEIGHT_PX)
	_notes.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	_notes.text_changed.connect(_update_notes_count)
	column.add_child(_notes)
	_notes_count = Label.new()
	_notes_count.name = "NotesCount"
	column.add_child(_notes_count)


func _build_content(column: VBoxContainer) -> void:
	_base_map = CheckBox.new()
	_base_map.name = "BaseMap"
	_base_map.text = tr("Base map under the design")
	_base_map.tooltip_text = tr("Draw the imagery the project holds under the plan; areas without imagery stay empty.")
	column.add_child(_base_map)
	_underlay = UnderlayOptions.new()
	column.add_child(_underlay)
	_context_row = HBoxContainer.new()
	column.add_child(_context_row)
	var context_caption := Label.new()
	context_caption.text = tr("Context")
	_context_row.add_child(context_caption)
	var context_names := {"buildings": tr("Buildings"), "vegetation": tr("Vegetation"), "water": tr("Water")}
	for kind: String in CONTEXT_KINDS:
		var box := CheckBox.new()
		box.name = "Context_" + kind
		box.text = String(context_names[kind])
		_context_row.add_child(box)
		_context[kind] = box
	_legend = CheckBox.new()
	_legend.name = "Legend"
	_legend.text = tr("In the sheet's legend")
	_legend.tooltip_text = tr("List what this viewport shows in the sheet's legend.")
	column.add_child(_legend)
	_table = TableOptionsPanel.new()
	_table.visible = false
	_table.range_needed.connect(func(_ranged: bool) -> void:
		_target_touched = true
		_show_target(chosen_viewport()))
	column.add_child(_table)

	_filters_box = VBoxContainer.new()
	_filters_box.name = "Filters"
	_filters_box.add_theme_constant_override(&"separation", 6)
	column.add_child(_filters_box)
	var layers_head := HBoxContainer.new()
	_filters_box.add_child(layers_head)
	var layers_caption := _caption(tr("Layers"))
	layers_caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	layers_head.add_child(layers_caption)
	for spec: Array in [["AllLayers", tr("All"), true], ["NoLayers", tr("None"), false]]:
		var button := Button.new()
		button.name = String(spec[0])
		button.text = String(spec[1])
		button.flat = true
		var on := bool(spec[2])
		button.pressed.connect(func() -> void:
			for layer: String in _layer_checks:
				(_layer_checks[layer] as CheckBox).button_pressed = on
			_layers_touched = true)
		layers_head.add_child(button)
	var scroll := ScrollContainer.new()
	scroll.custom_minimum_size = Vector2(0, LAYERS_HEIGHT_PX)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_filters_box.add_child(scroll)
	_layer_list = VBoxContainer.new()
	_layer_list.name = "LayerList"
	_layer_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(_layer_list)
	_layers_note = Label.new()
	_layers_note.theme_type_variation = &"HintLabel"
	_layers_note.text = tr("The sheet's style lists no layers; every layer is drawn.")
	_layers_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_layers_note.custom_minimum_size = Vector2(COLUMN_W_PX, 0)
	_filters_box.add_child(_layers_note)
	_filters_box.add_child(_caption(tr("Statuses")))
	var statuses := HFlowContainer.new()
	_filters_box.add_child(statuses)
	for status: String in STATUSES:
		var box := CheckBox.new()
		box.name = "Status_" + status
		box.text = status_name(status)
		statuses.add_child(box)
		_status_checks[status] = box
	var stage_row := HBoxContainer.new()
	_filters_box.add_child(stage_row)
	stage_row.add_child(_caption(tr("Stage")))
	_stage_choice = _choice("Stage")
	_stage_choice.custom_minimum_size = Vector2(150, 0)
	_stage_choice.item_selected.connect(func(_index: int) -> void: _stage_mode.disabled = _metadata(_stage_choice).is_empty())
	stage_row.add_child(_stage_choice)
	_stage_mode = OptionButton.new()
	_stage_mode.name = "StageMode"
	var modes := {"only": tr("Only this stage"), "up_to": tr("Up to this stage")}
	for mode: String in STAGE_MODES:
		_stage_mode.add_item(String(modes[mode]))
		_stage_mode.set_item_metadata(_stage_mode.item_count - 1, mode)
	stage_row.add_child(_stage_mode)

	_hidden_box = VBoxContainer.new()
	_hidden_box.name = "HiddenLabels"
	column.add_child(_hidden_box)
	_hidden_box.add_child(_caption(tr("Hidden labels")))
	var hidden_scroll := ScrollContainer.new()
	hidden_scroll.custom_minimum_size = Vector2(0, HIDDEN_HEIGHT_PX)
	hidden_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_hidden_box.add_child(hidden_scroll)
	_hidden_list = VBoxContainer.new()
	_hidden_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hidden_scroll.add_child(_hidden_list)


## A station field (metres, as Generate set enters them) with its `Fmt.station` text beside it: [field, label, row].
func _station_row_of(caption: String) -> Array:
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 8)
	var label := _caption(caption)
	label.custom_minimum_size = Vector2(90, 0)
	row.add_child(label)
	var field := NumberField.new()
	field.display_decimals = STATION_DECIMALS
	field.custom_minimum_size = Vector2(120, 0)
	field.tooltip_text = tr("An absolute station in metres, as the alignment inspector shows it.")
	row.add_child(field)
	var unit := Label.new()
	unit.text = tr("m")
	row.add_child(unit)
	var station := Label.new()
	station.theme_type_variation = &"HintLabel"
	station.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(station)
	field.value_edited.connect(func(_value: float) -> void:
		_target_touched = true
		_update_stations())
	field.text_changed.connect(func(_text: String) -> void: _update_stations())
	return [field, station, row]


func _caption(text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	return label


## An OptionButton that lists project data: it does not grow with its longest item (P4-9), its full text is in the items' tooltips.
func _choice(node_name: String) -> OptionButton:
	var choice := OptionButton.new()
	choice.name = node_name
	choice.fit_to_longest_item = false
	choice.clip_text = true
	choice.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	choice.custom_minimum_size = Vector2(CHOICE_W_PX, 0)
	choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	return choice

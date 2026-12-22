class_name ViewportOptionsDialog
extends ConfirmationDialog
## "Viewport options…" (T-258, contract 8): the options of one viewport of a sheet, sent by `viewport.set`.
##
## - [method open] reads the sheet with `sheet.get`; the viewport is chosen in the dialog's list (the one asked for first).
## - **Scale** for a plan, a profile, a cross-section and a detail: 1:N, with a warning beside it when N is off EN ISO 5455's series
##   (1, 2 or 5 times a power of ten), which the backend also reports on the sheet; it is never refused.
## - **Base map** and the **context** kinds (buildings, vegetation, water) for a plan and a plan detail: the options `base_map` and
##   `context` (the kinds as comma-separated text, as a sheet row holds a list).
## - **In the legend**: the option `legend`, off to leave the viewport's content out of the sheet's legend.
## - **Notes** for a notes viewport: its text (the option `text`, at most [constant MAX_NOTE_CHARS] characters), with paragraphs on
##   blank lines and lists on lines that start `- ` or `1. `.
## Apply sends only the viewport's options and its scale, the options it does not show kept as they were. A refusal keeps the dialog
## open with its reason.

## `viewport.set` was answered for the viewport `viewport_id` of `sheet_id`.
signal applied(sheet_id: String, viewport_id: String)

const WIDTH_PX := 560
const MAX_NOTE_CHARS := 4000
const MAX_SCALE := 1000000
const NOTES_HEIGHT_PX := 220.0
const WARNING_MIN_W_PX := 300.0
const SCALED_KINDS: Array[String] = ["plan", "profile", "cross_section", "detail"]
const MAP_KINDS: Array[String] = ["plan", "detail"]
const CONTEXT_KINDS: Array[String] = ["buildings", "vegetation", "water"]
const UNLEGENDED_KINDS: Array[String] = ["legend", "notes"]

var _session: SheetsSession
var _sheet_id := ""
var _sheet: Dictionary = {}
var _viewport_choice: OptionButton
var _scale_row: HBoxContainer
var _scale: SpinBox
var _scale_warning: Label
var _base_map: CheckBox
var _context_row: HBoxContainer
var _context := {}  # kind -> CheckBox
var _legend: CheckBox
var _notes_caption: Label
var _notes: TextEdit
var _notes_count: Label
var _error: Label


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


## The `viewport.set` params of `viewport` (a `sheet.get` viewport) from the dialog's `form`: `scale_n` (int), `base_map` (bool),
## `context` (PackedStringArray), `legend` (bool) and `text` (String), each only for the kinds that show it. The options the form does
## not hold are kept. Returns `{"ok": true, "params": {...}}` or `{"ok": false, "error": sentence}`.
static func build_params(sheet_id: String, viewport: Dictionary, form: Dictionary) -> Dictionary:
	var kind := String(viewport.get("kind", ""))
	var options: Dictionary = (viewport.get("options", {}) as Dictionary).duplicate()
	var params := {"sheet_id": sheet_id, "viewport_id": String(viewport.get("id", ""))}
	if kind in SCALED_KINDS and form.has("scale_n"):
		var scale_n := int(form["scale_n"])
		if scale_n < 1 or scale_n > MAX_SCALE:
			return {"ok": false, "error": TranslationServer.translate("Give the scale as 1:N, N from 1 to %d.") % MAX_SCALE}
		if scale_n != int(viewport.get("scale_n", 0)):
			params["scale_n"] = scale_n
	if kind in MAP_KINDS:
		if form.has("base_map"):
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
	params["options"] = options
	return {"ok": true, "params": params}


## The label of a viewport in the dialog's list: its id, its kind and, for a scaled one, its scale.
static func viewport_label(viewport: Dictionary) -> String:
	var kind := String(viewport.get("kind", ""))
	var names := {
		"plan": TranslationServer.translate("Plan"), "profile": TranslationServer.translate("Profile"),
		"cross_section": TranslationServer.translate("Cross-sections"), "detail": TranslationServer.translate("Detail"),
		"schematic": TranslationServer.translate("Schematic"), "legend": TranslationServer.translate("Legend"),
		"notes": TranslationServer.translate("Notes"),
	}
	var label := "%s · %s" % [String(viewport.get("id", "")), String(names.get(kind, kind))]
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


func scale_box() -> SpinBox:
	return _scale


func scale_warning() -> Label:
	return _scale_warning


func base_map_box() -> CheckBox:
	return _base_map


func context_box(kind: String) -> CheckBox:
	return _context.get(kind) as CheckBox


func legend_box() -> CheckBox:
	return _legend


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
	var kind := String(chosen_viewport().get("kind", ""))
	var found := {}
	if kind in SCALED_KINDS:
		found["scale_n"] = int(_scale.value)
	if kind in MAP_KINDS:
		found["base_map"] = _base_map.button_pressed
		var kinds := PackedStringArray()
		for wanted: String in CONTEXT_KINDS:
			if (_context[wanted] as CheckBox).button_pressed:
				kinds.append(wanted)
		found["context"] = kinds
	if kind not in UNLEGENDED_KINDS:
		found["legend"] = _legend.button_pressed
	if kind == "notes":
		found["text"] = _notes.text
	return found


## Coroutine: sends `viewport.set` with the chosen viewport's options.
func apply() -> IpcEnvelope:
	var viewport := chosen_viewport()
	if viewport.is_empty():
		_show_error(tr("The sheet has no viewport."))
		return null
	var built := build_params(_sheet_id, viewport, form())
	if not bool(built.get("ok", false)):
		_show_error(String(built.get("error", "")))
		return null
	var reply := await _session.send("viewport.set", built["params"])
	if reply == null or reply.type != "res":
		_show_error(Messages.of_error(reply.error) if reply != null else tr("The backend did not answer."))
		return reply
	hide()
	applied.emit(_sheet_id, String(viewport.get("id", "")))
	return reply


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func _show_viewport() -> void:
	var viewport := chosen_viewport()
	var kind := String(viewport.get("kind", ""))
	var options: Dictionary = viewport.get("options", {})
	_scale_row.visible = kind in SCALED_KINDS
	_scale.set_value_no_signal(float(viewport.get("scale_n", 1)))
	_update_scale_warning(_scale.value)
	_base_map.visible = kind in MAP_KINDS
	_context_row.visible = kind in MAP_KINDS
	_base_map.button_pressed = bool(options.get("base_map", false))
	var kinds := context_kinds(options.get("context", ""))
	for wanted: String in CONTEXT_KINDS:
		(_context[wanted] as CheckBox).button_pressed = wanted in kinds
	_legend.visible = kind not in UNLEGENDED_KINDS
	var legend: Variant = options.get("legend", true)
	_legend.button_pressed = not (legend is bool and not bool(legend))
	_notes_caption.visible = kind == "notes"
	_notes.visible = kind == "notes"
	_notes_count.visible = kind == "notes"
	_notes.text = String(options.get("text", ""))
	_update_notes_count()


func _update_scale_warning(value: float) -> void:
	var preferred := preferred_scale(int(value))
	_scale_warning.visible = not preferred
	_scale_warning.text = tr("1:%d is not a preferred scale (1, 2 or 5 times a power of ten); the sheet says so too.") % int(value)


func _update_notes_count() -> void:
	_notes_count.text = tr("%d of %d characters") % [_notes.text.length(), MAX_NOTE_CHARS]


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 8)
	add_child(column)
	var picker := HBoxContainer.new()
	column.add_child(picker)
	var picker_caption := Label.new()
	picker_caption.text = tr("Viewport")
	picker.add_child(picker_caption)
	_viewport_choice = OptionButton.new()
	_viewport_choice.name = "Viewport"
	_viewport_choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_viewport_choice.item_selected.connect(func(_index: int) -> void: _show_viewport())
	picker.add_child(_viewport_choice)
	_scale_row = HBoxContainer.new()
	column.add_child(_scale_row)
	var scale_caption := Label.new()
	scale_caption.text = tr("Scale 1:")
	_scale_row.add_child(scale_caption)
	_scale = SpinBox.new()
	_scale.name = "Scale"
	_scale.min_value = 1
	_scale.max_value = MAX_SCALE
	_scale.step = 1
	_scale.rounded = true
	_scale.value_changed.connect(_update_scale_warning)
	_scale_row.add_child(_scale)
	_scale_warning = Label.new()
	_scale_warning.name = "ScaleWarning"
	_scale_warning.theme_type_variation = &"ErrorLabel"
	_scale_warning.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	# A wrapping label needs a width, or its minimum height grows a line per word.
	_scale_warning.custom_minimum_size = Vector2(WARNING_MIN_W_PX, 0)
	_scale_warning.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scale_row.add_child(_scale_warning)
	_base_map = CheckBox.new()
	_base_map.name = "BaseMap"
	_base_map.text = tr("Base map under the design")
	_base_map.tooltip_text = tr("Draw the imagery the project holds under the plan; areas without imagery stay empty.")
	column.add_child(_base_map)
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
	_notes_caption = Label.new()
	_notes_caption.text = tr("Notes: paragraphs on blank lines, lists on lines that start with \"- \" or \"1. \"")
	_notes_caption.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_notes_caption.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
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
	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_error.visible = false
	column.add_child(_error)

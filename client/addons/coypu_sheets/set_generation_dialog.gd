class_name SetGenerationDialog
extends ConfirmationDialog
## "Generate set…" (T-221 A, contract 5): a sheet set of an alignment's drawings from a drawing set definition, with
## `drawing.generate_set`.
##
## - The drawing set is a built-in or an imported one, from `drawing.templates`, which lists the built-in sets first (T-254); each is
##   offered by its hash. The alignment is one of the active variant's designs.
## - The range is entered as the alignment inspector enters stations: absolute metres, each end shown beside it as `Fmt.station` gives
##   it (D42). The default is the design's whole range. The client maps no chainage: the backend reads the stations as they are sent.
## - A set refused because the project changed while it was planned (`drawing.set_changed`) is shown, and Generate may be pressed again.
## - On success the dialog lists the plan's issues, and [signal generated] asks the editor to open the first sheet.
## - **Regenerate** (T-268, [method open_regenerate]): the same form for a set that exists, sent with `replace`. The dialog names the set
##   and says that its sheets keep their codes and the set its name and title block; its Regenerate button is the confirmation. The
##   name is the set's, so it is not asked for. The backend makes it one command, which Undo takes back.

## The set was generated: `result` is the `drawing.generate_set` answer (`sheet_set_id`, `sheet_ids`, `issues`).
signal generated(result: Dictionary)

const WIDTH_PX := 600
## A set of 20 to 25 sheets is planned in seconds; the wait is a backstop.
const GENERATE_TIMEOUT_SEC := 600.0
const DRAWING_SET_KIND := "drawing_set"
const STATION_DECIMALS := 3
const ISSUES_HEIGHT_PX := 140.0

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable

var _session: SheetsSession
var _set_choice: OptionButton
## The hashes of the built-in drawing sets offered in [member _set_choice].
var _builtin_sets := PackedStringArray()
var _alignment_choice: OptionButton
var _from: NumberField
var _to: NumberField
var _from_station: Label
var _to_station: Label
var _name: LineEdit
var _error: Label
var _progress: Label
var _issues: ItemList
var _result_label: Label
var _designs: Array[Dictionary] = []
var _busy := false
var _hint: Label
var _name_label: Label
var _index_sheet: CheckBox
var _replace := ""  # the set regenerated in place, or empty (T-268)


func _init() -> void:
	name = "SetGenerationDialog"
	title = tr("Generate a sheet set")
	ok_button_text = tr("Generate")
	cancel_button_text = tr("Close")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(func() -> void: run())


func setup(session: SheetsSession) -> void:
	_session = session
	if not requester.is_valid():
		requester = func(method: String, params: Dictionary) -> IpcEnvelope:
			return await _session.send(method, params, GENERATE_TIMEOUT_SEC)
	_session.templates_changed.connect(_fill_sets)


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## The designs of the active variant among `alignments` (`Session.alignments()` entries): those with `design` true.
static func designs_of(alignments: Array[Dictionary]) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for entry: Dictionary in alignments:
		if bool(entry.get("design", false)):
			found.append(entry)
	return found


## A design's label in the choice, as the Layers panel shows it: its name with the design tag (a design shares its import's name).
static func design_label(design: Dictionary) -> String:
	var design_name := String(design.get("name", "")).strip_edges()
	var label := design_name if not design_name.is_empty() else TranslationServer.translate("Unnamed alignment")
	return label + TranslationServer.translate(" · design")


## Checks `form` and turns it into `drawing.generate_set` params. Keys of `form`: `drawing_set` (a name or a hash), `alignment` (a design
## id), `s_from` and `s_to` (absolute stations in metres, or NAN when the field holds no number), `range` (the design's
## [start, end] as a PackedFloat64Array, so a station keeps its float64 value) and `name`. Returns `{"ok": true, "params": {...}}` or `{"ok": false, "error": sentence}`.
static func build_params(form: Dictionary) -> Dictionary:
	var drawing_set := String(form.get("drawing_set", ""))
	if drawing_set.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose a drawing set.")}
	var alignment := String(form.get("alignment", ""))
	if alignment.is_empty():
		return {"ok": false, "error": TranslationServer.translate("Choose an alignment: the active variant has no design yet.")}
	var s_from := float(form.get("s_from", NAN))
	var s_to := float(form.get("s_to", NAN))
	if is_nan(s_from) or is_nan(s_to):
		return {"ok": false, "error": TranslationServer.translate("Enter both ends of the range in metres.")}
	if s_to <= s_from:
		return {"ok": false, "error": TranslationServer.translate("The end of the range must lie after its start.")}
	var bounds: Variant = form.get("range")
	if bounds is PackedFloat64Array and (bounds as PackedFloat64Array).size() == 2:
		var whole := bounds as PackedFloat64Array
		if s_from < whole[0] or s_to > whole[1]:
			return {"ok": false, "error": TranslationServer.translate("The range must lie within the alignment, %s to %s.") % [
				Fmt.station(whole[0], STATION_DECIMALS), Fmt.station(whole[1], STATION_DECIMALS)]}
	var params := {"drawing_set": drawing_set, "alignment": alignment, "s_from": s_from, "s_to": s_to}
	var replace := String(form.get("replace", ""))
	if not replace.is_empty():
		params["replace"] = replace
		return {"ok": true, "params": params}
	var set_name := String(form.get("name", "")).strip_edges()
	if not set_name.is_empty():
		params["name"] = set_name
	if bool(form.get("index_sheet", false)):
		params["index_sheet"] = true
	return {"ok": true, "params": params}


## The note of the dialog regenerating the set `set_name`: what is replaced and what is kept.
static func regenerate_note(set_name: String) -> String:
	return TranslationServer.translate("Generates the sheet set \"%s\" again in place: its sheets are replaced by those the drawing set draws now. The sheets keep their codes, and the set keeps its name and its title block. Undo brings the old sheets back.") % set_name


## The design's whole range as [station_start, station_end] in float64, from its `Session.alignments()` entry.
static func range_of(design: Dictionary) -> PackedFloat64Array:
	return PackedFloat64Array([float(design.get("station_start", 0.0)), float(design.get("station_end", 0.0))])


# --- dialog -----------------------------------------------------------------------------------------------

func set_choice() -> OptionButton:
	return _set_choice


## The index of the first built-in drawing set in [method set_choice], or -1 when none is offered.
func builtin_set_index() -> int:
	for index in _set_choice.item_count:
		if String(_set_choice.get_item_metadata(index)) in _builtin_sets:
			return index
	return -1


func alignment_choice() -> OptionButton:
	return _alignment_choice


func from_field() -> NumberField:
	return _from


func to_field() -> NumberField:
	return _to


func from_station_text() -> String:
	return _from_station.text


func to_station_text() -> String:
	return _to_station.text


func name_field() -> LineEdit:
	return _name


func error_text() -> String:
	return _error.text if _error.visible else ""


func issues_list() -> ItemList:
	return _issues


func result_text() -> String:
	return _result_label.text if _result_label.visible else ""


func is_busy() -> bool:
	return _busy


## Fills the form and opens the window centred.
func open(alignments: Array[Dictionary], active_alignment := "") -> void:
	prepare(alignments, active_alignment)
	popup_centered(Vector2i(WIDTH_PX, 0))


## Opens the form to generate the set `set_id` (named `set_name`) again in place (T-268).
func open_regenerate(alignments: Array[Dictionary], active_alignment: String, set_id: String, set_name: String) -> void:
	prepare_regenerate(alignments, active_alignment, set_id, set_name)
	popup_centered(Vector2i(WIDTH_PX, 0))


## [method open_regenerate] without showing the window (tests).
func prepare_regenerate(alignments: Array[Dictionary], active_alignment: String, set_id: String, set_name: String) -> void:
	prepare(alignments, active_alignment)
	_set_mode(set_id, set_name)


func index_sheet_box() -> CheckBox:
	return _index_sheet


## The set the form regenerates, or empty when it generates a new one.
func replaced_set() -> String:
	return _replace


func hint_text() -> String:
	return _hint.text


func _set_mode(set_id: String, set_name: String) -> void:
	_replace = set_id
	var regenerating := not set_id.is_empty()
	title = tr("Regenerate a sheet set") if regenerating else tr("Generate a sheet set")
	ok_button_text = tr("Regenerate") if regenerating else tr("Generate")
	_hint.text = regenerate_note(set_name) if regenerating else _generate_hint()
	_name.visible = not regenerating
	_name_label.visible = not regenerating
	_index_sheet.visible = not regenerating  # a set regenerated keeps the index sheet it has


## [method open] without showing the window (tests and the capture driver).
func prepare(alignments: Array[Dictionary], active_alignment := "") -> void:
	_set_mode("", "")
	_designs = designs_of(alignments)
	_show_error("")
	_show_result({})
	_alignment_choice.clear()
	var chosen := 0
	for design: Dictionary in _designs:
		_alignment_choice.add_item(design_label(design))
		_alignment_choice.set_item_metadata(_alignment_choice.item_count - 1, String(design.get("alignment_id", "")))
		if String(design.get("alignment_id", "")) == active_alignment:
			chosen = _alignment_choice.item_count - 1
	if _alignment_choice.item_count > 0:
		_alignment_choice.select(chosen)
	_on_alignment_chosen(chosen)
	_fill_sets()
	if _session != null:
		_session.refresh_templates()


## Takes the project's alignments again while the dialog is open (a design made or removed meanwhile). The chosen design stays chosen,
## with its range as entered; when it is gone, the first design is chosen with its whole range.
func update_alignments(alignments: Array[Dictionary]) -> void:
	var kept := _metadata(_alignment_choice)
	_designs = designs_of(alignments)
	_alignment_choice.clear()
	var chosen := -1
	for design: Dictionary in _designs:
		_alignment_choice.add_item(design_label(design))
		_alignment_choice.set_item_metadata(_alignment_choice.item_count - 1, String(design.get("alignment_id", "")))
		if String(design.get("alignment_id", "")) == kept:
			chosen = _alignment_choice.item_count - 1
	if chosen >= 0:
		_alignment_choice.select(chosen)
		_update_stations()
		return
	if _alignment_choice.item_count > 0:
		_alignment_choice.select(0)
	_on_alignment_chosen(0)


## The form as the widgets hold it ([method build_params] takes it).
func collect_form() -> Dictionary:
	var design := _design()
	return {
		"drawing_set": _metadata(_set_choice),
		"alignment": _metadata(_alignment_choice),
		"s_from": _from.value() if _from.is_valid() else NAN,
		"s_to": _to.value() if _to.is_valid() else NAN,
		"range": range_of(design) if not design.is_empty() else null,
		"name": _name.text,
		"replace": _replace,
		"index_sheet": _index_sheet.button_pressed,
	}


## Coroutine: checks the form, sends `drawing.generate_set`, and shows the plan's issues, or the refusal with the form kept. Resolves to
## `{"ok", "message", "result"}`.
func run() -> Dictionary:
	if _busy:
		return {"ok": false, "message": "", "result": {}}
	_show_error("")
	var built := build_params(collect_form())
	if not bool(built["ok"]):
		_show_error(String(built["error"]))
		return {"ok": false, "message": String(built["error"]), "result": {}}
	_set_busy(true)
	var reply: IpcEnvelope = await requester.call("drawing.generate_set", built["params"])
	_set_busy(false)
	if reply == null or reply.type != "res":
		var sentence := Messages.of_error(reply.error) if reply != null else tr("No answer from the backend.")
		_show_error(sentence)
		return {"ok": false, "message": sentence, "result": {}}
	_show_result(reply.result)
	generated.emit(reply.result)
	return {"ok": true, "message": result_text(), "result": reply.result}


func _design() -> Dictionary:
	var index := _alignment_choice.selected
	return _designs[index] if index >= 0 and index < _designs.size() else {}


static func _metadata(choice: OptionButton) -> String:
	if choice.selected < 0 or choice.item_count == 0:
		return ""
	return String(choice.get_item_metadata(choice.selected))


func _fill_sets() -> void:
	if _session == null:
		return
	var kept := _metadata(_set_choice)
	_set_choice.clear()
	_builtin_sets.clear()
	for entry: Dictionary in _session.templates(DRAWING_SET_KIND):
		var label := tr("%s, imported") % String(entry.get("name", ""))
		if bool(entry.get("builtin", false)):
			label = tr("Example drawing set (built-in)")
			_builtin_sets.append(String(entry.get("hash", "")))
		_set_choice.add_item(label)
		_set_choice.set_item_metadata(_set_choice.item_count - 1, String(entry.get("hash", "")))
	for index in _set_choice.item_count:
		if String(_set_choice.get_item_metadata(index)) == kept:
			_set_choice.select(index)


func _on_alignment_chosen(index: int) -> void:
	var design := _designs[index] if index >= 0 and index < _designs.size() else {}
	if design.is_empty():
		_from.text = ""
		_to.text = ""
	else:
		var whole := range_of(design)
		_from.set_value(whole[0])
		_to.set_value(whole[1])
	_update_stations()


func _update_stations() -> void:
	_from_station.text = Fmt.station(_from.value(), STATION_DECIMALS) if _from.is_valid() else ""
	_to_station.text = Fmt.station(_to.value(), STATION_DECIMALS) if _to.is_valid() else ""


func _set_busy(busy: bool) -> void:
	_busy = busy
	get_ok_button().disabled = busy
	_progress.visible = busy


func _show_error(sentence: String) -> void:
	_error.text = sentence
	_error.visible = not sentence.is_empty()


func _show_result(result: Dictionary) -> void:
	_issues.clear()
	if result.is_empty():
		_result_label.visible = false
		_issues.visible = false
		return
	var sheets := (result.get("sheet_ids", []) as Array).size()
	var issues: Array = result.get("issues", [])
	_result_label.text = tr("%s generated. The first sheet is shown.") % (tr_n("%s sheet", "%s sheets", sheets) % Fmt.count(sheets, true))
	_result_label.visible = true
	for issue: Variant in issues:
		if issue is Dictionary:
			_issues.add_item(IssuesStrip.issue_text(issue))
	if issues.is_empty():
		_issues.add_item(tr("The plan met no issue."))
	_issues.visible = true


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 10)
	add_child(column)
	_hint = Label.new()
	_hint.name = "Hint"
	_hint.text = _generate_hint()
	_hint.theme_type_variation = &"HintLabel"
	_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_hint.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	column.add_child(_hint)

	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 12)
	grid.add_theme_constant_override(&"v_separation", 8)
	column.add_child(grid)
	_add_label(grid, tr("Drawing set"))
	_set_choice = OptionButton.new()
	_set_choice.name = "DrawingSet"
	_set_choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.add_child(_set_choice)
	_add_label(grid, tr("Alignment"))
	_alignment_choice = OptionButton.new()
	_alignment_choice.name = "Alignment"
	_alignment_choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_alignment_choice.tooltip_text = tr("The designs of the active variant.")
	_alignment_choice.item_selected.connect(_on_alignment_chosen)
	grid.add_child(_alignment_choice)
	_add_label(grid, tr("From station"))
	var from_row := _station_row()
	_from = from_row[0]
	_from_station = from_row[1]
	grid.add_child(from_row[2])
	_add_label(grid, tr("To station"))
	var to_row := _station_row()
	_to = to_row[0]
	_to_station = to_row[1]
	grid.add_child(to_row[2])
	_name_label = _add_label(grid, tr("Name"))
	_name = LineEdit.new()
	_name.name = "SetName"
	_name.placeholder_text = tr("The drawing set's own name")
	_name.max_length = 200
	_name.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.add_child(_name)
	_index_sheet = CheckBox.new()
	_index_sheet.name = "IndexSheet"
	_index_sheet.text = tr("Add an index sheet")
	_index_sheet.tooltip_text = tr("After the cover: the list of the set's sheets, the project data and a key plan with every plan sheet's frame. It follows the set as the set changes.")
	column.add_child(_index_sheet)

	_progress = Label.new()
	_progress.name = "Progress"
	_progress.text = tr("Planning the set…")
	_progress.visible = false
	column.add_child(_progress)
	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_error.visible = false
	column.add_child(_error)
	_result_label = Label.new()
	_result_label.name = "Result"
	_result_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_result_label.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_result_label.visible = false
	column.add_child(_result_label)
	_issues = ItemList.new()
	_issues.name = "Issues"
	_issues.custom_minimum_size = Vector2(0, ISSUES_HEIGHT_PX)
	_issues.visible = false
	column.add_child(_issues)


## A station field (metres, as the alignment inspector enters them) with its `Fmt.station` text beside it: [field, label, row].
func _station_row() -> Array:
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 8)
	row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var field := NumberField.new()
	field.display_decimals = STATION_DECIMALS
	field.custom_minimum_size = Vector2(140, 0)
	field.tooltip_text = tr("An absolute station in metres, as the alignment inspector shows it.")
	row.add_child(field)
	var unit := Label.new()
	unit.text = tr("m")
	row.add_child(unit)
	var station := Label.new()
	station.theme_type_variation = &"HintLabel"
	station.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(station)
	field.value_edited.connect(func(_value: float) -> void: _update_stations())
	field.text_changed.connect(func(_text: String) -> void: _update_stations())
	return [field, station, row]


func _add_label(grid: GridContainer, text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	grid.add_child(label)
	return label


func _generate_hint() -> String:
	return tr("Draws the sheets of an alignment over a range of stations: the plan, the profile and the sections, as the drawing set says.")

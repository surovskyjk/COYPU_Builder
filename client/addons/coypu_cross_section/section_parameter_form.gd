class_name SectionParameterForm
extends VBoxContainer
## The parameters of a section (T-180, contract 4): one row per parameter of `section.get_text`, in named groups under a search
## ([ParameterGroups], T-321), with its title, its name in the file, its expression as typed there,
## and its value and unit as the backend evaluated them. Changing an expression commits `section.update_parameters` with that one
## parameter, which rewrites only that line of the file; the form never sends the lines it did not change. A refusal (a unit error, a
## parameter cycle, an unknown name) shows the backend's sentence with its line and column under the field and puts the old expression back.
##
## "Edit as text…" opens the whole file in [SectionTextDialog]; both paths edit the same file, and the form shows what the text edit saved.
## A built-in section is read only: its fields cannot be typed in, and "Duplicate to edit" copies it into the project (`section.duplicate`)
## and points the design's regions at the copy.
##
## Under the region's parameters the form is folded (T-321): its line says whose values these are, since the two lists look alike.
##
## Every edit gives the section a new SHA-256 (sections are content-addressed); the form follows the new reference.
##
## Sources (T-268, ADR 0030): a parameter whose value the section's `sources:` names ([method set_sources], from `section.list`) has its
## source in its caption's tooltip ([SourceText]), and a typical value a small **typical** tag, as in the section regions panel. The form
## edits the file itself, so no value of it replaces another: the **overridden** mark is the regions panel's, for a region's override.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

## An edit stored the section under a new reference.
signal section_changed(previous_ref: String, section_ref: String)

const REFUSED_KEY := "section.refused"
## The least widths of a parameter row's caption, field and value (T-268, F376): the row fits the Inspector at 1280 px, and the caption
## and the field take a share of what the panel has beyond them. The value of a formula stands under them.
const CAPTION_MIN_W_PX := 64.0
const FIELD_MIN_W_PX := 48.0
const VALUE_MIN_W_PX := 40.0
const PLAIN_W_PX := 92.0

var _request := Callable()
var _design_id := ""
var _section_ref := ""
var _result: Dictionary = {}
var _fold: Button
var _title: Label
var _note: Label
var _rows: ParameterGroups
var _duplicate: Button
var _edit_text: Button
var _dialog: SectionTextDialog
## name -> {"field": LineEdit, "error": Label, "expression": String}
var _fields := {}
var _sending := false
var _loads := 0
var _state := {}  # what is open and searched, kept by the controller across the Inspector's rebuilds (T-321)
var _drawn_sources := {}
var _sources := {}  # parameter name -> {ref, typical, note} (T-268)


func _init() -> void:
	name = "SectionParameterForm"
	add_theme_constant_override(&"separation", 4)
	_fold = ParameterGroups.fold_button("Fold")
	_fold.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_fold.tooltip_text = tr("What the section's file holds. A change here goes to every region of the project that uses the section; a change above only to that region.")
	_fold.pressed.connect(func() -> void: set_folded(not is_folded()))
	add_child(_fold)
	_title = Label.new()
	_title.name = "Title"
	_title.theme_type_variation = &"PanelTitle"
	_title.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_title)
	_note = Label.new()
	_note.name = "Note"
	_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_note.theme_type_variation = &"MutedLabel"
	add_child(_note)
	_rows = ParameterGroups.new()
	_rows.name = "Parameters"
	_rows.make_row = func(parameter: String) -> Control: return _row_of(_held(parameter), is_read_only())
	add_child(_rows)
	var actions := HFlowContainer.new()
	actions.name = "Actions"
	_duplicate = Button.new()
	_duplicate.name = "Duplicate"
	_duplicate.text = tr("Duplicate to edit")
	_duplicate.tooltip_text = tr("Copy this built-in section into the project, and point this design's regions at the copy, to edit it.")
	_duplicate.pressed.connect(func() -> void: duplicate_section())
	actions.add_child(_duplicate)
	_edit_text = Button.new()
	_edit_text.name = "EditText"
	_edit_text.text = tr("Edit as text…")
	_edit_text.tooltip_text = tr("Edit the whole section file: its components, links and daylight rules.")
	_edit_text.pressed.connect(open_text)
	actions.add_child(_edit_text)
	add_child(actions)
	_dialog = SectionTextDialog.new()
	_dialog.saved.connect(_on_text_saved)
	add_child(_dialog)


## Uses `dialog` for "Edit as text…" instead of the form's own: the controller keeps one that outlives the Inspector's rebuilds.
func set_dialog(dialog: SectionTextDialog) -> void:
	if dialog == null or dialog == _dialog:
		return
	if _dialog.get_parent() == self:
		remove_child(_dialog)
		_dialog.free()
	_dialog = dialog
	_dialog.set_request(_request)
	_dialog.saved.connect(_on_text_saved)


func set_request(request: Callable) -> void:
	_request = request
	if _dialog.get_parent() == self:
		_dialog.set_request(request)


func section_ref() -> String:
	return _section_ref


func result() -> Dictionary:
	return _result


func is_read_only() -> bool:
	return bool(_result.get("read_only", true))


func text_dialog() -> SectionTextDialog:
	return _dialog


func duplicate_button() -> Button:
	return _duplicate


## The expression field of parameter `parameter`, or null.
func field(parameter: String) -> LineEdit:
	return (_fields.get(parameter, {}) as Dictionary).get("field")


func error_of(parameter: String) -> String:
	var label: Label = (_fields.get(parameter, {}) as Dictionary).get("error")
	return label.text if label != null and label.visible else ""


func load_count() -> int:
	return _loads


## Where the section's parameters come from, by parameter name (`section.list`'s `sources`); empty: no source is shown. The next
## [method show_section] draws them.
func set_sources(sources: Dictionary) -> void:
	_sources = sources.duplicate(true)


func set_state(state: Dictionary) -> void:
	_state = state


func is_folded() -> bool:
	return bool(_state.get("folded", false))


func set_folded(folded: bool) -> void:
	_state["folded"] = folded
	_draw()


func groups() -> ParameterGroups:
	return _rows


## The caption of parameter `parameter`, or null: its tooltip names the source.
func caption(parameter: String) -> Label:
	var block := _rows.row(parameter)
	return block.get_node_or_null("Row/Caption") as Label if block != null else null


## Coroutine. Shows the section `section_ref`, used by the design `design_id`.
func show_section(section_ref: String, design_id: String) -> void:
	_design_id = design_id
	_section_ref = section_ref
	if section_ref.is_empty():
		_result = {}
		_draw()
		return
	var request := _request if _request.is_valid() else Callable(Backend, "request")
	var envelope: IpcEnvelope = await request.call("section.get_text", {"section_ref": section_ref})
	if not is_instance_valid(self) or section_ref != _section_ref:
		return
	_loads += 1
	var before := [_result, _drawn_sources]
	_result = envelope.result if envelope != null and envelope.type == "res" else {}
	if before != [_result, _sources]:
		_draw()


## The text of a refusal: `line:column: sentence` when the backend located it, else its message.
static func refusal_text(error: Dictionary) -> String:
	var args: Dictionary = error.get("args", {}) if error.get("args") is Dictionary else {}
	if String(error.get("key", "")) == REFUSED_KEY and args.has("line"):
		return "%d:%d: %s" % [int(args.get("line", 0)), int(args.get("column", 0)), String(args.get("sentence", Messages.of_error(error)))]
	return Messages.of_error(error)


## Coroutine. Commits the expression of `parameter` (`section.update_parameters`). Returns the reply, or null when nothing was sent.
func commit(parameter: String, expression: String) -> IpcEnvelope:
	var entry: Dictionary = _fields.get(parameter, {})
	if entry.is_empty() or is_read_only() or _sending:
		return null
	var old := String(entry["expression"])
	if expression.strip_edges() == old.strip_edges():
		return null
	_sending = true
	var request := _request if _request.is_valid() else Callable(Backend, "request")
	var sent_ref := _section_ref
	var envelope: IpcEnvelope = await request.call("section.update_parameters", {"section_ref": sent_ref, "values": {parameter: expression}})
	_sending = false
	if not is_instance_valid(self):
		return envelope
	if envelope != null and envelope.type == "res":
		var next := String(envelope.result.get("section_ref", sent_ref))
		section_changed.emit(sent_ref, next)
		await show_section(next, _design_id)
		return envelope
	var error_label: Label = entry["error"]
	var line_edit: LineEdit = entry["field"]
	if is_instance_valid(line_edit):
		line_edit.text = SectionValues.shown(old)
	if is_instance_valid(error_label):
		error_label.text = refusal_text(envelope.error if envelope != null else {})
		error_label.visible = true
	return envelope


## Coroutine. Copies the section into the project and points the design's regions at the copy.
func duplicate_section() -> IpcEnvelope:
	if _section_ref.is_empty() or _sending:
		return null
	_sending = true
	var request := _request if _request.is_valid() else Callable(Backend, "request")
	var params := {"section_ref": _section_ref}
	if not _design_id.is_empty():
		params["design_id"] = _design_id
	var sent_ref := _section_ref
	var envelope: IpcEnvelope = await request.call("section.duplicate", params)
	_sending = false
	if not is_instance_valid(self):
		return envelope
	if envelope != null and envelope.type == "res":
		var next := String(envelope.result.get("section_ref", sent_ref))
		section_changed.emit(sent_ref, next)
		await show_section(next, _design_id)
	else:
		_note.text = refusal_text(envelope.error if envelope != null else {})
	return envelope


func open_text() -> void:
	if _result.is_empty():
		return
	_dialog.open(_section_ref, String(_result.get("text", "")), is_read_only(), String(_result.get("name", "")))


func _on_text_saved(previous_ref: String, section_ref_now: String) -> void:
	section_changed.emit(previous_ref, section_ref_now)
	await show_section(section_ref_now, _design_id)


func _draw() -> void:
	_fields.clear()
	_drawn_sources = _sources
	_fold.text = ParameterGroups.folded_text(tr("The section's own values, for every region that uses it"), not is_folded())
	_fold.visible = not _result.is_empty()
	_rows.visible = not _result.is_empty() and not is_folded()
	_note.visible = not is_folded() or _result.is_empty()
	if _result.is_empty():
		_title.text = tr("Section parameters")
		_note.text = tr("Choose a region to see its section's parameters.")
		_duplicate.visible = false
		_edit_text.disabled = true
		return
	var title := String(_result.get("title", ""))
	DataText.show(_title, title if not title.is_empty() else String(_result.get("name", "")))
	var read_only := is_read_only()
	_note.text = tr("A built-in section is read only: duplicate it to edit it.") if read_only else \
		tr("The section's own values: a change holds wherever the section is used.")
	_duplicate.visible = read_only
	_edit_text.disabled = false
	_edit_text.text = tr("View as text…") if read_only else tr("Edit as text…")
	if not is_folded():
		_rows.show_names((_result.get("parameters", []) as Array).map(func(held: Dictionary) -> String: return String(held.get("name", ""))), _state)


func _held(parameter: String) -> Dictionary:
	for held: Dictionary in _result.get("parameters", []):
		if String(held.get("name", "")) == parameter:
			return held
	return {}


func _row_of(parameter: Dictionary, read_only: bool) -> Control:
	var parameter_name := String(parameter.get("name", ""))
	var block := VBoxContainer.new()
	block.add_theme_constant_override(&"separation", 0)
	var row := HBoxContainer.new()
	row.name = "Row"
	var source: Dictionary = _sources.get(parameter_name, {}) if _sources.get(parameter_name) is Dictionary else {}
	# T-268 (F376): the caption and the field give way to the Inspector's width, cut with an ellipsis
	var label := ParameterGroups.caption_label(parameter_name, ParameterGroups.tooltip_of(parameter_name, source))
	label.custom_minimum_size = Vector2(CAPTION_MIN_W_PX, 0.0)
	label.size_flags_stretch_ratio = 1.4
	row.add_child(label)
	var line_edit := LineEdit.new()
	line_edit.name = "Expression"
	line_edit.text = SectionValues.shown(String(parameter.get("expression", "")))
	line_edit.editable = not read_only
	# a formula takes a share of the width, a plain value leaves it to the caption
	var plain := not is_nan(SectionValues.number_of(line_edit.text))
	line_edit.custom_minimum_size = Vector2(PLAIN_W_PX if plain else FIELD_MIN_W_PX, 0.0)
	line_edit.size_flags_horizontal = Control.SIZE_FILL if plain else Control.SIZE_EXPAND_FILL
	line_edit.tooltip_text = tr("The expression as the file holds it: a number with its unit, or a formula of other parameters.")
	row.add_child(line_edit)
	block.add_child(row)
	var under := HBoxContainer.new()
	under.name = "Under"
	under.add_child(ParameterGroups.name_label(parameter_name, label.tooltip_text))
	# T-268: the small tag of a typical value, as the section regions panel shows it
	if bool(source.get("typical", false)):
		under.add_child(SourceText.tag("Typical", tr("typical"), label.tooltip_text))
	# What a formula comes to; a plain value says it itself.
	var value := Label.new()
	value.name = "Value"
	value.visible = not plain and not SectionParameterGroups.TYPES.has(parameter_name)
	value.text = value_text(float(parameter.get("value", 0.0)), String(parameter.get("unit", "")))
	value.tooltip_text = value.text
	value.mouse_filter = Control.MOUSE_FILTER_PASS
	value.theme_type_variation = &"MutedLabel"
	value.add_theme_font_size_override(&"font_size", ParameterGroups.SMALL_PX)
	under.add_child(value)
	block.add_child(under)
	var error := Label.new()
	error.name = "Error"
	error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	error.theme_type_variation = &"ErrorLabel"
	error.visible = false
	block.add_child(error)
	_fields[parameter_name] = {"field": line_edit, "error": error, "expression": String(parameter.get("expression", ""))}
	line_edit.text_submitted.connect(func(text: String) -> void: commit(parameter_name, SectionValues.stored(text)))
	ParameterGroups.when_left(line_edit, func(text: String) -> void: commit(parameter_name, SectionValues.stored(text)))
	return block


## The value of a parameter as the form shows it: "= 3.5 m", "= 0.04".
static func value_text(value: float, unit: String) -> String:
	var shown := Fmt.number(value, 3)
	if unit == "m^2":
		return "= %s m²" % shown
	return "= %s %s" % [shown, unit] if not unit.is_empty() else "= %s" % shown

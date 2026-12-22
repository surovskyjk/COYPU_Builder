class_name SectionParameterForm
extends VBoxContainer
## The parameters of a section (T-180, contract 4): one row per parameter of `section.get_text`, with its expression as typed in the file,
## and its value and unit as the backend evaluated them. Changing an expression commits `section.update_parameters` with that one
## parameter, which rewrites only that line of the file; the form never sends the lines it did not change. A refusal (a unit error, a
## parameter cycle, an unknown name) shows the backend's sentence with its line and column under the field and puts the old expression back.
##
## "Edit as text…" opens the whole file in [SectionTextDialog]; both paths edit the same file, and the form shows what the text edit saved.
## A built-in section is read only: its fields cannot be typed in, and "Duplicate to edit" copies it into the project (`section.duplicate`)
## and points the design's regions at the copy.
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
const ERROR_COLOUR := Color(0.7059, 0.1373, 0.0941)
const CAPTION_COLOUR := Color(0.3569, 0.4039, 0.451)
## The least widths of a parameter row's caption, field and value (T-268, F376): the row fits the Inspector at 1280 px, and each part
## takes a share of what the panel has beyond them.
const CAPTION_MIN_W_PX := 64.0
const FIELD_MIN_W_PX := 48.0
const VALUE_MIN_W_PX := 40.0

var _request := Callable()
var _design_id := ""
var _section_ref := ""
var _result: Dictionary = {}
var _title: Label
var _note: Label
var _rows: VBoxContainer
var _duplicate: Button
var _edit_text: Button
var _dialog: SectionTextDialog
## name -> {"field": LineEdit, "error": Label, "expression": String}
var _fields := {}
var _sending := false
var _loads := 0
var _sources := {}  # parameter name -> {ref, typical, note} (T-268)


func _init() -> void:
	name = "SectionParameterForm"
	add_theme_constant_override(&"separation", 4)
	_title = Label.new()
	_title.name = "Title"
	_title.theme_type_variation = &"PanelTitle"
	_title.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_title)
	_note = Label.new()
	_note.name = "Note"
	_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_note.add_theme_color_override(&"font_color", CAPTION_COLOUR)
	add_child(_note)
	_rows = VBoxContainer.new()
	_rows.name = "Parameters"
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


## The caption of parameter `parameter`, or null: its tooltip names the source.
func caption(parameter: String) -> Label:
	var block := _rows.get_node_or_null("Parameter_%s" % parameter)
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
	_result = envelope.result if envelope != null and envelope.type == "res" else {}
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
		line_edit.text = old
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
	for child: Node in _rows.get_children():
		_rows.remove_child(child)
		child.free()
	if _result.is_empty():
		_title.text = tr("Section parameters")
		_note.text = tr("Choose a region to see its section's parameters.")
		_duplicate.visible = false
		_edit_text.disabled = true
		return
	var title := String(_result.get("title", ""))
	_title.text = title if not title.is_empty() else String(_result.get("name", ""))
	var read_only := is_read_only()
	_note.text = tr("A built-in section is read only: duplicate it to edit it.") if read_only else \
		tr("A change rewrites only its own line of the file.")
	_duplicate.visible = read_only
	_edit_text.disabled = false
	_edit_text.text = tr("View as text…") if read_only else tr("Edit as text…")
	for parameter: Dictionary in _result.get("parameters", []):
		_add_row(parameter, read_only)


func _add_row(parameter: Dictionary, read_only: bool) -> void:
	var parameter_name := String(parameter.get("name", ""))
	var block := VBoxContainer.new()
	block.name = "Parameter_%s" % parameter_name
	var row := HBoxContainer.new()
	row.name = "Row"
	var label := Label.new()
	label.name = "Caption"
	label.text = parameter_name
	# T-268 (F376): the caption, the field and the value each give way to the Inspector's width, cut with an ellipsis
	label.custom_minimum_size = Vector2(CAPTION_MIN_W_PX, 0.0)
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	label.clip_text = true
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	var source: Dictionary = _sources.get(parameter_name, {}) if _sources.get(parameter_name) is Dictionary else {}
	var tip := SourceText.tooltip(source)
	label.tooltip_text = parameter_name if tip.is_empty() else "\n".join(PackedStringArray([parameter_name, tip]))
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	row.add_child(label)
	# T-268: the small tag of a typical value, as the section regions panel shows it
	if bool(source.get("typical", false)):
		row.add_child(SourceText.tag("Typical", tr("typical"), label.tooltip_text))
	var line_edit := LineEdit.new()
	line_edit.name = "Expression"
	line_edit.text = String(parameter.get("expression", ""))
	line_edit.editable = not read_only
	line_edit.custom_minimum_size = Vector2(FIELD_MIN_W_PX, 0.0)
	line_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	line_edit.tooltip_text = tr("The expression as the file holds it: a number with its unit, or a formula of the parameters above.")
	row.add_child(line_edit)
	var value := Label.new()
	value.name = "Value"
	value.text = value_text(float(parameter.get("value", 0.0)), String(parameter.get("unit", "")))
	value.tooltip_text = value.text
	value.mouse_filter = Control.MOUSE_FILTER_PASS
	value.custom_minimum_size = Vector2(VALUE_MIN_W_PX, 0.0)
	value.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	value.size_flags_stretch_ratio = 0.7
	value.clip_text = true
	value.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	value.add_theme_color_override(&"font_color", CAPTION_COLOUR)
	row.add_child(value)
	block.add_child(row)
	var error := Label.new()
	error.name = "Error"
	error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	error.add_theme_color_override(&"font_color", ERROR_COLOUR)
	error.visible = false
	block.add_child(error)
	_rows.add_child(block)
	_fields[parameter_name] = {"field": line_edit, "error": error, "expression": line_edit.text}
	line_edit.text_submitted.connect(func(text: String) -> void: commit(parameter_name, text))
	line_edit.focus_exited.connect(func() -> void:
		if line_edit.is_inside_tree():
			commit(parameter_name, line_edit.text))


## The value of a parameter as the form shows it: "= 3.5 m", "= 0.04".
static func value_text(value: float, unit: String) -> String:
	var shown := Fmt.number(value, 3)
	if unit == "m^2":
		return "= %s m²" % shown
	return "= %s %s" % [shown, unit] if not unit.is_empty() else "= %s" % shown

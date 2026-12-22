class_name StructureEditForm
extends VBoxContainer
## The edit of one placed structure in the Inspector (T-257 contract 2): its family, its range (start and end station, snapped to the
## whole metre as placing is) and its parameters ([StructureParameterForm]). Every valid change emits [signal edited], which the
## [StructureEditor] shows as the live ghost; Apply emits [signal applied], which it sends as one `structure.set`, one history entry.
## Cancel emits [signal cancelled]. The form sends nothing itself.

## The range or a parameter changed: `parameters` are the values that differ from the family's.
signal edited(s_from: float, s_to: float, parameters: Dictionary)
signal applied(s_from: float, s_to: float, parameters: Dictionary)
signal cancelled

const FIELD_W := 96.0
const ERROR_COLOUR := Color(0.7059, 0.1373, 0.0941)

var _structure_id := ""
var _family: Label
var _from: NumberField
var _to: NumberField
var _parameters: StructureParameterForm
var _apply: Button
var _error: Label


func _init() -> void:
	name = "StructureEditForm"
	add_theme_constant_override(&"separation", 4)
	_family = Label.new()
	_family.name = "Family"
	_family.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_family)
	_from = _station_row("From", tr("Start"), tr("The station the structure starts at, snapped to the whole metre."))
	_to = _station_row("To", tr("End"), tr("The station the structure ends at, snapped to the whole metre."))
	_parameters = StructureParameterForm.new()
	_parameters.changed.connect(_emit_edited)
	add_child(_parameters)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.add_theme_color_override(&"font_color", ERROR_COLOUR)
	_error.visible = false
	add_child(_error)
	var actions := HBoxContainer.new()
	actions.name = "Actions"
	_apply = Button.new()
	_apply.name = "Apply"
	_apply.text = tr("Apply")
	_apply.tooltip_text = tr("Change the structure to this range and these parameters. Undo brings the old ones back.")
	_apply.pressed.connect(func() -> void: applied.emit(s_from(), s_to(), _parameters.overrides()))
	actions.add_child(_apply)
	var cancel := Button.new()
	cancel.name = "Cancel"
	cancel.text = tr("Cancel")
	cancel.tooltip_text = tr("Leave the structure as it is.")
	cancel.pressed.connect(func() -> void: cancelled.emit())
	actions.add_child(cancel)
	add_child(actions)


## Shows the structure `row` (a row of `structure.list`) of the family `family` (its entry in `structure.list`'s families).
func show_structure(row: Dictionary, family: Dictionary) -> void:
	_structure_id = String(row.get("id", ""))
	_family.text = tr("Family: %s") % String(row.get("family_name", family.get("name", "")))
	_from.set_value(float(row.get("s_from", 0.0)))
	_to.set_value(float(row.get("s_to", 0.0)))
	_parameters.show_specs(family.get("specs", []) as Array, row.get("parameters", {}) as Dictionary)
	show_error("")


func structure_id() -> String:
	return _structure_id


func s_from() -> float:
	return StructureTool.snap(_from.value())


func s_to() -> float:
	return StructureTool.snap(_to.value())


func parameters() -> StructureParameterForm:
	return _parameters


func from_field() -> NumberField:
	return _from


func to_field() -> NumberField:
	return _to


func apply_button() -> Button:
	return _apply


func show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func error_text() -> String:
	return _error.text if _error.visible else ""


func _station_row(key: String, caption: String, tip: String) -> NumberField:
	var row := HBoxContainer.new()
	row.name = key
	var label := Label.new()
	label.text = caption
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(label)
	var field := NumberField.new()
	field.name = "Station"
	field.custom_minimum_size = Vector2(FIELD_W, 0.0)
	field.tooltip_text = tip
	field.value_edited.connect(func(_value: float) -> void: _emit_edited())
	field.text_submitted.connect(func(_text: String) -> void: field.set_value(StructureTool.snap(field.value())))
	row.add_child(field)
	var unit := Label.new()
	unit.text = tr("m")
	unit.custom_minimum_size = Vector2(16.0, 0.0)
	row.add_child(unit)
	add_child(row)
	return field


func _emit_edited() -> void:
	edited.emit(s_from(), s_to(), _parameters.overrides())

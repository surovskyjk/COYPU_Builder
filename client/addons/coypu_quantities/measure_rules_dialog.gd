class_name MeasureRulesDialog
extends ConfirmationDialog
## Measuring rules… (T-322, contract 6): two questions, from which ground a fill is measured and whether a ballast bed holds its
## sleepers' space, each with a drawing of the answer chosen and the volume the project has by either answer. The answers are the project
## settings `measure.fill_from` and `measure.ballast_sleepers`; **Apply** stores the changed ones as one undoable command, and the
## quantities are then out of date until they are computed again. Both volumes are the backend's, of the newest quantities.

## A changed rule was stored.
signal stored()

const SIZE := Vector2i(600, 0)
const DRAWING := Vector2(188.0, 96.0)
## The width the wrapped texts beside a drawing have at least, so that the window's height is right before its first layout.
const TEXT_W := 360.0
const ANSWER_W := 230.0

var _session: QuantitiesSession
var _boxes := {}  # value -> CheckBox
var _amounts := {}  # value -> Label
var _drawings := {}  # rule -> MeasureRuleDrawing
var _note := Label.new()
var _beds := Label.new()
var _source := Label.new()
var _held := {}  # rule -> the project's value
var _busy := false


func _init() -> void:
	name = "MeasureRulesDialog"
	title = tr("Measuring rules")
	ok_button_text = tr("Apply")
	dialog_hide_on_ok = false
	exclusive = false
	visible = false
	_build()


func _ready() -> void:
	get_ok_button().pressed.connect(func() -> void: apply())


func setup(session: QuantitiesSession) -> void:
	_session = session


func box(value: String) -> CheckBox:
	return _boxes.get(value)


func amount_label(value: String) -> Label:
	return _amounts.get(value)


func drawing(rule: String) -> MeasureRuleDrawing:
	return _drawings.get(rule)


## That the turnouts' beds keep their bearers' space.
func beds_label() -> Label:
	return _beds


## Whose volume the sleepers have in this project.
func source_label() -> Label:
	return _source


func note_label() -> Label:
	return _note


## The answer ticked for `rule`.
func chosen(rule: String) -> String:
	for value: String in MeasureRules.VALUES[rule]:
		if (_boxes[value] as CheckBox).button_pressed:
			return value
	return MeasureRules.VALUES[rule][0]


## Coroutine. Opens with the project's rules and both volumes.
func open() -> void:
	await refresh()
	popup_centered(SIZE)


## Coroutine. Reads the project's settings and the newest quantities.
func refresh() -> void:
	var reply: IpcEnvelope = await _session.send("quantities.get", {})
	var answer: Dictionary = reply.result if reply != null and reply.type == "res" else {}
	var values: Dictionary = answer.get("project_rules", {})
	for rule: String in MeasureRules.VALUES:
		var held := String(values.get(rule, MeasureRules.VALUES[rule][0]))
		_held[rule] = held
		(_boxes[held] as CheckBox).set_pressed_no_signal(true)
		for value: String in MeasureRules.VALUES[rule]:
			if value != held:
				(_boxes[value] as CheckBox).set_pressed_no_signal(false)
		(_drawings[rule] as MeasureRuleDrawing).show_value(held)
	_show_amounts(answer)


## Coroutine. Stores each changed answer and closes; a refusal stays in the dialog. Returns whether all were stored.
func apply() -> bool:
	if _busy:
		return false
	var changed := {}
	var params := {}
	for rule: String in MeasureRules.VALUES:
		var value := chosen(rule)
		if value == _held.get(rule):
			continue
		changed[rule] = value
		var sent: Variant = null if value == MeasureRules.VALUES[rule][0] else value
		if params.is_empty():
			params = {"key": MeasureRules.SETTINGS[rule], "value": sent}
		else:
			params["also"] = {MeasureRules.SETTINGS[rule]: sent}
	if not changed.is_empty():
		_busy = true
		var envelope: IpcEnvelope = await _session.send("project.set_setting", params)
		_busy = false
		if envelope == null or envelope.type != "res":
			_show_note(tr("No answer from the calculation service.") if envelope == null else Messages.of_error(envelope.error), true)
			return false
		_held.merge(changed, true)
	hide()
	if not changed.is_empty():
		stored.emit()
	return true


func _show_amounts(answer: Dictionary) -> void:
	var found := {}
	for item: Variant in answer.get("rule_totals", []):
		found[String((item as Dictionary).get("basis", ""))] = float((item as Dictionary).get("value", 0.0))
	for value: String in _amounts:
		(_amounts[value] as Label).text = tr("%s m³") % QuantitiesSession.quantity_text(found[value], "volume") if found.has(value) else "–"
	_beds.text = MeasureRules.junction_beds_text(answer)
	_beds.visible = not _beds.text.is_empty()
	var sources := PackedStringArray()
	for source: Variant in answer.get("sleepers", []):
		sources.append(MeasureRules.sleeper_text(String(source)))
	_source.text = tr("In this project %s.") % "; ".join(sources)
	_source.visible = not sources.is_empty()
	if answer.get("history_position") == null:
		_show_note(tr("Compute the quantities to see what this project gives either way."))
	elif bool(answer.get("stale", false)):
		_show_note(tr("The volumes are those of the last computation, which is out of date."))
	else:
		_show_note(tr("The volumes are those of the last computation: every fill, and every ballast bed, of the project together."))


func _show_note(text: String, problem := false) -> void:
	ThemeText.say(_note, text)
	_note.theme_type_variation = &"ErrorLabel" if problem else &"MutedLabel"


func _build() -> void:
	var margin := MarginContainer.new()
	margin.name = "Margin"
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, 12)
	add_child(margin)
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 14)
	margin.add_child(column)
	_question(column, MeasureRules.FILL_FROM, tr("From which ground is a fill measured?"),
		{MeasureRules.ORIGINAL: tr("From the original ground"), MeasureRules.STRIPPED: tr("From the ground after the topsoil is taken off")},
		tr("The topsoil is taken off before the fill is laid, so the material needed reaches down to the stripped ground."))
	_question(column, MeasureRules.BALLAST, tr("Does the ballast include the space of the sleepers?"),
		{MeasureRules.INCLUDED: tr("Yes, the whole bed"), MeasureRules.DEDUCTED: tr("No, only the ballast itself")},
		tr("Only the part of a sleeper that lies in the bed is taken off. Its volume is the one the section gives, else that of its mass, else the drawn body's."))
	for label: Label in [_source, _beds]:
		label.name = "SleeperSource" if label == _source else "JunctionBeds"
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		label.custom_minimum_size.x = TEXT_W
		label.visible = false
		(_drawings[MeasureRules.BALLAST] as Control).get_parent().get_node(^"Texts").add_child(label)
	_source.theme_type_variation = &"MutedLabel"
	_note.name = "Note"
	_note.visible = false
	_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_note.custom_minimum_size.x = TEXT_W + DRAWING.x
	column.add_child(_note)


func _question(column: VBoxContainer, rule: String, question: String, answers: Dictionary, hint: String) -> void:
	var block := HBoxContainer.new()
	block.name = "Rule_" + rule
	block.add_theme_constant_override(&"separation", 14)
	column.add_child(block)
	var drawn := MeasureRuleDrawing.new(rule)
	drawn.name = "Drawing"
	drawn.custom_minimum_size = DRAWING
	drawn.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	block.add_child(drawn)
	_drawings[rule] = drawn
	var texts := VBoxContainer.new()
	texts.name = "Texts"
	texts.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	texts.custom_minimum_size.x = TEXT_W
	texts.add_theme_constant_override(&"separation", 4)
	block.add_child(texts)
	var title_label := Label.new()
	title_label.name = "Question"
	title_label.text = question
	title_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	title_label.custom_minimum_size.x = TEXT_W
	title_label.theme_type_variation = &"PanelTitle"
	texts.add_child(title_label)
	var group := ButtonGroup.new()
	for value: String in answers:
		var row := HBoxContainer.new()
		row.name = "Row_" + value
		texts.add_child(row)
		var answer := CheckBox.new()
		answer.name = "Answer"
		answer.text = String(answers[value])
		answer.button_group = group
		answer.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		answer.custom_minimum_size.x = ANSWER_W
		answer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		answer.toggled.connect(func(on: bool) -> void:
			if on:
				drawn.show_value(value))
		row.add_child(answer)
		_boxes[value] = answer
		var amount := Label.new()
		amount.name = "Amount"
		amount.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		amount.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		row.add_child(amount)
		_amounts[value] = amount
	var hint_label := Label.new()
	hint_label.name = "Hint"
	hint_label.text = hint
	hint_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint_label.custom_minimum_size.x = TEXT_W
	hint_label.theme_type_variation = &"MutedLabel"
	texts.add_child(hint_label)

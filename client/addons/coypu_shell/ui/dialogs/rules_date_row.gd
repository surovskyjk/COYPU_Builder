class_name RulesDateRow
extends VBoxContainer
## The date for rules in the settings (T-289, F411): the day the checks read the rule packs' limits at, kept in the project
## (`rules.date`), with a sentence that says what it does. An empty field reads today's date. The values and the refusals are the
## backend's, through the [ChecksSession].

var _checks: ChecksSession
var _field := LineEdit.new()
var _set_button := Button.new()
var _today := Button.new()
var _hint := Label.new()
var _refusal := Label.new()


func _init() -> void:
	name = "RulesDate"
	add_theme_constant_override(&"separation", 8)
	var heading := Label.new()
	heading.text = tr("Rules (this project)")
	heading.theme_type_variation = &"PanelTitle"
	add_child(heading)
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 8)
	add_child(row)
	var caption := Label.new()
	caption.text = tr("Date for rules")
	row.add_child(caption)
	_field.name = "Date"
	_field.placeholder_text = tr("YYYY-MM-DD, or empty for today")
	_field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_field.keep_editing_on_text_submit = true
	_field.text_submitted.connect(func(_text: String) -> void: commit())
	row.add_child(_field)
	_set_button.name = "Set"
	_set_button.text = tr("Set")
	_set_button.tooltip_text = tr("Keeps the date with the project and checks again. Ctrl+Z takes it back.")
	_set_button.pressed.connect(commit)
	row.add_child(_set_button)
	_today.name = "Today"
	_today.text = tr("Use today")
	_today.tooltip_text = tr("Empties the field: the checks read the limits valid today")
	_today.pressed.connect(func() -> void:
		_field.text = ""
		commit())
	row.add_child(_today)
	for label: Label in [_refusal, _hint]:
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		label.custom_minimum_size = Vector2(520.0, 0.0)
		add_child(label)
	_refusal.name = "Refusal"
	_refusal.theme_type_variation = &"ErrorLabel"
	_refusal.visible = false
	_hint.name = "Hint"
	_hint.theme_type_variation = &"HintLabel"
	_hint.text = tr("The checks use the limits that are valid on this date. Some limits of a rule pack change on a given day: set a later date to check a design against the rules it will be built under. Leave the field empty to use today's date.")


func bind(checks: ChecksSession) -> void:
	_checks = checks
	_checks.packs_changed.connect(_show_date)
	_show_date()


func field() -> LineEdit:
	return _field


func set_button() -> Button:
	return _set_button


func today_button() -> Button:
	return _today


func hint_text() -> String:
	return _hint.text


## Why the backend refused the typed date, or "".
func refusal_text() -> String:
	return _refusal.text


## Coroutine. Reads the project's date again: an undo or another client may have changed it.
func refresh() -> void:
	_say("")
	_field.release_focus()
	if _checks != null:
		await _checks.refresh_packs()
	_show_date()


## Coroutine. Sends the typed date; a refused one stays in the field with its sentence under it.
func commit() -> void:
	if _checks == null:
		return
	var envelope := await _checks.set_rules_date(_field.text.strip_edges())
	if envelope != null and envelope.type != "res":
		_say(Messages.of_error(envelope.error))
		return
	_say("")
	_field.text = _checks.rules_date()


func _say(sentence: String) -> void:
	_refusal.text = sentence
	_refusal.visible = not sentence.is_empty()


func _show_date() -> void:
	var open := not String(Session.project_state().get("project_id", "")).is_empty()
	_field.editable = open
	_set_button.disabled = not open
	_today.disabled = not open
	if not _field.has_focus():
		_field.text = _checks.rules_date() if _checks != null and open else ""

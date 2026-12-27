class_name ChangeAlongDialog
extends ConfirmationDialog
## *Change from here to there* (T-321, contract 3): where a parameter starts to change (the shared cursor), from what to what, over how
## many metres, and after how many metres it changes back. A graph and a sentence show the table it will write ([ChangeAlong]); OK sends it
## as one change. A refusal keeps the dialog open and shows its sentence.
##
## OK sends no table but the change to make ([method change]): the region applies it to the table it holds then. *Value before* is what the
## parameter has at the start, read again when the start moves, until the user types another.

const WIDTH_PX := 400
const OVER_M := 10.0
const STAY_M := 30.0
const CAPTION_W := 96.0

var _submit := Callable()  # (op: Callable) -> IpcEnvelope, a coroutine; `op` as [member ProfileEditor.submit] takes it
var _value_at := Callable()  # (station: float) -> String, a coroutine: the value the parameter has there, as an expression; "" not known
var _from_typed := false
var _reading := 0
var _points: Array = []
var _from_m := 0.0
var _to_m := 0.0
var _unit := ""
var _sending := false
var _heading: Label
var _start: StationField
var _from: LineEdit
var _to: LineEdit
var _over: NumberField
var _back: CheckBox
var _stay: NumberField
var _until: StationField
var _until_wrong := false  # the station typed there lies before the new value is reached
var _until_typed := false  # it was typed, and no length after it
var _graph := ProfileGraph.new()
var _sentence: Label
var _error: Label


func _init() -> void:
	name = "ChangeAlongDialog"
	title = tr("Change along the track")
	ok_button_text = tr("Change", "the button that changes a value")
	cancel_button_text = tr("Cancel")
	dialog_hide_on_ok = false
	min_size = Vector2i(WIDTH_PX, 0)
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 8)
	add_child(column)
	_heading = _wrapped("Heading")
	_heading.theme_type_variation = &"PanelTitle"
	column.add_child(_heading)
	_start = StationField.new()
	_start.name = "Start"
	_start.tooltip_text = tr("Where the change begins: the shared cursor's station.")
	column.add_child(_row(tr("Starts at"), _start))
	_from = LineEdit.new()
	_from.name = "From"
	_from.tooltip_text = tr("The value before the change.")
	column.add_child(_row(tr("Value before"), _from))
	_to = LineEdit.new()
	_to.name = "To"
	_to.placeholder_text = tr("1.75 m, or +5 cm, or -5 cm")
	_to.tooltip_text = tr("The new value, with its unit, such as 1.75 m. With a plus or a minus sign it is the difference to the value before: +5 cm, -5 cm or +5 %. A value below zero has an equals sign before it: = -5 cm.")
	column.add_child(_row(tr("New value"), _to))
	_over = _metres("Over", OVER_M, tr("The length over which the value runs from one to the other."))
	column.add_child(_row(tr("Over"), _over, tr("m")))
	_back = CheckBox.new()
	_back.name = "Back"
	_back.text = tr("Back again after")
	_back.button_pressed = true
	_back.tooltip_text = tr("The value changes back over the same length. Off: it stays up to that length before the next point of the table, then runs to that point's value; without a later point it stays to the region's end.")
	_stay = _metres("Stay", STAY_M, tr("How long the new value stands before it changes back."))
	_until = StationField.new()
	_until.name = "Until"
	_until.custom_minimum_size = Vector2(104.0, 0.0)
	_until.tooltip_text = tr("The station where the value starts to change back.")
	var back := HBoxContainer.new()
	back.name = "BackRow"
	back.add_child(_back)
	_stay.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	back.add_child(_stay)
	back.add_child(_label(tr("m, at")))
	_until.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	back.add_child(_until)
	column.add_child(back)
	column.add_child(_graph)
	_graph.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_sentence = _wrapped("Sentence")
	column.add_child(_sentence)
	_error = _wrapped("Error")
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	column.add_child(_error)
	_from.text_changed.connect(func(_text: String) -> void: _from_typed = true)
	for edit: LineEdit in [_from, _to, _start, _over, _stay, _until]:
		edit.text_changed.connect(func(_text: String) -> void: _error.visible = false)
	for edit: LineEdit in [_from, _to]:
		edit.text_changed.connect(func(_text: String) -> void: _refresh())
		register_text_enter(edit)
	_start.value_edited.connect(func(_station: float) -> void: _read_from())
	for number: NumberField in [_start, _over]:
		number.text_changed.connect(func(_text: String) -> void: _follow_way_back())
	_stay.text_changed.connect(func(_text: String) -> void: _follow_stay())
	_until.text_changed.connect(_on_until_typed)
	_back.toggled.connect(func(_on: bool) -> void: _refresh())
	confirmed.connect(accept)


func _metres(node_name: String, value: float, tip: String) -> NumberField:
	var field := NumberField.new()
	field.name = node_name
	field.minimum = 0.0
	field.minimum_exclusive = true
	field.set_value(value)
	field.tooltip_text = tip
	return field


func _label(text: String) -> Label:
	var label := Label.new()
	label.text = text
	return label


func _wrapped(node_name: String) -> Label:
	var label := Label.new()
	label.name = node_name
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size.x = WIDTH_PX - 32
	return label


func _row(caption: String, field: Control, unit: String = "") -> Control:
	var row := HBoxContainer.new()
	var label := _label(caption)
	label.custom_minimum_size = Vector2(CAPTION_W, 0.0)
	row.add_child(label)
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(field)
	if not unit.is_empty():
		row.add_child(_label(unit))
	return row


func field(node_name: String) -> Control:
	return find_child(node_name, true, false) as Control


func sentence_text() -> String:
	return _sentence.text


func error_text() -> String:
	return _error.text if _error.visible else ""


func graph() -> ProfileGraph:
	return _graph


## Shows the dialog for `parameter` with the table `points` it has now in the region from `from_m` to `to_m`; the change starts at
## `start`. `value_at` gives the value the parameter has at a station; `submit` applies a change to the region's table and sends it.
func open(parameter: String, points: Array, unit: String, from_m: float, to_m: float, start: float, curves: Array, value_at: Callable,
		submit: Callable) -> void:
	_submit = submit
	_value_at = value_at
	_points = points.duplicate(true)
	_unit = unit
	_from_m = from_m
	_to_m = to_m
	var parameter_title := SectionParameterGroups.title_of(parameter)
	_heading.text = parameter_title if parameter_title == parameter else tr("%s (%s)", "a parameter: its plain name and its name in the file") % [parameter_title, parameter]
	_error.visible = false
	for number: StationField in [_start, _until]:
		number.minimum = from_m
		number.maximum = to_m
	_start.set_value(clampf(roundf(start) if not is_nan(start) else from_m, from_m, to_m))
	_from_typed = false
	_from.text = ""
	_to.text = ""
	_graph.set_curves(curves)
	_graph.set_cursor(NAN)
	_follow_stay()
	popup_centered(Vector2i(WIDTH_PX, 0))
	_to.grab_focus()
	await _read_from()


## Coroutine. The value the parameter has at the start, unless the user typed one. Of two reads the later start wins.
func _read_from() -> void:
	if _from_typed or not _value_at.is_valid():
		return
	_reading += 1
	var asked := _reading
	_refresh()
	var said: String = await _value_at.call(_start.value())
	if not is_instance_valid(self) or asked != _reading:
		return
	_reading = 0
	if not _from_typed:
		_from.text = SectionValues.shown(said)
	_refresh()


## The region changed while the dialog is open: what it shows is built on the table `points` it has now, and on its value at the start.
func set_points(points: Array) -> void:
	_error.visible = false  # what was refused was refused for the table before
	_points = points.duplicate(true)
	_read_from()
	_refresh()


## The change the fields give ([ChangeAlong]), or empty while one of them does not hold.
func change() -> Dictionary:
	if not _start.is_valid() or not _over.is_valid() or _back.button_pressed and (not _stay.is_valid() or not _until_fits()):
		return {}
	return {"start": _start.value(), "from": _from.text, "auto": not _from_typed, "to": _to.text, "over": _over.value(),
		"stay": _stay.value() if _back.button_pressed else NAN, "end": _to_m, "unit": _unit}


## Whether the station typed for the way back is one the new value is reached before. A length that ends past the region is said instead.
func _until_fits() -> bool:
	return not _until_wrong and (_until.is_valid() or not _until_typed)


## The table the fields give on the region's present one, or empty.
func table() -> Array:
	var now := change()
	return ChangeAlong.built(_points, now)["points"] if not now.is_empty() else []


## The start or the length moved: a station typed for the way back stays where it is, else the length before it does.
func _follow_way_back() -> void:
	if _until_typed:
		_on_until_typed("")
	else:
		_follow_stay()


func _follow_stay() -> void:
	_until_wrong = false
	_until_typed = false
	if _start.is_valid() and _over.is_valid() and _stay.is_valid():
		_until.set_value(_start.value() + _over.value() + _stay.value())
	_refresh()


func _on_until_typed(_text: String) -> void:
	_until_typed = true
	_until_wrong = true
	if _until.is_valid() and _start.is_valid() and _over.is_valid():
		var stay := _until.value() - _start.value() - _over.value()
		_until_wrong = stay <= 0.0
		if not _until_wrong:
			_stay.set_value(stay)
	_refresh()


func _refresh() -> void:
	_stay.editable = _back.button_pressed
	_until.editable = _back.button_pressed
	var now := change()
	var made := ChangeAlong.built(_points, now) if not now.is_empty() else {}
	var points: Array = made.get("points", [])
	get_ok_button().disabled = points.is_empty() or _sending or _reading > 0
	var pairs := SectionValues.numbers(points if not points.is_empty() else _points)
	_graph.modulate.a = 1.0 if not points.is_empty() and not pairs.is_empty() else 0.4
	_graph.show_profile(pairs, _from_m, _to_m, _from.text, _unit)
	if _reading > 0:
		_sentence.text = tr("Reading the value at the start…")
	elif now.is_empty():
		var beyond := _until_typed and _back.button_pressed and Fmt.parse_station(_until.text) > _to_m
		_sentence.text = tr("The region ends at %s: type a station up to there, or untick “Back again after”.") % Fmt.station(_to_m) if beyond else \
			tr("The value changes back only after the new one is reached: type a later station, or a length above 0.") if _until_typed and _back.button_pressed \
			and _start.is_valid() and _over.is_valid() else tr("Check the fields: a station must lie in the region and a length must be above 0.")
	elif points.is_empty():
		_sentence.text = String(made["error"])
	else:
		_sentence.text = ChangeAlong.sentence(_points, now, made)


## Coroutine. Sends the change; a refusal stays in the dialog.
func accept() -> void:
	var now := change()
	if table().is_empty() or _sending or _reading > 0 or not _submit.is_valid():
		return
	_sending = true
	get_ok_button().disabled = true
	var envelope: IpcEnvelope = await _submit.call(func(points: Array) -> Variant:
		var made := ChangeAlong.built(points, now)
		return made["points"] if not (made["points"] as Array).is_empty() else String(made["error"]))
	if not is_instance_valid(self):
		return
	_sending = false
	get_ok_button().disabled = false
	if envelope == null or envelope.type == "res":
		hide()
		return
	_error.text = SectionParameterForm.refusal_text(envelope.error)
	_error.visible = true

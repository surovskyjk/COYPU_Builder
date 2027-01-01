class_name DesignInspectorSection
extends VBoxContainer
## The numeric fields of a design's PI or VPI in the Inspector (T-174, contract item 6). A PI shows its E and N, R, the entry and
## exit transitions with their lengths, and the cant of its curve with the shapes of its ramps. A VPI shows its station, height
## and vertical radius. Each field commits one `design.edit` on Enter or on focus-out, and a choice commits when it is picked. A
## field whose value is the backend's own is not sent. A refusal shows its sentence under the field and puts the old value back.
## The end PIs cannot be deleted: their Delete is disabled and its tooltip says why.
##
## The rows are made anew after every change of the design. What the user types in a field at that moment goes on in the new one (F611).
##
## The owner binds [method bind] to a Callable `(edit: Dictionary) -> IpcEnvelope`, a coroutine that sends one `design.edit`.

signal keep_chainage_toggled(on: bool)

const TRANSITION_KINDS: Array[String] = ["none", "clothoid", "cubic_parabola", "bloss"]
const SHAPES: Array[String] = ["", "linear", "bloss"]
const CAPTION_WIDTH_PX := 120.0
const FIELD_WIDTH_PX := PropertyRow.WIDE_PX
## The room a picker's arrow takes beside its longest item (T-199 item 3).
const CHOICE_ARROW_PX := 40.0
## The widest the section may be: the caption column, the field and the row's separation, under the narrowest Inspector (T-174 round 3).
const MAX_WIDTH_PX := 240.0

var _commit := Callable()
var _session: DesignSession
var _kind := &""
var _index := -1
var _heading: Label
var _rows: VBoxContainer
var _fields := {}
var _errors := {}
var _choices := {}
var _delete: Button
var _keep: CheckBox
var _rebuilding := false
var _built: Array = []  # the design, the kind and the index the rows are of


func _ready() -> void:
	name = "DesignSection"
	_heading = Label.new()
	_heading.name = "Heading"
	_heading.theme_type_variation = &"PanelTitle"
	add_child(_heading)
	_rows = VBoxContainer.new()
	_rows.name = "Rows"
	add_child(_rows)
	_keep = CheckBox.new()
	_keep.name = "KeepChainage"
	_keep.text = tr("Keep the downstream chainage")
	_keep.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_keep.toggled.connect(_on_keep_toggled)
	add_child(_keep)
	_delete = Button.new()
	_delete.name = "DeletePI"
	_delete.text = tr("Delete PI")
	_delete.pressed.connect(_on_delete_pressed)
	add_child(_delete)
	visible = false


func bind(commit: Callable) -> void:
	_commit = commit


## Shows the PI at `index` of `session`, from the backend's values.
func show_pi(session: DesignSession, index: int) -> void:
	_session = session
	_kind = &"pi"
	_index = index
	_build()


## Shows the VPI at `index` of `session`.
func show_vpi(session: DesignSession, index: int) -> void:
	_session = session
	_kind = &"vpi"
	_index = index
	_build()


func clear() -> void:
	_kind = &""
	_index = -1
	_session = null
	_build()


## Rebuilds the values from `session` (after a change the backend made).
func refresh(session: DesignSession) -> void:
	_session = session
	if _kind != &"":
		_build()


func kind() -> StringName:
	return _kind


func index() -> int:
	return _index


func field(key: String) -> NumberField:
	return _fields.get(key) as NumberField


func error_text(key: String) -> String:
	var label := _errors.get(key) as Label
	return label.text if label != null else ""


func choice(key: String) -> OptionButton:
	return _choices.get(key) as OptionButton


func delete_button() -> Button:
	return _delete


func keep_chainage() -> bool:
	return _keep.button_pressed


func set_keep_chainage(on: bool) -> void:
	_keep.set_pressed_no_signal(on)


## The edit a number field sends for `key` with `value` (null clears a radius). Pure: the tests read what each field sends.
static func number_edit(kind: StringName, index: int, key: String, value: Variant, session: DesignSession) -> Dictionary:
	if kind == &"vpi":
		var vpi := session.vpi(index)
		match key:
			"station":
				return {"kind": "move_vpi", "index": index, "station": value, "height": vpi.get("height")}
			"height":
				return {"kind": "move_vpi", "index": index, "station": vpi.get("station"), "height": value}
			"vradius":
				return {"kind": "set_vertical_radius", "index": index, "radius": value}
		return {}
	var pi := session.pi(index)
	match key:
		"e":
			return {"kind": "move_pi", "index": index, "e": value, "n": pi.get("n")}
		"n":
			return {"kind": "move_pi", "index": index, "e": pi.get("e"), "n": value}
		"radius":
			return {"kind": "set_radius", "index": index, "radius": value}
		"entry_length":
			return {"kind": "set_transition", "index": index, "entry": _transition(pi.get("entry"), "", value)}
		"exit_length":
			return {"kind": "set_transition", "index": index, "exit": _transition(pi.get("exit"), "", value)}
		"cant":
			var row := session.cant_of(index)
			return _cant_edit(index, value, row.get("ramp_in"), row.get("ramp_out"))
	return {}


## The edit a choice sends: a transition kind for `entry_kind` or `exit_kind`, or a ramp shape ("" follows the transition) for
## `ramp_in_shape` or `ramp_out_shape`.
static func choice_edit(key: String, value: String, index: int, session: DesignSession) -> Dictionary:
	var pi := session.pi(index)
	match key:
		"entry_kind":
			return {"kind": "set_transition", "index": index, "entry": _transition(pi.get("entry"), value, null)}
		"exit_kind":
			return {"kind": "set_transition", "index": index, "exit": _transition(pi.get("exit"), value, null)}
		"ramp_in_shape", "ramp_out_shape":
			var row := session.cant_of(index)
			var is_in := key == "ramp_in_shape"
			var ramp_in: Variant = _ramp_with_shape(row.get("ramp_in"), value) if is_in else row.get("ramp_in")
			var ramp_out: Variant = row.get("ramp_out") if is_in else _ramp_with_shape(row.get("ramp_out"), value)
			return _cant_edit(index, row.get("cant_mm", 0.0), ramp_in, ramp_out)
	return {}


## The transition of `current` with its kind replaced by `kind` ("" keeps it) and its length by `length` (null keeps it).
static func _transition(current: Variant, kind: String, length: Variant) -> Dictionary:
	var spec: Dictionary = current if current is Dictionary else {}
	var chosen := kind if not kind.is_empty() else String(spec.get("kind", "none"))
	var metres: Variant = length if length != null else spec.get("length", 0.0)
	return {"kind": chosen, "length": metres}


static func _cant_edit(index: int, cant_mm: Variant, ramp_in: Variant, ramp_out: Variant) -> Dictionary:
	return {"kind": "set_cant", "pi_index": index, "cant_mm": cant_mm, "ramp_in": ramp_in, "ramp_out": ramp_out}


## The ramp of `ramp` with its shape replaced by `shape` ("" follows the transition). A ramp with neither a length nor a shape is
## null, as the backend sends it.
static func _ramp_with_shape(ramp: Variant, shape: String) -> Variant:
	var spec: Dictionary = ramp if ramp is Dictionary else {}
	var length: Variant = spec.get("length")
	if length == null and shape.is_empty():
		return null
	return {"length": length, "shape": shape if not shape.is_empty() else null}


func _build() -> void:
	var wanted := [_session.design_id if _session != null else "", _kind, _index]
	var typing := NumberField.typing_in(_fields) if wanted == _built else {}
	_built = wanted
	_rebuilding = true
	for child in _rows.get_children():
		_rows.remove_child(child)
		child.free()
	_rebuilding = false
	_fields.clear()
	_errors.clear()
	_choices.clear()
	visible = _session != null and _index >= 0
	if not visible:
		return
	if _kind == &"vpi":
		_build_vpi()
	else:
		_build_pi()
	_delete.visible = _kind == &"pi"
	var end := _session.is_end_pi(_index)
	_delete.disabled = end
	_delete.tooltip_text = tr("The end PIs of an alignment cannot be deleted.") if end else ""
	_keep.set_pressed_no_signal(_session.keep_chainage_default)
	NumberField.go_on_in(_fields, typing)


func _build_pi() -> void:
	_heading.text = tr("PI %d") % _index
	var pi := _session.pi(_index)
	_add_number("e", tr("E"), float(pi.get("e", 0.0)), 3)
	_add_number("n", tr("N"), float(pi.get("n", 0.0)), 3)
	var radius: Variant = pi.get("radius")
	_add_number("radius", tr("Radius"), float(radius) if radius != null else 0.0, 3, radius == null, "m", "R")
	_add_choice("entry_kind", tr("Entry transition"), pi.get("entry"), TRANSITION_KINDS, "kind")
	_add_number("entry_length", tr("Entry length"), _length_of(pi.get("entry")), 3, false, "m", "L")
	_add_choice("exit_kind", tr("Exit transition"), pi.get("exit"), TRANSITION_KINDS, "kind")
	_add_number("exit_length", tr("Exit length"), _length_of(pi.get("exit")), 3, false, "m", "L")
	var row := _session.cant_of(_index)
	_add_number("cant", tr("Cant"), float(row.get("cant_mm", 0.0)), 1, false, "mm", "D")
	_add_choice("ramp_in_shape", tr("Entry ramp shape"), row.get("ramp_in"), SHAPES, "shape")
	_add_choice("ramp_out_shape", tr("Exit ramp shape"), row.get("ramp_out"), SHAPES, "shape")


func _build_vpi() -> void:
	_heading.text = tr("VPI %d") % _index
	var vpi := _session.vpi(_index)
	_add_number("station", tr("Station"), float(vpi.get("station", 0.0)), 3)
	_add_number("height", tr("Height"), float(vpi.get("height", 0.0)), 3, false, "m")
	var radius: Variant = vpi.get("radius")
	_add_number("vradius", tr("Vertical radius"), float(radius) if radius != null else 0.0, 3, radius == null, "m", "R")


func _add_number(key: String, caption: String, value: float, decimals: int, blank := false, unit := "", symbol := "") -> void:
	var row := HBoxContainer.new()
	row.name = "Row_" + key
	var label := Label.new()
	label.text = caption
	row.add_child(label)
	var edit: NumberField = StationField.new() if key == "station" else NumberField.new()
	edit.name = "Field"
	edit.display_decimals = decimals
	if blank:
		edit.set_blank()
	else:
		edit.set_value(value)
	edit.text_submitted.connect(func(_text: String) -> void: _commit_number(key))
	edit.focus_exited.connect(func() -> void: _commit_number(key))
	row.add_child(edit)
	PropertyRow.dress(row, label, edit, {"unit": unit, "symbol": symbol})
	_rows.add_child(row)
	_fields[key] = edit
	_errors[key] = _add_error_label(key)


## A choice row: the caption beside its picker. A translated item wider than the field stacks the row instead (the caption above, the
## picker at full width), so no item is clipped and the section keeps the Inspector's width (T-199 item 3).
func _add_choice(key: String, caption: String, current: Variant, options: Array[String], field_name: String) -> void:
	var label := Label.new()
	label.text = caption
	_fit_caption(label)
	var picker := OptionButton.new()
	picker.name = "Choice"
	picker.fit_to_longest_item = false
	picker.clip_text = true
	for option in options:
		picker.add_item(_choice_text(option))
	var stacked := _longest_choice_px(picker, options) > FIELD_WIDTH_PX
	var row: BoxContainer = VBoxContainer.new() if stacked else HBoxContainer.new()
	row.name = "Row_" + key
	row.add_child(label)
	if stacked:
		picker.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	picker.select(_choice_index(current, options, field_name))
	picker.item_selected.connect(func(item: int) -> void: _commit_choice(key, options[item]))
	row.add_child(picker)
	if not stacked:
		PropertyRow.dress(row, label, picker)
	_rows.add_child(row)
	_choices[key] = picker
	_errors[key] = _add_error_label(key)


## The width the longest translated item takes in the picker's font, with room for its arrow.
func _longest_choice_px(picker: OptionButton, options: Array[String]) -> float:
	var font := picker.get_theme_font(&"font")
	var font_size := picker.get_theme_font_size(&"font_size")
	var widest := 0.0
	for option in options:
		widest = maxf(widest, font.get_string_size(_choice_text(option), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x)
	return widest + CHOICE_ARROW_PX


## A caption keeps its column and wraps a longer text, so no row is wider than the caption column and the field: the section fits the
## Inspector of either preset (T-174 round 3).
func _fit_caption(label: Label) -> void:
	label.custom_minimum_size = Vector2(CAPTION_WIDTH_PX, 0.0)
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART


func _add_error_label(key: String) -> Label:
	var error := Label.new()
	error.name = "Error_" + key
	error.visible = false
	error.theme_type_variation = &"ErrorLabel"
	error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_rows.add_child(error)
	return error


func _length_of(spec: Variant) -> float:
	var dict: Dictionary = spec if spec is Dictionary else {}
	return float(dict.get("length", 0.0))


func _choice_index(current: Variant, options: Array[String], field_name: String) -> int:
	var dict: Dictionary = current if current is Dictionary else {}
	var value := String(dict.get(field_name, "none" if field_name == "kind" else ""))
	return maxi(options.find(value), 0)


static func _choice_text(option: String) -> String:
	match option:
		"none":
			return TranslationServer.translate("None", "transition")
		"clothoid":
			return TranslationServer.translate("Clothoid")
		"cubic_parabola":
			return TranslationServer.translate("Cubic parabola")
		"bloss":
			return TranslationServer.translate("Bloss")
		"linear":
			return TranslationServer.translate("Linear")
	return TranslationServer.translate("Follows the transition")


func _commit_number(key: String) -> void:
	if _rebuilding or _session == null or not _commit.is_valid():
		return
	var number := _fields.get(key) as NumberField
	if number == null:
		return
	var text := number.text.strip_edges()
	var value: Variant = null
	if text.is_empty():
		if key != "radius" and key != "vradius":
			return
	elif not number.is_valid():
		_show_error(key, tr("Enter a number."))
		return
	else:
		value = number.value()
	if _unchanged(key, value):
		return
	var edit := number_edit(_kind, _index, key, value, _session)
	if not edit.is_empty():
		await _send(key, edit)


func _commit_choice(key: String, option: String) -> void:
	if _rebuilding or _session == null or not _commit.is_valid():
		return
	var edit := choice_edit(key, option, _index, _session)
	if not edit.is_empty():
		await _send(key, edit)


## Whether `value` is the value the backend already holds for `key`, so that focus-out on an untouched field sends nothing.
func _unchanged(key: String, value: Variant) -> bool:
	var stored: Variant = _value_from_session(key)
	if value == null or stored == null:
		return value == stored
	return is_equal_approx(float(value), float(stored))


func _send(key: String, edit: Dictionary) -> void:
	_show_error(key, "")
	var envelope: IpcEnvelope = await _commit.call(edit)
	if envelope == null or envelope.type == "res":
		return
	_show_error(key, Messages.of_error(envelope.error) if envelope.error.has("message") else tr("The edit was refused."))
	_restore(key)


func _show_error(key: String, sentence: String) -> void:
	var error := _errors.get(key) as Label
	if error != null:
		ThemeText.say(error, sentence)


## Puts a field back to the backend's value after a refusal, so the old value is shown again.
func _restore(key: String) -> void:
	if _session == null:
		return
	var number := _fields.get(key) as NumberField
	if number == null:
		return
	var stored: Variant = _value_from_session(key)
	if stored == null:
		number.text = ""
	else:
		number.set_value(float(stored))


func _value_from_session(key: String) -> Variant:
	if _session == null:
		return null
	if _kind == &"vpi":
		var vpi := _session.vpi(_index)
		match key:
			"station", "height":
				return vpi.get(key)
			"vradius":
				return vpi.get("radius")
		return null
	var pi := _session.pi(_index)
	match key:
		"e", "n":
			return pi.get(key)
		"radius":
			return pi.get("radius")
		"entry_length":
			return _length_of(pi.get("entry"))
		"exit_length":
			return _length_of(pi.get("exit"))
		"cant":
			return _session.cant_of(_index).get("cant_mm")
	return null


func _on_keep_toggled(on: bool) -> void:
	keep_chainage_toggled.emit(on)


func _on_delete_pressed() -> void:
	if _session == null or _session.is_end_pi(_index) or not _commit.is_valid():
		return
	await _send("delete", {"kind": "delete_pi", "index": _index})

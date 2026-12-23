class_name LabelInspectorSection
extends VBoxContainer
## The Inspector's section of a place label (T-275): its two lines, its category, how far it is seen, its height above its place, its
## colour, its layer and Delete. Every edit sends one `label.set` with the whole label, the edited value replacing its own, so each is one
## undo step. The values shown are the backend's. A refusal shows its sentence under the section; a label whose design changed says so.
##
## The owner binds [method bind] to a Callable `(method, params) -> IpcEnvelope`.

const REFUSAL_COLOUR := Color(1.0, 0.45, 0.42)
const FLAG_COLOUR := Color(1.0, 0.62, 0.12)
const CAPTION_WIDTH_PX := 110.0
const MAX_CHARS := 80
const MAX_LAYER_CHARS := 100
const MAX_HEIGHT_M := 500.0

var _send := Callable()
var _entry: Dictionary = {}
var _heading := Label.new()
var _flags := Label.new()
var _rows := VBoxContainer.new()
var _message := Label.new()
var _controls := {}  # the label's field -> its control


func _init() -> void:
	name = "LabelSection"
	_heading.name = "Heading"
	_heading.theme_type_variation = &"PanelTitle"
	_flags.name = "Flags"
	_flags.add_theme_color_override(&"font_color", FLAG_COLOUR)
	_rows.name = "Rows"
	_message.name = "Message"
	_message.add_theme_color_override(&"font_color", REFUSAL_COLOUR)
	for label: Label in [_heading, _flags, _message]:
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	for child: Control in [_heading, _flags, _rows, _message]:
		add_child(child)


func bind(send: Callable) -> void:
	_send = send


func label_id() -> String:
	return String(_entry.get("id", ""))


## The control of the label's `field` ("text", "category", …) or of "delete", or null.
func control(field: String) -> Control:
	return _controls.get(field)


func message_text() -> String:
	return _message.text


## Shows `entry`, a `label.list` entry.
func show_label(entry: Dictionary) -> void:
	_entry = entry.duplicate(true)
	for child in _rows.get_children():
		child.queue_free()
	_controls.clear()
	_message.text = ""
	var label: Dictionary = _entry.get("label", {})
	_heading.text = String(label.get("text", ""))
	var sentences := PackedStringArray()
	for flag: Variant in _entry.get("flags", []):
		sentences.append(flag_sentence(String(flag)))
	_flags.text = "\n".join(sentences)
	_flags.visible = not sentences.is_empty()
	_add_line(tr("Text"), "text", String(label.get("text", "")), MAX_CHARS)
	_add_line(tr("Second line"), "detail", String(label.get("detail", "")), MAX_CHARS)
	_add_choice(tr("Category"), "category", LabelItem.STORED_CATEGORIES.map(LabelItem.category_name),
		LabelItem.STORED_CATEGORIES.find(String(label.get("category", LabelItem.PLACE))),
		func(index: int) -> Variant: return LabelItem.STORED_CATEGORIES[index])
	_add_choice(tr("Seen from"), "importance", importance_names(), int(label.get("importance", 2)) - 1,
		func(index: int) -> Variant: return index + 1)
	var height := NumberField.new()
	height.minimum = 0.0
	height.maximum = MAX_HEIGHT_M
	height.display_decimals = 1
	height.set_value(float(label.get("height_m", 0.0)))
	height.text_submitted.connect(func(_text: String) -> void:
		if height.is_valid():
			commit("height_m", height.value()))
	_field_row(tr("Height [m]"), "height_m", height, tr("How high the label's leader ends above its place."))
	_add_colour(label)
	_add_line(tr("Layer"), "layer", String(label.get("layer", "")), MAX_LAYER_CHARS)
	var anchor: Dictionary = label.get("anchor", {})
	if String(anchor.get("kind", "")) == "lrs":
		var on := Label.new()
		on.text = tr("At %s on its design, which it follows.") % Fmt.station(float(anchor.get("s", 0.0)))
		on.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		_rows.add_child(on)
	var delete := Button.new()
	delete.name = "Delete"
	delete.text = tr("Delete label")
	delete.pressed.connect(delete_label)
	_controls["delete"] = delete
	_rows.add_child(delete)


## The three distances, in the order of the importance 1 to 3.
static func importance_names() -> Array:
	return [
		TranslationServer.translate("Near only"), TranslationServer.translate("Middle distance"), TranslationServer.translate("Far away"),
	]


static func flag_sentence(key: String) -> String:
	match key:
		"placement.station_outside":
			return TranslationServer.translate("Its station is no longer on its design, so it stands at the design's end.")
		"placement.alignment_missing":
			return TranslationServer.translate("Its design was deleted, so the view does not show it.")
	return key


## Coroutine. Sends the label with `field` set to `value`.
func commit(field: String, value: Variant) -> IpcEnvelope:
	var label := (_entry.get("label", {}) as Dictionary).duplicate(true)
	if label.get(field) == value:
		return null
	label[field] = value
	return await _call("label.set", {"id": label_id(), "label": label})


## Coroutine. Deletes the label: one `label.delete`.
func delete_label() -> IpcEnvelope:
	return await _call("label.delete", {"id": label_id()})


func _call(method: String, params: Dictionary) -> IpcEnvelope:
	var envelope: IpcEnvelope = await _send.call(method, params)
	if envelope != null and is_instance_valid(self):
		var refused := envelope.type != "res"
		_message.text = Messages.of_error(envelope.error) if refused else ""
	return envelope


func _add_line(caption: String, field: String, value: String, limit: int) -> void:
	var line := LineEdit.new()
	line.text = value
	line.max_length = limit
	line.text_submitted.connect(func(text: String) -> void: commit(field, text.strip_edges()))
	_field_row(caption, field, line)


func _add_choice(caption: String, field: String, names: Array, chosen: int, value_of: Callable) -> void:
	var choice := OptionButton.new()
	choice.fit_to_longest_item = false
	choice.clip_text = true
	for title: Variant in names:
		choice.add_item(String(title))
	choice.select(chosen)
	choice.item_selected.connect(func(index: int) -> void: commit(field, value_of.call(index)))
	_field_row(caption, field, choice)


func _add_colour(label: Dictionary) -> void:
	var own: Variant = label.get("colour")
	var row := HBoxContainer.new()
	var picker := ColorPickerButton.new()
	picker.edit_alpha = false
	picker.custom_minimum_size = Vector2(40.0, 24.0)
	picker.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	picker.color = Color(String(own)) if own != null else LabelItem.COLOURS.get(String(label.get("category", "")), Color.WHITE)
	picker.popup_closed.connect(func() -> void:
		if picker.color != (Color(String(own)) if own != null else LabelItem.COLOURS.get(String(label.get("category", "")), Color.WHITE)):
			commit("colour", "#" + picker.color.to_html(false)))
	row.add_child(picker)
	var reset := Button.new()
	reset.name = "CategoryColour"
	reset.text = tr("Reset")
	reset.tooltip_text = tr("Use the category's colour.")
	reset.disabled = own == null
	reset.pressed.connect(func() -> void: commit("colour", null))
	row.add_child(reset)
	_controls["colour_reset"] = reset
	_field_row(tr("Colour"), "colour", row)
	_controls["colour"] = picker


func _field_row(caption: String, field: String, value: Control, tip := "") -> void:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = caption
	label.tooltip_text = caption if tip.is_empty() else tip
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	label.custom_minimum_size = Vector2(CAPTION_WIDTH_PX, 0.0)
	label.clip_text = true
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	row.add_child(label)
	value.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(value)
	_controls[field] = value
	_rows.add_child(row)

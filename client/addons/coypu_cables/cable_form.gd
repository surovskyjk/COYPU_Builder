class_name CableForm
extends RefCounted
## The rows and the pickers the cables' dialog, card and Inspector sections share (T-282): a caption beside a control, an option button
## that keeps its width (its item in the tooltip), and a number field with its bounds.

const CAPTION_W := 118.0


static func caption(text: String, control: Control, hint := "") -> HBoxContainer:
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 8)
	var label := Label.new()
	label.text = text
	label.custom_minimum_size.x = CAPTION_W
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.tooltip_text = hint
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	if not hint.is_empty() and control.tooltip_text.is_empty():
		control.tooltip_text = hint
	row.add_child(label)
	row.add_child(control)
	return row


## The same row in the shape of the Inspector's ([PropertyRow], T-350).
static func property(text: String, control: Control, hint := "") -> HBoxContainer:
	var row := caption(text, control, hint)
	PropertyRow.dress(row, row.get_child(0) as Label, control)
	return row


static func option() -> OptionButton:
	var button := OptionButton.new()
	button.fit_to_longest_item = false
	button.clip_text = true
	button.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	button.custom_minimum_size.x = 120.0
	button.item_selected.connect(func(index: int) -> void: button.tooltip_text = button.get_item_text(index))
	return button


## Fills `button` with `entries` (each `[value, text]`), choosing `value` when it is there, else the first.
static func fill(button: OptionButton, entries: Array, value: Variant = null) -> void:
	button.clear()
	for entry: Array in entries:
		button.add_item(String(entry[1]))
		button.set_item_metadata(button.item_count - 1, entry[0])
		if entry[0] == value:
			button.select(button.item_count - 1)
	button.tooltip_text = button.get_item_text(button.selected) if button.selected >= 0 else ""


static func chosen(button: OptionButton) -> String:
	return String(button.get_item_metadata(button.selected)) if button.selected >= 0 else ""


static func number(value: float, low := -INF, high := INF) -> NumberField:
	var field := NumberField.new()
	field.minimum = low
	field.maximum = high
	field.in_language = true
	field.set_value(value)
	return field


static func text(value: String, most := 200) -> LineEdit:
	var field := LineEdit.new()
	field.max_length = most
	field.text = value
	return field


static func note(value: String) -> Label:
	var label := Label.new()
	label.text = value
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	return label


static func system_entries(systems: Array) -> Array:
	var entries: Array = []
	for system: Variant in systems:
		entries.append([String(system), CableText.system_name(String(system))])
	return entries


static func type_entries(types: Array, forms: Array = [], without: Array = []) -> Array:
	var entries: Array = []
	for type: Dictionary in types:
		var form := String(type.get("form", ""))
		if (forms.is_empty() or form in forms) and form not in without:
			entries.append([String(type.get("sha256", "")), CableText.type_label(type)])
	return entries

class_name PropertyRow
extends RefCounted
## The shape of one property's row (T-350): the caption on the left, its symbol in italics, the value in a column of its own and the
## unit beside it. [method dress] shapes a row its owner built, so the owner keeps its controls and what they commit.

## The value's column, and the unit's beside it. A value without a unit takes both.
const VALUE_PX := 104.0
const UNIT_PX := 34.0
const GAP_PX := 6
const CAPTION_PX := 60.0
const WIDE_PX := VALUE_PX + UNIT_PX + GAP_PX
## The dimension of a parameter to its unit. The client shows the SI value it got.
const UNITS := {"length": "m", "cant": "mm", "area": "m²", "time": "s"}
const SYMBOLS := {"length": "L", "width": "b", "radius": "R", "cant": "D"}


## A new row of `caption` and `value`, in this shape. The caption's Label is named "Caption".
static func build(caption: String, value: Control, options: Dictionary = {}) -> HBoxContainer:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.name = "Caption"
	label.text = caption
	row.add_child(label)
	row.add_child(value)
	dress(row, label, value, options)
	return row


## Shapes `row`, which holds `label` and `value`, the value in `row` itself or in a box of its own there. Options: `unit`, `symbol`.
static func dress(row: Container, label: Label, value: Control, options: Dictionary = {}) -> void:
	var unit := String(options.get("unit", ""))
	var parts := split_unit(label.text)
	if unit.is_empty() and not parts[1].is_empty():
		unit = parts[1]
		if label.tooltip_text == label.text:
			label.tooltip_text = ""
		label.text = parts[0]
	row.add_theme_constant_override(&"separation", GAP_PX)
	row.add_theme_constant_override(&"h_separation", GAP_PX)
	label.custom_minimum_size.x = CAPTION_PX
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.clip_text = false
	label.text_overrun_behavior = TextServer.OVERRUN_NO_TRIMMING
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	label.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	label.theme_type_variation = &"RowLabel"
	var symbol := String(options.get("symbol", ""))
	if not symbol.is_empty():
		var mark := Label.new()
		mark.name = "Symbol"
		mark.theme_type_variation = &"SymbolLabel"
		mark.text = symbol
		mark.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
		value.get_parent().add_child(mark)
		value.get_parent().move_child(mark, value.get_index())
	_shape(value)
	value.size_flags_horizontal = Control.SIZE_FILL
	value.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	value.custom_minimum_size.x = WIDE_PX if unit.is_empty() else VALUE_PX
	if unit.is_empty():
		return
	var unit_label := Label.new()
	unit_label.name = "Unit"
	unit_label.theme_type_variation = &"UnitLabel"
	unit_label.text = unit
	unit_label.custom_minimum_size.x = UNIT_PX
	unit_label.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	value.get_parent().add_child(unit_label)
	value.get_parent().move_child(unit_label, value.get_index() + 1)


## "Offset [m]" is "Offset" and "m"; a caption without a unit is itself and "".
static func split_unit(caption: String) -> PackedStringArray:
	var at := caption.rfind(" [")
	if at < 0 or not caption.ends_with("]"):
		return PackedStringArray([caption, ""])
	return PackedStringArray([caption.left(at), caption.substr(at + 2, caption.length() - at - 3)])


static func unit_of(dimension: String) -> String:
	return String(UNITS.get(dimension, ""))


static func symbol_of(quantity: String) -> String:
	return String(SYMBOLS.get(quantity, ""))


static func _shape(value: Control) -> void:
	if value is NumberField:
		(value as NumberField).theme_type_variation = &"NumberEdit"
		(value as NumberField).alignment = HORIZONTAL_ALIGNMENT_RIGHT
	elif value is Label:
		var label := value as Label
		var number := is_quantity(label.text)
		if label.theme_type_variation.is_empty():
			label.theme_type_variation = &"ValueNumber" if number else &"ValueLabel"
		label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT if number else HORIZONTAL_ALIGNMENT_LEFT
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART


## Whether `text` is one number or one chainage, which the eye compares by its right edge.
static func is_quantity(text: String) -> bool:
	var plain := text.strip_edges().trim_prefix("km ").replace(" ", "").replace(" ", "").replace(" ", "").replace(",", ".").replace(Fmt.MINUS, "-")
	return plain.is_valid_float()

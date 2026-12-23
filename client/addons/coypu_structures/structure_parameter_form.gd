class_name StructureParameterForm
extends VBoxContainer
## A structure family's parameters as fields (T-257 contract 1): one row per parameter of the family's `specs` (`structure.list`), with
## its name, a field that keeps its range and its unit. A parameter with choices (a wall's side) is a list: Left and Right, and in the
## Structure tool first "From the click", which takes the side of the track the first click lands on. The form holds the values; it
## sends nothing. [method overrides] gives the values that differ from the family's defaults, which is what `structure.place` and
## `structure.set` carry.

## A field took a new valid value, or the side list changed.
signal changed

const SIDE := "side"
const FIELD_W := 96.0
## The id of the "From the click" item of a side list.
const FROM_CLICK := 0

var _specs: Array = []
var _defaults: Dictionary = {}
var _values: Dictionary = {}
var _fields: Dictionary = {}
var _auto_side := false
var _rows: VBoxContainer


func _init() -> void:
	name = "StructureParameterForm"
	add_theme_constant_override(&"separation", 4)
	_rows = VBoxContainer.new()
	_rows.name = "Rows"
	add_child(_rows)


## Shows the parameters `specs` (a family's `specs`) at `values` (a parameter missing from it takes its default). With `auto_side`, a
## side list starts at "From the click".
func show_specs(specs: Array, values: Dictionary = {}, auto_side := false) -> void:
	_specs = specs
	_auto_side = auto_side
	_defaults.clear()
	_values.clear()
	_fields.clear()
	for child: Node in _rows.get_children():
		_rows.remove_child(child)
		child.free()
	for spec: Dictionary in specs:
		var key := String(spec.get("name", ""))
		_defaults[key] = float(spec.get("default", 0.0))
		_values[key] = float(values.get(key, _defaults[key]))
		_rows.add_child(_row(spec))


func specs() -> Array:
	return _specs


## Every parameter's value as the form holds it.
func values() -> Dictionary:
	return _values.duplicate()


## The values that differ from the family's defaults. A side left at "From the click" is not among them: the click decides it.
func overrides() -> Dictionary:
	var out := {}
	for key: String in _values:
		if key == SIDE and side_from_click():
			continue
		if float(_values[key]) != float(_defaults.get(key, NAN)):
			out[key] = float(_values[key])
	return out


func has_parameter(key: String) -> bool:
	return _values.has(key)


## Whether the side list stands at "From the click".
func side_from_click() -> bool:
	var picker := _fields.get(SIDE) as OptionButton
	return _auto_side and picker != null and picker.get_selected_id() == FROM_CLICK


## Sets the parameter `key` to `value`, as a user's edit would, without emitting [signal changed].
func set_value(key: String, value: float) -> void:
	if not _values.has(key):
		return
	_values[key] = value
	var control: Variant = _fields.get(key)
	if control is NumberField:
		(control as NumberField).set_value(value)
	elif control is OptionButton:
		var picker := control as OptionButton
		for index in picker.item_count:
			if picker.get_item_id(index) != FROM_CLICK and float(picker.get_item_metadata(index)) == value:
				picker.select(index)


## The field of the parameter `key`: a [NumberField], or an [OptionButton] for one with choices.
func field(key: String) -> Control:
	return _fields.get(key) as Control


## The caption of a parameter: the built-in families' names in words, any other name as it is.
static func caption(key: String) -> String:
	match key:
		"side":
			return TranslationServer.translate("Side")
		"max_span_m":
			return TranslationServer.translate("Longest span")
		"max_spans":
			return TranslationServer.translate("Most spans")
		"abutment_length_m":
			return TranslationServer.translate("Abutment length")
		"foundation_depth_m":
			return TranslationServer.translate("Foundation depth")
		"formation_depth_m":
			return TranslationServer.translate("Depth below the rail")
		"deck_left_m":
			return TranslationServer.translate("Deck reach, left")
		"deck_right_m":
			return TranslationServer.translate("Deck reach, right")
		"portal_length_m":
			return TranslationServer.translate("Portal length")
		"cover_m":
			return TranslationServer.translate("Cover needed")
		"headwall_width_m":
			return TranslationServer.translate("Headwall width")
		"headwall_height_m":
			return TranslationServer.translate("Headwall height")
		"headwall_thickness_m":
			return TranslationServer.translate("Headwall thickness")
		"wing_length_m":
			return TranslationServer.translate("Wing wall length")
		"wing_splay_deg":
			return TranslationServer.translate("Wing wall splay")
		"inner_width_m":
			return TranslationServer.translate("Inner width")
		"inner_height_m":
			return TranslationServer.translate("Inner height")
		"wall_thickness_m":
			return TranslationServer.translate("Wall thickness")
		"roof_thickness_m":
			return TranslationServer.translate("Roof thickness")
		"floor_thickness_m":
			return TranslationServer.translate("Floor thickness")
		"floor_depth_m":
			return TranslationServer.translate("Floor below the rail")
		"skew_deg":
			return TranslationServer.translate("Skew")
		"extension_m":
			return TranslationServer.translate("Extension past the toes")
		"clear_width_m":
			return TranslationServer.translate("Clear width")
		"clear_height_m":
			return TranslationServer.translate("Clear height")
		"deck_thickness_m":
			return TranslationServer.translate("Deck slab thickness")
		"freeboard_m":
			return TranslationServer.translate("Freeboard")
		"thickness_m":
			return TranslationServer.translate("Thickness")
		"offset_m":
			return TranslationServer.translate("Offset from the axis")
		"height_m":
			return TranslationServer.translate("Height")
		"post_spacing_m":
			return TranslationServer.translate("Post spacing")
		"post_width_m":
			return TranslationServer.translate("Post width")
	return key


## The unit shown after a field: metres or degrees, none for a plain number.
static func unit_text(unit: String) -> String:
	match unit:
		"m":
			return TranslationServer.translate("m")
		"deg":
			return TranslationServer.translate("°")
	return ""


func _row(spec: Dictionary) -> Control:
	var key := String(spec.get("name", ""))
	var row := HBoxContainer.new()
	row.name = "Param_%s" % key
	var label := Label.new()
	label.text = caption(key)
	label.tooltip_text = label.text if label.text == key else "\n".join(PackedStringArray([label.text, key]))
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	label.clip_text = true
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(label)
	var choices := spec.get("choices", []) as Array
	if not choices.is_empty():
		row.add_child(_side_list(key, choices))
		return row
	var number := NumberField.new()
	number.name = "Value"
	number.custom_minimum_size = Vector2(FIELD_W, 0.0)
	var low: Variant = spec.get("low")
	var high: Variant = spec.get("high")
	number.minimum = float(low) if low != null else -INF
	number.maximum = float(high) if high != null else INF
	number.minimum_exclusive = bool(spec.get("strict", false))
	number.set_value(float(_values[key]))
	number.tooltip_text = _range_tip(spec)
	number.value_edited.connect(func(value: float) -> void: _edited(key, value, bool(spec.get("whole", false))))
	row.add_child(number)
	_fields[key] = number
	var unit := Label.new()
	unit.text = unit_text(String(spec.get("unit", "")))
	unit.custom_minimum_size = Vector2(16.0, 0.0)
	row.add_child(unit)
	return row


func _side_list(key: String, choices: Array) -> OptionButton:
	var picker := OptionButton.new()
	picker.name = "Value"
	picker.custom_minimum_size = Vector2(FIELD_W, 0.0)
	if _auto_side and key == SIDE:
		picker.add_item(tr("From the click"), FROM_CLICK)
		picker.set_item_metadata(0, NAN)
		picker.set_item_tooltip(0, tr("The side of the track the first click lands on."))
	for choice: Variant in choices:
		var value := float(choice)
		var text := tr("Left") if value > 0.0 else tr("Right") if value < 0.0 else Fmt.number(value, 0)
		picker.add_item(text, picker.item_count + 1)
		picker.set_item_metadata(picker.item_count - 1, value)
		if not (_auto_side and key == SIDE) and value == float(_values[key]):
			picker.select(picker.item_count - 1)
	picker.item_selected.connect(func(index: int) -> void:
		if picker.get_item_id(index) != FROM_CLICK:
			_values[key] = float(picker.get_item_metadata(index))
		changed.emit())
	_fields[key] = picker
	return picker


func _edited(key: String, value: float, whole: bool) -> void:
	if whole and value != floorf(value):
		return
	_values[key] = value
	changed.emit()


static func _range_tip(spec: Dictionary) -> String:
	var low: Variant = spec.get("low")
	var high: Variant = spec.get("high")
	var default := Fmt.number(float(spec.get("default", 0.0)), -1)
	if low != null and high != null:
		return TranslationServer.translate("From %s to %s; the family's value is %s.") % [Fmt.number(float(low), -1), Fmt.number(float(high), -1), default]
	if low != null and bool(spec.get("strict", false)):
		return TranslationServer.translate("More than %s; the family's value is %s.") % [Fmt.number(float(low), -1), default]
	if low != null:
		return TranslationServer.translate("At least %s; the family's value is %s.") % [Fmt.number(float(low), -1), default]
	return TranslationServer.translate("The family's value is %s.") % default

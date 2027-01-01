class_name ObjectInspectorSection
extends VBoxContainer
## The Inspector's section of a placed object (T-193, contract item 5): its placement, its parameters and, for an object a generator
## made, the generator's fields; a parameter shows its source as its caption's tooltip and a typical value a small tag (T-266). Every
## field commits one command on Enter, so each edit is one undo step:
## - a placement field sends `object.move` with the placement, the field's value replacing its own;
## - a parameter field sends `object.set` with the object's whole parameter set, the field's value replacing its own; a text parameter
##   (T-273) has a text field, as long as the definition lets the text be;
## - a generator field sends `generator.set` with the generator's whole spec, the field's value replacing its own.
## The values shown are the backend's. A refusal shows its sentence under the section. A flagged object says why.
## T-278: "Material…" gives the object, or one of its parts, a material of the project (`object.set_material`).
##
## The owner binds [method bind] to a Callable `(method, params) -> IpcEnvelope`.

## A command the section sent was answered.
signal committed(method: String, envelope: IpcEnvelope)

## The dimension `catalogue.list` gives a text parameter.
const TEXT_DIMENSION := "text"

var _send := Callable()
var _object: Dictionary = {}
var _entry: Dictionary = {}
var _generator: Dictionary = {}
var _heading := Label.new()
var _flags := Label.new()
var _rows := VBoxContainer.new()
var _message := Label.new()
var _material_menu: MenuButton
var _fields := {}  # "placement.s", "parameter.<name>", "generator.offset_y", … -> LineEdit
var _captions := {}  # the caption Label of each field
var _choices := {}  # the keys of the parameters that take one of a few texts -> OptionButton (T-281)


func _init() -> void:
	name = "ObjectSection"
	_heading.name = "Heading"
	_heading.theme_type_variation = &"PanelTitle"
	_heading.visible = false  # T-350: the panel's header says it
	add_child(_heading)
	_flags.name = "Flags"
	_flags.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_flags.theme_type_variation = &"WarningLabel"
	add_child(_flags)
	_heading.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_rows.name = "Rows"
	add_child(_rows)
	_message.name = "Message"
	_message.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_message.theme_type_variation = &"ErrorLabel"
	_message.visible = false
	add_child(_message)


func bind(send: Callable) -> void:
	_send = send


## Shows `object` (an `object.list` entry), its catalogue `entry` and its `generator` (an `object.list` generator, or empty).
func show_object(object: Dictionary, entry: Dictionary, generator: Dictionary = {}) -> void:
	_object = object.duplicate(true)
	_entry = entry
	_generator = generator.duplicate(true)
	_build()


func object_id() -> String:
	return String(_object.get("id", ""))


## The field of `key` ("placement.s", "parameter.height", "generator.offset_y", …), or null.
func field(key: String) -> LineEdit:
	return _fields.get(key)


func heading_text() -> String:
	return _heading.text


func flag_text() -> String:
	return _flags.text


func message_text() -> String:
	return _message.text


## The sentence of a flag key.
static func flag_sentence(key: String) -> String:
	match key:
		"placement.station_outside":
			return TranslationServer.translate("Its station is no longer on its track, so it was kept where it was. Move it onto the track.")
		"placement.alignment_missing":
			return TranslationServer.translate("Its track was deleted, so it is not drawn. Move it onto another track or delete it.")
	return key


## Coroutine. Commits the field `key` with `value`, as Enter in the field does.
func commit(key: String, value: Variant) -> IpcEnvelope:
	var parts := key.split(".", true, 1)
	var method := ""
	var params := {}
	match parts[0]:
		"placement":
			var placement := (_object.get("placement", {}) as Dictionary).duplicate()
			placement[parts[1]] = deg_to_rad(float(value)) if parts[1] in ["heading_offset", "yaw"] else float(value)
			method = "object.move"
			params = {"ids": [object_id()], "placement": placement}
		"parameter":
			var parameters := _parameters()
			parameters[parts[1]] = value if parameters.get(parts[1]) is String else float(value)
			method = "object.set"
			params = {"id": object_id(), "parameters": parameters}
		"generator":
			var spec := (_generator.get("spec", {}) as Dictionary).duplicate(true)
			if parts[1] == "spacing":
				var parsed: Variant = ArrayTool.parse_spacing(String(value))
				if parsed == null:
					ThemeText.say(_message, tr("Type a spacing in metres, such as 60, or a table, such as 0: 45; 2000: 60."))
					return null
				spec["spacing"] = parsed
			elif parts[1] in ["side", "seed"]:
				spec[parts[1]] = int(value)
			else:
				spec[parts[1]] = float(value)
			method = "generator.set"
			params = {"id": String(_generator.get("id", "")), "spec": spec}
		_:
			return null
	var envelope: IpcEnvelope = await _send.call(method, params)
	if envelope != null and envelope.type != "res":
		ThemeText.say(_message, Messages.of_error(envelope.error))
	elif envelope != null:
		ThemeText.say(_message, "")
	committed.emit(method, envelope)
	return envelope


func _parameters() -> Dictionary:
	var out := {}
	for parameter: Dictionary in _entry.get("parameters", []):
		out[String(parameter.get("name", ""))] = _default_of(parameter)
	for name_key: String in (_object.get("parameters", {}) as Dictionary):
		var own: Variant = _object["parameters"][name_key]
		out[name_key] = own if own is String else float(own)
	return out


## The value the definition gives `parameter` (a catalogue entry's parameter): a number, or the text of a text parameter.
static func _default_of(parameter: Dictionary) -> Variant:
	if String(parameter.get("dimension", "")) == TEXT_DIMENSION:
		return String(parameter.get("text", ""))
	return float(parameter.get("default", 0.0))


func _build() -> void:
	for child in _rows.get_children():
		child.queue_free()
	_fields.clear()
	_choices.clear()
	_captions.clear()
	ThemeText.say(_message, "")
	var title := ItemTitle.of_object(_object, _entry)
	_heading.text = title if not title.is_empty() else tr("Placed object")
	_heading.tooltip_text = String(_entry.get("name", ""))
	_heading.mouse_filter = Control.MOUSE_FILTER_PASS if not _heading.tooltip_text.is_empty() else Control.MOUSE_FILTER_IGNORE
	var sentences := PackedStringArray()
	for flag: Variant in _object.get("flags", []):
		sentences.append(flag_sentence(String(flag)))
	_flags.text = "\n".join(sentences)
	_flags.visible = not sentences.is_empty()
	var placement: Dictionary = _object.get("placement", {})
	if String(placement.get("kind", "")) == "lrs":
		_caption(tr("Placement on the track"))
		_station(tr("Station"), "placement.s", float(placement.get("s", 0.0)))
		_number(tr("Offset [m]"), "placement.y", float(placement.get("y", 0.0)), 3)
		_number(tr("Height [m]"), "placement.z", float(placement.get("z", 0.0)), 3)
		_number(tr("Turn [°]"), "placement.heading_offset", rad_to_deg(float(placement.get("heading_offset", 0.0))))
	elif not placement.is_empty():
		_caption(tr("Placement in the world"))
		_number(tr("E [m]"), "placement.e", float(placement.get("e", 0.0)), 3)
		_number(tr("N [m]"), "placement.n", float(placement.get("n", 0.0)), 3)
		_number(tr("H [m]"), "placement.h", float(placement.get("h", 0.0)), 3)
		_number(tr("Yaw [°]"), "placement.yaw", rad_to_deg(float(placement.get("yaw", 0.0))))
	var parameters := _parameters()
	if not parameters.is_empty():
		_caption(tr("Parameters"))
		# The texts first (T-281): what a sign says and what a signal shows are changed far more often than a size.
		var declared: Array = _entry.get("parameters", [])
		var is_text := func(parameter: Dictionary) -> bool: return parameters.get(String(parameter.get("name", "")), 0.0) is String
		for parameter: Dictionary in declared.filter(is_text) + declared.filter(func(p: Dictionary) -> bool: return not is_text.call(p)):
			var parameter_name := String(parameter.get("name", ""))
			var held: Variant = parameters.get(parameter_name, 0.0)
			if held is String:
				_text(ParameterText.title(parameter_name), "parameter." + parameter_name, held)
				(_fields["parameter." + parameter_name] as LineEdit).max_length = int(parameter.get("max_length", 0))
				_offer("parameter." + parameter_name, parameter.get("choices", []))
			else:
				_number(ParameterText.title(parameter_name), "parameter." + parameter_name, float(held), -1,
					PropertyRow.unit_of(String(parameter.get("dimension", ""))), PropertyRow.symbol_of(parameter_name))
			_annotate("parameter." + parameter_name, parameter.get("source"), _overrides(parameter))
	# A rule generator's fields are the Systems addon's own section (T-198).
	var spec_kind := String((_generator.get("spec", {}) as Dictionary).get("kind", ""))
	if not _generator.is_empty() and spec_kind != "rule":
		var spec: Dictionary = _generator.get("spec", {})
		_caption(tr("Generator: %s") % String(_generator.get("name", "")))
		if spec_kind == "array":
			_station(tr("From station"), "generator.s_from", float(spec.get("s_from", 0.0)))
			_station(tr("To station"), "generator.s_to", float(spec.get("s_to", 0.0)))
			_number(tr("Side (1 left, -1 right)"), "generator.side", float(spec.get("side", 1)))
			_number(tr("Offset [m]"), "generator.offset_y", float(spec.get("offset_y", 0.0)), 3)
			_text(tr("Spacing [m]"), "generator.spacing", _spacing_text(spec.get("spacing", 0.0)))
		else:
			_number(tr("Density [per ha]"), "generator.density_per_ha", float(spec.get("density_per_ha", 0.0)))
			_number(tr("Minimum distance [m]"), "generator.min_distance_m", float(spec.get("min_distance_m", 0.0)), 3)
			_number(tr("Seed"), "generator.seed", float(spec.get("seed", 0)))
	visible = true


## The row "Material…" (T-278): the project's `materials` (`material.list` entries) for the whole object, and in a submenu for each of its
## `parts`, the material names of its mesh. Left out where the project has none and the object has no own.
func show_materials(materials: Array, parts: PackedStringArray) -> void:
	var own: Dictionary = _object.get("materials", {})
	if materials.is_empty() and own.is_empty():
		return
	_caption(tr("Material"))
	_material_menu = MenuButton.new()
	_material_menu.name = "Material"
	_material_menu.text = _material_text(own, materials)
	_material_menu.flat = false
	_material_menu.clip_text = true
	_material_menu.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_material_menu.tooltip_text = "\n".join(PackedStringArray([_material_menu.text, tr("Give this object, or one of its parts, a material of the project.")]))
	_rows.add_child(_material_menu)
	var popup := _material_menu.get_popup()
	_fill_materials(popup, "*", own, materials)
	if parts.size() > 1:
		popup.add_separator()
		for part in parts:
			var sub := PopupMenu.new()
			sub.name = "Part_%s" % part.validate_node_name()
			_fill_materials(sub, part, own, materials)
			popup.add_submenu_node_item(MaterialsPage.surface_label(part), sub)


func material_menu() -> MenuButton:
	return _material_menu


static func _material_text(own: Dictionary, materials: Array) -> String:
	if own.is_empty():
		return TranslationServer.translate("Material…")
	var names := {}
	for item: Dictionary in materials:
		names[String(item["sha256"])] = String(item["name"])
	var parts := PackedStringArray()
	for key: String in own:
		var given := String(names.get(String(own[key]), ""))
		parts.append(given if key == "*" else "%s: %s" % [MaterialsPage.surface_label(key), given])
	parts.sort()
	return ", ".join(parts)


func _fill_materials(popup: PopupMenu, part: String, own: Dictionary, materials: Array) -> void:
	var held := String(own.get(part, ""))
	popup.add_radio_check_item(tr("As it was made"))
	popup.set_item_checked(0, held.is_empty())
	for item: Dictionary in materials:
		popup.add_radio_check_item(String(item["name"]))
		popup.set_item_checked(popup.item_count - 1, String(item["sha256"]) == held)
	popup.index_pressed.connect(func(index: int) -> void:
		if index <= materials.size():
			give_material(part, String((materials[index - 1] as Dictionary)["sha256"]) if index > 0 else ""))


## Coroutine. Gives the object's `part` ("*" for all of them) the material `sha`; "" takes it away.
func give_material(part: String, sha: String) -> IpcEnvelope:
	var params := {"ids": [object_id()], "sha256": sha if not sha.is_empty() else null, "name": part}
	var envelope: IpcEnvelope = await _send.call("object.set_material", params)
	var done := envelope != null and envelope.type == "res"
	if done:
		ThemeText.say(_message, "")
	else:
		ThemeText.say(_message, Messages.of_error(envelope.error if envelope != null else {}))
	committed.emit("object.set_material", envelope)
	return envelope


static func _spacing_text(spacing: Variant) -> String:
	if spacing is Array:
		var parts := PackedStringArray()
		for row: Dictionary in spacing:
			parts.append("%s: %s" % [Fmt.number(float(row.get("radius_min_m", 0.0)), -1, true), Fmt.number(float(row.get("spacing_m", 0.0)), -1, true)])
		return "; ".join(parts)
	return Fmt.number(float(spacing), -1, true)


func _caption(text: String) -> void:
	var label := Label.new()
	label.text = text
	label.theme_type_variation = &"PanelTitle"
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_rows.add_child(label)


func _number(caption: String, key: String, value: float, decimals := -1, unit := "", symbol := "") -> void:
	var field := NumberField.new()
	field.display_decimals = decimals
	_number_row(caption, key, value, field, unit, symbol)


func _station(caption: String, key: String, value: float) -> void:
	_number_row(caption, key, value, StationField.new())


func _number_row(caption: String, key: String, value: float, field: NumberField, unit := "", symbol := "") -> void:
	field.set_value(value)
	_add_row(caption, key, field, unit, symbol)
	field.text_submitted.connect(func(_text: String) -> void:
		if field.is_valid():
			commit(key, field.value()))


func _text(caption: String, key: String, value: String) -> void:
	var field := LineEdit.new()
	field.text = value
	_add_row(caption, key, field)
	field.text_submitted.connect(func(text: String) -> void: commit(key, text))


## T-281: a parameter whose definition names the texts it takes, such as a signal's aspect, is a list of them in place of the
## text field; its tooltip gives a text the column is too narrow for. Choosing one commits it.
func _offer(key: String, choices: Array) -> void:
	if choices.is_empty():
		return
	var field := _fields[key] as LineEdit
	field.visible = false
	var button := OptionButton.new()
	button.name = "Choices"
	button.fit_to_longest_item = false
	button.clip_text = true
	button.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	button.custom_minimum_size.x = PropertyRow.WIDE_PX
	for choice: Variant in choices:
		button.add_item(String(choice))
	button.select(choices.find(field.text))
	var hint := tr("Choose one of the texts this parameter takes.")
	button.tooltip_text = "\n".join(PackedStringArray([button.text, hint])) if not button.text.is_empty() else hint
	button.item_selected.connect(func(index: int) -> void:
		button.tooltip_text = "\n".join(PackedStringArray([String(choices[index]), hint]))
		field.text = String(choices[index])
		commit(key, field.text))
	field.get_parent().add_child(button)
	_choices[key] = button


## The list of the texts the parameter of `key` takes, or null when it takes any.
func choices_of(key: String) -> OptionButton:
	return _choices.get(key)


## Whether the object gives `parameter` (a catalogue entry's parameter) a value of its own, other than the definition's.
func _overrides(parameter: Dictionary) -> bool:
	var own: Dictionary = _object.get("parameters", {})
	var parameter_name := String(parameter.get("name", ""))
	if not own.has(parameter_name):
		return false
	var given: Variant = _default_of(parameter)
	if given is String or own[parameter_name] is String:
		return str(own[parameter_name]) != str(given)
	return not is_equal_approx(float(own[parameter_name]), float(given))


## T-266: a parameter row's source as its caption's tooltip, a small tag for a typical value, and "overridden" when the object's own
## value replaces the one the source gives.
func _annotate(key: String, source: Variant, overridden: bool) -> void:
	if not source is Dictionary or (source as Dictionary).is_empty():
		return
	var field := _fields.get(key) as LineEdit
	if field == null:
		return
	var label: Label = _captions[key]
	var row := label.get_parent()
	label.tooltip_text = "\n".join(PackedStringArray([label.text, SourceText.tooltip(source, overridden)]))
	var at := 1
	if bool((source as Dictionary).get("typical", false)):
		var tag := SourceText.tag("Typical", tr("typical"), label.tooltip_text)
		row.add_child(tag)
		row.move_child(tag, at)
		at += 1
	if overridden:
		var mark := SourceText.tag("Overridden", tr("overridden"), label.tooltip_text)
		row.add_child(mark)
		row.move_child(mark, at)


## The caption's tooltip of the field of `key`: what a test reads.
func caption_tooltip(key: String) -> String:
	var field := _fields.get(key) as LineEdit
	return "" if field == null else (_captions[key] as Label).tooltip_text


## One row: the caption, the tags of [method _annotate] and the field. The row flows (T-272, F391): where the card is too narrow for a
## caption with its tags and the field side by side, the value takes the next line, in its own column at the right.
func _add_row(caption: String, key: String, field: LineEdit, unit := "", symbol := "") -> void:
	var row := HFlowContainer.new()
	row.last_wrap_alignment = FlowContainer.LAST_WRAP_ALIGNMENT_END
	var label := Label.new()
	label.text = caption
	label.tooltip_text = caption
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	row.add_child(label)
	field.name = key.replace(".", "_")
	var box := HBoxContainer.new()
	box.add_child(field)
	row.add_child(box)
	_rows.add_child(row)
	PropertyRow.dress(row, label, field, {"unit": unit, "symbol": symbol})
	_captions[key] = label
	_fields[key] = field

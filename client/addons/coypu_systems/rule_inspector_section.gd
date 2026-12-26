class_name RuleInspectorSection
extends VBoxContainer
## The Inspector's section of a rule generator (T-198, contract items 2 and 4), shown for any object it made:
## - the rule's name, kind and mode;
## - the inputs (each track range's stations in km, the side, a crossing's road) and the parameters, each committed on Enter with one
##   `generator.set {id, spec}` or `generator.set {id, parameters}`, so each edit is one undo step. A refusal is shown beside its field,
##   from its key and arguments, and the field's value is put back;
## - the generator's flags, translated from their keys: a rerun the rule refused (for example `rule.limit_missing`, with the limit and
##   the mode the refusal names), or a design that was deleted;
## - what changed beside the rule's tracks since it ran, with a button that runs every such rule again (T-317);
## - the places the rule could not fill, each with a "Go to" that moves the shared station cursor and frames the slot.
##
## The flags come from `object.list` and the places from the backend's replies: the newest `generator.create` or `generator.set` reply,
## else a `generator.preview` of the generator's stored inputs ([method refresh_status]), which also gives a refused rerun's arguments.
## The owner binds [method bind] to a Callable `(method, params) -> IpcEnvelope` and shows the section again on each patch.

## A command the section sent was answered.
signal committed(method: String, envelope: IpcEnvelope)
## "Go to" of a place the rule could not fill: the slot stands on `design_id` near station `s`.
signal go_requested(design_id: String, s: float)
## A status preview ([method refresh_status]) was answered.
signal status_changed()
## "Edit…" was pressed (T-264): the owner opens the rule's dialog on `generator`, whose OK sends one `generator.set`.
signal edit_requested(generator: Dictionary)
## "Run outdated rules again" was pressed (T-317): the owner sends one `generator.rerun_outdated`.
signal rerun_requested()

const CAPTION_WIDTH_PX := 130.0
const SIDE_KEY := "input.side"
const ROAD_KEY := "input.road"
const PROTECTION_KEY := "input.protection"
const DECK_KEY := "input.deck_type"
const STATION_NAME_KEY := "input.station_name"
const PARAMETER_PREFIX := "parameter."

var _send := Callable()
var _status_loop: PlacementPreviewLoop
var _generator: Dictionary = {}
var _rule: Dictionary = {}
var _designs: Array = []
var _not_placed: Array = []
var _refusal: Dictionary = {}
var _heading := Label.new()
var _summary := Label.new()
var _flags := Label.new()
var _rows := VBoxContainer.new()
var _bin := Control.new()
var _places := VBoxContainer.new()
var _message := Label.new()
var _sight := Label.new()
var _fields := {}  # "track.<i>.from" / "track.<i>.to" / "parameter.<name>" -> NumberField; "input.side" / "input.road" -> OptionButton
var _errors := {}  # field key -> Label
var _road_ids: Array[String] = []
var _sets := 0
var _go_buttons: Array[Button] = []
var _edit := Button.new()
var _rerun := Button.new()


func _init() -> void:
	name = "RuleSection"
	_bin.visible = false
	add_child(_bin, false, Node.INTERNAL_MODE_BACK)
	_heading.name = "Heading"
	_heading.theme_type_variation = &"PanelTitle"
	_heading.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_heading)
	_summary.name = "Summary"
	_summary.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_summary)
	_flags.name = "Flags"
	_flags.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_flags.theme_type_variation = &"WarningLabel"
	add_child(_flags)
	_rerun.name = "Rerun"
	_rerun.text = tr("Run outdated rules again")
	_rerun.tooltip_text = tr("Run every rule whose surroundings changed again, in one undo step. Objects you moved by hand keep their place.")
	_rerun.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_rerun.visible = false
	_rerun.pressed.connect(func() -> void: rerun_requested.emit())
	add_child(_rerun)
	_edit.name = "Edit"
	_edit.text = tr("Edit…")
	_edit.tooltip_text = tr("Open the rule's dialog on this generator: its ranges, options and parameters, applied as one undo step.")
	_edit.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_edit.pressed.connect(func() -> void: edit_requested.emit(_generator.duplicate(true)))
	add_child(_edit)
	_rows.name = "Rows"
	add_child(_rows)
	_sight.name = "Sight"
	_sight.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_sight.visible = false
	add_child(_sight)
	_places.name = "NotPlaced"
	add_child(_places)
	_message.name = "Message"
	_message.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_message.theme_type_variation = &"ErrorLabel"
	add_child(_message)
	_status_loop = PlacementPreviewLoop.new(Callable(self, "_status_request"), "generator.preview", Callable(self, "_on_status"))


func bind(send: Callable) -> void:
	_send = send


## Shows `generator` (an `object.list` generator), its `rule` (a `rule.list` entry) and the project's designs (`alignment_id`, `name`,
## `mode`). The places it could not fill are kept until a reply or a status says otherwise.
func show_generator(generator: Dictionary, rule: Dictionary, designs: Array = []) -> void:
	var same := String(generator.get("id", "")) == generator_id()
	_generator = generator.duplicate(true)
	_rule = rule.duplicate(true)
	_designs = designs.duplicate(true)
	if not same:
		_not_placed = []
		_refusal = {}
	_build()


func generator_id() -> String:
	return String(_generator.get("id", ""))


func generator() -> Dictionary:
	return _generator


## Shown only while the generator is out of date (T-317).
func rerun_button() -> Button:
	return _rerun


func edit_button() -> Button:
	return _edit


## The places shown as not filled.
func not_placed() -> Array:
	return _not_placed


## Takes the places a command's reply could not fill (`generator.create` or `generator.set`).
func set_not_placed(items: Array) -> void:
	_not_placed = items.duplicate(true)
	_fill_places()


## Previews the generator's stored inputs: the places it could not fill, or the refusal of a run (whose arguments the flag's sentence
## shows). Nothing is written; [signal status_changed] follows the answer.
func refresh_status() -> void:
	if _generator.is_empty():
		return
	if not _status_loop.is_active():
		_status_loop.begin()
	_status_loop.set_params({"kind": "rule", "ref": "", "spec": _spec(), "parameters": _parameters()})
	_status_loop.refresh()


func status_loop() -> PlacementPreviewLoop:
	return _status_loop


func flag_text() -> String:
	return _flags.text if _flags.visible else ""


func message_text() -> String:
	return _message.text


func heading_text() -> String:
	return _heading.text


func summary_text() -> String:
	return _summary.text


## The refusal shown beside `key`'s field, or "".
func error_text(key: String) -> String:
	var label: Label = _errors.get(key)
	return label.text if label != null and label.visible else ""


## The field of `key` (`track.<i>.from`, `track.<i>.to`, `parameter.<name>`), or null.
func field(key: String) -> NumberField:
	return _fields.get(key) as NumberField


func station_name_edit() -> LineEdit:
	return _fields.get(STATION_NAME_KEY) as LineEdit


func side_option() -> OptionButton:
	return _fields.get(SIDE_KEY) as OptionButton


func road_option() -> OptionButton:
	return _fields.get(ROAD_KEY) as OptionButton


## The "Go to" buttons of the places not filled, in order.
func go_buttons() -> Array[Button]:
	return _go_buttons


## How many `generator.set` the section sent.
func set_count() -> int:
	return _sets


## The texts of the places not filled, in order.
func place_texts() -> PackedStringArray:
	var out := PackedStringArray()
	for child: Node in _places.get_children():
		for inner: Node in child.get_children():
			if inner is Label:
				out.append((inner as Label).text)
	return out


## Coroutine. Commits `key` with `value`, as Enter in the field (or a choice) does: one `generator.set`. A parameter sends the whole
## parameter set; an input sends the whole spec, the field's value replacing its own. A refusal shows its sentence beside the field and
## puts the field's value back.
func commit(key: String, value: Variant) -> IpcEnvelope:
	var params := {"id": generator_id()}
	if key.begins_with(PARAMETER_PREFIX):
		var parameters := _parameters()
		parameters[key.trim_prefix(PARAMETER_PREFIX)] = float(value)
		params["parameters"] = parameters
	else:
		var spec := _spec()
		var inputs: Dictionary = spec["inputs"]
		if key == SIDE_KEY:
			inputs["side"] = int(value)
		elif key == ROAD_KEY:
			inputs["road"] = String(value)
		elif key == PROTECTION_KEY or key == DECK_KEY:
			inputs[key.trim_prefix("input.")] = String(value)
		elif key == STATION_NAME_KEY:
			inputs["station_name"] = String(value).strip_edges()
		elif key.begins_with("track."):
			var index := key.get_slice(".", 1).to_int()
			var end := "s_from" if key.get_slice(".", 2) == "from" else "s_to"
			(inputs["tracks"] as Array)[index][end] = float(value)
		else:
			return null
		params["spec"] = spec
	_sets += 1
	_clear_errors()
	var envelope: IpcEnvelope = await _send.call("generator.set", params)
	if envelope != null and envelope.type != "res":
		var args: Dictionary = envelope.error.get("args", {}) if envelope.error.get("args") is Dictionary else {}
		var concerned := _field_of(key, String(envelope.error.get("key", "")), args)
		_show_error(concerned, SystemsText.refusal(envelope.error))
		_put_back(key)
	elif envelope != null:
		_message.text = ""
		set_not_placed(envelope.result.get("not_placed", []))
	committed.emit("generator.set", envelope)
	return envelope


func _field_of(key: String, error_key: String, args: Dictionary) -> String:
	var field_key := RuleDialog.field_of(error_key, args, String((_spec()["inputs"] as Dictionary).get("road", "")))
	if field_key.begins_with(RuleDialog.PARAMETER_PREFIX) and _errors.has(field_key):
		return field_key
	match field_key:
		RuleDialog.FIELD_ROAD:
			return ROAD_KEY if _errors.has(ROAD_KEY) else key
		RuleDialog.FIELD_SIDE:
			return SIDE_KEY
	return key


## The generator's spec as `generator.set` takes it (a deep copy of the stored one).
func _spec() -> Dictionary:
	var stored: Dictionary = _generator.get("spec", {})
	var inputs: Dictionary = (stored.get("inputs", {}) as Dictionary).duplicate(true)
	if not inputs.has("tracks"):
		inputs["tracks"] = []
	# The list's JSON numbers come back as floats; the side is an int on the wire.
	inputs["side"] = -1 if float(inputs.get("side", 1)) < 0.0 else 1
	if inputs.get("road") == null:
		inputs.erase("road")
	return {"kind": "rule", "rule": SystemsText.rule_sha(_generator), "inputs": inputs}


## The parameters the generator runs with: its own over the rule's defaults.
func _parameters() -> Dictionary:
	var out := {}
	for parameter: Dictionary in _rule.get("parameters", []):
		out[String(parameter.get("name", ""))] = float(parameter.get("default", 0.0))
	var own: Dictionary = _generator.get("parameters", {})
	for name_key: String in own:
		out[name_key] = float(own[name_key])
	return out


func _build() -> void:
	_drop_children(_rows)
	_fields.clear()
	_errors.clear()
	_message.text = ""
	var kind := String(_rule.get("kind", ""))
	_heading.text = tr("Systems: %s") % String(_generator.get("name", _rule.get("name", "")))
	_summary.text = tr("Rule %s · %s · %s") % [String(_rule.get("name", "")), SystemsText.kind_title(kind),
		SystemsText.mode_title(String(_rule.get("mode", "")))]
	_fill_flags()
	var spec := _spec()
	var inputs: Dictionary = spec["inputs"]
	_caption(tr("Inputs"))
	var tracks: Array = inputs.get("tracks", [])
	for index in tracks.size():
		var track: Dictionary = tracks[index]
		var design_name := _design_name(String(track.get("design", "")))
		_station(tr("%s from") % design_name, "track.%d.from" % index, float(track.get("s_from", 0.0)))
		_station(tr("%s to") % design_name, "track.%d.to" % index, float(track.get("s_to", 0.0)))
	var side := OptionButton.new()
	side.add_item(tr("Left"))
	side.add_item(tr("Right"))
	side.select(1 if int(inputs.get("side", 1)) < 0 else 0)
	side.item_selected.connect(func(index: int) -> void: commit(SIDE_KEY, -1 if index == 1 else 1))
	_add_row(tr("Side"), side)
	_keep_field(SIDE_KEY, side)
	if kind == SystemsText.CROSSING:
		var road := OptionButton.new()
		road.fit_to_longest_item = false
		road.clip_text = true
		road.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		_road_ids.clear()
		for design: Dictionary in _designs:
			if SystemsText.ROAD_MODES.has(String(design.get("mode", ""))):
				DataText.add_item(road, String(design.get("name", design.get("alignment_id", ""))))
				_road_ids.append(String(design.get("alignment_id", "")))
		var at := _road_ids.find(String(inputs.get("road", "")))
		if at >= 0:
			road.select(at)
			road.tooltip_text = road.text
		road.item_selected.connect(func(index: int) -> void: commit(ROAD_KEY, _road_ids[index]))
		_add_row(tr("Road"), road)
		_keep_field(ROAD_KEY, road)
		if not String(_rule.get("protection", "")).is_empty():
			_choice(tr("Protection"), PROTECTION_KEY, CrossingOptions.PROTECTIONS, Callable(CrossingOptions, "protection_title"), _choice_of("protection"))
			_choice(tr("Deck"), DECK_KEY, CrossingOptions.DECK_TYPES, Callable(CrossingOptions, "deck_title"), _choice_of("deck_type"))
	var parameters := _parameters()
	if not parameters.is_empty():
		_caption(tr("Parameters"))
		for parameter: Dictionary in _rule.get("parameters", []):
			var name_key := String(parameter.get("name", ""))
			var dimension := String(parameter.get("dimension", "length"))
			_number(RuleDialog.caption_of(name_key, dimension), PARAMETER_PREFIX + name_key,
				SystemsText.to_shown(dimension, float(parameters.get(name_key, 0.0))), 3, dimension)
	if kind == SystemsText.SIGNS:
		_station_name_row(String(inputs.get("station_name", "")))
	_fill_places()
	visible = true


## The generator's own choice of a level crossing's input, else its rule's (T-280).
func _choice_of(input: String) -> String:
	var own := String((_spec()["inputs"] as Dictionary).get(input, ""))
	return own if not own.is_empty() else String(_rule.get(input, ""))


## A choice committed as the numbers are, one `generator.set` each (T-280).
func _choice(caption: String, key: String, names: Array[String], title_of: Callable, value: String) -> void:
	var option := OptionButton.new()
	option.fit_to_longest_item = false
	option.clip_text = true
	option.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	CrossingOptions.fill_options(option, names, title_of)
	CrossingOptions.select_value(option, value)
	option.item_selected.connect(func(index: int) -> void: commit(key, String(option.get_item_metadata(index))))
	_add_row(caption, option)
	_keep_field(key, option)


## The option of a level crossing's protection or deck ([constant PROTECTION_KEY], [constant DECK_KEY]), or null.
func choice_option(key: String) -> OptionButton:
	return _fields.get(key) as OptionButton


## Whether the generator is a whole level crossing (T-280), which has sight triangles.
func is_level_crossing() -> bool:
	return String(_rule.get("kind", "")) == SystemsText.CROSSING and not String(_rule.get("protection", "")).is_empty()


## Shows what the road users see of the track, one sentence a line; none hides it.
func set_sight(sentences: PackedStringArray) -> void:
	_sight.text = "\n".join(sentences) if sentences.is_empty() else tr("Sight triangle") + "\n" + "\n".join(sentences)
	_sight.visible = not sentences.is_empty()


func sight_text() -> String:
	return _sight.text if _sight.visible else ""


func _fill_flags() -> void:
	var sentences := PackedStringArray()
	for flag: Variant in _generator.get("flags", []):
		var key := String(flag)
		var args: Dictionary = {}
		if String(_refusal.get("key", "")) == key and _refusal.get("args") is Dictionary:
			args = _refusal["args"]
		elif key == "rule.limit_missing":
			args = {"mode": String(_rule.get("mode", "")), "name": TranslationServer.translate("one of its limits")}
		sentences.append(SystemsText.sentence(key, args, key))
	var outdated: Array = _generator.get("outdated", [])
	if not outdated.is_empty():
		sentences.append(SystemsText.outdated_sentence(outdated))
	_rerun.visible = not outdated.is_empty()
	_flags.text = "\n".join(sentences)
	_flags.visible = not sentences.is_empty()


func _fill_places() -> void:
	_drop_children(_places)
	_go_buttons.clear()
	if _not_placed.is_empty():
		return
	_caption_in(_places, tr("Not placed"))
	for item: Dictionary in _not_placed:
		var row := HBoxContainer.new()
		var label := Label.new()
		label.text = SystemsText.not_placed_sentence(item, _designs)
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_child(label)
		var go := Button.new()
		go.text = tr("Go to")
		go.tooltip_text = tr("Move the station cursor to this place and frame it in 3D and in plan.")
		go.pressed.connect(_go.bind(item))
		row.add_child(go)
		_go_buttons.append(go)
		_places.add_child(row)


## Where a place not filled stands: its station when the reply gives one, else the middle of the generator's range on its design.
func place_station(item: Dictionary) -> Array:
	var slot := String(item.get("slot", ""))
	var design := SystemsText.slot_design(slot)
	var args: Dictionary = item.get("args", {}) if item.get("args") is Dictionary else {}
	if args.has("station"):
		return [design, float(args["station"])]
	for track: Dictionary in (_spec()["inputs"] as Dictionary).get("tracks", []):
		if String(track.get("design", "")) == design:
			return [design, 0.5 * (float(track.get("s_from", 0.0)) + float(track.get("s_to", 0.0)))]
	return [design, 0.0]


func _go(item: Dictionary) -> void:
	var at := place_station(item)
	go_requested.emit(String(at[0]), float(at[1]))


func _design_name(design_id: String) -> String:
	for design: Dictionary in _designs:
		if String(design.get("alignment_id", "")) == design_id:
			return String(design.get("name", design_id))
	return design_id.left(8)


func _caption(text: String) -> void:
	_caption_in(_rows, text)


func _caption_in(parent: Node, text: String) -> void:
	var label := Label.new()
	label.text = text
	label.theme_type_variation = &"PanelTitle"
	parent.add_child(label)


## A number's row. `value` is as shown; what is committed is the SI value of a parameter of `dimension`.
func _number(caption: String, key: String, value: float, decimals := -1, dimension := "") -> void:
	var number := NumberField.new()
	number.display_decimals = decimals
	_number_row(caption, key, value, number, dimension)


## The row of a range's station: metres, shown and typed as a chainage.
func _station(caption: String, key: String, value: float) -> void:
	_number_row(caption, key, value, StationField.new())


func _number_row(caption: String, key: String, value: float, number: NumberField, dimension := "") -> void:
	number.set_value(value)
	number.set_meta(&"shown", value)
	if key.begins_with(PARAMETER_PREFIX):
		number.minimum = 0.0
	_add_row(caption, number)
	_keep_field(key, number)
	number.text_submitted.connect(func(_text: String) -> void:
		if number.is_valid():
			commit(key, SystemsText.from_shown(dimension, number.value()))
		else:
			_show_error(key, tr("Type a number."))
			_put_back(key))


## The station name of a signs rule (T-287): committed on Enter, like a number.
func _station_name_row(value: String) -> void:
	var edit := LineEdit.new()
	edit.text = value
	edit.max_length = RuleDialog.STATION_NAME_LENGTH
	edit.placeholder_text = tr("Each platform's own name")
	edit.set_meta(&"shown", value)
	edit.text_submitted.connect(func(text: String) -> void: commit(STATION_NAME_KEY, text))
	_add_row(tr("Station name"), edit)
	_keep_field(STATION_NAME_KEY, edit)


## A row of the caption and its field; [method _keep_field] then names the field by its key.
func _add_row(caption: String, control: Control) -> void:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = caption
	label.tooltip_text = caption
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	label.custom_minimum_size = Vector2(CAPTION_WIDTH_PX, 0.0)
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	row.add_child(label)
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(control)
	_rows.add_child(row)


## Keeps the field of the row just added under `key`, with the label below it where a refusal is shown.
func _keep_field(key: String, control: Control) -> void:
	control.name = key.replace(".", "_")
	_fields[key] = control
	var error := Label.new()
	error.name = "Error_" + key.replace(".", "_")
	error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	error.theme_type_variation = &"ErrorLabel"
	error.visible = false
	_rows.add_child(error)
	_errors[key] = error


func _show_error(key: String, text: String) -> void:
	var label: Label = _errors.get(key)
	if label == null:
		_message.text = text
		return
	label.text = text
	label.visible = not text.is_empty()


func _clear_errors() -> void:
	for label: Label in _errors.values():
		label.text = ""
		label.visible = false
	_message.text = ""


## Puts the value the field showed before the edit back.
func _put_back(key: String) -> void:
	var control: Control = _fields.get(key)
	if control is NumberField:
		(control as NumberField).set_value(float(control.get_meta(&"shown", 0.0)))
	elif control is LineEdit:
		(control as LineEdit).text = String(control.get_meta(&"shown", ""))
	elif key == SIDE_KEY and control is OptionButton:
		(control as OptionButton).select(1 if int((_spec()["inputs"] as Dictionary).get("side", 1)) < 0 else 0)
	elif key == ROAD_KEY and control is OptionButton:
		var at := _road_ids.find(String((_spec()["inputs"] as Dictionary).get("road", "")))
		if at >= 0:
			(control as OptionButton).select(at)
	elif (key == PROTECTION_KEY or key == DECK_KEY) and control is OptionButton:
		CrossingOptions.select_value(control as OptionButton, _choice_of(key.trim_prefix("input.")))


func _status_request(method: String, params: Dictionary) -> IpcEnvelope:
	return await _send.call(method, params)


func _on_status(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type == "res":
		_refusal = {}
		_not_placed = (envelope.result.get("not_placed", []) as Array).duplicate(true)
	else:
		_refusal = envelope.error.duplicate(true)
		_not_placed = []
	_fill_flags()
	_fill_places()
	status_changed.emit()


## Takes `box`'s children out of it at once. They wait for their deletion in a hidden bin, so they never stand outside the tree.
func _drop_children(box: Node) -> void:
	for child: Node in box.get_children():
		box.remove_child(child)
		_bin.add_child(child)
		child.queue_free()

class_name RuleDialog
extends ConfirmationDialog
## The dialog of a rule kind (T-198, contract item 1): the rule, the inputs, the parameters and the limits the rule reads.
##
## - **The rule.** The picker lists the kind's rules of `rule.list` that serve the selected design's mode (all of the kind when none
##   does), each with its source (built-in or the project's), its licence and its description.
## - **The inputs.** The track ranges are picked by clicking a start and an end on a track in 3D or in plan ([signal pick_requested]: the
##   editor hides the dialog for the two clicks); each range's snapped stations are shown, and are editable, in km. Then the side, and for
##   a level crossing the road.
## - **The parameters**, typed by their dimension (a length, in metres), start at the rule's defaults.
## - **The limits** the rule reads from the active rule pack of its mode, read only; with no pack active, "No rule pack" and T-190's
##   offer of the example packs.
##
## Every change of the inputs or a parameter is offered to the ghost ([signal spec_changed]). OK sends one `generator.create`; the
## reply's objects are drawn from the patches it causes, so the dialog places nothing itself. A refusal is shown beside the field it
## concerns, from its key and arguments, and the dialog stays open.

## `generator.create` made the generator `generator_id`.
signal created(generator_id: String, envelope: IpcEnvelope)
## "Pick a range on a track" was pressed: the owner takes two clicks on a track and gives the range to [method add_range].
signal pick_requested()
## The inputs or a parameter changed: `params` are `generator.preview`'s (without `seq`), or empty while the inputs are incomplete.
signal spec_changed(params: Dictionary)
## An example pack was chosen for `mode` (the "No rule pack" offer).
signal example_chosen(mode: String, digest: String)

const FIELD_RULE := "rule"
const FIELD_TRACKS := "tracks"
const FIELD_SIDE := "side"
const FIELD_ROAD := "road"
const FIELD_LIMITS := "limits"
const FIELD_GENERAL := "general"
const PARAMETER_PREFIX := "parameter."
const REFUSAL_COLOUR := Color(1.0, 0.45, 0.42)
const CAPTION_WIDTH_PX := 150.0
const SIDE_LEFT := 1
const SIDE_RIGHT := -1

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params)

var _kind := ""
var _mode := ""
var _all_rules: Array = []
var _rules: Array[Dictionary] = []
var _designs: Array[Dictionary] = []
var _road_ids: Array[String] = []
var _tracks: Array[Dictionary] = []
var _active_pack := ""
var _examples: Array[Dictionary] = []
var _busy := false
var _body := VBoxContainer.new()
var _rule_pick := OptionButton.new()
var _rule_info := Label.new()
var _track_rows := VBoxContainer.new()
var _pick_button := Button.new()
var _side := OptionButton.new()
var _road_row: HBoxContainer
var _road := OptionButton.new()
var _parameter_rows := VBoxContainer.new()
var _bin := Control.new()
var _limit_rows := VBoxContainer.new()
var _pack_label := Label.new()
var _example_box := VBoxContainer.new()
var _fields := {}  # "parameter.<name>" -> NumberField; "track.<i>.from" / "track.<i>.to" -> NumberField
var _errors := {}  # field -> Label


func _init() -> void:
	min_size = Vector2i(560, 0)
	exclusive = false
	dialog_hide_on_ok = false
	ok_button_text = tr("Place")
	cancel_button_text = tr("Cancel")
	_bin.visible = false
	add_child(_bin, false, Node.INTERNAL_MODE_BACK)
	_build()
	confirmed.connect(func() -> void: submit())


# --- pure helpers (unit-tested) ----------------------------------------------------------------------------

## The field a refusal concerns, from its key and arguments: the track ranges, the side, the road, a parameter, the limits, or the
## dialog as a whole. `road` is the road design the inputs name.
static func field_of(key: String, args: Dictionary, road: String = "") -> String:
	match key:
		"rule.no_intersection":
			return FIELD_ROAD
		"rule.mode", "rule.track_missing":
			return FIELD_ROAD if not road.is_empty() and String(args.get("design", "")) == road else FIELD_TRACKS
		"rule.station_range", "rule.range_too_short", "rule.span_below_min":
			return FIELD_TRACKS
		"rule.inputs":
			if args.has("side"):
				return FIELD_SIDE
			return FIELD_TRACKS
		"rule.parameter":
			return PARAMETER_PREFIX + String(args.get("parameter", "")) if args.has("parameter") else FIELD_GENERAL
		"rule.limit_missing", "rule.limits_inconsistent":
			return FIELD_LIMITS
		"rule.unknown_rule", "rule.not_available":
			return FIELD_RULE
	return FIELD_GENERAL


## The rules of `kind` among `rules` (`rule.list` entries) that serve `mode`; all of the kind when none does, or when `mode` is "".
static func rules_for(rules: Array, kind: String, mode: String) -> Array[Dictionary]:
	var of_kind: Array[Dictionary] = []
	for rule: Dictionary in rules:
		if String(rule.get("kind", "")) == kind:
			of_kind.append(rule)
	if mode.is_empty():
		return of_kind
	var serving: Array[Dictionary] = of_kind.filter(func(rule: Dictionary) -> bool: return String(rule.get("mode", "")) == mode)
	return serving if not serving.is_empty() else of_kind


## The `generator.create` params of a rule generator.
static func create_params(rule_sha: String, tracks: Array, side: int, road: String, parameters: Dictionary) -> Dictionary:
	var inputs := {"tracks": [], "side": side}
	for track: Dictionary in tracks:
		(inputs["tracks"] as Array).append({"design": String(track["design"]), "s_from": float(track["s_from"]), "s_to": float(track["s_to"])})
	if not road.is_empty():
		inputs["road"] = road
	return {"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": rule_sha, "inputs": inputs}, "parameters": parameters.duplicate()}


# --- the dialog --------------------------------------------------------------------------------------------

## Opens the dialog of `kind`: `rules` are `rule.list`'s entries, `designs` the project's designs (`alignment_id`, `name`, `mode`), and
## `selected` the selected design, whose mode filters the rules.
func open_for(kind: String, rules: Array, designs: Array, selected: String = "") -> void:
	_kind = kind
	_all_rules = rules.duplicate(true)
	_designs.clear()
	for design: Dictionary in designs:
		_designs.append(design)
	_mode = ""
	for design: Dictionary in _designs:
		if String(design.get("alignment_id", "")) == selected:
			_mode = String(design.get("mode", ""))
	_rules = rules_for(rules, kind, _mode)
	_tracks.clear()
	title = tr("%s by rule") % SystemsText.kind_title(kind)
	_fill_tracks()
	_fill_rules()
	_fill_roads()
	_side.select(0)
	_clear_errors()
	_select_rule(0)
	popup_centered(Vector2i(560, 0))


func kind() -> String:
	return _kind


## The rule chosen, a `rule.list` entry, or an empty dictionary.
func rule() -> Dictionary:
	var at := _rule_pick.selected
	return _rules[at] if at >= 0 and at < _rules.size() else {}


func rules() -> Array[Dictionary]:
	return _rules


## The mode of the chosen rule: the mode whose active pack it reads.
func rule_mode() -> String:
	return String(rule().get("mode", ""))


## The item the pointer is snapped with while a range is picked: the first role's, which the rule places on a track.
func snap_ref() -> String:
	var places: Dictionary = rule().get("places", {})
	var roles := places.keys()
	roles.sort()
	return String(places[roles[0]]) if not roles.is_empty() else ""


func tracks() -> Array[Dictionary]:
	return _tracks


## Adds a picked range on `design`, from the lower to the higher station.
func add_range(design: String, s_a: float, s_b: float) -> void:
	_tracks.append({"design": design, "s_from": minf(s_a, s_b), "s_to": maxf(s_a, s_b)})
	_fill_tracks()
	_changed()


func remove_range(index: int) -> void:
	if index >= 0 and index < _tracks.size():
		_tracks.remove_at(index)
		_fill_tracks()
		_changed()


## The side the choice holds: +1 left, -1 right.
func side() -> int:
	return SIDE_RIGHT if _side.selected == 1 else SIDE_LEFT


func set_side(value: int) -> void:
	_side.select(1 if value < 0 else 0)
	_changed()


## The road design chosen (a level crossing), or "".
func road() -> String:
	if _kind != SystemsText.CROSSING or _road.selected < 0 or _road.selected >= _road_ids.size():
		return ""
	return _road_ids[_road.selected]


func set_road(design: String) -> void:
	var at := _road_ids.find(design)
	if at >= 0:
		_road.select(at)
		_changed()


## Each parameter's value, by name: the field's, else the rule's default.
func parameters() -> Dictionary:
	var out := {}
	for parameter: Dictionary in rule().get("parameters", []):
		var name_key := String(parameter.get("name", ""))
		var field: NumberField = _fields.get(PARAMETER_PREFIX + name_key)
		out[name_key] = field.value() if field != null else float(parameter.get("default", 0.0))
	return out


## `generator.create`'s params, or an empty dictionary while no rule is chosen or no range is picked.
func params() -> Dictionary:
	if rule().is_empty() or _tracks.is_empty():
		return {}
	return create_params(String(rule().get("sha256", "")), _tracks, side(), road(), parameters())


## Tells the dialog the active pack of the rule's mode (its name, or "" for none) and the example packs that serve the mode
## (`{name, hash}`), for the limits and the "No rule pack" offer.
func set_pack(active_name: String, examples: Array) -> void:
	_active_pack = active_name
	_examples.clear()
	for pack: Dictionary in examples:
		_examples.append(pack)
	_fill_limits()


func has_pack() -> bool:
	return not _active_pack.is_empty()


## Coroutine. OK: one `generator.create`. True when the backend made the generator; a refusal is shown beside its field.
func submit() -> bool:
	if _busy:
		return false
	_clear_errors()
	var sent := params()
	if sent.is_empty():
		_show_error(FIELD_TRACKS, tr("Pick a range on a track first."))
		return false
	_busy = true
	get_ok_button().disabled = true
	var envelope: IpcEnvelope = await requester.call("generator.create", sent)
	_busy = false
	get_ok_button().disabled = false
	if envelope == null:
		return false
	if envelope.type != "res":
		show_refusal(envelope.error)
		return false
	hide()
	created.emit(String(envelope.result.get("generator_id", "")), envelope)
	return true


## Shows a refusal beside the field its key concerns.
func show_refusal(error: Dictionary) -> void:
	var args: Dictionary = error.get("args", {}) if error.get("args") is Dictionary else {}
	_show_error(field_of(String(error.get("key", "")), args, road()), SystemsText.refusal(error))


## The refusal shown beside `field`, or "".
func error_text(field: String) -> String:
	var label: Label = _errors.get(field)
	return label.text if label != null and label.visible else ""


func rule_option() -> OptionButton:
	return _rule_pick


func rule_info() -> String:
	return _rule_info.text


func side_option() -> OptionButton:
	return _side


func road_option() -> OptionButton:
	return _road


func is_road_shown() -> bool:
	return _road_row.visible


func pick_button() -> Button:
	return _pick_button


## The field of a parameter, or of a range's station (`track.<i>.from`, `track.<i>.to`), or null.
func field(key: String) -> NumberField:
	return _fields.get(key)


## The texts of the limit rows, in the rule's order.
func limit_texts() -> PackedStringArray:
	var out := PackedStringArray()
	for child: Node in _limit_rows.get_children():
		if child is Label:
			out.append((child as Label).text)
	return out


func pack_text() -> String:
	return _pack_label.text


func example_buttons() -> Array[Button]:
	var out: Array[Button] = []
	for child: Node in _example_box.get_children():
		if child is Button:
			out.append(child as Button)
	return out


func _build() -> void:
	var scroll := ScrollContainer.new()
	scroll.name = "Scroll"
	scroll.custom_minimum_size = Vector2(540.0, 420.0)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	add_child(scroll)
	_body.name = "Body"
	_body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(_body)

	_rule_pick.name = "Rule"
	_rule_pick.tooltip_text = tr("The layout rule to run: a built-in example or one imported into the project.")
	_rule_pick.item_selected.connect(_select_rule)
	_row(tr("Rule"), _rule_pick)
	_rule_info.name = "RuleInfo"
	_rule_info.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_rule_info.add_theme_color_override(&"font_color", Color(0.72, 0.74, 0.78))
	_body.add_child(_rule_info)
	_error_label(FIELD_RULE)

	_caption(tr("Track ranges"))
	_track_rows.name = "Tracks"
	_body.add_child(_track_rows)
	_pick_button.name = "PickRange"
	_pick_button.text = tr("Pick a range on a track")
	_pick_button.tooltip_text = tr("Click the start and then the end of the range on a track, in 3D or in plan. Esc cancels.")
	_pick_button.pressed.connect(func() -> void: pick_requested.emit())
	_body.add_child(_pick_button)
	_error_label(FIELD_TRACKS)

	_side.name = "Side"
	_side.add_item(tr("Left"))
	_side.add_item(tr("Right"))
	_side.tooltip_text = tr("The side of the track the rule places on, looking along the stations.")
	_side.item_selected.connect(func(_index: int) -> void: _changed())
	_row(tr("Side"), _side)
	_error_label(FIELD_SIDE)

	_road.name = "Road"
	_road.tooltip_text = tr("The road design that crosses the track.")
	_road.item_selected.connect(func(_index: int) -> void: _changed())
	_road_row = _row(tr("Road"), _road)
	_error_label(FIELD_ROAD)

	_caption(tr("Parameters"))
	_parameter_rows.name = "Parameters"
	_body.add_child(_parameter_rows)

	_caption(tr("Limits from the rule pack"))
	_pack_label.name = "Pack"
	_pack_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_body.add_child(_pack_label)
	_limit_rows.name = "Limits"
	_body.add_child(_limit_rows)
	_example_box.name = "Examples"
	_body.add_child(_example_box)
	_error_label(FIELD_LIMITS)
	_error_label(FIELD_GENERAL)


func _row(caption: String, control: Control) -> HBoxContainer:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = caption
	label.custom_minimum_size = Vector2(CAPTION_WIDTH_PX, 0.0)
	row.add_child(label)
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(control)
	_body.add_child(row)
	return row


func _caption(text: String) -> void:
	var label := Label.new()
	label.text = text
	label.theme_type_variation = &"PanelTitle"
	_body.add_child(label)


func _error_label(field_key: String) -> void:
	var label := Label.new()
	label.name = "Error_" + field_key.replace(".", "_")
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.add_theme_color_override(&"font_color", REFUSAL_COLOUR)
	label.visible = false
	_body.add_child(label)
	_errors[field_key] = label


func _show_error(field_key: String, text: String) -> void:
	var label: Label = _errors.get(field_key)
	if label == null:
		label = _errors[FIELD_GENERAL]
	label.text = text
	label.visible = not text.is_empty()


func _clear_errors() -> void:
	for label: Label in _errors.values():
		label.text = ""
		label.visible = false


func _fill_rules() -> void:
	_rule_pick.clear()
	for rule_entry: Dictionary in _rules:
		_rule_pick.add_item(String(rule_entry.get("name", "")))
	_rule_pick.disabled = _rules.is_empty()


func _fill_roads() -> void:
	_road.clear()
	_road_ids.clear()
	for design: Dictionary in _designs:
		if SystemsText.ROAD_MODES.has(String(design.get("mode", ""))):
			_road.add_item(String(design.get("name", design.get("alignment_id", ""))))
			_road_ids.append(String(design.get("alignment_id", "")))
	_road_row.visible = _kind == SystemsText.CROSSING
	_road.disabled = _road_ids.is_empty()
	if _road_ids.is_empty():
		_road.add_item(tr("No road design in the project: draw one first"))
	_road.select(0)


func _select_rule(index: int) -> void:
	if index >= 0 and index < _rules.size():
		_rule_pick.select(index)
	var chosen := rule()
	var lines := PackedStringArray()
	if not chosen.is_empty():
		lines.append(tr("%s · %s · licence %s") % [SystemsText.source_title(String(chosen.get("source", ""))),
			SystemsText.mode_title(String(chosen.get("mode", ""))), String(chosen.get("licence", ""))])
		if not String(chosen.get("description", "")).is_empty():
			lines.append(String(chosen.get("description", "")))
	else:
		lines.append(tr("No rule of this kind serves this mode."))
	_rule_info.text = "\n".join(lines)
	_fill_parameters()
	_fill_limits()
	_changed()


func _fill_parameters() -> void:
	_drop_children(_parameter_rows)
	for key: String in _fields.keys():
		if key.begins_with(PARAMETER_PREFIX):
			_fields.erase(key)
			_errors.erase(key)
	for parameter: Dictionary in rule().get("parameters", []):
		var name_key := String(parameter.get("name", ""))
		var row := HBoxContainer.new()
		var label := Label.new()
		label.text = SystemsText.parameter_title(name_key)
		label.custom_minimum_size = Vector2(CAPTION_WIDTH_PX, 0.0)
		label.tooltip_text = name_key
		label.mouse_filter = Control.MOUSE_FILTER_PASS
		row.add_child(label)
		var number := NumberField.new()
		number.name = "Parameter_" + name_key
		number.minimum = 0.0
		number.set_value(float(parameter.get("default", 0.0)))
		number.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		number.tooltip_text = tr("The rule's default is %s.") % String(parameter.get("text", ""))
		number.value_edited.connect(func(_value: float) -> void: _changed())
		row.add_child(number)
		var unit := Label.new()
		unit.text = _unit_of(String(parameter.get("dimension", "")))
		row.add_child(unit)
		_parameter_rows.add_child(row)
		_fields[PARAMETER_PREFIX + name_key] = number
		var error := Label.new()
		error.name = "Error_parameter_" + name_key
		error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		error.add_theme_color_override(&"font_color", REFUSAL_COLOUR)
		error.visible = false
		_parameter_rows.add_child(error)
		_errors[PARAMETER_PREFIX + name_key] = error


static func _unit_of(dimension: String) -> String:
	match dimension:
		"length":
			return "m"
		"angle":
			return "°"
	return ""


func _fill_tracks() -> void:
	_drop_children(_track_rows)
	for key: String in _fields.keys():
		if key.begins_with("track."):
			_fields.erase(key)
	for index in _tracks.size():
		var track: Dictionary = _tracks[index]
		var row := HBoxContainer.new()
		row.name = "Track_%d" % index
		var label := Label.new()
		label.text = _design_name(String(track["design"]))
		label.custom_minimum_size = Vector2(CAPTION_WIDTH_PX - 10.0, 0.0)
		label.clip_text = true
		label.tooltip_text = label.text
		label.mouse_filter = Control.MOUSE_FILTER_PASS
		row.add_child(label)
		for end: String in ["from", "to"]:
			var caption := Label.new()
			caption.text = tr("to km")
			if end == "from":
				caption.text = tr("from km")
			row.add_child(caption)
			var number := NumberField.new()
			number.name = "Track_%d_%s" % [index, end]
			number.set_value(float(track["s_from" if end == "from" else "s_to"]) / 1000.0)
			number.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			number.tooltip_text = tr("The station in km, as snapped to the track; type another to move the end.")
			number.value_edited.connect(_on_station_edited.bind(index, end))
			row.add_child(number)
			_fields["track.%d.%s" % [index, end]] = number
		var remove := Button.new()
		remove.text = tr("Remove")
		remove.tooltip_text = tr("Remove this range.")
		remove.pressed.connect(remove_range.bind(index))
		row.add_child(remove)
		_track_rows.add_child(row)


func _design_name(design_id: String) -> String:
	for design: Dictionary in _designs:
		if String(design.get("alignment_id", "")) == design_id:
			return String(design.get("name", design_id))
	return design_id


func _on_station_edited(value: float, index: int, end: String) -> void:
	if index >= _tracks.size():
		return
	_tracks[index]["s_from" if end == "from" else "s_to"] = value * 1000.0
	_changed()


func _fill_limits() -> void:
	_drop_children(_limit_rows)
	_drop_children(_example_box)
	var mode := rule_mode()
	if _active_pack.is_empty():
		_pack_label.text = tr("No rule pack is active for %s: the rule has no limits to read, and nothing is placed. The packs below are examples with made-up values; the project's own rule pack governs.") % SystemsText.mode_title(mode)
		for pack: Dictionary in _examples:
			var button := Button.new()
			button.text = tr("Use the example pack “%s”") % String(pack.get("name", ""))
			button.tooltip_text = tr("Make this example pack the active pack of %s. Its values are made up.") % SystemsText.mode_title(mode)
			button.pressed.connect(func() -> void: example_chosen.emit(mode, String(pack.get("hash", ""))))
			_example_box.add_child(button)
	else:
		_pack_label.text = tr("Read from “%s”, the active pack of %s:") % [_active_pack, SystemsText.mode_title(mode)]
	for limit: Variant in rule().get("limits", []):
		var label := Label.new()
		label.text = tr("%s (%s)") % [SystemsText.limit_title(String(limit)), String(limit)]
		_limit_rows.add_child(label)


func _changed() -> void:
	spec_changed.emit(params())


## Takes `box`'s children out of it at once. They wait for their deletion in a hidden bin, so they never stand outside the tree.
func _drop_children(box: Node) -> void:
	for child: Node in box.get_children():
		box.remove_child(child)
		_bin.add_child(child)
		child.queue_free()

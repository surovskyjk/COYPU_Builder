class_name RuleDialog
extends ConfirmationDialog
## The dialog of a rule kind (T-198, contract item 1): the rule, the inputs, the parameters and the limits the rule reads.
##
## - **The rule.** The picker lists the kind's rules of `rule.list` that serve the selected design's mode (all of the kind when none
##   does), each with its source (built-in or the project's), its licence and its description.
## - **The inputs.** The track ranges are picked by clicking a start and an end on a track in 3D or in plan ([signal pick_requested]: the
##   editor hides the dialog for the two clicks); each range's snapped stations are shown, and are editable, in km. Then the side, and for
##   a level crossing the road.
## - **The parameters**, typed by their dimension (a length, in metres), start at the rule's defaults. A parameter whose default the rule's
##   `sources:` names (`ParameterDTO.source`, T-268) has its source in its caption's tooltip ([SourceText]), a small **typical** tag for
##   a typical value, and **overridden** while its value is another than the default, as the object Inspector shows them.
## - **The limits** the rule reads from the active rule pack of its mode, read only; with no pack active, "No rule pack" and T-190's
##   offer of the example packs.
##
## Every change of the inputs or a parameter is offered to the ghost ([signal spec_changed]). OK sends one `generator.create`; the
## reply's objects are drawn from the patches it causes, so the dialog places nothing itself. A refusal is shown beside the field it
## concerns, from its key and arguments, and the dialog stays open.
##
## T-264: the posts kind chooses the kilometre posts, the hectometre posts or both (`roles`) and the item each places (`places`); a
## catenary takes its mast offsets per station range (`offsets`) and keeps its masts off platforms and structures by a clearance
## (`avoid`, `clearance`). "Whole design" adds the selected design's whole range. [method open_for_generator] opens the dialog on a
## generator the dialog made, and OK then sends one `generator.set` of its spec and parameters: one undo step either way.
##
## T-287: the signs kind ticks the boards it places (`roles`, of those the rule has an item for) and may name the station
## (`station_name`); a speed parameter is shown in km/h. It opens on the right-hand side.

## `generator.create` made the generator `generator_id`.
signal created(generator_id: String, envelope: IpcEnvelope)
## `generator.set` changed the generator `generator_id` (the dialog was opened on it, T-264).
signal updated(generator_id: String, envelope: IpcEnvelope)
## "Pick a range on a track" was pressed: the owner takes two clicks on a track and gives the range to [method add_range].
signal pick_requested()
## The inputs or a parameter changed: `params` are `generator.preview`'s (without `seq`), or empty while the inputs are incomplete.
signal spec_changed(params: Dictionary)
## "Pick in the view" of a level crossing was pressed (T-280): the owner takes a click on a marked place and calls [method choose_place].
signal place_pick_requested()
## An example pack was chosen for `mode` (the "No rule pack" offer).
signal example_chosen(mode: String, digest: String)

const FIELD_RULE := "rule"
const FIELD_TRACKS := "tracks"
const FIELD_SIDE := "side"
const FIELD_ROAD := "road"
const FIELD_LIMITS := "limits"
const FIELD_GENERAL := "general"
const FIELD_POSTS := "posts"
const FIELD_OFFSETS := "offsets"
const FIELD_AVOID := "avoid"
const FIELD_SIGNS := "signs"
const PARAMETER_PREFIX := "parameter."
const REFUSAL_COLOUR := Color(1.0, 0.45, 0.42)
const CAPTION_WIDTH_PX := 150.0
const SIDE_LEFT := 1
const SIDE_RIGHT := -1
const ROLE_KILOMETRE := "kilometre"
const ROLE_HECTOMETRE := "hectometre"
## The roles of a posts rule the dialog offers an item for, in order.
const POST_ROLES: Array[String] = [ROLE_KILOMETRE, ROLE_HECTOMETRE]
## The boards a signs rule may place, in the order the dialog lists them.
const SIGN_ROLES: Array[String] = ["speed", "warning", "gradient", "station_name"]
const STATION_NAME_LENGTH := 200
## The choices of the posts' kind, in the order the option lists them.
enum Posts { BOTH, KILOMETRE, HECTOMETRE }
## The clearance a catenary keeps from an obstacle when the generator names none (the backend's `AVOID_MARGIN_M`).
const DEFAULT_CLEARANCE_M := 1.0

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
var _selected := ""
var _generator_id := ""
var _whole_button := Button.new()
var _items: Array[Dictionary] = []
var _posts_box := VBoxContainer.new()
var _posts_kind := OptionButton.new()
var _item_picks := {}  # role -> OptionButton
var _item_refs := {}  # role -> Array[String], "" first: the rule's own
var _catenary_box := VBoxContainer.new()
var _offset_rows := VBoxContainer.new()
var _offsets: Array[Dictionary] = []  # {design, s_from, s_to, offset}
var _add_offset := Button.new()
var _avoid := CheckBox.new()
var _clearance := NumberField.new()
var _crossing := CrossingOptions.new()
var _signs_box := VBoxContainer.new()
var _sign_checks := {}  # role -> CheckBox
var _station_name := LineEdit.new()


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
		"rule.station_range", "rule.range_too_short", "rule.span_below_min", "rule.platform_missing":
			return FIELD_TRACKS
		"rule.inputs":
			if args.has("side"):
				return FIELD_SIDE
			return FIELD_TRACKS
		"rule.parameter":
			if String(args.get("parameter", "")) == "clearance":
				return FIELD_AVOID
			return PARAMETER_PREFIX + String(args.get("parameter", "")) if args.has("parameter") else FIELD_GENERAL
		"rule.role":
			return FIELD_SIGNS if SIGN_ROLES.has(String(args.get("role", ""))) else FIELD_POSTS
		"rule.sign_parameter", "rule.sign_no_speed":
			return FIELD_SIGNS
		"rule.limit_missing", "rule.limits_inconsistent":
			return FIELD_LIMITS
		"rule.unknown_rule", "rule.not_available":
			return FIELD_RULE
	return FIELD_GENERAL


## The rules of `kind` among `rules` (`rule.list` entries) that serve `mode`; all of the kind when `mode` is "". None is offered for a mode
## it does not serve: the backend would refuse it (T-300).
static func rules_for(rules: Array, kind: String, mode: String) -> Array[Dictionary]:
	var of_kind: Array[Dictionary] = []
	for rule: Dictionary in rules:
		if String(rule.get("kind", "")) == kind:
			of_kind.append(rule)
	if mode.is_empty():
		return of_kind
	return of_kind.filter(func(rule: Dictionary) -> bool: return String(rule.get("mode", "")) == mode)


## The `generator.create` params of a rule generator. `extra` holds the inputs a kind adds (T-264): `roles`, `places`, `offsets`, `avoid`
## and `clearance`, each only when it is set.
static func create_params(rule_sha: String, tracks: Array, side: int, road: String, parameters: Dictionary, extra: Dictionary = {}) -> Dictionary:
	var inputs := {"tracks": [], "side": side}
	for track: Dictionary in tracks:
		(inputs["tracks"] as Array).append({"design": String(track["design"]), "s_from": float(track["s_from"]), "s_to": float(track["s_to"])})
	if not road.is_empty():
		inputs["road"] = road
	for key: String in extra:
		inputs[key] = extra[key]
	return {"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": rule_sha, "inputs": inputs}, "parameters": parameters.duplicate()}


## The roles a posts run places for the kind's choice ([enum Posts]): none named for both, which places every role.
static func posts_roles(choice: int) -> Array[String]:
	var roles: Array[String] = []
	match choice:
		Posts.KILOMETRE:
			roles.append(ROLE_KILOMETRE)
		Posts.HECTOMETRE:
			roles.append(ROLE_HECTOMETRE)
	return roles


## The choice ([enum Posts]) of a generator's `roles`.
static func posts_choice(roles: Array) -> int:
	if roles.size() == 1 and String(roles[0]) == ROLE_KILOMETRE:
		return Posts.KILOMETRE
	if roles.size() == 1 and String(roles[0]) == ROLE_HECTOMETRE:
		return Posts.HECTOMETRE
	return Posts.BOTH


# --- the dialog --------------------------------------------------------------------------------------------

## Opens the dialog of `kind`: `rules` are `rule.list`'s entries, `designs` the project's designs (`alignment_id`, `name`, `mode`), and
## `selected` the selected design, whose mode filters the rules.
func open_for(kind: String, rules: Array, designs: Array, selected: String = "") -> void:
	_kind = kind
	_generator_id = ""
	_selected = selected
	_whole_button.disabled = selected.is_empty()
	_offsets.clear()
	_all_rules = rules.duplicate(true)
	_designs.clear()
	for design: Dictionary in designs:
		_designs.append(design)
	_mode = ""
	for design: Dictionary in _designs:
		if String(design.get("alignment_id", "")) == selected:
			_mode = String(design.get("mode", ""))
	if kind == SystemsText.CROSSING and SystemsText.ROAD_MODES.has(_mode):
		_mode = ""  # a crossing's rule serves its track's mode, not the road's
	_rules = rules_for(rules, kind, _mode)
	_tracks.clear()
	title = tr("%s by rule") % SystemsText.kind_title(kind)
	_fill_tracks()
	_fill_rules()
	_fill_roads()
	_side.select(1 if kind == SystemsText.SIGNS else 0)
	_set_signs([], "")
	_avoid.set_pressed_no_signal(false)
	_clearance.set_value(DEFAULT_CLEARANCE_M)
	_posts_kind.select(Posts.BOTH)
	ok_button_text = tr("Place")
	_clear_errors()
	_crossing.set_candidates([])
	_select_rule(default_rule(_rules))
	_fill_offsets()
	popup_centered(Vector2i(560, 0))


## Opens the dialog on `generator` (an `object.list` rule generator) to edit it (T-264): its rule (one of `rules`), its inputs and its
## parameters. OK sends one `generator.set` of the spec and the parameters.
func open_for_generator(generator: Dictionary, rules: Array, designs: Array) -> void:
	var sha := SystemsText.rule_sha(generator)
	var entry := {}
	for found: Dictionary in rules:
		if String(found.get("sha256", "")) == sha:
			entry = found
	_kind = String(entry.get("kind", ""))
	_generator_id = String(generator.get("id", ""))
	_all_rules = rules.duplicate(true)
	_designs.clear()
	for design: Dictionary in designs:
		_designs.append(design)
	_rules.clear()
	if not entry.is_empty():
		_rules.append(entry)
	_mode = String(entry.get("mode", ""))
	var spec: Dictionary = generator.get("spec", {}) if generator.get("spec") is Dictionary else {}
	var inputs: Dictionary = spec.get("inputs", {}) if spec.get("inputs") is Dictionary else {}
	_tracks.clear()
	for track: Variant in inputs.get("tracks", []):
		if track is Dictionary:
			_tracks.append({"design": String(track.get("design", "")), "s_from": float(track.get("s_from", 0.0)),
				"s_to": float(track.get("s_to", 0.0))})
	_selected = String(_tracks[0]["design"]) if not _tracks.is_empty() else ""
	_whole_button.disabled = _selected.is_empty()
	_offsets.clear()
	for offset: Variant in inputs.get("offsets", []):
		if offset is Dictionary:
			_offsets.append({"design": String(offset.get("design", "")), "s_from": float(offset.get("s_from", 0.0)),
				"s_to": float(offset.get("s_to", 0.0)), "offset": float(offset.get("offset", 0.0))})
	title = tr("Edit %s") % SystemsText.kind_title(_kind)
	ok_button_text = tr("Apply")
	_fill_tracks()
	_fill_rules()
	_fill_roads()
	_side.select(1 if float(inputs.get("side", 1)) < 0.0 else 0)
	var road_id := String(inputs.get("road", "")) if inputs.get("road") != null else ""
	if not road_id.is_empty() and _road_ids.has(road_id):
		_road.select(_road_ids.find(road_id))
	_clear_errors()
	_select_rule(0)
	var own: Dictionary = generator.get("parameters", {}) if generator.get("parameters") is Dictionary else {}
	for name_key: String in own:
		var number: NumberField = _fields.get(PARAMETER_PREFIX + name_key)
		if number != null:
			number.set_value(SystemsText.to_shown(_dimension_of(name_key), float(own[name_key])))
			for parameter: Dictionary in rule().get("parameters", []):
				if String(parameter.get("name", "")) == name_key and parameter_row(name_key) != null:
					_mark_source(parameter_row(name_key), parameter, float(own[name_key]))
	_set_signs(inputs.get("roles", []) as Array, String(inputs.get("station_name", "")))
	_avoid.set_pressed_no_signal(bool(inputs.get("avoid", false)))
	var clearance: Variant = inputs.get("clearance")
	_clearance.set_value(float(clearance) if clearance != null else DEFAULT_CLEARANCE_M)
	_posts_kind.select(posts_choice(inputs.get("roles", []) as Array))
	var places: Dictionary = inputs.get("places", {}) if inputs.get("places") is Dictionary else {}
	for role: String in POST_ROLES:
		var pick: OptionButton = _item_picks[role]
		var refs: Array = _item_refs.get(role, [""])
		var at := refs.find(String(places.get(role, "")))
		pick.select(at if at >= 0 else 0)
	_crossing.set_candidates([])
	_crossing.set_inputs(inputs)
	_fill_offsets()
	_apply_kind()
	_changed()
	popup_centered(Vector2i(560, 0))


## The generator the dialog edits, or "" while it makes a new one.
func generator_id() -> String:
	return _generator_id


## The items a posts role may place instead of the rule's own (`catalogue.list` entries): the track-anchored equipment.
func set_items(entries: Array) -> void:
	_items.clear()
	for entry: Variant in entries:
		if entry is Dictionary and String((entry as Dictionary).get("anchoring", "")) == "lrs" \
				and String((entry as Dictionary).get("definition", "item")) == "item" \
				and String((entry as Dictionary).get("kind", "")) == "equipment":
			_items.append(entry)
	_fill_items()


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


## Adds a picked range on `design`, from the lower to the higher station. With no rule for the selected design's mode, the rules of the
## picked design's mode are offered.
func add_range(design: String, s_a: float, s_b: float) -> void:
	if _rules.is_empty():
		for known: Dictionary in _designs:
			if String(known.get("alignment_id", "")) == design:
				_offer_mode(String(known.get("mode", "")))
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
		var default := float(parameter.get("default", 0.0))
		var dimension := String(parameter.get("dimension", ""))
		out[name_key] = default
		if field != null and not is_equal_approx(field.value(), SystemsText.to_shown(dimension, default)):
			out[name_key] = SystemsText.from_shown(dimension, field.value())
	return out


func _dimension_of(name_key: String) -> String:
	for parameter: Dictionary in rule().get("parameters", []):
		if String(parameter.get("name", "")) == name_key:
			return String(parameter.get("dimension", ""))
	return ""


## `generator.create`'s params, or an empty dictionary while no rule is chosen or no range is picked.
func params() -> Dictionary:
	if rule().is_empty() or _tracks.is_empty() or (_kind == SystemsText.SIGNS and sign_roles().is_empty()):
		return {}
	return create_params(String(rule().get("sha256", "")), _tracks, side(), road(), parameters(), extra_inputs())


## The inputs the kind adds (T-264): a posts rule's `roles` and `places`, a catenary's `offsets`, `avoid` and `clearance`, each only when
## it is set.
func extra_inputs() -> Dictionary:
	var out := {}
	if _kind == SystemsText.POSTS:
		var roles := posts_roles(_posts_kind.selected)
		if not roles.is_empty():
			out["roles"] = roles
		var places := {}
		for role: String in POST_ROLES:
			var ref := item_ref(role)
			if not ref.is_empty() and (roles.is_empty() or roles.has(role)):
				places[role] = ref
		if not places.is_empty():
			out["places"] = places
	elif _kind == SystemsText.CATENARY:
		if not _offsets.is_empty():
			out["offsets"] = _offsets.duplicate(true)
		if _avoid.button_pressed:
			out["avoid"] = true
			out["clearance"] = _clearance.value()
	elif _kind == SystemsText.CROSSING:
		out.merge(_crossing.inputs())
	elif _kind == SystemsText.SIGNS:
		if sign_roles() != _offered_signs():
			out["roles"] = sign_roles()
		if not station_name().is_empty() and sign_roles().has("station_name"):
			out["station_name"] = station_name()
	return out


## The rule a new generator starts with: a whole level crossing (T-280) before a bare deck and barriers, the project's own before the
## example; for another kind the first.
static func default_rule(rules: Array[Dictionary]) -> int:
	var found := -1
	for index in rules.size():
		if String(rules[index].get("protection", "")).is_empty():
			continue
		if String(rules[index].get("source", "")) == "project":
			return index
		if found < 0:
			found = index
	return maxi(found, 0)


func crossing_options() -> CrossingOptions:
	return _crossing


## Takes the places where the roads cross the tracks (`crossing.candidates`).
func set_candidates(candidates: Array) -> void:
	_crossing.set_candidates(candidates)
	_crossing.show_place(road(), _tracks)


## Chooses the place `index` of the candidates, as a click on its mark does.
func choose_place(index: int) -> void:
	_crossing.choose(index)


## The inputs of a chosen place: its tracks, its road, the road's width, and a rule of its mode when the chosen one serves another.
func _on_candidate(candidate: Dictionary) -> void:
	var mode := String(candidate.get("mode", ""))
	if _generator_id.is_empty() and rule_mode() != mode:
		_offer_mode(mode)
	_tracks.clear()
	for track: Dictionary in candidate.get("tracks", []):
		_tracks.append({"design": String(track.get("design_id", "")), "s_from": float(track.get("s_from", 0.0)), "s_to": float(track.get("s_to", 0.0))})
	_fill_tracks()
	var at := _road_ids.find(String(candidate.get("road_id", "")))
	if at >= 0:
		_road.select(at)
	var width: NumberField = _fields.get(PARAMETER_PREFIX + "road_width")
	if width != null and float(candidate.get("road_width", 0.0)) > 0.0:
		width.set_value(snappedf(float(candidate["road_width"]), 0.01))
	_clear_errors()
	_changed()


## The boards the rule has an item for, in order.
func _offered_signs() -> Array[String]:
	var places: Dictionary = rule().get("places", {}) if rule().get("places") is Dictionary else {}
	return SIGN_ROLES.filter(func(role: String) -> bool: return places.has(role))


## The boards ticked, of those the rule has an item for.
func sign_roles() -> Array[String]:
	return _offered_signs().filter(func(role: String) -> bool: return (_sign_checks[role] as CheckBox).button_pressed)


func sign_check(role: String) -> CheckBox:
	return _sign_checks.get(role)


func station_name() -> String:
	return _station_name.text.strip_edges()


func station_name_edit() -> LineEdit:
	return _station_name


func is_signs_shown() -> bool:
	return _signs_box.visible


## Ticks the boards of a generator's `roles` (none named: every one) and shows its station name.
func _set_signs(roles: Array, station: String) -> void:
	for role: String in SIGN_ROLES:
		(_sign_checks[role] as CheckBox).set_pressed_no_signal(roles.is_empty() or roles.has(role))
	_station_name.text = station


## The item `role` places instead of the rule's own (its SHA-256), or "" for the rule's own.
func item_ref(role: String) -> String:
	var pick: OptionButton = _item_picks.get(role)
	var refs: Array = _item_refs.get(role, [])
	if pick == null or pick.selected < 0 or pick.selected >= refs.size():
		return ""
	return String(refs[pick.selected])


## Chooses the item `role` places: a SHA-256 of [method set_items]'s entries, or "" for the rule's own.
func set_item(role: String, sha256: String) -> void:
	var refs: Array = _item_refs.get(role, [])
	var at := refs.find(sha256)
	if at >= 0:
		(_item_picks[role] as OptionButton).select(at)
		_changed()


func posts_option() -> OptionButton:
	return _posts_kind


func set_posts(choice: int) -> void:
	_posts_kind.select(choice)
	_apply_kind()
	_changed()


func item_option(role: String) -> OptionButton:
	return _item_picks.get(role)


func is_posts_shown() -> bool:
	return _posts_box.visible


func is_catenary_shown() -> bool:
	return _catenary_box.visible


## The offsets per station range (`{design, s_from, s_to, offset}`, stations in metres).
func offsets() -> Array[Dictionary]:
	return _offsets


## Adds an offset of the masts over a station range of `design` (stations in metres).
func add_offset(design: String, s_from: float, s_to: float, offset: float) -> void:
	_offsets.append({"design": design, "s_from": minf(s_from, s_to), "s_to": maxf(s_from, s_to), "offset": offset})
	_fill_offsets()
	_changed()


func remove_offset(index: int) -> void:
	if index >= 0 and index < _offsets.size():
		_offsets.remove_at(index)
		_fill_offsets()
		_changed()


func add_offset_button() -> Button:
	return _add_offset


func avoid_check() -> CheckBox:
	return _avoid


func clearance_field() -> NumberField:
	return _clearance


func set_avoid(on: bool, clearance: float = DEFAULT_CLEARANCE_M) -> void:
	_avoid.set_pressed_no_signal(on)
	_clearance.set_value(clearance)
	_clearance.editable = on
	_changed()


func whole_button() -> Button:
	return _whole_button


## Adds the whole range of the selected design (its first to its last station); nothing when no design is selected.
func add_whole_design() -> void:
	for design: Dictionary in _designs:
		if String(design.get("alignment_id", "")) == _selected and design.has("station_start") and design.has("station_end"):
			add_range(_selected, float(design["station_start"]), float(design["station_end"]))
			return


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
	if _kind == SystemsText.SIGNS and not rule().is_empty() and sign_roles().is_empty():
		_show_error(FIELD_SIGNS, tr("Tick at least one kind of board."))
		return false
	if sent.is_empty():
		_show_error(FIELD_TRACKS, tr("Pick a range on a track first."))
		return false
	_busy = true
	get_ok_button().disabled = true
	var method := "generator.create"
	if not _generator_id.is_empty():
		method = "generator.set"
		sent = {"id": _generator_id, "spec": sent["spec"], "parameters": sent["parameters"]}
	var envelope: IpcEnvelope = await requester.call(method, sent)
	_busy = false
	get_ok_button().disabled = rule().is_empty()
	if envelope == null:
		return false
	if envelope.type != "res":
		show_refusal(envelope.error)
		return false
	hide()
	if _generator_id.is_empty():
		created.emit(String(envelope.result.get("generator_id", "")), envelope)
	else:
		updated.emit(_generator_id, envelope)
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
	_body.add_child(_crossing)  # a chosen place fills the tracks and the road below it
	_crossing.candidate_chosen.connect(_on_candidate)
	_crossing.edited.connect(_changed)
	_crossing.pick_requested.connect(func() -> void: place_pick_requested.emit())

	_caption(tr("Track ranges"))
	_track_rows.name = "Tracks"
	_body.add_child(_track_rows)
	_pick_button.name = "PickRange"
	_pick_button.text = tr("Pick a range on a track")
	_pick_button.tooltip_text = tr("Click the start and then the end of the range on a track, in 3D or in plan. Esc cancels.")
	_pick_button.pressed.connect(func() -> void: pick_requested.emit())
	var pick_row := HBoxContainer.new()
	pick_row.add_child(_pick_button)
	_whole_button.name = "WholeDesign"
	_whole_button.text = tr("Whole design")
	_whole_button.tooltip_text = tr("Add the whole length of the selected design as a range.")
	_whole_button.pressed.connect(add_whole_design)
	pick_row.add_child(_whole_button)
	_body.add_child(pick_row)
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
	_build_posts()
	_build_catenary()
	_build_signs()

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


func _row(caption: String, control: Control, parent: Container = null) -> HBoxContainer:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = caption
	label.custom_minimum_size = Vector2(CAPTION_WIDTH_PX, 0.0)
	row.add_child(label)
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(control)
	(parent if parent != null else _body).add_child(row)
	return row


## The posts' part (T-264): which posts, and the item each places.
func _build_posts() -> void:
	_posts_box.name = "PostsOptions"
	_body.add_child(_posts_box)
	_posts_kind.name = "PostsKind"
	_posts_kind.add_item(tr("Kilometre and hectometre posts"), Posts.BOTH)
	_posts_kind.add_item(tr("Kilometre posts"), Posts.KILOMETRE)
	_posts_kind.add_item(tr("Hectometre posts"), Posts.HECTOMETRE)
	_posts_kind.tooltip_text = tr("Which posts the rule places along the range.")
	_posts_kind.item_selected.connect(func(_index: int) -> void:
		_apply_kind()
		_changed())
	_row(tr("Posts"), _posts_kind, _posts_box)
	for role: String in POST_ROLES:
		var pick := OptionButton.new()
		pick.name = "Item_" + role
		pick.fit_to_longest_item = false
		pick.clip_text = true
		pick.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		pick.custom_minimum_size = Vector2(240.0, 0.0)
		pick.item_selected.connect(func(index: int) -> void:
			pick.tooltip_text = pick.get_item_text(index)
			_changed())
		_item_picks[role] = pick
		_row(_item_caption(role), pick, _posts_box)
	_error_label_in(_posts_box, FIELD_POSTS)
	_fill_items()


func _item_caption(role: String) -> String:
	match role:
		ROLE_KILOMETRE:
			return tr("Kilometre post item")
	return tr("Hectometre post item")


func _offset_caption(end: String) -> String:
	match end:
		"from":
			return tr("from km")
		"to":
			return tr("to km")
	return tr("offset m")


## The catenary's part (T-264): the offsets per station range, and keeping the masts off platforms and structures.
func _build_catenary() -> void:
	_catenary_box.name = "CatenaryOptions"
	_body.add_child(_catenary_box)
	var caption := Label.new()
	caption.text = tr("Mast offsets by station range")
	caption.theme_type_variation = &"PanelTitle"
	_catenary_box.add_child(caption)
	_offset_rows.name = "Offsets"
	_catenary_box.add_child(_offset_rows)
	_add_offset.name = "AddOffset"
	_add_offset.text = tr("Add an offset range")
	_add_offset.tooltip_text = tr("The masts between two stations stand at another offset from the track centre than the rule's mast offset.")
	_add_offset.pressed.connect(_on_add_offset)
	_catenary_box.add_child(_add_offset)
	_error_label_in(_catenary_box, FIELD_OFFSETS)
	_avoid.name = "Avoid"
	_avoid.text = tr("Keep masts off platforms and structures")
	_avoid.tooltip_text = tr("A mast that would stand on a platform or a structure on its track, or nearer to it than the clearance, is moved along the track.")
	_avoid.toggled.connect(func(on: bool) -> void:
		_clearance.editable = on
		_changed())
	_catenary_box.add_child(_avoid)
	_clearance.name = "Clearance"
	_clearance.minimum = 0.0
	_clearance.set_value(DEFAULT_CLEARANCE_M)
	_clearance.editable = false
	_clearance.tooltip_text = tr("How far a mast keeps from a platform or a structure, in metres.")
	_clearance.value_edited.connect(func(_value: float) -> void: _changed())
	var row := _row(tr("Clearance [m]"), _clearance, _catenary_box)
	row.name = "ClearanceRow"
	_error_label_in(_catenary_box, FIELD_AVOID)


## The signs' part (T-287): which boards, and the name the station boards show.
func _build_signs() -> void:
	_signs_box.name = "SignsOptions"
	_body.add_child(_signs_box)
	var caption := Label.new()
	caption.text = tr("Boards")
	caption.theme_type_variation = &"PanelTitle"
	_signs_box.add_child(caption)
	var grid := GridContainer.new()
	grid.columns = 2
	_signs_box.add_child(grid)
	for role: String in SIGN_ROLES:
		var check := CheckBox.new()
		check.name = "Sign_" + role
		check.text = _sign_caption(role)
		check.tooltip_text = _sign_tip(role)
		check.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		check.toggled.connect(func(_on: bool) -> void:
			_apply_kind()
			_changed())
		grid.add_child(check)
		_sign_checks[role] = check
	_station_name.name = "StationName"
	_station_name.max_length = STATION_NAME_LENGTH
	_station_name.placeholder_text = tr("Each platform's own name")
	_station_name.tooltip_text = tr("The name on the station boards. Empty: the name of the platform's generator.")
	_station_name.text_changed.connect(func(_text: String) -> void: _changed())
	_row(tr("Station name"), _station_name, _signs_box)
	_error_label_in(_signs_box, FIELD_SIGNS)


func _sign_caption(role: String) -> String:
	match role:
		"speed":
			return tr("Speed boards")
		"warning":
			return tr("Speed warning boards")
		"gradient":
			return tr("Gradient boards")
	return tr("Station name boards")


func _sign_tip(role: String) -> String:
	match role:
		"speed":
			return tr("At every change of the speed, for both directions. The speed follows from the curves, the cant, the rule pack and the line speed.")
		"warning":
			return tr("The warning distance before every place where the speed falls.")
		"gradient":
			return tr("At every change of the gradient, for both directions.")
	return tr("At both ends of each platform on the range.")


func _error_label_in(parent: Node, field_key: String) -> void:
	var label := Label.new()
	label.name = "Error_" + field_key.replace(".", "_")
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.add_theme_color_override(&"font_color", REFUSAL_COLOUR)
	label.visible = false
	parent.add_child(label)
	_errors[field_key] = label


func _fill_items() -> void:
	for role: String in POST_ROLES:
		var pick: OptionButton = _item_picks.get(role)
		if pick == null:
			continue
		var kept := item_ref(role)
		pick.clear()
		var refs: Array[String] = [""]
		var places: Dictionary = rule().get("places", {}) if rule().get("places") is Dictionary else {}
		var own := String(places.get(role, ""))
		pick.add_item(tr("The rule's own (%s)") % own if not own.is_empty() else tr("The rule's own"))
		for entry: Dictionary in _items:
			pick.add_item(String(entry.get("name", "")))
			refs.append(String(entry.get("sha256", "")))
		_item_refs[role] = refs
		var at := refs.find(kept)
		pick.select(at if at >= 0 else 0)
		pick.tooltip_text = pick.get_item_text(pick.selected)


func _apply_kind() -> void:
	_posts_box.visible = _kind == SystemsText.POSTS
	_catenary_box.visible = _kind == SystemsText.CATENARY
	_crossing.visible = _kind == SystemsText.CROSSING
	_signs_box.visible = _kind == SystemsText.SIGNS
	for role: String in SIGN_ROLES:
		(_sign_checks[role] as CheckBox).visible = _offered_signs().has(role)
	(_station_name.get_parent() as Control).visible = sign_roles().has("station_name")
	var roles := posts_roles(_posts_kind.selected)
	for role: String in POST_ROLES:
		var pick: OptionButton = _item_picks[role]
		(pick.get_parent() as Control).visible = roles.is_empty() or roles.has(role)
	_clearance.editable = _avoid.button_pressed


func _on_add_offset() -> void:
	if _tracks.is_empty():
		_show_error(FIELD_OFFSETS, tr("Pick a range on a track first."))
		return
	var track: Dictionary = _tracks[0]
	var mast := 0.0
	for parameter: Dictionary in rule().get("parameters", []):
		if String(parameter.get("name", "")) == "mast_offset":
			mast = float(parameters().get("mast_offset", parameter.get("default", 0.0)))
	add_offset(String(track["design"]), float(track["s_from"]), float(track["s_to"]), mast)


func _fill_offsets() -> void:
	_drop_children(_offset_rows)
	for key: String in _fields.keys():
		if key.begins_with("offset."):
			_fields.erase(key)
	for index in _offsets.size():
		var offset: Dictionary = _offsets[index]
		var row := HBoxContainer.new()
		row.name = "Offset_%d" % index
		var label := Label.new()
		label.text = _design_name(String(offset["design"]))
		label.custom_minimum_size = Vector2(90.0, 0.0)
		label.clip_text = true
		label.tooltip_text = label.text
		label.mouse_filter = Control.MOUSE_FILTER_PASS
		row.add_child(label)
		for end: String in ["from", "to", "offset"]:
			var caption := Label.new()
			caption.text = _offset_caption(end)
			row.add_child(caption)
			var number := NumberField.new()
			number.name = "Offset_%d_%s" % [index, end]
			if end == "offset":
				number.set_value(float(offset["offset"]))
				number.tooltip_text = tr("The masts' offset from the track centre over the range, in metres.")
			else:
				number.set_value(float(offset["s_from" if end == "from" else "s_to"]) / 1000.0)
				number.tooltip_text = tr("The station in km.")
			number.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			number.value_edited.connect(_on_offset_edited.bind(index, end))
			row.add_child(number)
			_fields["offset.%d.%s" % [index, end]] = number
		var remove := Button.new()
		remove.text = tr("Remove")
		remove.tooltip_text = tr("Remove this offset range.")
		remove.pressed.connect(remove_offset.bind(index))
		row.add_child(remove)
		_offset_rows.add_child(row)


func _on_offset_edited(value: float, index: int, end: String) -> void:
	if index >= _offsets.size():
		return
	if end == "offset":
		_offsets[index]["offset"] = value
	else:
		_offsets[index]["s_from" if end == "from" else "s_to"] = value * 1000.0
	_changed()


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


## Offers the rules that serve `mode` in place of the ones offered so far, when there is one.
func _offer_mode(mode: String) -> void:
	var serving := rules_for(_all_rules, _kind, mode)
	if serving.is_empty() or mode.is_empty():
		return
	_mode = mode
	_rules = serving
	_fill_rules()
	_select_rule(default_rule(_rules))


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
		lines.append(tr("No rule of this kind serves %s, so nothing can be placed. Import a rule for it, or select a design of another mode.")
			% SystemsText.mode_title(_mode))
	_rule_info.text = "\n".join(lines)
	_rule_pick.disabled = _rules.is_empty() or not _generator_id.is_empty()
	get_ok_button().disabled = chosen.is_empty() or _busy
	_fill_parameters()
	_fill_limits()
	_fill_items()
	_crossing.set_rule(chosen)
	_apply_kind()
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
		label.name = "Caption"
		label.tooltip_text = name_key
		label.clip_text = true
		label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		label.mouse_filter = Control.MOUSE_FILTER_PASS
		row.name = "Row_" + name_key
		row.add_child(label)
		var source: Dictionary = parameter.get("source") if parameter.get("source") is Dictionary else {}
		if not source.is_empty():
			if bool(source.get("typical", false)):
				row.add_child(SourceText.tag("Typical", tr("typical"), ""))
			var mark := SourceText.tag("Overridden", tr("overridden"), "")
			mark.visible = false
			row.add_child(mark)
		var number := NumberField.new()
		number.name = "Parameter_" + name_key
		number.minimum = 0.0
		var dimension := String(parameter.get("dimension", ""))
		number.set_value(SystemsText.to_shown(dimension, float(parameter.get("default", 0.0))))
		number.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		number.tooltip_text = tr("The rule's default is %s.") % String(parameter.get("text", ""))
		number.value_edited.connect(func(_value: float) -> void:
			_mark_source(row, parameter, float(parameters()[name_key]))
			_changed())
		row.add_child(number)
		_mark_source(row, parameter, float(parameter.get("default", 0.0)))
		var unit := Label.new()
		unit.text = SystemsText.unit_of(String(parameter.get("dimension", "")))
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


## T-268: the caption's tooltip of the parameter row `row` with its source, and its tags, for the value `value`: "overridden" shows while
## the value is another than the rule's default. A parameter without a source keeps its name as the tooltip and has no tag.
func _mark_source(row: HBoxContainer, parameter: Dictionary, value: float) -> void:
	var source: Dictionary = parameter.get("source") if parameter.get("source") is Dictionary else {}
	var label := row.get_node_or_null("Caption") as Label
	if source.is_empty() or label == null:
		return
	var overridden := not is_equal_approx(value, float(parameter.get("default", 0.0)))
	var name_key := String(parameter.get("name", ""))
	label.tooltip_text = "\n".join(PackedStringArray([name_key, SourceText.tooltip(source, overridden)]))
	for tag_name: String in ["Typical", "Overridden"]:
		var tag := row.get_node_or_null(tag_name) as Label
		if tag != null:
			tag.tooltip_text = label.tooltip_text
	(row.get_node("Overridden") as Label).visible = overridden


## The parameter row of `name_key` (its caption, its tags and its field), or null: what a test reads.
func parameter_row(name_key: String) -> HBoxContainer:
	return _parameter_rows.get_node_or_null("Row_" + name_key) as HBoxContainer


## A parameter's caption with its unit, for a row that has no room for the unit beside the field.
static func caption_of(name_key: String, dimension: String) -> String:
	var unit := SystemsText.unit_of(dimension)
	var title_text := SystemsText.parameter_title(name_key)
	return title_text if unit.is_empty() else "%s [%s]" % [title_text, unit]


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
	if rule().is_empty():
		_pack_label.text = ""
	elif _active_pack.is_empty():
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

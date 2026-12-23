extends GdUnitTestSuite
## The dialog of a rule kind (T-198, contract item 1). The picker lists the kind's rules that serve the selected design's mode, with their
## source, licence and description; a picked range shows its stations in km, and an edit moves them; the parameters start at the
## rule's defaults; the limits are read only, and with no pack active the example packs are offered. OK sends exactly one
## `generator.create` with the rule, the inputs and the parameters; a refusal is shown beside the field its key concerns and the
## dialog stays open.

const SHA_HEAVY := "c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1"
const SHA_TRAM := "c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2"
const SHA_CROSSING := "f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1"
const SHA_POSTS := "d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4"
const SHA_OTHER_POST := "e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5"
const PACK_HASH := "a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0"
const LIMITS: Array[String] = ["catenary.stagger_m", "catenary.max_offset_m", "catenary.max_span_m", "catenary.min_span_m"]

var _calls: Array = []
var _refusal: Dictionary = {}


func before_test() -> void:
	_calls.clear()
	_refusal = {}


static func _catenary(mode: String, sha: String, source: String) -> Dictionary:
	return {"name": "catenary_" + mode, "kind": "catenary", "mode": mode, "sha256": sha, "source": source, "available": true,
		"places": {"mast": "catenary_mast_assembly", "wire": "contact_wire"}, "limits": LIMITS.duplicate(),
		"parameters": [{"name": "mast_offset", "default": 3.0, "dimension": "length", "text": "3 m"},
			{"name": "contact_height", "default": 5.5, "dimension": "length", "text": "5.5 m"}],
		"licence": "CC0-1.0" if source == "builtin" else "MIT", "attribution": "",
		"description": "Masts at spans the pack allows, " + mode + "."}


static func _crossing() -> Dictionary:
	return {"name": "example_crossing", "kind": "crossing", "mode": "heavy_rail", "sha256": SHA_CROSSING, "source": "builtin",
		"available": true, "places": {"deck": "crossing_deck", "barrier": "barrier_arm"}, "limits": ["crossing.barrier_distance_m"],
		"parameters": [{"name": "road_width", "default": 6.0, "dimension": "length", "text": "6 m"},
			{"name": "barrier_offset", "default": 3.0, "dimension": "length", "text": "3 m"}],
		"licence": "CC0-1.0", "attribution": "", "description": "A deck and two barriers."}


func _rules() -> Array:
	return [_catenary("heavy_rail", SHA_HEAVY, "builtin"), _catenary("light_rail_tram", SHA_TRAM, "project"), _crossing()]


func _designs() -> Array:
	return [
		{"alignment_id": "rail-1", "name": "Main line", "mode": "heavy_rail"},
		{"alignment_id": "tram-1", "name": "Tram line", "mode": "light_rail_tram"},
		{"alignment_id": "road-1", "name": "Field road", "mode": "road_service"},
		{"alignment_id": "road-2", "name": "Bus road", "mode": "trolleybus"},
	]


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	var envelope := IpcEnvelope.new()
	if not _refusal.is_empty():
		envelope.type = "err"
		envelope.error = _refusal.duplicate(true)
		return envelope
	envelope.type = "res"
	envelope.result = {"generator_id": "gen-1", "revision": 3, "count": 12, "not_placed": []}
	envelope.error = {}
	return envelope


func _dialog(kind: String = "catenary", selected: String = "rail-1") -> RuleDialog:
	var dialog: RuleDialog = auto_free(RuleDialog.new())
	add_child(dialog)
	dialog.requester = Callable(self, "_fake")
	dialog.open_for(kind, _rules(), _designs(), selected)
	return dialog


## Types `text` into `field` as the user does.
static func _type(field: NumberField, text: String) -> void:
	field.text = text
	field.text_changed.emit(text)


func test_the_picker_lists_the_rules_that_serve_the_selected_designs_mode() -> void:
	var dialog := _dialog("catenary", "rail-1")
	assert_int(dialog.rules().size()).is_equal(1)
	assert_str(String(dialog.rule()["sha256"])).is_equal(SHA_HEAVY)
	assert_str(dialog.rule_info()).contains(SystemsText.source_title("builtin"))
	assert_str(dialog.rule_info()).contains("CC0-1.0")
	assert_str(dialog.rule_info()).contains("Masts at spans the pack allows, heavy_rail.")
	dialog.open_for("catenary", _rules(), _designs(), "tram-1")
	assert_int(dialog.rules().size()).is_equal(1)
	assert_str(String(dialog.rule()["sha256"])).is_equal(SHA_TRAM)
	assert_str(dialog.rule_info()).contains(SystemsText.source_title("project"))
	# No design selected: every rule of the kind.
	dialog.open_for("catenary", _rules(), _designs(), "")
	assert_int(dialog.rule_option().item_count).is_equal(2)
	assert_array(RuleDialog.rules_for(_rules(), "crossing", "light_rail_tram")).is_empty()


## T-300: with no rule for the selected design's mode, the dialog says so on opening and Place is disabled; no other mode's rule or pack is
## offered. A range picked on a design whose mode a rule serves offers that rule.
func test_a_mode_no_rule_serves_is_said_on_opening_and_place_is_disabled() -> void:
	var dialog := _dialog("crossing", "tram-1")
	assert_int(dialog.rule_option().item_count).is_equal(0)
	assert_str(dialog.rule_info()).contains(SystemsText.mode_title("light_rail_tram"))
	assert_bool(dialog.get_ok_button().disabled).is_true()
	dialog.set_pack("", [])
	assert_str(dialog.pack_text()).is_empty()
	assert_array(dialog.example_buttons()).is_empty()
	dialog.add_range("rail-1", 100.0, 200.0)
	assert_str(String(dialog.rule()["sha256"])).is_equal(SHA_CROSSING)
	assert_bool(dialog.get_ok_button().disabled).is_false()
	# A crossing opened on its road: the rules of every track.
	dialog.open_for("crossing", _rules(), _designs(), "road-1")
	assert_str(String(dialog.rule()["sha256"])).is_equal(SHA_CROSSING)
	assert_bool(dialog.get_ok_button().disabled).is_false()
	dialog.open_for("catenary", _rules(), _designs(), "tram-1")
	assert_str(String(dialog.rule()["sha256"])).is_equal(SHA_TRAM)
	assert_bool(dialog.get_ok_button().disabled).is_false()


func test_a_picked_range_shows_its_stations_in_km_and_an_edit_moves_it() -> void:
	var dialog := _dialog()
	dialog.add_range("rail-1", 1400.0, 1250.5)
	assert_array(dialog.tracks()).is_equal([{"design": "rail-1", "s_from": 1250.5, "s_to": 1400.0}])
	assert_float(dialog.field("track.0.from").value()).is_equal(1250.5)
	assert_float(dialog.field("track.0.to").value()).is_equal(1400.0)
	assert_str(dialog.field("track.0.to").text).is_equal("km 1.400")
	_type(dialog.field("track.0.to"), "1.375")
	assert_float(float(dialog.tracks()[0]["s_to"])).is_equal_approx(1375.0, 1e-9)
	dialog.remove_range(0)
	assert_array(dialog.tracks()).is_empty()
	assert_dict(dialog.params()).is_empty()
	# Opened again, the dialog shows no range of the last one.
	dialog.add_range("rail-1", 100.0, 200.0)
	dialog.open_for("crossing", _rules(), _designs(), "rail-1")
	assert_array(dialog.tracks()).is_empty()
	assert_object(dialog.field("track.0.from")).is_null()


## T-197 Part B: a range may lie on any design a track snaps to, a junction's leg design too; the dialog filters none out.
func test_a_range_on_a_leg_design_is_kept_and_named() -> void:
	var designs := _designs()
	designs.append({"alignment_id": "leg-1", "name": "Turnout 3 leg", "mode": "heavy_rail"})
	var dialog := _dialog()
	dialog.open_for("catenary", _rules(), designs, "leg-1")
	assert_str(String(dialog.rule().get("mode", ""))).is_equal("heavy_rail")
	dialog.add_range("leg-1", 10.0, 90.0)
	assert_array(dialog.tracks()).is_equal([{"design": "leg-1", "s_from": 10.0, "s_to": 90.0}])
	assert_object(dialog.field("track.0.from")).is_not_null()
	var tracks: Array = dialog.params()["spec"]["inputs"]["tracks"]
	assert_str(String(tracks[0]["design"])).is_equal("leg-1")
	var labels := dialog.find_children("*", "Label", true, false).map(func(label: Node) -> String: return (label as Label).text)
	assert_array(labels).contains(["Turnout 3 leg"])


func test_a_crossing_without_a_road_design_says_so() -> void:
	var dialog := _dialog("crossing", "rail-1")
	dialog.open_for("crossing", _rules(), [{"alignment_id": "rail-1", "name": "Main line", "mode": "heavy_rail"}], "rail-1")
	assert_bool(dialog.road_option().disabled).is_true()
	assert_int(dialog.road_option().item_count).is_equal(1)
	assert_str(dialog.road()).is_empty()


func test_the_parameters_start_at_the_rules_defaults() -> void:
	var dialog := _dialog()
	assert_dict(dialog.parameters()).is_equal({"mast_offset": 3.0, "contact_height": 5.5})
	_type(dialog.field("parameter.mast_offset"), "3.75")
	assert_dict(dialog.parameters()).is_equal({"mast_offset": 3.75, "contact_height": 5.5})


## Contract item 1: OK sends exactly one `generator.create {kind: "rule", ref: "", spec: {kind: "rule", rule, inputs}, parameters}`.
func test_ok_sends_one_generator_create_with_the_rule_the_inputs_and_the_parameters() -> void:
	var dialog := _dialog()
	var created: Array = []
	dialog.created.connect(func(generator_id: String, _envelope: IpcEnvelope) -> void: created.append(generator_id))
	dialog.add_range("rail-1", 100.0, 1400.0)
	dialog.set_side(-1)
	_type(dialog.field("parameter.mast_offset"), "3.5")
	var made := await dialog.submit()
	assert_bool(made).is_true()
	assert_int(_calls.size()).is_equal(1)
	assert_str(String(_calls[0]["method"])).is_equal("generator.create")
	assert_dict(_calls[0]["params"]).is_equal({
		"kind": "rule", "ref": "",
		"spec": {"kind": "rule", "rule": SHA_HEAVY, "inputs": {"tracks": [{"design": "rail-1", "s_from": 100.0, "s_to": 1400.0}], "side": -1}},
		"parameters": {"mast_offset": 3.5, "contact_height": 5.5},
	})
	assert_array(created).is_equal(["gen-1"])
	assert_bool(dialog.visible).is_false()


func test_ok_without_a_range_sends_nothing_and_says_why() -> void:
	var dialog := _dialog()
	assert_bool(await dialog.submit()).is_false()
	assert_array(_calls).is_empty()
	assert_str(dialog.error_text(RuleDialog.FIELD_TRACKS)).is_not_empty()


func test_a_crossing_names_its_road_and_a_refusal_shows_beside_the_road_field() -> void:
	var dialog := _dialog("crossing", "rail-1")
	assert_bool(dialog.is_road_shown()).is_true()
	assert_int(dialog.road_option().item_count).is_equal(2)
	dialog.set_road("road-1")
	dialog.add_range("rail-1", 200.0, 600.0)
	var inputs: Dictionary = dialog.params()["spec"]["inputs"]
	assert_str(String(inputs["road"])).is_equal("road-1")
	_refusal = {"code": "bad_params", "key": "rule.no_intersection", "message": "the road 'road-1' runs along the rail 'rail-1'",
		"args": {"rail": "rail-1", "road": "road-1"}}
	assert_bool(await dialog.submit()).is_false()
	assert_str(dialog.error_text(RuleDialog.FIELD_ROAD)).is_equal(SystemsText.template_of("rule.no_intersection"))
	assert_str(dialog.error_text(RuleDialog.FIELD_TRACKS)).is_empty()
	assert_str(dialog.error_text(RuleDialog.FIELD_GENERAL)).is_empty()
	assert_bool(dialog.visible).is_true()
	# A catenary dialog has no road.
	dialog.open_for("catenary", _rules(), _designs(), "rail-1")
	assert_bool(dialog.is_road_shown()).is_false()
	assert_bool(dialog.params().is_empty() or not (dialog.params()["spec"]["inputs"] as Dictionary).has("road")).is_true()


func test_a_refusal_with_arguments_is_worded_from_its_key_beside_its_field() -> void:
	var dialog := _dialog()
	dialog.add_range("rail-1", 100.0, 112.5)
	_refusal = {"code": "bad_params", "key": "rule.range_too_short", "message": "the range is 12.500 m long",
		"args": {"length": 12.5, "limit": 40.0}}
	await dialog.submit()
	var text := dialog.error_text(RuleDialog.FIELD_TRACKS)
	assert_str(text).contains(Fmt.length_m(12.5))
	assert_str(text).contains(Fmt.length_m(40.0))
	assert_str(text).not_contains("12.500 m long")
	_refusal = {"code": "bad_params", "key": "rule.parameter", "message": "the parameter 'mast_offset' must be a finite number",
		"args": {"parameter": "mast_offset"}}
	await dialog.submit()
	assert_str(dialog.error_text("parameter.mast_offset")).contains(SystemsText.parameter_title("mast_offset"))
	assert_str(dialog.error_text(RuleDialog.FIELD_TRACKS)).is_empty()
	# A key the client does not know shows the backend's English, in the general place.
	_refusal = {"code": "internal", "key": "rule.something_new", "message": "the backend's own sentence", "args": {}}
	await dialog.submit()
	assert_str(dialog.error_text(RuleDialog.FIELD_GENERAL)).is_equal("the backend's own sentence")


func test_each_key_goes_to_its_field() -> void:
	assert_str(RuleDialog.field_of("rule.no_intersection", {})).is_equal(RuleDialog.FIELD_ROAD)
	assert_str(RuleDialog.field_of("rule.mode", {"design": "road-1"}, "road-1")).is_equal(RuleDialog.FIELD_ROAD)
	assert_str(RuleDialog.field_of("rule.mode", {"design": "rail-1"}, "road-1")).is_equal(RuleDialog.FIELD_TRACKS)
	assert_str(RuleDialog.field_of("rule.station_range", {"design": "rail-1"})).is_equal(RuleDialog.FIELD_TRACKS)
	assert_str(RuleDialog.field_of("rule.span_below_min", {"station": 3.0})).is_equal(RuleDialog.FIELD_TRACKS)
	assert_str(RuleDialog.field_of("rule.inputs", {"side": 0})).is_equal(RuleDialog.FIELD_SIDE)
	assert_str(RuleDialog.field_of("rule.parameter", {"parameter": "width"})).is_equal("parameter.width")
	assert_str(RuleDialog.field_of("rule.limit_missing", {"name": "catenary.stagger_m", "mode": "heavy_rail"})).is_equal(RuleDialog.FIELD_LIMITS)
	assert_str(RuleDialog.field_of("rule.unknown_rule", {})).is_equal(RuleDialog.FIELD_RULE)
	assert_str(RuleDialog.field_of("placement.busy", {})).is_equal(RuleDialog.FIELD_GENERAL)


func test_the_limits_are_listed_read_only_and_no_pack_offers_the_examples() -> void:
	var dialog := _dialog()
	dialog.set_pack("Example heavy rail", [])
	assert_str(dialog.pack_text()).contains("Example heavy rail")
	var limits := dialog.limit_texts()
	assert_int(limits.size()).is_equal(LIMITS.size())
	for index in LIMITS.size():
		assert_str(limits[index]).contains(LIMITS[index])
	assert_str(limits[0]).contains(SystemsText.limit_title("catenary.stagger_m"))
	assert_array(dialog.example_buttons()).is_empty()
	dialog.set_pack("", [{"name": "example_heavy_rail", "hash": PACK_HASH}])
	assert_bool(dialog.has_pack()).is_false()
	assert_str(dialog.pack_text()).contains("No rule pack")
	assert_int(dialog.example_buttons().size()).is_equal(1)
	var chosen: Array = []
	dialog.example_chosen.connect(func(mode: String, digest: String) -> void: chosen.append([mode, digest]))
	dialog.example_buttons()[0].pressed.emit()
	assert_array(chosen).is_equal([["heavy_rail", PACK_HASH]])


## Every change of the inputs or a parameter is offered to the ghost as `generator.preview`'s params; nothing is sent by the dialog.
func test_every_change_offers_the_ghost_the_new_inputs() -> void:
	var dialog := _dialog()
	var offered: Array = []
	dialog.spec_changed.connect(func(params: Dictionary) -> void: offered.append(params))
	dialog.add_range("rail-1", 100.0, 900.0)
	assert_dict(offered[-1]).is_equal(dialog.params())
	assert_str(String(offered[-1]["spec"]["rule"])).is_equal(SHA_HEAVY)
	_type(dialog.field("parameter.contact_height"), "6")
	assert_float(float(offered[-1]["parameters"]["contact_height"])).is_equal(6.0)
	dialog.set_side(-1)
	assert_int(int(offered[-1]["spec"]["inputs"]["side"])).is_equal(-1)
	assert_array(_calls).is_empty()


func test_the_snap_item_is_the_first_role_of_the_rule() -> void:
	var dialog := _dialog()
	assert_str(dialog.snap_ref()).is_equal("catenary_mast_assembly")
	dialog.open_for("crossing", _rules(), _designs(), "rail-1")
	assert_str(dialog.snap_ref()).is_equal("barrier_arm")


# --- T-264: posts and the catenary's options -----------------------------------------------------------------------------

static func _posts() -> Dictionary:
	return {"name": "pack_posts", "kind": "posts", "mode": "heavy_rail", "sha256": SHA_POSTS, "source": "project", "available": true,
		"places": {"kilometre": "pack_km_post", "hectometre": "pack_hm_post"}, "limits": [],
		"parameters": [{"name": "offset", "default": 2.5, "dimension": "length", "text": "2.5 m"}],
		"licence": "CC0-1.0", "attribution": "", "description": "Kilometre and hectometre posts at round stations."}


## The params T-261's recipe (`rule_params` of the backend's synthetic systems, and the capture's packs scenario) builds for a posts
## rule: the rule, the ranges, the side and the parameters, with the roles the run places when it places only some.
static func _recipe(rule: String, tracks: Array, side: int, parameters: Dictionary, roles: Array = []) -> Dictionary:
	var inputs := {"tracks": tracks, "side": side}
	if not roles.is_empty():
		inputs["roles"] = roles
	return {"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": rule, "inputs": inputs}, "parameters": parameters}


## Acceptance 1: kilometre posts placed through the Posts dialog are the same generator definition as the recipe's.
func test_kilometre_posts_from_the_posts_dialog_are_the_recipes_generator() -> void:
	var dialog: RuleDialog = auto_free(RuleDialog.new())
	add_child(dialog)
	dialog.requester = Callable(self, "_fake")
	dialog.open_for("posts", _rules() + [_posts()], _designs(), "rail-1")
	assert_bool(dialog.is_posts_shown()).is_true()
	assert_bool(dialog.is_catenary_shown()).is_false()
	assert_str(String(dialog.rule()["sha256"])).is_equal(SHA_POSTS)
	dialog.add_range("rail-1", 0.0, 2000.0)
	dialog.set_posts(RuleDialog.Posts.KILOMETRE)
	assert_bool(dialog.item_option("hectometre").get_parent().visible).is_false()
	assert_bool(await dialog.submit()).is_true()
	assert_str(String(_calls[0]["method"])).is_equal("generator.create")
	assert_dict(_calls[0]["params"]).is_equal(
		_recipe(SHA_POSTS, [{"design": "rail-1", "s_from": 0.0, "s_to": 2000.0}], 1, {"offset": 2.5}, ["kilometre"]))
	# Both kinds of post: no roles, as the recipe's own run places every role.
	dialog.open_for("posts", _rules() + [_posts()], _designs(), "rail-1")
	dialog.add_range("rail-1", 0.0, 2000.0)
	assert_dict(dialog.params()).is_equal(_recipe(SHA_POSTS, [{"design": "rail-1", "s_from": 0.0, "s_to": 2000.0}], 1, {"offset": 2.5}))


## Contract 1: a posts role may place another track-anchored item; only the roles placed carry one.
func test_a_posts_role_places_the_item_chosen_for_it() -> void:
	var dialog: RuleDialog = auto_free(RuleDialog.new())
	add_child(dialog)
	dialog.requester = Callable(self, "_fake")
	dialog.set_items([
		{"name": "Tall post", "sha256": SHA_OTHER_POST, "anchoring": "lrs", "definition": "item", "kind": "equipment"},
		{"name": "A building", "sha256": "ab", "anchoring": "world", "definition": "item", "kind": "building"},
	])
	dialog.open_for("posts", [_posts()], _designs(), "rail-1")
	assert_int(dialog.item_option("kilometre").item_count).append_failure_message("only the track-anchored equipment").is_equal(2)
	assert_str(dialog.item_option("kilometre").get_item_text(0)).contains("pack_km_post")
	dialog.add_range("rail-1", 0.0, 1000.0)
	dialog.set_item("kilometre", SHA_OTHER_POST)
	assert_dict(dialog.extra_inputs()).is_equal({"places": {"kilometre": SHA_OTHER_POST}})
	dialog.set_posts(RuleDialog.Posts.HECTOMETRE)
	assert_dict(dialog.extra_inputs()).append_failure_message("a role not placed carries no item").is_equal({"roles": ["hectometre"]})
	assert_bool(dialog.item_option("kilometre").clip_text).is_true()
	assert_bool(dialog.item_option("kilometre").fit_to_longest_item).is_false()


static func _catenary_generator() -> Dictionary:
	return {"id": "gen-7", "flags": [], "parameters": {"mast_offset": 3.25, "contact_height": 5.5},
		"spec": {"kind": "rule", "rule": SHA_HEAVY, "inputs": {
			"tracks": [{"design": "rail-1", "s_from": 100.0, "s_to": 1400.0}], "side": -1,
			"offsets": [{"design": "rail-1", "s_from": 400.0, "s_to": 600.0, "offset": 4.0}], "avoid": true, "clearance": 1.5}}}


## Acceptance 1: the catenary's offsets per range and "Keep masts off platforms and structures" come back from the generator into the
## dialog, and Apply sends them unchanged in one `generator.set` (the task's `generator.update`).
func test_the_catenarys_offsets_and_avoid_round_trip_through_generator_set() -> void:
	var dialog: RuleDialog = auto_free(RuleDialog.new())
	add_child(dialog)
	dialog.requester = Callable(self, "_fake")
	var generator := _catenary_generator()
	dialog.open_for_generator(generator, _rules(), _designs())
	assert_str(dialog.generator_id()).is_equal("gen-7")
	assert_bool(dialog.is_catenary_shown()).is_true()
	assert_bool(dialog.rule_option().disabled).append_failure_message("an edited generator keeps its rule").is_true()
	assert_array(dialog.offsets()).is_equal([{"design": "rail-1", "s_from": 400.0, "s_to": 600.0, "offset": 4.0}])
	assert_bool(dialog.avoid_check().button_pressed).is_true()
	assert_float(dialog.clearance_field().value()).is_equal(1.5)
	assert_float(dialog.field("offset.0.offset").value()).is_equal(4.0)
	assert_float(dialog.field("offset.0.from").value()).is_equal(400.0)
	var updated: Array = []
	dialog.updated.connect(func(generator_id: String, _envelope: IpcEnvelope) -> void: updated.append(generator_id))
	assert_bool(await dialog.submit()).is_true()
	assert_int(_calls.size()).is_equal(1)
	assert_str(String(_calls[0]["method"])).is_equal("generator.set")
	assert_dict(_calls[0]["params"]).is_equal({"id": "gen-7", "spec": generator["spec"], "parameters": generator["parameters"]})
	assert_array(updated).is_equal(["gen-7"])


## Contract 1: the catenary dialog adds an offset range and the avoid option to a new generator; without them neither is sent.
func test_a_new_catenary_carries_its_offset_ranges_and_avoid_only_when_set() -> void:
	var dialog := _dialog()
	dialog.add_range("rail-1", 100.0, 1400.0)
	assert_bool((dialog.params()["spec"]["inputs"] as Dictionary).has("offsets")).is_false()
	assert_bool((dialog.params()["spec"]["inputs"] as Dictionary).has("avoid")).is_false()
	dialog.add_offset_button().pressed.emit()
	assert_array(dialog.offsets()).is_equal([{"design": "rail-1", "s_from": 100.0, "s_to": 1400.0, "offset": 3.0}])
	_type(dialog.field("offset.0.to"), "0.9")
	_type(dialog.field("offset.0.offset"), "4.5")
	dialog.set_avoid(true, 2.0)
	var inputs: Dictionary = dialog.params()["spec"]["inputs"]
	assert_array(inputs["offsets"]).is_equal([{"design": "rail-1", "s_from": 100.0, "s_to": 900.0, "offset": 4.5}])
	assert_bool(inputs["avoid"]).is_true()
	assert_float(float(inputs["clearance"])).is_equal(2.0)
	dialog.remove_offset(0)
	dialog.set_avoid(false)
	assert_dict(dialog.extra_inputs()).is_empty()
	# The posts' part is not shown for a catenary, nor the catenary's for a crossing.
	assert_bool(dialog.is_posts_shown()).is_false()
	dialog.open_for("crossing", _rules(), _designs(), "rail-1")
	assert_bool(dialog.is_catenary_shown()).is_false()


func test_a_refusal_of_the_clearance_or_a_post_role_shows_beside_its_option() -> void:
	assert_str(RuleDialog.field_of("rule.parameter", {"parameter": "clearance"})).is_equal(RuleDialog.FIELD_AVOID)
	assert_str(RuleDialog.field_of("rule.role", {"role": "milepost"})).is_equal(RuleDialog.FIELD_POSTS)


func test_whole_design_adds_the_selected_designs_whole_range() -> void:
	var designs := _designs()
	designs[0]["station_start"] = 120.0
	designs[0]["station_end"] = 2480.0
	var dialog: RuleDialog = auto_free(RuleDialog.new())
	add_child(dialog)
	dialog.open_for("catenary", _rules(), designs, "rail-1")
	assert_bool(dialog.whole_button().disabled).is_false()
	dialog.whole_button().pressed.emit()
	assert_array(dialog.tracks()).is_equal([{"design": "rail-1", "s_from": 120.0, "s_to": 2480.0}])
	dialog.open_for("catenary", _rules(), designs, "")
	assert_bool(dialog.whole_button().disabled).is_true()


# --- T-287: signs --------------------------------------------------------------------------------------------------------

static func _signs(places: Dictionary = {}) -> Dictionary:
	var all := {"speed": "a_speed", "warning": "a_warning", "gradient": "a_gradient", "station_name": "a_name"}
	return {"name": "line_signs", "kind": "signs", "mode": "heavy_rail", "sha256": SHA_POSTS, "source": "project", "available": true,
		"places": places if not places.is_empty() else all, "limits": ["cant_deficiency.max"],
		"parameters": [{"name": "offset", "default": 2.5, "dimension": "length", "text": "2.5 m"},
			{"name": "speed_step", "default": 5.0 / 3.6, "dimension": "speed", "text": "5 km/h"}],
		"licence": "CC0-1.0", "attribution": "", "description": "Boards by rule."}


func _signs_dialog(rule: Dictionary) -> RuleDialog:
	var dialog: RuleDialog = auto_free(RuleDialog.new())
	add_child(dialog)
	dialog.requester = Callable(self, "_fake")
	dialog.open_for("signs", [rule], _designs(), "rail-1")
	return dialog


## Contract 4: the signs open on the right-hand side with every board ticked; the boards ticked and the station name are the inputs, and
## a speed is typed in km/h and sent in m/s.
func test_the_signs_dialog_sends_the_boards_the_name_and_a_speed_in_si() -> void:
	var dialog := _signs_dialog(_signs())
	assert_bool(dialog.is_signs_shown()).is_true()
	assert_bool(dialog.is_posts_shown()).is_false()
	assert_int(dialog.side()).is_equal(RuleDialog.SIDE_RIGHT)
	dialog.add_range("rail-1", 0.0, 900.0)
	assert_float(dialog.field("parameter.speed_step").value()).is_equal(5.0)
	assert_float(float(dialog.params()["parameters"]["speed_step"])).is_equal(5.0 / 3.6)
	var inputs: Dictionary = dialog.params()["spec"]["inputs"]
	assert_bool(inputs.has("roles")).is_false()
	assert_bool(inputs.has("station_name")).is_false()
	dialog.sign_check("gradient").button_pressed = false
	dialog.sign_check("warning").button_pressed = false
	dialog.station_name_edit().text = " Mill Street "
	_type(dialog.field("parameter.speed_step"), "10")
	assert_bool(await dialog.submit()).is_true()
	var sent: Dictionary = _calls[0]["params"]
	assert_array(sent["spec"]["inputs"]["roles"]).is_equal(["speed", "station_name"])
	assert_str(String(sent["spec"]["inputs"]["station_name"])).is_equal("Mill Street")
	assert_float(float(sent["parameters"]["speed_step"])).is_equal_approx(10.0 / 3.6, 1e-12)
	assert_float(float(sent["parameters"]["offset"])).is_equal(2.5)


func test_only_the_boards_the_rule_has_an_item_for_are_offered_and_one_is_needed() -> void:
	var dialog := _signs_dialog(_signs({"speed": "a_speed", "warning": "a_warning"}))
	assert_bool(dialog.sign_check("speed").visible).is_true()
	assert_bool(dialog.sign_check("gradient").visible).is_false()
	assert_bool(dialog.station_name_edit().get_parent().visible).is_false()
	dialog.add_range("rail-1", 0.0, 900.0)
	dialog.sign_check("speed").button_pressed = false
	dialog.sign_check("warning").button_pressed = false
	assert_bool(await dialog.submit()).is_false()
	assert_array(_calls).is_empty()
	assert_str(dialog.error_text(RuleDialog.FIELD_SIGNS)).is_not_empty()


func test_a_signs_generator_round_trips_through_the_dialog() -> void:
	var generator := {"id": "gen-s", "ref": SHA_POSTS, "parameters": {"offset": 2.0, "speed_step": 10.0 / 3.6}, "spec": {"kind": "rule",
		"rule": SHA_POSTS, "inputs": {"tracks": [{"design": "rail-1", "s_from": 0.0, "s_to": 900.0}], "side": -1.0,
			"roles": ["station_name"], "station_name": "Quay"}}}
	var dialog := _signs_dialog(_signs())
	dialog.open_for_generator(generator, [_signs()], _designs())
	assert_float(dialog.field("parameter.speed_step").value()).is_equal(10.0)
	assert_bool(dialog.sign_check("speed").button_pressed).is_false()
	assert_str(dialog.station_name()).is_equal("Quay")
	assert_bool(await dialog.submit()).is_true()
	var sent: Dictionary = _calls[0]["params"]
	assert_array(sent["spec"]["inputs"]["roles"]).is_equal(["station_name"])
	assert_str(String(sent["spec"]["inputs"]["station_name"])).is_equal("Quay")
	assert_float(float(sent["parameters"]["speed_step"])).is_equal_approx(10.0 / 3.6, 1e-6)


## Every reason a sign is not placed, and every refusal of the kind, is a sentence of the client's own with its values.
func test_the_signs_keys_are_worded_from_their_arguments() -> void:
	var item := {"slot": "warning@rail-1:up:0", "key": "rule.sign_text", "message": "x", "args": {"text": "2.5", "parameter": "text",
		"characters": 2}}
	var sentence := SystemsText.not_placed_sentence(item, _designs())
	assert_str(sentence).starts_with(SystemsText.slot_title("warning@rail-1:up:0"))
	assert_str(sentence).contains("“2.5”").contains("2 characters")
	for key: String in ["rule.sign_outside", "rule.sign_no_name", "rule.sign_no_speed", "rule.sign_parameter"]:
		assert_str(SystemsText.template_of(key)).append_failure_message(key).is_not_empty()
	assert_str(RuleDialog.field_of("rule.sign_no_speed", {"design": "rail-1"})).is_equal(RuleDialog.FIELD_SIGNS)
	assert_str(RuleDialog.field_of("rule.role", {"role": "gradient"})).is_equal(RuleDialog.FIELD_SIGNS)

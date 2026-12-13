extends GdUnitTestSuite
## The dialog of a rule kind (T-198, contract item 1). The picker lists the kind's rules that serve the selected design's mode, with their
## source, licence and description; a picked range shows its stations in km, and an edit moves them; the parameters start at the
## rule's defaults; the limits are read only, and with no pack active the example packs are offered. OK sends exactly one
## `generator.create` with the rule, the inputs and the parameters; a refusal is shown beside the field its key concerns and the
## dialog stays open.

const SHA_HEAVY := "c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1"
const SHA_TRAM := "c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2"
const SHA_CROSSING := "f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1"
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
	assert_array(RuleDialog.rules_for(_rules(), "crossing", "light_rail_tram").map(func(rule: Dictionary) -> String: return rule["sha256"])) \
		.is_equal([SHA_CROSSING])


func test_a_picked_range_shows_its_stations_in_km_and_an_edit_moves_it() -> void:
	var dialog := _dialog()
	dialog.add_range("rail-1", 1400.0, 1250.5)
	assert_array(dialog.tracks()).is_equal([{"design": "rail-1", "s_from": 1250.5, "s_to": 1400.0}])
	assert_float(dialog.field("track.0.from").value()).is_equal(1.2505)
	assert_float(dialog.field("track.0.to").value()).is_equal(1.4)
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

extends GdUnitTestSuite
## A level crossing in the rule dialog, the views and the Inspector (T-280, contract 5): the candidates fill the tracks, the road and its
## width; the protection and the deck go with the inputs; a rule of a bare deck hides both; the marks are found by the pointer; the sight
## triangles are drawn from the backend's points; the Inspector commits a choice as one `generator.set`.

const SHA_WHOLE := "f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2f2"
const SHA_BARE := "f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1"

var _calls: Array = []


func before_test() -> void:
	_calls.clear()


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


static func _parameter(name_key: String, value: float, dimension: String) -> Dictionary:
	return {"name": name_key, "default": value, "dimension": dimension, "text": str(value)}


static func _whole() -> Dictionary:
	return {"name": "example_level_crossing", "kind": "crossing", "mode": "heavy_rail", "sha256": SHA_WHOLE, "source": "builtin",
		"available": true, "places": {"barrier_arm": "crossing_barrier_arm"}, "limits": ["crossing.barrier_distance_m"],
		"parameters": [_parameter("road_width", 6.0, "length"), _parameter("warning_time", 30.0, "time")], "licence": "CC0-1.0",
		"attribution": "", "description": "Whole.", "protection": "lights_half_barriers", "deck_type": "rubber"}


static func _bare() -> Dictionary:
	return {"name": "example_crossing", "kind": "crossing", "mode": "heavy_rail", "sha256": SHA_BARE, "source": "builtin", "available": true,
		"places": {"deck": "crossing_deck", "barrier": "barrier_arm"}, "limits": [], "parameters": [_parameter("road_width", 6.0, "length")],
		"licence": "CC0-1.0", "attribution": "", "description": "Bare."}


static func _designs() -> Array:
	return [
		{"alignment_id": "rail-1", "name": "Track 1", "mode": "heavy_rail"},
		{"alignment_id": "rail-2", "name": "Track 2", "mode": "heavy_rail"},
		{"alignment_id": "road-1", "name": "Field road", "mode": "road_service"},
		{"alignment_id": "road-2", "name": "Main road", "mode": "road_service"},
	]


static func _track(design: String, station: float) -> Dictionary:
	return {"design_id": design, "name": design, "station": station, "road_station": 50.0, "angle_deg": 62.4, "s_from": station - 10.0,
		"s_to": station + 10.0}


static func _candidates() -> Array:
	return [
		{"road_id": "road-1", "road_name": "Field road", "mode": "heavy_rail", "position": [100.0, 5.0, -20.0], "tracks": [_track("rail-1", 300.0)],
			"road_width": 4.0, "generator_id": "gen-9"},
		{"road_id": "road-2", "road_name": "Main road", "mode": "heavy_rail", "position": [900.0, 5.0, -20.0],
			"tracks": [_track("rail-1", 1100.0), _track("rail-2", 1102.0)], "road_width": 7.004, "generator_id": null},
	]


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {"generator_id": "gen-1", "revision": 3, "count": 12, "not_placed": []}
	envelope.error = {}
	return envelope


func _dialog() -> RuleDialog:
	var dialog: RuleDialog = auto_free(RuleDialog.new())
	add_child(dialog)
	dialog.requester = Callable(self, "_fake")
	dialog.open_for("crossing", [_bare(), _whole()], _designs(), "")
	dialog.set_candidates(_candidates())
	return dialog


func test_the_dialog_starts_with_the_whole_crossing_and_a_place_fills_it() -> void:
	var dialog := _dialog()
	assert_str(String(dialog.rule()["name"])).is_equal("example_level_crossing")
	assert_bool(dialog.crossing_options().visible).is_true()
	var place := dialog.crossing_options().place_option()
	assert_int(place.item_count).is_equal(3)
	assert_str(place.get_item_text(1)).contains("Field road").contains("(has a crossing)")
	assert_dict(dialog.params()).is_empty()
	# Two tracks, one road and its width; the rows below show what was chosen.
	place.select(2)
	place.item_selected.emit(2)
	var inputs: Dictionary = dialog.params()["spec"]["inputs"]
	assert_array(inputs["tracks"]).is_equal([{"design": "rail-1", "s_from": 1090.0, "s_to": 1110.0}, {"design": "rail-2", "s_from": 1092.0, "s_to": 1112.0}])
	assert_str(String(inputs["road"])).is_equal("road-2")
	assert_str(String(inputs["protection"])).is_equal("lights_half_barriers")
	assert_str(String(inputs["deck_type"])).is_equal("rubber")
	assert_float(dialog.parameters()["road_width"]).is_equal_approx(7.0, 1e-9)


func test_the_choices_go_with_the_command_and_a_bare_rule_sends_none() -> void:
	var dialog := _dialog()
	dialog.choose_place(1)
	var options := dialog.crossing_options()
	for option: Array in [[options.protection_option(), "lights_full_barriers"], [options.deck_option(), "timber"]]:
		assert_bool(CrossingOptions.select_value(option[0], option[1])).is_true()
		(option[0] as OptionButton).item_selected.emit((option[0] as OptionButton).selected)
	assert_bool(await dialog.submit()).is_true()
	assert_int(_calls.size()).is_equal(1)
	var inputs: Dictionary = _calls[0]["params"]["spec"]["inputs"]
	assert_str(String(inputs["protection"])).is_equal("lights_full_barriers")
	assert_str(String(inputs["deck_type"])).is_equal("timber")
	dialog.rule_option().item_selected.emit(0)
	assert_bool(options.protection_option().is_visible_in_tree()).is_false()
	inputs = dialog.params()["spec"]["inputs"]
	assert_bool(inputs.has("protection") or inputs.has("deck_type")).is_false()


func test_a_generator_opens_with_its_own_choices() -> void:
	var dialog := _dialog()
	dialog.open_for_generator({"id": "gen-1", "parameters": {"warning_time": 40.0}, "spec": {"kind": "rule", "rule": SHA_WHOLE, "inputs": {
		"tracks": [{"design": "rail-1", "s_from": 1090.0, "s_to": 1110.0}], "side": 1.0, "road": "road-2", "protection": "lights",
		"deck_type": "asphalt"}}}, [_bare(), _whole()], _designs())
	dialog.set_candidates(_candidates())
	assert_str(String(dialog.crossing_options().inputs()["protection"])).is_equal("lights")
	assert_str(String(dialog.crossing_options().inputs()["deck_type"])).is_equal("asphalt")
	assert_int(dialog.crossing_options().place_option().selected).is_equal(2)
	assert_float(dialog.parameters()["warning_time"]).is_equal(40.0)


func test_the_marks_stand_at_the_places_and_the_pointer_finds_the_nearest() -> void:
	Origin.shift_to(500.0, 0.0, 0.0)
	var marks: CrossingMarks = auto_free(CrossingMarks.new())
	add_child(marks)
	marks.show_candidates(_candidates())
	assert_int(marks.ring_count()).is_equal(2)
	assert_vector((marks.get_child(1) as Node3D).position).is_equal_approx(Vector3(400.0, 5.0 + CrossingMarks.RING_LIFT_M, -20.0), Vector3.ONE * 1e-3)
	var camera: Camera3D = auto_free(Camera3D.new())
	add_child(camera)
	camera.look_at_from_position(Vector3(400.0, 60.0, 40.0), Vector3(400.0, 5.0, -20.0))
	camera.make_current()
	var at := camera.unproject_position(Vector3(400.0, 5.0 + CrossingMarks.RING_LIFT_M, -20.0))
	assert_int(marks.nearest(camera, at + Vector2(20.0, 0.0))).is_equal(1)
	assert_int(marks.nearest(camera, at + Vector2(0.0, 400.0))).is_equal(-1)
	marks.show_candidates([])
	assert_int(marks.ring_count()).is_equal(0)


static func _look(approach: String, seen: float, hidden: Array) -> Dictionary:
	return {"approach": approach, "design_id": "rail-1", "direction": 1, "speed_kmh": 90.0, "needed_m": 300.0, "length_m": 300.0, "seen_m": seen,
		"outline": [[0.0, 1.0, 5.0], [0.0, 1.5, 0.0], [100.0, 1.5, 0.0], [200.0, 1.5, 0.0], [300.0, 1.5, 0.0]], "hidden": hidden}


func test_the_sight_triangle_turns_red_from_the_first_hidden_point_on() -> void:
	var faces := CrossingMarks.sight_faces(_look("before", 100.0, [false, false, true, false]), PackedFloat64Array([0.0, 1.0, 5.0]))
	assert_int(faces.size()).is_equal(3)
	assert_array(faces.map(func(face: Array) -> Color: return face[0])).is_equal([CrossingMarks.SEEN_COLOUR, CrossingMarks.HIDDEN_COLOUR,
		CrossingMarks.HIDDEN_COLOUR])
	assert_array(Array(faces[0][1] as PackedVector3Array)).is_equal([Vector3.ZERO, Vector3(0.0, 0.5, -5.0), Vector3(100.0, 0.5, -5.0)])


func test_the_sight_sentences_give_the_worst_look_and_what_is_not_known() -> void:
	var looks := [_look("before", 300.0, []), _look("before", 65.0, []), _look("after", 300.0, [])]
	var texts := CrossingMarks.sight_texts({"sights": looks, "terrain": false, "no_speed": ["rail-2"]})
	assert_int(texts.size()).is_equal(4)
	assert_str(texts[0]).contains(Fmt.length_m(300.0, 0)).contains(Fmt.length_m(65.0, 0)).contains(Fmt.speed_kmh(25.0))
	assert_str(texts[1]).contains("After the crossing")
	assert_array(CrossingMarks.sight_texts({"sights": looks, "terrain": true, "no_speed": []})).has_size(2)
	assert_array(CrossingMarks.sight_texts({})).is_empty()


func test_the_inspector_commits_a_protection_as_one_generator_set() -> void:
	var section: RuleInspectorSection = auto_free(RuleInspectorSection.new())
	add_child(section)
	section.bind(Callable(self, "_fake"))
	section.show_generator({"id": "gen-1", "name": "Crossing", "parameters": {}, "flags": [], "spec": {"kind": "rule", "rule": SHA_WHOLE, "inputs": {
		"tracks": [{"design": "rail-1", "s_from": 1090.0, "s_to": 1110.0}], "side": 1, "road": "road-2", "deck_type": "timber"}}}, _whole(), _designs())
	assert_bool(section.is_level_crossing()).is_true()
	var deck := section.choice_option(RuleInspectorSection.DECK_KEY)
	assert_str(String(deck.get_selected_metadata())).is_equal("timber")
	var protection := section.choice_option(RuleInspectorSection.PROTECTION_KEY)
	assert_str(String(protection.get_selected_metadata())).is_equal("lights_half_barriers")
	await section.commit(RuleInspectorSection.PROTECTION_KEY, "crosses")
	assert_int(_calls.size()).is_equal(1)
	assert_str(String(_calls[0]["method"])).is_equal("generator.set")
	var inputs: Dictionary = _calls[0]["params"]["spec"]["inputs"]
	assert_str(String(inputs["protection"])).is_equal("crosses")
	assert_str(String(inputs["deck_type"])).is_equal("timber")
	section.set_sight(PackedStringArray(["one", "two"]))
	assert_str(section.sight_text()).contains("one").contains("two")


func test_the_parts_have_names_and_stand_on_their_design() -> void:
	assert_str(SystemsText.slot_title("barrier_arm@rail-1+road-2:before:left")).is_equal("Barrier arm before the crossing")
	assert_str(SystemsText.slot_title("deck_timber@rail-1+road-2:rail-2")).is_equal("Crossing deck")
	assert_str(SystemsText.slot_title("barrier@rail-1+road-2:after")).is_equal("Barrier after the crossing")
	assert_str(SystemsText.slot_design("board_far@rail-1+road-2:before")).is_equal("road-2")
	assert_str(SystemsText.slot_design("cabinet@rail-1+road-2")).is_equal("rail-1")
	assert_str(RuleDialog.caption_of("warning_time", "time")).is_equal("Warning before the train [s]")
	assert_str(RuleDialog.caption_of("closed", "number")).is_equal("Arms closed (0 to 1)")


func test_a_crossings_parts_share_a_layer_and_no_other_object_joins_it() -> void:
	assert_str(SystemsText.layer_kind({"generator": "g", "slot": "light@rail-1+road-2:before"})).is_equal("level_crossings")
	assert_str(SystemsText.layer_kind({"generator": "g", "slot": "wire@rail-1:4"})).is_empty()
	assert_str(SystemsText.layer_kind({"generator": "g", "slot": "deck@rail-1+road-2"})).is_empty()
	assert_str(SystemsText.layer_kind({"generator": null, "slot": null})).is_empty()


func test_the_projects_own_whole_crossing_is_the_first_choice() -> void:
	var own := _whole()
	own["source"] = "project"
	var rules: Array[Dictionary] = [_bare(), _whole(), own]
	assert_int(RuleDialog.default_rule(rules)).is_equal(2)
	rules = [_bare()]
	assert_int(RuleDialog.default_rule(rules)).is_equal(0)

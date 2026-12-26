extends GdUnitTestSuite
## The Inspector's section of a rule generator (T-198, contract items 2 and 4; acceptance criterion 3; mutants 2, 3 and 4). A fake
## backend answers `generator.set` and `generator.preview`. A parameter edit sends exactly one `generator.set {id, parameters}`, an input
## edit one `generator.set {id, spec}`; a refused value shows its key's sentence beside its field and the field's value is put back; the
## generator's flags are translated with the arguments a preview's refusal gives and leave with the next clean `object.list`; each place
## the rule could not fill is listed with a "Go to" that names its design and station.

const SHA := "c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1"
const SHA_CROSSING := "f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1"

var _calls: Array = []
var _set_refusal: Dictionary = {}
var _preview_refusal: Dictionary = {}
var _not_placed: Array = []


func before_test() -> void:
	_calls.clear()
	_set_refusal = {}
	_preview_refusal = {}
	_not_placed = []


static func _rule() -> Dictionary:
	return {"name": "example_catenary", "kind": "catenary", "mode": "heavy_rail", "sha256": SHA, "source": "builtin", "available": true,
		"places": {"mast": "catenary_mast_assembly", "wire": "contact_wire"}, "limits": ["catenary.stagger_m"],
		"parameters": [{"name": "mast_offset", "default": 3.0, "dimension": "length", "text": "3 m"},
			{"name": "contact_height", "default": 5.5, "dimension": "length", "text": "5.5 m"}],
		"licence": "CC0-1.0", "attribution": "", "description": ""}


static func _crossing_rule() -> Dictionary:
	return {"name": "example_crossing", "kind": "crossing", "mode": "heavy_rail", "sha256": SHA_CROSSING, "source": "builtin",
		"available": true, "places": {"deck": "crossing_deck", "barrier": "barrier_arm"}, "limits": ["crossing.barrier_distance_m"],
		"parameters": [{"name": "road_width", "default": 6.0, "dimension": "length", "text": "6 m"}], "licence": "CC0-1.0",
		"attribution": "", "description": ""}


static func _generator(flags: Array = []) -> Dictionary:
	return {"id": "gen-1", "guid": "g", "name": "Catenary 1", "ref": SHA, "definition": "layout", "parameters": {"mast_offset": 3.25},
		"flags": flags, "spec": {"kind": "rule", "rule": SHA,
			"inputs": {"tracks": [{"design": "rail-1", "s_from": 100.0, "s_to": 1400.0}], "side": 1.0, "road": null}}}


static func _crossing_generator() -> Dictionary:
	return {"id": "gen-x", "guid": "g", "name": "Crossing 1", "ref": SHA_CROSSING, "definition": "layout", "parameters": {}, "flags": [],
		"spec": {"kind": "rule", "rule": SHA_CROSSING,
			"inputs": {"tracks": [{"design": "rail-1", "s_from": 200.0, "s_to": 600.0}], "side": 1, "road": "road-1"}}}


static func _designs() -> Array:
	return [{"alignment_id": "rail-1", "name": "Main line", "mode": "heavy_rail"},
		{"alignment_id": "road-1", "name": "Field road", "mode": "road_service"}]


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	var envelope := IpcEnvelope.new()
	envelope.error = {}
	var refusal := _set_refusal if method == "generator.set" else _preview_refusal
	if not refusal.is_empty():
		envelope.type = "err"
		envelope.error = refusal.duplicate(true)
		return envelope
	envelope.type = "res"
	if method == "generator.preview":
		envelope.result = {"seq": int(params.get("seq", 0)), "slots": [], "groups": [], "not_placed": _not_placed.duplicate(true)}
	else:
		envelope.result = {"generator_id": String(params.get("id", "")), "revision": 4, "count": 9, "not_placed": _not_placed.duplicate(true)}
	return envelope


func _section(generator: Dictionary = _generator(), rule: Dictionary = _rule()) -> RuleInspectorSection:
	var section: RuleInspectorSection = auto_free(RuleInspectorSection.new())
	add_child(section)
	section.bind(Callable(self, "_fake"))
	section.show_generator(generator, rule, _designs())
	return section


func _sets() -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "generator.set")


func _creates() -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "generator.create")


func _settle() -> void:
	for frame in 4:
		await get_tree().process_frame


## Types `text` into `field` and presses Enter, as the user does.
static func _enter(field: NumberField, text: String) -> void:
	field.text = text
	field.text_changed.emit(text)
	field.text_submitted.emit(text)


func test_the_heading_names_the_rule_its_kind_and_mode() -> void:
	var section := _section()
	assert_str(section.heading_text()).contains("Catenary 1")
	assert_str(section.summary_text()).contains("example_catenary")
	assert_str(section.summary_text()).contains(SystemsText.kind_title("catenary"))
	assert_str(section.summary_text()).contains(SystemsText.mode_title("heavy_rail"))
	assert_float(section.field("parameter.mast_offset").value()).is_equal(3.25)
	assert_float(section.field("parameter.contact_height").value()).is_equal(5.5)
	assert_float(section.field("track.0.from").value()).is_equal(100.0)
	assert_float(section.field("track.0.to").value()).is_equal(1400.0)


## Criterion 3 and mutant 4: a parameter edit sends exactly one `generator.set {id, parameters}`, never a `generator.create`.
func test_a_parameter_edit_sends_exactly_one_generator_set() -> void:
	var section := _section()
	_enter(section.field("parameter.contact_height"), "6.25")
	await _settle()
	assert_int(_sets().size()).is_equal(1)
	assert_array(_creates()).is_empty()
	assert_dict(_sets()[0]["params"]).is_equal({"id": "gen-1", "parameters": {"mast_offset": 3.25, "contact_height": 6.25}})
	assert_int(section.set_count()).is_equal(1)


func test_an_input_edit_sends_the_whole_spec_in_one_generator_set() -> void:
	var section := _section()
	_enter(section.field("track.0.to"), "1.2")
	await _settle()
	assert_int(_sets().size()).is_equal(1)
	assert_dict(_sets()[0]["params"]).is_equal({"id": "gen-1", "spec": {"kind": "rule", "rule": SHA,
		"inputs": {"tracks": [{"design": "rail-1", "s_from": 100.0, "s_to": 1200.0}], "side": 1}}})
	# The list's side is a JSON number read as a float; the wire's is an int.
	assert_int(typeof(_sets()[0]["params"]["spec"]["inputs"]["side"])).is_equal(TYPE_INT)
	section.side_option().select(1)
	section.side_option().item_selected.emit(1)
	await _settle()
	assert_int(_sets().size()).is_equal(2)
	assert_int(int(_sets()[1]["params"]["spec"]["inputs"]["side"])).is_equal(-1)


## Criterion 3: a refused value shows the key's sentence beside its field, and the value is put back.
func test_a_refused_value_shows_its_sentence_beside_the_field_and_is_put_back() -> void:
	var section := _section()
	_set_refusal = {"code": "bad_params", "key": "rule.range_too_short", "message": "the range is 20.000 m long",
		"args": {"length": 20.0, "limit": 40.0}}
	_enter(section.field("track.0.to"), "0.12")
	await _settle()
	var text := section.error_text("track.0.to")
	assert_str(text).contains(Fmt.length_m(20.0))
	assert_str(text).contains(Fmt.length_m(40.0))
	assert_float(section.field("track.0.to").value()).is_equal(1400.0)
	assert_str(section.error_text("parameter.mast_offset")).is_empty()
	# A parameter's refusal goes beside that parameter.
	_set_refusal = {"code": "bad_params", "key": "rule.parameter", "message": "bad", "args": {"parameter": "mast_offset"}}
	_enter(section.field("parameter.mast_offset"), "9")
	await _settle()
	assert_str(section.error_text("parameter.mast_offset")).contains(SystemsText.parameter_title("mast_offset"))
	assert_float(section.field("parameter.mast_offset").value()).is_equal(3.25)
	# A crossing's road refused goes beside the road, and the choice is put back.
	var crossing := _section(_crossing_generator(), _crossing_rule())
	_set_refusal = {"code": "bad_params", "key": "rule.no_intersection", "message": "no", "args": {"rail": "rail-1", "road": "road-1"}}
	crossing.commit(RuleInspectorSection.ROAD_KEY, "road-1")
	await _settle()
	assert_str(crossing.error_text(RuleInspectorSection.ROAD_KEY)).is_equal(SystemsText.template_of("rule.no_intersection"))


## Criterion 3 and mutant 3: a flag is translated with the limit and the mode its refusal names, and leaves with the next clean list.
func test_a_flag_is_translated_and_cleared_by_a_clean_rerun() -> void:
	_preview_refusal = {"code": "bad_params", "key": "rule.limit_missing", "message": "the active rule pack lacks it",
		"args": {"name": "catenary.stagger_m", "mode": "heavy_rail"}}
	var section := _section(_generator(["rule.limit_missing"]))
	section.refresh_status()
	await _settle()
	var flag := section.flag_text()
	assert_str(flag).contains(SystemsText.limit_title("catenary.stagger_m"))
	assert_str(flag).contains(SystemsText.mode_title("heavy_rail"))
	assert_str(flag).not_contains("{")
	# The pack is put back: the next patch's list has no flag, and the section shows none.
	_preview_refusal = {}
	section.show_generator(_generator([]), _rule(), _designs())
	section.refresh_status()
	await _settle()
	assert_str(section.flag_text()).is_empty()


func test_an_outdated_rule_says_why_and_offers_the_rerun() -> void:
	var section := _section()
	assert_bool(section.rerun_button().visible).is_false()
	var generator := _generator()
	generator["outdated"] = ["structure"]
	section.show_generator(generator, _rule(), _designs())
	assert_str(section.flag_text()).is_equal("Out of date: a structure changed since the rule ran.")
	assert_bool(section.rerun_button().visible).is_true()
	var asked := [0]
	section.rerun_requested.connect(func() -> void: asked[0] += 1)
	section.rerun_button().pressed.emit()
	assert_int(asked[0]).is_equal(1)


func test_a_deleted_design_flag_has_its_sentence() -> void:
	var section := _section(_generator(["placement.alignment_missing"]))
	assert_str(section.flag_text()).is_equal(SystemsText.template_of("placement.alignment_missing"))


## Mutant 2: each place the rule could not fill is listed, with a "Go to" naming its design and station.
func test_the_places_not_filled_are_listed_with_go_to() -> void:
	_not_placed = [{"slot": "barrier@rail-1+road-1:before", "key": "rule.station_range", "message": "off", "args": {"station": 12.5}},
		{"slot": "mast@rail-1:7", "key": "rule.span_below_min", "message": "tight", "args": {}}]
	var section := _section()
	section.refresh_status()
	await _settle()
	var texts := section.place_texts()
	assert_int(texts.size()).is_equal(2)
	assert_str(texts[0]).contains(SystemsText.slot_title("barrier@rail-1+road-1:before"))
	assert_str(texts[0]).contains(Fmt.station(12.5))
	assert_str(texts[1]).contains(SystemsText.slot_title("mast@rail-1:7"))
	assert_int(section.go_buttons().size()).is_equal(2)
	var went: Array = []
	section.go_requested.connect(func(design_id: String, s: float) -> void: went.append([design_id, s]))
	section.go_buttons()[0].pressed.emit()
	section.go_buttons()[1].pressed.emit()
	# The barrier stands on the road at its station; the mast, with no station, at the middle of the range on the rail.
	assert_array(went).is_equal([["road-1", 12.5], ["rail-1", 750.0]])


func test_a_set_reply_replaces_the_places_not_filled() -> void:
	_not_placed = [{"slot": "mast@rail-1:7", "key": "rule.span_below_min", "message": "tight", "args": {}}]
	var section := _section()
	section.refresh_status()
	await _settle()
	assert_int(section.place_texts().size()).is_equal(1)
	_not_placed = []
	_enter(section.field("parameter.mast_offset"), "3.5")
	await _settle()
	assert_int(section.place_texts().size()).is_equal(0)
	assert_array(section.go_buttons()).is_empty()


## T-197 Part B: a signal before the start of its design's range is worded from its four arguments, stations in km and the design by
## its name, and the Inspector lists it.
func test_a_signal_before_the_start_of_its_design_is_worded_from_its_arguments() -> void:
	var args := {"design": "leg-1", "station": -12.5, "start": 0.0, "end": 420.0}
	var designs := [{"alignment_id": "leg-1", "name": "Turnout 3 leg", "mode": "heavy_rail"}]
	var text := SystemsText.sentence("rule.signal_before_start", args, "the English", designs)
	assert_str(text).is_equal("Signal not placed: it would stand at %s, before the start of Turnout 3 leg (%s–%s)." % [
		Fmt.station(-12.5), Fmt.station(0.0), Fmt.station(420.0)])
	assert_str(Fmt.station(420.0)).is_equal("km 0.420")
	# Without the design among the names, its id stands in.
	assert_str(SystemsText.sentence("rule.signal_before_start", args)).contains("before the start of leg-1 (")
	var item := {"slot": "signal@node-1:route-2", "key": "rule.signal_before_start", "message": "before start", "args": args}
	assert_str(SystemsText.not_placed_sentence(item, designs)).is_equal(text)
	_not_placed = [item]
	var section := _section()
	section.refresh_status()
	await _settle()
	assert_array(Array(section.place_texts())).is_equal([SystemsText.not_placed_sentence(item, _designs())])
	assert_int(section.go_buttons().size()).is_equal(1)


func test_the_slot_design_of_each_role() -> void:
	assert_str(SystemsText.slot_design("barrier@rail-1+road-1:after")).is_equal("road-1")
	assert_str(SystemsText.slot_design("deck@rail-1+road-1")).is_equal("rail-1")
	assert_str(SystemsText.slot_design("mast@rail-1:3")).is_equal("rail-1")
	assert_str(SystemsText.slot_design("platform@rail-1")).is_equal("rail-1")


## T-264 contract 1: "Edit…" asks for the generator's own dialog, and the Systems editor opens it on the generator, in edit mode.
func test_edit_opens_the_generators_dialog_on_its_inputs() -> void:
	var section := _section()
	var asked: Array = []
	section.edit_requested.connect(func(generator: Dictionary) -> void: asked.append(generator))
	assert_str(section.edit_button().text).is_equal("Edit…")
	section.edit_button().pressed.emit()
	assert_int(asked.size()).is_equal(1)
	assert_str(String(asked[0]["id"])).is_equal("gen-1")
	var world: SubViewport = auto_free(SubViewport.new())
	add_child(world)
	var library: LibraryEditor = auto_free(LibraryEditor.new())
	add_child(library)
	library.setup(null, world, null)
	var editor: SystemsEditor = auto_free(SystemsEditor.new())
	add_child(editor)
	editor.setup(null, world, null, library)
	editor.set_request_override(func(method: String, params: Dictionary) -> IpcEnvelope:
		_calls.append({"method": method, "params": params.duplicate(true)})
		await get_tree().process_frame
		var envelope := IpcEnvelope.new()
		envelope.type = "res"
		envelope.error = {}
		envelope.result = {"rules": [_rule()]} if method == "rule.list" else {}
		return envelope)
	editor.set_designs_override(_designs())
	await editor.open_generator_dialog(asked[0])
	var dialog := editor.dialog()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.generator_id()).is_equal("gen-1")
	assert_array(dialog.tracks()).is_equal([{"design": "rail-1", "s_from": 100.0, "s_to": 1400.0}])
	assert_float(dialog.field("parameter.mast_offset").value()).is_equal(3.25)
	assert_str(dialog.ok_button_text).is_equal("Apply")
	dialog.hide()


## T-287: a speed parameter is shown and typed in km/h and sent in m/s, and the station name of a signs rule is an input.
func test_a_signs_generator_edits_a_speed_in_km_h_and_its_station_name() -> void:
	var rule := _rule()
	rule["kind"] = "signs"
	rule["parameters"] = [{"name": "warning_drop", "default": 20.0 / 3.6, "dimension": "speed", "text": "20 km/h"}]
	var generator := _generator()
	generator["parameters"] = {}
	(generator["spec"]["inputs"] as Dictionary)["station_name"] = "Quay"
	var section := _section(generator, rule)
	assert_float(section.field("parameter.warning_drop").value()).is_equal(20.0)
	_enter(section.field("parameter.warning_drop"), "30")
	await _settle()
	assert_float(float(_sets()[0]["params"]["parameters"]["warning_drop"])).is_equal_approx(30.0 / 3.6, 1e-12)
	assert_str(section.station_name_edit().text).is_equal("Quay")
	section.station_name_edit().text_submitted.emit("Mill Street ")
	await _settle()
	assert_str(String(_sets()[1]["params"]["spec"]["inputs"]["station_name"])).is_equal("Mill Street")

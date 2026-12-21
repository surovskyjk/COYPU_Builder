extends GdUnitTestSuite
## T-255, contract 7: the timeline's run picker groups the runs by vehicle under a heading with the vehicle's name, each run reading its
## tier, pattern and direction ("I130 · Os · forward") with the stale and unplayable marks of today; a heading is not a run and picking it
## binds nothing. With more than 12 runs a filter by vehicle, tier and direction narrows the list, the bound run always listed. A run whose
## scenario cell is kept gives COYPU's time beside Builder's in its tooltip. Runs without a tier stay one flat list, as before T-255.

const _RUN_ID := "groups_bound_run"
const _ALIGNMENT_ID := "groups_line"

var _chosen: PackedStringArray = PackedStringArray()


func before_test() -> void:
	_chosen = PackedStringArray()
	Session.set(&"_trainsets", {
		"ts_a": {"trainset_id": "ts_a", "name": "Railcar", "cars": []},
		"ts_b": {"trainset_id": "ts_b", "name": "Unit", "cars": []},
	})


func after_test() -> void:
	Session.set_import_coypu_result({})
	Session.set(&"_trainsets", {})
	Session.set_scenarios(_ALIGNMENT_ID, {})


func _alignment_table() -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": _ALIGNMENT_ID, "row_count": 0, "station_start": 0.0, "station_end": 40.0}
	envelope.blobs = {}
	return AlignmentTable.from_envelope(envelope)


func _run_table(run_id: String) -> RunTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"run_id": run_id, "dt": 1.0, "row_count": 3, "duration_s": 2.0, "direction": 1, "stops": []}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, 10.0, 20.0]),
		"speed": PackedFloat32Array([10.0, 10.0, 10.0]),
		"accel": PackedFloat32Array([0.0, 0.0, 0.0]),
	}
	return RunTable.from_envelope(envelope)


func _make_bar(run_id: String = _RUN_ID) -> TimelineBar:
	var controller := PlaybackController.new()
	add_child(controller)
	auto_free(controller)
	var node := TrainsetNode.build({"trainset_id": "ts_a", "cars": []})
	auto_free(node)
	controller.bind(_alignment_table(), _run_table(run_id), node, TimelineState.new())
	var bar := TimelineBar.new()
	add_child(bar)
	auto_free(bar)
	bar.size = Vector2(900.0, 140.0)
	bar.bind_playback(controller)
	bar.run_chosen.connect(func(chosen: String) -> void: _chosen.append(chosen))
	await get_tree().process_frame
	await get_tree().process_frame
	return bar


static func _run(run_id: String, trainset_id: String, tier: String, pattern: String, direction: int, extra: Dictionary = {}) -> Dictionary:
	var names := {"ts_a": "Railcar", "ts_b": "Unit"}
	var run := {"run_id": run_id, "name": String(names.get(trainset_id, "")), "alignment_id": _ALIGNMENT_ID, "trainset_id": trainset_id,
		"tier": tier, "pattern": pattern, "direction": direction, "origin": "computed", "stale": false}
	run.merge(extra, true)
	return run


## The imported run of Railcar (bound), two computed runs of Railcar, one of them stale, and two of Unit, one without its alignment.
static func _five_runs() -> Array:
	return [
		_run(_RUN_ID, "ts_a", "I150", "Os", 1, {"origin": "imported"}),
		_run("a_130_f", "ts_a", "I130", "Os", 1),
		_run("b_150_f", "ts_b", "I150", "Ex", 1),
		_run("a_130_r", "ts_a", "I130", "Os", -1, {"stale": true}),
		_run("b_lost", "ts_b", "K", "Os", -1, {"alignment_id": ""}),
	]


static func _items(picker: OptionButton) -> PackedStringArray:
	var items := PackedStringArray()
	for i in picker.item_count:
		items.append(("— %s" if picker.get_popup().is_item_separator(i) else "%s") % picker.get_item_text(i))
	return items


# --- the labels -------------------------------------------------------------------------------------------------------------

func test_a_runs_identity_reads_its_tier_pattern_and_direction() -> void:
	assert_str(TimelineBar.identity_text(_run("x", "ts_a", "I130", "Os", 1))).is_equal("I130 · Os · forward")
	assert_str(TimelineBar.identity_text(_run("x", "ts_a", "TTP", "Ex", -1))).is_equal("TTP · Ex · reverse")
	assert_str(TimelineBar.identity_text(_run("x", "ts_a", "K", "", 1))).is_equal("K · forward")
	assert_str(TimelineBar.identity_text({"run_id": "csv", "direction": 1})).is_empty()


# --- the grouping -----------------------------------------------------------------------------------------------------------

## The runs of each vehicle follow its heading, in the order the vehicle's first run is listed; the closed picker reads the bound run's
## vehicle and identity; the marks stay, and a run that cannot be played is listed disabled.
func test_the_picker_groups_the_runs_by_vehicle_under_its_heading() -> void:
	Session.set_import_coypu_result({"runs": _five_runs()})
	var bar := await _make_bar()
	var picker := bar.run_picker()
	assert_array(Array(_items(picker))).is_equal([
		"— Railcar", "I150 · Os · forward", "I130 · Os · forward · computed", "I130 · Os · reverse · computed, stale",
		"— Unit", "I150 · Ex · forward · computed", "K · Os · reverse · computed",
	])
	assert_array(Array(bar.picker_run_ids())).is_equal(["", _RUN_ID, "a_130_f", "a_130_r", "", "b_150_f", "b_lost"])
	assert_int(picker.selected).is_equal(1)
	assert_str(picker.text).is_equal("Railcar · I150 · Os · forward")
	assert_bool(picker.disabled).is_false()
	assert_bool(picker.get_popup().is_item_disabled(6)).append_failure_message("a run without its alignment is playable").is_true()
	assert_bool(picker.get_popup().is_item_disabled(5)).is_false()
	assert_str(picker.get_popup().get_item_tooltip(3)).starts_with("Railcar\n")
	assert_str(picker.get_popup().get_item_tooltip(3)).contains("Compute runs again")
	assert_bool(bar.run_filter_button().visible).append_failure_message("five runs need no filter").is_false()


func test_picking_a_run_binds_it_and_a_heading_binds_nothing() -> void:
	Session.set_import_coypu_result({"runs": _five_runs()})
	var bar := await _make_bar()
	var picker := bar.run_picker()
	picker.item_selected.emit(5)
	picker.item_selected.emit(4)
	picker.item_selected.emit(0)
	assert_array(Array(_chosen)).is_equal(["b_150_f"])
	assert_int(bar.picker_item_of("b_150_f")).is_equal(5)
	assert_int(bar.picker_item_of("")).is_equal(-1)


## One run with a tier per vehicle is no group: each item reads the vehicle's name and the run's identity. Runs without a tier stay the
## flat list of names of before T-255.
func test_one_run_per_vehicle_or_runs_without_a_tier_stay_a_flat_list() -> void:
	Session.set_import_coypu_result({"runs": [_run(_RUN_ID, "ts_a", "I150", "Os", 1, {"origin": "imported"}), _run("b", "ts_b", "I130", "Sp", -1)]})
	var bar := await _make_bar()
	assert_array(Array(_items(bar.run_picker()))).is_equal(["Railcar · I150 · Os · forward", "Unit · I130 · Sp · reverse · computed"])
	assert_str(bar.run_picker().text).is_equal("Railcar · I150 · Os · forward")
	Session.set_import_coypu_result({"runs": [
		{"run_id": _RUN_ID, "name": "First", "alignment_id": _ALIGNMENT_ID, "trainset_id": "ts_a"},
		{"run_id": "second", "name": "Second", "alignment_id": _ALIGNMENT_ID, "trainset_id": "ts_a"},
	]})
	await get_tree().process_frame
	assert_array(Array(_items(bar.run_picker()))).is_equal(["First", "Second"])
	# a flat list keeps the project's order of runs, not the vehicles' order
	Session.set_import_coypu_result({"runs": [
		_run(_RUN_ID, "ts_a", "I150", "Os", 1, {"origin": "imported"}),
		_run("b", "ts_b", "I150", "Os", 1, {"origin": "imported"}),
		{"run_id": "third", "name": "Third", "alignment_id": _ALIGNMENT_ID, "trainset_id": "ts_a"},
	]})
	await get_tree().process_frame
	assert_array(Array(_items(bar.run_picker()))).is_equal(["Railcar · I150 · Os · forward", "Unit · I150 · Os · forward", "Third"])


# --- the filter -------------------------------------------------------------------------------------------------------------

## Thirteen runs: Railcar and Unit on four tiers, Railcar also reverse on I100 to K and TTP forward.
static func _thirteen_runs() -> Array:
	var runs: Array = [_run(_RUN_ID, "ts_a", "I150", "Os", 1, {"origin": "imported"})]
	for tier: String in ["I100", "I130", "K"]:
		runs.append(_run("a_%s_f" % tier, "ts_a", tier, "Os", 1))
	for tier: String in ["I100", "I130", "I150", "K"]:
		runs.append(_run("a_%s_r" % tier, "ts_a", tier, "Os", -1))
		runs.append(_run("b_%s_f" % tier, "ts_b", tier, "Os", 1))
	runs.append(_run("a_TTP_f", "ts_a", "TTP", "Os", 1))
	return runs


func test_with_more_than_twelve_runs_the_filter_narrows_by_vehicle_tier_and_direction() -> void:
	Session.set_import_coypu_result({"runs": _thirteen_runs()})
	var bar := await _make_bar()
	var filter := bar.run_filter_button()
	assert_bool(filter.visible).is_true()
	assert_int(bar.picker_run_ids().size()).is_equal(15)  # 13 runs and 2 headings
	bar.set_run_filter({"tier": "I130"})
	assert_array(Array(bar.picker_run_ids())).is_equal(["", _RUN_ID, "a_I130_f", "a_I130_r", "", "b_I130_f"])
	assert_str(filter.text).is_equal("Filtered")
	bar.set_run_filter({"tier": "I130", "direction": -1})
	assert_array(Array(bar.picker_run_ids())).append_failure_message("the bound run is always listed").is_equal(["", _RUN_ID, "a_I130_r"])
	bar.set_run_filter({"trainset_id": "ts_b"})
	assert_array(Array(bar.picker_run_ids())).is_equal(["", _RUN_ID, "", "b_I100_f", "b_I130_f", "b_I150_f", "b_K_f"])
	# the menu: a radio item per vehicle, tier and direction, under headings; choosing one narrows the list
	var popup := filter.get_popup()
	var texts := PackedStringArray()
	for i in popup.item_count:
		texts.append(popup.get_item_text(i))
	assert_array(Array(texts)).is_equal([
		"Vehicle", "All vehicles", "Railcar", "Unit", "Tier", "All tiers", "I150", "I100", "I130", "K", "TTP",
		"Direction", "Both directions", "forward", "reverse"])
	assert_bool(popup.is_item_checked(texts.find("Unit"))).is_true()
	popup.id_pressed.emit(popup.get_item_id(texts.find("All vehicles")))
	popup.id_pressed.emit(popup.get_item_id(texts.find("TTP")))
	assert_array(Array(bar.picker_run_ids())).is_equal(["", _RUN_ID, "a_TTP_f"])
	assert_dict(bar.run_filter()).is_equal({"trainset_id": "", "tier": "TTP"})
	popup.id_pressed.emit(popup.get_item_id(texts.find("Tier")))  # a heading changes nothing
	assert_dict(bar.run_filter()).is_equal({"trainset_id": "", "tier": "TTP"})
	# down to twelve runs: no filter, and every run is listed again
	var twelve := _thirteen_runs().slice(0, 12)
	Session.set_import_coypu_result({"runs": twelve})
	await get_tree().process_frame
	assert_bool(filter.visible).is_false()
	assert_dict(bar.run_filter()).is_empty()
	assert_int(bar.picker_run_ids().size()).is_equal(14)


func test_the_filter_rule() -> void:
	var run := _run("x", "ts_a", "I130", "Os", -1)
	assert_bool(TimelineBar.passes_filter(run, {})).is_true()
	assert_bool(TimelineBar.passes_filter(run, {"trainset_id": "ts_a", "tier": "I130", "direction": -1})).is_true()
	assert_bool(TimelineBar.passes_filter(run, {"trainset_id": "ts_b"})).is_false()
	assert_bool(TimelineBar.passes_filter(run, {"tier": "I150"})).is_false()
	assert_bool(TimelineBar.passes_filter(run, {"direction": 1})).is_false()
	assert_bool(TimelineBar.passes_filter(run, {"trainset_id": "", "tier": "", "direction": 0})).is_true()


# --- the scenario times -----------------------------------------------------------------------------------------------------

func test_a_run_with_a_scenario_cell_gives_coypus_time_beside_builders() -> void:
	Session.set_import_coypu_result({"runs": _five_runs()})
	Session.set_scenarios(_ALIGNMENT_ID, {"cells": [
		{"vehicle_index": 0, "tier": "I130", "direction": 1, "pattern": "Os", "run_id": "a_130_f", "raw_origin_dest_s": 1100.0,
			"origin_dest_s": 1100.4, "raw_total_run_s": 1159.1, "total_run_s": 1159.6},
		{"vehicle_index": 1, "tier": "I150", "direction": 1, "pattern": "Ex", "run_id": "b_150_f", "raw_origin_dest_s": null,
			"origin_dest_s": null, "raw_total_run_s": 1143.3, "total_run_s": 1143.0},
		{"vehicle_index": 0, "tier": "K", "direction": 1, "pattern": "Os", "run_id": null, "raw_origin_dest_s": 990.0},
	]})
	var bar := await _make_bar()
	var popup := bar.run_picker().get_popup()
	var between := "Origin to destination: COYPU %s, Builder %s" % [Fmt.duration(1100.0), Fmt.duration(1100.4)]
	assert_str(popup.get_item_tooltip(bar.picker_item_of("a_130_f"))).is_equal("Railcar\n%s\n%s" % [
		TimelineBar.run_mark_tip(_run("a_130_f", "ts_a", "I130", "Os", 1)), between])
	assert_str(popup.get_item_tooltip(bar.picker_item_of("b_150_f"))).ends_with(
		"Whole run: COYPU %s, Builder %s" % [Fmt.duration(1143.3), Fmt.duration(1143.0)])
	assert_str(popup.get_item_tooltip(bar.picker_item_of(_RUN_ID))).is_equal("Railcar")
	assert_str(TimelineBar.scenario_tip({})).is_empty()
	assert_str(TimelineBar.scenario_tip({"raw_origin_dest_s": 990.0})).is_empty()

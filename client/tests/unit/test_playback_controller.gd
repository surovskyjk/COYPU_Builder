extends GdUnitTestSuite
## The transport of [PlaybackController] (T-141, ADR 0011): every transport method, the rate snapping, faster and slower at both
## ends, next and previous stop around and at a stop, a seek outside the run, the unbound no-ops, and the lead station being current
## in the same call as a seek. A canned alignment table, an empty trainset and a canned run stand in for the backend, so no test
## reaches one; the controller and the timeline are freed with [method auto_free].

const _EPS := 1e-4

## A value that came from the run table (a stop time, a seek to a station): it is first checked not to be NaN, since
## `is_equal_approx` passes on NaN (review decision 5).
func _assert_at(actual: float, expected: float, label: String) -> void:
	assert_bool(is_nan(actual)).append_failure_message("%s is NaN" % label).is_false()
	assert_float(actual).append_failure_message(label).is_equal_approx(expected, _EPS)

## A run of five rows 1 s apart: row i is at i seconds and at 10 i metres, so the station reached at t seconds is 10 t metres. The
## stops are at 10 m (arriving at 1 s) and at 30 m (arriving at 3 s).
const _STATIONS := [0.0, 10.0, 20.0, 30.0, 40.0]
const _STOPS := [
	{"station_m": 30.0, "dwell_s": 2.0, "name": "Second", "stop_id": "s2", "patterns": []},
	{"station_m": 10.0, "dwell_s": 1.0, "name": "First", "stop_id": "s1", "patterns": []},
]


func _alignment_table() -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "controller_test_line", "row_count": 0, "station_start": 0.0, "station_end": 40.0}
	envelope.blobs = {}
	return AlignmentTable.from_envelope(envelope)


func _run_table(stations: Array = _STATIONS, direction: int = 1) -> RunTable:
	var station := PackedFloat32Array()
	var speed := PackedFloat32Array()
	var accel := PackedFloat32Array()
	for s: float in stations:
		station.append(s)
		speed.append(10.0)
		accel.append(0.0)
	var envelope := IpcEnvelope.new()
	envelope.result = {
		"run_id": "controller_test_run",
		"dt": 1.0,
		"row_count": stations.size(),
		"duration_s": float(stations.size() - 1),
		"direction": direction,
		"stops": _STOPS,
	}
	envelope.blobs = {"station": station, "speed": speed, "accel": accel}
	return RunTable.from_envelope(envelope)


## A controller bound to the canned run, paused at 0 s, with an empty consist.
func _bound_controller(stations: Array = _STATIONS, direction: int = 1, length_m := 0.0) -> PlaybackController:
	var controller := PlaybackController.new()
	auto_free(controller)
	var node := TrainsetNode.build({"trainset_id": "controller_test_trainset", "cars": [], "length_m": length_m})
	auto_free(node)
	controller.bind(_alignment_table(), _run_table(stations, direction), node, TimelineState.new())
	return controller


func _unbound_controller() -> PlaybackController:
	var controller := PlaybackController.new()
	auto_free(controller)
	return controller


# --- binding ----------------------------------------------------------------------------------------------------------

func test_bind_makes_the_controller_bound_paused_and_at_the_start() -> void:
	var controller := _bound_controller()
	assert_bool(controller.is_bound()).is_true()
	assert_bool(controller.is_playing()).is_false()
	assert_float(controller.time()).is_equal(0.0)
	assert_float(controller.duration()).is_equal_approx(4.0, _EPS)
	assert_float(controller.rate()).is_equal_approx(1.0, _EPS)
	assert_float(controller.lead_station()).is_equal_approx(0.0, _EPS)
	assert_str(controller.alignment_id()).is_equal("controller_test_line")


func test_bind_caches_the_stop_times_in_time_order() -> void:
	var controller := _bound_controller()
	var stops := controller.stop_times()
	assert_int(stops.size()).is_equal(2)
	if stops.size() != 2:
		return
	assert_str(String((stops[0]["stop"] as Dictionary)["name"])).is_equal("First")
	_assert_at(float(stops[0]["arrive_s"]), 1.0, "first stop arrival")
	_assert_at(float(stops[1]["arrive_s"]), 3.0, "second stop arrival")
	_assert_at(float(stops[1]["depart_s"]), 4.0, "second stop departure")


func test_unbind_forgets_the_run_and_the_stops() -> void:
	var controller := _bound_controller()
	controller.unbind()
	assert_bool(controller.is_bound()).is_false()
	assert_int(controller.stop_times().size()).is_equal(0)
	assert_bool(controller.run_table() == null).is_true()


# --- the transport ----------------------------------------------------------------------------------------------------

func test_play_and_pause_change_the_playing_state() -> void:
	var controller := _bound_controller()
	controller.play()
	assert_bool(controller.is_playing()).is_true()
	controller.pause()
	assert_bool(controller.is_playing()).is_false()


func test_toggle_flips_the_playing_state_each_call() -> void:
	var controller := _bound_controller()
	controller.toggle()
	assert_bool(controller.is_playing()).is_true()
	controller.toggle()
	assert_bool(controller.is_playing()).is_false()
	controller.toggle()
	assert_bool(controller.is_playing()).is_true()


func test_seek_moves_the_clock_and_clamps_to_the_run() -> void:
	var controller := _bound_controller()
	controller.seek(2.5)
	assert_float(controller.time()).is_equal_approx(2.5, _EPS)
	controller.seek(-5.0)
	assert_float(controller.time()).is_equal(0.0)
	controller.seek(99.0)
	assert_float(controller.time()).is_equal_approx(4.0, _EPS)


func test_step_moves_by_the_given_seconds_and_keeps_the_playing_state() -> void:
	var controller := _bound_controller()
	controller.seek(1.0)
	controller.step(0.5)
	assert_float(controller.time()).is_equal_approx(1.5, _EPS)
	controller.step(-10.0)
	assert_float(controller.time()).is_equal(0.0)
	controller.play()
	controller.step(1.0)
	assert_bool(controller.is_playing()).append_failure_message("a step does not pause").is_true()
	controller.pause()
	controller.step(1.0)
	assert_bool(controller.is_playing()).is_false()


func test_set_rate_snaps_to_the_nearest_rate() -> void:
	var controller := _bound_controller()
	controller.set_rate(0.3)
	assert_float(controller.rate()).is_equal_approx(0.25, _EPS)
	controller.set_rate(1.4)
	assert_float(controller.rate()).is_equal_approx(1.0, _EPS)
	controller.set_rate(3.0)
	assert_float(controller.rate()).append_failure_message("a tie goes to the lower rate").is_equal_approx(2.0, _EPS)
	controller.set_rate(100.0)
	assert_float(controller.rate()).is_equal_approx(16.0, _EPS)
	controller.set_rate(0.01)
	assert_float(controller.rate()).is_equal_approx(0.25, _EPS)


func test_the_rates_are_the_documented_seven() -> void:
	assert_array(PlaybackController.RATES).is_equal([0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0])


func test_faster_and_slower_step_through_the_rates() -> void:
	var controller := _bound_controller()
	controller.faster()
	assert_float(controller.rate()).is_equal_approx(2.0, _EPS)
	controller.slower()
	controller.slower()
	assert_float(controller.rate()).is_equal_approx(0.5, _EPS)


func test_faster_and_slower_stop_at_both_ends() -> void:
	var controller := _bound_controller()
	controller.set_rate(16.0)
	controller.faster()
	assert_float(controller.rate()).is_equal_approx(16.0, _EPS)
	controller.set_rate(0.25)
	controller.slower()
	assert_float(controller.rate()).is_equal_approx(0.25, _EPS)


func test_loop_is_set_and_read_back() -> void:
	var controller := _bound_controller()
	assert_bool(controller.loops()).is_false()
	controller.set_loop(true)
	assert_bool(controller.loops()).is_true()
	controller.set_loop(false)
	assert_bool(controller.loops()).is_false()


# --- stops and the station seek ---------------------------------------------------------------------------------------

func test_next_stop_from_the_start_goes_to_the_first_stop() -> void:
	var controller := _bound_controller()
	controller.next_stop()
	_assert_at(controller.time(), 1.0, "next stop from the start")
	_assert_at(controller.lead_station(), 10.0, "lead at the first stop")


func test_next_stop_at_a_stop_skips_to_the_following_one() -> void:
	var controller := _bound_controller()
	controller.seek(1.0)
	controller.next_stop()
	assert_float(controller.time()).is_equal_approx(3.0, _EPS)
	controller.next_stop()
	assert_float(controller.time()).append_failure_message("past the last stop nothing moves").is_equal_approx(3.0, _EPS)


func test_next_stop_just_before_a_stop_skips_it_as_the_spec_states() -> void:
	# An arrival within 0.05 s ahead of the playhead does not count as "after" it.
	var controller := _bound_controller()
	controller.seek(0.98)
	controller.next_stop()
	assert_float(controller.time()).is_equal_approx(3.0, _EPS)


func test_previous_stop_around_and_at_a_stop() -> void:
	var controller := _bound_controller()
	controller.seek(3.5)
	controller.previous_stop()
	assert_float(controller.time()).is_equal_approx(3.0, _EPS)
	controller.previous_stop()
	assert_float(controller.time()).is_equal_approx(1.0, _EPS)
	controller.seek(1.5)
	controller.previous_stop()
	assert_float(controller.time()).is_equal_approx(1.0, _EPS)
	controller.previous_stop()
	assert_float(controller.time()).append_failure_message("before the first stop the seek goes to 0").is_equal(0.0)


func test_previous_stop_at_a_stop_goes_to_the_one_before() -> void:
	var controller := _bound_controller()
	controller.seek(3.0)
	controller.previous_stop()
	assert_float(controller.time()).is_equal_approx(1.0, _EPS)


func test_seek_station_seeks_to_the_station_and_the_lead_is_there() -> void:
	var controller := _bound_controller()
	controller.seek_station(25.0)
	_assert_at(controller.time(), 2.5, "time after the seek")
	_assert_at(controller.lead_station(), 25.0, "lead after the seek")


func test_seek_station_outside_the_run_goes_to_the_nearer_end() -> void:
	var controller := _bound_controller()
	controller.seek_station(-500.0)
	assert_float(controller.time()).is_equal(0.0)
	controller.seek_station(5000.0)
	_assert_at(controller.time(), 4.0, "time at the far end")
	_assert_at(controller.lead_station(), 40.0, "lead at the far end")


func test_seek_station_on_a_reverse_run() -> void:
	var controller := _bound_controller([40.0, 30.0, 20.0, 10.0, 0.0], -1)
	controller.seek_station(20.0)
	_assert_at(controller.time(), 2.0, "time on the reverse run")
	_assert_at(controller.lead_station(), 20.0, "lead on the reverse run")


func test_the_first_view_is_the_first_moment_the_whole_train_is_on_the_track() -> void:
	var controller := _bound_controller(_STATIONS, 1, 15.0)
	controller.show_whole_train()
	_assert_at(controller.time(), 1.5, "the front is one train length past the track's start")
	assert_bool(controller.is_playing()).is_false()
	var reverse := _bound_controller([40.0, 30.0, 20.0, 10.0, 0.0], -1, 15.0)
	reverse.show_whole_train()
	_assert_at(reverse.lead_station(), 25.0, "lead on the reverse run")
	var inside := _bound_controller([20.0, 30.0, 40.0], 1, 15.0)
	inside.show_whole_train()
	assert_float(inside.time()).append_failure_message("the whole train is on the track at 0").is_equal(0.0)


# --- the lead after a seek while paused -------------------------------------------------------------------------------

## The readout and the Profile cursor read [method PlaybackController.lead_station] in the call after a seek, so it must not wait for
## the next frame: the controller is paused and nothing calls `_process`.
func test_lead_station_is_current_right_after_a_seek_while_paused() -> void:
	var controller := _bound_controller()
	assert_bool(controller.is_playing()).is_false()
	controller.seek(2.0)
	assert_float(controller.lead_station()).is_equal_approx(20.0, _EPS)
	controller.seek_station(30.0)
	_assert_at(controller.lead_station(), 30.0, "lead after seek_station")
	# From 3 s (30 m), one second back is 2 s, which is the 20 m row.
	controller.step(-1.0)
	assert_float(controller.lead_station()).is_equal_approx(20.0, _EPS)


func test_playing_advances_the_clock_and_the_lead_each_frame() -> void:
	var controller := _bound_controller()
	controller.play()
	controller._process(0.5)
	assert_float(controller.time()).is_equal_approx(0.5, _EPS)
	assert_float(controller.lead_station()).is_equal_approx(5.0, _EPS)
	assert_float(controller.current_speed()).is_equal_approx(10.0, _EPS)


# --- the unbound no-ops -----------------------------------------------------------------------------------------------

func test_every_transport_method_is_a_no_op_when_unbound() -> void:
	var controller := _unbound_controller()
	assert_bool(controller.is_bound()).is_false()
	controller.play()
	controller.toggle()
	assert_bool(controller.is_playing()).is_false()
	controller.seek(2.0)
	controller.seek_station(20.0)
	controller.step(1.0)
	controller.set_rate(4.0)
	controller.faster()
	controller.slower()
	controller.set_loop(true)
	controller.next_stop()
	controller.previous_stop()
	controller.pause()
	assert_float(controller.time()).is_equal(0.0)
	assert_float(controller.duration()).is_equal(0.0)
	assert_float(controller.rate()).is_equal_approx(1.0, _EPS)
	assert_bool(controller.loops()).is_false()
	assert_int(controller.stop_times().size()).is_equal(0)
	assert_float(controller.lead_station()).is_equal(0.0)


func test_bind_with_no_run_leaves_the_controller_unbound() -> void:
	var controller := _unbound_controller()
	var node := TrainsetNode.build({"trainset_id": "controller_test_trainset", "cars": []})
	auto_free(node)
	controller.bind(_alignment_table(), null, node, TimelineState.new())
	assert_bool(controller.is_bound()).is_false()
	controller.seek(1.0)
	assert_float(controller.time()).is_equal(0.0)


# --- review decisions (T-141 fix round): the end of the run, the rate and loop signal, the trainset's name ----------------------

## Review decision 6: a play from the end of the run starts it again from 0, and a toggle does the same.
func test_play_at_the_end_starts_the_run_again_from_the_start() -> void:
	var controller := _bound_controller()
	controller.seek(4.0)
	controller.play()
	_assert_at(controller.time(), 0.0, "play from the end")
	assert_bool(controller.is_playing()).is_true()


func test_toggle_at_the_end_starts_the_run_again_from_the_start() -> void:
	var controller := _bound_controller()
	controller.seek(4.0)
	controller.toggle()
	_assert_at(controller.time(), 0.0, "toggle from the end")
	assert_bool(controller.is_playing()).is_true()


## A run of no duration cannot play: play and toggle do nothing, so the clock stays and the bar keeps showing play (T-141 re-review).
func test_play_on_a_run_of_zero_duration_does_nothing() -> void:
	var controller := _bound_controller([5.0])
	assert_float(controller.duration()).is_equal(0.0)
	controller.play()
	assert_bool(controller.is_playing()).is_false()
	controller.toggle()
	assert_bool(controller.is_playing()).is_false()
	_assert_at(controller.time(), 0.0, "play on a run of no duration")


## A play from the middle keeps the time: only the end restarts the run.
func test_play_from_the_middle_keeps_the_time() -> void:
	var controller := _bound_controller()
	controller.seek(2.0)
	controller.play()
	_assert_at(controller.time(), 2.0, "play from the middle")


## Review decision 6: a run that plays to its end stops there, and the change of state reaches the EventBus.
func test_a_run_that_plays_to_its_end_stops_there() -> void:
	var controller := _bound_controller()
	var changes := [0]
	var count := func() -> void: changes[0] += 1
	EventBus.playback_state_changed.connect(count)
	controller.play()
	controller._process(10.0)
	EventBus.playback_state_changed.disconnect(count)
	_assert_at(controller.time(), 4.0, "the end of the run")
	assert_bool(controller.is_playing()).is_false()
	assert_int(changes[0]).append_failure_message("the play and the stop each flip the state once").is_equal(2)


## The bar re-reads the rate and the loop only from this signal: it fires when either changes, and not on a seek or a play.
func test_rate_or_loop_changed_fires_only_when_one_of_them_changes() -> void:
	var controller := _bound_controller()
	var changes := [0]
	var count := func() -> void: changes[0] += 1
	controller.rate_or_loop_changed.connect(count)
	controller.seek(1.0)
	controller.play()
	controller.pause()
	assert_int(changes[0]).append_failure_message("a seek and a play change neither").is_equal(0)
	controller.faster()
	assert_int(changes[0]).is_equal(1)
	controller.set_loop(true)
	assert_int(changes[0]).is_equal(2)
	controller.set_loop(true)
	controller.set_rate(2.0)
	assert_int(changes[0]).append_failure_message("setting the same values changes nothing").is_equal(2)
	controller.set_rate(16.0)
	assert_int(changes[0]).is_equal(3)
	controller.rate_or_loop_changed.disconnect(count)


## The trainset's name is the readout's fallback for a run without one (T-141): trimmed, and "" when the trainset is unnamed or unbound.
func test_the_trainset_name_is_read_from_the_bound_trainset() -> void:
	var cache: Variant = Session.get(&"_trainsets")
	Session.set(&"_trainsets", {"controller_test_trainset": {"trainset_id": "controller_test_trainset", "name": "  Kralupy consist  ", "cars": []}})
	var named := _bound_controller()
	assert_str(named.trainset_name()).is_equal("Kralupy consist")
	Session.set(&"_trainsets", {})
	var unnamed := _bound_controller()
	assert_str(unnamed.trainset_name()).is_equal("")
	assert_str(_unbound_controller().trainset_name()).is_equal("")
	Session.set(&"_trainsets", cache)

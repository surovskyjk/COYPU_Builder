extends GdUnitTestSuite
## The source of the map and the figures (T-328): the search for the nearest place, the figures of a train and of a place, both ways along the
## track, the permitted speed, and the figures' words. The track runs along the scene's +x with a row every 10 m; its columns are worked out by hand.

const NEAR := 1e-3
const RADIUS_M := 400.0

var _playback: PlaybackController
var _model: NavModel
var _figures: LiveFigures
var _tables := {}
var _place := NavPlace.new()


func before_test() -> void:
	_tables = {}
	_playback = null
	_place = NavPlace.new()
	Session._alignment_tables.erase("a")
	Session._run_tables.erase("r")
	_model = auto_free(NavModel.new())
	_model.setup(func() -> Array: return _lines(), func() -> Array: return [], func() -> PlaybackController: return _playback)
	_figures = auto_free(LiveFigures.new())
	add_child(_figures)
	_figures.setup(_model, func() -> NavPlace: return _place)
	_figures.permitted().set_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope: return null)


func after_test() -> void:
	Session._alignment_tables.erase("a")
	Session._run_tables.erase("r")
	Session._runs = [] as Array[Dictionary]
	Session.set_table_request_override(Callable())


func _lines() -> Array:
	var out := []
	for id: String in _tables:
		out.append({"id": id, "name": "Line %s" % id, "road": id.begins_with("road"), "table": _tables[id]})
	return out


## 2 km along +x: climbs 12 per mille, turns left with 60 mm of cant, 200 m above the height datum.
func _curve(id: String, z := 0.0, cant_mm := 60.0, curvature := 1.0 / RADIUS_M) -> AlignmentTable:
	var straight := PlanFixture.table(id, 2000.0, z)
	var rows := straight.row_count()
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": id, "row_count": rows, "station_start": 0.0, "station_end": 2000.0}
	envelope.blobs = {"station": PackedFloat32Array(Array(straight.stations())), "position": straight.positions(), "segment_index": PackedInt32Array()}
	var turn := Basis.looking_at(Vector3.RIGHT, Vector3.UP).get_rotation_quaternion()
	var rotations := PackedFloat32Array()
	for _row in rows:
		rotations.append_array([turn.x, turn.y, turn.z, turn.w])
	envelope.blobs["rotation"] = rotations
	for column: Array in [["roll", 0.0], ["pitch", 0.0], ["cant_mm", cant_mm], ["curvature", curvature], ["gradient", 0.012], ["elevation", 200.0]]:
		var values := PackedFloat32Array()
		values.resize(rows)
		values.fill(column[1])
		envelope.blobs[column[0]] = values
	return AlignmentTable.from_envelope(envelope)


## `is_equal_approx` passes on NAN, and NAN is what a figure without a value is.
func _near(value: float, wanted: float, tolerance: float) -> void:
	assert_bool(is_finite(value)).append_failure_message("%s instead of %s" % [value, wanted]).is_true()
	assert_float(value).is_equal_approx(wanted, tolerance)


## Binds a train to `run`. The project holds the same table of the track, as after a run was chosen.
func _bind(run: RunTable, table: AlignmentTable) -> void:
	_hold(table)
	var node := TrainsetNode.build({"trainset_id": "t", "cars": [], "length_m": 20.0})
	auto_free(node)
	_playback = auto_free(PlaybackController.new())
	_playback.bind(table, run, node, TimelineState.new())


func _hold(table: AlignmentTable) -> void:
	Session._alignment_tables["a"] = {"spacing_m": 1.0, "table": table}


## A run at 10 m/s with a stop, and a column of cant deficiency of `deficiency_mm`.
## `source` and `tier` say which cant that is with, and `cant_mm` is the designed one.
func _run(direction: int, from: float, deficiency_mm: float, source := "track", tier := "", cant_mm := NAN) -> RunTable:
	var plain := PlanFixture.run("r", direction, from, 1000.0, 400.0, 30.0, "Mill")
	var envelope := IpcEnvelope.new()
	envelope.result = {"run_id": "r", "dt": PlanFixture.DT, "row_count": plain.row_count(), "duration_s": plain.duration(), "direction": direction,
		"stops": plain.stops(), "cant_source": source, "cant_tier": tier if not tier.is_empty() else null}
	var station := PackedFloat32Array()
	var speed := PackedFloat32Array()
	var accel := PackedFloat32Array()
	var deficiency := PackedFloat32Array()
	for row in plain.row_count():
		station.append(plain.station_at(row * PlanFixture.DT))
		speed.append(plain.speed_at(row * PlanFixture.DT))
		accel.append(-0.25)
		deficiency.append(deficiency_mm)
	envelope.blobs = {"station": station, "speed": speed, "accel": accel, "cant_deficiency": deficiency}
	if not is_nan(cant_mm):
		var cant := PackedFloat32Array()
		cant.resize(plain.row_count())
		cant.fill(cant_mm)
		envelope.blobs["cant"] = cant
	return RunTable.from_envelope(envelope)


# --- the nearest place --------------------------------------------------------------------------------------------------------------

## A line that winds and crosses itself: the search by blocks gives what a look at every stretch gives.
func test_the_nearest_place_is_that_of_a_full_search() -> void:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var zeros := PackedFloat32Array()
	var rotations := PackedFloat32Array()
	for row in 1500:
		var a := row * 0.012
		stations.append(10.0 * row)
		positions.append(Vector3(900.0 * sin(a), 0.0, 700.0 * sin(1.7 * a) + row * 0.3))
		zeros.append(0.0)
		rotations.append_array([0.0, 0.0, 0.0, 1.0])
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "w", "row_count": 1500, "station_start": 0.0, "station_end": 14990.0}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations, "roll": zeros, "pitch": zeros, "cant_mm": zeros,
		"curvature": zeros, "gradient": zeros, "elevation": zeros, "segment_index": PackedInt32Array()}
	var finder := TrackFinder.new(AlignmentTable.from_envelope(envelope))
	var random := RandomNumberGenerator.new()
	random.seed = 328
	for _case in 200:
		var at := Vector2(random.randf_range(-1500.0, 1500.0), random.randf_range(-1200.0, 1700.0))
		var best := INF
		for row in positions.size() - 1:
			var a := Vector2(positions[row].x, positions[row].z)
			var b := Vector2(positions[row + 1].x, positions[row + 1].z)
			best = minf(best, Geometry2D.get_closest_point_to_segment(at, a, b).distance_to(at))
		assert_float(finder.nearest(at.x, at.y)[1]).is_equal_approx(best, 0.01)
	assert_int(finder.nearest(9000.0, 0.0, 100.0).size()).is_equal(0)


func test_a_place_on_the_plan_goes_to_the_line_within_reach_only() -> void:
	_tables["a"] = PlanFixture.table("a")
	_model.refresh(10000)
	var on_line := _model.place_at(Vector2(234.0, 8.0), 10.0)
	assert_str((on_line["track"] as NavTrack).id).is_equal("a")
	assert_float(on_line["station"]).is_equal_approx(234.0, NEAR)
	assert_float(on_line["at"][2]).is_equal_approx(0.0, NEAR)
	var beside := _model.place_at(Vector2(234.0, 60.0), 10.0)
	assert_object(beside["track"]).is_null()
	assert_float(beside["at"][2]).is_equal_approx(60.0, NEAR)


func test_the_bound_track_wins_over_one_that_lies_as_near() -> void:
	_tables["a"] = PlanFixture.table("a", 2000.0, 0.0)
	_tables["b"] = PlanFixture.table("b", 2000.0, 4.0)
	_model.refresh(10000)
	assert_str((_model.nearest(100.0, 2.0, "b")["track"] as NavTrack).id).is_equal("b")
	assert_str((_model.nearest(100.0, 2.0, "a")["track"] as NavTrack).id).is_equal("a")


# --- the figures --------------------------------------------------------------------------------------------------------------------

func test_the_figures_of_a_train_along_the_chainage() -> void:
	_tables["a"] = _curve("a")
	_bind(_run(1, 100.0, 35.0), _tables["a"])
	_playback.seek(20.0)
	_place.rides = true
	_model.refresh(10000)
	var figures := _figures.compute(_place)
	assert_bool(figures.of_train).is_true()
	_near(figures.station_m, 300.0, 0.01)
	_near(figures.speed_ms, 10.0, NEAR)
	_near(figures.accel_ms2, -0.25, NEAR)
	_near(figures.gradient, 0.012, 1e-6)
	_near(figures.radius_m, RADIUS_M, 0.01)
	assert_int(figures.turn).is_equal(1)
	_near(figures.cant_mm, 60.0, NEAR)
	_near(figures.deficiency_mm, 35.0, NEAR)
	_near(figures.height_m, 200.0, NEAR)
	assert_bool(is_nan(figures.permitted_kmh)).is_true()
	assert_str(figures.next_stop).is_equal("Mill")
	_near(figures.next_stop_m, 200.0, 0.01)
	_near(figures.next_stop_s, 20.0, NEAR)


## Against the chainage the same track falls and turns the other way for the driver.
func test_the_figures_of_a_train_against_the_chainage() -> void:
	_tables["a"] = _curve("a")
	_bind(_run(-1, 1500.0, -8.0), _tables["a"])
	_playback.seek(20.0)
	_model.refresh(10000)
	_figures.set_whose(LiveFigures.Whose.TRAIN)
	var figures := _figures.compute(_place)
	_near(figures.station_m, 1300.0, 0.01)
	_near(figures.gradient, -0.012, 1e-6)
	assert_int(figures.turn).is_equal(-1)
	_near(figures.next_stop_m, 200.0, 0.01)
	assert_str(FigureText.caption(FigureText.DEFICIENCY, figures)).is_equal("Cant excess")
	assert_str(FigureText.value(FigureText.DEFICIENCY, figures)).is_equal("8 mm")
	assert_str(FigureText.value(FigureText.RADIUS, figures)).is_equal("400 m right")
	assert_str(FigureText.value(FigureText.GRADIENT, figures)).is_equal("-12.0 ‰" if Fmt.number(-1.0, 0) == "-1" else "−12.0 ‰")


func test_a_train_at_a_stop_and_after_the_last_one() -> void:
	_tables["a"] = _curve("a")
	_bind(_run(1, 100.0, 0.0), _tables["a"])
	_model.refresh(10000)
	_playback.seek(50.0)
	var standing := _figures.of_train(_playback)
	assert_bool(standing.at_stop).is_true()
	assert_str(FigureText.caption(FigureText.NEXT_STOP, standing)).is_equal("Standing at Mill")
	_playback.seek(90.0)
	var after := _figures.of_train(_playback)
	assert_bool(after.has_next_stop).is_false()
	assert_str(FigureText.value(FigureText.NEXT_STOP, after)).is_equal(FigureText.DASH)


func test_a_straight_has_no_radius_and_no_side() -> void:
	_tables["a"] = _curve("a", 0.0, 0.0, 0.0)
	_bind(_run(1, 100.0, 0.0), _tables["a"])
	_playback.seek(20.0)
	_model.refresh(10000)
	var figures := _figures.of_train(_playback)
	assert_float(figures.radius_m).is_equal(INF)
	assert_int(figures.turn).is_equal(0)
	assert_str(FigureText.value(FigureText.RADIUS, figures)).is_equal("straight")
	assert_str(FigureText.value(FigureText.DEFICIENCY, figures)).is_equal("0 mm")


## The run's column belongs to the curves and the cant it was read with: after an edit of either there is no value, and none that is old.
func test_an_edited_track_takes_the_old_deficiency_away() -> void:
	_tables["a"] = _curve("a")
	_bind(_run(1, 100.0, 35.0), _tables["a"])
	_playback.seek(20.0)
	_model.refresh(10000)
	Session._alignment_tables["a"] = {"spacing_m": 5.0, "table": _curve("a")}  # read again, and the same
	_near(_figures.of_train(_playback).deficiency_mm, 35.0, NEAR)
	for edited: AlignmentTable in [_curve("a", 0.0, 80.0), _curve("a", 0.0, 60.0, 1.0 / 500.0)]:
		Session._alignment_tables["a"] = {"spacing_m": 5.0, "table": edited}
		var figures := _figures.of_train(_playback)
		assert_bool(is_nan(figures.deficiency_mm)).is_true()
		assert_str(FigureText.value(FigureText.DEFICIENCY, figures)).is_equal(FigureText.DASH)


## What the track does is read from its table of now, and the title says that the run is of before.
func test_after_an_edit_the_track_is_the_one_of_now_and_the_run_is_marked() -> void:
	_tables["a"] = _curve("a")
	_bind(_run(1, 100.0, 35.0), _tables["a"])
	_playback.seek(20.0)
	_model.refresh(10000)
	assert_str(FigureText.title(_figures.of_train(_playback))).is_equal("The train")
	_hold(_curve("a", 40.0, 80.0, -1.0 / 500.0))
	var figures := _figures.of_train(_playback)
	_near(figures.station_m, 300.0, 0.01)
	_near(figures.radius_m, 500.0, 0.01)
	assert_int(figures.turn).is_equal(-1)
	_near(figures.cant_mm, 80.0, NEAR)
	assert_str(FigureText.title(figures)).is_equal("The train (run out of date)")
	assert_str(FigureText.title_tip(figures)).starts_with("Line a\n")
	# Moved aside only, the track is the same for the run; but the backend can call the run stale.
	_hold(_curve("a", 40.0))
	assert_bool(_figures.of_train(_playback).run_is_old).is_false()
	Session._runs = [{"run_id": "r", "alignment_id": "a", "stale": true}] as Array[Dictionary]
	assert_bool(_figures.of_train(_playback).run_is_old).is_true()


## Between an edit and the new table nothing of the track is known: no value, and none that is old. A table that does not come is asked for once.
func test_while_the_new_table_is_missing_the_track_has_dashes() -> void:
	_tables["a"] = _curve("a")
	_bind(_run(1, 100.0, 35.0), _tables["a"])
	_playback.seek(20.0)
	_model.refresh(10000)
	var asked := []
	Session.set_table_request_override(func(params: Dictionary) -> IpcEnvelope:
		asked.append(params["alignment_id"])
		return IpcEnvelope.new())
	Session._alignment_tables.erase("a")
	for _again in 2:
		var figures := _figures.of_train(_playback)
		for id: StringName in [FigureText.DEFICIENCY, FigureText.CANT, FigureText.RADIUS, FigureText.GRADIENT, FigureText.HEIGHT]:
			assert_str(FigureText.value(id, figures)).append_failure_message(String(id)).is_equal(FigureText.DASH)
		assert_bool(is_nan(figures.easting)).is_true()
		_near(figures.station_m, 300.0, 0.01)
		_near(figures.speed_ms, 10.0, NEAR)
	assert_array(asked).is_empty()
	_figures._line._missing["since"] -= DrivenLine.ASK_AFTER_MS
	for _again in 3:
		_figures.of_train(_playback)
	assert_array(asked).is_equal(["a"])
	_hold(_curve("a"))
	_near(_figures.of_train(_playback).deficiency_mm, 35.0, NEAR)


## A track without any cant: the cant designed for the run's tier for both figures, and else none, and the words say which.
func test_the_words_say_which_cant_the_deficiency_is_with() -> void:
	_tables["a"] = _curve("a", 0.0, 0.0)
	_bind(_run(1, 100.0, 47.0, "design", "I130", 85.0), _tables["a"])
	_playback.seek(20.0)
	_model.refresh(10000)
	var designed := _figures.of_train(_playback)
	assert_str(FigureText.caption(FigureText.CANT, designed)).is_equal("Designed cant")
	assert_str(FigureText.value(FigureText.CANT, designed)).is_equal("85 mm (I130)")
	assert_str(FigureText.caption(FigureText.DEFICIENCY, designed)).is_equal("Cant deficiency (designed, I130)")
	assert_str(FigureText.value(FigureText.DEFICIENCY, designed)).is_equal("47 mm")
	_bind(_run(1, 100.0, -9.0, "design", "I130", 85.0), _tables["a"])
	assert_str(FigureText.caption(FigureText.DEFICIENCY, _figures.of_train(_playback))).is_equal("Cant excess (designed, I130)")
	_bind(_run(1, 100.0, 132.0, "none"), _tables["a"])
	_playback.seek(20.0)
	var without := _figures.of_train(_playback)
	assert_str(FigureText.caption(FigureText.CANT, without)).is_equal("Cant")
	assert_str(FigureText.value(FigureText.CANT, without)).is_equal("0 mm")
	assert_str(FigureText.caption(FigureText.DEFICIENCY, without)).is_equal("Cant deficiency (without cant)")
	# On its clock among other trains the run has the same columns.
	var shifted := _run(1, 100.0, 47.0, "design", "I130", 85.0).shifted(100.0, 1000.0)
	_near(shifted.design_cant_at(110.0), 85.0, NEAR)
	assert_bool(is_nan(shifted.design_cant_at(50.0))).is_true()
	assert_str(shifted.cant_tier()).is_equal("I130")


## A compute designs a cant for the track of the bound run: the run's columns are read again, without binding it anew.
func test_a_compute_brings_the_designed_cant_to_the_bound_run() -> void:
	_tables["a"] = _curve("a", 0.0, 0.0)
	_bind(_run(1, 100.0, 132.0, "none"), _tables["a"])
	_playback.seek(20.0)
	_model.refresh(10000)
	assert_bool(_figures.of_train(_playback).without_cant).is_true()
	Session._runs = [{"run_id": "r", "alignment_id": "a"}] as Array[Dictionary]
	Session._run_tables["r"] = {"dt": PlanFixture.DT, "table": _run(1, 100.0, 47.0, "design", "I130", 85.0)}
	assert_bool(_figures.of_train(_playback).without_cant).is_true()
	EventBus.runs_changed.emit()
	_figures.of_train(_playback)
	await get_tree().process_frame
	var figures := _figures.of_train(_playback)
	assert_bool(figures.without_cant).is_false()
	_near(figures.cant_mm, 85.0, NEAR)
	_near(figures.deficiency_mm, 47.0, NEAR)


## A run that ends as it departs from its last stop, or at the end of its stand there, still stands at it.
func test_at_the_end_of_the_run_the_train_stands_at_its_last_stop() -> void:
	_tables["a"] = _curve("a")
	for case: Array in [[400.0, true], [401.5, true], [390.0, false]]:
		var envelope := IpcEnvelope.new()
		envelope.result = {"run_id": "r", "dt": 10.0, "row_count": 5, "duration_s": 40.0, "direction": 1,
			"stops": [{"station_m": case[0], "name": "Terminus", "arrive_s": 40.0, "depart_s": 40.0}]}
		envelope.blobs = {"station": PackedFloat32Array([0.0, 100.0, 200.0, 300.0, 400.0]), "speed": PackedFloat32Array([10.0, 10.0, 10.0, 10.0, 0.0]),
			"accel": PackedFloat32Array([0.0, 0.0, 0.0, 0.0, 0.0])}
		_bind(RunTable.from_envelope(envelope), _tables["a"])
		_model.refresh(10000)
		_playback.seek(39.9)
		assert_bool(_figures.of_train(_playback).at_stop).is_false()
		assert_str(_figures.of_train(_playback).next_stop).is_equal("Terminus")
		_playback.seek(40.0)
		var figures := _figures.of_train(_playback)
		assert_bool(figures.at_stop).append_failure_message(str(case)).is_equal(case[1])
		if case[1]:
			assert_str(FigureText.caption(FigureText.NEXT_STOP, figures)).is_equal("Standing at Terminus")
			assert_str(FigureText.value(FigureText.NEXT_STOP, figures)).is_equal("0 m · %s" % Fmt.duration(0.0, true))


## Bound again, the run must not come from the cache with the column of the old curves.
func test_a_changed_track_drops_its_runs() -> void:
	Session._runs = [{"run_id": "r", "alignment_id": "a"}, {"run_id": "other", "alignment_id": "b"}] as Array[Dictionary]
	Session._run_tables["r"] = {"dt": 0.05, "table": _run(1, 0.0, 5.0)}
	Session._run_tables["other"] = {"dt": 0.05, "table": _run(1, 0.0, 5.0)}
	Session._drop_entity_caches("a")
	assert_object(Session.run_table("r")).is_null()
	assert_object(Session.run_table("other")).is_not_null()
	Session._run_tables.erase("other")


## On foot: the track's own figures of the nearest place, and no value where only a moving train has one.
func test_the_figures_of_a_place() -> void:
	_tables["a"] = _curve("a")
	_bind(_run(-1, 1500.0, 20.0), _tables["a"])
	_model.refresh(10000)
	_place.about = PackedFloat64Array([1250.0, 0.0, 30.0])
	var figures := _figures.compute(_place)
	assert_bool(figures.of_train).is_false()
	_near(figures.station_m, 1250.0, 0.01)
	_near(figures.offset_m, 30.0, 0.01)
	_near(figures.gradient, 0.012, 1e-6)
	assert_int(figures.turn).is_equal(1)
	assert_str(FigureText.title(figures)).is_equal("Nearest track, 30 m away")
	for id: StringName in [FigureText.SPEED, FigureText.ACCELERATION, FigureText.DEFICIENCY, FigureText.PERMITTED]:
		assert_str(FigureText.value(id, figures)).is_equal(FigureText.DASH)
	_near(figures.next_stop_m, 150.0, 0.01)


func test_nothing_is_shown_as_a_number_without_a_track_or_a_run() -> void:
	_model.refresh(10000)
	var nowhere := _figures.compute(_place)
	_figures.set_whose(LiveFigures.Whose.TRAIN)
	var no_train := _figures.compute(_place)
	for figures: FigureSet in [nowhere, no_train]:
		for id in FigureText.ALL:
			assert_str(FigureText.value(id, figures)).append_failure_message(String(id)).is_equal(FigureText.DASH)
	assert_str(FigureText.title(nowhere)).is_equal("No track here")


## A run without the column (an older backend, or no track of its own) has a dash, never a nought.
func test_a_run_without_the_column_has_no_deficiency() -> void:
	assert_bool(is_nan(PlanFixture.run("r").cant_deficiency_at(5.0))).is_true()
	var run := _run(1, 0.0, 12.0).shifted(100.0, 1000.0)
	assert_bool(is_nan(run.cant_deficiency_at(50.0))).is_true()
	_near(run.cant_deficiency_at(110.0), 12.0, NEAR)


# --- the permitted speed ------------------------------------------------------------------------------------------------------------

## Computed speeds as `speeds.get` sends them: 72 km/h on I100, and on I150 90 km/h with a step to 144 km/h at 100 m.
func _speeds_reply(stale: bool) -> IpcEnvelope:
	var reply := IpcEnvelope.new()
	reply.type = "res"
	reply.result = {"stale": stale, "tiers": [{"tier": "I100", "offset": 0, "count": 2}, {"tier": "I150", "offset": 2, "count": 4}]}
	reply.blobs = {"station": PackedFloat32Array([0.0, 200.0, 0.0, 100.0, 100.0, 200.0]),
		"speed": PackedFloat32Array([20.0, 20.0, 25.0, 25.0, 40.0, 40.0])}
	return reply


func test_the_permitted_speed_is_the_tiers_and_never_above_the_line_speed() -> void:
	var asked := []
	var stale := [true]
	var speeds: PermittedSpeeds = auto_free(PermittedSpeeds.new())
	add_child(speeds)
	speeds.set_request_override(func(method: String, _params: Dictionary) -> IpcEnvelope:
		asked.append(method)
		await get_tree().process_frame
		if method == "speeds.get":
			return _speeds_reply(stale[0])
		var design := IpcEnvelope.new()
		design.type = "res"
		design.result = {"line_speed_kmh": 100.0}
		return design)
	assert_bool(is_nan(speeds.kmh("a", "", 10.0))).is_true()
	for _frame in 4:
		await get_tree().process_frame
	# Stale speeds are not taken, and the line speed alone is not what a curve permits.
	assert_bool(is_nan(speeds.kmh("a", "", 10.0))).is_true()
	assert_array(asked).is_equal(["speeds.get"])
	stale[0] = false
	EventBus.runs_changed.emit()
	speeds.kmh("a", "", 10.0)
	for _frame in 4:
		await get_tree().process_frame
	_near(speeds.kmh("a", "", 50.0), 72.0, NEAR)
	_near(speeds.kmh("a", "I150", 50.0), 90.0, NEAR)
	_near(speeds.kmh("a", "I150", 150.0), 100.0, NEAR)
	assert_bool(is_nan(speeds.kmh("a", "I150", 250.0))).is_true()
	assert_int(asked.size()).is_equal(3)


## The train's figure is the track's speed for the run's own tier, while the run is not out of date. A run without computed speeds of its tier (TTP), without
## a tier or out of date has none. A place's figure is of the track alone, whatever run plays.
func test_the_trains_permitted_speed_is_of_its_runs_tier_and_the_places_is_not() -> void:
	_tables["a"] = _curve("a")
	_bind(_run(1, 0.0, 0.0), _tables["a"])
	_playback.seek(5.0)
	_model.refresh(10000)
	_place.about = PackedFloat64Array([50.0, 0.0, 5.0])
	_figures.permitted().set_request_override(func(method: String, _params: Dictionary) -> IpcEnvelope:
		var design := IpcEnvelope.new()
		design.type = "res"
		design.result = {"line_speed_kmh": null}
		return _speeds_reply(false) if method == "speeds.get" else design)
	for case: Array in [["I150", false, 90.0], ["I100", false, 72.0], ["TTP", false, NAN], [null, false, NAN], ["K", false, NAN], ["I150", true, NAN]]:
		Session._runs.assign([{"run_id": "r", "alignment_id": "a", "tier": case[0], "stale": case[1]}])
		_figures.of_train(_playback)
		var figure := _figures.of_train(_playback).permitted_kmh
		assert_bool(is_nan(figure) if is_nan(case[2]) else is_equal_approx(figure, case[2])).append_failure_message("%s: %s" % [case, figure]).is_true()
		_near(_figures.compute(_place).permitted_kmh, 72.0, NEAR)


## A backend that does not answer how fast the line is says nothing: there is no permitted speed, and it is asked again after a pause and not each frame. A
## track that is no design has no line speed.
func test_an_unanswered_line_speed_shows_no_permitted_speed_and_is_asked_again() -> void:
	var asked := []
	var code := ["E_TIMEOUT"]
	var speeds: PermittedSpeeds = auto_free(PermittedSpeeds.new())
	add_child(speeds)
	speeds.set_request_override(func(method: String, _params: Dictionary) -> IpcEnvelope:
		asked.append(method)
		if method == "speeds.get":
			return _speeds_reply(false)
		var refused := IpcEnvelope.new()
		refused.type = "err"
		refused.error = {"code": code[0]}
		return refused)
	for _frame in 20:
		assert_bool(is_nan(speeds.kmh("a", "I150", 50.0))).is_true()
		await get_tree().process_frame
	assert_int(asked.count("design.get")).is_equal(1)
	code[0] = "E_NOT_FOUND"
	var until := Time.get_ticks_msec() + 20000
	while is_nan(speeds.kmh("a", "I150", 50.0)) and Time.get_ticks_msec() < until:
		await get_tree().process_frame
	_near(speeds.kmh("a", "I150", 50.0), 90.0, NEAR)
	assert_int(asked.count("design.get")).is_equal(2)

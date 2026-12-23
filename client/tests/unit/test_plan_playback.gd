extends GdUnitTestSuite
## Several trains at once (T-295, criterion 2): a service is its run shifted in time, so each train stands where its own run says at the
## clock's time less its departure; a crossing and the signals react to every train; the diagram's points and marks are worked out by hand.

const EPS := PlanFixture.GOLDEN
const SHIFT := Vector3(512.0, 0.0, -512.0)

var _world: SubViewport
var _camera: Camera3D
var _plan: PlanPlayback
var _clock: TimelineState


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


func _play(trains: Array[PlanTrain], followed := 0) -> void:
	_world = auto_free(SubViewport.new())
	_world.size = Vector2i(640, 480)
	_world.own_world_3d = true
	add_child(_world)
	var parent := Node3D.new()
	_world.add_child(parent)
	_camera = Camera3D.new()
	_world.add_child(_camera)
	_camera.position = Origin.local_of(PackedFloat64Array([500.0, 50.0, 100.0]))
	_plan = PlanPlayback.new()
	_world.add_child(_plan)
	_plan.setup(parent, func() -> Camera3D: return _camera)
	_clock = TimelineState.new()
	_clock.set_duration(trains[0].run.duration())
	_plan.bind(trains, _clock, followed)


# --- the run on the plan's clock --------------------------------------------------------------------------------------------------------

func test_a_shifted_run_is_the_same_run_later() -> void:
	var run := PlanFixture.run("r", 1, 0.0, 1000.0, 400.0, 20.0)
	var later := run.shifted(300.0, 900.0)
	assert_float(run.duration()).is_equal_approx(120.0, EPS)
	assert_float(later.duration()).is_equal(900.0)
	assert_float(later.start_s()).is_equal(300.0)
	assert_float(later.end_s()).is_equal_approx(420.0, EPS)
	for t: float in [0.0, 12.25, 45.0, 70.0, 120.0]:
		assert_float(later.station_at(300.0 + t)).is_equal_approx(run.station_at(t), EPS)
		assert_float(later.speed_at(300.0 + t)).is_equal_approx(run.speed_at(t), EPS)
	assert_float(later.station_at(10.0)).is_equal_approx(0.0, EPS)
	assert_float(later.speed_at(10.0)).is_equal(0.0)
	assert_float(later.speed_at(800.0)).is_equal(0.0)
	assert_float(later.time_at_station(700.0)).is_equal_approx(390.0, EPS)
	assert_float(later.time_leaving_station(400.0)).is_equal_approx(360.0, EPS)
	assert_float(run.time_leaving_station(400.0)).is_equal_approx(60.0, EPS)
	assert_float(later.time_leaving_station(1000.0)).is_equal_approx(420.0, EPS)
	assert_float(later.stop_times()[0]["arrive_s"]).is_equal_approx(340.0, EPS)
	assert_float(later.stop_times()[0]["depart_s"]).is_equal_approx(360.0, EPS)
	assert_bool(later.is_under_way(299.9) or later.is_under_way(420.1)).is_false()
	assert_bool(run.is_shifted()).is_false()


func test_a_plans_trains_are_its_departures_in_time_order() -> void:
	var run := PlanFixture.run("r")
	var table := PlanFixture.table("a")
	var entry := {"id": "p", "plan": {"services": [
		{"departure_s": 100.0, "repeat_s": 200.0, "trains": 3, "colour": "#ff0000", "name": "Local"},
		{"departure_s": 50.0, "repeat_s": null, "trains": 1, "colour": "#00ff00", "name": ""},
		{"departure_s": 0.0, "repeat_s": null, "trains": 1, "colour": "#0000ff", "name": ""},
	]}, "runs": [{"run_id": "r"}, {"run_id": "r"}, {"run_id": null}]}
	var trains := RunPlansEditor.make_trains(entry, {"r": [table, run, PlanFixture.trainset()]})
	assert_array(trains.map(func(train: PlanTrain) -> float: return train.run.start_s())).is_equal([50.0, 100.0, 300.0, 500.0])
	assert_array(trains.map(func(train: PlanTrain) -> String: return train.name)) \
		.is_equal(["Service 2", "Local, train 1", "Local, train 2", "Local, train 3"])
	assert_float(trains[0].run.duration()).is_equal_approx(600.0, EPS)  # the last one arrives then
	assert_bool(trains[1].colour.is_equal_approx(Color.RED)).is_true()


# --- where the trains are -----------------------------------------------------------------------------------------------------------------

func test_three_services_stand_where_their_own_runs_say_at_five_times() -> void:
	Origin.shift_to(SHIFT.x, SHIFT.y, SHIFT.z)
	var near := PlanFixture.table("a")
	var beside := PlanFixture.table("b", 2000.0, -4.0)
	var sources := [PlanFixture.run("r1", 1, 0.0, 1000.0, 400.0, 20.0), PlanFixture.run("r2", -1, 1500.0), PlanFixture.run("r3", 1, 100.0)]
	var starts := [0.0, 30.0, 60.0]
	var tables := [near, beside, near]
	var trains: Array[PlanTrain] = []
	for i in 3:
		trains.append(PlanFixture.train(sources[i], tables[i], starts[i], 160.0, 2))
	_play(trains, 2)
	var checked := 0
	for t: float in [5.0, 45.0, 75.5, 110.0, 150.0]:
		_clock.seek(t)
		for i in 2:  # the followed one, 2, is the controller's
			var under_way: bool = t >= starts[i] and t <= starts[i] + sources[i].duration()
			assert_bool(_plan.drawn().has(i)).append_failure_message("train %d at %s s" % [i, t]).is_equal(under_way)
			if not under_way:
				assert_object(trains[i].node).is_null()
				continue
			var lead: float = sources[i].station_at(t - starts[i])
			var poses: Array = [TrainsetKinematics.CarPose.new(), TrainsetKinematics.CarPose.new()]
			TrainsetKinematics.pose(tables[i], trains[i].trainset, lead, sources[i].direction(), poses)
			for k in 2:
				var car := trains[i].node.car(k)
				assert_vector(car.body().global_position).is_equal_approx(poses[k].body.origin, Vector3.ONE * EPS)
				# By hand: a car 20 m long, its middle 10 m and then 30 m behind the front on a straight track.
				var middle: float = lead - sources[i].direction() * (10.0 + 20.0 * k)
				assert_float(car.body().global_position.x + SHIFT.x).is_equal_approx(middle, 0.01)
				checked += 1
	assert_int(checked).is_equal(14)


func test_a_train_far_away_is_hidden_and_not_posed_and_the_nodes_are_used_again() -> void:
	var table := PlanFixture.table("a", 12000.0)
	var trains: Array[PlanTrain] = []
	for start: float in [0.0, 400.0]:
		trains.append(PlanFixture.train(PlanFixture.run("r", 1, 0.0, 3000.0), table, start, 700.0))
	trains.append(PlanFixture.train(PlanFixture.run("far", 1, 9000.0, 3000.0), table, 0.0, 700.0))
	_play(trains, 2)
	_plan.follow(0)
	_clock.seek(10.0)
	assert_array(Array(_plan.drawn())).is_equal([0])  # the far one is out of the camera's range
	assert_int(_plan.posed_count()).is_equal(0)
	_camera.position.x = 9100.0
	_plan.refresh()
	assert_array(Array(_plan.drawn())).is_equal([0, 2])
	assert_int(_plan.posed_count()).is_equal(1)
	_camera.position.x = 100.0
	var children := _world.get_child(0).get_child_count()
	_clock.seek(450.0)
	assert_array(Array(_plan.drawn())).is_equal([1])
	_clock.seek(20.0)
	_clock.seek(430.0)
	assert_int(_world.get_child(0).get_child_count()).is_equal(children)  # nothing was built on the way
	assert_bool(trains[0].node.visible).is_false()  # the followed train keeps its node, hidden outside its run


func test_no_more_trains_are_drawn_than_the_limit() -> void:
	var table := PlanFixture.table("a")
	var run := PlanFixture.run("r")
	var trains: Array[PlanTrain] = []
	for i in 30:
		trains.append(PlanFixture.train(run, table, float(i), 200.0))
	_play(trains, 29)
	_clock.seek(50.0)
	assert_int(_plan.drawn().size()).is_equal(PlanPlayback.MAX_DRAWN)
	assert_bool(_plan.drawn().has(29)).is_true()


func test_a_ray_picks_the_nearer_train_and_nothing_beside_them() -> void:
	Origin.shift_to(SHIFT.x, SHIFT.y, SHIFT.z)
	var trains: Array[PlanTrain] = [
		PlanFixture.train(PlanFixture.run("r1"), PlanFixture.table("a"), 0.0, 100.0),
		PlanFixture.train(PlanFixture.run("r2"), PlanFixture.table("b", 2000.0, 6.0), 0.0, 100.0),
		PlanFixture.train(PlanFixture.run("r3", 1, 900.0), PlanFixture.table("a"), 0.0, 100.0)]
	_play(trains, 2)
	_clock.seek(20.0)  # both fronts are at 200 m, so the cars are from 180 m to 200 m
	var from := Origin.local_of(PackedFloat64Array([190.0, 1.5, 40.0]))
	assert_int(_plan.pick(from, Vector3.FORWARD)).is_equal(1)
	assert_int(_plan.pick(Origin.local_of(PackedFloat64Array([190.0, 1.5, 3.0])), Vector3.FORWARD)).is_equal(0)
	assert_int(_plan.pick(from + Vector3(40.0, 0.0, 0.0), Vector3.FORWARD)).is_equal(-1)


## The time of a tick and the draw calls with 12 trains against one (criterion 3). Equal cars share their meshes, so the trains add
## instances and no meshes.
func test_twelve_trains_cost_little_more_than_one() -> void:
	var table := PlanFixture.table("a")
	var run := PlanFixture.run("r")
	var medians := {}
	for amount: int in [1, 12]:
		var trains: Array[PlanTrain] = []
		for i in amount:
			trains.append(PlanFixture.train(run, table, 3.0 * i, 200.0, 3))
		trains.append(PlanFixture.train(run, table, 100.0, 200.0, 3))  # the followed one, not under way: the controller poses it
		_play(trains, amount)
		var samples: Array = []
		for k in 200:
			await get_tree().process_frame
			var from := Time.get_ticks_usec()
			_clock.seek(40.0 + 0.1 * k)
			samples.append((Time.get_ticks_usec() - from) / 1000.0)
		medians[amount] = TimingBudget.median(samples)
		assert_int(_plan.drawn().size()).is_equal(amount)
		TimingBudget.assert_within_budget(self, samples, 2.0, "a tick with %d trains" % amount)
		if amount == 12:
			assert_object(trains[1].node.car(0).body().mesh).is_same(trains[5].node.car(0).body().mesh)
		_plan.clear()
	print("T-295 tick: 1 train %.3f ms, 12 trains %.3f ms" % [medians[1], medians[12]])


# --- the crossing and the signals ---------------------------------------------------------------------------------------------------------

const TIMES := {"warning_time": 30.0, "arm_delay": 8.0, "arm_time": 10.0, "open_delay": 3.0}


## The deck lies at 1000..1010 m. The first train, 20 m long, is there from 100 s to 103 s, the second 20 s later.
func test_a_crossing_stays_closed_from_the_first_train_to_the_last() -> void:
	var table := PlanFixture.table("a")
	var run := PlanFixture.run("r", 1, 0.0, 1500.0)
	var windows: Array = []
	for start: float in [20.0, 0.0]:
		windows.append(CrossingPlayback.train_window(PlanFixture.train(run, table, start, 400.0), 1000.0, 1010.0))
	var joined := CrossingPlayback.joined_windows(windows, TIMES)
	assert_int(joined.size()).is_equal(1)
	assert_float(joined[0]["arrive"]).is_equal_approx(100.0, EPS)
	assert_float(joined[0]["clear"]).is_equal_approx(123.0, EPS)
	for t: float in [90.0, 104.0, 107.0, 112.0, 119.0, 123.0, 126.0]:  # on its own, the first train would have it open from 106 s
		assert_float(CrossingPlayback.state_of(joined, TIMES, t)["closed"]).append_failure_message("closed at %s s" % t).is_equal(1.0)
	assert_float(CrossingPlayback.state_of(joined, TIMES, 131.0)["closed"]).is_equal_approx(0.5, EPS)
	assert_bool(CrossingPlayback.state_of(joined, TIMES, 136.1)["lights"]).is_false()


func test_a_crossing_opens_between_trains_that_are_far_apart_and_no_train_waits_there_before_its_run() -> void:
	var table := PlanFixture.table("a")
	var apart := CrossingPlayback.joined_windows([{"arrive": 100.0, "clear": 103.0}, {"arrive": 146.1, "clear": 150.0}], TIMES)
	assert_int(apart.size()).is_equal(2)  # up at 116 s, and the next lights at 116.1 s
	assert_int(CrossingPlayback.joined_windows([{"arrive": 100.0, "clear": 103.0}, {"arrive": 145.9, "clear": 150.0}], TIMES).size()).is_equal(1)
	assert_bool(CrossingPlayback.state_of(apart, TIMES, 90.0)["lights"]).is_true()
	assert_bool(CrossingPlayback.state_of(apart, TIMES, 116.05)["lights"]).is_false()
	assert_float(CrossingPlayback.state_of(apart, TIMES, 146.0)["closed"]).is_equal(1.0)
	# A train that starts on the deck at 200 s closes the crossing for its own start, not from the beginning of the plan.
	var standing := CrossingPlayback.train_window(PlanFixture.train(PlanFixture.run("r", 1, 1005.0), table, 200.0, 400.0), 1000.0, 1010.0)
	assert_float(standing["arrive"]).is_equal(200.0)
	assert_float(standing["clear"]).is_equal_approx(202.5, EPS)


func test_a_signal_guards_the_track_up_to_the_next_one() -> void:
	assert_bool(PlaybackSignals.is_guarded([Vector2(180.0, 200.0)], 100.0, 500.0)).is_true()
	assert_bool(PlaybackSignals.is_guarded([Vector2(480.0, 510.0)], 100.0, 500.0)).is_true()  # its rear is still inside
	assert_bool(PlaybackSignals.is_guarded([Vector2(500.0, 520.0)], 100.0, 500.0)).is_false()
	assert_bool(PlaybackSignals.is_guarded([Vector2(80.0, 100.0)], 100.0, INF)).is_false()
	assert_bool(PlaybackSignals.is_guarded([Vector2(80.0, 100.0), Vector2(900.0, 920.0)], 100.0, INF)).is_true()
	assert_bool(PlaybackSignals.is_guarded([Vector2(280.0, 300.0)], 400.0, -INF)).is_true()


# --- the controller ----------------------------------------------------------------------------------------------------------------------

func test_the_controller_gives_its_own_train_or_the_plans() -> void:
	var table := PlanFixture.table("a")
	var controller: PlaybackController = auto_free(PlaybackController.new())
	assert_array(controller.trains()).is_empty()
	var node: TrainsetNode = auto_free(TrainsetNode.build({"trainset_id": "t", "cars": []}))
	controller.bind(table, PlanFixture.run("one"), node, TimelineState.new())
	assert_int(controller.trains().size()).is_equal(1)
	assert_str(controller.trains()[0].run.run_id()).is_equal("one")
	var trains: Array[PlanTrain] = [PlanFixture.train(PlanFixture.run("r1"), table, 0.0, 400.0, 0),
		PlanFixture.train(PlanFixture.run("r2"), table, 300.0, 400.0, 0)]
	_play(trains, 1)
	controller.set_plan(_plan)
	controller.bind(table, trains[1].run, trains[1].node, _clock)
	assert_int(controller.trains().size()).is_equal(2)
	assert_float(controller.duration()).is_equal(400.0)
	_clock.seek(350.0)
	assert_float(controller.lead_station()).is_equal_approx(500.0, EPS)
	assert_bool(trains[1].node.visible).is_true()
	controller.unbind()

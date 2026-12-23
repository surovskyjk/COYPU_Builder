extends GdUnitTestSuite
## A level crossing closes for the train (T-280, contract 2; criterion 3). The window follows from the run's own times: the lights a
## warning time before the front reaches the deck, the arms down after the delay, up after the rear has cleared. The arms are turned from the
## angle they were baked at, by the object's mesh and row; the object layer leaves them out meanwhile and takes them back without a run or
## with the switch off.

const EPS := 1e-3
const TIMES := {"warning_time": 30.0, "arm_delay": 8.0, "arm_time": 10.0, "open_delay": 3.0}
const RULE := "a1a1"
const ROWS := 201

var _controller: PlaybackController


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	_controller = null


## A run at 10 m/s from station `start`, a row a second: the front is at `start + direction * 10 t`.
static func _run(start: float = 0.0, rows: int = ROWS, direction: int = 1) -> RunTable:
	var station := PackedFloat32Array()
	var speed := PackedFloat32Array()
	for index in rows:
		station.append(start + direction * 10.0 * index)
		speed.append(10.0)
	var envelope := IpcEnvelope.new()
	envelope.result = {"run_id": "run", "dt": 1.0, "row_count": rows, "duration_s": float(rows - 1), "direction": direction, "stops": []}
	envelope.blobs = {"station": station, "speed": speed, "accel": PackedFloat32Array()}
	return RunTable.from_envelope(envelope)


func test_the_window_is_when_the_front_arrives_and_the_rear_has_left() -> void:
	# The deck lies at 1000..1010 m and the train is 100 m long: its front is there at 100 s, its rear has left at 111 s.
	var window := CrossingPlayback.window_of(_run(), 100.0, 1000.0, 1010.0)
	assert_float(window["arrive"]).is_equal_approx(100.0, EPS)
	assert_float(window["clear"]).is_equal_approx(111.0, EPS)
	# Against the stations: from 2000 m down, the front reaches 1010 m at 99 s and the rear leaves 1000 m at 110 s.
	var back := CrossingPlayback.window_of(_run(2000.0, ROWS, -1), 100.0, 1000.0, 1010.0)
	assert_float(back["arrive"]).is_equal_approx(99.0, EPS)
	assert_float(back["clear"]).is_equal_approx(110.0, EPS)


func test_a_run_that_starts_on_ends_on_or_misses_the_crossing() -> void:
	var starts := CrossingPlayback.window_of(_run(1005.0), 100.0, 1000.0, 1010.0)
	assert_float(starts["arrive"]).is_equal(-INF)
	assert_float(starts["clear"]).is_equal_approx(10.5, EPS)
	assert_float(CrossingPlayback.state_at(starts, TIMES, 0.0)["closed"]).is_equal(1.0)
	var ends := CrossingPlayback.window_of(_run(0.0, 103), 100.0, 1000.0, 1010.0)  # it stops at 1020 m, its rear at 920 m
	assert_float(ends["clear"]).is_equal(INF)
	assert_float(CrossingPlayback.state_at(ends, TIMES, 102.0)["closed"]).is_equal(1.0)
	assert_dict(CrossingPlayback.window_of(_run(0.0, 50), 100.0, 1000.0, 1010.0)).is_empty()
	assert_dict(CrossingPlayback.window_of(_run(1200.0), 100.0, 1000.0, 1010.0)).is_empty()
	assert_dict(CrossingPlayback.window_of(null, 100.0, 1000.0, 1010.0)).is_empty()


func test_the_lights_start_first_then_the_arms_and_they_open_after_the_train() -> void:
	var window := {"arrive": 100.0, "clear": 111.0}
	for expected: Array in [[69.9, 0.0, false], [70.0, 0.0, true], [78.0, 0.0, true], [83.0, 0.5, true], [88.0, 1.0, true], [111.0, 1.0, true],
			[114.0, 1.0, true], [119.0, 0.5, true], [123.9, 0.01, true], [124.1, 0.0, false]]:
		var state := CrossingPlayback.state_at(window, TIMES, float(expected[0]))
		assert_float(state["closed"]).append_failure_message("closed at %s" % expected[0]).is_equal_approx(float(expected[1]), 0.002)
		assert_bool(state["lights"]).append_failure_message("lights at %s" % expected[0]).is_equal(expected[2])


func test_the_lamps_flash_in_turn_once_a_second() -> void:
	assert_int(CrossingPlayback.lamp_at(10.1)).is_equal(0)
	assert_int(CrossingPlayback.lamp_at(10.6)).is_equal(1)
	assert_int(CrossingPlayback.lamp_at(11.2)).is_equal(0)


func test_a_decks_span_counts_its_skew_and_another_track_has_none() -> void:
	var deck := {"placement": {"alignment_id": "rail", "s": 500.0}, "parameters": {"length": 8.0, "skew": -0.5, "half_width": 1.6}}
	var span := CrossingPlayback.deck_span(deck, "rail")
	assert_float(span[0]).is_equal_approx(500.0 - 4.8, 1e-9)
	assert_float(span[1]).is_equal_approx(500.0 + 4.8, 1e-9)
	assert_array(CrossingPlayback.deck_span(deck, "other")).is_empty()


# --- the arms and the lamps in the scene -------------------------------------------------------------------

func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


static func _object(object_id: String, slot: String, placement: Dictionary, parameters: Dictionary) -> Dictionary:
	return {"id": object_id, "ref": "i", "generator": "gen", "slot": slot, "placement": placement, "parameters": parameters, "flags": []}


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	var road := {"alignment_id": "road", "s": 90.0}
	match method:
		"object.list":
			return _reply({"objects": [
				_object("arm", "barrier_arm@rail+road:before", road, {"length": 3.9, "closed": 0.0, "open_angle": deg_to_rad(80.0)}),
				_object("light", "light@rail+road:before", road, {}),
				_object("deck", "deck_rubber@rail+road:rail", {"alignment_id": "controller_test_line", "s": 1005.0},
					{"length": 10.0, "skew": 0.0, "half_width": 1.6}),
			], "generators": [{"id": "gen", "parameters": {"arm_delay": 5.0}, "spec": {"kind": "rule", "rule": RULE, "inputs": {}}}]})
		"object.instances":
			# The item's frame in Godot's axes: x stays, left is -z and up is y.
			var row := [1, 0, 0, 0, 0, 0, 1, 1, 0, -1, 0, 0]
			var rows := PackedFloat32Array(row + row + row)
			return _reply({"revision": 1, "groups": [
				{"mesh_key": "arm", "first": 0, "count": 1, "object_ids": ["arm"], "origin": [512.0, 0.0, 0.0]},
				{"mesh_key": "light", "first": 1, "count": 1, "object_ids": ["light"], "origin": [512.0, 0.0, 0.0]},
				{"mesh_key": "deck", "first": 2, "count": 1, "object_ids": ["deck"], "origin": [512.0, 0.0, 0.0]},
			]}, {"transforms": rows})
		"object.mesh":
			# Two dark lamps, 0.24 m left and right of the middle, 2 m up and 0.2 m in front, 0.1 m in radius.
			var positions := PackedVector3Array()
			for side: float in [0.24, -0.24]:
				positions.append_array(PackedVector3Array([Vector3(-0.2, side - 0.1, 2.0), Vector3(-0.15, side + 0.1, 1.9), Vector3(-0.15, side, 2.1)]))
			var normals := PackedVector3Array()
			normals.resize(6)
			normals.fill(Vector3.LEFT)
			return _reply({"key": params["key"], "materials": ["lamp_off"]}, {"positions": positions, "normals": normals,
				"indices": PackedInt32Array([0, 1, 2, 3, 4, 5]), "material": PackedByteArray([0, 0])})
	return _reply({})


func _bound_controller() -> PlaybackController:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "controller_test_line", "row_count": 0, "station_start": 0.0, "station_end": 2000.0}
	envelope.blobs = {}
	var controller: PlaybackController = auto_free(PlaybackController.new())
	var node: TrainsetNode = auto_free(TrainsetNode.build({"trainset_id": "crossing_test_trainset", "cars": []}))
	controller.bind(AlignmentTable.from_envelope(envelope), _run(), node, TimelineState.new())
	return controller


func _scene() -> Array:
	var world: Node3D = auto_free(Node3D.new())
	add_child(world)
	var meshes := ObjectMeshes.new(Callable(self, "_fake"))
	var layer := ObjectLayer.new()
	world.add_child(layer)
	layer.setup(Callable(self, "_fake"), meshes)
	await layer.refresh()
	_controller = _bound_controller()
	var playback := CrossingPlayback.new()
	world.add_child(playback)
	playback.setup(layer, meshes, func() -> PlaybackController: return _controller,
		func(_sha: String) -> Dictionary: return {"parameters": [{"name": "arm_delay", "default": 6.0}, {"name": "arm_time", "default": 4.0}]})
	for frame in 6:
		await get_tree().process_frame
	return [layer, playback]


## The tip of an arm that reaches +y in the item's frame, over its pivot, in the pivot's frame.
static func _tip(node: Node3D) -> Vector3:
	return node.basis * Vector3(0.0, 1.0, 0.0)


func test_the_arm_turns_with_the_run_and_the_layer_leaves_it_out() -> void:
	Origin.shift_to(500.0, 0.0, 0.0)
	var scene := await _scene()
	var layer: ObjectLayer = scene[0]
	var playback: CrossingPlayback = scene[1]
	assert_int(playback.crossings().size()).is_equal(1)
	if playback.crossings().size() != 1:
		return
	var crossing: Dictionary = playback.crossings()[0]
	# The rule's times under the generator's own, and the rest as they are.
	assert_dict(crossing["times"]).is_equal({"warning_time": 30.0, "arm_delay": 5.0, "arm_time": 4.0, "open_delay": 3.0})
	assert_bool(layer.is_drawn_elsewhere("arm")).is_true()
	assert_bool(layer.is_drawn_elsewhere("light")).is_false()
	var node := playback.arm_node("arm")
	assert_object(node.mesh).is_not_null()
	assert_float(node.position.x).is_equal_approx(12.0, EPS)  # 512 m in the base's frame, the render origin at 500 m
	# Open as it was baked: the row's own turn. The deck is 1000..1010 m, so the front arrives at 100 s: the lights at 70 s, the arm level at 79 s.
	_controller.seek(60.0)
	assert_vector(_tip(node)).is_equal_approx(Vector3(0.0, 0.0, -1.0), Vector3.ONE * EPS)
	_controller.seek(77.0)
	assert_vector(_tip(node)).is_equal_approx(Vector3(0.0, -sin(deg_to_rad(40.0)), -cos(deg_to_rad(40.0))), Vector3.ONE * EPS)
	_controller.seek(90.0)
	assert_vector(_tip(node)).is_equal_approx(Vector3(0.0, -sin(deg_to_rad(80.0)), -cos(deg_to_rad(80.0))), Vector3.ONE * EPS)


func test_the_lamps_stand_over_the_dark_ones_and_flash() -> void:
	var scene := await _scene()
	var playback: CrossingPlayback = scene[1]
	var pair: Array = playback.crossings()[0]["lamps"][0]
	var left: MeshInstance3D = pair[0]
	var right: MeshInstance3D = pair[1]
	assert_vector(left.position).is_equal_approx(Vector3(-0.2 - CrossingPlayback.LENS_GAP_M, 0.24, 2.0), Vector3.ONE * EPS)
	assert_vector(right.position).is_equal_approx(Vector3(-0.2 - CrossingPlayback.LENS_GAP_M, -0.24, 2.0), Vector3.ONE * EPS)
	assert_float((left.mesh as SphereMesh).radius).is_equal_approx(0.1, EPS)
	_controller.seek(60.1)
	assert_bool(left.visible or right.visible).is_false()
	_controller.seek(80.1)
	assert_bool(left.visible and not right.visible).is_true()
	_controller.seek(80.6)
	assert_bool(right.visible and not left.visible).is_true()


func test_the_switch_and_the_end_of_the_run_give_the_arm_back() -> void:
	var scene := await _scene()
	var layer: ObjectLayer = scene[0]
	var playback: CrossingPlayback = scene[1]
	layer.set_drawn_elsewhere(["deck"])  # another owner's object stays with it
	playback.set_enabled(false)
	assert_bool(layer.is_drawn_elsewhere("arm")).is_false()
	assert_bool(layer.is_drawn_elsewhere("deck")).is_true()
	assert_int(playback.crossings().size()).is_equal(0)
	playback.set_enabled(true)
	assert_bool(layer.is_drawn_elsewhere("arm")).is_true()
	_controller.unbind()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(layer.is_drawn_elsewhere("arm")).is_false()


func test_playing_builds_nothing_again() -> void:
	var scene := await _scene()
	var playback: CrossingPlayback = scene[1]
	var built := playback.build_count()
	for step in 20:
		_controller.seek(60.0 + step)
		await get_tree().process_frame
	assert_int(playback.build_count()).is_equal(built)

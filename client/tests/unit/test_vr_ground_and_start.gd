extends GdUnitTestSuite
## VR in a project without terrain, and where VR begins (T-326, acceptance 5 and 7): the level ground at the track's height that jumps and
## marks land on, only where nothing else is and never beside a terrain; the tour's made-up ground, which is pointed at where it is drawn;
## and a start beside the track with the train in view, outside every car, building and structure.

const _LENGTH := 2000.0
const _HEAD := Vector3(0.0, 1.7, 0.0)
const _SPEC := {
	"name": "Car", "length_m": 20.0, "width_m": 2.9, "height_m": 4.0, "floor_height_m": 1.1, "bogie_pivot_distance_m": 14.0,
	"bogie_wheelbase_m": 2.5, "wheel_diameter_m": 0.9, "mesh": null, "color": "#a0a0a0",
}


class FakePlayback extends PlaybackController:
	var station := 500.0
	var way := 1

	func direction() -> int:
		return way

	func is_bound() -> bool:
		return true

	func lead_station() -> float:
		return station


var _viewport: SubViewport
var _world: Node3D
var _cameras: CameraManager
var _session: XrSession
var _playback: FakePlayback
var _trainset: TrainsetNode
var _blocks: Array = []  # {node, entity_id}


func before_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Session._sources.clear()
	_viewport = SubViewport.new()
	add_child(_viewport)
	_world = Node3D.new()
	_viewport.add_child(_world)
	Origin.bind_world(_world)
	_cameras = CameraManager.new()
	_world.add_child(_cameras)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, _world, UserSettings.new())
	_session.set_args_seam(PackedStringArray())
	_session.set_process(false)
	MockXRInterface.register(true).set_head(Transform3D(Basis(), _HEAD))
	_blocks = []
	_session.pointing().add_source("structure", func() -> Array: return _blocks)
	_trainset = TrainsetNode.build({"trainset_id": "t", "cars": [_SPEC.duplicate(), _SPEC.duplicate()]})
	_world.add_child(_trainset)
	_playback = FakePlayback.new()
	add_child(_playback)
	_bind(500.0)


func after_test() -> void:
	for node: Node in [_session, _viewport, _playback]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Origin.bind_world(null)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	Session._sources.clear()


## A line along -Z that climbs 1 in 50 from the height 100.
func _line() -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "line", "row_count": 2, "station_start": 0.0, "station_end": _LENGTH}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, _LENGTH]),
		"position": PackedVector3Array([Vector3(0.0, 100.0, 0.0), Vector3(0.0, 100.0 + _LENGTH * 0.02, -_LENGTH)]),
		"rotation": PackedFloat32Array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]), "roll": PackedFloat32Array([0.0, 0.0]),
		"pitch": PackedFloat32Array([0.0, 0.0]), "cant_mm": PackedFloat32Array([0.0, 0.0]), "curvature": PackedFloat32Array([0.0, 0.0]),
		"gradient": PackedFloat32Array([0.0, 0.0]), "elevation": PackedFloat32Array([0.0, 0.0]),
	}
	return AlignmentTable.from_envelope(envelope)


static func _height(station: float) -> float:
	return 100.0 + station * 0.02


## The train of two cars with its front at `station`.
func _bind(station: float) -> void:
	_playback.station = station
	for index in 2:
		var middle := station - 10.0 - 21.0 * index
		var pose := Transform3D(Basis(), Vector3(0.0, _height(middle), -middle))
		_trainset.car(index).apply_pose(pose, pose, pose)
	_session.bind_subject(_trainset, _playback, _line())


func _bring_terrain() -> void:
	Session._sources.append({"source_id": "s", "kind": "terrain"})


func _rig() -> XrRig:
	return _session.rig()


## The hit straight down at the plan position (`x`, `z`), its position base-relative.
func _down(x: float, z: float, from_y := 200.0) -> Dictionary:
	var hit := _session.pointing().cast(Origin.local(x, from_y, z), Origin.local(x, from_y - 200.0, z))
	if not hit.is_empty():
		var at := Origin.render_to_base(hit["position"])
		hit["position"] = Vector3(at[0], at[1], at[2])
	return hit


func _find(eye: Array, focus: Array, pick := Callable()) -> Dictionary:
	return XrStartPlace.new(_rig(), pick).find(PackedFloat64Array(eye), PackedFloat64Array(focus), 0.3)


func _block(at: Vector3, size: Vector3) -> void:
	var node := MeshInstance3D.new()
	var box := BoxMesh.new()
	box.size = size
	node.mesh = box
	node.position = at
	_world.add_child(node)
	_blocks.append({"node": node, "entity_id": "s-1"})


# --- the level ground ---

func test_a_ray_that_meets_nothing_meets_the_level_of_the_nearest_track() -> void:
	for at: Vector2 in [Vector2(3.5, -500.0), Vector2(-140.0, -1203.0), Vector2(700.0, -33.0)]:
		var hit := _down(at.x, at.y)
		assert_str(hit["kind"]).is_equal("level")
		assert_float((hit["position"] as Vector3).y).is_equal_approx(_height(-at.y), 0.02)
		assert_bool(TeleportArc.is_valid(hit)).is_true()
	var slanted := _session.pointing().cast(Vector3(5.0, 112.0, -500.0), Vector3(105.0, 92.0, -700.0))
	var met: Vector3 = slanted["position"]
	assert_float(met.y).is_equal_approx(_height(-met.z), 0.02)
	assert_dict(_session.pointing().cast(Vector3(5.0, 90.0, -500.0), Vector3(5.0, 200.0, -500.0))).is_empty()


func test_a_project_with_terrain_has_no_level_ground() -> void:
	_bring_terrain()
	assert_dict(_down(3.5, -500.0)).is_empty()


## The scene's pick answers with it only where nothing else is, so an object behind it is still found.
func test_the_pointer_meets_the_level_ground_last() -> void:
	var main := preload("res://scene/main.gd")
	var hit: Dictionary = main.pick_ray_in(Vector3(5.0, 113.0, -500.0), Vector3.DOWN, _session.pointing(), null, null, null)
	assert_str(hit["kind"]).is_equal("level")
	assert_float((hit["position"] as PackedFloat64Array)[1]).is_equal_approx(_height(500.0), 0.02)
	var body := _session.pointing().add_static("wall", PackedVector3Array([Vector3(-9, 0, -9), Vector3(9, 0, -9), Vector3(0, 0, 9)]),
			PackedFloat64Array([5.0, 105.0, -500.0]), "deck", "structure")
	await get_tree().physics_frame
	assert_object(body).is_not_null()
	assert_str(main.pick_ray_in(Vector3(5.0, 113.0, -500.0), Vector3.DOWN, _session.pointing(), null, null, null)["entity_id"]).is_equal("deck")


func test_a_jump_lands_on_it_and_on_what_lies_just_below() -> void:
	var from := Vector3(5.0, _height(500.0) + 1.5, -500.0)
	var landed := TeleportArc.trace(from, Vector3.FORWARD, _rig().cast)
	assert_bool(landed["valid"]).is_true()
	assert_str(landed["hit"]["kind"]).is_equal("level")
	var bank := func(a: Vector3, b: Vector3) -> Dictionary:
		var y := _height(500.0) - 1.0
		if a.y >= y and b.y < y:
			return {"position": Vector3(b.x, y, b.z), "normal": Vector3.UP, "kind": "corridor", "entity_id": "", "distance": 1.0}
		return _rig().cast(a, b)
	assert_str(TeleportArc.trace(from, Vector3.FORWARD, bank)["hit"]["kind"]).is_equal("corridor")


# --- the tour's ground ---

func test_the_tour_lays_a_ground_that_is_met_where_it_is_drawn() -> void:
	assert_bool(_session.enter()).is_true()
	_rig().set_process(false)
	_rig().advance(1.0 / 90.0)
	_rig().set_mode(XrRig.Mode.WALK)
	var tour := _rig().tour()
	tour.start(_rig(), XrTourChapters.Chapter.TRACK)
	var ground := tour.ground()
	assert_object(ground).is_not_null()
	var at := Origin.render_to_base(ground.position)
	var laid := Vector3(at[0], at[1], at[2])
	var faces := ground.mesh.get_faces()
	assert_int(faces.size()).is_equal(XrTourGround.CELLS * XrTourGround.CELLS * 6)
	for index in range(0, faces.size(), 3 * 97):
		assert_float(Plane(faces[index], faces[index + 1], faces[index + 2]).normal.y).is_greater(0.9)  # seen from above
		var middle := laid + (faces[index] + faces[index + 1] + faces[index + 2]) / 3.0
		assert_float((_down(middle.x, middle.z)["position"] as Vector3).y).is_equal_approx(middle.y, 0.01)
	# Below the ballast beside the track, and with waves farther off.
	assert_float((_down(0.0, -700.0)["position"] as Vector3).y).is_equal_approx(_height(700.0) - XrLevelGround.BESIDE_BELOW_M, 0.02)
	var head := _rig().head_position64()
	var floor_y := (_down(head[0], head[2])["position"] as Vector3).y
	assert_float(head[1] - _HEAD.y).is_equal_approx(floor_y, 0.02)
	_rig().place_at(PackedFloat64Array([5.0, _height(1400.0), -1400.0]), 0.0)
	_rig().advance(1.0 / 90.0)
	assert_float(absf(Origin.render_to_base(ground.position)[2] + 1400.0)).is_less(XrLevelGround.CELL_M)
	_rig().set_mode(XrRig.Mode.TABLE)
	_rig().advance(1.0 / 90.0)
	assert_bool(ground.visible).is_false()
	_rig().set_mode(XrRig.Mode.WALK)
	tour.end(_rig())
	assert_object(tour.ground()).is_null()
	assert_float((_down(3.5, -1400.0)["position"] as Vector3).y).is_equal_approx(_height(1400.0), 0.02)
	assert_float(_rig().head_position64()[1] - _HEAD.y).is_equal_approx(_height(-_rig().head_position64()[2]), 0.05)


func test_no_ground_is_laid_beside_a_terrain() -> void:
	_bring_terrain()
	_session.enter()
	_rig().set_process(false)
	_rig().tour().start(_rig(), XrTourChapters.Chapter.TRACK)
	assert_object(_rig().tour().ground()).is_null()


func test_the_made_up_ground_goes_when_a_terrain_comes() -> void:
	_session.enter()
	_rig().set_process(false)
	_rig().advance(1.0 / 90.0)
	_rig().tour().start(_rig(), XrTourChapters.Chapter.TRACK)
	assert_object(_rig().tour().ground()).is_not_null()
	_bring_terrain()
	_rig().advance(1.0 / 90.0)
	assert_object(_rig().tour().ground()).is_null()
	assert_bool(_rig().tour().is_running()).is_true()


# --- the start ---

## The camera in the cab, over the train, far away and under the ground: the same place, on the camera's side.
func test_vr_begins_beside_the_track_before_the_train(eye: Array, _test_parameters := [
		[[0.4, 112.6, -497.0]], [[0.2, 190.0, -480.0]], [[900.0, 400.0, -1900.0]], [[2.0, 60.0, -10.0]], [[-30.0, 120.0, -500.0]]]) -> void:
	var start := _find(eye, [0.0, 110.0, -480.0])
	var spot: PackedFloat64Array = start["spot"]
	assert_float(absf(spot[0])).is_equal_approx(XrWalkMode.SIDE_M, 1e-3)
	assert_float(signf(spot[0])).is_equal(signf(eye[0]))
	assert_float(-spot[2]).is_equal_approx(512.0, 0.01)
	assert_float(spot[1]).is_equal_approx(_height(512.0), 0.02)
	assert_bool(XrWalkMode.is_in_train(_rig(), Vector3(spot[0], spot[1] + 1.0, spot[2]), 0.5)).is_false()
	var ahead := Basis(Vector3.UP, start["yaw"]) * Vector3.FORWARD
	assert_float(ahead.angle_to(Vector3(-spot[0], 0.0, -498.0 - spot[2]))).is_less(deg_to_rad(8.0))


## At the end of the line there is no place ahead: beside the train, outside it.
func test_at_the_end_of_the_line_vr_begins_beside_the_train() -> void:
	_bind(_LENGTH)
	var spot: PackedFloat64Array = _find([0.0, 150.0, -1990.0], [0.0, 140.0, -1990.0])["spot"]
	assert_float(-spot[2]).is_equal_approx(_LENGTH - 10.0, 0.01)
	assert_bool(XrWalkMode.is_in_train(_rig(), Vector3(spot[0], spot[1] + 1.0, spot[2]), 0.5)).is_false()


## A hall round the first places, then a building of the scene's own pick.
func test_vr_begins_outside_a_building_and_with_the_train_in_view() -> void:
	_block(Vector3(3.0, _height(512.0) + 3.0, -512.0), Vector3(5.0, 12.0, 12.0))
	var spot: PackedFloat64Array = _find([20.0, 120.0, -500.0], [0.0, 110.0, -500.0])["spot"]
	assert_float(spot[0]).is_equal_approx(-XrWalkMode.SIDE_M, 1e-3)
	assert_float(spot[1]).is_equal_approx(_height(512.0), 0.02)
	var pick := func(origin: Vector3, direction: Vector3, max_m: float) -> Dictionary:
		if origin.x > 0.0 or direction.y < 0.5 or max_m < 5.0:
			return {}
		return {"position": Origin.render_to_base(origin + direction * 4.0), "normal": -direction, "entity_id": "", "kind": "context_building", "distance": 4.0}
	spot = _find([20.0, 120.0, -500.0], [0.0, 110.0, -500.0], pick)["spot"]
	assert_float(spot[0]).is_greater(0.0)
	assert_float(-spot[2]).is_not_equal(512.0)


## A wall between the first places and the train: the next place from which the train is seen.
func test_vr_begins_where_the_train_is_seen() -> void:
	_block(Vector3(0.0, _height(509.0) + 3.0, -509.5), Vector3(40.0, 8.0, 0.4))
	assert_float(-(_find([20.0, 120.0, -500.0], [0.0, 110.0, -500.0])["spot"] as PackedFloat64Array)[2]).is_equal_approx(508.0, 0.01)


## A run against the stations has its front at the other end.
func test_a_train_that_runs_the_other_way_is_met_from_its_front() -> void:
	_playback.way = -1
	for index in 2:
		var middle := 500.0 + 10.0 + 21.0 * index
		var pose := Transform3D(Basis(Vector3.UP, PI), Vector3(0.0, _height(middle), -middle))
		_trainset.car(index).apply_pose(pose, pose, pose)
	var start := _find([20.0, 120.0, -500.0], [0.0, 110.0, -500.0])
	assert_float(-(start["spot"] as PackedFloat64Array)[2]).is_equal_approx(488.0, 0.01)
	assert_float((Basis(Vector3.UP, start["yaw"]) * Vector3.FORWARD).z).is_less(-0.9)


## The tour's ground under a bridge: the user goes down to it, not up on the deck.
func test_the_user_stands_under_a_bridge_not_on_it() -> void:
	_session.enter()
	_rig().set_process(false)
	_rig().advance(1.0 / 90.0)
	var head := _rig().head_position64()
	_session.pointing().add_static("deck", PackedVector3Array([Vector3(-30, 0, -30), Vector3(30, 0, -30), Vector3(0, 0, 40)]),
			PackedFloat64Array([head[0], head[1] + 5.0, head[2]]), "deck", "structure")
	await get_tree().physics_frame
	_rig().tour().start(_rig(), XrTourChapters.Chapter.TRACK)
	assert_float(_rig().head_position64()[1]).is_between(head[1] - 3.0, head[1] + 1.0)


## On a long bridge there is no ground beside the track: on the track, before the train.
func test_without_ground_beside_the_track_vr_begins_on_it() -> void:
	_bring_terrain()
	var spot: PackedFloat64Array = _find([20.0, 120.0, -500.0], [0.0, 110.0, -500.0])["spot"]
	assert_float(spot[0]).is_equal_approx(0.0, 1e-3)
	assert_float(-spot[2]).is_equal_approx(512.0, 0.01)


func test_without_a_train_vr_begins_by_the_track_looked_at() -> void:
	_session.bind_subject(null, null, _line())
	var start := _find([-300.0, 300.0, -900.0], [-40.0, 100.0, -1200.0])
	var spot: PackedFloat64Array = start["spot"]
	assert_float(spot[0]).is_equal_approx(-XrWalkMode.SIDE_M, 1e-3)
	assert_float(-spot[2]).is_equal_approx(1200.0, 0.5)
	assert_float(start["yaw"]).is_equal(0.3)


func test_without_a_line_vr_begins_below_the_camera_and_its_floor_is_the_ground() -> void:
	_session.bind_subject(null, null, null)
	assert_array(Array(_find([20.0, 90.0, -400.0], [0.0, 0.0, 0.0])["spot"])).is_equal([20.0, 90.0 - XrStartPlace.EYE_M, -400.0])
	_session.enter()
	_rig().set_process(false)
	var floor_y := _rig().anchor()[1]
	assert_float((_down(9.0, 9.0, floor_y + 5.0)["position"] as Vector3).y).is_equal_approx(floor_y, 0.01)

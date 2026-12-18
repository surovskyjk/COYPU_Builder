extends GdUnitTestSuite
## T-238 A, live: the cab ride and the walkthrough on the Kralupy fixture, in VR through [MockXRInterface], with `Origin.auto_shift` on.
##
## - Acceptance 2: a 120 s cab ride, the head tracked 0.3 m to the side and turned 40° and then recentred, keeps the head within 1 cm of
##   the eye point relative to the lead car's body, through at least two shifts of the render origin.
## - Acceptance 4: a scripted 60 s walk with five teleports along the line, one of them about 15 km from the base point, lands each one's
##   floor point within 1 cm of its float64 truth: where the arc, sampled in float64 from the aim pose in the base frame, meets the flat
##   synthetic ground laid beside the track there. The track's meshes are the pointing collision's source meanwhile, and its main-thread
##   time stays within 2 ms a frame at the p99.

const _COYPU := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _READY_TIMEOUT_SEC := 60.0
const _POLL_STEP_SEC := 0.05
const _DT := 1.0 / 90.0
const _RIDE_S := 120.0
const _RIDE_FROM_S := 60.0
const _MIN_SHIFTS := 2
const _EYE_TOLERANCE_M := 0.01
const _HEAD := Vector3(0.3, 1.2, 0.05)
const _HEAD_TURN_DEG := 40.0
const _WALK_S := 60.0
const _TELEPORTS := 5
## The far teleport is about this far from the base point; the others are spaced back along the line from it.
const _FAR_M := 15000.0
const _SPACING_M := 2500.0
## The synthetic ground lies this far below the track, and spans a 256 m tile centred beside it.
const _GROUND_BELOW_M := 0.8
const _TILE_EDGE_M := 256.0
## The aim pose in the tracking space: the right hand at the chest, pointing to the right (away from the track) and 25° down.
const _AIM_AT := Vector3(0.25, 1.25, -0.2)
const _AIM_PITCH_DEG := -25.0
const _TARGET_TOLERANCE_M := 0.01
const _BUDGET_MS := 2.0

var _world: Node3D
var _mock: MockXRInterface
var _table: AlignmentTable
var _corridor: TrackCorridor
var _trainset: TrainsetNode
var _playback: PlaybackController
var _timeline: TimelineState
var _rig: XrRig
var _collision: XrPointingCollision
var _tiles: Array = []
var _shifts := 0


func before() -> void:
	Backend.start()
	await _await_until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	if Origin.origin_shifted.is_connected(_count_shift):
		Origin.origin_shifted.disconnect(_count_shift)
	if _playback != null and is_instance_valid(_playback):
		_playback.unbind()
	for node: Node in [_collision, _world, _playback]:
		if node != null and is_instance_valid(node):
			node.free()
	Origin.bind_world(null)
	MockXRInterface.unregister()
	Origin.clear_base_point()
	# The suite's project and its run would otherwise reach the suites after it.
	Session._drop_project_caches()
	Backend.shutdown()


func after_test() -> void:
	Origin.auto_shift = false


func _count_shift(_delta: Vector3) -> void:
	_shifts += 1


## The scene: the Kralupy track, its run with the consist and the playback, the XR rig under the world node, and the pointing collision
## beside it with the track as its source and the synthetic ground tiles as its terrain.
func test_a_load_the_scene() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	Origin.shift_to(0.0, 0.0, 0.0)
	_world = Node3D.new()
	_world.name = "World"
	get_tree().root.add_child(_world)
	Origin.bind_world(_world)
	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")
	var imported := await Session.import_coypu(ProjectSettings.globalize_path("res://").path_join(_COYPU))
	assert_bool(imported).append_failure_message("Session.import_coypu failed").is_true()
	if not imported:
		return
	var alignment_id: String = Session.alignments()[0]["alignment_id"]
	_table = await Session.fetch_alignment_table(alignment_id)
	assert_that(_table).is_not_null()
	if _table == null:
		return
	var info := await Backend.request("project.get", {})
	var base: Dictionary = info.result.get("base_point", {}) if info.result.get("base_point") != null else {}
	Origin.set_base_point(float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0)))

	_corridor = TrackCorridor.new()
	_world.add_child(_corridor)
	await _corridor.build(alignment_id, _table)
	assert_int(_corridor.chunk_count()).is_greater(0)

	var runs := Session.runs()
	assert_int(runs.size()).is_greater(0)
	if runs.is_empty():
		return
	var run := await Session.fetch_run_table(String(runs[0].get("run_id", "")))
	var trainset_dto: Variant = await Session.fetch_trainset(String(runs[0].get("trainset_id", "")))
	assert_that(run).is_not_null()
	assert_that(trainset_dto).is_not_null()
	if run == null or trainset_dto == null:
		return
	_trainset = TrainsetNode.build(trainset_dto as Dictionary)
	_world.add_child(_trainset)
	_timeline = TimelineState.new()
	_playback = PlaybackController.new()
	get_tree().root.add_child(_playback)
	_playback.bind(_table, run, _trainset, _timeline)

	_mock = MockXRInterface.register(true)
	_mock.set_head(Transform3D(Basis(Vector3.UP, deg_to_rad(_HEAD_TURN_DEG)), _HEAD))
	_rig = XrRig.new()
	_world.add_child(_rig)
	_rig.place_at(_table.position64_at(_table.station_start()), 0.0)
	_mock.set_head(Transform3D(Basis(Vector3.UP, deg_to_rad(_HEAD_TURN_DEG)), _HEAD))
	_collision = XrPointingCollision.new()
	get_tree().root.add_child(_collision)
	_collision.set_terrain_source(func() -> Array: return _tiles)
	_collision.add_source("corridor", _track_meshes)
	_collision.set_viewpoint_source(_rig.head_render)
	_rig.set_collision(_collision)
	_rig.bind_subject(_trainset, _playback, _table)
	Origin.origin_shifted.connect(_count_shift)


## Acceptance 2: 120 s in the cab, recentred once, with the head held where it was: the head stays at the eye point in the car within
## 1 cm through at least two shifts.
func test_b_the_cab_ride_keeps_the_head_at_the_eye_point_through_the_shifts() -> void:
	if not _ready_scene():
		return
	_playback.seek(_RIDE_FROM_S)
	assert_bool(_rig.set_mode(XrRig.Mode.CAB)).is_true()
	Origin.auto_shift = true
	_shifts = 0
	var eye := CabCamera.eye_offset(_trainset.car(0).spec())
	var worst := 0.0
	var start_station := _playback.lead_station()
	var frames := int(_RIDE_S / _DT)
	for frame in frames + 1:
		_playback.seek(_RIDE_FROM_S + float(frame) * _DT)
		_rig.advance(_DT)
		var body := XrCabMode.body_transform(_trainset)
		var offset := (body.affine_inverse() * _rig.head_render()).distance_to(eye)
		worst = maxf(worst, offset)
		if offset >= _EYE_TOLERANCE_M:
			assert_float(offset).append_failure_message("the head is %.4f m from the eye point at frame %d" % [offset, frame]).is_less(
				_EYE_TOLERANCE_M)
			break
		if frame % 90 == 0:
			await get_tree().process_frame
	var travelled := absf(_playback.lead_station() - start_station)
	assert_int(_shifts).append_failure_message("%d shifts over %.0f m" % [_shifts, travelled]).is_greater_equal(_MIN_SHIFTS)
	print("vr cab ride: %.0f s, %.0f m, %d shifts, largest head offset from the eye point %.6f m" % [_RIDE_S, travelled, _shifts, worst])
	_rig.set_mode(XrRig.Mode.NONE)


## Acceptance 4: five teleports along the line, each from a station jump beside the track, land within 1 cm of their float64 truth, and
## the pointing collision's upkeep stays within its frame budget at the p99.
func test_c_the_walkthrough_lands_every_teleport_on_its_float64_truth() -> void:
	if not _ready_scene():
		return
	Origin.auto_shift = true
	_shifts = 0
	_collision.reset_timing()
	var stations := _walk_stations()
	var far := _table.position64_at(stations[stations.size() - 1])
	assert_float(Origin.length64(far)).append_failure_message("the far teleport is %.0f m out" % Origin.length64(far)).is_greater(
		_FAR_M - 1000.0)
	for station: float in stations:
		_lay_ground(station)
	assert_bool(_rig.set_mode(XrRig.Mode.WALK)).is_true()
	_mock.set_head(Transform3D(Basis(), _HEAD))
	var frames_each := int(_WALK_S / _DT / _TELEPORTS)
	var half := int(frames_each * 0.5)
	var worst := 0.0
	var landed := 0
	for index in stations.size():
		var station: float = stations[index]
		_rig.station_jump(station)
		var ground_y := _table.position64_at(station)[1] - _GROUND_BELOW_M
		assert_float(_rig.anchor()[1]).append_failure_message("the station jump did not land on the ground at %.0f m" % station) \
				.is_equal_approx(ground_y, 0.001)
		_aim()
		var truth := PackedFloat64Array()
		var count_before := _rig.walk().teleport_count()
		for frame in frames_each:
			var holding := frame >= half and frame < half + 30
			_mock.set_axis(XrInput.RIGHT, XrInput.STICK, Vector2(0.0, 1.0 if holding else 0.0))
			if holding:
				truth = _crossing64(ground_y)
			_rig.advance(_DT)
			_collision.step(_rig.head_render())
			await get_tree().process_frame
			if frame == half + 30:
				assert_int(_rig.walk().teleport_count()).append_failure_message("no teleport at %.0f m" % station).is_equal(
					count_before + 1)
				var head := _rig.head_position64()
				var floor_point := PackedFloat64Array([head[0], _rig.anchor()[1], head[2]])
				assert_int(truth.size()).is_equal(3)
				if truth.size() == 3:
					var miss := Origin.length64(Origin.diff64(floor_point, truth))
					worst = maxf(worst, miss)
					assert_float(miss).append_failure_message("teleport %d at %.0f m, %.0f m from the base point, missed by %.6f m" % [
						index, station, Origin.length64(truth), miss]).is_less(_TARGET_TOLERANCE_M)
					landed += 1
	assert_int(landed).is_equal(_TELEPORTS)
	assert_int(_collision.built_count()).append_failure_message("no track mesh became a pointing body").is_greater(0)
	var times := _collision.frame_times_usec()
	var sorted: Array = Array(times)
	sorted.sort()
	var p99_ms := float(sorted[int(ceil(0.99 * sorted.size())) - 1]) / 1000.0
	var budget := TimingBudget.scaled(self, _BUDGET_MS)
	print("vr walk: %d teleports, worst miss %.6f m, far %.0f m out, %d shifts; pointing upkeep over %d frames: p99 %.3f ms, max %.3f ms,"
			% [landed, worst, Origin.length64(far), _shifts, sorted.size(), p99_ms, float(sorted[sorted.size() - 1]) / 1000.0]
			+ " %d bodies built (budget %.2f ms)" % [_collision.built_count(), budget])
	var steps := _collision.step_times_usec()
	for kind: String in steps:
		var each: Array = Array(steps[kind])
		each.sort()
		if not each.is_empty():
			print("vr walk: %s steps %d, p50 %.3f ms, p99 %.3f ms, max %.3f ms" % [kind, each.size(), each[each.size() / 2] / 1000.0,
				each[int(ceil(0.99 * each.size())) - 1] / 1000.0, each[each.size() - 1] / 1000.0])
	assert_float(p99_ms).append_failure_message("the pointing upkeep's p99 is %.3f ms" % p99_ms).is_less_equal(budget)


func _ready_scene() -> bool:
	if _rig == null or not is_instance_valid(_rig) or _table == null:
		fail("the scene was not loaded")
		return false
	return true


## The five stations: the one about 15 km from the base point, and four before it at the spacing.
func _walk_stations() -> Array[float]:
	var far := _table.station_start()
	var best := INF
	var s := _table.station_start()
	while s <= _table.station_end():
		var miss := absf(Origin.length64(_table.position64_at(s)) - _FAR_M)
		if miss < best:
			best = miss
			far = s
		s += 50.0
	var out: Array[float] = []
	for index in range(_TELEPORTS - 1, -1, -1):
		out.append(maxf(far - float(index) * _SPACING_M, _table.station_start() + 200.0))
	return out


## A flat 256 m tile of synthetic ground, [constant _GROUND_BELOW_M] below the track at `station`, centred on the walk's spot beside it.
func _lay_ground(station: float) -> void:
	var centre := _table.position64_at(station)
	var ahead := _table.position64_at(station + 1.0)
	var behind := _table.position64_at(station - 1.0)
	var forward := Vector3(ahead[0] - behind[0], 0.0, ahead[2] - behind[2]).normalized()
	var spot := Origin.offset64(centre, forward.cross(Vector3.UP).normalized(), XrWalkMode.SIDE_M)
	var half := _TILE_EDGE_M * 0.5
	var heights := PackedFloat32Array()
	heights.resize(HeightfieldMesh.SAMPLES)
	heights.fill(0.0)
	var tile := TerrainTile.new()
	_world.add_child(tile)
	tile.setup(Vector3i(_tiles.size(), 0, 0), PackedFloat64Array([spot[0] - half, centre[1] - _GROUND_BELOW_M, spot[2] + half]),
			_TILE_EDGE_M, 1, heights)
	_tiles.append(tile)


## The right hand aimed away from the track (to the right of the walk's facing) and down.
func _aim() -> void:
	var aim := Transform3D(Basis(Vector3.UP, -PI * 0.5) * Basis(Vector3.RIGHT, deg_to_rad(_AIM_PITCH_DEG)), _AIM_AT)
	_mock.set_hand(XrInput.RIGHT, aim, aim)


## Where the arc, sampled in float64 from the aim pose in the base frame, crosses the height `y`.
func _crossing64(y: float) -> PackedFloat64Array:
	var aim := _rig.input().pose(XrInput.RIGHT, &"aim")
	var start := Origin.offset64(_rig.anchor(), _rig.basis * aim.origin)
	var steps := TeleportArc.offsets((_rig.basis * -aim.basis.z).normalized())
	for i in range(1, TeleportArc.sample_count()):
		var y0 := start[1] + steps[3 * i - 2]
		var y1 := start[1] + steps[3 * i + 1]
		if y0 >= y and y1 < y:
			var f := (y0 - y) / (y0 - y1)
			return PackedFloat64Array([
				start[0] + steps[3 * i - 3] + f * (steps[3 * i] - steps[3 * i - 3]),
				y,
				start[2] + steps[3 * i - 1] + f * (steps[3 * i + 2] - steps[3 * i - 1]),
			])
	return PackedFloat64Array()


func _track_meshes() -> Array:
	var out: Array = []
	for i in _corridor.chunk_count():
		out.append({"node": _corridor.wrapper_at(i), "entity_id": _corridor.alignment_id()})
	return out


func _await_until(predicate: Callable, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while not predicate.call() and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return predicate.call()

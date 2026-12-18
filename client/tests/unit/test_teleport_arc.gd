extends GdUnitTestSuite
## The walkthrough's teleport (T-238 A, contract 5, acceptance 3): the arc is the parabola from the aim pose, cast segment by segment
## against the pointing collision; the head's floor point lands on a valid target, the yaw does not change, a steep slope is refused, a
## bridge deck is ground, and a wall stops the arc. The render origin is shifted by a few kilometres in every case, and the head stands off
## the XR origin, so a teleport that moved the origin instead of the head would miss.

const _DT := 1.0 / 90.0
const _SHIFT := [3000.0, 0.0, -2000.0]
## The ground's height and the tile's south-west corner, base-relative: the tile covers x 2900..3156 and z −2156..−1900.
const _GROUND_Y := 40.0
const _TILE_ANCHOR := [2900.0, _GROUND_Y, -1900.0]
const _TILE_EDGE_M := 256.0
const _START := [2960.0, _GROUND_Y, -1960.0]
const _YAW := 0.7
const _HEAD := Vector3(0.3, 1.6, 0.2)
const _HEAD_TURN := 0.4
## The aim pose in the tracking space: the right hand in front of the chest, pointing ahead and 25° down.
const _AIM_AT := Vector3(0.25, 1.25, -0.35)
const _AIM_PITCH_DEG := -25.0

var _mock: MockXRInterface
var _rig: XrRig
var _collision: XrPointingCollision
var _tile: TerrainTile


func before_test() -> void:
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_mock = MockXRInterface.register(true)
	_mock.set_head(Transform3D(Basis(Vector3.UP, _HEAD_TURN), _HEAD))
	_rig = XrRig.new()
	add_child(_rig)
	_collision = XrPointingCollision.new()
	add_child(_collision)
	_rig.set_collision(_collision)
	_tile = TerrainTile.new()
	add_child(_tile)
	var heights := PackedFloat32Array()
	heights.resize(HeightfieldMesh.SAMPLES)
	heights.fill(0.0)
	_tile.setup(Vector3i(0, 0, 0), PackedFloat64Array(_TILE_ANCHOR), _TILE_EDGE_M, 1, heights)
	_collision.set_terrain_source(func() -> Array: return [_tile])
	_mock.set_head(Transform3D(Basis(Vector3.UP, _HEAD_TURN), _HEAD))
	_aim(_AIM_PITCH_DEG)
	_rig.place_at(PackedFloat64Array(_START), _YAW)
	_rig.mode = XrRig.Mode.WALK


func after_test() -> void:
	for node: Node in [_rig, _collision, _tile]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func _aim(pitch_deg: float, turn: float = 0.0) -> void:
	var aim := Transform3D(Basis(Vector3.UP, turn) * Basis(Vector3.RIGHT, deg_to_rad(pitch_deg)), _AIM_AT)
	_mock.set_hand(XrInput.RIGHT, aim, aim)


func _stick(y: float) -> void:
	_mock.set_axis(XrInput.RIGHT, XrInput.STICK, Vector2(0.0, y))


## Holds the stick forward for a few frames, then lets it go: the walk's teleport gesture.
func _throw() -> Dictionary:
	_stick(1.0)
	for frame in 3:
		_rig.advance(_DT)
	var shown := _rig.walk().last_arc()
	_stick(0.0)
	_rig.advance(_DT)
	return shown


## The aim pose in the base frame, float64: its point and its direction.
func _aim64() -> Array:
	var aim := _rig.input().pose(XrInput.RIGHT, &"aim")
	return [Origin.offset64(_rig.anchor(), _rig.basis * aim.origin), (_rig.basis * -aim.basis.z).normalized()]


## Where the sampled arc, computed in float64 from the aim pose in the base frame, crosses the height `y`: the float64 truth.
func _crossing64(y: float) -> PackedFloat64Array:
	var aim := _aim64()
	var start: PackedFloat64Array = aim[0]
	var steps := TeleportArc.offsets(aim[1])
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


func _floor_point() -> PackedFloat64Array:
	var head := _rig.head_position64()
	return PackedFloat64Array([head[0], _rig.anchor()[1], head[2]])


func _distance64(a: PackedFloat64Array, b: PackedFloat64Array) -> float:
	return Origin.length64(Origin.diff64(a, b))


## A flat rectangle of `size` metres (across, along) centred on the anchor, its far edge raised by `tilt_deg`, turned to the rig's yaw, as a
## triangle soup.
static func _plate(size: Vector2, tilt_deg: float) -> PackedVector3Array:
	var tilt := Basis(Vector3.UP, _YAW) * Basis(Vector3.RIGHT, deg_to_rad(tilt_deg))
	var hx := size.x * 0.5
	var hz := size.y * 0.5
	var a := tilt * Vector3(-hx, 0.0, -hz)
	var b := tilt * Vector3(hx, 0.0, -hz)
	var c := tilt * Vector3(hx, 0.0, hz)
	var d := tilt * Vector3(-hx, 0.0, hz)
	return PackedVector3Array([a, b, c, a, c, d])


## The point `ahead_m` in front of the head along the rig's yaw, at height `y`, base-relative.
func _ahead(ahead_m: float, y: float) -> PackedFloat64Array:
	var head := _rig.head_position64()
	var forward := Basis(Vector3.UP, _YAW) * Vector3.FORWARD
	return PackedFloat64Array([head[0] + forward.x * ahead_m, y, head[2] + forward.z * ahead_m])


## Acceptance 3: on flat ground the head's floor point lands within 1 cm of the target, and the yaw is unchanged within 1e-6 rad.
func test_on_flat_terrain_the_heads_floor_point_lands_on_the_target_and_the_yaw_is_kept() -> void:
	var truth := _crossing64(_GROUND_Y)
	assert_int(truth.size()).append_failure_message("the arc never crosses the ground").is_equal(3)
	var yaw_before := _rig.yaw()
	var shown := _throw()
	assert_bool(bool(shown.get("valid", false))).append_failure_message(str(shown.get("hit", {}))).is_true()
	assert_str(String((shown["hit"] as Dictionary)["kind"])).is_equal("terrain")
	assert_int(_rig.walk().teleport_count()).is_equal(1)
	var landed := _floor_point()
	assert_float(_distance64(landed, truth)).append_failure_message("landed %s, truth %s" % [landed, truth]).is_less(0.01)
	assert_float(absf(_rig.yaw() - yaw_before)).is_less(1e-6)
	assert_bool(_rig.basis.is_equal_approx(Basis(Vector3.UP, yaw_before))).is_true()
	# The head is off the origin, so the origin itself is elsewhere: a teleport of the origin would have missed.
	assert_float(_distance64(PackedFloat64Array([_rig.anchor()[0], _GROUND_Y, _rig.anchor()[2]]), truth)).is_greater(0.2)
	assert_bool(_rig.arc().is_shown()).is_false()
	assert_float(_rig.fade()).is_greater(0.0)


## The fade covers the jump for 0.1 s, then clears.
func test_the_fade_clears_after_a_tenth_of_a_second() -> void:
	_throw()
	for frame in 10:
		_rig.advance(_DT)
	assert_float(_rig.fade()).is_equal(0.0)


## Acceptance 3: a 40° slope is not ground; the arc shows red and a release does nothing.
func test_a_40_degree_slope_is_invalid_and_does_not_teleport() -> void:
	_collision.add_static("slope", _plate(Vector2(40.0, 40.0), 40.0), _ahead(2.0, _GROUND_Y + 0.2), "slope", "terrain")
	var anchor_before := _rig.anchor()
	var shown := _throw()
	var hit: Dictionary = shown.get("hit", {})
	assert_bool(hit.is_empty()).is_false()
	assert_float(rad_to_deg((hit["normal"] as Vector3).angle_to(Vector3.UP))).is_equal_approx(40.0, 0.01)
	assert_bool(bool(shown["valid"])).is_false()
	assert_int(_rig.walk().teleport_count()).is_equal(0)
	assert_float(_distance64(_rig.anchor(), anchor_before)).is_equal(0.0)


## Acceptance 3: a bridge deck above the ground is valid ground, and the teleport lands on it.
func test_a_bridge_deck_is_valid_ground() -> void:
	var deck_y := _GROUND_Y + 0.5
	_collision.add_static("deck", _plate(Vector2(12.0, 60.0), 0.0), _ahead(8.0, deck_y), "bridge-1", "structure")
	var truth := _crossing64(deck_y)
	var shown := _throw()
	assert_str(String((shown["hit"] as Dictionary)["kind"])).is_equal("structure")
	assert_str(String((shown["hit"] as Dictionary)["entity_id"])).is_equal("bridge-1")
	assert_bool(bool(shown["valid"])).is_true()
	assert_float(_rig.anchor()[1]).is_equal_approx(deck_y, 0.001)
	assert_float(_distance64(_floor_point(), truth)).is_less(0.01)


## Acceptance 3: an arc that meets a wall stops there: its last point is on the wall, short of the ground, and it is not ground.
func test_an_arc_that_meets_a_wall_stops_there() -> void:
	_aim(20.0)
	_collision.add_static("wall", _plate(Vector2(30.0, 10.0), 90.0), _ahead(3.0, _GROUND_Y + 5.0), "wall-1", "structure")
	var shown := _throw()
	var hit: Dictionary = shown["hit"]
	assert_str(String(hit["entity_id"])).is_equal("wall-1")
	assert_bool(bool(shown["valid"])).is_false()
	var points: PackedVector3Array = shown["points"]
	assert_int(points.size()).is_less(TeleportArc.sample_count())
	assert_vector(points[points.size() - 1]).is_equal(hit["position"] as Vector3)
	assert_float(Origin.render_to_base(hit["position"])[1]).is_greater(_GROUND_Y + 1.0)
	assert_int(_rig.walk().teleport_count()).is_equal(0)


## Acceptance 3: the arc's samples are the parabola's, within 1e-6 m: every 0.05 s for 2 s, thrown at 8 m/s with g = 9.81 m/s².
func test_the_samples_are_the_parabola() -> void:
	var direction := Vector3(0.3, 0.5, -0.8).normalized()
	var steps := TeleportArc.offsets(direction)
	assert_int(TeleportArc.sample_count()).is_equal(41)
	var origin := Vector3(1.5, 2.0, -3.25)
	var drawn := TeleportArc.samples(origin, direction)
	for i in 41:
		var t := 0.05 * i
		var expected := Vector3(direction.x * 8.0 * t, direction.y * 8.0 * t - 0.5 * 9.81 * t * t, direction.z * 8.0 * t)
		assert_float(steps[3 * i] - expected.x).is_equal_approx(0.0, 1e-6)
		assert_float(steps[3 * i + 1] - expected.y).is_equal_approx(0.0, 1e-6)
		assert_float(steps[3 * i + 2] - expected.z).is_equal_approx(0.0, 1e-6)
		assert_vector(drawn[i]).is_equal_approx(origin + expected, Vector3.ONE * 1e-5)


## The terrain is cast against the grid the tile draws: a slanted grid's hit lies on the drawn triangles, and a NaN cell is open.
func test_the_terrain_cast_meets_the_drawn_triangles_and_leaves_nan_cells_open() -> void:
	var heights := PackedFloat32Array()
	heights.resize(HeightfieldMesh.SAMPLES)
	for r in HeightfieldMesh.SIDE:
		for c in HeightfieldMesh.SIDE:
			heights[r * HeightfieldMesh.SIDE + c] = 0.1 * c + 0.05 * r
	var edge := 128.0
	var down := XrPointingCollision.heightfield_hit(heights, edge, Vector3(40.5, 100.0, -20.25), Vector3(40.5, -100.0, -20.25))
	assert_bool(down.is_empty()).is_false()
	assert_float((down["position"] as Vector3).y).is_equal_approx(0.1 * 40.5 + 0.05 * 20.25, 1e-4)
	var slanted := XrPointingCollision.heightfield_hit(heights, edge, Vector3(-10.0, 30.0, 5.0), Vector3(90.0, -10.0, -70.0))
	assert_bool(slanted.is_empty()).is_false()
	var at: Vector3 = slanted["position"]
	assert_float(at.y).is_equal_approx(0.1 * at.x + 0.05 * -at.z, 1e-3)
	heights[20 * HeightfieldMesh.SIDE + 40] = NAN
	assert_bool(XrPointingCollision.heightfield_hit(heights, edge, Vector3(40.5, 100.0, -20.25), Vector3(40.5, -100.0, -20.25)).is_empty()).is_true()


## The pointing collision builds a source mesh's body from the triangles its builder kept ([MeshFaces]), not from a read back: a mesh
## whose kept triangles lie 5 m above the ones it uploaded is hit at the kept height. A track chunk keeps the arrays it uploaded.
func test_the_pointing_collision_takes_a_meshs_kept_triangles() -> void:
	var drawn := PackedVector3Array([Vector3(-4, 0, -4), Vector3(4, 0, -4), Vector3(4, 0, 4), Vector3(-4, 0, 4)])
	var raised := PackedVector3Array([Vector3(-4, 5, -4), Vector3(4, 5, -4), Vector3(4, 5, 4), Vector3(-4, 5, 4)])
	var indices := PackedInt32Array([0, 1, 2, 0, 2, 3])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = drawn
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	MeshFaces.keep(mesh, raised, indices)
	var holder := Node3D.new()
	add_child(holder)
	var instance := MeshInstance3D.new()
	instance.mesh = mesh
	holder.add_child(instance)
	var at := _ahead(6.0, _GROUND_Y + 1.0)
	Origin.place(instance, at)
	_collision.add_source("structure", func() -> Array: return [{"node": holder, "entity_id": "deck-kept"}])
	for frame in 60:
		_collision.step(_rig.head_render())
		await get_tree().process_frame
		if _collision.built_count() > 0 and _collision.settled():
			break
	assert_int(_collision.built_count()).is_equal(1)
	var top := Origin.local(at[0], at[1] + 20.0, at[2])
	var hit := _collision.cast(top, top + Vector3.DOWN * 40.0)
	assert_str(String(hit.get("entity_id", ""))).is_equal("deck-kept")
	assert_float(Origin.render_to_base(hit["position"])[1]).is_equal_approx(at[1] + 5.0, 1e-3)
	holder.free()
	var chunk := TrackChunk.build({"chunk_index": 0, "surface": "ballast", "tile_origin": [0.0, 0.0, 0.0]}, raised,
			PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP]), PackedVector2Array([Vector2(), Vector2(), Vector2(), Vector2()]),
			indices, null)
	var kept := MeshFaces.kept((chunk.get_node("Mesh") as MeshInstance3D).mesh)
	assert_int(kept.size()).is_equal(1)
	assert_bool((kept[0][0] as PackedVector3Array) == raised).is_true()
	chunk.free()

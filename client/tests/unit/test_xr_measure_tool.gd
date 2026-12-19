extends GdUnitTestSuite
## Measuring in VR (T-238 B, contract 7, acceptance 8), through [MockXRInterface]: the right trigger sets A, then B, and a third press
## starts again; Clear removes the measurement. In the walk, two hits on a synthetic tilted plane about 15 km from the base point give the
## distance, its horizontal part and its height difference within 1 mm of their float64 truth, where the ray, taken in float64 from the
## aim pose in the base frame, meets the plane. In the table-top at 1:500 the same holds within 50 mm, and a shift of the render origin
## between A and B changes nothing. The measurement itself is taken in float64: at 15 km a float32 position is a millimetre coarse.
##
## The file is named for the VR tool: `test_measure_tool.gd` is the desktop measure tool's (T-202).

const _DT := 1.0 / 90.0
## The plane's anchor, about 15 km from the base point, and the render origin near it.
const _PLANE := [10610.0, 186.0, -10590.0]
const _SHIFT := [10600.0, 180.0, -10600.0]
const _PLANE_HALF_M := 700.0
const _TILT_DEG := 8.0
const _START := [10605.0, 187.0, -10597.0]
const _YAW := 0.4
const _HEAD := Vector3(0.1, 1.65, 0.05)
const _AIM_AT := Vector3(0.25, 1.25, -0.3)
const _WALK_TOLERANCE_M := 0.001
const _TABLE_TOLERANCE_M := 0.05

var _mock: MockXRInterface
var _world: Node3D
var _rig: XrRig
var _collision: XrPointingCollision


func before_test() -> void:
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_mock = MockXRInterface.register(true)
	_mock.set_head(Transform3D(Basis(), _HEAD))
	_world = Node3D.new()
	_world.name = "World"
	add_child(_world)
	Origin.bind_world(_world)
	_rig = XrRig.new()
	_world.add_child(_rig)
	_collision = XrPointingCollision.new()
	add_child(_collision)
	_rig.set_collision(_collision)
	_collision.add_static("plane", _plane_faces(), PackedFloat64Array(_PLANE), "", "terrain")
	_mock.set_head(Transform3D(Basis(), _HEAD))
	_rig.place_at(PackedFloat64Array(_START), _YAW)
	_rig.mode = XrRig.Mode.WALK
	_rig.set_measuring(true)


func after_test() -> void:
	for node: Node in [_world, _collision]:
		if is_instance_valid(node):
			node.free()
	Origin.bind_world(null)
	MockXRInterface.unregister()
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


## The plane, tilted by [constant _TILT_DEG] about the east axis, as a triangle soup relative to its anchor.
static func _plane_faces() -> PackedVector3Array:
	var tilt := Basis(Vector3.RIGHT, deg_to_rad(_TILT_DEG))
	var h := _PLANE_HALF_M
	var a := tilt * Vector3(-h, 0.0, -h)
	var b := tilt * Vector3(h, 0.0, -h)
	var c := tilt * Vector3(h, 0.0, h)
	var d := tilt * Vector3(-h, 0.0, h)
	return PackedVector3Array([a, b, c, a, c, d])


## The plane's unit normal, from its own vertices, in float64.
static func _plane_normal() -> PackedFloat64Array:
	var faces := _plane_faces()
	var u := PackedFloat64Array([faces[1].x - faces[0].x, faces[1].y - faces[0].y, faces[1].z - faces[0].z])
	var v := PackedFloat64Array([faces[2].x - faces[0].x, faces[2].y - faces[0].y, faces[2].z - faces[0].z])
	var n := PackedFloat64Array([u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]])
	var length := Origin.length64(n)
	return PackedFloat64Array([n[0] / length, n[1] / length, n[2] / length])


## Where the ray from `start` along `direction` (float64, base frame) meets the plane, in float64.
static func _on_plane(start: PackedFloat64Array, direction: PackedFloat64Array) -> PackedFloat64Array:
	var n := _plane_normal()
	var to_plane := Origin.diff64(PackedFloat64Array(_PLANE), start)
	var t := (n[0] * to_plane[0] + n[1] * to_plane[1] + n[2] * to_plane[2]) / (n[0] * direction[0] + n[1] * direction[1] + n[2] * direction[2])
	return PackedFloat64Array([start[0] + direction[0] * t, start[1] + direction[1] * t, start[2] + direction[2] * t])


func _aim(pitch_deg: float, turn: float) -> void:
	var aim := Transform3D(Basis(Vector3.UP, turn) * Basis(Vector3.RIGHT, deg_to_rad(pitch_deg)), _AIM_AT)
	_mock.set_hand(XrInput.RIGHT, aim, aim)


## A trigger press and release, a frame each.
func _pull() -> void:
	_mock.set_button(XrInput.RIGHT, &"trigger_click", true)
	_rig.advance(_DT)
	_mock.set_button(XrInput.RIGHT, &"trigger_click", false)
	_rig.advance(_DT)


## The walk's float64 truth of the aimed ray: its start and direction in the base frame, from the rig's float64 anchor.
func _walk_truth() -> PackedFloat64Array:
	var aim := _rig.input().pose(XrInput.RIGHT, &"aim")
	var start := Origin.offset64(_rig.anchor(), _rig.basis * aim.origin)
	var direction := (_rig.basis * -aim.basis.z).normalized()
	return _on_plane(start, PackedFloat64Array([direction.x, direction.y, direction.z]))


## The table-top's float64 truth of the aimed ray: its start mapped from the room into the world by the gesture's float64 map, and its
## direction turned by the model's yaw.
func _table_truth() -> PackedFloat64Array:
	var table := _rig.table_mode()
	var aim := table.room() * _rig.input().pose(XrInput.RIGHT, &"aim")
	var start := table.gesture().room_to_world64(PackedFloat64Array([aim.origin.x, aim.origin.y, aim.origin.z]))
	var direction := (Basis(Vector3.UP, -table.yaw()) * -aim.basis.z).normalized()
	return _on_plane(start, PackedFloat64Array([direction.x, direction.y, direction.z]))


static func _expect(a: PackedFloat64Array, b: PackedFloat64Array) -> Dictionary:
	var dx := b[0] - a[0]
	var dy := b[1] - a[1]
	var dz := b[2] - a[2]
	return {"distance": sqrt(dx * dx + dy * dy + dz * dz), "horizontal": sqrt(dx * dx + dz * dz), "height": dy}


func _assert_matches(found: Dictionary, expected: Dictionary, tolerance: float) -> void:
	assert_bool(found.is_empty()).append_failure_message("no measurement").is_false()
	for key: String in ["distance", "horizontal", "height"]:
		assert_float(float(found.get(key, INF))).append_failure_message("%s: %f against %f" % [key, float(found.get(key, INF)),
			float(expected[key])]).is_equal_approx(float(expected[key]), tolerance)


## Contract 7: the trigger sets A, then B; a third press starts again from a new A; Clear removes the measurement and the markers.
## A press that hits nothing changes nothing.
func test_the_trigger_sets_a_then_b_and_a_third_press_starts_again() -> void:
	var tool := _rig.measure()
	assert_bool(tool.press({})).is_false()
	assert_bool(tool.press({"position": PackedFloat64Array([1.0, 2.0, 3.0])})).is_true()
	assert_bool(tool.has_measurement()).is_false()
	assert_bool(tool.press({"position": PackedFloat64Array([4.0, 6.0, 3.0])})).is_true()
	assert_bool(tool.has_measurement()).is_true()
	assert_float(float(tool.result()["distance"])).is_equal_approx(5.0, 1e-12)
	assert_bool(tool.marker(0).visible and tool.marker(1).visible).is_true()
	tool.press({"position": PackedFloat64Array([7.0, 2.0, 3.0])})
	assert_bool(tool.has_measurement()).is_false()
	assert_float(tool.point_a()[0]).is_equal(7.0)
	assert_bool(tool.marker(1).visible).is_false()
	tool.clear()
	assert_bool(tool.point_a().is_empty()).is_true()
	assert_bool(tool.marker(0).visible).is_false()


## Acceptance 8, mutant 4: the measurement is taken from float64 positions. At 15 km from the base point, A just below half a float32 step
## and B just above it would be rounded apart by about a millimetre on each horizontal axis; the float64 answer is exact.
func test_the_measurement_is_taken_in_float64() -> void:
	var a := PackedFloat64Array([15000.00048, 12.0, -15000.00048])
	var b := PackedFloat64Array([15010.0005, 13.5, -15010.0005])
	var found := XrMeasureTool.measure(a, b)
	assert_float(float(found["horizontal"])).is_equal_approx(sqrt(2.0) * 10.00002, 1e-6)
	assert_float(float(found["height"])).is_equal_approx(1.5, 1e-9)
	assert_float(float(found["distance"])).is_equal_approx(sqrt(2.0 * 10.00002 * 10.00002 + 1.5 * 1.5), 1e-6)


## Acceptance 8: in the walk, two trigger presses at the tilted plane about 15 km out give the distance, its horizontal part and its height
## difference within 1 mm of the float64 truth; the panel shows them to the millimetre.
func test_in_the_walk_two_hits_15_km_out_measure_within_a_millimetre() -> void:
	assert_float(Origin.length64(PackedFloat64Array(_PLANE))).is_greater(14900.0)
	_aim(-35.0, 0.3)
	_rig.advance(_DT)
	var truth_a := _walk_truth()
	_pull()
	_aim(-20.0, -0.5)
	_rig.advance(_DT)
	var truth_b := _walk_truth()
	_pull()
	var tool := _rig.measure()
	assert_bool(tool.has_measurement()).is_true()
	assert_float(Origin.length64(Origin.diff64(tool.point_a(), truth_a))).is_less(_WALK_TOLERANCE_M)
	var expected := _expect(truth_a, truth_b)
	assert_float(absf(float(expected["height"]))).is_greater(0.1)
	_assert_matches(tool.result(), expected, _WALK_TOLERANCE_M)
	var readout := _rig.panel().ui().readout_text()
	assert_str(readout).contains(Fmt.length_m(float(tool.result()["distance"]), 3))
	assert_str(readout).contains(Fmt.length_m(float(tool.result()["horizontal"]), 3))
	# The markers are placed at the points through the render origin.
	assert_vector(tool.marker(1).position).is_equal_approx(Origin.local_of(tool.point_b()), Vector3.ONE * 1e-4)


## Acceptance 8: a shift of the render origin by kilometres between A and B changes nothing.
func test_an_origin_shift_between_a_and_b_changes_nothing() -> void:
	_aim(-35.0, 0.3)
	_rig.advance(_DT)
	var truth_a := _walk_truth()
	_pull()
	Origin.shift_to(_SHIFT[0] + 2400.0, _SHIFT[1] - 30.0, _SHIFT[2] + 1700.0)
	_aim(-20.0, -0.5)
	_rig.advance(_DT)
	var truth_b := _walk_truth()
	_pull()
	_assert_matches(_rig.measure().result(), _expect(truth_a, truth_b), _WALK_TOLERANCE_M)
	assert_vector(_rig.measure().marker(0).position).is_equal_approx(Origin.local_of(truth_a), Vector3.ONE * 0.01)


## Acceptance 8: in the table-top at 1:500, two hits on the model of the plane measure within 50 mm of the float64 truth. The markers keep
## their size in the room.
func test_on_the_table_at_1_to_500_two_hits_measure_within_50_mm() -> void:
	assert_bool(_rig.set_mode(XrRig.Mode.TABLE)).is_true()
	assert_float(_rig.table_mode().denominator()).is_equal(500.0)
	# The right hand above the table, pointing down at the model.
	_aim(-60.0, 0.4)
	_rig.advance(_DT)
	var truth_a := _table_truth()
	_pull()
	_aim(-75.0, -0.3)
	_rig.advance(_DT)
	var truth_b := _table_truth()
	_pull()
	var tool := _rig.measure()
	assert_bool(tool.has_measurement()).append_failure_message("the pointer met nothing on the table").is_true()
	var expected := _expect(truth_a, truth_b)
	assert_float(float(expected["horizontal"])).is_greater(20.0)
	_assert_matches(tool.result(), expected, _TABLE_TOLERANCE_M)
	assert_float(tool.marker_scale()).is_equal(500.0)
	_rig.set_mode(XrRig.Mode.WALK)
	assert_float(tool.marker_scale()).is_equal(1.0)


## Measure on the panel switches measuring, and Clear removes the measurement.
func test_the_panel_switches_measuring_and_clears() -> void:
	var ui := _rig.panel().ui()
	ui.measure_pressed.emit()
	assert_bool(_rig.is_measuring()).is_false()
	assert_bool(ui.is_measuring()).is_false()
	ui.measure_pressed.emit()
	assert_bool(_rig.is_measuring()).is_true()
	_rig.measure().press({"position": PackedFloat64Array([1.0, 2.0, 3.0])})
	_rig.measure().press({"position": PackedFloat64Array([1.0, 2.0, 4.0])})
	_rig.advance(_DT)
	assert_str(ui.readout_text()).contains(Fmt.length_m(1.0, 3))
	ui.clear_pressed.emit()
	assert_bool(_rig.measure().has_measurement()).is_false()
	assert_str(ui.readout_text()).is_equal(_rig.measure().text())

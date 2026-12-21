extends GdUnitTestSuite
## The live review suites' shared aim ([method LiveMarkup.aim_pose], T-241 B): the right hand's pose that points at a float64,
## base-relative target. The render origin is shifted by kilometres and the rig is turned, so an aim that mixed render and base
## positions, or left the rig's turn out, would point elsewhere: the ray from the hand must pass the target within a millimetre.

const _SHIFT := [12000.0, 40.0, -9000.0]
const _STAND := [12004.0, 41.5, -9003.0]
const _TARGET := [12031.0, 38.25, -9040.0]
const _YAW := 0.7
const _AIM_AT := Vector3(0.25, 1.3, -0.3)
const _MM := 0.001

var _world: Node3D
var _rig: XrRig


func before_test() -> void:
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_world = Node3D.new()
	_world.name = "World"
	add_child(_world)
	Origin.bind_world(_world)
	_rig = XrRig.new()
	_world.add_child(_rig)
	_rig.place_at(PackedFloat64Array(_STAND), _YAW)


func after_test() -> void:
	if is_instance_valid(_world):
		_world.free()
	Origin.bind_world(null)
	Origin.shift_to(0.0, 0.0, 0.0)


## The distance, base-relative and in float64, from the target to the ray the aim pose casts from the hand.
func _miss(aim: Transform3D, target: PackedFloat64Array) -> float:
	var world := _rig.tracking_to_world() * aim
	var start := Origin.render_to_base(world.origin)
	var ray := (-world.basis.z).normalized()
	var to_target := Origin.diff64(target, start)
	var along := to_target[0] * ray.x + to_target[1] * ray.y + to_target[2] * ray.z
	var closest := Origin.offset64(start, ray, along)
	return LiveMarkup.distance(closest, target)


func test_the_aim_points_at_a_target_kilometres_from_the_base_point() -> void:
	var target := PackedFloat64Array(_TARGET)
	var aim := LiveMarkup.aim_pose(_rig, target, _AIM_AT)
	assert_vector(aim.origin).is_equal(_AIM_AT)
	assert_float(_miss(aim, target)).is_less(_MM)


func test_the_aim_follows_the_rig_and_the_render_origin() -> void:
	var target := PackedFloat64Array(_TARGET)
	Origin.shift_to(_SHIFT[0] - 2500.0, _SHIFT[1], _SHIFT[2] + 1800.0)
	_rig.place_at(PackedFloat64Array(_STAND), _YAW + 1.1)
	var aim := LiveMarkup.aim_pose(_rig, target, _AIM_AT)
	assert_float(_miss(aim, target)).is_less(_MM)
	# Without the rig's turn the same pose points elsewhere: the check above is not met by any pose.
	var unturned := Transform3D(Basis.looking_at((Origin.local_of(target) - _rig.tracking_to_world() * _AIM_AT).normalized(),
		Vector3.UP), _AIM_AT)
	assert_float(_miss(unturned, target)).is_greater(1.0)

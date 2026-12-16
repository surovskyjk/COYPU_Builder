extends GdUnitTestSuite
## T-233, criterion 5 (Part B): about 15 km from the base point, along a line, with the render origin following the camera. A node placed
## through `Origin` carries vertices within 1 km of `O`; the engine's float32 view transform must place each of them within 0.25 mm of its
## float64 position, and the view-space position must move less than 0.25 mm between consecutive frames once the camera's own motion is
## taken out. The same sweep with `auto_shift` off must fail both bounds, which shows the test is sensitive. No backend, no network.

const _FRAME_S := 1.0 / 60.0
const _SPEED_MPS := 30.0
const _SWEEP_S := 60.0
const _EYE_HEIGHT_M := 20.0
const _NODE_LEAD_M := 500.0
const _POSITION_BOUND_M := 0.00025
## 0.25 mm, not the 0.1 mm of the first draft: a float32 position at the 1024 m shift distance has an ulp of 2^-13 m (about 0.122 mm),
## and the view transform chains two such roundings, so 0.1 mm is below what the contract's shift distance allows (T-233, decided).
const _JITTER_BOUND_M := 0.00025
## The node's anchor, base-relative, about 15 km out along the line (a unit direction of (0.6, 0, -0.8)).
const _NODE_ANCHOR := [9000.3, 12.5, -12000.7]
const _DIRECTION := Vector3(0.6, 0.0, -0.8)

var _world: Node3D


func after() -> void:
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.bind_world(null)
	if _world != null and is_instance_valid(_world):
		_world.free()


func test_following_the_camera_keeps_the_vertices_within_a_quarter_millimetre_and_still_between_frames() -> void:
	var with_follow := _sweep(true)
	print("live jitter, auto_shift on: %d shifts, largest position error %.6f m, largest frame-to-frame jitter %.6f m" % [
		with_follow["shifts"], with_follow["error"], with_follow["jitter"]])
	assert_int(int(with_follow["shifts"])).append_failure_message("the sweep never shifted the origin").is_greater(0)
	assert_float(float(with_follow["error"])).append_failure_message("vertices off their float64 positions").is_less(_POSITION_BOUND_M)
	assert_float(float(with_follow["jitter"])).append_failure_message("vertices jitter between frames").is_less(_JITTER_BOUND_M)


func test_without_the_follow_the_same_sweep_fails_both_bounds() -> void:
	var without := _sweep(false)
	print("live jitter, auto_shift off: largest position error %.6f m, largest frame-to-frame jitter %.6f m" % [
		without["error"], without["jitter"]])
	assert_bool(float(without["error"]) > _POSITION_BOUND_M and float(without["jitter"]) > _JITTER_BOUND_M).append_failure_message(
		"the test cannot tell a steady origin from a following one").is_true()


## Sweeps the camera along the line for `_SWEEP_S` seconds at `_SPEED_MPS`, with the node `_NODE_LEAD_M` ahead of it. Returns the largest
## position error (render view against the float64 truth), the largest change of that error between frames, and the shifts.
func _sweep(follow: bool) -> Dictionary:
	_reset()
	_world = Node3D.new()
	get_tree().root.add_child(_world)
	Origin.bind_world(_world)
	Origin.auto_shift = follow
	var camera := Camera3D.new()
	_world.add_child(camera)
	var node := Node3D.new()
	_world.add_child(node)
	var node_anchor := PackedFloat64Array(_NODE_ANCHOR)
	Origin.place(node, node_anchor)
	var vertices := _vertices()
	var previous: Array = []
	var largest_error := 0.0
	var largest_jitter := 0.0
	var shifts := 0
	var frames := int(_SWEEP_S / _FRAME_S)
	for frame in range(frames):
		var along := float(frame) * _FRAME_S * _SPEED_MPS - _NODE_LEAD_M
		var eye := Origin.offset64(node_anchor, _DIRECTION * along)
		eye = Origin.offset64(eye, Vector3.UP * _EYE_HEIGHT_M)
		camera.position = Origin.local_of(eye)
		if follow and Origin.follow(camera.global_position):
			shifts += 1
			camera.position = Origin.local_of(eye)
		var basis_inverse := camera.global_transform.basis.inverse()
		var errors: Array = []
		for vertex: Vector3 in vertices:
			var truth := Origin.vector_of(Origin.diff64(Origin.offset64(node_anchor, vertex), eye))
			var seen := camera.global_transform.affine_inverse() * (node.global_transform * vertex)
			var error := seen - basis_inverse * truth
			errors.append(error)
			largest_error = maxf(largest_error, error.length())
		if not previous.is_empty():
			for index in vertices.size():
				largest_jitter = maxf(largest_jitter, ((errors[index] as Vector3) - (previous[index] as Vector3)).length())
		previous = errors
	_free_node(node)
	_free_node(camera)
	return {"error": largest_error, "jitter": largest_jitter, "shifts": shifts}


func _reset() -> void:
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.bind_world(null)
	if _world != null and is_instance_valid(_world):
		_world.free()
	_world = null


func _free_node(node: Node) -> void:
	if node.get_parent() != null:
		node.get_parent().remove_child(node)
	node.free()


## Twenty points spread around the node, within a few metres of it, in its own frame.
func _vertices() -> Array[Vector3]:
	var out: Array[Vector3] = []
	for index in 20:
		var angle := TAU * float(index) / 20.0
		out.append(Vector3(cos(angle) * 3.0, sin(angle) * 2.0, sin(angle * 3.0) * 4.0))
	return out

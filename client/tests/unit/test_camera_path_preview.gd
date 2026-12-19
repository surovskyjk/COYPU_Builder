extends GdUnitTestSuite
## The camera path editor's preview (T-235 Part B, criterion 9): the client never evaluates a spline. A stub backend bakes a known table;
## the preview camera stands on the row nearest the playhead, through `Origin.local_of`, within 1e-4 m, with the render origin shifted
## by kilometres. A keyframe taken from a camera reads back the heading, pitch and roll it was made with, and the editor's commands send
## what contract 6 says.

const _EPS_M := 1e-4
const _SHIFT := [3000.0, 120.0, -4000.0]
const _PATH_ID := "path-1"
const _FPS := 30
const _ROWS := 31

var _calls: Array[Dictionary] = []
var _refuse_bake := false
var _used: Array = []  # the cameras the editor handed the view, null for "give the view back"
var _view: Camera3D
var _auto_shift_before := false


func before_test() -> void:
	_calls.clear()
	_used.clear()
	_refuse_bake = false
	_auto_shift_before = Origin.auto_shift
	Origin.auto_shift = false
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_view = auto_free(Camera3D.new())
	add_child(_view)


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.auto_shift = _auto_shift_before


## Row k of the known table: 2 km and more from the base point, turning about the vertical axis.
static func _row_position(k: int) -> Vector3:
	return Vector3(3500.0 + 12.5 * k, 140.0 + 0.25 * k, -4200.0 - 3.0 * k)


static func _row_quaternion(k: int) -> Quaternion:
	return Quaternion(Vector3.UP, 0.05 * k) * Quaternion(Vector3.RIGHT, -0.1)


func _bake_envelope() -> IpcEnvelope:
	var position := PackedFloat64Array()
	var rotation := PackedFloat32Array()
	var fov := PackedFloat32Array()
	for k in _ROWS:
		var p := _row_position(k)
		position.append_array([p.x + 0.123456, p.y, p.z])
		var q := _row_quaternion(k)
		rotation.append_array([q.x, q.y, q.z, q.w])
		fov.append(50.0 + k)
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {"id": _PATH_ID, "revision": 7, "fps": _FPS, "frame_count": _ROWS, "duration_s": 1.0}
	envelope.blobs = {"position": position, "rotation": rotation, "fov_deg": fov}
	return envelope


func _stub(method: String, params: Dictionary, _timeout: float) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	match method:
		"camera_path.list":
			envelope.result = {"paths": [{
				"id": _PATH_ID, "name": "Over the bridge", "kind": "keyframes", "duration_s": 1.0,
				"spec": {"name": "Over the bridge", "kind": "keyframes", "fov_deg": 60.0, "keyframes": [
					{"t": 0.0, "position": [0.0, 0.0, 0.0]}, {"t": 1.0, "position": [10.0, 0.0, 0.0]},
				]},
			}]}
		"camera_path.bake":
			if _refuse_bake:
				envelope.type = "err"
				envelope.error = {"code": "E_NOT_FOUND", "key": "camera_path.missing_source", "args": {"id": _PATH_ID},
						"message": "camera path %s follows an alignment or a run that is gone" % _PATH_ID}
				return envelope
			return _bake_envelope()
		_:
			envelope.result = {"id": _PATH_ID, "revision": 8}
	return envelope


func _editor() -> CameraPathEditor:
	var editor := CameraPathEditor.new()
	editor.set_request_override(Callable(self, "_stub"))
	editor.setup(func() -> Camera3D: return _view, func(camera: Camera3D) -> void: _used.append(camera))
	add_child(editor)
	auto_free(editor)
	return editor


func _assert_on_row(camera: Camera3D, k: int, what: String) -> void:
	var p := _row_position(k)
	var expected := Origin.local_of(PackedFloat64Array([p.x + 0.123456, p.y, p.z]))
	assert_float(camera.global_position.distance_to(expected)).append_failure_message("%s: %s against row %d %s" % [what, camera.global_position, k, expected]) \
			.is_less_equal(_EPS_M)
	var angle := camera.global_transform.basis.get_rotation_quaternion().angle_to(_row_quaternion(k))
	assert_float(angle).append_failure_message("%s: the rotation of row %d" % [what, k]).is_less_equal(1e-5)
	assert_float(camera.fov).append_failure_message(what).is_equal_approx(50.0 + k, 1e-4)


func test_the_preview_poses_its_camera_on_the_baked_rows_through_origin_local_of() -> void:
	var editor := _editor()
	assert_bool(await editor.refresh()).is_true()
	await editor.select(_PATH_ID)
	assert_bool(await editor.start_preview()).is_true()
	var camera := editor.preview_camera()
	assert_object(camera).is_not_null()
	assert_array(_used).is_equal([camera])
	_assert_on_row(camera, 0, "at 0 s")
	# Between rows the preview takes the nearest row and interpolates nothing: 0.51 s is row 15, 0.52 s row 16.
	for case: Array in [[0.51, 15], [0.52, 16], [0.25, 8], [0.999, 30], [5.0, 30]]:
		editor.preview_at(float(case[0]))
		_assert_on_row(camera, int(case[1]), "at %.3f s" % float(case[0]))
	var bake: Dictionary = _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "camera_path.bake")[0]
	assert_dict(bake["params"]).is_equal({"id": _PATH_ID, "fps": CameraPathEditor.PREVIEW_FPS})
	editor.stop_preview()
	assert_bool(editor.is_previewing()).is_false()
	assert_array(_used).is_equal([camera, null])


func test_a_refused_bake_ends_the_preview_and_says_why() -> void:
	var editor := _editor()
	await editor.refresh()
	await editor.select(_PATH_ID)
	_refuse_bake = true
	assert_bool(await editor.start_preview()).is_false()
	assert_bool(editor.is_previewing()).is_false()
	assert_array(_used).is_empty()
	var status := editor.find_child("PathStatus", true, false) as Label
	assert_str(status.text).is_not_empty()


## A camera made with a heading, a pitch and a roll (contract 5: heading clockwise from grid north, a positive roll lowers the right
## side) gives a keyframe with the same three, and its position in (E, N, H) through the render origin.
func test_a_keyframe_from_a_camera_reads_back_its_heading_pitch_roll_and_position() -> void:
	Origin.set_base_point(-733000.0, -1024800.0, 200.0)
	for case: Array in [[30.0, -10.0, 5.0], [200.0, 15.0, -12.0], [359.0, 0.0, 0.0]]:
		var heading := deg_to_rad(float(case[0]))
		var pitch := deg_to_rad(float(case[1]))
		var roll := deg_to_rad(float(case[2]))
		var forward := Vector3(sin(heading) * cos(pitch), cos(heading) * cos(pitch), sin(pitch))  # E, N, H
		var level_right := Vector3(cos(heading), -sin(heading), 0.0)
		var level_up := level_right.cross(forward)
		var right := level_right * cos(roll) - level_up * sin(roll)
		var up := level_up * cos(roll) + level_right * sin(roll)
		var camera: Camera3D = auto_free(Camera3D.new())
		add_child(camera)
		camera.global_transform = Transform3D(Basis(_godot(right), _godot(up), -_godot(forward)), Vector3(10.0, 20.0, -30.0))
		camera.fov = 48.0
		var key := CameraPathEditor.keyframe_of(camera, 2.5)
		assert_float(float(key["heading_deg"])).append_failure_message(str(case)).is_equal_approx(float(case[0]), 1e-3)
		assert_float(float(key["pitch_deg"])).append_failure_message(str(case)).is_equal_approx(float(case[1]), 1e-3)
		assert_float(float(key["roll_deg"])).append_failure_message(str(case)).is_equal_approx(float(case[2]), 1e-3)
		assert_float(float(key["fov_deg"])).is_equal_approx(48.0, 1e-6)
		assert_float(float(key["t"])).is_equal(2.5)
		var enh := Origin.from_render(Vector3(10.0, 20.0, -30.0))
		for axis in 3:
			assert_float(float(key["position"][axis])).is_equal_approx(enh[axis], 1e-6)
	Origin.clear_base_point()


static func _godot(enh: Vector3) -> Vector3:
	return Vector3(enh.x, enh.z, -enh.y)


func test_add_keyframe_sends_the_path_with_a_keyframe_from_the_view_after_the_last() -> void:
	var editor := _editor()
	await editor.refresh()
	await editor.select(_PATH_ID)
	_view.global_position = Vector3(1.0, 2.0, 3.0)
	assert_bool(await editor.add_keyframe_from_view()).is_true()
	var sets := _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "camera_path.set")
	assert_int(sets.size()).is_equal(1)
	var params: Dictionary = sets[0]["params"]
	assert_str(String(params["id"])).is_equal(_PATH_ID)
	var keys: Array = params["spec"]["keyframes"]
	assert_int(keys.size()).is_equal(3)
	assert_float(float(keys[2]["t"])).is_equal(1.0 + CameraPathEditor.KEYFRAME_STEP_S)
	assert_bool(params["spec"].has("duration_s")).is_false()


func test_a_new_fly_through_is_two_keyframes_at_the_view_and_delete_sends_its_id() -> void:
	var editor := _editor()
	await editor.refresh()
	assert_str(await editor.create_from_view()).is_equal(_PATH_ID)
	var create: Dictionary = _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "camera_path.create")[0]
	var spec: Dictionary = create["params"]["spec"]
	assert_str(String(spec["kind"])).is_equal("keyframes")
	assert_int((spec["keyframes"] as Array).size()).is_equal(2)
	assert_float(float(spec["keyframes"][1]["t"])).is_equal(CameraPathEditor.KEYFRAME_STEP_S)
	assert_str(String(spec["name"])).is_equal(tr("Fly-through"))
	assert_bool(await editor.delete_selected()).is_true()
	var deleted: Dictionary = _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "camera_path.delete")[0]
	assert_dict(deleted["params"]).is_equal({"id": _PATH_ID})

extends GdUnitTestSuite
## The gizmo of a placed object (T-193, contract item 5; acceptance criteria 6 and 9). An object on a track has station, offset and
## height handles; one in the world has plane and yaw handles. A drag previews `object.preview` with what the handle keeps, and the
## release commits one `object.move` with the placement the last reply drew. The fake backend snaps the pointer's east to the station
## (to 0.1 m) and keeps what the request asks it to keep.

const REF := "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1"

var _calls: Array = []
var _viewport: SubViewport
var _camera: Camera3D
var _had_base := false
var _saved_base := Vector3.ZERO


func before_test() -> void:
	# The fake backend reads the pointer's plan coordinates as stations: the base point is the origin for every test, whatever an
	# earlier suite left, and after_test puts the earlier one back.
	_had_base = Origin.has_base_point()
	_saved_base = Origin.base_point()
	Origin.set_base_point(0.0, 0.0, 0.0)
	_calls.clear()
	_viewport = auto_free(SubViewport.new())
	_viewport.size = Vector2i(800, 600)
	add_child(_viewport)
	_camera = Camera3D.new()
	_viewport.add_child(_camera)
	_camera.look_at_from_position(Vector3(20.0, 30.0, 40.0), Vector3(20.0, 0.0, 0.0))



func after_test() -> void:
	if _had_base:
		Origin.set_base_point(_saved_base.x, _saved_base.y, _saved_base.z)
	else:
		Origin.clear_base_point()


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().create_timer(0.02).timeout
	if method == "object.move":
		return _reply({"ids": params["ids"], "revision": 5})
	var pointer: Dictionary = params["pointer"]
	var placement: Dictionary
	if bool(params["snap"]["track"]):
		var s := snappedf(float(pointer["e"]), 0.1)
		placement = {
			"kind": "lrs", "alignment_id": "track-1",
			"s": float(params["keep_s"]) if params.has("keep_s") else s,
			"y": float(params["keep_y"]) if params.has("keep_y") else snappedf(float(pointer["n"]) * 0.5, 0.1),
			"z": float(params["keep_z"]) if params.has("keep_z") else 0.0,
			"heading_offset": float(params.get("heading", 0.0)),
		}
	else:
		placement = {"kind": "world", "e": snappedf(float(pointer["e"]), 0.1), "n": snappedf(float(pointer["n"]), 0.1),
			"h": float(pointer["h"]), "yaw": snappedf(float(params.get("heading", 0.0)), 0.001)}
	return _reply({"seq": int(params["seq"]), "placement": placement, "snap_kind": "track", "mesh_keys": ["k1"]},
		{"transforms": PackedFloat32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0])})


func _gizmo(object: Dictionary, frame: Transform3D, camera: Camera3D = null) -> ObjectGizmo:
	var gizmo := ObjectGizmo.new(Callable(self, "_fake"))
	_viewport.add_child(gizmo)
	var used := camera if camera != null else _camera
	gizmo.set_camera_source(func() -> Camera3D: return used)
	gizmo.bind(object, frame)
	return gizmo


func _lrs_object() -> Dictionary:
	return {"id": "mast-1", "ref": REF, "parameters": {"height": 8.0},
		"placement": {"kind": "lrs", "alignment_id": "track-1", "s": 20.0, "y": 2.5, "z": 0.3, "heading_offset": 0.1}}


func _world_object() -> Dictionary:
	return {"id": "bench-1", "ref": REF, "parameters": {},
		"placement": {"kind": "world", "e": 20.0, "n": 0.0, "h": 0.0, "yaw": 0.5}}


func _screen(at: Vector3, camera: Camera3D = null) -> Vector2:
	return (camera if camera != null else _camera).unproject_position(at)


func _wait(seconds: float = 0.1) -> void:
	await get_tree().create_timer(seconds).timeout


func _calls_of(method: String) -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == method)


func _drag(gizmo: ObjectGizmo, handle: StringName, from: Vector3, to: Vector3, camera: Camera3D = null) -> IpcEnvelope:
	assert_bool(gizmo.begin_drag(handle, _screen(from, camera))).is_true()
	gizmo.drag_to(_screen(to, camera))
	await _wait()
	return await gizmo.release()


func test_an_object_on_a_track_has_station_offset_and_height_handles() -> void:
	var gizmo := _gizmo(_lrs_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)))
	assert_array(gizmo.handle_names()).contains_exactly([ObjectGizmo.STATION, ObjectGizmo.OFFSET, ObjectGizmo.HEIGHT])
	var world := _gizmo(_world_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)))
	assert_array(world.handle_names()).contains_exactly([ObjectGizmo.PLANE, ObjectGizmo.YAW])
	assert_str(String(gizmo.pick(_screen(gizmo.handle_position(ObjectGizmo.HEIGHT))))).is_equal("height")


## Mutant "the gizmo's station drag changing the offset": without keep_y the reply's offset follows the pointer, and this fails.
func test_the_station_handle_moves_the_station_and_keeps_the_offset() -> void:
	var gizmo := _gizmo(_lrs_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)))
	var envelope := await _drag(gizmo, ObjectGizmo.STATION, Vector3(20.0, 0.0, 0.0), Vector3(26.0, 0.0, 3.0))
	assert_str(envelope.type).is_equal("res")
	var preview: Dictionary = _calls_of("object.preview")[-1]["params"]
	assert_float(float(preview["keep_y"])).is_equal(2.5)
	assert_float(float(preview["keep_z"])).is_equal(0.3)
	assert_bool(preview.has("keep_s")).is_false()
	assert_float(float(preview["heading"])).is_equal(0.1)
	var moves := _calls_of("object.move")
	assert_int(moves.size()).is_equal(1)
	var moved: Dictionary = moves[0]["params"]["placement"]
	assert_float(float(moved["s"])).is_equal_approx(26.0, 0.11)
	assert_float(float(moved["y"])).is_equal(2.5)
	assert_float(float(moved["z"])).is_equal(0.3)
	assert_array(moves[0]["params"]["ids"]).is_equal(["mast-1"])


## T-274: an object picked up from the radial menu goes along its track and across it at once, and keeps its height.
func test_an_object_picked_up_moves_its_station_and_offset_and_keeps_its_height() -> void:
	var gizmo := _gizmo(_lrs_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)))
	await _drag(gizmo, ObjectGizmo.MOVE, Vector3(20.0, 0.0, 0.0), Vector3(26.0, 0.0, -6.0))
	var preview: Dictionary = _calls_of("object.preview")[-1]["params"]
	assert_bool(preview.has("keep_s") or preview.has("keep_y")).is_false()
	var moved: Dictionary = _calls_of("object.move")[0]["params"]["placement"]
	assert_float(float(moved["s"])).is_equal_approx(26.0, 0.11)
	assert_float(float(moved["y"])).is_equal_approx(3.0, 0.11)
	assert_float(float(moved["z"])).is_equal(0.3)
	var world := _gizmo(_world_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)))
	assert_bool(world.begin_drag(ObjectGizmo.MOVE, _screen(Vector3(20.0, 0.0, 0.0)))).is_false()


func test_the_offset_handle_keeps_the_station() -> void:
	var gizmo := _gizmo(_lrs_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)))
	await _drag(gizmo, ObjectGizmo.OFFSET, Vector3(20.0, 0.0, 0.0), Vector3(22.0, 0.0, -6.0))
	var preview: Dictionary = _calls_of("object.preview")[-1]["params"]
	assert_float(float(preview["keep_s"])).is_equal(20.0)
	assert_bool(preview.has("keep_y")).is_false()
	var moved: Dictionary = _calls_of("object.move")[0]["params"]["placement"]
	assert_float(float(moved["s"])).is_equal(20.0)
	assert_float(float(moved["y"])).is_equal_approx(3.0, 0.11)


func test_the_height_handle_keeps_the_station_and_the_offset() -> void:
	var gizmo := _gizmo(_lrs_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)))
	await _drag(gizmo, ObjectGizmo.HEIGHT, Vector3(20.0, 1.0, 0.0), Vector3(20.0, 2.5, 0.0))
	var preview: Dictionary = _calls_of("object.preview")[-1]["params"]
	assert_float(float(preview["keep_s"])).is_equal(20.0)
	assert_float(float(preview["keep_y"])).is_equal(2.5)
	assert_float(float(preview["keep_z"])).is_equal_approx(1.8, 1e-3)


func test_the_plane_handle_moves_a_world_object_and_keeps_its_yaw() -> void:
	var gizmo := _gizmo(_world_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)))
	await _drag(gizmo, ObjectGizmo.PLANE, Vector3(20.0, 0.0, 0.0), Vector3(24.0, 0.0, -3.0))
	var preview: Dictionary = _calls_of("object.preview")[-1]["params"]
	assert_bool(bool(preview["snap"]["track"])).is_false()
	assert_str(String(preview["snap"]["height_ref"])).is_equal("absolute")
	assert_float(float(preview["heading"])).is_equal(0.5)
	var moved: Dictionary = _calls_of("object.move")[0]["params"]["placement"]
	assert_float(float(moved["e"])).is_equal_approx(24.0, 0.11)
	assert_float(float(moved["n"])).is_equal_approx(3.0, 0.11)


func test_the_yaw_handle_turns_about_the_object() -> void:
	var gizmo := _gizmo(_world_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)))
	# From east of the object to north of it: a quarter turn counter-clockwise.
	await _drag(gizmo, ObjectGizmo.YAW, Vector3(25.0, 0.0, 0.0), Vector3(20.0, 0.0, -5.0))
	var preview: Dictionary = _calls_of("object.preview")[-1]["params"]
	assert_float(float(preview["heading"])).is_equal_approx(0.5 + PI / 2.0, 1e-3)
	assert_float(float(preview["pointer"]["e"])).is_equal(20.0)


func test_esc_ends_a_drag_without_a_command() -> void:
	var gizmo := _gizmo(_lrs_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)))
	gizmo.begin_drag(ObjectGizmo.STATION, _screen(Vector3(20.0, 0.0, 0.0)))
	gizmo.drag_to(_screen(Vector3(24.0, 0.0, 0.0)))
	gizmo.cancel()
	await _wait()
	assert_object(await gizmo.release()).is_null()
	assert_int(_calls_of("object.move").size()).is_equal(0)
	assert_bool(gizmo.is_dragging()).is_false()


## Criterion 6: the same drag in the plan view (an orthographic camera looking down) sends the same commands as in the 3D view.
func test_the_plan_view_sends_what_the_3d_view_sends() -> void:
	var plan := Camera3D.new()
	plan.projection = Camera3D.PROJECTION_ORTHOGONAL
	plan.size = 80.0
	_viewport.add_child(plan)
	plan.look_at_from_position(Vector3(20.0, 200.0, 0.0), Vector3(20.0, 0.0, 0.0), Vector3.FORWARD)
	var sent: Array = []
	for camera: Camera3D in [_camera, plan]:
		_calls.clear()
		var gizmo := _gizmo(_lrs_object(), Transform3D(Basis.IDENTITY, Vector3(20.0, 0.0, 0.0)), camera)
		await _drag(gizmo, ObjectGizmo.STATION, Vector3(20.0, 0.0, 0.0), Vector3(31.0, 0.0, 2.0), camera)
		await _drag(gizmo, ObjectGizmo.OFFSET, Vector3(20.0, 0.0, 0.0), Vector3(20.0, 0.0, -4.0), camera)
		sent.append(_calls_of("object.move").map(func(call: Dictionary) -> Dictionary: return call["params"]))
		gizmo.queue_free()
	assert_int((sent[0] as Array).size()).is_equal(2)
	assert_array(sent[1]).is_equal(sent[0])


func test_the_plane_handle_after_a_shift_of_the_render_origin_moves_the_object_to_the_same_place() -> void:
	# The object is at base (20, 0, 0). With O = (400, 0, 0) its render point is (-380, 0, 0) and the view is set from there (T-233).
	Origin.shift_to(400.0, 0.0, 0.0)
	_camera.look_at_from_position(Vector3(-380.0, 30.0, 40.0), Vector3(-380.0, 0.0, 0.0))
	var gizmo := ObjectGizmo.new(Callable(self, "_fake"))
	_viewport.add_child(gizmo)
	gizmo.set_camera_source(func() -> Camera3D: return _camera)
	gizmo.bind(_world_object(), Transform3D(Basis.IDENTITY, Vector3(-380.0, 0.0, 0.0)), PackedFloat64Array([20.0, 0.0, 0.0]))
	await _drag(gizmo, ObjectGizmo.PLANE, Vector3(-380.0, 0.0, 0.0), Vector3(-376.0, 0.0, -3.0), _camera)
	var moved: Dictionary = _calls_of("object.move")[0]["params"]["placement"]
	assert_float(float(moved["e"])).is_equal_approx(24.0, 0.11)
	assert_float(float(moved["n"])).is_equal_approx(3.0, 0.11)
	Origin.shift_to(0.0, 0.0, 0.0)

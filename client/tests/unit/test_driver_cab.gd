extends GdUnitTestSuite
## The driver's cab, the cars' insides and the view in front of the train (T-327, acceptance 1, 3 and 4), on the made-up line of [CabLine] without a backend.

const _CATALOGUE := "../shared/catalogue/vehicles"
const _CAB_TRIANGLES := 60000
const _CAB_CALLS := 25
const _INSIDE_TRIANGLES := 90000
const _INSIDE_CALLS := 2
const _DT := 1.0 / 60.0

var _view: SubViewport
var _world: Node3D
var _train: TrainsetNode
var _playback: PlaybackController
var _cameras: CameraManager
var _ride: CabRide
var _line := CabLine.line()
var _by_mouse := true
var _eye: Camera3D
var _asked: Array[String] = []
var _line_kmh: Variant = null


func before_test() -> void:
	_by_mouse = true
	_eye = null
	_asked.clear()
	_line_kmh = null


func after_test() -> void:
	if is_instance_valid(_playback):
		_playback.unbind()
	Session._trainsets.clear()
	Session._runs.clear()
	VehicleMaterials.set_evening(0.0, null)
	Origin.shift_to(0.0, 0.0, 0.0)


static func _files() -> PackedStringArray:
	var out := PackedStringArray()
	for file in DirAccess.get_files_at(_CATALOGUE):
		if file.ends_with(".json"):
			out.append(file.get_basename())
	return out


func _speeds(method: String, _params: Dictionary) -> IpcEnvelope:
	_asked.append(method)
	if method == PermittedSpeeds.SPEEDS_METHOD:
		return CabLine.speeds_reply()
	var design := IpcEnvelope.new()
	design.type = "res"
	design.result = {"line_speed_kmh": _line_kmh}
	return design


## The train of the catalogue's `file` on the line, with the cameras and the ride as the app has them.
func _board(file: String, t := 118.0) -> void:
	_board_set(CabLine.trainset(file, _CATALOGUE), t)


## The same for the set `dto`.
func _board_set(dto: Dictionary, t := 118.0) -> void:
	var file := String(dto["trainset_id"])
	_view = auto_free(SubViewport.new())
	_view.size = Vector2i(1280, 800)
	add_child(_view)
	_world = Node3D.new()
	_view.add_child(_world)
	Session._trainsets[file] = dto
	Session._runs.assign([{"run_id": "made-up-run", "alignment_id": "made-up-line", "tier": "I130", "stale": false}])
	_train = TrainsetNode.build(dto)
	_world.add_child(_train)
	_playback = PlaybackController.new()
	_world.add_child(_playback)
	_playback.bind(_line, CabLine.run(), _train, TimelineState.new())
	_playback.seek(t)
	_cameras = CameraManager.new()
	_cameras.follow_enabled = false
	_world.add_child(_cameras)
	_cameras.bind_subject(_train, _playback)
	_ride = CabRide.new()
	_world.add_child(_ride)
	_ride.setup(func() -> Camera3D: return _eye if _eye != null else _cameras.active_camera(), func() -> bool: return _eye == null and _cameras.mode() == CameraManager.Mode.CAB,
		func() -> bool: return _by_mouse, _speeds)
	_ride.bind(_train, _playback, _line)


func _enter_cab(file := "emu_generic") -> CabInterior:
	_board(file)
	_cameras.set_mode(CameraManager.Mode.CAB)
	_cameras._process(_DT)
	_ride.advance(_DT)
	return _ride.cab()


func _triangles(mesh: Mesh) -> int:
	return int(mesh.get_faces().size() / 3.0) if mesh != null else 0


## Acceptance 1: in every set of the catalogue that leads with a cab, the eye is inside the shell and over the desk, and from it the track 15 m ahead is
## seen through glass: the ray meets neither the car's walls nor the cab's fittings.
func test_every_cab_of_the_catalogue_lets_its_driver_see_the_track() -> void:
	var with_cab := 0
	for file in _files():
		var dto := CabLine.trainset(file, _CATALOGUE)
		var train: TrainsetNode = auto_free(TrainsetNode.build(dto))
		var spec := train.car(0).spec()
		var layout := CabLayout.of(spec)
		if layout == null:
			continue
		with_cab += 1
		var eye := layout.eye
		assert_vector(CabCamera.eye_offset(spec)).is_equal(eye)
		assert_float(absf(eye.x)).append_failure_message(file).is_less(layout.half_at(-eye.z, eye.y))
		assert_float(-eye.z).append_failure_message(file).is_less(layout.glass_f(eye.x, eye.y) - 0.5)
		assert_float(eye.y).append_failure_message(file).is_between(layout.sill_y + 0.3, layout.head_y)
		assert_float(eye.y - layout.desk_y).append_failure_message(file).is_between(0.4, 0.8)
		var kit := CabKit.of(spec)
		var track := Vector3(0.0, 0.0, -(float(spec["length_m"]) * 0.5 + 15.0))
		for part: ArrayMesh in [_opaque(kit.inside()), kit.fittings().mesh]:
			assert_object(_first_hit(part, eye, track)).append_failure_message("%s: something stands before the track" % file).is_null()
		# Past the pillar there is a side window to look out of.
		assert_int(kit.fittings().keys.size()).is_equal(CabSwitches.IDS.size())
	assert_int(with_cab).is_greater_equal(8)


## The first surface of a car's near body: all but its glass.
func _opaque(mesh: ArrayMesh) -> ArrayMesh:
	var out := ArrayMesh.new()
	out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, mesh.surface_get_arrays(0))
	return out


## Where the segment from `a` to `b` first meets a face of `mesh` that looks to `a`, or null.
func _first_hit(mesh: ArrayMesh, a: Vector3, b: Vector3) -> Variant:
	var faces := mesh.get_faces()
	for i in range(0, faces.size(), 3):
		var at: Variant = Geometry3D.segment_intersects_triangle(a, b, faces[i], faces[i + 1], faces[i + 2])
		if at != null and (faces[i + 2] - faces[i]).cross(faces[i + 1] - faces[i]).dot(a - b) > 0.0:
			return at
	return null


func test_the_cab_and_the_insides_keep_their_budgets() -> void:
	for file in _files():
		var train: TrainsetNode = auto_free(TrainsetNode.build(CabLine.trainset(file, _CATALOGUE)))
		for i in mini(train.car_count(), 2):
			var kit := CabKit.of(train.car(i).spec())
			if kit == null:
				continue
			var inside := kit.inside()
			assert_int(_triangles(inside)).append_failure_message("%s car %d" % [file, i]).is_less_equal(_INSIDE_TRIANGLES)
			assert_int(inside.get_surface_count()).is_less_equal(_INSIDE_CALLS)
			if kit.fittings() == null:
				continue
			var cab: CabInterior = auto_free(CabInterior.new())
			cab.setup(kit.fittings(), 10.0)
			var calls := 0
			var triangles := 0
			for piece in cab.pieces():
				calls += piece.mesh.get_surface_count()
				triangles += _triangles(piece.mesh)
			assert_int(calls).append_failure_message(file).is_less_equal(_CAB_CALLS)
			assert_int(triangles).append_failure_message(file).is_less_equal(_CAB_TRIANGLES)


## Only the car the camera is in and its neighbours show their inside; from outside nothing of it is there.
func test_the_inside_is_drawn_only_round_the_camera() -> void:
	_board("emu_generic")
	_ride.advance(_DT)
	for i in _train.car_count():
		assert_bool(_train.car(i).is_inside_shown()).is_false()
		assert_object(_train.car(i).inside()).is_null()
	_cameras.set_mode(CameraManager.Mode.CAB)
	_cameras._process(_DT)
	_ride.advance(_DT)
	for i in _train.car_count():
		var car := _train.car(i)
		assert_bool(car.is_inside_shown()).append_failure_message("car %d" % i).is_equal(i <= 1)
		assert_bool(car.body().visible).is_equal(i > 1)
	assert_int(_ride.cab().pieces()[0].layers & _cameras.active_camera().cull_mask).is_not_equal(0)
	_cameras.set_mode(CameraManager.Mode.ORBIT)
	_ride.advance(_DT)
	for i in _train.car_count():
		assert_bool(_train.car(i).is_inside_shown()).is_false()
		assert_bool(_train.car(i).body().visible).is_true()
		assert_int(_train.car(i).body().layers).is_equal(Car.BODY_LAYER)


func test_a_camera_in_the_saloon_shows_that_car() -> void:
	_board("emu_generic")
	_eye = Camera3D.new()
	_world.add_child(_eye)
	_eye.global_position = _train.car(1).body().global_transform * Vector3(0, 2.2, 3.0)
	_ride.advance(_DT)
	assert_bool(_train.car(1).is_inside_shown()).is_true()
	assert_float(_train.car(1).inside().transform.origin.distance_to(_train.car(1).body().transform.origin)).is_less(1e-6)
	_eye.global_position += Vector3(0, 30.0, 0)
	_ride.advance(_DT)
	assert_bool(_train.car(1).is_inside_shown()).is_false()


# --- the switches ------------------------------------------------------------------------------------------------------


func _mouse_at(id: StringName, press: bool) -> void:
	var lead := _ride.cab()
	var at := _cameras.active_camera().unproject_position(lead.global_transform * lead.model().keys[id].origin)
	var event: InputEventMouse = InputEventMouseButton.new() if press else InputEventMouseMotion.new()
	event.position = at
	if press:
		(event as InputEventMouseButton).button_index = MOUSE_BUTTON_LEFT
		(event as InputEventMouseButton).pressed = true
	_ride._input(event)


## Acceptance 3: every key pressed by a mouse click goes on by one position, is marked under the pointer with its name, and has its effect.
func test_the_mouse_presses_every_switch_and_each_has_its_effect() -> void:
	var lead := _enter_cab()
	for id in CabSwitches.IDS:
		var before := _ride.switches.position(id)
		_mouse_at(id, false)
		assert_str(String(_ride.pointed())).is_equal(String(id))
		_mouse_at(id, true)
		assert_int(_ride.switches.position(id)).append_failure_message(String(id)).is_equal((before + 1) % int(CabSwitches.POSITIONS[id]))
	for i in 90:
		_ride.advance(_DT)
	var desk := CabMaterials.surface()
	assert_float(_train.car(0).lamp_level()).is_equal(CabRide.FULL_BEAM)
	assert_float(desk.get_shader_parameter("cab_light")).is_equal(1.0)
	assert_float(desk.get_shader_parameter("brightness")).is_equal(_ride.switches.brightness())
	assert_float(lead.blind_shown()).is_equal_approx(_ride.switches.blind_down(), 0.01)
	var stroke := lead.wiper_stroke()
	_ride.advance(_DT)
	assert_float(lead.wiper_stroke()).is_not_equal(stroke)
	# Off again, the wipers finish their stroke and rest.
	_ride.switches.set_position(CabSwitches.WIPERS, 0)
	for i in 300:
		_ride.advance(_DT)
	assert_float(lead.wiper_stroke()).is_equal(0.0)


## The head lamps' three positions light the track in the evening: off, dimmed as they burn by themselves, and brighter.
func test_the_headlight_switch_changes_the_light_on_the_track() -> void:
	_enter_cab()
	VehicleMaterials.set_evening(1.0, get_tree())
	var lead := _train.car(0)
	var dimmed := lead.lamp().light_energy
	_ride.switches.set_position(CabSwitches.HEADLIGHTS, CabSwitches.Lights.FULL)
	assert_float(lead.lamp().light_energy).is_greater(dimmed * 1.3)
	_ride.switches.set_position(CabSwitches.HEADLIGHTS, CabSwitches.Lights.OFF)
	assert_bool(lead.lamp().visible).is_false()
	# Another train comes with the switches as they stand.
	_ride.bind(_train, _playback, _line)
	assert_bool(lead.lamp().visible).is_false()


## A click beside the keys is the camera's, and in VR the mouse does nothing here.
func test_the_mouse_works_only_the_keys_and_only_on_the_desktop() -> void:
	var lead := _enter_cab()
	var hud := lead.global_transform * (lead.model().display_at.origin)
	assert_bool(_ride.press(_cameras.active_camera().global_position, hud - _cameras.active_camera().global_position)).is_false()
	_by_mouse = false
	_mouse_at(CabSwitches.CAB_LIGHT, true)
	assert_int(_ride.switches.position(CabSwitches.CAB_LIGHT)).is_equal(0)


func test_the_levers_follow_the_run_and_the_speeds_are_read_once_for_a_run() -> void:
	var lead := _enter_cab()
	await get_tree().process_frame
	for i in 120:
		_ride.advance(_DT)
	assert_array(_asked).is_equal(["speeds.get", "design.get"])
	var read := _ride.readings()
	assert_float(read["speed_ms"]).is_equal_approx(_playback.current_speed(), 1e-4)
	assert_str(read["tier"]).is_equal("I130")
	assert_float(lead.lever_value()).is_equal_approx(CabReadings.lever(read), 0.02)
	assert_int(_ride.switches.position(CabSwitches.HEADLIGHTS)).is_equal(CabSwitches.Lights.DIMMED)


## The desk and the figures of the map name one permitted speed: the run's, and never above the design's line speed.
func test_the_permitted_speed_is_never_above_the_line_speed() -> void:
	_enter_cab()
	await get_tree().process_frame
	_ride.advance(1.0)
	var free := float(_ride.readings()["permitted_ms"])
	_line_kmh = floorf(free * CabReadings.KMH) - 20.0
	_ride.speeds().forget()  # as a change of the design has it
	_ride.bind(_train, _playback, _line)
	await get_tree().process_frame
	_ride.advance(1.0)
	assert_float(_ride.readings()["permitted_ms"]).is_equal_approx(float(_line_kmh) / CabReadings.KMH, 1e-6)
	for change: Dictionary in _ride.readings()["speeds"]:
		assert_float(change["ms"]).is_less_equal(float(_line_kmh) / CabReadings.KMH + 1e-6)


# --- the views -----------------------------------------------------------------------------------------------------------


## Acceptance 4, on the PC: in every set nothing of the train is in the view from in front of it.
func test_nothing_of_the_train_is_in_the_view_from_in_front() -> void:
	for file in _files():
		_board(file)
		_cameras.set_mode(CameraManager.Mode.FRONT)
		_cameras._process(_DT)
		_ride.advance(_DT)
		var camera := _cameras.active_camera()
		assert_object(camera).is_same(_cameras.camera_for(CameraManager.Mode.FRONT))
		var into := camera.global_transform.affine_inverse()
		for i in _train.car_count():
			var car := _train.car(i)
			for node: MeshInstance3D in [car.body(), car.levels()[0], car.levels()[1], car.levels()[2]]:
				var box: AABB = into * node.global_transform * node.mesh.get_aabb()
				# Everything lies behind the camera, whose view opens along −Z.
				assert_float(box.position.z).append_failure_message("%s car %d %s" % [file, i, node.name]).is_greater(0.0)
		_playback.unbind()


## Dragging looks round, within limits, and F looks ahead again.
func test_a_drag_looks_round_and_the_follow_key_looks_ahead_again() -> void:
	_board("emu_generic")
	for mode: CameraManager.Mode in [CameraManager.Mode.CAB, CameraManager.Mode.FRONT]:
		_cameras.set_mode(mode)
		_cameras._process(_DT)
		var rest := _cameras.active_camera().rotation
		var grab := InputEventAction.new()
		grab.action = "camera_orbit_rotate"
		grab.pressed = true
		_cameras.forward_input(grab)
		var drag := InputEventMouseMotion.new()
		drag.relative = Vector2(200, 0)
		_cameras.forward_input(drag)
		assert_float(_cameras.active_camera().rotation.y).is_greater(0.3)
		drag.relative = Vector2(90000, 0)
		_cameras.forward_input(drag)
		assert_float(_cameras.active_camera().rotation.y).is_less_equal(RideCamera.YAW_LIMIT + 1e-6)
		var ahead := InputEventAction.new()
		ahead.action = "camera_follow_train"
		ahead.pressed = true
		_cameras.forward_input(ahead)
		assert_vector(_cameras.active_camera().rotation).is_equal_approx(rest, Vector3.ONE * 1e-6)


func test_the_key_4_is_the_view_from_in_front() -> void:
	_board("emu_generic")
	var key := InputEventKey.new()
	key.keycode = KEY_4
	key.pressed = true
	_cameras.forward_input(key)
	assert_int(_cameras.mode()).is_equal(CameraManager.Mode.FRONT)


## The desk's sheet is drawn at most five times a second, and not at all when nobody is in the cab.
func test_the_sheet_is_drawn_seldom_and_only_for_the_cab() -> void:
	_enter_cab()
	var sheet := _ride.sheet()
	assert_int(_ride._view.render_target_update_mode).is_equal(SubViewport.UPDATE_ONCE)
	assert_object(sheet).is_not_null()
	var drawn := 0
	for i in 120:
		_ride._view.render_target_update_mode = SubViewport.UPDATE_DISABLED
		_ride.advance(_DT)
		drawn += int(_ride._view.render_target_update_mode == SubViewport.UPDATE_ONCE)
	assert_int(drawn).is_between(8, 10)
	_cameras.set_mode(CameraManager.Mode.ORBIT)
	_ride.advance(_DT)
	assert_int(_ride._view.render_target_update_mode).is_equal(SubViewport.UPDATE_DISABLED)


func test_the_sheets_cells_do_not_overlap() -> void:
	var cells: Array[Rect2] = [CabSheet.DRIVER, CabSheet.SIDE, CabSheet.GAUGES[0], CabSheet.GAUGES[1], CabSheet.RADIO]
	for i in CabSwitches.IDS.size():
		cells.append(CabSheet.key(i))
	var all := Rect2(Vector2.ZERO, CabSheet.SIZE)
	for i in cells.size():
		assert_bool(all.encloses(cells[i])).append_failure_message("cell %d" % i).is_true()
		for j in i:
			assert_bool(cells[i].intersects(cells[j])).append_failure_message("cells %d and %d" % [i, j]).is_false()


## A train's insides are built one part a frame after it came, so entering the cab finds them ready and halts nothing.
func test_the_insides_are_ready_before_the_cab_is_entered() -> void:
	CabKit.forget_all()
	_board("emu_generic")
	for i in 12:
		_ride.advance(_DT)
	var kit := CabKit.of(_train.car(0).spec())
	assert_object(kit._inside).is_not_null()
	assert_object(kit._fittings).is_not_null()
	assert_object(kit._solid).is_not_null()
	assert_object(CabKit.of(_train.car(1).spec())._inside).is_not_null()
	assert_array(_ride._to_build).is_empty()
	assert_object(_train.car(0).cab()).is_null()


## The driver's display is seen whole from the driver's eye, its lowest line, which calls it an illustration, included: no fitting, and in a road
## vehicle not the wheel, whichever way it is turned, stands before it.
func test_nothing_stands_before_the_drivers_display() -> void:
	for file in _files():
		var train: TrainsetNode = auto_free(TrainsetNode.build(CabLine.trainset(file, _CATALOGUE)))
		var layout := CabLayout.of(train.car(0).spec())
		if layout == null:
			continue
		var model := CabKit.of(train.car(0).spec()).fittings()
		var size := CabModel.DISPLAY_SIZE * model.display_scale
		for x: float in [-0.48, 0.0, 0.48]:
			for y: float in [-0.48, 0.0, 0.48]:
				var at := model.display_at * Vector3(x * size.x, y * size.y, 0.002)
				assert_object(_first_hit(model.mesh, layout.eye, at)).append_failure_message("%s: a fitting at %.2f, %.2f" % [file, x, y]).is_null()
				if model.wheel == null:
					continue
				for turn in 12:
					var into := (model.wheel_at * Transform3D(Basis(Vector3.BACK, TAU * turn / 12.0), Vector3.ZERO)).affine_inverse()
					assert_object(_first_hit(model.wheel, into * layout.eye, into * at)).append_failure_message("%s: the wheel at %.2f, %.2f" % [file, x, y]).is_null()


## The wipers rest pointing away from each other, low on the glass, and never touch on their way. Read from the pieces that are drawn.
func test_the_wipers_sweep_the_glass_and_never_cross() -> void:
	var lead := _enter_cab()
	var arms: Array[MeshInstance3D] = []
	for piece in lead.pieces():
		if String(piece.name).begins_with("Wiper"):
			arms.append(piece)
	assert_int(arms.size()).is_equal(2)
	var long := arms[0].mesh.get_aabb().end.y
	var rest := [arms[0].transform, arms[1].transform]
	assert_float((arms[0].transform * Vector3(0, long, 0)).x).is_less(arms[0].transform.origin.x - long * 0.8)
	assert_float((arms[1].transform * Vector3(0, long, 0)).x).is_greater(arms[1].transform.origin.x + long * 0.8)
	_ride.switches.set_position(CabSwitches.WIPERS, 2)
	var highest := 0.0
	for i in 120:
		_ride.advance(_DT)
		var left := arms[0].transform * Vector3(0, long, 0)
		var right := arms[1].transform * Vector3(0, long, 0)
		assert_float(right.x - left.x).append_failure_message("frame %d" % i).is_greater(0.03)
		highest = maxf(highest, left.y)
	assert_float(highest).is_greater((rest[0] * Vector3(0, long, 0)).y + long * 0.5)


## The blind that is drawn comes down, and the light in the cab is on the car's own lining too, which stays dark in the evening without it.
func test_the_blind_and_the_cab_light_are_seen() -> void:
	var lead := _enter_cab()
	var blind: MeshInstance3D = lead.get_node("SunBlind")
	assert_bool(blind.visible).is_false()
	_ride.switches.set_position(CabSwitches.SUN_BLIND, 2)
	for i in 120:
		_ride.advance(_DT)
	assert_bool(blind.visible).is_true()
	assert_float(blind.get_instance_shader_parameter(&"down")).is_equal_approx(_ride.switches.blind_down(), 0.01)
	var inside := _train.car(0).inside()
	assert_float(inside.get_instance_shader_parameter(&"cab_light")).is_equal(0.0)
	assert_float(inside.get_instance_shader_parameter(&"cab_from")).is_equal_approx(CabLayout.of(_train.car(0).spec()).wall_f, 1e-6)
	_ride.switches.set_position(CabSwitches.CAB_LIGHT, 1)
	assert_float(inside.get_instance_shader_parameter(&"cab_light")).is_equal(1.0)


## A key's name stays over the key while the train runs on under a pointer that rests.
## What the desk and the walls take up of the view, in every cab: the display, the keys and the wall behind the driver, but not the track ahead.
func test_the_desk_and_the_walls_are_known_in_the_view() -> void:
	for file in _files():
		if CabLayout.of(CabLine.trainset(file, _CATALOGUE)["cars"][0]) == null:
			continue
		var lead := _enter_cab(file)
		var camera := _cameras.active_camera()
		var cover := _ride.view_cover()
		var here := lead.global_transform
		var ahead := camera.unproject_position(_line.position_at(_playback.lead_station() + 60.0) + Vector3.UP * 0.3)
		assert_bool(ViewClearance.point_clear(ahead, cover)).append_failure_message("%s: the track is taken for the cab" % file).is_true()
		var things: Array[Vector3] = [lead.model().display_at.origin]
		for id in lead.model().keys:
			things.append(lead.model().keys[id].origin)
		for at in things:
			var px := camera.unproject_position(here * at)
			if Rect2(Vector2.ZERO, _view.size).has_point(px):
				assert_bool(ViewClearance.point_clear(px, cover)).append_failure_message("%s: nothing at %s" % [file, px]).is_false()
		var desk := _ride.desk_top(0.4, 0.6) * _view.size.y
		assert_float(desk).append_failure_message(file).is_between(_view.size.y * 0.5, camera.unproject_position(here * lead.model().display_at.origin).y)
		# It holds while the train runs, and is looked for again when the user looks round.
		_playback.seek(60.0)
		_cameras._process(_DT)
		_ride.advance(_DT)
		assert_bool(is_same(_ride.view_cover(), _ride._cover)).is_true()
		var of: Array = _ride._cover_of
		_ride.view_cover()
		assert_bool(is_same(_ride._cover_of, of)).is_true()
		camera.rotation.y = deg_to_rad(180.0)
		if not is_nan(CabLayout.of(_train.car(0).spec()).wall_f):
			assert_bool(ViewClearance.point_clear(Vector2(_view.size) * Vector2(0.2, 0.5), _ride.view_cover())).append_failure_message("%s: the wall behind" % file).is_false()
	_cameras.set_mode(CameraManager.Mode.ORBIT)
	_ride.advance(_DT)
	assert_array(_ride.view_cover()).is_empty()
	assert_float(_ride.desk_top(0.0, 1.0)).is_equal(INF)


func test_the_name_rides_with_the_key() -> void:
	var lead := _enter_cab()
	_mouse_at(CabSwitches.WIPERS, false)
	var over := func() -> Vector3: return lead.global_transform.affine_inverse() * _ride._name.global_position
	var before: Vector3 = over.call()
	_playback.seek(_playback.time() + 3.0)
	_ride.advance(_DT)
	assert_float(before.distance_to(over.call())).is_less(0.002)


## The wheel leans in on the display, as far as its small print, and F sits back.
func test_the_mouse_wheel_leans_in_and_f_sits_back() -> void:
	_enter_cab()
	var camera := _cameras.active_camera()
	var wide := camera.fov
	var notch := InputEventAction.new()
	notch.action = "camera_zoom_in"
	notch.pressed = true
	for i in 30:
		_cameras.forward_input(notch)
	assert_float(camera.fov).is_equal_approx(RideCamera.NARROWEST_DEG, 1e-4)
	var ahead := InputEventAction.new()
	ahead.action = "camera_follow_train"
	ahead.pressed = true
	_cameras.forward_input(ahead)
	assert_float(camera.fov).is_equal_approx(wide, 1e-4)


# --- what a camera path's camera sees of the train, and a leading car without a cab ------------------------------------------


## The names of the nodes `camera` draws of the train and of the desk.
func _seen_by(camera: Camera3D) -> PackedStringArray:
	var out := PackedStringArray()
	for node: Node in _world.find_children("*", "GeometryInstance3D", true, false):
		var drawn := node as GeometryInstance3D
		if drawn.is_visible_in_tree() and drawn.layers & camera.cull_mask != 0 and not (drawn is MeshInstance3D and (drawn as MeshInstance3D).mesh == null):
			out.append(String(_world.get_path_to(drawn)))
	return out


## Two frames with the leading car: at the eye the backend bakes for the cab, or behind the train.
func _path_reply(method: String, view: String) -> IpcEnvelope:
	var reply := IpcEnvelope.new()
	reply.type = "res"
	if method == "camera_path.list":
		reply.result = {"paths": [{"id": "ride", "name": "Ride", "kind": "follow_run", "duration_s": 1.0, "spec": {"name": "Ride", "kind": "follow_run",
			"follow_run": {"run_id": "made-up-run", "view": view, "t_from": 118.0, "t_to": 119.0}}}]}
		return reply
	var spec := _train.car(0).spec()
	var body := _train.car(0).body().global_transform
	var eye := Vector3(float(spec["width_m"]) * 0.5 - CabCamera.CAB_LATERAL_INSET_M, float(spec["floor_height_m"]) + CabCamera.EYE_HEIGHT_ABOVE_FLOOR_M,
		-(float(spec["length_m"]) * 0.5 - CabCamera.CAB_FRONT_SETBACK_M))
	if view == "chase":
		eye += Vector3(0.0, 6.0, float(spec["length_m"]) + 90.0)
	var at := Origin.render_to_base(body * eye)
	var turn := body.basis.get_rotation_quaternion()
	reply.result = {"id": "ride", "revision": 1, "fps": 30, "frame_count": 2, "duration_s": 1.0 / 30.0}
	reply.blobs = {"position": at + at, "rotation": PackedFloat32Array([turn.x, turn.y, turn.z, turn.w, turn.x, turn.y, turn.z, turn.w]),
		"fov_deg": PackedFloat32Array([60.0, 60.0])}
	return reply


## What the exported film's camera sees in the last frame.
func _seen_in_the_film(view: String) -> PackedStringArray:
	var seen: Array[PackedStringArray] = []
	var writer: VideoWriter = auto_free(VideoWriter.new())
	add_child(writer)
	writer.setup(null, func() -> Camera3D: return _cameras.active_camera(), null, func() -> PlaybackController: return _playback, func(_run: String) -> bool: return true,
		func(camera: Camera3D) -> void: _eye = camera)
	writer.set_request_override(func(method: String, _params: Dictionary, _timeout: float) -> IpcEnvelope: return _path_reply(method, view))
	writer.use_render_seam(func(size: Vector2i, camera: Camera3D, _k: int) -> Image:
		_ride.advance(_DT)
		seen.append(_seen_by(camera))
		return Image.create(size.x, size.y, false, Image.FORMAT_RGB8))
	var folder := ProjectSettings.globalize_path("user://coypu_test_cab_film")
	var result: Dictionary = await writer.write({"path_id": "ride", "fps": 30, "width": 1280, "height": 720, "look": "engineering", "folder": folder, "overwrite": true})
	VideoWriter.remove_frames(folder)
	DirAccess.remove_absolute(folder)
	assert_bool(bool(result.get("ok", false))).append_failure_message(str(result)).is_true()
	assert_int(seen.size()).is_equal(2)
	return seen[-1] if not seen.is_empty() else PackedStringArray(["nothing was written"])


func _seen_in_the_preview(view: String) -> PackedStringArray:
	var editor: CameraPathEditor = auto_free(CameraPathEditor.new())
	editor.set_request_override(func(method: String, _params: Dictionary, _timeout: float) -> IpcEnvelope: return _path_reply(method, view))
	editor.setup(func() -> Camera3D: return _cameras.active_camera(), func(camera: Camera3D) -> void: _eye = camera, func() -> PlaybackController: return _playback)
	add_child(editor)
	await editor.refresh()
	await editor.select("ride")
	assert_bool(await editor.start_preview()).is_true()
	_ride.advance(_DT)
	var seen := _seen_by(editor.preview_camera())
	editor.stop_preview()
	_ride.advance(_DT)
	return seen


## A camera path with the run in the cab shows the line and nothing of the train: no wall, desk, key, lever, wiper, wheel or name, in the preview as in the
## film, for every kind of vehicle, whichever camera the view had before.
func test_a_film_from_the_cab_and_its_preview_show_nothing_of_the_train() -> void:
	for file in _files():
		_board(file)
		for mode: CameraManager.Mode in [CameraManager.Mode.ORBIT, CameraManager.Mode.CAB]:
			_eye = null
			_cameras.set_mode(mode)
			_cameras._process(_DT)
			_ride.advance(_DT)
			if mode == CameraManager.Mode.CAB and _ride.cab() != null:
				_mouse_at(CabSwitches.WIPERS, false)
			var why := "%s, from the view %d" % [file, mode]
			assert_array(Array(await _seen_in_the_preview("cab"))).append_failure_message("the preview: " + why).is_empty()
			assert_array(Array(await _seen_in_the_film("cab"))).append_failure_message("the film: " + why).is_empty()
		_playback.unbind()


## A path behind the train shows the train, in both, although the view was the cab's before.
func test_a_film_from_behind_shows_the_train_as_its_preview_does() -> void:
	_board("emu_generic")
	_cameras.set_mode(CameraManager.Mode.CAB)
	_cameras._process(_DT)
	_ride.advance(_DT)
	var film := await _seen_in_the_film("chase")
	for i in _train.car_count():
		assert_array(Array(film)).contains([String(_world.get_path_to(_train.car(i).body())), String(_world.get_path_to((_train.car(i).bogie_front() as Bogie).wheelset(0)))])
	assert_array(Array(await _seen_in_the_preview("chase"))).is_equal(Array(film))


## A leading car without a front cab has no driver's seat: the Cab view leaves the whole train out, as before there were cabs, and no wall stands in it.
func test_a_leading_car_without_a_cab_is_left_out_of_the_cab_view() -> void:
	var coaches := CabLine.trainset("loco_coaches_generic", _CATALOGUE)
	coaches["cars"] = (coaches["cars"] as Array).slice(1)
	coaches["name"] = "Coaches"
	var sets := {"coaches": coaches}
	for word: String in ["none", "rear"]:
		sets[word] = CabLine.trainset("emu_generic", _CATALOGUE)
		sets[word]["cars"][0]["cab_ends"] = word
	sets["look"] = CabLine.trainset("emu_generic", _CATALOGUE)
	sets["look"]["cars"][0]["look"] = "coach"
	sets["look"]["cars"][0].erase("cab_ends")
	sets["wagons"] = CabLine.trainset("emu_generic", _CATALOGUE)
	sets["wagons"]["cars"][0]["look"] = "wagon_covered"
	for title: String in sets:
		_board_set(sets[title])
		assert_object(CabLayout.of(_train.car(0).spec())).append_failure_message(title).is_null()
		_cameras.set_mode(CameraManager.Mode.CAB)
		_cameras._process(_DT)
		_ride.advance(_DT)
		assert_object(_ride.cab()).append_failure_message(title).is_null()
		assert_array(Array(_seen_by(_cameras.active_camera()))).append_failure_message(title).is_empty()
		for i in _train.car_count():
			assert_bool(_train.car(i).is_inside_shown()).append_failure_message("%s car %d" % [title, i]).is_false()
		_playback.unbind()


## From a cab the cars behind are seen whole, with their wheels.
func test_the_cars_behind_the_cab_are_seen_from_it() -> void:
	_enter_cab()
	var seen := _seen_by(_cameras.active_camera())
	var last := _train.car(_train.car_count() - 1)
	for node: Node3D in [last.body(), (last.bogie_front() as Bogie).wheelset(0), _train.car(0).inside(), _ride.cab().get_node("Fittings")]:
		assert_bool(seen.has(String(_world.get_path_to(node)))).append_failure_message(String(node.name)).is_true()
	for piece in _ride.cab().pieces():
		assert_int(piece.layers).append_failure_message(String(piece.name)).is_equal(Car.INSIDE_LAYER)
	_cameras.set_mode(CameraManager.Mode.WAYSIDE)
	_ride.advance(_DT)
	assert_bool(_seen_by(_cameras.active_camera()).has(String(_world.get_path_to(_train.car(0).body())))).is_true()


# --- the permitted speed's meaning, and what is kept -----------------------------------------------------------------------


## The desk shows the track's permitted speed for an imported run too, by its tier, and says what it is; it marks a speed as too high only on a run that Builder
## computed for the design as it stands. A run out of date has no permitted speed.
func test_only_a_run_computed_here_is_told_that_it_goes_too_fast() -> void:
	_line_kmh = 30.0  # far below what the run goes
	_enter_cab()
	await get_tree().process_frame
	for case: Array in [["imported", false, true, false], ["computed", false, true, true], ["computed", true, false, false], ["imported", true, false, false]]:
		Session._runs.assign([{"run_id": "made-up-run", "alignment_id": "made-up-line", "tier": "I130", "origin": case[0], "stale": case[1]}])
		_ride.advance(1.0)
		var read := _ride.readings()
		assert_float(float(read["speed_ms"]) * CabReadings.KMH).is_greater(40.0)
		assert_bool(is_nan(read["permitted_ms"])).append_failure_message(str(case)).is_not_equal(case[2])
		assert_bool(CabSheet.goes_too_fast(read)).append_failure_message(str(case)).is_equal(case[3])
		assert_str(CabSheet.permitted_text(read)).is_equal("Track's permitted speed for I130: 30 km/h" if case[2] else "No permitted speed for this run")


## The models of a project's vehicles go with it, and the train that stays is ready for its cab again without a halt.
func test_the_models_go_with_the_project() -> void:
	_board("tram_generic")
	assert_object(CabKit.of(_train.car(0).spec())).is_not_null()
	var kit := CabKit.of(_train.car(0).spec())
	_ride._on_project_changed()
	assert_dict(CabKit._kits).is_empty()
	assert_dict(VehicleModel._models).is_empty()
	assert_dict(VehicleRunningGear._meshes).is_empty()
	for i in 12:
		_ride.advance(_DT)
	assert_object(CabKit.of(_train.car(0).spec())).is_not_same(kit)
	assert_object(CabKit.of(_train.car(0).spec())._fittings).is_not_null()
	assert_bool(EventBus.project_changed.is_connected(_ride._on_project_changed)).is_true()


## The headset asks for the eye each frame: the car's layout is looked for once.
func test_the_eye_is_found_once_for_a_car() -> void:
	_board("emu_generic")
	var lead := _train.car(0)
	assert_vector(CabCamera.eye_on(lead)).is_equal(CabCamera.eye_offset(lead.spec()))
	CabKit.forget_all()
	XrCabMode.eye_transform(_train)
	assert_dict(CabKit._kits).is_empty()


## Every cab has a window on each side of the driver: in the nose, in the door or in the wall.
func test_every_cab_has_side_windows() -> void:
	for file in _files():
		var train: TrainsetNode = auto_free(TrainsetNode.build(CabLine.trainset(file, _CATALOGUE)))
		var layout := CabLayout.of(train.car(0).spec())
		if layout == null:
			continue
		var kit := CabKit.of(train.car(0).spec())
		var glass := ArrayMesh.new()
		glass.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, kit.inside().surface_get_arrays(1))
		var faces := glass.get_faces()
		var found := 0
		# Somewhere from a little behind the driver to well ahead of him, a look across meets glass on both sides.
		for side: float in [-1.0, 1.0]:
			for step in 12:
				var from := layout.eye + Vector3(0, -0.1, 0.6 - 0.1 * step)
				if _meets(faces, from, from + Vector3(side * 3.0, 0, 0)):
					found += 1
					break
		assert_int(found).append_failure_message(file).is_equal(2)


func _meets(faces: PackedVector3Array, a: Vector3, b: Vector3) -> bool:
	for i in range(0, faces.size(), 3):
		if Geometry3D.segment_intersects_triangle(a, b, faces[i], faces[i + 1], faces[i + 2]) != null:
			return true
	return false

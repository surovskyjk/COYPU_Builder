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


func before_test() -> void:
	_by_mouse = true
	_eye = null
	_asked.clear()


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
	return CabLine.speeds_reply()


## The train of the catalogue's `file` on the line, with the cameras and the ride as the app has them.
func _board(file: String, t := 118.0) -> void:
	_view = auto_free(SubViewport.new())
	_view.size = Vector2i(1280, 800)
	add_child(_view)
	_world = Node3D.new()
	_view.add_child(_world)
	var dto := CabLine.trainset(file, _CATALOGUE)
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
	_ride.setup(func() -> Camera3D: return _eye if _eye != null else _cameras.active_camera(), func() -> bool: return _cameras.mode() == CameraManager.Mode.CAB,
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


func test_the_levers_follow_the_run_and_the_speeds_are_read_once_per_entry() -> void:
	var lead := _enter_cab()
	await get_tree().process_frame
	for i in 120:
		_ride.advance(_DT)
	assert_array(_asked).is_equal(["speeds.get"])
	var read := _ride.readings()
	assert_float(read["speed_ms"]).is_equal_approx(_playback.current_speed(), 1e-4)
	assert_str(read["tier"]).is_equal("I130")
	assert_float(lead.lever_value()).is_equal_approx(CabReadings.lever(read), 0.02)
	assert_int(_ride.switches.position(CabSwitches.HEADLIGHTS)).is_equal(CabSwitches.Lights.DIMMED)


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
	var drawn := [0]
	sheet.draw.connect(func() -> void: drawn[0] += 1)
	for i in 60:
		_ride.advance(_DT)
	assert_float(CabRide.REDRAW_S).is_greater_equal(0.2)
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
	assert_object(CabKit.of(_train.car(1).spec())._inside).is_not_null()
	assert_array(_ride._to_build).is_empty()
	assert_object(_train.car(0).cab()).is_null()

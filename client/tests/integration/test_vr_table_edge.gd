extends GdUnitTestSuite
## T-340, the table's edge and its close scales in VR through [MockXRInterface]: what lies off the table is not shown and not pointed at, the
## cut sides are closed, a switch and a shorter drawing distance act at once, and leaving brings all back.

const _DT := 1.0 / 90.0
const _FOCUS := [8400.0, 212.0, -8900.0]
const _HEAD := Vector3(0.05, 1.6, 0.1)

var _viewport: SubViewport
var _world: Node3D
var _cameras: CameraManager
var _session: XrSession
var _settings: UserSettings
var _mock: MockXRInterface


func before_test() -> void:
	DrawDistance.reset()
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.shift_to(0.0, 0.0, 0.0)
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	_world = Node3D.new()
	_viewport.add_child(_world)
	Origin.bind_world(_world)
	_cameras = CameraManager.new()
	_world.add_child(_cameras)
	_settings = UserSettings.new()
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, _world, _settings)
	_session.set_args_seam(PackedStringArray())
	_mock = MockXRInterface.register(true)
	var orbit := _cameras.get_node("OrbitCamera") as OrbitCamera
	orbit.set_view(-0.6, deg_to_rad(-25.0), 150.0)
	orbit.hold_at(PackedFloat64Array(_FOCUS))
	orbit.update(1000.0)
	_mock.set_head(Transform3D(Basis(), _HEAD))
	assert_bool(_session.enter()).is_true()
	_rig().active = false


func after_test() -> void:
	for node: Node in [_session, _viewport]:
		if is_instance_valid(node):
			node.free()
	Origin.bind_world(null)
	MockXRInterface.unregister()
	DrawDistance.reset()
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func _rig() -> XrRig:
	return _session.rig()


func _table() -> XrTableMode:
	return _rig().table_mode()


func _box(east: float, south: float, size: float) -> Node3D:
	var node := Node3D.new()
	_world.add_child(node)
	Origin.place(node, PackedFloat64Array([_FOCUS[0] + east, _FOCUS[1], _FOCUS[2] + south]))
	var drawn := MeshInstance3D.new()
	var box := BoxMesh.new()
	box.size = Vector3.ONE * size
	box.material = StandardMaterial3D.new()
	drawn.mesh = box
	node.add_child(drawn)
	return node


## Flat earthworks `side` m wide around the focus, `height` m above it, whose triangles the closed sides read.
func _plate(side: float, height: float) -> Node3D:
	var half := side * 0.5
	var corners := PackedVector3Array([Vector3(-half, 0, -half), Vector3(half, 0, -half), Vector3(half, 0, half), Vector3(-half, 0, half)])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = corners
	arrays[Mesh.ARRAY_INDEX] = PackedInt32Array([0, 1, 2, 0, 2, 3])
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	MeshFaces.keep(mesh, corners, arrays[Mesh.ARRAY_INDEX])
	var plate := MeshInstance3D.new()
	plate.mesh = mesh
	_world.add_child(plate)
	Origin.place(plate, PackedFloat64Array([_FOCUS[0], _FOCUS[1] + height, _FOCUS[2]]))
	return plate


func _advance(frames: int) -> void:
	for frame in frames:
		_rig().advance(_DT)


## Goes on until all of the model shows. Without shaders made ahead, as at a cold start, the table takes more than one frame to open.
func _until_open() -> void:
	_advance(1)
	for frame in 300:
		if not _table().cut().is_opening():
			break
		_advance(1)
	assert_bool(_table().cut().is_opening()).append_failure_message("the table never opened").is_false()


## Whether the table shows `node`: neither hidden as a node beyond the footprint, nor in the renderer by the cut.
func _shows(node: Node3D) -> bool:
	return node.visible and not _table().cut().is_off(node.get_child(0))


## Acceptance 5 and 6: what lies off the table is hidden though its tile is near, and the switch acts in the next frame.
func test_the_model_ends_at_the_edge_and_the_switch_acts_at_once() -> void:
	var on := _box(0.0, 0.0, 10.0)
	var off := _box(350.0, 350.0, 10.0)  # inside the footprint of whole tiles, off the table
	var far := _box(3000.0, 0.0, 10.0)
	_rig().set_mode(XrRig.Mode.TABLE)
	_until_open()
	assert_bool(_table().is_cut()).is_true()
	assert_float(_table().model_radius()).is_equal_approx(Vector2(1.2, 0.8).length() * 250.0, 1e-6)
	assert_bool(_shows(on)).is_true()
	assert_bool(_shows(off)).is_false()
	assert_bool(_shows(far)).is_false()
	_settings.set_xr_flag(&"table_edge", false)
	_advance(1)
	assert_bool(_table().is_cut()).is_false()
	assert_bool(_shows(off)).append_failure_message("without the edge the model spreads").is_true()
	assert_bool(_shows(far)).is_false()
	assert_bool(_table().sides().visible).is_false()
	_settings.set_xr_flag(&"table_edge", true)
	_advance(1)
	assert_bool(_shows(off)).is_false()
	_rig().set_mode(XrRig.Mode.WALK)
	for node: Node3D in [on, off, far]:
		assert_bool(_shows(node)).is_true()
	assert_bool(_table().cut().is_active()).is_false()


## A drawing distance shorter than the table's reach ends the model in a circle, with the edge switched off too.
func test_a_shorter_drawing_distance_ends_the_model_in_a_circle() -> void:
	_settings.set_xr_flag(&"table_edge", false)
	var near := _box(1000.0, 0.0, 10.0)
	var beyond := _box(2000.0, 0.0, 10.0)
	_rig().set_mode(XrRig.Mode.TABLE)
	_table().set_denominator(_rig(), 5000.0)
	DrawDistance.use(DrawDistance.TABLE, 20000.0)
	_until_open()
	assert_bool(_shows(beyond)).is_true()
	DrawDistance.use(DrawDistance.TABLE, 1500.0)
	_advance(1)
	assert_float(_table().drawn_radius()).is_equal(1500.0)
	assert_bool(_shows(near)).is_true()
	assert_bool(_shows(beyond)).is_false()


## Acceptance 4: a ray counts over the table alone, and one that comes in through a cut side below the ground counts nowhere.
func test_the_pointer_counts_over_the_table_alone() -> void:
	var plate := _plate(4000.0, 0.0)
	_table().sides().set_sources(Callable(), func() -> Array: return [{"node": plate, "entity_id": "x"}], Callable())
	_rig().set_mode(XrRig.Mode.TABLE)
	await _settle()
	var room := _table().room().affine_inverse()
	var top := _table().table_top()
	var way := _table().table_node().global_transform.basis.x.normalized()
	var over := func(at: Vector3, ray: Vector3) -> Vector2:
		return _table().pointer_span(_rig(), room * Transform3D(Basis.looking_at(ray, Vector3.UP if absf(ray.y) < 0.9 else Vector3.RIGHT), at))
	var down: Vector2 = over.call(top + Vector3.UP, Vector3.DOWN)
	assert_float(down.y).is_greater(500.0)
	assert_that(over.call(top + way * 0.7 + Vector3.UP, Vector3.DOWN)).is_equal(Vector2.ZERO)
	var low: Vector2 = over.call(top + way * 1.6 - Vector3.UP * 0.02, -way)
	assert_that(low).append_failure_message("a ray into the cut side hits nothing").is_equal(Vector2.ZERO)
	var slant: Vector3 = (Vector3.DOWN * 0.3 - way).normalized()
	var from: Vector3 = top + way * 0.9 + Vector3.UP * 0.2
	var in_over: Vector2 = over.call(from, slant)
	assert_float(in_over.x / 500.0 * Vector2(slant.x, slant.z).length()).is_equal_approx(0.3, 1e-3)
	assert_float(in_over.y).is_greater(in_over.x)


func _settle() -> void:
	for frame in 400:
		_advance(1)
		await get_tree().process_frame
		if frame > 200 and _table().sides().settled():
			return


## The cut sides close the ground, the table box goes down under them, and all goes with the mode.
func test_the_sides_close_and_the_table_carries_the_model() -> void:
	var plate := _plate(4000.0, -20.0)  # 4 cm under the focus at 1:500
	_table().sides().set_sources(Callable(), func() -> Array: return [{"node": plate, "entity_id": "x"}], Callable())
	_rig().set_mode(XrRig.Mode.TABLE)
	await _settle()
	var sides := _table().sides()
	assert_bool(sides.visible).is_true()
	var top := _table().table_top()
	var ground_y := top.y - 20.0 / 500.0
	assert_float(sides.bottom()).is_equal_approx(ground_y - XrTableSides.UNDER_M, 1e-3)
	var box := _table().table_node()
	var box_top := box.global_position.y + (box.mesh as BoxMesh).size.y * 0.5
	assert_float(box_top).is_equal_approx(sides.bottom(), 2e-3)
	assert_float(sides.height_at(_FOCUS[0], _FOCUS[2])).is_equal_approx(_FOCUS[1] - 20.0, 1e-2)
	_rig().set_mode(XrRig.Mode.WALK)
	assert_bool(sides.visible).is_false()


## The scale's presets closer than the chosen closest scale are greyed on the panel, and the model follows a farther choice at once.
func test_the_closest_scale_is_the_users() -> void:
	_rig().set_mode(XrRig.Mode.TABLE)
	_table().set_denominator(_rig(), 10.0)
	assert_float(_table().gesture().denominator).is_equal(10.0)
	_settings.set_table_closest(50)
	assert_float(_table().gesture().denominator).is_equal(50.0)
	var ui := _rig().panel().ui()
	assert_bool(ui.button("Scale20").disabled).is_true()
	assert_bool(ui.button("Scale50").disabled).is_false()


## The panel's three choices act and are kept in the settings.
func test_the_panel_changes_the_distance_the_scale_and_the_edge() -> void:
	_rig().set_mode(XrRig.Mode.TABLE)
	var ui := _rig().panel().ui()
	ui.button("LookEdge").pressed.emit()
	assert_bool(_settings.xr_flag(&"table_edge")).is_false()
	ui.button("LookClosest").pressed.emit()
	assert_int(_settings.table_closest()).is_equal(20)
	ui.button("LookDistance").pressed.emit()
	assert_int(_settings.draw_distance_m(DrawDistance.TABLE)).is_equal(DrawDistance.NEAR_M)
	assert_str(ui.button("LookDistance").text).contains("1.5")
	_rig().set_mode(XrRig.Mode.WALK)
	assert_str(ui.button("LookDistance").text).contains("20")
	ui.button("LookDistance").pressed.emit()
	assert_int(_settings.draw_distance_m(DrawDistance.WALK)).is_equal(DrawDistance.NEAR_M)


## Opening the table on a long line never stops the picture: no frame of it takes long, the view is covered until the model shows whole, and
## then it clears.
func test_no_frame_of_the_opening_is_long() -> void:
	for index in 3000:
		_box(-600.0 + 40.0 * (index % 30), -1800.0 + 36.0 * floorf(index / 30.0), 8.0)
	var many := Node3D.new()  # an object of many drawn nodes
	_world.add_child(many)
	Origin.place(many, PackedFloat64Array(_FOCUS))
	for index in 1200:
		var drawn := MeshInstance3D.new()
		drawn.mesh = BoxMesh.new()
		drawn.position = Vector3(0.05 * index, 0.0, 0.0)
		many.add_child(drawn)
	var start := Time.get_ticks_usec()
	_rig().set_mode(XrRig.Mode.TABLE)
	var samples: Array[float] = [(Time.get_ticks_usec() - start) / 1000.0]
	assert_bool(_table().cut().is_opening()).is_true()
	while _table().cut().is_opening() and samples.size() < 1000:
		assert_float(_rig().fade()).append_failure_message("the model is not seen uncut").is_equal(1.0)
		start = Time.get_ticks_usec()
		_advance(1)
		samples.append((Time.get_ticks_usec() - start) / 1000.0)
	_advance(20)
	assert_float(_rig().fade()).is_equal(0.0)
	var longest: float = samples.max()
	print("opening of 4200 drawn nodes: %d frames, the first %.1f ms, the longest %.1f ms" % [samples.size(), samples[0], longest])
	assert_float(longest).is_less(TimingBudget.scaled(self, 40.0))
	assert_int(_table().hidden_count()).is_greater(1000)


## The table's box is there, hidden, before the table is opened, so that the renderer has compiled for it.
func test_the_box_is_made_ahead_and_hidden() -> void:
	assert_object(_table().table_node()).is_null()
	_advance(1)
	assert_object(_table().table_node()).is_not_null()
	assert_bool(_table().table_node().visible).is_false()
	_rig().set_mode(XrRig.Mode.TABLE)
	assert_bool(_table().table_node().visible).is_true()


## Leaving while the table opens, or switching the edge off, leaves nothing black.
func test_leaving_while_the_table_opens_clears_the_view() -> void:
	for index in 1500:
		_box(-600.0 + 40.0 * (index % 30), -900.0 + 36.0 * floorf(index / 30.0), 8.0)
	_rig().set_mode(XrRig.Mode.TABLE)
	_advance(1)
	assert_float(_rig().fade()).is_equal(1.0)
	_rig().set_mode(XrRig.Mode.NONE)
	assert_float(_rig().fade()).is_equal(0.0)
	_rig().set_mode(XrRig.Mode.TABLE)
	_advance(1)
	assert_float(_rig().fade()).is_equal(1.0)
	_settings.set_xr_flag(&"table_edge", false)
	_advance(1)
	assert_float(_rig().fade()).is_equal(0.0)


## The main thread's part of the cut stays small with as many parts as a long line has, while the model moves.
func test_the_cut_of_many_parts_is_cheap() -> void:
	for index in 1500:
		_box(-600.0 + 40.0 * (index % 30), -900.0 + 36.0 * floorf(index / 30.0), 8.0)
	_rig().set_mode(XrRig.Mode.TABLE)
	for frame in 1000:
		if not _table().cut().is_opening():
			break
		_advance(1)
	assert_bool(_table().cut().is_opening()).is_false()
	_time_the_cut("at 1 : 500, where many cross the edge", 10)
	_table().set_denominator(_rig(), 5000.0)
	_advance(2)
	_time_the_cut("at 1 : 5000, where all show", 1)


## Times the cut in frames in which the model moves; its parts cross the edge so that the count of the hidden ones has at least
## `states` values.
func _time_the_cut(what: String, states: int) -> void:
	var samples: Array[float] = []
	var applied: Array[float] = []
	var hidden := {}
	for frame in 240:
		_table().gesture().focus[0] += (2.0 if frame < 120 else -2.0) * _table().denominator() / 500.0
		_table().gesture().yaw += 0.004
		var before := _world.transform
		var start := Time.get_ticks_usec()
		_table().apply(_rig())
		var from := Time.get_ticks_usec()
		_table().refresh_shown(_rig(), _DT)
		samples.append((Time.get_ticks_usec() - from) / 1000.0)
		applied.append((from - start) / 1000.0)
		assert_bool(_world.transform == before).append_failure_message("the model moves in every frame that is timed").is_false()
		hidden[_table().hidden_count()] = true
	assert_int(hidden.size()).append_failure_message("parts cross the edge while the model moves").is_greater_equal(states)
	samples.sort()
	applied.sort()
	print("cut of 1500 parts " + what + ", the model moving: median %.2f ms, p90 %.2f ms, longest %.2f ms; the move itself %.2f ms" % [
			samples[120], samples[216], samples[-1], applied[120]])
	TimingBudget.assert_within_budget(self, samples, 1.5, "a frame of the cut of 1500 parts " + what)

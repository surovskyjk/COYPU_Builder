extends GdUnitTestSuite
## T-238 B, the table-top (contract 6, acceptance 7), in VR through [MockXRInterface], with the session's own wiring: the 3D view's
## [SubViewport], its world node, the desktop rigs and the sun.
##
## - On entering, the focus (the desktop view's centre, about 12 km from the base point) lies at the table's centre within 1 mm in room
##   space, the table's top is 0.9 m above the floor and 0.6 m in front of the head, and the viewer keeps its size in the room.
## - At 1:500 the placed nodes beyond the footprint radius are hidden and those inside are shown; a preset changes which.
## - The streaming viewpoint is the head mapped into the world frame within 1 mm: a head 0.6 m from the table at 1:500 asks for the
##   tiles of a viewer 300 m from the focus.
## - The sun turns with the model's yaw and its shadow follows the footprint; a shift of the render origin keeps the model in place.
## - Leaving restores every node, the identity transform and the sun.
## - Last, live on the Kralupy fixture: a table-top route over the line, with the time the table's frame takes, and the memory the
##   pointing collision's kept faces ([MeshFaces]) hold for the track (F204).

const _COYPU := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _READY_TIMEOUT_SEC := 60.0
const _POLL_STEP_SEC := 0.05
const _DT := 1.0 / 90.0
const _FOCUS := [8400.0, 212.0, -8900.0]
const _HEAD := Vector3(0.05, 1.6, 0.1)
const _GRIP_AT := Vector3(-0.12, 1.15, -0.3)
const _SUN_BASIS_EULER := Vector3(-0.8, 0.5, 0.0)
const _MM := 0.001
## The Kralupy route: frames on the table, and the station it starts at.
const _ROUTE_FRAMES := 900
const _ROUTE_STATION_FRACTION := 0.4

var _viewport: SubViewport
var _world: Node3D
var _cameras: CameraManager
var _session: XrSession
var _mock: MockXRInterface
var _sun: DirectionalLight3D
var _markers: Node3D
var _nodes: Array[Node3D] = []


func before() -> void:
	Backend.start()
	await _await_until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Origin.clear_base_point()
	# The Kralupy case's project would otherwise reach the suites after this one.
	Session._drop_project_caches()
	Backend.shutdown()


func before_test() -> void:
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.shift_to(0.0, 0.0, 0.0)
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	_world = Node3D.new()
	_world.name = "World"
	_viewport.add_child(_world)
	Origin.bind_world(_world)
	_sun = DirectionalLight3D.new()
	_sun.name = "DirectionalLight3D"
	_sun.basis = Basis.from_euler(_SUN_BASIS_EULER)
	_sun.directional_shadow_max_distance = 800.0
	_viewport.add_child(_sun)
	_cameras = CameraManager.new()
	_world.add_child(_cameras)
	_session = XrSession.new()
	add_child(_session)
	var settings := UserSettings.new()
	settings.set_xr_flag(&"table_edge", false)  # the model that spreads; test_vr_table_edge.gd has the one that ends at the edge (T-340)
	_session.setup(_cameras, _viewport, _world, settings)
	_session.set_args_seam(PackedStringArray())
	_session.rig().set_sun(_sun)
	_mock = MockXRInterface.register(true)
	var orbit := _cameras.get_node("OrbitCamera") as OrbitCamera
	orbit.set_view(-0.6, deg_to_rad(-25.0), 150.0)
	orbit.hold_at(PackedFloat64Array(_FOCUS))
	orbit.update(1000.0)
	_mock.set_head(Transform3D(Basis(), _HEAD))
	assert_bool(_session.enter()).is_true()
	_rig().active = false
	_markers = Node3D.new()
	_markers.name = "Markers"
	_world.add_child(_markers)
	_nodes.clear()


func after_test() -> void:
	for node: Node in [_session, _viewport]:
		if is_instance_valid(node):
			node.free()
	Origin.bind_world(null)
	MockXRInterface.unregister()
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func _rig() -> XrRig:
	return _session.rig()


func _table() -> XrTableMode:
	return _rig().table_mode()


## A placed node `distance_m` from the focus at the plan angle `angle`, its anchor 20 m above the focus.
func _place_node(distance_m: float, angle: float) -> Node3D:
	var node := Node3D.new()
	node.name = "Placed%d" % _nodes.size()
	_markers.add_child(node)
	Origin.place(node, PackedFloat64Array([_FOCUS[0] + cos(angle) * distance_m, _FOCUS[1] + 20.0, _FOCUS[2] + sin(angle) * distance_m]))
	_nodes.append(node)
	return node


## The head's position in the room, float64: the room's origin plus the head's offset turned by its basis, summed in 64 bits.
func _head_room64() -> PackedFloat64Array:
	var room := _table().room()
	return Origin.offset64(PackedFloat64Array([room.origin.x, room.origin.y, room.origin.z]), room.basis * _rig().camera().position)


## The left grip with its palm (+X) turned to the head, so the panel shows.
func _palm() -> void:
	var to_head := (_HEAD - _GRIP_AT).normalized()
	var y := (Vector3.UP - to_head * to_head.dot(Vector3.UP)).normalized()
	var grip := Transform3D(Basis(to_head, y, to_head.cross(y)), _GRIP_AT)
	_mock.set_hand(XrInput.LEFT, grip, grip)


## Aims the right hand at the panel's control `control_name` and pulls the trigger, a frame each.
func _press(control_name: String) -> void:
	var panel := _rig().panel()
	panel.ui().reveal(control_name)
	await get_tree().process_frame
	var normal := panel.transform.basis.z.normalized()
	var on_panel := panel.point_of(panel.ui().centre_of(control_name))
	var aim := Transform3D(Basis.looking_at(-normal, Vector3.UP), on_panel + normal * 0.3)
	_mock.set_hand(XrInput.RIGHT, aim, aim)
	_rig().advance(_DT)
	_mock.set_button(XrInput.RIGHT, &"trigger_click", true)
	_rig().advance(_DT)
	_mock.set_button(XrInput.RIGHT, &"trigger_click", false)
	_rig().advance(_DT)


## Both grips held with the hands `half` m either side of `mid` (tracking space) along the angle `angle`.
func _hands(mid: Vector3, half: float, angle: float, held: bool = true) -> void:
	var along := Basis(Vector3.UP, angle) * Vector3(half, 0.0, 0.0)
	var left := Transform3D(Basis(), mid - along)
	var right := Transform3D(Basis(), mid + along)
	_mock.set_hand(XrInput.LEFT, left, left)
	_mock.set_hand(XrInput.RIGHT, right, right)
	_mock.set_button(XrInput.LEFT, &"grip_click", held)
	_mock.set_button(XrInput.RIGHT, &"grip_click", held)


## Acceptance 7: on entering from no mode, the desktop view's centre lies at the table's centre within 1 mm in room space; the table's
## top is 0.9 m above the floor, 0.6 m in front of the head; the render origin moved to the focus; and the viewer keeps its size.
func test_on_entering_the_focus_lies_at_the_table_centre() -> void:
	assert_bool(_rig().set_mode(XrRig.Mode.TABLE)).is_true()
	var focus := _table().focus()
	assert_float(Origin.length64(Origin.diff64(focus, PackedFloat64Array(_FOCUS)))).is_less(1e-6)
	var render_origin := Origin.render_origin()
	assert_float(Origin.length64(Origin.diff64(render_origin, PackedFloat64Array([round(_FOCUS[0]), round(_FOCUS[1]), round(_FOCUS[2])])))) \
			.is_equal(0.0)
	var top := _table().table_top()
	var shown_at := _world.global_transform * Origin.local_of(focus)
	assert_float(shown_at.distance_to(top)).append_failure_message("the focus is %.6f m from the table's centre" % shown_at.distance_to(top)) \
			.is_less(_MM)
	var floor_y := _rig().global_transform.origin.y
	assert_float(top.y - floor_y).is_equal_approx(XrTableMode.TOP_HEIGHT_M, 1e-5)
	var head := _rig().camera().global_position
	assert_float(Vector2(top.x - head.x, top.z - head.z).length()).is_equal_approx(XrTableMode.DISTANCE_M, 1e-5)
	assert_vector(_rig().global_transform.basis.get_scale()).is_equal_approx(Vector3.ONE, Vector3.ONE * 1e-5)
	assert_float(_world.transform.basis.get_scale().x).is_equal_approx(1.0 / 500.0, 1e-9)
	var box := _table().table_node()
	assert_bool(box.visible).is_true()
	assert_float(box.global_transform.origin.y + (box.mesh as BoxMesh).size.y * 0.5).is_equal_approx(top.y - XrTableMode.TOP_CLEARANCE_M, 1e-5)
	assert_str(String(_rig().panel().ui().viewpoint())).is_equal("table")


## Acceptance 7: at 1:500 the placed nodes beyond the footprint radius are hidden and those inside are shown; 1:200 hides more, 1:1 000
## shows them again. A node its owner hid stays hidden.
func test_at_1_to_500_nodes_beyond_the_footprint_are_hidden() -> void:
	var radius := Vector2(1.2, 0.8).length() * 0.5 * 500.0 + 256.0
	var inside := _place_node(radius - 10.0, 0.3)
	var near := _place_node(450.0, 2.0)
	var outside := _place_node(radius + 10.0, 1.1)
	var far := _place_node(5000.0, -2.0)
	var owner_hidden := _place_node(radius + 300.0, 0.0)
	owner_hidden.visible = false
	_rig().set_mode(XrRig.Mode.TABLE)
	assert_float(_table().footprint_radius()).is_equal_approx(radius, 1e-9)
	_rig().advance(_DT)
	assert_bool(inside.visible).is_true()
	assert_bool(near.visible).is_true()
	assert_bool(outside.visible).is_false()
	assert_bool(far.visible).is_false()
	assert_bool(owner_hidden.visible).is_false()
	# An owner that shows a node again beyond the footprint is overruled in the next frame.
	outside.visible = true
	_rig().advance(_DT)
	assert_bool(outside.visible).is_false()
	# The rig itself, standing in the room, is never hidden.
	assert_bool(_rig().visible).is_true()
	_table().set_denominator(_rig(), 200.0)
	_rig().advance(_DT)
	assert_bool(near.visible).append_failure_message("450 m is beyond 1:200's footprint").is_false()
	assert_bool(inside.visible).is_false()
	_table().set_denominator(_rig(), 1000.0)
	_rig().advance(_DT)
	for node in [inside, near, outside]:
		assert_bool(node.visible).is_true()
	assert_bool(far.visible).is_false()
	assert_bool(owner_hidden.visible).append_failure_message("the table showed a node its owner hid").is_false()


## Acceptance 7, mutant 3: the streaming viewpoint is the head mapped into the world frame within 1 mm; a head 0.6 m from the table at
## 1:500 asks for the tiles of a viewer 300 m from the focus.
func test_the_streaming_viewpoint_is_the_head_mapped_into_the_world() -> void:
	_rig().set_mode(XrRig.Mode.TABLE)
	_rig().advance(_DT)
	var stream := _rig().stream_camera()
	assert_bool(stream == _rig().camera()).is_false()
	assert_bool(stream.current).is_false()
	var seen := Origin.render_to_base(stream.global_position)
	var truth := _table().gesture().room_to_world64(_head_room64())
	assert_float(Origin.length64(Origin.diff64(seen, truth))).append_failure_message("the viewpoint is %.6f m from the mapped head"
			% Origin.length64(Origin.diff64(seen, truth))).is_less(_MM)
	var focus := _table().focus()
	assert_float(Vector2(seen[0] - focus[0], seen[2] - focus[2]).length()).is_equal_approx(XrTableMode.DISTANCE_M * 500.0, _MM)
	# The head moves: so does the viewpoint, 500 times as far; the track's detail follows the same point.
	_mock.set_head(Transform3D(Basis(Vector3.UP, 0.3), _HEAD + Vector3(0.25, -0.1, -0.2)))
	_rig().advance(_DT)
	seen = Origin.render_to_base(stream.global_position)
	truth = _table().gesture().room_to_world64(_head_room64())
	assert_float(Origin.length64(Origin.diff64(seen, truth))).is_less(_MM)
	assert_vector(_cameras.lod_viewpoint.call()).is_equal_approx(stream.global_position, Vector3.ONE * _MM)
	_rig().set_mode(XrRig.Mode.WALK)
	assert_bool(_rig().stream_camera() == _rig().camera()).is_true()


## Acceptance 7: leaving restores every node, the world node's identity transform and the sun, and puts the viewer at full scale with the
## head over the focus.
func test_leaving_restores_every_node_and_the_identity_transform() -> void:
	var nodes: Array[Node3D] = []
	for index in 8:
		nodes.append(_place_node(200.0 + 400.0 * index, 0.7 * index))
	var sun_before := _sun.basis
	_rig().set_mode(XrRig.Mode.TABLE)
	_hands(Vector3(0.05, 1.1, -0.5), 0.15, 0.0)
	_rig().advance(_DT)
	_hands(Vector3(0.05, 1.1, -0.5), 0.15, deg_to_rad(20.0))
	_rig().advance(_DT)
	assert_int(_table().hidden_count()).is_greater(0)
	var focus := _table().focus()
	var room_yaw := XrSession.yaw_of(_table().room().basis)
	var model_yaw := _table().yaw()
	_session.leave()
	assert_int(_rig().mode).is_equal(XrRig.Mode.NONE)
	# The viewer comes down at full scale with the head over the focus, the world turned as the model was.
	var head := _rig().head_position64()
	assert_float(Vector2(head[0] - focus[0], head[2] - focus[2]).length()).is_less(_MM)
	assert_float(absf(angle_difference(_rig().yaw(), room_yaw - model_yaw))).is_less(1e-5)
	assert_bool(_world.transform.is_equal_approx(Transform3D.IDENTITY)).is_true()
	for node in nodes:
		assert_bool(node.visible).append_failure_message("%s stays hidden" % node.name).is_true()
	assert_bool(_sun.basis.is_equal_approx(sun_before)).is_true()
	assert_float(_sun.directional_shadow_max_distance).is_equal_approx(800.0, 1e-3)
	assert_bool(_table().table_node().visible).is_false()
	assert_vector(_rig().basis.get_scale()).is_equal_approx(Vector3.ONE, Vector3.ONE * 1e-6)
	assert_int(_table().hidden_count()).is_equal(0)


## T-325: the layers the editors hang beside the world node (the objects, the structures) stand on the table with the track: they take its
## transform, a layer that comes later too, their far nodes are hidden, one can be placed in them meanwhile, and leaving restores them.
func test_the_layers_beside_the_world_stand_on_the_table_too() -> void:
	var focus := PackedFloat64Array(_FOCUS)
	var layer: Node3D = Node3D.new()
	_viewport.add_child(layer)
	var near := Node3D.new()
	layer.add_child(near)
	Origin.place(near, PackedFloat64Array([focus[0] + 100.0, focus[1], focus[2]]))
	var far := Node3D.new()
	layer.add_child(far)
	Origin.place(far, PackedFloat64Array([focus[0] + 5000.0, focus[1], focus[2]]))
	_rig().set_mode(XrRig.Mode.TABLE)
	var top := _table().table_top()
	assert_float(near.global_position.distance_to(top)).is_equal_approx(100.0 / _table().denominator(), _MM)
	assert_bool(near.visible).is_true()
	assert_bool(far.visible).is_false()
	var late := Node3D.new()
	_viewport.add_child(late)
	_table().refresh_shown(_rig(), 1.0)
	var placed := Node3D.new()
	late.add_child(placed)
	Origin.place(placed, PackedFloat64Array([focus[0], focus[1], focus[2] + 50.0]))
	assert_bool(Origin.chain_is_identity(placed)).is_true()
	assert_float(placed.global_position.distance_to(top)).is_equal_approx(50.0 / _table().denominator(), _MM)
	_table().set_denominator(_rig(), 2000.0)
	assert_float(near.global_position.distance_to(top)).is_equal_approx(100.0 / 2000.0, _MM)
	assert_bool(_sun.basis.get_scale().is_equal_approx(Vector3.ONE)).is_true()
	for child: Node in _viewport.get_children():
		if child is XrPointingCollision:
			assert_bool((child as Node3D).transform == Transform3D.IDENTITY).is_true()
	_session.leave()
	assert_bool(layer.transform == Transform3D.IDENTITY).is_true()
	assert_bool(late.transform == Transform3D.IDENTITY).is_true()
	assert_bool(far.visible).is_true()


## T-325: a structure hangs in a layer beside the world node, and VR's ray meets it on the table where it stands in the scene.
func test_the_ray_meets_a_structure_on_the_table() -> void:
	var layer := Node3D.new()
	_viewport.add_child(layer)
	var deck := MeshInstance3D.new()
	var box := BoxMesh.new()
	box.size = Vector3(10.0, 2.0, 10.0)
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, box.get_mesh_arrays())
	deck.mesh = mesh
	layer.add_child(deck)
	Origin.place(deck, PackedFloat64Array([_FOCUS[0] + 20.0, _FOCUS[1], _FOCUS[2]]))
	_rig().set_mode(XrRig.Mode.TABLE)
	_table().refresh_shown(_rig(), 1.0)
	var collision: XrPointingCollision = auto_free(XrPointingCollision.new())
	_viewport.add_child(collision)
	collision.add_source("structure", func() -> Array: return [{"node": deck, "entity_id": "deck-1"}])
	var at := XrPointingCollision.world_local(deck).origin
	assert_vector(at).is_equal_approx(Origin.local_of(PackedFloat64Array([_FOCUS[0] + 20.0, _FOCUS[1], _FOCUS[2]])), Vector3.ONE * 0.05)
	collision.set_process(false)
	for i in 200:
		collision.step(at)
		await get_tree().physics_frame
		if i > 2 and collision.settled() and collision.body_count() > 0:
			break
	await get_tree().physics_frame
	var hit := collision.body_cast(at + Vector3(1.0, 30.0, 1.0), at + Vector3(1.0, -30.0, 1.0))
	assert_str(String(hit.get("entity_id", ""))).is_equal("deck-1")
	assert_float((hit["position"] as Vector3).y - at.y).is_equal_approx(1.0, 0.05)


## T-325: a tool's ghost stands beside the world node at full scale, so it is not shown at the table, whenever its tool shows it. And the
## table is drawn behind all the rest, so ground that lies lower than the focus is not under its top; it throws no shadow at that depth.
func test_a_tools_ghost_is_not_shown_and_the_table_covers_no_ground() -> void:
	var ghost := PlacementGhost.new()
	_viewport.add_child(ghost)
	ghost.visible = true
	_table().refresh_shown(_rig(), 1.0)
	assert_bool(ghost.visible).is_true()
	_rig().set_mode(XrRig.Mode.TABLE)
	assert_bool(ghost.visible).is_false()
	ghost.visible = true
	_table().refresh_shown(_rig(), _DT)
	assert_bool(ghost.visible).is_false()
	var table := _table().table_node()
	var material := table.material_override as ShaderMaterial
	assert_str(material.shader.code).contains("DEPTH = 0.0000").contains("ALPHA = 1.0").contains("depth_draw_never")
	assert_int(material.render_priority).is_equal(Material.RENDER_PRIORITY_MIN)
	assert_int(table.cast_shadow).is_equal(GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)
	_rig().set_mode(XrRig.Mode.WALK)
	ghost.visible = true
	_table().refresh_shown(_rig(), 1.0)
	assert_bool(ghost.visible).is_true()


## Contract 6: two hands turned by 30° turn the model and the sun with it; the shadow reaches the footprint seen from the head.
func test_the_sun_turns_with_the_model_and_its_shadow_follows_the_footprint() -> void:
	var sun_before := _sun.basis
	_rig().set_mode(XrRig.Mode.TABLE)
	var mid := Vector3(0.05, 1.1, -0.5)
	for step in 4:
		_hands(mid, 0.15, deg_to_rad(10.0) * step)
		_rig().advance(_DT)
	assert_float(_table().yaw()).is_equal_approx(deg_to_rad(30.0), 1e-5)
	assert_bool(_sun.basis.is_equal_approx(Basis(Vector3.UP, _table().yaw()) * sun_before)).is_true()
	var head := _rig().camera().global_position
	var expected := head.distance_to(_table().table_top()) + _table().footprint_radius() / 500.0
	assert_float(_sun.directional_shadow_max_distance).is_equal_approx(expected, 1e-3)
	# The world node's up axis stays vertical, and the room keeps its scale.
	assert_float(_world.transform.basis.y.normalized().angle_to(Vector3.UP)).is_less(1e-6)
	assert_vector(_rig().global_transform.basis.get_scale()).is_equal_approx(Vector3.ONE, Vector3.ONE * 1e-5)
	# The sun's owner poses it anew (a new time): the table takes the new pose as its base.
	var posed := Basis.from_euler(Vector3(-0.4, -1.0, 0.0))
	_sun.basis = posed
	_rig().advance(_DT)
	assert_bool(_sun.basis.is_equal_approx(Basis(Vector3.UP, _table().yaw()) * posed)).is_true()
	_rig().set_mode(XrRig.Mode.NONE)
	assert_bool(_sun.basis.is_equal_approx(posed)).is_true()


## A drag far along the model, with the render origin following the focus, keeps the focus at the table's centre and the viewer in the
## room through the shifts.
func test_a_drag_with_shifts_keeps_the_model_in_place() -> void:
	Origin.auto_shift = true
	_rig().set_mode(XrRig.Mode.TABLE)
	_table().set_denominator(_rig(), 20000.0)
	var room_before := _rig().global_transform
	var shifts := [0]
	var count := func(_delta: Vector3) -> void: shifts[0] += 1
	Origin.origin_shifted.connect(count)
	var start := _table().focus()
	var hand := Transform3D(Basis(), Vector3(0.3, 1.1, -0.5))
	_mock.set_hand(XrInput.RIGHT, hand, hand)
	_mock.set_button(XrInput.RIGHT, &"grip_click", true)
	var gripped_at := 0.0
	for frame in 30:
		hand.origin.x -= 0.01
		if frame == 0:
			gripped_at = hand.origin.x
		_mock.set_hand(XrInput.RIGHT, hand, hand)
		_rig().advance(_DT)
		var shown_at := _world.global_transform * Origin.local_of(_table().focus())
		assert_float(shown_at.distance_to(_table().table_top())).is_less(_MM)
	Origin.origin_shifted.disconnect(count)
	var moved := Origin.diff64(_table().focus(), start)
	assert_float(sqrt(moved[0] * moved[0] + moved[2] * moved[2])).is_equal_approx((gripped_at - hand.origin.x) * 20000.0, 1e-3)
	assert_float(moved[1]).is_equal(0.0)
	assert_int(int(shifts[0])).is_greater_equal(4)
	assert_float(_rig().global_transform.origin.distance_to(room_before.origin)).is_less(1e-3)
	assert_float(Vector2(Origin.local_of(_table().focus()).x, Origin.local_of(_table().focus()).z).length()).is_less_equal(Origin.SHIFT_DISTANCE_M)


## The panel's Table enters the table-top, a preset sets the scale and the panel shows it; outside the table-top the presets are off.
func test_the_panel_enters_the_table_and_sets_the_scale() -> void:
	await get_tree().process_frame
	await get_tree().process_frame
	_palm()
	_rig().advance(_DT)
	assert_bool(_rig().panel().ui().button("Scale2000").disabled).is_true()
	await _press("Table")
	assert_int(_rig().mode).is_equal(XrRig.Mode.TABLE)
	assert_bool(_rig().panel().ui().button("Table").disabled).is_false()
	await _press("Scale2000")
	assert_float(_table().denominator()).is_equal(2000.0)
	assert_str(_rig().panel().ui().scale_shown()).is_equal(XrPanelUi.scale_text(2000.0))
	assert_float(_world.transform.basis.get_scale().x).is_equal_approx(1.0 / 2000.0, 1e-9)
	await _press("Walk")
	assert_int(_rig().mode).is_equal(XrRig.Mode.WALK)
	assert_bool(_rig().panel().ui().button("Scale2000").disabled).is_true()
	assert_bool(_world.transform.is_equal_approx(Transform3D.IDENTITY)).is_true()


## Every control of the panel lies inside its 1024 × 768 px.
func test_every_control_lies_on_the_panel() -> void:
	await get_tree().process_frame
	var ui := _rig().panel().ui()
	var bounds := Rect2(Vector2.ZERO, Vector2(XrPanelUi.SIZE_PX))
	for name: String in ["Play", "Go", "Cab", "Walk", "Table", "Measure", "Markup", "Scale200", "Scale5000", "Clear", "Recentre", "LeaveVr"]:
		ui.reveal(name)
		await get_tree().process_frame
		var rect := ui.button(name).get_global_rect()
		assert_bool(bounds.encloses(rect)).append_failure_message("%s at %s" % [name, rect]).is_true()


## Last, live on the Kralupy fixture: a route on the table-top over the line, dragged along it and zoomed, with the track as the
## pointing collision's source. The model stays at the table's centre through every frame; the frame's table work (the gestures, the
## transform, the hiding) and the pointing upkeep are timed, and the memory of the track's kept faces is reported (F204).
func test_z_the_kralupy_route_on_the_table() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")
	var imported := await Session.import_coypu(ProjectSettings.globalize_path("res://").path_join(_COYPU))
	assert_bool(imported).append_failure_message("Session.import_coypu failed").is_true()
	if not imported:
		return
	var alignment_id: String = Session.alignments()[0]["alignment_id"]
	var table := await Session.fetch_alignment_table(alignment_id)
	assert_that(table).is_not_null()
	if table == null:
		return
	var info := await Backend.request("project.get", {})
	var base: Dictionary = info.result.get("base_point", {}) if info.result.get("base_point") != null else {}
	Origin.set_base_point(float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0)))
	var corridor := TrackCorridor.new()
	_world.add_child(corridor)
	await corridor.build(alignment_id, table)
	assert_int(corridor.chunk_count()).is_greater(0)
	var collision := _session.pointing()
	collision.add_source("corridor", func() -> Array:
		var out: Array = []
		for i in corridor.chunk_count():
			out.append({"node": corridor.wrapper_at(i), "entity_id": alignment_id})
		return out)
	collision.active = false
	Origin.auto_shift = true
	var station := lerpf(table.station_start(), table.station_end(), _ROUTE_STATION_FRACTION)
	_rig().set_desktop_focus(table.position64_at(station))
	assert_bool(_rig().set_mode(XrRig.Mode.TABLE)).is_true()
	var table_usec := PackedInt32Array()
	var worst := 0.0
	var hand := Transform3D(Basis(), Vector3(0.3, 1.1, -0.5))
	for frame in _ROUTE_FRAMES:
		var phase := frame / (_ROUTE_FRAMES / 3)
		if frame == _ROUTE_FRAMES / 3:
			_table().set_denominator(_rig(), 2000.0)
		_mock.set_button(XrInput.RIGHT, &"grip_click", phase != 1)
		hand.origin.z += 0.002 if phase == 0 else -0.001
		_mock.set_hand(XrInput.RIGHT, hand, hand)
		var started := Time.get_ticks_usec()
		_rig().advance(_DT)
		table_usec.append(Time.get_ticks_usec() - started)
		collision.step(_rig().viewpoint_render())
		var shown_at := _world.global_transform * Origin.local_of(_table().focus())
		worst = maxf(worst, shown_at.distance_to(_table().table_top()))
		if frame % 90 == 0:
			await get_tree().process_frame
	assert_float(worst).append_failure_message("the focus left the table's centre by %.6f m" % worst).is_less(_MM)
	var sorted := Array(table_usec)
	sorted.sort()
	var kept := 0
	var meshes := 0
	for i in corridor.chunk_count():
		for item: Variant in XrPointingCollision._meshes_under(corridor.wrapper_at(i), []):
			var instance := item as MeshInstance3D
			if instance.mesh == null:
				continue
			for surface: Array in MeshFaces.kept(instance.mesh):
				meshes += 1
				kept += (surface[0] as PackedVector3Array).size() * 12 + (surface[1] as PackedInt32Array).size() * 4
	print("vr table: %d frames, focus moved %.0f m, scale 1:%.0f, %d placed nodes listed, %d hidden; the rig's frame p50 %.3f ms, p99 %.3f ms,"
			% [_ROUTE_FRAMES, Origin.length64(Origin.diff64(_table().focus(), table.position64_at(station))), _table().denominator(),
				XrTableMode.placed_under(_world, _rig()).size(), _table().hidden_count(), sorted[sorted.size() / 2] / 1000.0,
				sorted[int(ceil(0.99 * sorted.size())) - 1] / 1000.0]
			+ " max %.3f ms; worst focus offset %.6f mm" % [sorted[sorted.size() - 1] / 1000.0, worst * 1000.0])
	print("vr table: the track's kept faces (MeshFaces): %d surface sets in %d chunks, %.2f MiB" % [meshes, corridor.chunk_count(),
		kept / 1048576.0])
	assert_int(kept).is_greater(0)
	_rig().set_mode(XrRig.Mode.NONE)
	assert_bool(_world.transform.is_equal_approx(Transform3D.IDENTITY)).is_true()
	assert_int(_table().hidden_count()).is_equal(0)


func _await_until(predicate: Callable, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while not predicate.call() and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return predicate.call()

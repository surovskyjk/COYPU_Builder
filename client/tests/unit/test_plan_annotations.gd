extends GdUnitTestSuite
## The plan view (T-175, contract items 4 and 5): its camera, its overlay and the shared cursor. A straight alignment runs north from
## the base point for 2 km; its bands give it one left curve, so the marks and the curve label have somewhere to go.

const VIEW_PX := Vector2i(800, 600)

var _viewport: SubViewport
var _rig: PlanViewMode
var _annotations: PlanAnnotations
var _table: AlignmentTable
var _plan_on := true
var _hovered: Array = []


func before_test() -> void:
	_plan_on = true
	_hovered.clear()


func _straight_table(length: float) -> AlignmentTable:
	var rows := int(length / 10.0) + 1
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotations := PackedFloat32Array()
	var zeros := PackedFloat32Array()
	for i in rows:
		stations.append(10.0 * i)
		positions.append(Vector3(0.0, 0.0, -10.0 * i))
		rotations.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
		zeros.append(0.0)
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "plan-test", "row_count": rows, "station_start": 0.0, "station_end": length}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations, "roll": zeros, "pitch": zeros,
		"cant_mm": zeros, "curvature": zeros, "gradient": zeros, "elevation": zeros}
	return AlignmentTable.from_envelope(envelope)


func _bands() -> Dictionary:
	return {
		"horizontal": [
			{"kind": "line", "s0": 0.0, "s1": 500.0, "radius": null, "a": null, "direction": "straight"},
			{"kind": "clothoid", "s0": 500.0, "s1": 600.0, "radius": 800.0, "a": 282.8, "direction": "left"},
			{"kind": "arc", "s0": 600.0, "s1": 900.0, "radius": 800.0, "a": null, "direction": "left"},
			{"kind": "clothoid", "s0": 900.0, "s1": 980.0, "radius": 800.0, "a": 253.0, "direction": "left"},
			{"kind": "line", "s0": 980.0, "s1": 2000.0, "radius": null, "a": null, "direction": "straight"},
		],
		"vertical": [], "vpis": [], "cant": [], "ticks": [], "chainage_breaks": [],
	}


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = _bands() if method == "alignment.bands" and String(params.get("alignment_id", "")) == "plan-test" else {}
	return envelope


func _scene() -> void:
	_viewport = SubViewport.new()
	_viewport.size = VIEW_PX
	_viewport.own_world_3d = true
	add_child(_viewport)
	auto_free(_viewport)
	_rig = PlanViewMode.new()
	_viewport.add_child(_rig)
	_rig.camera().current = true
	_table = _straight_table(2000.0)
	_rig.bind_corridor(null, _table)
	_rig.set_centre(_table.position64_at(1000.0))
	_rig.set_view_size(2500.0)
	_rig.update(0.0)
	_annotations = PlanAnnotations.new()
	_annotations.set_request_override(Callable(self, "_fake"))
	_viewport.add_child(_annotations)
	_annotations.setup(Callable(_rig, "camera"), func() -> bool: return _plan_on, func() -> String: return "plan-test",
		func() -> AlignmentTable: return _table, _rig)


func _settle() -> void:
	for i in 4:
		await get_tree().process_frame


# --- the camera -------------------------------------------------------------------------------------------------------

func test_the_plan_camera_is_orthographic_looks_down_and_has_north_up() -> void:
	_scene()
	var cam := _rig.camera()
	assert_int(cam.projection).is_equal(Camera3D.PROJECTION_ORTHOGONAL)
	assert_vector(-cam.global_transform.basis.z).is_equal_approx(Vector3.DOWN, Vector3.ONE * 1e-6)
	assert_vector(PlanAnnotations.north_on_screen(cam)).is_equal_approx(Vector2(0.0, -1.0), Vector2.ONE * 1e-6)
	# A point north of the centre is drawn above it.
	var centre := cam.unproject_position(_table.position_at(1000.0))
	var north := cam.unproject_position(_table.position_at(1100.0))
	assert_float(north.y).is_less(centre.y)
	assert_float(absf(north.x - centre.x)).is_less(1e-3)


func test_the_rotation_turns_in_quarter_steps_only() -> void:
	_scene()
	_rig.rotate_quarter(1)
	_rig.update(0.0)
	assert_int(_rig.quarter()).is_equal(1)
	assert_vector(PlanAnnotations.north_on_screen(_rig.camera())).is_equal_approx(Vector2(-1.0, 0.0), Vector2.ONE * 1e-6)
	_rig.rotate_quarter(3)
	assert_int(_rig.quarter()).is_equal(0)
	_rig.rotate_quarter(-1)
	assert_int(_rig.quarter()).is_equal(3)
	_rig.set_north_up()
	_rig.update(0.0)
	assert_vector(PlanAnnotations.north_on_screen(_rig.camera())).is_equal_approx(Vector2(0.0, -1.0), Vector2.ONE * 1e-6)


func test_the_wheel_zooms_about_the_pointer() -> void:
	_scene()
	var at := Vector2(620.0, 140.0)
	var before := _rig.centre() + _rig.ground_offset(at)
	_rig.zoom_about(at, PlanViewMode.ZOOM_STEP_FACTOR)
	_rig.update(0.0)
	var after := _rig.centre() + _rig.ground_offset(at)
	assert_float(_rig.view_size()).is_equal_approx(2500.0 * PlanViewMode.ZOOM_STEP_FACTOR, 1e-6)
	assert_vector(after).is_equal_approx(before, Vector3.ONE * 1e-3)
	# The camera agrees: the ground point under the pointer projects back to the pointer.
	var pixel := _rig.camera().unproject_position(Vector3(after.x, _rig.centre().y, after.z))
	assert_vector(pixel).is_equal_approx(at, Vector2.ONE * 1e-2)


func test_a_middle_drag_pans_the_ground_with_the_pointer() -> void:
	_scene()
	var start := _rig.centre()
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_MIDDLE
	press.pressed = true
	_rig.handle_input(press)
	var motion := InputEventMouseMotion.new()
	motion.relative = Vector2(60.0, -30.0)
	_rig.handle_input(motion)
	# The pointer moved right and up, so the ground under it did too: the view's centre is now west and south of where it was.
	var mpp := _rig.metres_per_pixel()
	assert_vector(_rig.centre()).is_equal_approx(start + Vector3(-60.0 * mpp, 0.0, 30.0 * mpp), Vector3.ONE * 1e-3)
	press.pressed = false
	_rig.handle_input(press)
	_rig.handle_input(motion)
	assert_bool(_rig.is_panning()).is_false()


## Decision 3: the overlay keeps T-174's behind-camera and far-plane guards.
func test_a_point_behind_the_camera_or_beyond_the_far_plane_is_not_drawn() -> void:
	_scene()
	var cam := _rig.camera()
	var ground := _table.position_at(1000.0)
	assert_object(PlanAnnotations.project(cam, ground)).is_not_null()
	assert_object(PlanAnnotations.project(cam, ground + Vector3(0.0, 20000.0, 0.0))).is_null()
	assert_object(PlanAnnotations.project(cam, ground - Vector3(0.0, cam.far + 5000.0, 0.0))).is_null()


## Contract item 4: T-174's handles pick through the plan camera unchanged, so a drag gives the same `design.edit` as in 3D: the ground
## point under the pointer moves by the world offset asked for, in the plan view and in a perspective view alike.
func test_a_drag_through_the_plan_camera_moves_the_ground_point_as_in_3d() -> void:
	_scene()
	var handles := PiHandles.new()
	handles.set_camera_source(Callable(_rig, "camera"))
	_viewport.add_child(handles)
	auto_free(handles)
	var start := _table.position_at(800.0)
	var target := start + Vector3(25.0, 0.0, -10.0)
	var cam := _rig.camera()
	var a: Vector3 = handles.plane_point(cam.unproject_position(start), start.y)
	var b: Vector3 = handles.plane_point(cam.unproject_position(target), start.y)
	assert_vector(b - a).is_equal_approx(target - start, Vector3.ONE * 2e-2)
	var perspective := Camera3D.new()
	_viewport.add_child(perspective)
	auto_free(perspective)
	perspective.global_position = start + Vector3(-150.0, 120.0, 150.0)
	perspective.look_at(start, Vector3.UP)
	handles.set_camera_source(func() -> Camera3D: return perspective)
	var c: Vector3 = handles.plane_point(perspective.unproject_position(start), start.y)
	var d: Vector3 = handles.plane_point(perspective.unproject_position(target), start.y)
	assert_vector(d - c).is_equal_approx(b - a, Vector3.ONE * 5e-2)


# --- the overlay ------------------------------------------------------------------------------------------------------

func test_the_overlay_labels_the_chainage_the_curve_and_its_marks_without_overlaps() -> void:
	_scene()
	# 2 m a pixel: 100 m is 50 px, so the TS and the SC 100 m apart both have room, and the labels fall every 500 m.
	_rig.set_view_size(1200.0)
	_rig.update(0.0)
	await _settle()
	_annotations.queue_redraw()
	await _settle()
	assert_dict(_annotations.bands()).is_equal(_bands())
	var texts := _annotations.drawn_label_texts()
	for expected: String in ["km 0.5", "km 1.0", "km 1.5", "TS", "SC", "CS", "ST"]:
		assert_bool(texts.has(expected)).append_failure_message("no '%s' among %s" % [expected, texts]).is_true()
	var curve := PlanAnnotations.curve_text(PlanAnnotations.curves_of(_bands())[0])
	assert_bool(texts.has(curve)).append_failure_message("no curve label '%s' among %s" % [curve, texts]).is_true()
	var rects := _annotations.drawn_label_rects()
	for i in rects.size():
		for j in range(i + 1, rects.size()):
			assert_bool(rects[i].intersects(rects[j])).is_false()


func test_the_curves_come_from_the_band_rows() -> void:
	var curves := PlanAnnotations.curves_of(_bands())
	assert_int(curves.size()).is_equal(1)
	var curve: Dictionary = curves[0]
	assert_float(float(curve["ts"])).is_equal(500.0)
	assert_float(float(curve["sc"])).is_equal(600.0)
	assert_float(float(curve["cs"])).is_equal(900.0)
	assert_float(float(curve["st"])).is_equal(980.0)
	assert_float(float(curve["l1"])).is_equal(100.0)
	assert_float(float(curve["l2"])).is_equal(80.0)
	assert_str(PlanAnnotations.curve_text(curve)).is_equal("R 800 m · L 100 / 80")


func test_the_labels_step_and_the_scale_bar_follow_the_zoom() -> void:
	assert_float(PlanAnnotations.label_step(1.0)).is_equal(500.0)
	assert_float(PlanAnnotations.label_step(10.0)).is_equal(1000.0)
	assert_float(PlanAnnotations.scale_bar_metres(1.0)).is_equal(100.0)
	assert_float(PlanAnnotations.scale_bar_metres(4.0)).is_equal(200.0)
	assert_float(PlanAnnotations.scale_bar_metres(0.3)).is_equal(20.0)


func test_outside_the_plan_view_only_the_shared_cursor_is_drawn() -> void:
	_scene()
	_plan_on = false
	await _settle()
	_annotations.queue_redraw()
	await _settle()
	assert_int(_annotations.drawn_label_texts().size()).is_equal(0)


# --- the shared cursor ----------------------------------------------------------------------------------------------------

func _record(alignment_id: String, station: float, source: StringName) -> void:
	_hovered.append([alignment_id, station, source])


func test_hovering_the_track_tells_the_profile_the_station_and_the_profile_marks_the_track() -> void:
	_scene()
	await _settle()
	EventBus.station_hovered.connect(_record)
	var cam := _rig.camera()
	_annotations.hover_at(cam.unproject_position(_table.position_at(1234.0)) + Vector2(3.0, 0.0))
	assert_float(_annotations.hover_station()).is_equal_approx(1234.0, 1.0)
	assert_int(_hovered.size()).is_equal(1)
	assert_str(String(_hovered[0][0])).is_equal("plan-test")
	assert_str(String(_hovered[0][2])).is_equal("view")
	_annotations.hover_at(Vector2(5.0, 5.0))
	assert_bool(is_nan(float(_hovered[1][1]))).is_true()
	_annotations.hover_at(Vector2(6.0, 5.0))
	assert_int(_hovered.size()).append_failure_message("a pointer off the track tells the profile once").is_equal(2)
	EventBus.station_hovered.disconnect(_record)
	EventBus.station_hovered.emit("plan-test", 750.0, &"profile")
	assert_float(_annotations.marker_station()).is_equal(750.0)
	EventBus.station_hovered.emit("other", 750.0, &"profile")
	assert_bool(is_nan(_annotations.marker_station())).is_true()


## Integration 7: a hover re-projects the line whenever the camera moved, and the orbit camera eases on by fractions of a millimetre
## long after it looks still, so a camera move projects the line again without sampling the table again.
func test_a_camera_move_projects_the_line_again_without_sampling_the_table_again() -> void:
	_scene()
	await _settle()
	var cam := _rig.camera()
	_annotations.hover_at(cam.unproject_position(_table.position_at(1234.0)))
	var sampled := _annotations.world_samplings()
	var before: Array = _annotations.projected_line()
	_rig.set_centre(_table.position64_at(1100.0))
	_rig.update(0.0)
	_annotations.hover_at(cam.unproject_position(_table.position_at(1234.0)))
	assert_float(_annotations.hover_station()).is_equal_approx(1234.0, 1.0)
	var line: Array = _annotations.projected_line()
	assert_bool(line == before).append_failure_message("the camera moved, so the line is projected again").is_false()
	assert_int(_annotations.world_samplings()).is_equal(sampled)
	assert_int(sampled).is_equal(1)


## T-280: a table's positions are base-relative, the camera is in render space: after a shift the line is drawn where the track is.
func test_the_line_stays_on_the_track_after_an_origin_shift() -> void:
	_scene()
	await _settle()
	var before: PackedVector2Array = PackedVector2Array(_annotations.projected_line().filter(func(at: Variant) -> bool: return at != null))
	Origin.shift_to(1500.0, 0.0, 0.0)
	_rig.update(0.0)
	var after: PackedVector2Array = PackedVector2Array(_annotations.projected_line().filter(func(at: Variant) -> bool: return at != null))
	Origin.shift_to(0.0, 0.0, 0.0)
	assert_int(after.size()).is_equal(before.size()).is_greater(1)
	for index in after.size():
		assert_vector(after[index]).is_equal_approx(before[index], Vector2.ONE * 0.5)


## Integration 7: the projection with the inverse taken once gives the pixels [method PlanAnnotations.project] gives, nulls included.
func test_the_line_and_the_edges_are_projected_as_each_point_alone_would_be() -> void:
	_scene()
	await _settle()
	var cam := _rig.camera()
	_rig.set_centre(_table.position64_at(300.0))
	_rig.update(0.0)
	var line: Array = _annotations.projected_line()
	var edges: Array = _annotations.projected_edges()
	assert_int((edges[0] as Array).size()).is_equal(line.size())
	assert_int((edges[1] as Array).size()).is_equal(line.size())
	var shown := 0
	for i in line.size():
		var sample := _table.sample(float(line[i][0]))
		var lateral := Basis(sample.rotation).x * PlanAnnotations.FORMATION_HALF_WIDTH_M
		var expected := [PlanAnnotations.project(cam, sample.position), PlanAnnotations.project(cam, sample.position - lateral),
			PlanAnnotations.project(cam, sample.position + lateral)]
		var got := [line[i][1], edges[0][i], edges[1][i]]
		for k in 3:
			assert_bool(got[k] == null).append_failure_message("point %d, %d" % [i, k]).is_equal(expected[k] == null)
			if expected[k] != null:
				assert_vector(got[k] as Vector2).is_equal_approx(expected[k] as Vector2, Vector2.ONE * 1e-3)
		shown += 1 if expected[0] != null else 0
	assert_int(shown).is_greater(0)
	var behind := PackedVector3Array([_table.position_at(1000.0) + Vector3(0.0, 20000.0, 0.0), _table.position_at(1000.0)])
	var pixels := PlanAnnotations.project_all(cam, behind)
	assert_object(pixels[0]).is_null()
	assert_object(pixels[1]).is_not_null()


func test_the_profile_follows_a_station_hovered_on_the_track_and_never_echoes_it() -> void:
	var panel := ProfilePanel.new()
	add_child(panel)
	auto_free(panel)
	panel.size = Vector2(1200.0, 260.0)
	var stations := PackedFloat64Array([0.0, 1000.0, 2000.0])
	var values := PackedFloat64Array([200.0, 201.0, 202.0])
	var zero := PackedFloat64Array([0.0, 0.0, 0.0])
	panel.show_profile({"station": stations, "rail_h": values, "ground_h": values, "flags": PackedByteArray([0, 0, 0]),
		"cut_area": zero, "fill_area": zero, "source": PackedByteArray(), "station_start": 0.0, "station_end": 2000.0,
		"template": {}, "source_names": []}, "plan-test")
	EventBus.station_hovered.connect(_record)
	EventBus.station_hovered.emit("plan-test", 1234.0, &"view")
	assert_bool(panel.is_hover_remote()).is_true()
	assert_float(panel.hover_station()).is_equal(1234.0)
	EventBus.station_hovered.emit("plan-test", NAN, &"view")
	assert_bool(panel.is_hovering()).is_false()
	var echoes := _hovered.filter(func(entry: Array) -> bool: return entry[2] == &"profile")
	assert_int(echoes.size()).is_equal(0)
	panel.pointer_hover(panel.plot_rect().get_center())
	echoes = _hovered.filter(func(entry: Array) -> bool: return entry[2] == &"profile")
	assert_int(echoes.size()).is_equal(1)
	assert_float(float(echoes[0][1])).is_equal(panel.hover_station())
	EventBus.station_hovered.disconnect(_record)


## The ticks thin out as the view zooms out, so the line never reads as a ladder: their step is the first of 100 m, 500 m, 1 km and
## 5 km that leaves 12 px between them.
func test_the_tick_step_keeps_the_ticks_apart_on_the_screen() -> void:
	assert_float(PlanAnnotations.tick_step(1.0)).is_equal(100.0)
	assert_float(PlanAnnotations.tick_step(8.0)).is_equal(100.0)
	assert_float(PlanAnnotations.tick_step(9.0)).is_equal(500.0)
	assert_float(PlanAnnotations.tick_step(20.0)).is_equal(500.0)
	assert_float(PlanAnnotations.tick_step(60.0)).is_equal(1000.0)
	for mpp: float in [0.5, 3.0, 9.0, 20.0, 50.0, 100.0]:
		var step := PlanAnnotations.tick_step(mpp)
		if step < 5000.0:
			assert_float(step / mpp).is_greater_equal(PlanAnnotations.MIN_TICK_GAP_PX)


## A mark is named only when the elements either side of it are wide enough on the screen: zoomed out, the 50 m transitions of a
## curve shrink to a few pixels and its four names would pile up, so none is drawn; zoomed in, all four are.
func test_a_mark_is_named_only_when_its_neighbours_are_far_enough_on_the_screen() -> void:
	var curve: Dictionary = PlanAnnotations.curves_of(_bands())[0]
	var names := func(mpp: float) -> Array: return PlanAnnotations.labelled_marks(curve, mpp).map(func(pair: Array) -> String: return pair[0])
	assert_array(names.call(1.0)).is_equal(["TS", "SC", "CS", "ST"])
	# 4 m/px: the 80 m exit is 20 px, too narrow for CS and ST; the 100 m entry is 25 px.
	assert_array(names.call(4.0)).is_equal(["TS", "SC"])
	assert_array(names.call(20.0)).is_empty()


## The overlay's furniture is never under a label: the compass, its N and the rotation buttons, and the scale bar.
func test_no_label_is_placed_on_the_compass_the_buttons_or_the_scale_bar() -> void:
	_scene()
	for metres: float in [1200.0, 2500.0, 6000.0]:
		_rig.set_view_size(metres)
		_rig.update(0.0)
		await _settle()
		_annotations.queue_redraw()
		await _settle()
		var reserved := _annotations.reserved_rects(_annotations.get_theme_default_font(), _annotations.get_theme_default_font_size())
		assert_int(reserved.size()).is_equal(3)
		for label: Rect2 in _annotations.drawn_label_rects():
			for rect: Rect2 in reserved:
				assert_bool(label.intersects(rect)).append_failure_message("at %.0f m a label %s is on %s" % [metres, label, rect]).is_false()
		var compass := reserved[0]
		assert_bool(Rect2(Vector2.ZERO, _annotations.size).encloses(compass)).append_failure_message("the compass leaves the view").is_true()


## Where labels crowd, the overlay leaves some out rather than draw them over each other or over its furniture: the track is moved under
## the compass and over the scale bar, and zoomed out until its curve label, its marks and its kilometres compete for the same room.
func test_crowded_labels_are_left_out_rather_than_drawn_over_each_other_or_the_furniture() -> void:
	_scene()
	var font := _annotations.get_theme_default_font()
	var font_size := _annotations.get_theme_default_font_size()
	for shift: float in [0.0, 336.0, -330.0]:
		for metres: float in [1200.0, 6000.0, 9600.0, 16000.0]:
			_rig.set_centre(_table.position64_at(1000.0))
			_rig.set_view_size(metres)
			_rig.pan_by(Vector2(shift, 0.0))
			_rig.update(0.0)
			await _settle()
			_annotations.queue_redraw()
			await _settle()
			var labels := _annotations.drawn_label_rects()
			var reserved := _annotations.reserved_rects(font, font_size)
			var where := "shift %.0f px, %.0f m" % [shift, metres]
			for i in labels.size():
				for rect: Rect2 in reserved:
					assert_bool(labels[i].intersects(rect)).append_failure_message("%s: a label %s is on %s" % [where, labels[i], rect]).is_false()
				for j in range(i + 1, labels.size()):
					assert_bool(labels[i].intersects(labels[j])).append_failure_message("%s: %s and %s" % [where, labels[i], labels[j]]).is_false()

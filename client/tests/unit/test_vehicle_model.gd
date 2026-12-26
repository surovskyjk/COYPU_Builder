extends GdUnitTestSuite
## The vehicle models of T-276 and T-310: every look's meshes at three levels, what they cost, that they are shared, that the body keeps to its box and
## that no triangle is broken; and the wheels, which turn by the distance run. Pure construction, no backend.

const _CATALOGUE := "../shared/catalogue/vehicles"
## The most triangles and draw calls a car may cost up close, from the middle distance on and far away (T-310).
const _NEAR_LIMIT := 45000
const _MID_LIMIT := 9000
const _FAR_LIMIT := 1500
const _CALLS: Array[int] = [14, 6, 2]
const _BOX_TOL := 1e-3

## A car per look: length, width, height, floor, pivots, wheelbase, wheel.
const _SIZES := {
	&"emu_end": [26.4, 2.82, 3.65, 0.6, 19.0, 2.4, 0.85],
	&"emu_mid": [26.4, 2.82, 3.65, 0.6, 19.0, 2.4, 0.85],
	&"dmu_railcar": [25.5, 2.93, 3.73, 0.6, 17.5, 1.8, 0.77],
	&"loco_electric": [16.8, 3.0, 3.15, 1.1, 9.0, 2.8, 1.25],
	&"loco_diesel": [15.6, 3.0, 3.1, 1.1, 8.6, 2.4, 1.0],
	&"coach": [25.2, 2.82, 2.95, 1.1, 19.0, 2.5, 0.92],
	&"wagon_covered": [22.0, 2.9, 3.2, 1.0, 17.0, 1.8, 0.92],
	&"wagon_tank": [15.8, 2.9, 3.2, 1.0, 11.4, 1.8, 0.92],
	&"wagon_container": [18.4, 2.8, 2.8, 0.95, 14.2, 1.8, 0.92],
	&"wagon_open": [13.0, 2.9, 2.4, 1.0, 8.5, 1.8, 0.92],
	&"wagon_flat": [18.0, 2.9, 2.6, 1.0, 13.0, 1.8, 0.92],
	&"tram_classic_end": [14.0, 2.5, 2.25, 0.85, 6.4, 1.9, 0.7],
	&"tram_lowfloor_end": [8.5, 2.4, 3.4, 0.35, 6.0, 1.8, 0.6],
	&"tram_lowfloor_mid": [9.0, 2.4, 3.4, 0.35, 6.5, 1.8, 0.6],
	&"trolleybus": [12.0, 2.55, 3.1, 0.35, 5.9, 0.5, 0.96],
	&"bus": [12.0, 2.55, 2.7, 0.35, 5.9, 0.5, 0.96],
	&"service_car": [4.8, 1.9, 1.6, 0.25, 2.9, 0.5, 0.66],
}


func after() -> void:
	Car.set_vr_levels(false, null)


func _spec(look: StringName, extra := {}) -> Dictionary:
	var size: Array = _SIZES[look]
	var spec := {
		"name": "Test car", "length_m": size[0], "width_m": size[1], "height_m": size[2], "floor_height_m": size[3],
		"bogie_pivot_distance_m": size[4], "bogie_wheelbase_m": size[5], "wheel_diameter_m": size[6], "mesh": null, "color": "#2f6b8f",
		"look": String(look), "set_index": 0, "set_count": 1,
	}
	spec.merge(extra, true)
	return spec


func _triangles(mesh: Mesh) -> int:
	var count := 0
	if mesh != null:
		for surface in mesh.get_surface_count():
			count += int((mesh.surface_get_arrays(surface)[Mesh.ARRAY_VERTEX] as PackedVector3Array).size() / 3.0)
	return count


func _mesh_of(bogie: Node3D, node: String) -> Mesh:
	return (bogie.get_node(node) as MeshInstance3D).mesh


# --- every look -------------------------------------------------------------------------------------------------


func test_the_sizes_cover_every_look() -> void:
	assert_int(_SIZES.size()).is_equal(VehicleLook.ALL.size())
	for look in VehicleLook.ALL:
		assert_bool(_SIZES.has(look)).append_failure_message(look).is_true()


func test_every_body_fills_its_box_and_stays_in_it_at_every_level() -> void:
	for look in VehicleLook.ALL:
		var spec := _spec(look)
		var model := VehicleModel.of(spec)
		var box := AABB(
			Vector3(-spec["width_m"] * 0.5, spec["floor_height_m"], -spec["length_m"] * 0.5),
			Vector3(spec["width_m"], spec["height_m"], spec["length_m"]))
		var drawn := model.body.get_aabb()
		assert_vector(drawn.position).append_failure_message("%s: %s against %s" % [look, drawn, box]).is_equal_approx(box.position, Vector3.ONE * _BOX_TOL)
		assert_vector(drawn.size).append_failure_message("%s: %s against %s" % [look, drawn, box]).is_equal_approx(box.size, Vector3.ONE * _BOX_TOL)
		# The far level is one closed block over the body and its underframe, never wider or longer than the car.
		var far := model.far.get_aabb()
		assert_float(far.size.x).append_failure_message("%s far width" % look).is_less_equal(box.size.x + _BOX_TOL)
		# A trolleybus's poles reach out behind it.
		if look != VehicleLook.TROLLEYBUS:
			assert_float(far.size.z).append_failure_message("%s far length" % look).is_equal_approx(box.size.z, 0.05)
		assert_float(far.end.y).append_failure_message("%s far top" % look).is_greater_equal(box.end.y - 0.02)


func test_every_car_costs_no_more_than_its_level_allows() -> void:
	for look in VehicleLook.ALL:
		var car: Car = auto_free(Car.from_spec(_spec(look, {"pantographs": 2 if look == VehicleLook.LOCO_ELECTRIC else 1}), 0))
		var near := _triangles(car.body().mesh) + _triangles(car.levels()[0].mesh)
		var mid := _triangles(car.levels()[1].mesh)
		for bogie: Bogie in [car.bogie_front(), car.bogie_rear()]:
			near += _triangles(_mesh_of(bogie, "BogieGear"))
			for i in bogie.wheelset_count():
				near += _triangles(bogie.wheelset(i).mesh) if bogie.wheelset(i).visible else 0
			mid += _triangles(_mesh_of(bogie, "PlainWheels")) + 12
		var far := _triangles(car.levels()[2].mesh)
		print("T-310 triangles %s: near %d, middle %d, far %d" % [look, near, mid, far])
		assert_int(near).append_failure_message("%s near" % look).is_between(1500, _NEAR_LIMIT)
		assert_int(mid).append_failure_message("%s middle" % look).is_between(100, _MID_LIMIT)
		assert_int(far).append_failure_message("%s far" % look).is_between(10, _FAR_LIMIT)


func test_no_triangle_is_without_area_and_every_normal_has_unit_length_and_faces_its_side() -> void:
	for look in VehicleLook.ALL:
		var spec := _spec(look)
		var model := VehicleModel.of(spec)
		var meshes: Array[Mesh] = [model.body, model.detail, model.mid, model.far, VehicleRunningGear.wheelset(spec, look), VehicleRunningGear.plain_wheels(spec, look)]
		var gear := VehicleRunningGear.bogie(spec, look)
		if gear != null:
			meshes.append(gear)
		var flat := 0
		var bad_normal := 0
		var turned := 0
		for mesh in meshes:
			for surface in mesh.get_surface_count():
				var arrays := mesh.surface_get_arrays(surface)
				var v: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
				var n: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
				for i in range(0, v.size(), 3):
					var face := (v[i + 2] - v[i]).cross(v[i + 1] - v[i])
					if face.length() < 1e-7:
						flat += 1
					if face.dot(n[i] + n[i + 1] + n[i + 2]) < 0.0:
						turned += 1
					for k in 3:
						if absf(n[i + k].length() - 1.0) > 0.02:
							bad_normal += 1
		assert_int(flat).append_failure_message("%s: triangles without area" % look).is_equal(0)
		assert_int(turned).append_failure_message("%s: triangles that look away from their normals" % look).is_equal(0)
		assert_int(bad_normal).append_failure_message("%s: normals not of unit length" % look).is_equal(0)


## A seen-through body would show as a hole in a silhouette: from each side a ray across the car meets a face that looks to it. The rays run
## through the side view of every closed body between its raked ends: ahead of a raked windscreen there is only air.
func test_the_bodies_are_closed_seen_from_both_sides() -> void:
	for look: StringName in [&"emu_end", &"dmu_railcar", &"loco_electric", &"coach", &"tram_classic_end", &"tram_lowfloor_end", &"trolleybus"]:
		var spec := _spec(look)
		var mesh := VehicleModel.of(spec).body
		var faces := mesh.get_faces()
		for side: float in [-1.0, 1.0]:
			var missed := 0
			for i in 9:
				for y: float in [0.3, 0.5, 0.7]:
					var from := Vector3(side * 5.0, float(spec["floor_height_m"]) + float(spec["height_m"]) * y * 0.85, (i / 8.0 - 0.5) * float(spec["length_m"]) * 0.7 + 0.013)
					var hit := false
					for k in range(0, faces.size(), 3):
						if Geometry3D.ray_intersects_triangle(from, Vector3(-side, 0, 0), faces[k], faces[k + 1], faces[k + 2]) != null:
							if (faces[k + 2] - faces[k]).cross(faces[k + 1] - faces[k]).x * side > 0.0:
								hit = true
								break
					missed += 0 if hit else 1
			assert_int(missed).append_failure_message("%s, side %s" % [look, side]).is_equal(0)


func test_a_car_uses_at_most_six_materials_at_a_level_and_all_cars_share_them() -> void:
	var seen := {}
	for look in VehicleLook.ALL:
		var spec := _spec(look)
		var model := VehicleModel.of(spec)
		var own := {}
		for mesh: Mesh in [model.body, model.detail, model.mid, model.far, VehicleRunningGear.wheelset(spec, look)]:
			for surface in mesh.get_surface_count():
				own[mesh.surface_get_material(surface)] = true
		assert_int(own.size()).append_failure_message(look).is_less_equal(6)
		seen.merge(own)
	assert_int(seen.size()).is_less_equal(6)


func test_every_car_draws_in_no_more_calls_than_its_level_allows() -> void:
	for look in VehicleLook.ALL:
		var car: Car = auto_free(Car.from_spec(_spec(look, {"set_count": 2, "gap_m": 0.6}), 0))
		var calls := [0, 0, 0]
		for node: MeshInstance3D in car.find_children("*", "MeshInstance3D", true, false):
			if not node.is_visible_in_tree() and not node.visible:
				continue
			if node.mesh == null:
				continue
			for level in 3:
				# A node counts for a level when some distance of that level lies in its range.
				var from: float = [0.0, VehicleModel.MID_FROM_M, VehicleModel.FAR_FROM_M][level]
				var to: float = [VehicleModel.MID_FROM_M, VehicleModel.FAR_FROM_M, INF][level]
				var ends := node.visibility_range_end if node.visibility_range_end > 0.0 else INF
				if node.visibility_range_begin < to and ends > from:
					calls[level] += node.mesh.get_surface_count()
		print("T-310 draw calls %s: %s" % [look, calls])
		for level in 3:
			assert_int(calls[level]).append_failure_message("%s, level %d" % [look, level]).is_between(1, _CALLS[level])


# --- shared meshes ----------------------------------------------------------------------------------------------


func test_a_train_of_eight_equal_cars_builds_each_mesh_once() -> void:
	VehicleModel.forget_all()
	var before := VehicleModel.builds()
	var cars: Array = []
	for i in 8:
		cars.append(_spec(VehicleLook.WAGON_TANK))
	var train: TrainsetNode = auto_free(TrainsetNode.build({"trainset_id": "t276", "mode": "heavy_rail", "coupling_gap_m": 1.2, "cars": cars}))
	# The first and the last car differ from the six between them by the lamps and couplers of the train's ends.
	assert_int(VehicleModel.builds() - before).is_equal(3)
	for i in range(2, 7):
		assert_object(train.car(i).body().mesh).is_same(train.car(1).body().mesh)
		assert_object(train.car(i).levels()[1].mesh).is_same(train.car(1).levels()[1].mesh)
	var wheel := (train.car(0).bogie_front() as Bogie).wheelset(0).mesh
	for i in 8:
		for bogie: Bogie in [train.car(i).bogie_front(), train.car(i).bogie_rear()]:
			assert_object(bogie.wheelset(0).mesh).is_same(wheel)
			assert_object(bogie.wheelset(1).mesh).is_same(wheel)
	var again: TrainsetNode = auto_free(TrainsetNode.build({"trainset_id": "t276", "mode": "heavy_rail", "coupling_gap_m": 1.2, "cars": cars}))
	assert_int(VehicleModel.builds() - before).append_failure_message("a second equal train builds nothing").is_equal(3)
	assert_object(again.car(3).body().mesh).is_same(train.car(3).body().mesh)


# --- the wheels -------------------------------------------------------------------------------------------------


func test_the_wheels_turn_by_the_distance_over_the_radius() -> void:
	var car: Car = auto_free(Car.from_spec(_spec(VehicleLook.COACH), 0))
	var bogie := car.bogie_front() as Bogie
	var mark := Vector3(0, 0.46, 0)
	car.roll_to(0.0)
	assert_vector(bogie.wheelset(0).basis * mark).is_equal_approx(mark, Vector3.ONE * 1e-5)
	# A quarter turn: the top of the wheel goes to its front, the bogie's -Z, as the train moves along the rising station.
	car.roll_to(0.46 * PI * 0.5)
	for i in 2:
		assert_vector(bogie.wheelset(i).basis * mark).append_failure_message("wheelset %d" % i).is_equal_approx(Vector3(0, 0, -0.46), Vector3.ONE * 1e-5)
	# 100 000 whole turns down the line it stands as at the start, and half a turn more turns it over.
	car.roll_to(0.46 * TAU * 100000.0)
	assert_vector(bogie.wheelset(0).basis * mark).is_equal_approx(mark, Vector3.ONE * 1e-4)
	car.roll_to(0.46 * TAU * 100000.5)
	assert_vector(bogie.wheelset(0).basis * mark).is_equal_approx(-mark, Vector3.ONE * 1e-4)


func test_rolling_allocates_no_objects() -> void:
	var car: Car = auto_free(Car.from_spec(_spec(VehicleLook.EMU_END), 0))
	car.roll_to(1.0)
	var before := Performance.get_monitor(Performance.OBJECT_COUNT)
	for i in 1000:
		car.roll_to(float(i))
	assert_int(int(Performance.get_monitor(Performance.OBJECT_COUNT))).is_equal(int(before))


func test_a_road_vehicle_stands_on_two_axles_and_a_rail_car_on_four() -> void:
	var bus: Car = auto_free(Car.from_spec(_spec(VehicleLook.BUS), 0))
	assert_bool((bus.bogie_front() as Bogie).wheelset(1).visible).is_false()
	assert_float((bus.bogie_front() as Bogie).wheelset(0).position.z).is_equal_approx(0.0, 1e-6)
	var coach: Car = auto_free(Car.from_spec(_spec(VehicleLook.COACH), 0))
	assert_bool((coach.bogie_front() as Bogie).wheelset(1).visible).is_true()


# --- levels and layers --------------------------------------------------------------------------------------------


func test_the_levels_follow_each_other_without_a_gap_and_the_vr_look_starts_at_the_middle_one() -> void:
	var car: Car = auto_free(Car.from_spec(_spec(VehicleLook.EMU_END), 0))
	add_child(car)
	var levels := car.levels()
	assert_bool(car.body().visible).is_true()
	assert_float(car.body().visibility_range_end).is_equal(levels[1].visibility_range_begin)
	assert_float(levels[0].visibility_range_end).is_equal(levels[1].visibility_range_begin)
	assert_float(levels[1].visibility_range_end).is_equal(levels[2].visibility_range_begin)
	assert_float(levels[2].visibility_range_end).is_equal(0.0)
	Car.set_vr_levels(true, get_tree())
	assert_bool(car.body().visible).is_false()
	assert_bool(levels[0].visible).is_false()
	assert_float(levels[1].visibility_range_begin).is_equal(0.0)
	assert_bool((car.bogie_front() as Bogie).wheelset(0).visible).is_false()
	var later: Car = auto_free(Car.from_spec(_spec(VehicleLook.EMU_MID), 1))
	assert_bool(later.body().visible).append_failure_message("a car built in the VR look follows it").is_false()
	Car.set_vr_levels(false, get_tree())
	assert_bool(car.body().visible).is_true()
	assert_bool(later.body().visible).append_failure_message("a car outside the tree keeps its level until it is built again").is_false()
	remove_child(car)


## The cab view hides the body by its layer (T-161), so whatever moves with the body is on that layer too.
func test_the_details_and_the_other_levels_are_hidden_from_the_cab_with_the_body() -> void:
	var car: Car = auto_free(Car.from_spec(_spec(VehicleLook.TRAM_CLASSIC_END), 0))
	for node in car.levels():
		assert_int(node.layers).is_equal(Car.BODY_LAYER)
	var pose := Transform3D(Basis(Vector3.UP, 0.4), Vector3(3, 2, 1))
	car.apply_pose(pose, Transform3D.IDENTITY, Transform3D.IDENTITY)
	for node in car.levels():
		assert_vector(node.transform.origin).is_equal(pose.origin)


func test_a_raised_pantograph_reaches_under_the_contact_wire_and_a_lamp_glows_only_at_the_train_s_ends() -> void:
	var electric := VehicleModel.of(_spec(VehicleLook.LOCO_ELECTRIC, {"pantographs": 2, "set_count": 3}))
	assert_float(electric.detail.get_aabb().end.y).is_equal_approx(VehicleModel.CONTACT_WIRE_M - 0.02, 0.005)
	assert_array(_lit(electric, VehicleShape.HEAD)).is_equal([true, false])
	assert_array(_lit(electric, VehicleShape.TAIL)).append_failure_message("its rear is not the train's end").is_equal([false, false])
	var middle := VehicleModel.of(_spec(VehicleLook.EMU_MID, {"set_index": 1, "set_count": 3}))
	for slot: int in [VehicleShape.HEAD, VehicleShape.TAIL]:
		assert_array(_lit(middle, slot)).is_equal([false, false])
	var last := VehicleModel.of(_spec(VehicleLook.COACH, {"set_index": 2, "set_count": 3}))
	assert_array(_lit(last, VehicleShape.TAIL)).is_equal([false, true])


## Whether lamps of a slot burn at the car's front and at its rear. The leading car of a train is always the first one, whichever way it runs.
func _lit(model: VehicleModel, slot: int) -> Array[bool]:
	var ends: Array[bool] = [false, false]
	for mesh: Mesh in [model.body, model.detail]:
		for surface in mesh.get_surface_count():
			var arrays := mesh.surface_get_arrays(surface)
			var points: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
			var finish: PackedVector2Array = arrays[Mesh.ARRAY_TEX_UV2]
			var colours: PackedColorArray = arrays[Mesh.ARRAY_COLOR]
			for i in points.size():
				if roundi(finish[i].x) == slot and colours[i].a > 0.5:
					ends[0 if points[i].z < 0.0 else 1] = true
	return ends


# --- lamps, displays, bellows and liveries (T-310) ----------------------------------------------------------------


func test_white_lamps_burn_ahead_and_red_ones_behind() -> void:
	for look: StringName in [&"emu_end", &"dmu_railcar", &"loco_electric", &"tram_classic_end", &"tram_lowfloor_end", &"bus", &"trolleybus", &"service_car"]:
		var alone := VehicleModel.of(_spec(look))
		assert_array(_lit(alone, VehicleShape.HEAD)).append_failure_message("%s, white" % look).is_equal([true, false])
		assert_array(_lit(alone, VehicleShape.TAIL)).append_failure_message("%s, red" % look).is_equal([false, true])


func test_the_head_lamps_light_the_track_only_in_the_evening_and_only_from_the_leading_car() -> void:
	VehicleMaterials.set_evening(0.0, null)
	var lead: Car = auto_free(Car.from_spec(_spec(VehicleLook.EMU_END, {"set_count": 2}), 0))
	var tail: Car = auto_free(Car.from_spec(_spec(VehicleLook.EMU_END, {"set_index": 1, "set_count": 2}), 1))
	add_child(lead)
	add_child(tail)
	assert_object(lead.lamp()).append_failure_message("by day").is_null()
	VehicleMaterials.set_evening(1.0, get_tree())
	assert_bool(lead.lamp().visible).is_true()
	assert_float(lead.lamp().light_energy).is_greater(0.0)
	assert_object(tail.lamp()).append_failure_message("the last car").is_null()
	# The light shines ahead, along the car's -Z, and a little down.
	var ahead := -lead.lamp().transform.basis.z
	assert_float(ahead.z).is_less(-0.9)
	assert_float(ahead.y).is_less(0.0)
	assert_float(float(VehicleMaterials.of(VehicleShape.PAINT).get_shader_parameter("evening"))).is_equal(1.0)
	VehicleMaterials.set_evening(0.0, get_tree())
	assert_bool(lead.lamp().visible).is_false()
	remove_child(lead)
	remove_child(tail)


func test_the_evening_comes_as_the_sun_goes_down() -> void:
	assert_float(VehicleMaterials.evening_of(45.0)).is_equal(0.0)
	assert_float(VehicleMaterials.evening_of(VehicleMaterials.DAY_ABOVE_DEG)).is_equal(0.0)
	assert_float(VehicleMaterials.evening_of(6.0)).is_between(0.3, 0.7)
	assert_float(VehicleMaterials.evening_of(-10.0)).is_equal(1.0)


func test_a_display_shows_the_last_stop_that_has_a_name_else_the_train_s_own() -> void:
	var stops := [{"stop": {"name": "Alder Square"}}, {"stop": {"name": "Birch Yard"}}, {"stop": {"name": ""}}]
	assert_str(VehicleDisplay.last_stop(stops)).is_equal("Birch Yard")
	assert_str(VehicleDisplay.last_stop([])).is_empty()
	var train: TrainsetNode = auto_free(TrainsetNode.build({"trainset_id": "t", "name": "Unit 7", "cars": [_spec(VehicleLook.BUS)]}))
	var aspect := VehicleModel.of(train.car(0).spec()).display_aspect
	var shown := train.car(0).display()
	assert_object(shown.material_override).is_same(VehicleDisplay.material_of("Unit 7", aspect))
	train.set_destination("Birch Yard")
	assert_object(shown.material_override).is_same(VehicleDisplay.material_of("Birch Yard", aspect))
	train.set_destination("")
	assert_object(shown.material_override).is_same(VehicleDisplay.material_of("Unit 7", aspect))


func test_a_text_goes_on_one_line_then_on_two_and_then_ends_in_an_ellipsis() -> void:
	assert_int(VehicleDisplay.lines_of("Mill", 120).size()).is_equal(2)
	var two := VehicleDisplay.lines_of("Upper Orchard Terminal Station", 120)
	assert_int(two.size()).is_equal(3)
	assert_str("%s %s" % [two[1], two[2]]).is_equal("Upper Orchard Terminal Station")
	assert_str(String(VehicleDisplay.lines_of("Extraordinarilylongdestinationwithoutaspace", 100)[1])).ends_with("…")
	for text: String in ["Mill", "Upper Orchard Terminal Station", "Extraordinarilylongdestinationwithoutaspace"]:
		var lines := VehicleDisplay.lines_of(text, 120)
		for line: String in lines.slice(1):
			assert_float(VehicleDisplay.width_of(line, lines[0])).append_failure_message(line).is_less_equal(116.0)


func test_the_bellows_reach_from_one_car_s_end_to_the_next_one_s() -> void:
	var straight := Car.bend_between(Transform3D.IDENTITY, 5.0, Transform3D(Basis.IDENTITY, Vector3(0, 0, 10.6)), 5.0)
	assert_vector(straight.origin).is_equal_approx(Vector3(0, 0, 0.6), Vector3.ONE * 1e-5)
	assert_float(straight.basis.get_rotation_quaternion().get_angle()).is_equal_approx(0.0, 1e-3)
	# The next car stands turned by 8 degrees: its end's middle and direction are the bellows' other end.
	var next := Transform3D(Basis(Vector3.UP, deg_to_rad(8.0)), Vector3(0.4, 0, 10.6))
	var bent := Car.bend_between(Transform3D.IDENTITY, 5.0, next, 5.0)
	assert_vector(Vector3(0, 0, 5.0) + bent.origin).is_equal_approx(next * Vector3(0, 0, -5.0), Vector3.ONE * 1e-5)
	assert_float(rad_to_deg(bent.basis.get_rotation_quaternion().get_angle())).is_equal_approx(8.0, 1e-3)
	var cars := [_spec(VehicleLook.TRAM_LOWFLOOR_END), _spec(VehicleLook.TRAM_LOWFLOOR_MID)]
	var train: TrainsetNode = auto_free(TrainsetNode.build({"trainset_id": "t", "name": "T", "mode": "light_rail_tram", "coupling_gap_m": 0.6, "cars": cars}))
	assert_object(train.car(0).gangway().mesh).is_not_null()
	assert_object(train.car(1).gangway().mesh).append_failure_message("nothing follows the last car").is_null()
	var half := train.car(0).length() * 0.5
	var here := Transform3D(Basis(Vector3.UP, 0.3), Vector3(7, 1, 2))
	var behind := here * Transform3D(Basis(Vector3.UP, 0.1), Vector3(0.2, 0, half + train.car(1).length() * 0.5 + 0.6))
	train.car(0).apply_pose(here, Transform3D.IDENTITY, Transform3D.IDENTITY)
	train.car(1).apply_pose(behind, Transform3D.IDENTITY, Transform3D.IDENTITY)
	var node := train.car(0).gangway()
	var to: Vector3 = node.get_instance_shader_parameter(&"bend_to")
	assert_vector(node.transform * to).is_equal_approx(behind * Vector3(0, 0, -train.car(1).length() * 0.5), Vector3.ONE * 1e-4)


func test_a_classic_tram_s_skirt_hangs_between_its_wheels_and_arches_over_them() -> void:
	var spec := _spec(VehicleLook.TRAM_CLASSIC_END)
	var tram := VehicleModel.of(spec)
	var corners: PackedVector3Array = tram.detail.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
	var marks: PackedVector2Array = tram.detail.surface_get_arrays(0)[Mesh.ARRAY_TEX_UV2]
	var wheel := float(spec["wheel_diameter_m"]) * 0.5
	var lowest := INF
	var clear := INF
	for i in corners.size():
		if roundi(marks[i].x) != VehicleShape.LIVERY or corners[i].x < 0.9:
			continue
		for pivot: float in [-3.2, 3.2]:
			var along := absf(corners[i].z - pivot)
			lowest = minf(lowest, corners[i].y) if along < 0.8 else lowest
			for axle: float in [-0.95, 0.95]:
				clear = minf(clear, Vector2(corners[i].z - pivot - axle, corners[i].y - wheel).length())
	assert_float(lowest).append_failure_message("the skirt between the wheels").is_less(0.33)
	assert_float(clear).append_failure_message("the skirt's distance from an axle").is_greater(wheel + 0.05)


func test_a_stated_livery_wins_and_each_look_has_a_usual_one() -> void:
	assert_int(VehicleLivery.KEYS.size()).is_equal(6)
	for i in VehicleLivery.KEYS.size():
		assert_int(VehicleLivery.of({"livery": VehicleLivery.KEYS[i]}, VehicleLook.BUS)).is_equal(i)
	assert_int(VehicleLivery.of({"livery": "tartan"}, VehicleLook.COACH)).is_equal(VehicleLivery.LINED)
	assert_int(VehicleLivery.of({"livery": null}, VehicleLook.EMU_END)).is_equal(VehicleLivery.SWEEP)
	var car: Car = auto_free(Car.from_spec(_spec(VehicleLook.BUS, {"livery": "ribbon"}), 0))
	var worn: Vector4 = car.body().get_instance_shader_parameter(&"livery")
	assert_float(worn.y).is_equal(float(VehicleLivery.RIBBON))


func test_a_wagon_s_number_is_made_up_and_the_same_for_equal_wagons() -> void:
	var number := VehicleLettering.number_of(VehicleLook.WAGON_TANK, 0)
	assert_str(number).is_equal(VehicleLettering.number_of(VehicleLook.WAGON_TANK, 0))
	assert_str(number).is_not_equal(VehicleLettering.number_of(VehicleLook.WAGON_OPEN, 0))
	assert_int(number.length()).is_equal(7)
	assert_float(VehicleLettering.width_of("00", 0.7)).is_equal_approx(1.1, 1e-6)


# --- which look a car gets ----------------------------------------------------------------------------------------


func test_a_stated_look_wins_and_an_unknown_one_counts_as_unstated() -> void:
	assert_str(String(VehicleLook.of({"look": "coach", "mode": "light_rail_tram", "length_m": 9.0}))).is_equal("coach")
	assert_str(String(VehicleLook.of({"look": "spaceship", "mode": "trolleybus", "length_m": 12.0}))).is_equal("trolleybus")
	assert_str(String(VehicleLook.of({"look": null, "length_m": 25.0}))).is_equal("dmu_railcar")
	assert_str(String(VehicleLook.of({}))).is_equal("dmu_railcar")


func test_an_unstated_look_comes_from_the_mode_the_size_the_place_and_the_name() -> void:
	var cases := [
		[{"mode": "road_service", "length_m": 12.0}, "bus"],
		[{"mode": "road_service", "length_m": 5.0}, "service_car"],
		[{"mode": "light_rail_tram", "length_m": 14.0, "set_count": 1}, "tram_classic_end"],
		[{"mode": "light_rail_tram", "length_m": 8.5, "set_index": 0, "set_count": 3}, "tram_lowfloor_end"],
		[{"mode": "light_rail_tram", "length_m": 9.0, "set_index": 1, "set_count": 3}, "tram_lowfloor_mid"],
		[{"mode": "heavy_rail", "length_m": 26.0, "set_index": 1, "set_count": 3}, "emu_mid"],
		[{"mode": "heavy_rail", "length_m": 26.0, "set_index": 2, "set_count": 3}, "emu_end"],
		[{"mode": "heavy_rail", "length_m": 18.0, "name": "Diesel loco 1"}, "loco_diesel"],
		[{"mode": "heavy_rail", "length_m": 18.0, "name": "Lokomotiva"}, "loco_electric"],
		[{"mode": "heavy_rail", "length_m": 16.0, "name": "Car 4", "set_name": "Freight, tank wagon"}, "wagon_tank"],
		[{"mode": "heavy_rail", "length_m": 25.0, "name": "Coach 2", "set_name": "Loco + coaches"}, "coach"],
		[{"mode": "heavy_rail", "length_m": 25.0, "name": "Carpathian 5"}, "dmu_railcar"],
	]
	for item: Array in cases:
		assert_str(String(VehicleLook.of(item[0]))).append_failure_message(str(item[0])).is_equal(item[1])


func test_the_cabs_of_a_set_stand_at_its_ends() -> void:
	assert_array(VehicleLook.cabs({"set_index": 0, "set_count": 3}, VehicleLook.EMU_END)).is_equal([true, false])
	assert_array(VehicleLook.cabs({"set_index": 2, "set_count": 3}, VehicleLook.EMU_END)).is_equal([false, true])
	assert_array(VehicleLook.cabs({"set_index": 1, "set_count": 3}, VehicleLook.EMU_MID)).is_equal([false, false])
	assert_array(VehicleLook.cabs({"cab_ends": "both"}, VehicleLook.COACH)).is_equal([true, true])
	assert_array(VehicleLook.cabs({"cab_ends": "sideways"}, VehicleLook.COACH)).is_equal([false, false])


func test_every_catalogue_file_draws_as_the_look_it_states() -> void:
	var folder := ProjectSettings.globalize_path("res://").path_join(_CATALOGUE)
	var files := DirAccess.get_files_at(folder)
	assert_int(files.size()).is_greater_equal(10)
	for file in files:
		var spec: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(folder.path_join(file)))
		var train: TrainsetNode = auto_free(TrainsetNode.build(spec))
		for i in train.car_count():
			var stated := StringName((spec["cars"][i] as Dictionary).get("look", ""))
			assert_bool(stated in VehicleLook.ALL).append_failure_message("%s car %d: %s" % [file, i, stated]).is_true()
			assert_str(String(VehicleLook.of(train.car(i).spec()))).is_equal(String(stated))

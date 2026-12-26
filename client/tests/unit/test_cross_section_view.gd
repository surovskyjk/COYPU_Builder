extends GdUnitTestSuite
## The cross-section view (T-180, contract 1 and amendment 6): the newest station wins over sections in flight, every request carries a
## sequence number `max(previous + 1, ticks)`, the wheel steps by the spacing and Shift+wheel by 100 m, the scale stays from one station
## to the next and Fit refits, the track planes are drawn through the reply's rail heads (so a canted plane is tilted), the spacing to each
## target is a dimension with the reply's offset, a point's code shows under the pointer, and without a corridor the view says so.

const DESIGN := "design-x"

var _calls: Array = []
var _gate_open := true
var _released := 0
var _wide := false  # the fake's sections reach 12 m further left


func before_test() -> void:
	_calls = []
	_gate_open = true
	_released = 0
	_wide = false


## A reply of `corridor.section` at `station`: a track with two rail heads tilted by `roll_drop` (the right head that much lower), a
## formation, a slope to a daylight point, the ground, and one target 4 m to the left.
static func section_at(station: float, roll_drop := 0.0, flags := 0) -> Dictionary:
	return {
		"design_id": DESIGN, "station": station, "region": 0, "section_ref": "ref", "transition": 1.0, "roll": -0.05 if roll_drop > 0.0 else 0.0,
		"offset": [0.75, -0.75, 0.0, 3.5, 6.0, 4.75, 3.25], "height": [100.0, 100.0 - roll_drop, 99.2, 99.0, 97.5, 100.1, 100.1],
		"code": ["rail_head", "rail_head", "", "formation_edge", "daylight", "rail_head", "rail_head"],
		"key": ["rails.L.0", "rails.R.0", "formation.L.0", "formation.L.1", "daylight.L.0", "rails_2.L.0", "rails_2.R.0"],
		"plane": ["track", "track", "level", "level", "level", "track", "track"],
		"links": [[2, 3], [3, 4]], "link_code": ["formation", "slope"],
		"daylight_offset": [6.0, null], "daylight_height": [97.5, null], "daylight_kind": ["cut", ""],
		"ground_offset": [-10.0, -5.0, 0.0, 5.0, 10.0], "ground_height": [97.0, 97.2, null, 97.4, 97.6], "ground_h": null,
		"cut_area": 12.5, "fill_area": 3.25, "topsoil_area": 1.0, "flags": flags,
		"targets": [{"role": "other_track", "station": station, "offset": 4.0, "height": 100.1}],
		"parameters": {}, "terrain_revision": 1,
	}


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append([method, params.duplicate()])
	while not _gate_open:
		await get_tree().process_frame
	_released += 1
	var section := section_at(float(params["station"]))
	if _wide:
		(section["offset"] as Array)[4] = 18.0
		section["daylight_offset"] = [18.0, null]
	return ChecksFakes.envelope("res", section)


func _view() -> CrossSectionView:
	var view := CrossSectionView.new()
	view.size = Vector2(400.0, 300.0)
	add_child(view)
	auto_free(view)
	view.set_request(_request)
	view.show_design(DESIGN, true, 2.0)
	return view


func _stations() -> Array:
	return _calls.map(func(call: Array) -> float: return float((call[1] as Dictionary)["station"]))


## Amendment 6: while a request is in flight, the stations asked for are only kept; when it answers it is dropped and the newest station
## is fetched, so the view never shows an older station than the last asked for, and only two requests are sent for three stations.
func test_the_newest_station_wins_over_the_sections_in_flight() -> void:
	var view := _view()
	await get_tree().process_frame
	_gate_open = false
	view.request_station(100.0)
	await get_tree().process_frame
	view.request_station(110.0)
	view.request_station(120.0)
	assert_array(_stations()).is_equal([100.0])
	_gate_open = true
	await await_millis(100)
	for i in 5:
		await get_tree().process_frame
	assert_array(_stations()).is_equal([100.0, 120.0])
	assert_int(view.dropped_count()).is_equal(1)
	assert_float(view.station()).is_equal(120.0)
	assert_float(float(view.section()["station"])).is_equal(120.0)


## Amendment 6: the sequence number is `max(previous + 1, Time.get_ticks_usec())`, so it grows with every request even within one
## microsecond, and is never below the clock.
func test_the_sequence_number_grows_and_is_never_below_the_clock() -> void:
	var view := _view()
	await get_tree().process_frame
	var before := Time.get_ticks_usec()
	view.request_station(10.0)
	var first := view.last_sequence()
	view.request_station(11.0)
	view.request_station(12.0)
	assert_int(first).is_greater_equal(before)
	assert_int(view.last_sequence()).is_greater_equal(first + 2)


## Contract 1: the wheel steps by the corridor's spacing, Shift+wheel by 100 m, and the new station goes to the shared cursor.
func test_the_wheel_steps_by_the_spacing_and_shift_by_100_m() -> void:
	var view := _view()
	await get_tree().process_frame
	var stepped: Array = []
	view.station_stepped.connect(func(station: float) -> void: stepped.append(station))
	await view.request_station(500.0)
	var wheel := InputEventMouseButton.new()
	wheel.button_index = MOUSE_BUTTON_WHEEL_UP
	wheel.pressed = true
	view.canvas().gui_input.emit(wheel)
	await get_tree().process_frame
	wheel.shift_pressed = true
	view.canvas().gui_input.emit(wheel)
	await get_tree().process_frame
	var down := InputEventMouseButton.new()
	down.button_index = MOUSE_BUTTON_WHEEL_DOWN
	down.pressed = true
	view.canvas().gui_input.emit(down)
	await get_tree().process_frame
	assert_array(stepped).is_equal([502.0, 602.0, 600.0])
	assert_float(view.station()).is_equal(600.0)


## Contract 1: the scale stays from one station to the next, even for a section of another extent; Fit fits the section shown again, and
## so does a new size of the panel.
func test_the_scale_is_kept_across_stations_and_fit_refits() -> void:
	var view := _view()
	await get_tree().process_frame
	await view.request_station(100.0)
	await get_tree().process_frame
	var fitted := view.view_scale()
	assert_float(fitted).is_greater(0.0)
	view.fit()
	assert_float(view.view_scale()).is_equal_approx(fitted, 1e-9)
	_wide = true
	await view.request_station(200.0)
	assert_float(view.view_scale()).is_equal(fitted)
	view.fit_button().pressed.emit()
	var wide := view.view_scale()
	assert_float(wide).is_less(fitted)
	view.size = Vector2(800.0, 700.0)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_float(view.view_scale()).is_greater(wide)


## Contract 1: each track's plane is the line through its two rail heads from the reply, so a canted track's plane is tilted by exactly
## the reply's heights; the spacing to the target is a dimension carrying the reply's offset.
func test_the_track_planes_follow_the_rail_heads_and_the_spacing_is_dimensioned() -> void:
	var view := _view()
	await get_tree().process_frame
	view.show_design(DESIGN, true)
	view._show(section_at(300.0, 0.12), view.last_sequence())
	view.canvas().queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	var planes := view.drawn_planes()
	assert_int(planes.size()).is_equal(2)
	var points := view.drawn_points()
	var tilted := planes[0]
	var along := points[1] - points[0]
	var drawn := tilted[1] - tilted[0]
	assert_float(absf(along.normalized().cross(drawn.normalized()))).is_less(1e-4)
	assert_float(absf(along.y)).is_equal_approx(0.12 * view.view_scale(), 1e-3)
	var level := planes[1]
	assert_float(level[0].y).is_equal_approx(level[1].y, 1e-4)
	var dimensions := view.drawn_dimensions()
	assert_int(dimensions.size()).is_equal(1)
	assert_str(String(dimensions[0]["role"])).is_equal("other_track")
	assert_float(float(dimensions[0]["offset"])).is_equal(4.0)
	assert_str(String(dimensions[0]["text"])).is_equal(Fmt.length_m(4.0, 3))
	var span := (dimensions[0]["to"] as Vector2).x - (dimensions[0]["from"] as Vector2).x
	assert_float(absf(span)).is_equal_approx(4.0 * view.view_scale(), 1e-3)


## Contract 1: the point under the pointer shows its code, else its component key.
func test_a_point_shows_its_code_under_the_pointer() -> void:
	var view := _view()
	await get_tree().process_frame
	await view.request_station(100.0)
	await get_tree().process_frame
	await get_tree().process_frame
	var points := view.drawn_points()
	var motion := InputEventMouseMotion.new()
	motion.position = points[3] + Vector2(2.0, 1.0)
	view.canvas().gui_input.emit(motion)
	assert_int(view.hovered_point()).is_equal(3)
	assert_str(view.point_text(3)).is_equal("formation_edge")
	assert_str(view.point_text(2)).is_equal("formation.L.0")
	motion.position = Vector2(-500.0, -500.0)
	view.canvas().gui_input.emit(motion)
	assert_int(view.hovered_point()).is_equal(-1)


## Contract 1: without a corridor the view says so, offers Build corridor and sends nothing.
func test_without_a_corridor_the_view_says_so_and_offers_to_build_it() -> void:
	var view := _view()
	await get_tree().process_frame
	view.show_design(DESIGN, false)
	var asked := [0]
	view.build_requested.connect(func() -> void: asked[0] += 1)
	await view.request_station(100.0)
	assert_array(_calls).is_empty()
	assert_str(view.message()).is_equal("No corridor is built for this design yet.")
	assert_bool(view.build_button().visible).is_true()
	view.build_button().pressed.emit()
	assert_int(asked[0]).is_equal(1)
	view.show_design(DESIGN, true)
	await get_tree().process_frame
	assert_array(_stations()).is_equal([100.0])
	assert_str(view.message()).is_equal("")


## Amendment 1: inside a structure the footer says there are no earthworks; elsewhere it gives the reply's areas.
func test_the_footer_gives_the_areas_and_says_when_a_structure_clears_them() -> void:
	var text := CrossSectionView.footer_text(section_at(10.0))
	assert_str(text).contains("Cut %s m²" % Fmt.number(12.5, 2))
	assert_str(text).contains("Fill %s m²" % Fmt.number(3.25, 2))
	var inside := CrossSectionView.footer_text(section_at(10.0, 0.0, CrossSectionView.FLAG_STRUCTURE))
	assert_str(inside).contains("Inside a structure: no earthworks.")
	assert_str(inside).not_contains("Cut")


## T-203 Part B: the mode's gauge outline and each object's cut are drawn where the reply gives them, and an infringing cut
## is marked as one (drawn in the issue colour); a reply without them draws none.
func test_the_gauge_outline_and_the_object_cuts_are_drawn_from_the_reply() -> void:
	var view := _view()
	await get_tree().process_frame
	view.show_design(DESIGN, true)
	var reply := section_at(300.0)
	reply["gauge"] = [[-1.5, 100.1], [1.5, 100.1], [1.5, 101.1], [-1.5, 101.1]]
	reply["objects"] = [
		{"id": "mast", "infringes": true, "polygon": [[1.4, 100.2], [1.6, 100.2], [1.6, 103.0], [1.4, 103.0]]},
		{"id": "far", "infringes": false, "polygon": [[3.0, 100.2], [3.2, 100.2], [3.2, 103.0]]},
	]
	view._show(reply, view.last_sequence())
	view.canvas().queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(view.drawn_gauge().size()).is_equal(4)
	var cuts := view.drawn_cuts()
	assert_int(cuts.size()).is_equal(2)
	assert_str(String(cuts[0]["id"])).is_equal("mast")
	assert_bool(bool(cuts[0]["infringes"])).is_true()
	assert_bool(bool(cuts[1]["infringes"])).is_false()
	view._show(section_at(301.0), view.last_sequence())
	view.canvas().queue_redraw()
	await get_tree().process_frame
	assert_int(view.drawn_gauge().size()).is_equal(0)
	assert_int(view.drawn_cuts().size()).is_equal(0)


## T-203 Part B: the fit frames the gauge outline and every object cut too: an outline taller than the section, and a cut
## taller than the section, each stay inside the view after Fit.
func _fitted_with(gauge: Array, polygon: Array) -> CrossSectionView:
	var view := _view()
	await get_tree().process_frame
	await get_tree().process_frame
	view.show_design(DESIGN, true)
	var reply := section_at(300.0)
	reply["gauge"] = gauge
	reply["objects"] = [{"id": "mast", "infringes": false, "polygon": polygon}] if not polygon.is_empty() else []
	view._show(reply, view.last_sequence())
	view.fit()
	await get_tree().process_frame
	view.canvas().queue_redraw()
	await get_tree().process_frame
	return view


func _assert_inside(view: CrossSectionView, points: Array) -> void:
	assert_bool(view.canvas().size.x > 0.0 and view.canvas().size.y > 0.0).is_true()
	assert_float(view.view_scale()).is_greater(0.0)
	var inside := Rect2(Vector2.ZERO, view.canvas().size)
	for pair in points:
		assert_bool(inside.has_point(view.to_canvas(float(pair[0]), float(pair[1])))).is_true()


## T-314: Ctrl+wheel scales the section about the pointer and does not step the station; the middle button moves the picture.
func test_ctrl_wheel_zooms_at_the_pointer_and_the_middle_button_moves_the_picture() -> void:
	var view := _view()
	await get_tree().process_frame
	view.request_station(20.0)
	for frame in 5:
		await get_tree().process_frame
	var rail := view.to_canvas(0.75, 100.0)
	var before := view.view_scale()
	var wheel := InputEventMouseButton.new()
	wheel.button_index = MOUSE_BUTTON_WHEEL_UP
	wheel.pressed = true
	wheel.ctrl_pressed = true
	wheel.position = rail
	for turn in 12:
		view.canvas().gui_input.emit(wheel)
	assert_float(view.view_scale()).is_equal_approx(before * pow(CrossSectionView.ZOOM_STEP, 12), before * 1e-3)
	assert_vector(view.to_canvas(0.75, 100.0)).is_equal_approx(rail, Vector2.ONE * 0.05)
	assert_float(view.station()).is_equal(20.0)
	var drag := InputEventMouseMotion.new()
	drag.button_mask = MOUSE_BUTTON_MASK_MIDDLE
	drag.relative = Vector2(30.0, -12.0)
	view.canvas().gui_input.emit(drag)
	assert_vector(view.to_canvas(0.75, 100.0)).is_equal_approx(rail + drag.relative, Vector2.ONE * 0.05)
	view.fit()
	assert_float(view.view_scale()).is_equal_approx(before, 1e-6)


func test_the_fit_keeps_a_gauge_outline_taller_than_the_section_inside_the_view() -> void:
	var outline := [[-1.5, 100.0], [1.5, 100.0], [1.5, 112.0], [-1.5, 112.0]]
	var view := await _fitted_with(outline, [])
	_assert_inside(view, outline)


func test_the_fit_keeps_an_object_cut_taller_than_the_section_inside_the_view() -> void:
	var cut := [[1.0, 100.2], [1.2, 100.2], [1.2, 116.0], [1.0, 116.0]]
	var view := await _fitted_with([], cut)
	_assert_inside(view, cut)


# --- the areas and the changes (T-321, contract 6) ----------------------------------------------------------------

## A reply with the ballast bed as an area of 2.4 m² in the middle, and two beds half apart.
static func section_with_areas(station: float) -> Dictionary:
	var section := section_at(station)
	section["areas"] = [
		{"code": "sub_ballast", "area_m2": 3.0, "polygon": [[-3.0, 98.6], [3.0, 98.6], [3.0, 99.0], [-3.0, 99.0]]},
		{"code": "ballast", "area_m2": 2.4166, "polygon": [[-2.0, 99.0], [2.0, 99.0], [1.5, 99.8], [-1.5, 99.8]]}]
	section["parameters"] = {"bed_split": 0.4}
	return section


## The area under the pointer is named with its size in m², beside the point near it; outside the canvas nothing is named.
func test_the_area_under_the_pointer_is_named_with_its_size() -> void:
	var view := _view()
	await get_tree().process_frame
	view._show(section_with_areas(100.0), 1)
	await get_tree().process_frame
	await get_tree().process_frame
	view._hover_at(view._canvas_ring([[0.9, 99.4]])[0])
	assert_str(view.area_text(view.hovered_area())).is_equal("Ballast bed, 2.42 m²")
	view._hover_at(view._canvas_ring([[1.9, 98.75]])[0])
	assert_str(view.area_text(view.hovered_area())).is_equal("Sub-ballast, 3.00 m²")
	view._hover_at(view._canvas_ring([[0.0, 99.15]])[0])
	assert_int(view.hovered_point()).append_failure_message("a point near the pointer is named too").is_greater_equal(0)
	assert_int(view.hovered_area()).is_equal(1)
	view._hover_at(view._canvas_ring([[0.75, 100.0]])[0])
	assert_int(view.hovered_area()).is_equal(-1)
	view._hover_at(Vector2(NAN, NAN))
	assert_int(view.hovered_area()).is_equal(-1)
	# a bed two tracks share is named as the part under one of them, with the whole; two beds are each its own
	var shared := section_with_areas(100.0)
	(shared["areas"] as Array).append({"code": "ballast_2", "area_m2": 2.6, "polygon": [[-6.0, 99.0], [-2.0, 99.0], [-2.5, 99.8], [-5.5, 99.8]]})
	view._show(shared, 2)
	assert_str(view.area_text(1)).is_equal("Half of the common bed, 2.42 of 5.02 m²")
	assert_str(view.area_text(2)).is_equal("Half of the common bed, 2.60 of 5.02 m²")
	assert_str(view.area_text(0)).is_equal("Sub-ballast, 3.00 m²")
	shared["parameters"] = {"bed_split": 1.0}
	view._show(shared, 3)
	assert_str(view.area_text(2)).is_equal("Ballast bed, second track, 2.60 m²")


## The footer says what is changing at the station: a value between two points of its region's table, and the beds while they part.
func test_the_footer_says_what_is_changing_here() -> void:
	var table := [{"station": 90.0, "value": "1.7 m"}, {"station": 110.0, "value": "1.8 m"}]
	var regions := [{"parameter_profiles": {"ballast_crown": table, "bed_split": [{"station": 90.0, "value": "0"}, {"station": 110.0, "value": "1"}]}}]
	var here := CrossSectionView.footer_text(section_with_areas(100.0), regions)
	assert_str(here).contains("Crown width from axis is changing, here 1.75 m")
	var between := section_with_areas(93.7517)
	assert_str(CrossSectionView.footer_text(between, regions)).contains("here 1.7188 m")
	assert_str(here).contains("The ballast beds are parting, 40 % apart")
	assert_str(CrossSectionView._parting_text([[100.0, 1.0], [200.0, 0.0]], 150.0) % "50").is_equal("The ballast beds are joining, 50 % apart")
	assert_str(CrossSectionView._parting_text([], 150.0) % "50").is_equal("The ballast beds are 50 % apart")
	assert_str(here).append_failure_message("the split is said once").not_contains("bed_split")
	var still := section_with_areas(110.0)
	still["parameters"] = {"bed_split": 1.0}
	assert_str(CrossSectionView.footer_text(still, regions)).not_contains("changing")
	assert_str(CrossSectionView.footer_text(still, regions)).not_contains("parting")


## In a curve the footer names the bed's shape, and says a run-out with how far it is.
func test_the_footer_names_the_bed_in_a_curve() -> void:
	var curve := section_with_areas(100.0)
	curve["parameters"] = {"bed_split": 0.0, "bed_widening": 0.05, "bed_heaping": 0.1, "wider_l": 0.0, "wider_r": 0.05, "higher_l": 0.0, "higher_r": 0.1}
	assert_str(CrossSectionView.footer_text(curve)).contains("Ballast in a curve: widened and raised bed")
	curve["parameters"].merge({"wider_r": 0.048, "higher_r": 0.0}, true)
	assert_str(CrossSectionView.footer_text(curve)).contains("Ballast on the way to the widened bed, 4.8 of 5 cm wider")
	curve["parameters"].merge({"wider_r": 0.0}, true)
	assert_str(CrossSectionView.footer_text(curve)).not_contains("Ballast")

extends GdUnitTestSuite
## Structures in the cross-section (T-262, contract 3; acceptance criterion 5). A scripted backend answers `corridor.section` at a
## station on a bridge: its deck and a pier, as the server sends them. The view draws each part where its polygon lies, lists the
## structure in its legend, and a click on a part names the structure; the corridor editor hands it to the structure selector, which
## in the application is the Structures addon's [method StructureEditor.select_structure], the 3D pick's own.

const DESIGN := "design-x"
const BRIDGE := "bridge-1"
const STATION := 1000.0
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const DECK := [[-4.5, 199.2], [4.5, 199.2], [4.5, 198.7], [3.0, 197.2], [-3.0, 197.2], [-4.5, 198.7]]
const PIER := [[-2.5, 186.0], [2.5, 186.0], [2.5, 197.2], [-2.5, 197.2]]


func after_test() -> void:
	Session.selection().clear()


func _reply() -> Dictionary:
	return {"design_id": DESIGN, "station": STATION, "region": 0, "section_ref": "ref", "transition": 1.0, "roll": 0.0,
		"offset": [-3.0, 0.0, 3.0], "height": [199.2, 199.2, 199.2], "code": ["edge", "axis", "edge"],
		"key": ["formation.R.1", "formation.L.0", "formation.L.1"], "plane": ["level", "level", "level"], "links": [[0, 1], [1, 2]],
		"link_code": ["formation", "formation"], "link_parameters": [[], []], "daylight_offset": [null, null],
		"daylight_height": [null, null], "daylight_kind": ["", ""], "ground_offset": [-20.0, 20.0], "ground_height": [190.0, 190.0],
		"ground_h": 190.0, "cut_area": 0.0, "fill_area": 0.0, "topsoil_area": 0.0, "flags": 32, "targets": [], "parameters": {},
		"terrain_revision": 1, "notes": [], "structures": [
			{"id": BRIDGE, "name": "Bridge over the brook", "kind": "bridge", "family": "bridge_beam_spans_max30", "part": "deck",
				"material": "concrete", "polygon": DECK},
			{"id": BRIDGE, "name": "Bridge over the brook", "kind": "bridge", "family": "bridge_beam_spans_max30", "part": "pier",
				"material": "concrete", "polygon": PIER}]}


func _request(method: String, _params: Dictionary) -> IpcEnvelope:
	if method == "corridor.section":
		return ChecksFakes.envelope("res", _reply())
	return ChecksFakes.envelope("res", {})


func _view() -> CrossSectionView:
	var view := CrossSectionView.new()
	view.size = Vector2(310.0, 360.0)
	add_child(view)
	auto_free(view)
	view.set_request(_request)
	view.show_design(DESIGN, true, 1.0)
	await get_tree().process_frame
	await view.request_station(STATION)
	await get_tree().process_frame
	await get_tree().process_frame
	return view


func _click(view: CrossSectionView, at: Vector2) -> void:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	view.canvas().gui_input.emit(press)


func test_the_parts_are_drawn_where_their_polygons_lie_and_the_legend_lists_the_structure() -> void:
	var view := await _view()
	var drawn := view.drawn_structures()
	assert_int(drawn.size()).is_equal(2)
	assert_array(drawn.map(func(part: Dictionary) -> String: return String(part["part"]))).is_equal(["deck", "pier"])
	for k in 2:
		var polygon: Array = DECK if k == 0 else PIER
		var points: PackedVector2Array = drawn[k]["points"]
		assert_int(points.size()).is_equal(polygon.size())
		for i in polygon.size():
			var expected := view.to_canvas(float(polygon[i][0]), float(polygon[i][1]))
			assert_vector(points[i]).is_equal_approx(expected, Vector2.ONE * 1e-3)
	# the fit takes the pier's foot in: every part lies inside the canvas
	for part: Dictionary in drawn:
		for p: Vector2 in (part["points"] as PackedVector2Array):
			assert_bool(Rect2(Vector2.ZERO, view.canvas().size).has_point(p)).is_true()
	var legend := view.legend_rows()
	assert_int(legend.size()).is_equal(1)
	assert_str(String(legend[0]["text"])).is_equal("Bridge over the brook: concrete")
	assert_str(String(legend[0]["material"])).is_equal("concrete")
	var font := view.canvas().get_theme_default_font()
	var font_size := view.canvas().get_theme_default_font_size()
	assert_float(font.get_string_size(String(legend[0]["shown"]), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x).is_less(
		view.canvas().size.x)


func test_a_long_legend_row_is_cut_with_an_ellipsis_to_the_canvas() -> void:
	var font := ThemeDB.fallback_font
	var cut := CrossSectionView.fit_text("A very long structure name that runs on and on past the panel: concrete", font, 16, 120.0)
	assert_str(cut).ends_with("…")
	assert_float(font.get_string_size(cut, HORIZONTAL_ALIGNMENT_LEFT, -1, 16).x).is_less_equal(120.0)
	assert_str(CrossSectionView.fit_text("Short", font, 16, 120.0)).is_equal("Short")


func test_a_click_on_a_part_names_its_structure_and_a_click_on_a_link_still_names_the_link() -> void:
	var view := await _view()
	var structures: Array = []
	var links: Array = []
	view.structure_clicked.connect(func(id: String) -> void: structures.append(id))
	view.link_clicked.connect(func(index: int) -> void: links.append(index))
	_click(view, view.to_canvas(0.0, 190.0))  # inside the pier, below the deck
	_click(view, view.link_midpoint(1))
	_click(view, view.to_canvas(15.0, 195.0))  # beside the bridge: nothing
	assert_array(structures).is_equal([BRIDGE])
	assert_array(links).is_equal([1])
	assert_str(view.structure_at(view.to_canvas(-4.0, 198.9))).is_equal(BRIDGE)
	assert_str(view.structure_at(view.to_canvas(-10.0, 198.9))).is_equal("")


## A bored tunnel's lining is the family's face, around the track: it is drawn as an outline, the track inside it stays clickable as
## the links are, and a click inside the tunnel away from the lining names no structure.
func test_a_lining_around_the_track_is_drawn_as_its_outline_and_named_only_near_it() -> void:
	var lining := [[-4.0, 199.0], [4.0, 199.0], [4.5, 202.0], [0.0, 207.0], [-4.5, 202.0]]
	var reply := _reply()
	reply["offset"] = [-3.0, -0.75, 0.0, 0.75, 3.0]
	reply["height"] = [199.2, 200.0, 199.8, 200.0, 199.2]
	reply["code"] = ["edge", "rail_head", "axis", "rail_head", "edge"]
	reply["key"] = ["formation.R.1", "track.R.0", "formation.L.0", "track.L.0", "formation.L.1"]
	reply["plane"] = ["level", "track", "level", "track", "level"]
	reply["links"] = [[0, 2], [2, 4]]
	reply["structures"] = [{"id": "tunnel-1", "name": "Tunnel", "kind": "tunnel", "family": "tunnel_single_track", "part": "lining",
		"material": "concrete", "polygon": lining}]
	var view := await _view_of(reply)
	var drawn := view.drawn_structures()
	assert_int(drawn.size()).is_equal(1)
	assert_bool(bool(drawn[0]["encloses"])).is_true()
	assert_str(view.structure_at(view.to_canvas(0.0, 204.0))).is_equal("")  # inside the tunnel, metres from the lining
	assert_str(view.structure_at(view.to_canvas(0.0, 207.0))).is_equal("tunnel-1")  # on the crown
	assert_str(view.structure_at(view.to_canvas(4.25, 200.5))).is_equal("tunnel-1")  # on a side
	# the deck of the bridge holds no rail head: filled, and named anywhere inside
	var bridge := await _view()
	assert_bool(bridge.drawn_structures().all(func(part: Dictionary) -> bool: return not bool(part["encloses"]))).is_true()


func _view_of(reply: Dictionary) -> CrossSectionView:
	var view := CrossSectionView.new()
	view.size = Vector2(310.0, 360.0)
	add_child(view)
	auto_free(view)
	view.set_request(func(_method: String, _params: Dictionary) -> IpcEnvelope: return ChecksFakes.envelope("res", reply))
	view.show_design(DESIGN, true, 1.0)
	await view.request_station(STATION)
	await get_tree().process_frame
	await get_tree().process_frame
	return view


## A lining with a thickness is one part with a hole (T-294, F397): the ring is filled and named anywhere in the wall, and the track in
## its hole keeps its clicks.
func test_a_lining_with_a_hole_is_filled_as_a_ring_and_named_in_its_wall_only() -> void:
	var reply := _reply()
	reply["offset"] = [-3.0, -0.75, 0.0, 0.75, 3.0]
	reply["height"] = [199.2, 200.0, 199.8, 200.0, 199.2]
	reply["code"] = ["edge", "rail_head", "axis", "rail_head", "edge"]
	reply["key"] = ["formation.R.1", "track.R.0", "formation.L.0", "track.L.0", "formation.L.1"]
	reply["plane"] = ["level", "track", "level", "track", "level"]
	reply["links"] = [[0, 2], [2, 4]]
	reply["structures"] = [{"id": "tunnel-1", "name": "Tunnel", "kind": "tunnel", "family": "tunnel_single_track", "part": "lining",
		"material": "concrete", "polygon": [[-5.0, 198.0], [5.0, 198.0], [5.0, 208.0], [-5.0, 208.0]],
		"holes": [[[-4.0, 199.0], [4.0, 199.0], [4.0, 207.0], [-4.0, 207.0]]]}]
	var view := await _view_of(reply)
	var drawn := view.drawn_structures()
	assert_int(drawn.size()).is_equal(1)
	assert_bool(bool(drawn[0]["encloses"])).is_false()
	assert_int((drawn[0]["holes"] as Array).size()).is_equal(1)
	assert_str(view.structure_at(view.to_canvas(0.0, 203.0))).is_equal("")
	assert_str(view.structure_at(view.to_canvas(4.5, 203.0))).is_equal("tunnel-1")
	assert_str(view.structure_at(view.to_canvas(0.0, 207.5))).is_equal("tunnel-1")
	assert_str(view.structure_at(view.to_canvas(5.6, 203.0))).is_equal("")


func test_the_keyhole_ring_is_triangulated_to_the_area_less_the_hole() -> void:
	var outer := PackedVector2Array([Vector2(0, 0), Vector2(100, 0), Vector2(100, 80), Vector2(0, 80)])
	var hole := PackedVector2Array()
	for k in 40:
		hole.append(Vector2(50.0, 40.0) + Vector2.from_angle(TAU * k / 40.0) * 30.0)
	var hole_area := 0.5 * 40.0 * 30.0 * 30.0 * sin(TAU / 40.0)
	for turned: bool in [false, true]:
		var given := hole.duplicate()
		if turned:
			given.reverse()
		var holes: Array[PackedVector2Array] = [given]
		var ring := CrossSectionView.keyhole(outer, holes)
		var triangles := Geometry2D.triangulate_polygon(ring)
		assert_int(triangles.size()).is_equal((ring.size() - 2) * 3)
		var area := 0.0
		for k in range(0, triangles.size(), 3):
			var a := ring[triangles[k]]
			area += 0.5 * absf((ring[triangles[k + 1]] - a).cross(ring[triangles[k + 2]] - a))
		assert_float(area).is_equal_approx(8000.0 - hole_area, 0.5)


func test_a_section_without_structures_draws_none_and_has_no_legend() -> void:
	var view := CrossSectionView.new()
	view.size = Vector2(310.0, 360.0)
	add_child(view)
	auto_free(view)
	var plain := _reply()
	plain.erase("structures")
	view.set_request(func(_method: String, _params: Dictionary) -> IpcEnvelope: return ChecksFakes.envelope("res", plain))
	view.show_design(DESIGN, true, 1.0)
	await view.request_station(STATION)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_array(view.drawn_structures()).is_empty()
	assert_array(view.legend_rows()).is_empty()


## The click in the cross-section reaches the same selection the 3D pick makes: the corridor editor hands the structure's id to its
## selector, the Structures addon's [method StructureEditor.select_structure].
func test_the_corridor_editor_hands_a_clicked_structure_to_the_structure_editor_which_selects_it() -> void:
	var window_size := get_window().size
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600, 900)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	var structures := StructureEditor.new()
	add_child(structures)
	auto_free(structures)
	structures.setup(null, null, shell)
	structures.set_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"structures": [], "families": []}))
	add_child(structures.meshes())
	auto_free(structures.meshes())
	add_child(structures.tool())
	auto_free(structures.tool())
	var corridor := CorridorEditor.new()
	add_child(corridor)
	auto_free(corridor)
	corridor.setup(null, null, shell)
	corridor.set_request_override(_request)
	corridor.set_structure_selector(structures.select_structure)
	corridor.view().structure_clicked.emit(BRIDGE)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_STRUCTURE))
	assert_str(Session.selection().id()).is_equal(BRIDGE)
	for i in 5:
		await get_tree().process_frame
	get_window().size = window_size


## The fit leaves the legend its room (T-272): with one, two and three rows every part, the piers' feet included, is drawn above the
## legend's box, inside the canvas, and the section's middle lies in the middle of the space above the legend.
func test_the_fit_keeps_the_piers_feet_clear_of_a_legend_of_one_two_and_three_rows() -> void:
	var heights := PackedFloat32Array()
	for count in [1, 2, 3]:
		var reply := _reply()
		for extra in count - 1:
			var parts: Array = reply["structures"]
			parts.append({"id": "bridge-%d" % (extra + 2), "name": "Bridge %d" % (extra + 2), "kind": "bridge",
				"family": "bridge_beam_spans_max30", "part": "pier", "material": "concrete", "polygon": PIER})
		var view := CrossSectionView.new()
		view.size = Vector2(310.0, 360.0)
		add_child(view)
		auto_free(view)
		view.set_request(func(_method: String, _params: Dictionary) -> IpcEnvelope: return ChecksFakes.envelope("res", reply))
		view.show_design(DESIGN, true, 1.0)
		await get_tree().process_frame
		await view.request_station(STATION)
		view.fit()
		await get_tree().process_frame
		await get_tree().process_frame
		assert_int(view.legend_rows().size()).is_equal(count)
		var canvas_h := view.canvas().size.y
		var top := canvas_h - view.legend_height()
		var foot := -INF
		var head := INF
		for part: Dictionary in view.drawn_structures():
			for p: Vector2 in (part["points"] as PackedVector2Array):
				foot = maxf(foot, p.y)
				head = minf(head, p.y)
		assert_float(foot).append_failure_message("%d rows: the feet at %.1f, the legend's top at %.1f" % [count, foot, top]).is_less(top)
		assert_float(head).append_failure_message("%d rows" % count).is_greater(0.0)
		heights.append(view.legend_height())
	assert_float(heights[1]).is_greater(heights[0])
	assert_float(heights[2] - heights[1]).is_equal_approx(heights[1] - heights[0], 0.01)

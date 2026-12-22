extends GdUnitTestSuite
## Picking the corridor (T-260, contracts 4 to 6; acceptance criteria 4 to 6). The surfaces are real chunks with real pick shapes
## ([PickBodies] on their own physics layer), built from a scripted backend's blobs; the render origin is moved a few kilometres from
## the base point, so every position goes through [Origin]. The backend is a mock: the corridor runs east along the chunk's x axis with
## a 6 m formation and a fill slope each side 4 m down, at `1 : _ratio`, which an override of `fill_slope` changes.

const DESIGN := "design-p"
const CODES := ["slope", "top"]
const REF := "ref-slopes"
const ORIGIN := Vector3(3000.0, 0.0, -2000.0)
const STEP_M := 5.0
const CHUNK_M := 250.0
const DEPTH_M := 4.0
const HALF_M := 3.0
const STATION := 120.0
const TOL := 1e-3
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _calls: Array = []
var _ratio := 1.5
var _regions: Array = []


func before_test() -> void:
	_calls = []
	_ratio = 1.5
	_regions = [{"station_from": 0.0, "station_to": 500.0, "section_ref": REF, "bindings": {}, "parameter_overrides": {},
		"transition_m": 0.0, "daylight_surface": "stack"}]
	Origin.shift_to(ORIGIN.x, ORIGIN.y, ORIGIN.z)


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.selection().clear()
	for code: String in CODES:
		Session.layers().undefine(CorridorSurfaces.layer_of(code))
	Session.layers().undefine(CorridorSurfaces.LAYER_ID)


## The fill slope's run for the current ratio.
func _run() -> float:
	return DEPTH_M * _ratio


## Appends the quads of one face, from offset `o0` at height `h0` to `o1` at `h1`, every [constant STEP_M] over the chunk `index`.
func _face(index: int, o0: float, h0: float, o1: float, h1: float, vertices: PackedVector3Array, uvs: PackedFloat32Array,
		indices: PackedInt32Array) -> void:
	var start := CHUNK_M * index
	var s := start
	while s < start + CHUNK_M - 1e-9:
		var base := vertices.size()
		for corner: Vector3 in [Vector3(s, o0, h0), Vector3(s + STEP_M, o0, h0), Vector3(s + STEP_M, o1, h1), Vector3(s, o1, h1)]:
			vertices.append(Vector3(corner.x, corner.z, -corner.y))  # Godot axes: x along, y up, z = -offset
			uvs.append(corner.y)
			uvs.append(corner.x - start)
		indices.append_array(PackedInt32Array([base, base + 1, base + 2, base, base + 2, base + 3]))
		s += STEP_M


func _chunk(code: String, index: int, reply: IpcEnvelope) -> Dictionary:
	var vertices := PackedVector3Array()
	var uvs := PackedFloat32Array()
	var indices := PackedInt32Array()
	_face(index, HALF_M, 0.0, HALF_M + _run(), -DEPTH_M, vertices, uvs, indices)
	_face(index, -HALF_M, 0.0, -HALF_M - _run(), -DEPTH_M, vertices, uvs, indices)
	if code == "top":
		_face(index, -HALF_M, 0.0, HALF_M, 0.0, vertices, uvs, indices)
	var normals := PackedVector3Array()
	normals.resize(vertices.size())
	normals.fill(Vector3.UP)
	reply.blobs["vertices_%d" % index] = vertices
	reply.blobs["normals_%d" % index] = normals
	reply.blobs["uvs_%d" % index] = uvs
	reply.blobs["indices_%d" % index] = indices
	return {"chunk_index": index, "station_start": CHUNK_M * index, "station_end": CHUNK_M * (index + 1),
		"tile_origin": [ORIGIN.x, ORIGIN.y, ORIGIN.z], "vertex_count": vertices.size(), "index_count": indices.size()}


func _section_reply(station: float) -> Dictionary:
	var run := _run()
	return {"design_id": DESIGN, "station": station, "region": 0, "section_ref": REF, "transition": 1.0, "roll": 0.0,
		"offset": [-(HALF_M + run), -HALF_M, 0.0, HALF_M, HALF_M + run], "height": [196.0, 200.0, 200.0, 200.0, 196.0],
		"code": ["", "edge", "axis", "edge", ""], "key": ["daylight.R.fill.0", "formation.R.1", "formation.L.0", "formation.L.1",
		"daylight.L.fill.0"], "plane": ["level", "level", "level", "level", "level"], "links": [[1, 2], [2, 3], [3, 4], [1, 0]],
		"link_code": ["top", "top", "slope", "slope"], "link_parameters": [["half"], ["half"], ["fill_slope"], ["fill_slope"]],
		"daylight_offset": [HALF_M + run, -(HALF_M + run)], "daylight_height": [196.0, 196.0], "daylight_kind": ["fill", "fill"],
		"ground_offset": [-20.0, 20.0], "ground_height": [196.0, 196.0], "ground_h": 196.0, "cut_area": 0.0, "fill_area": 40.0,
		"topsoil_area": 0.0, "flags": 0, "targets": [], "parameters": {"half": HALF_M, "fill_slope": 1.0 / _ratio},
		"terrain_revision": 1, "notes": []}


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append([method, params.duplicate(true)])
	match method:
		"corridor.build":
			return ChecksFakes.envelope("res", {"design_id": DESIGN, "revision": 4, "section_count": 501, "recomputed": 501,
				"station_start": 0.0, "station_end": 500.0, "spacing_m": 1.0, "codes": CODES, "chunk_count": 2, "chunk_keys": [0, 1],
				"changed_chunks": null, "volumes": {}, "terrain_revision": 1, "notes": []})
		"corridor.surface_mesh":
			var reply := ChecksFakes.envelope("res", {})
			var chunks: Array = [_chunk(String(params["code"]), int(params["chunk_index"]), reply)]
			reply.result = {"design_id": DESIGN, "code": params["code"], "revision": 4, "stale": false, "chunk_count": 2, "chunks": chunks}
			return reply
		"corridor.volumes":
			return ChecksFakes.envelope("res", {"design_id": DESIGN, "revision": 4, "stale": false, "section_count": 501,
				"station_start": 0.0, "station_end": 500.0, "bin_m": 100.0, "volumes": {}, "bins": []})
		"corridor.section":
			return ChecksFakes.envelope("res", _section_reply(float(params["station"])))
		"design.get":
			return ChecksFakes.envelope("res", {"design_id": DESIGN, "section_regions": _regions.duplicate(true)})
		"section.get_text":
			return ChecksFakes.envelope("res", {"section_ref": REF, "name": "slopes", "title": "Slopes", "mode": "heavy_rail",
				"source": "builtin", "read_only": true, "text": "", "parameters": [
					{"name": "half", "expression": "3 m", "value": HALF_M, "unit": "m"},
					{"name": "fill_slope", "expression": "1:1.5", "value": 1.0 / 1.5, "unit": ""}]})
		"section.assign":
			_regions = (params["regions"] as Array).duplicate(true)
			var expression := String(((_regions[0] as Dictionary).get("parameter_overrides", {}) as Dictionary).get("fill_slope", "1:1.5"))
			_ratio = float(expression.split(":")[1])
			return ChecksFakes.envelope("res", {"design_id": DESIGN, "revision": 5, "regions": _regions.duplicate(true)})
	return ChecksFakes.envelope("res", {})


func _methods() -> Array:
	return _calls.map(func(call: Array) -> String: return String(call[0]))


func _editor(shell: UiShell = null) -> CorridorEditor:
	var editor := CorridorEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, shell)
	editor.set_request_override(_request)
	return editor


## A camera straight above the point of the left fill slope at `offset` (render space), looking down.
func _camera_above(offset: float) -> Camera3D:
	var camera := Camera3D.new()
	add_child(camera)
	auto_free(camera)
	camera.position = Vector3(STATION, 40.0, -offset)
	camera.look_at(Vector3(STATION, 0.0, -offset), Vector3.FORWARD)
	return camera


## The render point of the left slope at `offset` for the current ratio: base-relative, the tile origin plus the chunk's own point.
func _slope_point(offset: float) -> Vector3:
	var local := Vector3(STATION, -(offset - HALF_M) / _ratio, -offset)
	return Origin.local_of(PackedFloat64Array([ORIGIN.x + local.x, ORIGIN.y + local.y, ORIGIN.z + local.z]))


## Contract 4: a ray on the fill slope meets the slope's own pick shape (not `top`, which holds the same faces), and the hit is named by
## the chunk's UVs: the station, the offset and the side, with the origin moved 3.6 km from the base point. The shapes are made only
## when a ray comes near, and follow an origin shift at once.
func test_a_ray_on_the_fill_slope_picks_the_slope_at_its_station_and_offset() -> void:
	var editor := _editor()
	await editor.build(DESIGN)
	var surfaces := editor.surfaces()
	var mesh_node := surfaces.chunk("slope", 0).get_node("Mesh") as MeshInstance3D
	assert_object(mesh_node.get_node_or_null(NodePath(PickBodies.BODY_NAME))).is_null()
	var target := _slope_point(6.0)
	var hit := surfaces.pick_ray(target + Vector3(0.0, 40.0, 0.0), Vector3.DOWN)
	assert_str(String(hit.get("code", ""))).is_equal("slope")
	assert_float(float(hit["station"])).is_equal_approx(STATION, TOL)
	assert_float(float(hit["offset"])).is_equal_approx(6.0, TOL)
	assert_int(int(hit["side"])).is_equal(1)
	assert_vector(hit["position"] as Vector3).is_equal_approx(target, Vector3.ONE * TOL)
	var body := mesh_node.get_node_or_null(NodePath(PickBodies.BODY_NAME)) as StaticBody3D
	assert_object(body).is_not_null()
	assert_int(body.collision_layer).is_equal(PickBodies.LAYER_BIT)
	var base := Origin.render_to_base(hit["position"] as Vector3)
	assert_float(base[0]).is_equal_approx(ORIGIN.x + STATION, TOL)
	# the origin moves 1 km: the shapes move with their chunks in the same frame
	Origin.shift_to(ORIGIN.x + 1000.0, ORIGIN.y, ORIGIN.z)
	var moved := surfaces.pick_ray(_slope_point(6.0) + Vector3(0.0, 40.0, 0.0), Vector3.DOWN)
	assert_float(float(moved.get("station", -1.0))).is_equal_approx(STATION, TOL)
	assert_vector(moved["position"] as Vector3).is_equal_approx(_slope_point(6.0), Vector3.ONE * TOL)
	# the right slope, and the formation (only `top` holds it)
	var right := surfaces.pick_ray(Origin.local_of(PackedFloat64Array([ORIGIN.x + STATION, 40.0, ORIGIN.z + 6.0])), Vector3.DOWN)
	assert_str(String(right["code"])).is_equal("slope")
	assert_int(int(right["side"])).is_equal(-1)
	var middle := surfaces.pick_ray(Origin.local_of(PackedFloat64Array([ORIGIN.x + STATION, 40.0, ORIGIN.z])), Vector3.DOWN)
	assert_str(String(middle["code"])).is_equal("top")
	assert_float(float(middle["offset"])).is_equal_approx(0.0, TOL)


## A hidden code is not picked: with the slope's layer off, the same ray meets the finished ground.
func test_a_hidden_code_is_passed_through() -> void:
	var editor := _editor()
	await editor.build(DESIGN)
	Session.layers().set_visible(CorridorSurfaces.layer_of("slope"), false)
	var hit := editor.surfaces().pick_ray(_slope_point(6.0) + Vector3(0.0, 40.0, 0.0), Vector3.DOWN)
	assert_str(String(hit.get("code", ""))).is_equal("top")
	Session.layers().set_visible(CorridorSurfaces.LAYER_ID, false)
	assert_dict(editor.surfaces().pick_ray(_slope_point(6.0) + Vector3(0.0, 40.0, 0.0), Vector3.DOWN)).is_empty()
	Session.layers().set_visible(CorridorSurfaces.LAYER_ID, true)
	Session.layers().set_visible(CorridorSurfaces.layer_of("slope"), true)


## Contract 4: the hover strip is the picked code's faces within 10 m of the station on the picked side; it is drawn again only when the
## station moves by a metre or the code or the side changes.
func test_the_hover_strip_is_the_code_s_faces_on_its_side_within_ten_metres() -> void:
	var editor := _editor()
	await editor.build(DESIGN)
	var surfaces := editor.surfaces()
	surfaces.set_hover(surfaces.pick_ray(_slope_point(6.0) + Vector3(0.0, 40.0, 0.0), Vector3.DOWN))
	assert_str(surfaces.strip_code(CorridorSurfaces.HOVER_STRIP)).is_equal("slope")
	# the quads whose centres lie within 10 m of 120 m: 112.5, 117.5, 122.5 and 127.5 m, two triangles each, left side only
	assert_int(surfaces.strip_triangle_count(CorridorSurfaces.HOVER_STRIP)).is_equal(8)
	var strip := surfaces.chunk("slope", 0).get_node(NodePath(CorridorSurfaces.HOVER_STRIP)) as MeshInstance3D
	for vertex: Vector3 in (strip.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX] as PackedVector3Array):
		assert_float(vertex.z).is_less(0.0)  # left: z = -offset
		assert_float(absf(vertex.x - STATION)).is_less_equal(CorridorSurfaces.STRIP_HALF_M + STEP_M)
	surfaces.set_hover({})
	assert_int(surfaces.strip_triangle_count(CorridorSurfaces.HOVER_STRIP)).is_equal(0)


## Acceptance criterion 4: a click on the fill slope in the 3D view selects the corridor at that place with link code `slope`, its
## region found among the design's regions; the Inspector shows the place and `fill_slope`, the parameter that drives the slope; an
## edit there stores the region's override with `section.assign`, the corridor is built again, and the slope is the new one.
func test_a_click_on_the_fill_slope_selects_it_and_the_inspector_edits_its_fill_slope() -> void:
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
	var editor := _editor(shell)
	await editor.build(DESIGN)
	var field: ContextField = auto_free(ContextField.new())
	var camera := _camera_above(6.0)
	field.set_camera(camera)
	var picker: ContextPicker = auto_free(ContextPicker.new())
	picker.setup(field)
	picker.add_source(editor.pick)
	var screen := camera.unproject_position(_slope_point(6.0))
	picker.press(screen)
	picker.release(screen)
	var selection := Session.selection()
	assert_str(String(selection.kind())).is_equal(String(SelectionState.KIND_CORRIDOR))
	var detail := selection.detail()
	assert_str(String(detail["design_id"])).is_equal(DESIGN)
	assert_str(String(detail["link_code"])).is_equal("slope")
	assert_int(int(detail["region_id"])).is_equal(0)
	assert_int(int(detail["side"])).is_equal(1)
	assert_float(float(detail["station"])).is_equal_approx(STATION, 0.05)
	assert_str(editor.surfaces().strip_code(CorridorSurfaces.SELECTED_STRIP)).is_equal("slope")
	var section: CorridorInspectorSection = null
	for i in 30:
		await get_tree().process_frame
		section = editor.corridor_section()
		if section != null and section.load_count() > 0:
			break
	assert_object(section).is_not_null()
	assert_bool(shell.inspector_panel().content().is_ancestor_of(section)).is_true()
	assert_str(section.row_text("link")).contains("slope")
	assert_array(Array(section.drivers())).is_equal(["fill_slope"])
	assert_str(section.field("fill_slope").text).is_equal("1:1.5")
	var calls_before := _calls.size()
	var reply := await section.commit("fill_slope", "1:2")
	assert_str(reply.type).is_equal("res")
	var assign: Array = _calls.filter(func(call: Array) -> bool: return call[0] == "section.assign")
	assert_int(assign.size()).is_equal(1)
	assert_dict(((assign[0][1]["regions"] as Array)[0] as Dictionary)["parameter_overrides"]).is_equal({"fill_slope": "1:2"})
	for i in 30:
		await get_tree().process_frame
		if _methods().slice(calls_before).has("corridor.build") and not editor.is_building():
			break
	assert_bool(_methods().slice(calls_before).has("corridor.build")).is_true()
	assert_str(section.field("fill_slope").text).is_equal("1:2")
	# the slope is the new one: the same ray meets it where a 1:2 slope lies
	var again := editor.surfaces().pick_ray(_slope_point(6.0) + Vector3(0.0, 40.0, 0.0), Vector3.DOWN)
	assert_str(String(again["code"])).is_equal("slope")
	assert_float((again["position"] as Vector3).y).is_equal_approx(-1.5, TOL)  # 3 m out at 1:2, the origin's height 0
	get_window().size = window_size


## Acceptance criterion 5: a click on the slope's link in the cross-section selects the same place as the 3D pick at the view's
## station, and the 3D view draws it as the selected strip.
func test_a_click_on_a_link_of_the_cross_section_selects_the_same_place_and_the_3d_view_shows_it() -> void:
	var editor := _editor()
	await editor.build(DESIGN)
	var picked := editor.pick(_slope_point(6.0) + Vector3(0.0, 40.0, 0.0), Vector3.DOWN)
	(picked["select"] as Callable).call()
	var from_3d := Session.selection().detail()
	Session.selection().clear()
	assert_int(editor.surfaces().strip_triangle_count(CorridorSurfaces.SELECTED_STRIP)).is_equal(0)
	var view := editor.view()
	view.show_design(DESIGN, true, 1.0)
	await view.request_station(STATION)
	var slope := CrossSectionView.link_for(view.section(), "slope", 1, NAN)
	assert_int(slope).is_equal(2)
	view.link_clicked.emit(slope)
	var from_view := Session.selection().detail()
	for key: String in ["design_id", "link_code", "region_id", "side"]:
		assert_str(str(from_view[key])).append_failure_message(key).is_equal(str(from_3d[key]))
	assert_float(float(from_view["station"])).is_equal_approx(float(from_3d["station"]), 0.05)
	assert_str(editor.surfaces().strip_code(CorridorSurfaces.SELECTED_STRIP)).is_equal("slope")
	assert_int(editor.surfaces().strip_triangle_count(CorridorSurfaces.SELECTED_STRIP)).is_equal(8)
	assert_int(view.selected_link()).is_equal(slope)


## Contract 5: the view finds the link under a click by the drawn segments, and a left click on it emits [signal CrossSectionView.
## link_clicked] with its index; a click away from every link emits nothing.
func test_the_cross_section_names_the_link_under_a_click() -> void:
	var view := CrossSectionView.new()
	view.size = Vector2(480.0, 320.0)
	add_child(view)
	auto_free(view)
	view.set_request(_request)
	view.show_design(DESIGN, true, 1.0)
	await get_tree().process_frame
	await view.request_station(STATION)
	await get_tree().process_frame
	await get_tree().process_frame
	var clicked: Array = []
	view.link_clicked.connect(func(index: int) -> void: clicked.append(index))
	for index in 4:
		assert_int(view.link_at(view.link_midpoint(index))).is_equal(index)
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = view.link_midpoint(2)
	view.canvas().gui_input.emit(press)
	var away := press.duplicate() as InputEventMouseButton
	away.position = Vector2(2.0, 2.0)
	view.canvas().gui_input.emit(away)
	assert_array(clicked).is_equal([2])


## The Inspector's link is the one of the picked code on the picked side nearest the picked offset; a right-side pick names the right
## slope, and an edit for every region of a read-only section overrides each region of that section.
func test_the_inspector_takes_the_link_of_the_picked_side_and_every_region_takes_the_override() -> void:
	_regions.append({"station_from": 500.0, "station_to": 900.0, "section_ref": REF, "bindings": {}, "parameter_overrides": {},
		"transition_m": 0.0, "daylight_surface": "stack"})
	_regions.append({"station_from": 900.0, "station_to": 1000.0, "section_ref": "other", "bindings": {}, "parameter_overrides": {},
		"transition_m": 0.0, "daylight_surface": "stack"})
	var section := CorridorInspectorSection.new()
	add_child(section)
	auto_free(section)
	section.set_request(_request)
	await section.show_place({"design_id": DESIGN, "station": STATION, "link_code": "slope", "region_id": 0, "offset": -6.0, "side": -1})
	assert_int(section.link_index()).is_equal(3)
	assert_array(Array(section.drivers())).is_equal(["fill_slope"])
	section.scope_button().select(CorridorInspectorSection.SCOPE_ALL)
	var regions := section.overridden("fill_slope", "1:3")
	assert_dict((regions[0] as Dictionary)["parameter_overrides"]).is_equal({"fill_slope": "1:3"})
	assert_dict((regions[1] as Dictionary)["parameter_overrides"]).is_equal({"fill_slope": "1:3"})
	assert_dict((regions[2] as Dictionary)["parameter_overrides"]).is_empty()
	section.scope_button().select(CorridorInspectorSection.SCOPE_REGION)
	assert_dict((section.overridden("fill_slope", "1:3")[1] as Dictionary)["parameter_overrides"]).is_empty()
	# the file's own expression removes the override
	(_regions[0] as Dictionary)["parameter_overrides"] = {"fill_slope": "1:2"}
	await section.show_place(section.detail())
	assert_str(section.field("fill_slope").text).is_equal("1:2")
	assert_dict((section.overridden("fill_slope", "1:1.5")[0] as Dictionary)["parameter_overrides"]).is_empty()


## The selection keeps a corridor place's detail, and a new place at another station is a new selection.
func test_a_corridor_selection_holds_its_place() -> void:
	var state := SelectionState.new()
	var changes := [0]
	state.changed.connect(func() -> void: changes[0] += 1)
	var place := {"design_id": DESIGN, "station": 120.0, "link_code": "slope", "region_id": 0, "offset": 6.0, "side": 1}
	state.select_corridor(place)
	state.select_corridor(place)
	assert_int(changes[0]).is_equal(1)
	assert_str(String(state.kind())).is_equal(String(SelectionState.KIND_CORRIDOR))
	assert_dict(state.detail()).is_equal(place)
	var other := place.duplicate()
	other["station"] = 130.0
	state.select_corridor(other)
	assert_int(changes[0]).is_equal(2)
	state.select(SelectionState.KIND_STRUCTURE, "structure-1")
	assert_dict(state.detail()).is_empty()

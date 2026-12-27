extends GdUnitTestSuite
## The cables in the app (T-282, contract 8): the pieces the Draw route tool makes of its points, the scene of `cable.scene` placed
## through a render origin kilometres from the base point and shown with its layer and in X-ray, the Connect dialog, the table, the
## Inspector's sections, the section's drawing, and the ribbon with the group added. The backend is a mock.

const ORIGIN := Vector3(-2500.0, 0.0, 4000.0)
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const DESIGN := "design-a"
const TRENCH := "aaaa"
const PIPES := "bbbb"

var _calls: Array = []
var _snap := {}
var _refuse := false
var _with_route := true


func before_test() -> void:
	_calls.clear()
	_snap = {}
	_refuse = false
	_with_route = true
	Origin.clear_base_point()
	Origin.shift_to(ORIGIN.x, ORIGIN.y, ORIGIN.z)


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.selection().clear()
	Session.view().set_mode(ViewState.REALISTIC)
	Session.layers().undefine(CableMeshes.LAYER_ID)


static func _types() -> Array:
	return [
		{"name": "trench_cable", "sha256": TRENCH, "form": "trench", "description": "", "source": "builtin", "parameters": {}},
		{"name": "crossing_pipes", "sha256": PIPES, "form": "under_track", "description": "", "source": "builtin", "parameters": {}},
	]


static func _spec(cable_name: String) -> Dictionary:
	return {"route_id": "route-1", "system": "signalling", "name": cable_name, "type": "4 x 1", "cores": 4, "from_id": "cab-1", "to_id": "sig-1",
		"from_m": null, "to_m": null, "slack_m": 2.0, "extra_pct": 5.0, "current_a": 0.0}


func _list() -> Dictionary:
	if not _with_route:
		return {"revision": 1, "systems": CableText.SYSTEMS, "types": _types(), "routes": [], "cables": [], "objects": [], "issues": [], "not_checked": []}
	return {
		"revision": 1, "systems": CableText.SYSTEMS, "types": _types(),
		"routes": [{"id": "route-1", "guid": "", "name": "R1", "status": "new", "length_m": 480.0,
			"pieces": [
				{"kind": "along", "type": TRENCH, "alignment_id": DESIGN, "s_from": 100.0, "s_to": 580.0, "offset": 4.0, "y_from": 0.0, "y_to": 0.0,
					"points": [], "level": "track", "surface_z": -0.7, "parameters": {"depth_m": 1.0}},
				{"kind": "cross", "type": PIPES, "alignment_id": DESIGN, "s_from": 580.0, "s_to": 580.0, "offset": 0.0, "y_from": 4.0, "y_to": -4.0,
					"points": [], "level": "track", "surface_z": -0.7, "parameters": {}},
			],
			"stretches": [
				{"piece": 0, "form": "trench", "type_name": "trench_cable", "start": 0.0, "end": 480.0, "no_ground": false, "clipped": false},
				{"piece": 1, "form": "under_track", "type_name": "crossing_pipes", "start": 480.0, "end": 488.0, "no_ground": false, "clipped": false},
			]}],
		"cables": [{"id": "cable-1", "guid": "", "status": "new", "cable": _spec("W1"), "start": 0.0, "end": 100.0, "route_m": 100.0, "length_m": 109.2,
			"from_name": "feeding_cabinet", "to_name": "signal_post", "lead_from_m": 2.0, "lead_to_m": 1.0}],
		"objects": [
			{"id": "cab-1", "name": "feeding_cabinet", "role": "cabinet", "alignment_id": DESIGN, "station": 100.0},
			{"id": "sig-1", "name": "signal_post", "role": "signal", "alignment_id": DESIGN, "station": 200.0},
			{"id": "sig-2", "name": "signal_post", "role": "signal", "alignment_id": DESIGN, "station": 400.0},
			{"id": "lamp-1", "name": "street_lamp", "role": "lamp", "alignment_id": DESIGN, "station": 300.0},
		],
		"issues": [{"message": {"key": "", "args": {}, "message": "The cable W1 has an open end."}, "route_id": "route-1", "cable_id": "cable-1", "start": 0.0, "end": 0.0}],
		"not_checked": ["cables.cover.min"],
	}


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	if _refuse and method.begins_with("cable.") and method not in ["cable.list", "cable.scene"]:
		var error := ChecksFakes.envelope("err", {})
		error.error = {"code": "E_BAD_PARAMS", "message": "Refused.", "key": "", "args": {}}
		return error
	match method:
		"cable.list":
			return ChecksFakes.envelope("res", _list())
		"cable.scene":
			return _scene()
		"object.preview":
			return ChecksFakes.envelope("res", _snap)
		"cable.connect":
			return ChecksFakes.envelope("res", {"ids": ["cable-2"], "revision": 2})
	return ChecksFakes.envelope("res", {"id": "route-1", "ids": [], "revision": 2})


## A trough, a trench and a line of a signalling cable, each a corner at its origin, 100 m apart.
static func _scene() -> IpcEnvelope:
	var reply := ChecksFakes.envelope("res", {})
	var groups: Array = []
	var kinds := ["trough", "trench", "cable_lines"]
	for index in kinds.size():
		var lines: bool = kinds[index] == "cable_lines"
		groups.append({"kind": kinds[index], "route_id": "route-1", "origin": [ORIGIN.x + 100.0 * index, 1.0, ORIGIN.z], "vertex_count": 3,
			"index_count": 0 if lines else 3, "system": "signalling" if lines else ""})
		reply.blobs["vertices_%d" % index] = PackedVector3Array([Vector3.ZERO, Vector3(0, 0, 1)] if lines else [Vector3.ZERO, Vector3(1, 0, 0), Vector3(0, 0, 1)])
		if not lines:
			reply.blobs["normals_%d" % index] = PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP])
			reply.blobs["indices_%d" % index] = PackedInt32Array([0, 1, 2])
	reply.result = {"revision": 1, "groups": groups}
	return reply


func _editor() -> CableEditor:
	var view: SubViewport = auto_free(SubViewport.new())
	add_child(view)
	var editor: CableEditor = auto_free(CableEditor.new())
	add_child(editor)
	editor.setup(null, view, null)
	editor.set_request_override(_request)
	editor.set_designs_override([{"alignment_id": DESIGN, "name": "Main", "station_start": 0.0, "station_end": 800.0}])
	return editor


static func _stop(track: String, s: float, y: float, e: float, n: float) -> Dictionary:
	return {"track": track, "s": s, "y": y, "e": e, "n": n, "h": 0.0}


func test_the_pieces_follow_the_track_cross_it_and_join_the_open_ground() -> void:
	var stops: Array[Dictionary] = [
		_stop(DESIGN, 100.0, 4.0, 100.0, 4.0), _stop(DESIGN, 300.0, 4.6, 300.0, 4.6), _stop(DESIGN, 302.0, -5.0, 302.0, -5.0),
		_stop("", 0.0, 0.0, 330.0, -40.0), _stop("", 0.0, 0.0, 360.0, -60.0),
	]
	var pieces := CableRouteTool.pieces_of(stops, TRENCH, PIPES)
	var kinds := pieces.map(func(piece: Dictionary) -> String: return piece["kind"])
	assert_array(kinds).is_equal(["along", "cross", "along", "points"])
	assert_dict(pieces[0]).contains_key_value("offset", 4.0)
	assert_dict(pieces[0]).contains_key_value("s_to", 300.0)
	assert_dict(pieces[0]).contains_key_value("level", "track")
	assert_dict(pieces[1]).contains_key_value("type", PIPES)
	assert_dict(pieces[1]).contains_key_value("y_from", 4.0)
	assert_dict(pieces[1]).contains_key_value("y_to", -5.0)
	assert_dict(pieces[1]).contains_key_value("s_from", 300.0)
	assert_dict(pieces[2]).contains_key_value("offset", -5.0)
	assert_array(pieces[3]["points"] as Array).is_equal([[302.0, -5.0], [330.0, -40.0], [360.0, -60.0]])
	# Far from its track a piece takes the ground's level.
	stops = [_stop(DESIGN, 0.0, 9.0, 0.0, 9.0), _stop(DESIGN, 50.0, 9.0, 50.0, 9.0)]
	assert_str(String(CableRouteTool.pieces_of(stops, TRENCH, PIPES)[0]["level"])).is_equal("ground")
	stops = [stops[0]]
	assert_array(CableRouteTool.pieces_of(stops, TRENCH, PIPES)).is_empty()


func test_the_tool_snaps_its_points_sends_one_route_and_keeps_them_when_it_is_refused() -> void:
	var editor := _editor()
	await editor.start_route()
	assert_bool(editor.tool().is_active()).is_true()
	assert_str(editor.tool().route_type).is_equal(TRENCH)
	assert_str(editor.tool().crossing_type).is_equal(PIPES)
	for at: float in [100.0, 250.0]:
		_snap = {"seq": 1, "snap_kind": "track", "track_id": DESIGN, "s": at, "y": 4.0}
		editor.tool().set_pointer(at, 4.0, 0.0)
		assert_bool(editor.tool().click()).is_true()
	assert_bool(editor.tool().click()).override_failure_message("the same point twice").is_false()
	# The markers stand at the points, seen from an origin kilometres away.
	var marker := editor.tool().get_child(editor.tool().get_child_count() - 1) as Node3D
	assert_vector(marker.position).is_equal_approx(Vector3(250.0 - ORIGIN.x, 0.0, -4.0 - ORIGIN.z), Vector3.ONE * 0.01)
	_refuse = true
	await editor.finish_route()
	assert_int(editor.tool().stops().size()).is_equal(2)
	_refuse = false
	await editor.finish_route()
	assert_bool(editor.tool().is_active()).is_false()
	var sent := _calls.filter(func(entry: Dictionary) -> bool: return entry["method"] == "cable.add_route")
	assert_int(sent.size()).is_equal(2)
	assert_array(sent[1]["params"]["pieces"]).has_size(1)
	assert_str(Session.selection().id()).is_equal("route-1")


func test_a_refresh_during_another_waits_for_the_newest_list() -> void:
	var editor := _editor()
	editor.set_request_override(func(method: String, params: Dictionary) -> IpcEnvelope:
		await get_tree().process_frame
		return _request(method, params))
	var lists := func() -> int:
		return _calls.filter(func(entry: Dictionary) -> bool: return entry["method"] == "cable.list").size()
	var before: int = lists.call()
	editor.refresh()
	await editor.refresh()
	assert_int(int(lists.call()) - before).is_equal(2)
	assert_dict(editor.listed()).is_not_empty()


func test_the_scene_is_placed_and_what_lies_in_the_ground_shows_with_its_layer_or_in_xray() -> void:
	var editor := _editor()
	await editor.refresh()
	var meshes := editor.meshes()
	var above := meshes.get_node("Above")
	var below := meshes.get_node("Underground")
	assert_int(above.get_child_count()).is_equal(1)
	assert_int(below.get_child_count()).is_equal(2)
	assert_vector((below.get_child(1) as Node3D).position).is_equal_approx(Vector3(200.0, 1.0, 0.0), Vector3.ONE * 0.001)
	var line := below.get_child(1) as MeshInstance3D
	assert_object((line.material_override as StandardMaterial3D).albedo_color).is_equal(CableText.colour("signalling"))
	assert_bool(meshes.underground_shown()).is_false()
	Session.layers().set_visible(CableMeshes.LAYER_ID, true)
	assert_bool(meshes.underground_shown()).is_true()
	Session.layers().set_visible(CableMeshes.LAYER_ID, false)
	Session.view().set_mode(ViewState.XRAY)
	assert_bool(meshes.underground_shown()).is_true()
	Session.view().set_mode(ViewState.REALISTIC)
	assert_bool(meshes.underground_shown()).is_false()
	# Without a route the layer leaves the Layers panel, and the scene is cleared.
	_with_route = false
	await editor.refresh()
	assert_int(above.get_child_count() + below.get_child_count()).is_equal(0)
	assert_bool(Session.layers().layers().any(func(layer: Dictionary) -> bool: return layer["layer_id"] == CableMeshes.LAYER_ID)).is_false()


## Inside the train nothing that lies in the ground is drawn over the cab, and it is as it was after it.
func test_inside_the_train_nothing_buried_is_drawn() -> void:
	var editor := _editor()
	await editor.refresh()
	Session.layers().set_visible(CableMeshes.LAYER_ID, true)
	editor.set_inside_train(true)
	assert_bool(editor.meshes().underground_shown()).is_false()
	assert_bool((editor.meshes().get_node("Above") as Node3D).is_visible_in_tree()).is_true()
	Session.view().set_mode(ViewState.XRAY)
	await editor.refresh()
	assert_bool(editor.meshes().underground_shown()).is_false()
	Session.view().set_mode(ViewState.REALISTIC)
	editor.set_inside_train(false)
	assert_bool(editor.meshes().underground_shown()).is_true()
	await editor.start_route()
	editor.set_inside_train(true)
	assert_bool(editor.tool().visible).is_false()
	editor.set_inside_train(false)
	assert_bool(editor.tool().visible).is_true()
	editor.tool().cancel()


## An issue names its design, the route and the cable; a cable is where its route is drawn.
func test_the_element_of_an_issue_and_its_place() -> void:
	var editor := _editor()
	await editor.refresh()
	assert_str(editor.element_in([DESIGN, "route-1", "cable-1"])).is_equal("cable-1")
	assert_str(editor.element_in([DESIGN, "route-1", "gone"])).is_equal("route-1")
	assert_str(editor.element_in([DESIGN])).is_empty()
	for id: String in ["route-1", "cable-1"]:
		var place := editor.place_of(id)
		assert_float(float(place["size_m"])).is_equal_approx(101.0, 0.01)
		assert_float(Origin.length64(Origin.diff64(place["at"], PackedFloat64Array([ORIGIN.x + 50.5, 1.0, ORIGIN.z + 0.5])))).is_less(0.01)
	assert_dict(editor.place_of("gone")).is_empty()


## F435: a click in the 3D view selects the route it meets, one in the ground only while it is shown, and then over what is above it.
func test_a_click_on_a_route_in_the_view_selects_it() -> void:
	Session.selection().clear()
	var editor := _editor()
	var view := editor.meshes().get_viewport() as SubViewport
	view.size = Vector2i(800, 600)
	var camera := Camera3D.new()
	view.add_child(camera)
	camera.current = true
	await editor.refresh()
	var trough := editor.meshes().get_node("Above").get_child(0) as Node3D
	var trench := editor.meshes().get_node("Underground").get_child(0) as Node3D
	var down := func(at: Vector3) -> Dictionary: return editor.pick(at + Vector3(0.0, 20.0, 0.0), Vector3.DOWN)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	editor.meshes().set_underground(false)
	var hit: Dictionary = down.call(trough.global_position + Vector3(0.2, 0.0, 0.2))
	assert_float(float(hit["t"])).is_equal_approx(20.0, 1e-3)
	assert_bool(bool(hit["on_top"])).is_false()
	assert_dict(down.call(trench.global_position + Vector3(0.2, 0.0, 0.2))).is_empty()
	editor.meshes().set_underground(true)
	hit = down.call(trench.global_position + Vector3(0.2, 0.0, 0.2))
	assert_bool(bool(hit["on_top"])).is_true()
	# Beside it by less than six pixels, and by more.
	var pixel := 2.0 * 20.0 * tan(deg_to_rad(camera.fov) * 0.5) / 600.0
	assert_dict(down.call(trench.global_position + Vector3(-4.0 * pixel, 0.0, 0.3))).is_not_empty()
	assert_dict(down.call(trench.global_position + Vector3(-20.0 * pixel, 0.0, 0.3))).is_empty()
	# Nearer things, and the terrain over the trench, do not take the click.
	var field: ContextField = auto_free(ContextField.new())
	view.add_child(field)
	editor.meshes().set_underground(true)  # the field's new layers let the editor read the Cables layer again
	var picker: ContextPicker = auto_free(ContextPicker.new())
	picker.setup(field)
	var other := [0]
	picker.add_source(func(_from: Vector3, _direction: Vector3) -> Dictionary: return {"t": 5.0, "select": func() -> void: other[0] += 1})
	picker.add_source(editor.pick)
	picker.set_occluder(func(_from: Vector3, _direction: Vector3, _max_t: float) -> float: return 1.0)
	picker.click_ray(trench.global_position + Vector3(0.2, 20.0, 0.2), Vector3.DOWN)
	assert_int(other[0]).is_equal(0)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_CABLE))
	assert_str(Session.selection().id()).is_equal("route-1")
	Session.selection().clear()


func test_connect_counts_the_objects_on_the_range_and_sends_one_command() -> void:
	var editor := _editor()
	await editor.refresh()
	var dialog := editor.dialog()
	# the design the route runs along is chosen, not the list's first
	var other := {"alignment_id": "other", "name": "Other", "station_start": 0.0, "station_end": 800.0}
	dialog.show_lists(editor.listed(), [other] + editor.designs(), "route-1")
	assert_dict(dialog.params()).contains_key_value("alignment_id", DESIGN)
	assert_int(dialog.matched().size()).is_equal(2)
	assert_str(dialog.missing()).is_empty()
	(dialog.fields()["to"] as NumberField).set_value(250.0)
	assert_int(dialog.matched().size()).is_equal(1)
	assert_dict(dialog.params()).contains_key_value("cabinet_id", "cab-1")
	assert_dict(dialog.params()).contains_key_value("role", "signal")
	assert_dict(dialog.params()).contains_key_value("s_to", 250.0)
	_refuse = true
	await dialog.submit()
	assert_str((dialog.fields()["error"] as Label).text).is_equal("Refused.")
	_refuse = false
	await dialog.submit()
	var sent := _calls.filter(func(entry: Dictionary) -> bool: return entry["method"] == "cable.connect")
	assert_int(sent.size()).is_equal(2)
	(dialog.fields()["from"] as NumberField).set_value(700.0)
	(dialog.fields()["to"] as NumberField).set_value(710.0)
	assert_str(dialog.missing()).is_not_empty()
	assert_object(await dialog.submit()).is_null()


func test_the_table_lists_the_cables_and_the_issues_and_a_row_selects_its_cable() -> void:
	var editor := _editor()
	await editor.refresh()
	var table := editor.table()
	assert_str(table.item_of("route-1").get_text(CableTable.Column.NAME)).is_equal("R1")
	var row := table.item_of("cable-1")
	assert_str(row.get_text(CableTable.Column.SYSTEM)).is_equal("Signalling")
	assert_str(row.get_text(CableTable.Column.ENDS)).is_equal("feeding cabinet → signal post")
	assert_str(row.get_text(CableTable.Column.LENGTH)).is_equal(Fmt.number(109.2, 1))
	var texts := table.issue_texts()
	assert_int(texts.size()).is_equal(2)
	assert_str(texts[0]).contains("open end")
	row.select(CableTable.Column.NAME)
	assert_str(Session.selection().id()).is_equal("cable-1")
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_CABLE))


func test_the_section_edits_a_routes_pieces_and_a_cable() -> void:
	var editor := _editor()
	await editor.refresh()
	var host: VBoxContainer = auto_free(VBoxContainer.new())
	add_child(host)
	var section := editor.show_section(host, "route-1")
	(section.fields()["offset.0"] as NumberField).set_value(5.5)
	var change := section.change()
	assert_str(String(change[0])).is_equal("cable.set_route")
	assert_float(float(change[1]["pieces"][0]["offset"])).is_equal(5.5)
	assert_dict(change[1]["pieces"][0]["parameters"] as Dictionary).contains_key_value("depth_m", 1.0)
	assert_dict(change[1]["pieces"][1] as Dictionary).contains_key_value("type", PIPES)
	section = editor.show_section(host, "cable-1")
	(section.fields()["cores"] as NumberField).set_value(12.0)
	change = section.change()
	assert_str(String(change[0])).is_equal("cable.set")
	assert_dict(change[1]["cable"] as Dictionary).contains_key_value("cores", 12)
	assert_dict(change[1]["cable"] as Dictionary).contains_key_value("to_id", "sig-1")
	_refuse = true
	await section.apply_changes()
	assert_str(section.error_text()).is_equal("Refused.")


func test_a_section_draws_the_trench_and_a_cable_smaller_than_a_pixel_as_a_dot() -> void:
	var canvas: _Canvas = auto_free(_Canvas.new())
	canvas.parts = [
		{"id": "route-1", "part": "trench", "system": "", "polygon": [[3.8, 9.0], [4.2, 9.0], [4.2, 10.0], [3.8, 10.0]]},
		{"id": "cable-1", "part": "cable", "system": "signalling", "polygon": [[4.0, 9.1], [4.02, 9.1], [4.01, 9.12]]},
		{"id": "bad", "part": "tape", "system": "", "polygon": [[4.0, 9.1]]},
	]
	add_child(canvas)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_array(canvas.drawn).has_size(2)
	assert_array(Array(canvas.drawn[0]["points"] as PackedVector2Array)).has_size(4)
	assert_array(Array(canvas.drawn[1]["points"] as PackedVector2Array)).is_empty()
	assert_object(CableCuts.tint("cable", "signalling")).is_equal(CableText.colour("signalling"))


class _Canvas:
	extends Control

	var parts: Array = []
	var drawn: Array[Dictionary] = []

	func _draw() -> void:
		drawn = CableCuts.draw(self, parts, func(y: float, h: float) -> Vector2: return Vector2(y, -h) * 20.0 + Vector2(0.0, 300.0))


func test_the_group_joins_the_equip_tab_as_buttons_and_as_a_menu_in_the_compact_ribbon() -> void:
	var window_size := get_window().size
	get_window().size = Vector2i(1280, 720)
	var host := Control.new()
	host.size = Vector2(1280.0, 720.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	var ribbon := shell.ribbon()
	ribbon.add_group(Ribbon.SYSTEMS_GROUP, Ribbon.TAB_EQUIP, SystemsGroup.new())
	var group := CablesGroup.new()
	ribbon.add_group(Ribbon.CABLES_GROUP, Ribbon.TAB_EQUIP, group)
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		ribbon.set_active_tab(Ribbon.TAB_EQUIP)
		await get_tree().process_frame
		await get_tree().process_frame
		var width := ribbon.get_combined_minimum_size().x
		print("the Equip tab with the Cables group, %s: %.0f px" % [preset, width])
		assert_float(width).append_failure_message(String(preset)).is_less_equal(1280.0 - (Ribbon.FIT_SPARE_PX if preset == &"engineering" else 0.0))
		assert_bool(group.is_compact()).is_equal(preset == &"sandbox")
	shell.apply_preset(&"engineering")
	get_window().size = Vector2i(1920, 1080)
	host.size = Vector2(1920.0, 1080.0)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(group.is_compact()).is_false()
	assert_float(ribbon.get_combined_minimum_size().x).is_less_equal(1920.0 - Ribbon.FIT_SPARE_PX)
	var heard: Array[StringName] = []
	group.chosen.connect(func(command: StringName) -> void: heard.append(command))
	group.menu_button().get_popup().id_pressed.emit(1)
	assert_array(heard).is_equal([CablesGroup.CONNECT])
	get_window().size = window_size

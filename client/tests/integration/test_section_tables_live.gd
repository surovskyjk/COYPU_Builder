extends GdUnitTestSuite
## The section editor along the track against the real backend, in the whole application with real clicks (T-321, acceptance criterion 1):
## a double track has one region with the built-in double section; the region's parameters are opened in the Inspector, two ballast beds are
## made out of one over 50 m from the cursor on, and the cross-section shows the station in the middle of the change.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _WAIT_SEC := 60.0
const _MAIN_SCENE_PATH := "res://scene/main.tscn"
const _COYPU_FIXTURE_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _MESSAGES_RELATIVE_PATH := "../backend/packages/protocol/src/coypu_protocol/messages.py"
const _DOUBLE := "heavy_rail_ballasted_double"
const _SPACING_M := 4.0
const _WHERE_M := 5000.0
const _CZECH_DOUBLE := "cz_hr_double_60e2_b91s1"

var _main: Node
var _design := ""
var _station := 0.0
var _bindings := {}
var _previous_window := Vector2i.ZERO


func before() -> void:
	Backend.start()
	await _until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	if is_instance_valid(_main):
		_main.queue_free()
		await _frames(5)
	if _previous_window != Vector2i.ZERO:
		get_window().size = _previous_window
	for entry: Dictionary in Session.layers().layers():
		var layer_id := String(entry["layer_id"])
		if layer_id == CorridorSurfaces.LAYER_ID or layer_id.begins_with(CorridorSurfaces.LAYER_PREFIX):
			Session.layers().undefine(layer_id)
	Session.selection().clear()
	Session._drop_project_caches()
	Backend.shutdown()


## Whether this backend keeps a region's tables (T-320): its protocol names them.
static func _keeps_tables() -> bool:
	return FileAccess.get_file_as_string(ProjectSettings.globalize_path("res://").path_join(_MESSAGES_RELATIVE_PATH)).contains("parameter_profiles")


func _until(condition: Callable, timeout_s := _WAIT_SEC) -> bool:
	var started := Time.get_ticks_msec()
	while not bool(condition.call()) and Time.get_ticks_msec() - started < timeout_s * 1000.0:
		await get_tree().process_frame
	return bool(condition.call())


func _frames(count: int) -> void:
	for _frame in count:
		await get_tree().process_frame


## Coroutine. Waits until the view holds no node outside the tree: a changed track is built beside the scene and put in when it is whole.
## Its reading starts a moment after the edit's reply, so the view has to be at rest for a second. A node still loose after that was left behind.
func _nothing_loose() -> void:
	var rest := {"since": Time.get_ticks_msec()}
	var at_rest := func() -> bool:
		if not Node.get_orphan_node_ids().is_empty() or not Backend._pending_requests.is_empty():
			rest["since"] = Time.get_ticks_msec()
		return Time.get_ticks_msec() - int(rest["since"]) >= 1000
	assert_bool(await _until(at_rest)).append_failure_message("a node was left behind").is_true()


func _panel() -> SectionRegionsPanel:
	var panel: Variant = _main.corridor_editor().regions_panel()
	return panel if is_instance_valid(panel) else null


func _rows() -> RegionParameters:
	return _panel().parameters_node(0) if _panel() != null else null


## Coroutine. A click of the left button on what `find` gives, brought into the Inspector's view first.
func _press(find: Callable) -> void:
	await _frames(5)
	var control: Control = find.call()
	assert_object(control).is_not_null()
	var scroll: Node = control.get_parent()
	while scroll != null and not scroll is ScrollContainer:
		scroll = scroll.get_parent()
	if scroll != null:
		(scroll as ScrollContainer).ensure_control_visible(control)
	await _frames(3)
	control = find.call()
	assert_bool(control.is_visible_in_tree()).append_failure_message("%s is not shown" % control.name).is_true()
	var at := control.get_global_rect().get_center()
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	get_viewport().push_input(motion)
	await get_tree().process_frame
	for pressed: bool in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_LEFT
		event.pressed = pressed
		event.position = at
		event.global_position = at
		get_viewport().push_input(event)
	await get_tree().process_frame


## Coroutine. The application on Kralupy with a design, its parallel track, one region of the double section and its corridor. Made once.
func _scene() -> bool:
	if is_instance_valid(_main):
		return true
	if Backend.state() != Backend.State.READY:
		fail("the backend did not start")
		return false
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	_previous_window = get_window().size
	get_window().size = Vector2i(1280, 800)
	_main = (load(_MAIN_SCENE_PATH) as PackedScene).instantiate()
	get_tree().root.add_child(_main)
	var fixture := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH)
	assert_bool(await Session.import_coypu(fixture)).is_true()
	assert_bool(await _until(func() -> bool: return _main.is_scene_ready(), _READY_TIMEOUT_SEC * 4.0)).is_true()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, String(Session.alignments()[0]["alignment_id"]))
	await _main.alignment_editor().derive_selected()
	_design = Session.selection().id()
	var parallel := await Backend.request("design.add_parallel", {"reference_id": _design, "side": 1, "rule": {"d": _SPACING_M, "widening": []}})
	for pack: Dictionary in (await Backend.request("catalogue.bundled_packs", {})).result["packs"]:
		if String(pack["name"]) == "cz_rail":
			assert_str((await Backend.request("catalogue.import_pack", {"path": pack["path"], "activate": false})).type).is_equal("res")
	var section_ref := ""
	for row: Dictionary in (await Backend.request("section.list", {})).result.get("sections", []):
		if String(row["name"]) == _DOUBLE:
			section_ref = String(row["section_ref"])
	await _until(func() -> bool: return CorridorEditor.station_range(_design).y > 0.0)
	var range_m := CorridorEditor.station_range(_design)
	_station = roundf(range_m.x + _WHERE_M)
	# A stretch of 400 m is enough, and is built at once.
	var region := {"station_from": _station - 100.0, "station_to": _station + 300.0, "section_ref": section_ref,
		"bindings": {"other_track": String(parallel.result.get("design_id", ""))}}
	_bindings = region["bindings"]
	var assigned := await Backend.request("section.assign", {"design_id": _design, "regions": [region]})
	assert_str(assigned.type).append_failure_message(str(assigned.error)).is_equal("res")
	assert_str((await _main.corridor_editor().build(_design)).type).is_equal("res")
	Session.selection().clear()
	await _frames(5)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _design)
	return await _until(func() -> bool: return _panel() != null and not _panel().regions().is_empty())


## The parameters open with a click; a value found by the search and typed in its field is the region's; the cross-section names the
## ballast bed under the pointer with the backend's own size of it.
func test_a_parameter_is_found_and_the_bed_is_named_in_the_cross_section(timeout := 600000) -> void:
	if not await _scene():
		return
	EventBus.station_hovered.emit(_design, _station, &"test")
	await _press(func() -> Control: return _panel().find_child("OverridesToggle", true, false) as Control)
	assert_bool(await _until(func() -> bool: return _rows() != null and not _rows().plain_value("ballast_shoulder").is_empty())).is_true()
	assert_str(_rows().plain_value("ballast_shoulder")).is_equal("0.4 m")
	assert_int(_rows().mode_of("ballast_shoulder")).is_equal(RegionParameters.Mode.SECTION)
	var view: CrossSectionView = _main.corridor_editor().view()
	await _main.corridor_editor().set_panel_shown(true)
	await view.request_station(_station)
	var areas: Array = view.section()["areas"]
	assert_array(areas.map(func(area: Dictionary) -> String: return area["code"])).is_equal(["ballast", "ballast_2"])
	var before := float(areas[0]["area_m2"])
	assert_float(before).is_between(1.0, 5.0)
	# The edit redraws the Inspector: what is open stays open, and the row stays where it was.
	var scroll: ScrollContainer = _main.shell().panel(UiShell.PANEL_INSPECTOR).scroll()
	scroll.ensure_control_visible(_rows().row("ballast_shoulder"))
	await _frames(5)
	var place := scroll.scroll_vertical
	assert_int(place).is_greater(0)
	await _panel().set_override(0, "ballast_shoulder", "0.45 m")
	assert_bool(await _until(func() -> bool: return _rows() != null and _rows().mode_of("ballast_shoulder") == RegionParameters.Mode.SAME)).is_true()
	await _frames(60)
	assert_bool(_rows().is_group_shown(SectionParameterGroups.BALLAST)).is_true()
	assert_int(scroll.scroll_vertical).is_between(place - 40, place + 40)
	await view.request_station(_station)
	assert_float(float(view.section()["areas"][0]["area_m2"])).is_greater(before + 0.01)
	view._hover_at(view._canvas_ring([_middle(view.section()["areas"][0]["polygon"])])[0])
	assert_str(view.area_text(view.hovered_area())).contains(Fmt.number(float(view.section()["areas"][0]["area_m2"]), 2))
	await _panel().set_override(0, "ballast_shoulder", "")
	await _nothing_loose()


static func _middle(polygon: Array) -> Array:
	var sum := Vector2.ZERO
	for point: Array in polygon:
		sum += Vector2(float(point[0]), float(point[1])) / float(polygon.size())
	return [sum.x, sum.y]


## Two beds out of one: *Two tracks* is opened, *Split here* over 50 m is pressed at the cursor, and the cross-section half way says that
## the beds are parting; before the start there is one bed and after the end there are two.
@warning_ignore("unused_parameter")
func test_two_beds_are_made_out_of_one_over_fifty_metres(do_skip := not _keeps_tables(),
		skip_reason := "this backend keeps no tables of a region's parameters (T-320)", timeout := 600000) -> void:
	if not await _scene():
		return
	EventBus.station_hovered.emit(_design, _station, &"test")
	if _rows() == null:
		await _press(func() -> Control: return _panel().find_child("OverridesToggle", true, false) as Control)
	assert_bool(await _until(func() -> bool: return _rows() != null and _rows().glance(SectionParameterGroups.TWO_TRACKS) != null)).is_true()
	await _press(func() -> Control: return _rows().get_node("Groups/%s/Head/Toggle" % SectionParameterGroups.TWO_TRACKS) as Control)
	assert_bool(_rows().is_group_shown(SectionParameterGroups.TWO_TRACKS)).is_true()
	await _press(func() -> Control: return _rows().glance(SectionParameterGroups.TWO_TRACKS).part_button())
	assert_bool(await _until(func() -> bool: return _rows() != null and _rows().mode_of(SectionParameterGroups.BED_SPLIT) == RegionParameters.Mode.ALONG)) \
		.append_failure_message(_panel().error_text()).is_true()
	assert_array(_rows().points_of(SectionParameterGroups.BED_SPLIT).map(func(point: Dictionary) -> float: return float(point["station"]))) \
		.is_equal([_station, _station + BedGlance.OVER_M])
	await _main.corridor_editor().build(_design)
	await _main.corridor_editor().set_panel_shown(true)
	var view: CrossSectionView = _main.corridor_editor().view()
	for held: Array in [[-10.0, 0.0], [25.0, 0.5], [60.0, 1.0]]:
		view.request_station(_station + float(held[0]))
		var there := func() -> bool: return absf(float(view.section().get("station", NAN)) - _station - float(held[0])) < 1e-6
		assert_bool(await _until(there)).is_true()
		assert_float(float(view.section()["parameters"][SectionParameterGroups.BED_SPLIT])).is_equal_approx(float(held[1]), 1e-9)
		assert_bool(view.footer().text.contains(tr("The ballast beds are parting, %s %% apart") % "50")).is_equal(float(held[1]) == 0.5)
	await _nothing_loose()


## Coroutine. The region's parameters are open and read; the design's first region is over `region`'s fields.
func _open_with(region: Dictionary) -> void:
	var held: Dictionary = (await Backend.request("design.get", {"design_id": _design})).result["section_regions"][0]
	held = held.duplicate(true)
	held.merge({"bindings": _bindings, "parameter_overrides": {}, "parameter_profiles": {}}, true)
	held.merge(region, true)
	var assigned := await Backend.request("section.assign", {"design_id": _design, "regions": [held]})
	assert_str(assigned.type).append_failure_message(str(assigned.error)).is_equal("res")
	if assigned.type != "res":
		return
	await _until(func() -> bool: return _panel() != null and _panel()._stale == 0 and _panel().revision() >= int(assigned.result["revision"]))
	if _rows() == null:
		_panel().set_overrides_open(0, true)
	assert_bool(await _until(func() -> bool: return _rows() != null and not _rows().plain_value("bed_widening").is_empty())).is_true()


## An undo, and an edit by another connection, reach the open table at once, and the next edit is made on what they left; the dialog and the
## rows stay open over the Inspector's rebuild.
@warning_ignore("unused_parameter")
func test_an_undo_and_another_connections_edit_reach_the_open_table(do_skip := not _keeps_tables(),
		skip_reason := "this backend keeps no tables of a region's parameters (T-320)", timeout := 600000) -> void:
	if not await _scene():
		return
	EventBus.station_hovered.emit(_design, _station, &"test")
	await _open_with({})
	var points := [{"station": _station, "value": "0.4 m"}, {"station": _station + 30.0, "value": "0.45 m"}]
	(_panel()._state["open"] as Dictionary)["ballast_shoulder"] = true
	await _panel().set_points(0, "ballast_shoulder", points)
	await _panel().set_points(0, "ballast_shoulder", points + [{"station": _station + 60.0, "value": "0.5 m"}])
	await _frames(5)
	var rows := _rows()
	assert_int(rows.editor("ballast_shoulder").points().size()).is_equal(3)
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	assert_bool(await _until(func() -> bool: return _rows().editor("ballast_shoulder").points().size() == 2)).is_true()
	assert_object(_rows()).append_failure_message("the rows are the same after the Inspector's rebuild").is_same(rows)
	# an edit sent on the heels of an undo, before the undo's event is back, is made on what the undo left
	Backend.request("history.undo", {})
	await _panel().set_override(0, "berm_width", "3 m")
	var stored: Dictionary = (await Backend.request("design.get", {"design_id": _design})).result["section_regions"][0]
	assert_dict(SectionValues.overrides_of(stored)).is_equal({"berm_width": "3 m"})
	assert_dict(SectionValues.profiles_of(stored)).is_empty()
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	await _panel().set_points(0, "ballast_shoulder", points)
	await _frames(5)
	# another connection writes an override, and a value typed at once here keeps it
	var other: Dictionary = _panel().regions()[0].duplicate(true)
	other["parameter_overrides"] = {"ballast_top_depth": "0.21 m"}
	_panel().open_change("ballast_shoulder", 0)
	var dialog := _panel().change_dialog()
	var answered := await Backend.request("section.assign", {"design_id": _design, "regions": [other]})
	assert_str(answered.type).append_failure_message(str(answered.error)).is_equal("res")
	await _panel().set_override(0, "cut_slope", "1:2")
	assert_dict(SectionValues.overrides_of(_panel().regions()[0])).is_equal({"ballast_top_depth": "0.21 m", "cut_slope": "1:2"})
	EventBus.project_state_changed.emit()
	await _frames(20)
	assert_bool(is_instance_valid(dialog) and dialog.visible).append_failure_message("the dialog stays open").is_true()
	dialog.hide()
	await _nothing_loose()


## A value typed and, without Enter, a click on *Add at the cursor*: both are done, by the mouse as a person moves it.
@warning_ignore("unused_parameter")
func test_a_click_right_after_typing_is_done(do_skip := not _keeps_tables(),
		skip_reason := "this backend keeps no tables of a region's parameters (T-320)", timeout := 600000) -> void:
	if not await _scene():
		return
	var points := [{"station": _station, "value": "0.4 m"}, {"station": _station + 30.0, "value": "0.45 m"}]
	EventBus.station_hovered.emit(_design, _station + 60.0, &"test")
	await _open_with({"parameter_profiles": {"ballast_shoulder": points}})
	(_panel()._state["open"] as Dictionary)["ballast_shoulder"] = true
	_panel()._draw_rows()
	var button := func() -> Button: return _rows().editor("ballast_shoulder").find_child("AtCursor", true, false) as Button
	var scroll: ScrollContainer = _main.shell().panel(UiShell.PANEL_INSPECTOR).scroll()
	await _frames(5)
	scroll.ensure_control_visible(button.call())
	await _frames(3)
	var field := _rows().editor("ballast_shoulder").value_field(1)
	field.grab_focus()
	field.text = "0.5 m"
	var at: Vector2 = button.call().get_global_rect().get_center()
	for pressed: bool in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_LEFT
		event.pressed = pressed
		event.position = at
		event.global_position = at
		get_viewport().push_input(event)
		await get_tree().create_timer(0.11).timeout
	assert_bool(await _until(func() -> bool: return _rows().points_of("ballast_shoulder").size() == 3)).is_true()
	assert_array(_rows().points_of("ballast_shoulder").map(func(point: Dictionary) -> String: return point["value"])).is_equal(["0.4 m", "0.5 m", "0.5 m"])
	await _nothing_loose()


## Every parameter of every shipped section, the Czech ones too, survives *Same along the region*: the text the row writes is accepted, and
## the station has the same values after it.
@warning_ignore("unused_parameter")
func test_every_parameter_of_every_section_keeps_its_value(do_skip := not _keeps_tables(),
		skip_reason := "this backend keeps no tables of a region's parameters (T-320)", timeout := 600000) -> void:
	if not await _scene():
		return
	EventBus.station_hovered.emit(_design, _station, &"test")
	await _open_with({})
	var sections := 0
	var checked := 0
	for listed: Dictionary in (await Backend.request("section.list", {})).result["sections"]:
		var ref: Variant = listed.get("section_ref")
		if ref == null:
			continue
		var held: Dictionary = _panel().regions()[0].duplicate(true)
		held.merge({"section_ref": ref, "bindings": _bindings, "parameter_overrides": {}, "parameter_profiles": {}}, true)
		if not (listed.get("roles", []) as Array).has(SectionRegionsPanel.OTHER_TRACK_ROLE):
			held["bindings"] = {}
		var assigned := await Backend.request("section.assign", {"design_id": _design, "regions": [held]})
		if assigned.type != "res":
			fail("%s: %s" % [listed["name"], assigned.error])
			continue
		var values := {}
		for row: Dictionary in (await Backend.request("section.get_text", {"section_ref": ref})).result["parameters"]:
			values[String(row["name"])] = row
		var before: Dictionary = (await Backend.request("corridor.section", {"design_id": _design, "station": _station})).result["parameters"]
		var texts := {}
		for parameter: String in values:
			texts[parameter] = RegionParameters.section_value(values[parameter], parameter, before)
			assert_str(String(texts[parameter])).append_failure_message("%s of %s" % [parameter, listed["name"]]).is_not_empty()
			if not SectionParameterGroups.TYPES.has(parameter):
				var again := SectionValues.stored(SectionValues.shown(String(texts[parameter])))
				assert_float(SectionValues.number_of(again)).append_failure_message("%s: %s" % [parameter, again]).is_equal_approx(float(before[parameter]), 1e-5)
				texts[parameter] = again
		held["parameter_overrides"] = texts
		var kept := await Backend.request("section.assign", {"design_id": _design, "regions": [held]})
		assert_str(kept.type).append_failure_message("%s: %s" % [listed["name"], kept.error]).is_equal("res")
		var after: Dictionary = (await Backend.request("corridor.section", {"design_id": _design, "station": _station})).result["parameters"]
		for parameter: String in before:
			assert_float(float(after[parameter])).append_failure_message("%s of %s" % [parameter, listed["name"]]).is_equal_approx(float(before[parameter]), 1e-5)
			checked += 1
		sections += 1
	assert_int(sections).is_equal(13)
	assert_int(checked).is_greater(400)
	await _nothing_loose()


## The user's own case: a double track of the Czech section with welded rail, in a curve so tight that its bed is widened and raised. The line
## under the switch and the cross-section both say it, on the way there too, and the bed's part is named with the whole.
@warning_ignore("unused_parameter")
func test_the_bed_of_a_welded_double_track_is_named_in_its_curve(do_skip := not _keeps_tables(),
		skip_reason := "this backend keeps no tables of a region's parameters (T-320)", timeout := 600000) -> void:
	if not await _scene():
		return
	var section_ref := ""
	for row: Dictionary in (await Backend.request("section.list", {})).result["sections"]:
		if String(row["name"]) == _CZECH_DOUBLE:
			section_ref = String(row["section_ref"])
	var curve := {}
	for held in SectionRegionsPanel.curves_of((await Backend.request("design.get", {"design_id": _design})).result):
		if curve.is_empty() or float(held["radius"]) < float(curve["radius"]):
			curve = held
	var radius := float(curve["radius"])
	var middle := roundf((float(curve["sc_m"]) + float(curve["cs_m"])) * 0.5)
	# The line's own curve is wider than the limits, so the region raises them above it, as another rule would.
	var limits := {"radius_basic": "%d m" % ceili(radius * 1.6), "radius_widened": "%d m" % ceili(radius * 1.3)}
	EventBus.station_hovered.emit(_design, middle, &"test")
	await _open_with({"station_from": float(curve["ts_m"]) - 100.0, "station_to": float(curve["st_m"]) + 100.0, "section_ref": section_ref,
		"parameter_overrides": limits})
	var line := func() -> BedGlance: return _rows().glance(SectionParameterGroups.BALLAST)
	assert_bool(_rows().switch_button("welded_rail", "Yes").button_pressed).is_true()
	assert_bool(await _until(func() -> bool: return line.call().line_text().contains(tr("widened and raised bed")))).append_failure_message(
		line.call().line_text()).is_true()
	assert_str(line.call().line_text()).contains(Fmt.length_m(radius, 0))
	assert_str((await _main.corridor_editor().build(_design)).type).is_equal("res")
	await _main.corridor_editor().set_panel_shown(true)
	var view: CrossSectionView = _main.corridor_editor().view()
	await view.request_station(middle)
	assert_str(view.footer().text).contains(tr("Ballast in a curve: %s") % tr("widened and raised bed"))
	var areas: Array = view.section()["areas"]
	assert_str(view.area_text(0)).contains(Fmt.number(float(areas[0]["area_m2"]) + float(areas[1]["area_m2"]), 2))
	# along the transition the shape changes over the run-out: somewhere it is on the way, and both say so with the same words
	var said := ""
	for station in range(int(float(curve["ts_m"])) - 10, int(middle)):
		var at: Dictionary = (await _main.corridor_editor()._send("corridor.section", {"design_id": _design, "station": float(station)})).result["parameters"]
		if not BedGlance.run_out_text(at).is_empty():
			said = BedGlance.run_out_text(at)
			EventBus.station_hovered.emit(_design, float(station), &"test")
			break
	assert_str(said).contains("cm")
	assert_bool(await _until(func() -> bool: return line.call().line_text().contains(said))).append_failure_message(line.call().line_text()).is_true()
	assert_bool(await _until(func() -> bool: return view.footer().text.contains(said))).append_failure_message(view.footer().text).is_true()
	EventBus.station_hovered.emit(_design, middle, &"test")
	await _press(func() -> Control: return _rows().switch_button("welded_rail", "No"))
	assert_bool(await _until(func() -> bool: return line.call().line_text().contains(tr("basic bed, since the track is jointed")))).append_failure_message(
		line.call().line_text()).is_true()
	await _nothing_loose()

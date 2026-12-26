class_name SectionTablesCapture
extends RefCounted
## The pictures of the section editor along the track (T-321, scenarios `section_tables_*`), driven by [CaptureDriver]: a double track with
## one section region, its corridor built, then the region's parameters in the Inspector: the ballast bed's group, the search, the dialog
## *Change from here to there*, the table and graph of a wider crown, two ballast beds that part, the cross-section panel with the
## ballast bed under the pointer, and the bed of welded rail in a curve and on the way into it.

const CHECK := "section_tables"
const SPACING_M := 4.0

var _driver: CaptureDriver
var _main: Node
var _shell: UiShell
var _corridor: CorridorEditor
var _design := ""


func _init(driver: CaptureDriver, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell
	_corridor = main.corridor_editor()


## Coroutine. Runs the block `{section, parameter, search, to, station, stay_m, preset, curve_radius_m}`.
func run(block: Dictionary) -> void:
	if not await _made(String(block["section"])):
		return
	var parameter := String(block["parameter"])
	var station := float(block["station"])
	_shell.apply_preset(StringName(block["preset"]))
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_CONSTRUCT)
	_shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
	Session.selection().clear()
	await _driver._frames(5)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _design)
	await _driver._wait_until(func() -> bool: return _panel() != null and not _panel().regions().is_empty(), 20.0)
	EventBus.station_hovered.emit(_design, station, &"capture")
	_panel().set_overrides_open(0, true)
	await _shown(func() -> Control: return _rows().search_field(), "section_tables_parameters")
	_rows().search_field().text = String(block["search"])
	_rows().search_field().text_changed.emit(String(block["search"]))
	_driver._record_check(CHECK, "section_tables_search", _rows().row(parameter).is_visible_in_tree(), {"found": parameter})
	await _shown(func() -> Control: return _rows().search_field(), "section_tables_search")
	_rows().search_field().text = ""
	_rows().search_field().text_changed.emit("")
	_panel().open_change(parameter, 0)
	var dialog := _panel().change_dialog()
	for typed: Array in [["To", String(block["to"])], ["Over", "5"], ["Stay", Fmt.number(float(block["stay_m"]), 0)]]:
		var edit := dialog.field(typed[0]) as LineEdit
		edit.text = typed[1]
		edit.text_changed.emit(typed[1])
	await _driver._frames(20)
	await _driver._shot_png("section_tables_dialog", CHECK)
	await dialog.accept()
	_driver._record_check(CHECK, "section_tables_dialog", dialog.error_text().is_empty(), {"error": dialog.error_text()})
	dialog.hide()
	await _driver._wait_until(func() -> bool: return _rows() != null and _rows().editor(parameter) != null, 20.0)
	EventBus.station_hovered.emit(_design, station + 3.0, &"capture")
	await _shown(func() -> Control: return _rows().row(parameter), "section_tables_table")
	_rows().set_group_open(SectionParameterGroups.BALLAST, false)
	_rows().set_group_open(SectionParameterGroups.TWO_TRACKS, true)
	EventBus.station_hovered.emit(_design, station + 200.0, &"capture")
	await _driver._frames(10)
	var beds := _rows().glance(SectionParameterGroups.TWO_TRACKS)
	var parted := beds != null
	if parted:
		beds.part_button().pressed.emit()
		await _driver._wait_until(func() -> bool: return _rows().mode_of(SectionParameterGroups.BED_SPLIT) == RegionParameters.Mode.ALONG, 20.0)
		var table := _rows().row(SectionParameterGroups.BED_SPLIT).get_node("Row/Table") as Button
		if _rows().editor(SectionParameterGroups.BED_SPLIT) == null:
			table.pressed.emit()
		EventBus.station_hovered.emit(_design, station + 220.0, &"capture")
		await _driver._frames(10)
		await _shown(func() -> Control: return _rows().glance(SectionParameterGroups.TWO_TRACKS), "section_tables_beds")
	_corridor.parameter_form().set_folded(false)
	await _shown(func() -> Control: return _corridor.parameter_form(), "section_tables_section")
	_corridor.parameter_form().set_folded(true)
	await _cross_section(station + 220.0 if parted else station + 3.0, "section_tables_cross_section")
	await _corridor.set_panel_shown(false)
	await _curve(float(block["curve_radius_m"]))


## Coroutine. Welded rail in the curve whose radius is nearest to `radius_m`: the middle of the curve, then the place where its bed changes.
func _curve(radius_m: float) -> void:
	var curve := {}
	for held in SectionRegionsPanel.curves_of((await Backend.request("design.get", {"design_id": _design})).result):
		if curve.is_empty() or absf(float(held["radius"]) - radius_m) < absf(float(curve["radius"]) - radius_m):
			curve = held
	await _panel().set_override(0, SectionParameterGroups.BED_SPLIT, "")
	_rows().set_group_open(SectionParameterGroups.TWO_TRACKS, false)
	_rows().set_group_open(SectionParameterGroups.BALLAST, true)
	_rows().switch_button("welded_rail", "Yes").pressed.emit()
	var middle := roundf((float(curve["sc_m"]) + float(curve["cs_m"])) * 0.5)
	var changing := middle
	for station in range(int(float(curve["ts_m"])), int(middle)):
		var read := await Backend.request("corridor.section", {"design_id": _design, "station": float(station)})
		if read.type == "res" and not BedGlance.run_out_text(read.result["parameters"]).is_empty():
			changing = station + 2.0
			break
	for shot: Array in [[middle, "section_tables_curve"], [changing, "section_tables_curve_run_out"]]:
		EventBus.station_hovered.emit(_design, float(shot[0]), &"capture")
		await _driver._frames(10)
		await _shown(func() -> Control: return _rows().glance(SectionParameterGroups.BALLAST), "")
		await _cross_section(float(shot[0]), String(shot[1]), 2.0)
		_driver._record_check(CHECK, shot[1], not _corridor.view().footer().text.is_empty(),
			{"line": _rows().glance(SectionParameterGroups.BALLAST).line_text(), "footer": _corridor.view().footer().text, "radius_m": curve["radius"]})
	await _corridor.set_panel_shown(false)


## Coroutine. The cross-section at `station`, with the pointer in the ballast bed, as the picture `shot`, `zoom` times larger than
## the whole of it would fit.
func _cross_section(station: float, shot: String, zoom := 1.0) -> void:
	await _corridor.build(_design)
	await _corridor.set_panel_shown(true)
	var view := _corridor.view()
	view.request_station(station)
	await _driver._wait_until(func() -> bool: return absf(float(view.section().get("station", NAN)) - station) < 1e-6, 20.0)
	view.fit()
	await _driver._frames(20)
	var heads := view._rail_heads()
	view.zoom_at((heads[0] + heads[-1]) * 0.5, zoom)
	var named := false
	for area: Dictionary in view.section().get("areas", []):
		if String(area["code"]) == "ballast":
			var middle := Vector2.ZERO
			for point: Array in area["polygon"]:
				middle += Vector2(float(point[0]), float(point[1])) / float((area["polygon"] as Array).size())
			view._hover_at(view._canvas_ring([[middle.x, middle.y]])[0])
			named = view.hovered_area() >= 0
	_driver._record_check(CHECK, shot, named, {"area": view.area_text(view.hovered_area()), "footer": view.footer().text})
	if zoom > 1.0:
		view._hover_at(Vector2(-1.0, -1.0) * view.canvas().size)  # the shape of the bed's edge is what this picture shows
	await _driver._frames(20)
	await _driver._shot_png(shot, CHECK)


func _panel() -> SectionRegionsPanel:
	var panel := _corridor.regions_panel()
	return panel if is_instance_valid(panel) else null


func _rows() -> RegionParameters:
	return _panel().parameters_node(0) if _panel() != null else null


## Coroutine. Scrolls what `find` gives (after the rows' redraws) to the head of the Inspector and saves the picture `shot`, if it has a name.
func _shown(find: Callable, shot: String) -> void:
	await _driver._frames(20)
	var control: Control = find.call()
	var scroll: Node = control.get_parent()
	while scroll != null and not scroll is ScrollContainer:
		scroll = scroll.get_parent()
	if scroll != null:
		var box := scroll as ScrollContainer
		box.scroll_vertical += int(control.get_global_rect().position.y - box.get_global_rect().position.y) - 60
	await _driver._frames(20)
	if not shot.is_empty():
		await _driver._shot_png(shot, CHECK)


## Coroutine. The design with its parallel track and one region over it; false when it could not be made.
func _made(section: String) -> bool:
	_design = await _driver._derive_longest_import(_main.alignment_editor())
	if _design.is_empty():
		_driver._errors.append("section_tables: no imported alignment could be derived into a design")
		return false
	var parallel := await Backend.request("design.add_parallel", {"reference_id": _design, "side": 1, "rule": {"d": SPACING_M, "widening": []},
		"name": "Parallel"})
	var section_ref := ""
	var listed := await Backend.request("section.list", {})
	for row: Dictionary in (listed.result if listed.type == "res" else {}).get("sections", []):
		if String(row.get("name", "")) == section:
			section_ref = String(row.get("section_ref", ""))
	await _driver._wait_until(func() -> bool: return CorridorEditor.station_range(_design).y > 0.0, 20.0)
	var range_m := CorridorEditor.station_range(_design)
	var assigned: IpcEnvelope = null
	if parallel.type == "res" and not section_ref.is_empty():
		assigned = await Backend.request("section.assign", {"design_id": _design, "regions": [{"station_from": range_m.x, "station_to": range_m.y,
			"section_ref": section_ref, "bindings": {"other_track": String(parallel.result.get("design_id", ""))}}]})
	if assigned == null or assigned.type != "res":
		_driver._errors.append("section_tables: the section %s could not be assigned: %s" % [section, str(assigned.error) if assigned != null else "no track or no section"])
		return false
	return true

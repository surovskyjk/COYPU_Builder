class_name CablesCapture
extends RefCounted
## The pictures of the cables (T-282, scenario `cables_1280`), driven by [CaptureDriver]: on a design of the scenario's project a cabinet,
## signals, lamps, a chamber and marker posts are placed, a route is drawn in a trench beside the track, in pipes under it and in a
## trough on the other side, and the objects are connected. Then the pictures: the Cables layer on, X-ray, the Connect dialog, the
## cross-section with the trench, and the sheet of the wiring scheme. Every step goes through the app's own editor or its requests.

const CHECK := "cables"

var _driver: CaptureDriver
var _main: Node
var _shell: UiShell
var _editor: CableEditor
var _table: AlignmentTable
var _design := ""


func _init(driver: CaptureDriver, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell
	_editor = main.cable_editor()


## Coroutine. Runs the block `{design, station, view_distance_m, pitch}`; with no design named, the first one the stations are on.
func run(block: Dictionary) -> void:
	for entry: Dictionary in Session.alignments():
		var id := String(entry.get("alignment_id", ""))
		var named := String(block["design"]).is_empty() or String(entry.get("name", "")) == String(block["design"])
		if not bool(entry.get("design", false)) or not named or not _design.is_empty():
			continue
		await Session.fetch_alignment_table(id, 1.0)
		var range_m := CorridorEditor.station_range(id)
		if float(block["station"]) >= range_m.x and float(block["station"]) + 140.0 <= range_m.y:
			_design = id
	if _design.is_empty():
		_driver._errors.append("cables: no design named '%s' passes station %s" % [block["design"], block["station"]])
		return
	_table = await Session.fetch_alignment_table(_design, 1.0)
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_EQUIP)
	var at := float(block["station"])
	var cabinet := await _place("feeding_cabinet", at, 8.5)
	await _place("cable_chamber", at + 74.0, 7.0)
	for offset: float in [30.0, 60.0]:
		await _place("signal_post", at + offset, 3.2)
	for offset: float in [12.0, 36.0]:
		await _place("street_lamp", at + offset, 9.0)
	for offset: float in [24.0, 48.0]:
		await _place("cable_marker_post", at + offset, 7.7)
	for offset: float in [100.0, 125.0]:
		await _place("street_lamp", at + offset, -9.0)
	var route := await _draw_route([[at, 7.0], [at + 75.0, 7.0], [at + 75.0, -7.0], [at + 130.0, -7.0]])
	if route.is_empty():
		return
	for rule: Array in [["signalling", "signal", "each", "12 x 1.5", 12], ["lighting", "lamp", "loop", "4 x 10", 4]]:
		await _request("cable.connect", {"cabinet_id": cabinet, "route_id": route, "system": rule[0], "role": rule[1], "alignment_id": _design,
			"s_from": at - 10.0, "s_to": at + 140.0, "mode": rule[2], "type": rule[3], "cores": rule[4]})
	await _editor.refresh()
	Session.layers().set_visible(CableMeshes.LAYER_ID, true)
	_editor.show_table(true)
	_editor.select_cable(route)
	await _look(at + 62.0, float(block["view_distance_m"]), float(block["pitch"]))
	await _driver._frames(40)
	_driver._record_check(CHECK, "cables_1280", _editor.meshes().underground_shown() and _editor.meshes().groups().size() >= 5, {
		"groups": _editor.meshes().groups().map(func(group: Dictionary) -> String: return "%s %s" % [group["kind"], group["system"]]),
		"triangles": _editor.meshes().triangles(), "issues": _editor.table().issue_texts(),
		"draw_calls": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)})
	await _driver._shot_png("cables_1280", CHECK)
	_shell.set_chrome_visible(false)
	await _look(at + 66.0, float(block["view_distance_m"]) * 0.55, float(block["pitch"]))
	await _driver._frames(20)
	await _driver._shot_png("cables_layer_close", CHECK)
	Session.layers().set_visible(CableMeshes.LAYER_ID, false)
	await _driver._frames(10)
	await _driver._shot_png("cables_layer_off", CHECK)
	Session.layers().set_visible(CableMeshes.LAYER_ID, true)
	_shell.set_chrome_visible(true)
	await _connect_dialog(route)
	await _section(at + 40.0)
	await _scheme()


func _request(method: String, params: Dictionary) -> Dictionary:
	var reply := await Backend.request(method, params)
	if reply.type != "res":
		_driver._errors.append("cables: %s was refused: %s" % [method, str(reply.error)])
		return {}
	return reply.result


## Coroutine. Places the item `ref` beside the design where a click would put it, and gives its id.
func _place(ref: String, station: float, offset: float) -> String:
	var hit := _point(station, offset)
	var found := await _request("object.preview", {"ref": ref, "pointer": {"e": hit[0], "n": hit[1], "h": hit[2]}, "seq": Backend.next_preview_seq(),
		"snap": {"track": true, "station_step": 1.0, "offset_step": 0.1, "attach": false, "height_ref": null}})
	if found.get("placement") == null:
		_driver._errors.append("cables: %s could not be placed" % ref)
		return ""
	return String((await _request("object.place", {"ref": ref, "placement": found["placement"]})).get("object_id", ""))


## The point at `offset` to the left of the design at `station`: (E, N, H).
func _point(station: float, offset: float) -> PackedFloat64Array:
	var at := _table.position64_at(station)
	var along := (_table.position_at(station + 1.0) - _table.position_at(station - 1.0)).normalized()
	return Origin.from_render64(Origin.diff64(PackedFloat64Array([at[0] + along.z * offset, at[1], at[2] - along.x * offset]), Origin.render_origin()))


## Coroutine. The Draw route tool with its four clicks, the points in the design's own coordinates.
func _draw_route(corners: Array) -> String:
	await _editor.start_route()
	var form := _shell.side_cards().is_shown(CableEditor.ROUTE_CARD)
	for corner: Array in corners:
		var hit := _point(float(corner[0]), float(corner[1]))
		_editor.tool().set_pointer(hit[0], hit[1], hit[2])
		await _driver._wait_until(_pointer_is_at.bind(float(corner[0]), float(corner[1])), 5.0)
		_editor.tool().click()
	await _look(float(corners[1][0]) - 20.0, 70.0, 0.55)
	await _driver._frames(10)
	_driver._record_check(CHECK, "cables_drawing", form and _editor.tool().stops().size() == corners.size(), {"points": _editor.tool().stops().size()})
	await _driver._shot_png("cables_drawing", CHECK)
	var made := await _editor.finish_route()
	if made == null or made.type != "res":
		_driver._errors.append("cables: the route was refused: %s" % (str(made.error) if made != null else "nothing sent"))
		return ""
	var id := String(made.result["id"])
	# The other side of the track in a trough, chosen in the Inspector as a user does.
	await _editor.refresh()
	await _driver._wait_until(func() -> bool: return _editor.section() != null and _editor.section().fields().has("type.2"), 10.0)
	var section := _editor.section()
	if section == null:
		_driver._errors.append("cables: the Inspector shows no route")
		return id
	var type := section.fields()["type.2"] as OptionButton
	for index in type.item_count:
		if type.get_item_text(index).contains("trough"):
			type.select(index)
	await section.apply_changes()
	return id


func _pointer_is_at(station: float, offset: float) -> bool:
	var pointer := _editor.tool().pointer()
	return absf(float(pointer.get("s", -1.0)) - station) < 0.6 and absf(float(pointer.get("y", 0.0)) - offset) < 0.3


func _look(station: float, distance: float, pitch: float) -> void:
	var ahead := (_table.position_at(station + 1.0) - _table.position_at(station - 1.0)).normalized()
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.fly_to(_table.position64_at(station))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var from := Vector3(ahead.z, 0.0, -ahead.x) * cos(0.7) - ahead * sin(0.7)
	rig.set_view(atan2(from.x, from.z), pitch, distance)
	await _driver._await_still_camera(camera_manager.active_camera())


func _connect_dialog(route: String) -> void:
	await _editor.open_connect(route)
	await _driver._frames(10)
	var dialog := _editor.dialog()
	var rect := Rect2(Vector2(dialog.position), Vector2(dialog.size))
	_driver._record_check(CHECK, "cables_connect", dialog.visible and Rect2(0, 0, 1280, 800).encloses(rect), {"dialog": [rect.position, rect.size],
		"count": (dialog.fields()["count"] as Label).text})
	await _driver._shot_png("cables_connect", CHECK)
	dialog.hide()


func _section(station: float) -> void:
	var corridor: CorridorEditor = _main.corridor_editor()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _design)
	var built: IpcEnvelope = await corridor.build(_design)
	if built == null or built.type != "res":
		_driver._errors.append("cables: the corridor could not be built")
		return
	_editor.show_table(false)
	await corridor.set_panel_shown(true)
	var view := corridor.view()
	await view.request_station(station)
	await _driver._wait_until(func() -> bool: return absf(view.station() - station) < 0.5 and not view.drawn_cables().is_empty(), 20.0)
	view.fit()
	await _driver._frames(20)
	_driver._record_check(CHECK, "cables_section", not view.drawn_cables().is_empty(),
		{"parts": view.drawn_cables().map(func(part: Dictionary) -> String: return String(part["part"]))})
	await _driver._shot_png("cables_section", CHECK)
	await corridor.set_panel_shown(false)


func _scheme() -> void:
	var sheets: SheetsEditor = _main.sheets_editor()
	_editor.on_command(CablesGroup.SCHEME)
	await _driver._wait_until(func() -> bool: return sheets.is_page_shown() and not sheets.session().shown_sheet().is_empty(), 20.0)
	var id := sheets.session().shown_sheet()
	await _driver._wait_until(func() -> bool: return sheets.session().fonts_loaded() and not sheets.session().composition(id).is_empty() \
		and sheets.page().canvas().composition() == sheets.session().composition(id), 30.0)
	sheets.page().canvas().fit()
	await _driver._frames(10)
	_driver._record_check(CHECK, "cables_scheme", not sheets.session().composition(id).is_empty(), {"sheet": id})
	await _driver._shot_png("cables_scheme", CHECK)
	sheets.show_page(false)

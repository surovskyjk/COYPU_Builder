class_name DrainageCapture
extends RefCounted
## The pictures of the drainage (T-330, scenarios `drainage_1280` and `drainage_cs_1280`), driven by [CaptureDriver]: the corridor of a
## design with a ditch on both sides is built, its ditches are taken into the drainage, and with the Draw… tool a collector with four
## manholes and an outfall is drawn beside the track, an inlet at the ditch's low point is led into it, and a drain is laid between the
## tracks. Then the pictures: the drawing with its ghost, the table and the Inspector, the network with its layer off and on, in X-ray, and
## the cross-section. The bare ground covers a cut, so it is drawn half clear. Every step goes through the app's own editor.

const CHECK := "drainage"
const KEYS: Array[String] = ["design", "station", "view_distance_m", "pitch"]
## The collector: metres from the station, the offset, and the depth under the track.
const COLLECTOR := [[8.0, -8.0, 2.4], [48.0, -8.0, 2.8], [88.0, -8.0, 3.2], [128.0, -8.0, 3.6], [150.0, -16.0, 4.0]]
const GROUND_OPACITY := 0.4
const DRAIN := [[128.0, 2.1, 1.5], [68.0, 2.1, 1.8], [8.0, 2.1, 2.1]]

var _driver: CaptureDriver
var _main: Node
var _shell: UiShell
var _editor: DrainageEditor
var _table: AlignmentTable
var _design := ""


## The block of a scenario, with what it leaves out filled in; `on_error` is told what is wrong.
static func read(raw: Dictionary, on_error: Callable) -> Dictionary:
	var block := {"design": "", "station": 0.0, "view_distance_m": 90.0, "pitch": 0.5}
	for key: Variant in raw:
		if String(key) not in KEYS:
			on_error.call("drainage: unknown key '%s'" % key)
		elif typeof(raw[key]) != typeof(block[key]):
			on_error.call("drainage: %s has the wrong type" % key)
		else:
			block[key] = raw[key]
	return block


func _init(driver: CaptureDriver, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell
	_editor = main.drainage_editor()


## Coroutine. Runs the block `{design, station, view_distance_m, pitch}`.
func run(block: Dictionary) -> void:
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)) and String(entry.get("name", "")) == String(block["design"]):
			_design = String(entry["alignment_id"])
	if _design.is_empty():
		_driver._errors.append("drainage: no design named '%s'" % block["design"])
		return
	_main.issue_overlay().visible = false  # the pictures show the network; what the checks say of it is in the table
	_table = await Session.fetch_alignment_table(_design, 1.0)
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	var at := float(block["station"])
	var distance := float(block["view_distance_m"])
	var pitch := float(block["pitch"])
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _design)
	var built: IpcEnvelope = await _main.corridor_editor().build(_design)
	if built == null or built.type != "res":
		_driver._errors.append("drainage: the corridor could not be built")
		return
	await _editor.on_command(DrainageGroup.SECTIONS)
	_driver._record_check(CHECK, "drainage_from_sections", not (_editor.listed().get("links", []) as Array).is_empty(),
		{"links": (_editor.listed()["links"] as Array).size()})
	_editor.show_table(false)
	Session.layers().set_opacity(TerrainField.LAYER_ID, GROUND_OPACITY)
	await _look(at + 70.0, distance * 0.75, pitch)
	await _draw("pipe", COLLECTOR, at, "outfall", true)
	var manhole := _node_near(at + float(COLLECTOR[0][0]), float(COLLECTOR[0][1]))
	await _lead_in(at, manhole)
	await _draw("drain", DRAIN, at, DrainageDrawTool.AS_THE_OTHERS, false)
	await _editor.refresh()
	var pipe := _first_pipe()
	_editor.select_element(pipe)
	_editor.show_table(true)
	await _driver._frames(40)
	_driver._record_check(CHECK, "drainage_1280", _editor.meshes().underground_shown() and _editor.meshes().highlighted() and _editor.section() != null, {
		"kinds": _editor.meshes().groups().map(func(group: Dictionary) -> String: return String(group["kind"])), "issues": _editor.table().issue_texts(),
		"draw_calls": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)})
	await _driver._shot_png("drainage_1280", CHECK)
	_editor.select_element(manhole)
	await _driver._frames(20)
	await _driver._shot_png("drainage_node", CHECK)
	_editor.show_table(false)
	Session.selection().clear()
	_shell.set_chrome_visible(false)
	await _views(at, distance, pitch)
	_shell.set_chrome_visible(true)
	await _section(at + 48.0)


func _views(at: float, distance: float, pitch: float) -> void:
	Session.layers().set_opacity(TerrainField.LAYER_ID, GROUND_OPACITY)
	await _look(at + 70.0, distance * 0.6, pitch)
	await _driver._frames(20)
	await _driver._shot_png("drainage_layer_on", CHECK)
	Session.layers().set_visible(DrainageMeshes.LAYER_ID, false)
	await _driver._frames(20)
	await _driver._shot_png("drainage_layer_off", CHECK)
	Session.layers().set_visible(DrainageMeshes.LAYER_ID, true)
	await _look(at + 14.0, 32.0, 0.55, -4.0)
	await _driver._shot_png("drainage_ditch_inlet", CHECK)
	await _look(at + 146.0, 26.0, 0.45, -13.0)
	await _driver._shot_png("drainage_outfall", CHECK)
	Session.layers().set_opacity(TerrainField.LAYER_ID, 1.0)
	await _look(at + 70.0, distance * 0.6, pitch)
	Session.view().set_mode(ViewState.XRAY)
	await _driver._frames(30)
	await _driver._shot_png("drainage_xray", CHECK)
	Session.view().set_mode(ViewState.REALISTIC)


func _first_pipe() -> String:
	for row: Dictionary in _editor.listed().get("links", []):
		if String((row["link"] as Dictionary)["kind"]) == "pipe":
			return String(row["id"])
	return ""


func _node_near(station: float, offset: float) -> String:
	for row: Dictionary in _editor.listed().get("nodes", []):
		var node: Dictionary = row["node"]
		if absf(float(node["s"]) - station) < 1.0 and absf(float(node["y"]) - offset) < 0.5:
			return String(row["id"])
	return ""


## The point at `offset` to the left of the design at `station`: (E, N, H).
func _point(station: float, offset: float) -> PackedFloat64Array:
	var at := _table.position64_at(station)
	var along := (_table.position_at(station + 1.0) - _table.position_at(station - 1.0)).normalized()
	return Origin.from_render64(Origin.diff64(PackedFloat64Array([at[0] + along.z * offset, at[1], at[2] - along.x * offset]), Origin.render_origin()))


## Chooses `value` in the card's picker `field`, as a user does.
func _choose(field: String, value: String) -> void:
	var picker := _editor.card_fields()[field] as OptionButton
	for index in picker.item_count:
		if String(picker.get_item_metadata(index)) == value:
			picker.select(index)
			picker.item_selected.emit(index)


## Coroutine. The Draw… tool with a click at each of `corners`; `shot` takes the picture before the path is finished.
func _draw(kind: String, corners: Array, at: float, last: String, shot: bool) -> void:
	await _editor.start_drawing()
	_choose("kind", kind)
	_choose("last", last)
	for corner: Array in corners:
		_editor.tool().depth_m = float(corner[2])
		var hit := _point(at + float(corner[0]), float(corner[1]))
		_editor.tool().set_pointer(hit[0], hit[1], hit[2])
		await _driver._wait_until(_pointer_is_at.bind(at + float(corner[0]), float(corner[1])), 5.0)
		_editor.tool().click()
	if shot:
		await _driver._wait_until(func() -> bool: return _editor.meshes().ghost_shown() and (_editor.tool().rows()["links"] as Array).size() == corners.size() - 1, 10.0)
		await _driver._frames(10)
		_driver._record_check(CHECK, "drainage_drawing", _editor.meshes().ghost_shown(), {"points": _editor.tool().stops().size()})
		await _driver._shot_png("drainage_drawing", CHECK)
	await _finish()


func _finish() -> void:
	var made := await _editor.finish_path()
	if made == null or made.type != "res":
		_driver._errors.append("drainage: the path was refused: %s" % (str(made.error) if made != null else "nothing sent"))
		_editor.tool().cancel()
	await _editor.refresh()


func _pointer_is_at(station: float, offset: float) -> bool:
	var pointer := _editor.tool().pointer()
	return absf(float(pointer.get("s", -1.0)) - station) < 0.6 and absf(float(pointer.get("y", 0.0)) - offset) < 0.3


## Coroutine. A pipe from the right ditch's low point nearest the station into the node `into`; the point is made an inlet in the Inspector.
func _lead_in(at: float, into: String) -> void:
	await _editor.start_drawing()
	_choose("kind", "pipe")
	var low := ""
	var found := {}
	for end: Dictionary in _editor.listed().get("ditch_ends", []):
		if String(end["side"]) == "R" and (found.is_empty() or absf(float(end["s"]) - at) < absf(float(found["s"]) - at)):
			found = end
	for row: Dictionary in _editor.listed().get("nodes", []):
		var node: Dictionary = row["node"]
		if not found.is_empty() and absf(float(node["s"]) - float(found["s"])) < 0.01 and String(node["alignment_id"]) == _design and float(node["y"]) < 0.0:
			low = String(row["id"])
			_editor.tool().add_stop(_editor._node_stop(low))
	_editor.tool().add_stop(_editor._node_stop(into))
	await _finish()
	if low.is_empty():
		_driver._errors.append("drainage: no low point of the ditch near the station")
		return
	_editor.select_element(low)
	await _driver._frames(5)
	var kinds := _editor.section().fields()["kind"] as OptionButton
	kinds.select(DrainageInspectorSection.NODE_KINDS.find("inlet"))
	kinds.item_selected.emit(kinds.selected)
	await _driver._frames(5)
	var made := await _editor.section().apply_changes()
	if made == null or made.type != "res":
		_driver._errors.append("drainage: the low point did not become an inlet")
	await _editor.refresh()


func _look(station: float, distance: float, pitch: float, offset := 0.0) -> void:
	var ahead := (_table.position_at(station + 1.0) - _table.position_at(station - 1.0)).normalized()
	var camera_manager: CameraManager = _main.camera_manager()
	var hit := _point(station, offset)
	camera_manager.fly_to(Origin.to_base64(hit[0], hit[1], hit[2]))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var from := Vector3(-ahead.z, 0.0, ahead.x) * cos(0.7) - ahead * sin(0.7)
	rig.set_view(atan2(from.x, from.z), pitch, distance)
	await _driver._await_still_camera(camera_manager.active_camera())


func _section(station: float) -> void:
	var corridor: CorridorEditor = _main.corridor_editor()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _design)
	await corridor.set_panel_shown(true)
	var view := corridor.view()
	await view.request_station(station)
	await _driver._wait_until(func() -> bool: return absf(view.station() - station) < 0.5 and not view.drawn_drainage().is_empty(), 20.0)
	view.fit()
	await _driver._frames(20)
	_driver._record_check(CHECK, "drainage_section", not view.drawn_drainage().is_empty(),
		{"parts": view.drawn_drainage().map(func(part: Dictionary) -> String: return String(part["part"]))})
	await _driver._shot_png("drainage_section", CHECK)
	await corridor.set_panel_shown(false)

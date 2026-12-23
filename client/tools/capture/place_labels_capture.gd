class_name PlaceLabelsCapture
extends RefCounted
## The capture of the names in the 3D view (T-275, scenario key `place_labels`): on the design derived from the first import it places a
## bridge, a platform and a road with its crossing, stores five labels through `label.add`, and pictures the view in both looks, a selected
## label with its Inspector, and the card of "Add label". It checks that the categories named are on the screen, that no two cards overlap,
## and what the layer costs: draw calls, and microseconds a frame while the view turns.

const CHECK := "place_labels"
const BRIDGE := "bridge_beam_spans_max30"
const SECTION := "heavy_rail_ballasted_single"
const MAX_DRAW_CALLS := 4
const MAX_FRAME_US := 500

var _driver: Node
var _main: Node
var _shell: UiShell
var _design := ""
var _table: AlignmentTable
var _at := 0.0  # the station the pictures are around


func _init(driver: Node, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell


## Coroutine. Runs the block `{offset_m, distance_m, pitch, categories}`.
func run(block: Dictionary) -> void:
	_design = await _driver._derive_first_import(_main.alignment_editor())
	_table = await Session.fetch_alignment_table(_design, 1.0) if not _design.is_empty() else null
	if _table == null:
		_driver._errors.append("place_labels: no imported alignment could be derived into a design")
		return
	_at = ceilf(_table.station_start() / 100.0) * 100.0 + float(block["offset_m"])
	await _build()
	var editor: LabelEditor = _main.label_editor()
	await editor.refresh()
	Session.selection().clear()
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	for look: StringName in [ViewState.ENGINEERING, ViewState.PRESENTATION]:
		_shell.apply_preset(&"engineering" if look == ViewState.ENGINEERING else &"sandbox")
		Session.view().set_look(look)
		await _look(float(block["distance_m"]), float(block["pitch"]))
		await _settled(editor)
		_check_shown(editor, block["categories"], "place_labels_%s" % look)
		await _driver._shot_png("place_labels_%s" % look, CHECK)
	Session.view().set_look(ViewState.ENGINEERING)
	_shell.apply_preset(&"engineering")
	await _look(float(block["distance_m"]) * 5.0, 0.7)
	await _settled(editor)
	_check_shown(editor, [], "place_labels_far")
	await _driver._shot_png("place_labels_far", CHECK)
	await _look(float(block["distance_m"]), float(block["pitch"]))
	await _measure_cost(editor)
	await _edit(editor)


## Coroutine. What the labels name: every command is the app's own.
func _build() -> void:
	var checks := _shell.checks()
	await checks.refresh_packs()
	for pack: Dictionary in checks.example_packs():
		if (pack.get("modes", []) as Array).has("heavy_rail"):
			await checks.set_active_pack("heavy_rail", String(pack.get("hash", "")))
	await _ask("structure.place", {"alignment_id": _design, "s_from": _at - 210.0, "s_to": _at - 150.0, "family": BRIDGE})
	await _ask("generator.create", _rule("example_platform", _at - 20.0, _at + 100.0, {}))
	var road := await _road(_at - 480.0)
	await _ask("generator.create", _rule("example_crossing", _at - 520.0, _at - 440.0, {"road": road}))
	var section := ""
	for row: Dictionary in (await _ask("section.list", {})).get("sections", []):
		if String(row.get("name", "")) == SECTION:
			section = String(row.get("section_ref", ""))
	await _ask("section.assign", {"design_id": _design, "regions": [{"station_from": _table.station_start(), "station_to": _table.station_end(),
		"section_ref": section, "bindings": {}}]})
	var corridor: CorridorEditor = _main.corridor_editor()
	var built: IpcEnvelope = await corridor.build(_design)
	if built == null or built.type != "res":
		_driver._errors.append("place_labels: the corridor was not built")
	await _label({"text": "Horní Lhota", "detail": "zastávka", "category": "station", "importance": 3, "height_m": 14.0}, _at + 40.0, 0.0, true)
	await _label({"text": "Stará Ves", "category": "place", "importance": 3, "height_m": 20.0}, _at - 80.0, 320.0)
	await _label({"text": "Lužní potok", "category": "water", "height_m": 4.0}, _at - 120.0, -220.0)
	await _label({"text": "Site access from the east", "category": "note", "height_m": 6.0}, _at + 150.0, -130.0)
	await _label({"text": "Road to Dolní Lhota", "category": "road", "height_m": 6.0}, _at + 260.0, 170.0)


func _ask(method: String, params: Dictionary) -> Dictionary:
	var reply: IpcEnvelope = await Backend.request(method, params)
	if reply == null or reply.type != "res":
		_driver._errors.append("place_labels: %s was refused: %s" % [method, "" if reply == null else Messages.of_error(reply.error)])
		return {}
	return reply.result


func _rule(rule: String, s_from: float, s_to: float, more: Dictionary) -> Dictionary:
	var inputs := {"tracks": [{"design": _design, "s_from": s_from, "s_to": s_to}], "side": 1}
	inputs.merge(more)
	return {"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": rule, "inputs": inputs}}


## Coroutine. A road square across the design at `station`, at its height: its design id.
func _road(station: float) -> String:
	var pis: Array = []
	var height := 0.0
	for side: float in [-141.0, 141.0]:  # so that rounding keeps both ends of the profile on it
		var at := _beside(station, side)
		pis.append({"e": at[0], "n": at[1]})
		height = at[2]
	var made := await _ask("design.create", {"name": "Mlýnská", "mode": "road_service", "pis": pis,
		"vpis": [{"station": 0.0, "height": height}, {"station": 280.0, "height": height}]})
	return String(made.get("design_id", ""))


## (E, N, H) `side` metres left of the design at `station`, at the rail's height.
func _beside(station: float, side: float) -> PackedFloat64Array:
	var at := _table.position64_at(station)
	var ahead := Origin.diff64(_table.position64_at(station + 1.0), _table.position64_at(station - 1.0))
	var left := Vector3.UP.cross(Vector3(ahead[0], 0.0, ahead[2]).normalized())
	return Origin.from_render(Origin.local_of(Origin.offset64(at, left, side)))


func _label(label: Dictionary, station: float, side: float, on_design := false) -> void:
	var spec := label.duplicate()
	if on_design:
		spec["anchor"] = {"kind": "lrs", "alignment_id": _design, "s": station}
	else:
		var at := _beside(station, side)
		spec["anchor"] = {"kind": "world", "e": at[0], "n": at[1], "h": at[2], "height_ref": "ground"}
	await _ask("label.add", {"label": spec})


## Coroutine. Turns the orbit view to the track around the station, from its side.
func _look(distance_m: float, pitch: float) -> void:
	var along := Origin.diff64(_table.position64_at(_at + 50.0), _table.position64_at(_at - 50.0))
	var side := Vector3(-along[2], 0.0, along[0]).normalized()
	var manager: CameraManager = _main.camera_manager()
	manager.fly_to(_table.position64_at(_at), _shell.framing_offset_px())
	var rig := manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(atan2(side.x, side.z) + 0.5, pitch, distance_m)
	if not await _driver._await_still_camera(manager.active_camera()):
		_driver._errors.append("place_labels: the camera did not come to rest")
	await _driver._wait_for_terrain("place_labels")


func _settled(editor: LabelEditor) -> void:
	await _driver._wait_s(0.6)
	if not await _driver._wait_until(func() -> bool: return editor.layer().is_settled(), 15.0):
		_driver._errors.append("place_labels: the labels did not settle")


func _check_shown(editor: LabelEditor, wanted: Array, shot: String) -> void:
	var rects := editor.layer().shown_rects()
	var categories := {}
	for item: LabelItem in editor.layer().items():
		if rects.has(item.key):
			categories[item.category] = int(categories.get(item.category, 0)) + 1
	var missing := wanted.filter(func(category: String) -> bool: return not categories.has(category))
	var overlaps := 0
	var all: Array = rects.values()
	for i in all.size():
		for j in range(i + 1, all.size()):
			overlaps += int((all[i] as Rect2).intersects(all[j]))
	_driver._record_check(CHECK, shot, missing.is_empty() and overlaps == 0 and rects.size() <= LabelLayer.LIMIT,
		{"shown": rects.size(), "categories": categories, "missing": missing, "overlaps": overlaps})


## Coroutine. The layer's draw calls, with and without it, and its frame time while the view turns.
func _measure_cost(editor: LabelEditor) -> void:
	await _settled(editor)
	var world: SubViewport = _main.world_viewport()
	var drawn := {}
	for on: bool in [false, true]:
		editor.layer().visible = on
		await _driver._frames(8)
		drawn[on] = RenderingServer.viewport_get_render_info(world.get_viewport_rid(),
			RenderingServer.VIEWPORT_RENDER_INFO_TYPE_CANVAS, RenderingServer.VIEWPORT_RENDER_INFO_DRAW_CALLS_IN_FRAME)
	var rig := (_main.camera_manager() as CameraManager).camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var times: Array = []
	for i in 180:
		rig.set_view(rig.yaw() + 0.01, rig.pitch(), rig.distance())
		await _driver.get_tree().process_frame
		times.append(editor.layer().frame_usec())
	times.sort()
	var calls := int(drawn[true]) - int(drawn[false])
	_driver._record_check(CHECK, "place_labels_cost", calls <= MAX_DRAW_CALLS and int(times[times.size() / 2]) <= MAX_FRAME_US * _driver._timing_scale(),
		{"draw_calls": calls, "median_us": times[times.size() / 2], "p95_us": times[int(times.size() * 0.95)], "candidates": editor.layer().items().size()})


## Coroutine. A label selected by a click, with its Inspector, then the card of "Add label".
func _edit(editor: LabelEditor) -> void:
	await _look(330.0, 0.5)
	await _settled(editor)
	for item: LabelItem in editor.store().stored_items():
		var rect: Rect2 = editor.layer().shown_rects().get(item.key, Rect2())
		if item.category == LabelItem.STATION and rect.has_area():
			_press(editor, rect.get_center())
	await _settled(editor)
	_driver._record_check(CHECK, "place_labels_selected", Session.selection().kind() == SelectionState.KIND_LABEL and editor.section() != null, {})
	await _driver._shot_png("place_labels_selected", CHECK)
	Session.selection().clear()
	_shell.ribbon().button(Ribbon.CMD_ADD_LABEL).button_pressed = true
	await _driver._frames(2)
	_press(editor, Vector2(_main.world_viewport().size) * Vector2(0.42, 0.62))
	editor.card().text_field().text = "Nová zastávka"
	await _driver._frames(20)
	_driver._record_check(CHECK, "place_labels_add", editor.is_active() and editor.card().visible, {})
	await _driver._shot_png("place_labels_add", CHECK)
	editor.end_tool()


func _press(editor: LabelEditor, at: Vector2) -> void:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	editor.handle_world_event(press)

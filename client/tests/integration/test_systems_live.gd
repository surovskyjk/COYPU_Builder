extends GdUnitTestSuite
## Systems by rule against the real backend (T-198, acceptance criteria 1 to 4). The Kralupy LandXML is imported into a new project, its
## longest alignment is derived into a design, the example heavy-rail rule pack is made active, and three synthetic road designs are
## made by design commands: road A crosses the rail, road B starts 3 m short of it (so a barrier falls off it), road P runs beside it.
## A [LibraryEditor] and a [SystemsEditor] run in a 1280 x 720 view with a camera over the design, driven through the editor's own
## input paths and the dialog's own fields.
##
## 1. A catenary range picked with two clicks: the ghost keeps 30 updates a second over a scripted hover with one preview in flight;
##    OK commits one history entry; the masts and wires drawn equal `object.instances` bit for bit; a PI drag regenerates them in one
##    patch, matched slots keep their ids and only the groups that changed are rebuilt; one undo restores them.
## 2. A platform over the curved, canted range of PI 4 is drawn from `generator.mesh`: the vertex buffer equals the blob bit for bit.
## 3. The Inspector: a parameter edit sends exactly one `generator.set`; a refused value shows its sentence and is put back; an imported
##    pack without `catenary.stagger_m` made active flags the generator, and the section shows `rule.limit_missing` with the limit and
##    the mode; the example pack made active again clears it. A crossing's place it could not fill has a "Go to".
## 4. A level crossing over road A: the deck and both barriers are drawn; road P is refused beside the road field with
##    `rule.no_intersection`.
## 5. In the app's own scene, "Go to" of a place not filled moves the station cursor and frames it in 3D and in plan.
##
## `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _EXAMPLE_PACK_RELATIVE_PATH := "../backend/packages/design/src/coypu_design/rules/catalogue/example_heavy_rail.yaml"
const _MAIN_SCENE_PATH := "res://scene/main.tscn"
const _MODE := "heavy_rail"
const _GHOST_RATE_MIN := 30.0
const _HOVER_SEC := 2.0
const _CANT_PI := 4
const _CANT_MM := 100.0
const _PLATFORM_RANGE := Vector2(3540.0, 3740.0)
const _ROAD_HALF_M := 100.0

var _design_id := ""
var _example_hash := ""
var _road_a := ""
var _road_b := ""
var _road_p := ""
var _s_a := 0.0
var _s_b := 0.0
var _s_p := 0.0
var _stations := PackedFloat32Array()
var _positions := PackedVector3Array()
var _curvature := PackedFloat32Array()
var _viewport: SubViewport
var _camera: Camera3D
var _library: LibraryEditor
var _editor: SystemsEditor
var _sent: Array = []
var _main: Node
var _previous_window := Vector2i.ZERO
var _hovered: Array = []


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	if (await Backend.request("project.new", {})).type != "res":
		return
	var xml := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await Backend.request("import.landxml", {"path": xml})
	if imported.type != "res":
		return
	var alignment_id := ""
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		if float(entry.get("length", 0.0)) > longest and not bool(entry.get("design", false)):
			longest = float(entry.get("length", 0.0))
			alignment_id = String(entry.get("alignment_id", ""))
	var project := await Backend.request("project.get", {})
	var base: Dictionary = project.result.get("base_point", {}) if project.result.get("base_point") != null else {}
	Origin.set_base_point(float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0)))
	var derived := await Backend.request("design.derive", {"alignment_id": alignment_id})
	if derived.type != "res" or not bool(derived.result.get("stored", false)):
		return
	_design_id = String(derived.result.get("design_id", ""))
	var table := await Backend.request("alignment.frame_table", {"alignment_id": _design_id, "spacing_m": 5.0})
	_stations = table.blobs.get("station", PackedFloat32Array())
	_positions = table.blobs.get("position", PackedVector3Array())
	_curvature = table.blobs.get("curvature", PackedFloat32Array())
	var packs := await Backend.request("rules.list", {})
	for pack: Dictionary in packs.result.get("packs", []):
		if String(pack.get("source", "")) == "builtin" and (pack.get("modes", []) as Array).has(_MODE):
			_example_hash = String(pack["hash"])
	await Backend.request("rules.set_active", {"mode": _MODE, "hash": _example_hash})
	await _make_roads()
	print("T-198 live: design %s (%d rows, %.1f to %.1f m, sharpest curve at %.1f m), pack %s, roads A %s at %.1f, B %s at %.1f, P %s at %.1f" % [
		_design_id.left(8), _positions.size(), _stations[0], _stations[-1], _stations[_curve_row()], _example_hash.left(8), _road_a.left(8),
		_s_a, _road_b.left(8), _s_b, _road_p.left(8), _s_p])


func after() -> void:
	if is_instance_valid(_main):
		_main.queue_free()
		await get_tree().process_frame
	if _previous_window != Vector2i.ZERO:
		get_window().size = _previous_window
	Backend.shutdown()
	Origin.clear_base_point()


func before_test() -> void:
	_sent.clear()
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(1280, 720)
	add_child(_viewport)
	_camera = Camera3D.new()
	_camera.far = 20000.0
	_viewport.add_child(_camera)
	_library = LibraryEditor.new()
	add_child(_library)
	_library.setup(null, _viewport, null)
	_editor = SystemsEditor.new()
	add_child(_editor)
	_editor.setup(null, _viewport, null, _library)
	_editor.set_request_override(Callable(self, "_record"))
	_editor.set_designs_override(_designs())
	await _library.refresh()
	await _editor.refresh()


func after_test() -> void:
	_editor.dialog().hide()
	_editor.ghost().end()
	_editor.queue_free()
	_library.end_tool()
	_library.queue_free()
	_viewport.queue_free()
	await get_tree().process_frame


## Every request of the systems editor, recorded, then sent as the editor sends it.
func _record(method: String, params: Dictionary) -> IpcEnvelope:
	var call := {"method": method, "params": params.duplicate(true)}
	_sent.append(call)
	var started := Time.get_ticks_usec()
	var envelope := await Backend.request(method, params)
	call["ms"] = (Time.get_ticks_usec() - started) / 1000.0
	return envelope


## The median time from sending a request of `method` to its reply, in milliseconds (T-400).
func _median_reply_ms(method: String) -> float:
	return TimingBudget.median(_sent_methods(method).filter(func(call: Dictionary) -> bool: return call.has("ms")).map(
		func(call: Dictionary) -> float: return call["ms"]))


func _sent_methods(method: String) -> Array:
	return _sent.filter(func(call: Dictionary) -> bool: return call["method"] == method)


func _designs() -> Array:
	return [
		{"alignment_id": _design_id, "name": "Kralupy design", "mode": _MODE},
		{"alignment_id": _road_a, "name": "Road A", "mode": "road_service"},
		{"alignment_id": _road_b, "name": "Road B", "mode": "road_service"},
		{"alignment_id": _road_p, "name": "Road P", "mode": "road_service"},
	]


func _require_ready() -> bool:
	if _design_id.is_empty() or _positions.is_empty() or _example_hash.is_empty() or _road_a.is_empty():
		fail("the Kralupy design, its rule pack or its roads could not be made")
		return false
	return true


# --- the geometry of the scene -------------------------------------------------------------------------------

func _curve_row() -> int:
	var best := 0
	for row in _curvature.size():
		if absf(_curvature[row]) > absf(_curvature[best]):
			best = row
	return best


func _row_at(s: float) -> int:
	var best := 0
	for row in _stations.size():
		if absf(_stations[row] - s) < absf(_stations[best] - s):
			best = row
	return best


func _tangent(row: int) -> Vector3:
	var next := mini(row + 1, _positions.size() - 1)
	var previous := maxi(row - 1, 0)
	return (_positions[next] - _positions[previous]).normalized()


func _left(row: int) -> Vector3:
	var tangent := _tangent(row)
	return Vector3(tangent.z, 0.0, -tangent.x)


## A straight-looking station away from the curve, the platform and the stations already taken: the row of least |κ| in a window
## about `fraction` of the design, the window widened until one qualifies; -1 when none does.
func _quiet_station(fraction: float, taken: Array = []) -> float:
	var curve_s := _stations[_curve_row()]
	var centre := int(fraction * float(_stations.size() - 1))
	for half: int in [40, 160, 640, _stations.size()]:
		var best := -1
		for row in range(maxi(centre - half, 40), mini(centre + half, _stations.size() - 40)):
			var s := _stations[row]
			if absf(s - curve_s) < 700.0 or absf(s - 0.5 * (_PLATFORM_RANGE.x + _PLATFORM_RANGE.y)) < 400.0:
				continue
			if taken.any(func(other: float) -> bool: return absf(other - s) < 800.0):
				continue
			if best < 0 or absf(_curvature[row]) < absf(_curvature[best]):
				best = row
		if best >= 0:
			return _stations[best]
	return -1.0


## A road design by `design.create` from two points in Godot axes, level at the rail's height there.
func _road(name: String, from: Vector3, to: Vector3) -> String:
	var a := Origin.plan_of(from.x, from.z)
	var b := Origin.plan_of(to.x, to.z)
	var height := from.y + float(Origin.base_point().z)
	var length := Vector2(b[0] - a[0], b[1] - a[1]).length()
	var created := await Backend.request("design.create", {"name": name, "mode": "road_service",
		"pis": [{"e": a[0], "n": a[1], "radius": null}, {"e": b[0], "n": b[1], "radius": null}],
		"vpis": [{"station": 0.0, "height": height}, {"station": 0.5 * length, "height": height}]})
	if created.type != "res":
		push_error("design.create %s: %s" % [name, str(created.error)])
		return ""
	return String(created.result.get("design_id", ""))


func _make_roads() -> void:
	_s_a = _quiet_station(0.15)
	_s_b = _quiet_station(0.85, [_s_a])
	_s_p = _quiet_station(0.5, [_s_a, _s_b])
	if _s_a < 0.0 or _s_b < 0.0 or _s_p < 0.0:
		return
	var row_a := _row_at(_s_a)
	_road_a = await _road("Road A", _positions[row_a] - _left(row_a) * _ROAD_HALF_M, _positions[row_a] + _left(row_a) * _ROAD_HALF_M)
	var row_b := _row_at(_s_b)
	_road_b = await _road("Road B", _positions[row_b] - _left(row_b) * 3.0, _positions[row_b] + _left(row_b) * 200.0)
	var row_p := _row_at(_s_p)
	var beside := _positions[row_p] + _left(row_p) * 40.0
	_road_p = await _road("Road P", beside - _tangent(row_p) * 80.0, beside + _tangent(row_p) * 80.0)


# --- the pointer -------------------------------------------------------------------------------------------

func _look_at(target: Vector3, distance: float) -> void:
	_camera.look_at_from_position(target + Vector3(0.0, distance, distance * 0.35), target)
	_editor.set_pick_height(target.y)


func _move(at: Vector3) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = _camera.unproject_position(at)
	_editor.handle_world_event(motion)


func _click(at: Vector3) -> void:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = _camera.unproject_position(at)
	_editor.handle_world_event(press)


func _wait(seconds: float = 0.25) -> void:
	await get_tree().create_timer(seconds).timeout


func _hover(at: Vector3) -> void:
	_move(at)
	await _wait()


func _wait_for_revision(revision: int) -> void:
	var waited := 0.0
	while _library.layer().revision() < revision and waited < 5.0:
		await get_tree().process_frame
		waited += get_process_delta_time()


func _settle(seconds: float = 0.3) -> void:
	await _wait(seconds)
	var waited := 0.0
	while (_library.layer().is_refreshing() or _editor.swept().is_refreshing()) and waited < 5.0:
		await get_tree().process_frame
		waited += get_process_delta_time()


func _history_cursor() -> int:
	return int((await Backend.request("history.list", {})).result.get("cursor", -1))


# --- what is drawn -------------------------------------------------------------------------------------------

func _objects_of(generator_id: String) -> Array:
	return _library.layer().object_ids().filter(func(object_id: String) -> bool:
		return String(_library.layer().object(object_id).get("generator", "")) == generator_id)


func _slots_of(generator_id: String) -> Dictionary:
	var out := {}
	for object_id: String in _objects_of(generator_id):
		out[String(_library.layer().object(object_id).get("slot", ""))] = object_id
	return out


static func _row_set(rows: PackedFloat64Array) -> Array:
	var out: Array = []
	for index in rows.size() / 12:
		out.append(var_to_str(rows.slice(12 * index, 12 * index + 12)))
	out.sort()
	return out


func _backend_rows(envelope: IpcEnvelope, object_id: String) -> Array:
	var rows: PackedFloat32Array = envelope.blobs.get("transforms", PackedFloat32Array())
	var out := PackedFloat64Array()
	for group: Dictionary in envelope.result.get("groups", []):
		var ids: Array = group.get("object_ids", [])
		for offset in ids.size():
			if String(ids[offset]) == object_id:
				var at := int(group["first"]) + offset
				out.append_array(_in_base_frame(rows.slice(12 * at, 12 * at + 12), group))
	return _row_set(out)


## A row of a group (relative to the group's origin, T-233) in the base point's frame, the way the layer adds the origin.
static func _in_base_frame(row: PackedFloat32Array, group: Dictionary) -> PackedFloat64Array:
	var origin: Array = group.get("origin", [0.0, 0.0, 0.0])
	var out := PackedFloat64Array()
	for index in row.size():
		out.append(float(row[index]))
	out[3] = out[3] + float(origin[0])
	out[7] = out[7] + float(origin[1])
	out[11] = out[11] + float(origin[2])
	return out


## The objects of `generator_id` drawn against `object.instances`, bit for bit: the first that differs, or "".
func _drawn_difference(generator_id: String) -> String:
	var envelope := await Backend.request("object.instances", {})
	for object_id: String in _objects_of(generator_id):
		var drawn := _row_set(_library.layer().rows_of(object_id))
		var sent := _backend_rows(envelope, object_id)
		if drawn != sent:
			return "%s: drawn %d rows, sent %d" % [object_id, drawn.size(), sent.size()]
	return ""


func _group_snapshot() -> Dictionary:
	var out := {}
	for group: Dictionary in _library.layer().groups():
		var key := "%s|%s|%s" % [group["kind"], group["mesh_key"], str(group["tile"])]
		out[key] = {"node": group["node"], "ids": group["ids"], "buffer": group["buffer"]}
	return out


## Opens the dialog of `kind` and gives it one range, as the picking does.
func _dialog_with_range(kind: String, s_from: float, s_to: float) -> RuleDialog:
	await _editor.open_dialog(kind)
	var dialog := _editor.dialog()
	if kind == SystemsText.CROSSING:
		_choose_rule(dialog, "example_crossing")
	dialog.add_range(_design_id, s_from, s_to)
	return dialog


func _choose_rule(dialog: RuleDialog, rule_name: String) -> void:
	for index in dialog.rules().size():
		if String(dialog.rules()[index].get("name", "")) == rule_name:
			dialog.rule_option().select(index)
			dialog.rule_option().item_selected.emit(index)


func _create(kind: String, s_from: float, s_to: float, road: String = "") -> String:
	var dialog := await _dialog_with_range(kind, s_from, s_to)
	if not road.is_empty():
		dialog.set_road(road)
	var made: Array = []
	dialog.created.connect(func(generator_id: String, _envelope: IpcEnvelope) -> void: made.append(generator_id), CONNECT_ONE_SHOT)
	var revision := _library.layer().revision()
	if not await dialog.submit():
		return ""
	await _wait_for_revision(revision + 1)
	await _settle()
	return String(made[0]) if not made.is_empty() else ""


# --- the tests -------------------------------------------------------------------------------------------------

## Criterion 1.
func test_a_catenary_range_picked_with_two_clicks_is_ghosted_committed_followed_and_undone() -> void:
	if not _require_ready():
		return
	var curve := _curve_row()
	var start := _row_at(_stations[curve] - 300.0)
	var end := _row_at(_stations[curve] + 300.0)
	_look_at(_positions[curve], 700.0)
	await _editor.open_dialog("catenary")
	var dialog := _editor.dialog()
	assert_bool(dialog.visible).is_true()
	_editor.start_pick()
	assert_bool(dialog.visible).is_false()
	assert_int(_editor.pick_stage()).is_equal(SystemsEditor.Pick.START)
	await _hover(_positions[start])
	_click(_positions[start])
	assert_int(_editor.pick_stage()).is_equal(SystemsEditor.Pick.END)
	# The scripted hover: the range's end follows the pointer along the track, and the ghost previews each.
	var updates := _editor.ghost().updates()
	var started := Time.get_ticks_usec()
	var step := 0
	while Time.get_ticks_usec() - started < int(_HOVER_SEC * 1e6):
		_move(_positions[mini(_row_at(_stations[curve] + 150.0) + step % 30, _positions.size() - 1)])
		step += 1
		await get_tree().process_frame
	var seconds := float(Time.get_ticks_usec() - started) / 1e6
	var rate := float(_editor.ghost().updates() - updates) / seconds
	print("T-198 live: catenary ghost %.1f updates/s over %.2f s, %d pointer moves, %d previews sent" % [
		rate, seconds, step, _editor.ghost().rule_loop().previews_sent()])
	# What a slow rate comes from (T-400): frames that come late, or replies that do.
	print("T-400 live: a frame took %.1f ms, a snap's reply %.1f ms, a preview's %.1f ms" % [
		1000.0 * seconds / step, _median_reply_ms("object.preview"), _median_reply_ms("generator.preview")])
	assert_float(rate).is_greater_equal(TimingBudget.min_rate(self, _GHOST_RATE_MIN))
	assert_int(_editor.ghost().rule_loop().max_in_flight()).is_equal(1)
	assert_int(_editor.ghost().snap_loop().max_in_flight()).is_equal(1)
	assert_array(_sent_methods("generator.create")).is_empty()
	await _hover(_positions[end])
	_click(_positions[end])
	assert_int(_editor.pick_stage()).is_equal(SystemsEditor.Pick.NONE)
	assert_bool(dialog.visible).is_true()
	assert_int(dialog.tracks().size()).is_equal(1)
	assert_str(String(dialog.tracks()[0]["design"])).is_equal(_design_id)
	assert_float(float(dialog.tracks()[0]["s_from"])).is_equal_approx(_stations[start], 10.0)
	assert_float(float(dialog.tracks()[0]["s_to"])).is_equal_approx(_stations[end], 10.0)
	await _wait(0.5)
	var ghost_count := _editor.ghost().ghost().instance_count()
	assert_int(ghost_count).is_greater(0)
	# OK: one generator.create, one history entry.
	var cursor := await _history_cursor()
	var made: Array = []
	dialog.created.connect(func(generator_id: String, _envelope: IpcEnvelope) -> void: made.append(generator_id), CONNECT_ONE_SHOT)
	var revision := _library.layer().revision()
	assert_bool(await dialog.submit()).is_true()
	await _wait_for_revision(revision + 1)
	await _settle()
	assert_int(_sent_methods("generator.create").size()).is_equal(1)
	assert_int(await _history_cursor()).is_equal(cursor + 1)
	assert_bool(_editor.ghost().ghost().visible).is_false()
	var generator_id := String(made[0])
	var slots := _slots_of(generator_id)
	var masts := slots.keys().filter(func(slot: String) -> bool: return slot.begins_with("mast@"))
	var wires := slots.keys().filter(func(slot: String) -> bool: return slot.begins_with("wire@"))
	assert_int(masts.size()).is_greater(5)
	assert_int(wires.size()).is_equal(masts.size() - 1)
	var drawn_instances := 0
	for object_id: String in slots.values():
		drawn_instances += _library.layer().rows_of(object_id).size() / 12
	assert_int(drawn_instances).is_equal(ghost_count)
	assert_str(await _drawn_difference(generator_id)).is_empty()
	var rows_before := {}
	for object_id: String in slots.values():
		rows_before[object_id] = _library.layer().rows_of(object_id)
	var groups_before := _group_snapshot()
	# The PI drag, through T-174's tool: the rule runs again in the same patch.
	var design := await Backend.request("design.get", {"design_id": _design_id})
	var pis: Array = design.result.get("pis", [])
	var curve_plan := Origin.plan_of(_positions[curve].x, _positions[curve].z)
	var order: Array = range(1, pis.size() - 1)
	order.sort_custom(func(i: int, j: int) -> bool:
		return Vector2(float(pis[i]["e"]) - curve_plan[0], float(pis[i]["n"]) - curve_plan[1]).length() \
			< Vector2(float(pis[j]["e"]) - curve_plan[0], float(pis[j]["n"]) - curve_plan[1]).length())
	revision = _library.layer().revision()
	var patches := _library.layer().patch_count()
	var edited: IpcEnvelope = null
	for index: int in order.slice(0, 4):
		for shift: Vector2 in [Vector2(-2.0, 0.0), Vector2(2.0, 0.0), Vector2(0.0, -2.0), Vector2(0.0, 2.0)]:
			var drag := PiDragTool.new(Callable(Backend, "request"), func(_seq: int, _envelope: IpcEnvelope) -> void: pass)
			drag.begin(_design_id, index, float(pis[index]["e"]), float(pis[index]["n"]), true)
			drag.set_pointer(shift, Vector2.ZERO)
			drag.pump()
			await _wait(0.3)
			edited = await drag.release()
			if edited != null and edited.type == "res":
				print("T-198 live: PI %d dragged by %s m" % [index, str(shift)])
				break
		if edited != null and edited.type == "res":
			break
	assert_str(edited.type).append_failure_message(str(edited.error)).is_equal("res")
	await _wait_for_revision(revision + 1)
	await _settle()
	assert_int(_library.layer().patch_count() - patches).append_failure_message("the rerun took more than one patch").is_equal(1)
	assert_str(await _drawn_difference(generator_id)).is_empty()
	var slots_after := _slots_of(generator_id)
	var kept := 0
	var moved := 0
	for slot: String in slots:
		if slots_after.has(slot):
			assert_str(String(slots_after[slot])).append_failure_message(slot).is_equal(String(slots[slot]))
			kept += 1
			if _library.layer().rows_of(String(slots[slot])) != rows_before[slots[slot]]:
				moved += 1
	assert_int(kept).is_greater(0)
	assert_int(moved).append_failure_message("no mast or wire followed the PI").is_greater(0)
	# Only the groups that changed were rebuilt: a group whose members and rows are the same keeps its node and buffer.
	var groups_after := _group_snapshot()
	var changed := 0
	for key: String in groups_after:
		var after_group: Dictionary = groups_after[key]
		if groups_before.has(key) and groups_before[key]["ids"] == after_group["ids"] and groups_before[key]["buffer"] == after_group["buffer"]:
			assert_object(after_group["node"]).is_same(groups_before[key]["node"])
		else:
			changed += 1
	for key: String in groups_before:
		if not groups_after.has(key):
			changed += 1
	assert_int(_library.layer().last_changed_groups()).is_equal(changed)
	print("T-198 live: %d masts and %d wires; the PI drag moved %d of %d kept slots, %d of %d groups changed" % [
		masts.size(), wires.size(), moved, kept, changed, groups_after.size()])
	# One undo restores the masts and wires; one more takes the generator away: its create was one entry.
	revision = _library.layer().revision()
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	await _wait_for_revision(revision + 1)
	await _settle()
	for object_id: String in rows_before:
		assert_array(Array(_library.layer().rows_of(object_id))).append_failure_message(object_id) \
			.is_equal(Array(rows_before[object_id] as PackedFloat64Array))
	assert_str(await _drawn_difference(generator_id)).is_empty()
	revision = _library.layer().revision()
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	await _wait_for_revision(revision + 1)
	await _settle()
	assert_array(_objects_of(generator_id)).is_empty()


## Criterion 2 (the client half): the platform over the curved, canted range is drawn from `generator.mesh` as received.
func test_a_platform_on_a_curved_canted_range_is_drawn_from_its_swept_mesh() -> void:
	if not _require_ready():
		return
	var cant := await Backend.request("design.edit", {"design_id": _design_id, "edit": {"kind": "set_cant", "pi_index": _CANT_PI,
		"cant_mm": _CANT_MM}})
	assert_str(cant.type).append_failure_message(str(cant.error)).is_equal("res")
	await _settle()
	var generator_id := await _create("platform", _PLATFORM_RANGE.x, _PLATFORM_RANGE.y)
	assert_str(generator_id).is_not_empty()
	var waited := 0.0
	while _editor.swept().chunk_count() == 0 and waited < 5.0:
		await get_tree().process_frame
		waited += get_process_delta_time()
	var sections := _objects_of(generator_id)
	assert_int(sections.size()).is_equal(1)
	var section := String(sections[0])
	assert_bool(_editor.swept().object_ids().has(section)).is_true()
	assert_int(_library.layer().rows_of(section).size()).is_equal(0)
	assert_int(_library.layer().transforms_of(section).size()).is_greater(0)
	var mesh := await Backend.request("generator.mesh", {"id": generator_id})
	assert_str(mesh.type).is_equal("res")
	var chunk: Dictionary = mesh.result["chunks"][0]
	assert_str(String(chunk["object_id"])).is_equal(section)
	var blob: PackedVector3Array = mesh.blobs["vertices_%d" % int(chunk["chunk_index"])]
	var drawn := _editor.swept().vertex_buffer(section)
	assert_int(drawn.size()).is_equal(blob.size())
	assert_array(Array(drawn)).is_equal(Array(blob))
	var origin: Array = chunk["tile_origin"]
	assert_vector(_editor.swept().node_of(section).position).is_equal(Vector3(float(origin[0]), float(origin[1]), float(origin[2])))
	var indices: PackedInt32Array = mesh.blobs["indices_%d" % int(chunk["chunk_index"])]
	var drawn_indices := PackedInt32Array()
	var surfaces := _editor.swept().node_of(section).mesh
	for surface in surfaces.get_surface_count():
		drawn_indices.append_array(surfaces.surface_get_arrays(surface)[Mesh.ARRAY_INDEX] as PackedInt32Array)
	assert_int(drawn_indices.size()).is_equal(indices.size())
	print("T-198 live: platform %s swept with %d vertices and %d triangles at tile %s" % [section.left(8), blob.size(), indices.size() / 3,
		str(origin)])


## Criterion 3.
func test_the_inspector_sets_refuses_flags_and_goes_to_what_was_not_placed() -> void:
	if not _require_ready():
		return
	var s_from := _s_p - 300.0
	var s_to := _s_p + 300.0
	var generator_id := await _create("catenary", s_from, s_to)
	assert_str(generator_id).is_not_empty()
	var box := VBoxContainer.new()
	add_child(box)
	auto_free(box)
	var section := _editor.show_section(box, _library.layer().generator(generator_id))
	await _settle()
	_sent.clear()
	# A parameter edit: exactly one generator.set.
	var revision := _library.layer().revision()
	var field := section.field("parameter.contact_height")
	field.text = "6"
	field.text_changed.emit("6")
	field.text_submitted.emit("6")
	await _wait_for_revision(revision + 1)
	await _settle()
	assert_int(_sent_methods("generator.set").size()).is_equal(1)
	assert_array(_sent_methods("generator.create")).is_empty()
	assert_dict(_sent_methods("generator.set")[0]["params"]).is_equal({"id": generator_id,
		"parameters": {"mast_offset": 3.0, "contact_height": 6.0, "system_height": 1.4, "ground_drop": 0.6}})
	# A refused value: a range of 5 m, shorter than the shortest span. Its sentence shows beside it, and the value is put back.
	section = _editor.section()
	var to_field := section.field("track.0.to")
	var shown := to_field.value()
	to_field.text = NumberField.exact_text(s_from + 5.0) + " m"
	to_field.text_changed.emit(to_field.text)
	to_field.text_submitted.emit(to_field.text)
	await _settle()
	assert_str(section.error_text("track.0.to")).contains(Fmt.length_m(5.0))
	assert_float(to_field.value()).is_equal(shown)
	print("T-198 live: the refusal reads \"%s\"" % section.error_text("track.0.to"))
	# An imported pack without the stagger, made active: the generator is flagged and the section says what is missing.
	var path := ProjectSettings.globalize_path("res://").path_join(_EXAMPLE_PACK_RELATIVE_PATH).simplify_path()
	var text := FileAccess.get_file_as_string(path).replace("name: example heavy rail", "name: no stagger test") \
		.replace("  catenary.stagger_m: 0.2 m\n", "")
	var imported := await Backend.request("rules.import", {"text": text})
	assert_str(imported.type).append_failure_message(str(imported.error)).is_equal("res")
	revision = _library.layer().revision()
	assert_str((await Backend.request("rules.set_active", {"mode": _MODE, "hash": String(imported.result["hash"])})).type).is_equal("res")
	await _wait_for_revision(revision + 1)
	await _settle(0.6)
	assert_array(_library.layer().generator(generator_id).get("flags", [])).contains(["rule.limit_missing"])
	section = _editor.section()
	var waited := 0.0
	while not section.flag_text().contains(SystemsText.limit_title("catenary.stagger_m")) and waited < 3.0:
		await get_tree().process_frame
		waited += get_process_delta_time()
	assert_str(section.flag_text()).contains(SystemsText.limit_title("catenary.stagger_m"))
	assert_str(section.flag_text()).contains(SystemsText.mode_title(_MODE))
	print("T-198 live: the flag reads \"%s\"" % section.flag_text())
	# The example pack again: the clean rerun clears the flag at the next patch.
	revision = _library.layer().revision()
	assert_str((await Backend.request("rules.set_active", {"mode": _MODE, "hash": _example_hash})).type).is_equal("res")
	await _wait_for_revision(revision + 1)
	await _settle(0.6)
	assert_array(_library.layer().generator(generator_id).get("flags", [])).is_empty()
	assert_str(_editor.section().flag_text()).is_empty()
	# A crossing over road B places one barrier only: the other falls off the road, and "Go to" names the road and the station.
	var crossing_id := await _create("crossing", _s_b - 100.0, _s_b + 100.0, _road_b)
	assert_str(crossing_id).is_not_empty()
	section = _editor.show_section(box, _library.layer().generator(crossing_id))
	waited = 0.0
	while section.place_texts().is_empty() and waited < 3.0:
		await get_tree().process_frame
		waited += get_process_delta_time()
	assert_int(section.place_texts().size()).is_equal(1)
	assert_str(String(section.not_placed()[0]["slot"])).is_equal("barrier@%s+%s:before" % [_design_id, _road_b])
	var went: Array = []
	_editor.go_requested.connect(func(design_id: String, s: float) -> void: went.append([design_id, s]), CONNECT_ONE_SHOT)
	section.go_buttons()[0].pressed.emit()
	assert_int(went.size()).is_equal(1)
	assert_str(String(went[0][0])).is_equal(_road_b)
	assert_float(float(went[0][1])).is_equal(float(section.not_placed()[0]["args"]["station"]))
	print("T-198 live: not placed: %s" % section.place_texts()[0])


## Criterion 4.
func test_a_level_crossing_draws_its_deck_and_barriers_and_a_parallel_road_is_refused_beside_the_road() -> void:
	if not _require_ready():
		return
	var generator_id := await _create("crossing", _s_a - 100.0, _s_a + 100.0, _road_a)
	assert_str(generator_id).is_not_empty()
	var slots := _slots_of(generator_id)
	var crossing := "%s+%s" % [_design_id, _road_a]
	assert_array(slots.keys()).contains_exactly_in_any_order(["deck@" + crossing, "barrier@%s:before" % crossing, "barrier@%s:after" % crossing])
	for object_id: String in slots.values():
		assert_int(_library.layer().rows_of(object_id).size()).append_failure_message(object_id).is_greater(0)
	assert_str(await _drawn_difference(generator_id)).is_empty()
	# Road P runs beside the rail: refused beside the road field, and nothing is made.
	var cursor := await _history_cursor()
	var dialog := await _dialog_with_range("crossing", _s_p - 100.0, _s_p + 100.0)
	dialog.set_road(_road_p)
	assert_bool(await dialog.submit()).is_false()
	assert_str(dialog.error_text(RuleDialog.FIELD_ROAD)).is_equal(SystemsText.template_of("rule.no_intersection"))
	assert_str(dialog.error_text(RuleDialog.FIELD_TRACKS)).is_empty()
	assert_bool(dialog.visible).is_true()
	assert_int(await _history_cursor()).is_equal(cursor)


## T-280: a whole crossing chosen from the candidates is placed as one step on one layer, its arms lie at their open angle as sent, and
## one undo removes all of it.
func test_a_whole_crossing_is_chosen_from_the_marked_places_and_placed_in_one_step() -> void:
	if not _require_ready():
		return
	var cursor := await _history_cursor()
	await _editor.open_dialog(SystemsText.CROSSING)
	var dialog := _editor.dialog()
	assert_str(String(dialog.rule()["name"])).is_equal("example_level_crossing")
	var place := dialog.crossing_options().place_option()
	assert_int(_editor.marks().ring_count()).is_equal(place.item_count - 1)
	var chosen := -1
	for index in place.item_count - 1:
		dialog.choose_place(index)
		if dialog.road() == _road_a:
			chosen = index
			break
	assert_int(chosen).is_not_equal(-1)
	var ranges := dialog.tracks()
	assert_int(ranges.size()).is_equal(1)
	assert_bool(float(ranges[0]["s_from"]) < _s_a and _s_a < float(ranges[0]["s_to"])).is_true()
	var made: Array = []
	dialog.created.connect(func(generator_id: String, _envelope: IpcEnvelope) -> void: made.append(generator_id), CONNECT_ONE_SHOT)
	var revision := _library.layer().revision()
	assert_bool(await dialog.submit()).is_true()
	await _wait_for_revision(revision + 1)
	await _settle()
	assert_int(await _history_cursor()).is_equal(cursor + 1)
	assert_int(made.size()).is_equal(1)
	if made.is_empty():
		return
	var generator_id := String(made[0])
	var crossing := "%s+%s" % [_design_id, _road_a]
	var slots := _slots_of(generator_id)
	assert_array(slots.keys()).contains(["deck_rubber@%s:%s" % [crossing, _design_id], "light@%s:before" % crossing, "barrier_arm@%s:after" % crossing,
		"cross@%s:before" % crossing, "stop_line@%s:after" % crossing, "cabinet@%s" % crossing])
	assert_str(await _drawn_difference(generator_id)).is_empty()
	for object_id: String in slots.values():
		assert_str(_library.layer().kind_of(object_id)).is_equal(SystemsText.CROSSING_LAYER_KIND)
	revision = _library.layer().revision()
	await Backend.request("history.undo", {})
	await _wait_for_revision(revision + 1)
	await _settle()
	assert_int(_objects_of(generator_id).size()).is_equal(0)


## Criterion 3's "Go to" in the app's own scene: the station cursor moves to the place, and the 3D view and the plan view frame it.
func test_go_to_in_the_app_moves_the_cursor_and_frames_3d_and_plan() -> void:
	if not _require_ready():
		return
	_previous_window = get_window().size
	get_window().size = Vector2i(1600, 900)
	_main = (load(_MAIN_SCENE_PATH) as PackedScene).instantiate()
	get_tree().root.add_child(_main)
	var elapsed := 0.0
	while not _main.is_scene_ready() and elapsed < _READY_TIMEOUT_SEC * 4.0:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	var shell: UiShell = _main.shell()
	assert_object(shell.ribbon().added_group(Ribbon.SYSTEMS_GROUP)).is_not_null()
	var systems: SystemsEditor = _main.systems_editor()
	await systems.refresh_rules()
	assert_bool(systems.group().is_kind_enabled("catenary")).is_true()
	var layer: ObjectLayer = _main.library_editor().layer()
	await layer.refresh()
	var crossing := ""
	for generator_id: String in layer.generator_ids():
		var inputs: Dictionary = (layer.generator(generator_id).get("spec", {}) as Dictionary).get("inputs", {})
		if inputs.get("road") is String and inputs["road"] == _road_b:
			crossing = generator_id
	if crossing.is_empty():
		crossing = String((await Backend.request("generator.create", {"kind": "rule", "ref": "", "spec": {"kind": "rule",
			"rule": "example_crossing", "inputs": {"tracks": [{"design": _design_id, "s_from": _s_b - 100.0, "s_to": _s_b + 100.0}],
			"side": 1, "road": _road_b}}})).result.get("generator_id", ""))
		await layer.refresh()
	var box := VBoxContainer.new()
	add_child(box)
	auto_free(box)
	var section := systems.show_section(box, layer.generator(crossing))
	var waited := 0.0
	while section.go_buttons().is_empty() and waited < 3.0:
		await get_tree().process_frame
		waited += get_process_delta_time()
	assert_int(section.go_buttons().size()).is_equal(1)
	var table: AlignmentTable = await Session.fetch_alignment_table(_road_b)
	var station := clampf(float(section.not_placed()[0]["args"]["station"]), table.station_start(), table.station_end())
	var target64 := table.position64_at(station)
	var camera_manager: CameraManager = _main.camera_manager()
	var plan: PlanViewMode = _main.plan_view()
	EventBus.station_hovered.connect(_on_hovered)
	for mode: CameraManager.Mode in [CameraManager.Mode.ORBIT, CameraManager.Mode.PLAN]:
		camera_manager.set_mode(mode)
		_hovered.clear()
		plan.set_centre(Origin.offset64(target64, Vector3(500.0, 0.0, 500.0)))
		section.go_buttons()[0].pressed.emit()
		waited = 0.0
		while _hovered.is_empty() and waited < 3.0:
			await get_tree().process_frame
			waited += get_process_delta_time()
		assert_array(_hovered).contains([[_road_b, station, String(ChecksSession.CURSOR_SOURCE)]])
		assert_vector(plan.centre()).is_equal_approx(Origin.local_of(target64), Vector3.ONE * 1e-3)
		if mode == CameraManager.Mode.ORBIT:
			# The view holds the place, shifted beside the panels by the shell's framing offset: wait until the flight ends, then the place
			# shows inside the 3D view.
			waited = 0.0
			var still := 0
			var last := camera_manager.focus_point()
			while (waited < 0.5 or still < 10) and waited < 8.0:
				await get_tree().process_frame
				waited += get_process_delta_time()
				still = still + 1 if camera_manager.focus_point().distance_to(last) < 1e-3 else 0
				last = camera_manager.focus_point()
			assert_bool(camera_manager.is_held()).is_true()
			var camera := camera_manager.active_camera()
			var view := camera.get_viewport().get_visible_rect()
			var shown := camera.unproject_position(Origin.local_of(target64))
			print("T-198 live: go to holds the 3D view %.1f m from the place, which shows at %s in %s" % [
				camera_manager.focus_point().distance_to(Origin.local_of(target64)), str(shown), str(view.size)])
			assert_bool(camera.is_position_behind(Origin.local_of(target64))).is_false()
			assert_bool(view.grow(-0.1 * view.size.y).has_point(shown)).append_failure_message(
				"the 3D view did not frame the place: it shows at %s" % str(shown)).is_true()
		else:
			assert_int(camera_manager.mode()).is_equal(CameraManager.Mode.PLAN)
	EventBus.station_hovered.disconnect(_on_hovered)
	camera_manager.set_mode(CameraManager.Mode.ORBIT)


func _on_hovered(alignment_id: String, station: float, source: StringName) -> void:
	_hovered.append([alignment_id, station, String(source)])

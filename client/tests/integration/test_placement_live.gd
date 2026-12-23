extends GdUnitTestSuite
## Placement against the real backend (T-193, acceptance criteria 1, 2 and 3). The Kralupy LandXML is imported into a new project and
## its longest alignment is derived into a design. A [LibraryEditor] runs in a 1280 x 720 view with a camera over the design's
## sharpest curve, and every tool is driven by scripted pointer and key events through the editor's own input paths.
##
## 1. A mast array along the curve with a spacing table, a world fence row placed with Ctrl+click, and a PI drag through T-174's
##    tool: the masts follow (the rows drawn equal `object.instances`), the fence does not move, and undo restores both.
## 2. A 2 s hover updates the ghost at least 30 times a second; a place commits and draws within 300 ms, an array of 400 masts within
##    500 ms, each judged by the median and tail of its samples (ten arrays, each but the last undone before the next: T-209 D's
##    rule of at least ten samples, T-271). The frame times and every sample are printed.
## 3. 5000 scattered trees draw as one MultiMesh per mesh key and tile, and cost at most 4 ms of frame time at the 95th percentile.
##
## `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _SPACING_TABLE := "0: 40; 1000: 60"
const _OFFSET_M := 3.5
const _PLACE_LIMIT_MS := 300.0
const _PLACES := 10
const _ARRAY_LIMIT_MS := 500.0
const _ARRAY_SAMPLES := 10
const _GHOST_RATE_MIN := 30.0
const _HOVER_SEC := 2.0
const _FRAME_COST_LIMIT_MS := 4.0
const _TREES := 5000
## A hang guard, unscaled: on the Windows runner the commit of 5000 trees and their redraw once took longer than the other tests' 5 s.
const _SCATTER_GUARD_SEC := 30.0

var _design_id := ""
var _stations := PackedFloat32Array()
var _positions := PackedVector3Array()
var _curvature := PackedFloat32Array()
var _viewport: SubViewport
var _camera: Camera3D
var _editor: LibraryEditor


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	var created := await Backend.request("project.new", {})
	if created.type != "res":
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


func after() -> void:
	Backend.shutdown()
	Origin.clear_base_point()


func before_test() -> void:
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(1280, 720)
	add_child(_viewport)
	_camera = Camera3D.new()
	_camera.far = 20000.0
	_viewport.add_child(_camera)
	_editor = LibraryEditor.new()
	add_child(_editor)
	_editor.setup(null, _viewport, null)
	await _editor.refresh()


func after_test() -> void:
	_editor.end_tool()
	_editor.queue_free()
	_viewport.queue_free()
	await get_tree().process_frame


func _require_ready() -> bool:
	if _design_id.is_empty() or _positions.is_empty():
		fail("the Kralupy design could not be derived")
		return false
	return true


## The frame row of the design's sharpest curve.
func _curve_row() -> int:
	var best := 0
	for row in _curvature.size():
		if absf(_curvature[row]) > absf(_curvature[best]):
			best = row
	return best


## The row nearest the station `s`.
func _row_at(s: float) -> int:
	var best := 0
	for row in _stations.size():
		if absf(_stations[row] - s) < absf(_stations[best] - s):
			best = row
	return best


## The point `offset` metres left of the design's centre at row `row` (Godot axes).
func _beside(row: int, offset: float) -> Vector3:
	var next := mini(row + 1, _positions.size() - 1)
	var previous := maxi(row - 1, 0)
	var tangent := (_positions[next] - _positions[previous]).normalized()
	var left := Vector3(tangent.z, 0.0, -tangent.x)
	return _positions[row] + left * offset


func _look_at(target: Vector3, distance: float) -> void:
	_camera.look_at_from_position(target + Vector3(0.0, distance, distance * 0.35), target)
	_editor.set_pick_height(target.y)


func _move(at: Vector3) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = _camera.unproject_position(at)
	_editor.handle_world_event(motion)


func _click(at: Vector3, ctrl: bool = false) -> void:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.ctrl_pressed = ctrl
	press.position = _camera.unproject_position(at)
	_editor.handle_world_event(press)
	var release := press.duplicate() as InputEventMouseButton
	release.pressed = false
	_editor.handle_world_event(release)


func _key(keycode: Key) -> void:
	var key := InputEventKey.new()
	key.keycode = keycode
	key.pressed = true
	_editor.handle_key(key)


func _wait(seconds: float = 0.25) -> void:
	await get_tree().create_timer(seconds).timeout


func _sha(entry_name: String) -> String:
	return String(_editor.catalogue().entry_named(entry_name).get("sha256", ""))


## Moves the pointer to `at` and waits until the newest snap reply is drawn.
func _hover(at: Vector3) -> void:
	_move(at)
	await _wait()


func _instances() -> IpcEnvelope:
	return await Backend.request("object.instances", {})


## The rows of `object_id` in an `object.instances` reply, each as its 12 floats' text, sorted: a set to compare with what is drawn.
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


static func _row_set(rows: PackedFloat64Array) -> Array:
	var out: Array = []
	for index in rows.size() / 12:
		out.append(var_to_str(rows.slice(12 * index, 12 * index + 12)))
	out.sort()
	return out


## Every object's drawn rows against `object.instances`, bit for bit: the first object whose rows differ, or "".
func _drawn_difference() -> String:
	var envelope := await _instances()
	for object_id: String in _editor.layer().object_ids():
		var drawn := _row_set(_editor.layer().rows_of(object_id))
		var sent := _backend_rows(envelope, object_id)
		if drawn != sent:
			return "%s: drawn %d rows, sent %d" % [object_id, drawn.size(), sent.size()]
	return ""


## The objects the layer holds that are not in `before`: those a generator made, or those placed alone.
func _new_ids(before: Array, generator: bool) -> Array:
	var out: Array = []
	for object_id: String in _editor.layer().object_ids():
		if not before.has(object_id) and (_editor.layer().object(object_id).get("generator") != null) == generator:
			out.append(object_id)
	return out


func _wait_for_revision(revision: int, guard_sec := 5.0) -> void:
	var waited := 0.0
	while _editor.layer().revision() < revision and waited < guard_sec:
		await get_tree().process_frame
		waited += get_process_delta_time()


static func _percentile(samples: Array, fraction: float) -> float:
	var sorted := samples.duplicate()
	sorted.sort()
	return float(sorted[clampi(int(ceil(fraction * sorted.size())) - 1, 0, sorted.size() - 1)])


## Criterion 1.
func test_masts_follow_a_pi_drag_the_fence_stays_and_undo_restores_both() -> void:
	if not _require_ready():
		return
	var curve := _curve_row()
	var start := _row_at(_stations[curve] - 300.0)
	var end := _row_at(_stations[curve] + 300.0)
	_look_at(_positions[curve], 500.0)
	# The mast array, from two clicks on the track and a pointer 3.5 m left of it, with the spacing table.
	_editor.choose(_sha("catenary_mast_assembly"))
	assert_bool(_editor.start_tool(LibraryEditor.ARRAY)).is_true()
	await _hover(_beside(start, _OFFSET_M))
	_click(_beside(start, _OFFSET_M))
	await _hover(_beside(end, _OFFSET_M))
	_click(_beside(end, _OFFSET_M))
	await _hover(_beside(curve, _OFFSET_M))
	_editor.card().spacing_submitted.emit(_SPACING_TABLE)
	await _wait(0.5)
	var spec := _editor.array_tool().spec()
	assert_int(int(spec["side"])).is_equal(1)
	assert_float(float(spec["offset_y"])).is_equal_approx(_OFFSET_M, 0.5)
	var ghost_count := _editor.ghost().instance_count()
	assert_int(ghost_count).is_greater(0)
	var before_ids := _editor.layer().object_ids()
	var revision := _editor.layer().revision()
	_key(KEY_ENTER)
	await _wait_for_revision(revision + 1)
	var masts := _new_ids(before_ids, true)
	assert_int(masts.size()).append_failure_message("no mast was placed").is_greater(5)
	# The ghost drew what the array placed: the same number of instances.
	var placed_instances := 0
	for mast: String in masts:
		placed_instances += _editor.layer().rows_of(mast).size() / 12
	assert_int(placed_instances).is_equal(ghost_count)
	# The fence row: three panels 25 m right of the curve, with Ctrl+click, then Esc.
	_editor.choose(_sha("fence_panel"))
	_editor.set_snap_track(false)
	assert_bool(_editor.start_tool(LibraryEditor.PLACE)).is_true()
	_editor.place_tool().set_height_ref("absolute")
	for step in 3:
		var at := _beside(curve + 2 * step, -25.0)
		await _hover(at)
		revision = _editor.layer().revision()
		_click(at, true)
		await _wait_for_revision(revision + 1)
	assert_str(String(_editor.active_tool())).is_equal("place")
	_key(KEY_ESCAPE)
	assert_str(String(_editor.active_tool())).is_empty()
	_editor.set_snap_track(true)
	var fences := _new_ids(before_ids, false)
	assert_int(fences.size()).is_equal(3)
	assert_str(await _drawn_difference()).is_empty()
	var masts_before := {}
	for mast: String in masts:
		masts_before[mast] = _editor.layer().rows_of(mast)
	var fences_before := {}
	for fence: String in fences:
		fences_before[fence] = _editor.layer().rows_of(fence)
	# The PI drag, through T-174's tool.
	var design := await Backend.request("design.get", {"design_id": _design_id})
	var pis: Array = design.result.get("pis", [])
	var curve_plan := Origin.plan_of(_positions[curve].x, _positions[curve].z)
	var order: Array = range(1, pis.size() - 1)
	order.sort_custom(func(i: int, j: int) -> bool:
		return Vector2(float(pis[i]["e"]) - curve_plan[0], float(pis[i]["n"]) - curve_plan[1]).length() \
			< Vector2(float(pis[j]["e"]) - curve_plan[0], float(pis[j]["n"]) - curve_plan[1]).length())
	revision = _editor.layer().revision()
	var patches := _editor.layer().patch_count()
	var edited: IpcEnvelope = null
	# The nearest PI and the first small shift the design accepts: a shift can make the curves either side overlap.
	for index: int in order.slice(0, 4):
		for shift: Vector2 in [Vector2(-2.0, 0.0), Vector2(2.0, 0.0), Vector2(0.0, -2.0), Vector2(0.0, 2.0)]:
			var drag := PiDragTool.new(Callable(Backend, "request"), func(_seq: int, _envelope: IpcEnvelope) -> void: pass)
			drag.begin(_design_id, index, float(pis[index]["e"]), float(pis[index]["n"]), true)
			drag.set_pointer(shift, Vector2.ZERO)
			drag.pump()
			await _wait(0.3)
			edited = await drag.release()
			if edited != null and edited.type == "res":
				print("T-193 live: PI %d dragged by %s m" % [index, str(shift)])
				break
		if edited != null and edited.type == "res":
			break
	assert_str(edited.type).append_failure_message(str(edited.error)).is_equal("res")
	await _wait_for_revision(revision + 1)
	await _wait(0.3)
	assert_int(_editor.layer().patch_count() - patches).append_failure_message("the follow took more than one patch").is_equal(1)
	assert_str(await _drawn_difference()).is_empty()
	var moved := 0
	for mast: String in masts:
		if _editor.layer().object_ids().has(mast) and _editor.layer().rows_of(mast) != masts_before[mast]:
			moved += 1
	assert_int(moved).append_failure_message("no mast followed the PI").is_greater(0)
	for fence: String in fences:
		assert_array(Array(_editor.layer().rows_of(fence))).is_equal(Array(fences_before[fence] as PackedFloat64Array))
	# Undo restores the masts; the fence never moved.
	revision = _editor.layer().revision()
	var undone := await Backend.request("history.undo", {})
	assert_str(undone.type).is_equal("res")
	await _wait_for_revision(revision + 1)
	await _wait(0.3)
	for mast: String in masts:
		assert_array(Array(_editor.layer().rows_of(mast))).append_failure_message(mast).is_equal(Array(masts_before[mast] as PackedFloat64Array))
	for fence: String in fences:
		assert_array(Array(_editor.layer().rows_of(fence))).is_equal(Array(fences_before[fence] as PackedFloat64Array))
	assert_str(await _drawn_difference()).is_empty()
	print("T-193 live: %d masts (%d instances) on the curve, %d fences, %d masts followed the PI" % [masts.size(), placed_instances, fences.size(), moved])


## Criterion 2.
func test_the_ghost_keeps_30_updates_a_second_and_the_commits_draw_in_time() -> void:
	if not _require_ready():
		return
	var curve := _curve_row()
	_look_at(_positions[curve], 400.0)
	_editor.choose(_sha("signal_post"))
	assert_bool(_editor.start_tool(LibraryEditor.PLACE)).is_true()
	await _hover(_beside(curve, 4.0))
	var updates := _editor.place_tool().ghost_updates()
	var frames: Array = []
	var started := Time.get_ticks_usec()
	var last := started
	var step := 0
	while Time.get_ticks_usec() - started < int(_HOVER_SEC * 1e6):
		_move(_beside(_row_at(_stations[curve] - 100.0 + float(step % 200)), 4.0 + 0.01 * float(step % 7)))
		step += 1
		await get_tree().process_frame
		var now := Time.get_ticks_usec()
		frames.append(float(now - last) / 1000.0)
		last = now
	var seconds := float(Time.get_ticks_usec() - started) / 1e6
	var rate := float(_editor.place_tool().ghost_updates() - updates) / seconds
	print("T-193 live: ghost %.1f updates/s over %.2f s, %d pointer moves, frame p50 %.2f ms, p95 %.2f ms" % [
		rate, seconds, step, _percentile(frames, 0.5), _percentile(frames, 0.95)])
	assert_float(rate).is_greater_equal(TimingBudget.min_rate(self, _GHOST_RATE_MIN))
	assert_int(_editor.place_tool().loop().max_in_flight()).is_equal(1)
	# Places: click to the patched layer, _PLACES times 12 m apart (Ctrl keeps the tool), judged by their median and tail (F126).
	var place_ms: Array = []
	_editor.commit_drawn.connect(func(_method: String, ms: float) -> void: place_ms.append(ms))
	var waited := 0.0
	for place in _PLACES:
		var at := _beside(_row_at(_stations[curve] - 54.0 + 12.0 * float(place)), 4.0)
		await _hover(at)
		_click(at, true)
		waited = 0.0
		while place_ms.size() <= place and waited < 3.0:
			await get_tree().process_frame
			waited += get_process_delta_time()
		assert_int(place_ms.size()).is_equal(place + 1)
	print("T-193 live: %d places committed and drawn in %s ms" % [place_ms.size(), str(place_ms)])
	TimingBudget.assert_within_budget(self, place_ms, _PLACE_LIMIT_MS, "a place committed and drawn")
	_key(KEY_ESCAPE)
	# Arrays of 400 masts over the design, Enter to the patched layer, each but the last undone before the same array is committed
	# again: judged by their median and tail (F374).
	var array_ms: Array = []
	for sample in _ARRAY_SAMPLES:
		place_ms.clear()
		var slots := await _commit_the_400_mast_array()
		assert_int(slots).is_equal(400)
		waited = 0.0
		while place_ms.is_empty() and waited < 5.0:
			await get_tree().process_frame
			waited += get_process_delta_time()
		assert_int(place_ms.size()).is_equal(1)
		if place_ms.is_empty():
			return
		array_ms.append(float(place_ms[0]))
		print("T-193 live: an array of %d masts committed and drawn in %.1f ms (sample %d of %d)" % [
			slots, place_ms[0], sample + 1, _ARRAY_SAMPLES])
		if sample + 1 < _ARRAY_SAMPLES:
			var revision := _editor.layer().revision()
			var undone := await Backend.request("history.undo", {})
			assert_str(undone.type).is_equal("res")
			await _wait_for_revision(revision + 1)
			await _wait(0.3)
	print("T-193 live: %d arrays of 400 masts committed and drawn in %s ms" % [array_ms.size(), str(array_ms)])
	TimingBudget.assert_within_budget(self, array_ms, _ARRAY_LIMIT_MS, "an array of 400 masts committed and drawn")


## Coroutine. The Array tool's array of 400 masts from 50 m after the design's start to 10 rows before its end, 3.5 m left of it:
## two clicks, the spacing that gives 400 slots, and Enter once the preview holds them. Returns the preview's number of slots.
func _commit_the_400_mast_array() -> int:
	_editor.choose(_sha("catenary_mast_assembly"))
	_editor.start_tool(LibraryEditor.ARRAY)
	var first := _row_at(_stations[0] + 50.0)
	_look_at(_positions[first], 300.0)
	await _hover(_beside(first, _OFFSET_M))
	_click(_beside(first, _OFFSET_M))
	var last_row := _positions.size() - 10
	_look_at(_positions[last_row], 300.0)
	await _hover(_beside(last_row, _OFFSET_M))
	_click(_beside(last_row, _OFFSET_M))
	await _wait(0.3)
	var spec := _editor.array_tool().spec()
	var spacing := (float(spec["s_to"]) - float(spec["s_from"])) / 399.5
	_editor.card().spacing_submitted.emit(Fmt.number(spacing, 3, true))
	await _wait(1.0)
	var slots := (_editor.array_tool().array_reply().get("slots", []) as Array).size()
	if slots == 400:
		_key(KEY_ENTER)
	return slots


## The Objects group and its kind layers leave Session's layers with the editor that defined them, so no later view lists them.
func test_the_objects_layers_leave_with_the_editor() -> void:
	var world := SubViewport.new()
	add_child(world)
	var editor := LibraryEditor.new()
	add_child(editor)
	editor.setup(null, world, null)
	var ids := func() -> Array:
		return Session.layers().layers().map(func(layer: Dictionary) -> String: return String(layer["layer_id"])).filter(
			func(layer_id: String) -> bool: return layer_id == LibraryEditor.LAYER_ID or layer_id.begins_with(ObjectLayer.KIND_LAYER_PREFIX))
	assert_array(ids.call()).contains([LibraryEditor.LAYER_ID])
	editor.free()
	world.free()
	assert_array(ids.call()).is_empty()


## Criterion 3.
func test_5000_trees_draw_one_multimesh_per_key_and_tile_within_4_ms() -> void:
	if not _require_ready():
		return
	var curve := _curve_row()
	var centre := _beside(curve, -150.0)
	_look_at(centre, 900.0)
	_editor.choose(_sha("tree_simple"))
	assert_bool(_editor.start_tool(LibraryEditor.SCATTER)).is_true()
	var half := 400.0
	for corner: Vector2 in [Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1), Vector2(-1, 1)]:
		var at := centre + Vector3(corner.x * half, 0.0, corner.y * half)
		_click(at)
	_key(KEY_ENTER)
	assert_bool(_editor.scatter_tool().is_closed()).is_true()
	var area_ha := (2.0 * half) * (2.0 * half) / 10000.0
	_editor.scatter_tool().set_min_distance(2.0)
	_editor.scatter_tool().set_density(float(_TREES) / area_ha)
	await _wait(2.0)
	var points := (_editor.scatter_tool().reply().get("slots", []) as Array).size()
	assert_int(points).is_greater_equal(_TREES - 50)
	var revision := _editor.layer().revision()
	var committed_at := Time.get_ticks_msec()
	_key(KEY_ENTER)
	await _wait_for_revision(revision + 1, _SCATTER_GUARD_SEC)
	assert_int(_editor.layer().revision()).append_failure_message(
		"the trees were not drawn within %.0f s: %s" % [_SCATTER_GUARD_SEC, _editor.scatter_tool().message()]).is_greater(revision)
	print("T-193 live: %d trees committed and drawn in %d ms" % [points, Time.get_ticks_msec() - committed_at])
	await _wait(0.5)
	var trees := 0
	var groups := 0
	var seen := {}
	for group: Dictionary in _editor.layer().groups():
		if String(group["kind"]) != "vegetation":
			continue
		groups += 1
		trees += (group["ids"] as PackedStringArray).size()
		var identity := "%s|%s" % [group["mesh_key"], str(group["tile"])]
		assert_bool(seen.has(identity)).append_failure_message("two MultiMeshes for %s" % identity).is_false()
		seen[identity] = true
	print("T-193 live: %d trees in %d MultiMeshes (mesh keys x tiles)" % [trees, groups])
	assert_int(trees).is_greater_equal(_TREES - 50)
	var shown := await _frame_times(60)
	_editor.layer().visible = false
	var hidden := await _frame_times(60)
	_editor.layer().visible = true
	var cost := _percentile(shown, 0.95) - _percentile(hidden, 0.95)
	var builds := _editor.layer().build_count()
	await _frame_times(30)
	assert_int(_editor.layer().build_count()).is_equal(builds)
	print("T-193 live: frame p95 %.2f ms with the trees, %.2f ms without: %.2f ms of cost (p50 %.2f / %.2f)" % [
		_percentile(shown, 0.95), _percentile(hidden, 0.95), cost, _percentile(shown, 0.5), _percentile(hidden, 0.5)])
	assert_float(cost).is_less_equal(TimingBudget.scaled(self, _FRAME_COST_LIMIT_MS))


func _frame_times(count: int) -> Array:
	var out: Array = []
	var last := Time.get_ticks_usec()
	for frame in count:
		await get_tree().process_frame
		var now := Time.get_ticks_usec()
		out.append(float(now - last) / 1000.0)
		last = now
	return out

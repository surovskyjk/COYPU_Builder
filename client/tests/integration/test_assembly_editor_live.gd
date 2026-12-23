extends GdUnitTestSuite
## The assembly editor against the real backend (T-194, acceptance criteria 1, 5 and 6). The Kralupy LandXML is imported into a new
## project and its longest alignment is derived into a design. A [LibraryEditor] runs in a 1280 x 720 view; the editor opens from it
## as New assembly… does, and every part comes in by a scripted drop at a pointer position in the editor's preview, 0.3 m beside the
## attach point it aims at.
##
## 1. The starter `catenary_mast_assembly` is built in the editor: five drops, the names typed in the grid, the parameters typed and
##    linked, a turn and its undoing with the turn buttons, and the header typed in the Text tab. Saved, its text equals
##    `assembly.format` of the starter byte for byte, and its SHA-256 the starter's.
## 5. An assembly built in the editor (a mast on its foundation with a cantilever turned 15°) is saved, arrayed along the design's
##    sharpest curve with T-193's array tool, and follows a PI drag: the rows drawn equal `object.instances` (T-193's criterion 1).
## 6. Each drop commits and redraws within 100 ms, and the frame p95 while orbiting the preview is at most 16.7 ms. Printed.
##
## `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _OFFSET_M := 3.5
const _DROP_LIMIT_MS := 100.0
const _DROP_SAMPLES := 10
const _FRAME_LIMIT_MS := 16.7
const _MISS_M := 0.3
const _CLOSE_MISS_M := 0.15  # for the cantilever's upper insulator, about 0.5 m from its root in the view

var _design_id := ""
var _stations := PackedFloat32Array()
var _positions := PackedVector3Array()
var _curvature := PackedFloat32Array()
var _viewport: SubViewport
var _camera: Camera3D
var _library: LibraryEditor
var _drops: Array[float] = []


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
	_library = LibraryEditor.new()
	add_child(_library)
	_library.setup(null, _viewport, null)
	await _library.refresh()
	_drops.clear()


func after_test() -> void:
	_library.end_tool()
	_library.queue_free()
	_viewport.queue_free()
	await get_tree().process_frame


func _require_ready() -> bool:
	if _design_id.is_empty() or _positions.is_empty():
		fail("the Kralupy design could not be derived")
		return false
	return true


func _sha(entry_name: String) -> String:
	return String(_library.catalogue().entry_named(entry_name).get("sha256", ""))


func _wait(seconds: float = 0.25) -> void:
	await get_tree().create_timer(seconds).timeout


## Drops the entry `entry_name` at the preview's pixel over `point` (`<part>.<point>`), moved `miss` metres to the side across the view: the
## pointer a hand leaves beside a point. The first part is dropped at the view's centre. Records the drop's time.
func _drop(editor: AssemblyEditor, entry_name: String, point: String = "", miss: float = _MISS_M) -> bool:
	var camera := editor.preview_camera()
	var at := Vector2(editor.preview_viewport().size) * 0.5
	if not point.is_empty():
		var target: Variant = editor.snap().position_of(point)
		assert_object(target).append_failure_message("no attach point %s" % point).is_not_null()
		if target == null:
			return false
		at = camera.unproject_position((target as Vector3) + camera.global_basis.x * miss)
		var hover := editor.hover_at(_sha(entry_name), at)
		assert_str(String(hover.get("name", ""))).append_failure_message("the drag over %s highlights %s" % [point, str(hover)]).is_equal(point)
	var taken := await editor.drop_at(_sha(entry_name), at)
	assert_bool(taken).append_failure_message("%s on %s: %s" % [entry_name, point, editor.status_text()]).is_true()
	_drops.append(editor.last_drop_ms())
	return taken


## Drops the starter's five parts into the empty assembly of `editor`.
func _drop_the_starter(editor: AssemblyEditor) -> void:
	await _drop(editor, "foundation_block")
	await _drop(editor, "catenary_mast_h", "foundation_block.top")
	await _drop(editor, "cantilever_simple", "catenary_mast_h.bracket")
	await _drop(editor, "insulator_simple", "cantilever_simple.a", _CLOSE_MISS_M)
	await _drop(editor, "insulator_simple", "cantilever_simple.b")


## Types `typed` into the grid's field `field_name` and presses Enter, then waits for the edit and its preview.
func _type(editor: AssemblyEditor, field_name: String, typed: String) -> void:
	var field := editor.grid().find_child(field_name, true, false) as LineEdit
	assert_object(field).append_failure_message("no field %s in the grid" % field_name).is_not_null()
	field.text = typed
	field.text_submitted.emit(typed)
	await _settle(editor)


func _press(editor: AssemblyEditor, button_name: String) -> void:
	var button := editor.grid().find_child(button_name, true, false) as Button
	assert_object(button).append_failure_message("no button %s in the grid" % button_name).is_not_null()
	button.pressed.emit()
	await _settle(editor)


func _settle(editor: AssemblyEditor) -> void:
	await get_tree().process_frame
	var waited := 0.0
	while (editor.is_busy() or editor.text_view().is_modified()) and waited < 5.0:
		await get_tree().process_frame
		waited += get_process_delta_time()
	await _wait(0.1)


## Criterion 1: the starter built in the editor saves to the starter, byte for byte.
func test_the_starter_built_in_the_editor_saves_to_the_starter_byte_for_byte() -> void:
	var starter_entry := _library.catalogue().entry_named("catenary_mast_assembly")
	assert_str(String(starter_entry.get("text", ""))).is_not_empty()
	var editor := await _library.open_assembly_editor("")
	assert_bool(editor.visible).is_true()
	assert_str(editor.text()).is_equal(AssemblyEditor.NEW_ASSEMBLY)
	await _drop_the_starter(editor)
	assert_int(editor.parts().size()).is_equal(5)
	for pair: Array in [["foundation_block", "foundation"], ["catenary_mast_h", "mast"], ["cantilever_simple", "cantilever"],
			["insulator_simple", "insulator_a"], ["insulator_simple_2", "insulator_b"]]:
		editor.select_part(String(pair[0]))
		await _type(editor, "PartName", String(pair[1]))
		assert_str(editor.selected()).is_equal(String(pair[1]))
	# The assembly's parameters, typed in its grid, and passed down: the mast's linked from the menu, the cantilever's typed.
	editor.select_part("")
	for pair: Array in [
			["mast_offset", "3 m"],
			["wire_offset", "mast_offset"],
			["contact_height", "5.5 m"],
			["system_height", "1.4 m"],
			["ground_drop", "0.6 m"],
			["mast_height", "contact_height + system_height + 0.5 m + ground_drop"],
			["reach", "wire_offset - 0.15 m"],
	]:
		(editor.grid().find_child("NewParameterName", true, false) as LineEdit).text = String(pair[0])
		(editor.grid().find_child("NewParameterValue", true, false) as LineEdit).text = String(pair[1])
		await _press(editor, "AddParameter")
	editor.select_part("foundation")
	await _type(editor, "Pass_top_level", "-ground_drop")
	editor.select_part("mast")
	var link := editor.grid().find_child("Link_height", true, false) as MenuButton
	link.get_popup().index_pressed.emit(5)
	await _settle(editor)
	await _type(editor, "Pass_bracket_drop", "mast_height - ground_drop - contact_height - system_height")
	editor.select_part("cantilever")
	await _type(editor, "Pass_reach", "reach")
	await _type(editor, "Pass_system_height", "system_height")
	# A turn and back, with the turn buttons: 15° about the bracket's z, then none (the key leaves the text).
	await _press(editor, "TurnLeft")
	assert_float(float(editor.part("cantilever")["rotation_deg"])).is_equal(15.0)
	await _press(editor, "TurnRight")
	assert_float(float(editor.part("cantilever")["rotation_deg"])).is_equal(0.0)
	# The header, the name, the description and the attribution, typed in the Text tab.
	var header := ""
	for line in String(starter_entry["text"]).split("\n"):
		if not line.begins_with("#"):
			break
		header += line + "\n"
	var typed := header + editor.text().replace("name: new_assembly\n",
		"name: catenary_mast_assembly\ndescription: %s\n" % String(starter_entry.get("description", ""))) \
		.replace("attribution: the author\n", "attribution: %s\n" % String(starter_entry.get("attribution", "")))
	editor.text_view().editor().text = typed
	editor.text_view().apply()
	await _settle(editor)
	assert_str(editor.text()).is_equal(typed)
	var undo_steps := editor.undo_texts().size()
	var result := await editor.save_to_project()
	var formatted := await Backend.request("assembly.format", {"text": String(starter_entry["text"])})
	assert_str(formatted.type).is_equal("res")
	assert_bool(editor.text().to_utf8_buffer() == String(formatted.result["text"]).to_utf8_buffer()).append_failure_message(editor.text()).is_true()
	assert_str(String(result.get("sha256", ""))).is_equal(String(starter_entry["sha256"]))
	assert_str(String(result.get("sha256", ""))).is_equal(String(formatted.result["sha256"]))
	assert_str(String(starter_entry["text"]).sha256_text()).is_equal(String(result["sha256"]))
	assert_bool(editor.is_modified()).is_false()
	print("T-194 live: the starter in %d drops and %d steps; each drop drawn in %s ms" % [_drops.size(), undo_steps, str(_drops)])
	await _check_drops()
	editor.hide()


## Judges the drops of the test. The starter is dropped again, in an assembly that is not saved, until there are [constant _DROP_SAMPLES].
func _check_drops() -> void:
	while _drops.size() < _DROP_SAMPLES:
		var before := _drops.size()
		var editor := await _library.open_assembly_editor("")
		await _drop_the_starter(editor)
		editor.hide()
		if _drops.size() == before:
			return
	TimingBudget.assert_within_budget(self, _drops, _DROP_LIMIT_MS, "a dropped part drawn")


## Criterion 6: orbiting the preview keeps the frame p95 within 16.7 ms.
func test_orbiting_the_preview_keeps_the_frame_time() -> void:
	var editor := await _library.open_assembly_editor(String(_library.catalogue().entry_named("catenary_mast_assembly").get("text", "")))
	assert_int(editor.parts().size()).is_equal(5)
	await _wait(0.3)
	var samples: Array = []
	var last := Time.get_ticks_usec()
	for frame in 120:
		editor.orbit(0.02, 0.003 * sin(float(frame) * 0.1))
		await get_tree().process_frame
		var now := Time.get_ticks_usec()
		samples.append(float(now - last) / 1000.0)
		last = now
	samples.sort()
	var p95 := float(samples[int(ceil(0.95 * samples.size())) - 1])
	var p50 := float(samples[samples.size() / 2])
	print("T-194 live: orbiting the preview, frame p50 %.2f ms, p95 %.2f ms over %d frames" % [p50, p95, samples.size()])
	assert_float(p95).is_less_equal(TimingBudget.scaled(self, _FRAME_LIMIT_MS))
	editor.hide()


# --- criterion 5: the editor's assembly on the track -------------------------------------------------------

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


func _beside(row: int, offset: float) -> Vector3:
	var next := mini(row + 1, _positions.size() - 1)
	var previous := maxi(row - 1, 0)
	var tangent := (_positions[next] - _positions[previous]).normalized()
	var left := Vector3(tangent.z, 0.0, -tangent.x)
	return _positions[row] + left * offset


func _look_at(target: Vector3, distance: float) -> void:
	_camera.look_at_from_position(target + Vector3(0.0, distance, distance * 0.35), target)
	_library.set_pick_height(target.y)


func _move(at: Vector3) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = _camera.unproject_position(at)
	_library.handle_world_event(motion)


func _click(at: Vector3) -> void:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = _camera.unproject_position(at)
	_library.handle_world_event(press)
	var release := press.duplicate() as InputEventMouseButton
	release.pressed = false
	_library.handle_world_event(release)


func _key(keycode: Key) -> void:
	var key := InputEventKey.new()
	key.keycode = keycode
	key.pressed = true
	_library.handle_key(key)


func _hover(at: Vector3) -> void:
	_move(at)
	await _wait()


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


## Every object's drawn rows against `object.instances`, bit for bit: the first object whose rows differ, or "".
func _drawn_difference() -> String:
	var envelope := await Backend.request("object.instances", {})
	for object_id: String in _library.layer().object_ids():
		var drawn := _row_set(_library.layer().rows_of(object_id))
		var sent := _backend_rows(envelope, object_id)
		if drawn != sent:
			return "%s: drawn %d rows, sent %d" % [object_id, drawn.size(), sent.size()]
	return ""


func _wait_for_revision(revision: int) -> void:
	var waited := 0.0
	while _library.layer().revision() < revision and waited < 5.0:
		await get_tree().process_frame
		waited += get_process_delta_time()


## Criterion 5.
func test_an_assembly_built_in_the_editor_is_arrayed_along_the_curve_and_follows_a_pi_drag() -> void:
	if not _require_ready():
		return
	var editor := await _library.open_assembly_editor("")
	await _drop(editor, "foundation_block")
	await _drop(editor, "catenary_mast_h", "foundation_block.top")
	await _drop(editor, "cantilever_simple", "catenary_mast_h.bracket")
	editor.select_part("cantilever_simple")
	await _press(editor, "TurnLeft")
	assert_float(float(editor.part("cantilever_simple")["rotation_deg"])).is_equal(15.0)
	editor.text_view().editor().text = editor.text().replace("name: new_assembly\n", "name: editor_mast\n")
	editor.text_view().apply()
	await _settle(editor)
	var saved := await editor.save_to_project()
	assert_str(String(saved.get("name", ""))).is_equal("editor_mast")
	var sha := String(saved.get("sha256", ""))
	var waited := 0.0
	while _library.chosen() != sha and waited < 5.0:
		await get_tree().process_frame
		waited += get_process_delta_time()
	assert_str(_library.chosen()).append_failure_message("the saved assembly is chosen in the library").is_equal(sha)
	assert_str(_sha("editor_mast")).is_equal(sha)
	editor.hide()
	await _check_drops()
	# T-193's array along the sharpest curve, 3.5 m left of it, every 60 m.
	var curve := _curve_row()
	var start := _row_at(_stations[curve] - 300.0)
	var end := _row_at(_stations[curve] + 300.0)
	_look_at(_positions[curve], 500.0)
	assert_bool(_library.start_tool(LibraryEditor.ARRAY)).is_true()
	await _hover(_beside(start, _OFFSET_M))
	_click(_beside(start, _OFFSET_M))
	await _hover(_beside(end, _OFFSET_M))
	_click(_beside(end, _OFFSET_M))
	await _hover(_beside(curve, _OFFSET_M))
	_library.card().spacing_submitted.emit("60")
	await _wait(0.5)
	var before_ids := _library.layer().object_ids()
	var revision := _library.layer().revision()
	_key(KEY_ENTER)
	await _wait_for_revision(revision + 1)
	var masts: Array = []
	for object_id: String in _library.layer().object_ids():
		if not before_ids.has(object_id) and String(_library.layer().object(object_id).get("ref", "")) == sha:
			masts.append(object_id)
	assert_int(masts.size()).append_failure_message("no assembly was arrayed").is_greater(5)
	for mast: String in masts:
		assert_int(_library.layer().rows_of(mast).size() / 12).is_equal(3)
	assert_str(await _drawn_difference()).is_empty()
	var before := {}
	for mast: String in masts:
		before[mast] = _library.layer().rows_of(mast)
	# T-174's PI drag: the nearest PI that takes a small shift.
	var design := await Backend.request("design.get", {"design_id": _design_id})
	var pis: Array = design.result.get("pis", [])
	var curve_plan := Origin.plan_of(_positions[curve].x, _positions[curve].z)
	var order: Array = range(1, pis.size() - 1)
	order.sort_custom(func(i: int, j: int) -> bool:
		return Vector2(float(pis[i]["e"]) - curve_plan[0], float(pis[i]["n"]) - curve_plan[1]).length() \
			< Vector2(float(pis[j]["e"]) - curve_plan[0], float(pis[j]["n"]) - curve_plan[1]).length())
	revision = _library.layer().revision()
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
				break
		if edited != null and edited.type == "res":
			break
	assert_str(edited.type).append_failure_message(str(edited.error)).is_equal("res")
	await _wait_for_revision(revision + 1)
	await _wait(0.3)
	assert_str(await _drawn_difference()).is_empty()
	var moved := 0
	for mast: String in masts:
		if _library.layer().object_ids().has(mast) and _library.layer().rows_of(mast) != before[mast]:
			moved += 1
	assert_int(moved).append_failure_message("no assembly followed the PI").is_greater(0)
	print("T-194 live: %d editor-built assemblies on the curve, %d followed the PI; drops drawn in %s ms" % [masts.size(), moved, str(_drops)])

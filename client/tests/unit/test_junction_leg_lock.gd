extends GdUnitTestSuite
## A junction's generated leg in edit mode (T-188): its PIs and its VPIs follow the junction, so both sets of handles are locked with
## the sentence of `design.locked_by_junction`, a press on one starts no drag and sends nothing, and the status line says why. A main
## track stays editable. [signal AlignmentEditor.leg_lock_changed] fires as edit mode moves between a leg and a main track; the
## composition root hands it to the profile's [VpiHandles] (`main.gd`), as these tests do. The backend is a fake: a main track "main"
## and the junction "j-1"'s diverging leg "leg", each with three PIs and a frame table of 101 rows from station 0 to 100.

const _MAIN := "main"
const _LEG := "leg"
const _JUNCTION := "j-1"
const _LEG_NORTH_M := 4.0

var _sent: Array = []
var _statuses: Array[String] = []


class FakeCorridor extends RefCounted:
	func build(_alignment_id: String, _table: AlignmentTable, _chunk_length_m: float = 250.0) -> void:
		pass

	func rebuild_chunks(_table: AlignmentTable, _envelopes: Array) -> void:
		pass


class FakeCameras extends RefCounted:
	var camera: Camera3D

	func bind_corridor(_corridor: Object, _table: AlignmentTable) -> void:
		pass

	func update_table(_table: AlignmentTable) -> void:
		pass

	func active_camera() -> Camera3D:
		return camera


class FakeMain extends Node:
	var corridor_stub := FakeCorridor.new()
	var cameras := FakeCameras.new()

	func corridor() -> Object:
		return corridor_stub

	func camera_manager() -> Object:
		return cameras


func before_test() -> void:
	_sent.clear()
	_statuses.clear()
	EventBus.status_message.connect(_record_status)
	Session.set_import_coypu_result({"alignments": [
		{"alignment_id": _MAIN, "name": "Track 1", "mode": "heavy_rail", "station_start": 0.0, "station_end": 100.0, "length": 100.0, "design": true},
		{"alignment_id": _LEG, "name": "Track 1 diverging", "mode": "heavy_rail", "station_start": 0.0, "station_end": 100.0, "length": 100.0,
			"design": true},
	], "runs": []})


func after_test() -> void:
	EventBus.status_message.disconnect(_record_status)
	Session.set_import_coypu_result({"alignments": [], "runs": []})
	Session.selection().clear()


func _record_status(text: String) -> void:
	_statuses.append(text)


func _ok(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = result
	envelope.blobs = blobs
	return envelope


func _fail(message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": "E_BAD_PARAMS", "message": message}
	return envelope


static func _north_of(id: String) -> float:
	return _LEG_NORTH_M if id == _LEG else 0.0


## The `design.get` of `id`: three PIs on a straight east, the leg's 4 m north of the main track's; the leg names its junction.
func _design_get(id: String) -> IpcEnvelope:
	var north := _north_of(id)
	var result := {
		"design_id": id, "revision": 1, "status": "new", "keep_chainage_default": false, "name": id,
		"pis": [
			{"e": 0.0, "n": north, "radius": null, "entry": null, "exit": null, "locks": []},
			{"e": 50.0, "n": north, "radius": 400.0, "entry": null, "exit": null, "locks": []},
			{"e": 100.0, "n": north, "radius": null, "entry": null, "exit": null, "locks": []},
		],
		"vpis": [], "cant": [],
		"pi_info": [{"index": 0, "station_m": 0.0}, {"index": 1, "station_m": 49.75}, {"index": 2, "station_m": 100.0}],
		"vpi_info": [], "issues": [], "derived": null,
		"generated": {"junction": _JUNCTION, "role": "diverging"} if id == _LEG else null,
	}
	return _ok(result, {"pi_position": PackedVector3Array([Vector3(0, 0, -north), Vector3(50, 0, -north), Vector3(100, 0, -north)])})


func _table_reply(id: String) -> IpcEnvelope:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotation := PackedFloat32Array()
	var segment := PackedInt32Array()
	for index in 101:
		stations.append(float(index))
		positions.append(Vector3(float(index), 0.0, -_north_of(id)))
		rotation.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
		segment.append(0)
	var zeros := PackedFloat32Array()
	zeros.resize(101)
	return _ok({"alignment_id": id, "row_count": 101, "station_start": 0.0, "station_end": 100.0}, {
		"station": stations, "position": positions, "rotation": rotation, "roll": zeros, "pitch": zeros, "cant_mm": zeros,
		"curvature": zeros, "gradient": zeros, "elevation": zeros, "segment_index": segment,
	})


func _bands() -> Dictionary:
	return {
		"vpis": [{"station": 1000.0, "height": 200.0}, {"station": 1500.0, "height": 203.0}, {"station": 2000.0, "height": 201.0}],
		"vertical": [
			{"kind": "grade", "s0": 1000.0, "s1": 1470.0, "grade_permille": 6.0, "radius": null},
			{"kind": "circle", "s0": 1470.0, "s1": 1530.0, "grade_permille": null, "radius": 10000.0},
			{"kind": "grade", "s0": 1530.0, "s1": 2000.0, "grade_permille": -4.0, "radius": null},
		],
		"ticks": [{"station": 1470.0, "design_height": 202.82, "ground_height": null},
			{"station": 1530.0, "design_height": 202.88, "ground_height": null}],
		"horizontal": [], "cant": [], "chainage_breaks": [],
	}


func _profile() -> Dictionary:
	var stations := PackedFloat64Array()
	var rail := PackedFloat64Array()
	var ground := PackedFloat64Array()
	var flags := PackedByteArray()
	var zero := PackedFloat64Array()
	for i in 101:
		stations.append(1000.0 + 10.0 * i)
		rail.append(200.0 + 0.03 * i)
		ground.append(199.0)
		flags.append(0)
		zero.append(0.0)
	return {"station": stations, "rail_h": rail, "ground_h": ground, "flags": flags, "cut_area": zero, "fill_area": zero,
		"source": PackedByteArray(), "station_start": 1000.0, "station_end": 2000.0, "template": {}, "terrain_revision": 1,
		"source_names": []}


## The fake backend: a coroutine, as `Backend.request` is.
func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"design.get":
			return _design_get(String(params.get("design_id", "")))
		"alignment.frame_table":
			return _table_reply(String(params.get("alignment_id", "")))
		"alignment.bands":
			return _ok(_bands())
		"design.preview":
			return _ok({"seq": int(params.get("seq", 0)), "feasible": true, "issues": []})
		"design.edit":
			return _ok({"design_id": params.get("design_id"), "revision": 2, "status": "modified"})
	return _fail("unknown method %s" % method)


func _sent_of(method: String) -> Array:
	return _sent.filter(func(call: Dictionary) -> bool: return call["method"] == method)


## The sentence the backend's refusal `design.locked_by_junction` reads as, through the Junctions addon's table of keys.
func _locked_sentence(design_id: String) -> String:
	return JunctionMessages.text_of({"key": "design.locked_by_junction", "args": {"junction": _JUNCTION, "design": design_id}, "message": ""})


## An editor in a 800 x 600 3D view whose camera stands 400 m above PI 1 of `design_id`, looking straight down; edit mode not entered.
func _editor_in_view() -> Array:
	var world := SubViewport.new()
	world.size = Vector2i(800, 600)
	world.disable_3d = false
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.current = true
	var editor := AlignmentEditor.new()
	add_child(editor)
	auto_free(editor)
	var main := FakeMain.new()
	main.cameras.camera = camera
	add_child(main)
	auto_free(main)
	editor.setup(main, world, null)
	editor.set_request_override(Callable(self, "_fake"))
	editor.parallel_tracks().set_corridor_factory(func() -> Object: return FakeCorridor.new())
	return [editor, world, camera]


func _enter(parts: Array, design_id: String) -> AlignmentEditor:
	var editor: AlignmentEditor = parts[0]
	var camera: Camera3D = parts[2]
	var north := _north_of(design_id)
	camera.position = Vector3(50.0, 400.0, -north)
	camera.look_at(Vector3(50.0, 0.0, -north), Vector3(0.0, 0.0, -1.0))
	assert_bool(await editor.enter(design_id)).is_true()
	await get_tree().process_frame
	return editor


func _push_button(world: SubViewport, at: Vector2, pressed: bool) -> void:
	var button := InputEventMouseButton.new()
	button.button_index = MOUSE_BUTTON_LEFT
	button.pressed = pressed
	button.position = at
	button.global_position = at
	world.push_input(button, true)


func _push_motion(world: SubViewport, at: Vector2, from: Vector2) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	motion.relative = at - from
	motion.button_mask = MOUSE_BUTTON_MASK_LEFT
	world.push_input(motion, true)


func _frames(count: int) -> void:
	for i in count:
		await get_tree().process_frame


func _panel() -> ProfilePanel:
	var panel := ProfilePanel.new()
	panel.custom_minimum_size = Vector2(1200.0, 430.0)
	add_child(panel)
	auto_free(panel)
	panel.size = Vector2(1200.0, 430.0)
	panel.set_settings_path("user://test_junction_leg_lock_bands.cfg")
	panel.set_request_override(Callable(self, "_fake"))
	return panel


# --- the PI handles -------------------------------------------------------------------------------------------------

func test_a_legs_pi_handles_are_locked_with_the_junctions_sentence_and_a_drag_sends_nothing() -> void:
	var parts := _editor_in_view()
	var editor := await _enter(parts, _LEG)
	var world: SubViewport = parts[1]
	var handles := editor.handles()
	var sentence := _locked_sentence(_LEG)
	assert_str(sentence).contains(_JUNCTION)
	assert_bool(handles.is_locked()).is_true()
	assert_str(handles.lock_reason()).is_equal(sentence)
	assert_str(editor.leg_lock_reason()).is_equal(sentence)
	var press := handles.screen_position(1)
	assert_vector(press).is_equal_approx(Vector2(400.0, 300.0), Vector2(0.5, 0.5))
	_push_button(world, press, true)
	assert_bool(editor.tool().is_active()).append_failure_message("a press on a leg's handle started a drag").is_false()
	_push_motion(world, press + Vector2(60.0, 0.0), press)
	await _frames(4)
	_push_button(world, press + Vector2(60.0, 0.0), false)
	await _frames(4)
	assert_int(_sent_of("design.preview").size()).is_equal(0)
	assert_int(_sent_of("design.edit").size()).is_equal(0)
	assert_bool(_statuses.has(sentence)).append_failure_message("the press did not say why: %s" % str(_statuses)).is_true()


## The editor's own guard behind the handles': a press the handles let through on a leg still starts no drag.
func test_a_press_that_reaches_the_editor_on_a_leg_starts_no_drag() -> void:
	var parts := _editor_in_view()
	var editor := await _enter(parts, _LEG)
	var press := editor.handles().screen_position(1)
	editor.handles().pressed.emit(1, press, false, false)
	assert_bool(editor.tool().is_active()).append_failure_message("the editor began a drag of a leg's PI").is_false()
	assert_int(editor.selected()).is_equal(-1)
	await _frames(2)
	assert_int(_sent_of("design.preview").size()).is_equal(0)


func test_a_main_tracks_pi_handles_stay_editable() -> void:
	var parts := _editor_in_view()
	var editor := await _enter(parts, _MAIN)
	var world: SubViewport = parts[1]
	assert_bool(editor.handles().is_locked()).is_false()
	assert_str(editor.leg_lock_reason()).is_empty()
	var press := editor.handles().screen_position(1)
	_push_button(world, press, true)
	assert_bool(editor.tool().is_active()).append_failure_message("a press on a main track's handle started no drag").is_true()
	assert_int(editor.selected()).is_equal(1)
	editor.leave()


# --- the signal and the VPI handles ---------------------------------------------------------------------------------

func test_leg_lock_changed_fires_as_edit_mode_moves_between_a_leg_and_a_main_track() -> void:
	var parts := _editor_in_view()
	var editor: AlignmentEditor = parts[0]
	var fired: Array[String] = []
	editor.leg_lock_changed.connect(func(reason: String) -> void: fired.append(reason))
	await _enter(parts, _MAIN)
	assert_array(fired).is_empty()
	await _enter(parts, _LEG)
	assert_array(fired).is_equal([_locked_sentence(_LEG)])
	await _enter(parts, _MAIN)
	assert_array(fired).is_equal([_locked_sentence(_LEG), ""])
	await _enter(parts, _LEG)
	editor.leave()
	assert_array(fired).is_equal([_locked_sentence(_LEG), "", _locked_sentence(_LEG), ""])


func test_a_legs_vpi_handles_refuse_a_drag_with_the_sentence_and_a_main_tracks_take_one() -> void:
	var parts := _editor_in_view()
	var editor: AlignmentEditor = parts[0]
	var panel := _panel()
	var layer := panel.editor()
	editor.leg_lock_changed.connect(layer.set_locked)  # as main.gd wires it
	var refused: Array[String] = []
	layer.edit_refused.connect(func(sentence: String) -> void: refused.append(sentence))
	await _enter(parts, _LEG)
	panel.show_profile(_profile(), _LEG)
	panel.set_window_index(2)
	await panel.enter_design(_LEG)
	panel.show_profile(_profile(), _LEG)
	await _frames(2)
	var sentence := _locked_sentence(_LEG)
	assert_bool(layer.is_locked()).is_true()
	assert_str(layer.lock_reason()).is_equal(sentence)
	assert_str(layer.tooltip_text).is_equal(sentence)
	assert_int(layer.vpi_count()).is_equal(3)
	var at := layer.handle_position(1)
	assert_int(layer.pick(at)).is_equal(1)
	assert_bool(layer.press(at, false, false)).is_true()
	assert_bool(layer.tool().is_active()).append_failure_message("a press on a leg's VPI started a drag").is_false()
	assert_array(refused).is_equal([sentence])
	layer.drag_to(at + Vector2(10.0, -10.0), false, false)
	await layer.release_drag()
	await get_tree().create_timer(0.1).timeout
	assert_int(_sent_of("design.preview").size()).is_equal(0)
	assert_int(_sent_of("design.edit").size()).is_equal(0)
	panel.leave_design()
	await _enter(parts, _MAIN)
	await panel.enter_design(_MAIN)
	panel.show_profile(_profile(), _MAIN)
	await _frames(2)
	assert_bool(layer.is_locked()).is_false()
	assert_bool(layer.press(layer.handle_position(1), false, false)).is_true()
	assert_bool(layer.tool().is_active()).append_failure_message("a press on a main track's VPI started no drag").is_true()
	assert_array(refused).is_equal([sentence])
	panel.leave_design()
	editor.leave()

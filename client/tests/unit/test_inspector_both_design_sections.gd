extends GdUnitTestSuite
## Integration 4: the Inspector of an alignment design holds both design sections, T-182's Status, Stage and Properties
## ([DesignSections]) first and T-174's PI, transition and cant fields ([DesignInspectorSection]) after them; an imported alignment
## shows neither. The shell is the real one; the alignment editor is in edit mode on the design with a PI pressed in a 3D view seen
## from above. Both seams are scripted: the editor's requests and the design sections' ([method Session.set_design_request_override]).

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _DESIGN_ID := "d-1"
const _IMPORTED_ID := "al-1"
const _DESIGN := {"alignment_id": _DESIGN_ID, "name": "Synthetic design", "mode": "heavy_rail", "station_start": 0.0,
	"station_end": 100.0, "length": 100.0, "warnings": [], "profile_idealised": false, "design": true}
const _IMPORTED := {"alignment_id": _IMPORTED_ID, "name": "Synthetic line", "mode": "heavy_rail", "station_start": 0.0,
	"station_end": 500.0, "length": 500.0, "warnings": [], "profile_idealised": false}

var _window_size := Vector2i.ZERO


class FakeCorridor extends RefCounted:
	func build(_alignment_id: String, _table: AlignmentTable, _chunk_length_m: float = 250.0) -> void:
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
	_window_size = get_window().size
	Session.set_design_request_override(_sections_seam)
	Session.replace_project({"project_id": "p-synthetic", "crs": "EPSG:5514", "name": "Synthetic project", "base_point": null,
		"path": null, "dirty": false, "alignments": [_DESIGN, _IMPORTED]}, PackedStringArray())


func after_test() -> void:
	Session.selection().clear()
	Session.replace_project({"project_id": "", "crs": null, "base_point": null, "alignments": []}, PackedStringArray())
	await _settle()
	Session.set_design_request_override(Callable())
	get_window().size = _window_size


func _res(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = result
	envelope.blobs = blobs
	return envelope


## The design sections' requests (T-182).
func _sections_seam(method: String, _params: Dictionary) -> Variant:
	match method:
		"entity.get":
			return _res({"id": _DESIGN_ID, "kind": "alignment_design", "variant_id": "v-1", "lineage": "l-1", "status": "new",
				"stage_id": null, "props": {}})
		"entity.props_schema":
			return _res({"kind": "alignment_design", "user_max": 200, "text_max": 500, "key_pattern": "^[A-Za-z]",
				"sets": [{"name": "user", "fields": [], "free": true}]})
		"stage.list":
			return _res({"stages": []})
		"variant.list":
			return _res({"active": "v-1", "variants": []})
	var refused := IpcEnvelope.new()
	refused.type = "err"
	refused.error = {"code": "E_TEST", "message": "no reply scripted for %s" % method}
	return refused


## The alignment editor's requests (T-174): a design of three PIs and a straight frame table from station 0 to 100.
func _editor_seam(method: String, params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	match method:
		"design.get":
			return _res({"design_id": _DESIGN_ID, "revision": 1, "status": "new", "keep_chainage_default": true,
				"pis": [
					{"e": 0.0, "n": 0.0, "radius": null, "entry": null, "exit": null, "locks": []},
					{"e": 50.0, "n": 0.0, "radius": 400.0, "entry": null, "exit": null, "locks": []},
					{"e": 100.0, "n": 0.0, "radius": null, "entry": null, "exit": null, "locks": []},
				],
				"vpis": [], "cant": [], "pi_info": [], "vpi_info": [], "issues": []},
				{"pi_position": PackedVector3Array([Vector3(0, 0, 0), Vector3(50, 0, 0), Vector3(100, 0, 0)])})
		"alignment.frame_table":
			return _table()
		"design.preview":
			return _res({"seq": int(params.get("seq", 0)), "feasible": true, "issues": [], "length_m": 100.0, "delta_m": 0.0},
				{"position": PackedVector3Array([Vector3(0, 0, 0), Vector3(50, 0, 0), Vector3(100, 0, 0)])})
		"design.edit":
			return _res({"design_id": _DESIGN_ID, "revision": 2, "status": "modified"})
	var refused := IpcEnvelope.new()
	refused.type = "err"
	refused.error = {"code": "E_TEST", "message": "no reply scripted for %s" % method}
	return refused


func _table() -> IpcEnvelope:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotation := PackedFloat32Array()
	var zeros := PackedFloat32Array()
	var segment := PackedInt32Array()
	for index in 101:
		stations.append(float(index))
		positions.append(Vector3(float(index), 0.0, 0.0))
		rotation.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
		zeros.append(0.0)
		segment.append(0)
	return _res({"alignment_id": _DESIGN_ID, "row_count": 101, "station_start": 0.0, "station_end": 100.0}, {
		"station": stations, "position": positions, "rotation": rotation, "roll": zeros, "pitch": zeros, "cant_mm": zeros,
		"curvature": zeros, "gradient": zeros, "elevation": zeros, "segment_index": segment,
	})


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _until(done: Callable, frames: int = 120) -> void:
	for _i in frames:
		if done.call():
			return
		await get_tree().process_frame


func _mount_shell() -> UiShell:
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600, 900)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	return shell


## The editor in edit mode on the design, over a 3D view of 800 by 600 px whose camera looks straight down on PI 1 from 400 m.
func _entered_editor(shell: UiShell) -> Array:
	var world := SubViewport.new()
	world.size = Vector2i(800, 600)
	world.disable_3d = false
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.position = Vector3(50.0, 400.0, 0.0)
	camera.look_at(Vector3(50.0, 0.0, 0.0), Vector3(0.0, 0.0, -1.0))
	camera.current = true
	var main := FakeMain.new()
	main.cameras.camera = camera
	add_child(main)
	auto_free(main)
	var editor := AlignmentEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(main, world, shell)
	editor.set_request_override(Callable(self, "_editor_seam"))
	assert_bool(await editor.enter(_DESIGN_ID)).is_true()
	await get_tree().process_frame
	return [editor, world]


func _push_button(world: SubViewport, at: Vector2, pressed: bool) -> void:
	var button := InputEventMouseButton.new()
	button.button_index = MOUSE_BUTTON_LEFT
	button.pressed = pressed
	button.position = at
	button.global_position = at
	world.push_input(button, true)


## The design sections in the Inspector's rows, in their order: [T-182's, T-174's], each null when the rows do not hold it.
func _sections(panel: InspectorPanel) -> Array:
	var t182: Node = null
	var t174: Node = null
	for child: Node in panel.content().get_children():
		if child is DesignSections and not child.is_queued_for_deletion():
			t182 = child
		elif child is DesignInspectorSection and not child.is_queued_for_deletion():
			t174 = child
	return [t182, t174]


func test_a_design_shows_both_sections_in_order_and_an_imported_alignment_neither() -> void:
	var shell := await _mount_shell()
	var panel := shell.inspector_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _DESIGN_ID)
	await _settle()
	var parts := await _entered_editor(shell)
	var editor: AlignmentEditor = parts[0]
	var world: SubViewport = parts[1]
	var press := editor.handles().screen_position(1)
	_push_button(world, press, true)
	_push_button(world, press, false)
	await _until(func() -> bool:
		var found := _sections(panel)
		return found[0] != null and found[1] != null and (found[1] as Control).visible \
			and not panel.design_sections().is_loading())
	assert_int(editor.selected()).is_equal(1)
	var found := _sections(panel)
	assert_object(found[0]).append_failure_message("the design shows no Status, Stage and Properties").is_not_null()
	assert_object(found[1]).append_failure_message("the design shows no PI fields").is_not_null()
	assert_bool((found[0] as Control).is_visible_in_tree()).is_true()
	assert_bool((found[1] as Control).is_visible_in_tree()).is_true()
	assert_int((found[0] as Node).get_index()).append_failure_message("T-182's sections are not before T-174's") \
		.is_less((found[1] as Node).get_index())

	Session.selection().select(SelectionState.KIND_ALIGNMENT, _IMPORTED_ID)
	await _settle()
	found = _sections(panel)
	assert_object(found[0]).append_failure_message("an imported alignment holds T-182's sections").is_null()
	assert_object(found[1]).append_failure_message("an imported alignment holds T-174's section").is_null()
	assert_bool(panel.design_sections().is_visible_in_tree()).is_false()
	assert_bool(panel.design_sections().is_inside_tree()).append_failure_message("T-182's node was not parked").is_true()

	Session.selection().select(SelectionState.KIND_ALIGNMENT, _DESIGN_ID)
	await _until(func() -> bool:
		var back := _sections(panel)
		return back[0] != null and back[1] != null)
	found = _sections(panel)
	assert_object(found[1]).append_failure_message("T-174's section did not come back with the design").is_not_null()
	assert_int((found[0] as Node).get_index()).is_less((found[1] as Node).get_index())
	editor.leave()

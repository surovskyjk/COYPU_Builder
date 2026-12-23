extends GdUnitTestSuite
## The place labels against the real backend (T-275): a click on Kralupy's track puts a label on the design, where the backend says the
## station is; the label follows an edit of the design; an undo takes the label away. `label.model` fills the view's own names.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _SIZE := Vector2i(1280, 720)
const _WAIT_SEC := 20.0

var _design_id := ""
var _table: AlignmentTable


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
	var derived := await Backend.request("design.derive", {"alignment_id": String(imported.result["alignments"][0]["alignment_id"])})
	if derived.type != "res" or not bool(derived.result.get("stored", false)):
		return
	var design := String(derived.result.get("design_id", ""))
	var project := await Backend.request("project.get", {})
	var base: Dictionary = project.result["base_point"]
	Origin.set_base_point(float(base["easting"]), float(base["northing"]), float(base["height"]))
	var listed := await Backend.request("alignment.list", {})
	Session.set_project_info({"project_id": "labels", "alignments": listed.result.get("alignments", []), "base_point": base})
	_table = await Session.fetch_alignment_table(design, 1.0)
	_design_id = design


func after() -> void:
	Backend.shutdown()
	Session.selection().clear()
	Session._drop_project_caches()
	Origin.clear_base_point()


func _until(condition: Callable) -> bool:
	var elapsed := 0.0
	while not bool(condition.call()) and elapsed < _WAIT_SEC:
		await get_tree().process_frame
		elapsed += get_process_delta_time()
	return bool(condition.call())


func _press() -> InputEventMouseButton:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = Vector2(_SIZE) * 0.5
	return press


func test_a_label_placed_on_the_track_follows_its_design_and_an_undo_removes_it() -> void:
	assert_str(_design_id).override_failure_message("the Kralupy design could not be made").is_not_empty()
	var world: SubViewport = auto_free(SubViewport.new())
	world.size = _SIZE
	add_child(world)
	var station := _table.station_end() - 400.0
	var at := _table.position64_at(station)
	Origin.shift_to(at[0] - 100.0, at[1], at[2] + 50.0)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.position = Origin.local_of(at) + Vector3(60.0, 80.0, 60.0)
	camera.look_at(Origin.local_of(at))
	var editor: LabelEditor = auto_free(LabelEditor.new())
	add_child(editor)
	editor.setup(null, world, null)
	editor.layer().set_process(false)
	await editor.refresh()
	var names := editor.store().track_items(at, 500.0)
	assert_bool(names.any(func(item: LabelItem) -> bool: return item.key == "design:" + _design_id)).is_true()

	editor.start()
	assert_array(Array(editor.ground_hit(Vector2(_SIZE) * 0.5))).has_size(3)
	await editor.ask_at(Origin.from_render(Origin.local_of(at)), Vector2(_SIZE) * 0.5)
	editor.card().text_field().text = "Žďár"
	editor.card().submit()
	assert_bool(await _until(func() -> bool: return editor.store().stored_items().size() == 1)).is_true()
	assert_bool(await _until(func() -> bool: return Session.selection().kind() == SelectionState.KIND_LABEL)).is_true()
	var id := Session.selection().id()
	var entry := editor.store().entry(id)
	assert_str(entry["label"]["text"]).is_equal("Žďár")
	assert_str(entry["label"]["anchor"]["alignment_id"]).is_equal(_design_id)
	assert_float(entry["label"]["anchor"]["s"]).is_equal_approx(station, 0.01)
	var placed := editor.store().stored_items()[0].position
	assert_float(Origin.length64(Origin.diff64(placed, at))).is_less(0.05)

	# An edit far before the label moves its station and its place with the design; one undo takes both back.
	var design := await Backend.request("design.get", {"design_id": _design_id})
	var pi: Dictionary = design.result["pis"][4]
	var edited := await Backend.request("design.edit", {"design_id": _design_id,
		"edit": {"kind": "move_pi", "index": 4, "e": float(pi["e"]) - 40.0, "n": float(pi["n"])}})
	assert_str(edited.type).is_equal("res")
	var delta := float(edited.result["span"]["delta"])
	assert_float(absf(delta)).is_greater(0.1)
	assert_bool(await _until(func() -> bool:
		return absf(float(editor.store().entry(id)["label"]["anchor"]["s"]) - station - delta) < 0.01)).is_true()
	await Backend.request("history.undo", {})
	assert_bool(await _until(func() -> bool:
		return absf(float(editor.store().entry(id)["label"]["anchor"]["s"]) - station) < 0.01)).is_true()
	await Backend.request("history.undo", {})
	assert_bool(await _until(func() -> bool: return editor.store().stored_items().is_empty())).is_true()

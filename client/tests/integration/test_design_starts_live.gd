extends GdUnitTestSuite
## The four starts of a new project against the real backend (T-176, acceptance criterion 1): each ends with a design selected and
## in edit mode. Blank is four clicks with the Draw design tool, Template is the tram template and its curves, From COYPU is the
## Kralupy run and From LandXML the Kralupy LandXML, each derived within the derivation's tolerances. A 170° turn with the
## single-track template is refused with its PI named, and the tool keeps the points (criterion 6).
##
## [ProjectFiles] makes the start; the reload of the scene is replaced by what the reloaded scene does: it mirrors the project and
## hands the pending start to a fresh [AlignmentEditor]. `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _SETTLE_TIMEOUT_SEC := 30.0
const _COYPU_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _SIZE := Vector2i(800, 600)
const _CENTRE := Vector2(400.0, 300.0)
## The derivation's tolerances (T-173, `test_design_derive.py`): position and station 1 mm, height 0.1 mm.
const _POSITION_TOLERANCE_M := 1e-3
const _STATION_TOLERANCE_M := 1e-3
const _HEIGHT_TOLERANCE_M := 1e-4

var _reloads := 0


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


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC


func after() -> void:
	Origin.clear_base_point()
	Backend.shutdown()


func before_test() -> void:
	_reloads = 0
	Session.take_pending_start()
	Session.take_pending_message()
	Session.selection().clear()


func _require_ready() -> bool:
	if Backend.state() != Backend.State.READY:
		fail("the backend did not start")
		return false
	return true


func _fixture(relative: String) -> String:
	return ProjectSettings.globalize_path("res://").path_join(relative).simplify_path()


## Makes the start `choice` through [ProjectFiles], then does what the reloaded scene does: mirrors the project and resumes the start
## in a fresh editor over a camera that looks straight down from 400 m.
func _start(choice: Dictionary) -> AlignmentEditor:
	var host := Node.new()
	add_child(host)
	auto_free(host)
	var files := ProjectFiles.new()
	files.setup(host)
	files.set_start_override(func() -> Dictionary: return choice)
	files.set_alignment_override(func(alignments: Array) -> String: return _longest(alignments))
	files.set_reload_override(func() -> void: _reloads += 1)
	Session.set_project_info({"project_id": Session.project_id(), "name": "Untitled", "path": null, "dirty": false, "alignments": []})
	await files.new_project()
	_last_files = files
	var got := await Backend.request("project.get", {})
	Session.set_project_info(got.result)
	var world := SubViewport.new()
	world.size = _SIZE
	world.own_world_3d = true
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.position = Vector3(0.0, 400.0, 0.0)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	camera.current = true
	var main := FakeMain.new()
	main.cameras.camera = camera
	add_child(main)
	auto_free(main)
	var editor := AlignmentEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(main, world, null)
	await editor.resume_start(Session.take_pending_start())
	return editor


var _last_files: ProjectFiles


func _longest(alignments: Array) -> String:
	var best := ""
	var longest := -1.0
	for entry: Dictionary in alignments:
		if float(entry.get("length", 0.0)) > longest:
			longest = float(entry.get("length", 0.0))
			best = String(entry.get("alignment_id", ""))
	return best


## Waits until the editor is in edit mode, or the settle timeout passes.
func _until_editing(editor: AlignmentEditor) -> bool:
	var elapsed := 0.0
	while not editor.is_active() and elapsed < _SETTLE_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return editor.is_active()


func _draw(editor: AlignmentEditor, offsets: Array[Vector2]) -> void:
	var tool := editor.draw_tool()
	for offset in offsets:
		assert_bool(tool.place_at(_CENTRE + offset)).is_true()
	await tool.finish()


func _assert_selected_and_editable(editor: AlignmentEditor) -> void:
	assert_bool(await _until_editing(editor)).append_failure_message("the design is not in edit mode").is_true()
	assert_str(editor.design_id()).is_not_empty()
	assert_str(Session.selection().id()).is_equal(editor.design_id())
	assert_int(editor.session().pi_count()).is_greater_equal(2)
	assert_object(editor.table()).is_not_null()


func test_a_blank_start_is_four_clicks_to_an_editable_design() -> void:
	if not _require_ready():
		return
	var editor := await _start({"start": NewProjectDialog.START_BLANK, "crs": "EPSG:5514"})
	assert_int(_reloads).is_equal(1)
	assert_bool(editor.draw_tool().is_active()).is_true()
	await _draw(editor, [Vector2(-300.0, 100.0), Vector2(-100.0, -60.0), Vector2(100.0, 80.0), Vector2(300.0, -40.0)])
	await _assert_selected_and_editable(editor)
	assert_int(editor.session().pi_count()).is_equal(4)


func test_a_tram_template_start_draws_a_design_with_the_template_curves() -> void:
	if not _require_ready():
		return
	var editor := await _start({"start": NewProjectDialog.START_TEMPLATE, "template": "tram"})
	assert_str(Session.crs()).is_equal("EPSG:5514")
	assert_bool(editor.draw_tool().is_active()).is_true()
	await _draw(editor, [Vector2(-300.0, 0.0), Vector2(-60.0, 0.0), Vector2(60.0, 180.0), Vector2(300.0, 180.0)])
	await _assert_selected_and_editable(editor)
	var listed := await Backend.request("template.list", {})
	var design := await Backend.request("design.get", {"design_id": editor.design_id()})
	assert_str(String(design.result.get("mode", ""))).is_equal("light_rail_tram")
	var inner: Dictionary = design.result["pis"][1]
	assert_bool(inner.get("radius") != null).append_failure_message("the inner PI has no radius").is_true()
	assert_float(float(inner["entry"]["length"])).is_greater(0.0)
	assert_str(String(inner["entry"]["kind"])).is_equal("clothoid")
	var tram := {}
	for entry: Dictionary in listed.result.get("templates", []):
		if String(entry.get("name", "")) == "tram":
			tram = entry
	assert_str(String(tram.get("mode", ""))).is_equal(String(design.result.get("mode", "")))


func test_a_coypu_start_derives_the_kralupy_design_within_tolerance_and_edits_it() -> void:
	if not _require_ready():
		return
	var editor := await _start({"start": NewProjectDialog.START_COYPU, "path": _fixture(_COYPU_RELATIVE_PATH)})
	assert_str(Session.take_pending_message()).is_empty()
	await _assert_selected_and_editable(editor)
	_assert_within_tolerance(_last_files.last_derivation())


func test_a_landxml_start_derives_the_picked_kralupy_alignment_within_tolerance_and_edits_it() -> void:
	if not _require_ready():
		return
	var editor := await _start({"start": NewProjectDialog.START_LANDXML, "path": _fixture(_XML_RELATIVE_PATH), "crs": "EPSG:5514"})
	assert_str(Session.take_pending_message()).is_empty()
	await _assert_selected_and_editable(editor)
	_assert_within_tolerance(_last_files.last_derivation())


func test_a_170_degree_turn_is_refused_with_its_pi_named_and_the_points_stay() -> void:
	if not _require_ready():
		return
	var editor := await _start({"start": NewProjectDialog.START_TEMPLATE, "template": "heavy_rail_single"})
	var tool := editor.draw_tool()
	var turn := deg_to_rad(170.0)
	var leg := 250.0
	await _draw(editor, [Vector2(-leg, 0.0), Vector2.ZERO, Vector2(leg * cos(turn), -leg * sin(turn))])
	assert_bool(tool.is_active()).is_true()
	assert_int(tool.point_count()).is_equal(3)
	assert_str(tool.last_sentence()).contains("PI 1")
	assert_bool(editor.is_active()).is_false()


func _assert_within_tolerance(derived: Dictionary) -> void:
	assert_bool(bool(derived.get("stored", false))).is_true()
	var report: Dictionary = derived.get("report", {})
	assert_array(report.get("unrepresented", [])).is_empty()
	assert_array(report.get("element_report", [])).is_empty()
	assert_float(float(report.get("max_position_m", INF))).is_less_equal(_POSITION_TOLERANCE_M)
	assert_float(float(report.get("max_station_m", INF))).is_less_equal(_STATION_TOLERANCE_M)
	assert_float(float(report.get("max_height_m", INF))).is_less_equal(_HEIGHT_TOLERANCE_M)

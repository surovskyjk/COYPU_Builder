extends GdUnitTestSuite
## Import model against the real backend (T-193 Part B, acceptance criterion 5 and the licence-check mutant). A [LibraryEditor] in a
## 1280 x 720 view drives its Import model dialog with T-192's synthetic cube, `box.glb` from `tools/make_model_fixtures.py`, into a
## new project:
##
## - an empty licence is refused by the backend (`model.licence_required`), shown beside the licence field, and nothing is made;
## - with its licence and attribution the model is imported, its item appears in the library chosen, with the meshes its thumbnail
##   draws, and the Place tool places it;
## - Cancel during the reading of a large synthetic OBJ, written by the test under `user://`, stops the job and makes nothing.
##
## `after()` shuts the backend down and removes the large OBJ.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _MODEL_RELATIVE_PATH := "../backend/tests/fixtures/models/box.glb"
const _LICENCE := "CC0-1.0"
const _ATTRIBUTION := "COYPU Builder synthetic test cube"
## A grid of quads: two triangles each, so the reading runs for seconds and a Cancel finds it running.
const _LARGE_GRID := 700
const _LARGE_OBJ := "user://t193b_large_grid.obj"
const _STOP_TIMEOUT_SEC := 20.0
const _BOX_RGBA := Color(0.8, 0.2, 0.1, 1.0)

var _project_ready := false
var _viewport: SubViewport
var _camera: Camera3D
var _editor: LibraryEditor
var _messages: Array = []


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
	var project := await Backend.request("project.get", {})
	var base: Dictionary = project.result.get("base_point", {}) if project.result.get("base_point") is Dictionary else {}
	Origin.set_base_point(float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0)))
	_project_ready = true


func after() -> void:
	if FileAccess.file_exists(_LARGE_OBJ):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(_LARGE_OBJ))
	Backend.shutdown()
	Origin.clear_base_point()


func before_test() -> void:
	_messages.clear()
	EventBus.status_message.connect(_on_status)
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(1280, 720)
	add_child(_viewport)
	_camera = Camera3D.new()
	_camera.far = 5000.0
	_viewport.add_child(_camera)
	_camera.look_at_from_position(Vector3(0.0, 40.0, 14.0), Vector3.ZERO)
	_editor = LibraryEditor.new()
	add_child(_editor)
	_editor.setup(null, _viewport, null)
	_editor.set_pick_height(0.0)
	await _editor.refresh()


func after_test() -> void:
	EventBus.status_message.disconnect(_on_status)
	_editor.end_tool()
	_editor.queue_free()
	_viewport.queue_free()
	await get_tree().process_frame


func _on_status(text: String) -> void:
	_messages.append(text)


func _require_ready() -> bool:
	if not _project_ready:
		fail("the backend did not start a project")
		return false
	return true


func _model_path() -> String:
	return ProjectSettings.globalize_path("res://").path_join(_MODEL_RELATIVE_PATH).simplify_path()


func _type(field: LineEdit, text: String) -> void:
	field.text = text
	field.text_changed.emit(text)


func _same_colour(a: Color, b: Color) -> bool:
	return absf(a.r - b.r) < 0.005 and absf(a.g - b.g) < 0.005 and absf(a.b - b.b) < 0.005 and absf(a.a - b.a) < 0.005


func _catalogue_size() -> int:
	var listed := await Backend.request("catalogue.list", {})
	return (listed.result.get("entries", []) as Array).size()


func _open_dialog(path: String, licence: String, attribution: String) -> ModelImportDialog:
	_editor.on_command(Ribbon.CMD_IMPORT_MODEL)
	var dialog := _editor.import_dialog()
	dialog.set_file(path)
	_type(dialog.licence_field(), licence)
	_type(dialog.attribution_field(), attribution)
	return dialog


func _wait_until(condition: Callable, seconds: float) -> bool:
	var waited := 0.0
	while not bool(condition.call()) and waited < seconds:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		waited += _POLL_STEP_SEC
	return bool(condition.call())


## The licence check is the backend's: the dialog sends the empty licence, the backend refuses it by its key, and the dialog shows that
## refusal beside the licence field. No item is made. Kills the licence-check mutant on the backend (a backend that accepts the model)
## and on the client (a dialog that fills in a licence or goes on past the refusal).
func test_the_backend_refuses_an_empty_licence_and_the_dialog_shows_it() -> void:
	if not _require_ready():
		return
	var before_count := await _catalogue_size()
	var dialog := _open_dialog(_model_path(), "", _ATTRIBUTION)
	assert_bool(dialog.visible).is_true()
	assert_bool(await dialog.submit()).is_false()
	assert_str(dialog.error_text()).is_equal(ModelImportDialog.template_of(ModelImportDialog.KEY_LICENCE, {}))
	assert_object(dialog.flagged_field()).is_same(dialog.licence_field())
	assert_bool(dialog.visible).is_true()
	assert_int(await _catalogue_size()).is_equal(before_count)
	assert_str(_editor.chosen()).is_empty()
	dialog.hide()


## Criterion 5: the imported item appears in the library, chosen, with its licence and the meshes its thumbnail draws, and places.
func test_an_imported_model_appears_in_the_library_and_places() -> void:
	if not _require_ready():
		return
	var before_count := await _catalogue_size()
	var dialog := _open_dialog(_model_path(), _LICENCE, _ATTRIBUTION)
	var phases: Array = []
	var record := func(job: String, progress: Dictionary) -> void:
		if job == dialog.job_id():
			phases.append(String(progress.get("phase", "")))
	Backend.job_progress.connect(record)
	assert_bool(await dialog.submit()).append_failure_message(dialog.error_text()).is_true()
	Backend.job_progress.disconnect(record)
	print("T-193 B: the import's progress phases: %s" % str(phases))
	assert_bool(dialog.visible).is_false()
	assert_bool(await _wait_until(func() -> bool: return not _editor.chosen().is_empty(), 5.0)).is_true()
	var sha := _editor.chosen()
	var entry := _editor.catalogue().entry(sha)
	assert_str(String(entry.get("name", ""))).is_equal("box")
	assert_str(String(entry.get("licence", ""))).is_equal(_LICENCE)
	assert_str(String(entry.get("attribution", ""))).is_equal(_ATTRIBUTION)
	assert_int(await _catalogue_size()).is_equal(before_count + 1)
	assert_bool(_editor.is_panel_shown()).is_true()
	assert_str(_editor.panel().chosen()).is_equal(sha)
	var row := _editor.panel().row(sha)
	assert_object(row).is_not_null()
	assert_bool(row.is_selected(0)).is_true()
	# The thumbnail's input: the entry's mesh keys, each served by `object.mesh` as a mesh.
	assert_str(LibraryThumbnails.key_of(entry)).is_not_empty()
	var painted := false
	for key: Variant in entry.get("mesh_keys", []):
		var mesh := await _editor.meshes().mesh(String(key))
		assert_object(mesh).append_failure_message(String(key)).is_not_null()
		# The cube's one material, `paint`, is drawn in the base colour its file gives (`make_model_fixtures.py`: BOX_RGBA),
		# which a glTF file holds as linear values and a material as sRGB (T-305).
		for surface in (mesh.get_surface_count() if mesh != null else 0):
			var material := mesh.surface_get_material(surface) as StandardMaterial3D
			painted = painted or (material != null and _same_colour(material.albedo_color, _BOX_RGBA.linear_to_srgb()))
	assert_bool(painted).is_true()
	# It places: a click of the Place tool, away from tracks, at the pointer's height.
	_editor.set_snap_track(false)
	assert_bool(_editor.start_tool(LibraryEditor.PLACE)).is_true()
	_editor.place_tool().set_height_ref("absolute")
	var at := _camera.unproject_position(Vector3(2.0, 0.0, -3.0))
	var motion := InputEventMouseMotion.new()
	motion.position = at
	_editor.handle_world_event(motion)
	await get_tree().create_timer(0.5).timeout
	var objects_before := _editor.layer().object_ids()
	var revision := _editor.layer().revision()
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	_editor.handle_world_event(press)
	var release := press.duplicate() as InputEventMouseButton
	release.pressed = false
	_editor.handle_world_event(release)
	assert_bool(await _wait_until(func() -> bool: return _editor.layer().revision() > revision, 5.0)).is_true()
	var placed: Array = _editor.layer().object_ids().filter(func(object_id: String) -> bool: return not objects_before.has(object_id))
	assert_int(placed.size()).is_equal(1)
	assert_str(String(_editor.layer().object(String(placed[0])).get("ref", ""))).is_equal(sha)
	assert_int(_editor.layer().rows_of(String(placed[0])).size()).is_greater_equal(12)


## Criterion 5: Cancel while the backend reads a large model sends `job.cancel`, and the job ends cancelled: the dialog closes, the status
## line says nothing was stored, and no item is made.
func test_cancel_stops_a_running_import_and_makes_nothing() -> void:
	if not _require_ready():
		return
	var path := _large_obj()
	var before_count := await _catalogue_size()
	var dialog := _open_dialog(path, _LICENCE, _ATTRIBUTION)
	var started := [false]
	var watch := func(job: String, _progress: Dictionary) -> void:
		if job == dialog.job_id():
			started[0] = true
	Backend.job_progress.connect(watch)
	var outcome: Array = []
	var run := func() -> void: outcome.append(await dialog.submit())
	run.call()
	assert_bool(await _wait_until(func() -> bool: return started[0], 10.0)).append_failure_message("no progress came").is_true()
	Backend.job_progress.disconnect(watch)
	var pressed_at := Time.get_ticks_msec()
	dialog.get_cancel_button().pressed.emit()
	assert_bool(dialog.is_stopping()).is_true()
	assert_bool(await _wait_until(func() -> bool: return not outcome.is_empty(), _STOP_TIMEOUT_SEC)).is_true()
	print("T-193 B: the import ended %d ms after Cancel" % (Time.get_ticks_msec() - pressed_at))
	assert_array(outcome).is_equal([false])
	assert_bool(dialog.visible).is_false()
	assert_bool(dialog.is_running()).is_false()
	assert_array(_messages).contains([tr("The model import was stopped. Nothing was stored.")])
	assert_int(await _catalogue_size()).is_equal(before_count)


## A flat grid of `_LARGE_GRID`² quads, 1 m each, written once under `user://`. Returns its absolute path.
func _large_obj() -> String:
	var absolute := ProjectSettings.globalize_path(_LARGE_OBJ)
	if FileAccess.file_exists(_LARGE_OBJ):
		return absolute
	var file := FileAccess.open(_LARGE_OBJ, FileAccess.WRITE)
	var side := _LARGE_GRID + 1
	var lines := PackedStringArray()
	for j in side:
		for i in side:
			lines.append("v %d 0 %d" % [i, j])
		if lines.size() > 20000:
			file.store_string("\n".join(lines) + "\n")
			lines.clear()
	for j in _LARGE_GRID:
		for i in _LARGE_GRID:
			var a := j * side + i + 1
			lines.append("f %d %d %d %d" % [a, a + side, a + side + 1, a + 1])
		if lines.size() > 20000:
			file.store_string("\n".join(lines) + "\n")
			lines.clear()
	file.store_string("\n".join(lines) + "\n")
	file.close()
	return absolute

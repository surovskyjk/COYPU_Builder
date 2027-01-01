extends GdUnitTestSuite
## Live keyboard walkthrough (T-162, acceptance 1): the real backend and the two-run `.coypu` fixture, driven by keys after the project is
## open. Two synthetic sources (a terrain and an imagery) are imported into that project first, so the Layers tree has source rows to choose.
## Each step asserts the effect the key has: the transport, the Layers row and its eye, the region the focus is in, the Inspector's focus,
## the Escape return to the view, and the run the timeline's run picker binds.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _COYPU_FIXTURE_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _MAIN_SCENE_PATH := "res://scene/main.tscn"
const _MAX_TABS := 40
const _MAX_DOWNS := 10
const _FIXTURE_COARSE := "res://tests/fixtures/terrain/synthetic_tin_coarse.xml"
const _FIXTURE_IMAGE := "res://tests/fixtures/terrain/synthetic_ortho.png"
const _FIXTURE_IMAGE_WORLD := "res://tests/fixtures/terrain/synthetic_ortho.pgw"
const _FILE_COARSE := "user://coypu_walkthrough_coarse.xml"
const _FILE_IMAGE := "user://coypu_walkthrough_image.png"
const _FILE_IMAGE_WORLD := "user://coypu_walkthrough_image.pgw"
const _SETTINGS := {"horizontal_crs": "EPSG:5514"}

var _previous_window := Vector2i.ZERO


func before() -> void:
	_copy_fixture(_FIXTURE_COARSE, _FILE_COARSE)
	_copy_fixture(_FIXTURE_IMAGE, _FILE_IMAGE)
	_copy_fixture(_FIXTURE_IMAGE_WORLD, _FILE_IMAGE_WORLD)
	Backend.start()
	await _await_state(Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	_restore_window()
	Backend.shutdown()
	for path in [_FILE_COARSE, _FILE_IMAGE, _FILE_IMAGE_WORLD]:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


func _copy_fixture(from_path: String, to_path: String) -> void:
	var file := FileAccess.open(to_path, FileAccess.WRITE)
	file.store_buffer(FileAccess.get_file_as_bytes(from_path))
	file.close()


func _await_state(target: Backend.State, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while Backend.state() != target and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return Backend.state() == target


func _key(keycode: Key, shift: bool = false) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = true
	event.shift_pressed = shift
	return event


func _press(keycode: Key, shift: bool = false) -> void:
	get_viewport().push_input(_key(keycode, shift))


## A key tap: the press and the release, as a keyboard sends them.
func _tap(keycode: Key) -> void:
	_press(keycode)
	var release := _key(keycode)
	release.pressed = false
	get_viewport().push_input(release)


func _settle(frames: int = 2) -> void:
	for _frame in frames:
		await get_tree().process_frame


func _region(shell: UiShell) -> String:
	return String(shell.focus_regions().current())


## A project imported from the two-run fixture and a main scene that has shown it, the window the shell fills (as test_playback does).
func _open_main_with_two_runs() -> Variant:
	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")
	_previous_window = get_window().size
	get_window().size = Vector2i(1600, 900)
	var main := (load(_MAIN_SCENE_PATH) as PackedScene).instantiate()
	get_tree().root.add_child(main)
	auto_free(main)
	var fixture := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH)
	assert_bool(await Session.import_coypu(fixture)).append_failure_message("Session.import_coypu failed").is_true()
	var elapsed := 0.0
	while not main.is_scene_ready() and elapsed < _READY_TIMEOUT_SEC * 4.0:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	assert_bool(main.is_scene_ready()).append_failure_message("the scene never became ready").is_true()
	assert_int(Session.runs().size()).is_equal(2)
	return main


## Imports the synthetic terrain and imagery into the open project, as test_layers_live does, and lists them.
func _import_sources() -> bool:
	for entry: Array in [
		[_FILE_COARSE, "terrain", "Synthetic coarse surface"],
		[_FILE_IMAGE, "imagery", "Synthetic orthophoto"],
	]:
		var imported := await Backend.request("import.run", {
			"path": ProjectSettings.globalize_path(entry[0]), "kind": entry[1], "settings": _SETTINGS, "name": entry[2],
		})
		if imported.type != "res":
			fail("import of %s failed: %s" % [entry[2], str(imported.error)])
			return false
	return await Session.fetch_sources()


## The name typed into the Inspector's Name field in step 3 of the walkthrough (T-162).
const _RENAMED := "Walkthrough name"


## Types `text`, one character per key press, through the viewport, as the keyboard does.
func _type_chars(text: String) -> void:
	for index in text.length():
		var press := InputEventKey.new()
		press.unicode = text.unicode_at(index)
		press.pressed = true
		get_viewport().push_input(press)
		await _settle(1)


func _press_ctrl(keycode: Key) -> void:
	var event := _key(keycode)
	event.ctrl_pressed = true
	get_viewport().push_input(event)


## Waits until the source `source_id` is listed under `name`, or the timeout passes.
func _await_source_name(source_id: String, name: String) -> bool:
	var elapsed := 0.0
	while elapsed < _READY_TIMEOUT_SEC:
		await Session.fetch_sources()
		for source: Dictionary in Session.sources():
			if String(source["id"]) == source_id and String(source["name"]) == name:
				return true
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return false


## Waits until the Layers row of `source_id` shows `text` first, or the timeout passes.
func _await_row_text(shell: UiShell, source_id: String, text: String) -> bool:
	var elapsed := 0.0
	while elapsed < _READY_TIMEOUT_SEC:
		var row := shell.layers_panel().row(LayersPanel.ROW_SOURCE, source_id)
		if row != null and row.get_text(0).begins_with(text):
			return true
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return false


func _restore_window() -> void:
	if _previous_window != Vector2i.ZERO:
		get_window().size = _previous_window
		_previous_window = Vector2i.ZERO


func _await_run(main: Variant, run_id: String) -> bool:
	var elapsed := 0.0
	while _bound_run_id(main) != run_id:
		if elapsed >= _READY_TIMEOUT_SEC:
			return false
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return true


func _bound_run_id(main: Variant) -> String:
	var controller: PlaybackController = main.playback()
	if controller == null or controller.run_table() == null:
		return ""
	return controller.run_table().run_id()


## Waits until the source `source_id` is listed as shown or hidden, as `shown` says, or the timeout passes.
func _await_shown(source_id: String, shown: bool) -> bool:
	var elapsed := 0.0
	while elapsed < _READY_TIMEOUT_SEC:
		await Session.fetch_sources()
		for source: Dictionary in Session.sources():
			if String(source["id"]) == source_id and bool(source["shown"]) == shown:
				return true
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return false


## Waits until the Layers panel has no change pending for `source_id`, or the timeout passes.
func _await_settled(shell: UiShell, source_id: String) -> bool:
	var elapsed := 0.0
	while shell.layers_panel().is_pending(source_id):
		if elapsed >= _READY_TIMEOUT_SEC:
			return false
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return true


## The Layers row under the focus, as `{kind, id}` metadata, or empty when no row is selected.
func _selected_row(tree: Tree) -> Dictionary:
	var item := tree.get_selected()
	if item == null:
		return {}
	return item.get_metadata(0)


func test_the_keyboard_walkthrough_of_acceptance_1() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	var main = await _open_main_with_two_runs()
	var shell: UiShell = main.shell()
	var listed := Session.runs().duplicate()
	var first_run := String(listed[0]["run_id"])
	var second_run := String(listed[1]["run_id"])
	assert_bool(await _await_run(main, first_run)).append_failure_message("the first run was not bound").is_true()
	var controller: PlaybackController = main.playback()
	assert_bool(await _import_sources()).append_failure_message("the synthetic sources were not imported").is_true()
	await _settle(4)

	# 1. The view has the focus from the start: Space plays and Space pauses.
	assert_str(_region(shell)).is_equal("view")
	_tap(KEY_SPACE)
	await _settle()
	assert_bool(controller.is_playing()).append_failure_message("Space did not play from the view").is_true()
	_tap(KEY_SPACE)
	await _settle()
	assert_bool(controller.is_playing()).append_failure_message("Space did not pause the run").is_false()

	# 2. F6 to Layers; Down presses walk to the first source row (at most 10); Space hides it, and Space shows it again.
	_press(KEY_F6)
	await _settle()
	assert_str(_region(shell)).is_equal("layers")
	var tree := shell.layers_panel().find_children("*", "Tree", true, false)[0] as Tree
	var meta: Dictionary = {}
	for _down in _MAX_DOWNS:
		_press(KEY_DOWN)
		await _settle()
		meta = _selected_row(tree)
		if String(meta.get("kind", "")) == "source":
			break
	assert_str(String(meta.get("kind", ""))).append_failure_message("no source row within %d Down presses" % _MAX_DOWNS).is_equal("source")
	var source_id := String(meta.get("id", ""))
	assert_bool(Session.selection().is_selected(SelectionState.KIND_SOURCE, source_id)).append_failure_message("the selected row is not the selection").is_true()
	# The Inspector shows the selected source (T-162, round 3: the step asserts what the Inspector shows, not only the selection).
	assert_str(String(shell.inspector_panel().subject())).append_failure_message("the Inspector does not show the source").is_equal("source")
	assert_str(shell.inspector_panel().subject_id()).is_equal(source_id)
	assert_bool(await _await_shown(source_id, true)).append_failure_message("the source is not shown before the Space").is_true()
	_tap(KEY_SPACE)
	assert_bool(await _await_shown(source_id, false)).append_failure_message("Space did not hide the selected source").is_true()
	# The eye ignores a press while the change is pending (the terrain has not listed the new revision yet): wait for it to settle.
	assert_bool(await _await_settled(shell, source_id)).append_failure_message("the hide did not settle").is_true()
	_tap(KEY_SPACE)
	assert_bool(await _await_shown(source_id, true)).append_failure_message("Space did not show the selected source again").is_true()

	# 3. F6 to the Inspector: the Name field takes the focus. A new name is typed, and Enter commits it: the focus returns to the view, and the
	# rename reaches the source's row in Layers. Then F6 comes back and Tab is confined to the Inspector.
	var inspector := shell.inspector_panel()
	_press(KEY_F6)
	await _settle()
	assert_str(_region(shell)).is_equal("inspector")
	var name_field := inspector.field(&"name") as LineEdit
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("F6 did not land on the Name field").is_same(name_field)
	_press_ctrl(KEY_A)
	await _settle()
	await _type_chars(_RENAMED)
	_press(KEY_ENTER)
	await _settle()
	assert_str(_region(shell)).append_failure_message("Enter did not return the focus to the view").is_equal("view")
	assert_bool(await _await_source_name(source_id, _RENAMED)).append_failure_message("the rename did not reach the source").is_true()
	assert_bool(await _await_row_text(shell, source_id, _RENAMED)).append_failure_message("the rename did not reach the Layers row").is_true()
	# The view has the focus after Enter, and F6 goes view, Layers, Inspector.
	_press(KEY_F6)
	_press(KEY_F6)
	await _settle()
	assert_str(_region(shell)).is_equal("inspector")
	for _tab in 6:
		_press(KEY_TAB)
		await _settle()
		assert_str(_region(shell)).append_failure_message("Tab left the Inspector").is_equal("inspector")

	# 4. Escape returns the focus to the view, and Space plays and pauses.
	_press(KEY_ESCAPE)
	await _settle()
	assert_str(_region(shell)).is_equal("view")
	_tap(KEY_SPACE)
	await _settle()
	assert_bool(controller.is_playing()).append_failure_message("Space did not play after Escape").is_true()
	_tap(KEY_SPACE)
	await _settle()

	# 5. F6 three times reaches the bottom panel; Tab reaches the run's choices; Enter opens them on the run picker; Enter opens that, Down and Enter choose the other run.
	for _step in 3:
		_press(KEY_F6)
		await _settle()
	assert_str(_region(shell)).is_equal("bottom")
	var picker := shell.timeline_bar().run_picker()
	var reached := false
	for _tab in _MAX_TABS:
		if get_viewport().gui_get_focus_owner() == shell.timeline_bar().options_button():
			reached = true
			break
		_press(KEY_TAB)
		await _settle(1)
	assert_bool(reached).append_failure_message("Tab did not reach the run's choices").is_true()
	assert_str(_region(shell)).is_equal("bottom")
	_tap(KEY_ENTER)
	await _settle()
	assert_bool(picker.has_focus()).append_failure_message("Enter did not open the run's choices").is_true()
	_press(KEY_ENTER)
	await _settle()
	assert_bool(picker.get_popup().visible).append_failure_message("Enter did not open the run picker").is_true()
	_press(KEY_DOWN)
	_press(KEY_ENTER)
	await _settle()
	assert_bool(await _await_run(main, second_run)).append_failure_message("the run picker did not bind the second run").is_true()
	_press(KEY_ESCAPE)
	await _settle()
	assert_bool(shell.timeline_bar().options_popup().visible).append_failure_message("Escape did not close the run's choices").is_false()
	assert_str(_bound_run_id(main)).is_not_equal(first_run)

	# T-353: the train has a label, but not in the cab, where the view is in it.
	assert_str(main.label_editor().train_item().text).contains(Fmt.station(main.playback().lead_station()))
	var mode: CameraManager.Mode = main.camera_manager().mode()
	for riding: CameraManager.Mode in [CameraManager.Mode.CAB, CameraManager.Mode.FRONT]:
		main.camera_manager().set_mode(riding)
		assert_object(main.label_editor().train_item()).is_null()
	main.camera_manager().set_mode(mode)
	# T-352: Ctrl+K, a chainage and Enter show that place of the track the view shows.
	var middle := 0.0
	for alignment: Dictionary in Session.alignments():
		if String(alignment["alignment_id"]) == String(main.annotated_alignment_id()):
			middle = (float(alignment["station_start"]) + float(alignment["station_end"])) * 0.5
	assert_float(middle).is_greater(0.0)
	_press_ctrl(KEY_K)
	await _settle()
	shell.command_field().text_field().text = Fmt.station(middle)
	shell.command_field().refresh()
	_press(KEY_ENTER)
	await _settle(4)
	assert_bool(main.camera_manager().is_held()).append_failure_message("the chainage was not shown").is_true()
	shell.focus_regions().focus(&"bottom")
	await _settle()

	# 6. Shift+F6 goes back to the Inspector.
	_press(KEY_F6, true)
	await _settle()
	assert_str(_region(shell)).is_equal("inspector")

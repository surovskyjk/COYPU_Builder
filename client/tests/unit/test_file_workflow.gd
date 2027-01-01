extends GdUnitTestSuite
## T-145 Part B: the File group, the unsaved-changes prompt, the order of a switch, the recent list, the title, the
## per-project caches, the close request and the command line, with the review decisions of 2026-12-02. The backend is a canned
## seam (no process is started), the pickers and the reload are replaced (the reload is never the real one), and every settings
## file goes to a test-only path under `user://`, removed afterwards.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _MAIN_SCRIPT := "res://scene/main.gd"
const _ABSOLUTE_PROJECT := "user://t145_unit_project.coypub"
const _ENGINEERING_LABEL_WIDTH := 1280.0
const _SENTENCE_TIMEOUT := "The calculation service did not answer in time."
const _SENTENCE_BUSY := "The calculation service is busy with other work; try again when it finishes."
const _SENTENCE_DISCONNECTED := "The calculation service is not connected."
const _SENTENCE_DIRTY_RESTART := "The calculation service restarted, so the project was closed. Changes since the last save are lost."
const _SENTENCE_CLEAN_RESTART := "The calculation service restarted, so the project was closed."

var _paths: Array[String] = []
var _dirs: Array[String] = []
var _watched: Array = []
var _tallies := {}
var _tallies_at_reload := {}
var _replies: Dictionary = {}
var _methods: Array[String] = []
var _params: Array[Dictionary] = []
var _timeouts := {}
var _statuses_at_call: Array[String] = []
var _reloads := 0
var _prompts := 0
var _picks := 0
var _next_pick := ""
var _next_answer: StringName = &"cancel"
var _statuses: Array[String] = []
var _window_size_before := Vector2i.ZERO


func before() -> void:
	_widen_test_window()


## The root window is widened once for the suite and restored after it: a resize of the root updates every window of the tree, and
## a test that frees one of them then fails on the pending update (Godot's deferred window update).
func after() -> void:
	if _window_size_before != Vector2i.ZERO:
		get_tree().root.size = _window_size_before
		_window_size_before = Vector2i.ZERO


func after_test() -> void:
	for path in _paths:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	for folder in _dirs:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(folder))
	_paths.clear()
	_dirs.clear()
	for pair: Array in _watched:
		(pair[0] as Signal).disconnect(pair[1])
	_watched.clear()
	_tallies.clear()
	_tallies_at_reload.clear()
	_replies.clear()
	_methods.clear()
	_params.clear()
	_timeouts.clear()
	_statuses_at_call.clear()
	_reloads = 0
	_prompts = 0
	_picks = 0
	_statuses.clear()
	if EventBus.status_message.is_connected(_record_status):
		EventBus.status_message.disconnect(_record_status)
	Session.take_pending_message()
	ProjectFiles.set_offer_due(true)
	Session._startup_project = ""
	Session.set_project_info({})
	Session.replace_project({}, PackedStringArray())


func _record_status(text: String) -> void:
	_statuses.append(text)


func _temp_settings() -> UserSettings:
	var path := "user://t145_unit_%d_%d.cfg" % [Time.get_ticks_usec(), _paths.size()]
	_paths.append(path)
	return UserSettings.new(path)


func _envelope(type: String, result: Dictionary = {}, message := "") -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result if type == "res" else {}
	envelope.error = {} if type == "res" else {"code": "E_BAD_PARAMS", "message": message}
	envelope.blobs = {}
	return envelope


## A failed envelope with the backend's code, as `Backend.request` gives it (timeouts and disconnections are local codes).
func _failed(code: String, message := "") -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.result = {}
	envelope.error = {"code": code, "message": message}
	envelope.blobs = {}
	return envelope


## The canned backend: answers `method` from `_replies`. `project.get` answers with the project the session holds, so a
## failed call does not read as a different project.
func _canned(method: String, params: Dictionary, timeout_sec: float = 0.0) -> IpcEnvelope:
	_methods.append(method)
	_params.append(params)
	_timeouts[method] = timeout_sec
	_statuses_at_call.append(_statuses[-1] if not _statuses.is_empty() else "")
	if _replies.has(method):
		return _replies[method]
	if method == "project.get":
		return _envelope("res", {"project_id": Session.project_id()})
	return _envelope("res", {})


func _saved_result(path: String) -> Dictionary:
	return {"project_id": "p-1", "name": path.get_file().get_basename(), "path": path, "dirty": false, "alignments": []}


func _open_result(path: String, warnings: Array) -> Dictionary:
	var result := _saved_result(path)
	result["warnings"] = warnings
	return result


## A [ProjectFiles] with the canned backend, a reload counter, and the prompt and picker answered from the fields above. With
## `native_pickers` the picker is the real one (the tests drive it through its signals).
func _files(native_pickers := false) -> ProjectFiles:
	var host := Node.new()
	add_child(host)
	auto_free(host)
	var files := ProjectFiles.new()
	files.setup(host)
	files.set_request_override(_canned)
	files.set_reload_override(func() -> void: _reloads += 1)
	files.set_start_override(func() -> Dictionary: return {"start": ProjectFiles.START_EMPTY})
	files.set_prompt_override(func(_name: String) -> StringName:
		_prompts += 1
		return _next_answer)
	if not native_pickers:
		files.set_pick_override(func(_kind: StringName) -> String:
			_picks += 1
			return _next_pick)
	files.settings = _temp_settings()
	return files


func _set_project(dirty: bool, path: Variant) -> void:
	Session.set_project_info({"project_id": "p-1", "name": "Kralupy", "path": path, "dirty": dirty, "alignments": []})


## Counts the emissions of `sig` into `_tallies[name]`; after_test disconnects it.
func _watch(sig: Signal, name: String) -> void:
	var tally := func() -> void:
		_tallies[name] = int(_tallies.get(name, 0)) + 1
	sig.connect(tally)
	_watched.append([sig, tally])


func _make_shell(size := Vector2(1600.0, 900.0)) -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = size
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	return shell


## The test runner's window is 64 × 64 and not embedded, so a popup clamps into it. The tests that place a popup widen it to the app's
## size, and after_test restores it.
func _widen_test_window() -> void:
	var window := get_tree().root
	if window.size == Vector2i(1600, 900):
		return
	if _window_size_before == Vector2i.ZERO:
		_window_size_before = window.size
	window.size = Vector2i(1600, 900)


func _key(keycode: Key, ctrl: bool, shift: bool) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.ctrl_pressed = ctrl
	event.shift_pressed = shift
	event.pressed = true
	return event


func _luminance(colour: Color) -> float:
	return 0.2126 * _linear(colour.r) + 0.7152 * _linear(colour.g) + 0.0722 * _linear(colour.b)


func _linear(channel: float) -> float:
	return channel / 12.92 if channel <= 0.03928 else pow((channel + 0.055) / 1.055, 2.4)


## The WCAG contrast ratio of two colours.
func _contrast(a: Color, b: Color) -> float:
	var la := _luminance(a)
	var lb := _luminance(b)
	return (maxf(la, lb) + 0.05) / (minf(la, lb) + 0.05)


# --- the File group and its shortcuts -------------------------------------------------------------------------

func test_the_file_commands_come_first_in_both_presets() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	ribbon.set_project_open(true)
	for preset in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		await get_tree().process_frame
		assert_str(String(ribbon.tab_ids()[0])).is_equal(String(Ribbon.TAB_HOME))
		assert_bool(ribbon.button(Ribbon.CMD_FILE_NEW).is_visible_in_tree()).is_true()
		for id in [Ribbon.CMD_FILE_NEW, Ribbon.CMD_FILE_OPEN, Ribbon.CMD_FILE_SAVE, Ribbon.CMD_FILE_SAVE_AS,
				Ribbon.CMD_FILE_OPEN_RUN, Ribbon.CMD_FILE_RECENT]:
			var button := ribbon.button(id)
			assert_object(button).is_not_null()
			assert_object(button.icon).is_not_null()
			assert_bool(button.disabled).is_false()


## Review item 4: the Engineering File labels are back, and the Engineering ribbon fits 1280 px with at least 24 px to spare.
## Each tooltip keeps its full name.
func test_the_engineering_labels_fit_1280_px_with_24_px_to_spare() -> void:
	var shell := await _make_shell(Vector2(_ENGINEERING_LABEL_WIDTH, 720.0))
	var ribbon := shell.ribbon()
	shell.apply_preset(&"engineering")
	await get_tree().process_frame
	await get_tree().process_frame
	assert_str(ribbon.button(Ribbon.CMD_FILE_NEW).text).is_equal("New")
	assert_str(ribbon.button(Ribbon.CMD_FILE_OPEN).text).is_equal("Open…")
	assert_str(ribbon.button(Ribbon.CMD_FILE_SAVE).text).is_equal("Save")
	assert_str(ribbon.button(Ribbon.CMD_FILE_SAVE_AS).text).is_equal("Save As…")
	assert_str(ribbon.button(Ribbon.CMD_FILE_OPEN_RUN).text).is_equal("Open run…")
	assert_str(ribbon.button(Ribbon.CMD_FILE_RECENT).text).is_equal("Recent")
	assert_str(ribbon.button(Ribbon.CMD_IMPORT_SOURCES).text).is_equal("Import…")
	assert_str(ribbon.button(Ribbon.CMD_EXPORT_ENVELOPE).text).is_equal("Export envelope…")
	assert_str(ribbon.button(Ribbon.CMD_FILE_OPEN_RUN).tooltip_text).contains("Open a COYPU run…")
	assert_str(ribbon.button(Ribbon.CMD_FILE_NEW).tooltip_text).contains("New project…")
	assert_str(ribbon.button(Ribbon.CMD_IMPORT_SOURCES).tooltip_text).contains("Import terrain or imagery…")
	assert_str(ribbon.button(Ribbon.CMD_EXPORT_ENVELOPE).tooltip_text).contains("Export corridor envelope…")
	for tab in ribbon.tab_ids():
		ribbon.set_active_tab(tab)
		await get_tree().process_frame
		await get_tree().process_frame
		var width := ribbon.get_combined_minimum_size().x
		print("T-174 ribbon tab %s in engineering: %.1f px (limit %.1f)" % [tab, width, _ENGINEERING_LABEL_WIDTH - 24.0])
		assert_float(width).append_failure_message("the %s tab is %s px wide" % [tab, str(width)]).is_less_equal(_ENGINEERING_LABEL_WIDTH - 24.0)
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	await get_tree().process_frame
	assert_float(ribbon.button(Ribbon.CMD_SETTINGS).get_global_rect().end.x).is_less_equal(_ENGINEERING_LABEL_WIDTH)


func test_the_file_commands_name_their_shortcuts_in_the_tooltips() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	assert_str(ribbon.button(Ribbon.CMD_FILE_NEW).tooltip_text).contains("(Ctrl+N)")
	assert_str(ribbon.button(Ribbon.CMD_FILE_OPEN).tooltip_text).contains("(Ctrl+O)")
	assert_str(ribbon.button(Ribbon.CMD_FILE_SAVE).tooltip_text).contains("(Ctrl+S)")
	assert_str(ribbon.button(Ribbon.CMD_FILE_SAVE_AS).tooltip_text).contains("(Ctrl+Shift+S)")
	assert_str(ribbon.button(Ribbon.CMD_FILE_OPEN_RUN).tooltip_text).is_not_empty()
	assert_str(ribbon.button(Ribbon.CMD_FILE_RECENT).tooltip_text).is_not_empty()


func test_the_sandbox_pill_shows_the_file_commands_as_icons() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	shell.apply_preset(&"sandbox")
	await get_tree().process_frame
	assert_str(ribbon.button(Ribbon.CMD_FILE_SAVE).text).is_empty()
	assert_str(ribbon.button(Ribbon.CMD_FILE_SAVE).tooltip_text).contains("Save")
	shell.apply_preset(&"engineering")
	await get_tree().process_frame
	assert_str(ribbon.button(Ribbon.CMD_FILE_SAVE).text).is_equal("Save")


## Acceptance at 1280 × 720 (decision 1): the Sandbox pill fits, the Engineering ribbon fits with 24 px to spare (review item 4),
## and Settings… is on the screen in both.
func test_the_ribbon_fits_1280_px_and_settings_stays_on_screen() -> void:
	var shell := await _make_shell(Vector2(_ENGINEERING_LABEL_WIDTH, 720.0))
	var ribbon := shell.ribbon()
	for preset in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		await get_tree().process_frame
		await get_tree().process_frame
		var width := ribbon.get_combined_minimum_size().x
		var limit := _ENGINEERING_LABEL_WIDTH - 24.0 if preset == &"engineering" else _ENGINEERING_LABEL_WIDTH
		assert_float(width).is_less_equal(limit)
		assert_float(ribbon.button(Ribbon.CMD_SETTINGS).get_global_rect().end.x).is_less_equal(_ENGINEERING_LABEL_WIDTH)


func test_the_file_shortcuts_route_to_the_file_commands() -> void:
	var shell := await _make_shell()
	assert_str(String(shell.file_command_for_key(_key(KEY_N, true, false)))).is_equal(String(Ribbon.CMD_FILE_NEW))
	assert_str(String(shell.file_command_for_key(_key(KEY_O, true, false)))).is_equal(String(Ribbon.CMD_FILE_OPEN))
	assert_str(String(shell.file_command_for_key(_key(KEY_S, true, false)))).is_equal(String(Ribbon.CMD_FILE_SAVE))
	assert_str(String(shell.file_command_for_key(_key(KEY_S, true, true)))).is_equal(String(Ribbon.CMD_FILE_SAVE_AS))
	assert_str(String(ProjectFiles.action_for_key(_key(KEY_S, false, false)))).is_empty()


func test_a_file_shortcut_does_not_fire_while_a_dialog_is_open() -> void:
	var shell := await _make_shell()
	shell.import_dialog().visible = true
	assert_str(String(shell.file_command_for_key(_key(KEY_S, true, false)))).is_empty()
	shell.import_dialog().visible = false
	assert_str(String(shell.file_command_for_key(_key(KEY_S, true, false)))).is_equal(String(Ribbon.CMD_FILE_SAVE))


## Decision 7: a shortcut does not fire while a text field has the focus (a LineEdit or a TextEdit).
func test_the_line_edit_and_text_edit_focus_block_the_file_shortcuts() -> void:
	var shell := await _make_shell()
	var line := LineEdit.new()
	shell.add_child(line)
	await get_tree().process_frame
	line.grab_focus()
	await get_tree().process_frame
	assert_str(String(shell.file_command_for_key(_key(KEY_S, true, false)))).is_empty()
	var text := TextEdit.new()
	shell.add_child(text)
	await get_tree().process_frame
	text.grab_focus()
	await get_tree().process_frame
	assert_str(String(shell.file_command_for_key(_key(KEY_S, true, false)))).is_empty()


## The key dispatch: a shortcut key press on the shell runs its File command.
func test_a_shortcut_key_press_runs_its_file_command() -> void:
	var shell := await _make_shell()
	var files := shell.project_files()
	files.set_request_override(_canned)
	files.set_reload_override(func() -> void: _reloads += 1)
	_set_project(false, _ABSOLUTE_PROJECT)
	shell._unhandled_key_input(_key(KEY_S, true, false))
	await get_tree().process_frame
	await get_tree().process_frame
	assert_array(_methods).is_equal(["project.save"])


## The busy gate of the group (decision 9): while a command is in flight the File buttons are disabled, and a reload keeps them so.
func test_the_file_group_is_disabled_while_a_command_is_in_flight() -> void:
	var shell := await _make_shell()
	var files := shell.project_files()
	files.set_request_override(func(method: String, _params_: Dictionary, _timeout_: float) -> IpcEnvelope:
		_methods.append(method)
		await get_tree().process_frame
		return _envelope("res", {"project_id": "p-7", "name": "Untitled", "path": null, "dirty": false}))
	files.set_reload_override(func() -> void: _reloads += 1)
	files.set_start_override(func() -> Dictionary: return {"start": ProjectFiles.START_EMPTY})
	_set_project(false, null)
	files.new_project()
	await get_tree().process_frame
	assert_bool(shell.ribbon().button(Ribbon.CMD_FILE_SAVE).disabled).is_true()
	assert_bool(shell.ribbon().button(Ribbon.CMD_IMPORT_SOURCES).disabled).is_false()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(_reloads).is_equal(1)
	assert_bool(shell.ribbon().button(Ribbon.CMD_FILE_SAVE).disabled).is_true()


func test_the_recent_menu_opens_under_its_button() -> void:
	var shell := await _make_shell()
	var files := shell.project_files()
	var button := shell.ribbon().button(Ribbon.CMD_FILE_RECENT)
	for index in 3:
		await get_tree().process_frame
	var rect := button.get_global_rect()
	assert_float(rect.size.x).is_greater(0.0)
	files.open_recent_menu(button)
	await get_tree().process_frame
	assert_int(files.recent_menu().position.x).is_equal(int(rect.position.x))
	assert_int(files.recent_menu().position.y).is_equal(int(rect.end.y))
	files.close_recent_menu()


# --- the unsaved-changes prompt -----------------------------------------------------------------------------

func test_the_prompt_appears_only_when_the_project_is_dirty() -> void:
	var files := _files()
	_replies["project.new"] = _envelope("res", {"project_id": "p-2", "name": "Untitled", "path": null, "dirty": false})
	_set_project(false, _ABSOLUTE_PROJECT)
	await files.new_project()
	assert_int(_prompts).is_equal(0)
	assert_int(_reloads).is_equal(1)

	# A successful switch leaves the group busy: its scene is being replaced. The second command is a new object.
	files = _files()
	_set_project(true, _ABSOLUTE_PROJECT)
	_next_answer = &"cancel"
	await files.new_project()
	assert_int(_prompts).is_equal(1)
	assert_int(_reloads).is_equal(1)


## The prompt's own buttons: each one answers with its choice, and the window's close answers Cancel.
func test_each_prompt_button_answers_with_its_choice() -> void:
	var dialog := UnsavedChangesDialog.new()
	add_child(dialog)
	auto_free(dialog)
	var answers: Array[StringName] = []
	dialog.chosen.connect(func(choice: StringName) -> void: answers.append(choice))
	dialog.show_prompt("Kralupy")
	assert_str(dialog.dialog_text).is_equal("Save changes to Kralupy?")
	assert_str(dialog.get_ok_button().text).is_equal("Save")
	_press(dialog, "Save")
	dialog.show_prompt("Kralupy")
	_press(dialog, "Don't Save")
	dialog.show_prompt("Kralupy")
	_press(dialog, "Cancel")
	dialog.show_prompt("Kralupy")
	dialog.close_requested.emit()
	assert_array(answers).is_equal([UnsavedChangesDialog.CHOICE_SAVE, UnsavedChangesDialog.CHOICE_DISCARD,
		UnsavedChangesDialog.CHOICE_CANCEL, UnsavedChangesDialog.CHOICE_CANCEL])


func _press(dialog: UnsavedChangesDialog, label: String) -> void:
	for child in dialog.get_ok_button().get_parent().get_children():
		if child is Button and (child as Button).text == label:
			(child as Button).pressed.emit()
			return
	assert_bool(false).append_failure_message("the prompt has no button labelled '%s'" % label).is_true()


func test_discard_replaces_the_project_without_saving() -> void:
	var files := _files()
	_replies["project.new"] = _envelope("res", {"project_id": "p-2", "name": "Untitled", "path": null, "dirty": false})
	_set_project(true, _ABSOLUTE_PROJECT)
	_next_answer = &"discard"
	await files.new_project()
	assert_array(_methods).is_equal(["project.new"])
	assert_int(_reloads).is_equal(1)


func test_cancel_keeps_the_project_and_the_window() -> void:
	var files := _files()
	_set_project(true, _ABSOLUTE_PROJECT)
	_next_answer = &"cancel"
	await files.new_project()
	assert_array(_methods).is_empty()
	assert_int(_reloads).is_equal(0)
	assert_bool(files.is_busy()).is_false()


func test_save_then_the_switch_saves_first() -> void:
	var files := _files()
	_replies["project.save"] = _envelope("res", _saved_result(_ABSOLUTE_PROJECT))
	_replies["project.new"] = _envelope("res", {"project_id": "p-2", "name": "Untitled", "path": null, "dirty": false})
	_set_project(true, _ABSOLUTE_PROJECT)
	_next_answer = &"save"
	await files.new_project()
	assert_array(_methods).is_equal(["project.save", "project.new"])
	assert_int(_reloads).is_equal(1)


func test_save_on_a_never_saved_project_goes_through_save_as() -> void:
	var files := _files()
	_replies["project.save"] = _envelope("res", _saved_result("user://t145_unit_saved.coypub"))
	_set_project(true, null)
	_next_pick = "user://t145_unit_saved"
	await files.save_project()
	assert_int(_picks).is_equal(1)
	assert_array(_methods).is_equal(["project.save"])
	assert_str(String(_params[0]["path"])).is_equal("user://t145_unit_saved.coypub")


func test_a_cancelled_save_as_cancels_the_whole_action() -> void:
	var files := _files()
	_set_project(true, null)
	_next_answer = &"save"
	_next_pick = ""
	await files.new_project()
	assert_array(_methods).is_empty()
	assert_int(_reloads).is_equal(0)


func test_save_on_a_saved_project_saves_without_a_picker() -> void:
	var files := _files()
	_replies["project.save"] = _envelope("res", _saved_result(_ABSOLUTE_PROJECT))
	_set_project(false, _ABSOLUTE_PROJECT)
	await files.save_project()
	assert_int(_picks).is_equal(0)
	assert_array(_methods).is_equal(["project.save"])
	assert_bool(_params[0].has("path")).is_false()


## A failed save names its reason in the status bar and in the notice above the work, and keeps the project dirty (decision 3, T-354).
func test_a_failed_save_keeps_the_project_and_says_why() -> void:
	var files := _files()
	_replies["project.save"] = _failed("E_BAD_PARAMS", "could not save: the disk is full")
	_set_project(true, _ABSOLUTE_PROJECT)
	EventBus.status_message.connect(_record_status)
	await files.save_project()
	assert_array(_statuses).contains(["could not save: the disk is full"])
	assert_str(files.save_failure()).is_equal("could not save: the disk is full")
	assert_bool(files.failure_dialog().visible).append_failure_message("no window while the user goes on working").is_false()
	assert_int(_reloads).is_equal(0)
	assert_bool(Session.project_state()["dirty"]).is_true()


## The notice stays until the project is saved, here or at another place, and its buttons do that.
func test_the_notice_of_a_failed_save_stays_until_a_save_succeeds() -> void:
	var shell := await _make_shell()
	var files := shell.project_files()
	var notice := shell.save_notice()
	assert_bool(notice.visible).is_false()
	files.set_request_override(func(method: String, params: Dictionary, _timeout: float) -> IpcEnvelope:
		_methods.append(method)
		_params.append(params)
		return _replies.get(method, _envelope("res", {"project_id": Session.project_id()})))
	_replies["project.save"] = _failed("E_BAD_PARAMS", "could not save: the disk is full")
	_set_project(true, _ABSOLUTE_PROJECT)
	await files.save_project()
	await get_tree().process_frame
	assert_bool(notice.is_visible_in_tree()).is_true()
	assert_str(notice.text).contains("could not save: the disk is full").contains("Your changes are kept here")
	assert_object(notice.sign_texture()).is_same(CoypuLook.sign_of(&"error"))
	assert_bool(shell.view_rect().encloses(notice.get_global_rect())).append_failure_message(str(notice.get_global_rect())).is_true()
	EventBus.status_message.emit("something else")
	EventBus.project_state_changed.emit()
	assert_bool(notice.visible).is_true()
	_replies["project.save"] = _envelope("res", _saved_result(_ABSOLUTE_PROJECT))
	(notice.find_child("SaveAgain", true, false) as Button).pressed.emit()
	await get_tree().process_frame
	assert_bool(notice.visible).is_false()
	assert_str(files.save_failure()).is_empty()


func test_no_sign_in_the_shell_and_its_windows_stands_without_words() -> void:
	var shell := await _make_shell()
	assert_array(SignedLabels.without_words(shell)).is_empty()


## Save again repeats the save that failed: after Save As it writes the copy, never the project's own file.
func test_save_again_after_a_failed_save_as_goes_to_the_same_place() -> void:
	var files := _files()
	_replies["project.save"] = _failed("E_BAD_PARAMS", "could not save: the disk is full")
	_set_project(true, _ABSOLUTE_PROJECT)
	var copy := _ABSOLUTE_PROJECT.get_base_dir().path_join("copy.coypub")
	assert_bool(await files.save_to(copy)).is_false()
	_params.clear()
	_methods.clear()
	_replies["project.save"] = _envelope("res", _saved_result(copy))
	await files.retry_save()
	assert_array(_methods).is_equal(["project.save"])
	assert_str(String(_params[0].get("path", ""))).is_equal(copy)
	assert_str(files.save_failure()).is_empty()


## Without changes a failed Save As loses nothing, so the notice says no more than why and can be closed.
func test_the_notice_can_be_closed_when_nothing_is_unsaved() -> void:
	var shell := await _make_shell()
	var files := shell.project_files()
	files.set_request_override(func(method: String, _params_: Dictionary, _timeout: float) -> IpcEnvelope:
		return _failed("E_BAD_PARAMS", "no room") if method == "project.save" else _envelope("res", {"project_id": Session.project_id()}))
	_set_project(true, _ABSOLUTE_PROJECT)
	await files.save_project()
	var close := shell.save_notice().find_child("Close", true, false) as Button
	assert_bool(close.visible).is_false()
	_set_project(false, _ABSOLUTE_PROJECT)  # an assistant saved it
	assert_bool(shell.save_notice().visible).is_false()
	await files.save_project()
	assert_str(shell.save_notice().text).is_equal("no room")
	assert_bool(close.visible).is_true()
	close.pressed.emit()
	assert_bool(shell.save_notice().visible).is_false()


## A window over the main one would hide the notice, so a save asked there says in a window that it failed.
func test_a_failed_save_asked_from_a_window_is_told_in_a_window() -> void:
	var files := _files()
	_replies["project.save"] = _failed("E_BAD_PARAMS", "could not save: the disk is full")
	_set_project(true, _ABSOLUTE_PROJECT)
	await files.save_project(true)
	assert_bool(files.failure_dialog().visible).is_true()
	files.dismiss_failure()
	await files.save_project()
	assert_bool(files.failure_dialog().visible).is_false()


func test_a_save_refreshes_the_project_state_from_its_result() -> void:
	var files := _files()
	_replies["project.save"] = _envelope("res", _saved_result(_ABSOLUTE_PROJECT))
	_set_project(true, _ABSOLUTE_PROJECT)
	await files.save_project()
	assert_bool(Session.project_state()["dirty"]).is_false()
	assert_str(String(Session.project_state()["name"])).is_equal("t145_unit_project")


## T-312: Save As to another folder leaves linked files behind, and the message dialog names them.
func test_a_save_names_the_linked_files_that_stay_behind() -> void:
	var files := _files()
	var result := _saved_result(_ABSOLUTE_PROJECT)
	var text := "these linked files stay in the project's old folder: 'ground.las'"
	result["warnings"] = ["an older warning", text]
	result["warning_refs"] = [{"key": "", "args": {}, "message": "an older warning"}, {"key": "reference.stays_behind", "args": {"names": "'ground.las'"}, "message": text}]
	_replies["project.save"] = _envelope("res", result)
	_set_project(true, _ABSOLUTE_PROJECT)
	await files.save_project()
	assert_str(files.failure_dialog().dialog_text).contains("ground.las").not_contains("older warning")
	assert_bool(files.failure_dialog().visible).is_true()


## Decision 3: while a save runs the status bar says so, and a save that succeeds says what it saved.
func test_saving_says_so_in_the_status_bar() -> void:
	var files := _files()
	_replies["project.save"] = _envelope("res", _saved_result(_ABSOLUTE_PROJECT))
	_set_project(true, _ABSOLUTE_PROJECT)
	EventBus.status_message.connect(_record_status)
	await files.save_project()
	assert_array(_statuses_at_call).contains(["Saving Kralupy…"])
	assert_str(_statuses[-1]).is_equal("Saved t145_unit_project")


## Decision 9: a save remembers its path in the Recent list.
func test_a_save_remembers_its_path_in_the_recent_list() -> void:
	var files := _files()
	_replies["project.save"] = _envelope("res", _saved_result(_ABSOLUTE_PROJECT))
	_set_project(true, _ABSOLUTE_PROJECT)
	await files.save_project()
	assert_array(files.settings.recent_files()).is_equal(PackedStringArray([_ABSOLUTE_PROJECT]))


## Decision 9: the busy gate. A second command while one is in flight is dropped: one prompt, and no backend call for it.
func test_a_command_in_flight_drops_the_next_one() -> void:
	var files := _files()
	_set_project(true, _ABSOLUTE_PROJECT)
	files.set_prompt_override(func(_name: String) -> StringName:
		_prompts += 1
		await get_tree().process_frame
		return &"cancel")
	files.open_project()
	assert_bool(files.is_busy()).is_true()
	files.open_project()
	files.save_project()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(_prompts).is_equal(1)
	assert_array(_methods).is_empty()
	assert_bool(files.is_busy()).is_false()


# --- the close request (decision 4 and decision 9) ---------------------------------------------------------------

func test_confirm_close_of_a_clean_project_is_allowed_without_a_prompt() -> void:
	var files := _files()
	_set_project(false, _ABSOLUTE_PROJECT)
	assert_bool(await files.confirm_close()).is_true()
	assert_int(_prompts).is_equal(0)


func test_confirm_close_discard_is_allowed_and_cancel_is_not() -> void:
	var files := _files()
	_set_project(true, _ABSOLUTE_PROJECT)
	_next_answer = &"discard"
	assert_bool(await files.confirm_close()).is_true()
	_next_answer = &"cancel"
	assert_bool(await files.confirm_close()).is_false()
	assert_bool(files.is_busy()).is_false()
	assert_array(_methods).is_empty()


## The project is let go before the backend is stopped, whatever was asked (T-326): Don't save keeps nothing, and a change that came
## while nothing was unsaved here is kept.
func test_leaving_lets_the_project_go() -> void:
	var files := _files()
	_set_project(true, _ABSOLUTE_PROJECT)
	await files.leave_project()
	_set_project(false, _ABSOLUTE_PROJECT)
	await files.leave_project()
	assert_array(_methods).is_equal(["project.close", "project.close"])
	assert_array(_params.map(func(given: Dictionary) -> bool: return given["keep"])).is_equal([false, true])


func test_confirm_close_saves_a_dirty_project_and_is_allowed_after_a_good_save() -> void:
	var files := _files()
	_replies["project.save"] = _envelope("res", _saved_result(_ABSOLUTE_PROJECT))
	_set_project(true, _ABSOLUTE_PROJECT)
	_next_answer = &"save"
	assert_bool(await files.confirm_close()).is_true()
	assert_array(_methods).is_equal(["project.save"])


func test_confirm_close_is_refused_when_the_save_fails() -> void:
	var files := _files()
	_replies["project.save"] = _failed("E_BAD_PARAMS", "could not save: the disk is full")
	_set_project(true, _ABSOLUTE_PROJECT)
	_next_answer = &"save"
	assert_bool(await files.confirm_close()).is_false()
	assert_str(files.failure_dialog().dialog_text).is_equal("could not save: the disk is full")


## Busy in a save: the close waits for the save, and a successful save lets it quit.
func test_a_close_during_a_save_waits_and_quits_after_a_good_save() -> void:
	var files := _files()
	files.set_request_override(func(method: String, _params_: Dictionary, _timeout_: float) -> IpcEnvelope:
		_methods.append(method)
		await get_tree().process_frame
		await get_tree().process_frame
		return _envelope("res", _saved_result(_ABSOLUTE_PROJECT)))
	_set_project(true, _ABSOLUTE_PROJECT)
	EventBus.status_message.connect(_record_status)
	var outcome := {"closed": null}
	files.save_project()
	var closer := func() -> void:
		outcome["closed"] = await files.confirm_close()
	closer.call()
	for index in 4:
		await get_tree().process_frame
	assert_bool(outcome["closed"]).is_true()
	assert_bool(files.is_busy()).is_false()
	assert_bool(_statuses.has("Closing when the save finishes")).is_true()


func test_a_close_during_a_failed_save_keeps_the_window() -> void:
	var files := _files()
	files.set_request_override(func(method: String, _params_: Dictionary, _timeout_: float) -> IpcEnvelope:
		_methods.append(method)
		await get_tree().process_frame
		return _failed("E_BAD_PARAMS", "could not save: the disk is full"))
	_set_project(true, _ABSOLUTE_PROJECT)
	var outcome := {"closed": null}
	files.save_project()
	var closer := func() -> void:
		outcome["closed"] = await files.confirm_close()
	closer.call()
	for index in 4:
		await get_tree().process_frame
	assert_bool(outcome["closed"]).is_false()
	assert_str(files.failure_dialog().dialog_text).is_equal("could not save: the disk is full")


## Busy in a New or an Open run: the close quits at once, with no further prompt.
func test_a_close_during_a_new_quits_without_a_prompt() -> void:
	var files := _files()
	files.set_request_override(func(method: String, _params_: Dictionary, _timeout_: float) -> IpcEnvelope:
		_methods.append(method)
		await get_tree().process_frame
		await get_tree().process_frame
		return _envelope("res", {"project_id": "p-2", "name": "Untitled", "path": null, "dirty": false}))
	files.set_reload_override(func() -> void: _reloads += 1)
	_set_project(false, null)
	var outcome := {"closed": null}
	files.new_project()
	var closer := func() -> void:
		outcome["closed"] = await files.confirm_close()
	closer.call()
	await get_tree().process_frame
	assert_bool(outcome["closed"]).is_true()
	assert_int(_prompts).is_equal(0)


## Busy in an Open: the close quits at once, with no further prompt, as in a New.
func test_a_close_during_an_open_quits_without_a_prompt() -> void:
	var files := _files()
	files.set_request_override(func(method: String, _params_: Dictionary, _timeout_: float) -> IpcEnvelope:
		_methods.append(method)
		await get_tree().process_frame
		await get_tree().process_frame
		return _envelope("res", _open_result(_ABSOLUTE_PROJECT, [])))
	files.set_reload_override(func() -> void: _reloads += 1)
	_set_project(false, null)
	var outcome := {"closed": null}
	files.open_file(_ABSOLUTE_PROJECT)
	var closer := func() -> void:
		outcome["closed"] = await files.confirm_close()
	closer.call()
	await get_tree().process_frame
	assert_bool(outcome["closed"]).is_true()
	assert_int(_prompts).is_equal(0)


## Busy in a prompt or a file picker: the close is refused, and the prompt stays.
func test_a_close_during_a_prompt_is_refused() -> void:
	var files := _files()
	files.set_prompt_override(func(_name: String) -> StringName:
		_prompts += 1
		await get_tree().process_frame
		await get_tree().process_frame
		return &"cancel")
	_set_project(true, _ABSOLUTE_PROJECT)
	var outcome := {"closed": null}
	files.new_project()
	var closer := func() -> void:
		outcome["closed"] = await files.confirm_close()
	closer.call()
	await get_tree().process_frame
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(outcome["closed"]).is_false()
	assert_int(_prompts).is_equal(1)
	assert_array(_methods).is_empty()


## Decision 1 and decision 9: the main scene's close request. A Cancel neither quits nor shuts the backend down, and a confirmed
## close quits once. `main.gd` is instanced without its tree; only the shell and the quit seam matter to the request.
func test_a_cancelled_close_request_neither_quits_nor_shuts_the_backend() -> void:
	var shell := await _make_shell()
	var main = load(_MAIN_SCRIPT).new()
	main.set("_shell", shell)
	var quits := {"count": 0}
	main.set_quit_seam(func() -> void: quits["count"] = int(quits["count"]) + 1)
	shell.project_files().set_request_override(_canned)
	shell.project_files().set_prompt_override(func(_name: String) -> StringName: return &"cancel")
	_set_project(true, _ABSOLUTE_PROJECT)
	var before := Backend.state()
	await main._close_requested()
	assert_int(int(quits["count"])).is_equal(0)
	assert_int(Backend.state()).is_equal(before)
	assert_array(_methods).is_empty()
	shell.project_files().set_prompt_override(func(_name: String) -> StringName: return &"discard")
	await main._close_requested()
	assert_int(int(quits["count"])).is_equal(1)
	assert_array(_methods).is_equal(["project.close"])
	main.free()


# --- the switch's order, the mirror and the failures ------------------------------------------------------------

func test_open_replaces_the_project_remembers_it_and_reloads() -> void:
	var files := _files()
	var warnings := ["'Kralupy' is not available: its provider could not be reached"]
	_replies["project.open"] = _envelope("res", _open_result(_ABSOLUTE_PROJECT, warnings))
	_set_project(false, null)
	await files.open_file(_ABSOLUTE_PROJECT)
	assert_array(_methods).is_equal(["project.open"])
	assert_int(_reloads).is_equal(1)
	assert_str(String(Session.project_state()["path"])).is_equal(_ABSOLUTE_PROJECT)
	assert_bool(Session.project_state()["dirty"]).is_false()
	assert_int(Session.project_warnings().size()).is_equal(1)
	assert_array(files.settings.recent_files()).is_equal(PackedStringArray([_ABSOLUTE_PROJECT]))


## Decision 5: nothing the switch changes is announced before the reload. Only the title's signal may fire.
func test_a_switch_announces_nothing_but_the_title_before_the_reload() -> void:
	var files := _files()
	_replies["project.open"] = _envelope("res", _open_result(_ABSOLUTE_PROJECT, ["w"]))
	_set_project(false, null)
	_watch(EventBus.project_changed, "project_changed")
	_watch(EventBus.alignments_changed, "alignments_changed")
	_watch(EventBus.runs_changed, "runs_changed")
	_watch(EventBus.data_sources_changed, "data_sources_changed")
	files.set_reload_override(func() -> void:
		_reloads += 1
		_tallies_at_reload = _tallies.duplicate())
	await files.open_file(_ABSOLUTE_PROJECT)
	assert_int(_reloads).is_equal(1)
	assert_int(int(_tallies_at_reload.get("project_changed", 0))).is_equal(0)
	assert_int(int(_tallies_at_reload.get("alignments_changed", 0))).is_equal(0)
	assert_int(int(_tallies_at_reload.get("runs_changed", 0))).is_equal(0)
	assert_int(int(_tallies_at_reload.get("data_sources_changed", 0))).is_equal(0)
	assert_str(String(Session.project_state()["path"])).is_equal(_ABSOLUTE_PROJECT)


## Decision 4 and decision 5: Open COYPU run creates the project and reloads; the runs come from the reloaded scene.
func test_an_open_run_leaves_the_runs_to_the_reloaded_scene() -> void:
	var files := _files()
	_next_pick = "user://t145_unit_run.coypu"
	_replies["project.new"] = _envelope("res", {"project_id": "p-3", "name": "Untitled", "path": null, "dirty": false})
	_replies["import.coypu"] = _envelope("res", {"alignments": [], "runs": [{"run_id": "r1", "name": "Run"}]})
	_set_project(false, null)
	await files.open_coypu_run()
	assert_array(_methods).is_equal(["project.new", "import.coypu"])
	assert_int(_reloads).is_equal(1)
	assert_bool(Session.runs().is_empty()).is_true()


func test_a_failed_open_leaves_the_project_and_does_not_reload() -> void:
	var files := _files()
	_replies["project.open"] = _envelope("err", {}, "not a COYPU Builder project file")
	_set_project(false, null)
	EventBus.status_message.connect(_record_status)
	await files.open_file(_ABSOLUTE_PROJECT)
	assert_array(_statuses).contains(["not a COYPU Builder project file"])
	assert_str(files.failure_dialog().dialog_text).is_equal("not a COYPU Builder project file")
	assert_int(_reloads).is_equal(0)
	assert_str(String(Session.project_state()["name"])).is_equal("Kralupy")


## Decision 3: the local failures read as plain sentences, never as a method name or a count.
func test_the_local_failure_codes_read_as_plain_sentences() -> void:
	var cases := {"E_TIMEOUT": _SENTENCE_TIMEOUT, "E_BUSY": _SENTENCE_BUSY, "E_DISCONNECTED": _SENTENCE_DISCONNECTED}
	EventBus.status_message.connect(_record_status)
	for code: String in cases:
		var files := _files()
		_replies["project.save"] = _failed(code, "no reply to 'project.save' within 600.0s")
		_set_project(true, _ABSOLUTE_PROJECT)
		_statuses.clear()
		await files.save_project()
		assert_array(_statuses).contains([cases[code]])
		files.dismiss_failure()


## Decision 3: after a timed-out open the client asks the backend, and a different project means a reload that shows the sentence.
func test_a_timed_out_open_reloads_when_the_backend_holds_another_project() -> void:
	var files := _files()
	_replies["project.open"] = _failed("E_TIMEOUT", "no reply to 'project.open' within 600.0s")
	_replies["project.get"] = _envelope("res", {"project_id": "p-late", "name": "Late", "path": _ABSOLUTE_PROJECT, "dirty": false})
	_set_project(false, null)
	await files.open_file(_ABSOLUTE_PROJECT)
	assert_int(_reloads).is_equal(1)
	assert_str(Session.project_id()).is_equal("p-late")
	assert_str(Session.take_pending_message()).is_equal(_SENTENCE_TIMEOUT)
	assert_bool(files.failure_dialog().visible).is_false()


## Decision 3: the open call waits as long as a barrier does, and so do a new project and a save.
func test_the_barrier_calls_wait_for_the_long_timeout() -> void:
	var files := _files()
	files.set_request_override(_canned)
	_set_project(false, null)
	await files.open_file(_ABSOLUTE_PROJECT)
	# A reload leaves the group busy (the scene is replaced), so each command below has an object of its own.
	files = _files()
	files.set_request_override(_canned)
	await files.new_project()
	files = _files()
	files.set_request_override(_canned)
	_set_project(true, _ABSOLUTE_PROJECT)
	await files.save_project()
	assert_float(float(_timeouts["project.open"])).is_equal(ProjectFiles.OPEN_TIMEOUT_SEC)
	assert_float(float(_timeouts["project.new"])).is_equal(ProjectFiles.OPEN_TIMEOUT_SEC)
	assert_float(float(_timeouts["project.save"])).is_equal(ProjectFiles.OPEN_TIMEOUT_SEC)
	assert_float(ProjectFiles.OPEN_TIMEOUT_SEC).is_equal(600.0)


func test_a_failed_run_import_still_reloads_and_shows_the_reason() -> void:
	var files := _files()
	_next_pick = "user://t145_unit_run.coypu"
	_replies["project.new"] = _envelope("res", {"project_id": "p-3", "name": "Untitled", "path": null, "dirty": false})
	_replies["import.coypu"] = _envelope("err", {}, "the run's trainset is missing")
	_set_project(false, null)
	await files.open_coypu_run()
	assert_array(_methods).is_equal(["project.new", "import.coypu"])
	assert_int(_reloads).is_equal(1)
	assert_str(Session.take_pending_message()).is_equal("the run's trainset is missing")


func test_a_recent_file_that_has_gone_is_removed_with_its_message() -> void:
	var files := _files()
	var gone := "user://t145_unit_gone_for_good.coypub"
	files.settings.push_recent(gone)
	EventBus.status_message.connect(_record_status)
	files.open_recent(gone)
	assert_array(_statuses).is_equal([gone + " no longer exists"])
	assert_bool(files.settings.recent_files().has(gone)).is_false()
	assert_array(_methods).is_empty()


func test_the_recent_menu_lists_eight_entries_and_says_when_empty() -> void:
	var files := _files()
	var host := Control.new()
	add_child(host)
	auto_free(host)
	files.open_recent_menu(host)
	assert_int(files.recent_menu().item_count).is_equal(1)
	assert_bool(files.recent_menu().is_item_disabled(0)).is_true()
	for index in 10:
		files.settings.push_recent("user://t145_unit_recent_%d.coypub" % index)
	files.open_recent_menu(host)
	assert_int(files.recent_menu().item_count).is_equal(UserSettings.RECENT_MAX)
	files.close_recent_menu()


## Decision 10: two entries with one file name each show their parent folder; a backslash is a separator too.
func test_recent_names_add_the_parent_folder_when_two_share_a_file_name() -> void:
	var labels := ProjectFiles.recent_labels(PackedStringArray(["user://a/plan.coypub", "user://b/plan.coypub", "\\projects\\other.coypub"]))
	assert_array(Array(labels)).is_equal(["plan.coypub (a)", "plan.coypub (b)", "other.coypub"])


## Decision 10: Save As starts in the project's folder; Open starts in the folder of the top Recent entry; otherwise Documents.
func test_the_file_dialogs_start_in_the_project_or_recent_folder() -> void:
	var files := _files(true)
	var folder := "user://t145_folder_start"
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(folder))
	_dirs.append(folder)
	var documents := OS.get_system_dir(OS.SYSTEM_DIR_DOCUMENTS)
	_set_project(false, folder + "/plan.coypub")
	assert_str(files.start_folder(ProjectFiles.PICK_SAVE)).is_equal(folder)
	_set_project(false, null)
	assert_str(files.start_folder(ProjectFiles.PICK_SAVE)).is_equal(documents)
	assert_str(files.start_folder(ProjectFiles.PICK_OPEN)).is_equal(documents)
	files.settings.push_recent(folder + "/a.coypub")
	assert_str(files.start_folder(ProjectFiles.PICK_OPEN)).is_equal(folder)


## Review item 6: the picker opens in `start_folder` (`_pick` sets its `current_dir`), checked on the open picker itself.
func test_the_picker_opens_in_its_start_folder() -> void:
	var files := _files(true)
	files.picker(ProjectFiles.PICK_OPEN).use_native_dialog = false
	var folder := "user://t145_folder_picker"
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(folder))
	_dirs.append(folder)
	files.settings.push_recent(folder + "/a.coypub")
	var expected := files.start_folder(ProjectFiles.PICK_OPEN)
	_set_project(false, null)
	var opener := func() -> void:
		await files.open_project()
	opener.call()
	await get_tree().process_frame
	var picker := files.picker(ProjectFiles.PICK_OPEN)
	var shown_in := picker.current_dir
	# The picker is closed before the assertion, so a failure leaves no visible window behind.
	picker.canceled.emit()
	for index in 3:
		await get_tree().process_frame
	assert_str(shown_in).is_equal(ProjectSettings.globalize_path(expected))
	assert_bool(files.is_busy()).is_false()


## The pickers of the application are native; the tests use the same flow with the picker off and drive its signals.
func test_a_picked_file_and_a_cancelled_picker_are_read_through_their_signals() -> void:
	var files := _files(true)
	files.picker(ProjectFiles.PICK_OPEN).use_native_dialog = false
	var path := "user://t145_picked.coypub"
	_replies["project.open"] = _envelope("res", _open_result(path, []))
	_set_project(false, null)
	var opener := func() -> void:
		await files.open_project()
	opener.call()
	await get_tree().process_frame
	files.picker(ProjectFiles.PICK_OPEN).file_selected.emit(path)
	for index in 3:
		await get_tree().process_frame
	assert_array(_methods).is_equal(["project.open"])
	assert_array(files.settings.recent_files()).is_equal(PackedStringArray([path]))
	# A reload leaves the first object busy, so the cancelled picker is driven on an object of its own.
	var second := _files(true)
	second.picker(ProjectFiles.PICK_OPEN).use_native_dialog = false
	var cancelled := func() -> void:
		await second.open_project()
	cancelled.call()
	await get_tree().process_frame
	second.picker(ProjectFiles.PICK_OPEN).canceled.emit()
	for index in 3:
		await get_tree().process_frame
	assert_array(_methods).is_equal(["project.open"])
	assert_bool(second.is_busy()).is_false()


func test_a_backend_restart_closes_the_project_and_says_what_was_lost() -> void:
	var files := _files()
	_set_project(true, _ABSOLUTE_PROJECT)
	files.backend_restarted()
	assert_int(_reloads).is_equal(1)
	assert_str(Session.project_id()).is_empty()
	assert_str(Session.take_pending_message()).is_empty()
	files = _files()  # the reloaded scene's: the backend kept nothing, so the changes are lost
	_replies["recovery.list"] = _envelope("res", {"copies": []})
	await files.offer_recovery()
	assert_str(files.failure_dialog().dialog_text).is_equal(_SENTENCE_DIRTY_RESTART)
	files = _files()
	_set_project(false, null)
	files.backend_restarted()
	assert_int(_reloads).is_equal(2)
	assert_str(Session.take_pending_message()).is_equal(_SENTENCE_CLEAN_RESTART)


# --- the work an earlier start left unsaved (T-326) ----------------------------------------------------------------

const _KEPT := {"recovery_id": "0123456789abcdef0123456789abcdef", "name": "Trať 1", "path": _ABSOLUTE_PROJECT, "kept_at": 1.0,
	"size_bytes": 10, "file_state": "same"}


func _offering(choice: StringName, copies: Array = [_KEPT]) -> ProjectFiles:
	var files := _files()
	ProjectFiles.set_offer_due(true)
	_replies["recovery.list"] = _envelope("res", {"copies": copies})
	files.set_offer_override(func(_copy: Dictionary) -> StringName: return choice)
	return files


func test_kept_work_is_offered_once_and_opens_with_a_reload() -> void:
	var files := _offering(RecoveryOffer.OPEN)
	_replies["recovery.open"] = _envelope("res", {"project_id": "p-2", "name": "Trať 1", "path": null, "dirty": true, "alignments": []})
	await files.offer_recovery()
	assert_array(_methods).is_equal(["recovery.list", "recovery.open"])
	assert_str(_params[1]["recovery_id"]).is_equal(_KEPT["recovery_id"])
	assert_int(_reloads).is_equal(1)
	assert_str(Session.project_id()).is_equal("p-2")
	assert_array(files.settings.recent_files()).is_empty()  # it has no file
	await _files().offer_recovery()
	assert_int(_methods.size()).is_equal(2)


func test_kept_work_stays_with_later_and_goes_with_delete() -> void:
	await _offering(RecoveryOffer.LATER).offer_recovery()
	assert_array(_methods).is_equal(["recovery.list"])
	_methods.clear()
	var files := _offering(RecoveryOffer.DELETE)
	await files.offer_recovery()
	assert_array(_methods).is_equal(["recovery.list", "recovery.delete"])
	assert_bool(files.is_busy()).is_false()
	assert_int(_reloads).is_equal(0)


## After the VR software's end the same project's work opens unasked; an older session's, or another project's, does not.
func test_only_the_work_just_left_opens_by_itself() -> void:
	var now := Time.get_unix_time_from_system()
	var older := Time.get_ticks_msec() / 1000.0 + 60.0  # before this process: a copy the user has put off
	var files := _offering(RecoveryOffer.LATER, [_KEPT.merged({"kept_at": now - older}, true),
			_KEPT.merged({"path": "/other.coypub", "kept_at": now}, true)])
	assert_bool(await files.open_left_work(_ABSOLUTE_PROJECT, "")).is_false()
	assert_bool(await files.open_left_work(_ABSOLUTE_PROJECT, "f".repeat(32))).is_false()
	_methods.clear()
	assert_bool(await files.open_left_work(_ABSOLUTE_PROJECT, ProjectFiles.NO_COPY)).is_false()
	assert_array(_methods).is_empty()
	_replies["recovery.list"] = _envelope("res", {"copies": [_KEPT.merged({"kept_at": now}, true)]})
	_replies["recovery.open"] = _envelope("res", _open_result(_ABSOLUTE_PROJECT, []))
	assert_bool(await files.open_left_work(_ABSOLUTE_PROJECT, "")).is_true()
	assert_bool(await files.open_left_work("", _KEPT["recovery_id"])).is_true()
	assert_int(_reloads).is_equal(0)
	assert_str(Session.project_id()).is_equal("p-1")


## What the end of a project says, as the next start is told it (`--vr-left-work`): a copy that failed is not "nothing was unsaved".
func test_the_end_of_a_project_says_what_became_of_the_work() -> void:
	var files := _files()
	_set_project(true, _ABSOLUTE_PROJECT)
	_replies["project.close"] = _envelope("res", {"kept": true, "recovery_id": _KEPT["recovery_id"], "unkept": ""})
	assert_str(await files.close_project(true)).is_equal(_KEPT["recovery_id"])
	for unkept: String in [ProjectFiles.WORK_WAITS, ProjectFiles.WORK_LOST]:
		_replies["project.close"] = _envelope("res", {"kept": false, "recovery_id": "", "unkept": unkept})
		assert_str(await files.close_project(true)).is_equal(unkept)
	_replies["project.close"] = _envelope("res", {"kept": false, "recovery_id": ""})
	assert_str(await files.close_project(true)).is_equal(ProjectFiles.NO_COPY)
	_set_project(false, null)
	assert_str(await files.close_project(true)).is_equal(ProjectFiles.NEW_PROJECT)
	Session.set_project_info({})
	assert_str(await files.close_project(true)).is_equal(ProjectFiles.NO_COPY)
	_replies["project.close"] = _failed("E_TIMEOUT")
	assert_str(await files.close_project(true)).is_empty()


## The start that takes over claims that the project is as it was only when it is.
func test_the_take_over_says_when_work_is_missing() -> void:
	const COPY_ID := "0123456789abcdef0123456789abcdef"
	const WAITS := "They are offered at the next start."
	const SAME := "The project is as it was."
	for row: Array in [
			[COPY_ID, true, false, true, SAME], [COPY_ID, false, false, true, WAITS],
			["none", false, false, true, SAME], ["none", false, false, false, "started again on the desktop."],
			["new", false, false, false, "had no changes yet, so it was not kept."],
			["waiting", false, true, true, WAITS], ["waiting", true, false, true, SAME],
			["lost", false, false, true, "The unsaved changes could not be kept."], ["lost", false, true, true, WAITS],
			["", false, false, true, SAME], ["", false, true, true, WAITS], ["", false, false, false, "started again on the desktop."]]:
		assert_str(ProjectFiles.taken_over_text(row[0], row[1], row[2], row[3])).append_failure_message(str(row)).ends_with(row[4])
	EventBus.status_message.connect(_record_status)
	for said: Array in [["", {"copies": [], "waiting": 1}, true], [ProjectFiles.WORK_WAITS, {"copies": []}, true],
			["", {"copies": []}, false], [ProjectFiles.NO_COPY, {}, false]]:
		var files := _files()
		_set_project(false, _ABSOLUTE_PROJECT)
		_replies["recovery.list"] = _envelope("res", said[1])
		files.tell_taken_over(said[0], await files.open_left_work(_ABSOLUTE_PROJECT, said[0]))
		assert_bool(files.failure_dialog().visible).append_failure_message(str(said)).is_equal(said[2])
		assert_str(_statuses[-1]).ends_with(WAITS if said[2] else SAME)
		files.dismiss_failure()


## The start that takes over has used up the offer: an older copy never comes over the project the user opens next.
func test_a_take_over_offers_no_older_copy_later() -> void:
	for left: String in [ProjectFiles.NO_COPY, "", ProjectFiles.WORK_WAITS]:
		var files := _offering(RecoveryOffer.OPEN)
		_methods.clear()
		assert_bool(await files.open_left_work(_ABSOLUTE_PROJECT, left)).is_false()
		_methods.clear()
		var reloaded := _files()  # the scene that a New or an Open makes new
		reloaded.set_offer_override(func(_copy: Dictionary) -> StringName: return RecoveryOffer.LATER)
		await reloaded.offer_recovery()
		assert_array(_methods).append_failure_message("left '%s'" % left).is_empty()


## A backend that stopped holds work it could not make a copy of: the changes are not called lost.
func test_a_backend_restart_with_waiting_work_does_not_call_it_lost() -> void:
	var files := _files()
	_set_project(true, _ABSOLUTE_PROJECT)
	files.backend_restarted()
	files = _files()
	_replies["recovery.list"] = _envelope("res", {"copies": [], "waiting": 1})
	await files.offer_recovery()
	assert_str(files.failure_dialog().dialog_text).contains("offered at the next start")


## A start that enters VR asks nothing, but the work of a backend that stops later in it is offered.
func test_which_starts_ask() -> void:
	var main := preload("res://scene/main.gd")
	assert_bool(main.asks_with({}, false)).is_true()
	assert_bool(main.asks_with({"vr_resume": true}, false)).is_false()
	assert_bool(main.asks_with({"vr_resume": true}, true)).is_true()
	assert_bool(main.asks_with({"capture": "a.json"}, true)).is_false()


## Delete asks once more, and Back returns to the offer.
func test_the_offer_asks_before_it_deletes() -> void:
	var offer := RecoveryOffer.new()
	add_child(offer)
	auto_free(offer)
	var answers: Array[StringName] = []
	offer.chosen.connect(func(choice: StringName) -> void: answers.append(choice))
	for state: String in ["changed", "missing"]:
		assert_int(RecoveryOffer.text_of(_KEPT.merged({"file_state": state}, true)).length()).is_greater(RecoveryOffer.text_of(_KEPT).length())
	offer.ask(_KEPT)
	assert_str(offer.dialog_text).contains("Trať 1")
	offer.delete_button().pressed.emit()
	assert_str(offer.dialog_text).contains("for good")
	offer.canceled.emit()
	assert_array(answers).is_empty()
	assert_bool(offer.delete_button().visible).is_true()
	offer.delete_button().pressed.emit()
	offer.confirmed.emit()
	assert_array(answers).is_equal([RecoveryOffer.DELETE])
	offer.ask(_KEPT)
	offer.canceled.emit()
	assert_array(answers).is_equal([RecoveryOffer.DELETE, RecoveryOffer.LATER])


## The title and the state.
func test_the_title_reads_the_name_and_marks_a_dirty_project() -> void:
	assert_str(ProjectFiles.window_title("Kralupy", false)).is_equal("Kralupy — COYPU Builder")
	assert_str(ProjectFiles.window_title("Kralupy", true)).is_equal("• Kralupy — COYPU Builder")


func test_the_window_title_follows_the_project_state() -> void:
	var shell := await _make_shell()
	Session.set_project_info({"project_id": "p-1", "name": "Kralupy", "path": null, "dirty": true})
	await get_tree().process_frame
	assert_str(shell.current_window_title()).is_equal("• Kralupy — COYPU Builder")
	assert_str(shell.get_window().title).is_equal("• Kralupy — COYPU Builder")
	Session.set_project_state({"project_id": "p-1", "name": "Kralupy", "path": "user://a.coypub", "dirty": false})
	await get_tree().process_frame
	assert_str(shell.current_window_title()).is_equal("Kralupy — COYPU Builder")
	assert_str(shell.get_window().title).is_equal("Kralupy — COYPU Builder")


func test_the_name_in_the_header_tells_the_projects_file_under_the_pointer() -> void:
	var shell := await _make_shell()
	var field := shell.ribbon().get("_project_name") as Control
	_set_project(false, null)
	await get_tree().process_frame
	assert_str(field.tooltip_text).contains("Not saved yet")
	Session.set_project_state({"project_id": "p-1", "name": "Kralupy", "path": _ABSOLUTE_PROJECT, "dirty": false})
	await get_tree().process_frame
	assert_str(field.tooltip_text).contains(_ABSOLUTE_PROJECT)


func test_the_project_state_event_updates_the_session() -> void:
	var envelope := IpcEnvelope.new()
	envelope.type = "evt"
	envelope.method = "project.state"
	envelope.result = {"project_id": "p-9", "name": "Renamed", "path": "user://r.coypub", "dirty": true}
	envelope.blobs = {}
	Session.set_project_info({"project_id": "p-9", "name": "Renamed", "path": "user://r.coypub", "dirty": false})
	Backend.event_received.emit(envelope)
	assert_bool(Session.project_state()["dirty"]).is_true()


func test_session_clears_its_per_project_caches_on_project_changed() -> void:
	Session.set_data_sources([{"source_id": "s1", "attribution": "x", "notices": PackedStringArray()}])
	Session.set_imagery_warnings(PackedStringArray(["a warning"]))
	Session._run_tables["r1"] = {"dt": 0.05, "table": null}
	Session._alignment_tables["a1"] = {"spacing_m": 1.0, "table": null}
	Session._trainsets["t1"] = {"trainset_id": "t1"}
	Session._ground_profiles["a1|10.0"] = {"rail_h": PackedFloat64Array()}
	Session._track_mesh_pages["a1"] = {"pages": 1}
	Session._track_mesh_chunk_lists["a1"] = {"chunks": 1}
	EventBus.project_changed.emit()
	assert_array(Session.data_sources()).is_empty()
	assert_array(Session.imagery_warnings()).is_empty()
	assert_bool(Session._run_tables.is_empty()).is_true()
	assert_bool(Session._alignment_tables.is_empty()).is_true()
	assert_bool(Session._trainsets.is_empty()).is_true()
	assert_bool(Session._ground_profiles.is_empty()).is_true()
	assert_bool(Session._track_mesh_pages.is_empty()).is_true()
	assert_bool(Session._track_mesh_chunk_lists.is_empty()).is_true()


func test_replacing_the_project_keeps_its_warnings_until_the_next_replacement() -> void:
	Session.replace_project({"project_id": "p-4", "name": "Opened"}, PackedStringArray(["w1", "w2"]))
	Session.set_project_info({"project_id": "p-4", "name": "Opened"})
	assert_int(Session.project_warnings().size()).is_equal(2)
	Session.replace_project({"project_id": "p-5", "name": "Other"}, PackedStringArray())
	assert_bool(Session.project_warnings().is_empty()).is_true()


## Decision 8: a start-up open shows its warnings sentence, counted in the singular for one warning.
func test_a_start_up_open_shows_its_warnings_sentence_once() -> void:
	Session.replace_project({"project_id": "p-4", "name": "Opened", "alignments": []}, PackedStringArray(["w1"]))
	var shell := await _make_shell()
	assert_str(shell.status_message_text()).is_equal("Opened with 1 warning — see Data sources")
	assert_str(UiShell.open_warnings_text(2)).is_equal("Opened with 2 warnings — see Data sources")


## Decision 2 and decision 3: the reloaded shell shows the warnings first and the sentence of a failed run last, in the status bar
## and in the message dialog.
func test_the_reloaded_shell_shows_the_warnings_then_the_pending_sentence() -> void:
	Session.replace_project({"project_id": "p-4", "name": "Opened", "alignments": []}, PackedStringArray(["w1", "w2"]))
	Session.set_pending_message("the run's trainset is missing")
	var shell := await _make_shell()
	assert_str(shell.status_message_text()).is_equal("the run's trainset is missing")
	assert_bool(shell.project_files().failure_dialog().visible).is_true()


## The project warnings of the Data sources popover, under their heading.
func test_the_data_sources_popover_lists_the_project_warnings() -> void:
	var shell := await _make_shell()
	Session.replace_project({"project_id": "p-4", "name": "Opened", "alignments": []}, PackedStringArray(["the provider could not be reached"]))
	await get_tree().process_frame
	var texts := shell.popover_texts()
	assert_bool(texts.has("Project warnings")).is_true()
	assert_bool(texts.has("the provider could not be reached")).is_true()


## Review item 1: a close request and Escape leave the modal open until the open ends.
func test_the_opening_modal_cannot_be_dismissed() -> void:
	var shell := await _make_shell()
	var files := shell.project_files()
	files.show_opening_preview("Kralupy")
	await get_tree().process_frame
	var window := files.opening_window()
	assert_bool(window.borderless).is_true()
	assert_bool(window.dialog_close_on_escape).is_false()
	window.close_requested.emit()
	await get_tree().process_frame
	assert_bool(window.visible).is_true()
	var escape := InputEventKey.new()
	escape.keycode = KEY_ESCAPE
	escape.physical_keycode = KEY_ESCAPE
	escape.pressed = true
	window.push_input(escape)
	await get_tree().process_frame
	assert_bool(window.visible).is_true()
	files.dismiss_opening()


func test_the_opening_modal_is_gone_before_the_reload() -> void:
	var files := _files()
	# A weak reference: the reload override must not keep the object alive, since a reference cycle leaks at exit (review item 3).
	var weak: WeakRef = weakref(files)
	_replies["project.open"] = _envelope("res", _open_result(_ABSOLUTE_PROJECT, []))
	var seen := {"open_at_reload": true}
	files.set_reload_override(func() -> void:
		_reloads += 1
		var held: ProjectFiles = weak.get_ref()
		seen["open_at_reload"] = held != null and held.opening_window() != null)
	_set_project(false, null)
	await files.open_file(_ABSOLUTE_PROJECT)
	assert_bool(bool(seen["open_at_reload"])).is_false()


## Review item 6 (decision 8): `open_at_startup` shows the notices of its open itself.
func test_open_at_startup_shows_its_notices_itself() -> void:
	var shell := await _make_shell()
	var files := shell.project_files()
	files.set_request_override(_canned)
	files.set_reload_override(func() -> void: _reloads += 1)
	_replies["project.open"] = _envelope("res", _open_result(_ABSOLUTE_PROJECT, ["w1"]))
	var outcome := {"opened": false}
	var starter := func() -> void:
		outcome["opened"] = await files.open_at_startup(_ABSOLUTE_PROJECT)
	starter.call()
	for index in 3:
		await get_tree().process_frame
	# The hidden modal's pending window update runs before the shell is freed with the test.
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(bool(outcome["opened"])).is_true()
	assert_str(shell.status_message_text()).is_equal("Opened with 1 warning — see Data sources")
	assert_int(_reloads).is_equal(0)


## Review item 6 (decision 7): the restart trigger is a static condition, checked case by case.
func test_a_restart_is_detected_only_for_a_missing_project_error() -> void:
	assert_bool(ProjectFiles.restart_detected(_failed("E_NO_PROJECT", "no project is open"), "p-1")).is_true()
	assert_bool(ProjectFiles.restart_detected(_failed("E_NO_PROJECT", "no project is open"), "")).is_false()
	assert_bool(ProjectFiles.restart_detected(_failed("E_TIMEOUT", ""), "p-1")).is_false()
	assert_bool(ProjectFiles.restart_detected(_envelope("res", {}), "p-1")).is_false()


## Review item 8: the "Saved <name>" line is cleared when the project turns dirty again, and kept while it is clean.
func test_the_saved_line_clears_when_the_project_turns_dirty() -> void:
	var shell := await _make_shell()
	_set_project(false, _ABSOLUTE_PROJECT)
	await get_tree().process_frame
	shell.show_message("Saved Kralupy")
	Session.set_project_state({"project_id": "p-1", "name": "Kralupy", "path": _ABSOLUTE_PROJECT, "dirty": false})
	assert_str(shell.status_message_text()).is_equal("Saved Kralupy")
	Session.set_project_state({"project_id": "p-1", "name": "Kralupy", "path": _ABSOLUTE_PROJECT, "dirty": true})
	assert_str(shell.status_message_text()).is_empty()


## Review item 8: a switch to no project leaves no project id in the mirror.
func test_a_switch_to_no_project_clears_the_project_id() -> void:
	_set_project(false, _ABSOLUTE_PROJECT)
	Session.stage_project_switch({}, PackedStringArray())
	assert_str(String(Session.project_state()["project_id"])).is_empty()
	assert_str(Session.project_id()).is_empty()


## Review item 2: a 400-character sentence wraps inside a 560 px dialog, and the dialog fits the 1280 px window.
## T-154 C fix 2 (blocker 1): the window is at least as tall as its contents and at least 60 px, after the fit.
func test_a_long_failure_sentence_wraps_inside_the_window() -> void:
	var shell := await _make_shell()
	var files := shell.project_files()
	var sentence := ""
	while sentence.length() < 400:
		sentence += "The project file could not be saved because the disk is full. "
	await files.show_failure(sentence)
	var dialog := files.failure_dialog()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.dialog_autowrap).is_true()
	assert_float(float(dialog.size.x)).is_less_equal(1280.0)
	assert_float(float(dialog.size.x)).is_equal(float(ProjectFiles.FAILURE_WIDTH_PX))
	assert_float(float(dialog.size.y)).append_failure_message("the failure window (%d px) is shorter than its contents (%d px)" % [dialog.size.y, dialog.get_contents_minimum_size().y]).is_greater_equal(dialog.get_contents_minimum_size().y)
	assert_int(dialog.size.y).append_failure_message("the failure window is %d px tall" % dialog.size.y).is_greater_equal(60)
	assert_int(dialog.size.y).append_failure_message("the 400-character window is %d px tall" % dialog.size.y).is_equal(178)
	files.dismiss_failure()


## T-154 C fix 3 (F2): the host leaves the tree while the dialog is still fitting. The fit stops with no error, and
## the freed host and its dialogs leave no orphan node behind. The callback runs before the fit's own wait resumes.
func test_the_fit_stops_quietly_when_the_host_leaves_the_tree_mid_fit() -> void:
	var host := Node.new()
	add_child(host)
	var files := ProjectFiles.new()
	files.setup(host)
	get_tree().process_frame.connect(func() -> void: host.free(), CONNECT_ONE_SHOT)
	await files.show_failure("The project file could not be saved because the disk is full.")
	assert_bool(is_instance_valid(host)).is_false()


## T-154 C fix 2 (blocker 1): the ODbL note dialog fits its text the same way, at the same width.
func test_the_odbl_note_dialog_fits_its_text() -> void:
	var shell := await _make_shell()
	var files := shell.project_files()
	await files.show_odbl_notice("This project holds OpenStreetMap data (ODbL 1.0): if you share it, that part stays under the ODbL.")
	var dialog := files.odbl_dialog()
	assert_bool(dialog.visible).is_true()
	assert_int(dialog.size.x).is_equal(ProjectFiles.FAILURE_WIDTH_PX)
	assert_float(float(dialog.size.y)).append_failure_message("the ODbL window (%d px) is shorter than its contents (%d px)" % [dialog.size.y, dialog.get_contents_minimum_size().y]).is_greater_equal(dialog.get_contents_minimum_size().y)
	assert_int(dialog.size.y).append_failure_message("the ODbL window is %d px tall" % dialog.size.y).is_greater_equal(60)
	dialog.hide()


# --- the command line and the settings --------------------------------------------------------------------------

func test_cli_accepts_a_coypub_project() -> void:
	assert_str(CliArgs.project_kind("/projects/plan.coypub")).is_equal("coypub")
	assert_str(CliArgs.project_kind("plan.COYPUB")).is_equal("coypub")
	assert_str(CliArgs.project_kind("run.coypu")).is_equal("coypu")
	assert_str(CliArgs.project_kind("landxml.xml")).is_equal("xml")
	assert_str(CliArgs.project_kind("notes.txt")).is_empty()
	assert_str(CliArgs.parse(PackedStringArray(["--project", "plan.coypub"]))["project"]).is_equal("plan.coypub")


## Decision 9: the `--project` path is taken once per process.
func test_the_startup_project_is_taken_once() -> void:
	Session._startup_project = "user://t145_startup.coypub"
	assert_str(Session.take_startup_project()).is_equal("user://t145_startup.coypub")
	assert_str(Session.take_startup_project()).is_empty()


func test_the_pending_message_is_taken_once() -> void:
	Session.set_pending_message("the run could not be read")
	assert_str(Session.take_pending_message()).is_equal("the run could not be read")
	assert_str(Session.take_pending_message()).is_empty()


func test_recent_keeps_eight_most_recent_without_duplicates() -> void:
	var settings := _temp_settings()
	for index in 10:
		settings.push_recent("user://t145_recent_%d.coypub" % index)
	var recent := settings.recent_files()
	assert_int(recent.size()).is_equal(UserSettings.RECENT_MAX)
	assert_str(recent[0]).is_equal("user://t145_recent_9.coypub")
	settings.push_recent("user://t145_recent_5.coypub")
	recent = settings.recent_files()
	assert_int(recent.size()).is_equal(UserSettings.RECENT_MAX)
	assert_str(recent[0]).is_equal("user://t145_recent_5.coypub")
	assert_int(recent.count("user://t145_recent_5.coypub")).is_equal(1)


func test_recent_survives_a_save_and_reload_with_awkward_paths() -> void:
	var path := "user://t145_recent_settings.cfg"
	_paths.append(path)
	var settings := UserSettings.new(path)
	settings.push_recent("user://t145_a \"quoted\" name.coypub")
	settings.push_recent("user://t145_b.coypub")
	assert_bool(settings.save()).is_true()
	var reloaded := UserSettings.new(path)
	assert_array(reloaded.recent_files()).is_equal(PackedStringArray(["user://t145_b.coypub", "user://t145_a \"quoted\" name.coypub"]))


## Decision 9: a backslash path written by ConfigFile reads back, and a damaged `[recent]` section gives its good lines only.
func test_recent_reads_a_backslash_path_and_skips_a_damaged_section() -> void:
	var path := "user://t145_damaged_settings.cfg"
	_paths.append(path)
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string("[interface]\npreset=\"engineering\"\n\n[recent]\nfile_0=\"\\\\projects\\\\plan.coypub\"\nfile_1=garbage\n"
		+ "file_2=12\nfile_3=\"relative/x.coypub\"\nfile_4=\"user://ok.coypub\"\nnot a line\n")
	file.close()
	var settings := UserSettings.new(path)
	assert_array(Array(settings.recent_files())).is_equal(["\\projects\\plan.coypub", "user://ok.coypub"])


func test_recent_ignores_paths_that_are_not_absolute_or_are_empty() -> void:
	var settings := _temp_settings()
	settings.push_recent("")
	settings.push_recent("relative/plan.coypub")
	assert_bool(settings.recent_files().is_empty()).is_true()


func test_removing_a_recent_entry_persists() -> void:
	var path := "user://t145_remove_settings.cfg"
	_paths.append(path)
	var settings := UserSettings.new(path)
	settings.push_recent("user://t145_x.coypub")
	settings.push_recent("user://t145_y.coypub")
	settings.remove_recent("user://t145_x.coypub")
	settings.save()
	assert_array(UserSettings.new(path).recent_files()).is_equal(PackedStringArray(["user://t145_y.coypub"]))


## The backend's instance leaves the tree while READY: it reports DISCONNECTED (decision 1, the safety net).
func test_a_backend_that_leaves_the_tree_while_ready_reports_disconnected() -> void:
	var second: Node = load("res://addons/coypu_core/core/backend.gd").new()
	add_child(second)
	second.set("_state", Backend.State.READY)
	var states: Array[int] = []
	second.state_changed.connect(func(state) -> void: states.append(int(state)))
	remove_child(second)
	assert_array(states).contains([int(Backend.State.DISCONNECTED)])
	second.free()


# --- the scenario keys of the round trip -----------------------------------------------------------------------

func test_a_round_trip_names_the_shot_it_reopens_before() -> void:
	var scenario := Scenario.parse('{"project": "p", "round_trip": {"reopen_before": "b"}, "shots": [{"name": "a", "camera": "orbit"}, {"name": "b", "camera": "orbit"}]}')
	assert_bool(scenario.is_valid()).is_true()
	assert_bool(scenario.has_round_trip()).is_true()
	assert_bool(scenario.round_trip_reopens_before("b")).is_true()
	assert_bool(scenario.round_trip_reopens_before("a")).is_false()


func test_a_round_trip_must_name_a_shot() -> void:
	var scenario := Scenario.parse('{"project": "p", "round_trip": {"reopen_before": "zz"}, "shots": [{"name": "a", "camera": "orbit"}]}')
	assert_bool(scenario.is_valid()).is_false()
	assert_str(String(scenario.errors()[0])).contains("reopen_before")


func test_the_file_dialogs_are_scenario_dialog_names() -> void:
	for dialog in ["recent_menu", "unsaved_changes", "opening"]:
		var scenario := Scenario.parse('{"project": "p", "shots": [{"name": "a", "camera": "orbit", "ui": "visible", "dialog": "%s"}]}' % dialog)
		assert_bool(scenario.is_valid()).is_true()


func test_the_round_trip_scenario_has_the_file_shots_and_the_opening_shot() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/project_roundtrip.json"))
	assert_bool(scenario.is_valid()).is_true()
	var names := PackedStringArray()
	for shot in scenario.shots:
		names.append(String(shot["name"]))
	assert_bool(names.has("file_opening_modal")).is_true()
	assert_bool(names.has("file_recent_menu")).is_true()
	assert_bool(scenario.round_trip_reopens_before("roundtrip_after_overview")).is_true()


## T-166 B1: Ctrl+Z undoes, and Ctrl+Y or Ctrl+Shift+Z redoes. Alt or Meta held, a key repeat or a key without Ctrl is none of them.
func test_the_history_keys_map_ctrl_z_undo_and_ctrl_y_or_ctrl_shift_z_redo() -> void:
	assert_str(String(UiShell.history_action_for_key(_key(KEY_Z, true, false)))).is_equal("undo")
	assert_str(String(UiShell.history_action_for_key(_key(KEY_Z, true, true)))).is_equal("redo")
	assert_str(String(UiShell.history_action_for_key(_key(KEY_Y, true, false)))).is_equal("redo")
	assert_str(String(UiShell.history_action_for_key(_key(KEY_Y, true, true)))).is_empty()
	assert_str(String(UiShell.history_action_for_key(_key(KEY_Z, false, false)))).is_empty()
	var released := _key(KEY_Z, true, false)
	released.pressed = false
	assert_str(String(UiShell.history_action_for_key(released))).is_empty()
	var repeated := _key(KEY_Z, true, false)
	repeated.echo = true
	assert_str(String(UiShell.history_action_for_key(repeated))).is_empty()
	var with_alt := _key(KEY_Z, true, false)
	with_alt.alt_pressed = true
	assert_str(String(UiShell.history_action_for_key(with_alt))).is_empty()


## T-166 B1: the same gate as the other shortcuts keeps a history key out of a text field and an open dialog.
func test_the_history_keys_do_not_fire_in_a_text_field_or_under_an_open_dialog() -> void:
	var shell := await _make_shell()
	assert_str(String(shell.history_command_for_key(_key(KEY_Z, true, false)))).is_equal("undo")
	var line := LineEdit.new()
	shell.add_child(line)
	await get_tree().process_frame
	line.grab_focus()
	await get_tree().process_frame
	assert_str(String(shell.history_command_for_key(_key(KEY_Z, true, false)))).is_empty()
	assert_str(String(shell.history_command_for_key(_key(KEY_Y, true, false)))).is_empty()
	line.release_focus()
	shell.import_dialog().visible = true
	assert_str(String(shell.history_command_for_key(_key(KEY_Z, true, false)))).is_empty()
	shell.import_dialog().visible = false


# --- T-163 Part B: the open's progress and Cancel ---------------------------------------------------------------------

## A reply the test releases with `fired.emit()`.
class OpenGate extends RefCounted:
	signal fired


## `files` with the canned backend, except that `project.open` waits for `gate` before it answers.
func _gated_open(files: ProjectFiles, gate: OpenGate) -> void:
	files.set_request_override(func(method: String, params: Dictionary, timeout_sec: float) -> IpcEnvelope:
		var reply := _canned(method, params, timeout_sec)
		if method == "project.open":
			await gate.fired
		return reply)


## The open's job id, from the `project.open` it sent.
func _open_job_id() -> String:
	return String(_params[_methods.find("project.open")].get("job_id", ""))


## An open shows "Opening <name>…" at once, and after the delay its progress and a Cancel; the progress line is the open's own
## `job.progress`, and another job's progress is not shown.
func test_a_slow_open_shows_its_progress_and_a_cancel_after_the_delay() -> void:
	var files := _files()
	files.progress_delay_sec = 0.1
	var gate := OpenGate.new()
	_gated_open(files, gate)
	_replies["project.open"] = _envelope("res", _open_result(_ABSOLUTE_PROJECT, []))
	_set_project(false, null)
	files.open_file(_ABSOLUTE_PROJECT)
	await get_tree().process_frame
	var window := files.opening_window()
	assert_object(window).is_not_null()
	assert_str(window.dialog_text).is_equal(tr("Opening %s…") % "t145_unit_project")
	assert_bool(files.opening_cancel_button().visible).is_false()
	await get_tree().create_timer(0.2).timeout
	assert_bool(files.opening_cancel_button().visible).is_true()
	var job_id := _open_job_id()
	assert_str(job_id).is_not_empty()
	Backend.job_progress.emit(job_id, {"job_id": job_id, "phase": "sources", "done": 2, "total": 5})
	Backend.job_progress.emit("another-job", {"job_id": "another-job", "phase": "sources", "done": 4, "total": 9})
	var line := ProjectFiles.open_progress_text({"phase": "sources", "done": 2, "total": 5})
	assert_str(line).contains(Fmt.count(2)).contains(Fmt.count(5))
	assert_str(window.dialog_text).is_equal(tr("Opening %s…") % "t145_unit_project" + "\n" + line)
	gate.fired.emit()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_object(files.opening_window()).is_null()
	assert_int(_reloads).is_equal(1)


## An open that ends before the delay never shows the Cancel.
func test_a_quick_open_shows_no_cancel() -> void:
	var files := _files()
	files.progress_delay_sec = 0.1
	_replies["project.open"] = _envelope("res", _open_result(_ABSOLUTE_PROJECT, []))
	_set_project(false, null)
	await files.open_file(_ABSOLUTE_PROJECT)
	await get_tree().create_timer(0.2).timeout
	assert_bool(files.opening_cancel_button().visible).is_false()
	assert_object(files.opening_window()).is_null()


## The open's Cancel sends `job.cancel` with the open's job id and shows "Stopping…" until the open ends. A cancelled open (told by its
## code) leaves the project as it was: nothing is reloaded, no failure is shown, and the status line says the open was stopped.
func test_cancelling_an_open_stops_it_and_leaves_the_project() -> void:
	var files := _files()
	files.progress_delay_sec = 0.0
	var gate := OpenGate.new()
	_gated_open(files, gate)
	_replies["project.open"] = _failed(Backend.CANCELLED_CODE, "")
	_replies["job.cancel"] = _envelope("res", {"cancelled": true})
	_set_project(false, "user://t145_unit_previous.coypub")
	EventBus.status_message.connect(_record_status)
	files.open_file(_ABSOLUTE_PROJECT)
	await get_tree().process_frame
	await get_tree().process_frame
	var cancel := files.opening_cancel_button()
	assert_bool(cancel.visible).is_true()
	var job_id := _open_job_id()
	files.opening_window().custom_action.emit(ProjectFiles.OPENING_CANCEL_ACTION)
	await get_tree().process_frame
	assert_bool(cancel.disabled).is_true()
	assert_str(files.opening_window().dialog_text).ends_with("\n" + tr("Stopping…"))
	assert_dict(_params[_methods.find("job.cancel")]).is_equal({"job_id": job_id})
	gate.fired.emit()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_object(files.opening_window()).is_null()
	assert_int(_reloads).is_equal(0)
	assert_bool(files.failure_dialog().visible).is_false()
	assert_array(_methods).not_contains(["project.get"])
	assert_str(String(Session.project_state()["path"])).is_equal("user://t145_unit_previous.coypub")
	assert_array(_statuses).contains([tr("The open was stopped; the project is as it was")])
	assert_bool(files.is_busy()).is_false()

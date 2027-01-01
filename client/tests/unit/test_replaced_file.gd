extends GdUnitTestSuite
## T-342: the File group when another program has replaced the project's file: the question after a refused save, the question when the
## window gets the focus back, and what each answer does. The backend is a canned seam, as in the file workflow's tests.

const _PATH := "user://t342_line.coypub"
const _FOUND := "aa11"

var _replies := {}  # method -> Array of answers, the last one stays
var _calls: Array[Dictionary] = []
var _asked: Array[bool] = []  # one entry per question: whether it came after a save
var _answers: Array[StringName] = []
var _prompt_answer := &"cancel"
var _picks: Array[String] = []
var _reloads := 0
var _settled: Array[bool] = []


func before_test() -> void:
	ProjectFiles.forget_notice()


func after_test() -> void:
	for list: Array in [_calls, _asked, _answers, _picks, _settled]:
		list.clear()
	_replies.clear()
	_prompt_answer = &"cancel"
	_reloads = 0
	ProjectFiles.forget_notice()
	Session.take_pending_message()
	Session.set_project_info({})
	Session.replace_project({}, PackedStringArray())


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.error = {}
	envelope.blobs = {}
	return envelope


func _refusal(found: String = _FOUND) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.result = {}
	envelope.error = {"code": "E_FILE_REPLACED", "key": "project.file_replaced", "message": "replaced", "args": {"name": "line.coypub", "found": found}}
	envelope.blobs = {}
	return envelope


func _info(path: String, dirty: bool) -> Dictionary:
	return {"project_id": "p-1", "name": path.get_file().get_basename(), "path": path, "dirty": dirty, "alignments": []}


func _state(state: String, found: String = "") -> IpcEnvelope:
	return _res({"path": _PATH, "state": state, "found": found})


func _canned(method: String, params: Dictionary, _timeout_sec: float = 0.0) -> IpcEnvelope:
	_calls.append({"method": method, "params": params})
	var answers: Array = _replies.get(method, [])
	if answers.is_empty():
		return _res(_info(_PATH, false))
	return answers.pop_front() if answers.size() > 1 else answers[0]


func _files(real_dialog := false) -> ProjectFiles:
	var host := Node.new()
	add_child(host)
	auto_free(host)
	var files := ProjectFiles.new()
	files.setup(host)
	files.set_request_override(_canned)
	files.set_reload_override(func() -> void: _reloads += 1)
	files.set_prompt_override(func(_name: String) -> StringName: return _prompt_answer)
	files.set_pick_override(func(_kind: StringName) -> String: return "" if _picks.is_empty() else _picks.pop_front())
	files.save_settled.connect(func(saved: bool) -> void: _settled.append(saved))
	if not real_dialog:
		files.set_replaced_override(func(saving: bool) -> StringName:
			_asked.append(saving)
			return _answers.pop_front())
	return files


func _open(dirty: bool) -> void:
	Session.set_project_info(_info(_PATH, dirty))


func _methods() -> Array:
	return _calls.map(func(call: Dictionary) -> String: return call["method"])


# --- after a refused save -------------------------------------------------------------------------------------

func test_overwrite_saves_again_and_names_the_content_that_was_found() -> void:
	var files := _files()
	_open(true)
	_replies["project.save"] = [_refusal(), _res(_info(_PATH, false))]
	_answers = [ReplacedFileDialog.CHOICE_OVERWRITE]
	await files.save_project()
	assert_array(_calls.map(func(call: Dictionary) -> Dictionary: return call["params"])).is_equal([{}, {"overwrite": _FOUND}])
	assert_array(_asked).is_equal([true])
	assert_array(_settled).is_equal([true])
	assert_bool(files.is_busy()).is_false()


## The file was replaced once more while the question was open: that content has not been agreed to.
func test_a_file_replaced_once_more_is_asked_about_again() -> void:
	var files := _files()
	_open(true)
	_replies["project.save"] = [_refusal("one"), _refusal("two"), _res(_info(_PATH, false))]
	_answers = [ReplacedFileDialog.CHOICE_OVERWRITE, ReplacedFileDialog.CHOICE_OVERWRITE]
	await files.save_project()
	assert_str(String(_calls[1]["params"]["overwrite"])).is_equal("one")
	assert_str(String(_calls[2]["params"]["overwrite"])).is_equal("two")
	assert_array(_settled).is_equal([true])


func test_save_as_saves_to_the_picked_file() -> void:
	var files := _files()
	_open(true)
	_replies["project.save"] = [_refusal(), _res(_info("user://t342_mine.coypub", false))]
	_answers = [ReplacedFileDialog.CHOICE_SAVE_AS]
	_picks = ["user://t342_mine"]
	await files.save_project()
	assert_dict(_calls[1]["params"]).is_equal({"path": "user://t342_mine.coypub"})
	assert_array(_settled).is_equal([true])


@warning_ignore("unused_parameter")
func test_without_a_save_everything_stays(answer: StringName, test_parameters := [[&"keep"], [&"save_as"]]) -> void:
	var files := _files()
	_open(true)
	_replies["project.save"] = [_refusal()]
	_answers = [answer]  # Save As with a cancelled picker is a cancel too
	await files.save_project()
	assert_array(_methods()).is_equal(["project.save"])
	assert_array(_settled).is_equal([false])
	assert_bool(bool(Session.project_state()["dirty"])).is_true()
	assert_bool(files.is_busy()).is_false()


## The save before a New: a cancelled question keeps the project, and an overwrite lets the switch go on.
@warning_ignore("unused_parameter")
func test_a_switch_waits_for_the_answer(answer: StringName, goes_on: bool, test_parameters := [[&"keep", false], [&"overwrite", true]]) -> void:
	var files := _files()
	_open(true)
	_prompt_answer = &"save"
	_replies["project.save"] = [_refusal(), _res(_info(_PATH, false))]
	_answers = [answer]
	await files.start_project({"start": ProjectFiles.START_EMPTY})
	assert_bool(_methods().has("project.new")).is_equal(goes_on)
	assert_int(_reloads).is_equal(1 if goes_on else 0)


## A close request that waits for the save waits for the question too, and goes by its outcome.
@warning_ignore("unused_parameter")
func test_a_close_during_the_save_goes_by_the_outcome(answer: StringName, closes: bool, test_parameters := [[&"keep", false], [&"overwrite", true]]) -> void:
	var files := _files()
	_open(true)
	files.set_request_override(func(method: String, params: Dictionary, _timeout_sec: float) -> IpcEnvelope:
		await get_tree().process_frame
		return _canned(method, params))
	_replies["project.save"] = [_refusal(), _res(_info(_PATH, false))]
	_answers = [answer]
	files.save_project()
	assert_bool(await files.confirm_close()).is_equal(closes)


# --- when the window gets the focus back ------------------------------------------------------------------------

func test_a_replaced_file_is_asked_about_once() -> void:
	var files := _files()
	_open(true)
	_replies["project.file_state"] = [_state("replaced", _FOUND)]
	_answers = [ReplacedFileDialog.CHOICE_KEEP, ReplacedFileDialog.CHOICE_KEEP]
	await files.look_at_file()
	await files.look_at_file()
	assert_array(_asked).is_equal([false])
	_replies["project.file_state"] = [_state("replaced", "bb22")]
	await files.look_at_file()
	assert_array(_asked).is_equal([false, false])
	assert_bool(_methods().has("project.open")).is_false()


func test_a_file_that_came_back_is_asked_about_when_it_is_replaced_again() -> void:
	var files := _files()
	_open(false)
	_replies["project.file_state"] = [_state("replaced", _FOUND), _state("same"), _state("replaced", _FOUND)]
	_answers = [ReplacedFileDialog.CHOICE_KEEP, ReplacedFileDialog.CHOICE_KEEP]
	for _look in 3:
		await files.look_at_file()
	assert_array(_asked).is_equal([false, false])


@warning_ignore("unused_parameter")
func test_no_question_for_any_other_state(state: String, test_parameters := [["same"], ["missing"], ["unknown"], ["unsaved"]]) -> void:
	var files := _files()
	_open(true)
	_replies["project.file_state"] = [_state(state)]
	await files.look_at_file()
	assert_array(_asked).is_empty()
	assert_bool(files.is_busy()).is_false()


func test_a_project_without_a_file_is_not_looked_at() -> void:
	var files := _files()
	Session.set_project_info({"project_id": "p-1", "name": "Untitled", "path": null, "dirty": true, "alignments": []})
	await files.look_at_file()
	assert_array(_calls).is_empty()


func test_the_new_file_opens() -> void:
	var files := _files()
	_open(false)
	_replies["project.file_state"] = [_state("replaced", _FOUND)]
	_answers = [ReplacedFileDialog.CHOICE_OPEN]
	await files.look_at_file()
	assert_array(_methods()).is_equal(["project.file_state", "project.open"])
	assert_str(String(_calls[1]["params"]["path"])).is_equal(_PATH)
	assert_int(_reloads).is_equal(1)


## A project that another program shows with `--read-only` (T-343) stays one for reading when its new file is opened.
func test_the_new_file_of_a_read_only_start_opens_for_reading() -> void:
	var files := _files()
	var info := _info(_PATH, false)
	info["read_only"] = true
	_replies["project.open"] = [_res(info)]
	await files.open_at_startup(_PATH, true)
	Session.set_project_info(info)
	_replies["project.file_state"] = [_state("replaced", _FOUND)]
	_answers = [ReplacedFileDialog.CHOICE_OPEN]
	_calls.clear()
	await files.look_at_file()
	assert_array(_methods()).is_equal(["project.file_state", "project.open"])
	assert_bool(bool(_calls[1]["params"].get("read_only", false))).is_true()


## Unsaved changes are asked about before the new file opens, and a Cancel there keeps the project.
@warning_ignore("unused_parameter")
func test_unsaved_changes_come_before_the_new_file(answer: StringName, opens: bool, test_parameters := [[&"cancel", false], [&"discard", true]]) -> void:
	var files := _files()
	_open(true)
	_prompt_answer = answer
	_replies["project.file_state"] = [_state("replaced", _FOUND)]
	_answers = [ReplacedFileDialog.CHOICE_OPEN]
	await files.look_at_file()
	assert_bool(_methods().has("project.open")).is_equal(opens)


## The same content put back after the user's own save is a new replacement.
func test_after_a_save_the_same_content_is_asked_about_again() -> void:
	var files := _files()
	_open(true)
	_replies["project.save"] = [_refusal(), _res(_info(_PATH, false))]
	_replies["project.file_state"] = [_state("replaced", _FOUND)]
	_answers = [ReplacedFileDialog.CHOICE_OVERWRITE, ReplacedFileDialog.CHOICE_KEEP]
	await files.save_project()
	await files.look_at_file()
	assert_array(_asked).is_equal([true, false])


## Open the new file, then Save in the unsaved-changes question: an Overwrite leaves no new file to open, a Save As does.
@warning_ignore("unused_parameter")
func test_the_new_file_opens_only_while_it_is_there(answer: StringName, opens: bool, test_parameters := [[&"overwrite", false], [&"save_as", true]]) -> void:
	var files := _files()
	_open(true)
	_prompt_answer = &"save"
	_picks = ["user://t342_mine"]
	_replies["project.file_state"] = [_state("replaced", _FOUND)]
	_replies["project.save"] = [_refusal(), _res(_info(_PATH if answer == &"overwrite" else "user://t342_mine.coypub", false))]
	_answers = [ReplacedFileDialog.CHOICE_OPEN, answer]
	await files.look_at_file()
	assert_bool(_methods().has("project.open")).is_equal(opens)
	if opens:
		assert_str(String(_calls[-1]["params"]["path"])).is_equal(_PATH)


func test_save_as_proposes_another_name() -> void:
	var files := _files()
	files.set_pick_override(Callable())
	var picker := files.picker(ProjectFiles.PICK_SAVE)
	picker.use_native_dialog = false
	_open(true)
	_replies["project.save"] = [_refusal()]
	_answers = [ReplacedFileDialog.CHOICE_SAVE_AS]
	files.save_project()
	await get_tree().process_frame
	assert_str(picker.current_file).is_equal("t342_line (my version).coypub")
	picker.canceled.emit()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_array(_settled).is_equal([false])


func test_another_dialog_comes_first() -> void:
	var files := _files()
	_open(true)
	_replies["project.file_state"] = [_state("replaced", _FOUND)]
	_answers = [ReplacedFileDialog.CHOICE_KEEP]
	var other: AcceptDialog = auto_free(AcceptDialog.new())
	add_child(other)
	other.popup_centered()
	await files.look_at_file()
	assert_array(_asked).is_empty()
	other.hide()
	await files.look_at_file()
	assert_array(_asked).is_equal([false])


func test_the_shell_looks_when_the_window_gets_the_focus() -> void:
	var host: Control = auto_free(Control.new())
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	shell.project_files().set_request_override(_canned)
	_replies["project.file_state"] = [_state("same")]
	_open(false)
	shell.notification(NOTIFICATION_APPLICATION_FOCUS_IN)
	assert_array(_methods()).contains(["project.file_state"])


# --- the dialog -------------------------------------------------------------------------------------------------

## The buttons a user sees in each question, what each answers, and that the default one loses nothing.
@warning_ignore("unused_parameter")
func test_the_dialog_answers_what_its_buttons_say(saving: bool, label: String, choice: StringName, test_parameters := [
	[true, "Save As…", &"save_as"], [true, "Overwrite", &"overwrite"], [true, "Cancel", &"keep"],
	[false, "Keep working", &"keep"], [false, "Open the new file", &"open_new"],
]) -> void:
	var dialog: ReplacedFileDialog = auto_free(ReplacedFileDialog.new())
	add_child(dialog)
	dialog.dialog_text = dialog.pose_save("line.coypub") if saving else dialog.pose_notice("line.coypub", true)
	assert_str(dialog.dialog_text).contains("line.coypub")
	dialog.popup_centered()
	var seen: Array[StringName] = []
	dialog.chosen.connect(func(answer: StringName) -> void: seen.append(answer))
	var shown := PackedStringArray()
	for child in dialog.get_ok_button().get_parent().get_children():
		if child is Button and (child as Button).visible:
			shown.append((child as Button).text)
	assert_int(shown.size()).is_equal(3 if saving else 2)
	assert_str(dialog.get_ok_button().text).is_equal("Save As…" if saving else "Keep working")
	for child in dialog.get_ok_button().get_parent().get_children():
		if child is Button and (child as Button).visible and (child as Button).text == label:
			(child as Button).pressed.emit()
	assert_array(seen).is_equal([choice])
	assert_bool(dialog.visible).is_false()


## The real dialog in the real flow: Escape leaves the project unsaved and the file as it is.
func test_escape_cancels_the_save() -> void:
	var files := _files(true)
	_open(true)
	_replies["project.save"] = [_refusal()]
	files.save_project()
	for _frame in 5:
		await get_tree().process_frame
	assert_bool(files.replaced_dialog().visible).is_true()
	files.replaced_dialog().canceled.emit()
	await get_tree().process_frame
	assert_array(_settled).is_equal([false])
	assert_bool(files.is_busy()).is_false()
	assert_array(_methods()).is_equal(["project.save"])

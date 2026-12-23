extends GdUnitTestSuite
## The New project dialog and its four starts (T-176, contract items 1 and 2): what each start asks for, the templates the dialog
## lists (a broken one disabled with its error), and the calls each start makes against a fake backend: `project.new` with the CRS
## or the template, the import and the derivation, the pick of an alignment when a file holds several, and what the next scene is
## told to do first. A refused derivation leaves its report for the next scene, and the import stays.

const _TEMPLATES := [
	{"name": "heavy_rail_single", "mode": "heavy_rail", "source": "builtin", "file": "heavy_rail_single.yaml", "error": null, "crs": "EPSG:5514", "tracks": 1, "description": ""},
	{"name": "broken", "mode": "", "source": "user", "file": "broken.yaml", "error": "broken.yaml:20:22: defaults/transition_length must be a length", "crs": null, "tracks": null, "description": ""},
	{"name": "tram", "mode": "light_rail_tram", "source": "builtin", "file": "tram.yaml", "error": null, "crs": "EPSG:5514", "tracks": 2, "description": ""},
]

var _sent: Array[Dictionary] = []
var _replies: Dictionary = {}
var _reloads := 0
var _picks := 0


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_reloads = 0
	_picks = 0
	Session.take_pending_start()
	Session.take_pending_message()
	Session.set_project_info({"project_id": "p-1", "name": "Kralupy", "path": null, "dirty": false, "alignments": []})


func after_test() -> void:
	Session.take_pending_start()
	Session.take_pending_message()


func _envelope(type: String, result: Variant, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


func _canned(method: String, params: Dictionary, _timeout: float) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if _replies.has(method):
		return _replies[method]
	return _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "no reply for %s" % method})


func _files(choice: Dictionary) -> ProjectFiles:
	var host := Node.new()
	add_child(host)
	auto_free(host)
	var files := ProjectFiles.new()
	files.setup(host)
	files.set_request_override(_canned)
	files.set_reload_override(func() -> void: _reloads += 1)
	files.set_start_override(func() -> Dictionary: return choice)
	files.set_alignment_override(func(alignments: Array) -> String:
		_picks += 1
		return String((alignments[alignments.size() - 1] as Dictionary).get("alignment_id", "")))
	_replies["project.new"] = _envelope("res", {"project_id": "p-2", "name": "Untitled", "path": null, "dirty": false})
	return files


func _methods() -> Array[String]:
	var found: Array[String] = []
	for entry in _sent:
		found.append(String(entry["method"]))
	return found


func _dialog() -> NewProjectDialog:
	var dialog := NewProjectDialog.new()
	dialog.requester = func(_method: String, _params: Dictionary) -> IpcEnvelope:
		return _envelope("res", {"results": []})
	add_child(dialog)
	auto_free(dialog)
	return dialog


# --- the dialog ----------------------------------------------------------------------------------------------

func test_each_start_asks_for_what_it_needs() -> void:
	assert_dict(NewProjectDialog.choice_of({"start": NewProjectDialog.START_BLANK, "crs": "EPSG:5514"})).is_equal(
		{"start": NewProjectDialog.START_BLANK, "crs": "EPSG:5514"})
	assert_bool(NewProjectDialog.choice_of({"start": NewProjectDialog.START_BLANK, "crs": ""}).has("error")).is_true()
	assert_dict(NewProjectDialog.choice_of({"start": NewProjectDialog.START_TEMPLATE, "template": "tram"})).is_equal(
		{"start": NewProjectDialog.START_TEMPLATE, "template": "tram"})
	assert_bool(NewProjectDialog.choice_of({"start": NewProjectDialog.START_TEMPLATE, "template": ""}).has("error")).is_true()
	assert_dict(NewProjectDialog.choice_of({"start": NewProjectDialog.START_COYPU, "path": "user://runs/a.coypu"})).is_equal(
		{"start": NewProjectDialog.START_COYPU, "path": "user://runs/a.coypu"})
	assert_bool(NewProjectDialog.choice_of({"start": NewProjectDialog.START_COYPU, "path": " "}).has("error")).is_true()
	assert_dict(NewProjectDialog.choice_of({"start": NewProjectDialog.START_LANDXML, "path": "user://a.xml", "crs": "EPSG:5514"})).is_equal(
		{"start": NewProjectDialog.START_LANDXML, "path": "user://a.xml", "crs": "EPSG:5514"})
	assert_bool(NewProjectDialog.choice_of({"start": NewProjectDialog.START_LANDXML, "path": "user://a.xml", "crs": ""}).has("error")).is_true()


func test_a_broken_template_is_listed_disabled_with_its_error_and_the_first_loadable_one_is_chosen() -> void:
	var dialog := _dialog()
	dialog.set_templates(_TEMPLATES)
	var choice := dialog.template_choice()
	assert_int(choice.item_count).is_equal(3)
	assert_bool(choice.is_item_disabled(1)).is_true()
	assert_str(choice.get_item_tooltip(1)).contains("broken.yaml:20:22")
	assert_str(choice.get_item_text(1)).contains("broken")
	assert_bool(choice.is_item_disabled(0)).is_false()
	assert_int(choice.selected).is_equal(0)
	dialog.select_start(NewProjectDialog.START_TEMPLATE)
	choice.select(2)
	assert_str(String(dialog.form()["template"])).is_equal("tram")
	choice.select(1)
	assert_str(String(dialog.form()["template"])).is_empty()


func test_no_loadable_template_disables_the_template_start() -> void:
	var dialog := _dialog()
	dialog.set_templates([_TEMPLATES[1]])
	assert_bool(dialog.start_button(NewProjectDialog.START_TEMPLATE).disabled).is_true()
	dialog.set_templates(_TEMPLATES)
	assert_bool(dialog.start_button(NewProjectDialog.START_TEMPLATE).disabled).is_false()


func test_the_rows_follow_the_start() -> void:
	var dialog := _dialog()
	dialog.set_templates(_TEMPLATES)
	dialog.show_dialog()
	dialog.select_start(NewProjectDialog.START_BLANK)
	assert_bool(dialog.crs_picker().is_visible_in_tree()).is_true()
	assert_bool(dialog.path_field().is_visible_in_tree()).is_false()
	assert_bool(dialog.template_choice().is_visible_in_tree()).is_false()
	dialog.select_start(NewProjectDialog.START_COYPU)
	assert_bool(dialog.crs_picker().is_visible_in_tree()).is_false()
	assert_bool(dialog.path_field().is_visible_in_tree()).is_true()
	dialog.select_start(NewProjectDialog.START_LANDXML)
	assert_bool(dialog.crs_picker().is_visible_in_tree()).is_true()
	assert_bool(dialog.path_field().is_visible_in_tree()).is_true()
	dialog.select_start(NewProjectDialog.START_TEMPLATE)
	assert_bool(dialog.template_choice().is_visible_in_tree()).is_true()
	dialog.dismiss()


## The capture showed the dialog as tall as the window, with its buttons below it: a wrapped label with no width. Each start's
## dialog keeps its rows' height and its buttons inside a 720 px window.
func test_each_start_fits_its_rows_and_keeps_its_buttons_on_a_720_px_window() -> void:
	var dialog := _dialog()
	dialog.set_templates(_TEMPLATES)
	dialog.show_dialog()
	for start: StringName in NewProjectDialog.STARTS:
		dialog.select_start(start)
		await get_tree().process_frame
		var height := dialog.size.y
		assert_int(height).append_failure_message("the %s dialog is %d px tall" % [start, height]).is_less(400)
		assert_float(dialog.get_ok_button().get_global_rect().end.y).append_failure_message(String(start)).is_less_equal(float(height))
	dialog.dismiss()


func test_create_without_a_file_says_what_is_missing_and_stays_open() -> void:
	var dialog := _dialog()
	var answers: Array[Dictionary] = []
	dialog.chosen.connect(func(choice: Dictionary) -> void: answers.append(choice))
	dialog.show_dialog()
	dialog.select_start(NewProjectDialog.START_COYPU)
	dialog.submit()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.error_text()).is_not_empty()
	assert_array(answers).is_empty()
	dialog.path_field().text = "user://runs/kralupy.coypu"
	dialog.submit()
	assert_bool(dialog.visible).is_false()
	assert_array(answers).is_equal([{"start": NewProjectDialog.START_COYPU, "path": "user://runs/kralupy.coypu"}])


func test_the_blank_start_defaults_to_the_krovak_crs_and_cancel_answers_empty() -> void:
	var dialog := _dialog()
	var answers: Array[Dictionary] = []
	dialog.chosen.connect(func(choice: Dictionary) -> void: answers.append(choice))
	dialog.show_dialog()
	assert_str(dialog.crs_picker().code()).is_equal(NewProjectDialog.DEFAULT_CRS)
	dialog.canceled.emit()
	assert_array(answers).is_equal([{}])


# --- the starts against a fake backend ------------------------------------------------------------------------

func test_the_dialog_lists_the_templates_from_the_backend() -> void:
	var host := Node.new()
	add_child(host)
	auto_free(host)
	var files := ProjectFiles.new()
	files.setup(host)
	files.set_request_override(_canned)
	_replies["template.list"] = _envelope("res", {"templates": _TEMPLATES})
	files.new_project()
	for frame in 4:
		await get_tree().process_frame
	assert_str(_methods()[0]).is_equal("template.list")
	assert_bool(files.new_project_dialog().visible).is_true()
	assert_int(files.new_project_dialog().template_choice().item_count).is_equal(3)
	files.new_project_dialog().dismiss()
	await get_tree().process_frame
	# The CRS field may look up its code's name (`crs.search`); a cancelled dialog sends nothing else.
	for method in _methods():
		assert_array(["template.list", "crs.search"]).contains([method])
	assert_bool(files.is_busy()).is_false()


func test_a_blank_start_sends_the_crs_and_opens_the_draw_tool_next() -> void:
	var files := _files({"start": NewProjectDialog.START_BLANK, "crs": "EPSG:5514"})
	await files.new_project()
	assert_array(_methods()).is_equal(["project.new"])
	assert_dict(_sent[0]["params"]).is_equal({"crs": "EPSG:5514"})
	assert_int(_reloads).is_equal(1)
	assert_dict(Session.take_pending_start()).is_equal({"kind": "draw"})


func test_a_template_start_sends_the_template_and_opens_the_draw_tool_next() -> void:
	var files := _files({"start": NewProjectDialog.START_TEMPLATE, "template": "tram"})
	await files.new_project()
	assert_dict(_sent[0]["params"]).is_equal({"template": "tram"})
	assert_dict(Session.take_pending_start()).is_equal({"kind": "draw"})


func test_a_coypu_start_imports_derives_and_edits_the_design_next() -> void:
	var files := _files({"start": NewProjectDialog.START_COYPU, "path": "user://runs/kralupy.coypu"})
	_replies["import.coypu"] = _envelope("res", {"alignments": [{"alignment_id": "a-1", "name": "Kralupy"}], "runs": []})
	_replies["design.derive"] = _envelope("res", {"stored": true, "design_id": "d-1", "report": {}})
	await files.new_project()
	assert_array(_methods()).is_equal(["project.new", "import.coypu", "design.derive"])
	assert_dict(_sent[0]["params"]).is_empty()
	assert_dict(_sent[1]["params"]).is_equal({"path": "user://runs/kralupy.coypu"})
	assert_dict(_sent[2]["params"]).is_equal({"alignment_id": "a-1"})
	assert_int(_picks).is_equal(0)
	assert_int(_reloads).is_equal(1)
	assert_dict(Session.take_pending_start()).is_equal({"kind": "edit", "design_id": "d-1"})
	assert_str(Session.take_pending_message()).is_empty()


func test_a_landxml_start_with_several_alignments_derives_the_one_the_user_picks() -> void:
	var files := _files({"start": NewProjectDialog.START_LANDXML, "path": "user://a.xml", "crs": "EPSG:5514"})
	_replies["import.landxml"] = _envelope("res", {"alignments": [
		{"alignment_id": "a-1", "name": "Track 1"}, {"alignment_id": "a-2", "name": "Track 2"}]})
	_replies["design.derive"] = _envelope("res", {"stored": true, "design_id": "d-2", "report": {}})
	await files.new_project()
	assert_dict(_sent[0]["params"]).is_empty()  # T-297: the file's own CRS is the project's
	assert_dict(_sent[1]["params"]).is_equal({"path": "user://a.xml"})
	assert_array(_methods()).is_equal(["project.new", "import.landxml", "design.derive"])
	assert_int(_picks).is_equal(1)
	assert_dict(_sent[2]["params"]).is_equal({"alignment_id": "a-2"})
	assert_dict(Session.take_pending_start()).is_equal({"kind": "edit", "design_id": "d-2"})


## T-297: a file that names no CRS is imported again in the one the user chose.
func test_a_landxml_file_without_a_crs_takes_the_chosen_one() -> void:
	var files := _files({"start": NewProjectDialog.START_LANDXML, "path": "user://a.xml", "crs": "EPSG:32633"})
	_replies["import.landxml"] = _envelope("err", {}, {"code": "E_CRS_REQUIRED", "message": "file carries no CRS; pass crs"})
	await files.new_project()
	assert_array(_methods()).is_equal(["project.new", "import.landxml", "import.landxml"])
	assert_dict(_sent[2]["params"]).is_equal({"path": "user://a.xml", "crs": "EPSG:32633"})


func test_the_keyed_warnings_of_an_imported_alignment_are_shown() -> void:
	var ref := {"key": "import.other_crs", "args": {"declared": "EPSG:5514", "used": "EPSG:32633"}, "message": "another CRS"}
	var text := ProjectFiles.import_warnings_text({"alignments": [{"warning_refs": [ref, {"key": "", "message": "plain"}]}]})
	assert_str(text).is_equal(Messages.ref_text(ref))


func test_a_refused_derivation_leaves_its_report_and_keeps_the_import() -> void:
	var files := _files({"start": NewProjectDialog.START_LANDXML, "path": "user://a.xml", "crs": "EPSG:5514"})
	_replies["import.landxml"] = _envelope("res", {"alignments": [{"alignment_id": "a-1", "name": "Track 1"}]})
	var sentence := "element 3 (a spiral of 0 m) cannot be expressed as a PI"
	_replies["design.derive"] = _envelope("res", {"stored": false, "report": {"unrepresented": [sentence], "element_report": []}})
	await files.new_project()
	assert_int(_reloads).is_equal(1)
	assert_dict(Session.take_pending_start()).is_empty()
	var pending := Session.take_pending_message()
	assert_str(pending).contains(sentence)
	assert_str(pending).is_equal(ProjectFiles.derivation_refusal({"unrepresented": [sentence]}))
	assert_bool(_methods().has("project.new")).is_true()


func test_a_failed_import_reloads_with_its_sentence_and_derives_nothing() -> void:
	var files := _files({"start": NewProjectDialog.START_COYPU, "path": "user://runs/broken.coypu"})
	_replies["import.coypu"] = _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "the archive has no alignment"})
	await files.new_project()
	assert_array(_methods()).is_equal(["project.new", "import.coypu"])
	assert_int(_reloads).is_equal(1)
	assert_str(Session.take_pending_message()).is_equal("the archive has no alignment")
	assert_dict(Session.take_pending_start()).is_empty()


func test_the_plain_start_is_the_project_new_of_before() -> void:
	var host := Node.new()
	add_child(host)
	auto_free(host)
	var files := ProjectFiles.new()
	files.setup(host)
	files.set_request_override(_canned)
	files.set_reload_override(func() -> void: _reloads += 1)
	_replies["project.new"] = _envelope("res", {"project_id": "p-2", "name": "Untitled", "path": null, "dirty": false})
	await files.start_project({"start": ProjectFiles.START_EMPTY})
	assert_array(_methods()).is_equal(["project.new"])
	assert_dict(_sent[0]["params"]).is_empty()
	assert_dict(Session.take_pending_start()).is_empty()

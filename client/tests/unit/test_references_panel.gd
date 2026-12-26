extends GdUnitTestSuite
## The References window, its dialogs, the store and the pack dialog against the fake backend (T-312).

var _fake: ReferenceFake
var _ui: ReferencesUi
var _shown: PackedStringArray = PackedStringArray()
var _was_state: Dictionary


func before_test() -> void:
	_was_state = Session.project_state()
	_fake = ReferenceFake.team_project()
	_shown = PackedStringArray()
	ReferencesPanel.show_file_seam = func(path: String) -> void: _shown.append(path)
	Session.set_project_state({"project_id": "p-1", "name": "Demo", "path": "/work/demo.coypub", "dirty": false})
	_ui = auto_free(ReferencesUi.new())
	add_child(_ui)
	for button: Button in [_ui.notice(), _ui.popover_button()]:
		_ui.add_child(button)  # the shell places them, and the windows
	for window in _ui.windows():
		_ui.add_child(window)
	_fake.serve(_ui.store())
	_take_list()


func after_test() -> void:
	ReferencesPanel.show_file_seam = Callable()
	Session.set_source_request_override(Callable())
	_was_state["project_id"] = ""
	Session.set_project_state(_was_state)


## Session has no project here, so the list is taken as the check brings it.
func _take_list() -> void:
	await _ui.store().check()


func _row_texts(row: int) -> Array[String]:
	var item := _ui.panel().tree().get_root().get_child(row)
	var texts: Array[String] = []
	for column in _ui.panel().tree().columns:
		texts.append(item.get_text(column))
	return texts


func test_the_table_shows_each_source_with_its_storage_size_state_revision_and_status() -> void:
	var tree := _ui.panel().tree()
	assert_int(tree.get_root().get_child_count()).is_equal(6)
	assert_array(_row_texts(0)).is_equal(["Terrain, survey of May", "Terrain", "Linked", "1.2 GB", "Up to date", "P02", "Shared"])
	assert_array(_row_texts(1)).is_equal(["Kerbs and track, base map", "Drawing", "Linked", "18.4 MB", "Changed on disk", "P05", "Work in progress"])
	assert_str(_row_texts(2)[ReferencesPanel.COLUMN_STATE]).is_equal("Folder not set")
	assert_str(_row_texts(3)[ReferencesPanel.COLUMN_STATE]).is_equal("File missing")
	# An embedded source and an online one have no state of a file to look after.
	assert_array(_row_texts(4)).is_equal(["Aerial photograph", "Imagery", "In the project", "212 MB", "", "", ""])
	assert_array(_row_texts(5)).is_equal(["Buildings", "Buildings", "Online", "", "", "", ""])
	assert_bool(tree.get_root().get_child(1).get_custom_color(ReferencesPanel.COLUMN_STATE) == ThemeText.colour(tree, ThemeText.WARNING)).is_true()
	assert_str(_ui.panel().summary_text()).is_equal("The project file has 226\u00a0MB. Embedded data: 212\u00a0MB. Linked files outside it: 5.2\u00a0GB.")


func test_the_window_begins_at_the_first_reference_that_asks_for_something() -> void:
	assert_str(_ui.panel().selected_id()).is_equal("s-2")
	assert_str(_ui.panel().advice_text()).contains("Reload takes the new content")
	assert_str(_ui.panel().place_text()).contains("demo_files/base_map.dxf")


func test_the_buttons_follow_the_state_and_say_why_one_cannot_act() -> void:
	var panel := _ui.panel()
	var open := {  # source -> the actions that can be pressed
		"s-1": [ReferencesPanel.EMBED, ReferencesPanel.LOCATE, ReferencesPanel.SHOW, ReferencesPanel.DETAILS],
		"s-2": [ReferencesPanel.RELOAD, ReferencesPanel.LOCATE, ReferencesPanel.SHOW, ReferencesPanel.DETAILS],
		"s-3": [ReferencesPanel.LOCATE, ReferencesPanel.DETAILS],
		"s-4": [ReferencesPanel.LOCATE, ReferencesPanel.DETAILS],
		"s-5": [ReferencesPanel.LINK, ReferencesPanel.DETAILS],
		"s-6": [ReferencesPanel.DETAILS],
	}
	for source_id: String in open:
		panel.select(source_id)
		for action in ReferencesPanel.ACTIONS:
			var button := panel.action_button(action)
			if not button.visible:
				continue
			assert_bool(button.disabled).append_failure_message("%s %s" % [source_id, action]).is_equal(not (open[source_id] as Array).has(action))
			assert_int(button.tooltip_text.split("\n").size()).append_failure_message("%s %s" % [source_id, action]).is_equal(2 if button.disabled else 1)
	panel.select("s-5")
	assert_bool(panel.action_button(ReferencesPanel.EMBED).visible).is_false()
	assert_bool(panel.action_button(ReferencesPanel.LINK).visible).is_true()


func test_a_scan_and_a_mesh_can_be_reloaded_although_their_file_is_unchanged() -> void:
	for kind: String in ["pointcloud", "reality_mesh", "terrain"]:
		var why := ReferencesPanel.refusal(ReferencesPanel.RELOAD, {"kind": kind, "storage": ReferenceText.LINKED, "state": "ok"})
		assert_str(why).append_failure_message(kind).is_equal("The file has not changed." if kind == "terrain" else "")


func test_a_reload_takes_the_file_and_leads_to_the_change_report() -> void:
	var asked: Array[String] = []
	_ui.changes_requested.connect(func(source_id: String) -> void: asked.append(source_id))
	_ui.panel().select("s-2")
	await _ui.panel().act(ReferencesPanel.RELOAD)
	assert_str(String(_fake.last("reference.reload")["source_id"])).is_equal("s-2")
	assert_str(String(_fake.last("reference.reload")["job_id"])).is_equal("job-fake")
	assert_array(asked).is_equal(["s-2"])
	assert_str(_row_texts(1)[ReferencesPanel.COLUMN_STATE]).is_equal("Up to date")
	assert_int(_ui.store().count_in([ReferenceText.CHANGED])).is_equal(0)


func test_a_reload_that_changed_nothing_opens_no_report() -> void:
	var asked: Array[String] = []
	_ui.changes_requested.connect(func(source_id: String) -> void: asked.append(source_id))
	_fake.answers["reference.reload"] = {"reference": _fake.held_reference("s-2"), "added": 0, "changed": 0, "unchanged": 4, "removed": 0,
		"warnings": ["One layer was skipped."], "warning_refs": []}
	_ui.panel().select("s-2")
	await _ui.panel().act(ReferencesPanel.RELOAD)
	assert_array(asked).is_empty()
	assert_str(_ui.panel().problem_text()).is_equal("One layer was skipped.")


func test_embed_and_a_refusal_in_the_users_words() -> void:
	var panel := _ui.panel()
	panel.select("s-1")
	_fake.answers["reference.set_storage"] = {"code": "E_BUSY", "message": "The file is open in another program."}
	await panel.act(ReferencesPanel.EMBED)
	assert_str(panel.problem_text()).is_equal("The file is open in another program.")
	await panel.act(ReferencesPanel.EMBED)
	assert_str(panel.problem_text()).is_empty()
	assert_dict(_fake.last("reference.set_storage")).is_equal({"source_id": "s-1", "storage": "embedded"})
	assert_str(_row_texts(0)[ReferencesPanel.COLUMN_STORAGE]).is_equal("In the project")


func test_link_writes_beside_the_project_or_to_a_folder_and_says_who_sees_it() -> void:
	var panel := _ui.panel()
	panel.select("s-5")
	await panel.act(ReferencesPanel.LINK)
	var dialog := panel.link_dialog()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.beside_choice().text).is_equal("Beside the project: demo_files")
	assert_str(dialog.who_text()).contains("“demo_files”")
	assert_str(dialog.folder()).is_empty()
	dialog.elsewhere_choice().button_pressed = true
	assert_bool(dialog.get_ok_button().disabled).is_true()
	dialog.path_field().text = "/shared/projectdata/imagery"
	dialog.path_field().text_changed.emit(dialog.path_field().text)
	assert_str(dialog.who_text()).contains("named folder “projectdata”")
	dialog.path_field().text = "/elsewhere"
	dialog.path_field().text_changed.emit(dialog.path_field().text)
	assert_str(dialog.who_text()).contains("Others have to show where the file is")
	dialog.get_ok_button().pressed.emit()
	await await_idle_frame()
	assert_dict(_fake.last("reference.set_storage")).is_equal({"source_id": "s-5", "storage": "linked", "folder": "/elsewhere"})


func test_link_needs_a_saved_project_and_offers_to_save() -> void:
	var saves: Array[int] = []
	_ui.panel().save_requested.connect(func() -> void: saves.append(1))
	Session.set_project_state({"project_id": "p-1", "name": "Demo", "path": null, "dirty": true})
	_ui.panel().select("s-5")
	await _ui.panel().act(ReferencesPanel.LINK)
	var dialog := _ui.panel().link_dialog()
	assert_bool(dialog.get_ok_button().disabled).is_true()
	assert_bool(dialog.save_button().visible).is_true()
	assert_str(dialog.who_text()).contains("has not been saved yet")
	dialog.save_button().pressed.emit()
	assert_array(saves).has_size(1)
	Session.set_project_state({"project_id": "p-1", "name": "Demo", "path": "/work/demo.coypub", "dirty": false})
	assert_bool(dialog.get_ok_button().disabled).is_false()
	assert_bool(dialog.save_button().visible).is_false()


func test_locate_takes_a_file_under_its_name_or_a_folder() -> void:
	var panel := _ui.panel()
	panel.select("s-4")
	await panel.locate_at("/new/place/renamed.ifc", false)
	assert_dict(_fake.last("reference.locate")).is_equal({"source_id": "s-4", "files": {"platform.ifc": "/new/place/renamed.ifc"}})
	assert_str(_row_texts(3)[ReferencesPanel.COLUMN_STATE]).is_equal("Up to date")
	# A source of several files is looked for in the folder of the file that was chosen.
	panel.select("s-1")
	await panel.locate_at("/new/terrain/terrain_north.tif", false)
	assert_dict(_fake.last("reference.locate")).is_equal({"source_id": "s-1", "folder": "/new/terrain"})
	await panel.locate_at("/new/terrain", true)
	assert_dict(_fake.last("reference.locate")).is_equal({"source_id": "s-1", "folder": "/new/terrain"})
	assert_str(panel.files_text()).is_equal("2 files: terrain_north.tif, terrain_south.tif")


func test_show_in_folder_opens_the_file_that_is_there_and_says_when_it_is_not() -> void:
	var folder := ProjectSettings.globalize_path("user://t312_show")
	DirAccess.make_dir_recursive_absolute(folder.path_join("demo_files"))
	var held := FileAccess.open(folder.path_join("demo_files/base_map.dxf"), FileAccess.WRITE)
	held.store_string("0")
	held.close()
	Session.set_project_state({"project_id": "p-1", "name": "Demo", "path": folder.path_join("demo.coypub"), "dirty": false})
	_ui.panel().select("s-2")
	await _ui.panel().act(ReferencesPanel.SHOW)
	assert_array(Array(_shown)).is_equal([folder.path_join("demo_files/base_map.dxf")])
	_ui.panel().select("s-1")
	await _ui.panel().act(ReferencesPanel.SHOW)
	assert_int(_shown.size()).is_equal(1)
	assert_str(_ui.panel().problem_text()).contains("not known here")


func test_the_details_are_edited_all_at_once() -> void:
	_ui.panel().select("s-1")
	await _ui.panel().act(ReferencesPanel.DETAILS)
	var form := _ui.panel().info_dialog()
	assert_str(form.line("code").text).is_equal("DMO-SUR-0001")
	assert_int(form.status_choice().selected).is_equal(ReferenceText.STATUSES.find("shared"))
	form.line("revision").text = " P03 "
	form.status_choice().select(ReferenceText.STATUSES.find("published"))
	form.note_field().text = "Heights checked."
	form.get_ok_button().pressed.emit()
	await await_idle_frame()
	assert_dict(_fake.last("reference.set_info")["info"]).is_equal({"code": "DMO-SUR-0001", "revision": "P03", "status": "published",
		"suitability": "S2", "discipline": "survey", "author": "Survey team", "note": "Heights checked."})
	assert_str(_row_texts(0)[ReferencesPanel.COLUMN_REVISION]).is_equal("P03")


func test_the_notice_counts_what_asks_for_something_and_opens_the_window_there() -> void:
	assert_bool(_ui.notice().visible).is_true()
	assert_str(_ui.notice().text).is_equal("3 references need attention")
	assert_str(_ui.notice().tooltip_text).contains("Platform building: File missing")
	_ui.notice().pressed.emit()
	assert_bool(_ui.panel().visible).is_true()
	assert_str(_ui.panel().selected_id()).is_equal("s-2")
	_ui.close()
	for held in _fake.references:
		held["state"] = "ok"
	await _ui.store().check()
	assert_bool(_ui.notice().visible).is_false()


func test_the_named_folders_are_set_forgotten_and_checked() -> void:
	var box: ReferenceRootsBox = auto_free(ReferenceRootsBox.new())
	add_child(box)
	box.bind(_ui.store())
	await box.refresh()
	assert_array(box.rows().map(func(row: Node) -> String: return String(row.name))).is_equal(["projectdata", "surveys"])
	assert_str((box.rows()[0].get_node("Folder") as LineEdit).text).is_equal("/shared/projectdata")
	assert_bool((box.rows()[1].get_node("Forget") as Button).disabled).is_true()
	box.new_name_field().text = "Data disk"
	box.add_named()
	assert_str(box.refusal_text()).contains("small letters")
	await box.set_folder("surveys", "/shared/surveys")
	assert_dict(_fake.last("reference.set_root")).is_equal({"name": "surveys", "folder": "/shared/surveys"})
	# The links that name the folder are looked at again.
	assert_array(_fake.methods().slice(-2)).is_equal(["reference.check", "reference.roots"])
	await box.set_folder("surveys", "")
	assert_that(_fake.last("reference.set_root")["folder"]).is_null()
	await await_idle_frame()  # the rows that were replaced are freed


func test_the_pack_dialog_writes_each_form_and_lists_what_is_missing() -> void:
	var dialog := _ui.pack_dialog()
	dialog.prepare()
	assert_str(dialog.path_field().text).is_equal("/work/demo_pack.zip")
	dialog.form_choice(PackDialog.SINGLE).button_pressed = true
	assert_str(dialog.path_field().text).is_equal("/work/demo_pack.coypub")
	dialog.form_choice(PackDialog.FOLDER).button_pressed = true
	assert_str(dialog.path_field().text).is_equal("/work/demo_pack")
	await dialog.run_pack()
	assert_dict(_fake.last("project.pack")).is_equal({"path": "/work/demo_pack", "form": "folder", "job_id": "job-fake"})
	assert_str(dialog.summary_text()).contains("Packed: demo_pack with 1 linked file, 1.5 GB.").contains("1 file is not in the pack")
	assert_array(Array(dialog.left_out_texts())).is_equal(["platform.ifc: It was not found."])
	dialog.path_field().text = "demo_pack"
	await dialog.run_pack()
	assert_str(dialog.error_text()).contains("full path")
	assert_int(_fake.methods().count("project.pack")).is_equal(1)
	dialog.form_choice(PackDialog.ZIP).button_pressed = true
	dialog.path_field().text = "/work/demo.rar"
	await dialog.run_pack()
	assert_str(dialog.error_text()).is_equal("The file name must end in .zip.")


func test_the_pack_dialog_asks_before_it_replaces_a_file() -> void:
	var dialog := _ui.pack_dialog()
	dialog.prepare()
	_fake.answers["project.pack"] = {"code": "E_BAD_PARAMS", "key": "reference.pack_exists", "message": "'demo_pack.zip' exists already", "args": {}}
	await dialog.run_pack()
	assert_bool(_fake.last("project.pack").has("overwrite")).is_false()
	assert_bool(dialog.replace_dialog().visible).is_true()
	assert_str(dialog.replace_dialog().dialog_text).contains("demo_pack.zip")
	assert_str(dialog.error_text()).is_empty()
	assert_str(dialog.summary_text()).is_empty()
	dialog.replace_dialog().confirmed.emit()
	await get_tree().process_frame
	assert_dict(_fake.last("project.pack")).is_equal({"path": "/work/demo_pack.zip", "form": "zip", "overwrite": true, "job_id": "job-fake"})
	assert_str(dialog.summary_text()).contains("Packed:")
	dialog.replace_dialog().hide()


func test_a_file_the_system_dialog_asked_about_is_not_asked_about_again() -> void:
	var dialog := _ui.pack_dialog()
	dialog.prepare()
	dialog._on_file_picked("/work/mine.zip")
	await dialog.run_pack()
	assert_bool(bool(_fake.last("project.pack").get("overwrite", false))).is_true()
	await dialog.run_pack()
	assert_bool(_fake.last("project.pack").has("overwrite")).is_false()
	dialog._on_file_picked("/work/mine")  # the dialog adds .zip, and nobody was asked about that file
	await dialog.run_pack()
	assert_str(String(_fake.last("project.pack")["path"])).is_equal("/work/mine.zip")
	assert_bool(_fake.last("project.pack").has("overwrite")).is_false()
	dialog._on_file_picked("/work/mine.zip")
	dialog.path_field().text = "/work/other.zip"
	await dialog.run_pack()
	assert_bool(_fake.last("project.pack").has("overwrite")).is_false()


func test_a_backend_without_references_leaves_the_window_empty() -> void:
	var fake := ReferenceFake.new()
	fake.answers["reference.check"] = {"code": "E_METHOD_NOT_FOUND", "message": "unknown method"}
	var ui: ReferencesUi = auto_free(ReferencesUi.new())
	add_child(ui)
	for button: Button in [ui.notice(), ui.popover_button()]:
		ui.add_child(button)
	for window in ui.windows():
		ui.add_child(window)
	fake.serve(ui.store())
	await ui.store().check()
	assert_bool(ui.store().is_known()).is_false()
	assert_bool(ui.notice().visible).is_false()
	assert_str(ui.panel().place_text()).contains("no sources yet")
	for action in ReferencesPanel.ACTIONS:
		assert_bool(ui.panel().action_button(action).disabled).is_true()

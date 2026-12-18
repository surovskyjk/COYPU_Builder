extends GdUnitTestSuite
## The review panel and its editor (T-230, contracts 4 to 7): the list with its filters, the topic's fields sent on commit and never
## per keystroke, Enter and Ctrl+Enter, unresolved components greyed, Show issue, Add topic from the view, Go to viewpoint with its
## comparison picture and Escape back, and the export dialog. The backend is a fake that keeps its topics as the real one does.

const TOPIC_A := "11111111-1111-4111-8111-111111111111"
const TOPIC_B := "22222222-2222-4222-8222-222222222222"
const MAST_A := "33333333-3333-4333-8333-333333333333"
const MAST_B := "44444444-4444-4444-8444-444444444444"
const GLOBAL_ID := "0Fq6xYk2n9ZBvE7r_oT3Ma"
const SHA := "cd34000000000000000000000000000000000000000000000000000000000000"

var _sent: Array[Dictionary] = []
var _topics := {}
var _snapshot := PackedByteArray()


func before_test() -> void:
	_sent.clear()
	_topics = {
		TOPIC_A: {"id": TOPIC_A, "title": "Mast clearance at the bridge", "topic_type": "Issue", "status": "Open", "priority": "High",
			"labels": ["gauge", "bridge"], "assignee": null, "due_date": null, "description": "", "author": "Reviewer One",
			"created": "2026-12-01T09:00:00Z", "modified": "2026-12-01T10:00:00Z", "modified_author": "Reviewer One",
			"components": [MAST_A], "unresolved_global_ids": [GLOBAL_ID], "related_issue": null, "comments": [],
			"viewpoints": [{"guid": "vp-1", "camera": {"kind": "perspective", "position": [1000.0, 2000.0, 250.0],
				"direction": [0.0, 1.0, -0.2], "up": [0.0, 0.0, 1.0], "field_of_view": 60.0, "view_to_world_scale": null},
				"selected": [MAST_A], "snapshot": SHA}]},
		TOPIC_B: {"id": TOPIC_B, "title": "Drainage under the platform", "topic_type": "Inspection", "status": "Closed",
			"priority": "Normal", "labels": ["drainage"], "assignee": "Site team", "due_date": "2027-03-31", "description": "",
			"author": "Reviewer Two", "created": "2026-11-20T08:00:00Z", "modified": "2026-11-20T08:30:00Z", "modified_author": "x",
			"components": [], "unresolved_global_ids": [], "related_issue": "issue-7", "comments": [
				{"guid": "c1", "author": "Reviewer Two", "date": "2026-11-20T08:30:00Z", "text": "Looks fine", "viewpoint": null}],
			"viewpoints": []},
	}
	var image := Image.create(320, 180, false, Image.FORMAT_RGB8)
	image.fill(Color(0.3, 0.5, 0.7))
	_snapshot = image.save_png_to_buffer()
	SnapshotUpload.use_seams(func(_viewport: Viewport) -> Image: return image, func() -> void: await get_tree().process_frame, _upload)


func after_test() -> void:
	SnapshotUpload.reset_seams()
	Session.selection().clear()


func _upload(_method: String, params: Dictionary, _blobs: Dictionary) -> IpcEnvelope:
	_sent.append({"method": "review.attach_snapshot", "params": params})
	await get_tree().process_frame
	return ChecksFakes.envelope("res", {"sha256": SHA})


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params})
	await get_tree().process_frame
	match method:
		"review.list":
			var list: Array = []
			for topic: Dictionary in _topics.values():
				var summary := topic.duplicate()
				summary["comments"] = (topic["comments"] as Array).size()
				summary["viewpoints"] = (topic["viewpoints"] as Array).size()
				list.append(summary)
			return ChecksFakes.envelope("res", {"topics": list})
		"review.get":
			if not _topics.has(params["id"]):
				return ChecksFakes.envelope("err", {}, {"code": "E_INVALID", "key": "review.unknown_topic", "args": {}})
			return ChecksFakes.envelope("res", (_topics[params["id"]] as Dictionary).duplicate(true))
		"review.update":
			var fields: Dictionary = params["fields"]
			for key: String in fields:
				_topics[params["id"]][key] = fields[key]
			return ChecksFakes.envelope("res", {"id": params["id"]})
		"review.comment":
			(_topics[params["id"]]["comments"] as Array).append({"guid": "c%d" % _sent.size(), "author": "me",
				"date": "2026-12-02T10:00:00Z", "text": params["text"], "viewpoint": "vp-2" if params.has("viewpoint") else null})
			return ChecksFakes.envelope("res", {"id": params["id"]})
		"review.create":
			_topics["55555555-5555-4555-8555-555555555555"] = {"id": "55555555-5555-4555-8555-555555555555", "title": params["title"],
				"status": "Open", "labels": [], "components": params.get("components", []), "unresolved_global_ids": [], "comments": [],
				"viewpoints": [], "modified": "2026-12-02T10:00:00Z"}
			return ChecksFakes.envelope("res", {"id": "55555555-5555-4555-8555-555555555555"})
		"review.snapshot":
			var reply := ChecksFakes.envelope("res", {})
			reply.blobs = {"png": _snapshot}
			return reply
	return ChecksFakes.envelope("res", {})


func _count(method: String) -> int:
	return _sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == method).size()


func _last(method: String) -> Dictionary:
	var found := _sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == method)
	return found[-1]["params"] if not found.is_empty() else {}


func _components(entity_id: String) -> Dictionary:
	match entity_id:
		MAST_A:
			return {"kind": SelectionState.KIND_OBJECT, "name": "Mast 1", "position": PackedFloat64Array([10.0, 0.0, -20.0])}
		MAST_B:
			return {"kind": SelectionState.KIND_OBJECT, "name": "Mast 2", "position": PackedFloat64Array([60.0, 0.0, -20.0])}
	return {}


func _editor() -> ReviewEditor:
	var editor := ReviewEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, null)
	editor.set_request_override(_fake)
	editor.set_component_source(_components)
	editor.show_panel(true)
	await get_tree().process_frame
	await editor.session().refresh()
	return editor


func _key(keycode: Key, ctrl := false) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = true
	event.ctrl_pressed = ctrl
	return event


func _row_of(panel: ReviewPanel, title: String) -> int:
	for index in panel.shown().size():
		if String(panel.shown()[index]["title"]) == title:
			return index
	return -1


# --- the list -------------------------------------------------------------------------------------------------------

func test_the_list_shows_each_topic_with_its_values_and_dates() -> void:
	var editor := await _editor()
	var panel := editor.panel()
	assert_int(panel.shown().size()).is_equal(2)
	var row := _row_of(panel, "Drainage under the platform")
	assert_str(panel.row_text(row, ReviewPanel.COL_TYPE)).is_equal("Inspection")
	assert_str(panel.row_text(row, ReviewPanel.COL_PRIORITY)).is_equal(ReviewPanel.value_title("Normal"))
	assert_str(panel.row_text(row, ReviewPanel.COL_COMMENTS)).is_equal(Fmt.count(1))
	assert_str(panel.row_text(row, ReviewPanel.COL_MODIFIED)).is_equal(Fmt.local_time("2026-11-20T08:30:00Z").left(10))
	assert_int(editor.group().topics_button().text.find(Fmt.count(1))).is_greater_equal(0)


func test_the_filters_narrow_the_list() -> void:
	var editor := await _editor()
	var panel := editor.panel()
	panel.set_filter("status", "Open")
	assert_int(panel.shown().size()).is_equal(1)
	panel.set_filter("status", "")
	panel.set_filter("label", "drainage")
	assert_str(String(panel.shown()[0]["id"])).is_equal(TOPIC_B)
	panel.set_filter("label", "")
	panel.set_filter("search", "MAST")
	assert_str(String(panel.shown()[0]["id"])).is_equal(TOPIC_A)
	panel.set_filter("search", "nothing like it")
	assert_int(panel.shown().size()).is_equal(0)


## Contract 7: Enter on a row opens its topic (the tree's `item_activated`).
func test_enter_on_a_row_opens_its_topic() -> void:
	var editor := await _editor()
	var panel := editor.panel()
	var row := _row_of(panel, "Drainage under the platform")
	panel.tree().grab_focus()
	panel.tree().deselect_all()
	panel.tree().get_root().get_child(row).select(0)
	panel.tree().set_selected(panel.tree().get_root().get_child(row), 0)
	panel.tree().item_activated.emit()
	for frame in 4:
		await get_tree().process_frame
	assert_str(editor.session().open_id()).is_equal(TOPIC_B)
	assert_str(panel.title_field().text).is_equal("Drainage under the platform")


# --- fields (mutant 4) ----------------------------------------------------------------------------------------------

## Mutant 4 (a field edit sent as one command per keystroke): typing a title sends nothing; Enter sends it once; leaving the field
## after that sends nothing more.
func test_a_field_edit_is_sent_on_commit_and_never_per_keystroke() -> void:
	var editor := await _editor()
	var panel := editor.panel()
	await editor.session().open_topic(TOPIC_A)
	var field := panel.title_field()
	field.grab_focus()
	field.text = ""
	for character in "Mast clearance, north side":
		field.insert_text_at_caret(character)
		field.text_changed.emit(field.text)
		await get_tree().process_frame
	assert_int(_count("review.update")).append_failure_message("a keystroke sent an update").is_equal(0)
	field.text_submitted.emit(field.text)
	for frame in 6:
		await get_tree().process_frame
	assert_int(_count("review.update")).is_equal(1)
	assert_dict(_last("review.update")["fields"]).is_equal({"title": "Mast clearance, north side"})
	field.release_focus()
	for frame in 6:
		await get_tree().process_frame
	assert_int(_count("review.update")).is_equal(1)
	assert_int(panel.updates_sent()).is_equal(1)


func test_each_field_commits_its_own_value() -> void:
	var editor := await _editor()
	var panel := editor.panel()
	await editor.session().open_topic(TOPIC_A)
	panel.labels_field().text = "gauge, bridge, , clearance, gauge"
	await panel.commit_field("labels")
	assert_dict(_last("review.update")["fields"]).is_equal({"labels": ["gauge", "bridge", "clearance"]})
	panel.assignee_field().text = "Track team"
	await panel.commit_field("assignee")
	assert_dict(_last("review.update")["fields"]).is_equal({"assignee": "Track team"})
	panel.assignee_field().text = "  "
	await panel.commit_field("assignee")
	assert_dict(_last("review.update")["fields"]).is_equal({"assignee": null})
	var status := panel.status_choice()
	for index in status.item_count:
		if String(status.get_item_metadata(index)) == "Resolved":
			status.select(index)
	await panel.commit_field("status")
	assert_dict(_last("review.update")["fields"]).is_equal({"status": "Resolved"})
	assert_int(_count("review.update")).is_equal(4)


func test_a_bad_due_date_or_an_empty_title_is_not_sent() -> void:
	var editor := await _editor()
	var panel := editor.panel()
	await editor.session().open_topic(TOPIC_A)
	panel.due_field().text = "31.3.2027"
	await panel.commit_field("due_date")
	panel.title_field().text = "  "
	await panel.commit_field("title")
	assert_int(_count("review.update")).is_equal(0)
	assert_str(panel.title_field().text).is_equal("Mast clearance at the bridge")
	panel.due_field().text = "2027-03-31"
	await panel.commit_field("due_date")
	assert_dict(_last("review.update")["fields"]).is_equal({"due_date": "2027-03-31"})


# --- components, issues, comments -----------------------------------------------------------------------------------

## F180: a GlobalId the project does not hold is shown as itself, greyed, with a tooltip; a resolved component is a button with its
## name, and a press selects it.
func test_an_unresolved_global_id_is_greyed_with_a_tooltip() -> void:
	var editor := await _editor()
	await editor.session().open_topic(TOPIC_A)
	var box := editor.panel().components_box()
	var buttons := box.get_children().filter(func(node: Node) -> bool: return node is Button)
	var labels := box.get_children().filter(func(node: Node) -> bool: return node is Label)
	assert_int(buttons.size()).is_equal(1)
	assert_str((buttons[0] as Button).text).is_equal("Mast 1")
	assert_int(labels.size()).is_equal(1)
	var label := labels[0] as Label
	assert_str(label.text).is_equal(GLOBAL_ID)
	assert_that(label.modulate).is_equal(ReviewPanel.UNRESOLVED_COLOUR)
	assert_str(label.tooltip_text).is_not_empty()
	(buttons[0] as Button).pressed.emit()
	assert_str(Session.selection().id()).is_equal(MAST_A)


func test_show_issue_is_offered_only_for_a_topic_made_from_an_issue() -> void:
	var editor := await _editor()
	var asked := []
	editor.panel().issue_requested.connect(func(issue_id: String) -> void: asked.append(issue_id))
	await editor.session().open_topic(TOPIC_A)
	assert_bool(editor.panel().show_issue_button().visible).is_false()
	await editor.session().open_topic(TOPIC_B)
	assert_bool(editor.panel().show_issue_button().visible).is_true()
	editor.panel().show_issue_button().pressed.emit()
	assert_array(asked).is_equal(["issue-7"])


## Contract 7: Ctrl+Enter in the comment field sends the comment; Enter alone does not.
func test_ctrl_enter_sends_the_comment_and_the_field_empties() -> void:
	var editor := await _editor()
	await editor.session().open_topic(TOPIC_A)
	var field := editor.panel().comment_field()
	field.grab_focus()
	field.text = "Move the mast\nby half a metre"
	get_viewport().push_input(_key(KEY_ENTER))
	for frame in 3:
		await get_tree().process_frame
	assert_int(_count("review.comment")).is_equal(0)
	field.text = "Move the mast\nby half a metre"
	get_viewport().push_input(_key(KEY_ENTER, true))
	for frame in 8:
		await get_tree().process_frame
	assert_int(_count("review.comment")).is_equal(1)
	assert_str(String(_last("review.comment")["text"])).is_equal("Move the mast\nby half a metre")
	assert_bool(_last("review.comment").has("viewpoint")).is_false()
	assert_str(field.text).is_empty()
	assert_int(editor.panel().comments_box().get_child_count()).is_greater(0)


func test_delete_sends_the_selected_rows() -> void:
	var editor := await _editor()
	var panel := editor.panel()
	panel.select_row(_row_of(panel, "Drainage under the platform"))
	panel.delete_button().pressed.emit()
	for frame in 4:
		await get_tree().process_frame
	assert_array(_last("review.delete")["ids"]).is_equal([TOPIC_B])


# --- Add topic --------------------------------------------------------------------------------------------------------

## Add topic takes the view: the camera, the picture (uploaded before the topic is created) and the components; one `review.create`.
func test_add_topic_sends_the_view_the_picture_and_the_components_in_one_create() -> void:
	var editor := await _editor()
	var manager := CameraManager.new()
	manager.follow_enabled = false
	add_child(manager)
	auto_free(manager)
	editor.set_camera_manager(manager)
	manager.camera_for(CameraManager.Mode.ORBIT).get_parent().update(0.0)
	assert_bool(await editor.take_view(PackedStringArray([MAST_A, MAST_B]))).is_true()
	var envelope := await editor.create_topic({"title": "Two masts", "topic_type": "Issue", "priority": "Normal", "labels": []})
	assert_str(envelope.type).is_equal("res")
	assert_int(_count("review.create")).is_equal(1)
	assert_int(_count("review.attach_snapshot")).is_equal(1)
	var params := _last("review.create")
	assert_array(params["components"]).is_equal([MAST_A, MAST_B])
	var viewpoint: Dictionary = params["viewpoint"]
	assert_str(String(viewpoint["snapshot"])).is_equal(SHA)
	assert_array(viewpoint["selected"]).is_equal([MAST_A, MAST_B])
	var expected := ReviewCamera.from_godot(manager.active_camera())
	assert_dict(viewpoint["camera"]).is_equal(ReviewCamera.to_wire(expected))
	assert_str(String(params["origin"])).is_equal("app")
	assert_str(editor.session().open_id()).is_equal("55555555-5555-4555-8555-555555555555")


func test_the_add_topic_dialog_takes_the_selection_and_needs_a_title() -> void:
	var editor := await _editor()
	var manager := CameraManager.new()
	add_child(manager)
	auto_free(manager)
	editor.set_camera_manager(manager)
	Session.selection().select(SelectionState.KIND_OBJECT, MAST_B)
	await editor.add_topic_from_view()
	var dialog := editor.add_dialog()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.get_ok_button().disabled).is_true()
	assert_bool(dialog.components_box().button_pressed).is_true()
	assert_array(Array(editor.taken_view()["components"])).is_equal([MAST_B])
	dialog.title_field().text = "Mast 2 too close"
	dialog.title_field().text_changed.emit(dialog.title_field().text)
	assert_bool(dialog.get_ok_button().disabled).is_false()
	dialog.due_field().text = "tomorrow"
	assert_bool(dialog.is_valid()).is_false()
	dialog.due_field().text = ""
	dialog.author_field().text = "Reviewer Three"
	dialog.hide()
	dialog.confirmed.emit()
	for frame in 10:
		await get_tree().process_frame
	var params := _last("review.create")
	assert_str(String(params["title"])).is_equal("Mast 2 too close")
	assert_str(String(params["author"])).is_equal("Reviewer Three")
	assert_array(params["components"]).is_equal([MAST_B])


# --- Go to viewpoint ------------------------------------------------------------------------------------------------

## Go to viewpoint shows the camera, selects its component and shows the topic's picture; Escape returns to the camera before.
func test_go_to_viewpoint_shows_the_picture_and_escape_returns_to_the_view_before() -> void:
	var editor := await _editor()
	var manager := CameraManager.new()
	manager.follow_enabled = false
	add_child(manager)
	auto_free(manager)
	editor.set_camera_manager(manager)
	var orbit := manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as CameraRig
	orbit.update(0.0)
	var before := ReviewCamera.from_godot(manager.active_camera())
	await editor.session().open_topic(TOPIC_A)
	assert_bool(await editor.go_to_viewpoint("vp-1")).is_true()
	orbit.update(0.0)
	var shown := ReviewCamera.from_godot(manager.active_camera())
	var wanted := ReviewCamera.from_wire(editor.session().viewpoint("vp-1")["camera"])
	assert_float(Vector3(shown["position"][0] - wanted["position"][0], shown["position"][1] - wanted["position"][1],
		shown["position"][2] - wanted["position"][2]).length()).is_less(1e-3)
	assert_bool(editor.compare_panel().visible).is_true()
	assert_bool(editor.is_comparing()).is_true()
	assert_str(Session.selection().id()).is_equal(MAST_A)
	get_viewport().push_input(_key(KEY_ESCAPE))
	await get_tree().process_frame
	orbit.update(0.0)
	assert_bool(editor.compare_panel().visible).is_false()
	assert_bool(editor.is_comparing()).is_false()
	var back := ReviewCamera.from_godot(manager.active_camera())
	assert_float(Vector3(back["position"][0] - before["position"][0], back["position"][1] - before["position"][1],
		back["position"][2] - before["position"][2]).length()).is_less(1e-3)


# --- import and export ------------------------------------------------------------------------------------------------

func test_the_import_summary_names_every_count() -> void:
	var text := ReviewEditor.import_summary({"topics_added": 2, "topics_updated": 1, "topics_unchanged": 0, "comments_added": 3,
		"viewpoints_added": 2, "unresolved_components": 4, "snapshots_dropped": 1})
	for count: int in [2, 1, 3, 4]:
		assert_int(text.find(Fmt.count(count))).is_greater_equal(0)
	assert_str(ReviewEditor.import_summary({})).is_not_empty()


func test_the_export_dialog_offers_the_selection_and_needs_a_bcf_path() -> void:
	var editor := await _editor()
	var dialog := editor.export_dialog()
	var asked := []
	dialog.export_confirmed.connect(func(path: String, selected: bool, issues: bool, overwrite: bool) -> void:
		asked.append([path, selected, issues, overwrite]))
	dialog.open_for(0, 2)
	assert_bool(dialog.scope_choice().is_item_disabled(1)).is_true()
	assert_bool(dialog.get_ok_button().disabled).is_true()
	dialog.path_field().text = "/projects/review.txt"
	dialog.path_field().text_changed.emit(dialog.path_field().text)
	assert_bool(dialog.get_ok_button().disabled).is_true()
	var path := ProjectSettings.globalize_path("user://").path_join("t230_review_%d.bcf" % Time.get_ticks_usec())
	dialog.path_field().text = path
	dialog.path_field().text_changed.emit(path)
	assert_bool(dialog.get_ok_button().disabled).is_false()
	dialog.issues_box().button_pressed = true
	dialog.hide()
	dialog.confirmed.emit()
	assert_array(asked).is_equal([[path, false, true, false]])
	dialog.hide()


func test_a_file_that_exists_is_replaced_only_after_a_confirmation() -> void:
	var editor := await _editor()
	var dialog := editor.export_dialog()
	var asked := []
	dialog.export_confirmed.connect(func(path: String, _selected: bool, _issues: bool, overwrite: bool) -> void:
		asked.append([path, overwrite]))
	var path := ProjectSettings.globalize_path("user://").path_join("t230_exists_%d.bcf" % Time.get_ticks_usec())
	FileAccess.open(path, FileAccess.WRITE).store_string("x")
	dialog.open_for(1, 2)
	dialog.path_field().text = path
	dialog.hide()
	dialog.confirmed.emit()
	assert_array(asked).is_empty()
	assert_bool(dialog.replace_dialog().visible).is_true()
	dialog.replace_dialog().hide()
	dialog.replace_dialog().confirmed.emit()
	assert_array(asked).is_equal([[path, true]])
	DirAccess.remove_absolute(path)


func test_the_group_shows_the_export_progress_and_its_compact_labels() -> void:
	var group := ReviewGroup.new()
	add_child(group)
	auto_free(group)
	var wide := group.import_button().text
	group.set_compact(true)
	assert_str(group.import_button().text).is_not_equal(wide)
	group.set_export_state(true, Vector2i(2, 5))
	assert_int(group.export_button().text.find(Fmt.count(2))).is_greater_equal(0)
	group.set_export_state(false, Vector2i(0, -1))
	assert_int(group.export_button().text.find(Fmt.count(2))).is_less(0)
	for button: Button in [group.add_button(), group.topics_button(), group.import_button(), group.export_button()]:
		assert_int(button.focus_mode).is_equal(Control.FOCUS_NONE)


# --- the ribbon (contract 1, F187) ------------------------------------------------------------------------------------

## The Topics group is on the Review tab, between Checks and Measure, and nothing goes on Home (F187); with it, every tab fits both presets
## at 1280 and 1920 px: Engineering within 24 px of the window, Sandbox inside it. The widths are printed for the report.
func test_the_topics_group_is_on_review_and_every_tab_fits_at_1280_and_1920_px() -> void:
	var window_size := get_window().size
	for window_px: float in [1280.0, 1920.0]:
		get_window().size = Vector2i(int(window_px), 720)
		var host := Control.new()
		host.set_anchors_preset(Control.PRESET_TOP_LEFT)
		host.size = Vector2(window_px, 720.0)
		add_child(host)
		var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
		host.add_child(shell)
		await get_tree().process_frame
		var ribbon := shell.ribbon()
		var group := ReviewGroup.new()
		group.set_open_count(1234)
		ribbon.add_group(Ribbon.REVIEW_TOPICS_GROUP, Ribbon.TAB_REVIEW, group)
		assert_array(ribbon.groups_of(Ribbon.TAB_REVIEW)).is_equal([Ribbon.CHECKS_GROUP, Ribbon.REVIEW_TOPICS_GROUP, Ribbon.MEASURE_GROUP])
		assert_array(ribbon.groups_of(Ribbon.TAB_HOME)).not_contains([Ribbon.REVIEW_TOPICS_GROUP])
		for preset: StringName in [&"engineering", &"sandbox"]:
			shell.apply_preset(preset)
			await get_tree().process_frame
			assert_bool(group.is_compact()).is_equal(preset == &"sandbox")
			var limit := window_px - 24.0 if preset == &"engineering" else window_px
			for tab: StringName in ribbon.tab_ids():
				ribbon.set_active_tab(tab)
				await get_tree().process_frame
				await get_tree().process_frame
				var width := ribbon.get_combined_minimum_size().x
				print("T-230 ribbon tab %s in %s at %d px: %.1f px (limit %.1f)" % [tab, preset, int(window_px), width, limit])
				assert_float(width).append_failure_message("the %s tab in %s at %d px" % [tab, preset, int(window_px)]).is_less_equal(limit)
			ribbon.set_active_tab(Ribbon.TAB_REVIEW)
			await get_tree().process_frame
			assert_bool(group.is_visible_in_tree()).is_true()
		host.queue_free()
		await get_tree().process_frame
	get_window().size = window_size


## The panel docks under the Inspector in the docked style and is a card left of the Inspector's in the floating one; shown, it takes
## the keys, and Escape returns them to the control that had them.
func test_the_panel_docks_under_the_inspector_or_floats_beside_it_and_escape_returns_the_focus() -> void:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	var before := Button.new()
	host.add_child(before)
	var editor := ReviewEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, shell)
	editor.set_request_override(_fake)
	shell.apply_preset(&"engineering")
	before.grab_focus()
	editor.show_panel(true)
	for frame in 4:
		await get_tree().process_frame
	var inspector := shell.panel(UiShell.PANEL_INSPECTOR)
	var dock := editor.dock()
	assert_object(dock.get_parent()).is_same(inspector.get_parent())
	assert_bool(dock.is_visible_in_tree()).is_true()
	assert_float(inspector.anchor_bottom).is_equal_approx(ReviewEditor.DOCK_SPLIT, 1e-6)
	assert_float(dock.get_global_rect().position.y).is_greater_equal(inspector.get_global_rect().end.y - 1.0)
	assert_bool(dock.is_ancestor_of(get_viewport().gui_get_focus_owner())).is_true()
	assert_array(shell.focus_regions().names()).contains([ReviewEditor.REGION])
	get_viewport().push_input(_key(KEY_ESCAPE))
	await get_tree().process_frame
	assert_object(get_viewport().gui_get_focus_owner()).is_same(before)
	shell.apply_preset(&"sandbox")
	for frame in 4:
		await get_tree().process_frame
	assert_float(dock.get_global_rect().end.x).is_less_equal(inspector.get_global_rect().position.x)
	assert_bool(dock.get_global_rect().intersects(inspector.get_global_rect())).is_false()
	editor.show_panel(false)
	await get_tree().process_frame
	assert_bool(dock.visible).is_false()
	shell.apply_preset(&"engineering")
	await get_tree().process_frame
	assert_float(inspector.anchor_bottom).is_equal_approx(1.0, 1e-6)


# --- the capture scenarios (acceptance criterion 6) -----------------------------------------------------------------

func test_the_review_capture_scenarios_parse_at_both_sizes() -> void:
	var sizes := {"review_topics": Vector2i(1280, 800), "review_topics_1600": Vector2i(1600, 900)}
	for name: String in sizes:
		var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/%s.json" % name))
		assert_array(Array(scenario.errors())).append_failure_message(name).is_empty()
		assert_bool(scenario.has_review_topics()).is_true()
		assert_that(scenario.resolution).is_equal(sizes[name])
		assert_array(scenario.review_topics["presets"]).is_equal(["engineering", "sandbox"])
	var bad := Scenario.parse(JSON.stringify({"project": "p.coypu", "shots": [], "review_topics": {"presets": ["dark"], "distance_m": -1,
		"zoom": 2}}))
	assert_int(bad.errors().size()).is_greater_equal(3)


func _widest(node: Node, depth := 0) -> String:
	var lines := ""
	for child: Node in node.get_children():
		var control := child as Control
		if control != null and control.visible:
			lines += "%s%s %.0f\n" % ["  ".repeat(depth), control.name, control.get_combined_minimum_size().x]
			if depth < 3:
				lines += _widest(control, depth + 1)
	return lines


## The panel with a topic open fits the docked panel's 320 px (its body is about 296 px): nothing in it is wider.
func test_the_open_topic_fits_the_docked_panel() -> void:
	var editor := await _editor()
	await editor.session().open_topic(TOPIC_A)
	await editor.add_comment("A comment long enough to wrap in a narrow panel, as a review comment often is.", true)
	await get_tree().process_frame
	var panel := editor.panel()
	var thumbs := panel.viewpoints_box().get_children()
	assert_object(ReviewPanel.thumbnail_of(thumbs[0] as Button)).is_not_null()
	assert_float(panel.get_combined_minimum_size().x).append_failure_message(_widest(panel)).is_less_equal(296.0)
	for frame in 2:
		await get_tree().process_frame

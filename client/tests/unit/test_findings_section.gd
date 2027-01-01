extends GdUnitTestSuite
## The findings under the properties (T-350) and the shape of a property's row.


func _issue(id: String, design: String, s: float, accepted := false) -> Dictionary:
	return {"id": id, "check": "cant.max", "key": "checks.unknown_to_the_client", "message": "Cant %s" % id, "args": {}, "severity": "warning",
		"objects": [design], "s_from": s, "s_to": s, "value": 160.0, "limit": 150.0, "unit": "mm", "accepted": accepted}


func _section(issues: Array) -> Array:
	var checks: ChecksSession = auto_free(ChecksSession.new())
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope: return null)
	add_child(checks)
	checks.apply_issues({"revision": 1, "stale": false, "issues": issues, "not_checked": [], "packs": []})
	var section: FindingsSection = auto_free(FindingsSection.new())
	add_child(section)
	section.setup(checks)
	return [section, checks]


func test_the_selected_objects_issues_come_first_and_the_accepted_ones_stay_out() -> void:
	var list := [_issue("a", "one", 10.0), _issue("b", "two", 20.0), _issue("c", "one", 30.0, true), _issue("d", "two", 40.0)]
	var ids := FindingsSection.ordered(list, "two").map(func(item: Dictionary) -> String: return item["id"])
	assert_array(ids).is_equal(["b", "d", "a"])


func test_three_issues_are_shown_and_the_link_counts_them_all() -> void:
	var made := _section([_issue("a", "one", 1000.0), _issue("b", "one", 2000.0), _issue("c", "one", 3000.0), _issue("d", "one", 4000.0)])
	var section: FindingsSection = made[0]
	assert_array(Array(section.sentences())).is_equal(["Cant a: 160 mm, limit 150 mm", "Cant b: 160 mm, limit 150 mm", "Cant c: 160 mm, limit 150 mm"])
	assert_str(section.links()[0].text).is_equal("km 1.000")
	assert_str(section.all_link().text).is_equal("All issues (4)")
	assert_str(section.note_text()).is_empty()


func test_a_link_goes_to_its_issue_and_the_last_one_asks_for_the_list() -> void:
	var made := _section([_issue("a", "one", 1000.0)])
	var section: FindingsSection = made[0]
	var gone: Array = []
	(made[1] as ChecksSession).go_requested.connect(func(item: Dictionary) -> void: gone.append(item["id"]))
	section.links()[0].pressed.emit()
	assert_array(gone).is_equal(["a"])
	var asked := [0]
	section.all_requested.connect(func() -> void: asked[0] += 1)
	section.all_link().pressed.emit()
	assert_int(asked[0]).is_equal(1)


func test_with_nothing_to_show_it_says_why() -> void:
	var section: FindingsSection = _section([])[0]
	assert_str(section.note_text()).is_equal("No rules are chosen, so nothing is checked.")
	assert_array(section.links()).is_empty()


func test_an_old_result_is_grey_and_offers_the_checks_again() -> void:
	var made := _section([_issue("a", "d", 10.0)])
	var section: FindingsSection = made[0]
	var checks: ChecksSession = made[1]
	var again := section.find_child("Again", true, false) as Button
	assert_bool(again.is_visible_in_tree()).is_false()
	checks.apply_reply("entity.set_status", {"revision": 8})
	await get_tree().process_frame
	assert_str(section.note_text()).is_equal("The model has changed since the last check.")
	assert_str((section.find_child("Sentence", true, false) as Label).theme_type_variation).is_equal("MutedLabel")


func test_a_caption_gives_its_unit_to_the_units_column() -> void:
	var row: HBoxContainer = auto_free(HBoxContainer.new())
	var label := Label.new()
	label.text = "Offset [m]"
	row.add_child(label)
	var field := NumberField.new()
	field.set_value(1.7)
	row.add_child(field)
	PropertyRow.dress(row, label, field, {"symbol": "b"})
	assert_str(label.text).is_equal("Offset")
	assert_str((row.get_node("Unit") as Label).text).is_equal("m")
	assert_str((row.get_child(1) as Label).text).is_equal("b")
	assert_int(field.alignment).is_equal(HORIZONTAL_ALIGNMENT_RIGHT)


func test_only_one_number_or_one_chainage_stands_at_the_right() -> void:
	for text: String in ["18184.97", "−0.5", "km 15,669", "1 700"]:
		assert_bool(PropertyRow.is_quantity(text)).append_failure_message(text).is_true()
	for text: String in ["km 0.000 – km 18.185", "Track 1", "", "2 alignments"]:
		assert_bool(PropertyRow.is_quantity(text)).append_failure_message(text).is_false()


func test_the_title_says_the_kind_once_and_a_firm_one_stays() -> void:
	assert_str(InspectorPanel.titled("Platform", "Platform 2")).is_equal("Platform 2")
	assert_str(InspectorPanel.titled("Bridge", "New bridge")).is_equal("Bridge New bridge")
	assert_str(InspectorPanel.titled("Cable", "")).is_equal("Cable")
	var panel: InspectorPanel = auto_free(InspectorPanel.new())
	add_child(panel)
	panel.set_subject_title("Platform 2", true)
	panel.set_subject_title("Platform 2 section")
	assert_str(panel.title()).is_equal("Platform 2")


func test_the_ifc_section_reads_again_what_changed_while_it_was_folded_away() -> void:
	var asked := [0]
	var holder: VBoxContainer = auto_free(VBoxContainer.new())
	add_child(holder)
	var section := IfcSection.new()
	section.requester = func(method: String, _params: Dictionary) -> IpcEnvelope:
		if method != "ifc.classes":
			asked[0] += 1
		var envelope := IpcEnvelope.new()
		envelope.type = "res"
		envelope.result = {"entries": [], "classes": []}
		return envelope
	holder.add_child(section)
	section.show_entities(PackedStringArray(["a"]))
	await get_tree().process_frame
	var before: int = asked[0]
	holder.visible = false
	Backend.document_changed.emit({})
	await get_tree().process_frame
	assert_int(asked[0]).is_equal(before)
	holder.visible = true
	await get_tree().process_frame
	assert_int(asked[0]).is_equal(before + 1)

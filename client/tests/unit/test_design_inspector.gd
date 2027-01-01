extends GdUnitTestSuite
## The Inspector's numeric fields of a design (T-174, contract item 6): each field sends the edit its name says, with the values the
## backend already holds for the rest; a refusal shows its sentence under the field and puts the old value back.

var _sent: Array = []
var _refusal := ""


## gdUnit4 runs every test of a file on one instance: the state of the test before is cleared here.
func before_test() -> void:
	_sent.clear()
	_refusal = ""


func _session() -> DesignSession:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = {
		"revision": 3,
		"status": "existing",
		"keep_chainage_default": true,
		"pis": [
			{"e": 0.0, "n": 0.0, "radius": null, "entry": null, "exit": null, "locks": []},
			{"e": 100.0, "n": 50.0, "radius": 400.0, "entry": {"kind": "clothoid", "length": 60.0}, "exit": {"kind": "none", "length": 0.0}, "locks": []},
			{"e": 300.0, "n": 50.0, "radius": null, "entry": null, "exit": null, "locks": []},
		],
		"vpis": [{"station": 0.0, "height": 10.0, "radius": null, "kind": "circular"}],
		"cant": [{"pi_index": 1, "cant_mm": 80.0, "ramp_in": null, "ramp_out": {"length": 30.0, "shape": "linear"}}],
		"pi_info": [],
		"vpi_info": [],
		"issues": [],
	}
	envelope.blobs = {"pi_position": PackedVector3Array([Vector3.ZERO, Vector3(100, 0, -50), Vector3(300, 0, -50)])}
	var session := DesignSession.new("d1")
	session.apply(envelope)
	return session


func _edit_result(edit: Dictionary) -> IpcEnvelope:
	_sent.append(edit)
	var envelope := IpcEnvelope.new()
	envelope.error = {}
	if _refusal.is_empty():
		envelope.type = "res"
		envelope.result = {"revision": 4}
	else:
		envelope.type = "err"
		envelope.error = {"code": "E_BAD_PARAMS", "message": _refusal}
	return envelope


func _commit(edit: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	return _edit_result(edit)


func _section(session: DesignSession) -> DesignInspectorSection:
	var section := DesignInspectorSection.new()
	add_child(section)
	auto_free(section)
	section.bind(Callable(self, "_commit"))
	section.show_pi(session, 1)
	return section


func test_moving_e_sends_move_pi_with_the_stored_n() -> void:
	var edit := DesignInspectorSection.number_edit(&"pi", 1, "e", 120.5, _session())
	assert_str(String(edit["kind"])).is_equal("move_pi")
	assert_int(int(edit["index"])).is_equal(1)
	assert_float(float(edit["e"])).is_equal(120.5)
	assert_float(float(edit["n"])).is_equal(50.0)


func test_a_blank_radius_sends_set_radius_with_null() -> void:
	var edit := DesignInspectorSection.number_edit(&"pi", 1, "radius", null, _session())
	assert_str(String(edit["kind"])).is_equal("set_radius")
	assert_object(edit["radius"]).is_null()


func test_an_entry_length_keeps_the_entry_kind() -> void:
	var edit := DesignInspectorSection.number_edit(&"pi", 1, "entry_length", 75.0, _session())
	assert_str(String(edit["kind"])).is_equal("set_transition")
	assert_str(String(edit["entry"]["kind"])).is_equal("clothoid")
	assert_float(float(edit["entry"]["length"])).is_equal(75.0)


func test_a_transition_kind_keeps_its_length() -> void:
	var edit := DesignInspectorSection.choice_edit("entry_kind", "bloss", 1, _session())
	assert_str(String(edit["entry"]["kind"])).is_equal("bloss")
	assert_float(float(edit["entry"]["length"])).is_equal(60.0)


func test_the_cant_sends_the_ramps_the_backend_holds() -> void:
	var edit := DesignInspectorSection.number_edit(&"pi", 1, "cant", 90.0, _session())
	assert_str(String(edit["kind"])).is_equal("set_cant")
	assert_float(float(edit["cant_mm"])).is_equal(90.0)
	assert_object(edit["ramp_in"]).is_null()
	assert_str(String(edit["ramp_out"]["shape"])).is_equal("linear")


func test_a_ramp_shape_that_follows_the_transition_sends_no_shape() -> void:
	var edit := DesignInspectorSection.choice_edit("ramp_out_shape", "", 1, _session())
	assert_object(edit["ramp_out"]["shape"]).is_null()
	assert_float(float(edit["ramp_out"]["length"])).is_equal(30.0)


func test_a_vpi_field_sends_its_own_edit() -> void:
	var edit := DesignInspectorSection.number_edit(&"vpi", 0, "height", 12.5, _session())
	assert_str(String(edit["kind"])).is_equal("move_vpi")
	assert_float(float(edit["height"])).is_equal(12.5)
	assert_float(float(edit["station"])).is_equal(0.0)


func test_typing_and_pressing_enter_sends_one_edit_and_an_unchanged_value_sends_none() -> void:
	_sent.clear()
	_refusal = ""
	var section := _section(_session())
	var field := section.field("e")
	field.text = "130"
	field.text_changed.emit("130")
	field.text_submitted.emit("130")
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(_sent.size()).is_equal(1)
	assert_float(float(_sent[0]["e"])).is_equal(130.0)
	field.text = "100"
	field.text_changed.emit("100")
	field.focus_exited.emit()
	await get_tree().process_frame
	assert_int(_sent.size()).is_equal(1)


func test_a_refusal_shows_its_sentence_under_the_field_and_keeps_the_old_value() -> void:
	_sent.clear()
	_refusal = "the curves at PI 1 and PI 2 overlap by 23.4 m"
	var section := _section(_session())
	assert_array(SignedLabels.without_words(section)).is_empty()
	var field := section.field("e")
	field.text = "400"
	field.text_changed.emit("400")
	field.text_submitted.emit("400")
	await get_tree().create_timer(0.05).timeout
	assert_str(section.error_text("e")).is_equal("the curves at PI 1 and PI 2 overlap by 23.4 m")
	assert_float(field.value()).is_equal(100.0)
	assert_str(field.text).is_equal("100.000")
	_refusal = ""


func test_the_end_pi_cannot_be_deleted_and_its_tooltip_says_why() -> void:
	var session := _session()
	var section := DesignInspectorSection.new()
	add_child(section)
	auto_free(section)
	section.bind(Callable(self, "_commit"))
	section.show_pi(session, 0)
	assert_bool(section.delete_button().disabled).is_true()
	assert_bool(section.delete_button().tooltip_text.is_empty()).is_false()
	section.show_pi(session, 1)
	assert_bool(section.delete_button().disabled).is_false()


## The section is no wider than its caption column and a field, so it fits the Inspector of either preset: a long caption wraps, a long
## choice is clipped, and the Keep the downstream chainage box wraps (T-174 round 3; it held the Inspector 350 px wide before).
func test_the_section_fits_the_narrowest_inspector() -> void:
	var section := _section(_session())
	await get_tree().process_frame
	assert_bool((section.find_child("Row_ramp_in_shape", true, false) as Control) != null).is_true()
	assert_float(section.get_combined_minimum_size().x).append_failure_message(
		"the section is %.1f px wide" % section.get_combined_minimum_size().x).is_less_equal(DesignInspectorSection.MAX_WIDTH_PX)


## T-199 item 3: a translated choice wider than its field stacks its row (the caption above, the picker at full width); the shipped
## choices keep the row beside its caption.
func test_a_choice_wider_than_its_field_stacks_its_row() -> void:
	var section := _section(_session())
	await get_tree().process_frame
	section._add_choice("probe_wide", "Probe", "none", ["cubic_parabola"], "kind")
	section._add_choice("probe_short", "Probe", "none", ["none"], "kind")
	assert_bool(section.find_child("Row_probe_wide", true, false) is VBoxContainer).append_failure_message("the wide row did not stack").is_true()
	assert_bool(section.find_child("Row_probe_short", true, false) is HBoxContainer).is_true()


## T-199 item 3, measured in en: every choice row of the section holds its longest item within its field, or stacks.
func test_every_choice_row_fits_its_field_or_stacks() -> void:
	var section := _section(_session())
	await get_tree().process_frame
	for key in ["ramp_in_shape", "ramp_out_shape"]:
		var row := section.find_child("Row_" + key, true, false) as BoxContainer
		assert_object(row).is_not_null()
		var picker := row.find_child("Choice", false, false) as OptionButton
		var widest := 0.0
		for i in picker.item_count:
			widest = maxf(widest, picker.get_theme_font(&"font").get_string_size(picker.get_item_text(i), HORIZONTAL_ALIGNMENT_LEFT, -1, picker.get_theme_font_size(&"font_size")).x)
		var room := picker.size.x if row is VBoxContainer else DesignInspectorSection.FIELD_WIDTH_PX - DesignInspectorSection.CHOICE_ARROW_PX
		assert_float(widest).append_failure_message("%s: %s is %.1f px in a %.1f px field" % [key, picker.get_item_text(0), widest, room]).is_less_equal(room + 0.5 if row is VBoxContainer else room)


func _type(text: String) -> void:
	for character in text:
		var event := InputEventKey.new()
		event.unicode = character.unicode_at(0)
		event.pressed = true
		get_viewport().push_input(event)
		await get_tree().process_frame


func _press(code: Key) -> void:
	for pressed: bool in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.physical_keycode = code
		event.pressed = pressed
		get_viewport().push_input(event)
	await get_tree().process_frame


## A change of the design that arrives while a number is typed (F611): the typing goes on, in the same field, and is sent once.
func test_a_change_of_the_design_does_not_take_away_what_is_typed() -> void:
	var session := _session()
	var section := _section(session)
	section.field("radius").grab_focus()
	section.field("radius").edit()
	section.field("radius").select_all()
	section.refresh(session)  # before the first key: the marked text is still replaced
	await _type("3")
	section.refresh(session)
	await _type("5")
	section.show_pi(session, 1)
	await _type("0")
	assert_str(section.field("radius").text).is_equal("350")
	assert_array(_sent).is_empty()
	await _press(KEY_ENTER)
	await get_tree().process_frame
	assert_int(_sent.size()).is_equal(1)
	assert_float(float(_sent[0]["radius"])).is_equal(350.0)


## The reply to one value does not throw the user out of the next field, which shows the backend's newest value until something is typed.
func test_the_reply_to_one_field_leaves_the_next_one_in_use() -> void:
	var session := _session()
	var section := _section(session)
	section.field("entry_length").grab_focus()
	section.field("entry_length").edit()
	session.pi(1)["entry"]["length"] = 45.0
	section.refresh(session)
	var field := section.field("entry_length")
	assert_bool(field.is_editing()).is_true()
	assert_str(field.text).is_equal(Fmt.number(45.0, 3))
	assert_array(_sent).is_empty()


## Another bend, and a number that was confirmed, start afresh: nothing typed moves to another element.
func test_what_is_typed_stays_with_its_own_bend() -> void:
	var session := _session()
	var section := _section(session)
	section.field("e").grab_focus()
	section.field("e").edit()
	section.field("e").select_all()
	await _type("7")
	section.show_pi(session, 2)
	assert_str(section.field("e").text).is_equal(Fmt.number(300.0, 3))
	assert_bool(section.field("e").has_focus()).is_false()

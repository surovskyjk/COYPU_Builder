extends GdUnitTestSuite
## The date for rules in the settings (T-289, F411): the field shows the project's `rules.date`, sends one command, says why a date is
## refused, and is off without a project.

var _sent: Array[Dictionary] = []
var _date: Variant = "2027-01-01"
var _refuse := false
var _state: Dictionary = {}


func before_test() -> void:
	_sent.clear()
	_date = "2027-01-01"
	_refuse = false
	_state = Session.project_state()
	Session._project_state = {"project_id": "p-1"}


func after_test() -> void:
	Session._project_state = _state


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params})
	await get_tree().process_frame
	if method == "project.set_setting":
		if _refuse:
			return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "rules.date must be a calendar date"})
		_date = params["value"]
		return ChecksFakes.envelope("res", {"revision": 5})
	return ChecksFakes.envelope("res", {"packs": [], "active": [], "rules_date": _date})


func _dialog() -> SettingsDialog:
	var checks: ChecksSession = auto_free(ChecksSession.new())
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(_fake)
	add_child(checks)
	var dialog: SettingsDialog = auto_free(SettingsDialog.new())
	add_child(dialog)
	dialog.bind_rules_date(checks)
	return dialog


func test_the_field_shows_the_project_s_date_and_sets_it_with_one_command() -> void:
	var dialog := _dialog()
	var row := dialog.rules_date_row()
	dialog.about_to_popup.emit()
	await await_millis(50)
	assert_str(row.field().text).is_equal("2027-01-01")
	assert_str(row.hint_text()).contains("limits that are valid on this date").contains("empty")
	_sent.clear()
	row.field().text = " 2028-07-01 "
	row.field().text_submitted.emit(row.field().text)
	await await_millis(50)
	assert_dict(_sent[0]).is_equal({"method": "project.set_setting", "params": {"key": "rules.date", "value": "2028-07-01"}})
	assert_int(_sent.filter(func(call: Dictionary) -> bool: return call["method"] == "project.set_setting").size()).is_equal(1)
	assert_str(row.field().text).is_equal("2028-07-01")
	row.today_button().pressed.emit()
	await await_millis(50)
	assert_that(_date).is_null()
	assert_str(row.field().text).is_empty()


func test_a_refused_date_stays_with_its_sentence_and_no_project_turns_the_field_off() -> void:
	var dialog := _dialog()
	var row := dialog.rules_date_row()
	_refuse = true
	row.field().text = "1.1.2027"
	row.set_button().pressed.emit()
	await await_millis(50)
	assert_str(row.field().text).is_equal("1.1.2027")
	assert_str(row.refusal_text()).contains("calendar date")
	Session._project_state = {}
	await row.refresh()
	assert_bool(row.field().editable).is_false()
	assert_bool(row.set_button().disabled).is_true()
	assert_str(row.refusal_text()).is_empty()

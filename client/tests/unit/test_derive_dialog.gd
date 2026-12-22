extends GdUnitTestSuite
## Derive design… (T-256, contract 2, acceptance 5): the tolerance the dialog sends with `design.derive`, a choice of 1, 5, 10 or 50 mm
## or a typed one up to 100 mm, with the station tolerance equal and `sta_rel` and `h_tol_m` scaled and capped; a refusal and a
## derivation the backend could not store keep the dialog open with their sentences; a stored one closes it and names the design.

const EPS := 1e-12

var _sent: Array[Dictionary] = []
var _reply: IpcEnvelope


func before_test() -> void:
	_sent.clear()
	_reply = null


func _envelope(type: String, result: Dictionary, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


func _dialog() -> DeriveDialog:
	var dialog := DeriveDialog.new()
	dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		_sent.append({"method": method, "params": params.duplicate(true)})
		await get_tree().process_frame
		return _reply
	add_child(dialog)
	auto_free(dialog)
	return dialog


func _stored() -> IpcEnvelope:
	return _envelope("res", {"design_id": "d-9", "stored": true, "report": {"tolerance_m": 0.005, "notes": []}})


func test_the_params_scale_with_the_tolerance_and_are_capped() -> void:
	var at_1: Dictionary = DeriveDialog.derive_params("a-1", 1.0)["params"]
	assert_str(String(at_1["alignment_id"])).is_equal("a-1")
	assert_float(float(at_1["pos_tol_m"])).is_equal_approx(0.001, EPS)
	assert_float(float(at_1["sta_tol_m"])).is_equal_approx(0.001, EPS)
	assert_float(float(at_1["sta_rel"])).is_equal_approx(1e-7, EPS)
	assert_float(float(at_1["h_tol_m"])).is_equal_approx(1e-4, EPS)
	var at_5: Dictionary = DeriveDialog.derive_params("a-1", 5.0)["params"]
	assert_float(float(at_5["pos_tol_m"])).is_equal_approx(0.005, EPS)
	assert_float(float(at_5["sta_tol_m"])).is_equal_approx(0.005, EPS)
	assert_float(float(at_5["sta_rel"])).is_equal_approx(5e-7, EPS)
	assert_float(float(at_5["h_tol_m"])).is_equal_approx(5e-4, EPS)
	var at_100: Dictionary = DeriveDialog.derive_params("a-1", 100.0)["params"]
	assert_float(float(at_100["pos_tol_m"])).is_equal_approx(0.1, EPS)
	assert_float(float(at_100["h_tol_m"])).is_equal_approx(0.01, EPS)
	assert_float(float(at_100["sta_rel"])).is_equal_approx(1e-5, EPS)
	assert_float(DeriveDialog.STA_REL_CAP).is_equal(0.01)
	assert_float(DeriveDialog.H_TOL_CAP_M).is_equal(0.05)


func test_a_tolerance_out_of_range_or_no_alignment_is_refused_before_sending() -> void:
	for bad: float in [0.0, -1.0, 100.5, INF, NAN]:
		assert_bool(DeriveDialog.derive_params("a-1", bad).has("error")).append_failure_message(str(bad)).is_true()
	assert_bool(DeriveDialog.derive_params("", 1.0).has("error")).is_true()


func test_the_dialog_opens_at_1_mm_and_offers_four_choices_and_other() -> void:
	var dialog := _dialog()
	dialog.open_for("a-1")
	assert_int(dialog.choice().item_count).is_equal(5)
	assert_float(dialog.tolerance_mm()).is_equal(1.0)
	assert_bool(dialog.other_field().is_visible_in_tree()).is_false()
	assert_float(dialog.other_field().max_value).is_equal(100.0)
	dialog.hide()


func test_the_chosen_tolerance_is_sent_and_a_stored_design_closes_the_dialog() -> void:
	var dialog := _dialog()
	dialog.open_for("a-1")
	dialog.choose(1)
	var named := {"design": ""}
	dialog.derived.connect(func(design_id: String, _r: Dictionary) -> void: named["design"] = design_id)
	_reply = _stored()
	assert_bool(await dialog.submit()).is_true()
	assert_int(_sent.size()).is_equal(1)
	assert_str(String(_sent[0]["method"])).is_equal("design.derive")
	var params: Dictionary = _sent[0]["params"]
	assert_str(String(params["alignment_id"])).is_equal("a-1")
	assert_float(float(params["pos_tol_m"])).is_equal_approx(0.005, EPS)
	assert_float(float(params["sta_tol_m"])).is_equal_approx(0.005, EPS)
	assert_float(float(params["sta_rel"])).is_equal_approx(5e-7, EPS)
	assert_float(float(params["h_tol_m"])).is_equal_approx(5e-4, EPS)
	assert_str(String(named["design"])).is_equal("d-9")
	assert_bool(dialog.visible).is_false()


func test_each_choice_sends_its_millimetres() -> void:
	var dialog := _dialog()
	var expected: Array[float] = [0.001, 0.005, 0.01, 0.05]
	for index in expected.size():
		dialog.open_for("a-1")
		dialog.choose(index)
		_reply = _stored()
		assert_bool(await dialog.submit()).is_true()
		assert_float(float(_sent[index]["params"]["pos_tol_m"])).is_equal_approx(expected[index], EPS)


func test_other_sends_the_typed_value_up_to_100_mm() -> void:
	var dialog := _dialog()
	dialog.open_for("a-1")
	dialog.choose(DeriveDialog.CHOICES_MM.size())
	assert_bool(dialog.other_field().is_visible_in_tree()).is_true()
	dialog.other_field().value = 25.0
	_reply = _stored()
	assert_bool(await dialog.submit()).is_true()
	assert_float(float(_sent[0]["params"]["pos_tol_m"])).is_equal_approx(0.025, EPS)
	dialog.open_for("a-1")
	dialog.choose(DeriveDialog.CHOICES_MM.size())
	dialog.other_field().value = 500.0
	assert_float(dialog.tolerance_mm()).is_equal(100.0)


func test_a_refusal_shows_its_text_and_the_dialog_stays_open() -> void:
	var dialog := _dialog()
	dialog.open_for("a-1")
	var message := "the alignment has 2 heading kink(s) above 0.01° between its elements, the first of 0.500° at 1143.571 m"
	_reply = _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": message, "key": "design.derive_kinks",
		"args": {"count": 2, "threshold_deg": 0.01, "angle_deg": 0.5, "station": 1143.571}})
	var calls := {"count": 0}
	dialog.derived.connect(func(_d: String, _r: Dictionary) -> void: calls["count"] = int(calls["count"]) + 1)
	assert_bool(await dialog.submit()).is_false()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.error_text()).contains("1143.571 m")
	assert_int(int(calls["count"])).is_equal(0)
	dialog.hide()


func test_a_derivation_not_stored_lists_its_report_and_the_dialog_stays_open() -> void:
	var dialog := _dialog()
	dialog.open_for("a-1")
	_reply = _envelope("res", {"stored": false, "report": {"unrepresented": [], "element_report": ["element 3: the station is off by 2.4 mm"]}})
	assert_bool(await dialog.submit()).is_false()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.error_text()).is_equal("element 3: the station is off by 2.4 mm")
	dialog.hide()

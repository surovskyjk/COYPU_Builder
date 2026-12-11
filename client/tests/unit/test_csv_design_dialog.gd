extends GdUnitTestSuite
## Import CSV… and Export CSV… (T-176, contract item 6): the params each sends, the `.csv` a path gets, and a refused file whose
## lines the dialog shows while it stays open. The Construct tab holds the three commands of the task, Edit design first.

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


func _dialog() -> CsvDesignDialog:
	var dialog := CsvDesignDialog.new()
	dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		_sent.append({"method": method, "params": params.duplicate(true)})
		await get_tree().process_frame
		return _reply
	add_child(dialog)
	auto_free(dialog)
	return dialog


func test_a_path_gets_the_csv_extension() -> void:
	assert_str(CsvDesignDialog.csv_path("user://out/pis")).is_equal("user://out/pis.csv")
	assert_str(CsvDesignDialog.csv_path(" user://out/pis.CSV ")).is_equal("user://out/pis.CSV")
	assert_str(CsvDesignDialog.csv_path("")).is_empty()


func test_an_import_makes_a_new_design_or_replaces_the_selected_one() -> void:
	assert_dict(CsvDesignDialog.import_params({"pis_path": "user://a/pis.csv", "vpis_path": "", "design_id": "", "into": true})).is_equal(
		{"params": {"pis_path": "user://a/pis.csv"}})
	assert_dict(CsvDesignDialog.import_params({"pis_path": "", "vpis_path": "user://a/v", "design_id": "d-1", "into": true})).is_equal(
		{"params": {"design_id": "d-1", "vpis_path": "user://a/v.csv"}})
	assert_bool(CsvDesignDialog.import_params({"pis_path": "", "vpis_path": "user://a/v.csv", "design_id": "d-1", "into": false}).has("error")).is_true()
	assert_bool(CsvDesignDialog.import_params({"pis_path": "", "vpis_path": "", "design_id": "d-1", "into": true}).has("error")).is_true()


func test_an_export_sends_the_design_the_files_and_the_order() -> void:
	assert_dict(CsvDesignDialog.export_params({"design_id": "d-1", "pis_path": "user://o/p", "vpis_path": "user://o/v.csv", "order": "NE"})).is_equal(
		{"params": {"design_id": "d-1", "pis_path": "user://o/p.csv", "vpis_path": "user://o/v.csv", "order": "NE"}})
	assert_dict(CsvDesignDialog.export_params({"design_id": "d-1", "pis_path": "user://o/p.csv", "vpis_path": "", "order": ""})).is_equal(
		{"params": {"design_id": "d-1", "pis_path": "user://o/p.csv"}})
	assert_bool(CsvDesignDialog.export_params({"design_id": "", "pis_path": "user://o/p.csv"}).has("error")).is_true()


func test_a_refused_file_shows_its_lines_and_the_dialog_stays_open() -> void:
	var dialog := _dialog()
	dialog.open_import("")
	dialog.pis_field().text = "user://a/bad.csv"
	var refusal := "bad.csv:3: e 'x' is not a number\nbad.csv:5: kind_in 'spiral' is not a transition kind"
	_reply = _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": refusal})
	var finished := {"count": 0}
	dialog.done.connect(func(_m: String, _r: Dictionary, _s: String) -> void: finished["count"] = int(finished["count"]) + 1)
	assert_bool(await dialog.submit()).is_false()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.error_text()).is_equal(refusal)
	assert_int(int(finished["count"])).is_equal(0)
	assert_str(String(_sent[0]["method"])).is_equal("design.import_csv")
	# The wrapped refusal has a width, so two lines keep the dialog short and its buttons inside a 720 px window.
	await get_tree().process_frame
	assert_int(dialog.size.y).append_failure_message("the dialog is %d px tall" % dialog.size.y).is_less(400)
	dialog.hide()


func test_an_import_into_the_selected_design_and_a_finished_export() -> void:
	var dialog := _dialog()
	dialog.open_import("d-7")
	assert_bool(dialog.into_check().button_pressed).is_true()
	dialog.pis_field().text = "user://a/pis.csv"
	_reply = _envelope("res", {"design_id": "d-7", "created": false, "pi_count": 5, "vpi_count": 3})
	var summaries: Array[String] = []
	dialog.done.connect(func(_m: String, _r: Dictionary, summary: String) -> void: summaries.append(summary))
	assert_bool(await dialog.submit()).is_true()
	assert_dict(_sent[0]["params"]).is_equal({"design_id": "d-7", "pis_path": "user://a/pis.csv"})
	assert_bool(dialog.visible).is_false()
	dialog.open_export("d-7")
	dialog.vpis_field().text = "user://o/vpis.csv"
	dialog.order_choice().select(1)
	_reply = _envelope("res", {"pis_path": null, "vpis_path": "user://o/vpis.csv", "order": "EN"})
	assert_bool(await dialog.submit()).is_true()
	assert_str(String(_sent[1]["method"])).is_equal("design.export_csv")
	assert_dict(_sent[1]["params"]).is_equal({"design_id": "d-7", "pis_path": "user://a/pis.csv", "vpis_path": "user://o/vpis.csv", "order": "EN"})
	assert_int(summaries.size()).is_equal(2)


func test_the_construct_tab_holds_draw_design_and_the_csv_commands() -> void:
	var ribbon := Ribbon.new()
	add_child(ribbon)
	auto_free(ribbon)
	for id: StringName in [Ribbon.CMD_DRAW_DESIGN, Ribbon.CMD_IMPORT_CSV, Ribbon.CMD_EXPORT_CSV]:
		assert_str(String(ribbon.tab_of(id))).is_equal(String(Ribbon.TAB_CONSTRUCT))
		assert_object(ribbon.button(id)).is_not_null()
		assert_object(ribbon.button(id).icon).is_not_null()
		assert_str(ribbon.button(id).tooltip_text).is_not_empty()

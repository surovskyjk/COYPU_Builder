extends GdUnitTestSuite
## T-282, contract 8: Scheme shows the sheet that has a wiring scheme, or makes one sheet with one, against a stub backend.

var _sent: Array[Dictionary] = []
var _kinds: Array[String] = []


func before_test() -> void:
	_sent.clear()


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	match method:
		"sheet_set.list":
			envelope.result = {"sets": [{"id": "set-1", "name": "Line", "fields": {}, "sheets": [{"id": "s-1", "number": 1, "title": "Plan",
				"position": 0, "template": "t", "template_name": "A1", "viewports": _kinds.size(), "stale": true}]}]}
		"sheet.get":
			envelope.result = {"viewports": _kinds.map(func(kind: String) -> Dictionary: return {"id": kind, "kind": kind})}
		"sheet.create":
			envelope.result = {"sheet_id": "s-2"}
		_:
			envelope.result = {}
	return envelope


func _opened() -> String:
	var session: SheetsSession = auto_free(SheetsSession.new())
	session.set_request_override(_stub)
	add_child(session)
	var shown: Array[String] = [""]
	await WiringSheet.new(session, "set-1").open(func(id: String) -> void: shown[0] = id)
	return shown[0]


func _sent_of(method: String) -> Array:
	return _sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == method)


func test_the_sheet_that_has_a_scheme_is_shown_and_none_is_made() -> void:
	_kinds = ["plan", "wiring_scheme"]
	assert_str(await _opened()).is_equal("s-1")
	assert_array(_sent_of("sheet.create")).is_empty()


func test_a_sheet_with_a_scheme_is_made_where_there_is_none() -> void:
	_kinds = ["plan"]
	assert_str(await _opened()).is_equal("s-2")
	assert_str(String(_sent_of("sheet.create")[0]["params"]["sheet_set_id"])).is_equal("set-1")
	var viewport: Dictionary = _sent_of("viewport.add")[0]["params"]["viewport"]
	assert_str(String(viewport["kind"])).is_equal(WiringSheet.KIND)
	assert_array(_sent_of("viewport.add")).has_size(1)

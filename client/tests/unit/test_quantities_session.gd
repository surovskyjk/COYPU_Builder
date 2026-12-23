extends GdUnitTestSuite
## The client's copy of the quantities (T-214 A, contract 1 and 4): the reads and when they are asked again, the stale flag per variant,
## the estimates of the grouping, the records asked once per selection, the matching of a record to its row, the computation as a job,
## and the price list's commands. Every reply is a fake the test writes; nothing here is computed.

const VARIANT := "0b1c2d3e-0000-4000-8000-000000000001"
const OTHER_VARIANT := "0b1c2d3e-0000-4000-8000-000000000002"
const TRACK_A := "1a2b3c4d-0000-4000-8000-00000000000a"
const MAST_1 := "5e000000-0000-4000-8000-000000000001"
const MAST_2 := "5e000000-0000-4000-8000-000000000002"
const BENCH := "be000000-0000-4000-8000-000000000001"
const LIST := "aa11000000000000000000000000000000000000000000000000000000000000"

var _sent: Array[Dictionary] = []
var _replies := {}
var _stale := true
var _position: Variant = 12


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_stale = true
	_position = 12
	_replies["quantities.get"] = func(params: Dictionary) -> IpcEnvelope:
		var answer := _answer(PackedStringArray(params.get("group_by", [])))
		if bool(params.get("include_records", false)):
			answer["records"] = _records()
		return ChecksFakes.envelope("res", answer)
	_replies["pricelist.list"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"lists": [], "active": null, "builtin": [_list_entry(false)]})


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params})
	var reply: Variant = _replies.get(method)
	if reply is Callable:
		reply = (reply as Callable).call(params)
	await get_tree().process_frame
	if reply is IpcEnvelope:
		return reply
	return ChecksFakes.envelope("res", {})


func _answer(keys: PackedStringArray) -> Dictionary:
	return {"variant_id": VARIANT, "history_position": _position, "stale": _stale, "keys": Array(keys), "count": 4,
		"groups": [{"labels": ["5", TRACK_A], "count": 2, "sums": [{"code": "item.catenary_mast_h.count", "dimension": "count", "value": 2.0, "count": 2}]}],
		"total": [{"code": "item.catenary_mast_h.count", "dimension": "count", "value": 2.0, "count": 2}], "not_measured": []}


static func _record(entity: String, code: String, wbs: Variant, track: Variant, s_from: Variant, s_to: Variant, status: Variant = "new") -> Dictionary:
	return {"entity_id": entity, "lineage": entity, "code": code, "dimension": "count", "value": 1.0, "track_id": track, "s_from": s_from,
		"s_to": s_to, "status": status, "stage_id": null, "wbs_code": wbs, "mode": "heavy_rail" if track != null else null, "source": "item"}


static func _records() -> Array:
	return [
		_record(MAST_1, "item.catenary_mast_h.count", "5.1.2", TRACK_A, 1250.0, 1250.0),
		_record(MAST_2, "item.catenary_mast_h.count", "5.1.2", TRACK_A, 1300.0, 1300.0),
		_record(MAST_2, "item.catenary_mast_h.steel_length", "5.1.2", TRACK_A, 1300.0, 1300.0),
		_record(BENCH, "item.bench.count", null, null, null, null, "existing"),
	]


static func _list_entry(active: bool) -> Dictionary:
	return {"hash": LIST, "name": "Example prices (synthetic, EUR)", "currency": "EUR", "decimals": 2, "items": 30, "adjustments": 2,
		"source": "builtin", "active": active, "description": ""}


func _session() -> QuantitiesSession:
	var session := QuantitiesSession.new()
	session.set_request_override(_fake)
	add_child(session)
	auto_free(session)
	return session


func _methods() -> Array:
	return _sent.map(func(entry: Dictionary) -> String: return String(entry["method"]))


func _count(method: String) -> int:
	return _methods().count(method)


## Starts the coroutine `run` without waiting for it; the returned Dictionary gets `envelope` and `over` when it ends.
func _start(run: Callable) -> Dictionary:
	var state := {"over": false, "envelope": null}
	var body := func() -> void:
		state["envelope"] = await run.call()
		state["over"] = true
	body.call()
	return state


func _finished(state: Dictionary) -> IpcEnvelope:
	while not state["over"]:
		await get_tree().process_frame
	return state["envelope"]


func _event(method: String, result: Dictionary) -> IpcEnvelope:
	var event := IpcEnvelope.new()
	event.type = "evt"
	event.method = method
	event.result = result
	return event


# --- reads and the stale flag (contract A1) --------------------------------------------------------------------------

func test_a_read_sends_the_grouping_and_the_filters_and_holds_the_answer_per_variant() -> void:
	var session := _session()
	var filters: Array[Dictionary] = [{"key": "status", "values": ["new"]}]
	await session.set_grouping(PackedStringArray(["wbs:1", "track", "status", "code"]))
	await session.set_filters(filters)
	var sent: Dictionary = _sent[-1]["params"]
	assert_str(String(_sent[-1]["method"])).is_equal("quantities.get")
	assert_array(sent["group_by"]).is_equal(["wbs:1", "track", "status"])
	assert_array(sent["filters"]).is_equal([{"key": "status", "values": ["new"]}])
	assert_bool(sent.has("include_records")).is_false()
	assert_str(session.variant_id()).is_equal(VARIANT)
	assert_int(int(session.result(VARIANT)["history_position"])).is_equal(12)
	assert_bool(session.has_result()).is_true()
	assert_bool(session.is_stale()).is_true()
	assert_bool(session.result(OTHER_VARIANT).is_empty()).is_true()


func test_quantities_updated_reads_again_and_the_stale_flag_follows() -> void:
	var session := _session()
	var flips: Array = []
	session.stale_changed.connect(func(variant: String, stale: bool) -> void: flips.append([variant, stale]))
	await session.refresh()
	assert_array(flips).is_equal([[VARIANT, true]])
	_stale = false
	var before := session.reads()
	Backend.event_received.emit(_event("quantities.updated", {"variant_id": VARIANT, "history_position": 12}))
	await await_millis(100)
	assert_int(session.reads()).is_equal(before + 1)
	assert_bool(session.is_stale()).is_false()
	assert_array(flips).is_equal([[VARIANT, true], [VARIANT, false]])


## Mutant "a stale event ignored": an edit's document change reads again, and the answer's stale flag shows at once.
func test_a_document_change_reads_again_so_an_edit_marks_the_result_stale() -> void:
	var session := _session()
	_stale = false
	await session.refresh()
	assert_bool(session.is_stale()).is_false()
	_stale = true
	var flips: Array = []
	session.stale_changed.connect(func(variant: String, stale: bool) -> void: flips.append([variant, stale]))
	Backend.document_changed.emit({"revision": 13})
	Backend.document_changed.emit({"revision": 14})
	await await_millis(100)
	assert_bool(session.is_stale()).is_true()
	assert_array(flips).is_equal([[VARIANT, true]])
	# A burst is read once, with the price lists.
	assert_int(_count("quantities.get")).is_equal(2)
	assert_int(_count("pricelist.list")).is_equal(1)


func test_an_older_reply_is_dropped() -> void:
	var session := _session()
	var calls := {"n": 0}
	# The first read's answer (an older history position) arrives after the second's.
	session.set_request_override(func(method: String, params: Dictionary) -> IpcEnvelope:
		calls["n"] = int(calls["n"]) + 1
		var first: bool = calls["n"] == 1
		_position = 3 if first else 12
		var answer: IpcEnvelope = await _fake(method, params)
		if first:
			for frame in 5:
				await get_tree().process_frame
		return answer)
	session.refresh()
	await session.refresh()
	await await_millis(150)
	assert_int(int(calls["n"])).is_greater_equal(2)
	assert_int(int(session.result()["history_position"])).is_equal(12)


## A read that a newer one supersedes returns only when the newest has settled (the live suite once read a grouping's answer too early,
## when a `quantities.updated` read started while the grouping's was out).
func test_a_grouping_superseded_by_an_event_s_read_returns_with_the_grouped_answer() -> void:
	var session := _session()
	await session.refresh()
	assert_array(session.result()["keys"]).is_empty()
	var calls := {"n": 0}
	session.set_request_override(func(method: String, params: Dictionary) -> IpcEnvelope:
		calls["n"] = int(calls["n"]) + 1
		var first: bool = calls["n"] == 1
		if first:
			session.refresh()
		var answer: IpcEnvelope = await _fake(method, params)
		if not first:
			for frame in 10:
				await get_tree().process_frame
		return answer)
	await session.set_grouping(PackedStringArray(["wbs"]))
	assert_int(int(calls["n"])).is_equal(2)
	assert_array(session.result()["keys"]).is_equal(["wbs"])


func test_no_project_empties_the_session() -> void:
	var session := _session()
	await session.refresh()
	_replies["quantities.get"] = ChecksFakes.envelope("err", {}, {"code": "E_NO_PROJECT", "key": "", "message": "no project is open"})
	await session.refresh()
	assert_bool(session.has_project()).is_false()
	assert_bool(session.has_result()).is_false()


func test_the_grouping_keeps_at_most_three_keys() -> void:
	var session := _session()
	await session.set_grouping(PackedStringArray(["wbs", "", "track", "mode", "code"]))
	assert_array(Array(session.group_by())).is_equal(["wbs", "track", "mode"])


# --- the estimates --------------------------------------------------------------------------------------------------

func test_with_a_list_active_the_estimates_are_read_for_the_grouping_with_and_without_the_code() -> void:
	var session := _session()
	_replies["pricelist.list"] = ChecksFakes.envelope("res", {"lists": [_list_entry(true)], "active": LIST, "builtin": []})
	_replies["estimate.get"] = func(params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"keys": params["group_by"], "lines": [], "subtotals": [], "total": "0.00", "currency": "EUR"})
	await session.refresh_pricelists()
	await session.set_grouping(PackedStringArray(["wbs:1"]))
	var asked := _sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == "estimate.get").map(
		func(entry: Dictionary) -> Array: return entry["params"]["group_by"])
	assert_array(asked).is_equal([["wbs:1"], ["wbs:1", "code"], ["code"]])
	assert_bool(session.estimate().is_empty()).is_false()
	assert_str(session.active_pricelist_name()).is_equal("Example prices (synthetic, EUR)")


func test_no_active_list_reads_no_estimate_and_a_refusal_is_kept() -> void:
	var session := _session()
	await session.refresh_all()
	assert_int(_count("estimate.get")).is_equal(0)
	_replies["pricelist.list"] = ChecksFakes.envelope("res", {"lists": [_list_entry(true)], "active": LIST, "builtin": []})
	_replies["estimate.get"] = ChecksFakes.envelope("err", {}, {"code": "E_NOT_FOUND", "key": "pricelist.unknown", "args": {"hash": LIST},
		"message": "no price list has the hash"})
	await session.refresh_pricelists()
	await session.refresh()
	assert_str(String(session.estimate_error().get("key", ""))).is_equal("pricelist.unknown")
	assert_bool(session.estimate().is_empty()).is_true()


func test_the_price_list_commands() -> void:
	var session := _session()
	_replies["pricelist.import"] = ChecksFakes.envelope("res", {"hash": LIST, "name": "Own", "currency": "EUR", "items": 3, "added": true})
	await session.import_pricelist("/projects/prices.yaml")
	await session.set_active_pricelist("")
	var commands := _sent.filter(func(entry: Dictionary) -> bool: return String(entry["method"]).begins_with("pricelist.") \
		and entry["method"] != "pricelist.list")
	assert_array(commands.map(func(entry: Dictionary) -> String: return entry["method"])).is_equal(
		["pricelist.import", "pricelist.set_active", "pricelist.set_active"])
	assert_str(String(commands[0]["params"]["path"])).is_equal("/projects/prices.yaml")
	assert_str(String(commands[1]["params"]["hash"])).is_equal(LIST)
	assert_object(commands[2]["params"]["hash"]).is_null()


# --- records and the selection (contract A4) ------------------------------------------------------------------------

func test_records_are_asked_once_per_result_and_only_for_a_selection() -> void:
	var session := _session()
	await session.set_grouping(PackedStringArray(["wbs:1", "track"]))
	assert_int(session.record_reads()).is_equal(0)
	var masts := await session.entities_of(PackedStringArray(["5", TRACK_A]), "item.catenary_mast_h.count")
	assert_array(Array(masts)).is_equal([MAST_1, MAST_2])
	var rows := await session.rows_holding(MAST_2)
	assert_array(rows).is_equal([{"labels": PackedStringArray(["5", TRACK_A]), "code": "item.catenary_mast_h.count"},
		{"labels": PackedStringArray(), "code": "item.catenary_mast_h.count"},
		{"labels": PackedStringArray(), "code": "item.catenary_mast_h.steel_length"}])
	assert_int(session.record_reads()).is_equal(1)
	var records_asked := _sent.filter(func(entry: Dictionary) -> bool: return bool(entry["params"].get("include_records", false)))
	assert_int(records_asked.size()).is_equal(1)
	# A new result asks again.
	_position = 13
	await session.refresh()
	await session.entities_of(PackedStringArray(["5"]), "")
	assert_int(session.record_reads()).is_equal(2)


func test_a_level_row_and_the_total_row_hold_every_entity_under_them() -> void:
	var session := _session()
	await session.set_grouping(PackedStringArray(["wbs:1", "track"]))
	assert_array(Array(await session.entities_of(PackedStringArray(["5"]), ""))).is_equal([MAST_1, MAST_2])
	assert_array(Array(await session.entities_of(PackedStringArray(), ""))).is_equal([MAST_1, MAST_2, BENCH])
	assert_array(Array(await session.entities_of(PackedStringArray(), "item.bench.count"))).is_equal([BENCH])


func test_a_record_is_matched_to_its_group_by_the_engine_s_labels() -> void:
	var mast: Dictionary = _records()[0]
	var bench: Dictionary = _records()[3]
	assert_bool(QuantitiesSession.label_matches("wbs:1", "5", mast, VARIANT)).is_true()
	assert_bool(QuantitiesSession.label_matches("wbs:2", "5.1", mast, VARIANT)).is_true()
	assert_bool(QuantitiesSession.label_matches("wbs", "5.1.2", mast, VARIANT)).is_true()
	assert_bool(QuantitiesSession.label_matches("wbs", "5", mast, VARIANT)).is_false()
	assert_bool(QuantitiesSession.label_matches("wbs:1", "unassigned", bench, VARIANT)).is_true()
	assert_bool(QuantitiesSession.label_matches("track", "no station", bench, VARIANT)).is_true()
	assert_bool(QuantitiesSession.label_matches("status", "existing", bench, VARIANT)).is_true()
	assert_bool(QuantitiesSession.label_matches("mode", "unassigned", bench, VARIANT)).is_true()
	assert_bool(QuantitiesSession.label_matches("range", "1250 to 1250", mast, VARIANT)).is_true()
	assert_bool(QuantitiesSession.label_matches("range", "1300 to 1300", mast, VARIANT)).is_false()
	assert_bool(QuantitiesSession.label_matches("range", "no station", bench, VARIANT)).is_true()
	assert_bool(QuantitiesSession.label_matches("variant", VARIANT, bench, VARIANT)).is_true()
	assert_bool(QuantitiesSession.label_matches("code", "item.bench.count", bench, VARIANT)).is_true()


func test_the_filters_follow_the_engine_s_rules() -> void:
	var mast: Dictionary = _records()[0]
	var bench: Dictionary = _records()[3]
	var wbs: Array[Dictionary] = [{"key": "wbs", "values": ["5.1"]}]
	var code: Array[Dictionary] = [{"key": "code", "values": ["item.catenary*"]}]
	var track: Array[Dictionary] = [{"key": "track", "values": [TRACK_A]}]
	var status: Array[Dictionary] = [{"key": "status", "values": ["new", "modified"]}]
	assert_bool(QuantitiesSession.record_passes(mast, wbs)).is_true()
	assert_bool(QuantitiesSession.record_passes(bench, wbs)).is_false()
	assert_bool(QuantitiesSession.record_passes(mast, code)).is_true()
	assert_bool(QuantitiesSession.record_passes(bench, code)).is_false()
	assert_bool(QuantitiesSession.record_passes(mast, track)).is_true()
	assert_bool(QuantitiesSession.record_passes(bench, track)).is_false()
	assert_bool(QuantitiesSession.record_passes(mast, status)).is_true()
	assert_bool(QuantitiesSession.record_passes(bench, status)).is_false()


# --- the computation ------------------------------------------------------------------------------------------------

func test_compute_runs_a_job_with_its_progress_and_reads_the_result() -> void:
	var session := _session()
	var job := {"id": ""}
	_replies["quantities.compute"] = func(params: Dictionary) -> IpcEnvelope:
		job["id"] = String(params["job_id"])
		return ChecksFakes.envelope("res", {"variant_id": VARIANT, "history_position": 12, "record_count": 4, "not_measured_count": 0,
			"cached": false, "section_hashes": []})
	var running := _start(session.compute)
	assert_bool(session.is_computing()).is_true()
	Backend.job_progress.emit(session._job_id, {"job_id": session._job_id, "done": 3, "total": 9})
	assert_bool(session.progress() == Vector2i(3, 9)).is_true()
	var envelope: IpcEnvelope = await _finished(running)
	assert_str(envelope.type).is_equal("res")
	assert_str(String(job["id"])).starts_with("job-")
	assert_bool(session.is_computing()).is_false()
	assert_int(_count("quantities.get")).is_equal(1)
	assert_array(_methods()).contains_exactly(["quantities.compute", "quantities.get"])


func test_cancel_sends_job_cancel_and_keeps_the_result() -> void:
	var session := _session()
	await session.refresh()
	var release := {"go": false}
	_replies["quantities.compute"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("err", {}, {"code": "E_CANCELLED", "message": "cancelled"})
	var gated := _fake
	session.set_request_override(func(method: String, params: Dictionary) -> IpcEnvelope:
		if method == "quantities.compute":
			while not release["go"]:
				await get_tree().process_frame
		return await gated.call(method, params))
	var running := _start(session.compute)
	await session.cancel_compute()
	assert_array(_methods()).contains(["job.cancel"])
	release["go"] = true
	await _finished(running)
	assert_str(session.last_error()).is_equal("E_CANCELLED")
	assert_bool(session.has_result()).is_true()


# --- the texts ------------------------------------------------------------------------------------------------------

func test_the_codes_and_units_have_keyed_texts_and_money_is_the_backend_s_text() -> void:
	assert_str(QuantitiesSession.code_title("track.length")).is_equal("Track length")
	assert_str(QuantitiesSession.code_title("item.catenary_mast_h.count")).is_equal("catenary_mast_h, count")
	assert_str(QuantitiesSession.code_title("layer.ballast.volume")).is_equal("Layer ballast, volume")
	assert_str(QuantitiesSession.code_title("structure.bridge.length")).is_equal("Bridge, length")
	assert_str(QuantitiesSession.code_title("something.new")).is_equal("something.new")
	assert_str(QuantitiesSession.code_scope("earthworks.fill")).contains("sub-ballast")
	assert_str(QuantitiesSession.code_scope("section.rail_length")).contains("junction")
	assert_str(QuantitiesSession.code_scope("section.sleepers")).is_equal(QuantitiesSession.code_scope("layer.ballast.volume"))
	assert_str(QuantitiesSession.code_scope("track.length")).is_empty()
	assert_str(QuantitiesSession.unit_text("volume")).is_equal("m³")
	assert_str(QuantitiesSession.item_unit_text("m2")).is_equal("m²")
	assert_str(QuantitiesSession.money_text("0.10", "EUR")).is_equal("0.10 EUR")
	assert_str(QuantitiesSession.quantity_text(1234.5678, "length")).is_equal(Fmt.number(1234.5678, 2))
	assert_str(QuantitiesSession.quantity_text(50.0, "count")).is_equal("50")
	assert_str(QuantitiesSession.wbs_at("5.1.2", 2)).is_equal("5.1")
	assert_str(QuantitiesSession.key_title("wbs:2")).is_equal("WBS, level 2")

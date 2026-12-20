extends GdUnitTestSuite
## The sheets session (T-221 A, contract 1; criteria 4 and 5 against a stub backend): one compose in flight, a switch of sheet cancelling
## the one in flight first, the newest composition kept by its digest, the unplaced count of the held composition, the stale dot until a
## sheet is shown again after a revision, the list read again while the page is shown, and the font asked for once per face.

const _FONT_DIR := "../backend/packages/io-drawings/src/coypu_io_drawings/fonts"

var _sent: Array[Dictionary] = []
var _in_flight := 0
var _most_in_flight := 0
var _cancelled := {}  # job id -> true
var _held_jobs := {}  # job id -> true while its compose is held
var _hold_composes := false
var _stale := {}  # sheet id -> the stale flag the list gives
var _digests := {}  # sheet id -> the digest its compose answers


func before_test() -> void:
	_sent.clear()
	_in_flight = 0
	_most_in_flight = 0
	_cancelled.clear()
	_held_jobs.clear()
	_hold_composes = false
	_stale = {"s-1": true, "s-2": true, "s-3": true}
	_digests = {"s-1": "d1", "s-2": "d2", "s-3": "d3"}


func _envelope(type: String, result: Variant, error: Dictionary = {}, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	envelope.blobs = blobs
	return envelope


func _list() -> Dictionary:
	var sheets: Array = []
	for index in 3:
		var id := "s-%d" % (index + 1)
		sheets.append({"id": id, "number": index + 1, "title": "Sheet %d" % (index + 1), "position": index, "template": "t",
			"template_name": "A1 landscape", "viewports": 1, "stale": bool(_stale[id])})
	return {"sets": [{"id": "set-1", "name": "Kralupy", "fields": {}, "sheets": sheets}]}


func _composition(sheet_id: String) -> Dictionary:
	return {
		"sheet_id": sheet_id, "digest": _digests[sheet_id], "content_key": "c", "cached": false, "paper": [420.0, 297.0], "layers": [],
		"pens": [], "viewports": [], "paths": [{"layer": "frame", "colour": "#000000", "width_mm": 0.5, "viewport": null, "closed": false,
		"filled": false, "count": 2, "key": null}], "texts": [], "images": [],
		"unplaced": [{"key": "a", "viewport_id": "v", "text": "km 1,2"}, {"key": "b", "viewport_id": "v", "text": "R 600"}],
		"issues": [{"key": "drawing.viewport_overflow", "args": {"viewport": "v"}, "viewport_id": "v"}],
	}


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"sheet_set.list":
			return _envelope("res", _list())
		"job.cancel":
			var job := String(params.get("job_id", ""))
			_cancelled[job] = true
			# The backend answers once the job has stopped: the held compose ends first.
			while _held_jobs.has(job):
				await get_tree().process_frame
			return _envelope("res", {"cancelled": true})
		"drawing.font":
			var face := String(params["face"])
			var file := "NotoSans-Regular.ttf" if face == "regular" else "NotoSans-Bold.ttf"
			var path := ProjectSettings.globalize_path("res://").path_join(_FONT_DIR).path_join(file).simplify_path()
			return _envelope("res", {"family": "Noto Sans", "face": face}, {}, {"font": FileAccess.get_file_as_bytes(path)})
		"drawing.compose":
			var job := String(params.get("job_id", ""))
			_in_flight += 1
			_most_in_flight = maxi(_most_in_flight, _in_flight)
			_held_jobs[job] = true
			while _hold_composes and not _cancelled.has(job):
				await get_tree().process_frame
			_in_flight -= 1
			_held_jobs.erase(job)
			if _cancelled.has(job):
				return _envelope("err", {}, {"code": "E_CANCELLED", "message": "cancelled"})
			var points := PackedFloat32Array([0.0, 0.0, 10.0, 10.0])
			return _envelope("res", _composition(String(params["sheet_id"])), {}, {"points": points})
	return _envelope("res", {})


func _session() -> SheetsSession:
	var session := SheetsSession.new()
	session.set_request_override(_stub)
	var counter := [0]
	session.set_job_ids(func() -> String:
		counter[0] += 1
		return "job-%d" % counter[0])
	add_child(session)
	auto_free(session)
	return session


func _methods(method: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for entry in _sent:
		if entry["method"] == method:
			found.append(entry)
	return found


func _settle(session: SheetsSession) -> void:
	for i in 30:
		await get_tree().process_frame
		if not session.is_composing():
			break
	for i in 5:
		await get_tree().process_frame


func test_showing_another_sheet_cancels_the_compose_in_flight_first_so_one_is_in_flight_at_a_time() -> void:
	var session := _session()
	_hold_composes = true
	session.show_sheet("s-1")
	await get_tree().process_frame
	await get_tree().process_frame
	assert_str(session.composing_sheet()).is_equal("s-1")
	var first_job := String(_methods("drawing.compose")[0]["params"]["job_id"])
	session.show_sheet("s-2")
	for i in 10:
		await get_tree().process_frame
	# The first job was cancelled before the second compose was sent.
	var cancels := _methods("job.cancel")
	assert_int(cancels.size()).is_equal(1)
	assert_str(String(cancels[0]["params"]["job_id"])).is_equal(first_job)
	assert_int(_sent.find(cancels[0])).is_less(_sent.find(_methods("drawing.compose")[1]))
	assert_int(_most_in_flight).is_equal(1)
	assert_str(session.composing_sheet()).is_equal("s-2")
	_hold_composes = false
	await _settle(session)
	assert_bool(session.composition("s-1").is_empty()).is_true()
	assert_str(String(session.composition("s-2")["result"]["digest"])).is_equal("d2")
	assert_int(_most_in_flight).is_equal(1)


func test_the_newest_composition_is_kept_by_its_digest_with_its_blobs() -> void:
	var session := _session()
	var changed: Array[String] = []
	session.composition_changed.connect(func(sheet_id: String) -> void: changed.append(sheet_id))
	session.show_sheet("s-1")
	await _settle(session)
	assert_array(changed).is_equal(["s-1"] as Array[String])
	var held := session.composition("s-1")
	assert_int((held["points"] as PackedFloat32Array).size()).is_equal(4)
	# The same digest again changes nothing; a new one replaces it.
	session.compose("s-1")
	await _settle(session)
	assert_int(changed.size()).is_equal(1)
	_digests["s-1"] = "d1b"
	session.compose("s-1")
	await _settle(session)
	assert_int(changed.size()).is_equal(2)
	assert_str(String(session.composition("s-1")["result"]["digest"])).is_equal("d1b")


func test_the_unplaced_count_is_the_held_compositions_and_nothing_before_one_arrives() -> void:
	var session := _session()
	assert_int(session.unplaced_count("s-1")).is_equal(-1)
	session.show_sheet("s-1")
	await _settle(session)
	assert_int(session.unplaced_count("s-1")).is_equal(2)
	assert_int(session.unplaced_count("s-2")).is_equal(-1)


func test_after_a_revision_the_shown_sheet_recomposes_and_the_others_keep_the_stale_dot_until_shown() -> void:
	var session := _session()
	session.set_page_shown(true)
	await _settle(session)
	_stale = {"s-1": false, "s-2": false, "s-3": false}
	session.show_sheet("s-1")
	await session.refresh_list()
	await _settle(session)
	assert_bool(session.is_stale("s-1")).is_false()
	assert_bool(session.is_stale("s-2")).is_false()
	var composes := _methods("drawing.compose").size()
	var lists := _methods("sheet_set.list").size()
	# A design edit: every sheet's content changed, so the list says each is stale until it is composed again.
	_stale = {"s-1": true, "s-2": true, "s-3": true}
	_digests["s-1"] = "d1-after"
	assert_bool(Backend.document_changed.is_connected(session._on_document_changed)).is_true()
	session._on_document_changed({"revision": 9})
	await _settle(session)
	assert_int(_methods("sheet_set.list").size()).is_equal(lists + 1)
	assert_int(_methods("drawing.compose").size()).is_equal(composes + 1)
	assert_str(String(_methods("drawing.compose").back()["params"]["sheet_id"])).is_equal("s-1")
	assert_str(String(session.composition("s-1")["result"]["digest"])).is_equal("d1-after")
	assert_bool(session.is_stale("s-1")).is_false()
	assert_bool(session.is_stale("s-2")).is_true()
	assert_bool(session.is_stale("s-3")).is_true()
	session.show_sheet("s-2")
	await _settle(session)
	assert_bool(session.is_stale("s-2")).is_false()
	assert_bool(session.is_stale("s-3")).is_true()


func test_a_revision_while_the_page_is_hidden_asks_for_nothing() -> void:
	var session := _session()
	session.show_sheet("s-1")
	await _settle(session)
	var sent := _sent.size()
	session._on_document_changed({"revision": 3})
	await _settle(session)
	assert_int(_sent.size()).is_equal(sent)


func test_the_font_is_asked_for_once_per_face_and_loaded_with_kerning_off() -> void:
	var session := _session()
	await session.ensure_fonts()
	await session.ensure_fonts()
	assert_int(_methods("drawing.font").size()).is_equal(2)
	assert_bool(session.fonts_loaded()).is_true()
	var server := TextServerManager.get_primary_interface()
	for face: String in SheetsSession.FACES:
		var font := session.font(face)
		assert_object(font).is_not_null()
		assert_int(font.data.size()).is_greater(1000)
		assert_int(int(font.opentype_feature_overrides.get(server.name_to_tag("kern"), -1))).is_equal(0)


func test_a_command_through_send_reads_the_list_again() -> void:
	var session := _session()
	await session.send("sheet.set", {"sheet_id": "s-1", "title": "Plan"})
	assert_int(_methods("sheet_set.list").size()).is_equal(1)
	await session.send("drawing.templates", {})
	assert_int(_methods("sheet_set.list").size()).is_equal(1)
	assert_int(session.sheet_ids("set-1").size()).is_equal(3)
	assert_str(session.set_of_sheet("s-2")).is_equal("set-1")


func test_another_project_forgets_everything_held() -> void:
	var session := _session()
	session.show_sheet("s-1")
	await _settle(session)
	await session.refresh_list()
	assert_bool(EventBus.project_changed.is_connected(session._on_project_changed)).is_true()
	session._on_project_changed()
	assert_bool(session.composition("s-1").is_empty()).is_true()
	assert_int(session.sets().size()).is_equal(0)
	assert_str(session.shown_sheet()).is_empty()


func test_the_issues_strip_shows_each_issue_through_messages_and_the_unplaced_labels() -> void:
	var strip := IssuesStrip.new()
	add_child(strip)
	auto_free(strip)
	var held := SheetsSession.held_of(_composition("s-1"), {})
	strip.show_sheet(held, false)
	assert_int(strip.issue_lines().size()).is_equal(1)
	# No template for the key in this run: the key with its arguments, never the bare key alone.
	assert_str(strip.issue_lines()[0]).is_equal(IssuesStrip.fallback_text("drawing.viewport_overflow", {"viewport": "v"}))
	assert_str(strip.issue_lines()[0]).contains("viewport: v")
	# An issue that carries its English (ADR 0019) shows it.
	var sentence := "the viewport v overflows its frame"
	assert_str(IssuesStrip.issue_text({"key": "drawing.viewport_overflow", "args": {"viewport": "v"}, "message": sentence})).is_equal(sentence)
	assert_array(strip.unplaced_labels()).is_equal(["km 1,2", "R 600"] as Array[String])
	assert_str(strip.summary_text()).contains("2")

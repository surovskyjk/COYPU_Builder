extends GdUnitTestSuite
## The client's copy of the review topics (T-230, contract 4 to 6): the list and the open topic read again after changes (a burst read
## once, an older reply dropped), the commands each one request with the author and the origin, the snapshot cache, the export job
## with its progress and Cancel. Every reply is a fake the test writes.

const TOPIC_A := "11111111-1111-4111-8111-111111111111"
const TOPIC_B := "22222222-2222-4222-8222-222222222222"
const SHA := "ab12000000000000000000000000000000000000000000000000000000000000"

var _sent: Array[Dictionary] = []
var _replies := {}
var _gate := {}  # method -> frames to wait before answering


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_gate.clear()
	_replies["review.list"] = func(_params: Dictionary) -> IpcEnvelope: return ChecksFakes.envelope("res", {"topics": _summaries()})
	_replies["review.get"] = func(params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", _full(String(params["id"])))


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params})
	# The reply is the state when the request was sent: a slow reply answers what was asked first.
	var reply: Variant = _replies.get(method)
	if reply is Callable:
		reply = (reply as Callable).call(params)
	for frame in int(_gate.get(method, 1)):
		await get_tree().process_frame
	if reply is IpcEnvelope:
		return reply
	return ChecksFakes.envelope("res", {})


static func _summaries() -> Array:
	return [
		{"id": TOPIC_A, "title": "Mast clearance at the bridge", "topic_type": "Issue", "status": "Open", "priority": "High",
			"labels": ["gauge", "bridge"], "comments": 2, "viewpoints": 1, "modified": "2026-12-01T10:00:00Z", "origin": "app"},
		{"id": TOPIC_B, "title": "Drainage under the platform", "topic_type": "Request", "status": "Closed", "priority": "Normal",
			"labels": ["drainage"], "comments": 0, "viewpoints": 0, "modified": "2026-11-20T08:30:00Z", "origin": "app"},
	]


static func _full(topic_id: String) -> Dictionary:
	return {"id": topic_id, "title": "Mast clearance at the bridge", "status": "Open", "labels": ["gauge"], "comments": [],
		"components": [], "unresolved_global_ids": [],
		"viewpoints": [{"guid": "vp-1", "camera": {"kind": "perspective", "position": [0.0, 0.0, 0.0], "direction": [0.0, 1.0, 0.0],
			"up": [0.0, 0.0, 1.0], "field_of_view": 60.0, "view_to_world_scale": null}, "selected": [], "snapshot": SHA}]}


func _session() -> ReviewSession:
	var session := ReviewSession.new()
	session.set_request_override(_fake)
	add_child(session)
	auto_free(session)
	return session


func _methods() -> Array:
	return _sent.map(func(entry: Dictionary) -> String: return String(entry["method"]))


func _count(method: String) -> int:
	return _methods().count(method)


# --- the list -------------------------------------------------------------------------------------------------------

func test_the_list_its_open_count_its_labels_and_its_statuses() -> void:
	var session := _session()
	await session.refresh()
	assert_int(session.topics().size()).is_equal(2)
	assert_int(session.open_count()).is_equal(1)
	assert_array(Array(session.labels())).is_equal(["bridge", "drainage", "gauge"])
	assert_array(Array(session.statuses())).is_equal(["Closed", "Open"])
	assert_str(String(session.summary(TOPIC_B)["title"])).is_equal("Drainage under the platform")


func test_the_filters_take_a_status_a_label_and_part_of_a_title() -> void:
	var list: Array[Dictionary] = []
	for item: Dictionary in _summaries():
		list.append(item)
	assert_int(ReviewSession.filter_topics(list, "Open", "", "").size()).is_equal(1)
	assert_int(ReviewSession.filter_topics(list, "", "drainage", "").size()).is_equal(1)
	assert_int(ReviewSession.filter_topics(list, "", "", "PLATFORM").size()).is_equal(1)
	assert_int(ReviewSession.filter_topics(list, "", "", "").size()).is_equal(2)
	assert_int(ReviewSession.filter_topics(list, "Open", "drainage", "").size()).is_equal(0)


## A burst of document changes (an import, an undo of several) is read once, and the open topic with it.
func test_a_burst_of_changes_is_read_once() -> void:
	var session := _session()
	await session.open_topic(TOPIC_A)
	_sent.clear()
	for index in 5:
		Backend.document_changed.emit({"kind": "review", "index": index})
	await get_tree().process_frame
	for frame in 6:
		await get_tree().process_frame
	assert_int(_count("review.list")).is_equal(1)
	assert_int(_count("review.get")).is_equal(1)


## A reply older than one asked for since is dropped: the slow first read does not overwrite the second.
func test_an_older_reply_is_dropped() -> void:
	var session := _session()
	var answers := [[{"id": "old", "title": "old", "status": "Open"}], _summaries()]
	_replies["review.list"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"topics": answers.pop_front()})
	_gate["review.list"] = 5
	session.refresh()
	_gate["review.list"] = 1
	await session.refresh()
	for frame in 6:
		await get_tree().process_frame
	assert_int(session.topics().size()).is_equal(2)


## A command's own read can be replaced by a newer one (a `document.changed` read): the command still ends with its topic read.
func test_a_command_ends_with_its_topic_read_when_a_newer_read_replaced_its_own() -> void:
	var session := _session()
	var lists := [0]
	_replies["review.list"] = func(_params: Dictionary) -> IpcEnvelope:
		lists[0] += 1
		if lists[0] == 1:
			session.refresh.call_deferred()
		return ChecksFakes.envelope("res", {"topics": _summaries()})
	_gate["review.list"] = 3
	_replies["review.create"] = ChecksFakes.envelope("res", {"id": TOPIC_A})
	await session.create({"title": "Mast clearance at the bridge"})
	assert_int(lists[0]).is_equal(2)
	assert_str(String(session.topic().get("id", ""))).is_equal(TOPIC_A)
	assert_int(session.topics().size()).is_equal(2)


func test_a_topic_that_is_gone_closes() -> void:
	var session := _session()
	assert_bool(await session.open_topic(TOPIC_A)).is_true()
	assert_str(session.open_id()).is_equal(TOPIC_A)
	assert_str(String(session.viewpoint("vp-1")["guid"])).is_equal("vp-1")
	_replies["review.get"] = ChecksFakes.envelope("err", {}, {"code": "E_INVALID", "key": "review.unknown_topic", "args": {}})
	await session.refresh()
	assert_str(session.open_id()).is_empty()
	assert_bool(session.topic().is_empty()).is_true()


## A list that was not read is told apart from one that was, and the one before stays.
func test_a_refused_read_of_the_list_says_so() -> void:
	var session := _session()
	assert_bool(await session.refresh()).is_true()
	assert_bool(session.is_list_read()).is_true()
	_replies["review.list"] = ChecksFakes.envelope("err", {}, {"code": "E_INTERNAL"})
	assert_bool(await session.refresh()).is_false()
	assert_bool(session.is_list_read()).is_false()
	assert_int(session.topics().size()).is_equal(2)


# --- the commands ---------------------------------------------------------------------------------------------------

func test_create_sends_the_app_origin_and_the_author_and_opens_the_new_topic() -> void:
	var session := _session()
	session.set_author("  Reviewer One ")
	_replies["review.create"] = ChecksFakes.envelope("res", {"id": TOPIC_A})
	var envelope := await session.create({"title": "Mast clearance at the bridge", "components": []})
	assert_str(envelope.type).is_equal("res")
	var sent: Dictionary = _sent[0]["params"]
	assert_str(String(sent["origin"])).is_equal("app")
	assert_str(String(sent["author"])).is_equal("Reviewer One")
	assert_str(session.open_id()).is_equal(TOPIC_A)
	assert_array(_methods()).contains_exactly(["review.create", "review.list", "review.get"])


func test_without_an_author_none_is_sent() -> void:
	var session := _session()
	_replies["review.create"] = ChecksFakes.envelope("res", {"id": TOPIC_A})
	await session.create({"title": "x"})
	assert_bool((_sent[0]["params"] as Dictionary).has("author")).is_false()


## One field edit is one `review.update` of that one field (contract 5: one history entry per committed edit).
func test_a_field_edit_is_one_update_of_that_field() -> void:
	var session := _session()
	await session.open_topic(TOPIC_A)
	_sent.clear()
	await session.update_field("assignee", null)
	assert_int(_count("review.update")).is_equal(1)
	var params: Dictionary = _sent[0]["params"]
	assert_str(String(params["id"])).is_equal(TOPIC_A)
	assert_dict(params["fields"]).is_equal({"assignee": null})


func test_nothing_is_edited_while_no_topic_is_open() -> void:
	var session := _session()
	assert_object(await session.update_field("title", "x")).is_null()
	assert_object(await session.comment("x")).is_null()
	assert_int(_sent.size()).is_equal(0)


func test_a_comment_with_a_viewpoint_sends_both() -> void:
	var session := _session()
	await session.open_topic(TOPIC_A)
	_sent.clear()
	var viewpoint := {"camera": {}, "selected": [], "snapshot": null}
	await session.comment("Check the cover\nand the drain", viewpoint)
	var params: Dictionary = _sent[0]["params"]
	assert_str(String(params["text"])).is_equal("Check the cover\nand the drain")
	assert_dict(params["viewpoint"]).is_equal(viewpoint)


func test_deleting_the_open_topic_closes_it() -> void:
	var session := _session()
	await session.open_topic(TOPIC_A)
	await session.delete_topics(PackedStringArray([TOPIC_A]))
	assert_str(session.open_id()).is_empty()
	assert_array((_sent.filter(func(e: Dictionary) -> bool: return e["method"] == "review.delete")[0]["params"] as Dictionary)["ids"]) \
		.is_equal([TOPIC_A])


func test_a_snapshot_is_read_once_and_kept() -> void:
	var session := _session()
	var png := Image.create(4, 4, false, Image.FORMAT_RGB8).save_png_to_buffer()
	var reply := ChecksFakes.envelope("res", {})
	reply.blobs = {"png": png}
	_replies["review.snapshot"] = reply
	var texture := await session.snapshot_texture(SHA)
	assert_object(texture).is_not_null()
	assert_bool(await session.snapshot(SHA) == png).is_true()
	assert_int(_count("review.snapshot")).is_equal(1)
	assert_bool(session.is_snapshot_cached(SHA)).is_true()


# --- the export -----------------------------------------------------------------------------------------------------

func test_the_export_is_a_job_with_its_progress_and_cancel() -> void:
	var session := _session()
	_gate["review.export_bcf"] = 6
	var states: Array = []
	session.export_changed.connect(func() -> void: states.append([session.is_exporting(), session.export_progress()]))
	session.export_bcf("/projects/review.bcf", null, true, false)
	await get_tree().process_frame
	assert_bool(session.is_exporting()).is_true()
	var job := String(_sent[0]["params"]["job_id"])
	assert_str(job).is_not_empty()
	assert_dict(_sent[0]["params"]).contains_key_value("include_open_issues", true)
	assert_object(await session.export_bcf("/projects/other.bcf", null, false, false)).is_null()
	Backend.job_progress.emit(job, {"done": 3, "total": 7})
	Backend.job_progress.emit("another-job", {"done": 1, "total": 1})
	assert_that(session.export_progress()).is_equal(Vector2i(3, 7))
	await session.cancel_export()
	assert_array(_methods()).contains(["job.cancel"])
	for frame in 10:
		await get_tree().process_frame
	assert_bool(session.is_exporting()).is_false()
	assert_bool(states.size() >= 3).is_true()


func test_a_project_switch_forgets_the_topics() -> void:
	var session := _session()
	await session.refresh()
	await session.open_topic(TOPIC_A)
	session.reset()
	assert_int(session.topics().size()).is_equal(0)
	assert_str(session.open_id()).is_empty()
	assert_bool(session.is_snapshot_cached(SHA)).is_false()

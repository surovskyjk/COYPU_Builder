extends GdUnitTestSuite
## The client's copy of the checks (T-190): the full result, the live results of design replies merged over it, staleness, the open
## counts, the order and the filters, the run as a job, notes and the sentences. Every result here is a fake the test writes; the
## session evaluates no rule.

const DESIGN_A := "design-a"
const DESIGN_B := "design-b"

var _sent: Array[Dictionary] = []
var _replies := {}
var _saved_alignments: Array[Dictionary] = []


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_saved_alignments = Session._alignments.duplicate()
	var alignments: Array[Dictionary] = [
		{"alignment_id": DESIGN_A, "name": "Alpha", "mode": "heavy_rail"},
		{"alignment_id": DESIGN_B, "name": "Bravo", "mode": "light_rail_tram"},
	]
	Session._alignments = alignments


func after_test() -> void:
	Session._alignments = _saved_alignments


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params})
	await get_tree().process_frame
	var reply: Variant = _replies.get(method)
	if reply is Callable:
		return (reply as Callable).call(params)
	if reply is IpcEnvelope:
		return reply
	return ChecksFakes.envelope("res", {})


func _session() -> ChecksSession:
	var checks := ChecksSession.new()
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(_fake)
	add_child(checks)
	auto_free(checks)
	return checks


func _base(checks: ChecksSession, issues: Array, revision: int, stale := false) -> void:
	checks.apply_issues({"issues": issues, "not_checked": [], "revision": revision, "stale": stale, "packs": []})


func _ids(list: Array[Dictionary]) -> Array:
	return list.map(func(item: Dictionary) -> String: return String(item["id"]))


# --- live results (contract item 5) ------------------------------------------------------------------------------------------

## A design command's reply replaces at once the issues of its span: the issue in the edited range goes, the new one comes in, an
## issue of the same design outside the range and one of another design stay.
func test_a_design_reply_s_live_checks_replace_that_span_at_once() -> void:
	var checks := _session()
	_base(checks, [
		ChecksFakes.issue("in-range", DESIGN_A, 100.0, 200.0), ChecksFakes.issue("outside", DESIGN_A, 900.0, 950.0), ChecksFakes.issue("other", DESIGN_B, 100.0, 200.0),
	], 5)
	var merged := checks.apply_reply("design.edit", {
		"design_id": DESIGN_A, "revision": 6,
		"spans": [{"alignment_id": DESIGN_A, "before_start": 50.0, "before_end": 300.0, "after_start": 50.0, "after_end": 300.0, "delta": 0.0}],
		"checks": {"issues_in_span": [ChecksFakes.issue("new", DESIGN_A, 120.0, 180.0)], "not_checked": []},
	})
	assert_bool(merged).is_true()
	assert_array(_ids(checks.issues())).contains_exactly_in_any_order(["new", "outside", "other"])
	assert_int(checks.live_merges()).is_equal(1)


## T-203: a placement, generator or structure command's reply is merged as a design command's is, over the station ranges it names in
## `checks.ranges`: the gauge issue of the moved mast goes, an issue of the same design outside the ranges stays, and the reply's new
## clash comes in.
func test_an_object_command_s_live_checks_replace_the_ranges_it_checked() -> void:
	var checks := _session()
	_base(checks, [ChecksFakes.gauge_issue("gauge", "mast", DESIGN_A, 300.0, 300.5), ChecksFakes.issue("far", DESIGN_A, 900.0, 950.0)], 5)
	for method: String in ["object.move", "generator.run", "structure.set"]:
		assert_bool(ChecksSession.carries_checks(method)).is_true()
	assert_bool(ChecksSession.carries_checks("project.save")).is_false()
	var merged := checks.apply_reply("object.move", {
		"ids": ["mast"], "revision": 6,
		"checks": {
			"issues_in_span": [ChecksFakes.clash_issue("clash", "mast", "other", DESIGN_A, 301.0, 301.2)], "not_checked": [],
			"ranges": [{"design_id": DESIGN_A, "s_from": 299.0, "s_to": 302.0}],
		},
	})
	assert_bool(merged).is_true()
	assert_array(_ids(checks.issues())).contains_exactly_in_any_order(["clash", "far"])
	var patch := ChecksSession.patch_of("object.move", {"revision": 7, "checks": {"ranges": [{"design_id": DESIGN_B, "s_from": 1.0, "s_to": 2.0}]}})
	assert_array(patch["ranges"]).is_equal([[DESIGN_B, 1.0, 2.0]])
	assert_array(patch["whole"]).is_empty()
	assert_dict(ChecksSession.patch_of("object.move", {"revision": 7, "checks": {"ranges": []}})).is_empty()


## T-199 item 13: a junction command's reply carries `spans` and `checks` as a design command's does, so its live checks replace the
## ranges it checked, and the issues outside them stay. Its `junction.list` read carries none and merges nothing.
func test_a_junction_command_s_live_checks_replace_the_ranges_it_checked() -> void:
	var checks := _session()
	_base(checks, [ChecksFakes.issue("old", DESIGN_A, 300.0, 301.0), ChecksFakes.issue("far", DESIGN_A, 900.0, 950.0)], 5)
	for method: String in ["junction.place", "junction.set", "junction.delete"]:
		assert_bool(ChecksSession.carries_checks(method)).is_true()
	assert_bool(checks.apply_reply("junction.list", {"revision": 5, "junctions": []})).is_false()
	assert_int(checks.live_merges()).is_equal(0)
	var merged := checks.apply_reply("junction.place", {
		"revision": 6,
		"spans": [{"alignment_id": DESIGN_A, "after_start": 299.0, "after_end": 302.0}],
		"checks": {
			"issues_in_span": [ChecksFakes.issue("new", DESIGN_A, 300.5, 300.8)], "not_checked": [],
			"ranges": [{"design_id": DESIGN_A, "s_from": 299.0, "s_to": 302.0}],
		},
	})
	assert_bool(merged).is_true()
	assert_array(_ids(checks.issues())).contains_exactly_in_any_order(["new", "far"])
	assert_int(checks.live_merges()).is_equal(1)


## A reply that checked the whole design (a create, a line speed: no spans) replaces every issue on that design's stations.
func test_a_reply_without_spans_replaces_the_whole_design() -> void:
	var checks := _session()
	_base(checks, [ChecksFakes.issue("a1", DESIGN_A, 100.0, 200.0), ChecksFakes.issue("a2", DESIGN_A, 900.0, 950.0), ChecksFakes.issue("b1", DESIGN_B, 0.0, 1.0)], 5)
	checks.apply_reply("design.set_line_speed", {
		"design_id": DESIGN_A, "revision": 6, "line_speed_kmh": 150.0,
		"checks": {"issues_in_span": [ChecksFakes.issue("speed", DESIGN_A, 400.0, 500.0, "error", "cant_deficiency.max")], "not_checked": []},
	})
	assert_array(_ids(checks.issues())).contains_exactly_in_any_order(["speed", "b1"])


## A reply of a revision the full result already covers changes nothing; a reply without `checks` changes nothing either.
func test_an_old_reply_or_one_without_checks_is_not_merged() -> void:
	var checks := _session()
	_base(checks, [ChecksFakes.issue("a1", DESIGN_A, 100.0, 200.0)], 7)
	var old := checks.apply_reply("design.edit", {
		"design_id": DESIGN_A, "revision": 7,
		"spans": [{"alignment_id": DESIGN_A, "before_start": 0.0, "before_end": 300.0, "after_start": 0.0, "after_end": 300.0, "delta": 0.0}],
		"checks": {"issues_in_span": [], "not_checked": []},
	})
	assert_bool(old).is_false()
	assert_bool(checks.apply_reply("design.edit", {"design_id": DESIGN_A, "revision": 8})).is_false()
	assert_array(_ids(checks.issues())).is_equal(["a1"])


## A full result of a later revision drops the patches before it: the full result is what shows.
func test_a_newer_full_result_drops_the_patches_it_covers() -> void:
	var checks := _session()
	_base(checks, [ChecksFakes.issue("a1", DESIGN_A, 100.0, 200.0)], 5)
	checks.apply_reply("design.edit", {
		"design_id": DESIGN_A, "revision": 6,
		"spans": [{"alignment_id": DESIGN_A, "before_start": 0.0, "before_end": 300.0, "after_start": 0.0, "after_end": 300.0, "delta": 0.0}],
		"checks": {"issues_in_span": [ChecksFakes.issue("live", DESIGN_A, 150.0, 160.0)], "not_checked": []},
	})
	_base(checks, [ChecksFakes.issue("full", DESIGN_A, 10.0, 20.0)], 6)
	assert_array(_ids(checks.issues())).is_equal(["full"])


## A deleted design's issues go with it.
func test_a_deleted_design_s_issues_go() -> void:
	var checks := _session()
	_base(checks, [ChecksFakes.issue("a1", DESIGN_A, 100.0, 200.0), ChecksFakes.issue("b1", DESIGN_B, 0.0, 1.0)], 5)
	checks.apply_reply("design.delete", {"design_id": DESIGN_A, "revision": 6, "checks": {"issues_in_span": [], "not_checked": []}})
	assert_array(_ids(checks.issues())).is_equal(["b1"])


## Undo takes the newest change's live issues back and redo returns them; a change with no live checks between them is stepped over
## in its turn.
func test_undo_takes_the_live_issues_back_and_redo_returns_them() -> void:
	var checks := _session()
	_base(checks, [ChecksFakes.issue("base", DESIGN_A, 100.0, 200.0)], 5)
	checks.apply_reply("design.edit", {
		"design_id": DESIGN_A, "revision": 6,
		"spans": [{"alignment_id": DESIGN_A, "before_start": 50.0, "before_end": 300.0, "after_start": 50.0, "after_end": 300.0, "delta": 0.0}],
		"checks": {"issues_in_span": [ChecksFakes.issue("live", DESIGN_A, 120.0, 180.0)], "not_checked": []},
	})
	checks.apply_reply("entity.set_status", {"revision": 7})
	assert_array(_ids(checks.issues())).is_equal(["live"])
	checks.apply_reply("history.undo", {"revision": 8, "cursor": 1})
	assert_array(_ids(checks.issues())).is_equal(["live"])
	checks.apply_reply("history.undo", {"revision": 9, "cursor": 0})
	assert_array(_ids(checks.issues())).is_equal(["base"])
	checks.apply_reply("history.redo", {"revision": 10, "cursor": 1})
	assert_array(_ids(checks.issues())).is_equal(["live"])
	assert_bool(checks.is_stale()).is_true()


## `checks.updated` makes the session read `checks.issues` again.
func test_checks_updated_reads_the_issues_again() -> void:
	var checks := _session()
	_replies["checks.issues"] = ChecksFakes.envelope("res", {"issues": [ChecksFakes.issue("x", DESIGN_A, 1.0, 2.0)], "revision": 3, "stale": false, "packs": []})
	var event := IpcEnvelope.new()
	event.type = "evt"
	event.method = "checks.updated"
	event.result = {"revision": 3, "counts_by_severity": {"error": 1}}
	Backend.event_received.emit(event)
	await await_millis(100)
	assert_array(_sent.map(func(sent: Dictionary) -> String: return sent["method"])).contains(["checks.issues"])
	assert_array(_ids(checks.issues())).is_equal(["x"])


# --- staleness (contract item 1, acceptance criterion 2) -------------------------------------------------------------------------

## The result is stale until a run of the current revision is read: a later revision makes it stale again.
func test_stale_clears_when_the_current_revision_s_run_is_read() -> void:
	var checks := _session()
	assert_bool(checks.is_stale()).is_true()
	_base(checks, [], 4, false)
	assert_bool(checks.is_stale()).is_false()
	checks.apply_reply("entity.set_status", {"revision": 5})
	assert_bool(checks.is_stale()).is_true()
	_base(checks, [], 5, true)
	assert_bool(checks.is_stale()).is_true()
	_base(checks, [], 5, false)
	assert_bool(checks.is_stale()).is_false()


# --- counts, order, filters (acceptance criterion 4) ---------------------------------------------------------------------------

## An accepted issue is not counted as open; the others count by severity.
func test_accepted_issues_are_not_counted_as_open() -> void:
	var checks := _session()
	var accepted := ChecksFakes.issue("acc", DESIGN_A, 1.0, 2.0)
	accepted["accepted"] = true
	_base(checks, [ChecksFakes.issue("e", DESIGN_A, 5.0, 6.0), ChecksFakes.issue("w", DESIGN_A, 5.0, 6.0, "warning"), accepted, ChecksFakes.issue("i", DESIGN_B, 1.0, 2.0, "info")], 3)
	assert_dict(checks.open_counts()).is_equal({"error": 1, "warning": 1, "info": 1})
	var lines := 0
	for sentence: String in checks.findings().values():
		lines += sentence.split("\n").size()
	assert_int(lines).is_equal(2)  # T-349: one line for the error and one for the warning, none for the note or the accepted one
	assert_int(checks.open_count()).is_equal(3)


## Rows sort by severity, then the object's name, then station; accepted issues go last whatever their severity.
func test_issues_sort_by_severity_object_and_station_with_accepted_last() -> void:
	var checks := _session()
	var accepted := ChecksFakes.issue("accepted-error", DESIGN_A, 1.0, 2.0)
	accepted["accepted"] = true
	_base(checks, [
		ChecksFakes.issue("info-a", DESIGN_A, 1.0, 2.0, "info"), accepted, ChecksFakes.issue("error-b-10", DESIGN_B, 10.0, 11.0),
		ChecksFakes.issue("error-a-50", DESIGN_A, 50.0, 51.0), ChecksFakes.issue("error-a-5", DESIGN_A, 5.0, 6.0), ChecksFakes.issue("warning-a", DESIGN_A, 1.0, 2.0, "warning"),
	], 3)
	assert_array(_ids(checks.issues())).is_equal(["error-a-5", "error-a-50", "error-b-10", "warning-a", "info-a", "accepted-error"])


## The filters keep the issues of one mode, family, severity or object.
func test_the_filters_keep_one_mode_family_severity_or_object() -> void:
	var spacing := ChecksFakes.issue("spacing", DESIGN_B, 1.0, 2.0, "warning", "track_spacing.min")
	spacing["family"] = "clearance"
	spacing["objects"] = [DESIGN_B, DESIGN_A]
	var list: Array[Dictionary] = [ChecksFakes.issue("a", DESIGN_A, 1.0, 2.0), ChecksFakes.issue("b", DESIGN_B, 1.0, 2.0, "info"), spacing]
	assert_array(_ids(ChecksSession.filter_issues(list, {"mode": "heavy_rail"}))).is_equal(["a"])
	assert_array(_ids(ChecksSession.filter_issues(list, {"family": "clearance"}))).is_equal(["spacing"])
	assert_array(_ids(ChecksSession.filter_issues(list, {"severity": "info"}))).is_equal(["b"])
	assert_array(_ids(ChecksSession.filter_issues(list, {"object": DESIGN_A}))).is_equal(["a", "spacing"])
	assert_array(_ids(ChecksSession.filter_issues(list, {"mode": "light_rail_tram", "severity": "warning"}))).is_equal(["spacing"])


# --- the run as a job (acceptance criterion 2) --------------------------------------------------------------------------------------

## "Run checks" sends `checks.run` with a job id, shows the progress, and then reads the counts of the new result.
func test_a_run_shows_its_progress_then_reads_the_new_result() -> void:
	var checks := _session()
	checks._active = [{"mode": "heavy_rail", "hash": "ab", "name": "p"}]
	var progress_seen: Array[Vector2i] = []
	_replies["checks.run"] = func(params: Dictionary) -> IpcEnvelope:
		Backend.job_progress.emit(String(params["job_id"]), {"job_id": params["job_id"], "phase": "designs", "done": 1, "total": 2})
		progress_seen.append(checks.progress())
		return ChecksFakes.envelope("res", {"revision": 9, "counts_by_severity": {"error": 1}, "issue_count": 1})
	_replies["checks.issues"] = ChecksFakes.envelope("res", {"issues": [ChecksFakes.issue("r", DESIGN_A, 1.0, 2.0)], "revision": 9, "stale": false, "packs": []})
	await checks.run_checks()
	assert_str(String(_sent[0]["method"])).is_equal("checks.run")
	assert_str(String(_sent[0]["params"]["job_id"])).is_not_empty()
	assert_array(progress_seen).is_equal([Vector2i(1, 2)])
	assert_bool(checks.is_running()).is_false()
	assert_int(checks.revision()).is_equal(9)
	assert_dict(checks.open_counts()).is_equal({"error": 1, "warning": 0, "info": 0})


## A cancelled run ends with E_CANCELLED and the previous result stays as it was.
func test_a_cancelled_run_keeps_the_previous_result() -> void:
	var checks := _session()
	_base(checks, [ChecksFakes.issue("old", DESIGN_A, 1.0, 2.0)], 4)
	_replies["checks.run"] = ChecksFakes.envelope("err", {}, {"code": "E_CANCELLED", "message": "cancelled"})
	var reply := await checks.run_checks()
	assert_bool(Backend.is_cancelled(reply)).is_true()
	assert_str(checks.last_error()).is_equal("E_CANCELLED")
	assert_array(_ids(checks.issues())).is_equal(["old"])
	assert_int(checks.revision()).is_equal(4)
	assert_bool(_sent.any(func(sent: Dictionary) -> bool: return sent["method"] == "checks.issues")).is_false()


## While the revision moves with a pack active, the full run starts by itself after the delay.
func test_the_full_run_starts_by_itself_after_the_revision_moves() -> void:
	var checks := _session()
	checks._active = [{"mode": "heavy_rail", "hash": "ab", "name": "p"}]
	_base(checks, [], 4)
	checks.set_auto_run_delay(0.05)
	checks.apply_reply("design.edit", {
		"design_id": DESIGN_A, "revision": 5,
		"spans": [{"alignment_id": DESIGN_A, "before_start": 0.0, "before_end": 1.0, "after_start": 0.0, "after_end": 1.0, "delta": 0.0}],
		"checks": {"issues_in_span": [], "not_checked": []},
	})
	await await_millis(400)
	assert_bool(_sent.any(func(sent: Dictionary) -> bool: return sent["method"] == "checks.run")).is_true()


# --- notes (contract item 6) --------------------------------------------------------------------------------------------------------

## A note sends `checks.note`, and the issue takes the note and the acceptance from the reply.
func test_a_note_is_sent_and_the_issue_takes_it() -> void:
	var checks := _session()
	_base(checks, [ChecksFakes.issue("n", DESIGN_A, 1.0, 2.0)], 4)
	_replies["checks.note"] = ChecksFakes.envelope("res", {"issue_id": "n", "revision": 5, "removed": false})
	await checks.note("n", "agreed with the owner", true)
	assert_dict(_sent[0]).is_equal({"method": "checks.note", "params": {"issue_id": "n", "text": "agreed with the owner", "accepted": true}})
	assert_str(String(checks.issue("n")["note"])).is_equal("agreed with the owner")
	assert_bool(bool(checks.issue("n")["accepted"])).is_true()
	assert_int(checks.open_count()).is_equal(0)


# --- packs ---------------------------------------------------------------------------------------------------------------------------

## Activating an example pack is one `rules.set_active` of its hash for the mode; clearing sends a null hash.
func test_activating_and_clearing_a_pack_send_one_command_each() -> void:
	var checks := _session()
	_replies["rules.list"] = ChecksFakes.envelope("res", {"packs": [], "active": [{"mode": "heavy_rail", "hash": "abc", "name": "x"}]})
	await checks.set_active_pack("heavy_rail", "abc")
	await checks.set_active_pack("heavy_rail", "")
	var sets := _sent.filter(func(sent: Dictionary) -> bool: return sent["method"] == "rules.set_active")
	assert_array(sets.map(func(sent: Dictionary) -> Dictionary: return sent["params"])).is_equal(
		[{"mode": "heavy_rail", "hash": "abc"}, {"mode": "heavy_rail", "hash": null}])
	assert_str(checks.active_hash("heavy_rail")).is_equal("abc")


# --- the texts --------------------------------------------------------------------------------------------------------------------

## The sentence comes from the key and the arguments, never from the backend's English; the value, the limit and the range are the
## result's own numbers with units.
func test_the_sentence_value_and_range_come_from_the_key_and_arguments() -> void:
	var item := ChecksFakes.issue("s", DESIGN_A, 3530.0, 3740.25, "error", "cant_deficiency.max")
	item["args"] = {"design": DESIGN_A, "pi": 3, "speed_kmh": 150.0}
	item["unit"] = "mm"
	item["value"] = 131.4
	item["limit"] = 100.0
	assert_str(ChecksSession.sentence(item)).is_equal("The cant deficiency at PI 3 at 150 km/h is above the maximum")
	assert_str(ChecksSession.value_text(item)).is_equal("131 mm, limit 100 mm")
	assert_str(ChecksSession.range_text(item)).is_equal("km 3.530 – km 3.740")
	var unknown := ChecksFakes.issue("u", DESIGN_A, null, null, "error", "made_up.check")
	assert_str(ChecksSession.sentence(unknown)).is_equal("english")
	assert_str(ChecksSession.range_text(unknown)).is_empty()


## T-203: an object check's sentence names its objects and its design, and says when the pack gives no widening; its objects are the
## ones its arguments name, and its checks have their own titles.
func test_an_object_check_s_sentence_names_its_objects_and_says_when_the_outline_is_not_widened() -> void:
	ChecksSession.set_object_labels(func(id: String) -> String: return "Mast 7" if id == "mast" else "")
	var gauge := ChecksFakes.gauge_issue("g", "mast", DESIGN_A, 1234.0, 1235.0)
	assert_str(ChecksSession.sentence(gauge)).is_equal("Mast 7 comes too close to the gauge of Alpha at km 1.234")
	assert_str(ChecksSession.value_text(gauge)).is_equal("−0.050 m, limit 0.1 m")
	var plain := ChecksFakes.gauge_issue("p", "mast", DESIGN_A, 1234.0, 1235.0, 0)
	assert_str(ChecksSession.sentence(plain)).contains("the outline is not widened")
	var clash := ChecksFakes.clash_issue("c", "mast", "0123456789abcdef", DESIGN_A, 10.0, 10.2)
	assert_str(ChecksSession.sentence(clash)).is_equal("Mast 7 and 01234567 overlap")
	assert_array(ChecksSession.issue_objects(clash)).is_equal(["mast", "0123456789abcdef"])
	assert_array(ChecksSession.issue_objects(gauge)).is_equal(["mast"])
	assert_array(ChecksSession.issue_objects(ChecksFakes.issue("r", DESIGN_A, 1.0, 2.0))).is_empty()
	assert_str(ChecksSession.check_title("clearance.gauge")).is_equal("Gauge clearance")
	assert_str(ChecksSession.check_title("clash.objects")).is_equal("Object clashes")
	# T-270: a street crossing over another junction has its own check, title and sentence.
	assert_str(ChecksSession.check_title("junction.street_crossing_overlap")).is_equal("Street crossings over junctions")
	assert_str(ChecksSession.template_of("check.junction.street_crossing_overlap")).is_equal("A street crossing overlaps another junction")
	ChecksSession.set_object_labels(Callable())


## The severities' colours: error is T-144's over-the-limit red, warning its amber, info a blue.
func test_the_severity_colours_are_red_amber_and_blue() -> void:
	assert_object(ChecksSession.severity_colour("error")).is_equal(TrackDiagnostics.OVER_COLOUR)
	assert_object(ChecksSession.severity_colour("warning")).is_equal(TrackDiagnostics.AMBER_COLOUR)
	var info := ChecksSession.severity_colour("info")
	assert_bool(info.b > info.r and info.b > info.g).is_true()

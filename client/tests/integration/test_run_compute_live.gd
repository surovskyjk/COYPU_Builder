extends GdUnitTestSuite
## T-170 B2, live: Compute runs against the real backend on the Kralupy archive. The computed runs reach `Session.runs()` with their
## origin and revision and play as an imported run does; an edit marks them stale through the client's own refresh; a new compute clears
## the mark; and a cancel ends a compute with `E_CANCELLED` and leaves the runs as they were.
##
## Tests run in declaration order and share the project of the first test. `after()` always shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _CANCEL_LIMIT_MS := 1000.0
const _CANCELS := 10
const _REFRESH_TIMEOUT_SEC := 10.0
const _COYPU_FIXTURE_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"

var _alignment_id := ""
var _progress: Array = []


func before() -> void:
	Backend.start()
	await _await_state(Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Backend.shutdown()


func _await_state(target: Backend.State, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while Backend.state() != target and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return Backend.state() == target


func _require_ready() -> bool:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return false
	return true


func _computed() -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for summary: Dictionary in Session.runs():
		if String(summary.get("origin", "")) == "computed":
			found.append(summary)
	return found


## Waits until every computed run of the mirror has `stale` equal to `wanted`, as the client's refresh after a change reads it.
func _await_stale(wanted: bool) -> bool:
	var elapsed := 0.0
	while elapsed < _REFRESH_TIMEOUT_SEC:
		var runs := _computed()
		var all := not runs.is_empty()
		for summary in runs:
			all = all and bool(summary.get("stale", false)) == wanted
		if all:
			return true
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return false


func _on_progress(job_id: String, progress: Dictionary) -> void:
	_progress.append([job_id, progress])


func test_compute_runs_publishes_the_computed_runs_into_the_mirror() -> void:
	if not _require_ready():
		return
	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")
	Session.set_project_info(project.result)  # the mirror reads its refreshes for this project only
	var fixture_path := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH)
	assert_bool(await Session.import_coypu(fixture_path)).is_true()
	_alignment_id = String(Session.alignments()[0]["alignment_id"])
	var imported := Session.runs().size()
	Backend.job_progress.connect(_on_progress)
	var job := Session.new_job_id()
	var reply := await Session.compute_runs(_alignment_id, job)
	Backend.job_progress.disconnect(_on_progress)
	assert_str(reply.type).append_failure_message(str(reply.error)).is_equal("res")
	var runs := _computed()
	assert_int(runs.size()).is_equal((reply.result["runs"] as Array).size())
	assert_int(runs.size()).is_greater(0)
	assert_int(Session.runs().size()).is_equal(imported + runs.size())
	for summary in runs:
		assert_bool(bool(summary["stale"])).is_false()
		assert_int(int(summary["revision"])).is_equal(int(reply.result["revision"]))
	var phases: Array = []
	for event: Array in _progress:
		if event[0] == job:
			phases.append(String((event[1] as Dictionary).get("phase", "")))
	assert_array(phases).append_failure_message("the compute's progress: %s" % str(_progress)).contains(["computing"])
	print("T-170 live compute: %d runs, engines %.2f s, child %.2f s" % [runs.size(), float(reply.result["engine_s"]), float(reply.result["child_s"])])


func test_a_computed_run_plays_from_its_table() -> void:
	if not _require_ready():
		return
	var runs := _computed()
	if runs.is_empty():
		fail("no computed run: see the first test")
		return
	var table := await Session.fetch_run_table(String(runs[0]["run_id"]))
	assert_object(table).is_not_null()
	assert_int(table.row_count()).is_greater(10)


func test_an_edit_marks_the_computed_runs_stale_and_a_new_compute_clears_the_mark() -> void:
	if not _require_ready():
		return
	var updated: Variant = await Session.update_alignment(_alignment_id, {"name": "Kralupy, renamed"})
	assert_object(updated).is_not_null()
	assert_bool(await _await_stale(true)).append_failure_message("the computed runs are not stale after the edit: %s" % str(_computed())).is_true()
	var reply := await Session.compute_runs(_alignment_id, Session.new_job_id())
	assert_str(reply.type).is_equal("res")
	assert_bool(await _await_stale(false)).append_failure_message("the computed runs are still stale after a new compute").is_true()
	await Session.update_alignment(_alignment_id, {"name": "Kralupy, renamed again"})
	assert_bool(await _await_stale(true)).append_failure_message("the second edit did not mark them stale").is_true()


## A compute of inputs the session does not hold (another tier) runs the engines in a child; a cancel ends it with `E_CANCELLED`, and the
## runs the mirror holds do not change. Ten computes are cancelled, each 0.1 s later into its child than the one before.
func test_a_cancel_ends_the_compute_and_leaves_the_runs() -> void:
	if not _require_ready():
		return
	var before := Session.runs().duplicate(true)
	var waits: Array[float] = []
	for attempt in _CANCELS:
		var job := Session.new_job_id()
		var pending := {"done": false, "reply": null}
		var send := func() -> void:
			pending["reply"] = await Backend.request("kinematics.compute", {"alignment_id": _alignment_id, "tiers": ["I130"], "job_id": job}, 600.0)
			pending["done"] = true
		send.call()
		await get_tree().create_timer(0.1 * float(attempt + 1)).timeout
		assert_bool(pending["done"]).append_failure_message("the compute ended before its cancel").is_false()
		var started := Time.get_ticks_msec()
		var cancelled := await Session.cancel_job(job)
		assert_str(cancelled.type).is_equal("res")
		while not pending["done"] and Time.get_ticks_msec() - started < 5000:
			await get_tree().create_timer(_POLL_STEP_SEC).timeout
		waits.append(float(Time.get_ticks_msec() - started))
		assert_bool(Backend.is_cancelled(pending["reply"])).append_failure_message(str(pending["reply"])).is_true()
	print("T-170 live cancel: the replies came %s ms after job.cancel" % str(waits))
	TimingBudget.assert_within_budget(self, waits, _CANCEL_LIMIT_MS, "a cancelled compute's reply", false)
	await Session.fetch_runs()
	assert_array(Session.runs()).is_equal(before)

extends GdUnitTestSuite
## T-255, live: the compute dialog against the real backend on the Kralupy archive. The dialog reads its choices with `coypu.scenarios`
## (the archive's two vehicles, the four cant tiers, the patterns), its count line says how many runs the choice makes, and its Compute
## publishes exactly those runs into the mirror, each with the chosen tier, pattern and direction, and closes.
##
## `after()` always shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _COYPU_FIXTURE_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC


func after() -> void:
	Session._drop_project_caches()
	Session.set_import_coypu_result({})
	Backend.shutdown()


func test_a_compute_through_the_dialog_makes_the_runs_its_count_line_names() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")
	Session.set_project_info(project.result)
	var fixture_path := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH)
	assert_bool(await Session.import_coypu(fixture_path)).is_true()
	var alignment_id := String(Session.alignments()[0]["alignment_id"])
	var imported := Session.runs().size()

	var dialog := RunComputeDialog.new()
	add_child(dialog)
	auto_free(dialog)
	var compute := RunCompute.new()
	compute.setup(null)
	dialog.setup(compute)
	await dialog.open_for(alignment_id)
	assert_str(dialog.error_text()).is_empty()
	assert_int(dialog.vehicle_boxes().size()).is_equal(2)
	for box in dialog.vehicle_boxes():
		assert_str(box.text).ends_with("from the archive")
	var tiers := PackedStringArray()
	for box in dialog.tier_boxes():
		tiers.append(box.text)
	assert_array(Array(tiers)).is_equal(["I100", "I130", "I150", "K"])
	assert_bool(dialog.preset_button().visible).append_failure_message("the fixture has no scenario matrix").is_false()

	dialog.set_form({"tiers": ["I130", "I150"], "directions": [1, -1], "pattern": "Os"})
	var form := dialog.collect_form()
	var scenarios := Session.scenarios(alignment_id)
	var expected := RunComputeDialog.run_count(scenarios.get("vehicles", []), form["vehicle_ids"], form["tiers"], form["directions"])
	assert_str(dialog.count_line()).starts_with("This makes %s runs" % Fmt.count(expected))
	var reply := await dialog.run_compute()
	assert_object(reply).is_not_null()
	assert_str(reply.type).append_failure_message(str(reply.error)).is_equal("res")
	assert_bool(dialog.visible).is_false()
	var computed: Array[Dictionary] = []
	for summary: Dictionary in Session.runs():
		if String(summary.get("origin", "")) == "computed":
			computed.append(summary)
	assert_int(computed.size()).is_equal(expected)
	assert_int(Session.runs().size()).is_equal(imported + expected)
	var identities := {}
	for summary in computed:
		assert_array(["I130", "I150"]).contains([String(summary["tier"])])
		assert_str(String(summary["pattern"])).is_equal("Os")
		identities["%s %s %d" % [summary["trainset_id"], summary["tier"], int(summary["direction"])]] = true
	assert_int(identities.size()).append_failure_message("each run has its own identity").is_equal(expected)
	print("T-255 live dialog compute: %d runs, child %.2f s" % [expected, float(reply.result.get("child_s", 0.0))])

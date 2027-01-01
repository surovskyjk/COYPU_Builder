extends GdUnitTestSuite
## The checks against the real backend in the real scene (T-190, acceptance criteria 1, 2 and 3). The Kralupy project is opened, its
## alignment derived into a design, and a pack made from the example heavy-rail pack with `radius.min` raised to 400 m in every band is
## imported and made active: Kralupy's PI 4 (R 363.5 m) breaks it.
##
## Criterion 1 reads the live result alone: the full run is held off, so what the list, the overlay and the Checks band show after the
## drag of PI 4 is the drag's reply. A drag keeps the radius, so the pre-drag design breaks the limit too; undo takes the drag's live
## issues back, and with the full run held off nothing else puts them back.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _COYPU_FIXTURE_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _EXAMPLE_PACK_RELATIVE_PATH := "../backend/packages/design/src/coypu_design/rules/catalogue/example_heavy_rail.yaml"
const _MAIN_SCENE_PATH := "res://scene/main.tscn"
const _SHARP_PI := 4
const _RAISED_RADIUS := "radius.min: 400 m"
const _LIVE_LIMIT_MS := 300.0
const _LIVE_SAMPLES := 10
const _MODE := "heavy_rail"

var _main: Node
var _design_id := ""
var _previous_window := Vector2i.ZERO
var _hovered: Array = []


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC


func after() -> void:
	if is_instance_valid(_main):
		_main.queue_free()
	if _previous_window != Vector2i.ZERO:
		get_window().size = _previous_window
	Backend.shutdown()


## The example heavy-rail pack under another name, with every band's `radius.min` raised to 400 m.
static func raised_pack() -> String:
	var path := ProjectSettings.globalize_path("res://").path_join(_EXAMPLE_PACK_RELATIVE_PATH).simplify_path()
	var text := FileAccess.get_file_as_string(path)
	text = text.replace("name: example heavy rail", "name: raised radius test")
	for radius: String in ["radius.min: 250 m", "radius.min: 500 m", "radius.min: 1000 m"]:
		text = text.replace(radius, _RAISED_RADIUS)
	return text


func _frames(count: int) -> void:
	for _frame in count:
		await get_tree().process_frame


## Coroutine. The main scene on the Kralupy project, the design derived and opened in the editor, the raised pack active with the full
## run held off, and the issue list shown. Made once for the suite.
func _scene() -> bool:
	if is_instance_valid(_main):
		return true
	if Backend.state() != Backend.State.READY:
		fail("the backend did not start")
		return false
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	_previous_window = get_window().size
	get_window().size = Vector2i(1600, 900)
	_main = (load(_MAIN_SCENE_PATH) as PackedScene).instantiate()
	get_tree().root.add_child(_main)
	var fixture := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH)
	assert_bool(await Session.import_coypu(fixture)).append_failure_message("Session.import_coypu failed").is_true()
	var elapsed := 0.0
	while not _main.is_scene_ready() and elapsed < _READY_TIMEOUT_SEC * 4.0:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	var shell: UiShell = _main.shell()
	shell.apply_preset(&"engineering")
	var checks := shell.checks()
	checks.set_auto_run_delay(-1.0)
	var editor: AlignmentEditor = _main.alignment_editor()
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)):
			continue
		Session.selection().select(SelectionState.KIND_ALIGNMENT, String(entry["alignment_id"]))
		await editor.derive_selected()
		if Session.selection().id() != String(entry["alignment_id"]):
			_design_id = Session.selection().id()
			break
	if _design_id.is_empty():
		fail("no design could be derived")
		return false
	var imported := await checks.import_pack(raised_pack(), _MODE)
	assert_str(imported.type).append_failure_message(str(imported.error)).is_equal("res")
	assert_str(checks.active_hash(_MODE)).is_equal(String(imported.result["hash"]))
	assert_bool(await editor.enter(_design_id)).is_true()
	# Integration 7: the Checks band is drawn only while its strip shows, so the Profile tab is chosen here, not left to edit mode.
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
	var profile := shell.profile_panel()
	elapsed = 0.0
	while profile.bands_serial() == 0 and elapsed < 10.0:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	shell.show_issue_list(true)
	var camera_manager: CameraManager = _main.camera_manager()
	var target := editor.session().world_position64(_SHARP_PI)
	camera_manager.fly_to(target)
	var waited := 0
	while Origin.length64(Origin.diff64(camera_manager.focus_point64(), target)) > 1.0 and waited < 600:
		await get_tree().process_frame
		waited += 1
	return true


func _radius_issue(list: Array[Dictionary]) -> Dictionary:
	for item: Dictionary in list:
		if String(item.get("check", "")) == "radius.min" and int(item.get("args", {}).get("pi", -1)) == _SHARP_PI:
			return item
	return {}


func _ids_of(items: Array) -> Array:
	return items.map(func(item: Dictionary) -> String: return String(item["id"]))


## Integration 7: which of the three show the radius issue of PI 4, for a failure message.
func _where_shown(checks: ChecksSession) -> String:
	var id := String(_radius_issue(checks.issues()).get("id", ""))
	if id.is_empty():
		return "the checks hold no radius issue of PI %d" % _SHARP_PI
	return "list %s, overlay %s, band %s (the band strip shows %s)" % [
		not _radius_issue(_main.shell().issue_list().shown()).is_empty(), _ids_of(_main.issue_overlay().drawn_items()).has(id),
		_ids_of(_main.limit_bands().drawn_spans()).has(id), _main.limit_bands().strip().is_visible_in_tree(),
	]


## Coroutine. Integration 7: waits until the design's frame table has stayed the same for 10 frames (at most 2 s), so a station read
## from it is the one the scene uses after the drag's reply.
func _settled_table(design_id: String) -> AlignmentTable:
	var table: AlignmentTable = _main.checked_table(design_id)
	var same := 0
	var started := Time.get_ticks_msec()
	while same < 10 and Time.get_ticks_msec() - started < 2000:
		await get_tree().process_frame
		var now: AlignmentTable = _main.checked_table(design_id)
		same = same + 1 if now == table else 0
		table = now
	return table


## Whether the radius issue of PI 4 shows in all three: the list's rows, the overlay and the Checks band. Returns its id or "".
func _shown_everywhere() -> String:
	var shell: UiShell = _main.shell()
	var item := _radius_issue(shell.issue_list().shown())
	if item.is_empty():
		return ""
	var id := String(item["id"])
	if not _ids_of(_main.issue_overlay().drawn_items()).has(id):
		return ""
	if not _ids_of(_main.limit_bands().drawn_spans()).has(id):
		return ""
	return id


## Acceptance criterion 1: the drag of PI 4 commits, and within the commit's 300 ms the radius issue is in the list, its band is over the
## curve's range in the view, and the Checks band shows it; undo takes all three away.
func test_a_drag_shows_its_live_issue_in_the_list_the_view_and_the_band_and_undo_removes_them() -> void:
	if not await _scene():
		return
	var shell: UiShell = _main.shell()
	var checks := shell.checks()
	var editor: AlignmentEditor = _main.alignment_editor()
	var tool := editor.tool()
	var samples: Array = []
	# The drag and its undo, _LIVE_SAMPLES times: the time is judged by its median and tail, not by one sample (F126).
	for sample in _LIVE_SAMPLES:
		assert_dict(_radius_issue(checks.issues())).append_failure_message("the issue showed before drag %d" % sample).is_empty()
		var merges := checks.live_merges()
		tool.begin(_design_id, _SHARP_PI, editor.session().plan_e(_SHARP_PI), editor.session().plan_n(_SHARP_PI), true)
		tool.set_pointer(Vector2(0.5, 0.0), Vector2.ZERO)
		var started := Time.get_ticks_usec()
		editor._on_released(Vector2.ZERO)
		var shown := ""
		while Time.get_ticks_usec() - started < 2_000_000:
			await get_tree().process_frame
			shown = _shown_everywhere()
			if not shown.is_empty():
				break
		samples.append(float(Time.get_ticks_usec() - started) / 1000.0)
		assert_str(shown).append_failure_message("the issue did not show in all three: %s" % _where_shown(checks)).is_not_empty()
		if shown.is_empty():
			return
		assert_int(checks.live_merges()).is_greater(merges)
		var issue := checks.issue(shown)
		var band: Dictionary = _main.limit_bands().drawn_spans().filter(func(span: Dictionary) -> bool: return span["id"] == shown)[0]
		assert_float(float(band["s_from"])).is_equal(float(issue["s_from"]))
		assert_float(float(band["s_to"])).is_equal(float(issue["s_to"]))
		assert_bool(checks.is_stale()).is_true()

		assert_bool(await Session.undo()).is_true()
		await _frames(4)
		assert_dict(_radius_issue(shell.issue_list().shown())).append_failure_message("undo left the row").is_empty()
		assert_array(_ids_of(_main.issue_overlay().drawn_items())).not_contains([shown])
		assert_array(_ids_of(_main.limit_bands().drawn_spans())).not_contains([shown])
	print("T-190 live: the drag's issue in the list, the overlay and the band after the release, ms: %s" % str(samples))
	TimingBudget.assert_within_budget(self, samples, _LIVE_LIMIT_MS, "the drag's live issue in the list, the overlay and the band")


## Acceptance criterion 3: Enter on the issue's row selects its design, moves the station cursor to the issue's start and frames its range,
## in the 3D view and in the plan view.
func test_enter_on_a_row_selects_moves_the_cursor_and_frames_the_range_in_3d_and_plan() -> void:
	if not await _scene():
		return
	var shell: UiShell = _main.shell()
	var checks := shell.checks()
	var editor: AlignmentEditor = _main.alignment_editor()
	var tool := editor.tool()
	tool.begin(_design_id, _SHARP_PI, editor.session().plan_e(_SHARP_PI), editor.session().plan_n(_SHARP_PI), true)
	tool.set_pointer(Vector2(-0.5, 0.0), Vector2.ZERO)
	await editor._on_released(Vector2.ZERO)
	await _frames(4)
	var issue := _radius_issue(checks.issues())
	assert_dict(issue).append_failure_message("the drag returned no radius issue").is_not_empty()
	var list := shell.issue_list()
	var row := _ids_of(list.shown()).find(String(issue["id"]))
	var camera_manager: CameraManager = _main.camera_manager()
	EventBus.station_hovered.connect(_on_hovered)
	for mode: CameraManager.Mode in [CameraManager.Mode.ORBIT, CameraManager.Mode.PLAN]:
		# The table is read again in each mode: a table that settled after the drag moves the middle (F125).
		var table: AlignmentTable = await _settled_table(_design_id)
		var middle64 := table.position64_at((float(issue["s_from"]) + float(issue["s_to"])) * 0.5)
		camera_manager.set_mode(mode)
		Session.selection().clear()
		_hovered.clear()
		shell.focus_regions().focus(UiShell.REGION_ISSUES)
		list.select_row(row)
		var enter := InputEventKey.new()
		enter.keycode = KEY_ENTER
		enter.physical_keycode = KEY_ENTER
		enter.pressed = true
		get_viewport().push_input(enter)
		await _frames(3)
		assert_str(Session.selection().id()).is_equal(_design_id)
		assert_array(_hovered).contains([[_design_id, float(issue["s_from"]), String(ChecksSession.CURSOR_SOURCE)]])
		if mode == CameraManager.Mode.PLAN:
			var plan: PlanViewMode = _main.plan_view()
			assert_vector(plan.centre()).is_equal_approx(Origin.local_of(middle64), Vector3.ONE * 1e-3)
			assert_float(plan.view_size()).is_greater_equal(float(issue["s_to"]) - float(issue["s_from"]))
		else:
			var waited := 0
			while Origin.length64(Origin.diff64(camera_manager.focus_point64(), middle64)) > 1.0 and waited < 300:
				await get_tree().process_frame
				waited += 1
			assert_float(Origin.length64(Origin.diff64(camera_manager.focus_point64(), middle64))).append_failure_message(
				"the 3D view did not frame the issue").is_less_equal(1.0)
	EventBus.station_hovered.disconnect(_on_hovered)
	camera_manager.set_mode(CameraManager.Mode.ORBIT)


func _on_hovered(alignment_id: String, station: float, source: StringName) -> void:
	_hovered.append([alignment_id, station, String(source)])


## Acceptance criterion 2: "Run checks" shows its progress, then the counts; the result is not stale once the current revision's run is
## read; a cancelled run keeps the previous result.
func test_run_checks_shows_progress_then_counts_and_a_cancel_keeps_the_previous_result() -> void:
	if not await _scene():
		return
	var checks: ChecksSession = _main.shell().checks()
	var group: ChecksGroup = _main.shell().ribbon().checks_group()
	var progress_seen := [false]
	var on_run := func() -> void:
		if checks.is_running():
			progress_seen[0] = true
	checks.run_changed.connect(on_run)
	var reply := await checks.run_checks()
	checks.run_changed.disconnect(on_run)
	assert_str(reply.type).append_failure_message(str(reply.error)).is_equal("res")
	assert_bool(progress_seen[0]).is_true()
	assert_bool(checks.is_stale()).is_false()
	assert_int(checks.revision()).is_equal(int(reply.result["revision"]))
	var counts: Dictionary = reply.result["counts_by_severity"]
	assert_int(checks.open_counts()["error"]).is_equal(int(counts.get("error", 0)))
	assert_str(group.count_button().text).contains(Fmt.count(int(counts.get("error", 0)) + int(counts.get("warning", 0)) + int(counts.get("info", 0))))
	assert_str(_main.shell().issue_list().state_text()).not_contains("changed since the last check")
	var kept := _ids_of(checks.issues())
	var revision := checks.revision()
	var current := String((await Backend.request("entity.get", {"id": _design_id})).result.get("status", ""))
	var status := "existing" if current != "existing" else "new"
	assert_str((await Backend.request("entity.set_status", {"ids": [_design_id], "status": status})).type).is_equal("res")
	var moved := 0
	while not checks.is_stale() and moved < 120:
		await get_tree().process_frame
		moved += 1
	assert_bool(checks.is_stale()).append_failure_message("known %d, result %d" % [checks.known_revision(), checks.revision()]).is_true()
	var holder: Array = [null]
	var run := func() -> void: holder[0] = await checks.run_checks()
	run.call()
	await checks.cancel_run()
	var waited := 0
	while holder[0] == null and waited < 600:
		await get_tree().process_frame
		waited += 1
	var cancelled: IpcEnvelope = holder[0]
	assert_object(cancelled).append_failure_message("the run never ended").is_not_null()
	if Backend.is_cancelled(cancelled):
		assert_str(checks.last_error()).is_equal(Backend.CANCELLED_CODE)
		assert_int(checks.revision()).is_equal(revision)
		assert_array(_ids_of(checks.issues())).is_equal(kept)
		assert_bool(checks.is_stale()).is_true()
	else:
		print("T-190 live: the run finished before its cancel arrived; the unit test covers the cancel")
		assert_str(cancelled.type).is_equal("res")

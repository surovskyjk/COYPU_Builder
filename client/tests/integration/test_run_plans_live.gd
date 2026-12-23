extends GdUnitTestSuite
## A service plan in the whole app against the real backend (T-295): it is made through the dialog's command, plays from the picker with
## every train where its own run says, follows another train without losing the clock, gives the playback back to a run, and an undo that
## takes the plan away does the same.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _WAIT_SEC := 30.0
const _FIXTURE := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _MAIN := "res://scene/main.tscn"


func before() -> void:
	Backend.start()
	assert_bool(await _until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)).is_true()


func after() -> void:
	Backend.shutdown()
	Session._drop_project_caches()
	Origin.clear_base_point()


func _until(condition: Callable, seconds := _WAIT_SEC) -> bool:
	var deadline := Time.get_ticks_msec() + int(seconds * 1000.0)
	while not bool(condition.call()) and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	return bool(condition.call())


func test_a_plan_plays_follows_and_gives_the_playback_back() -> void:
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	var main: Node = auto_free((load(_MAIN) as PackedScene).instantiate())
	get_tree().root.add_child(main)
	assert_bool(await Session.import_coypu(ProjectSettings.globalize_path("res://").path_join(_FIXTURE).simplify_path())).is_true()
	assert_bool(await _until(func() -> bool: return main.is_scene_ready() and main.playback() != null, _READY_TIMEOUT_SEC * 4.0)).is_true()
	if main.playback() == null:
		return
	var playback: PlaybackController = main.playback()
	var editor: RunPlansEditor = main.run_plans()
	var run_id := playback.run_table().run_id()
	var alone := playback.run_table()

	editor.dialog().make_plan(Session.runs(), PackedStringArray())
	var sent := editor.dialog().params()
	sent["plan"]["services"] = [{"run_id": run_id, "departure_s": 10.0, "trains": 3, "repeat_s": 100.0, "name": "Local"}]
	var reply := await Backend.request("run_plan.set", sent)
	assert_str(reply.type).override_failure_message(str(reply.error)).is_equal("res")
	await _until(func() -> bool: return editor.entries().size() == 1)
	assert_bool(await editor.play(String(reply.result["id"]))).is_true()
	assert_object(playback.plan()).is_same(editor.playback())
	assert_int(playback.trains().size()).is_equal(3)
	assert_float(playback.duration()).is_equal_approx(alone.duration() + 210.0, 0.01)
	var bar: TimelineBar = main.shell().timeline_bar()
	assert_int(bar.run_picker().selected).is_equal(bar.picker_item_of_plan(editor.playing()))

	playback.seek(250.0)
	assert_float(playback.lead_station()).is_equal_approx(alone.station_at(240.0), 0.01)
	editor.playback().follow(2)
	assert_float(playback.time()).is_equal(250.0)
	assert_float(playback.lead_station()).is_equal_approx(alone.station_at(40.0), 0.01)
	assert_int(editor.panel().view().line_count()).is_equal(3)

	# The plan changes while it plays: it is built again, at the same time and with the same train followed.
	editor.dialog().edit_plan(editor.entries()[0], Session.runs())
	var changed := editor.dialog().params()
	changed["plan"]["services"][0]["departure_s"] = 20.0
	var again := await Backend.request("run_plan.set", changed)
	assert_str(again.type).override_failure_message(str(again.error)).is_equal("res")
	assert_bool(await _until(func() -> bool: return is_equal_approx(playback.trains()[0].run.start_s(), 20.0))).is_true()
	assert_float(playback.time()).is_equal(250.0)
	assert_int(editor.playback().followed_index()).is_equal(2)
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	assert_bool(await _until(func() -> bool: return is_equal_approx(playback.trains()[0].run.start_s(), 10.0))).is_true()

	# A run chosen in the picker plays alone again, and the plan's trains are gone.
	bar.run_chosen.emit(run_id)
	assert_bool(await _until(func() -> bool: return playback.plan() == null)).is_true()
	assert_float(playback.duration()).is_equal_approx(alone.duration(), 0.01)
	assert_bool(editor.is_playing() or editor.playback().is_bound()).is_false()

	# From the picker's own item, and an undo takes the plan away.
	bar.plan_chosen.emit(String(reply.result["id"]))
	assert_bool(await _until(func() -> bool: return playback.plan() != null)).is_true()
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	assert_bool(await _until(func() -> bool: return playback.plan() == null and editor.entries().is_empty())).is_true()
	assert_str(playback.run_table().run_id()).is_equal(run_id)
	assert_bool(playback.is_bound()).is_true()

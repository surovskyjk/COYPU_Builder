extends TourLiveSuite
## The user's own work is safe from the tutorial (T-323): the tour sends commands only to the project it made or opened for the lesson, on a
## real backend and whatever the user does meanwhile. And the lessons go on from one another in one session.

const OWN := "user://t323/own.coypub"
const PRACTICE := "user://t323/practice.coypub"

var _own_id := ""


## A project of the user's own with a line in it, saved in a file.
func _make_own() -> void:
	DirAccess.make_dir_recursive_absolute("user://t323")
	if FileAccess.file_exists(OWN):
		DirAccess.remove_absolute(OWN)
	var made := await Backend.request("project.new", {"template": "tram", "base_point": {"easting": -740000.0, "northing": -1040000.0, "height": 0.0}})
	_own_id = made.result["project_id"]
	var saved := await Backend.request("project.save", {"path": ProjectSettings.globalize_path(OWN)})
	assert_str(saved.type).is_equal("res")


func _start_clean() -> void:
	if main == null:
		await _make_own()
		await open_scene()
		return
	await start_over("en")


func _open_own() -> void:
	shell().project_files().open_file(ProjectSettings.globalize_path(OWN))
	assert_bool(await until(func() -> bool: return Session.project_id() == _own_id and reloads == _opened and not shell().project_files().is_busy())) \
		.append_failure_message("the own project did not open").is_true()
	await frames(10)


func _revision() -> int:
	return int((await Backend.request("project.get", {})).result["revision"])


## Nothing arrives in the own project for a while, and it is not the tour's.
func _stays_the_users(revision: int) -> void:
	for _time in 6:
		await get_tree().create_timer(1.0).timeout
		await frames(2)
	assert_str(Session.project_id()).is_equal(_own_id)
	assert_int(await _revision()).append_failure_message("the tour wrote into the user's own project").is_equal(revision)
	assert_bool(GuidedTour.is_practice(_own_id)).is_false()
	assert_bool(tour().may_touch()).is_false()


func test_a_project_opened_while_the_practice_project_is_made_is_left_alone(timeout := 300000) -> void:
	await _start_clean()
	tour().start("section_and_volumes")
	await frames(10)
	await press(tour().card().button(TourCard.PREPARE))
	assert_bool(await until(func() -> bool: return reloads == _opened and _opened > 0 and not String(GuidedTour.making().get("project", "")).is_empty() \
		and main.alignment_editor().draw_tool().is_active())).is_true()
	assert_bool(GuidedTour.is_practice(Session.project_id())).is_false()
	await _open_own()
	await _stays_the_users(await _revision())
	assert_dict(GuidedTour.making()).is_empty()
	assert_object(tour().card().button(TourCard.PREPARE)).append_failure_message("no way back is offered").is_not_null()


func test_an_own_project_opened_at_the_step_that_makes_one_is_left_alone(timeout := 300000) -> void:
	await _start_clean()
	tour().start("own_line")
	await frames(10)
	await press(tour().card().button(TourCard.SHOW_ME))
	assert_bool(await until(func() -> bool: return GuidedTour.step_index() == 1)).is_true()
	await press(shell().project_files().new_project_dialog().get_cancel_button())
	assert_bool(await until(func() -> bool: return not shell().project_files().is_busy())).is_true()
	await _open_own()
	await _stays_the_users(await _revision())
	assert_int(GuidedTour.step_index()).is_equal(1)
	# The step then makes a project of its own, which is the one that is used.
	await press(tour().card().button(TourCard.SHOW_ME))
	assert_bool(await until(func() -> bool: return GuidedTour.step_index() == 2)).append_failure_message(str(tour().card().shown_model())).is_true()
	assert_str(Session.project_id()).is_not_equal(_own_id)
	assert_bool(GuidedTour.is_practice(Session.project_id())).is_true()


func test_a_practice_project_opened_again_is_the_users(timeout := 300000) -> void:
	await _start_clean()
	await make_practice("section_and_volumes")
	if is_failure():
		return
	var practice := Session.project_id()
	assert_bool(GuidedTour.is_practice(practice)).is_true()
	var path := ProjectSettings.globalize_path(PRACTICE)
	var saved := await Backend.request("project.save", {"path": path})
	assert_str(saved.type).is_equal("res")
	await _open_own()
	assert_bool(GuidedTour.is_practice(practice)).is_false()
	shell().project_files().open_file(path)
	assert_bool(await until(func() -> bool: return Session.project_id() == practice and reloads == _opened and not shell().project_files().is_busy())).is_true()
	await frames(10)
	tour().start("along_the_line")
	await frames(10)
	assert_bool(tour().may_touch()).append_failure_message("the lesson took the user's project without a question").is_false()
	assert_object(tour().card().button(TourCard.PREPARE)).is_not_null()


func test_no_show_me_writes_into_another_project(timeout := 600000) -> void:
	await _start_clean()
	await _open_own()
	GuidedTour.adopt_practice("the practice project of an hour ago")
	var revision := await _revision()
	var let_past := {}
	for lesson in TourLessons.all():
		tour().start(String(lesson["id"]))
		var steps: Array = lesson["steps"]
		for index in steps.size():
			tour()._enter(index)
			for key: String in ["show_me", "begin"]:
				var action := String(steps[index].get(key, ""))
				if action.is_empty():
					continue
				if not tour().registry().is_guarded(action):
					let_past[action] = true
					continue
				await tour().registry().run(action)
				await frames(3)
				assert_int(await _revision()).append_failure_message("%s wrote into the user's own project" % action).is_equal(revision)
		tour().end()
	for action: String in tour().registry().action_names():
		if not tour().registry().is_guarded(action):
			let_past[action] = true
	let_past.erase("connect_headset")
	assert_array(let_past.keys()).append_failure_message("these are not held back: each must open a project through ProjectFiles") \
		.contains_exactly_in_any_order(["open_sample", "create_project", "open_practice", "command:file.new"])
	await _stays_the_users(revision)


func test_ending_the_tour_stops_the_making(timeout := 300000) -> void:
	await _start_clean()
	tour().start("section_and_volumes")
	await frames(10)
	await press(tour().card().button(TourCard.PREPARE))
	assert_bool(await until(func() -> bool: return reloads == _opened and not String(GuidedTour.making().get("project", "")).is_empty() \
		and main.alignment_editor().draw_tool().is_active())).is_true()
	tour().end()
	var revision := await _revision()
	await get_tree().create_timer(5.0).timeout
	assert_int(await _revision()).is_equal(revision)
	assert_array(Session.alignments()).is_empty()
	assert_bool(GuidedTour.is_practice(Session.project_id())).is_false()


func test_staying_with_the_open_project_frees_the_tour_at_once(timeout := 300000) -> void:
	await _start_clean()
	await _open_own()
	await Backend.request("project.set_setting", {"key": "rules.date", "value": "2026-01-01"})
	await until(func() -> bool: return bool(Session.project_state().get("dirty", false)))
	tour().start("own_line")
	tour().next()
	await frames(10)
	stays = true
	await press(tour().card().button(TourCard.SHOW_ME))
	await frames(20)
	assert_bool(await until(func() -> bool: return not tour().is_busy(), 5.0)).append_failure_message("Show me still waits").is_true()
	stays = false
	assert_str(Session.project_id()).is_equal(_own_id)


func test_the_lessons_follow_one_another_in_one_session(timeout := 1800000) -> void:
	await _start_clean()
	Session.view().set_look(ViewState.ENGINEERING)
	for lesson: String in ["look_around", "own_line", "section_and_volumes", "along_the_line", "trains_and_timetables", "drawings_and_exports"]:
		await walk(lesson, {}, true, false)
		if is_failure():
			return
		if lesson == "look_around":
			assert_str(Session.view().look()).is_equal(ViewState.PRESENTATION)
		if lesson == "section_and_volumes":
			_check_amounts()
	tour().end()
	await frames(5)
	assert_str(Session.view().look()).append_failure_message("the look was not put back").is_equal(ViewState.ENGINEERING)
	assert_str(shell().shown_view_page()).is_equal(UiShell.WORLD_PAGE)
	shell().ifc_export_dialog().hide()


## The practice line has ground and a deeper stretch, so its amounts are real ones.
func _check_amounts() -> void:
	var said := amounts()
	for code: String in ["earthworks.cut", "earthworks.fill", "layer.slab.volume", "section.rail_length"]:
		assert_float(said.get(code, 0.0)).append_failure_message("%s of %s" % [code, said]).is_greater(100.0)

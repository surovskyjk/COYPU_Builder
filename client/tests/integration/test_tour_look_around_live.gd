extends TourLiveSuite
## Lesson 1 of the tutorial with real clicks and keys on the sample (T-323, acceptance criterion 1), then with *Show me* for every step.


func test_the_lesson_goes_on_by_itself_as_each_step_is_done(timeout := 600000) -> void:
	await open_scene()
	assert_bool(await until(func() -> bool: return shell().start_page().visible)).is_true()
	await walk("look_around", {
		"open": func() -> void: await press(shell().start_page().sample_button()),
		"turn": func() -> void: await drag(view_centre(), Vector2(160, 20), MOUSE_BUTTON_LEFT, MOUSE_BUTTON_MASK_LEFT),
		"zoom": func() -> void:
			for _notch in 6:
				button(view_centre(), true, MOUSE_BUTTON_WHEEL_UP)
				button(view_centre(), false, MOUSE_BUTTON_WHEEL_UP)
				await get_tree().process_frame,
		"move": func() -> void: await drag(view_centre(), Vector2(200, 60), MOUSE_BUTTON_MIDDLE, MOUSE_BUTTON_MASK_MIDDLE),
		"play": func() -> void: await press(shell().timeline_bar().play_button()),
		"cab": func() -> void: await press(shell().ribbon().button(&"view.camera_cab")),
		"outside": func() -> void: await press(shell().ribbon().button(&"view.camera_orbit")),
		"look": func() -> void:
			await press(shell().ribbon().button(&"view.mode"))
			await choose(shell().ribbon().view_mode_popup(), "Presentation"),
	})
	assert_str(Session.view().look()).is_equal(ViewState.PRESENTATION)
	await press_card(TourCard.END)
	assert_str(Session.view().look()).append_failure_message("the look was not put back").is_equal(ViewState.ENGINEERING)


func test_show_me_does_every_step(timeout := 600000) -> void:
	await start_over_in_czech()
	await walk("look_around", {}, true)
	assert_int(discards).append_failure_message("the open project's unsaved changes were not asked about").is_greater_equal(1)


## Every name in the lessons is known in the app itself: a control that is renamed or a command that is gone fails here at once.
func test_every_name_in_the_lessons_exists_in_the_app() -> void:
	var registry := tour().registry()
	var bar := shell().ribbon()
	for lesson in TourLessons.all():
		var kind := String(lesson.get("works_in", ""))
		if not kind.is_empty():
			assert_bool(registry.has_condition("in_" + kind) and registry.has_action("open_" + kind)).append_failure_message(kind).is_true()
		for step: Dictionary in lesson["steps"]:
			var at := "%s/%s" % [lesson["id"], step["id"]]
			for target: String in step["targets"]:
				assert_bool(registry.has_target(target)).append_failure_message("%s: no target %s" % [at, target]).is_true()
			for key: String in ["until", "requires"]:
				assert_bool(not step.has(key) or registry.has_condition(step[key])).append_failure_message("%s: no condition %s" % [at, step.get(key)]).is_true()
			assert_bool(registry.has_action(step.get("begin", "make_room"))).append_failure_message("%s: nothing does its beginning" % at).is_true()
			if step.get("show_me", "connect_headset") != "connect_headset":  # the button of the headset's helper is optional
				assert_bool(registry.has_action(step["show_me"])).append_failure_message("%s: nothing does %s" % [at, step["show_me"]]).is_true()
	assert_bool(registry.has_action("connect_headset")).is_equal((bar.added_group(Ribbon.XR_GROUP) as XrRibbonGroup).connect_button().visible)


## Limit: the tutorial adds at most 5 ms to the start of the app.
func test_the_tutorial_costs_little_at_the_start() -> void:
	var times := []
	for _round in 11:
		var wiring := TourWiring.new()
		main.add_child(wiring)
		var started := Time.get_ticks_usec()
		wiring.setup(main, shell())
		times.append((Time.get_ticks_usec() - started) / 1000.0)
	TimingBudget.assert_within_budget(self, times, 5.0, "the tutorial's setup")

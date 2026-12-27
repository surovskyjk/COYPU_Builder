extends TourLiveSuite
## Lesson 3 of the tutorial from an empty window (T-323, acceptance criterion 1): the app makes the practice project, then real clicks and
## keys do each step; then *Show me* does.


func test_the_lesson_goes_on_by_itself_as_each_step_is_done(timeout := 900000) -> void:
	await open_scene()
	await make_practice("section_and_volumes")
	if is_failure():
		return
	await walk("section_and_volumes", {
		"ground": func() -> void: await press(tour().card().button(TourCard.SHOW_ME)),
		"cross": func() -> void: await command(Ribbon.CMD_CROSS_SECTION),
		"along": func() -> void:
			await press_target("tab.profile")
			await move(await ring_centre()),
		"split": func() -> void:
			await click_at(await ring_centre())  # the line's row in the Layers panel, as its regions are not shown
			await until(func() -> bool: return String(tour().card().shown_model()["note"]).is_empty())
			await click_at(await ring_centre()),
		"depth": func() -> void:
			await click_at(await ring_centre())
			await until(func() -> bool: return shell().get_viewport() != null and main.corridor_editor().regions_panel().override_field(1, "formation_depth") != null)
			var field: LineEdit = main.corridor_editor().regions_panel().override_field(1, "formation_depth")
			await click_at(await ring_centre())
			field.select_all()
			await type_text("0.9 m")
			await key(KEY_ENTER),
		"rebuild": func() -> void: await command(Ribbon.CMD_BUILD_CORRIDOR),
		"compute": func() -> void:
			await click_at(await ring_centre())
			await frames(5)
			await click_at(await ring_centre()),
	})


func test_show_me_does_every_step(timeout := 900000) -> void:
	await start_over_in_czech()
	await make_practice("section_and_volumes")
	if is_failure():
		return
	await walk("section_and_volumes", {}, true)

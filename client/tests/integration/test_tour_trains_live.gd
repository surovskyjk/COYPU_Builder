extends TourLiveSuite
## Lesson 5 of the tutorial (T-323, acceptance criterion 1): a run and a timetable, with real clicks and keys, then with *Show me*.


func _panel() -> TimetablePanel:
	return main.run_plans().timetable().panel()


func _vehicle() -> void:
	var dialog := shell().run_compute().dialog()
	await until(func() -> bool: return not dialog.add_vehicle_button().disabled)
	await press(dialog.add_vehicle_button())
	await choose(dialog.add_vehicle_button().get_popup(), "Generic three-section low-floor tram")
	await until(func() -> bool: return dialog.vehicle_boxes().size() == 1 and not dialog.get_ok_button().disabled)
	await frames(10)
	await press(dialog.get_ok_button())


func _line() -> void:
	var dialog := _panel().dialogs()[1] as TimetableLineDialog
	await until(func() -> bool: return dialog.visible)
	await frames(10)
	dialog.stops_field().text = "Mill\nMarket; 2\nStation; 3"
	await frames(3)
	await press(dialog.get_ok_button())


func _trips() -> void:
	var dialog := _panel().dialogs()[3]
	await until(func() -> bool: return not _panel().add_trips_button().disabled)
	await press(_panel().add_trips_button())
	await until(func() -> bool: return dialog.visible and not dialog.get_ok_button().disabled)
	await frames(10)
	await press(dialog.get_ok_button())


func test_the_lesson_goes_on_by_itself_as_each_step_is_done(timeout := 900000) -> void:
	await open_scene()
	await make_practice("trains_and_timetables")
	if is_failure():
		return
	await walk("trains_and_timetables", {
		"compute": func() -> void: await command(Ribbon.CMD_RUNS_COMPUTE),
		"vehicle": _vehicle,
		"play": func() -> void:
			await press_target("tab.timeline")
			await press(shell().timeline_bar().play_button()),
		"timetable": func() -> void: await press_tab("tab.timetable", tr("Timetable")),
		"make": func() -> void:
			await press(_panel().empty_button())
			await until(func() -> bool: return _panel().dialogs()[0].visible)
			await frames(10)
			await press(_panel().dialogs()[0].get_ok_button()),
		"line": _line,
		"trips": _trips,
		"vehicles": func() -> void: await click_at(await ring_centre()),
	})


func test_show_me_does_every_step(timeout := 900000) -> void:
	await start_over_in_czech()
	await make_practice("trains_and_timetables")
	if is_failure():
		return
	await walk("trains_and_timetables", {}, true)

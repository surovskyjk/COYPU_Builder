extends TourLiveSuite
## Lesson 3 of the tutorial from an empty window (T-323, acceptance criterion 1): the app makes the practice project, then real clicks and
## keys do each step; then *Show me* does.


func test_the_lesson_goes_on_by_itself_as_each_step_is_done(timeout := 900000) -> void:
	await open_scene()
	await make_practice("section_and_volumes")
	if is_failure():
		return
	var before := {}
	await walk("section_and_volumes", {
		"ground": func() -> void: await press_card(TourCard.SHOW_ME),
		"cross": func() -> void:
			before.merge(await _computed())
			await command(Ribbon.CMD_CROSS_SECTION),
		"along": func() -> void:
			await press_tab("tab.profile", tr("Profile"))
			await move(await ring_centre()),
		"dimension": _open_the_change,
		"stretch": func() -> void:
			var dialog := _dialog()
			await until(func() -> bool: return dialog.sentence_text() == tr("Type the new value."))
			await press(dialog.field("To"))
			await _type_into_dialog(dialog, "+20 cm")
			await until(func() -> bool: return not dialog.get_ok_button().disabled)
			assert_str(dialog.sentence_text()).contains("0.9 m from").contains("0.7 m again from")
			await press(dialog.get_ok_button()),
		"rebuild": func() -> void: await command(Ribbon.CMD_BUILD_CORRIDOR),
		"seen": func() -> void: await move(await ring_centre()),
		"compute": func() -> void:
			await click_at(await ring_centre())  # the tab Review
			await frames(5)
			await click_at(await ring_centre())  # the menu Quantities
			await choose(shell().ribbon().menu(&"quantities").get_popup(), tr("Compute quantities")),
	})

	if is_failure():
		return
	# The text of the last step says about 40 m³.
	assert_float(amounts()["layer.slab.volume"] - before["layer.slab.volume"]).append_failure_message("%s, then %s" % [before, amounts()]).is_between(37.5, 42.5)
	assert_dict(_table_of_depth()).is_not_empty()


func test_show_me_does_every_step(timeout := 900000) -> void:
	await start_over_in_czech()
	await make_practice("section_and_volumes")
	if is_failure():
		return
	await walk("section_and_volumes", {}, true)
	assert_dict(_table_of_depth()).is_not_empty()


func test_the_lesson_ends_clean_while_the_change_is_open(timeout := 900000) -> void:
	await start_over("en")
	await make_practice("section_and_volumes")
	if is_failure():
		return
	tour().start("section_and_volumes")
	for step in 3:
		await until(func() -> bool: return not tour().is_busy())
		await frames(20)
		# What a step asks for can be there already, such as the open cross-section: the card then offers to go on.
		var on: Button = tour().card().button(TourCard.NEXT)
		await press(on if on != null else tour().card().button(TourCard.SHOW_ME))
		assert_bool(await until(func() -> bool: return GuidedTour.step_index() == step + 1)).is_true()
	await until(func() -> bool: return not tour().is_busy())
	await _open_the_change()
	assert_bool(await until(func() -> bool: return GuidedTour.step_index() == 4)).append_failure_message(str(tour().card().shown_model())).is_true()
	var dialog := _dialog()
	await frames(20)
	# Closed without a change: the card says so and leads back to the menu.
	await press(dialog.get_cancel_button())
	await frames(20)
	assert_bool(dialog.visible).is_false()
	assert_str(tour().card().shown_model()["note"]).contains("The dialog is closed")
	assert_object(_way()).is_instanceof(MenuButton)
	await _open_the_change()
	assert_bool(await until(func() -> bool: return dialog.visible)).is_true()
	await frames(20)
	assert_bool(dialog.exclusive).is_false()
	await press_card(TourCard.END)
	await frames(20)
	assert_bool(tour().is_running()).is_false()
	assert_bool(dialog.visible).append_failure_message("the user's dialog went with the tour").is_true()
	await press(dialog.get_cancel_button())
	await frames(10)
	assert_bool(dialog.visible).is_false()
	assert_bool(dialog.exclusive).append_failure_message("the dialog lets clicks past it from now on").is_true()
	assert_dict(_table_of_depth()).is_empty()
	# Ended while the app does the step: nothing is written, and the app's own dialog goes.
	tour().start("section_and_volumes")
	tour()._enter(4)
	main.corridor_editor().regions_panel().set_overrides_open(0, false)  # so the app has to open them and wait
	tour().registry().run("change_stretch")
	assert_dict(_table_of_depth()).append_failure_message("the step was over before the tour ended").is_empty()
	tour().end()
	await frames(120)
	assert_bool(dialog.visible).append_failure_message("the dialog the app opened is still there").is_false()
	assert_dict(_table_of_depth()).append_failure_message("an ended tour wrote a change").is_empty()


func _dialog() -> ChangeAlongDialog:
	return main.corridor_editor().regions_panel().change_dialog()


func _way() -> Control:
	return tour().registry().find(["change.menu"], get_window())["control"]


## The region's parameters, their group and the small menu, one click after the other, wherever the ring leads.
func _open_the_change() -> void:
	for _click in 6:
		await click_at(await ring_centre())
		await frames(10)
		var menu := _way() as MenuButton
		if menu != null and menu.get_popup().visible:
			await choose(menu.get_popup(), tr("Change from here to there…"))
			return
	fail("the menu did not open: %s" % tour().card().shown_model())


func _type_into_dialog(dialog: Window, text: String) -> void:
	for character in text:
		var event := InputEventKey.new()
		event.unicode = character.unicode_at(0)
		event.pressed = true
		dialog.push_input(event)
		await get_tree().process_frame


func _computed() -> Dictionary:
	var quantities: QuantitiesEditor = main.quantities_editor()
	quantities.group().compute_button().pressed.emit()
	assert_bool(await until(func() -> bool: return tour().registry().holds("quantities.fresh"))).is_true()
	await frames(10)
	return amounts()


func _table_of_depth() -> Dictionary:
	var region: Dictionary = main.corridor_editor().regions_panel().regions()[0]
	return SectionValues.profiles_of(region)

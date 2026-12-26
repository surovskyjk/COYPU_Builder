extends TourLiveSuite
## Lesson 4 of the tutorial (T-323, acceptance criterion 1): the library, a rule and the checks, with real clicks and keys, then with
## *Show me*.


func _choose() -> void:
	var panel: LibraryPanel = main.library_editor().panel()
	await click_at(await ring_centre())
	await type_text("street lamp")
	await until(func() -> bool: return panel.search_field().text == "street lamp" and not panel.rows().is_empty())
	var row := panel.tree().get_item_area_rect(panel.row(panel.rows()[0]), 0)
	await click_at(panel.tree().global_position + row.get_center() - Vector2(0.0, panel.tree().get_scroll().y))


func _place() -> void:
	await command(Ribbon.CMD_PLACE)
	await until(func() -> bool: return main.library_editor().place_tool().is_active())
	await frames(30)
	var table: AlignmentTable = main.drawn_table(main.tour().design())
	var track := Origin.local_of(table.position64_at(lerpf(table.station_start(), table.station_end(), 0.5)))
	var at: Vector2 = shell().view_rect().position + main.alignment_editor().handles().camera().unproject_position(track + Vector3(4.0, 0.0, 4.0))
	await move(at)
	await until(func() -> bool: return main.library_editor().place_tool().reply().get("placement") != null)
	await click_at(at)


func _masts() -> void:
	var dialog: RuleDialog = main.systems_editor().dialog()
	await frames(20)
	if not dialog.has_pack():
		await press(dialog.example_buttons()[0])
		await until(func() -> bool: return dialog.has_pack())
		await frames(10)
	if dialog.tracks().is_empty():
		await press(dialog.whole_button())
		await until(func() -> bool: return not dialog.tracks().is_empty())
	await frames(20)
	await press(dialog.get_ok_button())


func test_the_lesson_goes_on_by_itself_as_each_step_is_done(timeout := 900000) -> void:
	await open_scene()
	await make_practice("along_the_line")
	if is_failure():
		return
	var ribbon := shell().ribbon()
	await walk("along_the_line", {
		"library": func() -> void: await command(Ribbon.CMD_LIBRARY),
		"choose": _choose,
		"place": _place,
		"rule": func() -> void:
			await click_at(await ring_centre())
			await click_at(await ring_centre()),
		"masts": _masts,
		"checks": func() -> void:
			await click_at(await ring_centre())
			await until(func() -> bool: return not shell().checks().is_running())  # while they run by themselves, the button cancels
			await press(ribbon.checks_group().run_button()),
		"speed": func() -> void:
			if not shell().inspector_panel().design_sections().line_speed_field().is_visible_in_tree():
				await click_at(await ring_centre())
				await until(func() -> bool: return String(tour().card().shown_model()["note"]).is_empty())
			await click_at(await ring_centre())
			await type_text("60")
			await key(KEY_ENTER),
		"issues": func() -> void: await press(ribbon.checks_group().count_button()),
		"go": func() -> void:
			var list := shell().issue_list()
			await until(func() -> bool: return not list.shown().is_empty())
			await click_row(list.tree(), list.tree().get_root().get_first_child())
			await press(list.go_button()),
	})


func test_show_me_does_every_step(timeout := 900000) -> void:
	await start_over_in_czech()
	await make_practice("along_the_line")
	if is_failure():
		return
	await walk("along_the_line", {}, true)

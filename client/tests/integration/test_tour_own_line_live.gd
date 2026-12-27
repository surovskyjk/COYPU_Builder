extends TourLiveSuite
## Lesson 2 of the tutorial with real clicks and keys from an empty window (T-323, acceptance criterion 1), then with *Show me*.


func _create() -> void:
	var dialog := shell().project_files().new_project_dialog()
	await frames(10)
	await press(dialog.start_button(NewProjectDialog.START_TEMPLATE))
	await until(func() -> bool: return dialog.template_choice().item_count > 0)
	await press(dialog.template_choice())
	await choose(dialog.template_choice().get_popup(), "tram")
	dialog.place_fields()[0].text = "740000"
	dialog.place_fields()[1].text = "1040000"
	await frames(10)
	await press(dialog.get_ok_button())


func _draw() -> void:
	var orbit := (main.camera_manager() as CameraManager).camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	assert_bool(await until(func() -> bool: return main.alignment_editor().draw_tool().is_active() and orbit.pitch() > 1.4 and orbit.distance() > 150.0)).is_true()
	await get_tree().create_timer(3.0).timeout  # the camera eases to its place
	var reach := shell().free_view_rect().size * Vector2(0.42, 0.2)
	for at: Vector2 in [Vector2(-1.0, 1.0), Vector2(-0.2, 1.0), Vector2(0.2, -1.0)]:
		await click_at(view_centre() + reach * at)
	await click_at(view_centre() + reach * Vector2(1.0, -1.0))
	await click_at(view_centre() + reach * Vector2(1.0, -1.0), true)


func _type_radius() -> void:
	var field: NumberField = main.alignment_editor().section().field("radius")
	await click_at(await ring_centre())
	field.select_all()
	await type_text("80")
	await key(KEY_ENTER)


func test_the_lesson_goes_on_by_itself_as_each_step_is_done(timeout := 900000) -> void:
	await open_scene()
	await until(func() -> bool: return shell().start_page().visible)
	await walk("own_line", {
		"new": func() -> void: await press(shell().start_page().new_button()),
		"create": _create,
		"draw": _draw,
		"bend": func() -> void:
			await until(func() -> bool: return main.alignment_editor().is_active() and main.alignment_editor().handles().in_view(1))
			await click_at(await ring_centre()),
		"radius": _type_radius,
		"profile": func() -> void: await move(await ring_centre()),
		"section": func() -> void: await command(Ribbon.CMD_BUILD_CORRIDOR),
		"build": func() -> void:
			var offer: AddRegionOffer = main.corridor_editor().region_offer()
			await until(func() -> bool: return not offer.get_ok_button().disabled)
			await frames(10)
			await press(offer.get_ok_button()),
		"see": func() -> void:
			await frames(60)
			await drag(shell().view_rect().position + Vector2(60.0, 40.0), Vector2(60, 160), MOUSE_BUTTON_LEFT, MOUSE_BUTTON_MASK_LEFT),
	})
	assert_bool(GuidedTour.is_practice(Session.project_id())).is_true()


func test_show_me_does_every_step(timeout := 900000) -> void:
	await start_over_in_czech()
	await walk("own_line", {}, true)


func test_a_straight_line_is_no_dead_end(timeout := 900000) -> void:
	await start_over("en")
	tour().start("own_line")
	for step in 2:
		await until(func() -> bool: return not tour().is_busy())
		tour().show_me()
		assert_bool(await until(func() -> bool: return GuidedTour.step_index() == step + 1)).is_true()
	var orbit := (main.camera_manager() as CameraManager).camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	assert_bool(await until(func() -> bool: return main.alignment_editor().draw_tool().is_active() and orbit.pitch() > 1.4 and orbit.distance() > 150.0)).is_true()
	await get_tree().create_timer(3.0).timeout
	await click_at(view_centre() - Vector2(200.0, 0.0))
	await click_at(view_centre() + Vector2(200.0, 0.0))
	await click_at(view_centre() + Vector2(200.0, 0.0), true)
	assert_bool(await until(func() -> bool: return Session.alignments().size() == 1)).is_true()
	await frames(30)
	assert_int(GuidedTour.step_index()).append_failure_message("a line without a bend passed").is_equal(2)
	assert_str(tour().card().shown_model()["note"]).contains("The line is straight")
	await until(func() -> bool: return not tour().is_busy())
	await press(tour().card().button(TourCard.SHOW_ME))
	assert_bool(await until(func() -> bool: return GuidedTour.step_index() == 3)).append_failure_message(str(tour().card().shown_model())).is_true()
	await until(func() -> bool: return not tour().is_busy())
	await press(tour().card().button(TourCard.SHOW_ME))
	assert_bool(await until(func() -> bool: return GuidedTour.step_index() == 4)).append_failure_message(str(tour().card().shown_model())).is_true()


## An opening that fails, or that ends late on a busy PC, does not leave *Show me* without its bend.
func test_show_me_picks_the_bend_though_an_opening_fails(timeout := 900000) -> void:
	await start_over("en")
	tour().start("own_line")
	for step in 3:
		await until(func() -> bool: return not tour().is_busy())
		tour().show_me()
		assert_bool(await until(func() -> bool: return GuidedTour.step_index() == step + 1)).is_true()
	await until(func() -> bool: return not tour().is_busy())
	var editor: AlignmentEditor = main.alignment_editor()
	await until(func() -> bool: return editor.is_active())
	editor.leave()
	var asked := [0]
	editor.set_request_override(func(method: String, params: Dictionary = {}) -> IpcEnvelope:
		asked[0] += 1
		return null if asked[0] == 1 else await Backend.request(method, params))
	tour().show_me()
	assert_bool(await until(func() -> bool: return GuidedTour.step_index() == 4)).append_failure_message(str(tour().card().shown_model())).is_true()
	assert_int(asked[0]).is_greater(1)
	editor.set_request_override(Callable())

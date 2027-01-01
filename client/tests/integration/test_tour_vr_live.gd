extends TourLiveSuite
## Lesson 7 of the tutorial on the sample with a scripted headset (T-323, acceptance criterion 1): no VR runtime is started. The lesson
## goes on after the restart that Enter VR makes.


func after() -> void:
	if is_instance_valid(main) and main.xr_session().is_in_vr():
		main.xr_session().leave()
	MockXRInterface.unregister()
	await super.after()


## The scripted headset makes frames be drawn, and the renderer without a window has no picture of a library item to give.
func open_scene() -> void:
	await super.open_scene()
	main.library_editor().thumbnails().set_renderer(func(_entry: Dictionary) -> Image: return null)


func _open_sample() -> void:
	await until(func() -> bool: return shell().start_page().visible)
	await press(shell().start_page().sample_button())
	assert_bool(await until(func() -> bool: return tour().registry().holds("in_sample"))).is_true()


func test_the_lesson_ends_as_vr_begins(timeout := 600000) -> void:
	MockXRInterface.register(true)
	await open_scene()
	await _open_sample()
	if is_failure():
		return
	var group := shell().ribbon().added_group(Ribbon.XR_GROUP) as XrRibbonGroup
	await walk("virtual_reality", {"enter": func() -> void: await press(group.enter_button())})
	assert_bool(main.xr_session().is_in_vr()).is_true()
	assert_str(shell().settings().tour_resume()).is_empty()


## Enter VR starts the app again: the step it was left at is kept in the settings until the lesson goes on.
func test_the_lesson_goes_on_after_the_restart(timeout := 600000) -> void:
	main.xr_session().leave()
	tour().start("virtual_reality")
	for _step in 3:
		tour().next()
	assert_str(shell().settings().tour_resume()).is_equal("virtual_reality:3")
	GuidedTour._run = {}  # what the end of the process does
	tour().resume_after_restart()
	await frames(5)
	assert_str(GuidedTour.lesson_id()).is_equal("virtual_reality")
	assert_int(GuidedTour.step_index()).is_equal(3)
	main.xr_session().enter()
	assert_bool(await until(func() -> bool: return GuidedTour.is_done())).is_true()
	assert_str(shell().settings().tour_resume()).is_empty()

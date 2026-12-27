extends GdUnitTestSuite
## The Output panel cuts no value at 1280 and 1920 px (T-289, F320): each choice of each list fits its button, and a folder, a program, a
## camera path and a frame sequence show their own name, on more lines when it is long, with the path in the tooltip.

const _FOLDER := "/projects/a very long folder name for the results of the study/renders of the station"


func _mode(width: float, height := 1000.0) -> OutputMode:
	var host := Control.new()
	host.size = Vector2(width, height)
	add_child(host)
	auto_free(host)
	var mode := OutputMode.new()
	host.add_child(mode)
	var settings := UserSettings.new("")
	settings.set_output_folder(_FOLDER)
	mode.setup(null, func() -> Camera3D: return null, null, settings, host)
	mode.visible = true
	return mode


func _lists(node: Node) -> Array[OptionButton]:
	var found: Array[OptionButton] = []
	for child: Node in node.find_children("*", "OptionButton", true, false):
		if (child as Control).is_visible_in_tree():
			found.append(child)
	return found


func test_no_choice_is_cut_on_any_tab_at_1280_and_1920_px() -> void:
	for width: float in [1280.0, 1920.0]:
		var mode := _mode(width)
		var checked := 0
		for tab: int in [OutputMode.TAB_PICTURES, OutputMode.TAB_VIDEO, OutputMode.TAB_OFFLINE]:
			mode._tabs.current_tab = tab
			await get_tree().process_frame
			await get_tree().process_frame
			var sizes := {}
			for option in _lists(mode):
				sizes[option] = option.size.x
			assert_float(mode.size.x).is_less_equal(mode.get_combined_minimum_size().x + 0.5)
			for option: OptionButton in sizes:
				# What the button needs for its longest choice, against what the panel gives it.
				option.clip_text = false
				option.fit_to_longest_item = true
				await get_tree().process_frame
				assert_float(option.get_minimum_size().x).append_failure_message("%s at %.0f px" % [option.name, width]).is_less_equal(float(sizes[option]) + 0.5)
				checked += 1
			for label: Node in mode.find_children("*", "Label", true, false):
				if (label as Label).is_visible_in_tree():
					assert_bool((label as Label).clip_text).append_failure_message(String(label.name)).is_false()
		assert_int(checked).is_greater_equal(12)


func test_a_long_folder_shows_its_name_whole_with_the_path_in_the_tooltip() -> void:
	var mode := _mode(1280.0)
	await get_tree().process_frame
	await get_tree().process_frame
	var folder := mode.find_child("Folder", true, false) as Label
	assert_str(folder.text).is_equal("renders of the station")
	assert_str(folder.tooltip_text).is_equal(_FOLDER)
	assert_int(folder.mouse_filter).is_equal(Control.MOUSE_FILTER_PASS)
	assert_int(folder.get_visible_line_count()).is_equal(folder.get_line_count())
	mode._offline.offer_sequence("/tmp/2027-01-01 the fly-through of the station with every stage of the works", 25)
	mode._tabs.current_tab = OutputMode.TAB_OFFLINE
	await get_tree().process_frame
	await get_tree().process_frame
	var sequence := mode.find_child("Sequence", true, false) as Label
	assert_int(sequence.get_line_count()).is_greater(1)
	assert_int(sequence.get_visible_line_count()).is_equal(sequence.get_line_count())
	assert_float(mode.size.x).is_less_equal(OutputMode.WIDTH_PX + 24.0)


## The 3D view is about 500 px high at 1280 x 800 with the Timeline open: the panel stays inside it, and its last control can be reached.
func test_the_panel_stays_inside_a_low_view_and_every_control_can_be_reached() -> void:
	var mode := _mode(680.0, 500.0)
	mode.set_open(true)
	for tab: int in [OutputMode.TAB_PICTURES, OutputMode.TAB_VIDEO, OutputMode.TAB_OFFLINE]:
		mode._tabs.current_tab = tab
		for i in 4:
			await get_tree().process_frame
		var view := Rect2(Vector2.ZERO, Vector2(680.0, 500.0))
		assert_bool(view.encloses(mode.get_rect())).append_failure_message("tab %d: %s" % [tab, mode.get_rect()]).is_true()
		var folder := mode.find_child("ChooseFolder", true, false) as Button
		assert_bool(mode.get_global_rect().encloses(folder.get_global_rect())).is_true()
	var scroll := mode.find_child("TabScroll", true, false) as ScrollContainer
	var encode := mode.offline().render_button("encode")
	scroll.ensure_control_visible(encode)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(scroll.get_global_rect().encloses(encode.get_global_rect())).is_true()

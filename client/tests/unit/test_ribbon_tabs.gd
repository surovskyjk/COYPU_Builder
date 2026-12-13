extends GdUnitTestSuite
## The ribbon's tabs (T-174 round 2): Home holds the groups the shell shipped with, Construct holds the alignment design. One tab is
## shown at a time, its header takes no keyboard focus (the T-162 regions hold it), a command keeps its id on any tab, and a command on a hidden tab still
## reaches the command signal the shell and the alignment editor listen to.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _received: Array[StringName] = []


## gdUnit4 runs every test of a file on one instance: the spy is cleared here.
func before_test() -> void:
	_received.clear()


func _make_shell(host_size: Vector2 = Vector2(1600.0, 900.0)) -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = host_size
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	return shell


func _spy(id: StringName) -> void:
	_received.append(id)


func test_the_ribbon_holds_the_home_and_construct_tabs_and_the_alignment_command_is_on_construct() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	assert_array(ribbon.tab_ids()).is_equal([Ribbon.TAB_HOME, Ribbon.TAB_CONSTRUCT, Ribbon.TAB_REVIEW, Ribbon.TAB_MODEL, Ribbon.TAB_ANIMATE])
	assert_str(String(ribbon.tab_of(Ribbon.CMD_EDIT_DESIGN))).is_equal("construct")
	assert_str(String(ribbon.tab_of(Ribbon.CMD_FILE_NEW))).is_equal("home")
	assert_str(String(ribbon.tab_of(Ribbon.CMD_CAMERA_ORBIT))).is_equal("home")


## Integration 7: the Checks group (T-190) is the Review tab, right after Construct, so Construct keeps inside 1280 px in the compact
## ribbon. Review holds no command of its own: it comes with Construct, and a ribbon without Construct's commands has neither.
func test_the_checks_group_is_the_review_tab_after_construct_and_comes_with_it() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	assert_str(String(ribbon.tab_of_group(Ribbon.CHECKS_GROUP))).is_equal("review")
	assert_array(ribbon.groups_of(Ribbon.TAB_REVIEW)).is_equal([Ribbon.CHECKS_GROUP])
	assert_array(ribbon.groups_of(Ribbon.TAB_CONSTRUCT)).not_contains([Ribbon.CHECKS_GROUP])
	assert_int(ribbon.tab_ids().find(Ribbon.TAB_REVIEW)).is_equal(ribbon.tab_ids().find(Ribbon.TAB_CONSTRUCT) + 1)
	assert_str(ribbon.tab_button(Ribbon.TAB_REVIEW).text).is_equal(Ribbon.tab_title(Ribbon.TAB_REVIEW))
	ribbon.set_active_tab(Ribbon.TAB_REVIEW)
	await get_tree().process_frame
	assert_bool(ribbon.checks_group().is_visible_in_tree()).is_true()
	var home_only: Array[Dictionary] = []
	for command in Ribbon.default_commands():
		if not command.has("tab"):
			home_only.append(command)
	var bare: Ribbon = auto_free(Ribbon.new())
	add_child(bare)
	assert_object(bare.checks_group()).is_not_null()
	bare.build(home_only)
	assert_array(bare.tab_ids()).is_equal([Ribbon.TAB_HOME])
	assert_object(bare.checks_group()).append_failure_message("a rebuild without Review kept the old Checks group").is_null()


## Integration 7: the compact (Sandbox) ribbon shows the camera toggles as icons with their names in the tooltips, so Home keeps
## inside 1280 px beside the Review header; the docked ribbon keeps their names.
func test_the_compact_ribbon_shows_the_camera_toggles_as_icons_named_in_their_tooltips() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	var names := {Ribbon.CMD_CAMERA_ORBIT: "Orbit", Ribbon.CMD_CAMERA_WAYSIDE: "Wayside", Ribbon.CMD_CAMERA_CAB: "Cab"}
	shell.apply_preset(&"sandbox")
	await get_tree().process_frame
	for id: StringName in names:
		assert_str(ribbon.button(id).text).append_failure_message(String(id)).is_empty()
		assert_object(ribbon.button(id).icon).is_not_null()
		assert_str(ribbon.button(id).tooltip_text).starts_with(names[id])
	shell.apply_preset(&"engineering")
	await get_tree().process_frame
	for id: StringName in names:
		assert_str(ribbon.button(id).text).is_equal(names[id])


## Integration 4: the variant switcher (T-182) is the Variant group on Construct, after the Alignment group, never on Home. Like the
## ribbon's buttons it takes no keyboard focus, and its "Variants…" opens the Variants dialog through the shell.
func test_the_variant_picker_is_on_construct_after_the_alignment_group_and_opens_the_variants_dialog() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	var picker := ribbon.variant_picker()
	assert_object(picker).is_not_null()
	assert_str(String(ribbon.tab_of_group(Ribbon.VARIANT_GROUP))).is_equal("construct")
	assert_array(ribbon.groups_of(Ribbon.TAB_HOME)).not_contains([Ribbon.VARIANT_GROUP])
	var construct := ribbon.groups_of(Ribbon.TAB_CONSTRUCT)
	assert_int(construct.find(Ribbon.VARIANT_GROUP)).is_equal(construct.find(Ribbon.ALIGNMENT_GROUP) + 1)
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	await get_tree().process_frame
	assert_bool(picker.is_visible_in_tree()).is_false()
	ribbon.set_active_tab(Ribbon.TAB_CONSTRUCT)
	await get_tree().process_frame
	assert_bool(picker.is_visible_in_tree()).is_true()
	assert_int(picker.dropdown().focus_mode).is_equal(Control.FOCUS_NONE)
	assert_int(picker.manage_button().focus_mode).is_equal(Control.FOCUS_NONE)
	picker.manage_button().pressed.emit()
	await get_tree().process_frame
	assert_bool(shell.variants_dialog().visible).append_failure_message("Variants… did not open the Variants dialog").is_true()
	shell.variants_dialog().hide()


## T-178: Add parallel track is one button, on Construct, in the Alignment group right after the CSV commands. Integration 6: the
## Plan view toggle (T-175) closes the group, after it.
func test_add_parallel_track_is_one_button_in_the_alignment_group_of_construct() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	assert_str(String(ribbon.tab_of(Ribbon.CMD_ADD_PARALLEL))).is_equal("construct")
	var button := ribbon.button(Ribbon.CMD_ADD_PARALLEL)
	var group := ribbon.find_child("AlignmentGroup", true, false)
	assert_object(button.get_parent().get_parent()).is_same(group)
	assert_int(button.get_index()).is_equal(ribbon.button(Ribbon.CMD_EXPORT_CSV).get_index() + 1)
	assert_int(ribbon.button(Ribbon.CMD_CAMERA_PLAN).get_index()).is_equal(button.get_index() + 1)
	assert_object(button.get_parent()).is_same(ribbon.button(Ribbon.CMD_EXPORT_CSV).get_parent())
	assert_bool(button.toggle_mode).is_false()
	assert_object(button.icon).is_not_null()
	ribbon.command_invoked.connect(_spy)
	button.pressed.emit()
	ribbon.command_invoked.disconnect(_spy)
	assert_array(_received).is_equal([Ribbon.CMD_ADD_PARALLEL])


## T-170 B2: the third tab, Animate, holds the Runs group with Compute runs, after Home and Construct. Its header is a tab header like the
## others: no keyboard focus, and it shows the Runs group alone.
func test_the_animate_tab_holds_the_runs_group_with_compute_runs() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	assert_str(String(ribbon.tab_of(Ribbon.CMD_RUNS_COMPUTE))).is_equal("animate")
	assert_str(ribbon.tab_button(Ribbon.TAB_ANIMATE).text).is_equal("Animate")
	assert_int(ribbon.tab_button(Ribbon.TAB_ANIMATE).focus_mode).is_equal(Control.FOCUS_NONE)
	var group := ribbon.find_child("RunsGroup", true, false) as Control
	assert_object(group).is_not_null()
	assert_object(ribbon.button(Ribbon.CMD_RUNS_COMPUTE).get_parent().get_parent()).is_same(group)
	assert_str((group.find_child("Caption", false, false) as Label).text).is_equal("Runs")
	assert_object(ribbon.button(Ribbon.CMD_RUNS_COMPUTE).icon).is_not_null()
	assert_str(ribbon.button(Ribbon.CMD_RUNS_COMPUTE).tooltip_text).starts_with("Compute runs\n")
	ribbon.set_active_tab(Ribbon.TAB_ANIMATE)
	await get_tree().process_frame
	assert_bool(ribbon.button(Ribbon.CMD_RUNS_COMPUTE).is_visible_in_tree()).is_true()
	assert_bool(ribbon.button(Ribbon.CMD_EDIT_DESIGN).is_visible_in_tree()).is_false()
	assert_bool(ribbon.button(Ribbon.CMD_FILE_NEW).is_visible_in_tree()).is_false()
	ribbon.command_invoked.connect(_spy)
	ribbon.button(Ribbon.CMD_RUNS_COMPUTE).pressed.emit()
	ribbon.command_invoked.disconnect(_spy)
	assert_array(_received).is_equal([Ribbon.CMD_RUNS_COMPUTE])
	ribbon.set_active_tab(Ribbon.TAB_HOME)


## T-170 B2 (decision 1): every tab's width in both presets, at 1280 and 1600 px, is printed for the report and fits: the Engineering ribbon with
## 24 px to spare, the Sandbox one inside the window.
func test_every_tab_fits_both_presets_at_1280_and_1600_px() -> void:
	var window_size := get_window().size
	for window_px: float in [1280.0, 1600.0]:
		get_window().size = Vector2i(int(window_px), 720)
		var host := Control.new()
		host.set_anchors_preset(Control.PRESET_TOP_LEFT)
		host.size = Vector2(window_px, 720.0)
		add_child(host)
		var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
		host.add_child(shell)
		await get_tree().process_frame
		await get_tree().process_frame
		var ribbon := shell.ribbon()
		for preset in [&"engineering", &"sandbox"]:
			shell.apply_preset(preset)
			await get_tree().process_frame
			await get_tree().process_frame
			var limit := window_px - 24.0 if preset == &"engineering" else window_px
			for tab in ribbon.tab_ids():
				ribbon.set_active_tab(tab)
				await get_tree().process_frame
				await get_tree().process_frame
				var width := ribbon.get_combined_minimum_size().x
				print("T-170 ribbon tab %s in %s at %d px: %.1f px (limit %.1f)" % [tab, preset, int(window_px), width, limit])
				assert_float(width).append_failure_message("the %s tab is %.1f px wide in %s at %d px" % [tab, width, preset, int(window_px)]).is_less_equal(limit)
		host.queue_free()
		await get_tree().process_frame
	get_window().size = window_size


func test_one_tab_is_shown_and_its_header_takes_no_keyboard_focus() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	await get_tree().process_frame
	assert_bool(ribbon.tab_button(Ribbon.TAB_HOME).button_pressed).is_true()
	assert_bool(ribbon.tab_button(Ribbon.TAB_CONSTRUCT).button_pressed).is_false()
	assert_bool(ribbon.button(Ribbon.CMD_FILE_NEW).is_visible_in_tree()).is_true()
	assert_bool(ribbon.button(Ribbon.CMD_EDIT_DESIGN).is_visible_in_tree()).is_false()
	for tab in ribbon.tab_ids():
		assert_int(ribbon.tab_button(tab).focus_mode).is_equal(Control.FOCUS_NONE)
		assert_bool(ribbon.tab_button(tab).is_visible_in_tree()).is_true()
	ribbon.tab_button(Ribbon.TAB_CONSTRUCT).pressed.emit()
	await get_tree().process_frame
	assert_str(String(ribbon.active_tab())).is_equal("construct")
	assert_bool(ribbon.button(Ribbon.CMD_EDIT_DESIGN).is_visible_in_tree()).is_true()
	assert_bool(ribbon.button(Ribbon.CMD_FILE_NEW).is_visible_in_tree()).is_false()


func test_selecting_an_alignment_does_not_switch_the_tab() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	EventBus.selection_changed.emit()
	await get_tree().process_frame
	assert_str(String(ribbon.active_tab())).is_equal("home")


func test_a_command_on_a_hidden_tab_still_reaches_the_command_signal() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	await get_tree().process_frame
	var button := ribbon.button(Ribbon.CMD_EDIT_DESIGN)
	assert_bool(button.is_visible_in_tree()).is_false()
	ribbon.command_invoked.connect(_spy)
	button.set_pressed(true)
	assert_array(_received).append_failure_message("the hidden command did not reach the command signal").contains([Ribbon.CMD_EDIT_DESIGN])
	ribbon.command_invoked.disconnect(_spy)
	button.set_pressed_no_signal(false)


## The compact (Sandbox) ribbon is one row: the tab headers sit beside the commands, so the floating ribbon is no taller than a command
## and the windows placed under it keep their room (T-174 round 3). The labelled (Engineering) ribbon keeps the headers above the commands.
func test_the_compact_ribbon_holds_the_tab_headers_in_the_row_of_the_commands() -> void:
	var ribbon := Ribbon.new()
	add_child(ribbon)
	auto_free(ribbon)
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	for compact: bool in [true, false]:
		ribbon.set_compact(compact)
		await get_tree().process_frame
		await get_tree().process_frame
		var header := ribbon.tab_button(Ribbon.TAB_HOME).get_global_rect()
		var command := ribbon.button(Ribbon.CMD_CAMERA_ORBIT).get_global_rect()
		if compact:
			assert_float(absf(header.get_center().y - command.get_center().y)).append_failure_message(
				"the compact tab header is at y %.1f, the commands at y %.1f" % [header.get_center().y, command.get_center().y]).is_less(1.0)
			assert_float(ribbon.get_combined_minimum_size().y).is_less_equal(command.size.y + 1.0)
		else:
			assert_float(header.end.y).is_less_equal(command.position.y)


## T-175 (decision 1): the plan view's command is on the Construct tab, never Home, and every tab fits the window in both presets at
## 1280 and 1600 px, the labelled (Engineering) ribbon with 24 px to spare. The widths are printed for the report.
func test_the_plan_command_is_on_construct_and_every_tab_fits_both_presets_at_1280_and_1600_px() -> void:
	for width_px: float in [1280.0, 1600.0]:
		var shell := await _make_shell(Vector2(width_px, 720.0))
		var ribbon := shell.ribbon()
		assert_str(String(ribbon.tab_of(Ribbon.CMD_CAMERA_PLAN))).is_equal("construct")
		assert_bool(ribbon.button(Ribbon.CMD_CAMERA_PLAN).toggle_mode).is_true()
		for preset: StringName in [&"engineering", &"sandbox"]:
			shell.apply_preset(preset)
			for tab: StringName in ribbon.tab_ids():
				ribbon.set_active_tab(tab)
				await get_tree().process_frame
				await get_tree().process_frame
				var width := ribbon.get_combined_minimum_size().x
				var limit := width_px - 24.0 if preset == &"engineering" else width_px
				print("T-175 ribbon at %d px, %s, tab %s: %.1f px (limit %.1f)" % [int(width_px), preset, tab, width, limit])
				assert_float(width).append_failure_message("%s tab %s at %d px" % [preset, tab, int(width_px)]).is_less_equal(limit)
		ribbon.set_active_tab(Ribbon.TAB_CONSTRUCT)
		shell.apply_preset(&"engineering")

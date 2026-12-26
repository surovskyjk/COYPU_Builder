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
	assert_array(ribbon.tab_ids()).is_equal([Ribbon.TAB_HOME, Ribbon.TAB_CONSTRUCT, Ribbon.TAB_REVIEW, Ribbon.TAB_JUNCTIONS, Ribbon.TAB_MODEL,
		Ribbon.TAB_ANIMATE, Ribbon.TAB_DRAWINGS])
	assert_str(String(ribbon.tab_of(Ribbon.CMD_EDIT_DESIGN))).is_equal("construct")
	assert_str(String(ribbon.tab_of(Ribbon.CMD_FILE_NEW))).is_equal("home")
	assert_str(String(ribbon.tab_of(Ribbon.CMD_CAMERA_ORBIT))).is_equal("home")


## Integration 7: the Checks group (T-190) is the Review tab, right after Construct, so Construct keeps inside 1280 px in the compact
## ribbon. Review comes with Construct, and a ribbon without Construct's commands has neither. T-202 puts the Measure group after Checks.
func test_the_checks_group_is_the_review_tab_after_construct_and_comes_with_it() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	assert_str(String(ribbon.tab_of_group(Ribbon.CHECKS_GROUP))).is_equal("review")
	assert_array(ribbon.groups_of(Ribbon.TAB_REVIEW)).is_equal([Ribbon.CHECKS_GROUP, Ribbon.MEASURE_GROUP])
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


## T-315: a text of the ribbon is translated once. The Czech caption "Import" is an English word of the catalogue too, and a
## second translation made it "Importovat".
func test_a_caption_is_not_translated_twice() -> void:
	TranslationServer.set_locale("cs")
	var ribbon: Ribbon = auto_free(Ribbon.new())
	add_child(ribbon)
	var shown := PackedStringArray()
	for caption: Label in ribbon.find_children("Caption", "Label", true, false):
		shown.append(caption.atr(caption.text))
	TranslationServer.set_locale("en")
	assert_array(Array(shown)).contains(["Import"]).not_contains(["Importovat"])


## Integration 7: the compact (Sandbox) ribbon shows the camera toggles as icons with their names in the tooltips, so Home keeps
## inside 1280 px beside the Review header; the docked ribbon keeps their names.
func test_the_compact_ribbon_shows_the_camera_toggles_as_icons_named_in_their_tooltips() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	var names := {Ribbon.CMD_CAMERA_ORBIT: "Orbit", Ribbon.CMD_CAMERA_WAYSIDE: "Wayside", Ribbon.CMD_CAMERA_CAB: "Cab", Ribbon.CMD_CAMERA_FRONT: "In front"}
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


## T-235 A: the Output entry is a check command in a group of its own on the Animate tab, after the Runs group, and the Animate tab fits
## both presets at 1280 and 1920 px. The widths are printed for the report.
func test_the_output_entry_is_its_own_group_on_animate_and_the_tab_fits_at_1280_and_1920_px() -> void:
	var window_size := get_window().size
	for window_px: float in [1280.0, 1920.0]:
		get_window().size = Vector2i(int(window_px), 720)
		var shell := await _make_shell(Vector2(window_px, 720.0))
		var ribbon := shell.ribbon()
		assert_str(String(ribbon.tab_of(Ribbon.CMD_OUTPUT))).is_equal("animate")
		var group := ribbon.find_child("OutputGroup", true, false) as Control
		assert_object(group).is_not_null()
		assert_object(ribbon.button(Ribbon.CMD_OUTPUT).get_parent().get_parent()).is_same(group)
		assert_bool(ribbon.button(Ribbon.CMD_OUTPUT).toggle_mode).is_true()
		assert_object(ribbon.button(Ribbon.CMD_OUTPUT).icon).is_not_null()
		assert_int(Ribbon.GROUP_ORDER.find(Ribbon.OUTPUT_GROUP)).is_equal(Ribbon.GROUP_ORDER.find(Ribbon.RUNS_GROUP) + 1)
		for preset in [&"engineering", &"sandbox"]:
			shell.apply_preset(preset)
			ribbon.set_active_tab(Ribbon.TAB_ANIMATE)
			await get_tree().process_frame
			await get_tree().process_frame
			var width := ribbon.get_combined_minimum_size().x
			var limit := window_px - 24.0 if preset == &"engineering" else window_px
			print("T-235 ribbon tab animate in %s at %d px: %.1f px (limit %.1f)" % [preset, int(window_px), width, limit])
			assert_float(width).is_less_equal(limit)
			assert_bool(ribbon.button(Ribbon.CMD_OUTPUT).is_visible_in_tree()).is_true()
			assert_float(ribbon.button(Ribbon.CMD_OUTPUT).get_global_rect().end.x).is_less_equal(window_px)
		ribbon.command_invoked.connect(_spy)
		ribbon.button(Ribbon.CMD_OUTPUT).button_pressed = true
		ribbon.command_invoked.disconnect(_spy)
		ribbon.set_checked(Ribbon.CMD_OUTPUT, false)
		assert_array(_received).is_equal([Ribbon.CMD_OUTPUT])
		_received.clear()
		ribbon.set_active_tab(Ribbon.TAB_HOME)
	get_window().size = window_size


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
## T-188 (contract 9): the compact headers are one menu, which sits where they sat.
func test_the_compact_ribbon_holds_the_tab_headers_in_the_row_of_the_commands() -> void:
	var ribbon := Ribbon.new()
	add_child(ribbon)
	auto_free(ribbon)
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	for compact: bool in [true, false]:
		ribbon.set_compact(compact)
		await get_tree().process_frame
		await get_tree().process_frame
		var header := (ribbon.tab_menu() if compact else ribbon.tab_button(Ribbon.TAB_HOME)).get_global_rect()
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


## T-188 (contract 9): the compact (Sandbox) tab headers are one menu button that names the current tab and lists every tab, the current
## one checked; choosing one shows it. The labelled (Engineering) ribbon keeps its tab strip and hides the menu. The menu takes no keyboard
## focus, as the headers it stands for take none: the keyboard reaches it as it reached the strip.
func test_the_compact_tab_headers_are_one_menu_that_names_the_current_tab() -> void:
	var shell := await _make_shell()
	var ribbon := shell.ribbon()
	shell.apply_preset(&"sandbox")
	ribbon.set_active_tab(Ribbon.TAB_REVIEW)
	await get_tree().process_frame
	await get_tree().process_frame
	var menu := ribbon.tab_menu()
	assert_bool(menu.is_visible_in_tree()).is_true()
	assert_int(menu.focus_mode).is_equal(Control.FOCUS_NONE)
	assert_str(menu.text).starts_with(Ribbon.tab_title(Ribbon.TAB_REVIEW))
	for tab in ribbon.tab_ids():
		assert_bool(ribbon.tab_button(tab).is_visible_in_tree()).append_failure_message(String(tab)).is_false()
	var popup := menu.get_popup()
	assert_int(popup.item_count).is_equal(ribbon.tab_ids().size())
	for index in popup.item_count:
		var tab: StringName = popup.get_item_metadata(index)
		assert_str(popup.get_item_text(index)).is_equal(Ribbon.tab_title(tab))
		assert_bool(popup.is_item_checked(index)).is_equal(tab == Ribbon.TAB_REVIEW)
	var junctions_index := ribbon.tab_ids().find(Ribbon.TAB_JUNCTIONS)
	popup.id_pressed.emit(popup.get_item_id(junctions_index))
	await get_tree().process_frame
	assert_str(String(ribbon.active_tab())).is_equal("junctions")
	assert_str(menu.text).starts_with(Ribbon.tab_title(Ribbon.TAB_JUNCTIONS))
	assert_bool(popup.is_item_checked(junctions_index)).is_true()
	assert_bool(ribbon.button(Ribbon.CMD_JUNCTION_TURNOUT).is_visible_in_tree()).is_true()
	var width := menu.size.x
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	await get_tree().process_frame
	assert_float(menu.size.x).append_failure_message("the menu changes width with the tab").is_equal(width)
	shell.apply_preset(&"engineering")
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(menu.is_visible_in_tree()).is_false()
	for tab in ribbon.tab_ids():
		assert_bool(ribbon.tab_button(tab).is_visible_in_tree()).append_failure_message(String(tab)).is_true()


## T-188 (contract items 8 and 9): the Junctions tab holds the Family group (the picker's slot and Import family…), the Place group (the
## five tools) and the Network group (Validate topology), and fits the ribbon's limits at 1280 px in both presets; every Sandbox tab keeps
## at least 150 px within its limit at 1280 px. The widths are printed for the report.
func test_the_junctions_tab_fits_1280_px_and_every_sandbox_tab_keeps_150_px() -> void:
	var window_size := get_window().size
	get_window().size = Vector2i(1280, 720)
	var shell := await _make_shell(Vector2(1280.0, 720.0))
	var ribbon := shell.ribbon()
	assert_array(ribbon.groups_of(Ribbon.TAB_JUNCTIONS)).is_equal(
		[Ribbon.JUNCTION_FAMILY_GROUP, Ribbon.JUNCTION_TOOLS_GROUP, Ribbon.TOPOLOGY_GROUP])
	for id: StringName in [Ribbon.CMD_JUNCTION_TURNOUT, Ribbon.CMD_JUNCTION_CROSSOVER, Ribbon.CMD_JUNCTION_SCISSORS,
			Ribbon.CMD_JUNCTION_DIAMOND, Ribbon.CMD_JUNCTION_SLIP, Ribbon.CMD_JUNCTION_IMPORT_FAMILY, Ribbon.CMD_TOPOLOGY_VALIDATE]:
		assert_str(String(ribbon.tab_of(id))).append_failure_message(String(id)).is_equal("junctions")
		assert_object(ribbon.button(id).icon).append_failure_message(String(id)).is_not_null()
	assert_object(ribbon.family_slot()).is_not_null()
	# The family picker, as the Junctions addon adds it, with the longest built-in names: it fills the slot and never widens it.
	var picker := FamilyPicker.new()
	picker.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	ribbon.family_slot().add_child(picker)
	picker.set_families([
		{"name": "heavy_rail_double_slip_1in9_r190", "kind": "double_slip", "mode": "heavy_rail", "sha256": "d".repeat(64), "radius_m": 190.0,
			"crossing_ratio": 9.0},
		{"name": "heavy_rail_turnout_r190_1in7_5", "kind": "turnout", "mode": "heavy_rail", "sha256": "e".repeat(64), "radius_m": 190.0,
			"crossing_ratio": 7.5},
	])
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		await get_tree().process_frame
		await get_tree().process_frame
		var limit := 1280.0 - 24.0 if preset == &"engineering" else 1280.0
		for tab: StringName in ribbon.tab_ids():
			ribbon.set_active_tab(tab)
			await get_tree().process_frame
			await get_tree().process_frame
			var width := ribbon.get_combined_minimum_size().x
			print("T-188 ribbon at 1280 px, %s, tab %s: %.1f px (limit %.1f, spare %.1f)" % [preset, tab, width, limit, limit - width])
			assert_float(width).append_failure_message("%s tab %s" % [preset, tab]).is_less_equal(limit)
			if preset == &"sandbox":
				assert_float(limit - width).append_failure_message("sandbox tab %s keeps %.1f px" % [tab, limit - width]).is_greater_equal(150.0)
		ribbon.set_active_tab(Ribbon.TAB_JUNCTIONS)
		await get_tree().process_frame
		await get_tree().process_frame
		var expected := Ribbon.FAMILY_SLOT_COMPACT_PX if preset == &"sandbox" else Ribbon.FAMILY_SLOT_PX
		assert_float(ribbon.family_slot().size.x).is_equal_approx(expected, 0.5)
		assert_float(ribbon.button(Ribbon.CMD_TOPOLOGY_VALIDATE).get_global_rect().end.x).is_less_equal(1280.0)
	shell.apply_preset(&"engineering")
	get_window().size = window_size


## T-264 contract 4 and acceptance 4: at 1280 px the Engineering File group shows its "More ▾" menu, which holds Import pack…, and the
## menu runs the command; at 1600 px nothing leaves the row that fitted there before (only Import pack… and Pack… may), and the Model tab keeps
## its own Import pack…. The compact ribbon has no menu. The widths and what overflows are printed for the report.
func test_the_file_group_overflows_into_a_more_menu_at_1280_px_and_keeps_its_commands_at_1600_px() -> void:
	var window_size := get_window().size
	for window_px: float in [1280.0, 1600.0]:
		get_window().size = Vector2i(int(window_px), 720)
		var shell := await _make_shell(Vector2(window_px, 720.0))
		var ribbon := shell.ribbon()
		shell.apply_preset(&"engineering")
		ribbon.set_active_tab(Ribbon.TAB_HOME)
		for frame in 3:
			await get_tree().process_frame
		var width := ribbon.get_combined_minimum_size().x
		print("T-264 File group at %d px: ribbon %.1f px (limit %.1f), overflow %s" % [int(window_px), width, window_px - 24.0,
			str(ribbon.file_overflow())])
		assert_float(width).is_less_equal(window_px - 24.0)
		assert_str(String(ribbon.tab_of(Ribbon.CMD_IMPORT_PACK))).is_equal(String(Ribbon.TAB_MODEL))
		if window_px == 1280.0:
			assert_bool(ribbon.file_more_button().visible).append_failure_message("no More menu at 1280 px").is_true()
			assert_array(ribbon.file_overflow()).contains([Ribbon.CMD_IMPORT_PACK, Ribbon.CMD_FILE_PACK])
			assert_bool(ribbon.file_import_pack_button().visible).is_false()
			var popup := ribbon.file_more_button().get_popup()
			var texts: Array[String] = []
			for index in popup.item_count:
				texts.append(popup.get_item_text(index))
			assert_array(texts).contains(["Import pack…"])
			ribbon.command_invoked.connect(_spy)
			popup.id_pressed.emit(popup.get_item_id(texts.find("Import pack…")))
			assert_array(_received).is_equal([Ribbon.CMD_IMPORT_PACK])
			ribbon.command_invoked.disconnect(_spy)
			# T-268 (F368): More ▾ has an icon over its text and lines up with its neighbours, top and height alike
			var more := ribbon.file_more_button()
			assert_object(more.icon).append_failure_message("More ▾ has no icon").is_not_null()
			assert_int(more.vertical_icon_alignment).is_equal(VERTICAL_ALIGNMENT_TOP)
			var recent := ribbon.button(Ribbon.CMD_FILE_RECENT).get_global_rect()
			var open := ribbon.button(Ribbon.CMD_FILE_OPEN).get_global_rect()
			print("T-268 More at 1280 px: %s, Recent %s" % [str(more.get_global_rect()), str(recent)])
			assert_float(more.get_global_rect().position.y).is_equal_approx(open.position.y, 0.5)
			assert_float(more.get_global_rect().size.y).is_equal_approx(open.size.y, 0.5)
			assert_float(recent.size.y).is_equal_approx(open.size.y, 0.5)
		else:
			for id: StringName in ribbon.file_overflow():
				assert_array([Ribbon.CMD_IMPORT_PACK, Ribbon.CMD_FILE_PACK]).append_failure_message("%s left the File group at 1600 px" % id).contains([id])
			for id: StringName in [Ribbon.CMD_FILE_OPEN_RUN, Ribbon.CMD_FILE_SAVE_AS]:
				assert_bool(ribbon.button(id).visible).append_failure_message(String(id)).is_true()
		shell.apply_preset(&"sandbox")
		for frame in 2:
			await get_tree().process_frame
		assert_bool(ribbon.file_more_button().visible).append_failure_message("the compact ribbon has a More menu").is_false()
		assert_array(ribbon.file_overflow()).is_empty()
		shell.apply_preset(&"engineering")
		await get_tree().process_frame
	get_window().size = window_size


func test_every_group_has_a_title_of_its_own_so_it_can_be_translated() -> void:
	var titles := Ribbon.group_titles()
	for group in Ribbon.GROUP_ORDER:
		assert_bool(titles.has(group)).append_failure_message("no title: %s" % group).is_true()

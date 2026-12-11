extends GdUnitTestSuite
## The ribbon's tabs (T-174 round 2): Home holds the groups the shell shipped with, Construct holds the alignment design. One tab is
## shown at a time, its header takes no keyboard focus (the T-162 regions hold it), a command keeps its id on any tab, and a command on a hidden tab still
## reaches the command signal the shell and the alignment editor listen to.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _received: Array[StringName] = []


## gdUnit4 runs every test of a file on one instance: the spy is cleared here.
func before_test() -> void:
	_received.clear()


func _make_shell() -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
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
	assert_array(ribbon.tab_ids()).is_equal([Ribbon.TAB_HOME, Ribbon.TAB_CONSTRUCT])
	assert_str(String(ribbon.tab_of(Ribbon.CMD_EDIT_DESIGN))).is_equal("construct")
	assert_str(String(ribbon.tab_of(Ribbon.CMD_FILE_NEW))).is_equal("home")
	assert_str(String(ribbon.tab_of(Ribbon.CMD_CAMERA_ORBIT))).is_equal("home")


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

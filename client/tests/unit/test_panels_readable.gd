extends GdUnitTestSuite
## Panels one can read (T-301): the contrast of every named text colour on every panel of both styles, the round choices' icons, the
## Settings grid, the Output panel's theme and the Import dialog before anything is chosen.

const MIN_CONTRAST := 4.5
const PANELS: Array[StringName] = [&"PanelContainer", &"DockPanel", &"DockHeader", &"RibbonBar", &"StatusBar", &"TimelinePill", &"FieldPanel",
	&"AcceptDialog", &"PopupPanel", &"PopupMenu", &"ItemList"]
const DISABLED: Array[StringName] = [&"Button", &"CheckBox", &"CheckButton", &"OptionButton", &"PopupMenu", &"TabContainer", &"ItemList"]


func test_every_named_text_colour_reads_on_every_panel_of_both_styles() -> void:
	for id in UiPreset.ids():
		var theme := UiPreset.builtin(id).theme
		var inks := {}
		for kind in ThemeText.KINDS:
			assert_bool(theme.has_color(&"font_color", kind)).append_failure_message("%s has no %s" % [id, kind]).is_true()
			inks[kind] = theme.get_color(&"font_color", kind)
		for type in DISABLED:
			inks["disabled %s" % type] = theme.get_color(&"font_disabled_color", type)
		for panel in PANELS:
			# A translucent panel stands on the style's plain one.
			var ground := (theme.get_stylebox(&"panel", &"PanelContainer") as StyleBoxFlat).bg_color
			ground = ground.blend((theme.get_stylebox(&"panel", panel) as StyleBoxFlat).bg_color)
			assert_float(ground.a).is_equal(1.0)
			for ink: Variant in inks:
				var ratio := LibraryPanel.contrast_ratio(inks[ink], ground)
				assert_float(ratio).append_failure_message("%s on %s of %s reads %.2f to 1" % [ink, panel, id, ratio]).is_greater_equal(MIN_CONTRAST)


func test_a_colour_read_for_a_row_follows_the_theme() -> void:
	var view := QuantitiesCompareView.new()
	auto_free(view)
	add_child(view)
	var table := view.find_child("CompareTable", true, false) as Tree
	var row := table.create_item(table.create_item())
	row.set_metadata(QuantitiesCompareView.COL_CHANGE, CompareDialog.STATE_REMOVED)
	for id in UiPreset.ids() + UiPreset.ids():
		view.theme = UiPreset.builtin(id).theme
		await get_tree().process_frame
		assert_that(row.get_custom_color(QuantitiesCompareView.COL_CHANGE)).append_failure_message(id).is_equal(view.theme.get_color(&"font_color", ThemeText.ERROR))


func test_a_round_choice_has_the_themes_icons() -> void:
	for id in UiPreset.ids():
		var theme := UiPreset.builtin(id).theme
		for icon: StringName in [&"radio_checked", &"radio_unchecked", &"radio_checked_disabled", &"radio_unchecked_disabled"]:
			assert_bool(theme.has_icon(icon, &"CheckBox")).append_failure_message("%s of %s" % [icon, id]).is_true()


## A grid leaves a hidden child out, so each row's cells are shown together or not at all.
func test_every_row_of_the_settings_grid_keeps_its_two_columns() -> void:
	var dialog := SettingsDialog.new()
	auto_free(dialog)
	add_child(dialog)
	var refusal := dialog.find_child("ProgramRefusal", true, false) as Label
	for shown: bool in [false, true]:
		refusal.visible = shown
		var grids := dialog.find_children("*", "GridContainer", true, false)
		assert_array(grids).is_not_empty()
		for grid: GridContainer in grids:
			for index in grid.get_child_count():
				var first := grid.get_child(index - index % grid.columns) as Control
				var cell := grid.get_child(index) as Control
				assert_bool(cell.visible).append_failure_message("cell %d, %s" % [index, cell.name]).is_equal(first.visible)


func test_the_output_panel_takes_the_shells_theme_and_follows_its_style() -> void:
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	auto_free(shell)
	add_child(shell)
	await get_tree().process_frame
	var mode := OutputMode.new()
	auto_free(mode)
	add_child(mode)
	mode.setup(null, func() -> Camera3D: return null, null, UserSettings.new(""), shell)
	for id: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX, UiPreset.ENGINEERING]:
		shell.apply_preset(id)
		assert_object(mode.theme).append_failure_message(id).is_same(shell.theme)
	assert_bool(mode.has_theme_stylebox_override(&"panel")).is_false()
	var card := mode.get_theme_stylebox(&"panel") as StyleBoxFlat
	for label: Label in mode.find_children("*", "Label", true, false):
		assert_float(LibraryPanel.contrast_ratio(label.get_theme_color(&"font_color"), card.bg_color)) \
				.append_failure_message(label.text).is_greater_equal(MIN_CONTRAST)
	# A tab bar of its own takes the look of the shell's tabs, not the engine's grey.
	var tabs := mode.find_child("Tabs", true, false) as TabBar
	for part: StringName in [&"tab_selected", &"tab_unselected", &"tab_hovered", &"tab_disabled"]:
		assert_object(tabs.get_theme_stylebox(part)).append_failure_message(part).is_same(shell.theme.get_stylebox(part, &"TabContainer"))


func test_the_import_dialog_opens_without_an_error_and_offers_a_new_project() -> void:
	var was := Session._project_id
	Session._project_id = ""
	var dialog := ImportDialog.new()
	auto_free(dialog)
	add_child(dialog)
	dialog._refresh_buttons()
	var button := dialog.find_child("NewProject", true, false) as Button
	var asked := [0]
	dialog.new_project_requested.connect(func() -> void: asked[0] += 1)
	button.pressed.emit()
	var offered := button.visible
	var kind: StringName = dialog._hint.theme_type_variation
	Session._project_id = "p"
	dialog._refresh_buttons()
	var offered_with_one := button.visible
	Session._project_id = was
	assert_that(kind).is_equal(ThemeText.MUTED)
	assert_bool(offered).is_true()
	assert_int(asked[0]).is_equal(1)
	assert_bool(offered_with_one).is_false()

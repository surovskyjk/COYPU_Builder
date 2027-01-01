extends GdUnitTestSuite
## The header and the ribbon (T-174, T-347): six tabs named after the work, every command in one place of [RibbonRows], the rest in menus. A
## command keeps its id wherever it stands, takes no keyboard focus, and reaches the command signal also from a hidden tab. The tests of what
## fits have every addon's commands in the row.

const _TABS: Array[StringName] = [
	Ribbon.TAB_HOME, Ribbon.TAB_CONSTRUCT, Ribbon.TAB_MODEL, Ribbon.TAB_REVIEW, Ribbon.TAB_ANIMATE, Ribbon.TAB_DRAWINGS]
const _WIDE := Vector2(1600.0, 900.0)
const _NARROW := Vector2(1280.0, 720.0)

var _received: Array[StringName] = []
var _window := Vector2i.ZERO


## gdUnit4 runs every test of a file on one instance: the spy is cleared here.
func before_test() -> void:
	_received.clear()
	_window = get_window().size


func after_test() -> void:
	TranslationServer.set_locale("en")
	get_window().size = _window


func _shell(size := _WIDE, locale := "en", project_open := true) -> UiShell:
	return await FullRibbon.shell(self, size, locale, project_open)


func _settle() -> void:
	await FullRibbon.settle(self)


func _spy(id: StringName) -> void:
	_received.append(id)


# --- where a command stands ----------------------------------------------------------------------------------

func test_the_six_tabs_stand_in_the_order_of_the_work() -> void:
	var ribbon := (await _shell()).ribbon()
	assert_array(ribbon.tab_ids()).is_equal(_TABS)
	assert_array(_TABS.map(func(tab: StringName) -> String: return ribbon.tab_button(tab).text)).is_equal(
		["Project", "Track and junctions", "Model", "Review", "Run", "Drawings"])
	var czech := (await _shell(_WIDE, "cs")).ribbon()
	assert_array(_TABS.map(func(tab: StringName) -> String: return czech.tab_button(tab).text)).is_equal(
		["Projekt", "Osa a výhybky", "Model", "Kontrola", "Jízda", "Výkresy"])


## No command got lost and none is named that nobody brings: what the app's groups give and what [RibbonRows] places are the same ids.
func test_every_command_has_exactly_one_place_and_every_place_has_its_command() -> void:
	var ribbon := (await _shell()).ribbon()
	var places := {}
	var rows := RibbonRows.tabs()
	for tab: StringName in rows:
		for group: Array in rows[tab]:
			for entry: Variant in group:
				if entry is Dictionary and (entry.has("copy") or entry.get("menu") == &"export"):
					continue
				for id in RibbonRows.ids_of(entry):
					if [&"junction.family", Ribbon.CMD_IFC_IMPORT_ALIGNMENTS].has(id):
						continue  # each tool lists the families of its own kind; the import of IFC tracks is among the imports and in IFC ▾
					assert_bool(places.has(id)).append_failure_message("%s stands twice" % id).is_false()
					places[id] = tab
	var elsewhere: Array[StringName] = [Ribbon.CMD_UNDO, Ribbon.CMD_REDO, Ribbon.CMD_CAMERA_ORBIT, Ribbon.CMD_CAMERA_WAYSIDE, Ribbon.CMD_CAMERA_CAB,
		Ribbon.CMD_CAMERA_FRONT, Ribbon.CMD_VIEW_MODE, Ribbon.CMD_SOURCE_BOUNDARIES, &"vr.enter", &"vr.leave", &"vr.connect", Ribbon.CMD_LOOK, &"junction.family", Ribbon.CMD_IFC_IMPORT_ALIGNMENTS,
		Ribbon.CMD_EXPORT_ENVELOPE]
	for id: StringName in ribbon._controls:
		assert_bool(places.has(id) or elsewhere.has(id)).append_failure_message("%s has no place in the ribbon" % id).is_true()
	for id: StringName in places:
		assert_bool(ribbon._controls.has(id)).append_failure_message("nobody brings %s" % id).is_true()
	assert_str(String(ribbon.tab_of(Ribbon.CMD_EXPORT_ENVELOPE))).is_equal("home")
	assert_str(String(ribbon.tab_of(Ribbon.CMD_IFC_EXPORT))).is_equal("model")
	assert_str(String(ribbon.tab_of(Ribbon.CMD_MEASURE))).is_equal("model")
	assert_str(String(ribbon.tab_of(Ribbon.CMD_CAMERA_ORBIT))).is_empty()


## The commands of the ribbon with eight tabs, as they were before T-347 (`ifc.menu` is the menu IFC ▾ now).
const _BEFORE: Array[StringName] = [
	&"file.new", &"file.open", &"file.save", &"file.save_as", &"file.pack", &"file.open_run", &"file.recent", &"import.sources",
	&"import.references", &"corridor.export_envelope", &"alignment.edit_design", &"alignment.draw_design", &"alignment.import_csv",
	&"alignment.export_csv", &"alignment.add_parallel", &"view.camera_plan", &"structure.place", &"corridor.build",
	&"corridor.cross_section", &"review.measure", &"runs.compute", &"output.mode", &"model.library", &"model.place", &"model.array",
	&"model.scatter", &"model.import_model", &"file.import_pack", &"model.add_label", &"model.snap_track", &"model.snap_height",
	&"model.snap_attach", &"junction.import_family", &"junction.turnout", &"junction.crossover", &"junction.scissors",
	&"junction.diamond", &"junction.slip", &"junction.validate_topology", &"sheets.page", &"sheets.generate_set",
	&"sheets.new_sheet", &"sheets.export", &"model.export_dxf", &"sheets.import_template", &"view.camera_orbit",
	&"view.camera_wayside", &"view.camera_cab", &"view.camera_front", &"view.mode", &"view.source_boundaries", &"app.settings",
]


func test_no_command_of_the_old_ribbon_is_lost() -> void:
	var ribbon := (await _shell()).ribbon()
	for id in _BEFORE:
		assert_object(ribbon.button(id)).append_failure_message("%s is gone" % id).is_not_null()
		if id == Ribbon.CMD_SOURCE_BOUNDARIES:  # an entry of the menu View (test_view_state.gd)
			continue
		if not ribbon.tab_of(id).is_empty() and ribbon.active_tab() != ribbon.tab_of(id):
			ribbon.set_active_tab(ribbon.tab_of(id))
			await _settle()
		assert_object(ribbon.stand_in(ribbon.button(id))).append_failure_message("%s cannot be reached" % id).is_not_null()
	assert_object(ribbon.menu(&"ifc")).is_not_null()


## In both styles every entry of every menu has a name, and no two of one menu have the same.
func test_every_entry_of_a_menu_has_a_name_of_its_own() -> void:
	for locale: String in ["en", "cs"]:
		var shell := await _shell(_WIDE, locale)
		for preset: StringName in [&"engineering", &"sandbox"]:
			shell.apply_preset(preset)
			await _settle()
			for found: Node in shell.ribbon().find_children("*", "RibbonMenu", true, false):
				var menu := found as RibbonMenu
				menu.fill()
				var seen := {}
				var popup := menu.get_popup()
				for index in popup.item_count:
					if popup.is_item_separator(index):
						continue
					var title := popup.get_item_text(index)
					var what := "%s, %s, %s: '%s'" % [locale, preset, menu.get_path(), title]
					assert_str(title).append_failure_message(what).is_not_empty()
					assert_bool(seen.has(title)).append_failure_message(what).is_false()
					seen[title] = true


func test_a_menu_that_needs_a_project_says_so() -> void:
	var ribbon := (await _shell(_WIDE, "en", false)).ribbon()
	assert_bool(ribbon.menu(&"ifc").disabled).is_true()
	assert_str(ribbon.menu(&"ifc").tooltip_text).contains(Ribbon.no_project_text())
	ribbon.set_project_open(true)
	assert_bool(ribbon.menu(&"ifc").disabled).is_false()
	assert_str(ribbon.menu(&"ifc").tooltip_text).not_contains(Ribbon.no_project_text())


## Whatever the width, each command of a tab can be reached there: by its own button, or by a menu that holds it.
func test_every_command_can_be_reached_on_its_tab_at_1280_px() -> void:
	var shell := await _shell(_NARROW, "cs")
	var ribbon := shell.ribbon()
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		for tab in _TABS:
			ribbon.set_active_tab(tab)
			await _settle()
			for id: StringName in ribbon._controls:
				if ribbon.tab_of(id) == tab:
					assert_object(ribbon.stand_in(ribbon._controls[id])).append_failure_message("%s on %s in %s" % [id, tab, preset]).is_not_null()


func test_a_ribbon_without_the_addons_leaves_their_places_out() -> void:
	var ribbon: Ribbon = auto_free(Ribbon.new())
	add_child(ribbon)
	assert_array(ribbon.tab_ids()).is_equal(_TABS)
	assert_object(ribbon.menu(&"cables")).is_null()
	assert_object(ribbon.button(Ribbon.CMD_PLACE_STRUCTURE)).is_not_null()
	ribbon.add_group(Ribbon.CABLES_GROUP, CablesGroup.new())
	assert_object(ribbon.menu(&"cables")).is_not_null()
	assert_object(ribbon.added_group(Ribbon.CABLES_GROUP)).is_not_null()
	ribbon.build([] as Array[Dictionary])
	assert_object(ribbon.button(Ribbon.CMD_PLACE_STRUCTURE)).is_null()


# --- what fits -----------------------------------------------------------------------------------------------

## Every tab with everything in it, in both styles, both languages and at three widths. The widths are printed for the report.
func test_every_tab_fits_in_both_styles_and_both_languages() -> void:
	for locale: String in ["en", "cs"]:
		for size: Vector2 in [_NARROW, _WIDE, Vector2(1920.0, 1080.0)]:
			var shell := await _shell(size, locale)
			var ribbon := shell.ribbon()
			for preset: StringName in [&"engineering", &"sandbox"]:
				shell.apply_preset(preset)
				for tab in _TABS:
					ribbon.set_active_tab(tab)
					await _settle()
					var width := ribbon.get_combined_minimum_size().x
					var what := "%s, %s, %s at %d px" % [locale, preset, tab, int(size.x)]
					print("T-347 ribbon %s: %.0f px, in More: %d" % [what, width, ribbon.overflow().size()])
					assert_float(width).append_failure_message(what).is_less_equal(size.x)
					assert_float(ribbon.get_global_rect().end.x).append_failure_message(what).is_less_equal(size.x + 0.5)
					if preset == &"engineering" and size.x >= 1600.0:
						assert_int(ribbon.overflow().size()).append_failure_message(what).is_equal(0)


## What has no room goes to "More ▾" from the end of the row, keeps its order, works from there, and comes back with the width.
func test_the_end_of_a_row_that_is_too_long_moves_to_more() -> void:
	var shell := await _shell(Vector2(1000.0, 720.0))
	var ribbon := shell.ribbon()
	ribbon.set_active_tab(Ribbon.TAB_MODEL)
	await _settle()
	var more := ribbon.more_button()
	assert_bool(more.visible).is_true()
	assert_bool(ribbon.menu(&"ifc").is_visible_in_tree()).is_false()
	assert_object(ribbon.stand_in(ribbon.button(Ribbon.CMD_IFC_EXPORT))).is_same(more)
	assert_bool(ribbon.button(Ribbon.CMD_SELECT).is_visible_in_tree()).is_true()
	ribbon.command_invoked.connect(_spy)
	assert_bool(FullRibbon.choose(more, "Export glTF…")).is_true()
	ribbon.command_invoked.disconnect(_spy)
	assert_array(_received).is_equal([Ribbon.CMD_GLTF_EXPORT])
	shell.gltf_export_dialog().hide()
	(shell.get_parent() as Control).size = Vector2(1920.0, 1080.0)
	await _settle()
	assert_bool(more.visible).is_false()
	assert_bool(ribbon.menu(&"ifc").is_visible_in_tree()).is_true()


# --- the header ----------------------------------------------------------------------------------------------

func test_the_header_names_the_app_and_the_project_and_keeps_undo_and_redo() -> void:
	var ribbon := (await _shell()).ribbon()
	var header := PackedStringArray()
	for label: Label in ribbon.find_children("*", "Label", true, false):
		header.append(label.text)
	assert_array(Array(header)).contains(["COYPU", "Builder"])
	ribbon.set_project_name("scenario_1")
	assert_bool(ribbon.find_children("*", "Label", true, false).any(func(label: Label) -> bool: return label.text == "scenario_1")).is_true()
	ribbon.command_invoked.connect(_spy)
	for tab: StringName in [Ribbon.TAB_HOME, Ribbon.TAB_DRAWINGS]:
		ribbon.set_active_tab(tab)
		for id: StringName in [Ribbon.CMD_UNDO, Ribbon.CMD_REDO]:
			assert_bool(ribbon.button(id).is_visible_in_tree()).is_true()
			assert_str(ribbon.button(id).tooltip_text).is_not_empty()
	ribbon.button(Ribbon.CMD_UNDO).pressed.emit()
	ribbon.command_invoked.disconnect(_spy)
	assert_array(_received).is_equal([Ribbon.CMD_UNDO])


func test_one_tab_is_shown_and_its_header_takes_no_keyboard_focus() -> void:
	var ribbon := (await _shell()).ribbon()
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	await _settle()
	assert_bool(ribbon.tab_button(Ribbon.TAB_HOME).button_pressed).is_true()
	assert_bool(ribbon.tab_button(Ribbon.TAB_CONSTRUCT).button_pressed).is_false()
	assert_bool(ribbon.button(Ribbon.CMD_FILE_NEW).is_visible_in_tree()).is_true()
	assert_bool(ribbon.button(Ribbon.CMD_EDIT_DESIGN).is_visible_in_tree()).is_false()
	for tab in ribbon.tab_ids():
		assert_int(ribbon.tab_button(tab).focus_mode).is_equal(Control.FOCUS_NONE)
		assert_bool(ribbon.tab_button(tab).is_visible_in_tree()).is_true()
	ribbon.tab_button(Ribbon.TAB_CONSTRUCT).pressed.emit()
	await _settle()
	assert_str(String(ribbon.active_tab())).is_equal("construct")
	assert_bool(ribbon.button(Ribbon.CMD_EDIT_DESIGN).is_visible_in_tree()).is_true()
	assert_bool(ribbon.button(Ribbon.CMD_FILE_NEW).is_visible_in_tree()).is_false()


## The open tab has strong letters; the headers do not move with it.
func test_the_headers_stay_where_they_are_when_the_tab_changes() -> void:
	var ribbon := (await _shell()).ribbon()
	var places := func() -> Array: return _TABS.map(func(tab: StringName) -> Rect2: return ribbon.tab_button(tab).get_global_rect())
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	await _settle()
	var before: Array = places.call()
	ribbon.set_active_tab(Ribbon.TAB_CONSTRUCT)
	await _settle()
	assert_array(places.call()).is_equal(before)


func test_selecting_an_alignment_does_not_switch_the_tab() -> void:
	var ribbon := (await _shell()).ribbon()
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	EventBus.selection_changed.emit()
	await _settle()
	assert_str(String(ribbon.active_tab())).is_equal("home")


# --- the compact ribbon --------------------------------------------------------------------------------------

## The compact (Sandbox) ribbon is one row: the tab headers sit beside the commands, so the floating ribbon is no taller than a command
## and the windows placed under it keep their room (T-174 round 3). The labelled (Engineering) ribbon keeps the headers above the commands.
## T-188 (contract 9): the compact headers are one menu, which sits where they sat.
func test_the_compact_ribbon_holds_the_tab_headers_in_the_row_of_the_commands() -> void:
	var ribbon: Ribbon = auto_free(Ribbon.new())
	add_child(ribbon)
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	for compact: bool in [true, false]:
		ribbon.set_compact(compact)
		await _settle()
		var header := (ribbon.tab_menu() if compact else ribbon.tab_button(Ribbon.TAB_HOME)).get_global_rect()
		var command := ribbon.button(Ribbon.CMD_FILE_NEW).get_global_rect()
		if compact:
			assert_float(absf(header.get_center().y - command.get_center().y)).append_failure_message(
				"the compact tab header is at y %.1f, the commands at y %.1f" % [header.get_center().y, command.get_center().y]).is_less(1.0)
			assert_float(ribbon.get_combined_minimum_size().y).is_less_equal(command.size.y + 1.0)
		else:
			assert_float(header.end.y).is_less_equal(command.position.y)


## T-188 (contract 9): the compact (Sandbox) tab headers are one menu button that names the current tab and lists every tab, the current
## one checked; choosing one shows it. The labelled (Engineering) ribbon keeps its tab strip and hides the menu.
func test_the_compact_tab_headers_are_one_menu_that_names_the_current_tab() -> void:
	var shell := await _shell()
	var ribbon := shell.ribbon()
	shell.apply_preset(&"sandbox")
	ribbon.set_active_tab(Ribbon.TAB_REVIEW)
	await _settle()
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
	var construct := ribbon.tab_ids().find(Ribbon.TAB_CONSTRUCT)
	popup.id_pressed.emit(popup.get_item_id(construct))
	await _settle()
	assert_str(String(ribbon.active_tab())).is_equal("construct")
	assert_str(menu.text).starts_with(Ribbon.tab_title(Ribbon.TAB_CONSTRUCT))
	assert_bool(popup.is_item_checked(construct)).is_true()
	assert_bool(ribbon.button(Ribbon.CMD_JUNCTION_TURNOUT).is_visible_in_tree()).is_true()
	var width := menu.size.x
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	await _settle()
	assert_float(menu.size.x).append_failure_message("the menu changes width with the tab").is_equal(width)
	shell.apply_preset(&"engineering")
	await _settle()
	assert_bool(menu.is_visible_in_tree()).is_false()
	for tab in ribbon.tab_ids():
		assert_bool(ribbon.tab_button(tab).is_visible_in_tree()).append_failure_message(String(tab)).is_true()


# --- the view bar --------------------------------------------------------------------------------------------

## The cameras stand over the 3D view on every tab, with their names in both styles, inside the view.
func test_the_cameras_stand_over_the_view_on_every_tab() -> void:
	for size: Vector2 in [_NARROW, _WIDE]:
		var shell := await _shell(size, "cs")
		var ribbon := shell.ribbon()
		for preset: StringName in [&"engineering", &"sandbox"]:
			shell.apply_preset(preset)
			for tab: StringName in [Ribbon.TAB_HOME, Ribbon.TAB_ANIMATE]:
				ribbon.set_active_tab(tab)
				await _settle()
				assert_bool(ribbon.view_bar().is_visible_in_tree()).is_true()
				var bar := ribbon.view_bar().get_global_rect()
				assert_bool(ribbon.get_global_rect().intersects(bar)).append_failure_message("%s: the bar is under the ribbon" % preset).is_false()
				for name_of_panel: StringName in [UiShell.PANEL_LAYERS, UiShell.PANEL_INSPECTOR]:
					assert_bool(shell.panel(name_of_panel).get_global_rect().intersects(bar)).append_failure_message(
						"%s: the bar is under %s" % [preset, name_of_panel]).is_false()
			var names := {Ribbon.CMD_CAMERA_ORBIT: "Volně", Ribbon.CMD_CAMERA_WAYSIDE: "Od trati", Ribbon.CMD_CAMERA_CAB: "Z kabiny", Ribbon.CMD_CAMERA_FRONT: "Čelo"}
			for id: StringName in names:
				assert_str(ribbon.button(id).text).is_equal(names[id])


# --- the commands --------------------------------------------------------------------------------------------

func test_a_command_on_a_hidden_tab_still_reaches_the_command_signal() -> void:
	var ribbon := (await _shell()).ribbon()
	ribbon.set_active_tab(Ribbon.TAB_HOME)
	await _settle()
	var button := ribbon.button(Ribbon.CMD_EDIT_DESIGN)
	assert_bool(button.is_visible_in_tree()).is_false()
	ribbon.command_invoked.connect(_spy)
	button.set_pressed(true)
	assert_array(_received).append_failure_message("the hidden command did not reach the command signal").contains([Ribbon.CMD_EDIT_DESIGN])
	ribbon.command_invoked.disconnect(_spy)
	button.set_pressed_no_signal(false)


## Select stands for "no tool": it is on by itself, and a press ends the tool in use.
func test_select_is_on_while_no_tool_is_and_ends_the_tool_in_use() -> void:
	var ribbon := (await _shell()).ribbon()
	ribbon.set_active_tab(Ribbon.TAB_MODEL)
	await _settle()
	assert_bool(ribbon.button(Ribbon.CMD_SELECT).button_pressed).is_true()
	RibbonMenu.press(ribbon.button(Ribbon.CMD_MEASURE))
	await _settle()
	assert_bool(ribbon.button(Ribbon.CMD_MEASURE).button_pressed).is_true()
	assert_bool(ribbon.button(Ribbon.CMD_SELECT).button_pressed).is_false()
	RibbonMenu.press(ribbon.button(Ribbon.CMD_SELECT))
	await _settle()
	assert_bool(ribbon.button(Ribbon.CMD_MEASURE).button_pressed).is_false()
	assert_bool(ribbon.button(Ribbon.CMD_SELECT).button_pressed).is_true()


## Measure is on Model and on Review; both buttons are one command.
func test_a_command_that_stands_on_two_tabs_is_one_command() -> void:
	var ribbon := (await _shell()).ribbon()
	ribbon.set_active_tab(Ribbon.TAB_REVIEW)
	await _settle()
	var copies := ribbon.find_children("*", "RibbonCopy", true, false).filter(func(copy: RibbonCopy) -> bool: return copy.is_visible_in_tree())
	assert_int(copies.size()).is_equal(1)
	var copy: RibbonCopy = copies[0]
	assert_object(copy.source()).is_same(ribbon.button(Ribbon.CMD_MEASURE))
	assert_str(copy.text).is_equal(ribbon.button(Ribbon.CMD_MEASURE).text)
	copy.button_pressed = true
	copy.pressed.emit()
	await _settle()
	assert_bool(ribbon.button(Ribbon.CMD_MEASURE).button_pressed).is_true()
	assert_bool(copy.button_pressed).is_true()
	copy.pressed.emit()
	await _settle()
	assert_bool(ribbon.button(Ribbon.CMD_MEASURE).button_pressed).is_false()
	assert_bool(copy.button_pressed).is_false()


## T-182, T-347: the menu Variants ▾ on Project lists the variants, and its entries open the dialogs of the variants and the stages.
func test_the_variants_menu_opens_the_variants_dialog() -> void:
	var shell := await _shell()
	var menu := shell.ribbon().menu(&"variants")
	shell.ribbon().set_active_tab(Ribbon.TAB_HOME)
	await _settle()
	assert_bool(menu.is_visible_in_tree()).is_true()
	assert_bool(FullRibbon.choose(menu, "Variants…")).append_failure_message(str(FullRibbon.names(menu))).is_true()
	await _settle()
	assert_bool(shell.variants_dialog().visible).append_failure_message("Variants… did not open the Variants dialog").is_true()
	shell.variants_dialog().hide()


# --- the menus -----------------------------------------------------------------------------------------------

## A menu holds no command itself: it shows the state of the controls behind it and does what their press does.
func test_a_menu_reads_the_commands_behind_it_and_presses_them() -> void:
	var ribbon := (await _shell()).ribbon()
	var menu := ribbon.menu(&"snap")
	assert_array(FullRibbon.names(menu)).has_size(4)
	var track := ribbon.button(Ribbon.CMD_SNAP_TRACK)
	var was := track.button_pressed
	assert_bool(menu.get_popup().is_item_checked(0)).is_equal(was)
	assert_bool(FullRibbon.choose(menu, FullRibbon.names(menu)[0])).is_true()
	assert_bool(track.button_pressed).is_equal(not was)
	menu.fill()
	assert_bool(menu.get_popup().is_item_checked(0)).is_equal(not was)
	RibbonMenu.press(track)
	track.disabled = true
	assert_bool(FullRibbon.choose(menu, FullRibbon.names(menu)[0])).is_false()
	track.disabled = false


func test_a_menu_lists_choices_and_only_those_it_is_asked_for() -> void:
	var menu: RibbonMenu = auto_free(RibbonMenu.new())
	add_child(menu)
	var choice: OptionButton = auto_free(OptionButton.new())
	for text: String in ["one", "two", "three"]:
		choice.add_item(text)
	var chosen: Array[int] = []
	choice.item_selected.connect(func(index: int) -> void: chosen.append(index))
	menu.entries = [{"heading": "Numbers"}, {"source": choice, "keep": func(index: int) -> bool: return index != 1}]
	assert_array(FullRibbon.names(menu)).is_equal(["Numbers", "one", "three"])
	assert_bool(menu.get_popup().is_item_checked(1)).is_true()
	assert_bool(FullRibbon.choose(menu, "three")).is_true()
	assert_array(chosen).is_equal([2])
	assert_int(choice.selected).is_equal(2)


## A menu shows that a tool in it is on, and marks what is out of date.
func test_a_menu_shows_a_tool_that_is_on_and_a_warning() -> void:
	var ribbon := (await _shell()).ribbon()
	ribbon.set_active_tab(Ribbon.TAB_MODEL)
	await _settle()
	var cables := ribbon.menu(&"cables")
	assert_bool(cables.button_pressed).is_false()
	(ribbon.added_group(Ribbon.CABLES_GROUP) as CablesGroup).set_on(CablesGroup.ROUTE, true)
	await _settle()
	assert_bool(cables.button_pressed).is_true()
	ribbon.set_active_tab(Ribbon.TAB_REVIEW)
	await _settle()
	var quantities := ribbon.menu(&"quantities")
	assert_bool((quantities.get_node("Marker") as Control).visible).is_false()
	(ribbon.added_group(Ribbon.QUANTITIES_GROUP) as QuantitiesGroup).compute_button().set_meta(&"warn", true)
	await _settle()
	assert_bool((quantities.get_node("Marker") as Control).visible).is_true()


## Without a project only what works without one can be chosen, also inside the menus.
func test_the_menus_wait_for_a_project() -> void:
	var ribbon := (await _shell(_WIDE, "en", false)).ribbon()
	assert_bool(ribbon.menu(&"ifc").disabled).is_true()
	assert_bool(ribbon.menu(&"cables").disabled).is_true()
	assert_bool(ribbon.button(Ribbon.CMD_FILE_OPEN).disabled).is_false()
	ribbon.set_project_open(true)
	assert_bool(ribbon.menu(&"ifc").disabled).is_false()

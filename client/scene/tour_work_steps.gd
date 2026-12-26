class_name TourWorkSteps
extends Node
## The tutorial's names for the lessons after the second (T-323): sections and quantities, objects and rules, checks, runs and timetables,
## sheets and exports, and VR. Part of the composition root, beside [TourWiring].

const DEPTH := "formation_depth"
const DEEPER_M := 0.2
const LATE_FRAMES := 30
## The ground of the practice line: a made-up surface of gentle waves, this far to each side of the line.
const GROUND_MARGIN_M := 120.0
const GROUND_CELL_M := 20.0
const GROUND_CELLS := 60  # at most along the longer side
const GROUND_BELOW_M := 1.3  # with the waves it stays under the rail and hides no track, yet in places it is above the formation
const WAVE_HEIGHT_M := 0.9
const WAVE_LENGTH_M := 70.0
const IMPORT_TIMEOUT_SEC := 120.0
const LAMP_SEARCH := "street lamp"
const LAMP_OFFSET_M := 4.0
const SPEED_KMH := 60.0  # too fast for the curves of the practice line
const MASTS := "catenary"
## The dialogs of [method TimetablePanel.dialogs], by their place there.
const NAME_DIALOG := 0
const LINE_DIALOG := 1
const TRIPS_DIALOG := 3
## Where *Show me* writes the files of lesson 6: the app's own folder, never among the user's files.
const FILES := "user://tutorial"

var _main: Node
var _shell: UiShell
var _registry: TourRegistry
var _wiring: TourWiring
var _laying := false
var _seen := {}  # how often each thing a feature tells by a signal has happened


func setup(main: Node, shell: UiShell, registry: TourRegistry, wiring: TourWiring) -> void:
	name = "TourWorkSteps"
	_main = main
	_shell = shell
	_registry = registry
	_wiring = wiring
	_add_section()
	_add_objects()
	_add_checks()
	_add_runs()
	_add_timetable()
	_add_sheets()
	_add_exports()
	_add_vr()


# --- lesson 3: the cross-section, the regions and the quantities ---------------------------------------------

func _add_section() -> void:
	var corridor: CorridorEditor = _main.corridor_editor()
	var quantities: QuantitiesEditor = _main.quantities_editor()
	var no_regions := tr("Click the line in the 3D view or in [Layers]: its regions stand in [Inspector].")
	_registry.add_target("change.menu", _way_to_menu, no_regions)
	_registry.add_target("change.next", _next_of_change, tr("The dialog is closed. Choose [Change from here to there…] in the small menu to open it again."))
	_registry.add_target("profile.stretch", _stretch_rect, tr("Open the tab [Profile] under the view first."))
	_registry.add_target("layers.line", func() -> Rect2: return _line_row())
	_registry.add_ribbon_target("quantities.compute", func() -> Control: return quantities.group().compute_button(), Ribbon.TAB_REVIEW)
	_registry.add_target("quantities.table", func() -> Control: return quantities.panel().table(), tr("The table is closed. Press [Table] on the tab [Review]."))
	_registry.add_ribbon_target("quantities.toggle", func() -> Control: return quantities.group().table_button(), Ribbon.TAB_REVIEW)
	_registry.add_condition("cross.shown", func(_base: Variant) -> bool: return corridor.is_panel_shown())
	_registry.add_condition("cross.moved",
		func(base: Variant) -> bool:
			# A panel that has just been opened gets its first place a moment later: that is where the cut starts from.
			if is_nan(base["at"]):
				base["at"] = corridor.view().station()
			return corridor.is_panel_shown() and not is_nan(base["at"]) and not is_equal_approx(base["at"], corridor.view().station()),
		func() -> Dictionary: return {"at": corridor.view().station()})
	_registry.add_condition("change.open", func(_base: Variant) -> bool: return _next_of_change() != null or _registry.holds("stretch.made"))
	_registry.add_condition("stretch.made", func(_base: Variant) -> bool: return not _depth_table().is_empty(), Callable(),
		tr("Nothing changes along the line yet. Press [Back] and make the change first."))
	_registry.add_condition("cut.deep", func(_base: Variant) -> bool: return _is_cut_deep())
	_registry.add_condition("corridor.fresh", func(_base: Variant) -> bool:
		return _registry.holds("corridor.built") and not corridor.is_stale())
	_registry.add_condition("quantities.fresh", func(_base: Variant) -> bool:
		return quantities.session().has_result() and not quantities.session().is_stale() and not quantities.session().is_computing())
	_registry.add_condition("ground.laid", func(_base: Variant) -> bool: return _has_ground() and not _laying and _registry.holds("corridor.fresh"))
	_registry.add_action("lay_ground", _lay_ground)
	_registry.add_action("open_change", _open_change)
	_registry.add_action("change_stretch", _change_stretch)
	_registry.add_action("cut_the_stretch", _cut_the_stretch)
	_registry.add_action("compute_quantities", func() -> void:
		_shell.ribbon().set_active_tab(Ribbon.TAB_REVIEW)
		_registry.press(quantities.group().compute_button()))


func _has_ground() -> bool:
	return Session.sources().any(func(source: Dictionary) -> bool: return source.get("kind") == "terrain")


## Lays the made-up ground under the line and builds the line again, so there is something to cut and to fill.
func _lay_ground() -> void:
	var table: AlignmentTable = _main.drawn_table(_wiring.design())
	if table == null:
		return
	_laying = true
	if not _has_ground():
		var path := _file("ground.xml")
		var file := FileAccess.open(path, FileAccess.WRITE)
		file.store_string(ground_of(table))
		file.close()
		var reply := await Backend.request("import.run", {"path": path, "kind": "terrain", "name": tr("Made-up ground of the tutorial"),
			"settings": {"horizontal_crs": Session.crs()}}, IMPORT_TIMEOUT_SEC)
		if reply.type != "res":
			_registry.refusal = Messages.of_error(reply.error)
			_laying = false
			return
		EventBus.sources_changed.emit("terrain")
	if await _wiring.wait(_has_ground):
		await _main.corridor_editor().build(_wiring.design())
	_laying = false


## A LandXML surface of gentle waves round the line, a little lower than the line itself, so that some of it is cut and some filled.
static func ground_of(table: AlignmentTable) -> String:
	var first := _place_at(table, table.station_start())
	var box := Rect2()  # relative to the first point, since a rectangle has single precision only
	var height := 0.0
	var pieces := maxi(1, ceili((table.station_end() - table.station_start()) / GROUND_CELL_M))
	for piece in pieces + 1:
		var at := _place_at(table, lerpf(table.station_start(), table.station_end(), float(piece) / pieces))
		box = box.expand(Vector2(at[0] - first[0], at[1] - first[1]))
		height += at[2] / (pieces + 1)
	box = box.grow(GROUND_MARGIN_M)
	var cell := maxf(GROUND_CELL_M, maxf(box.size.x, box.size.y) / GROUND_CELLS)
	var columns := ceili(box.size.x / cell) + 1
	var rows := ceili(box.size.y / cell) + 1
	var points := PackedStringArray()
	var faces := PackedStringArray()
	for row in rows:
		for column in columns:
			var x := box.position.x + column * cell
			var y := box.position.y + row * cell
			var level := height - GROUND_BELOW_M + WAVE_HEIGHT_M * (sin(x / WAVE_LENGTH_M) + 0.3 * cos(y / WAVE_LENGTH_M))
			points.append('<P id="%d">%.3f %.3f %.3f</P>' % [points.size() + 1, first[1] + y, first[0] + x, level])
			if row > 0 and column > 0:
				var corner := row * columns + column + 1
				faces.append("<F>%d %d %d</F>" % [corner - columns - 1, corner - columns, corner])
				faces.append("<F>%d %d %d</F>" % [corner - columns - 1, corner, corner - 1])
	return ('<?xml version="1.0" encoding="UTF-8"?>\n<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2">\n'
		+ '<Units><Metric linearUnit="meter" areaUnit="squareMeter" volumeUnit="cubicMeter"/></Units>\n<Surfaces><Surface name="ground">'
		+ '<Definition surfType="TIN"><Pnts>\n%s\n</Pnts><Faces>\n%s\n</Faces></Definition></Surface></Surfaces></LandXML>\n') % [
			"\n".join(points), "\n".join(faces)]


static func _place_at(table: AlignmentTable, station: float) -> PackedFloat64Array:
	return Origin.from_render(Origin.local_of(table.position64_at(station)))


func _regions_panel() -> SectionRegionsPanel:
	var panel: Variant = _main.corridor_editor().regions_panel()
	return panel if is_instance_valid(panel) else null


func _regions() -> Array:
	return _regions_panel().regions() if _regions_panel() != null else []


## The Inspector shows the line's regions while the line is selected. False when they do not come.
func _show_line() -> bool:
	if _regions_panel() == null or not _regions_panel().is_visible_in_tree():
		Session.selection().select(SelectionState.KIND_ALIGNMENT, _wiring.design())
	return await _wiring.wait(func() -> bool: return _regions_panel() != null and not _regions().is_empty())


## The line's row in the Layers panel: the way back to its regions.
func _line_row() -> Rect2:
	var tree := _shell.layers_panel().tree()
	var row := _shell.layers_panel().row(LayersPanel.ROW_ALIGNMENT, _wiring.design())
	if row == null or not tree.is_visible_in_tree():
		return Rect2()
	var at := tree.get_item_area_rect(row, 0)
	at.position += tree.global_position - tree.get_scroll()
	return at.intersection(tree.get_global_rect())


## The region the cut stands in: its parameters are the ones the lesson changes.
func _region_of_cut() -> int:
	var cut: float = _main.corridor_editor().view().station()
	for index in _regions().size():
		if cut >= float(_regions()[index]["station_from"]) and cut <= float(_regions()[index]["station_to"]):
			return index
	return 0


func _depth_table() -> Array:
	for region: Dictionary in _regions():
		var pairs := SectionValues.numbers(Array(SectionValues.profiles_of(region).get(DEPTH, [])))
		if pairs.any(func(pair: Array) -> bool: return not is_equal_approx(float(pair[1]), float(pairs[0][1]))):
			return pairs
	return []


## What leads to the menu of the depth: the region's parameters, their group, the search that hides it, and the menu itself.
func _way_to_menu() -> Control:
	if _regions().is_empty():
		return null
	var block := _regions_panel().parameters_node(_region_of_cut())
	if block == null:
		return _regions_panel().get_node_or_null("Regions/Region%d/OverridesToggle" % _region_of_cut()) as Control
	var menu := block.menu(DEPTH)
	if menu == null or menu.is_visible_in_tree():
		return menu
	return block.get_node_or_null("Groups/%s/Head/Toggle" % SectionParameterGroups.FORMATION) as Control if block.search_field().text.is_empty() else block.search_field()


## The next thing to do in the dialog of the change: the new value, then the button that writes it.
func _next_of_change() -> Control:
	if _regions_panel() == null or _regions_panel().change_parameter() != DEPTH:
		return null
	var dialog := _regions_panel().change_dialog()
	return dialog.field("To") if dialog.table().is_empty() else dialog.get_ok_button() as Control


## Goes to the menu of the depth and chooses the change from here to there, as the user does.
func _open_change() -> void:
	if not await _show_line():
		return
	if _regions_panel().change_dialog().visible:
		if _regions_panel().change_parameter() == DEPTH:
			return
		_regions_panel().change_dialog().hide()
	if _regions_panel().parameters_node(_region_of_cut()) == null:
		_registry.press(_way_to_menu() as BaseButton)
		if not await _wiring.wait(func() -> bool: return _regions_panel() != null and _regions_panel().parameters_node(_region_of_cut()) != null):
			return
	# The dialog takes the value before the change from the row: it must have been read.
	if not await _wiring.wait(func() -> bool:
			var block := _regions_panel().parameters_node(_region_of_cut()) if _regions_panel() != null else null
			return block != null and not block.plain_value(DEPTH).is_empty()):
		return
	_regions_panel().parameters_node(_region_of_cut()).search_field().clear()
	if _way_to_menu() is Button and not _way_to_menu() is MenuButton:
		_registry.press(_way_to_menu() as BaseButton)
	var menu := _way_to_menu() as MenuButton
	if menu == null or not _registry.can_press(menu):
		return
	menu.get_popup().id_pressed.emit(RegionParameters.ITEM_CHANGE)
	if await _wiring.wait(func() -> bool: return _regions_panel() != null and _regions_panel().change_parameter() == DEPTH):
		return
	for _frame in LATE_FRAMES:  # the tour ended just now, and the dialog it asked for may still come
		if _regions_panel() != null and _regions_panel().change_parameter() == DEPTH:
			_regions_panel().change_dialog().hide()
		await get_tree().process_frame


## Fills in the change and writes it. When the tour ends meanwhile, nothing is written and the dialog goes.
func _change_stretch() -> void:
	await _open_change()
	if _regions_panel() == null or _regions_panel().change_parameter() != DEPTH:
		return
	var dialog := _regions_panel().change_dialog()
	var field := dialog.field("To") as LineEdit
	field.text = "+" + SectionValues.label(DEEPER_M, "1 cm", "m")
	field.text_changed.emit(field.text)
	var ready := await _wiring.wait(func() -> bool: return not is_instance_valid(dialog) or not dialog.visible or not dialog.get_ok_button().disabled)
	if not is_instance_valid(dialog) or not dialog.visible:
		return
	if ready:
		_registry.press(dialog.get_ok_button())
		await _wiring.wait(func() -> bool: return not is_instance_valid(dialog) or not dialog.visible or not dialog.error_text().is_empty())
	else:
		dialog.hide()


## Whether the cut stands in the deeper half of the change.
func _is_cut_deep() -> bool:
	var pairs := _depth_table()
	if pairs.is_empty() or not _main.corridor_editor().is_panel_shown():
		return false
	var depths := pairs.map(func(pair: Array) -> float: return float(pair[1]))
	return SectionValues.value_at(pairs, _main.corridor_editor().view().station()) > (depths.min() + depths.max()) * 0.5


func _cut_the_stretch() -> void:
	_shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
	await get_tree().process_frame
	var pairs := _depth_table()
	if pairs.is_empty():
		return
	var depths := pairs.map(func(pair: Array) -> float: return float(pair[1]))
	var deepest: Array = pairs.filter(func(pair: Array) -> bool: return is_equal_approx(float(pair[1]), depths.max()))
	EventBus.station_hovered.emit(_wiring.design(), (float(deepest[0][0]) + float(deepest[-1][0])) * 0.5, ProfilePanel.HOVER_SOURCE)


## The changed stretch in the profile, wide enough to be seen.
func _stretch_rect() -> Variant:
	var panel := _shell.profile_panel()
	var pairs := _depth_table()
	if pairs.is_empty() or not panel.is_visible_in_tree():
		return null
	var rect := panel.stretch_rect(float(pairs[0][0]), float(pairs[-1][0]))
	rect.position += panel.global_position
	return rect if rect.has_area() else null


# --- what several lessons use --------------------------------------------------------------------------------

## A condition that ends a step when `happened` is emitted after the step began.
func _count(name: String, happened: Signal) -> void:
	_seen[name] = 0
	var add := func() -> void: _seen[name] += 1
	var arguments := _argument_count(happened)
	happened.connect(add.unbind(arguments) if arguments > 0 else add)
	_registry.add_condition(name, func(base: Variant) -> bool: return _seen[name] > int(base), func() -> int: return _seen[name])


static func _argument_count(happened: Signal) -> int:
	for each: Dictionary in happened.get_object().get_signal_list():
		if each["name"] == happened.get_name():
			return (each["args"] as Array).size()
	return 0


func _add_dialog(name: String, dialog: Window) -> void:
	_registry.add_condition(name, func(_base: Variant) -> bool: return dialog.visible)


## A tab of the bottom panel that a feature added: its header while another tab is open, else nothing.
func _bottom_tab(tab: StringName, title: String) -> Variant:
	var tabs := _shell.bottom_tabs()
	if not tabs.is_visible_in_tree() or _shell.bottom_tab() == tab:
		return null
	for index in tabs.get_tab_count():
		if tabs.get_tab_title(index) == title:
			var rect := tabs.get_tab_bar().get_tab_rect(index)
			rect.position += tabs.get_tab_bar().get_global_rect().position
			return rect
	return null


# --- lesson 4: the library, a rule and the checks --------------------------------------------------------------

func _add_objects() -> void:
	var library: LibraryEditor = _main.library_editor()
	var systems: SystemsEditor = _main.systems_editor()
	var dialog := systems.dialog()
	_registry.add_target("library.next", func() -> Control:
		return library.panel().search_field() if library.panel().search_field().text.is_empty() else library.panel().tree() as Control,
		tr("The library is closed. Press [Library] to open it."))
	_registry.add_target("view.placing", func() -> Variant: return _wiring.view_target() if library.place_tool().is_active() else null)
	_registry.add_ribbon_target("systems.catenary", func() -> Control:
		return systems.group().menu_button() if systems.group().is_compact() else systems.group().button(MASTS) as Control, Ribbon.TAB_EQUIP)
	_registry.add_target("rule.next", func() -> Control: return _next_of_rule(dialog), tr("The dialog is closed. Press [Catenary] to open it again."))
	_registry.add_condition("library.shown", func(_base: Variant) -> bool: return library.is_panel_shown())
	_registry.add_condition("item.chosen", func(_base: Variant) -> bool: return not library.chosen().is_empty(), Callable(),
		tr("Nothing is chosen in the library yet. Press [Back] and click an item in the list."))
	_count("object.placed", library.place_tool().placed)
	_add_dialog("dialog.rule", dialog)
	_count("masts.placed", dialog.created)
	_registry.add_action("choose_lamp", func() -> void:
		await library.show_panel(true)
		library.panel().search_field().text = LAMP_SEARCH
		library.panel().search_field().text_changed.emit(LAMP_SEARCH)
		if await _wiring.wait(func() -> bool: return not library.panel().rows().is_empty()):
			library.panel().choose(library.panel().rows()[0]))
	_registry.add_action("place_lamp", _place_lamp)
	_registry.add_action("open_masts", func() -> void:
		Session.selection().select(SelectionState.KIND_ALIGNMENT, _wiring.design())
		await systems.open_dialog(MASTS))
	_registry.add_action("place_masts", _place_masts)


## The next thing to do in the dialog of a rule: a rule pack, the range, then Place.
func _next_of_rule(dialog: RuleDialog) -> Control:
	if not dialog.visible:
		return null
	if not dialog.has_pack() and not dialog.example_buttons().is_empty():
		return dialog.example_buttons()[0]
	return dialog.whole_button() if dialog.tracks().is_empty() else dialog.get_ok_button()


func _place_lamp() -> void:
	var library: LibraryEditor = _main.library_editor()
	var table: AlignmentTable = _main.drawn_table(_wiring.design())
	if table == null or not library.start_tool(LibraryEditor.PLACE):
		return
	var middle := lerpf(table.station_start(), table.station_end(), 0.5)
	var at := table.position64_at(middle)
	var beside := table.position64_at(middle + 1.0)
	var along := Vector2(beside[0] - at[0], beside[2] - at[2]).normalized() * LAMP_OFFSET_M
	var spot := Origin.from_render(Origin.local_of(PackedFloat64Array([at[0] - along.y, at[1], at[2] + along.x])))
	library.place_tool().set_pointer(spot[0], spot[1], spot[2])
	if await _wiring.wait(func() -> bool: return library.place_tool().reply().get("placement") != null):
		await library.place_tool().click(false)
	library.end_tool()


func _place_masts() -> void:
	var dialog: RuleDialog = _main.systems_editor().dialog()
	if not dialog.visible:
		await _registry.run("open_masts")
	if not dialog.has_pack() and not dialog.example_buttons().is_empty():
		_registry.press(dialog.example_buttons()[0])
		if not await _wiring.wait(func() -> bool: return dialog.has_pack()):
			return
	if dialog.tracks().is_empty():
		dialog.add_whole_design()
	if _wiring.tour().may_touch() and _registry.can_press(dialog.get_ok_button()):
		await dialog.submit()


func _add_checks() -> void:
	var checks := _shell.checks()
	var list := _shell.issue_list()
	_registry.add_ribbon_target("checks.run", func() -> Control: return _shell.ribbon().checks_group().run_button() if checks.has_active_pack() else null,
		Ribbon.TAB_REVIEW, tr("No rule pack is chosen, so nothing would be checked. Choose the one under [Example packs (made-up values)] in this list first."))
	_registry.add_ribbon_target("checks.pack", func() -> Control: return _shell.ribbon().checks_group().pack_choice(), Ribbon.TAB_REVIEW)
	_registry.add_condition("rules.active", func(_base: Variant) -> bool: return checks.has_active_pack(), Callable(),
		tr("No rule pack is chosen, so nothing is checked. Press [Back] to the step with [Run checks] and choose one."))
	_registry.add_ribbon_target("checks.count", func() -> Control: return _shell.ribbon().checks_group().count_button(), Ribbon.TAB_REVIEW)
	_registry.add_target("issues.next", func() -> Control: return list.tree() if list.selected_issue().is_empty() else list.go_button() as Control,
		tr("The list is closed. The button with the counts opens it."))
	var run := _shell.ribbon().checks_group().run_button()
	_count("checks.pressed", run.pressed)
	# The checks also run by themselves, so what counts is that the user has asked for them.
	_registry.add_condition("checks.asked",
		func(base: Variant) -> bool: return _registry.holds("checks.pressed", base) and checks.has_result() and not checks.is_running(),
		func() -> int: return _seen["checks.pressed"])
	var speed := _shell.inspector_panel().design_sections().line_speed_field()
	_registry.add_target("inspector.speed", func() -> Control: return speed,
		tr("Click the line in the 3D view or in [Layers]: its values stand in [Inspector]."))
	_registry.add_action("set_speed", func() -> void:
		Session.selection().select(SelectionState.KIND_ALIGNMENT, _wiring.design())
		if not await _wiring.wait(func() -> bool: return speed.is_visible_in_tree() and not _shell.inspector_panel().design_sections().is_loading()):
			return
		speed.set_value(SPEED_KMH)
		speed.text_submitted.emit(speed.text))
	_count("speed.typed", speed.text_submitted)
	_registry.add_condition("speed.found",
		func(base: Variant) -> bool: return _registry.holds("speed.typed", base) and not checks.issues().is_empty() and not checks.is_running(),
		func() -> int: return _seen["speed.typed"])
	_registry.add_condition("issues.shown", func(_base: Variant) -> bool: return _shell.is_issue_list_open())
	_registry.add_condition("issues.any", func(_base: Variant) -> bool: return not checks.issues().is_empty(), Callable(),
		tr("The checks found nothing on this line, so there is no place to go to. Press [Skip this step]."))
	_count("issue.visited", checks.go_requested)
	_registry.add_action("run_checks", func() -> void:
		if not checks.has_active_pack():
			for pack: Dictionary in checks.packs_for(ChecksSession.selected_mode()):
				if pack.get("source") == ChecksSession.BUILTIN:
					await checks.set_active_pack(ChecksSession.selected_mode(), String(pack["hash"]))
					break
		if await _wiring.wait(func() -> bool: return not checks.is_running()):  # while they run by themselves, the button cancels
			_registry.press(run))
	_registry.add_action("open_issues", func() -> void: _shell.show_issue_list(true))
	_registry.add_action("go_to_issue", func() -> void:
		_shell.show_issue_list(true)
		if not list.shown().is_empty():
			list.select_row(0)
			list.go_to_selected())


# --- lesson 5: a run and a timetable ---------------------------------------------------------------------------

func _add_runs() -> void:
	var dialog := _shell.run_compute().dialog()
	_registry.add_target("runs.next", func() -> Control:
		if not dialog.visible:
			return null
		return dialog.add_vehicle_button() if dialog.vehicle_boxes().is_empty() else dialog.get_ok_button() as Control,
		tr("The dialog is closed. Press [Compute runs] to open it again."))
	_add_dialog("dialog.runs", dialog)
	_registry.add_condition("run.made", func(_base: Variant) -> bool: return _main.playback() != null and _main.playback().is_bound(), Callable(),
		tr("There is no run to play yet. Press [Back] and compute one."))
	_registry.add_action("compute_run", _compute_run)


func _compute_run() -> void:
	var dialog := _shell.run_compute().dialog()
	if not dialog.visible:
		await _registry.run("command:runs.compute")
	if not await _wiring.wait(func() -> bool: return dialog.visible and not dialog.add_vehicle_button().disabled):
		return
	if dialog.vehicle_boxes().is_empty():
		var offers := dialog.add_vehicle_button().get_popup()
		var tram := String(InspectorPanel.mode_names().get("light_rail_tram", ""))
		for index in offers.item_count:
			if offers.get_item_text(index).ends_with(tram) and not offers.is_item_disabled(index):
				offers.id_pressed.emit(offers.get_item_id(index))
				break
	if await _wiring.wait(func() -> bool: return not dialog.vehicle_boxes().is_empty() and not dialog.get_ok_button().disabled):
		await dialog.run_compute()


func _add_timetable() -> void:
	var editor: TimetableEditor = _main.run_plans().timetable()
	var panel := editor.panel()
	var store := editor.store()
	var dialogs := panel.dialogs()
	var line := dialogs[LINE_DIALOG] as TimetableLineDialog
	_registry.add_target("tab.timetable", func() -> Variant: return _bottom_tab(TimetableEditor.TAB, tr("Timetable")),
		tr("Open the tab [Timetable] under the view first."))
	_registry.add_target("timetable.next", func() -> Control:
		return dialogs[NAME_DIALOG].get_ok_button() if dialogs[NAME_DIALOG].visible else panel.empty_button(), tr("Open the tab [Timetable] under the view first."))
	_registry.add_target("timetable.stops", func() -> Control:
		if not line.visible:
			return null
		return line.stops_field() if line.stops_field().text.is_empty() else line.get_ok_button() as Control,
		tr("The dialog is closed. Press [New line…] to open it again."))
	_registry.add_target("timetable.trips", func() -> Control:
		return dialogs[TRIPS_DIALOG].get_ok_button() if dialogs[TRIPS_DIALOG].visible else panel.add_trips_button())
	_registry.add_target("timetable.vehicle_tab", func() -> Variant:
		var tabs := panel.tabs()
		if not tabs.is_visible_in_tree():
			return null
		return Rect2(tabs.global_position + tabs.get_tab_rect(TimetablePanel.VEHICLE_TAB).position, tabs.get_tab_rect(TimetablePanel.VEHICLE_TAB).size))
	_registry.add_condition("timetable.shown", func(_base: Variant) -> bool: return panel.is_visible_in_tree())
	_registry.add_condition("timetable.made", func(_base: Variant) -> bool: return store.data != null, Callable(),
		tr("There is no timetable yet. Press [Back] and make one."))
	_registry.add_condition("line.made", func(_base: Variant) -> bool: return store.data != null and not store.data.lines.is_empty(), Callable(),
		tr("The timetable has no line yet. Press [Back] and add one."))
	_registry.add_condition("trips.made", func(_base: Variant) -> bool: return store.data != null and not store.data.trips.is_empty())
	_registry.add_condition("vehicles.shown", func(_base: Variant) -> bool: return panel.is_visible_in_tree() and panel.tab() == TimetablePanel.VEHICLE_TAB)
	var show := func() -> bool:
		_shell.select_bottom_tab(TimetableEditor.TAB)
		return await _wiring.wait(func() -> bool: return panel.is_visible_in_tree() and store.is_idle())
	_registry.add_action("open_timetable", func() -> void: await show.call())
	_registry.add_action("make_timetable", func() -> void:
		if await show.call():
			await panel.make_timetable(tr("Timetable %s") % Fmt.count(store.entries().size() + 1)))
	_registry.add_action("add_line", func() -> void:
		if not await show.call():
			return
		if not line.visible:
			line.open_new()
		line.stops_field().text = tr("Mill\nMarket; 2\nStation; 3")
		await line.submit())
	_registry.add_action("add_trips", func() -> void:
		if not await show.call() or not dialogs[TRIPS_DIALOG].visible and not _registry.press(panel.add_trips_button()):
			return
		if await _wiring.wait(func() -> bool: return dialogs[TRIPS_DIALOG].visible and not dialogs[TRIPS_DIALOG].get_ok_button().disabled):
			await dialogs[TRIPS_DIALOG].submit())
	_registry.add_action("show_vehicles", func() -> void:
		if await show.call():
			panel.show_tab(TimetablePanel.VEHICLE_TAB))


# --- lesson 6: the sheets and the exports ----------------------------------------------------------------------

func _add_sheets() -> void:
	var sheets: SheetsEditor = _main.sheets_editor()
	var page := sheets.page()
	var make := sheets.generation_dialog()
	_registry.add_target("set.next", func() -> Control: return make.get_ok_button() if make.visible else null,
		tr("The dialog is closed. Press [Generate set…] to open it again."))
	_registry.add_target("sheets.list", func() -> Control: return make.get_cancel_button() if make.visible else page.sheet_list() as Control,
		tr("Press [Sheets] to see the list of the sheets."))
	_registry.add_target("sheets.edit", func() -> Control: return page.edit_button(), tr("Press [Sheets] and double-click a sheet first."))
	_registry.add_target("sheets.canvas", func() -> Variant:
		if not page.is_visible_in_tree() or page.viewport_tool().adding_kind() != "key_plan":
			return null
		return _beside_card(Rect2(page.canvas().global_position + page.above_strip_area().position, page.above_strip_area().size)))
	# The profile's panel leaves a sheet no height in a small window; the timeline's is lower.
	_registry.add_action("make_room", func() -> void: _shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE))
	_add_dialog("dialog.set", make)
	_registry.add_condition("sheets.made", func(_base: Variant) -> bool:
		return sheets.session().sets().any(func(each: Dictionary) -> bool: return not (each.get("sheets", []) as Array).is_empty()), Callable(),
		tr("There is no sheet yet. Press [Back] and make some."))
	_registry.add_condition("sheet.shown", func(_base: Variant) -> bool: return sheets.is_page_shown() and not page.shown_sheet().is_empty(), Callable(),
		tr("No sheet is shown. Press [Sheets] and double-click one in the list."))
	_registry.add_condition("sheet.turned",
		func(base: Variant) -> bool: return _registry.holds("sheet.shown") and page.shown_sheet() != base,
		func() -> String: return page.shown_sheet())
	_count("part.added", page.viewport_tool().viewport_added)
	_registry.add_action("generate_sheets", func() -> void:
		if not make.visible:
			await _registry.run("command:sheets.generate_set")
		if await _wiring.wait(func() -> bool: return not make.collect_form().get("drawing_set", "").is_empty()) and _registry.can_press(make.get_ok_button()):
			await make.run())
	_registry.add_action("show_sheet", func() -> void:
		make.hide()
		for each in sheets.session().sets():
			for sheet: Dictionary in each.get("sheets", []):
				if sheet["id"] != page.shown_sheet():
					sheets.show_sheet(String(sheet["id"]))
					return)
	_registry.add_action("add_key_plan", func() -> void:
		if not _registry.holds("sheet.shown"):
			await _registry.run("show_sheet")
		if await _wiring.wait(func() -> bool: return page.canvas().has_sheet()):
			await page.viewport_tool().add_viewport("key_plan", Rect2(30.0, 30.0, 180.0, 90.0)))


## A target as wide as the window leaves the card no room beside it: the ring then goes round its left part.
func _beside_card(rect: Rect2) -> Rect2:
	var need := TourCard.WIDTH_PX + TourPlacement.GAP_PX + TourPlacement.EDGE_PX * 2.0
	if rect.position.x < need and _shell.size.x - rect.end.x < need:
		rect.size.x = maxf(rect.size.x * 0.4, _shell.size.x - need - rect.position.x)
	return rect


func _add_exports() -> void:
	var drawings: DrawingExportDialog = _main.sheets_editor().export_dialog()
	var ifc := _shell.ifc_export_dialog()
	_registry.add_target("export.ok", func() -> Control: return drawings.get_ok_button(), tr("The dialog is closed. Press [Export…] to open it again."))
	_registry.add_target("ifc.ok", func() -> Control: return ifc.get_ok_button(), tr("The dialog is closed. Press [IFC] and choose [Export IFC…] again."))
	_add_dialog("dialog.drawings", drawings)
	_add_dialog("dialog.ifc", ifc)
	_count("pdf.saved", drawings.exported)
	_count("ifc.saved", ifc.exported)
	_registry.add_action("save_pdf", func() -> void:
		if not drawings.visible:
			await _registry.run("command:sheets.export")
		drawings.path_field().text = _file("tram.pdf")
		var ticked := drawings.overwrite_check().button_pressed
		drawings.overwrite_check().button_pressed = true
		if _wiring.tour().may_touch() and _registry.can_press(drawings.get_ok_button()):
			await drawings.run_export()
		drawings.overwrite_check().button_pressed = ticked)
	_registry.add_action("open_ifc", func() -> void:
		if _registry.can_press(_shell.ribbon().button(Ribbon.CMD_IFC_MENU)):
			_shell.ribbon().command_invoked.emit(Ribbon.CMD_IFC_EXPORT))
	_registry.add_action("save_ifc", func() -> void:
		drawings.hide()
		if not ifc.visible:
			await _registry.run("open_ifc")
			if not await _wiring.wait(func() -> bool: return ifc.visible):
				return
		ifc.path_field().text = _file("tram.ifc")
		ifc.path_field().text_changed.emit(ifc.path_field().text)
		if await _wiring.wait(func() -> bool: return not ifc.get_ok_button().disabled):
			await ifc.run_export())


## A file of the tutorial's own folder; one left from an earlier time makes way.
static func _file(file_name: String) -> String:
	DirAccess.make_dir_recursive_absolute(FILES)
	var path := ProjectSettings.globalize_path(FILES.path_join(file_name))
	if FileAccess.file_exists(path):
		DirAccess.remove_absolute(path)
	return path


# --- lesson 7: VR ----------------------------------------------------------------------------------------------

func _add_vr() -> void:
	_registry.add_ribbon_target("vr.enter", func() -> Control:
		var group := _shell.ribbon().added_group(&"view")
		var button := group.find_child("EnterVr", true, false) as Control if group != null else null
		return button if button != null and button.visible else (group.find_child("LeaveVr", true, false) as Control if group != null else null),
		Ribbon.TAB_HOME)
	# The helper that gets a headset ready has its own button beside VR; its command opens it (T-324).
	_registry.add_ribbon_target("vr.connect", func() -> Control:
		var group := _shell.ribbon().added_group(&"view")
		return group.find_child("ConnectHeadset", true, false) as Control if group != null else null, Ribbon.TAB_HOME)
	var view_group := _shell.ribbon().added_group(&"view")
	if view_group != null and view_group.find_child("ConnectHeadset", true, false) != null:
		_registry.add_action("connect_headset", func() -> void: _shell.ribbon().command_invoked.emit(&"vr.connect"), false)
	_registry.add_condition("project.open", func(_base: Variant) -> bool: return not Session.project_id().is_empty(), Callable(),
		tr("Open a project first, the sample or your own: VR shows what stands in the 3D view."))
	_registry.add_condition("vr.entered", func(_base: Variant) -> bool: return _main.xr_session() != null and _main.xr_session().is_in_vr())

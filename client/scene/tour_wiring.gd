class_name TourWiring
extends Node
## The composition root's part of the tutorial (T-323): what only the features know. It names their controls, the conditions that end a
## step and what *Show me* does, so the lessons and the addon `coypu_tour` need no feature. The practice project is made here too: the
## same steps as lesson 2, one after the other.

const VIEW_INSET_PX := 40.0
const TURN_RAD := 0.15
const HANDLE_PX := 40.0
const PLACE: Array[String] = ["740000", "1040000"]
const TEMPLATE := "tram"
const LINE_M := 480.0
const SETTLE_SEC := 0.8  # the camera eases to its place
const PRACTICE_RADIUS_M := 80.0
const PLACES: Array[float] = [0.25, 0.75]  # along the profile: where *Show me* takes the cut, whichever is farther from where it stands
const OPENING_MS := 3000  # longer than a drawn line takes to open for editing
const ASK_AGAIN_MS := 500
const PICKING_MS := 10000
const WAIT_MS := 60000  # a bound for the waits of the actions, so an action that cannot go on ends

var _main: Node
var _shell: UiShell
var _tour := GuidedTour.new()
var _registry: TourRegistry
var _work := TourWorkSteps.new()
var _profile_reads := 0
var _tool_was_active := false
var _bent := {}  # the last table looked at and whether it has a curve


func setup(main: Node, shell: UiShell) -> void:
	name = "TourWiring"
	_main = main
	_shell = shell
	_registry = TourRegistry.new(shell.ribbon())
	_add_project()
	_add_view()
	_add_design()
	_add_corridor()
	_work.setup(main, shell, _registry, self)
	add_child(_work)
	add_child(_tour)
	_tour.setup(shell, _registry)
	EventBus.station_hovered.connect(func(_alignment: String, station: float, source: StringName) -> void:
		if source == ProfilePanel.HOVER_SOURCE and is_finite(station):
			_profile_reads += 1)
	if CliArgs.from_cmdline().has("vr_resume"):
		_tour.resume_after_restart()
	else:
		_tour.forget_restart()
	if not GuidedTour.making().is_empty():
		_go_on_making()


func tour() -> GuidedTour:
	return _tour


func registry() -> TourRegistry:
	return _registry


# --- the project ---------------------------------------------------------------------------------------------

func _add_project() -> void:
	var files := _shell.project_files()
	var start := _shell.start_page()
	_registry.add_target("start.sample", func() -> Control: return start.sample_button(),
		tr("Another project is open. Press [Show me]: the app opens the sample, and asks about unsaved changes first."))
	_registry.add_target("start.new", func() -> Control: return start.new_button())
	_registry.add_target("new_project.next", func() -> Control: return _next_of_new_project(),
		tr("The dialog [New project] is closed. Press [New] to open it again."))
	# While the files are busy with a project its scene is still to come, and this one goes.
	_registry.add_condition("in_sample", func(_base: Variant) -> bool:
		return not files.is_busy() and not Session.project_id().is_empty() and ProjectFiles.opened_run.get("project_id", "") == Session.project_id() \
			and ProjectFiles.opened_run.get("path", "") == start.sample_path and _is_playable())
	_registry.add_condition("in_practice", func(_base: Variant) -> bool: return GuidedTour.making().is_empty() and GuidedTour.is_practice(Session.project_id()))
	_registry.add_condition("making_practice", func(_base: Variant) -> bool: return not GuidedTour.making().is_empty())
	_registry.add_condition("dialog.new_project", func(_base: Variant) -> bool: return files.new_project_dialog().visible)
	# Only a project made with New since the step began, with no file and nothing in it. Any other is the user's, whatever opened it.
	_registry.add_condition("project.fresh",
		func(base: Variant) -> bool:
			return not files.is_busy() and not Session.project_id().is_empty() and Session.project_id() == ProjectFiles.made_new \
				and ProjectFiles.made_new != base and Session.project_state().get("path") == null and Session.alignments().is_empty(),
		func() -> String: return ProjectFiles.made_new)
	# These three send the open project nothing: ProjectFiles opens another one, and asks the user first.
	_registry.add_action("open_sample", func() -> void: await files.open_run_file(start.sample_path), false)
	_registry.add_action("create_project", _create_project, false)
	_registry.add_action("open_practice", _make_practice, false)


## The next thing to do in the New project dialog: the start, the template, the place, then Create.
func _next_of_new_project() -> Control:
	var dialog := _shell.project_files().new_project_dialog()
	if not dialog.visible:
		return null
	if not dialog.start_button(NewProjectDialog.START_TEMPLATE).button_pressed:
		return dialog.start_button(NewProjectDialog.START_TEMPLATE)
	if not dialog.template_choice().text.begins_with(TEMPLATE + " "):
		return dialog.template_choice()
	for field in dialog.place_fields():
		if field.text.strip_edges().is_empty():
			return field
	return dialog.get_ok_button()


func _create_project() -> void:
	var files := _shell.project_files()
	var dialog := files.new_project_dialog()
	if not dialog.visible:
		_registry.run("command:file.new")
		# The user may stay with the open project when asked about its unsaved changes: the files are idle again then.
		await wait(func() -> bool: return dialog.visible or not files.is_busy(), true)
	if not dialog.visible or not await wait(func() -> bool: return not dialog.visible or dialog.template_choice().item_count > 0, true) or not dialog.visible:
		return
	dialog.select_start(NewProjectDialog.START_TEMPLATE)
	for index in dialog.template_choice().item_count:
		if dialog.template_choice().get_item_text(index).begins_with(TEMPLATE + " "):
			dialog.template_choice().select(index)
			dialog.template_choice().item_selected.emit(index)
	for index in PLACE.size():
		dialog.place_fields()[index].text = PLACE[index]
	if await wait(func() -> bool: return not dialog.visible or not dialog.get_ok_button().disabled, true) and dialog.visible:
		dialog.submit()


## Makes the practice project of the lessons after the second: the tram line of lesson 2 with its body. The project files ask about
## unsaved changes; when the user stays with their project nothing happens.
func _make_practice() -> void:
	var before := ProjectFiles.made_new
	var job := {"project": ""}
	GuidedTour.set_making(job)
	await _shell.project_files().start_project({"start": NewProjectDialog.START_TEMPLATE, "template": TEMPLATE,
		"place": [-PLACE[0].to_float(), -PLACE[1].to_float()]})
	if ProjectFiles.made_new != before:
		job["project"] = ProjectFiles.made_new
	elif is_same(GuidedTour.making(), job):
		GuidedTour.set_making({})


## The scene that opens the new project draws its line and builds its body. When it is not that project, or the user ends the tour, the
## making stops where it is, and the project stays with the user.
func _go_on_making() -> void:
	var job := GuidedTour.making()
	var made := String(job["project"])
	if await wait(func() -> bool: return _main.alignment_editor().draw_tool().is_active()) and await _draw_line() \
			and await wait(func() -> bool: return not design().is_empty()) and await _build_body() and _tour.may_touch() and Session.project_id() == made:
		GuidedTour.adopt_practice(made)
	if is_same(GuidedTour.making(), job):
		GuidedTour.set_making({})


# --- the view, the cameras and the train ---------------------------------------------------------------------

func _add_view() -> void:
	var cameras: CameraManager = _main.camera_manager()
	_registry.add_target("view", func() -> Variant: return view_target() if cameras.mode() == CameraManager.Mode.ORBIT else null,
		func() -> String: return tr("Press [Orbit] first: the other cameras move by themselves.") if _shell.shown_view_page() == UiShell.WORLD_PAGE \
			else tr("The sheets cover the 3D view. Press [Sheets] on the tab [Drawings] to see it again."))
	_registry.add_target("timeline.play", func() -> Control: return _shell.timeline_bar().play_button(), tr("The play button is on the tab [Timeline]."))
	_registry.add_target("tab.timeline", func() -> Variant: return _bottom_tab_rect(UiShell.BOTTOM_TAB_TIMELINE))
	_registry.add_target("tab.profile", func() -> Variant: return _bottom_tab_rect(UiShell.BOTTOM_TAB_PROFILE))
	_registry.add_condition("view.turned",
		func(base: Variant) -> bool: return absf(angle_difference(base.x, _orbit().yaw())) + absf(base.y - _orbit().pitch()) > TURN_RAD,
		func() -> Vector2: return Vector2(_orbit().yaw(), _orbit().pitch()))
	_registry.add_condition("view.zoomed", func(base: Variant) -> bool: return absf(log(_orbit().distance() / float(base))) > 0.2,
		func() -> float: return _orbit().distance())
	_registry.add_condition("view.moved", func(base: Variant) -> bool: return base.distance_to(_orbit().pan_offset()) > 0.04 * _orbit().distance(),
		func() -> Vector3: return _orbit().pan_offset())
	_registry.add_condition("camera.cab", func(_base: Variant) -> bool: return cameras.mode() == CameraManager.Mode.CAB)
	_registry.add_condition("camera.orbit", func(_base: Variant) -> bool: return cameras.mode() == CameraManager.Mode.ORBIT)
	_registry.add_condition("look.changed", func(_base: Variant) -> bool: return Session.view().look() == ViewState.PRESENTATION)
	_registry.add_condition("train.runs", func(_base: Variant) -> bool: return _is_playable() and _main.playback().is_playing())
	_registry.add_action("turn_view", func() -> void: await _ease_view(1.1, 0.0, 1.0))
	_registry.add_action("tilt_view", func() -> void: await _ease_view(0.5, 0.55 - _orbit().pitch(), 0.7))
	_registry.add_action("zoom_view", func() -> void: await _ease_view(0.0, 0.0, 0.55))
	_registry.add_action("move_view", _drag_view)
	_registry.add_action("play_train", func() -> void:
		if _is_playable() and not _main.playback().is_playing():
			_main.playback().toggle())
	_registry.add_action("presentation_look", func() -> void: _shell.ribbon().look_chosen.emit(ViewState.PRESENTATION))
	# What a lesson changes and the user gets back as they leave it.
	_registry.add_setting("look", func() -> StringName: return Session.view().look(), func(look: StringName) -> void: _shell.ribbon().look_chosen.emit(look))
	_registry.add_setting("camera", func() -> int: return cameras.mode(), func(mode: int) -> void: cameras.set_mode(mode))
	_registry.add_setting("page", func() -> StringName: return _shell.shown_view_page(), func(page: StringName) -> void: _shell.show_view_page(page))
	_registry.add_setting("tab", func() -> StringName: return _shell.bottom_tab(), func(tab: StringName) -> void: _shell.select_bottom_tab(tab))
	_registry.add_setting("train", func() -> bool: return _is_playable() and _main.playback().is_playing(), func(playing: bool) -> void:
		if not playing and _main.playback() != null and _main.playback().is_playing():
			_main.playback().toggle())
	_registry.add_clear(_kept_clear)
	# The map gives way where the tutorial's card has no other place ([NavigationWiring]).
	_registry.add_clear(func() -> Array[Rect2]: return [_main.navigation().card().claimed_rect()] as Array[Rect2], true)


## The bends of the line being edited and the list of the sheets: the card does not cover what the user may want next.
func _kept_clear() -> Array[Rect2]:
	var out: Array[Rect2] = []
	var editor: AlignmentEditor = _main.alignment_editor()
	if editor.is_active() and view_target() != null:
		for index in editor.session().pi_count():
			var at: Variant = _handle_rect(index)
			if at != null:
				out.append(at)
	var sheets: SheetsPage = _main.sheets_editor().page()
	if sheets.is_visible_in_tree() and sheets.sheet_list().is_visible_in_tree():
		out.append(sheets.sheet_list().get_global_rect())
	return out


func _is_playable() -> bool:
	return _main.playback() != null and _main.playback().is_bound()


func _orbit() -> OrbitCamera:
	return (_main.camera_manager() as CameraManager).camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera


## The free part of the 3D view, in window pixels, smaller by what the card needs when no panel beside it leaves the card a place.
func view_target() -> Variant:
	if _shell.shown_view_page() != UiShell.WORLD_PAGE:
		return null
	var free := _shell.free_view_rect()
	var rect := Rect2(_shell.view_rect().position + free.position, free.size).grow(-VIEW_INSET_PX)
	if not rect.has_area():
		return null
	var need := TourCard.WIDTH_PX + TourPlacement.GAP_PX + TourPlacement.EDGE_PX * 2.0
	if rect.position.x < need and _shell.size.x - rect.end.x < need:
		rect.size.x = maxf(rect.size.x * 0.4, _shell.size.x - need - rect.position.x)
	return rect


func _bottom_tab_rect(tab: StringName) -> Variant:
	var tabs := _shell.bottom_tabs()
	if not tabs.is_visible_in_tree() or _shell.bottom_tab() == tab:
		return null
	var bar := tabs.get_tab_bar()
	var index := {UiShell.BOTTOM_TAB_TIMELINE: 0, UiShell.BOTTOM_TAB_PROFILE: 1}[tab] as int
	var rect := bar.get_tab_rect(index)
	rect.position += bar.get_global_rect().position
	return rect


## Turns, tilts and zooms the view while the user watches. It is a movement, not a wait: the step ends when the view has moved enough.
func _ease_view(turn: float, tilt: float, zoom: float) -> void:
	var rig := _orbit()
	var from := [rig.yaw(), rig.pitch(), rig.distance()]
	var tween := create_tween()
	tween.tween_method(func(t: float) -> void: rig.set_view(from[0] + turn * t, from[1] + tilt * t, from[2] * lerpf(1.0, zoom, t)),
		0.0, 1.0, 0.8).set_trans(Tween.TRANS_SINE)
	await tween.finished


func _drag_view() -> void:
	for _step in 24:
		_orbit().pan_by(Vector2(8.0, 3.0))
		await get_tree().process_frame


# --- the design and its profile ------------------------------------------------------------------------------

func _add_design() -> void:
	var editor: AlignmentEditor = _main.alignment_editor()
	_registry.add_target("view.drawing", func() -> Variant: return view_target() if editor.draw_tool().is_active() or _tool_is_coming() else null, _ask_for_a_line)
	_registry.add_target("view.bend", func() -> Variant: return _bend_rect(), tr("Select the line and press [Edit design]: its handles appear."))
	_registry.add_target("bend.radius", func() -> Control: return _radius_field(), tr("Click the handle of the bend first; its values appear in [Inspector]."))
	_registry.add_target("profile.plot", func() -> Variant:
		var panel := _shell.profile_panel()
		return Rect2(panel.global_position + panel.plot_rect().position, panel.plot_rect().size) if panel.is_visible_in_tree() else null,
		tr("Open the tab [Profile] under the view first."))
	_registry.add_condition("design.made", func(_base: Variant) -> bool: return _is_bent(design()), Callable(), func() -> String:
		return tr("The line is gone. Ctrl+Y brings it back if you took it back; otherwise press [Back] and draw it.") if design().is_empty() \
			else tr("The line is straight, and this lesson needs a bend. Press [Back] and draw another line."))
	_registry.add_condition("bend.picked", func(_base: Variant) -> bool: return _radius_field() != null)
	_registry.add_condition("radius.changed", _radius_changed, func() -> Dictionary: return {"radii": _radii()})
	_registry.add_condition("profile.read", func(base: Variant) -> bool: return _profile_reads > int(base), func() -> int: return _profile_reads)
	_registry.add_action("draw_line", _draw_line)
	_registry.add_action("pick_bend", _pick_bend)
	_registry.add_action("set_radius", _set_radius)
	_registry.add_action("read_profile", func() -> void:
		_shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
		var panel := _shell.profile_panel()
		await wait(func() -> bool: return panel.state() == ProfilePanel.State.READY and panel.plot_rect().has_area())
		await get_tree().process_frame
		var ends := CorridorEditor.station_range(design())
		var cut := inverse_lerp(ends.x, ends.y, _main.corridor_editor().view().station())
		var to := PLACES[0] if cut > 0.5 else PLACES[1]
		for at: float in [0.5, lerpf(0.5, to, 0.5), to]:
			panel.pointer_hover(panel.plot_rect().position + panel.plot_rect().size * Vector2(at, 0.5))
			await get_tree().process_frame)


## The design the lesson is about: the selected one, or the first with a bend, or the first.
func design() -> String:
	var target := CorridorEditor.target_design()
	if not target.is_empty():
		return target
	var first := ""
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)):
			var id := String(entry.get("alignment_id", ""))
			if _is_bent(id):
				return id
			first = id if first.is_empty() else first
	return first


## Whether the line has a curve: a line of two points has nothing to round.
func _is_bent(id: String) -> bool:
	var table: AlignmentTable = _main.drawn_table(id) if not id.is_empty() else null
	if table == null:
		return false
	if not is_same(_bent.get(id, [null])[0], table):
		_bent[id] = [table, Array(table.curvature_column()).any(func(k: float) -> bool: return absf(k) > 1.0e-6)]
	return _bent[id][1]


## A new project opens the drawing tool by itself, a moment after its scene is there.
func _tool_is_coming() -> bool:
	_tool_was_active = _tool_was_active or _main.alignment_editor().draw_tool().is_active()
	return not _tool_was_active and design().is_empty() and Session.project_id() == ProjectFiles.made_new and not Session.project_id().is_empty()


func _ask_for_a_line() -> String:
	return tr("Press [Draw design] and draw in the 3D view.") if design().is_empty() \
		else tr("The line is straight, and this lesson needs a bend. Press [Draw design] and draw another one, or press [Show me].")


func _bend_rect() -> Variant:
	return _handle_rect(1)


func _handle_rect(index: int) -> Variant:
	var editor: AlignmentEditor = _main.alignment_editor()
	if not editor.is_active() or view_target() == null or not editor.handles().in_view(index):
		return null
	var at := _shell.view_rect().position + editor.handles().screen_position(index)
	return Rect2(at - Vector2.ONE * HANDLE_PX * 0.5, Vector2.ONE * HANDLE_PX)


## The radius field of the bend shown in the Inspector, or null while no bend is selected. The two ends have no curve.
func _radius_field() -> Control:
	var editor: AlignmentEditor = _main.alignment_editor()
	var section: DesignInspectorSection = editor.section()
	if not editor.is_active() or section == null or section.kind() != &"pi" or section.index() < 1 or section.index() > editor.session().pi_count() - 2:
		return null
	return section.field("radius")


func _radii() -> Array:
	var editor: AlignmentEditor = _main.alignment_editor()
	if not editor.is_active():
		return []
	var out := []
	for index in editor.session().pi_count():
		out.append(editor.session().pi(index).get("radius"))
	return out


## The radii are read the first time the design is open, since the user may have left the editing.
func _radius_changed(base: Variant) -> bool:
	var now := _radii()
	if (base["radii"] as Array).is_empty() or (base["radii"] as Array).size() != now.size():
		base["radii"] = now
	return not now.is_empty() and now != base["radii"]


## Draws the lesson's line across the free part of the view: straight, a bend, a bend back, straight. False when it could not go on.
func _draw_line() -> bool:
	var tool: DrawDesignTool = _main.alignment_editor().draw_tool()
	if not tool.is_active():
		await _registry.run("command:alignment.draw_design")
	var rig := _orbit()
	if not await wait(func() -> bool: return tool.is_active() and rig.pitch() > 1.4 and rig.distance() > 150.0):
		return false
	# The line is as long in every window: a small view looks from higher up. The camera needs a moment to come to rest.
	await get_tree().create_timer(SETTLE_SEC).timeout
	while tool.point_count() > 0:  # the user's own beginning makes way
		tool.remove_last()
	var free := _shell.free_view_rect()
	var ends := [tool.plan_at(free.get_center() - Vector2(free.size.x * 0.4, 0.0)), tool.plan_at(free.get_center() + Vector2(free.size.x * 0.4, 0.0))]
	if ends[0] is PackedFloat64Array and ends[1] is PackedFloat64Array:
		var length := Vector2(ends[1][0] - ends[0][0], ends[1][1] - ends[0][1]).length()
		rig.set_view(rig.yaw(), rig.pitch(), rig.distance() * LINE_M / maxf(length, 1.0))
		await get_tree().create_timer(SETTLE_SEC).timeout
	for at: Vector2 in [Vector2(-0.4, 0.2), Vector2(-0.1, 0.2), Vector2(0.1, -0.2), Vector2(0.4, -0.2)]:
		tool.place_at(free.get_center() + free.size * at)
		await get_tree().process_frame
	if not _tour.may_touch():
		return false
	await tool.finish()
	return true


## Picks the first bend, and goes on until it is picked: a line just drawn is still being opened, which ends with nothing selected, and an
## opening can be slow or fail. After [constant OPENING_MS] the line is opened here.
func _pick_bend() -> void:
	var editor: AlignmentEditor = _main.alignment_editor()
	var ask_at := Time.get_ticks_msec() + OPENING_MS
	var last := Time.get_ticks_msec() + PICKING_MS
	while _radius_field() == null and Time.get_ticks_msec() < last and _tour.may_touch():
		if _is_open_for_editing():
			editor.select_pi(1)
		elif Time.get_ticks_msec() >= ask_at:
			await editor.enter(design())
			ask_at = Time.get_ticks_msec() + ASK_AGAIN_MS
		await get_tree().process_frame


func _is_open_for_editing() -> bool:
	var editor: AlignmentEditor = _main.alignment_editor()
	return editor.is_active() and editor.handles().visible and editor.session().design_id == design()


func _set_radius() -> void:
	await _pick_bend()
	if not _tour.may_touch():
		return
	var radius: Variant = _main.alignment_editor().session().pi(1).get("radius")
	var wanted := PRACTICE_RADIUS_M if radius == null or not is_equal_approx(float(radius), PRACTICE_RADIUS_M) else PRACTICE_RADIUS_M - 10.0
	await _main.alignment_editor().send_edit({"kind": "set_radius", "index": 1, "radius": wanted})


# --- the corridor --------------------------------------------------------------------------------------------

func _add_corridor() -> void:
	var corridor: CorridorEditor = _main.corridor_editor()
	_registry.add_target("section_offer.ok", func() -> Control: return corridor.region_offer().get_ok_button(),
		tr("The offer is closed. Press [Build corridor] again."))
	_registry.add_condition("section.offered", func(_base: Variant) -> bool: return corridor.region_offer().visible or _is_built())
	_registry.add_condition("corridor.built", func(_base: Variant) -> bool: return _is_built(), Callable(),
		tr("The line has no body yet. Press [Build corridor] on the tab [Construct] first."))
	_registry.add_action("take_section", _build_body)


func _is_built() -> bool:
	return not _main.corridor_editor().is_building() and not _main.corridor_editor().build_of(design()).is_empty()


func _build_body() -> bool:
	var corridor: CorridorEditor = _main.corridor_editor()
	var offer := corridor.region_offer()
	if not offer.visible:
		corridor.build(design())
		if not await wait(func() -> bool: return offer.visible or _is_built()):
			return false
		if _is_built():
			return true
	if not await wait(func() -> bool: return not offer.get_ok_button().disabled):
		return false
	await offer.accept()
	return await wait(_is_built)


## Coroutine. Waits until `ready`, at most [constant WAIT_MS]; false when it gave up, or when the open project is not the tour's any more,
## so an action that waited sends nothing to it. `anywhere` is for the actions that open a project.
func wait(ready: Callable, anywhere := false) -> bool:
	var last := Time.get_ticks_msec() + WAIT_MS
	while Time.get_ticks_msec() < last:
		if not is_inside_tree() or not (anywhere or _tour.may_touch()):
			return false
		if ready.call():
			return true
		await get_tree().process_frame
	return false

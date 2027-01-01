extends GdUnitTestSuite
## The corridor's controller (T-180, contract 2, acceptance criteria 3 and 4, amendment 2): Build corridor is a job with its progress and a
## cancel; a cancelled build leaves the corridor shown as it was, still stale, with no surface of the cancelled build; whether the
## corridor is stale is the backend's `corridor.volumes` flag, read after every `document.changed`; a stale corridor is subdued and its
## Layers group carries the badge; a rebuild refetches only the chunks the build names, and the volumes row is read again.

const DESIGN := "design-c"
const CODES := ["slope", "top"]
const STALE_TEXT_START := "The corridor is stale"

var _calls: Array = []
var _stale := false
var _reason: Variant = null
var _changed: Variant = null
var _notes: Array = []
var _cancel_next := false
var _gate_open := true


func before_test() -> void:
	_calls = []
	_stale = false
	_reason = null
	_changed = null
	_cancel_next = false
	_gate_open = true


func after_test() -> void:
	_notes = []
	for code: String in CODES:
		Session.layers().undefine(CorridorSurfaces.layer_of(code))
	Session.layers().undefine(CorridorSurfaces.LAYER_ID)


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append([method, params.duplicate(true)])
	match method:
		"corridor.build":
			while not _gate_open:
				await get_tree().process_frame
			if _cancel_next:
				return ChecksFakes.envelope("err", {}, {"code": Backend.CANCELLED_CODE, "message": "cancelled"})
			_stale = false
			return ChecksFakes.envelope("res", {"design_id": DESIGN, "revision": 4, "section_count": 1001, "recomputed": 40,
				"station_start": 0.0, "station_end": 1000.0, "spacing_m": 1.0, "codes": CODES, "chunk_count": 4,
				"changed_chunks": _changed, "notes": _notes, "volumes": {}, "terrain_revision": 1})
		"corridor.surface_mesh":
			var reply := ChecksFakes.envelope("res", {})
			var indices: Array = [params["chunk_index"]] if params.has("chunk_index") else [0, 1, 2, 3]
			var chunks: Array = []
			for index: Variant in indices:
				var i := int(index)
				chunks.append({"chunk_index": i, "station_start": 250.0 * i, "station_end": 250.0 * (i + 1), "tile_origin": [0.0, 0.0, 0.0],
					"vertex_count": 3, "index_count": 3})
				reply.blobs["vertices_%d" % i] = PackedVector3Array([Vector3.ZERO, Vector3.RIGHT, Vector3.FORWARD])
				reply.blobs["normals_%d" % i] = PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP])
				reply.blobs["uvs_%d" % i] = PackedFloat32Array([0, 0, 1, 0, 0, 1])
				reply.blobs["indices_%d" % i] = PackedInt32Array([0, 1, 2])
			reply.result = {"design_id": DESIGN, "code": params["code"], "revision": 4, "stale": _stale, "chunk_count": 4, "chunks": chunks}
			return reply
		"corridor.volumes":
			return ChecksFakes.envelope("res", {"design_id": DESIGN, "revision": 4, "stale": _stale, "stale_reason": _reason, "section_count": 1001,
				"station_start": 0.0, "station_end": 1000.0, "bin_m": 100.0, "volumes": {"cut_m3": 10.0, "fill_m3": 5.0},
				"bins": [{"station_from": 0.0, "station_to": 100.0, "cut_m3": 10.0, "fill_m3": 5.0, "mass_haul_m3": 5.0}]})
		"corridor.section":
			while not _gate_open:
				await get_tree().process_frame
			return ChecksFakes.envelope("res", {"station": params["station"], "parameters": {}})
		"job.cancel":
			_cancel_next = true
			return ChecksFakes.envelope("res", {"cancelled": true})
	return ChecksFakes.envelope("res", {})


func _editor() -> CorridorEditor:
	var editor := CorridorEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, null)
	editor.set_request_override(_request)
	return editor


func _methods() -> Array:
	return _calls.map(func(call: Array) -> String: return String(call[0]))


func _surface_fetches(from: int) -> Array:
	var found: Array = []
	for call: Array in _calls.slice(from):
		if call[0] == "corridor.surface_mesh":
			found.append("%s/%s" % [call[1]["code"], str(call[1].get("chunk_index", "all"))])
	found.sort()
	return found


## Contract 2: Build corridor is a `corridor.build` job with a job id; its surfaces are fetched whole the first time and the volumes are
## read after it.
func test_build_is_a_job_and_shows_its_surfaces_and_volumes() -> void:
	var editor := _editor()
	var reply := await editor.build(DESIGN)
	assert_str(reply.type).is_equal("res")
	var build: Dictionary = _calls[0][1]
	assert_str(String(_calls[0][0])).is_equal("corridor.build")
	assert_str(String(build["job_id"])).is_not_empty()
	assert_str(String(build["design_id"])).is_equal(DESIGN)
	assert_array(_surface_fetches(0)).is_equal(["slope/0", "slope/1", "slope/2", "slope/3", "top/0", "top/1", "top/2", "top/3"])
	assert_str(String(_methods()[-1])).is_equal("corridor.volumes")
	assert_str(editor.surfaces().design_id()).is_equal(DESIGN)
	assert_int(editor.surfaces().chunk_indices("top").size()).is_equal(4)
	assert_dict(editor.band().volumes()).is_equal(editor.volumes())
	assert_bool(editor.is_stale()).is_false()


## T-322: the Inspector's volumes and the quantities follow a build through the event bus; a cancelled one says nothing.
func test_a_finished_build_is_told_on_the_event_bus_and_a_cancelled_one_is_not() -> void:
	var told: Array = []
	var listen := func(design: String) -> void: told.append(design)
	EventBus.corridor_built.connect(listen)
	var editor := _editor()
	await editor.build(DESIGN)
	assert_array(told).is_equal([DESIGN])
	_cancel_next = true
	await editor.build(DESIGN)
	EventBus.corridor_built.disconnect(listen)
	assert_array(told).is_equal([DESIGN])


## T-317: a build's notes stand in the status bar after its own line; without notes the line stands alone.
func test_the_notes_of_a_build_are_in_its_message() -> void:
	var said: Array[String] = []
	var hear := func(text: String) -> void: said.append(text)
	EventBus.status_message.connect(hear)
	var editor := _editor()
	await editor.build(DESIGN)
	assert_str(said[-1]).is_equal(CorridorEditor.built_text(1001, 40, 8))
	_notes = [{"key": "", "args": {}, "message": "the second track is missing"}, {"key": "", "args": {}, "message": "and elsewhere"}]
	await editor.build(DESIGN)
	EventBus.status_message.disconnect(hear)
	assert_str(said[-1]).starts_with("Corridor built")
	assert_str(said[-1]).ends_with(" the second track is missing and elsewhere")


## Amendment 2 and contract 2: after a `document.changed` the backend's stale flag is read; a stale corridor is subdued, and the band says
## so. The flag is the backend's: the client never decides it.
func test_a_document_change_reads_the_backend_s_stale_flag() -> void:
	var editor := _editor()
	await editor.build(DESIGN)
	_stale = true
	_calls = []
	await editor._on_document_changed({"revision": 5, "spans": [{"alignment_id": DESIGN}]})
	assert_array(_methods()).is_equal(["corridor.volumes"])
	assert_bool(editor.is_stale()).is_true()
	assert_bool(editor.surfaces().is_stale()).is_true()
	assert_bool(bool(editor.band().volumes()["stale"])).is_true()
	_stale = false
	await editor._on_document_changed({"revision": 6})
	assert_bool(editor.is_stale()).is_false()
	assert_bool(editor.surfaces().is_stale()).is_false()


## Acceptance criterion 3: the rebuild after an edit refetches only the chunks the build names, and the volumes row is read again.
func test_a_rebuild_refetches_only_the_named_chunks_and_rereads_the_volumes() -> void:
	var editor := _editor()
	await editor.build(DESIGN)
	_stale = true
	await editor._on_document_changed({"revision": 5})
	_changed = [1, 2]
	_calls = []
	await editor.build(DESIGN)
	assert_array(_surface_fetches(0)).is_equal(["slope/1", "slope/2", "top/1", "top/2"])
	assert_int(editor.surfaces().last_fetched().size()).is_equal(4)
	assert_str(String(_methods()[-1])).is_equal("corridor.volumes")
	assert_bool(editor.is_stale()).is_false()


## Acceptance criterion 4: cancelling a build leaves the previous corridor shown, still stale, with no surface of the cancelled build.
func test_a_cancelled_build_leaves_the_previous_corridor_shown_and_stale() -> void:
	var editor := _editor()
	await editor.build(DESIGN)
	var before := editor.surfaces().chunk("top", 2)
	_stale = true
	await editor._on_document_changed({"revision": 5})
	_calls = []
	_gate_open = false
	_changed = [2]
	editor.build(DESIGN)
	await get_tree().process_frame
	assert_bool(editor.is_building()).is_true()
	var job := editor.job_id()
	await editor.cancel()
	assert_dict(_calls[1][1]).is_equal({"job_id": job})
	_gate_open = true
	for i in 4:
		await get_tree().process_frame
	assert_bool(editor.is_building()).is_false()
	assert_array(_surface_fetches(0)).is_empty()
	assert_object(editor.surfaces().chunk("top", 2)).is_same(before)
	assert_bool(editor.surfaces().is_stale()).is_true()
	assert_bool(editor.is_stale()).is_true()


## Contract 2: with "Auto rebuild" on, a stale corridor is built again at once; off (the default), it is not.
func test_auto_rebuild_builds_a_stale_corridor_only_when_on() -> void:
	var settings := UserSettings.new()
	assert_bool(settings.corridor_auto_rebuild()).is_false()
	var editor := _editor()
	await editor.build(DESIGN)
	_stale = true
	_calls = []
	await editor._on_document_changed({"revision": 5})
	assert_array(_methods()).is_equal(["corridor.volumes"])
	editor.auto_rebuild_override = func() -> bool: return true
	_calls = []
	await editor._on_document_changed({"revision": 6})
	for i in 4:
		await get_tree().process_frame
	assert_str(String(_methods()[1])).is_equal("corridor.build")
	assert_bool(editor.is_stale()).is_false()


## T-302: while a terrain of the project is not available a new build does not help, so "Auto rebuild" starts none and the reason is told.
func test_auto_rebuild_waits_while_a_terrain_is_not_available() -> void:
	var editor := _editor()
	await editor.build(DESIGN)
	_stale = true
	_reason = {"key": "corridor.terrain_not_available", "message": "the terrain 'ground' is not available", "args": {"name": "ground"}}
	editor.auto_rebuild_override = func() -> bool: return true
	_calls = []
	await editor._on_document_changed({"revision": 5})
	for i in 4:
		await get_tree().process_frame
	assert_array(_methods()).is_equal(["corridor.volumes"])
	assert_str(editor.stale_reason()).is_equal("the terrain 'ground' is not available")


## Contract 2: the Layers panel's Corridor group carries the warning badge with its reason while the corridor is stale, and lists one row
## per surface code.
func test_the_layers_corridor_group_carries_the_stale_badge() -> void:
	var codes: Array[String] = ["slope", "top"]
	CorridorSurfaces.define_layers(codes)
	var host := Control.new()
	host.size = Vector2(300.0, 480.0)
	add_child(host)
	auto_free(host)
	var panel := LayersPanel.new()
	host.add_child(panel)
	panel.size = host.size
	panel.set_corridor_stale("stale reason")
	await get_tree().process_frame
	await get_tree().process_frame
	var group: TreeItem = null
	for item: TreeItem in panel.tree().get_root().get_children():
		if String((item.get_metadata(0) as Dictionary).get("id", "")) == LayersPanel.CORRIDOR_GROUP:
			group = item
	assert_object(group).is_not_null()
	assert_str(group.get_tooltip_text(0)).is_equal("stale reason")
	assert_int(group.get_button_by_id(0, LayersPanel.REASON_BUTTON_ID)).is_greater_equal(0)
	var rows := group.get_children().map(func(row: TreeItem) -> String: return String((row.get_metadata(0) as Dictionary)["id"]))
	assert_array(rows).contains_exactly_in_any_order(["corridor.slope", "corridor.top"])
	panel.set_corridor_stale("")
	await get_tree().process_frame
	await get_tree().process_frame
	for item: TreeItem in panel.tree().get_root().get_children():
		if String((item.get_metadata(0) as Dictionary).get("id", "")) == LayersPanel.CORRIDOR_GROUP:
			assert_int(item.get_button_by_id(0, LayersPanel.REASON_BUTTON_ID)).is_equal(-1)


## The progress of the build's job goes to the status bar as sections done of the total.
func test_the_progress_line_counts_the_sections() -> void:
	assert_str(CorridorEditor.progress_text({"phase": "sections", "done": 10, "total": 1001})).is_equal(
		"Building the corridor: %s of %s sections…" % [Fmt.count(10), Fmt.count(1001)])
	assert_str(CorridorEditor.progress_text({})).is_equal("Building the corridor…")


## The panel's place: docked, the lower half of the Inspector's column; floating (Sandbox), a card left of the Inspector's that overlaps
## neither the Inspector nor the bottom panel, also when the Profile tab, at its height while a design is edited, makes the bottom panel
## taller. A floating card is see-through, so
## an overlap would mix two panels' text.
func test_the_panel_overlaps_no_other_panel_in_either_preset() -> void:
	var window_size := get_window().size
	for screen: Vector2i in [Vector2i(1280, 720), Vector2i(1600, 900)]:
		get_window().size = screen
		var host := Control.new()
		host.set_anchors_preset(Control.PRESET_TOP_LEFT)
		host.size = Vector2(screen)
		add_child(host)
		var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
		host.add_child(shell)
		await get_tree().process_frame
		var editor := CorridorEditor.new()
		host.add_child(editor)
		editor.setup(null, null, shell)
		editor.set_request_override(_request)
		await editor.set_panel_shown(true)
		# A design is edited: the Profile tab takes its edit height (main.gd's PROFILE_EDIT_H), the bands under the profile.
		shell.set_profile_height(480.0)
		for preset: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX]:
			shell.apply_preset(preset)
			for tab: StringName in [UiShell.BOTTOM_TAB_TIMELINE, UiShell.BOTTOM_TAB_PROFILE]:
				shell.select_bottom_tab(tab)
				for i in 4:
					await get_tree().process_frame
				var card := editor.dock().get_global_rect()
				var where := "%s, %s, %d px: the card at %s" % [preset, tab, screen.x, card]
				assert_bool(editor.dock().is_visible_in_tree()).append_failure_message(where).is_true()
				# A card folded to its header (T-199 item 15) is as tall as its header; any other is at least the least height.
				var least := editor.dock().header_height() if editor.dock().is_collapsed() else CorridorEditor.FLOATING_MIN_HEIGHT_PX
				assert_float(card.size.y).append_failure_message(where).is_greater_equal(least - 0.5)
				for panel_id: StringName in [UiShell.PANEL_INSPECTOR, UiShell.PANEL_TIMELINE, UiShell.PANEL_LAYERS]:
					var other := shell.panel(panel_id).get_global_rect()
					assert_bool(card.intersects(other)).append_failure_message("%s overlaps %s at %s" % [where, panel_id, other]).is_false()
		editor.set_panel_shown(false)
		host.free()
	get_window().size = window_size


## T-199 item 15: at 1280 x 720 with the Profile tab open, a floating card too short for its section folds to its header, and its control
## opens it again.
func test_a_short_floating_card_folds_to_its_header_and_opens_again() -> void:
	var window_size := get_window().size
	get_window().size = Vector2i(1280, 720)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1280, 720)
	add_child(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	var editor := CorridorEditor.new()
	host.add_child(editor)
	editor.setup(null, null, shell)
	editor.set_request_override(_request)
	await editor.set_panel_shown(true)
	shell.set_profile_height(480.0)
	shell.apply_preset(UiPreset.SANDBOX)
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
	for i in 4:
		await get_tree().process_frame
	var card := editor.dock()
	assert_bool(card.is_collapsed()).append_failure_message("the short card did not fold").is_true()
	assert_float(card.size.y).is_less(CorridorEditor.FLOATING_COLLAPSE_BELOW_PX)
	var control := card.find_child("Collapse", true, false) as Button
	assert_bool(control.visible).append_failure_message("the fold control is hidden").is_true()
	control.pressed.emit()
	for i in 4:
		await get_tree().process_frame
	assert_bool(card.is_collapsed()).append_failure_message("the control did not open the card").is_false()
	assert_float(card.size.y).is_greater(card.header_height())
	editor.set_panel_shown(false)
	host.free()
	get_window().size = window_size


## T-199 item 14: at 1280 x 720 with the Profile tab in its edit height, the 3D view keeps its minimum height and the Profile slot gives way.
func test_the_3d_view_keeps_its_minimum_height_with_the_profile_edit_height_at_1280() -> void:
	var window_size := get_window().size
	get_window().size = Vector2i(1280, 720)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1280, 720)
	add_child(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	shell.set_profile_height(480.0)
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
	for i in 4:
		await get_tree().process_frame
	var view := shell.find_child("ViewContainer", true, false) as Control
	assert_float(view.size.y).append_failure_message("the 3D view is %.1f px tall" % view.size.y).is_greater_equal(UiShell.VIEW_MIN_H - 0.5)
	host.free()
	get_window().size = window_size


## T-321: the cross-section and the regions panel follow one cursor: a station's section is asked for once, until the document changes.
func test_a_stations_section_is_asked_for_once() -> void:
	var editor := _editor()
	var got: Array = []
	var ask := func(station: float) -> void: got.append(await editor._send("corridor.section", {"design_id": DESIGN, "station": station}))
	_gate_open = false
	ask.call(10.0)
	ask.call(10.0)
	ask.call(20.0)
	_gate_open = true
	for i in 5:
		await get_tree().process_frame
	assert_int(got.size()).is_equal(3)
	assert_array(got.map(func(reply: IpcEnvelope) -> float: return reply.result["station"])).contains_exactly_in_any_order([10.0, 10.0, 20.0])
	assert_int(_methods().count("corridor.section")).is_equal(2)
	await ask.call(10.0)
	assert_int(_methods().count("corridor.section")).is_equal(2)
	await editor._on_document_changed({"revision": 5})
	await ask.call(10.0)
	assert_int(_methods().count("corridor.section")).append_failure_message("what was read before a change is dropped").is_equal(3)

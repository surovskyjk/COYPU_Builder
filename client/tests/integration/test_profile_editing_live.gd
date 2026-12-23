extends GdUnitTestSuite
## Editing a design's VPIs in the profile against the real backend (T-175, acceptance criteria 2 and 3). The Kralupy LandXML is imported
## into a new project and its longest alignment is derived into a design; a Profile panel enters edit mode on it and drives the drag
## through its edit layer, as the pointer would.
##
## Every test derives its own design in the shared project. `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _DRAG_SEC := 1.5
const _SHORT_DRAG_SEC := 0.1
const _MIN_GHOSTS_PER_SEC := 30.0
const _COMMIT_LIMIT_MS := 300.0
const _COMMITS := 10
const _WAIT_SEC := 20.0

var _alignment_id := ""


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	var created := await Backend.request("project.new", {})
	if created.type != "res":
		return
	var xml := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await Backend.request("import.landxml", {"path": xml})
	if imported.type != "res":
		return
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		var length := float(entry.get("length", 0.0))
		if length > longest:
			longest = length
			_alignment_id = String(entry.get("alignment_id", ""))


func after() -> void:
	Backend.shutdown()


func _require_ready() -> bool:
	if _alignment_id.is_empty():
		fail("the Kralupy alignment could not be imported")
		return false
	return true


func _derive() -> String:
	var derived := await Backend.request("design.derive", {"alignment_id": _alignment_id})
	if derived.type != "res" or not bool(derived.result.get("stored", false)):
		return ""
	return String(derived.result.get("design_id", ""))


## Coroutine: a Profile panel in edit mode on `design_id`, its window of 1 km centred on VPI `index`, once its profile and bands show.
func _panel(design_id: String, index: int) -> ProfilePanel:
	var panel := ProfilePanel.new()
	panel.custom_minimum_size = Vector2(1400.0, 430.0)
	add_child(panel)
	auto_free(panel)
	panel.size = Vector2(1400.0, 430.0)
	panel.set_settings_path("user://test_profile_editing_live.cfg")
	await panel.enter_design(design_id)
	await _until(func() -> bool: return panel.state() == ProfilePanel.State.READY and not panel.design_bands().is_empty())
	panel.set_window_index(0)
	panel.set_cursor(panel.editor().vpi_station(index))
	await get_tree().process_frame
	return panel


func _until(condition: Callable) -> bool:
	var elapsed := 0.0
	while not bool(condition.call()) and elapsed < _WAIT_SEC:
		await get_tree().process_frame
		elapsed += get_process_delta_time()
	return bool(condition.call())


## Coroutine: the drag of VPI `index` by `pixels` over `seconds`, a pointer step each frame; returns the ghost updates per second.
func _drag(panel: ProfilePanel, index: int, pixels: Vector2, seconds: float) -> float:
	var layer := panel.editor()
	var start := layer.handle_position(index)
	assert_bool(layer.press(start, false, false)).is_true()
	var before := layer.ghost_updates()
	var started := Time.get_ticks_usec()
	var elapsed := 0.0
	while elapsed < seconds:
		elapsed = float(Time.get_ticks_usec() - started) / 1e6
		layer.drag_to(start + pixels * clampf(elapsed / seconds, 0.0, 1.0), false, false)
		await get_tree().process_frame
	await get_tree().create_timer(0.2).timeout
	return float(layer.ghost_updates() - before) / elapsed


## Acceptance criterion 2: at least 30 ghost updates a second during the drag, one preview in flight, and the commit shown within 300 ms.
## The commits are that drag's and nine short drags', each to a height of its own.
func test_a_scripted_vpi_drag_previews_at_30_per_second_and_commits_within_300_ms() -> void:
	if not _require_ready():
		return
	var id := await _derive()
	assert_str(id).is_not_empty()
	var panel := await _panel(id, 2)
	var layer := panel.editor()
	# The span the move of this VPI re-evaluates, as the backend reports it: the 2 km of the criterion at least.
	var probe := {"kind": "move_vpi", "index": 2, "station": layer.vpi_station(2), "height": layer.vpi_height(2) + 0.5}
	var preview := await Backend.request("design.preview", {"design_id": id, "edit": probe, "seq": 1})
	var span: Dictionary = preview.result["span"]
	print("T-175 VPI span: %.1f m" % (float(span["after_end"]) - float(span["after_start"])))
	assert_float(float(span["after_end"]) - float(span["after_start"])).is_greater_equal(2000.0)
	var serial := panel.bands_serial()
	var rate := await _drag(panel, 2, Vector2(0.0, -24.0), _DRAG_SEC)
	print("T-175 VPI drag: %.1f ghost updates/s, %d previews, max %d in flight" % [rate, layer.tool().previews_sent(), layer.tool().max_in_flight()])
	assert_float(rate).is_greater_equal(TimingBudget.min_rate(self, _MIN_GHOSTS_PER_SEC))
	assert_int(layer.tool().max_in_flight()).is_equal(1)
	var commits: Array[float] = []
	for attempt in _COMMITS:
		if attempt > 0:
			serial = panel.bands_serial()
			await _drag(panel, 2, Vector2(0.0, 20.0 + float(attempt) if attempt % 2 == 1 else -20.0 - float(attempt)), _SHORT_DRAG_SEC)
		var target_height := layer.tool().target_height()
		await layer.release_drag()
		assert_bool(await _until(func() -> bool: return panel.bands_serial() > serial and not layer.is_waiting_for_commit())).is_true()
		commits.append(layer.last_commit_ms())
		assert_float(layer.vpi_height(2)).is_equal(target_height)
	print("T-175 VPI commits: %s ms" % str(commits))
	TimingBudget.assert_within_budget(self, commits, _COMMIT_LIMIT_MS, "a VPI's commit shown", false)
	panel.leave_design()


## Acceptance criterion 2: a VPI dragged past its neighbour is refused, its sentence shows, and nothing changes.
func test_a_vpi_dragged_past_its_neighbour_is_refused_and_changes_nothing() -> void:
	if not _require_ready():
		return
	var id := await _derive()
	var panel := await _panel(id, 1)
	var layer := panel.editor()
	var before_design := await Backend.request("design.get", {"design_id": id})
	var before_bands := panel.design_bands().duplicate(true)
	var scale := layer.metres_per_pixel()
	var past := (layer.vpi_station(2) - layer.vpi_station(1) + 200.0) / scale.x
	var start := layer.handle_position(1)
	layer.press(start, false, false)
	layer.drag_to(start + Vector2(past, 0.0), false, false)
	assert_bool(await _until(func() -> bool: return layer.ghost_refused())).is_true()
	assert_str(layer.refusal_text()).is_not_empty()
	await layer.release_drag()
	assert_str(layer.refusal_text()).is_not_empty()
	var after_design := await Backend.request("design.get", {"design_id": id})
	assert_int(int(after_design.result["revision"])).is_equal(int(before_design.result["revision"]))
	assert_array(after_design.result["vpis"]).is_equal(before_design.result["vpis"])
	assert_dict(panel.design_bands()).is_equal(before_bands)
	panel.leave_design()


## Acceptance criterion 3: a VPI drag, then Ctrl+Z, restores the profile and the bands exactly; Ctrl+Y redoes it.
func test_undo_after_a_vpi_drag_restores_the_profile_and_the_bands_and_redo_repeats_it() -> void:
	if not _require_ready():
		return
	var id := await _derive()
	var panel := await _panel(id, 3)
	var layer := panel.editor()
	var original_bands := panel.design_bands().duplicate(true)
	var original_rail: PackedFloat64Array = (panel.profile()["rail_h"] as PackedFloat64Array).duplicate()
	var serial := panel.bands_serial()
	await _drag(panel, 3, Vector2(0.0, -30.0), 0.4)
	await layer.release_drag()
	assert_bool(await _until(func() -> bool: return panel.bands_serial() > serial)).is_true()
	var edited_bands := panel.design_bands().duplicate(true)
	assert_bool(await _until(func() -> bool: return panel.profile()["rail_h"] != original_rail)).is_true()
	var edited_rail: PackedFloat64Array = (panel.profile()["rail_h"] as PackedFloat64Array).duplicate()
	assert_bool(edited_bands != original_bands).is_true()

	serial = panel.bands_serial()
	assert_bool(await Session.undo()).is_true()
	assert_bool(await _until(func() -> bool: return panel.bands_serial() > serial and panel.profile()["rail_h"] == original_rail)).is_true()
	assert_dict(_without_revision(panel.design_bands())).is_equal(_without_revision(original_bands))
	assert_bool(panel.profile()["rail_h"] == original_rail).is_true()

	serial = panel.bands_serial()
	assert_bool(await Session.redo()).is_true()
	assert_bool(await _until(func() -> bool: return panel.bands_serial() > serial and panel.profile()["rail_h"] == edited_rail)).is_true()
	assert_dict(_without_revision(panel.design_bands())).is_equal(_without_revision(edited_bands))
	panel.leave_design()


static func _without_revision(bands: Dictionary) -> Dictionary:
	var copy := bands.duplicate(true)
	copy.erase("revision")
	return copy

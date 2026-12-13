extends GdUnitTestSuite
## The Speeds row against the real backend (T-170 B2b, acceptance criterion 4). The Kralupy archive is imported with its vehicles, its
## alignment is derived into a design with a line speed, and a Profile panel edits the design. The row offers "Compute speeds", draws
## each tier the backend computed at its stations, filters them with its selector, and is stale after an edit until the next compute.
##
## Tests run in declaration order and share the design of `before()`. `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _WAIT_SEC := 60.0
const _COYPU_FIXTURE_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _SETTINGS := "user://test_speed_band_live.cfg"
const _LINE_SPEED_KMH := 120.0
const _EDITED_LINE_SPEED_KMH := 100.0

var _design_id := ""


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	var project := await Backend.request("project.new", {})
	if project.type != "res":
		return
	Session.set_project_info(project.result)
	var fixture := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH).simplify_path()
	if not await Session.import_coypu(fixture):
		return
	var derived := await Backend.request("design.derive", {"alignment_id": String(Session.alignments()[0]["alignment_id"])})
	if derived.type != "res" or not bool(derived.result.get("stored", false)):
		return
	var id := String(derived.result["design_id"])
	var speed := await Backend.request("design.set_line_speed", {"design_id": id, "line_speed_kmh": _LINE_SPEED_KMH})
	if speed.type == "res":
		_design_id = id


func after() -> void:
	DirAccess.remove_absolute(ProjectSettings.globalize_path(_SETTINGS))
	Backend.shutdown()


func _require_ready() -> bool:
	if _design_id.is_empty():
		fail("the Kralupy archive could not be imported and derived into a design with a line speed")
		return false
	return true


func _until(condition: Callable) -> bool:
	var elapsed := 0.0
	while not bool(condition.call()) and elapsed < _WAIT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return bool(condition.call())


## Coroutine: a Profile panel in edit mode on the design, its window the whole design, once the Speeds row has read its speeds.
func _panel() -> ProfilePanel:
	var panel := ProfilePanel.new()
	panel.custom_minimum_size = Vector2(1400.0, 560.0)
	add_child(panel)
	auto_free(panel)
	panel.size = Vector2(1400.0, 560.0)
	panel.set_settings_path(_SETTINGS)
	await panel.enter_design(_design_id)
	var band := panel.speed_band()
	await _until(func() -> bool:
		return panel.state() == ProfilePanel.State.READY and band.status() != SpeedBand.Status.LOADING and band.status() != SpeedBand.Status.NONE)
	panel.set_window_index(panel.window_choice().item_count - 1)
	await _drawn(panel)
	return panel


func _drawn(panel: ProfilePanel) -> Array[Dictionary]:
	panel.queue_redraw()
	panel.strip().queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	return panel.speed_band().drawn_lines()


func _tiers_of(lines: Array) -> Array:
	return lines.map(func(line: Dictionary) -> String: return String(line["tier"]))


## Acceptance criterion 4: before a compute the row offers one; after it, every tier `speeds.get` sends is drawn at its stations and its
## speeds within pixel rounding, the speeds read here from the backend, not from the row.
func test_the_row_offers_a_compute_and_then_draws_each_tier_at_its_stations() -> void:
	if not _require_ready():
		return
	var panel := await _panel()
	var band := panel.speed_band()
	assert_int(band.status()).is_equal(SpeedBand.Status.NOT_COMPUTED)
	assert_bool(band.compute_button().is_visible_in_tree()).is_true()
	assert_float(band.line_speed_kmh()).is_equal(_LINE_SPEED_KMH)
	await band.compute()
	assert_bool(await _until(func() -> bool: return band.status() == SpeedBand.Status.READY)).append_failure_message(band.message()).is_true()
	assert_bool(band.is_stale()).is_false()
	var reply := await Backend.request("speeds.get", {"alignment_id": _design_id})
	assert_str(reply.type).is_equal("res")
	var tiers := SpeedBand.tier_arrays(reply.result, reply.blobs)
	assert_int(tiers.size()).is_greater(1)
	var lines := await _drawn(panel)
	assert_array(_tiers_of(lines)).is_equal(_tiers_of(tiers))
	assert_bool(band.compute_button().visible).is_false()
	var plot := panel.plot_rect()
	var window := panel.view_window()
	var row := panel.strip().band_rect(SpeedBand.ROW_KEY)
	var bottom := row.end.y - SpeedBand.PAD_PX
	var top := INF
	var scale := NAN
	var worst_x := 0.0
	var worst_y := 0.0
	var count := 0
	var misplaced := 0
	for i in lines.size():
		var points: PackedVector2Array = lines[i]["points"]
		var stations: PackedFloat64Array = tiers[i]["station"]
		var speeds: PackedFloat64Array = tiers[i]["speed_ms"]
		# Every station of the tier inside the window is drawn, in order, with at most the one just outside each end.
		var drawn: PackedFloat64Array = lines[i]["stations"]
		var inside := 0
		for station: float in stations:
			if station >= window.x and station <= window.y:
				inside += 1
		assert_int(points.size()).append_failure_message(String(tiers[i]["tier"])).is_between(inside, inside + 2)
		var offset := stations.find(drawn[0]) if not drawn.is_empty() else -1
		assert_int(offset).is_greater_equal(0)
		for k in points.size():
			var station := stations[offset + k]
			var kmh := speeds[offset + k] * 3.6
			if drawn[k] != station:
				misplaced += 1
			if is_nan(scale) and kmh > 1.0:
				scale = (bottom - points[k].y) / kmh
			worst_x = maxf(worst_x, absf(points[k].x - ProfilePanel._x_of(station, plot, window)))
			if not is_nan(scale):
				worst_y = maxf(worst_y, absf(points[k].y - (bottom - scale * kmh)))
			top = minf(top, points[k].y)
			count += 1
	print("T-170 B2b speed line: %d points in %d tiers, worst %.3f px across, %.3f px up" % [count, lines.size(), worst_x, worst_y])
	assert_int(misplaced).is_equal(0)
	assert_float(worst_x).is_less_equal(0.5)
	assert_float(worst_y).is_less_equal(0.5)
	assert_float(scale).is_greater(0.0)
	assert_bool(row.has_point(Vector2(row.get_center().x, top))).is_true()
	panel.leave_design()


## Acceptance criterion 4: the selector filters the tiers drawn.
func test_the_selector_filters_the_tiers_drawn() -> void:
	if not _require_ready():
		return
	var panel := await _panel()
	var band := panel.speed_band()
	assert_int(band.status()).is_equal(SpeedBand.Status.READY)
	var all := _tiers_of(band.drawn_lines())
	assert_int(all.size()).is_greater(1)
	var selector := band.selector()
	var last := String(all[-1])
	var index := -1
	for item in selector.item_count:
		if String(selector.get_item_metadata(item)) == last:
			index = item
	assert_int(index).is_greater(0)
	selector.select(index)
	selector.item_selected.emit(index)
	assert_array(_tiers_of(await _drawn(panel))).is_equal([last])
	selector.select(0)
	selector.item_selected.emit(0)
	assert_array(_tiers_of(await _drawn(panel))).is_equal(all)
	panel.leave_design()


## Acceptance criterion 4: an edit of the design makes the line stale, drawn faint, until the next compute.
func test_an_edit_makes_the_line_stale_until_the_next_compute() -> void:
	if not _require_ready():
		return
	var panel := await _panel()
	var band := panel.speed_band()
	assert_bool(band.is_stale()).is_false()
	var edited := await Backend.request("design.set_line_speed", {"design_id": _design_id, "line_speed_kmh": _EDITED_LINE_SPEED_KMH})
	assert_str(edited.type).is_equal("res")
	assert_bool(await _until(func() -> bool: return band.is_stale())).append_failure_message("the line is not stale after the edit").is_true()
	assert_bool(await _until(func() -> bool: return band.line_speed_kmh() == _EDITED_LINE_SPEED_KMH)).is_true()
	var lines := await _drawn(panel)
	assert_int(lines.size()).is_greater(0)
	for line: Dictionary in lines:
		assert_bool(bool(line["stale"])).is_true()
		assert_float((line["colour"] as Color).a).is_equal_approx(SpeedBand.STALE_ALPHA, 1e-6)
	assert_bool(band.compute_button().visible).is_true()
	await band.compute()
	assert_bool(await _until(func() -> bool: return band.status() == SpeedBand.Status.READY and not band.is_stale())).is_true()
	for line: Dictionary in await _drawn(panel):
		assert_bool(bool(line["stale"])).is_false()
	panel.leave_design()

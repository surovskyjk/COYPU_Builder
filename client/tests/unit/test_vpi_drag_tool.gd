extends GdUnitTestSuite
## The profile's VPI drag (T-175, contract item 2): T-174's preview loop for `move_vpi` and the Alt drag of a vertical curve's radius,
## and the profile's edit layer that drives it. A fake backend answers after 50 ms and records what it was sent.

var _calls: Array = []
var _latency_sec := 0.05
var _refuse := false
var _feasible := true
var _drawn: Array = []
var _readout := {"grade_in": 0.002, "grade_out": -0.004, "vertical_curve_m": 60.0, "delta_m": 0.0}


func before_test() -> void:
	_calls.clear()
	_drawn.clear()
	_latency_sec = 0.05
	_refuse = false
	_feasible = true


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


func _error(message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": "E_BAD_PARAMS", "message": message}
	return envelope


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().create_timer(_latency_sec).timeout
	if method == "design.edit":
		return _error("VPI 2 must stay between its neighbours") if _refuse else _reply({"revision": 2})
	var seq := int(params.get("seq", 0))
	if not _feasible:
		return _reply({"seq": seq, "feasible": false, "issues": [{"element": "VPI", "index": 2, "severity": "error",
			"sentence": "VPI 2 must stay between its neighbours"}]})
	var result := _readout.duplicate()
	result["seq"] = seq
	result["feasible"] = true
	return _reply(result, {"profile": PackedFloat32Array([1000.0, 200.0, 1500.0, 203.0 + float(seq), 2000.0, 201.0])})


func _record(seq: int, _envelope: IpcEnvelope) -> void:
	_drawn.append(seq)


func _tool() -> VpiDragTool:
	return VpiDragTool.new(Callable(self, "_fake"), Callable(self, "_record"))


func _frames(count: int) -> void:
	for i in count:
		await get_tree().process_frame


func _of(method: String) -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == method)


# --- the tool -------------------------------------------------------------------------------------------------------

func test_a_move_previews_move_vpi_with_the_target_station_and_height_and_a_rising_sequence() -> void:
	var tool := _tool()
	tool.begin("design-1", 2, 1500.0, 203.0)
	tool.set_pointer(12.5, -0.75, VpiDragTool.Lock.NONE)
	var sent_after := Time.get_ticks_usec()
	tool.pump()
	var previews := _of("design.preview")
	assert_int(previews.size()).is_equal(1)
	var params: Dictionary = previews[0]["params"]
	assert_str(String(params["design_id"])).is_equal("design-1")
	assert_int(int(params["seq"])).is_greater_equal(sent_after)
	assert_dict(params["edit"]).is_equal({"kind": "move_vpi", "index": 2, "station": 1512.5, "height": 202.25})


func test_shift_keeps_the_station_and_ctrl_keeps_the_height() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 1500.0, 203.0)
	tool.set_pointer(40.0, 2.0, VpiDragTool.Lock.STATION)
	assert_float(tool.target_station()).is_equal(1500.0)
	assert_float(tool.target_height()).is_equal(205.0)
	tool.set_pointer(40.0, 2.0, VpiDragTool.Lock.HEIGHT)
	assert_float(tool.target_station()).is_equal(1540.0)
	assert_float(tool.target_height()).is_equal(203.0)


## Decision 2: the station and the height stay 64-bit floats from the start to the edit sent. A Křovák-sized station of 742 312.123456 m
## would round to 742 312.125 in a 32-bit float.
func test_the_station_and_height_are_kept_in_64_bits_end_to_end() -> void:
	var tool := _tool()
	var station := 742312.123456
	var height := 231.000123
	tool.begin("design-1", 1, station, height)
	tool.set_pointer(0.000001, 0.0000005, VpiDragTool.Lock.NONE)
	assert_float(tool.target_station()).is_equal(station + 0.000001)
	assert_float(tool.target_height()).is_equal(height + 0.0000005)
	assert_bool(float(Vector2(station, 0.0).x) == station).append_failure_message("a Vector2 would have kept the station").is_false()
	var reply: IpcEnvelope = await tool.release()
	assert_object(reply).is_not_null()
	var edit: Dictionary = _of("design.edit")[0]["params"]["edit"]
	assert_float(float(edit["station"])).is_equal(station + 0.000001)
	assert_float(float(edit["height"])).is_equal(height + 0.0000005)


func test_at_most_one_preview_is_in_flight_and_the_last_pointer_is_previewed() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 1500.0, 203.0)
	for i in 40:
		tool.set_pointer(float(i), 0.1 * float(i), VpiDragTool.Lock.NONE)
		tool.pump()
		await get_tree().create_timer(0.005).timeout
	await get_tree().create_timer(0.3).timeout
	tool.pump()
	await get_tree().create_timer(0.2).timeout
	assert_int(tool.max_in_flight()).is_equal(1)
	var last: Dictionary = _of("design.preview").back()["params"]["edit"]
	assert_float(float(last["station"])).is_equal(1539.0)
	assert_int(_drawn.size()).is_greater(0)
	for i in range(1, _drawn.size()):
		assert_int(_drawn[i]).is_greater(_drawn[i - 1])


func test_a_release_sends_one_edit_and_a_still_pointer_sends_none() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 1500.0, 203.0)
	assert_object(await tool.release()).is_null()
	assert_int(_of("design.edit").size()).is_equal(0)
	tool.begin("design-1", 1, 1500.0, 203.0)
	tool.set_pointer(5.0, 0.0, VpiDragTool.Lock.NONE)
	await tool.release()
	assert_int(_of("design.edit").size()).is_equal(1)
	assert_int(tool.commits_sent()).is_equal(1)


func test_a_cancel_sends_nothing_and_drops_the_replies_in_flight() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 1500.0, 203.0)
	tool.set_pointer(5.0, 1.0, VpiDragTool.Lock.NONE)
	tool.pump()
	tool.cancel()
	await get_tree().create_timer(0.15).timeout
	assert_int(_drawn.size()).is_equal(0)
	assert_int(_of("design.edit").size()).is_equal(0)


## The radius of an Alt drag comes from the preview's readout: L = R |Δg|, with the grades the backend gave.
func test_the_alt_drag_maps_a_curve_length_to_a_radius_through_the_readout_grades() -> void:
	assert_float(VpiDragTool.radius_for_length(60.0, 0.002, -0.004)).is_equal_approx(10000.0, 1e-9)
	assert_float(VpiDragTool.radius_for_length(60.0, 0.003, 0.003)).is_equal(0.0)
	var tool := _tool()
	tool.begin_radius("design-1", 1, 10000.0)
	tool.pump()
	assert_dict(_of("design.preview")[0]["params"]["edit"]).is_equal({"kind": "set_vertical_radius", "index": 1, "radius": 10000.0})
	tool.set_radius(12000.0)
	await tool.release()
	assert_dict(_of("design.edit")[0]["params"]["edit"]).is_equal({"kind": "set_vertical_radius", "index": 1, "radius": 12000.0})


# --- the profile's edit layer ----------------------------------------------------------------------------------------

func _bands() -> Dictionary:
	return {
		"vpis": [{"station": 1000.0, "height": 200.0}, {"station": 1500.0, "height": 203.0}, {"station": 2000.0, "height": 201.0}],
		"vertical": [
			{"kind": "grade", "s0": 1000.0, "s1": 1470.0, "grade_permille": 6.0, "radius": null},
			{"kind": "circle", "s0": 1470.0, "s1": 1530.0, "grade_permille": null, "radius": 10000.0},
			{"kind": "grade", "s0": 1530.0, "s1": 2000.0, "grade_permille": -4.0, "radius": null},
		],
		"ticks": [{"station": 1470.0, "design_height": 202.82, "ground_height": null},
			{"station": 1530.0, "design_height": 202.88, "ground_height": null}],
		"horizontal": [], "cant": [], "chainage_breaks": [],
	}


func _profile() -> Dictionary:
	var stations := PackedFloat64Array()
	var rail := PackedFloat64Array()
	var ground := PackedFloat64Array()
	var flags := PackedByteArray()
	var zero := PackedFloat64Array()
	for i in 101:
		stations.append(1000.0 + 10.0 * i)
		rail.append(200.0 + 0.003 * 10.0 * i)
		ground.append(199.0)
		flags.append(0)
		zero.append(0.0)
	return {"station": stations, "rail_h": rail, "ground_h": ground, "flags": flags, "cut_area": zero, "fill_area": zero,
		"source": PackedByteArray(), "station_start": 1000.0, "station_end": 2000.0, "template": {}, "terrain_revision": 1,
		"source_names": []}


func _panel() -> ProfilePanel:
	var panel := ProfilePanel.new()
	panel.custom_minimum_size = Vector2(1200.0, 430.0)
	add_child(panel)
	auto_free(panel)
	panel.size = Vector2(1200.0, 430.0)
	panel.set_settings_path("user://test_vpi_drag_tool_bands.cfg")
	panel.set_request_override(Callable(self, "_panel_fake"))
	panel.show_profile(_profile(), "design-1")
	panel.set_window_index(2)
	return panel


func _panel_fake(method: String, params: Dictionary) -> IpcEnvelope:
	if method == "alignment.bands":
		_calls.append({"method": method, "params": params.duplicate(true)})
		return _reply(_bands())
	return await _fake(method, params)


func test_a_drag_on_a_handle_previews_the_ghost_and_the_readout_then_commits_one_edit() -> void:
	var panel := _panel()
	await panel.enter_design("design-1")
	panel.show_profile(_profile(), "design-1")
	await _frames(2)
	var layer := panel.editor()
	assert_int(layer.vpi_count()).is_equal(3)
	var at := layer.handle_position(1)
	assert_int(layer.pick(at)).is_equal(1)
	assert_bool(layer.press(at, false, false)).is_true()
	assert_int(layer.selected()).is_equal(1)
	layer.drag_to(at + Vector2(10.0, -10.0), false, false)
	await get_tree().create_timer(0.15).timeout
	assert_int(layer.ghost_updates()).is_greater_equal(1)
	assert_int(layer.ghost().size()).is_equal(3)
	assert_str(layer.readout_text()).contains("‰")
	await layer.release_drag()
	var edits := _of("design.edit")
	assert_int(edits.size()).is_equal(1)
	var edit: Dictionary = edits[0]["params"]["edit"]
	var scale := layer.metres_per_pixel()
	assert_str(String(edit["kind"])).is_equal("move_vpi")
	assert_float(float(edit["station"])).is_equal_approx(1500.0 + 10.0 * scale.x, 1e-6)
	assert_float(float(edit["height"])).is_equal_approx(203.0 + 10.0 * scale.y, 1e-6)
	panel.leave_design()


func test_a_refused_drag_shows_the_sentence_and_changes_nothing() -> void:
	var panel := _panel()
	await panel.enter_design("design-1")
	panel.show_profile(_profile(), "design-1")
	await _frames(2)
	var bands_read := _of("alignment.bands").size()
	var layer := panel.editor()
	_feasible = false
	_refuse = true
	var at := layer.handle_position(1)
	layer.press(at, false, false)
	layer.drag_to(at + Vector2(600.0, 0.0), false, false)
	await get_tree().create_timer(0.15).timeout
	assert_bool(layer.ghost_refused()).is_true()
	assert_str(layer.refusal_text()).is_equal("VPI 2 must stay between its neighbours")
	await layer.release_drag()
	assert_str(layer.refusal_text()).is_equal("VPI 2 must stay between its neighbours")
	assert_float(layer.vpi_station(1)).is_equal(1500.0)
	assert_int(_of("alignment.bands").size()).is_equal(bands_read)
	panel.leave_design()


func test_esc_cancels_the_drag_and_ctrl_click_on_a_grade_inserts_a_vpi_on_it() -> void:
	var panel := _panel()
	await panel.enter_design("design-1")
	panel.show_profile(_profile(), "design-1")
	await _frames(2)
	var layer := panel.editor()
	var at := layer.handle_position(1)
	layer.press(at, false, false)
	layer.drag_to(at + Vector2(10.0, 0.0), false, false)
	assert_bool(panel.cancel_design_drag()).is_true()
	assert_bool(layer.tool().is_active()).is_false()
	assert_bool(panel.cancel_design_drag()).is_false()
	var a := layer.handle_position(0)
	var b := layer.handle_position(1)
	var middle := a.lerp(b, 0.5)
	assert_bool(layer.press(middle, false, true)).is_true()
	await get_tree().create_timer(0.1).timeout
	var edits := _of("design.edit")
	assert_int(edits.size()).is_equal(1)
	var edit: Dictionary = edits[0]["params"]["edit"]
	assert_str(String(edit["kind"])).is_equal("insert_vpi")
	assert_int(int(edit["index"])).is_equal(1)
	var station := float(edit["vpi"]["station"])
	assert_float(float(edit["vpi"]["height"])).is_equal_approx(200.0 + 3.0 * (station - 1000.0) / 500.0, 1e-9)
	panel.leave_design()


func test_delete_removes_the_selected_inner_vpi_and_never_an_end_one() -> void:
	var panel := _panel()
	await panel.enter_design("design-1")
	panel.show_profile(_profile(), "design-1")
	var layer := panel.editor()
	layer.select(0)
	assert_object(await layer.delete_selected()).is_null()
	layer.select(1)
	await layer.delete_selected()
	var edits := _of("design.edit")
	assert_int(edits.size()).is_equal(1)
	assert_dict(edits[0]["params"]["edit"]).is_equal({"kind": "delete_vpi", "index": 1})
	panel.leave_design()


## T-199 item 14: outside edit mode the panel has no handles, but the bands of the alignment shown are read-only rows under the plot.
func test_outside_edit_mode_the_panel_has_no_handles_and_only_read_only_bands() -> void:
	var panel := _panel()
	await get_tree().create_timer(0.15).timeout
	assert_bool(panel.is_editing()).is_false()
	assert_bool(panel.editor().visible).is_false()
	assert_float(panel.strip_height()).append_failure_message("no band under the profile until one is chosen (T-359)").is_equal(0.0)
	panel.strip().set_band_visible(&"cant", true)
	assert_float(panel.strip_height()).is_greater(0.0)
	var plot_before := panel.plot_rect()
	await panel.enter_design("design-1")
	assert_float(panel.strip_height()).is_greater(0.0)
	panel.leave_design()
	assert_bool(panel.is_editing()).is_false()
	assert_object(plot_before).is_not_null()


## The backend keeps the newest sequence number per design, and a PI drag in the 3D view and a VPI drag in the profile preview the same
## design: a preview of either drag outranks every earlier preview of the other, or the later drag's ghosts would come back superseded.
func test_a_vpi_drag_after_a_pi_drag_on_the_same_design_outranks_its_previews_and_the_reverse() -> void:
	var pi := PiDragTool.new(Callable(self, "_fake"), func(_seq: int, _envelope: IpcEnvelope) -> void: pass)
	var vpi := _tool()
	pi.begin("design-1", 1, 0.0, 0.0, true)
	for step in 5:
		pi.set_pointer(Vector2(float(step + 1), 0.0), Vector2.ZERO)
		pi.pump()
		await get_tree().create_timer(0.05).timeout
	pi.cancel()
	await get_tree().create_timer(0.1).timeout
	vpi.begin("design-1", 2, 1500.0, 203.0)
	vpi.set_pointer(1.0, 0.5, VpiDragTool.Lock.NONE)
	vpi.pump()
	await get_tree().create_timer(0.1).timeout
	vpi.cancel()
	pi.begin("design-1", 1, 0.0, 0.0, true)
	pi.set_pointer(Vector2(9.0, 0.0), Vector2.ZERO)
	pi.pump()
	await get_tree().create_timer(0.1).timeout
	var seqs := _of("design.preview").map(func(call: Dictionary) -> int: return int(call["params"]["seq"]))
	var kinds := _of("design.preview").map(func(call: Dictionary) -> String: return String(call["params"]["edit"]["kind"]))
	assert_array(kinds).contains(["move_pi", "move_vpi"])
	assert_str(String(kinds[kinds.size() - 1])).is_equal("move_pi")
	for i in range(1, seqs.size()):
		assert_int(int(seqs[i])).append_failure_message("%s: %s" % [kinds, seqs]).is_greater(int(seqs[i - 1]))


## The ghost of a long span is mapped once per draw and only over the panel's window, with one point either side of it to clip against:
## mapping every point of a 12 km preview each frame held the live drag to 4 ghosts a second.
func test_the_ghost_is_mapped_over_the_window_with_one_point_either_side() -> void:
	var ghost := PackedVector2Array()
	for i in 101:
		ghost.append(Vector2(100.0 * i, 200.0 + 0.01 * i))
	var plot := Rect2(50.0, 10.0, 1000.0, 200.0)
	var window := Vector2(2050.0, 3050.0)
	var vertical := Vector2(190.0, 210.0)
	var pixels := VpiHandles.ghost_pixels(ghost, plot, window, vertical)
	assert_int(pixels.size()).is_equal(12)
	assert_vector(pixels[0]).is_equal(Vector2(ProfilePanel._x_of(ghost[20].x, plot, window), ProfilePanel._y_of(ghost[20].y, plot, vertical)))
	assert_vector(pixels[pixels.size() - 1]).is_equal(Vector2(ProfilePanel._x_of(ghost[31].x, plot, window), ProfilePanel._y_of(ghost[31].y, plot, vertical)))
	assert_float(pixels[0].x).is_less(plot.position.x)
	assert_float(pixels[pixels.size() - 1].x).is_greater(plot.end.x)


## A refusal wider than the plot wraps inside it: the 2 cm wide sentence of a narrow panel's plot is drawn on two lines, and its plate
## stays inside the plot rather than over the readout column beside it.
func test_a_refusal_wider_than_the_plot_wraps_inside_the_plot() -> void:
	var panel := _panel()
	# 430 px tall: the band strip scrolls in what the plot leaves (T-199 item 14), so the plot keeps its minimum height.
	panel.custom_minimum_size = Vector2(500.0, 430.0)
	panel.size = Vector2(500.0, 430.0)
	await panel.enter_design("design-1")
	panel.show_profile(_profile(), "design-1")
	await _frames(2)
	var layer := panel.editor()
	_feasible = false
	_refuse = true
	var at := layer.handle_position(1)
	layer.press(at, false, false)
	layer.drag_to(at + Vector2(200.0, 0.0), false, false)
	await layer.release_drag()
	layer.queue_redraw()
	await _frames(2)
	var plot := panel.plot_rect()
	var font := layer.get_theme_default_font()
	var one_line := font.get_string_size(layer.refusal_text(), HORIZONTAL_ALIGNMENT_LEFT, -1, layer.get_theme_default_font_size()).x
	assert_float(one_line).append_failure_message("the sentence fits the plot, so it tests nothing").is_greater(plot.size.x)
	var plate := layer.readout_rect()
	assert_bool(plate.has_area()).is_true()
	assert_bool(plot.grow(4.0).encloses(plate)).append_failure_message("plate %s, plot %s" % [plate, plot]).is_true()
	assert_float(plate.size.y).is_greater(font.get_height(layer.get_theme_default_font_size()) + 6.5)
	# Nor does it cover the panel's own text: its axis labels and its notes.
	panel.queue_redraw()
	await _frames(2)
	for i in panel.drawn_texts().size():
		assert_bool(plate.intersects(panel.drawn_texts()[i])).append_failure_message(
			"the plate %s covers '%s' %s" % [plate, panel.drawn_strings()[i], panel.drawn_texts()[i]]).is_false()
	panel.leave_design()


## The readout: the grades and the curve's length as the preview gives them, and Δ, the height change of the edit the preview carried,
## against the VPI's height when the drag began; an Alt drag shows the radius it asked for instead.
func test_the_readout_shows_the_preview_s_grades_and_curve_and_the_drag_s_height_change() -> void:
	var reply := {"grade_in": 0.00307, "grade_out": -0.00021, "vertical_curve_m": 490.72, "delta_m": 0.0}
	var move := {"kind": "move_vpi", "index": 2, "station": 4240.0, "height": 170.546}
	var text := VpiHandles.readout_for(reply, move, 168.731)
	assert_str(text).contains(BandsStrip.grade_text(3.07))
	assert_str(text).contains(BandsStrip.grade_text(-0.21))
	assert_str(text).contains(Fmt.length_m(490.72))
	assert_str(text).contains(ProfilePanel.signed_length_text(170.546 - 168.731))
	var radius := VpiHandles.readout_for(reply, {"kind": "set_vertical_radius", "index": 2, "radius": 12000.0})
	assert_str(radius).contains(Fmt.length_m(12000.0, 0))
	assert_str(radius).not_contains("Δ")
	var tool := _tool()
	tool.begin("design-1", 2, 1500.0, 203.0)
	tool.set_pointer(0.0, 1.25, VpiDragTool.Lock.STATION)
	tool.pump()
	assert_dict(tool.sent_edit()).is_equal({"kind": "move_vpi", "index": 2, "station": 1500.0, "height": 204.25})
	assert_float(tool.start_height()).is_equal(203.0)
	await get_tree().create_timer(0.15).timeout


## T-199 item 14: the band strip scrolls in what the plot leaves, so a short panel keeps the plot at its minimum height.
func test_the_plot_keeps_its_minimum_height_in_a_short_panel() -> void:
	var panel := _panel()
	panel.custom_minimum_size = Vector2(500.0, 430.0)
	panel.size = Vector2(500.0, 430.0)
	await panel.enter_design("design-1")
	await _frames(2)
	assert_float(panel.plot_rect().size.y).is_greater_equal(ProfilePanel.PLOT_MIN_H_PX - 0.5)
	panel.leave_design()

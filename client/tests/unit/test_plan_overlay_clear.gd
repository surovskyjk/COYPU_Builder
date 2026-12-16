extends GdUnitTestSuite
## The plan view's overlay in Sandbox (T-199 item 2): the compass and the scale bar stay inside the free rectangle of the 3D view, which
## excludes the floating Inspector and every other dock, the open report and the status bar. Engineering has no floating dock; there
## the overlay keeps its usual corners.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _SANDBOX := &"sandbox"
const _SIZE := Vector2i(1280, 720)
const _METRES_PER_PX := 1.0

var _shell: UiShell


func after_test() -> void:
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	await get_tree().process_frame
	await get_tree().process_frame
	get_window().size = Vector2i(64, 64)


func _shell_in(preset_id: StringName) -> UiShell:
	get_window().size = _SIZE
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(_SIZE)
	add_child(host)
	auto_free(host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(_shell)
	await get_tree().process_frame
	await get_tree().process_frame
	_shell._settings.set_preset_id(preset_id)
	_shell.apply_preset(preset_id, _shell._settings.panel_opacity())
	await get_tree().process_frame
	await get_tree().process_frame
	return _shell


## The overlay laid over the 3D view, as the plan view lays it, with the view's size.
func _overlay() -> PlanAnnotations:
	var overlay: PlanAnnotations = auto_free(PlanAnnotations.new())
	_shell.view_container().add_child(overlay)
	overlay.set_anchors_preset(Control.PRESET_TOP_LEFT)
	overlay.position = Vector2.ZERO
	overlay.size = _shell.view_rect().size
	return overlay


## The status bar in the view's own pixels.
func _status_in_view() -> Rect2:
	var view := _shell.view_rect()
	var status := _shell._status_bar.get_global_rect()
	return Rect2(status.position - view.position, status.size)


func test_in_sandbox_the_compass_and_the_scale_bar_keep_to_the_free_rectangle() -> void:
	await _shell_in(_SANDBOX)
	var overlay := _overlay()
	var free := _shell.free_view_rect()
	assert_bool(free.has_area()).append_failure_message("no free rectangle in Sandbox").is_true()
	assert_bool(free.intersects(_status_in_view())).append_failure_message("the free rectangle runs under the status bar").is_false()
	var bar := overlay._scale_bar_rect(overlay.get_theme_default_font(), overlay.get_theme_default_font_size(), _METRES_PER_PX)
	assert_bool(bar.has_area()).append_failure_message("the scale bar has no area").is_true()
	assert_bool(free.encloses(bar)).append_failure_message("the scale bar %s is outside the free rectangle %s" % [str(bar), str(free)]).is_true()
	assert_bool(free.has_point(overlay.compass_centre())).append_failure_message("the compass %s is outside the free rectangle %s" %
		[str(overlay.compass_centre()), str(free)]).is_true()
	for dock: Rect2 in _shell.view_exclusions():
		assert_bool(bar.intersects(dock)).append_failure_message("the scale bar %s overlaps the dock %s" % [str(bar), str(dock)]).is_false()
		assert_bool(Rect2(overlay.compass_centre(), Vector2.ONE).intersects(dock)).append_failure_message(
			"the compass overlaps the dock %s" % str(dock)).is_false()


func test_in_engineering_the_overlay_keeps_its_corners() -> void:
	await _shell_in(&"engineering")
	var overlay := _overlay()
	var whole := Rect2(Vector2.ZERO, overlay.size)
	var centre := overlay.compass_centre()
	assert_float(centre.x).append_failure_message("the compass left the top-right corner").is_greater(whole.size.x * 0.5)
	assert_float(centre.y).append_failure_message("the compass left the top of the view").is_less(whole.size.y * 0.5)


## A straight alignment north from the origin, 2 km long, with one left curve, so the plan overlay has its labels and marks to place.
func _table() -> AlignmentTable:
	var rows := 201
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotations := PackedFloat32Array()
	var zeros := PackedFloat32Array()
	for i in rows:
		stations.append(10.0 * i)
		positions.append(Vector3(0.0, 0.0, -10.0 * i))
		rotations.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
		zeros.append(0.0)
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "plan-clear", "row_count": rows, "station_start": 0.0, "station_end": 2000.0}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations, "roll": zeros, "pitch": zeros,
		"cant_mm": zeros, "curvature": zeros, "gradient": zeros, "elevation": zeros}
	return AlignmentTable.from_envelope(envelope)


func _bands_envelope(_method: String, _params: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {
		"horizontal": [
			{"kind": "line", "s0": 0.0, "s1": 500.0, "radius": null, "a": null, "direction": "straight"},
			{"kind": "clothoid", "s0": 500.0, "s1": 600.0, "radius": 800.0, "a": 282.8, "direction": "left"},
			{"kind": "arc", "s0": 600.0, "s1": 900.0, "radius": 800.0, "a": null, "direction": "left"},
			{"kind": "clothoid", "s0": 900.0, "s1": 980.0, "radius": 800.0, "a": 253.0, "direction": "left"},
			{"kind": "line", "s0": 980.0, "s1": 2000.0, "radius": null, "a": null, "direction": "straight"},
		],
		"vertical": [], "vpis": [], "cant": [], "ticks": [], "chainage_breaks": [],
	}
	return envelope


## The plan view's rig in the shell's view, and the overlay over the view with the plan on and the alignment's bands read. Its labels are
## placed on the next redraw; the rig's camera is the one the overlay projects through.
func _plan_overlay() -> PlanAnnotations:
	var rig := PlanViewMode.new()
	_shell.world_root().add_child(rig)
	auto_free(rig)
	var table := _table()
	rig.bind_corridor(null, table)
	rig.camera().current = true
	rig.set_centre(table.position64_at(1000.0))
	rig.set_view_size(2500.0)
	rig.update(0.0)
	var overlay: PlanAnnotations = auto_free(PlanAnnotations.new())
	_shell.view_container().add_child(overlay)
	overlay.set_anchors_preset(Control.PRESET_TOP_LEFT)
	overlay.position = Vector2.ZERO
	overlay.size = _shell.view_rect().size
	overlay.set_request_override(Callable(self, "_bands_envelope"))
	overlay.setup(Callable(rig, "camera"), func() -> bool: return true, func() -> String: return "plan-clear",
		func() -> AlignmentTable: return table, rig)
	await overlay.refresh_bands("plan-clear")
	await _settle()
	return overlay


func _settle() -> void:
	for i in 3:
		await get_tree().process_frame


## A floating card of Sandbox covers a plan label, so the label is not drawn: no drawn label lies inside any rectangle the shell reports over
## the view (T-199 item 1). The card is put over the first label the plan drew with the card absent.
func test_in_sandbox_a_plan_label_under_a_floating_card_is_not_drawn() -> void:
	await _shell_in(_SANDBOX)
	var overlay := await _plan_overlay()
	assert_int(overlay.drawn_label_rects().size()).append_failure_message("the plan drew no label").is_greater(2)
	var under := overlay.drawn_label_rects()[0]
	var view := _shell.view_rect()
	var card := DockPanel.create(&"probe_label_card", "Probe", "")
	_shell._floating_layer.add_child(card)
	auto_free(card)
	card.apply_style(true, _shell.panel_opacity(), _shell.preset().corner_radius_px)
	card.set_anchors_and_offsets_preset(Control.PRESET_TOP_LEFT)
	card.position = view.position + under.get_center() - Vector2(120.0, 60.0)
	card.size = Vector2(240.0, 120.0)
	await _settle()
	for rect: Rect2 in overlay.drawn_label_rects():
		for cover: Rect2 in _shell.view_exclusions():
			assert_bool(rect.intersects(cover)).append_failure_message("the label %s is drawn under the card %s" % [str(rect), str(cover)]).is_false()


## The compass and its rotation buttons keep to the free rectangle when a card comes over them (T-199 item 2): they follow the card, so a
## button is never drawn under a floating panel.
func test_in_sandbox_the_compass_buttons_follow_a_card_that_covers_them() -> void:
	await _shell_in(_SANDBOX)
	var overlay := await _plan_overlay()
	var card := DockPanel.create(&"probe_compass_card", "Probe", "")
	_shell._floating_layer.add_child(card)
	auto_free(card)
	card.apply_style(true, _shell.panel_opacity(), _shell.preset().corner_radius_px)
	card.set_anchors_and_offsets_preset(Control.PRESET_TOP_LEFT)
	var free := _shell.free_view_rect()
	var view := _shell.view_rect()
	card.position = view.position + Vector2(free.end.x - 260.0, 0.0)
	card.size = Vector2(260.0, view.size.y)
	await _settle()
	var inside := _shell.free_view_rect()
	for button: Button in [overlay._north, overlay._rotate_left, overlay._rotate_right]:
		var rect := Rect2(button.position, button.size)
		assert_bool(inside.encloses(rect)).append_failure_message("the button %s is outside the free rectangle %s" % [str(rect), str(inside)]).is_true()

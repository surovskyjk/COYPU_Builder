extends GdUnitTestSuite
## Where a fly-to puts its target in the 3D view (T-199 item 1, moved from the T-156 B2 framing tests). The target is centred, horizontally
## and vertically, in the largest rectangle of the view that no floating dock, open change report or data popover covers, and at least 40 px
## from that rectangle's edges. Engineering, where nothing covers the view, keeps the view's centre. Both presets, 1280 × 720 and 1600 × 900.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _ENGINEERING := &"engineering"
const _SANDBOX := &"sandbox"
const _PRESETS := [&"engineering", &"sandbox"]
const _SIZES := [Vector2i(1280, 720), Vector2i(1600, 900)]
const _MARGIN_PX := 40.0
const _CHANGES := {
	"added": [], "changed": [], "removed": [], "added_count": 1, "changed_count": 0, "removed_count": 0,
	"unchanged_count": 4, "orphaned_count": 0, "orphaned_overrides": [], "truncated": false,
}

var _shell: UiShell


func after_test() -> void:
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	await get_tree().process_frame
	await get_tree().process_frame
	get_window().size = Vector2i(64, 64)


## The shell with `preset_id` in effect, in a window of `size`, as the Settings dialog chooses it.
func _shell_in(size: Vector2i, preset_id: StringName) -> UiShell:
	get_window().size = size
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(size)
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
	assert_str(String(_shell.active_preset_id())).append_failure_message("the preset in effect is not %s" % preset_id) \
		.is_equal(String(preset_id))
	return _shell


## The free rectangle in window coordinates, and the window point the fly-to lands on: the view's centre moved by the framing offset.
func _free_window() -> Rect2:
	var free := _shell.free_view_rect()
	return Rect2(free.position + _shell.view_rect().position, free.size)


func _target() -> Vector2:
	return _shell.view_rect().get_center() + _shell.framing_offset_px()


## Every rectangle the fly-to must keep clear: the floating docks and the windows the shell draws over the view, in window coordinates.
func _blocked_window() -> Array[Rect2]:
	var blocked: Array[Rect2] = []
	var view := _shell.view_rect()
	for rect: Rect2 in _shell.view_exclusions():
		blocked.append(Rect2(rect.position + view.position, rect.size))
	var covered := _shell._change_report.covered_rect()
	if covered.size != Vector2.ZERO:
		blocked.append(covered)
	return blocked


## A report of `rows` added objects, each with an anchor, as the wire gives a change report.
func _long_report(rows: int) -> Dictionary:
	var added: Array = []
	for index in rows:
		added.append({"id": "obj-%d" % index, "key": "building-%d" % index, "subclass": "building", "anchor": [1.0, 2.0, 3.0]})
	var report := _CHANGES.duplicate(true)
	report["added"] = added
	report["added_count"] = rows
	return report


## The fly-to target is centred in the free rectangle, at least 40 px inside each of its edges, and outside every window over the view.
func test_a_fly_to_lands_in_the_middle_of_the_free_rectangle_in_both_presets_and_sizes() -> void:
	for size: Vector2i in _SIZES:
		for preset_id: StringName in _PRESETS:
			await _shell_in(size, preset_id)
			_shell.call("_show_change_report", "Harbour", _CHANGES, [] as Array[Dictionary], true)
			await get_tree().process_frame
			var label := "%s %s" % [str(size), preset_id]
			var free := _free_window()
			var target := _target()
			assert_float(free.size.x).append_failure_message(label + ": no free rectangle").is_greater(2.0 * _MARGIN_PX)
			assert_float(free.size.y).append_failure_message(label + ": no free rectangle").is_greater(2.0 * _MARGIN_PX)
			assert_float(target.x - free.position.x).append_failure_message("%s: target %s too near the left edge" % [label, str(target)]) \
				.is_greater_equal(_MARGIN_PX)
			assert_float(free.end.x - target.x).append_failure_message("%s: target %s too near the right edge" % [label, str(target)]) \
				.is_greater_equal(_MARGIN_PX)
			assert_float(target.y - free.position.y).append_failure_message("%s: target %s too near the top edge" % [label, str(target)]) \
				.is_greater_equal(_MARGIN_PX)
			assert_float(free.end.y - target.y).append_failure_message("%s: target %s too near the bottom edge" % [label, str(target)]) \
				.is_greater_equal(_MARGIN_PX)
			assert_vector(target).append_failure_message("%s: target not at the free rectangle's centre" % label) \
				.is_equal_approx(free.get_center(), Vector2.ONE)
			for rect: Rect2 in _blocked_window():
				assert_bool(rect.has_point(target)).append_failure_message("%s: target inside %s" % [label, str(rect)]).is_false()
			_shell.close_dialogs()
			_shell = null


## A Sandbox fly-to with no report open keeps its target clear of the floating cards, centred in what they leave.
func test_without_a_report_in_sandbox_the_target_is_centred_clear_of_the_floating_cards() -> void:
	for size: Vector2i in _SIZES:
		await _shell_in(size, _SANDBOX)
		var label := str(size)
		assert_vector(_target()).append_failure_message(label + ": target not at the free centre") \
			.is_equal_approx(_free_window().get_center(), Vector2.ONE)
		for rect: Rect2 in _blocked_window():
			assert_bool(rect.has_point(_target())).append_failure_message("%s: target inside %s" % [label, str(rect)]).is_false()
		_shell.close_dialogs()
		_shell = null


## A report that crosses the view's middle makes the cards matter: the target sits in the largest free rectangle, centred, and clear of
## every card and the report at 1000 × 600 and 1280 × 540, where the report's edge leaves a gap beside the Layers card.
func test_a_fly_to_with_a_report_across_the_view_clears_the_floating_cards_in_sandbox() -> void:
	for size: Vector2i in [Vector2i(1000, 600), Vector2i(1280, 540)]:
		await _shell_in(size, _SANDBOX)
		_shell.call("_show_change_report", "Harbour", _CHANGES, [] as Array[Dictionary], true)
		await get_tree().process_frame
		var label := str(size)
		var target := _target()
		assert_vector(target).append_failure_message(label + ": target not at the free centre") \
			.is_equal_approx(_free_window().get_center(), Vector2.ONE)
		for rect: Rect2 in _blocked_window():
			assert_bool(rect.has_point(target)).append_failure_message("%s: target inside %s" % [label, str(rect)]).is_false()
		_shell.close_dialogs()
		_shell = null


## At the sizes the app can have, a fly-to clears every card, with a report that is long or dragged across the middle (T-156 B2, S4).
func test_a_fly_to_at_a_reachable_size_clears_every_card_with_a_long_or_dragged_report() -> void:
	var cases: Array[Array] = [[Vector2i(1280, 720), true], [Vector2i(1280, 720), false], [Vector2i(1600, 900), false]]
	for scenario: Array in cases:
		var size: Vector2i = scenario[0]
		var dragged: bool = scenario[1]
		await _shell_in(size, _SANDBOX)
		_shell.call("_show_change_report", "Harbour", _long_report(60), [] as Array[Dictionary], true)
		await get_tree().process_frame
		if dragged:
			# The report's left edge is at 430, the middle of the 1280 view (the window's position is its content origin, one px in).
			_shell._change_report.position = Vector2i(430, _shell._change_report.position.y)
			await get_tree().process_frame
		var label := "%s %s" % [str(size), "dragged" if dragged else "default"]
		var target := _target()
		assert_vector(target).append_failure_message(label + ": target not at the free centre") \
			.is_equal_approx(_free_window().get_center(), Vector2.ONE)
		for rect: Rect2 in _blocked_window():
			assert_bool(rect.has_point(target)).append_failure_message("%s: target inside %s" % [label, str(rect)]).is_false()
		_shell.close_dialogs()
		_shell = null


## Engineering frames at the view's centre as before while nothing covers the view (T-199 item 1: no change beyond 1 px).
func test_with_no_report_open_in_engineering_a_fly_to_holds_at_the_centre_as_before() -> void:
	for size: Vector2i in _SIZES:
		await _shell_in(size, _ENGINEERING)
		assert_vector(_shell.framing_offset_px()).append_failure_message(str(size)).is_equal_approx(Vector2.ZERO, Vector2.ONE)
		_shell.close_dialogs()
		_shell = null


## Two rectangles are the same, position and size to a millionth.
func _assert_rect(actual: Rect2, expected: Rect2) -> void:
	assert_vector(actual.position).append_failure_message("position %s, expected %s" % [str(actual), str(expected)]) \
		.is_equal_approx(expected.position, Vector2.ONE * 1e-6)
	assert_vector(actual.size).append_failure_message("size %s, expected %s" % [str(actual), str(expected)]) \
		.is_equal_approx(expected.size, Vector2.ONE * 1e-6)


## The largest free rectangle is the biggest axis-aligned rectangle no blocked rectangle overlaps, found in both directions.
func test_the_largest_free_rectangle_is_the_biggest_clear_rectangle() -> void:
	var bounds := Rect2(0.0, 0.0, 1000.0, 600.0)
	_assert_rect(UiShell.largest_free_rect(bounds, []), bounds)
	var cards: Array[Rect2] = [Rect2(0.0, 100.0, 300.0, 400.0), Rect2(800.0, 100.0, 200.0, 400.0)]
	_assert_rect(UiShell.largest_free_rect(bounds, cards), Rect2(300.0, 0.0, 500.0, 600.0))
	var l_shaped: Array[Rect2] = [Rect2(0.0, 0.0, 600.0, 300.0), Rect2(600.0, 0.0, 400.0, 600.0)]
	_assert_rect(UiShell.largest_free_rect(bounds, l_shaped), Rect2(0.0, 300.0, 600.0, 300.0))
	var everything: Array[Rect2] = [Rect2(-10.0, -10.0, 1100.0, 700.0)]
	_assert_rect(UiShell.largest_free_rect(bounds, everything), Rect2())


## A rectangle that only touches the bounds from outside, or lies wholly outside them, changes nothing.
func test_a_rectangle_outside_the_bounds_takes_nothing() -> void:
	var bounds := Rect2(0.0, 0.0, 1000.0, 600.0)
	var outside: Array[Rect2] = [Rect2(1000.0, 0.0, 200.0, 600.0), Rect2(-300.0, -300.0, 100.0, 100.0)]
	_assert_rect(UiShell.largest_free_rect(bounds, outside), bounds)


## A straight alignment north from the origin, `length` metres long, as the frame table the plan view reads.
func _straight_table(length: float) -> AlignmentTable:
	var rows := int(length / 10.0) + 1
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
	envelope.result = {"alignment_id": "framing-test", "row_count": rows, "station_start": 0.0, "station_end": length}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations, "roll": zeros, "pitch": zeros,
		"cant_mm": zeros, "curvature": zeros, "gradient": zeros, "elevation": zeros}
	return AlignmentTable.from_envelope(envelope)


## A plan centring (T-199 item 2, the Go to on an issue in the plan view) puts its target in the free rectangle as a 3D fly-to does: the
## target's point in the view is the free rectangle's centre, at least 40 px inside each of its edges, in both presets and sizes.
func test_a_plan_centring_lands_in_the_free_rectangle_in_sandbox() -> void:
	for size: Vector2i in _SIZES:
		await _shell_in(size, _SANDBOX)
		_shell.call("_show_change_report", "Harbour", _CHANGES, [] as Array[Dictionary], true)
		await get_tree().process_frame
		await get_tree().process_frame
		await get_tree().process_frame
		var label := str(size)
		var table := _straight_table(2000.0)
		var rig := PlanViewMode.new()
		_shell.world_root().add_child(rig)
		auto_free(rig)
		rig.bind_corridor(null, table)
		rig.camera().current = true
		var target := table.position64_at(1000.0)
		rig.frame_point(target, 2500.0)
		await get_tree().process_frame
		await get_tree().process_frame
		rig.update(0.0)
		var free := _shell.free_view_rect()
		var point := rig.camera().unproject_position(Origin.local_of(target))
		assert_vector(point).append_failure_message("%s: plan target %s not at the free centre %s" % [label, str(point), str(free.get_center())]) \
			.is_equal_approx(free.get_center(), Vector2.ONE)
		assert_float(point.x - free.position.x).append_failure_message(label + ": plan target too near the left edge").is_greater_equal(_MARGIN_PX)
		assert_float(free.end.x - point.x).append_failure_message(label + ": plan target too near the right edge").is_greater_equal(_MARGIN_PX)
		assert_float(point.y - free.position.y).append_failure_message(label + ": plan target too near the top edge").is_greater_equal(_MARGIN_PX)
		assert_float(free.end.y - point.y).append_failure_message(label + ": plan target too near the bottom edge").is_greater_equal(_MARGIN_PX)
		for rect: Rect2 in _shell.view_exclusions():
			assert_bool(rect.has_point(point)).append_failure_message("%s: plan target inside %s" % [label, str(rect)]).is_false()
		# One shell at a time: the group lookup of the view's clearance finds the first shell in the tree, so the last one goes first.
		_shell.close_dialogs()
		_shell.get_parent().queue_free()
		_shell = null
		await get_tree().process_frame
		await get_tree().process_frame


## The plan's own focus (a station from the profile or the timeline) uses the same free-rectangle centre as a fly-to, so the station
## the user is looking at is not hidden under the Profile card in Sandbox (T-199 item 2; the capture plan_view_edit found it).
func test_a_plan_focus_station_lands_in_the_free_rectangle_in_sandbox() -> void:
	await _shell_in(Vector2i(1600, 900), _SANDBOX)
	_shell.call("_show_change_report", "Harbour", _CHANGES, [] as Array[Dictionary], true)
	await get_tree().process_frame
	await get_tree().process_frame
	await get_tree().process_frame
	var table := _straight_table(2000.0)
	var rig := PlanViewMode.new()
	_shell.world_root().add_child(rig)
	auto_free(rig)
	rig.bind_corridor(null, table)
	rig.camera().current = true
	rig.set_view_size(2500.0)
	rig.focus_station(1000.0)
	await get_tree().process_frame
	await get_tree().process_frame
	rig.update(0.0)
	var free := _shell.free_view_rect()
	var point := rig.camera().unproject_position(table.position_at(1000.0))
	assert_vector(point).append_failure_message("plan focus %s not at the free centre %s" % [str(point), str(free.get_center())]) \
		.is_equal_approx(free.get_center(), Vector2.ONE)
	for rect: Rect2 in _shell.view_exclusions():
		assert_bool(rect.has_point(point)).append_failure_message("plan focus inside %s" % str(rect)).is_false()
	_shell.close_dialogs()
	_shell.get_parent().queue_free()
	_shell = null
	await get_tree().process_frame
	await get_tree().process_frame


## Engineering's plan centring keeps the view's centre, as before: nothing covers the view there (T-199 item 2, no change beyond 1 px).
func test_a_plan_centring_in_engineering_keeps_the_view_centre() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	var table := _straight_table(2000.0)
	var rig := PlanViewMode.new()
	_shell.world_root().add_child(rig)
	auto_free(rig)
	rig.bind_corridor(null, table)
	rig.camera().current = true
	var target := table.position64_at(1000.0)
	rig.frame_point(target, 2500.0)
	await get_tree().process_frame
	await get_tree().process_frame
	rig.update(0.0)
	var point := rig.camera().unproject_position(Origin.local_of(target))
	var centre := Vector2(_shell.view_rect().size) * 0.5
	assert_vector(point).append_failure_message("engineering plan target %s moved from the view centre %s" % [str(point), str(centre)]) \
		.is_equal_approx(centre, Vector2.ONE)
	_shell.close_dialogs()
	_shell = null


## A card a floating layer shows over the view counts as covering it, whichever addon floats it: the Cross-section card and the Library's
## pop-over are DockPanels in the floating layer, not the shell's own panels (T-199 item 1). The card is put over the point a fly-to would
## land on, so the target has to move out of it.
func test_a_floating_card_of_another_addon_covers_the_view_and_the_target_keeps_clear() -> void:
	await _shell_in(Vector2i(1280, 720), _SANDBOX)
	var before := _target()
	var card := DockPanel.create(&"probe_card", "Probe", "")
	_shell._floating_layer.add_child(card)
	auto_free(card)
	card.apply_style(true, 1.0, 12)
	card.set_anchors_and_offsets_preset(Control.PRESET_TOP_LEFT)
	card.position = before - Vector2(120.0, 100.0)
	card.size = Vector2(240.0, 200.0)
	await get_tree().process_frame
	await get_tree().process_frame
	var covered := false
	for rect: Rect2 in _shell.view_exclusions():
		covered = covered or rect.intersects(Rect2(card.position - _shell.view_rect().position, card.size))
	assert_bool(covered).append_failure_message("the probe card is not among the view's exclusions").is_true()
	var target := _target()
	assert_bool(card.get_global_rect().has_point(before)).append_failure_message("the probe card does not cover the first target").is_true()
	assert_bool(card.get_global_rect().has_point(target)).append_failure_message("the target %s lies in the probe card" % str(target)).is_false()
	_shell.close_dialogs()
	_shell = null

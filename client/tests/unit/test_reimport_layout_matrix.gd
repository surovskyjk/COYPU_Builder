extends GdUnitTestSuite
## The change report's first open across the supported windows (1600x900, 1280x720 and the smallest, 1280x680, `scene/main.gd`), both
## presets, seven report shapes and three states of the other windows (none open, the Import dialog open on its Result step, the Hidden
## objects window open): 126 cases (T-156 B1, fix round 3). Each case asserts that the report is at least its minimum tall, lies inside the
## window and the 3D view, keeps clear of the docked chrome, lists every line and Close below it with no overflow, and keeps each visible
## scroll bar and the content's right edge inside the window.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _SIZES: Array[Vector2i] = [Vector2i(1600, 900), Vector2i(1280, 720), Vector2i(1280, 680)]
const _PRESETS: Array[StringName] = [&"engineering", &"sandbox"]
## count, orphans, changed, removed
const _SHAPES: Array[Array] = [[0, 0, 0, 0], [1, 0, 0, 0], [3, 1, 2, 1], [1, 3, 0, 0], [1, 12, 0, 0], [80, 3, 0, 0], [80, 12, 5, 5]]
const _VARIANTS: Array[StringName] = [&"none", &"import", &"hidden"]


func _make_shell(size: Vector2i) -> UiShell:
	get_window().size = size
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(size)
	add_child(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	shell.set_anchors_preset(Control.PRESET_FULL_RECT)
	await _frames(2)
	return shell


func _frames(count: int) -> void:
	for _index in count:
		await get_tree().process_frame


func _report(count: int, orphans: int, changed: int, removed: int) -> Dictionary:
	var added: Array = []
	for index in count:
		added.append({"key": "building-%03d-with-a-long-key-name-that-goes-over-forty-characters" % index, "id": "g-%03d" % index, "subclass": "house", "anchor": [1.0, 2.0, 3.0]})
	var changed_items: Array = []
	for index in changed:
		changed_items.append({"key": "changed-%03d" % index, "id": "c-%03d" % index, "subclass": "house", "anchor": [1.0, 2.0, 3.0]})
	var removed_items: Array = []
	for index in removed:
		removed_items.append({"key": "removed-%03d" % index, "id": "r-%03d" % index, "subclass": "house", "anchor": [1.0, 2.0, 3.0]})
	var ids: Array = []
	for index in orphans:
		ids.append("o%d" % index)
	return {
		"added": added, "changed": changed_items, "removed": removed_items,
		"added_count": count, "changed_count": changed, "removed_count": removed, "unchanged_count": 2140,
		"orphaned_count": orphans, "orphaned_overrides": ids, "truncated": count >= 80,
	}


func _overrides(orphans: int) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for index in orphans:
		out.append({"object_id": "o%d" % index, "hidden": index % 2 == 0, "height_m": null if index % 3 == 0 else 15.0, "note": "survey note number %d with a longer text that has to wrap onto more than one line in the window" % index})
	return out


func _hidden_entries(count: int) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for index in count:
		out.append({"object_id": "b-%02d" % index, "hidden": true, "height_m": null, "note": "kept from the survey, number %d, with a longer note that has to wrap" % index})
	return out


func _open_variant(shell: UiShell, variant: StringName) -> void:
	if variant == &"import":
		(shell.get("_import_dialog") as Window).popup_centered(Vector2i(780, 520))
	elif variant == &"hidden":
		(shell.get("_hidden_dialog") as HiddenObjectsDialog).show_for("Harbour blocks", _hidden_entries(4))


func _close_variant(shell: UiShell, variant: StringName) -> void:
	if variant == &"import":
		(shell.get("_import_dialog") as Window).hide()
	elif variant == &"hidden":
		(shell.get("_hidden_dialog") as Window).hide()


## One case's failures, as text: empty when the report meets every invariant.
func _failures(shell: UiShell, report: ChangeReportDialog, size: Vector2i, view: Rect2) -> PackedStringArray:
	var out := PackedStringArray()
	var frame := Rect2(Vector2(report.position) - Vector2(1.0, 36.0), Vector2(report.size) + Vector2(2.0, 37.0))
	if report.size.y < ChangeReportDialog.MIN_SIZE.y:
		out.append("height %d below the minimum %d" % [report.size.y, ChangeReportDialog.MIN_SIZE.y])
	if frame.position.x < 0.0 or frame.position.y < 0.0 or frame.end.x > size.x or frame.end.y > size.y:
		out.append("outside the window %s" % str(frame))
	if frame.position.x < view.position.x or frame.end.x > view.end.x or frame.position.y < view.position.y or frame.end.y > view.end.y:
		out.append("outside the view %s" % str(view))
	for rect: Rect2 in shell.docked_chrome_rects():
		if frame.intersects(rect):
			out.append("over the chrome %s" % str(rect))
	var column := report.find_child("Column", true, false) as Control
	var ok := report.get_ok_button()
	if column.size.y < column.get_combined_minimum_size().y - 1.0:
		out.append("column %d below its minimum %d" % [column.size.y, column.get_combined_minimum_size().y])
	if ok.get_global_rect().position.y < column.get_global_rect().end.y - 0.5:
		out.append("Close over the content: column ends %d, Close starts %d" % [column.get_global_rect().end.y, ok.get_global_rect().position.y])
	var margin := report.find_child("Margin", true, false) as Control
	if margin.get_global_rect().end.x > report.size.x + 0.5:
		out.append("content right edge %d past the window %d" % [margin.get_global_rect().end.x, report.size.x])
	var list := report.list_of(0)
	if list.get_v_scroll_bar().visible and list.get_v_scroll_bar().get_global_rect().end.x > report.size.x + 0.5:
		out.append("list scroll bar past the window")
	var orphans := report.find_child("OrphanScroll", true, false) as ScrollContainer
	if orphans.visible:
		if orphans.get_global_rect().end.x > report.size.x + 0.5:
			out.append("orphan block past the window")
		if orphans.get_v_scroll_bar().visible and orphans.get_v_scroll_bar().get_global_rect().end.x > report.size.x + 0.5:
			out.append("orphan scroll bar past the window")
	return out


func test_the_report_fits_every_window_size_preset_shape_and_open_window_state() -> void:
	var failures := PackedStringArray()
	var cases := 0
	for size: Vector2i in _SIZES:
		for preset_id: StringName in _PRESETS:
			var shell := await _make_shell(size)
			shell.apply_preset(preset_id)
			await _frames(2)
			var report := shell.get("_change_report") as ChangeReportDialog
			for variant: StringName in _VARIANTS:
				_open_variant(shell, variant)
				await _frames(2)
				for shape: Array in _SHAPES:
					var overrides := _overrides(int(shape[1]))
					shell._show_change_report("Harbour blocks", _report(int(shape[0]), int(shape[1]), int(shape[2]), int(shape[3])), overrides, true)
					await _frames(2)
					cases += 1
					for problem: String in _failures(shell, report, size, shell.view_rect()):
						failures.append("%dx%d %s %s items=%d orphans=%d: %s" % [size.x, size.y, preset_id, variant, int(shape[0]), int(shape[1]), problem])
					report.hide()
					await _frames(1)
				_close_variant(shell, variant)
				await _frames(1)
			shell.get_parent().queue_free()
			await _frames(2)
	assert_int(cases).is_equal(126)
	assert_str("\n".join(failures)).is_empty()

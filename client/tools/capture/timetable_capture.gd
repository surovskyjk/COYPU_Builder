class_name TimetableCapture
extends RefCounted
## The pictures of the timetables as tables (T-311, scenarios `timetable_1280` and `timetable_cs_1280`), driven by [CaptureDriver]: a made-up
## tram line with trips all day is put into the project, then the pictures: the line timetable and the vehicle timetable in the bottom dock,
## both in the window of their own, the dialog that adds trips, and the trips of an hour as trains with their diagram. Last it measures the
## frames while a line of 80 stops by 300 trips scrolls.

const CHECK := "timetable"
const HOUR := 3600.0

var _driver: CaptureDriver
var _main: Node
var _shell: UiShell
var _editor: TimetableEditor
var _panel: TimetablePanel
var _day := String(DayTypesDialog.usual()[0]["code"])  # the working day's code in the app's language


func _init(driver: CaptureDriver, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell
	_editor = main.run_plans().timetable()
	_panel = _editor.panel()


## Coroutine. Runs the block `{name, line, note, stops}`.
func run(block: Dictionary) -> void:
	await _driver._wait_until(func() -> bool: return _main.playback() != null and _main.playback().is_bound(), 60.0)
	var made := await _made(block)
	if made.is_empty():
		return
	_shell.apply_preset(StringName(String(block.get("preset", "engineering"))))
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_ANIMATE)
	_shell.select_bottom_tab(TimetableEditor.TAB)
	await _settled()
	_panel.show_line("line-4", 0, _day)
	var grid := _panel.grid()
	grid.go_to(Vector2i(LineSheet.FIXED + 3, 6))
	grid.commit([[grid.cursor(), "6:75"]])  # no time: it stays marked
	grid.grab_focus()
	await _settled()
	_driver._record_check(CHECK, "timetable_line", _panel.line_sheet.trip_ids().size() > 40 and grid.wrong_count() == 1 and grid.size.y > 200.0,
		{"trips": _panel.line_sheet.trip_ids().size(), "grid": [grid.size.x, grid.size.y], "panel": [_panel.size.x, _panel.size.y]})
	await _driver._shot_png("timetable_line", CHECK)
	_panel.show_tab(TimetablePanel.VEHICLE_TAB)
	grid.go_to(Vector2i(VehicleSheet.TRIP, 2))
	await _settled()
	_driver._record_check(CHECK, "timetable_vehicle", _panel.vehicle_sheet.free_count() == 0 and not _panel.numbers_text().is_empty(),
		{"free": _panel.vehicle_sheet.free_count(), "numbers": _panel.numbers_text()})
	await _driver._shot_png("timetable_vehicle", CHECK)
	await _show_window(grid)
	await _show_trains()
	await _measure()


func _show_window(grid: SheetGrid) -> void:
	_editor.toggle_window()
	await _settled()
	await _driver._shot_png("timetable_window_vehicle", CHECK)
	_panel.show_tab(TimetablePanel.LINE_TAB)
	var from := Vector2i(LineSheet.FIXED + 2, 3)
	grid.select_range(from, from + Vector2i(2, 5))
	await _settled()
	await _driver._shot_png("timetable_window_line", CHECK)
	var add: AddTripsDialog = _panel.dialogs()[3]
	add.open(_panel.line_sheet)
	await _settled()
	await _driver._shot_png("timetable_add", CHECK)
	add.hide()
	_editor.toggle_window()


func _show_trains() -> void:
	var trains: ShowTrainsDialog = _panel.dialogs()[6]
	trains.open(_day)
	await _settled()
	await _driver._shot_png("timetable_show", CHECK)
	var stored := await trains.submit()
	var runs: RunPlansEditor = _main.run_plans()
	var playing := stored and await _driver._wait_until(func() -> bool: return runs.is_playing(), 30.0)
	await _driver._frames(30)
	_driver._record_check(CHECK, "timetable_trains", playing and runs.playback().trains().size() > 0,
		{"trains": runs.playback().trains().size() if playing else 0, "told": trains.error_text()})
	await _driver._shot_png("timetable_trains", CHECK)


func _settled() -> void:
	await _driver._wait_until(func() -> bool: return _editor.store().is_idle() and _editor.store().sent("timetable.check") > 0, 30.0)
	await _driver._frames(20)


## The timetable: line 4 with the block's stops, without a run, and line 1 on the project's own runs, both ways.
func _made(block: Dictionary) -> Dictionary:
	var names: Array = block["stops"]
	var ways: Array = [_way(names), _way(_turned(names))]
	var trips: Array = []
	for way in 2:
		var at := 4.75 * HOUR
		var number := 1 + way
		while at < 23.0 * HOUR:
			trips.append({"id": "f%d" % number, "line_id": "line-4", "direction": way, "number": number, "day_types": [_day], "departure_s": at, "times": null,
				"trainset_id": null, "note": String(block["note"]) if number == 5 else ""})
			var peak := at >= 6.0 * HOUR and at < 9.0 * HOUR or at >= 14.0 * HOUR and at < 18.0 * HOUR
			at += 600.0 if peak else 1200.0
			number += 2
	var lines: Array = [{"id": "line-4", "number": "4", "name": block["line"], "mode": "light_rail_tram", "colour": "#1f77b4",
		"directions": [{"name": "", "stops": ways[0], "run": null}, {"name": "", "stops": ways[1], "run": null}]}]
	var own := await _own_line()
	if own.is_empty():
		_driver._errors.append("timetable: the project's run has no stops")
		return {}
	lines.append(own)
	for k in 12:
		trips.append({"id": "o%d" % k, "line_id": "line-1", "direction": 0, "number": 1 + 2 * k, "day_types": [_day], "departure_s": 7.0 * HOUR + 300.0 * k,
			"times": null, "trainset_id": null, "note": ""})
	var days := DayTypesDialog.usual()
	var reply := await _send("timetable.set", {"timetable": {"name": block["name"], "day_types": days, "lines": lines, "trips": trips, "blocks": []}})
	if reply.is_empty():
		return {}
	var duties := await _send("timetable.make_blocks", {"id": reply["id"], "day_type": _day, "min_layover_s": 300.0})
	await _send("timetable.edit", {"id": reply["id"], "put_blocks": duties.get("blocks", []), "drop_blocks": []})
	return reply


func _own_line() -> Dictionary:
	var run_id := ""
	for summary: Dictionary in Session.runs():
		if int(summary["direction"]) == 1:
			run_id = String(summary["run_id"])
	var found := await _send("timetable.running_times", {"run_id": run_id})
	if found.is_empty():
		return {}
	var stops: Array = found["stops"]
	found["run"]["direction"] = int(found["run"]["direction"])  # JSON gives a float
	for i in stops.size():
		stops[i]["name"] = String(stops[i]["name"]) if not String(stops[i]["name"]).is_empty() else "km %s" % Fmt.number(float(stops[i]["station"]) / 1000.0, 3)
		stops[i]["timing_point"] = i == 0
	return {"id": "line-1", "number": "1", "name": "", "mode": "light_rail_tram", "colour": "#d62728",
		"directions": [{"name": "", "stops": stops, "run": found["run"]}]}


static func _way(names: Array) -> Array:
	var out: Array = []
	for i in names.size():
		out.append({"stop_id": null, "name": names[i], "station": null, "run_s": 0.0 if i == 0 else 60.0 * (1 + (i * 7) % 3),
			"dwell_s": 0.0, "timing_point": i % 4 == 0})
	return out


static func _turned(names: Array) -> Array:
	var out := names.duplicate()
	out.reverse()
	return out


func _send(method: String, params: Dictionary) -> Dictionary:
	var reply := await Backend.request(method, params)
	if reply == null or reply.type != "res":
		_driver._errors.append("timetable: %s: %s" % [method, "no answer" if reply == null else str(reply.error)])
		return {}
	return reply.result


## Coroutine. The time from frame to frame with the table still and with it scrolling, in the window, without waiting for the display.
func _measure() -> void:
	var stops := PackedStringArray()
	for i in 80:
		stops.append("Stop %d" % (i + 1))
	var trips: Array = []
	for k in 300:
		trips.append({"id": "m%d" % k, "line_id": "long", "direction": 0, "number": k + 1, "day_types": [_day], "departure_s": 18000.0 + 180.0 * k, "times": null,
			"trainset_id": null, "note": ""})
	var line := {"id": "long", "number": "9", "name": "", "mode": "light_rail_tram", "colour": "#1f77b4",
		"directions": [{"name": "", "stops": _way(Array(stops)), "run": null}]}
	var reply := await _send("timetable.set", {"timetable": {"name": "Long", "day_types": DayTypesDialog.usual(), "lines": [line], "trips": trips,
		"blocks": []}})
	if reply.is_empty():
		return
	_shell.select_bottom_tab(TimetableEditor.TAB)
	await _editor.store().refresh()
	await _editor.store().open(String(reply["id"]))
	_panel.show_line("long", 0, _day)
	_editor.toggle_window()
	await _settled()
	var grid := _panel.grid()
	var mode := DisplayServer.window_get_vsync_mode()
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	var found := {}
	for what: String in ["still", "scrolling"]:
		grid.scroll_to(Vector2.ZERO)
		await _driver._frames(20)
		var times: Array = []
		var last := Time.get_ticks_usec()
		for frame in 240:
			if what == "scrolling":
				grid.scroll_to(Vector2(60.0 * frame, 5.0 * frame))
			await _driver.get_tree().process_frame
			times.append((Time.get_ticks_usec() - last) / 1000.0)
			last = Time.get_ticks_usec()
		times.sort()
		found[what] = {"median_ms": times[120], "p95_ms": times[228]}
	DisplayServer.window_set_vsync_mode(mode)
	_driver._record_check(CHECK, "timetable_scrolling", grid.scroll().x > 5000.0, {"cells": grid.cells_in_sight(), "frames": found})
	_editor.toggle_window()

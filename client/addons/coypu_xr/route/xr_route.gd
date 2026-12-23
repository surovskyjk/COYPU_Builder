class_name XrRoute
extends Node
## The scripted VR route (T-240, contract 1; ADR 0026 §6): plays a route file through the app's own VR parts, so every measurement of
## the GPU stereo proxy and of the headset sessions is made on the same ride, walk and table.
##
## **The file** (`coypu/xr_route/1`, JSON) names the project by a path that starts with a variable (`${COYPU_DATA}/…`), never a local
## path, a `warmup_s`, its `segments` in order and its `thresholds`:
## - `cab`: `duration_s` from `start_time_s` of the bound run at `rate`. The playback seeks and plays, and the rig rides the lead car.
## - `walk`: `duration_s` in the walkthrough, with `teleports` (`at_s`, `station_m`, `offset_m`: a point on the run's track, that far to
##   its right, negative to its left, dropped onto the pointing collision's ground) and `snap_turns` (`at_s`, `every_s`, `count`,
##   `deg`: the comfort's turn about the head, `count` times).
## - `table`: `duration_s` in the table-top at 1 : `denominator`, a `yaw_sweep` (`from_s`, `to_s`, `deg`: the model turned evenly
##   between the two times) and `presets` (`at_s`, `denominator`: the panel's scale buttons).
## - `thresholds`: the budget of ADR 0026 §5, each `<series>_<stat>` of [FrameTimingMonitor] (`gpu_ms_p99`, `frame_ms_max`, …) with
##   its limit. The log checks the whole route against each.
##
## **Playing.** [method play] enters VR if it is not entered, puts the cab at the first segment's start time and waits `warmup_s` with
## the playback paused, so the first tiles around the start are loaded before anything is measured. Then it starts the session's
## [FrameTimingMonitor] and runs the segments in order, each for its duration: a segment ends on the first frame its time reaches the
## duration, so it lasts its duration within one frame. The head is the mock's in the proxy and the user's in the headset; the route
## only drives the modes, the teleports, the turns, the table and the playback, through the same APIs the panel calls.
##
## **The log** (`coypu/xr_route_log/1`), written once to `user://xr_timing/<route>-<yyyymmdd-hhmmss>.json`: each segment's summary
## and the whole route's, in [FrameTimingMonitor]'s format (T-237, contract 5), with each segment's kind, planned and played duration
## and its events (the teleports with their targets and landings), the thresholds with the check of each, the refresh rate the session
## asked for, and the frame cap the app ran with. `longest_frames` holds the ten longest frames, each with its segment, station, spans and
## what ran in it ([LongFrames], T-296); [method run_cli] prints the first three. `compilations` lists the frames that compiled a
## pipeline. The summaries are made once the route has ended, from the samples each segment
## spanned, so no frame of the route pays for one.
##
## `--xr-route <file>` on the app's command line plays a route once the project is shown ([method run_cli]); under `--xr-mock` (the
## proxy, `tools/run_vr_proxy.ps1`) the app then quits.

signal segment_started(index: int, kind: String)
## The route ended: its log (see the class description).
signal finished(log: Dictionary)

const FORMAT := "coypu/xr_route/1"
const LOG_FORMAT := "coypu/xr_route_log/1"
const KINDS: Array[String] = ["cab", "walk", "table"]
const STATS: Array[String] = ["p50", "p90", "p99", "max"]
const DEFAULT_WARMUP_S := 10.0
## How long [method run_cli] waits for the scene to show its project, and then for VR to be available.
const READY_TIMEOUT_S := 900.0
const VR_TIMEOUT_S := 60.0
const LOG_DIR := FrameTimingMonitor.LOG_DIR
## The series the monitor counts frames over budget for, from the thresholds' p99s.
const BUDGET_SERIES: Array[String] = ["gpu_ms", "cpu_render_ms", "cpu_main_ms"]
## A segment whose time is within this of its duration has ended (the float sum of the frame times).
const END_EPSILON_S := 1e-9
## How many of the longest frames [method run_cli] prints.
const LONGEST_PRINTED := 3

var _session: XrSession
var _rig: XrRig
var _monitor: FrameTimingMonitor
var _playback: PlaybackController
var _route := {}
var _playing := false
var _warming := false
var _manual := false
var _index := -1
var _elapsed := 0.0
var _warmup_left := 0.0
var _total_s := 0.0
var _from_sample := 0
var _segments: Array[Dictionary] = []
var _events: Array[Dictionary] = []
var _done := {}
var _sweep_base := 0.0
var _turns_fired := 0
var _turn_yaw_start := 0.0
var _log := {}
var _log_dir := LOG_DIR
var _quit_when_done := false
var _walk_station := 0.0  # where the walk's last teleport went


## Reads and checks a route file. Returns `{route, errors}`: the route as a [Dictionary], and the problems found (none for a good file).
static func load_file(path: String) -> Dictionary:
	var text := FileAccess.get_file_as_string(path)
	if text.is_empty():
		return {"route": {}, "errors": PackedStringArray(["cannot read the route '%s' (%s)" % [path,
			error_string(FileAccess.get_open_error())]])}
	var parsed: Variant = JSON.parse_string(text)
	return parse(parsed)


## Checks a route (contract 1). Returns `{route, errors}`; a route with errors is not played.
static func parse(data: Variant) -> Dictionary:
	var errors := PackedStringArray()
	if not data is Dictionary:
		return {"route": {}, "errors": PackedStringArray(["the route is not a JSON object"])}
	var route: Dictionary = (data as Dictionary).duplicate(true)
	if String(route.get("format", "")) != FORMAT:
		errors.append("format must be '%s'" % FORMAT)
	var project := String(route.get("project", ""))
	if not project_is_portable(project):
		errors.append("project must start with a variable such as ${COYPU_DATA}, never a local path")
	if float(route.get("warmup_s", DEFAULT_WARMUP_S)) < 0.0:
		errors.append("warmup_s must not be negative")
	var segments: Variant = route.get("segments", [])
	if not segments is Array or (segments as Array).is_empty():
		errors.append("segments must be a non-empty list")
		segments = []
	for index in (segments as Array).size():
		var segment: Variant = segments[index]
		if not segment is Dictionary:
			errors.append("segment %d is not an object" % index)
			continue
		_check_segment(segment as Dictionary, index, errors)
	var thresholds: Variant = route.get("thresholds", {})
	if not thresholds is Dictionary or (thresholds as Dictionary).is_empty():
		errors.append("thresholds must name the budget")
	else:
		for key: String in thresholds:
			if threshold_parts(key).is_empty():
				errors.append("threshold '%s' is not <series>_<stat> of the frame-timing monitor" % key)
	return {"route": route, "errors": errors}


static func _check_segment(segment: Dictionary, index: int, errors: PackedStringArray) -> void:
	var kind := String(segment.get("kind", ""))
	if not kind in KINDS:
		errors.append("segment %d: kind must be one of %s" % [index, ", ".join(KINDS)])
		return
	var duration := float(segment.get("duration_s", 0.0))
	if duration <= 0.0:
		errors.append("segment %d: duration_s must be positive" % index)
	match kind:
		"cab":
			if float(segment.get("start_time_s", -1.0)) < 0.0:
				errors.append("segment %d: the cab needs a start_time_s" % index)
			if float(segment.get("rate", 1.0)) <= 0.0:
				errors.append("segment %d: rate must be positive" % index)
		"walk":
			for teleport: Variant in segment.get("teleports", []):
				if not teleport is Dictionary or not (teleport as Dictionary).has("station_m") \
						or not _at_within(teleport as Dictionary, "at_s", duration):
					errors.append("segment %d: a teleport needs at_s within the segment and a station_m" % index)
			var turns: Variant = segment.get("snap_turns", {})
			if turns is Dictionary and not (turns as Dictionary).is_empty():
				var last := float(turns.get("at_s", 0.0)) + float(turns.get("every_s", 0.0)) * (int(turns.get("count", 0)) - 1)
				if int(turns.get("count", 0)) <= 0 or last >= duration or float(turns.get("deg", 0.0)) == 0.0:
					errors.append("segment %d: snap_turns need a count, a deg and every turn within the segment" % index)
		"table":
			if float(segment.get("denominator", TableGesture.DEFAULT_DENOMINATOR)) <= 0.0:
				errors.append("segment %d: denominator must be positive" % index)
			var sweep: Variant = segment.get("yaw_sweep", {})
			if sweep is Dictionary and not (sweep as Dictionary).is_empty():
				if float(sweep.get("from_s", 0.0)) >= float(sweep.get("to_s", 0.0)) or float(sweep.get("to_s", 0.0)) > duration:
					errors.append("segment %d: the yaw_sweep needs from_s before to_s, within the segment" % index)
			for preset: Variant in segment.get("presets", []):
				if not preset is Dictionary or not _at_within(preset as Dictionary, "at_s", duration) \
						or float((preset as Dictionary).get("denominator", 0.0)) <= 0.0:
					errors.append("segment %d: a preset needs at_s within the segment and a denominator" % index)


static func _at_within(item: Dictionary, key: String, duration: float) -> bool:
	return item.has(key) and float(item[key]) >= 0.0 and float(item[key]) < duration


## Whether `path` names the project portably: it starts with a variable (`${NAME}/…`) or is a `res://` path, never a drive, a root or a
## user's folder.
static func project_is_portable(path: String) -> bool:
	if path.begins_with("res://"):
		return true
	var close := path.find("}")
	return path.begins_with("${") and close > 2 and path.substr(2, close - 2).is_valid_identifier()


## `path` with each `${NAME}` replaced by `values[NAME]`, or by the environment's when `values` lacks it. Backslashes become slashes.
static func expand(path: String, values: Dictionary = {}) -> String:
	var out := path
	var start := out.find("${")
	while start >= 0:
		var close := out.find("}", start)
		if close < 0:
			break
		var name := out.substr(start + 2, close - start - 2)
		var value := String(values[name]) if values.has(name) else OS.get_environment(name)
		value = value.replace("\\", "/").trim_suffix("/")
		out = out.substr(0, start) + value + out.substr(close + 1)
		start = out.find("${", start + value.length())
	return out


## The series and the statistic a threshold key names (`gpu_ms_p99` → `["gpu_ms", "p99"]`), or empty for a key the monitor lacks.
static func threshold_parts(key: String) -> Array[String]:
	var cut := key.rfind("_")
	if cut <= 0:
		return []
	var series := key.substr(0, cut)
	var stat := key.substr(cut + 1)
	if not series in FrameTimingMonitor.SERIES or not stat in STATS:
		return []
	return [series, stat]


## Checks `report` (a monitor summary) against `thresholds`: one `{name, value, limit, passed}` per threshold, in the file's order.
static func check(report: Dictionary, thresholds: Dictionary) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for key: String in thresholds:
		var parts := threshold_parts(key)
		if parts.is_empty():
			continue
		var value := float(report.get("series", {}).get(parts[0], {}).get(parts[1], 0.0))
		out.append({"name": key, "value": value, "limit": float(thresholds[key]), "passed": value <= float(thresholds[key])})
	return out


## The base-relative point `offset_m` to the right of `table`'s axis at `station_m` (negative to its left), at the axis's height.
static func beside_track(table: AlignmentTable, station_m: float, offset_m: float) -> PackedFloat64Array:
	var s := clampf(station_m, table.station_start(), table.station_end())
	var centre := table.position64_at(s)
	var ahead := table.position64_at(minf(s + 1.0, table.station_end()))
	var behind := table.position64_at(maxf(s - 1.0, table.station_start()))
	var forward := Vector3(ahead[0] - behind[0], 0.0, ahead[2] - behind[2]).normalized()
	var right := forward.cross(Vector3.UP).normalized()
	return Origin.offset64(centre, right, offset_m)


## The session the route plays in, and the playback of the run the cab rides.
func setup(session: XrSession, playback: PlaybackController) -> void:
	_session = session
	_rig = session.rig()
	_monitor = session.monitor()
	_playback = playback


## Test seam: the route is advanced only by [method advance] calls, not by the frames.
func set_manual(on: bool) -> void:
	_manual = on


## Test seam: where the log is written (a test's own folder). Empty restores [constant LOG_DIR].
func set_log_dir(path: String) -> void:
	_log_dir = LOG_DIR if path.is_empty() else path


func is_playing() -> bool:
	return _playing


func is_warming_up() -> bool:
	return _warming


## The index of the segment being played, or -1 during the warm-up and when not playing.
func segment_index() -> int:
	return _index


## The log of the last route played, or empty.
func last_log() -> Dictionary:
	return _log.duplicate(true)


## Starts `route` (a parsed, checked route). Returns false, and starts nothing, when VR cannot be entered.
func play(route: Dictionary) -> bool:
	if _playing or _session == null:
		return false
	if not _session.is_in_vr() and not _session.enter():
		return false
	_route = route.duplicate(true)
	_segments.clear()
	_log = {}
	_index = -1
	_total_s = 0.0
	_playing = true
	_warming = true
	_warmup_left = float(_route.get("warmup_s", DEFAULT_WARMUP_S))
	var first: Dictionary = (_route["segments"] as Array)[0]
	if String(first.get("kind", "")) == "cab":
		_pose_cab(first, false)
	if _warmup_left <= END_EPSILON_S:
		_begin_measuring()
	return true


func _process(delta: float) -> void:
	if _playing and not _manual:
		advance(delta)


## One frame of `delta` seconds: the warm-up, or the current segment's actions due by now, and its end when its time is up.
func advance(delta: float) -> void:
	if not _playing:
		return
	if _warming:
		_warmup_left -= delta
		if _warmup_left <= END_EPSILON_S:
			_begin_measuring()
		return
	_elapsed += delta
	_total_s += delta
	var segment: Dictionary = (_route["segments"] as Array)[_index]
	_run_due(segment)
	if _elapsed >= float(segment["duration_s"]) - END_EPSILON_S:
		_end_segment(segment)


func _begin_measuring() -> void:
	_warming = false
	_monitor.set_context(_frame_context)
	_monitor.start(String(_route.get("name", "route")), _budgets())
	_start_segment(0)


## Where the route is, for the log of the longest frames: the segment, its time and the cab's station, or the walk's nearest.
func _frame_context() -> Dictionary:
	var out := {"segment": "", "segment_time_s": _elapsed, "station_m": 0.0}
	if _index < 0:
		return out
	out["segment"] = String((_route["segments"] as Array)[_index]["kind"])
	if out["segment"] == "cab" and _playback != null and is_instance_valid(_playback) and _playback.is_bound():
		out["station_m"] = _playback.lead_station()
	elif out["segment"] == "walk":
		out["station_m"] = _walk_station
	return out


func _budgets() -> Dictionary:
	var thresholds: Dictionary = _route.get("thresholds", {})
	var budgets := {}
	for series in BUDGET_SERIES:
		var key := "%s_p99" % series
		if thresholds.has(key):
			budgets[series] = float(thresholds[key])
	return budgets if not budgets.is_empty() else FrameTimingMonitor.DEFAULT_BUDGETS_MS


func _start_segment(index: int) -> void:
	_index = index
	_elapsed = 0.0
	_events.clear()
	_done.clear()
	_turns_fired = 0
	_from_sample = _monitor.sample_count()
	var segment: Dictionary = (_route["segments"] as Array)[index]
	var kind := String(segment["kind"])
	match kind:
		"cab":
			_pose_cab(segment, true)
		"walk":
			_record_event("mode", {"mode": "walk", "entered": _rig.set_mode(XrRig.Mode.WALK)})
		"table":
			var entered := _rig.set_mode(XrRig.Mode.TABLE)
			if entered:
				_rig.table_mode().set_denominator(_rig, float(segment.get("denominator", TableGesture.DEFAULT_DENOMINATOR)))
			_sweep_base = _rig.table_mode().yaw()
			_record_event("mode", {"mode": "table", "entered": entered, "denominator": _rig.table_mode().denominator()})
	segment_started.emit(index, kind)


## Puts the cab at the segment's start time and rate; `run` plays it, otherwise it stays paused (the warm-up).
func _pose_cab(segment: Dictionary, run: bool) -> void:
	if _playback != null and is_instance_valid(_playback):
		_playback.pause()
		_playback.set_rate(float(segment.get("rate", 1.0)))
		_playback.seek(float(segment.get("start_time_s", 0.0)))
	var entered := _rig.mode == XrRig.Mode.CAB or _rig.set_mode(XrRig.Mode.CAB)
	if not run:
		return
	if entered:
		_rig.recentre()
	if _playback != null and is_instance_valid(_playback):
		_playback.play()
	_record_event("mode", {"mode": "cab", "entered": entered, "time_s": _playback.time() if _playback != null else 0.0,
		"lead_station_m": _playback.lead_station() if _playback != null and _playback.is_bound() else 0.0})


## The segment's actions due by its time now, each once.
func _run_due(segment: Dictionary) -> void:
	match String(segment["kind"]):
		"walk":
			var teleports: Array = segment.get("teleports", [])
			for index in teleports.size():
				var key := "teleport%d" % index
				if not _done.has(key) and _elapsed >= float(teleports[index]["at_s"]) - END_EPSILON_S:
					_done[key] = true
					_teleport(teleports[index] as Dictionary)
			var turns: Dictionary = segment.get("snap_turns", {})
			if not turns.is_empty():
				var count := int(turns.get("count", 0))
				while _turns_fired < count and _elapsed >= float(turns["at_s"]) + float(turns.get("every_s", 0.0)) * _turns_fired \
						- END_EPSILON_S:
					if _turns_fired == 0:
						_turn_yaw_start = _rig.yaw()
					_rig.turn_about_head(deg_to_rad(float(turns.get("deg", XrComfort.SNAP_DEFAULT_DEG))))
					_turns_fired += 1
					if _turns_fired == count:
						_record_event("snap_turns", {"count": count, "deg": float(turns.get("deg", 0.0)),
							"yaw_change_deg": rad_to_deg(wrapf(_rig.yaw() - _turn_yaw_start, -PI, PI))})
		"table":
			if _rig.mode != XrRig.Mode.TABLE:
				return
			var sweep: Dictionary = segment.get("yaw_sweep", {})
			if not sweep.is_empty() and not _done.has("sweep"):
				var from := float(sweep["from_s"])
				var to := float(sweep["to_s"])
				if _elapsed >= from:
					var progress := clampf((_elapsed - from) / (to - from), 0.0, 1.0)
					_rig.table_mode().gesture().yaw = _sweep_base + deg_to_rad(float(sweep.get("deg", 0.0))) * progress
					_rig.table_mode().apply(_rig)
					if progress >= 1.0:
						_done["sweep"] = true
						_record_event("yaw_sweep", {"deg": rad_to_deg(_rig.table_mode().yaw() - _sweep_base)})
			var presets: Array = segment.get("presets", [])
			for index in presets.size():
				var key := "preset%d" % index
				if not _done.has(key) and _elapsed >= float(presets[index]["at_s"]) - END_EPSILON_S:
					_done[key] = true
					_rig.panel().ui().scale_chosen.emit(int(presets[index]["denominator"]))
					_record_event("preset", {"denominator": _rig.table_mode().denominator()})


## Teleports the head's floor point onto the ground `offset_m` beside the run's track at `station_m`, as the walk's teleport does.
func _teleport(teleport: Dictionary) -> void:
	var table := _rig.table()
	if table == null or table.row_count() < 2 or _rig.mode != XrRig.Mode.WALK:
		_record_event("teleport", {"station_m": float(teleport["station_m"]), "landed": false})
		return
	var station := float(teleport["station_m"])
	_walk_station = station
	var spot := beside_track(table, station, float(teleport.get("offset_m", XrWalkMode.SIDE_M)))
	var centre := table.position64_at(clampf(station, table.station_start(), table.station_end()))
	# The walk's ground probe, straight down onto the pointing collision; without a hit yet, the track's height.
	var top := Origin.local(spot[0], spot[1] + XrWalkMode.PROBE_UP_M, spot[2])
	var probe := _rig.cast(top, top + Vector3.DOWN * (XrWalkMode.PROBE_UP_M + XrWalkMode.PROBE_DOWN_M))
	var hit := not probe.is_empty()
	var target := PackedFloat64Array([spot[0], Origin.render_to_base(probe["position"])[1] if hit else centre[1], spot[2]])
	_rig.walk().teleport_to(_rig, target)
	var head := _rig.head_position64()
	var floor_point := PackedFloat64Array([head[0], _rig.anchor()[1], head[2]])
	_record_event("teleport", {
		"station_m": station,
		"offset_m": float(teleport.get("offset_m", XrWalkMode.SIDE_M)),
		"target": Array(target),
		"floor_point": Array(floor_point),
		"error_m": Origin.vector_of(Origin.diff64(floor_point, target)).length(),
		"ground": "hit" if hit else "track height",
		"distance_from_base_m": Vector2(target[0], target[2]).length(),
		"landed": true,
	})


func _record_event(kind: String, fields: Dictionary) -> void:
	var event := {"event": kind, "at_s": _elapsed}
	event.merge(fields)
	_events.append(event)


func _end_segment(segment: Dictionary) -> void:
	var report := {"from_sample": _from_sample, "to_sample": _monitor.sample_count()}
	report["segment"] = String(segment["kind"])
	report["index"] = _index
	report["duration_s"] = float(segment["duration_s"])
	report["played_s"] = _elapsed
	report["events"] = _events.duplicate(true)
	if String(segment["kind"]) == "cab" and _playback != null and is_instance_valid(_playback):
		report["end_time_s"] = _playback.time()
		report["end_lead_station_m"] = _playback.lead_station() if _playback.is_bound() else 0.0
		_playback.pause()
	_segments.append(report)
	if _index + 1 < (_route["segments"] as Array).size():
		_start_segment(_index + 1)
	else:
		_finish()


func _finish() -> void:
	_playing = false
	_index = -1
	var total := _monitor.stop(false)
	total["played_s"] = _total_s
	for index in _segments.size():
		var bounds: Dictionary = _segments[index]
		var report := _monitor.summary_range(int(bounds["from_sample"]), int(bounds["to_sample"]))
		for key: String in bounds:
			if key != "from_sample" and key != "to_sample":
				report[key] = bounds[key]
		_segments[index] = report
	var thresholds: Dictionary = _route.get("thresholds", {})
	var checks := check(total, thresholds)
	var passed := true
	for item in checks:
		passed = passed and bool(item["passed"])
	_log = {
		"format": LOG_FORMAT,
		"route": String(_route.get("name", "route")),
		"project": String(_route.get("project", "")),
		"warmup_s": float(_route.get("warmup_s", DEFAULT_WARMUP_S)),
		"segments": _segments.duplicate(true),
		"total": total,
		"thresholds": thresholds.duplicate(),
		"checks": checks,
		"passed": passed,
		"longest_frames": _monitor.longest(),
		"compilations": _monitor.compilations(),
		"refresh": _session.refresh_report(),
		"frame_cap": frame_cap(),
	}
	_log["path"] = _write(_log)
	finished.emit(_log.duplicate(true))


## How the app's frames are paced: the cap (`--max-fps`, 0 for none), the window's vsync mode and the physics rate.
static func frame_cap() -> Dictionary:
	var vsync := DisplayServer.window_get_vsync_mode() if DisplayServer.get_name() != "headless" else DisplayServer.VSYNC_DISABLED
	return {
		"max_fps": Engine.max_fps,
		"vsync": {DisplayServer.VSYNC_DISABLED: "disabled", DisplayServer.VSYNC_ENABLED: "enabled",
			DisplayServer.VSYNC_ADAPTIVE: "adaptive", DisplayServer.VSYNC_MAILBOX: "mailbox"}.get(vsync, str(vsync)),
		"physics_ticks_per_second": Engine.physics_ticks_per_second,
	}


## Writes `report` as JSON and returns its path, or "" when it cannot be written.
func _write(report: Dictionary) -> String:
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(_log_dir))
	var stamp := Time.get_datetime_string_from_system(false, true).replace("-", "").replace(":", "").replace(" ", "-")
	var route := String(report.get("route", "route")).validate_filename().replace(" ", "_")
	var path := _log_dir.path_join("%s-%s.json" % [route if not route.is_empty() else "route", stamp])
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		push_warning("XrRoute: could not write the route log (%s)" % error_string(FileAccess.get_open_error()))
		return ""
	file.store_string(JSON.stringify(report, "  ") + "\n")
	file.close()
	return ProjectSettings.globalize_path(path)


## `--xr-route <file>` (T-240): waits for `main` (the composition root, or the scene that replaces it on a reload) to show its project
## and for VR to be available, plays the route, prints the log's path, and quits when `quit_when_done` (under `--xr-mock`). A route
## that cannot be read or played quits with exit code 1 under the same rule; the reason is printed.
func run_cli(main: Node, path: String, quit_when_done: bool) -> void:
	_quit_when_done = quit_when_done
	var loaded := load_file(path)
	var errors: PackedStringArray = loaded["errors"]
	if not errors.is_empty():
		_fail("the route is not valid: %s" % "; ".join(errors))
		return
	var deadline := Time.get_ticks_msec() + int(READY_TIMEOUT_S * 1000.0)
	var scene := main
	while true:
		scene = _current_main(scene)
		if scene != null and bool(scene.call(&"is_scene_ready")):
			break
		if Backend.state() == Backend.State.FAILED or Time.get_ticks_msec() > deadline:
			_fail("the project was not shown within %.0f s" % READY_TIMEOUT_S)
			return
		await get_tree().process_frame
	var session: XrSession = scene.call(&"xr_session")
	deadline = Time.get_ticks_msec() + int(VR_TIMEOUT_S * 1000.0)
	while not session.available():
		if Time.get_ticks_msec() > deadline:
			_fail("VR was not available within %.0f s: %s" % [VR_TIMEOUT_S, session.unavailable_reason()])
			return
		await get_tree().process_frame
	setup(session, scene.call(&"playback"))
	print("XrRoute: playing '%s' (warm-up %.0f s)" % [String(loaded["route"].get("name", "")),
		float(loaded["route"].get("warmup_s", DEFAULT_WARMUP_S))])
	if not play(loaded["route"]):
		_fail("VR could not be entered")
		return
	var log: Dictionary = await finished
	print("XrRoute: log %s" % String(log.get("path", "")))
	for entry: Dictionary in (log.get("longest_frames", []) as Array).slice(0, LONGEST_PRINTED):
		print("XrRoute: long frame %s" % LongFrames.line(entry))
	print("XrRoute: %s" % ("every threshold met" if bool(log["passed"]) else "a threshold missed"))
	if _quit_when_done:
		Backend.shutdown()
		get_tree().quit(0)


## The main scene now: `main` while it is in the tree, else the current scene when it answers `is_scene_ready` (a reloaded one).
func _current_main(main: Node) -> Node:
	if main != null and is_instance_valid(main) and main.is_inside_tree():
		return main
	var current := get_tree().current_scene
	return current if current != null and current.has_method(&"is_scene_ready") else null


func _fail(reason: String) -> void:
	printerr("XrRoute: %s" % reason)
	if _quit_when_done:
		Backend.shutdown()
		get_tree().quit(1)

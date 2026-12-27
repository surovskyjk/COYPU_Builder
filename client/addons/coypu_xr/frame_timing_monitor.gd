class_name FrameTimingMonitor
extends Node
## The frame-timing monitor of VR (T-237, contract 5; ADR 0026 §5): it records the numbers the VR acceptance is measured by, one sample
## per frame, and writes their percentiles to a log at the end of a route.
##
## While running it records, per frame:
## - `gpu_ms` and `cpu_render_ms`: the viewport's measured render times (measuring is switched on for that viewport while it runs);
## - `cpu_main_ms`: the frame's process and physics time on the main thread: the time from the first node's `_process` to the last's,
##   and the same for each physics step since, measured by the monitor (first) and its probe (last). The engine's own process monitor
##   is not used: it is the largest frame of the last second and includes the drawing;
## - `frame_ms`: the wall time since the frame before;
## - `draw_calls` and `primitives`: the frame's totals over every viewport;
## - `video_mem_mb`: the video memory in use, in MiB;
## - `streaming_ms`: the main-thread time the streaming layers charged to [StreamingClock] in the frame (T-240).
##
## [method stop] returns, and writes to `user://xr_timing/<route>-<yyyymmdd-hhmmss>.json`, each series' p50, p90, p99 and max by
## nearest rank, the frame count, the frames over 22.2 ms (two refreshes at 90 Hz) and the frames over the budgets given to
## [method start], with the look's switches, the per-eye size, the refresh rate the interface reports and the build's version.
## [method live] gives the last second's p99s, for the wrist panel (T-238).
##
## T-240: a route's segments are summarised from the samples between two counts ([method sample_count], [method summary_range]), and
## [method stop] can leave the writing to the route, which writes one log with the segments and the whole.
##
## T-296: the ten longest frames are kept with what ran in each ([LongFrames], [method longest]); [method set_context] tells it where the
## route was.

const SERIES: Array[String] = [
	"gpu_ms", "cpu_render_ms", "cpu_main_ms", "frame_ms", "draw_calls", "primitives", "video_mem_mb", "streaming_ms",
]
const PERCENTILES: Array[int] = [50, 90, 99]
## Two refreshes at 90 Hz: a frame longer than this is a dropped frame on the headset.
const LONG_FRAME_MS := 22.2
## The app's own budget at 90 Hz (ADR 0026 §5): GPU, render thread and main thread, each at most 9.0 ms.
const DEFAULT_BUDGETS_MS := {"gpu_ms": 9.0, "cpu_render_ms": 9.0, "cpu_main_ms": 9.0}
const LIVE_WINDOW_USEC := 1000000
const LIVE_SERIES: Array[String] = ["gpu_ms", "cpu_render_ms", "cpu_main_ms", "frame_ms"]
const LOG_DIR := "user://xr_timing"
## The monitor processes first and its probe last, so the span between them is the frame's node processing.
const FIRST_PRIORITY := -1_000_000_000
const LAST_PRIORITY := 1_000_000_000

var _viewport: Viewport
var _running := false
var _route := ""
var _budgets := {}
var _samples: Array[Dictionary] = []
var _times: Array[int] = []
var _last_frame_usec := -1
var _started_unix := 0.0
## The look the route was recorded in, with its switches (the VR look's; none for the desktop looks).
var _look_switches := {}
var _log_dir := LOG_DIR
var _process_begin_usec := -1
var _process_usec := 0
var _physics_begin_usec := -1
var _physics_usec := 0
var _process_end_usec := -1
var _draw_begin_usec := -1
var _draw_end_usec := -1
var _long := LongFrames.new()
var _context := Callable()


func _init() -> void:
	process_priority = FIRST_PRIORITY
	process_physics_priority = FIRST_PRIORITY
	var probe := EndProbe.new()
	probe.name = "EndProbe"
	probe.monitor = self
	add_child(probe)


## The viewport whose render times are measured: the 3D view's [SubViewport], which draws the headset's eyes in VR.
func setup(viewport: Viewport) -> void:
	_viewport = viewport


## Test seam: where the log is written (a test's own folder). Empty restores [constant LOG_DIR].
func set_log_dir(path: String) -> void:
	_log_dir = LOG_DIR if path.is_empty() else path


## Starts a route: the samples so far are dropped. `budgets` maps a series to its limit in ms; the frames over any of them are counted.
func start(route_name: String, budgets: Dictionary = DEFAULT_BUDGETS_MS) -> void:
	_route = route_name
	_budgets = budgets.duplicate()
	_samples.clear()
	_times.clear()
	_last_frame_usec = -1
	_started_unix = Time.get_unix_time_from_system()
	var look := Session.view().look()
	_look_switches = {"name": String(look), "switches": ViewLook.vr_switches() if look == ViewState.VR else {}}
	_running = true
	_long.start()
	_watch_frames(true)
	_set_measuring(true)


func is_running() -> bool:
	return _running


## Stops the route, writes its log (unless `write` is false) and returns it. An empty route gives an empty log.
func stop(write: bool = true) -> Dictionary:
	if not _running:
		return {}
	_running = false
	_watch_frames(false)
	_set_measuring(false)
	var report := summary()
	if write:
		report["path"] = _write(report)
	return report


## Where a frame was, for the log of the longest: `context` returns a [Dictionary] of fields (`segment`, `segment_time_s`,
## `station_m`), and is called only for a frame that is kept.
func set_context(context: Callable) -> void:
	_context = context


## The longest frames of the route so far, the longest first ([LongFrames]).
func longest() -> Array[Dictionary]:
	return _long.report(_samples)


## The frames of the route in which a pipeline was compiled ([method LongFrames.compilations]).
func compilations() -> Array[Dictionary]:
	return _long.compilations()


## How many samples are recorded so far: a route marks its segments' bounds with it.
func sample_count() -> int:
	return _samples.size()


## Records one frame's sample (the seam the tests feed synthetic samples through). `at_usec` is its time, for [method live].
func record(sample: Dictionary, at_usec: int = -1) -> void:
	var full := {}
	for key in SERIES:
		full[key] = float(sample.get(key, 0.0))
	_samples.append(full)
	_times.append(Time.get_ticks_usec() if at_usec < 0 else at_usec)


## The report of the samples so far: every field of the log (contract 5).
func summary() -> Dictionary:
	return summary_range(0, _samples.size())


## The report of the samples from index `from` up to `to` (exclusive), in the format of [method summary]: a route's segment.
func summary_range(from: int, to: int) -> Dictionary:
	var first := clampi(from, 0, _samples.size())
	var samples := _samples.slice(first, clampi(to, first, _samples.size()))
	var series := {}
	for key in SERIES:
		series[key] = stats_of(_column(key, samples))
	var over_budget := 0
	var over_by_series := {}
	for key: String in _budgets:
		over_by_series[key] = 0
	for sample in samples:
		var over := false
		for key: String in _budgets:
			if float(sample.get(key, 0.0)) > float(_budgets[key]):
				over_by_series[key] += 1
				over = true
		if over:
			over_budget += 1
	var long_frames := 0
	for sample in samples:
		if float(sample["frame_ms"]) > LONG_FRAME_MS:
			long_frames += 1
	return {
		"route": _route,
		"started_unix": _started_unix,
		"frames": samples.size(),
		"frames_over_22_2_ms": long_frames,
		"frames_over_budget": over_budget,
		"frames_over_budget_by_series": over_by_series,
		"budgets_ms": _budgets.duplicate(),
		"series": series,
		"look": _look_switches.duplicate(),
		"eye_size": eye_size(),
		"refresh_hz": refresh_rate(),
		"interface": interface_name(),
		"version": build_version(),
	}


## The last second's p99 of the time series, for the panel.
func live() -> Dictionary:
	var newest := _times[_times.size() - 1] if not _times.is_empty() else 0
	var out := {}
	for key in LIVE_SERIES:
		var values := PackedFloat64Array()
		for index in _samples.size():
			if newest - _times[index] <= LIVE_WINDOW_USEC:
				values.append(float(_samples[index][key]))
		out[key] = nearest_rank(values, 99)
	return out


## `p50`, `p90`, `p99` and `max` of `values`, by nearest rank. Zeros for no values.
static func stats_of(values: PackedFloat64Array) -> Dictionary:
	var sorted := values.duplicate()
	sorted.sort()
	var out := {}
	for p in PERCENTILES:
		out["p%d" % p] = nearest_rank(sorted, p, true)
	out["max"] = sorted[sorted.size() - 1] if not sorted.is_empty() else 0.0
	return out


## The `p`th percentile of `values` by nearest rank: the value at rank ceil(p / 100 · n), counted from 1 in ascending order.
static func nearest_rank(values: PackedFloat64Array, p: int, presorted: bool = false) -> float:
	if values.is_empty():
		return 0.0
	var sorted := values
	if not presorted:
		sorted = values.duplicate()
		sorted.sort()
	# ceil(p · n / 100) in integers, so a rank that is a whole number is not pushed up by a rounding.
	@warning_ignore("integer_division")
	var rank := (p * sorted.size() + 99) / 100
	return sorted[clampi(rank, 1, sorted.size()) - 1]


## The per-eye render size the primary interface reports, `[w, h]`, or `[0, 0]` without one.
static func eye_size() -> Array:
	var interface := XRServer.primary_interface
	if interface == null or not interface.is_initialized():
		return [0, 0]
	var size := interface.get_render_target_size()
	return [int(size.x), int(size.y)]


## The refresh rate the primary interface reports, in Hz; 0 when it reports none.
static func refresh_rate() -> float:
	var interface := XRServer.primary_interface
	if interface != null and interface.has_method(&"get_display_refresh_rate"):
		return float(interface.call(&"get_display_refresh_rate"))
	return 0.0


static func interface_name() -> String:
	var interface := XRServer.primary_interface
	return String(interface.get_name()) if interface != null else ""


## The app's and the engine's versions.
static func build_version() -> Dictionary:
	return {
		"app": String(ProjectSettings.get_setting("application/config/version", "")),
		"engine": String(Engine.get_version_info().get("string", "")),
	}


func _process(_delta: float) -> void:
	var now := Time.get_ticks_usec()
	if _running:
		if _last_frame_usec >= 0:
			var frame_ms := float(now - _last_frame_usec) / 1000.0
			record(_measure(frame_ms), now)
			_long.end_frame(_samples.size() - 1, frame_ms, _spans(now), _context)
		_last_frame_usec = now
	_physics_usec = 0
	_process_begin_usec = Time.get_ticks_usec()


func _physics_process(_delta: float) -> void:
	_physics_begin_usec = Time.get_ticks_usec()


func _process_ended() -> void:
	if _process_begin_usec >= 0:
		_process_end_usec = Time.get_ticks_usec()
		_process_usec = _process_end_usec - _process_begin_usec


func _physics_ended() -> void:
	if _physics_begin_usec >= 0:
		_physics_usec += Time.get_ticks_usec() - _physics_begin_usec
		_physics_begin_usec = -1


func _on_pre_draw() -> void:
	_draw_begin_usec = Time.get_ticks_usec()


func _on_post_draw() -> void:
	_draw_end_usec = Time.get_ticks_usec()


func _on_reply(method: String, _envelope: IpcEnvelope) -> void:
	_long.add_reply(method)


## The spans ([constant LongFrames.SPANS]) of the frame that ends at `now`. A frame that drew nothing (headless) has its drawing's time
## in the rest.
func _spans(now: int) -> Dictionary:
	var drawn := _draw_begin_usec >= _process_end_usec and _draw_end_usec >= _draw_begin_usec
	var deferred := _draw_begin_usec - _process_end_usec if drawn else 0
	var draw := _draw_end_usec - _draw_begin_usec if drawn else 0
	var known := _process_usec + deferred + draw + _physics_usec
	return {
		"process_ms": float(_process_usec) / 1000.0,
		"deferred_ms": float(deferred) / 1000.0,
		"draw_ms": float(draw) / 1000.0,
		"physics_ms": float(_physics_usec) / 1000.0,
		"rest_ms": float(maxi(now - _last_frame_usec - known, 0)) / 1000.0,
	}


func _measure(frame_ms: float) -> Dictionary:
	var rid := _viewport.get_viewport_rid() if _viewport != null else RID()
	return {
		"gpu_ms": RenderingServer.viewport_get_measured_render_time_gpu(rid) if rid.is_valid() else 0.0,
		"cpu_render_ms": RenderingServer.viewport_get_measured_render_time_cpu(rid) if rid.is_valid() else 0.0,
		"cpu_main_ms": float(_process_usec + _physics_usec) / 1000.0,
		"frame_ms": frame_ms,
		"draw_calls": float(RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)),
		"primitives": float(RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME)),
		"video_mem_mb": float(RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED)) / 1048576.0,
		"streaming_ms": float(StreamingClock.last_frame_usec()) / 1000.0,
	}


func _set_measuring(on: bool) -> void:
	if _viewport != null:
		RenderingServer.viewport_set_measure_render_time(_viewport.get_viewport_rid(), on)


## Listens for the drawing's bounds and the backend's replies while a route runs.
func _watch_frames(on: bool) -> void:
	var wires: Array = [[RenderingServer.frame_pre_draw, _on_pre_draw], [RenderingServer.frame_post_draw, _on_post_draw],
		[Backend.reply_received, _on_reply]]
	for wire: Array in wires:
		var source: Signal = wire[0]
		var target: Callable = wire[1]
		if on and not source.is_connected(target):
			source.connect(target)
		elif not on and source.is_connected(target):
			source.disconnect(target)


func _column(key: String, samples: Array[Dictionary]) -> PackedFloat64Array:
	var values := PackedFloat64Array()
	for sample in samples:
		values.append(float(sample[key]))
	return values


## Writes `report` as JSON and returns its path, or "" when it cannot be written.
func _write(report: Dictionary) -> String:
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(_log_dir))
	var stamp := Time.get_datetime_string_from_system(false, true).replace("-", "").replace(":", "").replace(" ", "-")
	var route := _route.validate_filename().replace(" ", "_")
	if route.is_empty():
		route = "route"
	var path := _log_dir.path_join("%s-%s.json" % [route, stamp])
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		push_warning("FrameTimingMonitor: could not write the timing log (%s)" % error_string(FileAccess.get_open_error()))
		return ""
	file.store_string(JSON.stringify(report, "  ") + "\n")
	file.close()
	return path


## The last node to process and to step physics in a frame: it closes the monitor's spans.
class EndProbe extends Node:
	var monitor: FrameTimingMonitor


	func _init() -> void:
		process_priority = FrameTimingMonitor.LAST_PRIORITY
		process_physics_priority = FrameTimingMonitor.LAST_PRIORITY


	func _process(_delta: float) -> void:
		monitor._process_ended()


	func _physics_process(_delta: float) -> void:
		monitor._physics_ended()

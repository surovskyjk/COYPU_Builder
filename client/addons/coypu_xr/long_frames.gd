class_name LongFrames
extends RefCounted
## The longest frames of a VR route, each with what ran in it (T-296, F445). A percentile hides one frame of 150 ms among nineteen
## thousand, and a maximum gives its size but not its cause.
##
## A frame runs from one start of the node processing to the next, and its wall time is split into spans that add up to it:
## - `process_ms`: from the first node's `_process` to the last's;
## - `deferred_ms`: from there to the start of the drawing: the deferred calls, and what the replies' callers do when they resume;
## - `draw_ms`: the drawing on the main thread, the wait for the graphics card and the window's present included;
## - `physics_ms`: the physics steps' node processing;
## - `rest_ms`: the remainder: the frame cap's wait, the operating system's messages and the engine's own upkeep.
##
## The counters ([constant COUNTERS]) are read once a frame and kept as differences: pipelines compiled, nodes, resources (meshes,
## materials, textures) and memory added. [StreamingClock]'s counts say which tiles and track chunks were attached, and `replies` which
## backend replies were handled. A frame's details are put together only when it is among the [constant KEEP] longest so far, so the log
## can stay on.
##
## Every frame in which a pipeline was compiled is listed too ([method compilations]), however short it was: a warm-up that misses one
## shows here even on a PC whose graphics driver still has it.

const KEEP := 10
## The spans of a frame, in the order they pass.
const SPANS: Array[String] = ["process_ms", "deferred_ms", "draw_ms", "physics_ms", "rest_ms"]
const COUNTERS: Array[String] = [
	"pipelines_canvas", "pipelines_mesh", "pipelines_surface", "pipelines_draw", "pipelines_specialization", "nodes", "resources",
	"buffer_mb", "texture_mb",
]
## The graphics card's times are read this many frames after the frame they measure.
const RENDER_LAG_FRAMES := 3
## How many compiling frames are listed.
const MAX_COMPILATIONS := 100

var _kept: Array[Dictionary] = []
var _compilations: Array[Dictionary] = []
var _counters := PackedFloat64Array()
var _counts := {}
var _replies: Array[String] = []


## Forgets the frames kept, and takes the counters as they are now as the first frame's start.
func start() -> void:
	_kept.clear()
	_compilations.clear()
	_replies.clear()
	_counters = read_counters()
	_counts = StreamingClock.counts().duplicate()


## A backend reply handled in the current frame.
func add_reply(method: String) -> void:
	_replies.append(method)


## Ends the current frame: `sample` is its index in the monitor's samples and `spans` its spans. `context` is asked for the frame's
## segment and station only when the frame is kept.
func end_frame(sample: int, frame_ms: float, spans: Dictionary, context: Callable = Callable()) -> void:
	var counters := read_counters()
	var compiled := compiled_between(_counters, counters)
	if not compiled.is_empty() and _compilations.size() < MAX_COMPILATIONS:
		compiled["frame_ms"] = frame_ms
		if context.is_valid():
			compiled.merge(context.call() as Dictionary)
		_compilations.append(compiled)
	if wants(frame_ms):
		var entry := {"sample": sample, "frame_ms": frame_ms, "at_unix": Time.get_unix_time_from_system()}
		entry.merge(spans)
		var before := _counters
		for index in COUNTERS.size():
			entry[COUNTERS[index]] = counters[index] - (before[index] if index < before.size() else 0.0)
		entry["attached"] = added(_counts, StreamingClock.counts())
		entry["replies"] = _replies.duplicate()
		if context.is_valid():
			entry.merge(context.call() as Dictionary)
		keep(entry)
	_counters = counters
	if _counts != StreamingClock.counts():
		_counts = StreamingClock.counts().duplicate()
	_replies.clear()


## Whether a frame of `frame_ms` is among the longest so far. Of two equal frames the earlier is kept.
func wants(frame_ms: float) -> bool:
	return _kept.size() < KEEP or frame_ms > float(_kept[_kept.size() - 1]["frame_ms"])


## Puts `entry` at its place, the longest first, and drops the shortest beyond [constant KEEP].
func keep(entry: Dictionary) -> void:
	if not wants(float(entry["frame_ms"])):
		return
	var at := _kept.size()
	while at > 0 and float(entry["frame_ms"]) > float(_kept[at - 1]["frame_ms"]):
		at -= 1
	_kept.insert(at, entry)
	if _kept.size() > KEEP:
		_kept.resize(KEEP)


## The longest frames, the longest first. Each takes its main-thread, render and graphics times from `samples`: the last two as the
## largest read in the frame and the [constant RENDER_LAG_FRAMES] after it, since they arrive late.
func report(samples: Array[Dictionary]) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for entry in _kept:
		var full := entry.duplicate(true)
		var index := int(entry["sample"])
		if index >= 0 and index < samples.size():
			full["cpu_main_ms"] = float(samples[index]["cpu_main_ms"])
			full["streaming_ms"] = float(samples[index]["streaming_ms"])
			for key: String in ["gpu_ms", "cpu_render_ms"]:
				var largest := 0.0
				for at in range(index, mini(index + RENDER_LAG_FRAMES + 1, samples.size())):
					largest = maxf(largest, float(samples[at][key]))
				full[key] = largest
		out.append(full)
	return out


## The frames that compiled a pipeline, in their order: how many of each kind, the frame's length and where it was.
func compilations() -> Array[Dictionary]:
	return _compilations.duplicate(true)


## The pipelines compiled between two readings of the counters, by kind, without the kinds that compiled none.
static func compiled_between(before: PackedFloat64Array, after: PackedFloat64Array) -> Dictionary:
	var out := {}
	for index in mini(before.size(), after.size()):
		if COUNTERS[index].begins_with("pipelines_") and after[index] > before[index]:
			out[COUNTERS[index]] = int(after[index] - before[index])
	return out


## What was counted between `before` and `after`, by kind, without the kinds that did not change.
static func added(before: Dictionary, after: Dictionary) -> Dictionary:
	var out := {}
	for kind: Variant in after:
		var amount := int(after[kind]) - int(before.get(kind, 0))
		if amount != 0:
			out[String(kind)] = amount
	return out


## One line for the console: the frame's length, where it was, its largest span and what is known to have run in it.
static func line(entry: Dictionary) -> String:
	var largest := SPANS[0]
	for span in SPANS:
		if float(entry.get(span, 0.0)) > float(entry.get(largest, 0.0)):
			largest = span
	var parts := PackedStringArray()
	for key in COUNTERS:
		if key.begins_with("pipelines_") and float(entry.get(key, 0.0)) > 0.0:
			parts.append("%s %d" % [key, int(entry[key])])
	for kind: String in entry.get("attached", {}):
		parts.append("%s %d" % [kind, int(entry["attached"][kind])])
	for method: String in entry.get("replies", []):
		parts.append(method)
	return "%.1f ms in '%s' at %.1f s, station %.0f m: %s %.1f ms, main %.1f, render %.1f, gpu %.1f; %s" % [
		float(entry["frame_ms"]), String(entry.get("segment", "")), float(entry.get("segment_time_s", 0.0)),
		float(entry.get("station_m", 0.0)), largest.trim_suffix("_ms"), float(entry.get(largest, 0.0)),
		float(entry.get("cpu_main_ms", 0.0)), float(entry.get("cpu_render_ms", 0.0)), float(entry.get("gpu_ms", 0.0)),
		", ".join(parts) if not parts.is_empty() else "nothing attached, compiled or answered"]


## The counters now, in the order of [constant COUNTERS].
static func read_counters() -> PackedFloat64Array:
	return PackedFloat64Array([
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_CANVAS),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_MESH),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_SURFACE),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_DRAW),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_SPECIALIZATION),
		Performance.get_monitor(Performance.OBJECT_NODE_COUNT),
		Performance.get_monitor(Performance.OBJECT_RESOURCE_COUNT),
		float(RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_BUFFER_MEM_USED)) / 1048576.0,
		float(RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED)) / 1048576.0,
	])

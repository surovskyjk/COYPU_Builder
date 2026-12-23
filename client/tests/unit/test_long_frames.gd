extends GdUnitTestSuite
## The log of a route's longest frames (T-296, F445): the ten longest are kept, longest first, whatever their order; a frame's counters
## are what changed in it; the graphics times are taken from the frames after it; and the console line names what ran.

const _SPANS := {"process_ms": 2.0, "deferred_ms": 1.0, "draw_ms": 30.0, "physics_ms": 0.5, "rest_ms": 4.0}


func _sample(gpu_ms: float, render_ms: float) -> Dictionary:
	return {"gpu_ms": gpu_ms, "cpu_render_ms": render_ms, "cpu_main_ms": 2.0, "streaming_ms": 0.5}


func test_the_ten_longest_frames_are_kept_the_longest_first() -> void:
	var frames := LongFrames.new()
	frames.start()
	var times := []
	for index in 100:
		times.append(8.0 + float((index * 37) % 100) * 0.1)
	for index in times.size():
		frames.end_frame(index, times[index], _SPANS)
	var expected := times.duplicate()
	expected.sort()
	expected.reverse()
	var kept := frames.report([] as Array[Dictionary])
	assert_int(kept.size()).is_equal(LongFrames.KEEP)
	for index in kept.size():
		assert_float(kept[index]["frame_ms"]).is_equal_approx(expected[index], 1e-9)
		assert_float(times[int(kept[index]["sample"])]).is_equal_approx(expected[index], 1e-9)


func test_of_two_equal_frames_the_earlier_is_kept() -> void:
	var frames := LongFrames.new()
	frames.start()
	for index in LongFrames.KEEP + 5:
		frames.end_frame(index, 11.0, _SPANS)
	var kept := frames.report([] as Array[Dictionary])
	assert_array(kept.map(func(entry: Dictionary) -> int: return entry["sample"])).is_equal(range(LongFrames.KEEP))


func test_the_context_is_asked_only_for_a_kept_frame() -> void:
	var frames := LongFrames.new()
	var asked := [0]
	var context := func() -> Dictionary:
		asked[0] += 1
		return {"segment": "cab", "station_m": 1234.0}
	frames.start()
	for index in LongFrames.KEEP:
		frames.end_frame(index, 20.0, _SPANS, context)
	frames.end_frame(LongFrames.KEEP, 11.0, _SPANS, context)
	assert_int(asked[0]).is_equal(LongFrames.KEEP)
	frames.end_frame(LongFrames.KEEP + 1, 90.0, _SPANS, context)
	var kept := frames.report([] as Array[Dictionary])
	assert_int(asked[0]).is_equal(LongFrames.KEEP + 1)
	assert_str(kept[0]["segment"]).is_equal("cab")
	assert_float(kept[0]["station_m"]).is_equal(1234.0)


## What was attached, answered and added between two frames is the later frame's, and is not counted twice.
func test_a_frame_holds_what_changed_in_it() -> void:
	var frames := LongFrames.new()
	frames.start()
	frames.end_frame(0, 11.0, _SPANS)
	StreamingClock.count(&"terrain_tile", 2)
	frames.add_reply("terrain.tile")
	var nodes: Array[Node] = []
	for index in 7:
		nodes.append(Node.new())
		add_child(nodes[index])
	frames.end_frame(1, 50.0, _SPANS)
	frames.end_frame(2, 40.0, _SPANS)
	var kept := frames.report([] as Array[Dictionary])
	for node in nodes:
		node.free()
	assert_dict(kept[0]["attached"]).is_equal({"terrain_tile": 2})
	assert_array(kept[0]["replies"]).is_equal(["terrain.tile"])
	assert_float(kept[0]["nodes"]).is_equal(7.0)
	assert_dict(kept[1]["attached"]).is_empty()
	assert_array(kept[1]["replies"]).is_empty()
	assert_float(kept[1]["nodes"]).is_equal(0.0)


## The card's times of a frame arrive with the frames after it, so the largest of the next few is the frame's.
func test_the_graphics_times_come_from_the_frames_after() -> void:
	var frames := LongFrames.new()
	frames.start()
	frames.end_frame(1, 60.0, _SPANS)
	var samples: Array[Dictionary] = [_sample(99.0, 99.0), _sample(4.0, 1.0), _sample(4.5, 1.0), _sample(42.0, 8.0), _sample(5.0, 1.0),
		_sample(88.0, 88.0)]
	var kept := frames.report(samples)
	assert_float(kept[0]["gpu_ms"]).is_equal(42.0)
	assert_float(kept[0]["cpu_render_ms"]).is_equal(8.0)
	assert_float(kept[0]["cpu_main_ms"]).is_equal(2.0)


## Only the pipeline counters count as a compilation, and only when they rise.
func test_a_compilation_is_a_rise_of_a_pipeline_counter() -> void:
	var before := PackedFloat64Array()
	before.resize(LongFrames.COUNTERS.size())
	var after := before.duplicate()
	assert_dict(LongFrames.compiled_between(before, after)).is_empty()
	after[LongFrames.COUNTERS.find("nodes")] = 12.0
	after[LongFrames.COUNTERS.find("buffer_mb")] = 3.0
	assert_dict(LongFrames.compiled_between(before, after)).is_empty()
	after[LongFrames.COUNTERS.find("pipelines_draw")] = 2.0
	assert_dict(LongFrames.compiled_between(before, after)).is_equal({"pipelines_draw": 2})
	assert_int(LongFrames.read_counters().size()).is_equal(LongFrames.COUNTERS.size())


func test_the_line_names_the_largest_span_and_what_ran() -> void:
	var entry := {"frame_ms": 37.5, "segment": "cab", "segment_time_s": 12.0, "station_m": 14400.0, "pipelines_surface": 3.0,
		"attached": {"track_chunk": 1}, "replies": ["terrain.tile"]}
	entry.merge(_SPANS)
	var line := LongFrames.line(entry)
	assert_str(line).contains("37.5 ms in 'cab' at 12.0 s, station 14400 m: draw 30.0 ms")
	assert_str(line).contains("pipelines_surface 3, track_chunk 1, terrain.tile")
	entry = {"frame_ms": 37.5, "rest_ms": 30.0}
	assert_str(LongFrames.line(entry)).contains("rest 30.0 ms")
	assert_str(LongFrames.line(entry)).contains("nothing attached, compiled or answered")

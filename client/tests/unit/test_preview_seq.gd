extends GdUnitTestSuite
## The preview sequence of a connection (T-199 item 6): one source, [method Backend.next_preview_seq], that every preview sender takes its
## number from. The backend coalesces each preview method by the newest `seq` it has seen on the connection, so the previews of two tools
## must carry numbers that rise across both, whichever tool sent last. No backend is involved: the requests are recorded and answered here.

var _sent: Array[Dictionary] = []


func before_test() -> void:
	_sent.clear()


func _record(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "seq": int(params.get("seq", -1))})
	await get_tree().process_frame
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {"seq": int(params.get("seq", -1)), "superseded": false}
	envelope.blobs = {}
	envelope.error = {}
	return envelope


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _ignore(_seq: int, _envelope: IpcEnvelope) -> void:
	pass


func _loop(method: String) -> PlacementPreviewLoop:
	var loop := PlacementPreviewLoop.new(Callable(self, "_record"), method, Callable(self, "_ignore"))
	loop.begin()
	return loop


func _seqs() -> Array[int]:
	var seqs: Array[int] = []
	for entry: Dictionary in _sent:
		seqs.append(int(entry["seq"]))
	return seqs


## The number is at least the monotonic clock's microseconds and rises by at least one on every call.
func test_the_next_preview_seq_rises_above_the_previous_one_and_the_clock() -> void:
	var clock := Time.get_ticks_usec()
	var first := Backend.next_preview_seq()
	assert_int(first).is_greater_equal(clock)
	assert_int(Backend.next_preview_seq()).is_greater(first)


## A number far above the clock is followed by the one above it, so a session never sends a number the backend saw already.
func test_the_next_preview_seq_follows_a_number_far_ahead_of_the_clock() -> void:
	var saved: Variant = Backend.get("_preview_seq")
	var ahead := Time.get_ticks_usec() + 1_000_000_000
	Backend.set("_preview_seq", ahead)
	assert_int(Backend.next_preview_seq()).is_equal(ahead + 1)
	Backend.set("_preview_seq", saved)


## Two tools on one connection send numbers that rise across both, whichever sent last (T-199 item 6). The mutant "each tool keeps its own
## counter" sends the second tool's numbers from its own count, far below the clock-based numbers of the first, and fails here.
func test_two_tools_previews_on_one_connection_carry_strictly_increasing_seqs() -> void:
	var first := _loop("object.preview")
	var second := _loop("generator.preview")
	first.set_params({"pointer": 1})
	first.pump()
	await _settle()
	second.set_params({"pointer": 2})
	second.pump()
	await _settle()
	first.set_params({"pointer": 3})
	first.pump()
	await _settle()
	second.set_params({"pointer": 4})
	second.pump()
	await _settle()
	first.stop()
	second.stop()
	var seqs := _seqs()
	assert_int(seqs.size()).is_equal(4)
	for index in range(1, seqs.size()):
		assert_int(seqs[index]).append_failure_message("seq %d does not rise above %d: %s" % [index, seqs[index - 1], str(seqs)]) \
			.is_greater(seqs[index - 1])

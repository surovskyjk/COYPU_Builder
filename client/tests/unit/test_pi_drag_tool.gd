extends GdUnitTestSuite
## The preview loop of a PI drag (T-174, ADR 0013 §6, acceptance criterion 6). A fake backend answers each request after 50 ms and
## records what it was sent. The pointer moves every 5 ms. The loop never has more than one preview in flight, the last pointer
## position is the one previewed, and a stale reply is never drawn.

var _calls: Array = []
var _latency_sec := 0.05
var _superseded_for := -1
var _refuse := false
var _edit_reply: Dictionary = {}
var _drawn: Array = []


## gdUnit4 runs every test of a file on one instance: the state of the test before is cleared here.
func before_test() -> void:
	_calls.clear()
	_drawn.clear()
	_latency_sec = 0.05
	_superseded_for = -1
	_refuse = false
	_edit_reply = {}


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


## The fake backend: a coroutine, as `Backend.request` is.
func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().create_timer(_latency_sec).timeout
	if method == "design.edit":
		return _reply(_edit_reply) if not _refuse else _error("the curves at PI 1 and PI 2 overlap")
	var seq := int(params.get("seq", 0))
	if seq == _superseded_for:
		return _reply({"seq": seq, "superseded": true})
	var position := PackedVector3Array([Vector3(0, 0, 0), Vector3(float(seq), 0, 0)])
	return _reply({"seq": seq, "feasible": true, "issues": [], "length_m": 100.0 + seq, "delta_m": 0.0}, {"position": position})


func _record(seq: int, envelope: IpcEnvelope) -> void:
	_drawn.append(seq)


func _tool() -> PiDragTool:
	return PiDragTool.new(Callable(self, "_fake"), Callable(self, "_record"))


func _frames(count: int) -> void:
	for i in count:
		await get_tree().process_frame


func _previews() -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "design.preview")


func _edits() -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "design.edit")


func test_begin_and_a_moved_pointer_send_one_preview_with_its_edit_and_sequence() -> void:
	var tool := _tool()
	tool.begin("design-1", 2, 100.0, 200.0, true)
	tool.set_pointer(Vector2(3.0, -4.0), Vector2.ZERO)
	var sent_after := Time.get_ticks_usec()
	tool.pump()
	assert_int(_previews().size()).is_equal(1)
	var params: Dictionary = _previews()[0]["params"]
	assert_int(int(params["seq"])).is_greater_equal(sent_after)
	assert_str(String(params["edit"]["kind"])).is_equal("move_pi")
	assert_int(int(params["edit"]["index"])).is_equal(2)
	assert_float(float(params["edit"]["e"])).is_equal_approx(103.0, 1e-9)
	assert_float(float(params["edit"]["n"])).is_equal_approx(196.0, 1e-9)
	await _frames(12)


func test_pump_sends_nothing_while_the_pointer_has_not_moved() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 0.0, 0.0, true)
	tool.pump()
	tool.pump()
	assert_int(_calls.size()).is_equal(0)


func test_at_most_one_preview_is_in_flight_and_the_last_pointer_position_is_previewed() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 0.0, 0.0, true)
	for step in 40:
		tool.set_pointer(Vector2(float(step), 0.5 * float(step)), Vector2.ZERO)
		tool.pump()
		await get_tree().create_timer(0.005).timeout
	await get_tree().create_timer(0.3).timeout
	tool.pump()
	await get_tree().create_timer(0.3).timeout
	assert_int(tool.max_in_flight()).append_failure_message("more than one preview in flight").is_equal(1)
	var previews := _previews()
	assert_bool(previews.size() < 40).append_failure_message("every pointer move was sent").is_true()
	var last_sent: Dictionary = previews[previews.size() - 1]["params"]
	assert_float(float(last_sent["edit"]["e"])).is_equal_approx(39.0, 1e-9)
	assert_float(float(last_sent["edit"]["n"])).is_equal_approx(19.5, 1e-9)


## T-174 round 2: the replies counter counts every reply the loop receives, a stale one included, so previews in flight = sent - replies.
func test_replies_received_counts_every_reply_including_stale_ones() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 0.0, 0.0, true)
	tool.set_pointer(Vector2(5.0, 2.0), Vector2.ZERO)
	tool.pump()
	assert_int(tool.replies_received()).is_equal(0)
	tool.receive_reply(1, _reply({"seq": 1, "feasible": true, "issues": []}))
	tool.receive_reply(0, _reply({"seq": 0, "feasible": true, "issues": []}))
	assert_int(tool.replies_received()).is_equal(2)


func test_drawn_replies_have_increasing_sequence_numbers() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 0.0, 0.0, true)
	for step in 12:
		tool.set_pointer(Vector2(float(step), 0.0), Vector2.ZERO)
		tool.pump()
		await get_tree().create_timer(0.02).timeout
	await get_tree().create_timer(0.4).timeout
	assert_bool(_drawn.size() > 0).is_true()
	for i in range(1, _drawn.size()):
		assert_bool(int(_drawn[i]) > int(_drawn[i - 1])).append_failure_message("a reply was drawn out of order").is_true()


func test_a_stale_reply_is_not_drawn() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 0.0, 0.0, true)
	tool.receive_reply(5, _reply({"seq": 5, "feasible": true, "issues": []}))
	tool.receive_reply(3, _reply({"seq": 3, "feasible": true, "issues": []}))
	assert_array(_drawn).is_equal([5])


func test_a_superseded_reply_is_ignored() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 0.0, 0.0, true)
	tool.receive_reply(1, _reply({"seq": 1, "superseded": true}))
	assert_array(_drawn).is_empty()


func test_a_refused_preview_is_drawn_for_its_card_and_its_ghost_colour() -> void:
	var refused := _reply({"seq": 2, "feasible": false, "issues": [{"element": "PI", "index": 1, "severity": "error", "sentence": "x"}]})
	var seen: Array = []
	var tool := PiDragTool.new(Callable(self, "_fake"), func(seq: int, envelope: IpcEnvelope) -> void: seen.append(envelope.result))
	tool.begin("design-1", 1, 0.0, 0.0, true)
	tool.receive_reply(2, refused)
	assert_int(seen.size()).is_equal(1)
	assert_bool(bool(seen[0]["feasible"])).is_false()


func test_release_sends_one_edit_at_the_newest_target_with_keep_chainage() -> void:
	_edit_reply = {"design_id": "design-1", "revision": 7, "status": "modified"}
	var tool := _tool()
	tool.begin("design-1", 3, 10.0, 10.0, false)
	tool.set_pointer(Vector2(1.0, 2.0), Vector2.ZERO)
	tool.set_pointer(Vector2(5.0, -6.0), Vector2.ZERO)
	var reply := await tool.release()
	assert_str(reply.type).is_equal("res")
	assert_int(_edits().size()).is_equal(1)
	var params: Dictionary = _edits()[0]["params"]
	assert_float(float(params["edit"]["e"])).is_equal_approx(15.0, 1e-9)
	assert_float(float(params["edit"]["n"])).is_equal_approx(4.0, 1e-9)
	assert_bool(bool(params["keep_chainage"])).is_false()
	assert_bool(tool.is_active()).is_false()


func test_release_without_motion_sends_nothing() -> void:
	var tool := _tool()
	tool.begin("design-1", 3, 10.0, 10.0, true)
	var reply: IpcEnvelope = await tool.release()
	assert_object(reply).is_null()
	assert_int(_calls.size()).is_equal(0)


func test_a_refused_release_returns_its_error_and_the_drag_has_ended() -> void:
	_refuse = true
	var tool := _tool()
	tool.begin("design-1", 2, 0.0, 0.0, true)
	tool.set_pointer(Vector2(4.0, 0.0), Vector2.ZERO)
	var reply: IpcEnvelope = await tool.release()
	assert_str(reply.type).is_equal("err")
	assert_str(String(reply.error["message"])).is_equal("the curves at PI 1 and PI 2 overlap")
	assert_bool(tool.is_active()).is_false()
	_refuse = false


func test_cancel_sends_no_edit_and_drops_the_reply_in_flight() -> void:
	var tool := _tool()
	tool.begin("design-1", 1, 0.0, 0.0, true)
	tool.set_pointer(Vector2(2.0, 0.0), Vector2.ZERO)
	tool.pump()
	tool.cancel()
	await get_tree().create_timer(0.2).timeout
	assert_int(_edits().size()).is_equal(0)
	assert_array(_drawn).is_empty()
	assert_bool(tool.is_active()).is_false()


func test_a_reply_after_release_is_not_drawn() -> void:
	_edit_reply = {"design_id": "design-1", "revision": 8, "status": "modified"}
	var tool := _tool()
	tool.begin("design-1", 1, 0.0, 0.0, true)
	tool.set_pointer(Vector2(2.0, 0.0), Vector2.ZERO)
	tool.pump()
	await tool.release()
	await get_tree().create_timer(0.2).timeout
	assert_array(_drawn).is_empty()


func test_constrain_projects_the_motion_on_the_tangent_and_keeps_it_without_one() -> void:
	assert_vector(PiDragTool.constrain(Vector2(3.0, 4.0), Vector2(1.0, 0.0))).is_equal_approx(Vector2(3.0, 0.0), Vector2(1e-9, 1e-9))
	assert_vector(PiDragTool.constrain(Vector2(3.0, 4.0), Vector2(0.0, 2.0))).is_equal_approx(Vector2(0.0, 4.0), Vector2(1e-9, 1e-9))
	assert_vector(PiDragTool.constrain(Vector2(3.0, 4.0), Vector2.ZERO)).is_equal(Vector2(3.0, 4.0))


## T-174 round 3: a design coordinate is a Křovák value near a million metres, which a 32-bit Vector2 rounds to 6.25 cm. The preview and
## the commit carry the PI's start in 64 bits plus the pointer's motion, so a 40 m drag moves the PI by 40 m and not by 40 m and a rounding.
func test_a_drag_keeps_the_pi_coordinates_in_64_bits() -> void:
	_edit_reply = {"design_id": "design-1", "revision": 9, "status": "modified"}
	var start_e := -733082.4882
	var start_n := -1024721.526
	var tool := _tool()
	tool.begin("design-1", 1, start_e, start_n, true)
	tool.set_pointer(Vector2(40.0, -2.5), Vector2.ZERO)
	tool.pump()
	var preview: Dictionary = _previews()[0]["params"]["edit"]
	assert_float(float(preview["e"]) - start_e).append_failure_message("the preview's E lost its 64 bits").is_equal_approx(40.0, 1e-6)
	assert_float(float(preview["n"]) - start_n).append_failure_message("the preview's N lost its 64 bits").is_equal_approx(-2.5, 1e-6)
	await tool.release()
	var commit: Dictionary = _edits()[0]["params"]["edit"]
	assert_float(float(commit["e"]) - start_e).append_failure_message("the commit's E lost its 64 bits").is_equal_approx(40.0, 1e-6)
	assert_float(float(commit["n"]) - start_n).append_failure_message("the commit's N lost its 64 bits").is_equal_approx(-2.5, 1e-6)

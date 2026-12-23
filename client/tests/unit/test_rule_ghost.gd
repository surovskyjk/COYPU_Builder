extends GdUnitTestSuite
## The ghost of a rule generator (T-198, contract item 3; acceptance criterion 1's loop, mutant 1). A fake backend answers each request
## after 50 ms. The inputs go out as `generator.preview`, at most one in flight, the newest winning; the slots' mesh keys and rows are
## drawn as T-193's ghost draws them, unchanged; a refusal hides the ghost and keeps its error; nothing is committed. The pointer is
## snapped to a track through `object.preview`.

const SHA := "c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1"

var _calls: Array = []
var _latency_sec := 0.05
var _refuse := false
var _not_placed: Array = []


func before_test() -> void:
	_calls.clear()
	_latency_sec = 0.05
	_refuse = false
	_not_placed = []


static func _params(s_to: float) -> Dictionary:
	return {"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": SHA,
		"inputs": {"tracks": [{"design": "rail-1", "s_from": 100.0, "s_to": s_to}], "side": 1}}, "parameters": {"mast_offset": 3.0}}


## Two masts and a wire for a range; each row carries the range's end, so a test can tell the replies apart.
static func _rows(s_to: float) -> PackedFloat32Array:
	return PackedFloat32Array([
		0.8, 0.0, 0.6, 100.0, 0.0, 1.0, 0.0, 1.5, -0.6, 0.0, 0.8, -s_to,
		0.8, 0.0, 0.6, s_to, 0.0, 1.0, 0.0, 1.5, -0.6, 0.0, 0.8, -100.0,
		1.0, 0.0, 0.0, 100.0, 0.0, 1.0, 0.0, 7.0, 0.0, 0.0, 1.0, -s_to,
	])


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().create_timer(_latency_sec).timeout
	var envelope := IpcEnvelope.new()
	envelope.error = {}
	if method == "object.preview":
		envelope.type = "res"
		envelope.result = {"seq": int(params["seq"]), "track_id": "rail-1", "s": float((params["pointer"] as Dictionary)["e"]), "y": 0.5}
		return envelope
	if _refuse:
		envelope.type = "err"
		envelope.error = {"code": "bad_params", "key": "rule.range_too_short", "message": "short", "args": {"length": 10.0, "limit": 40.0}}
		return envelope
	var s_to := float(params["spec"]["inputs"]["tracks"][0]["s_to"])
	envelope.type = "res"
	envelope.result = {"seq": int(params["seq"]), "slots": ["mast@rail-1:0", "mast@rail-1:1", "wire@rail-1:0:1"],
		"groups": [{"mesh_key": "mast_key", "first": 0, "count": 2}, {"mesh_key": "wire_key", "first": 2, "count": 1}],
		"not_placed": _not_placed.duplicate(true), "s_to": s_to}
	envelope.blobs = {"transforms": _rows(s_to)}
	return envelope


func _ghost() -> RuleGhost:
	var ghost: RuleGhost = auto_free(RuleGhost.new(Callable(self, "_fake")))
	add_child(ghost)
	ghost.begin()
	return ghost


func _previews() -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "generator.preview")


func _wait(seconds: float) -> void:
	await get_tree().create_timer(seconds).timeout


## Mutant 1 (two previews in flight): twenty edits in quick succession keep one preview in flight, and the newest is drawn last.
func test_one_preview_is_in_flight_and_the_newest_inputs_win() -> void:
	var ghost := _ghost()
	for step in 20:
		ghost.set_spec(_params(200.0 + float(step)))
		await get_tree().process_frame
	await _wait(0.4)
	assert_int(ghost.rule_loop().max_in_flight()).is_equal(1)
	assert_int(_previews().size()).is_less(20)
	assert_float(float(ghost.reply()["s_to"])).is_equal(219.0)
	var last: Dictionary = _previews()[-1]["params"]
	assert_float(float(last["spec"]["inputs"]["tracks"][0]["s_to"])).is_equal(219.0)
	# The sequence numbers rise.
	var seqs: Array = _previews().map(func(call: Dictionary) -> int: return int(call["params"]["seq"]))
	for index in range(1, seqs.size()):
		assert_int(int(seqs[index])).is_greater(int(seqs[index - 1]))


func test_the_slots_are_drawn_from_the_replys_rows_unchanged() -> void:
	var ghost := _ghost()
	ghost.set_spec(_params(500.0))
	await _wait(0.2)
	var rows := _rows(500.0)
	assert_array(Array(ghost.ghost().buffer("mast_key"))).is_equal(Array(rows.slice(0, 24)))
	assert_array(Array(ghost.ghost().buffer("wire_key"))).is_equal(Array(rows.slice(24, 36)))
	assert_int(ghost.ghost().instance_count()).is_equal(3)
	assert_bool(ghost.ghost().visible).is_true()
	assert_bool(ghost.ghost().is_warning()).is_false()
	assert_int(ghost.updates()).is_equal(1)
	# The params sent are the dialog's, with a sequence number.
	var sent: Dictionary = _previews()[0]["params"].duplicate(true)
	sent.erase("seq")
	assert_dict(sent).is_equal(_params(500.0))


## T-280: the rows are base-relative, so after a shift of the render origin the ghost stands at its place less the origin.
func test_the_ghost_follows_the_render_origin() -> void:
	var ghost := _ghost()
	ghost.set_spec(_params(500.0))
	await _wait(0.2)
	Origin.shift_to(400.0, 0.0, -200.0)
	var moved := ghost.ghost().global_position
	Origin.shift_to(0.0, 0.0, 0.0)
	assert_vector(moved).is_equal_approx(Vector3(-400.0, 0.0, 200.0), Vector3.ONE * 1e-3)
	assert_vector(ghost.ghost().global_position).is_equal_approx(Vector3.ZERO, Vector3.ONE * 1e-3)


func test_nothing_is_committed_while_the_ghost_previews() -> void:
	var ghost := _ghost()
	for s_to: float in [300.0, 400.0, 500.0]:
		ghost.set_spec(_params(s_to))
		await _wait(0.1)
	await _wait(0.1)
	var methods: Array = _calls.map(func(call: Dictionary) -> String: return call["method"])
	assert_array(methods).not_contains(["generator.create", "generator.set", "object.place"])
	assert_int(methods.size()).is_equal(3)


func test_a_refusal_hides_the_ghost_and_keeps_its_error() -> void:
	var ghost := _ghost()
	ghost.set_spec(_params(500.0))
	await _wait(0.2)
	assert_bool(ghost.ghost().visible).is_true()
	_refuse = true
	var refusals: Array = []
	ghost.refused.connect(func(error: Dictionary) -> void: refusals.append(error))
	ghost.set_spec(_params(510.0))
	await _wait(0.2)
	assert_bool(ghost.ghost().visible).is_false()
	assert_str(String(ghost.error()["key"])).is_equal("rule.range_too_short")
	assert_int(refusals.size()).is_equal(1)
	assert_dict(ghost.reply()).is_empty()
	_refuse = false
	ghost.set_spec(_params(520.0))
	await _wait(0.2)
	assert_dict(ghost.error()).is_empty()
	assert_bool(ghost.ghost().visible).is_true()


func test_a_place_the_rule_could_not_fill_marks_the_ghost() -> void:
	_not_placed = [{"slot": "barrier@rail-1+road-1:before", "key": "rule.station_range", "message": "off", "args": {"station": 5.0}}]
	var ghost := _ghost()
	ghost.set_spec(_params(500.0))
	await _wait(0.2)
	assert_bool(ghost.ghost().is_warning()).is_true()
	assert_array(ghost.not_placed()).is_equal(_not_placed)


func test_the_pointer_is_snapped_to_a_track_through_object_preview() -> void:
	var ghost := _ghost()
	var snaps: Array = []
	ghost.snapped.connect(func(reply: Dictionary) -> void: snaps.append(reply))
	ghost.set_pointer(1234.5, -200.0, 180.0, "catenary_mast_assembly")
	await _wait(0.2)
	var call: Dictionary = _calls[0]
	assert_str(String(call["method"])).is_equal("object.preview")
	assert_str(String(call["params"]["ref"])).is_equal("catenary_mast_assembly")
	assert_bool(bool(call["params"]["snap"]["track"])).is_true()
	assert_dict(call["params"]["pointer"]).is_equal({"e": 1234.5, "n": -200.0, "h": 180.0})
	assert_str(String(ghost.snap()["track_id"])).is_equal("rail-1")
	assert_float(float(ghost.snap()["s"])).is_equal(1234.5)
	assert_int(snaps.size()).is_equal(1)


func test_end_drops_the_reply_in_flight_and_hides_the_ghost() -> void:
	var ghost := _ghost()
	ghost.set_spec(_params(500.0))
	await _wait(0.2)
	ghost.set_spec(_params(600.0))
	ghost.end()
	await _wait(0.2)
	assert_bool(ghost.ghost().visible).is_false()
	assert_int(ghost.updates()).is_equal(1)
	assert_bool(ghost.is_active()).is_false()

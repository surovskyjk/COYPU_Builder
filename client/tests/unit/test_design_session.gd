extends GdUnitTestSuite
## The client's state of an alignment design (T-174): the `design.get` reply is kept as the backend gave it, a failed read leaves the
## state as it was, and the accessors read the values without computing any.

var _fail := false


## gdUnit4 runs every test of a file on one instance: the state of the test before is cleared here.
func before_test() -> void:
	_fail = false


func _design_get(revision: int) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = {
		"design_id": "d1",
		"revision": revision,
		"status": "existing",
		"keep_chainage_default": true,
		"name": "Kralupy design",
		"mode": "heavy_rail",
		"base_mm": 1500.0,
		"pis": [
			{"e": -500.0, "n": 0.0, "radius": null, "entry": null, "exit": null, "locks": []},
			{"e": 0.0, "n": 0.0, "radius": 400.0, "entry": {"kind": "clothoid", "length": 60.0}, "exit": {"kind": "none", "length": 0.0}, "locks": []},
			{"e": 500.0, "n": 300.0, "radius": null, "entry": null, "exit": null, "locks": []},
		],
		"vpis": [],
		"cant": [{"pi_index": 1, "cant_mm": 80.0, "ramp_in": null, "ramp_out": {"length": 30.0, "shape": "linear"}}],
		"pi_info": [
			{"index": 0, "station_m": 0.0, "deflection_rad": 0.0, "t1_m": 0.0, "t2_m": 0.0, "ts_m": 0.0, "sc_m": 0.0, "cs_m": 0.0, "st_m": 0.0},
			{"index": 1, "station_m": 510.0, "deflection_rad": 0.4, "t1_m": 60.0, "t2_m": 60.0, "ts_m": 450.0, "sc_m": 510.0, "cs_m": 690.0, "st_m": 750.0},
		],
		"vpi_info": [],
		"issues": [],
	}
	envelope.blobs = {"pi_position": PackedVector3Array([Vector3(-500, 1, 0), Vector3(0, 2, 0), Vector3(500, 3, -300)])}
	return envelope


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	if _fail:
		var failure := IpcEnvelope.new()
		failure.type = "err"
		failure.error = {"code": "E_NOT_FOUND", "message": "unknown design"}
		return failure
	return _design_get(7)


func test_apply_keeps_the_backend_reply_as_it_gave_it() -> void:
	var session := DesignSession.new("d1")
	session.apply(_design_get(7))
	assert_int(session.revision).is_equal(7)
	assert_str(session.design_name).is_equal("Kralupy design")
	assert_int(session.pi_count()).is_equal(3)
	assert_float(float(session.pi(1)["radius"])).is_equal(400.0)
	assert_str(String(session.pi(1)["entry"]["kind"])).is_equal("clothoid")
	assert_float(session.world_position(2).z).is_equal(-300.0)
	assert_vector(session.plan_position(2)).is_equal(Vector2(500.0, 300.0))


func test_the_derived_values_and_the_cant_are_read_from_the_reply() -> void:
	var session := DesignSession.new("d1")
	session.apply(_design_get(7))
	assert_float(float(session.pi_detail(1)["deflection_rad"])).is_equal(0.4)
	assert_float(float(session.pi_detail(1)["st_m"])).is_equal(750.0)
	assert_float(float(session.cant_of(1)["cant_mm"])).is_equal(80.0)
	assert_bool(session.cant_of(0).is_empty()).is_true()


func test_the_end_pis_are_the_first_and_the_last() -> void:
	var session := DesignSession.new("d1")
	session.apply(_design_get(7))
	assert_bool(session.is_end_pi(0)).is_true()
	assert_bool(session.is_end_pi(2)).is_true()
	assert_bool(session.is_end_pi(1)).is_false()


func test_an_out_of_range_index_reads_as_empty() -> void:
	var session := DesignSession.new("d1")
	session.apply(_design_get(7))
	assert_bool(session.pi(9).is_empty()).is_true()
	assert_vector(session.world_position(9)).is_equal(Vector3.ZERO)


func test_refresh_reads_design_get_through_the_request_and_keeps_the_reply() -> void:
	var session := DesignSession.new("d1")
	var ok: bool = await session.refresh(Callable(self, "_request"))
	assert_bool(ok).is_true()
	assert_int(session.revision).is_equal(7)


func test_a_failed_refresh_leaves_the_state_as_it_was() -> void:
	var session := DesignSession.new("d1")
	session.apply(_design_get(4))
	_fail = true
	var ok: bool = await session.refresh(Callable(self, "_request"))
	_fail = false
	assert_bool(ok).is_false()
	assert_int(session.revision).is_equal(4)
	assert_int(session.pi_count()).is_equal(3)


## T-174 round 3: the coordinates sent back to the backend are read in 64 bits, and a tangent's direction is the difference of two
## 64-bit values before it is narrowed.
func test_the_plan_coordinates_are_read_in_64_bits() -> void:
	var envelope := _design_get(1)
	envelope.result["pis"][1]["e"] = -733082.4882
	envelope.result["pis"][1]["n"] = -1024721.526
	envelope.result["pis"][2]["e"] = -733042.4882
	envelope.result["pis"][2]["n"] = -1024721.026
	var session := DesignSession.new("d1")
	session.apply(envelope)
	assert_float(session.plan_e(1) + 733082.0).is_equal_approx(-0.4882, 1e-9)
	assert_float(session.plan_n(1) + 1024721.0).is_equal_approx(-0.526, 1e-9)
	assert_vector(session.plan_offset(1, 2)).is_equal_approx(Vector2(40.0, 0.5), Vector2(1e-6, 1e-6))


## T-174 acceptance criterion 7: the addon computes no geometry. No trigonometry appears in its scripts; `rad_to_deg` is allowed, as
## it only shows the backend's deflection in degrees.
func test_the_addon_has_no_trigonometry() -> void:
	var pattern := RegEx.create_from_string("\\b(sin|cos|tan|asin|acos|atan|atan2|sinh|cosh|tanh)\\s*\\(")
	var folder := "res://addons/coypu_alignment"
	var hits := PackedStringArray()
	var scripts := 0
	for file in DirAccess.get_files_at(folder):
		if not file.ends_with(".gd"):
			continue
		scripts += 1
		var lines := FileAccess.get_file_as_string(folder.path_join(file)).split("\n")
		for number in lines.size():
			if pattern.search(lines[number]) != null:
				hits.append("%s:%d: %s" % [file, number + 1, lines[number].strip_edges()])
	assert_int(scripts).append_failure_message("the addon's scripts were not found").is_greater(5)
	assert_array(Array(hits)).append_failure_message("trigonometry in the addon: %s" % ", ".join(hits)).is_empty()

extends GdUnitTestSuite
## The Line speed field of an alignment design in the Inspector (T-190, architect decision 1): read with `design.get`, empty for none,
## in km/h; a typed speed is one `design.set_line_speed`, an emptied field clears it, a speed out of the backend's bounds is refused
## beside the field with the stored value put back, and a design object of another kind shows no field. The requests go through
## [method Session.set_design_request_override].

const _DESIGN_ID := "d-1"

var _requests: Array[Dictionary] = []
var _speed: Variant = null
var _kind := "alignment_design"


func before_test() -> void:
	_requests.clear()
	_speed = null
	_kind = "alignment_design"
	Session.set_design_request_override(_seam)


func after_test() -> void:
	Session.set_design_request_override(Callable())


func _seam(method: String, params: Dictionary) -> IpcEnvelope:
	_requests.append({"method": method, "params": params})
	match method:
		"entity.get":
			return ChecksFakes.envelope("res", {"id": _DESIGN_ID, "kind": _kind, "status": "new", "stage_id": null, "props": {}})
		"entity.props_schema":
			return ChecksFakes.envelope("res", {"kind": _kind, "sets": []})
		"stage.list":
			return ChecksFakes.envelope("res", {"stages": []})
		"design.get":
			return ChecksFakes.envelope("res", {"design_id": _DESIGN_ID, "revision": 3, "line_speed_kmh": _speed})
		"design.set_line_speed":
			_speed = params["line_speed_kmh"]
			return ChecksFakes.envelope("res", {"design_id": _DESIGN_ID, "revision": 4, "line_speed_kmh": _speed})
	return ChecksFakes.envelope("err", {}, {"code": "E_TEST", "message": "no reply scripted"})


func _sections() -> DesignSections:
	var sections := DesignSections.new()
	add_child(sections)
	auto_free(sections)
	await sections.show_object(_DESIGN_ID)
	return sections


func _sent(method: String) -> Array:
	return _requests.filter(func(request: Dictionary) -> bool: return request["method"] == method).map(
		func(request: Dictionary) -> Dictionary: return request["params"])


func test_the_field_shows_the_stored_speed_and_empty_for_none() -> void:
	_speed = 120.0
	var sections := await _sections()
	assert_bool(sections.shows_line_speed()).is_true()
	assert_str(sections.line_speed_field().text).is_equal("120")
	_speed = null
	await sections.reload()
	assert_str(sections.line_speed_field().text).is_empty()
	assert_str(sections.line_speed_field().placeholder_text).is_equal("None")


func test_a_typed_speed_is_one_command_and_an_emptied_field_clears_it() -> void:
	var sections := await _sections()
	var field := sections.line_speed_field()
	field.text = "150"
	field.text_changed.emit("150")
	field.text_submitted.emit("150")
	await get_tree().process_frame
	await get_tree().process_frame
	assert_array(_sent("design.set_line_speed")).is_equal([{"design_id": _DESIGN_ID, "line_speed_kmh": 150.0}])
	field.text_submitted.emit("150")
	await get_tree().process_frame
	assert_int(_sent("design.set_line_speed").size()).is_equal(1)
	field.text = ""
	field.text_changed.emit("")
	field.text_submitted.emit("")
	await get_tree().process_frame
	await get_tree().process_frame
	assert_dict(_sent("design.set_line_speed")[-1]).is_equal({"design_id": _DESIGN_ID, "line_speed_kmh": null})
	assert_object(_speed).is_null()


func test_a_speed_out_of_bounds_is_refused_beside_the_field() -> void:
	_speed = 80.0
	var sections := await _sections()
	var field := sections.line_speed_field()
	for typed: String in ["0", "400.5", "fast"]:
		field.text = typed
		field.text_changed.emit(typed)
		field.text_submitted.emit(typed)
		await get_tree().process_frame
		assert_bool(sections.line_speed_error().visible).append_failure_message(typed).is_true()
		assert_str(field.text).is_equal("80")
	assert_array(_sent("design.set_line_speed")).is_empty()


func test_another_kind_of_design_object_shows_no_line_speed() -> void:
	_kind = "structure"
	var sections := await _sections()
	assert_bool(sections.shows_line_speed()).is_false()
	assert_array(_sent("design.get")).is_empty()

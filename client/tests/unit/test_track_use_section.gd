extends GdUnitTestSuite
## T-285: the Track category and the Stations of a rail design in the Inspector. Both go to the backend together as one
## `design.set_track_use`; a text that is no list of ranges is refused beside the field with the stored one put back, a refusal of the
## backend too, and a road design shows neither. The requests go through [method Session.set_design_request_override].

const _DESIGN_ID := "d-1"

var _requests: Array[Dictionary] = []
var _mode := "heavy_rail"
var _category: Variant = null
var _ranges: Array = []
var _refusal := {}


func before_test() -> void:
	_requests.clear()
	_mode = "heavy_rail"
	_category = null
	_ranges = []
	_refusal = {}
	Fmt.set_decimal_separator("")
	Session.set_design_request_override(_seam)


func after_test() -> void:
	Session.set_design_request_override(Callable())


func _seam(method: String, params: Dictionary) -> IpcEnvelope:
	match method:
		"entity.get":
			return ChecksFakes.envelope("res", {"id": _DESIGN_ID, "kind": "alignment_design", "status": "new", "stage_id": null, "props": {}})
		"entity.props_schema":
			return ChecksFakes.envelope("res", {"kind": "alignment_design", "sets": []})
		"stage.list":
			return ChecksFakes.envelope("res", {"stages": []})
		"design.get":
			return ChecksFakes.envelope("res", {"design_id": _DESIGN_ID, "mode": _mode, "category": _category, "station_ranges": _ranges})
		"design.set_track_use":
			_requests.append(params)
			if not _refusal.is_empty():
				return ChecksFakes.envelope("err", {}, _refusal)
			_category = params["category"]
			_ranges = params["station_ranges"]
			return ChecksFakes.envelope("res", {"design_id": _DESIGN_ID, "revision": 4, "category": _category, "station_ranges": _ranges})
	return ChecksFakes.envelope("err", {}, {"code": "E_TEST", "message": "no reply scripted"})


func _section() -> TrackUseSection:
	var sections := DesignSections.new()
	add_child(sections)
	auto_free(sections)
	await sections.show_object(_DESIGN_ID)
	return sections.track_use()


func _type(section: TrackUseSection, text: String) -> void:
	section.stations_field().text = text
	section.stations_field().text_submitted.emit(text)
	await get_tree().process_frame


func test_the_section_shows_the_stored_values() -> void:
	_category = "siding"
	_ranges = [[1200.0, 1850.5], [2400.0, 2600.0]]
	var section := await _section()
	assert_bool(section.visible).is_true()
	assert_str(section.category_picker().get_item_text(section.category_picker().selected)).is_equal("Siding")
	assert_str(section.stations_field().text).is_equal("1.200-1.851; 2.400-2.600")


func test_a_chosen_category_and_typed_ranges_are_one_command_each_with_both_values() -> void:
	var section := await _section()
	section.category_picker().select(1)
	section.category_picker().item_selected.emit(1)
	await get_tree().process_frame
	await _type(section, "100 – 200 m; 0,300-km 0.4005")
	assert_array(_requests).is_equal([
		{"design_id": _DESIGN_ID, "category": "main", "station_ranges": []},
		{"design_id": _DESIGN_ID, "category": "main", "station_ranges": [[100.0, 200.0], [300.0, 400.5]]},
	])
	await _type(section, section.stations_field().text)
	assert_int(_requests.size()).is_equal(2)
	await _type(section, "")
	assert_dict(_requests[-1]).is_equal({"design_id": _DESIGN_ID, "category": "main", "station_ranges": []})


func test_an_edit_of_one_range_keeps_the_exact_stations_of_the_others() -> void:
	_ranges = [[1200.25, 1850.5], [2400.0, 2600.0]]
	var section := await _section()
	await _type(section, "1.200-1.851; 2.400-2 700 m")
	assert_array(_requests).is_equal([
		{"design_id": _DESIGN_ID, "category": null, "station_ranges": [[1200.25, 1850.5], [2400.0, 2700.0]]},
	])


func test_a_text_that_is_no_list_of_ranges_is_refused_beside_the_field() -> void:
	_ranges = [[10.0, 20.0]]
	var section := await _section()
	for typed: String in ["200-100", "abc", "100", "1-2-3", "100-"]:
		await _type(section, typed)
		assert_bool(section.error_label().visible).append_failure_message(typed).is_true()
		assert_str(section.stations_field().text).is_equal("0.010-0.020")
	assert_array(_requests).is_empty()


func test_a_refusal_of_the_backend_puts_the_stored_values_back() -> void:
	_category = "main"
	_refusal = {"code": "E_BAD_PARAMS", "message": "a station range runs upwards", "key": "", "args": {}}
	var section := await _section()
	await _type(section, "0-9999")
	assert_str(section.stations_field().text).is_empty()
	assert_str(section.error_label().text).is_equal("a station range runs upwards")
	assert_int(section.category_picker().selected).is_equal(1)


func test_a_road_design_shows_no_track_use() -> void:
	_mode = "road_service"
	var section := await _section()
	assert_bool(section.visible).is_false()

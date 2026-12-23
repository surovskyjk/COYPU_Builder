extends GdUnitTestSuite
## T-305: one parser reads every form of a station, and the field that uses it shows kilometres and keeps the exact value.


func after_test() -> void:
	Fmt.set_decimal_separator(".")


func test_every_form_of_a_station_names_the_same_place() -> void:
	for text: String in ["13.306", "13,306", "km 13.306", "KM 13,306", "13.306 km", "13 306 m", "13306", "13306 m", "13306.0", " 13\u00a0306 ", "13\u202f306 m"]:
		assert_float(Fmt.parse_station(text)).append_failure_message(text).is_equal_approx(13306.0, 1e-6)


func test_a_bare_number_is_kilometres_with_decimals_and_metres_without_or_from_four_digits() -> void:
	assert_float(Fmt.parse_station("0.5")).is_equal_approx(500.0, 1e-9)
	assert_float(Fmt.parse_station("500")).is_equal(500.0)
	assert_float(Fmt.parse_station("500.25 m")).is_equal(500.25)
	assert_float(Fmt.parse_station("12000.25")).is_equal(12000.25)
	assert_float(Fmt.parse_station("-0.250")).is_equal_approx(-250.0, 1e-9)
	assert_float(Fmt.parse_station("-1250.5")).is_equal(-1250.5)
	assert_float(Fmt.parse_station("km 13")).is_equal_approx(13000.0, 1e-9)
	assert_float(Fmt.parse_station("13.306123 km")).is_equal_approx(13306.123, 1e-9)


func test_what_is_no_station_is_refused() -> void:
	for text: String in ["", "km", "m", "abc", "13.306.5", "1-2", "13 mm", "13.3 ft", "nan", "inf"]:
		assert_bool(is_nan(Fmt.parse_station(text))).append_failure_message(text).is_true()


func test_what_the_app_shows_reads_back() -> void:
	for separator: String in [".", ","]:
		Fmt.set_decimal_separator(separator)
		for station: float in [0.0, 5.0, 999.0, 13306.0, 1250500.0, -40.0]:
			assert_float(Fmt.parse_station(Fmt.station(station))).is_equal_approx(station, 1e-6)


func _field() -> StationField:
	var field: StationField = auto_free(StationField.new())
	add_child(field)
	return field


func _type(field: LineEdit, text: String) -> void:
	field.text = text
	field.text_changed.emit(text)


func test_the_field_shows_kilometres_and_never_rounds_its_value() -> void:
	var field := _field()
	field.set_value(13306.4567890123)
	assert_str(field.text).is_equal("km 13.306")
	assert_float(field.value()).is_equal(13306.4567890123)
	field.focus_exited.emit()
	assert_float(field.value()).is_equal(13306.4567890123)
	assert_str(field._get_tooltip(Vector2.ZERO)).contains("13306.457 m").contains("km 13.306")


func test_the_field_takes_every_form_and_gives_metres() -> void:
	var field := _field()
	field.minimum = 12000.0
	field.maximum = 14000.0
	var edits: Array[float] = []
	field.value_edited.connect(func(value: float) -> void: edits.append(value))
	for text: String in ["13.306", "13 306 m", "13306"]:
		_type(field, text)
		assert_bool(field.is_valid()).is_true()
		field.text_submitted.emit(text)
		assert_str(field.text).is_equal("km 13.306")
	assert_array(edits).has_size(3)
	for value: float in edits:
		assert_float(value).is_equal_approx(13306.0, 1e-6)
	_type(field, "15.000")
	assert_bool(field.is_valid()).is_false()
	assert_bool(field.is_number()).is_true()
	_type(field, "soon")
	assert_bool(field.is_number()).is_false()
	assert_float(field.value()).is_equal_approx(13306.0, 1e-6)


func test_the_shown_text_of_the_owners_value_means_that_value() -> void:
	var field := _field()
	field.maximum = 18184.9717
	field.set_value(18184.9717)
	assert_str(field.text).is_equal("km 18.185")
	_type(field, "km 18.18")
	_type(field, "km 18.185")
	assert_bool(field.is_valid()).is_true()
	assert_float(field.value()).is_equal(18184.9717)
	_type(field, "18185")
	assert_bool(field.is_valid()).is_false()


func test_the_arrows_step_a_metre() -> void:
	var field := _field()
	field.set_value(13306.0)
	var key := InputEventKey.new()
	key.pressed = true
	key.keycode = KEY_UP
	field.gui_input.emit(key)
	assert_float(field.value()).is_equal_approx(13307.0, 1e-6)
	assert_str(field.text).is_equal("km 13.307")

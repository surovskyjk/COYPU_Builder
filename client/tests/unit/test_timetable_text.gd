extends GdUnitTestSuite
## The times of the timetable's tables as they are typed (T-311 B, criterion 3), and the texts the dialogs read.


func test_the_ways_to_write_half_past_six() -> void:
	for text: String in ["630", "6:30", "6.30", "0630", "06:30", "6,30", " 6:30 ", "6:30:00"]:
		assert_float(ClockText.parse(text)).override_failure_message(text).is_equal(23400.0)
	assert_float(ClockText.parse("6")).is_equal(21600.0)
	assert_float(ClockText.parse("0")).is_equal(0.0)
	assert_float(ClockText.parse("6:30:20")).is_equal(23420.0)
	assert_float(ClockText.parse("2510")).is_equal(90600.0)  # ten past one of the next night
	assert_float(ClockText.parse("30:00")).is_equal(108000.0)


func test_what_is_no_time() -> void:
	for text: String in ["", "6:60", "660", "30:01", "31", "6:3", "abc", "6:30:60", "-5", "+5", "12345", "6:30 x", "1:2:3:4", "|", "6::30"]:
		assert_bool(is_nan(ClockText.parse(text))).override_failure_message(text).is_true()
	assert_bool(ClockText.is_passed("|") and ClockText.is_passed("-") and ClockText.is_passed("–")).is_true()
	assert_bool(ClockText.is_passed("6")).is_false()


func test_a_time_as_it_is_shown_reads_back() -> void:
	for seconds: float in [0.0, 60.0, 21600.0, 23420.0, 90600.0, 108000.0]:
		assert_float(ClockText.parse(ClockText.text(seconds))).is_equal(seconds)
	assert_str(ClockText.text(23400.0)).is_equal("6:30")
	assert_str(ClockText.text(23405.0)).is_equal("6:30:05")
	assert_str(ClockText.text(90600.0)).is_equal("25:10")


func test_a_shift_and_a_running_time() -> void:
	assert_float(ClockText.parse_shift("+5")).is_equal(300.0)
	assert_float(ClockText.parse_shift("-12")).is_equal(-720.0)
	assert_float(ClockText.parse_shift("+30s")).is_equal(30.0)
	assert_float(ClockText.parse_shift("-1:30")).is_equal(-5400.0)
	for text: String in ["5", "+", "-", "+x", "--5", "+5 x"]:
		assert_bool(ClockText.is_shift(text)).override_failure_message(text).is_false()
	for text: String in ["1:30", "1.5", "1,5"]:
		assert_float(ClockText.parse_minutes(text)).override_failure_message(text).is_equal(90.0)
	assert_float(ClockText.parse_minutes("2")).is_equal(120.0)
	assert_bool(is_nan(ClockText.parse_minutes("-2")) and is_nan(ClockText.parse_minutes("1:75")) and is_nan(ClockText.parse_minutes("x"))).is_true()
	assert_str(ClockText.minutes_text(90.0)).is_equal("1:30")
	assert_str(ClockText.minutes_text(120.0)).is_equal("2")


func test_the_stops_of_a_new_line_from_a_pasted_list() -> void:
	var stops := TimetableLineDialog.parse_stops("Main Station\t9\nMarket Square\t2\t20\n\nHospital; 1:30\n")
	assert_int(stops.size()).is_equal(3)
	assert_str(stops[1]["name"]).is_equal("Market Square")
	assert_float(stops[0]["run_s"]).is_equal(0.0)
	assert_float(stops[1]["run_s"]).is_equal(120.0)
	assert_float(stops[1]["dwell_s"]).is_equal(20.0)
	assert_float(stops[2]["run_s"]).is_equal(90.0)
	assert_array(TimetableLineDialog.parse_stops("One")).is_empty()
	assert_array(TimetableLineDialog.parse_stops("One\nTwo; x")).is_empty()
	# The way back runs each leg the other way.
	var back := TimetableLineDialog.turned(stops)
	assert_str(back[0]["name"]).is_equal("Hospital")
	assert_float(back[1]["run_s"]).is_equal(90.0)
	assert_float(back[2]["run_s"]).is_equal(120.0)
	assert_str(LineSheet.letters(0) + LineSheet.letters(25) + LineSheet.letters(26) + LineSheet.letters(701)).is_equal("AZAAZZ")

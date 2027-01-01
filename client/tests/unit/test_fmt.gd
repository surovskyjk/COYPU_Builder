extends GdUnitTestSuite
## T-168 Part A: each of Fmt's six formatters gives the English text the client showed before the move, and a test
## locale with a comma as the decimal separator changes the separator in every one of them and nothing else.


func after_test() -> void:
	Fmt.set_decimal_separator("")
	TranslationServer.set_locale("en")


func test_number_keeps_the_fixed_decimals_of_the_old_format() -> void:
	assert_str(Fmt.number(2.5, 2)).is_equal("2.50")
	assert_str(Fmt.number(-0.4, 1)).is_equal("-0.4")
	for nought: Array in [[-0.0, 1, "0.0"], [-0.04, 1, "0.0"], [-0.4, 0, "0"], [-0.0, -1, "0"], [-0.05, 2, "-0.05"], [-10.0, 0, "-10"]]:
		assert_str(Fmt.number(nought[0], nought[1])).append_failure_message(str(nought)).is_equal(nought[2])
	assert_str(Fmt.station(-1.0e-9)).is_equal("km 0.000")
	assert_str(Fmt.number(1234.5, 1)).is_equal("1234.5")
	assert_str(Fmt.number(7.0, 0)).is_equal("7")


func test_number_without_decimals_drops_a_point_zero() -> void:
	assert_str(Fmt.number(250.0, -1)).is_equal("250")
	assert_str(Fmt.number(0.5, -1)).is_equal("0.5")
	assert_str(Fmt.number(60.0, -1)).is_equal("60")


func test_a_machine_number_keeps_the_point_in_every_locale() -> void:
	Fmt.set_decimal_separator(",")
	assert_str(Fmt.number(2.5, 1, true)).is_equal("2.5")


func test_length_m_is_a_number_with_the_metre_unit() -> void:
	assert_str(Fmt.length_m(17.36)).is_equal("17.36 m")
	assert_str(Fmt.length_m(2.5, 1)).is_equal("2.5 m")
	assert_str(Fmt.length_m(12.5, 3)).is_equal("12.500 m")


func test_a_signed_length_uses_the_true_minus_sign() -> void:
	assert_str(ProfilePanel.signed_length_text(17.36)).is_equal("+17.36 m")
	assert_str(ProfilePanel.signed_length_text(-0.4)).is_equal("−0.40 m")


func test_a_station_is_km_with_three_decimals() -> void:
	assert_str(Fmt.station(13450.0)).is_equal("km 13.450")
	assert_str(Fmt.station(0.0)).is_equal("km 0.000")


func test_speed_is_km_per_hour_from_metres_per_second() -> void:
	assert_str(Fmt.speed_kmh(20.0)).is_equal("72.0 km/h")
	assert_str(Fmt.speed_kmh(-3.0)).is_equal("0.0 km/h")


func test_a_playback_time_is_m_ss_tenths_below_an_hour() -> void:
	assert_str(Fmt.duration(0.0)).is_equal("0:00.0")
	assert_str(Fmt.duration(75.25)).is_equal("1:15.3")
	assert_str(Fmt.duration(-5.0)).is_equal("0:00.0")


func test_a_playback_time_is_h_mm_ss_from_an_hour_up() -> void:
	assert_str(Fmt.duration(3725.0)).is_equal("1:02:05")
	assert_str(Fmt.duration(36000.0)).is_equal("10:00:00")


func test_a_whole_duration_is_m_ss_rounded_down_for_an_axis() -> void:
	assert_str(Fmt.duration(59.9, true)).is_equal("0:59")
	assert_str(Fmt.duration(3600.0, true)).is_equal("1:00:00")
	assert_str(Fmt.duration(-1.0, true)).is_equal("0:00")


func test_a_count_is_plain_unless_it_is_grouped() -> void:
	assert_str(Fmt.count(12)).is_equal("12")
	assert_str(Fmt.count(1200)).is_equal("1200")
	assert_str(Fmt.count(2140, true)).is_equal("2 140")
	assert_str(Fmt.count(1234567, true)).is_equal("1 234 567")
	assert_str(Fmt.count(-1000, true)).is_equal("-1 000")


func test_a_dwell_and_a_rate_keep_the_old_text() -> void:
	assert_str(TimelineBar.dwell_text(30.0)).is_equal("30 s")
	assert_str(TimelineBar.dwell_text(2.5)).is_equal("2.5 s")
	assert_str(TimelineBar.rate_text(0.25)).is_equal("0.25×")
	assert_str(TimelineBar.rate_text(1.0)).is_equal("1×")
	assert_str(TimelineBar.rate_text(16.0)).is_equal("16×")


func test_a_comma_test_locale_replaces_the_separator_in_every_formatter() -> void:
	Fmt.set_decimal_separator(",")
	assert_str(Fmt.number(2.5, 2)).is_equal("2,50")
	assert_str(Fmt.number(0.5, -1)).is_equal("0,5")
	assert_str(Fmt.length_m(2.5)).is_equal("2,50 m")
	assert_str(ProfilePanel.signed_length_text(-0.4)).is_equal("−0,40 m")
	assert_str(Fmt.station(13450.0)).is_equal("km 13,450")
	assert_str(Fmt.speed_kmh(20.0)).is_equal("72,0 km/h")
	assert_str(Fmt.duration(75.25)).is_equal("1:15,3")
	assert_str(Fmt.count(2140, true)).is_equal("2 140")
	assert_str(TimelineBar.dwell_text(2.5)).is_equal("2,5 s")
	assert_str(TimelineBar.rate_text(0.25)).is_equal("0,25×")


func test_the_locale_picks_the_separator_for_a_comma_language() -> void:
	TranslationServer.set_locale("cs")
	assert_str(Fmt.number(2.5, 2)).is_equal("2,50")
	TranslationServer.set_locale("en")
	assert_str(Fmt.number(2.5, 2)).is_equal("2.50")


# --- a UTC time in local time (T-400) ---------------------------------------------------------------------------------

## Central Europe in 2026.
const _SUMMER_BEGINS := 1774746000  # 2026-03-29T01:00:00Z, when summer time begins
const _SUMMER_ENDS := 1792890000  # 2026-10-25T01:00:00Z, when it ends


func _bias_at(iso: String, now: String, today: int) -> int:
	return Fmt.system_bias(Time.get_unix_time_from_datetime_string(iso), Time.get_unix_time_from_datetime_string(now), today)


func test_a_time_has_the_offset_of_its_own_date_not_of_today() -> void:
	var kept := [Fmt._offsets_since.duplicate(), Fmt._offsets_minutes.duplicate()]
	Fmt.set_utc_offsets([[0, 60], [_SUMMER_BEGINS, 120], [_SUMMER_ENDS, 60]])
	# seen in winter, then in summer
	for today: Array in [["2027-01-01T12:00:00", 60], ["2026-07-01T12:00:00", 120]]:
		assert_int(_bias_at("2026-06-21T13:00:00", today[0], today[1])).is_equal(120)
		assert_int(_bias_at("2026-12-21T13:00:00", today[0], today[1])).is_equal(60)
		assert_int(_bias_at("2026-03-29T00:59:59", today[0], today[1])).is_equal(60)
		assert_int(_bias_at("2026-03-29T01:00:00", today[0], today[1])).is_equal(120)
		assert_int(_bias_at("2026-10-25T01:00:00", today[0], today[1])).is_equal(60)
	# before the first entry its offset holds
	assert_int(_bias_at("1960-06-21T13:00:00", "2027-01-01T12:00:00", 60)).is_equal(60)
	Fmt._offsets_since = kept[0]
	Fmt._offsets_minutes = kept[1]


func test_local_time_reads_the_offset_of_the_time_it_shows() -> void:
	var kept := [Fmt._offsets_since.duplicate(), Fmt._offsets_minutes.duplicate()]
	var today := int(Time.get_time_zone_from_system().get("bias", 0))
	Fmt.set_utc_offsets([[0, today], [_SUMMER_BEGINS, today + 60], [_SUMMER_ENDS, today]])
	assert_str(Fmt.local_time("2026-06-21T13:00:00Z")).is_equal(Fmt.local_time("2026-06-21T13:00:00Z", today + 60))
	assert_str(Fmt.local_time("2026-12-21T13:00:00Z")).is_equal(Fmt.local_time("2026-12-21T13:00:00Z", today))
	Fmt._offsets_since = kept[0]
	Fmt._offsets_minutes = kept[1]


func test_the_offset_of_today_holds_without_offsets_or_in_another_zone() -> void:
	var kept := [Fmt._offsets_since.duplicate(), Fmt._offsets_minutes.duplicate()]
	Fmt.set_utc_offsets([])
	assert_int(_bias_at("2026-06-21T13:00:00", "2027-01-01T12:00:00", 60)).is_equal(60)
	# the computer moved to New York while the app runs
	Fmt.set_utc_offsets([[0, 60], [_SUMMER_BEGINS, 120], [_SUMMER_ENDS, 60]])
	assert_int(_bias_at("2026-06-21T13:00:00", "2027-01-01T12:00:00", -300)).is_equal(-300)
	Fmt._offsets_since = kept[0]
	Fmt._offsets_minutes = kept[1]

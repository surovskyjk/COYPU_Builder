extends GdUnitTestSuite
## The checks' row of the bands under the profile (T-190, contract item 4, acceptance criterion 8): "Checks" comes after T-175's bands,
## draws one span per issue of the design shown over exactly its stations in its severity's colour, and is hidden and kept like the
## strip's own bands. The checks draw no speeds: those have their own row ([SpeedBand], T-170 B2b).

const DESIGN := "design-k"
const SETTINGS := "user://test_limit_bands.cfg"
const PLOT_X := 56.0
const PLOT_W := 1000.0


func before_test() -> void:
	DirAccess.remove_absolute(ProjectSettings.globalize_path(SETTINGS))


func after_test() -> void:
	DirAccess.remove_absolute(ProjectSettings.globalize_path(SETTINGS))


func _checks(issues: Array) -> ChecksSession:
	var checks := ChecksSession.new()
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope: return null)
	add_child(checks)
	auto_free(checks)
	checks.apply_issues({"issues": issues, "not_checked": [], "revision": 2, "stale": false, "packs": []})
	return checks


func _strip_with_row(checks: ChecksSession) -> Array:
	var strip := BandsStrip.new()
	add_child(strip)
	auto_free(strip)
	strip.set_bands(GoldenLoader.load_golden("bands")["kralupy"])
	var bands := LimitBands.new()
	add_child(bands)
	auto_free(bands)
	bands.setup(strip, checks, func() -> String: return DESIGN)
	strip.size = Vector2(PLOT_X + PLOT_W, strip.strip_height())
	strip.set_view(Vector2(0.0, 2000.0), PLOT_X, PLOT_W)
	return [strip, bands]


func _drawn(strip: BandsStrip, bands: LimitBands) -> Array[Dictionary]:
	strip.queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	return bands.drawn_spans()


## The row comes after T-175's bands, titled "Checks", and there is no Speed row.
func test_the_checks_row_comes_after_the_strip_s_bands_and_there_is_no_speed_row() -> void:
	var parts := _strip_with_row(_checks([]))
	var strip: BandsStrip = parts[0]
	var keys := strip.row_keys()
	assert_array(keys.slice(0, BandsStrip.BAND_ORDER.size())).is_equal(BandsStrip.BAND_ORDER)
	assert_str(String(keys[-1])).is_equal(String(LimitBands.ROW_KEY))
	assert_int(keys.size()).is_equal(BandsStrip.BAND_ORDER.size() + 1)
	assert_str(strip.row_title(LimitBands.ROW_KEY)).is_equal("Checks")
	# from the end of the strip's last band, whichever it is, so that a band added to the strip keeps the row after it
	var last_band: StringName = BandsStrip.BAND_ORDER[-1]
	assert_float(strip.band_rect(LimitBands.ROW_KEY).position.y).is_equal_approx(strip.band_rect(last_band).end.y, 1e-6)


## Acceptance criterion 8: each span lies over exactly its issue's stations, in its severity's colour; an issue of another design and
## one without a range draw nothing here.
func test_the_spans_are_exactly_the_result_s_stations_and_severities() -> void:
	var checks := _checks([
		ChecksFakes.issue("err", DESIGN, 300.0, 520.0, "error"), ChecksFakes.issue("warn", DESIGN, 1200.0, 1260.0, "warning"),
		ChecksFakes.issue("info", DESIGN, 1500.0, 1700.0, "info"), ChecksFakes.issue("other", "design-other", 300.0, 520.0),
		ChecksFakes.issue("whole", DESIGN, null, null), ChecksFakes.issue("beyond", DESIGN, 5000.0, 5100.0),
	])
	var parts := _strip_with_row(checks)
	var strip: BandsStrip = parts[0]
	var bands: LimitBands = parts[1]
	var spans := await _drawn(strip, bands)
	var ids := spans.map(func(span: Dictionary) -> String: return String(span["id"]))
	assert_array(ids).contains_exactly_in_any_order(["err", "warn", "info"])
	var row := strip.band_rect(LimitBands.ROW_KEY)
	for span: Dictionary in spans:
		var source := checks.issue(String(span["id"]))
		assert_float(float(span["s_from"])).is_equal(float(source["s_from"]))
		assert_float(float(span["s_to"])).is_equal(float(source["s_to"]))
		assert_str(String(span["severity"])).is_equal(String(source["severity"]))
		var rect: Rect2 = span["rect"]
		assert_float(rect.position.x).is_equal_approx(strip.x_of(float(source["s_from"])), 1e-3)
		assert_float(rect.end.x).is_equal_approx(strip.x_of(float(source["s_to"])), 1e-3)
		assert_bool(row.encloses(rect)).is_true()


## The row hides from the panel's Bands menu like the strip's own bands, and the choice is kept.
func test_the_row_hides_and_is_kept_like_the_other_bands() -> void:
	var panel := ProfilePanel.new()
	add_child(panel)
	auto_free(panel)
	panel.set_settings_path(SETTINGS)
	var bands := LimitBands.new()
	add_child(bands)
	auto_free(bands)
	bands.setup(panel.strip(), _checks([ChecksFakes.issue("err", DESIGN, 300.0, 520.0)]), func() -> String: return DESIGN)
	var popup := panel.bands_menu().get_popup()
	# The panel's own rows come first: the strip's bands and the Speeds row (T-170 B2b).
	assert_int(popup.item_count).is_equal(panel.strip().row_keys().size())
	assert_str(String(panel.strip().row_keys()[-1])).is_equal(String(LimitBands.ROW_KEY))
	assert_str(popup.get_item_text(popup.item_count - 1)).is_equal("Checks")
	panel.set_band_visible(&"cant", true)
	panel.set_band_visible(LimitBands.ROW_KEY, true)
	var full := panel.strip().strip_height()
	panel.set_band_visible(LimitBands.ROW_KEY, false)
	assert_float(panel.strip().strip_height()).is_equal_approx(full - panel.strip().band_height(LimitBands.ROW_KEY), 1e-6)
	var again := ProfilePanel.new()
	add_child(again)
	auto_free(again)
	again.set_settings_path(SETTINGS)
	var later := LimitBands.new()
	add_child(later)
	auto_free(later)
	later.setup(again.strip(), _checks([]), func() -> String: return DESIGN)
	assert_bool(again.strip().is_band_visible(LimitBands.ROW_KEY)).is_false()
	assert_bool(again.strip().is_band_visible(&"cant")).is_true()

extends GdUnitTestSuite
## The bands under the profile (T-175, contract item 3, acceptance criterion 4), laid out on the bands of the Kralupy derivation
## (`shared/golden/bands.json`, from `tools/make_golden.py`).

const PLOT_X := 56.0
const PLOT_W := 1000.0
const ZOOMS_M := [250.0, 1000.0, 2500.0, 5000.0, 0.0]


func _golden() -> Dictionary:
	return GoldenLoader.load_golden("bands")["kralupy"]


func _strip() -> BandsStrip:
	var strip := BandsStrip.new()
	add_child(strip)
	auto_free(strip)
	strip.set_bands(_golden())
	return strip


func _window(width_m: float) -> Vector2:
	var bands := _golden()
	var start := float(bands["station_from"])
	var end := float(bands["station_to"])
	return ProfilePanel.window_for(9000.0, start, end, width_m)


## Acceptance criterion 4: at five zoom levels on Kralupy, no two drawn label rects intersect.
func test_no_two_drawn_labels_intersect_at_five_zoom_levels_on_kralupy() -> void:
	var strip := _strip()
	for width_m: float in ZOOMS_M:
		strip.size = Vector2(PLOT_X + PLOT_W, strip.strip_height())
		strip.set_view(_window(width_m), PLOT_X, PLOT_W)
		strip.queue_redraw()
		await get_tree().process_frame
		await get_tree().process_frame
		var rects := strip.drawn_label_rects()
		assert_int(rects.size()).append_failure_message("no label drawn at %.0f m" % width_m).is_greater(0)
		for i in rects.size():
			for j in range(i + 1, rects.size()):
				assert_bool(rects[i].intersects(rects[j])).append_failure_message(
					"at %.0f m, '%s' %s meets '%s' %s" % [width_m, strip.drawn_label_texts()[i], rects[i], strip.drawn_label_texts()[j], rects[j]]
				).is_false()
		for rect: Rect2 in rects:
			assert_bool(rect.position.x >= PLOT_X and rect.end.x <= PLOT_X + PLOT_W).append_failure_message("%s leaves the plot" % rect).is_true()
		assert_int(strip.font_size_used()).is_equal(strip.get_theme_default_font_size())


func test_a_colliding_label_of_lower_priority_is_dropped_and_the_higher_one_kept() -> void:
	var km := {"rect": Rect2(100.0, 0.0, 40.0, 14.0), "priority": BandsStrip.PRIORITY_KM, "text": "km"}
	var tick := {"rect": Rect2(90.0, 0.0, 40.0, 14.0), "priority": BandsStrip.PRIORITY_100_M, "text": "tick"}
	var far := {"rect": Rect2(400.0, 0.0, 40.0, 14.0), "priority": BandsStrip.PRIORITY_BOUNDARY, "text": "far"}
	var outside := {"rect": Rect2(990.0, 0.0, 40.0, 14.0), "priority": BandsStrip.PRIORITY_KM, "text": "outside"}
	var kept := BandsStrip.place_labels([tick, km, far, outside], 0.0, 1000.0)
	var texts := kept.map(func(item: Dictionary) -> String: return String(item["text"]))
	assert_array(texts).contains_exactly_in_any_order(["km", "far"])


func test_intermediate_ticks_go_first_when_zoomed_out() -> void:
	assert_int(BandsStrip.station_priority(13000.0)).is_equal(BandsStrip.PRIORITY_KM)
	assert_int(BandsStrip.station_priority(13500.0)).is_equal(BandsStrip.PRIORITY_HALF_KM)
	assert_int(BandsStrip.station_priority(13400.0)).is_equal(BandsStrip.PRIORITY_100_M)
	assert_int(BandsStrip.station_priority(13412.37)).is_equal(BandsStrip.PRIORITY_BOUNDARY)
	var strip := _strip()
	strip.size = Vector2(PLOT_X + PLOT_W, strip.strip_height())
	strip.set_view(_window(0.0), PLOT_X, PLOT_W)
	var candidates := strip.label_candidates()
	var kept := strip.placed_labels()
	var km_inside := candidates.filter(func(item: Dictionary) -> bool:
		var rect: Rect2 = item["rect"]
		return item["band"] == &"stations" and int(item["priority"]) == BandsStrip.PRIORITY_KM and rect.position.x >= PLOT_X and rect.end.x <= PLOT_X + PLOT_W)
	var km_kept := kept.filter(func(item: Dictionary) -> bool: return item["band"] == &"stations" and int(item["priority"]) == BandsStrip.PRIORITY_KM)
	assert_int(km_inside.size()).is_greater(10)
	assert_int(km_kept.size()).append_failure_message("every km mark inside the plot is kept on the full line").is_equal(km_inside.size())
	var fine_candidates := candidates.filter(func(item: Dictionary) -> bool: return item["band"] == &"stations" and int(item["priority"]) == BandsStrip.PRIORITY_100_M)
	var fine_kept := kept.filter(func(item: Dictionary) -> bool: return item["band"] == &"stations" and int(item["priority"]) == BandsStrip.PRIORITY_100_M)
	assert_int(fine_kept.size() * 20).append_failure_message("the 100 m labels give way on the full line: %d of %d kept" % [fine_kept.size(), fine_candidates.size()]).is_less(fine_candidates.size())


## Every grade label is the band's own value: the text of each drawn ‰ label is the formatted grade and length of a row of the reply.
func test_the_gradient_labels_are_the_reply_s_grades_and_lengths() -> void:
	var strip := _strip()
	strip.size = Vector2(PLOT_X + PLOT_W, strip.strip_height())
	strip.set_view(_window(0.0), PLOT_X, PLOT_W)
	var expected := {}
	for row: Dictionary in _golden()["vertical"]:
		if String(row["kind"]) == "grade" and float(row["s1"]) > float(row["s0"]):
			var grade := BandsStrip.grade_text(float(row["grade_permille"]))
			var metres := float(row["s1"]) - float(row["s0"])
			expected[grade if metres < 0.5 else "%s  %s" % [grade, Fmt.length_m(metres, 0)]] = true
	var seen := 0
	for label: Dictionary in strip.placed_labels():
		if label["band"] != &"gradients" or String(label["parts"][0][0]).begins_with("R="):
			continue
		assert_bool(expected.has(String(label["parts"][0][0]))).append_failure_message(String(label["parts"][0][0])).is_true()
		seen += 1
	assert_int(seen).is_greater(0)
	assert_str(BandsStrip.grade_text(1.7476)).is_equal("+1.75 ‰")
	assert_str(BandsStrip.grade_text(-11.337)).is_equal("−11.34 ‰")


## The curvature diagram (T-359): a right arc above the line, a left arc below, a transition from its neighbour to its curve.
func test_the_curvature_diagram_puts_right_curves_above_and_left_below() -> void:
	var rows := [
		{"kind": "line", "s0": 0.0, "s1": 10.0, "radius": null, "a": null, "direction": "straight"},
		{"kind": "clothoid", "s0": 10.0, "s1": 20.0, "radius": 500.0, "a": 70.7, "direction": "right"},
		{"kind": "arc", "s0": 20.0, "s1": 30.0, "radius": 500.0, "a": null, "direction": "right"},
		{"kind": "clothoid", "s0": 30.0, "s1": 40.0, "radius": 500.0, "a": 70.7, "direction": "right"},
		{"kind": "arc", "s0": 40.0, "s1": 50.0, "radius": 250.0, "a": null, "direction": "left"},
	]
	assert_vector(PlanRow.curvature_ends(rows, 0)).is_equal(Vector2.ZERO)
	assert_vector(PlanRow.curvature_ends(rows, 1)).is_equal(Vector2(0.0, 1.0 / 500.0))
	assert_vector(PlanRow.curvature_ends(rows, 2)).is_equal(Vector2(1.0 / 500.0, 1.0 / 500.0))
	assert_vector(PlanRow.curvature_ends(rows, 3)).is_equal(Vector2(1.0 / 500.0, 0.0))
	assert_vector(PlanRow.curvature_ends(rows, 4)).is_equal(Vector2(-1.0 / 250.0, -1.0 / 250.0))
	var row := PlanRow.new()
	auto_free(row)
	row.size = Vector2(600.0, PlanRow.HEIGHT_PX)
	row.set_rows(rows)
	row.set_view(Vector2(15.0, 50.0), 100.0, 350.0)
	var points := row.diagram()
	var axis := PlanRow.HEIGHT_PX * 0.5
	assert_vector(points[0]).append_failure_message("the window opens in the middle of the ramp").is_equal_approx(Vector2(100.0, axis - PlanRow.AMPLITUDE_PX * 0.25), Vector2(0.01, 0.01))
	assert_vector(points[2]).append_failure_message("the right arc is above").is_equal_approx(Vector2(150.0, axis - PlanRow.AMPLITUDE_PX * 0.5), Vector2(0.01, 0.01))
	assert_vector(points[points.size() - 1]).append_failure_message("the left arc is below").is_equal_approx(Vector2(450.0, axis + PlanRow.AMPLITUDE_PX), Vector2(0.01, 0.01))


## Contract item 3: each band can be hidden, and the choice is saved with the panel's settings and read back.
func test_a_hidden_band_is_saved_with_the_panel_settings_and_read_back() -> void:
	var path := "user://test_bands_strip.cfg"
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	var panel := ProfilePanel.new()
	add_child(panel)
	auto_free(panel)
	panel.set_settings_path(path)
	assert_bool(panel.strip().is_band_visible(&"cant")).append_failure_message("no band under the profile until one is chosen").is_false()
	assert_bool(panel.strip().is_band_visible(BandsStrip.PLAN_ROW)).is_true()
	panel.set_band_visible(&"heights", true)
	panel.set_band_visible(&"cant", true)
	var full := panel.strip().strip_height()
	panel.set_band_visible(&"cant", false)
	assert_bool(panel.strip().is_band_visible(&"cant")).is_false()
	assert_float(panel.strip().strip_height()).is_equal_approx(full - panel.strip().band_height(&"cant"), 1e-6)
	var again := ProfilePanel.new()
	add_child(again)
	auto_free(again)
	again.set_settings_path(path)
	assert_bool(again.strip().is_band_visible(&"cant")).is_false()
	assert_bool(again.strip().is_band_visible(&"heights")).is_true()
	var popup := again.bands_menu().get_popup()
	var index := BandsStrip.BAND_ORDER.find(&"cant")
	assert_bool(popup.is_item_checked(popup.get_item_index(index))).is_false()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


## The strip shares the profile's horizontal scale and window: a station maps to the same x in both.
func test_the_strip_maps_a_station_to_the_same_x_as_the_plot() -> void:
	var panel := ProfilePanel.new()
	panel.custom_minimum_size = Vector2(1200.0, 430.0)
	add_child(panel)
	auto_free(panel)
	panel.size = Vector2(1200.0, 430.0)
	panel.set_settings_path("user://test_bands_strip_scale.cfg")
	panel.set_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope:
		var envelope := IpcEnvelope.new()
		envelope.type = "res"
		envelope.result = _golden()
		return envelope)
	var stations := PackedFloat64Array([0.0, 9000.0, 18184.0])
	var values := PackedFloat64Array([165.0, 166.0, 167.0])
	var zero := PackedFloat64Array([0.0, 0.0, 0.0])
	panel.show_profile({"station": stations, "rail_h": values, "ground_h": values, "flags": PackedByteArray([0, 0, 0]),
		"cut_area": zero, "fill_area": zero, "source": PackedByteArray(), "station_start": 0.0, "station_end": 18184.0,
		"template": {}, "source_names": []}, "design-k")
	await panel.enter_design("design-k")
	await get_tree().process_frame
	panel.queue_redraw()
	await get_tree().process_frame
	var plot := panel.plot_rect()
	var window := panel.view_window()
	assert_vector(panel.strip().window()).is_equal(window)
	for station: float in [window.x, 0.5 * (window.x + window.y), window.y]:
		assert_float(panel.strip().x_of(station)).is_equal_approx(ProfilePanel._x_of(station, plot, window), 1e-6)
	# T-199 item 14: the strip scrolls in its own container at the foot of the panel, below the plot.
	var scroll := panel.strip().get_parent() as Control
	assert_object(scroll).is_instanceof(ScrollContainer)
	assert_float(scroll.position.y + scroll.size.y).is_equal_approx(panel.size.y, 1e-6)
	assert_float(plot.end.y).is_less_equal(scroll.position.y)
	panel.leave_design()


## A grade longer than the window keeps its label: it sits at the middle of the part of the grade inside the window, within the plot.
func test_a_grade_longer_than_the_window_keeps_its_label_inside_the_plot() -> void:
	var strip := _strip()
	strip.size = Vector2(PLOT_X + PLOT_W, strip.strip_height())
	var longest: Dictionary = {}
	for row: Dictionary in _golden()["vertical"]:
		if String(row["kind"]) == "grade" and (longest.is_empty() or float(row["s1"]) - float(row["s0"]) > float(longest["s1"]) - float(longest["s0"])):
			longest = row
	assert_float(float(longest["s1"]) - float(longest["s0"])).is_greater(1000.0)
	# A 500 m window inside the grade, nearer its start than its middle.
	var window := Vector2(float(longest["s0"]) + 100.0, float(longest["s0"]) + 600.0)
	strip.set_view(window, PLOT_X, PLOT_W)
	var grades := strip.placed_labels().filter(func(label: Dictionary) -> bool:
		return label["band"] == &"gradients" and String(label["parts"][0][0]).begins_with(BandsStrip.grade_text(float(longest["grade_permille"]))))
	assert_int(grades.size()).is_equal(1)
	var rect: Rect2 = grades[0]["rect"]
	assert_float(rect.get_center().x).is_equal_approx(PLOT_X + 0.5 * PLOT_W, 0.5)

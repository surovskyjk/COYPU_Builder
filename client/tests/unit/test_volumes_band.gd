extends GdUnitTestSuite
## The volumes row under the profile (T-180, contract 5): "Volumes" after the strip's bands, one cut bar above the axis and one fill bar
## below it per bin of `corridor.volumes`, over exactly the bin's stations, scaled to the bins in the window shown; the mass haul as a line
## on its own scale; and two lines of text with the totals, the scales and the corridor's revision, marked when stale, which never run past
## the row, also at 1280 px in either preset. A bin with no earthworks (a structure's range) draws no bar.

const DESIGN := "design-v"
const PLOT_X := 56.0
const PLOT_W := 1000.0
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"


static func volumes(stale := false) -> Dictionary:
	return {
		"design_id": DESIGN, "revision": 7, "stale": stale, "section_count": 301, "station_start": 0.0, "station_end": 300.0, "bin_m": 100.0,
		"volumes": {"cut_m3": 450.0, "fill_m3": 200.0, "topsoil_m3": 30.0, "regions": [], "no_ground_spans": [], "structure_spans": []},
		"bins": [
			{"station_from": 0.0, "station_to": 100.0, "cut_m3": 400.0, "fill_m3": 0.0, "mass_haul_m3": 400.0},
			{"station_from": 100.0, "station_to": 200.0, "cut_m3": 0.0, "fill_m3": 0.0, "mass_haul_m3": 400.0},
			{"station_from": 200.0, "station_to": 300.0, "cut_m3": 50.0, "fill_m3": 200.0, "mass_haul_m3": 250.0},
		],
	}


func _strip_with_row(design := DESIGN) -> Array:
	var strip := BandsStrip.new()
	add_child(strip)
	auto_free(strip)
	strip.set_bands(GoldenLoader.load_golden("bands")["kralupy"])
	var band := VolumesBand.new()
	add_child(band)
	auto_free(band)
	band.setup(strip, func() -> String: return design)
	strip.size = Vector2(PLOT_X + PLOT_W, strip.strip_height())
	strip.set_view(Vector2(0.0, 400.0), PLOT_X, PLOT_W)
	return [strip, band]


func _draw(strip: BandsStrip) -> void:
	strip.queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame


func test_the_volumes_row_comes_after_the_strip_s_bands() -> void:
	var parts := _strip_with_row()
	var strip: BandsStrip = parts[0]
	assert_str(String(strip.row_keys()[-1])).is_equal(String(VolumesBand.ROW_KEY))
	assert_str(strip.row_title(VolumesBand.ROW_KEY)).is_equal("Volumes")


## Contract 5: a cut bar above the axis and a fill bar below it over exactly each bin's stations, their heights in the ratio of the
## reply's volumes; the bin with neither draws no bar.
func test_the_bars_are_the_reply_s_bins_cut_above_and_fill_below() -> void:
	var parts := _strip_with_row()
	var strip: BandsStrip = parts[0]
	var band: VolumesBand = parts[1]
	band.set_volumes(volumes())
	await _draw(strip)
	var bars := band.drawn_bars()
	var kinds := bars.map(func(bar: Dictionary) -> String: return "%s@%d" % [bar["kind"], int(bar["station_from"])])
	assert_array(kinds).is_equal(["cut@0", "cut@200", "fill@200"])
	var first: Rect2 = bars[0]["rect"]
	var axis := first.end.y
	assert_float(first.position.x).is_equal_approx(strip.x_of(0.0) + VolumesBand.BAR_GAP_PX, 1e-3)
	assert_float(first.end.x).is_equal_approx(strip.x_of(100.0) - VolumesBand.BAR_GAP_PX, 1e-3)
	var small: Rect2 = bars[1]["rect"]
	var fill: Rect2 = bars[2]["rect"]
	assert_float(small.end.y).is_equal_approx(axis, 1e-3)
	assert_float(fill.position.y).is_equal_approx(axis, 1e-3)
	assert_float(small.size.y / first.size.y).is_equal_approx(50.0 / 400.0, 1e-4)
	assert_float(fill.size.y / first.size.y).is_equal_approx(200.0 / 400.0, 1e-4)


## Contract 5: the mass haul is one point per bin end, on its own scale: the highest haul at the top of the row's plot and zero at the
## bottom.
func test_the_mass_haul_is_a_line_on_its_own_scale() -> void:
	var parts := _strip_with_row()
	var strip: BandsStrip = parts[0]
	var band: VolumesBand = parts[1]
	band.set_volumes(volumes())
	await _draw(strip)
	var haul := band.drawn_haul()
	assert_int(haul.size()).is_equal(3)
	assert_float(haul[0].x).is_equal_approx(strip.x_of(100.0), 1e-3)
	assert_float(haul[0].y).is_equal_approx(haul[1].y, 1e-6)
	var top := haul[0].y
	var row := strip.band_rect(VolumesBand.ROW_KEY)
	assert_float(top).is_less(haul[2].y)
	assert_float(top).is_greater_equal(row.position.y)
	assert_vector(VolumesBand.haul_range(volumes()["bins"])).is_equal(Vector2(0.0, 400.0))


## Contract 5: the text gives the totals on its first line, then the revision (marked when the corridor is stale) and the bars' scale; the
## haul line is labelled with its value where it leaves the window.
func test_the_text_gives_the_totals_the_revision_and_the_scales_and_marks_a_stale_corridor() -> void:
	var groups := VolumesBand.text_groups(volumes(), 400.0)
	assert_array(groups[0]).is_equal(PackedStringArray([
		"Cut %s" % Fmt.number(450.0, 0), "Fill %s" % Fmt.number(200.0, 0), "Balance %s m³" % Fmt.number(250.0, 0)]))
	assert_array(groups[1]).is_equal(PackedStringArray(["Revision 7", "Bars to %s m³" % Fmt.number(400.0, 0)]))
	assert_str(String((VolumesBand.text_groups(volumes(true), 400.0)[1] as PackedStringArray)[0])).is_equal("Revision 7 (stale)")
	var parts := _strip_with_row()
	var strip: BandsStrip = parts[0]
	var band: VolumesBand = parts[1]
	band.set_volumes(volumes())
	await _draw(strip)
	var texts := band.drawn_text().map(func(d: Dictionary) -> String: return String(d["text"]))
	assert_array(texts).contains(["Haul %s m³" % Fmt.number(250.0, 0)])


## Finding 7: the bars are scaled to the bins in the window shown, so two windows with different largest bins each give their largest bin a
## full-height bar; the haul line keeps the whole corridor's scale.
func test_each_window_scales_the_bars_to_its_own_largest_bin() -> void:
	var parts := _strip_with_row()
	var strip: BandsStrip = parts[0]
	var band: VolumesBand = parts[1]
	band.set_volumes(volumes())
	strip.set_view(Vector2(0.0, 150.0), PLOT_X, PLOT_W)
	await _draw(strip)
	assert_float(band.drawn_scale()).is_equal(400.0)
	var first: Rect2 = band.drawn_bars()[0]["rect"]
	var haul_first := band.drawn_haul()
	strip.set_view(Vector2(200.0, 300.0), PLOT_X, PLOT_W)
	await _draw(strip)
	assert_float(band.drawn_scale()).is_equal(200.0)
	var bars := band.drawn_bars()
	var kinds := bars.map(func(bar: Dictionary) -> String: return String(bar["kind"]))
	assert_array(kinds).is_equal(["cut", "fill"])
	var fill: Rect2 = bars[1]["rect"]
	var cut: Rect2 = bars[0]["rect"]
	assert_float(fill.size.y).is_equal_approx(first.size.y, 1e-3)
	assert_float(cut.size.y).is_equal_approx(first.size.y * 50.0 / 200.0, 1e-3)
	assert_float(VolumesBand.bar_scale(volumes()["bins"], Vector2(0.0, 150.0))).is_equal(400.0)
	assert_float(VolumesBand.bar_scale(volumes()["bins"])).is_equal(400.0)
	# The haul line keeps the corridor's scale in both windows: 400 m³ at the same height, 250 m³ lower.
	assert_float(band.drawn_haul()[0].y).is_equal_approx(haul_first[0].y, 1e-3)
	assert_float(band.drawn_haul()[-1].y).is_greater(haul_first[0].y)


## A piece of text that fits on neither line is left out whole, never cut; each group starts its own line.
func test_the_text_flows_onto_its_lines_and_leaves_out_what_does_not_fit() -> void:
	var font := ThemeDB.fallback_font
	var size := 16
	var piece := "Cut 1 m³"
	var w := font.get_string_size(piece, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	var groups := [PackedStringArray([piece, piece, piece]), PackedStringArray([piece, piece])]
	var wide: Array = VolumesBand.lay_out(groups, 10000.0, font, size, 2)
	assert_array(wide[0]).is_equal(PackedStringArray([" · ".join([piece, piece, piece]), " · ".join([piece, piece])]))
	assert_array(wide[1]).is_empty()
	var narrow: Array = VolumesBand.lay_out(groups, w + 1.0, font, size, 2)
	assert_array(narrow[0]).is_equal(PackedStringArray([piece, piece]))
	assert_int((narrow[1] as PackedStringArray).size()).is_equal(3)
	for line: String in narrow[0]:
		assert_float(font.get_string_size(line, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x).is_less_equal(w + 1.0)
	# Drawn on a narrow plot, every text stays inside it, and what fits nowhere is reported as left out.
	var parts := _strip_with_row()
	var strip: BandsStrip = parts[0]
	var band: VolumesBand = parts[1]
	band.set_volumes(volumes(true))
	strip.set_view(Vector2(0.0, 400.0), PLOT_X, 160.0)
	await _draw(strip)
	assert_array(band.dropped_text()).is_not_empty()
	for item: Dictionary in band.drawn_text():
		assert_float((item["rect"] as Rect2).end.x).append_failure_message(String(item["text"])).is_less_equal(PLOT_X + 160.0)


## T-199's rule, at 1280 x 720 in both presets: on the profile's plot width, the row's text (two lines and the haul label), with a long
## corridor's totals and a stale corridor, stays inside the row and the plot's width, and leaves nothing out.
func test_the_text_stays_inside_the_row_at_1280_px_in_both_presets() -> void:
	var window_size := get_window().size
	get_window().size = Vector2i(1280, 720)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1280.0, 720.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	# An 18 km double-track corridor's magnitudes (Kralupy's are 252 612 m³ of cut), with a stale corridor at a high revision.
	var large := volumes(true)
	large["revision"] = 12345
	large["volumes"] = {"cut_m3": 987654.0, "fill_m3": 876543.0}
	large["bins"] = [
		{"station_from": 0.0, "station_to": 100.0, "cut_m3": 98765.0, "fill_m3": 87654.0, "mass_haul_m3": -876543.0},
		{"station_from": 100.0, "station_to": 400.0, "cut_m3": 8765.0, "fill_m3": 0.0, "mass_haul_m3": 987654.0},
	]
	for preset: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX]:
		shell.apply_preset(preset)
		shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
		for i in 3:
			await get_tree().process_frame
		var plot := shell.profile_panel().plot_rect()
		assert_float(plot.size.x).append_failure_message("%s: no plot" % preset).is_greater(100.0)
		var parts := _strip_with_row()
		var strip: BandsStrip = parts[0]
		var band: VolumesBand = parts[1]
		strip.size = Vector2(plot.end.x, strip.strip_height())
		strip.set_view(Vector2(0.0, 400.0), plot.position.x, plot.size.x)
		band.set_volumes(large)
		await _draw(strip)
		var row := strip.band_rect(VolumesBand.ROW_KEY)
		var texts := band.drawn_text()
		print("T-180 volumes text at 1280 px, %s, plot %.0f px: %s" % [preset, plot.size.x, texts.map(func(d: Dictionary) -> String:
			return "%s (%.0f px)" % [d["text"], (d["rect"] as Rect2).size.x])])
		assert_int(texts.size()).is_equal(3)
		assert_array(band.dropped_text()).append_failure_message("%s left out" % preset).is_empty()
		for item: Dictionary in texts:
			var rect: Rect2 = item["rect"]
			var where := "%s: '%s' at %s, row %s, plot %s" % [preset, item["text"], rect, row, plot]
			assert_float(rect.position.x).append_failure_message(where).is_greater_equal(plot.position.x)
			assert_float(rect.end.x).append_failure_message(where).is_less_equal(plot.end.x)
			assert_float(rect.position.y).append_failure_message(where).is_greater_equal(row.position.y)
			assert_float(rect.end.y).append_failure_message(where).is_less_equal(row.end.y)
	get_window().size = window_size


## The row draws only the volumes of the design the strip shows.
func test_another_design_s_volumes_draw_nothing() -> void:
	var parts := _strip_with_row("design-other")
	var strip: BandsStrip = parts[0]
	var band: VolumesBand = parts[1]
	band.set_volumes(volumes())
	await _draw(strip)
	assert_array(band.drawn_bars()).is_empty()


## T-199: a row with no corridor of the design shown is one line high and says that none is built; a row with volumes keeps its
## four lines, and the strip reports the change of height.
func test_a_row_without_a_corridor_is_one_line_high_and_says_so() -> void:
	var parts := _strip_with_row()
	var strip: BandsStrip = parts[0]
	var band: VolumesBand = parts[1]
	var one_line := ceilf(strip.line_height() + 2.0 * BandsStrip.BAND_PAD_PX)
	assert_bool(band.has_data()).is_false()
	assert_float(strip.band_height(VolumesBand.ROW_KEY)).is_equal(one_line)
	await _draw(strip)
	assert_str(band.drawn_note()).contains("No corridor")
	assert_array(band.drawn_bars()).is_empty()


func test_a_row_with_volumes_keeps_its_four_lines_and_reports_the_change() -> void:
	var parts := _strip_with_row()
	var strip: BandsStrip = parts[0]
	var band: VolumesBand = parts[1]
	var heights := [0]
	strip.heights_changed.connect(func() -> void: heights[0] += 1)
	band.set_volumes(volumes())
	assert_bool(band.has_data()).is_true()
	assert_float(strip.band_height(VolumesBand.ROW_KEY)).is_equal(ceilf(VolumesBand.ROW_LINES * strip.line_height() + 2.0 * BandsStrip.BAND_PAD_PX))
	assert_int(heights[0]).is_equal(1)
	band.set_volumes({})
	assert_float(strip.band_height(VolumesBand.ROW_KEY)).is_equal(ceilf(strip.line_height() + 2.0 * BandsStrip.BAND_PAD_PX))
	assert_int(heights[0]).is_equal(2)
	await _draw(strip)
	assert_str(band.drawn_note()).is_not_empty()


func test_a_row_collapses_when_the_strip_moves_to_another_design() -> void:
	var shown := [DESIGN]
	var strip := BandsStrip.new()
	add_child(strip)
	auto_free(strip)
	strip.set_bands(GoldenLoader.load_golden("bands")["kralupy"])
	var band := VolumesBand.new()
	add_child(band)
	auto_free(band)
	band.setup(strip, func() -> String: return shown[0])
	strip.size = Vector2(PLOT_X + PLOT_W, strip.strip_height())
	strip.set_view(Vector2(0.0, 400.0), PLOT_X, PLOT_W)
	band.set_volumes(volumes())
	assert_float(strip.band_height(VolumesBand.ROW_KEY)).is_equal(ceilf(VolumesBand.ROW_LINES * strip.line_height() + 2.0 * BandsStrip.BAND_PAD_PX))
	shown[0] = "another-design"
	strip.set_bands(GoldenLoader.load_golden("bands")["kralupy"])
	assert_bool(band.has_data()).is_false()
	assert_float(strip.band_height(VolumesBand.ROW_KEY)).is_equal(ceilf(strip.line_height() + 2.0 * BandsStrip.BAND_PAD_PX))


## T-302: while a terrain of the project is not available the row names it, and shows no totals.
func test_a_terrain_that_is_not_available_stands_in_place_of_the_totals() -> void:
	var result := volumes(true)
	result["stale_reason"] = {"key": "corridor.terrain_not_available", "message": "", "args": {"name": "ground"}}
	var groups := VolumesBand.text_groups(result, 400.0)
	assert_array(Array(groups[0] as PackedStringArray)).is_equal(["No volumes", "the terrain 'ground' is not available"])
	assert_array(Array(groups[1] as PackedStringArray)).is_equal(["Revision 7 (stale)"])

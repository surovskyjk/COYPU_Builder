extends GdUnitTestSuite
## The sheet canvas (T-221 A, contract 2; criteria 1 to 3). The draw list of a recorded composition (`shared/golden/sheet_composition.json`,
## written by the backend) holds one entry per path, text and image with the coordinates as received, each viewport's entries under a
## child clipped to its frame; the rotated text and the image sit where the SVG writer puts them; the text widths match the composer's
## within 0.05 mm (`sheet_text.json`); pan and most zooms issue nothing again; and an A1 sheet of 200 000 points is drawn first within
## 500 ms and panned and zoomed at 16 ms a frame.

const _FONT_DIR := "../backend/packages/io-drawings/src/coypu_io_drawings/fonts"
const _WIDTH_TOL_MM := 0.05
const _COORD_TOL_MM := 1e-4
const _SVG_TOL_MM := 1e-3
const _ANGLE_TOL := 1e-4
const _DENSE_POINTS := 200000
const _DENSE_PER_PATH := 100
const _FIRST_DRAW_BUDGET_MS := 500.0
const _FRAME_BUDGET_MS := 16.0
const _FRAME_SAMPLES := 64
const _FIRST_DRAW_SAMPLES := 5


static func _font(face: String) -> FontFile:
	var file := "NotoSans-Regular.ttf" if face == "regular" else "NotoSans-Bold.ttf"
	var path := ProjectSettings.globalize_path("res://").path_join(_FONT_DIR).path_join(file).simplify_path()
	return SheetsSession.font_from_bytes(FileAccess.get_file_as_bytes(path))


static func _fonts() -> Dictionary:
	return {"regular": _font("regular"), "bold": _font("bold")}


## The golden composition as [method SheetsSession.held_of] gives it.
static func _golden_held() -> Dictionary:
	var golden := GoldenLoader.load_golden("sheet_composition")
	var points := PackedFloat32Array()
	for point: Variant in golden["points"]:
		points.append(float(point[0]))
		points.append(float(point[1]))
	var images: Array[PackedByteArray] = []
	for encoded: Variant in golden["images"]:
		images.append(Marshalls.base64_to_raw(String(encoded)))
	return {"result": golden["composition"], "points": points, "images": images}


func _canvas(held: Dictionary, area := Vector2(1000.0, 700.0)) -> SheetCanvas:
	var canvas := SheetCanvas.new()
	canvas.size = area
	add_child(canvas)
	auto_free(canvas)
	canvas.set_fonts(_fonts())
	canvas.set_composition(held)
	return canvas


func _entries(draw_list: Dictionary, kind: String) -> int:
	var count := 0
	for group: Dictionary in (draw_list["groups"] as Dictionary).values():
		count += (group[kind] as Array).size()
	return count


# --- criterion 1: fidelity --------------------------------------------------------------------------------------------

func test_the_draw_list_holds_one_entry_per_path_text_and_image_with_the_received_coordinates() -> void:
	var held := _golden_held()
	var result: Dictionary = held["result"]
	var draw_list := SheetCanvas.build_draw_list(held)
	var height := float(result["paper"][1])
	assert_int(_entries(draw_list, "paths")).is_equal((result["paths"] as Array).size())
	assert_int(_entries(draw_list, "texts")).is_equal((result["texts"] as Array).size())
	assert_int(_entries(draw_list, "images")).is_equal((result["images"] as Array).size())
	assert_int(int(draw_list["points"])).is_equal(held["points"].size() / 2)
	# Every path, in the wire's order within its group, holds its points as received, y flipped once.
	var points: PackedFloat32Array = held["points"]
	var offset := 0
	var seen := {}
	for path: Dictionary in result["paths"]:
		var group_id := String(path["viewport"]) if path["viewport"] != null else SheetCanvas.PAPER_GROUP
		var index := int(seen.get(group_id, 0))
		seen[group_id] = index + 1
		var entry: Dictionary = draw_list["groups"][group_id]["paths"][index]
		var drawn: PackedVector2Array = entry["points"]
		assert_int(drawn.size()).is_equal(int(path["count"]))
		for i in drawn.size():
			var x := points[2 * (offset + i)]
			var y := points[2 * (offset + i) + 1]
			assert_float(drawn[i].x).is_equal_approx(x, _COORD_TOL_MM)
			assert_float(drawn[i].y).is_equal_approx(height - y, _COORD_TOL_MM)
		assert_float(float(entry["width_mm"])).is_equal_approx(float(path["width_mm"]), 1e-9)
		offset += int(path["count"])
	for text: Dictionary in result["texts"]:
		var found := false
		for entry: Dictionary in draw_list["groups"][SheetCanvas.PAPER_GROUP]["texts"]:
			if entry["text"] == text["text"]:
				found = true
				assert_float((entry["origin"] as Vector2).x).is_equal_approx(float(text["origin"][0]), _COORD_TOL_MM)
				assert_float((entry["origin"] as Vector2).y).is_equal_approx(height - float(text["origin"][1]), _COORD_TOL_MM)
				assert_float(float(entry["em_mm"])).is_equal_approx(float(text["em_mm"]), 1e-9)
		assert_bool(found).append_failure_message(String(text["text"])).is_true()


func test_each_viewports_items_sit_under_a_child_whose_clip_is_the_viewports_frame() -> void:
	var held := _golden_held()
	var result: Dictionary = held["result"]
	var canvas := _canvas(held)
	var height := float(result["paper"][1])
	assert_int((result["viewports"] as Array).size()).is_greater_equal(2)
	for viewport: Dictionary in result["viewports"]:
		var id := String(viewport["id"])
		var clip := canvas.clip_node(id)
		assert_object(clip).append_failure_message(id).is_not_null()
		assert_bool(clip.clip_contents).append_failure_message(id).is_true()
		var rect: Array = viewport["rect"]
		var frame := Rect2(float(rect[0]), height - float(rect[1]) - float(rect[3]), float(rect[2]), float(rect[3]))
		assert_vector(clip.position).is_equal_approx(frame.position, Vector2(1e-4, 1e-4))
		assert_vector(clip.size).is_equal_approx(frame.size, Vector2(1e-4, 1e-4))
		var layer := canvas.layer_node(id)
		assert_object(layer.get_parent()).is_same(clip)
		# The layer draws in paper millimetres: its origin is the paper's.
		assert_vector(clip.position + layer.position).is_equal_approx(Vector2.ZERO, Vector2(1e-4, 1e-4))
		var group: Dictionary = canvas.draw_list()["groups"][id]
		assert_int((group["paths"] as Array).size() + (group["images"] as Array).size()).is_greater(0)
	# The image of the first viewport is drawn by that viewport's clipped layer, not by the paper.
	var image: Dictionary = result["images"][0]
	assert_int((canvas.draw_list()["groups"][String(image["viewport"])]["images"] as Array).size()).is_equal(1)
	assert_int((canvas.draw_list()["groups"][SheetCanvas.PAPER_GROUP]["images"] as Array).size()).is_equal(0)
	assert_object(canvas.layer_node(SheetCanvas.PAPER_GROUP).get_parent()).is_same(canvas.paper_node())


## F370: a composition shown again frees the old clips and their layers at once, so no layer is left an orphan until the frame ends.
func test_a_new_composition_frees_the_old_clips_and_layers_at_once() -> void:
	var held := _golden_held()
	var canvas := _canvas(held)
	var old: Array[Control] = []
	for viewport: Dictionary in held["result"]["viewports"]:
		old.append(canvas.clip_node(String(viewport["id"])))
		old.append(canvas.layer_node(String(viewport["id"])))
	old.append(canvas.layer_node(SheetCanvas.PAPER_GROUP))
	var orphans_before := get_tree().root.get_orphan_node_ids().size()
	canvas.set_composition(held)
	for node: Control in old:
		assert_bool(is_instance_valid(node)).is_false()
	assert_int(get_tree().root.get_orphan_node_ids().size()).is_equal(orphans_before)
	assert_int(canvas.paper_node().get_child_count()).is_equal((held["result"]["viewports"] as Array).size() + 1)


func test_a_rotated_text_and_the_image_quad_sit_where_the_svg_writer_puts_them() -> void:
	var golden := GoldenLoader.load_golden("sheet_composition")
	var draw_list := SheetCanvas.build_draw_list(_golden_held())
	var svg_texts := {}
	for item: Dictionary in golden["svg"]["texts"]:
		svg_texts[item["text"]] = item
	var rotated := 0
	for entry: Dictionary in draw_list["groups"][SheetCanvas.PAPER_GROUP]["texts"]:
		var svg: Dictionary = svg_texts[entry["text"]]
		assert_float((entry["origin"] as Vector2).x).is_equal_approx(float(svg["x"]), _SVG_TOL_MM)
		assert_float((entry["origin"] as Vector2).y).is_equal_approx(float(svg["y"]), _SVG_TOL_MM)
		# The canvas turns a text by −rotation (y down), as the SVG's rotate() in degrees does.
		assert_float(-float(entry["rotation"])).is_equal_approx(deg_to_rad(float(svg["rotate_deg"])), _ANGLE_TOL)
		if float(entry["rotation"]) != 0.0:
			rotated += 1
	assert_int(rotated).is_greater_equal(1)
	var matrix: Array = golden["svg"]["images"][0]["matrix"]
	var image_id := String(golden["composition"]["images"][0]["viewport"])
	var quad: PackedVector2Array = draw_list["groups"][image_id]["images"][0]["quad"]
	for corner in 4:
		var uv := SheetCanvas.IMAGE_UV[corner]
		var svg_point := Vector2(
			float(matrix[0]) * uv.x + float(matrix[2]) * uv.y + float(matrix[4]),
			float(matrix[1]) * uv.x + float(matrix[3]) * uv.y + float(matrix[5]))
		assert_vector(quad[corner]).is_equal_approx(svg_point, Vector2(_SVG_TOL_MM, _SVG_TOL_MM))


func test_the_draw_list_is_a_function_of_the_composition_alone() -> void:
	var first := SheetCanvas.build_draw_list(_golden_held())
	var second := SheetCanvas.build_draw_list(_golden_held())
	assert_str(var_to_str(first)).is_equal(var_to_str(second))


# --- criterion 2: text widths ------------------------------------------------------------------------------------------

func test_text_widths_match_the_composers_within_five_hundredths_of_a_millimetre() -> void:
	var golden := GoldenLoader.load_golden("sheet_text")
	var fonts := _fonts()
	var worst := 0.0
	var worst_case := ""
	assert_int((golden["cases"] as Array).size()).is_equal(40)
	for case: Dictionary in golden["cases"]:
		var width := SheetsSession.text_width_mm(fonts[String(case["face"])], String(case["text"]), float(case["em_mm"]))
		var difference := absf(width - float(case["width_mm"]))
		if difference > worst:
			worst = difference
			worst_case = "%s (%s)" % [case["text"], case["face"]]
		assert_float(difference).append_failure_message("%s %s: %.4f against %.4f" % [case["text"], case["face"], width, float(case["width_mm"])]).is_less_equal(_WIDTH_TOL_MM)
	print("criterion 2: the largest width difference is %.5f mm, %s" % [worst, worst_case])


func test_the_font_has_kerning_and_ligatures_off() -> void:
	var font := _font("regular")
	var server := TextServerManager.get_primary_interface()
	assert_int(int(font.opentype_feature_overrides.get(server.name_to_tag("kern"), -1))).is_equal(0)
	assert_int(int(font.opentype_feature_overrides.get(server.name_to_tag("liga"), -1))).is_equal(0)
	assert_bool(font.multichannel_signed_distance_field).is_true()


# --- pan and zoom ------------------------------------------------------------------------------------------------------

func test_pan_and_a_zoom_within_the_thresholds_issue_nothing_again() -> void:
	var canvas := _canvas(_golden_held())
	canvas.fit()
	await get_tree().process_frame
	var issued := canvas.issue_count()
	canvas.pan_by(Vector2(40.0, -25.0))
	canvas.pan_by(Vector2(-3.0, 7.0))
	assert_int(canvas.issue_count()).is_equal(issued)
	assert_vector(canvas.paper_node().position).is_equal(canvas.pan())
	# A zoom that crosses no threshold changes the transform only.
	var thresholds := SheetCanvas.zoom_thresholds(canvas.draw_list())
	var zoom := canvas.zoom()
	var next := INF
	for threshold: float in thresholds:
		if threshold > zoom:
			next = minf(next, threshold)
	var factor := minf(1.01, (next / zoom + 1.0) * 0.5) if is_finite(next) else 1.01
	canvas.zoom_about(Vector2(300.0, 200.0), factor)
	assert_int(canvas.issue_count()).is_equal(issued)
	assert_vector(canvas.paper_node().scale).is_equal_approx(Vector2(canvas.zoom(), canvas.zoom()), Vector2(1e-9, 1e-9))
	# Crossing a threshold issues the items again.
	canvas.set_view(thresholds[0] * 0.5, canvas.pan())
	var low_issue := canvas.issue_count()
	canvas.set_view(thresholds[thresholds.size() - 1] * 2.0, canvas.pan())
	assert_int(canvas.issue_count()).is_greater(low_issue)


func test_the_wheel_zooms_about_the_pointer() -> void:
	var canvas := _canvas(_golden_held())
	canvas.fit()
	var pointer := Vector2(420.0, 310.0)
	var paper_point := (pointer - canvas.pan()) / canvas.zoom()
	var wheel := InputEventMouseButton.new()
	wheel.button_index = MOUSE_BUTTON_WHEEL_UP
	wheel.pressed = true
	wheel.position = pointer
	canvas._gui_input(wheel)
	assert_float(canvas.zoom()).is_greater(0.0)
	assert_vector(canvas.pan() + paper_point * canvas.zoom()).is_equal_approx(pointer, Vector2(1e-3, 1e-3))


func test_the_middle_button_and_space_with_the_left_button_pan() -> void:
	var canvas := _canvas(_golden_held())
	canvas.fit()
	var start := canvas.pan()
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_MIDDLE
	press.pressed = true
	canvas._gui_input(press)
	var motion := InputEventMouseMotion.new()
	motion.relative = Vector2(15.0, -6.0)
	canvas._gui_input(motion)
	assert_vector(canvas.pan()).is_equal_approx(start + Vector2(15.0, -6.0), Vector2(1e-6, 1e-6))
	press.pressed = false
	canvas._gui_input(press)
	canvas._gui_input(motion)
	assert_vector(canvas.pan()).is_equal_approx(start + Vector2(15.0, -6.0), Vector2(1e-6, 1e-6))
	var space := InputEventKey.new()
	space.keycode = KEY_SPACE
	space.pressed = true
	canvas._gui_input(space)
	var left := InputEventMouseButton.new()
	left.button_index = MOUSE_BUTTON_LEFT
	left.pressed = true
	canvas._gui_input(left)
	canvas._gui_input(motion)
	assert_vector(canvas.pan()).is_equal_approx(start + Vector2(30.0, -12.0), Vector2(1e-6, 1e-6))


func test_fit_frames_the_paper_in_the_fit_area_and_actual_size_follows_the_dpi() -> void:
	var canvas := _canvas(_golden_held())
	var area := Rect2(200.0, 40.0, 600.0, 500.0)
	canvas.set_fit_area(func() -> Rect2: return area)
	canvas.fit()
	var paper := canvas.paper_size() * canvas.zoom()
	var shown := Rect2(canvas.pan(), paper)
	assert_bool(area.grow(0.01).encloses(shown)).is_true()
	assert_float(minf(area.size.x - paper.x, area.size.y - paper.y)).is_equal_approx(2.0 * SheetCanvas.FIT_MARGIN_PX, 1e-3)
	assert_float(SheetCanvas.actual_size_zoom(96.0, 1.0)).is_equal_approx(96.0 / 25.4, 1e-12)
	assert_float(SheetCanvas.actual_size_zoom(144.0, 2.0)).is_equal_approx(144.0 / 25.4 / 2.0, 1e-12)


func test_texts_below_one_and_a_half_pixels_are_skipped_and_thin_lines_drawn_one_pixel_wide() -> void:
	var held := _golden_held()
	var canvas := _canvas(held)
	var smallest_em := INF
	var largest_em := 0.0
	var widest := 0.0
	for text: Dictionary in held["result"]["texts"]:
		smallest_em = minf(smallest_em, float(text["em_mm"]))
		largest_em = maxf(largest_em, float(text["em_mm"]))
	for path: Dictionary in held["result"]["paths"]:
		widest = maxf(widest, float(path["width_mm"]))
	canvas.set_view(SheetCanvas.MIN_TEXT_PX / largest_em * 0.9, Vector2.ZERO)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(canvas.skipped_texts()).is_equal((held["result"]["texts"] as Array).size())
	assert_int(canvas.hairlines()).is_greater(0)
	canvas.set_view(maxf(SheetCanvas.MIN_LINE_PX / widest, SheetCanvas.MIN_TEXT_PX / smallest_em) * 2.0, Vector2.ZERO)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(canvas.skipped_texts()).is_equal(0)


# --- criterion 3: performance ------------------------------------------------------------------------------------------

## A synthetic A1 sheet of `total` points in paths of `per_path`, inside one viewport, with 40 texts on the paper.
static func _dense(total: int, per_path: int) -> Dictionary:
	var paths: Array = []
	var points := PackedFloat32Array()
	points.resize(total * 2)
	var at := 0
	var path_count := total / per_path
	for path_index in path_count:
		var y0 := 30.0 + 530.0 * float(path_index) / float(path_count)
		for i in per_path:
			points[at] = 25.0 + 790.0 * float(i) / float(per_path - 1)
			points[at + 1] = y0 + 4.0 * sin(float(i) * 0.7 + float(path_index))
			at += 2
		paths.append({
			"layer": "track", "colour": "#000000", "width_mm": [0.18, 0.25, 0.35, 0.5][path_index % 4], "viewport": "vp-dense",
			"closed": false, "filled": false, "count": per_path, "key": null,
		})
	var texts: Array = []
	for index in 40:
		texts.append({
			"text": "Příčný řez %d" % index, "origin": [30.0 + 19.0 * index, 575.0], "em_mm": 3.5, "rotation": 0.0, "face": "regular",
			"colour": "#000000", "viewport": null, "key": null, "anchor": null,
		})
	var result := {
		"sheet_id": "dense", "digest": "d", "content_key": "c", "cached": false, "paper": [841.0, 594.0], "layers": [], "pens": [],
		"viewports": [{"id": "vp-dense", "kind": "plan", "rect": [20.0, 20.0, 800.0, 550.0], "scale_n": 1000, "vertical_n": null}],
		"paths": paths, "texts": texts, "images": [], "unplaced": [], "issues": [],
	}
	return {"result": result, "points": points, "images": [] as Array[PackedByteArray]}


func test_an_a1_sheet_of_200_000_points_draws_first_within_500_ms_and_pans_and_zooms_at_16_ms_a_frame() -> void:
	var held := _dense(_DENSE_POINTS, _DENSE_PER_PATH)
	var fonts := _fonts()
	var first_draws: Array = []
	var canvas: SheetCanvas
	for sample in _FIRST_DRAW_SAMPLES:
		canvas = SheetCanvas.new()
		canvas.size = Vector2(1000.0, 700.0)
		add_child(canvas)
		auto_free(canvas)
		canvas.set_fonts(fonts)
		await get_tree().process_frame
		var started := Time.get_ticks_usec()
		canvas.set_composition(held)
		canvas.fit()
		await get_tree().process_frame
		first_draws.append((Time.get_ticks_usec() - started) / 1000.0)
		if sample < _FIRST_DRAW_SAMPLES - 1:
			canvas.queue_free()
	TimingBudget.assert_within_budget(self, first_draws, _FIRST_DRAW_BUDGET_MS, "first draw of an A1 sheet of 200 000 points")
	assert_int(int(canvas.draw_list()["points"])).is_equal(_DENSE_POINTS)
	# Pans between zoom steps of the wheel, four in and four out, so that the zoom crosses a line's one-pixel threshold both ways and
	# those frames issue the 200 000 points again.
	var frames: Array = []
	var centre := canvas.size * 0.5
	var issued := canvas.issue_count()
	for step in _FRAME_SAMPLES:
		var started := Time.get_ticks_usec()
		if step % 2 == 0:
			canvas.pan_by(Vector2(9.0, -4.0) if step % 4 == 0 else Vector2(-9.0, 4.0))
		else:
			canvas.zoom_about(centre, SheetCanvas.ZOOM_STEP if (step / 8) % 2 == 0 else 1.0 / SheetCanvas.ZOOM_STEP)
		await get_tree().process_frame
		frames.append((Time.get_ticks_usec() - started) / 1000.0)
	assert_int(canvas.issue_count()).append_failure_message("the zoom steps cross no threshold").is_greater(issued)
	frames.sort()
	print("criterion 3: frames median %.2f ms, 90th percentile %.2f ms; first draw median %.1f ms" % [
		TimingBudget.median(frames), float(frames[int(0.9 * (frames.size() - 1))]), TimingBudget.median(first_draws)])
	TimingBudget.assert_within_budget(self, frames, _FRAME_BUDGET_MS, "a frame of pan and zoom on an A1 sheet of 200 000 points")

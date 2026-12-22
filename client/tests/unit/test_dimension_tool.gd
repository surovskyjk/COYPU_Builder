extends GdUnitTestSuite
## The dimension tool (T-221 B, contract 11, acceptance criterion 12's second mutant), against the stub backend of [SheetEditingFixture].
## Each click sends `drawing.pick` with the snap toggle; the paper point marked and the anchor kept are the backend's own, never ones
## the client derives from the viewport's frame. After the last point the pointer sets `offset_mm`, and a click adds the dimension with
## one `viewport.set {dimensions}`. A dimension selected by its `dim:` items is deleted, or its text overridden, the same way.

## The anchors the stub's picks answer: on a track at stations no frame transform of the click would give.
const FIRST := {"kind": "track", "track_id": "t-7", "s": 1234.5678912, "y": 0.0, "h": null}
const SECOND := {"kind": "world", "e": -742311.25, "n": -1043880.5, "h": 181.25}

var _fixture: SheetEditingFixture


func before_test() -> void:
	_fixture = SheetEditingFixture.new(get_tree())


func _send(page: SheetsPage, event: InputEvent) -> bool:
	return page.viewport_tool().handle_event(event)


func _click(page: SheetsPage, at: Vector2, alt := false) -> void:
	_send(page, SheetEditingFixture.button(at, true, false, false, alt))
	_send(page, SheetEditingFixture.button(at, false, false, false, alt))


func test_the_kinds_their_points_and_the_offset_the_pointer_gives() -> void:
	assert_int(DimensionTool.KINDS.size()).is_equal(7)
	for kind: String in DimensionTool.KINDS:
		assert_str(DimensionTool.kind_label(kind)).is_not_empty()
	assert_int(DimensionTool.points_needed("linear_aligned")).is_equal(2)
	assert_int(DimensionTool.points_needed("angle")).is_equal(3)
	assert_int(DimensionTool.points_needed("radius")).is_equal(1)
	assert_int(DimensionTool.points_needed("station")).is_equal(1)
	var papers: Array[Vector2] = [Vector2(100.0, 100.0), Vector2(140.0, 130.0)]
	# Horizontal: the pointer's height over the first point; vertical: its distance to the left of the vertical axis.
	assert_float(DimensionTool.offset_of("linear_horizontal", papers, Vector2(120.0, 112.0))).is_equal_approx(12.0, 1e-9)
	assert_float(DimensionTool.offset_of("linear_vertical", papers, Vector2(93.0, 112.0))).is_equal_approx(7.0, 1e-9)
	# Aligned: across p1 → p2 (3-4-5), positive to its left.
	assert_float(DimensionTool.offset_of("linear_aligned", papers, Vector2(100.0 - 3.0, 100.0 + 4.0))).is_equal_approx(5.0, 1e-9)
	assert_float(DimensionTool.offset_of("offset", papers, Vector2(100.0 + 3.0, 100.0 - 4.0))).is_equal_approx(-5.0, 1e-9)
	assert_float(DimensionTool.offset_of("radius", papers, Vector2(106.0, 108.0))).is_equal_approx(10.0, 1e-9)
	assert_float(DimensionTool.offset_of("station", papers, Vector2(106.0, 108.0))).is_equal(0.0)
	var line := DimensionTool.line_points(papers, Vector2(1.0, 0.0), 12.0)
	assert_vector(line[0]).is_equal_approx(Vector2(100.0, 112.0), Vector2(1e-9, 1e-9))
	assert_vector(line[1]).is_equal_approx(Vector2(140.0, 112.0), Vector2(1e-9, 1e-9))


func test_ids_keys_and_the_params_of_an_add_a_removal_and_a_text() -> void:
	var dimensions: Array = [{"id": "d1", "kind": "radius"}, {"id": "d7", "kind": "angle"}, {"id": "mine", "kind": "station"}]
	assert_str(DimensionTool.next_id(dimensions)).is_equal("d8")
	assert_str(DimensionTool.next_id([])).is_equal("d1")
	assert_dict(DimensionTool.of_key("dim:v1:d3")).is_equal({"viewport": "v1", "id": "d3"})
	assert_dict(DimensionTool.of_key("station:v1:k")).is_empty()
	assert_dict(DimensionTool.of_key(null)).is_empty()
	var added := DimensionTool.add_params("s-1", "v1", dimensions, {"kind": "station", "points": [FIRST], "offset_mm": 0.0, "text": null})
	assert_int((added["dimensions"] as Array).size()).is_equal(4)
	assert_str(String(added["dimensions"][3]["id"])).is_equal("d8")
	assert_int(dimensions.size()).is_equal(3)
	var removed := DimensionTool.removed_params("s-1", "v1", dimensions, "d7")
	assert_array(removed["dimensions"]).is_equal([{"id": "d1", "kind": "radius"}, {"id": "mine", "kind": "station"}])
	var text := DimensionTool.text_params("s-1", "v1", dimensions, "d1", "  <> m  ")
	assert_str(String(text["dimensions"][0]["text"])).is_equal("<> m")
	assert_object(DimensionTool.text_params("s-1", "v1", text["dimensions"], "d1", "")["dimensions"][0]["text"]).is_null()


## Criterion 12, the second mutant: the anchors are the backend's, kept as they came, and the marked point is the backend's paper point.
func test_each_click_picks_and_keeps_the_backends_anchor_and_paper_point_unchanged() -> void:
	var tool := DimensionTool.new()
	tool.start("linear_aligned")
	var asked: Array[Dictionary] = []
	var answers: Array[Dictionary] = [
		{"anchor": FIRST, "snapped": "key_point", "paper": [101.25, 99.5]},
		{"anchor": SECOND, "snapped": null, "paper": [150.0, 130.0]},
	]
	var requester := func(method: String, params: Dictionary) -> IpcEnvelope:
		asked.append({"method": method, "params": params})
		await get_tree().process_frame
		return SheetEditingFixture.envelope("res", answers.pop_front())
	await tool.pick(requester, "s-1", "v1", Vector2(100.0, 100.0), true)
	await tool.pick(requester, "s-1", "v1", Vector2(149.0, 131.0), false)
	assert_dict(asked[0]).is_equal({"method": "drawing.pick", "params": {
		"sheet_id": "s-1", "viewport_id": "v1", "x_mm": 100.0, "y_mm": 100.0, "snap": true, "radius_mm": 2.0}})
	assert_bool(bool(asked[1]["params"]["snap"])).is_false()
	assert_array(tool.picked_anchors()).is_equal([FIRST, SECOND])
	assert_vector(tool.picked_papers()[0]).is_equal(Vector2(101.25, 99.5))
	assert_bool(tool.needs_offset()).is_true()
	tool.track_pointer(Vector2(101.25, 109.5))
	var placed := tool.placed()
	assert_str(String(placed["kind"])).is_equal("linear_aligned")
	assert_array(placed["points"]).is_equal([FIRST, SECOND])
	assert_float(float(placed["points"][0]["s"])).is_equal(1234.5678912)
	assert_object(placed["text"]).is_null()
	# A refused pick adds nothing.
	tool.restart()
	var refusal := func(_method: String, _params: Dictionary) -> IpcEnvelope:
		return SheetEditingFixture.envelope("err", {}, {"code": "E_INVALID_PARAMS", "message": "drawing.pick_kind"})
	await tool.pick(refusal, "s-1", "v1", Vector2(100.0, 100.0), true)
	assert_array(tool.picked_anchors()).is_empty()


func test_an_aligned_dimension_is_placed_with_two_picks_and_one_viewport_set() -> void:
	var page := await _fixture.page(self)
	_fixture.picks = [
		{"anchor": FIRST, "snapped": "key_point", "paper": [61.25, 339.5]},
		{"anchor": SECOND, "snapped": "line", "paper": [301.0, 340.25]},
	]
	page.dimension_menu().id_pressed.emit(SheetsPage.DIMENSION_FIRST + DimensionTool.KINDS.find("linear_aligned"))
	var tool := page.viewport_tool()
	assert_bool(page.is_arranging()).is_true()
	assert_str(tool.dimension_tool().current_kind()).is_equal("linear_aligned")
	assert_str(page.arrange_hint().text).contains("Aligned")
	_click(page, Vector2(60.0, 340.0))
	assert_bool(await _fixture.wait(func() -> bool: return tool.dimension_tool().picked_anchors().size() == 1)).is_true()
	# Alt picks without the snap.
	_click(page, Vector2(300.0, 341.0), true)
	assert_bool(await _fixture.wait(func() -> bool: return tool.dimension_tool().needs_offset())).is_true()
	assert_int(_fixture.of("drawing.pick").size()).is_equal(2)
	assert_bool(bool(_fixture.of("drawing.pick")[0]["params"]["snap"])).is_true()
	assert_bool(bool(_fixture.of("drawing.pick")[1]["params"]["snap"])).is_false()
	assert_int(_fixture.of("viewport.set").size()).is_equal(0)
	_send(page, SheetEditingFixture.motion(Vector2(200.0, 362.0)))
	for i in 5:
		_send(page, SheetEditingFixture.motion(Vector2(200.0, 362.0 + i)))
	assert_int(_fixture.of("viewport.set").size()).is_equal(0)
	_click(page, Vector2(200.0, 366.0))
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("viewport.set").size() == 1)).is_true()
	var params: Dictionary = _fixture.of("viewport.set")[0]["params"]
	assert_array(params.keys()).contains_exactly_in_any_order(["sheet_id", "viewport_id", "dimensions"])
	var dimensions: Array = params["dimensions"]
	assert_int(dimensions.size()).is_equal(2)
	assert_str(String(dimensions[0]["id"])).is_equal("d1")
	var added: Dictionary = dimensions[1]
	assert_str(String(added["id"])).is_equal("d2")
	assert_array(added["points"]).is_equal([FIRST, SECOND])
	var expected := DimensionTool.offset_of("linear_aligned", [Vector2(61.25, 339.5), Vector2(301.0, 340.25)], Vector2(200.0, 366.0))
	assert_float(float(added["offset_mm"])).is_equal_approx(expected, 1e-9)
	# The kind stays for the next dimension; Escape ends it.
	assert_bool(await _fixture.wait(func() -> bool: return not tool.dimension_tool().needs_offset())).is_true()
	assert_str(tool.dimension_tool().current_kind()).is_equal("linear_aligned")
	tool.handle_key(SheetEditingFixture.key(KEY_ESCAPE))
	assert_bool(tool.dimension_tool().is_placing()).is_false()


func test_a_station_is_added_at_its_one_click_and_only_on_a_plan() -> void:
	var page := await _fixture.page(self)
	var tool := page.viewport_tool()
	var told: Array[String] = []
	tool.message.connect(func(text: String) -> void: told.append(text))
	_fixture.picks = [{"anchor": FIRST, "snapped": "track", "paper": [300.0, 380.0]}]
	page.start_dimension("station")
	# The notes viewport is no plan: nothing is picked.
	_click(page, Vector2(100.0, 80.0))
	await _fixture.frames(3)
	assert_int(_fixture.of("drawing.pick").size()).is_equal(0)
	assert_int(told.size()).is_equal(1)
	_click(page, Vector2(300.0, 380.0))
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("viewport.set").size() == 1)).is_true()
	var added: Dictionary = (_fixture.of("viewport.set")[0]["params"]["dimensions"] as Array)[1]
	assert_str(String(added["kind"])).is_equal("station")
	assert_array(added["points"]).is_equal([FIRST])
	assert_float(float(added["offset_mm"])).is_equal(0.0)


func test_a_dimension_selected_by_its_items_is_deleted_or_given_a_text() -> void:
	var page := await _fixture.page(self)
	page.set_arranging(true)
	var tool := page.viewport_tool()
	# On the dimension's line, inside v1: the dimension is selected, not the frame.
	_click(page, Vector2(110.0, 320.5))
	assert_dict(tool.selection()).is_equal({"kind": "dimension", "viewport": "v1", "id": "d1"})
	await tool.set_dimension_text("v1", "d1", "<> m")
	var texted: Array = _fixture.of("viewport.set")[0]["params"]["dimensions"]
	assert_str(String(texted[0]["text"])).is_equal("<> m")
	assert_array(texted[0]["points"]).is_equal(_fixture.viewport("v1")["dimensions"][0]["points"])
	assert_bool(tool.handle_key(SheetEditingFixture.key(KEY_DELETE))).is_true()
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("viewport.set").size() == 2)).is_true()
	assert_array(_fixture.of("viewport.set")[1]["params"]["dimensions"]).is_empty()
	# Its menu offers the text and the deletion.
	page.open_context({"kind": "dimension", "viewport": "v1", "id": "d1"}, Vector2(100.0, 100.0))
	assert_str(page.context_menu().get_item_text(0)).is_equal("Dimension text…")
	assert_str(page.context_menu().get_item_text(1)).is_equal("Delete dimension")
	page.context_menu().hide()

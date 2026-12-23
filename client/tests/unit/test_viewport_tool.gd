extends GdUnitTestSuite
## Arrange mode on the Sheets page (T-221 B, contract 8, the revised Part B points 2 and 4, acceptance criteria 6, 7 and 12), against the
## stub backend of [SheetEditingFixture]. A click selects the topmost frame under the pointer, a drag moves or resizes only the outline,
## and the release sends one `viewport.set {rect}`. A click without a drag sends nothing, Escape cancels, and edges snap within 3 mm,
## else to 5 mm (Shift 1 mm, Alt none). Delete confirms naming the viewport, New viewport drags a rectangle with its target from the
## sheet, the menu holds the mode, and the mode ends when the page hides.

var _fixture: SheetEditingFixture


func before_test() -> void:
	_fixture = SheetEditingFixture.new(get_tree())


func _arranged() -> SheetsPage:
	var page := await _fixture.page(self)
	page.set_arranging(true)
	return page


func _send(page: SheetsPage, event: InputEvent) -> bool:
	return page.viewport_tool().handle_event(event)


## A drag with the left button from `from` to `to` (paper mm) through `steps` moves.
func _drag(page: SheetsPage, from: Vector2, to: Vector2, steps := 6, shift := false, alt := false) -> void:
	_send(page, SheetEditingFixture.button(from, true, false, shift, alt))
	for step in range(1, steps + 1):
		_send(page, SheetEditingFixture.motion(from.lerp(to, float(step) / steps), shift, alt))
	_send(page, SheetEditingFixture.button(to, false, false, shift, alt))


func _rect_sets() -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for entry: Dictionary in _fixture.of("viewport.set"):
		if (entry["params"] as Dictionary).has("rect"):
			found.append(entry)
	return found


# --- pure ---------------------------------------------------------------------------------------------------------------

func test_the_topmost_frame_under_the_pointer_is_hit_first() -> void:
	var frames := ViewportTool.frames_of(SheetEditingFixture.compose_result())
	assert_int(frames.size()).is_equal(4)
	# The legend v3 lies over the plan v1 and comes after it on the wire, so it is hit first.
	assert_str(ViewportTool.frame_at(frames, Vector2(150.0, 400.0))).is_equal("v3")
	assert_str(ViewportTool.frame_at(frames, Vector2(60.0, 400.0))).is_equal("v1")
	assert_str(ViewportTool.frame_at(frames, Vector2(40.0, 300.0))).is_equal("v1")
	assert_str(ViewportTool.frame_at(frames, Vector2(460.0, 400.0))).is_equal("")


func test_a_frame_snaps_to_another_frames_edge_within_3_mm_and_steps_1_mm_with_shift() -> void:
	var composition := SheetEditingFixture.compose_result()
	var lines := ViewportTool.snap_lines(composition, "v2")
	var start := Rect2(480.0, 300.0, 200.0, 120.0)
	# v2's left edge dragged to 442.6 lies 2.6 mm from v1's right edge (440): it snaps to it (criterion 7).
	var near := ViewportTool.dragged_rect(start, ViewportTool.MOVE, Vector2(-37.4, 0.0), lines, ViewportTool.grid_step(false, false))
	assert_float(near.position.x).is_equal_approx(440.0, 1e-9)
	assert_float(near.size.x).is_equal_approx(200.0, 1e-9)
	# 3.4 mm away it does not: it takes the 5 mm grid.
	var far := ViewportTool.dragged_rect(start, ViewportTool.MOVE, Vector2(-36.6, 0.0), lines, ViewportTool.grid_step(false, false))
	assert_float(far.position.x).is_equal_approx(445.0, 1e-9)
	# Away from every edge, the position steps by 5 mm, by 1 mm with Shift, and is not snapped with Alt.
	var free := Vector2(12.4, 0.0)
	assert_float(ViewportTool.dragged_rect(start, ViewportTool.MOVE, free, lines, ViewportTool.grid_step(false, false)).position.x).is_equal_approx(490.0, 1e-9)
	assert_float(ViewportTool.dragged_rect(start, ViewportTool.MOVE, free, lines, ViewportTool.grid_step(true, false)).position.x).is_equal_approx(492.0, 1e-9)
	assert_float(ViewportTool.dragged_rect(start, ViewportTool.MOVE, free, lines, ViewportTool.grid_step(false, true)).position.x).is_equal_approx(492.4, 1e-4)
	# The sheet frame's and the title block's edges are snapped to too; the dragged frame's own are not.
	assert_bool(Array(lines["x"]).has(10.0)).is_true()
	assert_bool(Array(lines["x"]).has(600.0)).is_true()
	assert_bool(Array(lines["y"]).has(90.0)).is_true()
	assert_bool(Array(lines["x"]).has(680.0)).is_false()


func test_a_resize_moves_one_edge_snapped_and_keeps_the_least_size() -> void:
	var lines := {"x": PackedFloat64Array([440.0]), "y": PackedFloat64Array()}
	var start := Rect2(480.0, 300.0, 200.0, 120.0)
	var wider := ViewportTool.dragged_rect(start, &"r", Vector2(21.3, 0.0), lines, 5.0)
	assert_float(wider.position.x).is_equal_approx(480.0, 1e-9)
	assert_float(wider.end.x).is_equal_approx(700.0, 1e-9)
	var lower := ViewportTool.dragged_rect(start, &"bl", Vector2(-38.0, -11.0), lines, 5.0)
	assert_float(lower.position.x).is_equal_approx(440.0, 1e-9)
	assert_float(lower.position.y).is_equal_approx(290.0, 1e-9)
	assert_float(lower.end.y).is_equal_approx(420.0, 1e-9)
	var crushed := ViewportTool.dragged_rect(start, &"t", Vector2(0.0, -500.0), lines, 5.0)
	assert_float(crushed.size.y).is_equal_approx(ViewportTool.MIN_SIZE_MM, 1e-9)


func test_a_new_viewport_targets_the_alignment_or_the_first_plans_middle() -> void:
	var sheet := SheetEditingFixture.sheet_record()
	var design := SheetEditingFixture.ALIGNMENT.duplicate()
	var rect := Rect2(250.0, 150.0, 120.0, 80.0)
	var plan := ViewportTool.new_viewport("plan", rect, sheet, design)
	assert_dict(plan["target"]).is_equal({"kind": "alignment_range", "alignment_id": "a-1", "s_from": 1000.0, "s_to": 3500.0})
	assert_array(plan["rect"]).is_equal([250.0, 150.0, 120.0, 80.0])
	var profile := ViewportTool.new_viewport("profile", rect, sheet, design)
	assert_int(int(profile["vertical_n"])).is_equal(ViewportTool.PROFILE_VERTICAL_N)
	# The sheet's first plan draws 1200 to 1800: a section is at its middle.
	var section := ViewportTool.new_viewport("cross_section", rect, sheet, design)
	assert_dict(section["target"]).is_equal({"kind": "stations", "alignment_id": "a-1", "stations": [1500.0]})
	# Without a plan on the sheet, the alignment's middle.
	var bare := {"viewports": []}
	assert_dict(ViewportTool.new_viewport("cross_section", rect, bare, design)["target"]).is_equal(
		{"kind": "stations", "alignment_id": "a-1", "stations": [2250.0]})
	assert_dict(ViewportTool.new_viewport("notes", rect, bare, {})["options"]).is_equal({"text": ""})
	assert_dict(ViewportTool.new_viewport("legend", rect, bare, {})["target"]).is_equal({"kind": "none"})
	# A table lists the design's elements whole, or without a design the set's sheets; a key plan needs nothing (T-284).
	var table := ViewportTool.new_viewport("table", rect, sheet, design)
	assert_dict(table["target"]).is_equal({"kind": "alignment_range", "alignment_id": "a-1", "s_from": 1000.0, "s_to": 3500.0})
	assert_dict(table["options"]).is_equal({"source": "alignment_elements"})
	assert_dict(ViewportTool.new_viewport("table", rect, bare, {})["options"]).is_equal({"source": "sheets"})
	assert_dict(ViewportTool.new_viewport("key_plan", rect, bare, {})["target"]).is_equal({"kind": "none"})
	# A plan needs a design.
	assert_dict(ViewportTool.new_viewport("plan", rect, bare, {})).is_empty()
	# The selected alignment wins, then the one of the sheet's first plan.
	var other := {"alignment_id": "a-2", "name": "Siding", "design": true, "station_start": 0.0, "station_end": 100.0}
	var designs: Array[Dictionary] = [other, design]
	assert_str(String(ViewportTool.chosen_alignment(sheet, designs, "a-2")["alignment_id"])).is_equal("a-2")
	assert_str(String(ViewportTool.chosen_alignment(sheet, designs, "")["alignment_id"])).is_equal("a-1")


# --- the page -----------------------------------------------------------------------------------------------------------

func test_edit_sheet_holds_the_arrange_mode_the_dimension_kinds_and_the_new_viewport_kinds() -> void:
	var page := await _fixture.page(self)
	var menu := page.edit_button().get_popup()
	var arrange := menu.get_item_index(SheetsPage.EDIT_ARRANGE)
	assert_bool(menu.is_item_checkable(arrange)).is_true()
	assert_bool(menu.is_item_checked(arrange)).is_false()
	assert_bool(page.is_arranging()).is_false()
	assert_str(menu.get_item_text(4)).is_equal("Dimension")
	assert_object(menu.get_item_submenu_node(4)).is_same(page.dimension_menu())
	assert_int(page.dimension_menu().item_count).is_equal(7)
	assert_int(page.new_viewport_menu().item_count).is_equal(9)
	assert_str(page.new_viewport_menu().get_item_text(0)).is_equal("Plan")
	menu.id_pressed.emit(SheetsPage.EDIT_ARRANGE)
	assert_bool(page.is_arranging()).is_true()
	assert_bool(menu.is_item_checked(arrange)).is_true()
	assert_bool(page.arrange_hint().is_visible_in_tree()).is_true()
	assert_str(page.arrange_hint().text).contains("Arrange")
	# The hint lies above the strip and under the fit area, neither on the paper nor on the toolbar (F426).
	var above := page.above_strip_area()
	var hint := _hint_rect(page)
	assert_bool(above.encloses(hint)).append_failure_message("the hint %s above the strip %s" % [hint, above]).is_true()
	assert_bool(page.canvas_fit_area().intersects(hint)).is_false()
	for window: Window in [page.context_menu(), page.viewport_confirm_dialog(), page.dimension_prompt(), page.dimension_menu()]:
		assert_bool(page.windows().has(window)).is_true()
	menu.id_pressed.emit(SheetsPage.EDIT_ARRANGE)
	assert_bool(page.is_arranging()).is_false()
	assert_bool(page.arrange_hint().is_visible_in_tree()).is_false()


func _hint_rect(page: SheetsPage) -> Rect2:
	var card := page.arrange_hint().get_parent_control()
	return Rect2(card.position, card.size)


func _paper_rect(page: SheetsPage) -> Rect2:
	return Rect2(page.canvas().pan(), page.canvas().paper_size() * page.canvas().zoom())


func test_the_hint_does_not_cover_a_fitted_sheet_at_1280_px_and_a_zoomed_view_stays() -> void:
	var page := await _fixture.page(self)
	page.set_free_area(func() -> Rect2: return Rect2(0.0, 0.0, 1200.0, 700.0))
	page.size = Vector2(1200.0, 700.0)
	await get_tree().process_frame
	await get_tree().process_frame
	page.canvas().fit()
	var whole := _paper_rect(page)
	page.set_arranging(true)
	var paper := _paper_rect(page)
	assert_bool(paper.intersects(_hint_rect(page))).append_failure_message("the paper %s, the hint %s" % [paper, _hint_rect(page)]).is_false()
	assert_bool(page.canvas_fit_area().encloses(paper)).is_true()
	# Another step's hint, of one line, leaves the paper where it is.
	page.start_dimension("aligned")
	assert_that(_paper_rect(page)).is_equal(paper)
	page.set_arranging(false)
	assert_vector(_paper_rect(page).position).is_equal_approx(whole.position, Vector2(0.01, 0.01))
	assert_vector(_paper_rect(page).size).is_equal_approx(whole.size, Vector2(0.01, 0.01))
	page.canvas().zoom_in()
	var zoomed := _paper_rect(page)
	page.set_arranging(true)
	assert_that(_paper_rect(page)).is_equal(zoomed)


func test_the_mode_is_off_by_default_and_ends_when_the_page_hides() -> void:
	var page := await _fixture.page(self)
	var tool := page.viewport_tool()
	# Off, a click on a frame selects nothing and is left to the canvas.
	assert_bool(_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), true))).is_false()
	assert_dict(tool.selection()).is_empty()
	assert_int(tool.mouse_filter).is_equal(Control.MOUSE_FILTER_IGNORE)
	page.set_arranging(true)
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), true))
	assert_str(String(tool.selection().get("id", ""))).is_equal("v2")
	page.visible = false
	await _fixture.frames(1)
	assert_bool(page.is_arranging()).is_false()
	assert_dict(tool.selection()).is_empty()
	assert_bool(page.edit_button().get_popup().is_item_checked(page.edit_button().get_popup().get_item_index(SheetsPage.EDIT_ARRANGE))).is_false()
	page.visible = true
	await _fixture.frames(1)
	assert_bool(page.is_arranging()).is_false()


func test_a_click_selects_the_topmost_frame_and_moves_nothing() -> void:
	var page := await _arranged()
	var tool := page.viewport_tool()
	_send(page, SheetEditingFixture.button(Vector2(150.0, 400.0), true))
	_send(page, SheetEditingFixture.button(Vector2(150.0, 400.0), false))
	assert_dict(tool.selection()).is_equal({"kind": "frame", "id": "v3"})
	# A jitter below the drag threshold is still a click. Alt is held so that no snap would hide a move back onto the grid.
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), true, false, false, true))
	_send(page, SheetEditingFixture.motion(Vector2(601.5, 360.0), false, true))
	_send(page, SheetEditingFixture.button(Vector2(602.0, 361.0), false, false, false, true))
	assert_dict(tool.selection()).is_equal({"kind": "frame", "id": "v2"})
	await _fixture.frames(4)
	assert_int(_fixture.of("viewport.set").size()).is_equal(0)


func test_a_drag_sends_one_viewport_set_at_the_release_and_none_while_it_moves() -> void:
	var page := await _arranged()
	var tool := page.viewport_tool()
	var from := Vector2(600.0, 360.0)
	_send(page, SheetEditingFixture.button(from, true))
	for step in range(1, 13):
		_send(page, SheetEditingFixture.motion(from + Vector2(step * 1.03, 0.0), true))
		await _fixture.frames(1)
		assert_int(_fixture.of("viewport.set").size()).append_failure_message("after move %d" % step).is_equal(0)
	assert_bool(tool.is_dragging()).is_true()
	assert_float(tool.dragged().position.x).is_equal_approx(492.0, 1e-9)
	_send(page, SheetEditingFixture.button(from + Vector2(12.4, 0.0), false, false, true))
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("viewport.set").size() == 1)).is_true()
	await _fixture.frames(3)
	var sets := _rect_sets()
	assert_int(sets.size()).is_equal(1)
	assert_dict(sets[0]["params"]).is_equal({"sheet_id": "s-1", "viewport_id": "v2", "rect": [492.0, 300.0, 200.0, 120.0]})


func test_a_frame_dragged_near_another_snaps_to_its_edge() -> void:
	var page := await _arranged()
	_drag(page, Vector2(600.0, 360.0), Vector2(562.6, 361.2))
	assert_bool(await _fixture.wait(func() -> bool: return _rect_sets().size() == 1)).is_true()
	assert_array(_rect_sets()[0]["params"]["rect"]).is_equal([440.0, 300.0, 200.0, 120.0])


func test_a_handle_resizes_the_selected_frame() -> void:
	var page := await _arranged()
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), true))
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), false))
	# The right edge's handle of v2, at (680, 360).
	_drag(page, Vector2(680.0, 360.0), Vector2(701.3, 362.0))
	assert_bool(await _fixture.wait(func() -> bool: return _rect_sets().size() == 1)).is_true()
	assert_array(_rect_sets()[0]["params"]["rect"]).is_equal([480.0, 300.0, 220.0, 120.0])


func test_escape_cancels_a_drag_and_nothing_is_sent() -> void:
	var page := await _arranged()
	var tool := page.viewport_tool()
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), true))
	_send(page, SheetEditingFixture.motion(Vector2(640.0, 380.0)))
	assert_bool(tool.is_dragging()).is_true()
	assert_bool(tool.handle_key(SheetEditingFixture.key(KEY_ESCAPE))).is_true()
	assert_bool(tool.is_dragging()).is_false()
	_send(page, SheetEditingFixture.button(Vector2(640.0, 380.0), false))
	await _fixture.frames(4)
	assert_int(_fixture.of("viewport.set").size()).is_equal(0)
	# The selection stays; a second Escape clears it.
	assert_str(String(tool.selection().get("id", ""))).is_equal("v2")
	tool.handle_key(SheetEditingFixture.key(KEY_ESCAPE))
	assert_dict(tool.selection()).is_empty()


func test_a_double_click_opens_the_frames_options() -> void:
	var page := await _arranged()
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), true))
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), false))
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), true, true))
	assert_bool(await _fixture.wait(func() -> bool: return page.options_dialog().visible)).is_true()
	assert_str(String(page.options_dialog().chosen_viewport().get("id", ""))).is_equal("v2")
	page.options_dialog().hide()


func test_delete_asks_naming_the_viewport_and_then_sends_viewport_delete() -> void:
	var page := await _arranged()
	var tool := page.viewport_tool()
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), true))
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), false))
	assert_bool(tool.handle_key(SheetEditingFixture.key(KEY_DELETE))).is_true()
	var confirm := page.viewport_confirm_dialog()
	assert_bool(confirm.visible).is_true()
	assert_str(confirm.dialog_text).contains("v2 · Plan 1:200")
	await _fixture.frames(2)
	assert_int(_fixture.of("viewport.delete").size()).is_equal(0)
	confirm.confirmed.emit()
	confirm.hide()
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("viewport.delete").size() == 1)).is_true()
	assert_dict(_fixture.of("viewport.delete")[0]["params"]).is_equal({"sheet_id": "s-1", "viewport_id": "v2"})


func test_new_viewport_drags_a_rectangle_and_adds_a_plan_of_the_alignment() -> void:
	var page := await _fixture.page(self)
	page.new_viewport_menu().id_pressed.emit(SheetsPage.NEW_VIEWPORT_FIRST)
	var tool := page.viewport_tool()
	assert_bool(page.is_arranging()).is_true()
	assert_str(tool.adding_kind()).is_equal("plan")
	assert_str(page.arrange_hint().text).contains("Plan")
	_drag(page, Vector2(251.2, 151.0), Vector2(372.0, 229.4))
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("viewport.add").size() == 1)).is_true()
	var params: Dictionary = _fixture.of("viewport.add")[0]["params"]
	var viewport: Dictionary = params["viewport"]
	assert_str(String(viewport["kind"])).is_equal("plan")
	assert_array(viewport["rect"]).is_equal([250.0, 150.0, 120.0, 80.0])
	assert_dict(viewport["target"]).is_equal({"kind": "alignment_range", "alignment_id": "a-1", "s_from": 1000.0, "s_to": 3500.0})
	assert_str(tool.adding_kind()).is_equal("")
	assert_bool(await _fixture.wait(func() -> bool: return tool.selection().get("id", "") == "v5")).is_true()
	# A cross-section lies at the middle of the sheet's first plan; a drag too small is refused with a sentence.
	page.start_add_viewport("cross_section")
	_drag(page, Vector2(300.0, 200.0), Vector2(304.0, 203.0))
	await _fixture.frames(3)
	assert_int(_fixture.of("viewport.add").size()).is_equal(1)
	page.start_add_viewport("cross_section")
	_drag(page, Vector2(300.0, 200.0), Vector2(360.0, 260.0))
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("viewport.add").size() == 2)).is_true()
	assert_dict(_fixture.of("viewport.add")[1]["params"]["viewport"]["target"]).is_equal(
		{"kind": "stations", "alignment_id": "a-1", "stations": [1500.0]})


func test_new_viewport_notes_opens_the_options_of_the_notes_added() -> void:
	var page := await _fixture.page(self)
	page.start_add_viewport("notes")
	_drag(page, Vector2(250.0, 150.0), Vector2(370.0, 230.0))
	assert_bool(await _fixture.wait(func() -> bool: return page.options_dialog().visible)).is_true()
	assert_str(String(page.options_dialog().chosen_viewport().get("id", ""))).is_equal("v5")
	page.options_dialog().hide()


func test_a_right_click_on_a_label_offers_hide_and_reset() -> void:
	var page := await _arranged()
	var on_label := SheetEditingFixture.LABEL_ORIGIN + Vector2(3.0, 1.0)
	_send(page, SheetEditingFixture.button(on_label, true, false, false, false, MOUSE_BUTTON_RIGHT))
	var menu := page.context_menu()
	assert_bool(menu.visible).is_true()
	assert_int(menu.item_count).is_equal(2)
	assert_str(menu.get_item_text(0)).is_equal("Hide label")
	assert_str(menu.get_item_text(1)).is_equal("Reset label")
	menu.hide()
	page.run_context(SheetsPage.CONTEXT_HIDE_LABEL)
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("viewport.set").size() == 1)).is_true()
	var overrides: Dictionary = _fixture.of("viewport.set")[0]["params"]["label_overrides"]
	assert_dict(overrides[SheetEditingFixture.LABEL_KEY]).is_equal({"hidden": true, "offset_mm": null, "rotation_rad": null})
	assert_bool(overrides.has("other:v1:x")).is_true()
	# A frame's menu offers its options and its deletion.
	_send(page, SheetEditingFixture.button(Vector2(600.0, 360.0), true, false, false, false, MOUSE_BUTTON_RIGHT))
	assert_str(menu.get_item_text(0)).is_equal("Viewport options…")
	assert_str(menu.get_item_text(1)).is_equal("Delete viewport…")
	menu.hide()


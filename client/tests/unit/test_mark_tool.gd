extends GdUnitTestSuite
## Revision clouds, detail callouts and notes on the Sheets page (T-284, contract 4 and acceptance criterion 3), against the stub backend
## of [SheetEditingFixture]. A drag draws a mark; a cloud is sent at once, a callout and a note after the dialog; a drag moves a mark, or
## its text alone; Delete removes it. Every edit is one `sheet.set {marks}` holding all the sheet's marks.

const CLOUD := {"id": "m1", "kind": "cloud", "at": [305.0, 254.0], "rect": [250.0, 200.0, 50.0, 50.0], "point": null, "text": "",
	"shape": "rect", "target_sheet": null, "target_viewport": null}
const NOTE := {"id": "m2", "kind": "note", "at": [520.0, 200.0], "rect": null, "point": [480.0, 180.0], "text": "Remove first",
	"shape": "rect", "target_sheet": null, "target_viewport": null}

var _fixture: SheetEditingFixture


func before_test() -> void:
	_fixture = SheetEditingFixture.new(get_tree())


## A page whose sheet holds a cloud `m1` and a note `m2`, composed as `coypu_drafting.annotate.marks` keys their items.
func _marked() -> SheetsPage:
	_fixture.sheet["marks"] = [CLOUD.duplicate(true), NOTE.duplicate(true)]
	var result: Dictionary = _fixture.composition["result"]
	var flat := Array(_fixture.composition["points"])
	for entry: Array in [["mark:m1:outline", [Vector2(250.0, 200.0), Vector2(300.0, 200.0), Vector2(300.0, 250.0), Vector2(250.0, 250.0)], true],
			["mark:m2:leader", [Vector2(480.0, 180.0), Vector2(518.0, 200.0)], false]]:
		for point: Vector2 in entry[1]:
			flat.append_array([point.x, point.y])
		(result["paths"] as Array).append({"layer": "annotation", "colour": "#000000", "width_mm": 0.35, "viewport": null, "closed": entry[2],
			"filled": false, "count": (entry[1] as Array).size(), "key": entry[0]})
	_fixture.composition["points"] = PackedFloat32Array(flat)
	(result["texts"] as Array).append({"text": "Remove first", "origin": [520.0, 199.0], "em_mm": 3.5, "rotation": 0.0, "face": "regular",
		"colour": "#000000", "viewport": null, "key": "mark:m2:text", "anchor": null})
	var page := await _fixture.page(self)
	page.set_arranging(true)
	return page


func _drag(page: SheetsPage, from: Vector2, to: Vector2) -> void:
	page.viewport_tool().handle_event(SheetEditingFixture.button(from, true))
	for step in range(1, 7):
		page.viewport_tool().handle_event(SheetEditingFixture.motion(from.lerp(to, step / 6.0)))
	page.viewport_tool().handle_event(SheetEditingFixture.button(to, false))


func _sent_marks(index: int) -> Array:
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("sheet.set").size() == index + 1)).is_true()
	return _fixture.of("sheet.set")[index]["params"]["marks"]


func test_a_drag_makes_the_mark_and_an_edit_keeps_the_others() -> void:
	var cloud := MarkTool.drawn("cloud", Vector2(300.0, 250.0), Vector2(250.0, 200.0))
	assert_array(cloud["rect"]).is_equal([250.0, 200.0, 50.0, 50.0])
	assert_array(cloud["at"]).is_equal([309.0, 255.0])
	assert_dict(MarkTool.drawn("cloud", Vector2.ZERO, Vector2(50.0, 3.0))).is_empty()
	assert_str(String(MarkTool.drawn("callout_circle", Vector2.ZERO, Vector2(50.0, 30.0))["shape"])).is_equal("circle")
	var note := MarkTool.drawn("note", Vector2(10.0, 10.0), Vector2(10.5, 10.0))
	assert_array(note["point"]).is_equal([10.0, 10.0])
	assert_array(note["at"]).is_equal([22.0, 20.0])
	# The ids run on past the largest, so a removed mark's id is not given again while a later one stands.
	assert_str(MarkTool.next_id([{"id": "m7"}, {"id": "other"}])).is_equal("m8")
	var marks := [CLOUD, NOTE]
	var changed := MarkTool.with_mark(marks, MarkTool.moved(CLOUD, "outline", Vector2(10.0, -5.0)))
	assert_array(changed[0]["rect"]).is_equal([260.0, 195.0, 50.0, 50.0])
	assert_array(changed[0]["at"]).is_equal([315.0, 249.0])
	assert_dict(changed[1]).is_equal(NOTE)
	assert_array(CLOUD["rect"]).is_equal([250.0, 200.0, 50.0, 50.0])
	assert_array(MarkTool.moved(NOTE, "text", Vector2(10.0, 0.0))["point"]).is_equal([480.0, 180.0])
	assert_array(MarkTool.without_mark(marks, "m1")).is_equal([NOTE])
	assert_dict(MarkTool.of_key("mark:m1:outline")).is_equal({"id": "m1", "part": "outline"})
	for key: Variant in [null, "dim:v1:d1", "mark:m1", "mark::text"]:
		assert_dict(MarkTool.of_key(key)).is_empty()


func test_edit_sheet_offers_the_marks_and_a_cloud_is_sent_as_drawn() -> void:
	var page := await _fixture.page(self)
	var menu := page.edit_button().get_popup()
	assert_str(menu.get_item_text(5)).is_equal("Mark")
	assert_object(menu.get_item_submenu_node(5)).is_same(page.mark_menu())
	assert_int(page.mark_menu().item_count).is_equal(MarkTool.KINDS.size())
	page.mark_menu().id_pressed.emit(SheetsPage.MARK_FIRST)
	assert_bool(page.is_arranging()).is_true()
	assert_str(page.viewport_tool().marking_kind()).is_equal("cloud")
	assert_str(page.arrange_hint().text).contains("Drag a rectangle")
	# Drawn over the plan v1: the drag draws the mark and moves no frame.
	_drag(page, Vector2(60.0, 380.0), Vector2(160.0, 440.0))
	assert_array(await _sent_marks(0)).is_equal([{"id": "m1", "kind": "cloud", "rect": [60.0, 380.0, 100.0, 60.0], "at": [169.0, 445.0], "text": ""}])
	assert_int(_fixture.of("viewport.set").size()).is_equal(0)
	assert_str(page.viewport_tool().marking_kind()).is_empty()


func test_a_rectangle_too_small_and_escape_draw_no_mark() -> void:
	var page := await _fixture.page(self)
	page.start_mark("callout_rect")
	_drag(page, Vector2(60.0, 380.0), Vector2(160.0, 382.0))
	await _fixture.frames(3)
	assert_bool(page.mark_dialog().visible).is_false()
	page.start_mark("cloud")
	page.viewport_tool().handle_key(SheetEditingFixture.key(KEY_ESCAPE))
	assert_str(page.viewport_tool().marking_kind()).is_empty()
	assert_bool(page.is_arranging()).is_true()
	assert_int(_fixture.of("sheet.set").size()).is_equal(0)


func test_a_note_and_a_callout_are_asked_for_before_they_are_sent() -> void:
	var page := await _fixture.page(self)
	page.start_mark("note")
	_drag(page, Vector2(480.0, 180.0), Vector2(520.0, 200.0))
	var dialog := page.mark_dialog()
	assert_bool(await _fixture.wait(func() -> bool: return dialog.visible)).is_true()
	assert_int(_fixture.of("sheet.set").size()).is_equal(0)
	assert_bool(dialog.sheet_choice().visible).is_false()
	dialog.note_edit().text = "Remove first"
	dialog.confirmed.emit()
	dialog.hide()
	var marks := await _sent_marks(0)
	assert_str(String(marks[0]["text"])).is_equal("Remove first")
	assert_array(marks[0]["point"]).is_equal([480.0, 180.0])
	page.start_mark("callout_circle")
	_drag(page, Vector2(60.0, 380.0), Vector2(160.0, 440.0))
	assert_bool(await _fixture.wait(func() -> bool: return dialog.visible)).is_true()
	assert_bool(dialog.note_edit().visible).is_false()
	# The sheets of the set are listed; the viewports are the chosen sheet's.
	assert_int(dialog.sheet_choice().item_count).is_equal(2)
	assert_bool(dialog.viewport_choice().disabled).is_true()
	dialog.sheet_choice().select(1)
	dialog.sheet_choice().item_selected.emit(1)
	assert_bool(await _fixture.wait(func() -> bool: return dialog.viewport_choice().item_count == 5)).is_true()
	dialog.viewport_choice().select(2)
	dialog.name_edit().text = "A"
	dialog.confirmed.emit()
	dialog.hide()
	marks = await _sent_marks(1)
	assert_int(marks.size()).is_equal(2)
	assert_dict(marks[1]).is_equal({"id": "m2", "kind": "callout", "rect": [60.0, 380.0, 100.0, 60.0], "at": [174.0, 448.0], "text": "A",
		"shape": "circle", "target_sheet": "s-1", "target_viewport": "v2"})


func test_a_mark_is_moved_by_its_outline_whole_and_by_its_text_alone() -> void:
	var page := await _marked()
	_drag(page, Vector2(250.0, 225.0), Vector2(270.0, 215.0))
	var marks := await _sent_marks(0)
	assert_array(marks[0]["rect"]).is_equal([270.0, 190.0, 50.0, 50.0])
	assert_array(marks[0]["at"]).is_equal([325.0, 244.0])
	assert_dict(marks[1]).is_equal(NOTE)
	assert_dict(page.viewport_tool().selection()).is_equal({"kind": "mark", "id": "m1", "part": "outline"})
	_drag(page, Vector2(525.0, 200.0), Vector2(535.0, 210.0))
	marks = await _sent_marks(1)
	assert_array(marks[1]["point"]).is_equal([480.0, 180.0])
	assert_array(marks[1]["at"]).is_equal([530.0, 210.0])


func test_delete_removes_the_selected_mark_and_the_context_menu_edits_it() -> void:
	var page := await _marked()
	page.viewport_tool().handle_event(SheetEditingFixture.button(Vector2(525.0, 200.0), true, false, false, false, MOUSE_BUTTON_RIGHT))
	assert_str(page.context_menu().get_item_text(0)).is_equal("Edit mark…")
	assert_str(page.context_menu().get_item_text(1)).is_equal("Delete mark")
	page.context_menu().hide()
	page.run_context(SheetsPage.CONTEXT_EDIT_MARK)
	var dialog := page.mark_dialog()
	assert_bool(await _fixture.wait(func() -> bool: return dialog.visible)).is_true()
	assert_str(dialog.note_edit().text).is_equal("Remove first")
	dialog.note_edit().text = "Remove last"
	dialog.confirmed.emit()
	dialog.hide()
	var marks := await _sent_marks(0)
	assert_str(String(marks[1]["text"])).is_equal("Remove last")
	assert_int(marks.size()).is_equal(2)
	# The note stays selected after its edit, and Delete removes it alone.
	assert_bool(page.viewport_tool().handle_key(SheetEditingFixture.key(KEY_DELETE))).is_true()
	marks = await _sent_marks(1)
	assert_int(marks.size()).is_equal(1)
	assert_str(String(marks[0]["id"])).is_equal("m1")
	assert_int(_fixture.of("viewport.delete").size()).is_equal(0)


func test_a_double_click_on_a_mark_asks_what_it_says() -> void:
	var page := await _marked()
	page.viewport_tool().handle_event(SheetEditingFixture.button(Vector2(250.0, 225.0), true, true))
	assert_bool(await _fixture.wait(func() -> bool: return page.mark_dialog().visible)).is_true()
	assert_bool(page.mark_dialog().revision_edit().visible).is_true()
	assert_bool(page.options_dialog().visible).is_false()
	page.mark_dialog().hide()

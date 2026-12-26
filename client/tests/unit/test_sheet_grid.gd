extends GdUnitTestSuite
## The table widget (T-311 B, criterion 3) on a model of its own that knows no timetables: moving, ranges, typing, the clipboard's text, a
## refused text, filling, and that only the cells in sight are drawn.


## A table of texts; "bad" is no value, and "+n" adds to a number.
class Texts:
	extends SheetModel

	var cells := {}
	var size_ := Vector2i(6, 5)
	var most := Vector2i(8, 6)
	var fixed := Vector2i(1, 1)
	var applied: Array = []
	var dropped: Array = []
	var columns_gone: Array = []

	func rows() -> int:
		return size_.y

	func columns() -> int:
		return size_.x

	func max_rows() -> int:
		return most.y

	func max_columns() -> int:
		return most.x

	func frozen_rows() -> int:
		return fixed.y

	func frozen_columns() -> int:
		return fixed.x

	func column_width(column: int) -> float:
		return 100.0 if column == 0 else 50.0

	func text(cell: Vector2i) -> String:
		return cells.get(cell, "")

	func is_editable(cell: Vector2i) -> bool:
		return cell.x > 0

	func problem(_cell: Vector2i, typed: String) -> String:
		return "It is bad." if typed == "bad" else ""

	func is_relative(typed: String) -> bool:
		return typed.begins_with("+") and typed.substr(1).is_valid_int()

	func shifted(cell: Vector2i, typed: String) -> String:
		return str(text(cell).to_int() + typed.to_int()) if text(cell).is_valid_int() else ""

	func apply(edits: Array) -> void:
		applied.append(edits)
		for edit: Array in edits:
			cells[edit[0]] = edit[1]
			size_ = size_.max(edit[0] + Vector2i.ONE)
		changed.emit(false)

	func remove_columns(from: int, to: int) -> bool:
		columns_gone = [from, to]
		return from > 0

	func can_drag(_row: int) -> bool:
		return true

	func can_drop(from: int, to: int, at: int) -> bool:
		return at < from or at > to

	func drop(from: int, to: int, at: int) -> void:
		dropped = [from, to, at]


var _model: Texts
var _grid: SheetGrid


func before_test() -> void:
	_model = Texts.new()
	_grid = auto_free(SheetGrid.new())
	_grid.size = Vector2(320.0, 100.0)
	add_child(_grid)
	_grid.set_model(_model)
	_grid.grab_focus()


func _key(code: Key, unicode := 0, ctrl := false, shift := false) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = code
	event.unicode = unicode
	event.ctrl_pressed = ctrl
	event.shift_pressed = shift
	event.pressed = true
	return event


## A key goes where the focus is: into the open editor, else to the grid.
func _press(code: Key, unicode := 0, ctrl := false, shift := false) -> void:
	get_viewport().push_input(_key(code, unicode, ctrl, shift))


func _type(text: String) -> void:
	for i in text.length():
		_press(KEY_NONE, text.unicode_at(i))


func test_the_keys_move_the_cursor_and_choose_a_range() -> void:
	assert_that(_grid.cursor()).is_equal(Vector2i(1, 1))  # the first cell that is not fixed
	_press(KEY_RIGHT)
	_press(KEY_DOWN)
	assert_that(_grid.cursor()).is_equal(Vector2i(2, 2))
	_press(KEY_RIGHT, 0, false, true)
	_press(KEY_DOWN, 0, false, true)
	assert_that(_grid.selection()).is_equal(Rect2i(2, 2, 2, 2))
	_press(KEY_HOME)
	assert_that(_grid.selection()).is_equal(Rect2i(0, 3, 1, 1))
	_press(KEY_A, 0, true)
	assert_that(_grid.selection()).is_equal(Rect2i(0, 0, 6, 5))
	# Ctrl and an arrow go to the end of the filled cells, then on to the edge of the table.
	for x in [1, 2, 3]:
		_model.cells[Vector2i(x, 1)] = "x"
	_grid.go_to(Vector2i(1, 1))
	_press(KEY_RIGHT, 0, true)
	assert_that(_grid.cursor()).is_equal(Vector2i(3, 1))
	_press(KEY_RIGHT, 0, true)
	assert_that(_grid.cursor()).is_equal(Vector2i(5, 1))


func test_typing_enter_tab_and_escape_work_as_in_a_spreadsheet() -> void:
	_type("63")
	assert_bool(_grid.is_editing()).is_true()
	assert_str(_grid.editor().text).is_equal("63")
	_press(KEY_TAB)
	assert_str(_model.text(Vector2i(1, 1))).is_equal("63")
	_type("7")
	_press(KEY_ENTER)
	# Enter goes to the next row, under the cell the row of Tabs began in.
	assert_that(_grid.cursor()).is_equal(Vector2i(1, 2))
	assert_str(_model.text(Vector2i(2, 1))).is_equal("7")
	_type("9")
	_press(KEY_ESCAPE)
	assert_bool(_grid.is_editing()).is_false()
	assert_str(_model.text(Vector2i(1, 2))).is_empty()
	# F2 changes the text that is there; an arrow inside moves the caret, and ends a text begun by typing.
	_grid.go_to(Vector2i(1, 1))
	_press(KEY_F2)
	assert_str(_grid.editor().text).is_equal("63")
	_press(KEY_LEFT)
	assert_bool(_grid.is_editing()).is_true()
	_press(KEY_ESCAPE)
	_type("5")
	_press(KEY_RIGHT)
	assert_bool(_grid.is_editing()).is_false()
	assert_str(_model.text(Vector2i(1, 1))).is_equal("5")
	assert_that(_grid.cursor()).is_equal(Vector2i(2, 1))
	assert_int(_model.applied.size()).is_equal(3)


func test_a_refused_text_stays_marked_and_never_reaches_the_model() -> void:
	_type("bad")
	_press(KEY_ENTER)
	var cell := Vector2i(1, 1)
	assert_array(_model.applied).is_empty()
	assert_str(_grid.text_of(cell)).is_equal("bad")
	assert_str(_grid.reason_of(cell)).is_equal("It is bad.")
	# The good cells of a paste are stored, the wrong ones are marked beside them.
	_grid.go_to(Vector2i(2, 1))
	_grid.paste_text("1\tbad\n2\t3")
	assert_array(_model.applied).has_size(1)
	assert_int(_grid.wrong_count()).is_equal(2)
	assert_str(_model.text(Vector2i(3, 2))).is_equal("3")
	assert_str(_model.text(Vector2i(3, 1))).is_empty()
	_grid.go_to(cell)
	_type("8")
	_press(KEY_ENTER)
	assert_int(_grid.wrong_count()).is_equal(1)
	assert_str(_model.text(cell)).is_equal("8")


func test_a_paste_is_one_change_and_a_copy_reads_back() -> void:
	_grid.paste_text("a\tb\r\nc\td\r\n")
	assert_array(_model.applied).has_size(1)
	assert_that(_grid.selection()).is_equal(Rect2i(1, 1, 2, 2))
	assert_str(_grid.copy_text()).is_equal("a\tb\nc\td")
	# One text fills the range; a range that is a multiple of what was copied takes it as many times.
	_grid.select_range(Vector2i(1, 3), Vector2i(3, 4))
	_grid.paste_text("z")
	for x in [1, 2, 3]:
		assert_str(_model.text(Vector2i(x, 3)) + _model.text(Vector2i(x, 4))).is_equal("zz")
	_grid.select_range(Vector2i(1, 1), Vector2i(4, 2))
	_grid.paste_text("a\tb\nc\td")
	assert_str(_model.text(Vector2i(3, 1)) + _model.text(Vector2i(4, 2))).is_equal("ad")
	# Past the end the table grows as far as the model lets it, and the rest is told.
	var told: Array = []
	_grid.message.connect(func(text: String) -> void: told.append(text))
	_grid.go_to(Vector2i(5, 1))
	_grid.paste_text("1\t2\t3\t4")
	assert_str(_model.text(Vector2i(7, 1))).is_equal("3")
	assert_array(told).has_size(1)
	_grid.go_to(Vector2i(1, 1))
	_grid.clear_selection()
	assert_str(_model.text(Vector2i(1, 1))).is_empty()


func test_the_clipboards_text_with_quotes_tabs_and_line_breaks() -> void:
	assert_array(SheetText.parse("a\t\"b\tc\"\n\"d\"\"e\"\t\"f\ng\"\n")).is_equal([PackedStringArray(["a", "b\tc"]), PackedStringArray(["d\"e", "f\ng"])])
	assert_array(SheetText.parse("6:30\n\"inch")).is_equal([PackedStringArray(["6:30"]), PackedStringArray(["\"inch"])])
	assert_array(SheetText.parse("a\tb\nc")).is_equal([PackedStringArray(["a", "b"]), PackedStringArray(["c", ""])])
	assert_array(SheetText.parse("\t5")).is_equal([PackedStringArray(["", "5"])])
	assert_array(SheetText.parse("")).is_empty()
	var rows: Array[PackedStringArray] = [PackedStringArray(["a\tb", "\"q\""]), PackedStringArray(["", "c\nd"])]
	assert_array(SheetText.parse(SheetText.format(rows))).is_equal(rows)


func test_fill_and_a_relative_text_go_over_the_range() -> void:
	_model.cells = {Vector2i(1, 1): "10", Vector2i(2, 1): "20"}
	_grid.select_range(Vector2i(1, 1), Vector2i(2, 3))
	_press(KEY_D, 0, true)
	assert_str(_model.text(Vector2i(1, 3)) + _model.text(Vector2i(2, 2))).is_equal("1020")
	_type("+5")
	_press(KEY_ENTER)
	assert_str(_model.text(Vector2i(1, 1)) + _model.text(Vector2i(2, 3))).is_equal("1525")
	assert_int(_model.applied.size()).is_equal(2)
	_grid.select_range(Vector2i(1, 1), Vector2i(4, 1))
	_press(KEY_D, 0, true)  # one row: to the right
	assert_str(_model.text(Vector2i(4, 1))).is_equal("15")
	_grid.select_range(Vector2i(1, 4), Vector2i(3, 4))
	_type("9")
	_press(KEY_ENTER, 0, true)
	assert_str(_model.text(Vector2i(1, 4)) + _model.text(Vector2i(3, 4))).is_equal("99")


func test_whole_columns_go_and_rows_are_dragged_by_their_heads() -> void:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = _grid.cell_rect(Vector2i(2, 1)).get_center() * Vector2(1.0, 0.0) + Vector2(0.0, 5.0)
	_grid._gui_input(press)
	assert_that(_grid.selection()).is_equal(Rect2i(2, 0, 1, 5))
	_press(KEY_DELETE)
	assert_array(_model.columns_gone).is_equal([2, 2])
	var head := Vector2(5.0, _grid.cell_rect(Vector2i(0, 1)).get_center().y)
	press.position = head
	_grid._gui_input(press)
	var motion := InputEventMouseMotion.new()
	motion.button_mask = MOUSE_BUTTON_MASK_LEFT
	motion.position = head + Vector2(0.0, 2.0 * SheetGrid.ROW_PX)
	_grid._gui_input(motion)
	var release := press.duplicate() as InputEventMouseButton
	release.pressed = false
	release.position = motion.position
	_grid._gui_input(release)
	assert_array(_model.dropped).is_equal([1, 1, 3])


func test_the_cell_under_a_point_with_fixed_and_scrolled_cells() -> void:
	_model.size_ = Vector2i(40, 60)
	_model.changed.emit(false)
	_grid.scroll_to(Vector2(130.0, 4.0 * SheetGrid.ROW_PX))
	for cell: Vector2i in [Vector2i(0, 0), Vector2i(0, 6), Vector2i(5, 0), Vector2i(5, 6)]:
		assert_that(_grid.cell_at(_grid.cell_rect(cell).get_center())).is_equal(cell)
	_grid.go_to(Vector2i(30, 50))
	var box := _grid.cell_rect(Vector2i(30, 50))
	assert_bool(Rect2(Vector2.ZERO, _grid.size).encloses(box)).is_true()
	assert_float(_grid.cell_rect(Vector2i(0, 50)).position.x).is_equal(_grid.cell_rect(Vector2i(0, 0)).position.x)


## 80 rows by 300 columns in a window's size: a frame draws the cells in sight only, and fast enough for 60 frames a second beside the 3D view.
func test_a_large_table_draws_what_is_in_sight_within_the_frame() -> void:
	_model.size_ = Vector2i(303, 80)
	for x in 303:
		for y in 80:
			_model.cells[Vector2i(x, y)] = "%d:%02d" % [6 + (x * 5 + y) / 60, (x * 5 + y) % 60]
	_grid.size = Vector2(1200.0, 640.0)
	_model.changed.emit(false)
	await get_tree().process_frame
	assert_int(_grid.cells_in_sight()).is_less(5 * 8 * 4 * 16)
	assert_int(_grid.cells_in_sight()).is_greater(400)
	# A step of the cursor draws no cell again, and a frame of scrolling only those that come into sight.
	var before := _grid.cells_drawn()
	_grid.go_to(_grid.cursor() + Vector2i.ONE)
	await get_tree().process_frame
	assert_int(_grid.cells_drawn()).is_equal(before)
	_grid.scroll_to(Vector2(450.0, 0.0))
	await get_tree().process_frame
	assert_int(_grid.cells_drawn() - before).is_less(400)
	var times: Array = []
	var sleep_us := OS.low_processor_usage_mode_sleep_usec
	OS.low_processor_usage_mode_sleep_usec = 1  # a headless app sleeps this long in every frame
	for frame in 100:
		var from := Time.get_ticks_usec()
		_grid.scroll_to(Vector2(130.0 * frame, 9.0 * frame))
		await get_tree().process_frame  # the frame that draws has ended
		times.append((Time.get_ticks_usec() - from) / 1000.0)
	OS.low_processor_usage_mode_sleep_usec = sleep_us
	TimingBudget.assert_within_budget(self, times, 11.0, "a frame of scrolling 80 stops by 300 trips")

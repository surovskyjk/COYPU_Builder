class_name SheetGrid
extends Control
## A table of cells that is typed into as in a spreadsheet program (T-311). It draws and changes a [SheetModel] and knows nothing of what the
## cells mean.
##
## Only the cells in sight are drawn, on tiles that move with the scrolling ([SheetPane]), and the shaped texts are kept, so a table of any
## size scrolls at the display's rate. The first rows and columns stay in place when the model says so.
##
## Keys: the arrows, Tab, Enter, Home, End, Page Up and Page Down move, with Shift they choose a range, with Ctrl the arrows go to the end of the
## filled cells. A letter or a digit starts a new text in the cell, F2 or a double click changes the text that is there, Esc leaves it. Delete
## clears, Ctrl+C, Ctrl+X and Ctrl+V exchange tab-separated text with other programs, Ctrl+D fills down (right in a range of one row), Ctrl+R
## right. Ctrl+Enter, and a text the model calls relative, go to the whole range.
##
## A text the model refuses stays in its cell in red, with the reason, and is not handed to the model.

## The cell of the cursor, or the range, is another one.
signal selection_changed()
## Something to tell the user, already translated.
signal message(text: String)
## A right click on a cell, at `at` in the grid. The cell is in the range.
signal menu_requested(cell: Vector2i, at: Vector2)
## The cells with a refused text are others.
signal wrong_changed()
## A question to answer before a paste is stored: `action` stores it.
signal asked(question: String, action: Callable)
## Ctrl+S in a cell: its text is taken over, and the project is to be saved.
signal save_wanted()

const ROW_PX := 21.0
const TITLE_PX := 20.0
const PAD_PX := 5.0
const BAR_PX := 12.0
const WHEEL_ROWS := 3.0
const EDITOR_LEAST_PX := 64.0
const DRAG_START_PX := 5.0
const MARK_PX := 6.0
const CACHE_MAX := 20000
const SELECT_COLOUR := Color(0.15, 0.39, 0.92)
const WRONG_COLOUR := Color(0.78, 0.12, 0.1)
const WARNING_COLOUR := Color(0.85, 0.5, 0.05)
const NOTE_COLOUR := Color(0.3, 0.5, 0.75)

enum Zone { NONE, CELL, COLUMN_TITLE, ROW_TITLE, CORNER }

var _model: SheetModel
var _lefts := PackedFloat64Array([0.0])  # the left edge of each column, and the right edge of the last
var _rows := 0
var _cursor := Vector2i.ZERO
var _anchor := Vector2i.ZERO
var _cursor_key: Array = []  # what the model calls the cursor's cell
var _tab_from := -1  # the column a row of Tabs began in: Enter goes back under it
var _wrong := {}  # cell -> [text, reason]
var _scroll := Vector2.ZERO
var _lines := {}  # "text|width|look" -> TextLine
var _cells_drawn := 0
var _panes: Array[SheetPane] = []  # the scrolling cells, the fixed rows, the fixed columns, the corner
var _ink := Color.BLACK
var _paper := Color.WHITE

var _editor := LineEdit.new()
var _editing := false
var _typing := false  # the text was begun by typing, so the arrows end it
var _leaving := false  # the editor lost the focus, so the grid does not take it
var _across := HScrollBar.new()
var _down := VScrollBar.new()

var _pressed := Zone.NONE
var _press_at := Vector2.ZERO
var _press_row := -1
var _dragging_rows := false
var _drop_row := -1


func _init() -> void:
	focus_mode = Control.FOCUS_ALL
	mouse_filter = Control.MOUSE_FILTER_STOP
	clip_contents = true
	custom_minimum_size = Vector2(200.0, TITLE_PX + 3.0 * ROW_PX)
	for scrolls: Vector2i in [Vector2i.ONE, Vector2i(1, 0), Vector2i(0, 1), Vector2i.ZERO]:
		_panes.append(SheetPane.new(self, scrolls))
		add_child(_panes[-1])
	for bar: ScrollBar in [_across, _down]:
		bar.focus_mode = Control.FOCUS_NONE
		add_child(bar)
	_across.value_changed.connect(func(value: float) -> void: _set_scroll(Vector2(value, _scroll.y)))
	_down.value_changed.connect(func(value: float) -> void: _set_scroll(Vector2(_scroll.x, value)))
	_editor.visible = false
	_editor.flat = false
	_editor.add_theme_constant_override(&"minimum_character_width", 0)
	_editor.gui_input.connect(_on_editor_input)
	_editor.focus_exited.connect(_on_editor_left)
	_editor.text_changed.connect(func(_text: String) -> void: _place_editor())
	add_child(_editor)
	resized.connect(_layout)
	focus_entered.connect(_redraw_range)
	focus_exited.connect(_redraw_range)
	theme_changed.connect(_on_theme_changed)


## Shows `model`; null shows nothing. The cursor goes to the first cell that is not fixed.
func set_model(model: SheetModel) -> void:
	if _model != null and _model.changed.is_connected(_on_model_changed):
		_model.changed.disconnect(_on_model_changed)
	_end_edit()
	_model = model
	_wrong.clear()
	_scroll = Vector2.ZERO
	if _model != null:
		_model.changed.connect(_on_model_changed)
	_measure()
	_cursor = _clamped(Vector2i(_model.frozen_columns(), _model.frozen_rows())) if _model != null else Vector2i.ZERO
	_anchor = _cursor
	_keep_key()
	_layout()
	redraw_cells()
	selection_changed.emit()
	wrong_changed.emit()


func model() -> SheetModel:
	return _model


func _on_model_changed(moved: bool) -> void:
	_measure()
	if moved:
		if not _wrong.is_empty():
			_wrong.clear()
			wrong_changed.emit()
		_follow(_cursor_key)
	_cursor = _clamped(_cursor)
	_anchor = _clamped(_anchor)
	_layout()
	redraw_cells()
	_keep_key()
	if moved:
		selection_changed.emit()


## Puts the cursor on the cell `key` names, at the height on the screen it had.
func _follow(key: Array) -> void:
	if key.is_empty() or columns() == 0 or _rows == 0:
		return
	var to := _model.find(key)
	if to.x < 0:
		return
	to = _clamped(to)
	if to.y >= _model.frozen_rows() and _cursor.y >= _model.frozen_rows():
		_scroll.y = maxf(_scroll.y + (to.y - _cursor.y) * ROW_PX, 0.0)
	_cursor = to
	_anchor = to


func _keep_key() -> void:
	_cursor_key = _model.key_of(_cursor) if _model != null and columns() > 0 and _rows > 0 else []


func _measure() -> void:
	_rows = _model.rows() if _model != null else 0
	_lefts = PackedFloat64Array([0.0])
	var at := 0.0
	for column in (_model.columns() if _model != null else 0):
		at += _model.column_width(column)
		_lefts.append(at)


func _on_theme_changed() -> void:
	_lines.clear()
	_read_colours()
	redraw_cells()


func _ready() -> void:
	_read_colours()


# --- the range ----------------------------------------------------------------------------------------------------------------------------

func columns() -> int:
	return _lefts.size() - 1


func rows() -> int:
	return _rows


func cursor() -> Vector2i:
	return _cursor


## The range chosen: its first cell and its size in cells.
func selection() -> Rect2i:
	var from := Vector2i(mini(_anchor.x, _cursor.x), mini(_anchor.y, _cursor.y))
	var to := Vector2i(maxi(_anchor.x, _cursor.x), maxi(_anchor.y, _cursor.y))
	return Rect2i(from, to - from + Vector2i.ONE)


## The cells of the range, row by row.
func selected_cells() -> Array[Vector2i]:
	var out: Array[Vector2i] = []
	if columns() == 0 or _rows == 0:
		return out
	var range_ := selection()
	for y in range(range_.position.y, range_.end.y):
		for x in range(range_.position.x, range_.end.x):
			out.append(Vector2i(x, y))
	return out


## Goes to `cell`; with `extend` the range runs to it from where it began.
func go_to(cell: Vector2i, extend := false) -> void:
	if columns() == 0 or _rows == 0:
		return
	_cursor = _clamped(cell)
	if not extend:
		_anchor = _cursor
	_keep_key()
	_show_cell(_cursor)
	_redraw_range()
	selection_changed.emit()


## Chooses the cells from `from` to `to`, which gets the cursor.
func select_range(from: Vector2i, to: Vector2i) -> void:
	_anchor = _clamped(from)
	go_to(to, true)


func _clamped(cell: Vector2i) -> Vector2i:
	return Vector2i(clampi(cell.x, 0, maxi(columns() - 1, 0)), clampi(cell.y, 0, maxi(_rows - 1, 0)))


func _whole_columns() -> bool:
	return _rows > 1 and selection().size.y == _rows


func _whole_rows() -> bool:
	return columns() > 1 and selection().size.x == columns()


## The next filled or empty edge from `cell` the way `step`, as Ctrl and an arrow go.
func _edge(cell: Vector2i, step: Vector2i) -> Vector2i:
	var last := _clamped(cell + step)
	if last == cell:
		return cell
	var filled := not _model.text(cell).is_empty() and not _model.text(last).is_empty()
	var at := last
	while true:
		var next := _clamped(at + step)
		if next == at:
			return at
		var has := not _model.text(next).is_empty()
		if filled and not has:
			return at
		at = next
		if not filled and has:
			return at
	return at


# --- changing -----------------------------------------------------------------------------------------------------------------------------

## The text shown in a cell: the refused one that stands there, else the model's.
func text_of(cell: Vector2i) -> String:
	return String(_wrong[cell][0]) if _wrong.has(cell) else _model.text(cell)


## Why the text in the cell was refused, or "".
func reason_of(cell: Vector2i) -> String:
	return String(_wrong[cell][1]) if _wrong.has(cell) else ""


func wrong_count() -> int:
	return _wrong.size()


## Takes `edits`, `[cell, text]` each: hands the good ones to the model as one change and marks the others. Returns how many were good.
func commit(edits: Array) -> int:
	var good: Array = []
	var was := _wrong.size()
	var refused := false
	for edit: Array in edits:
		var cell: Vector2i = edit[0]
		var typed := String(edit[1]).strip_edges()
		if not _model.is_editable(cell):
			continue
		var reason := _model.problem(cell, typed)
		if not reason.is_empty():
			_wrong[cell] = [typed, reason]
			refused = true
			continue
		_wrong.erase(cell)
		# Among others an empty text says something even where nothing stands: a pasted trip does not stop there.
		if typed != _model.edit_text(cell) or typed.is_empty() and edits.size() > 1:
			good.append([cell, typed])
	# The marks are told before the model changes: a change that moves the cells takes them away.
	if refused or was != _wrong.size():
		wrong_changed.emit()
		redraw_cells()
	if not good.is_empty():
		_model.apply(good)
	return good.size()


## The range takes `typed`: every cell its own shifted value for a relative text, else the text itself.
func fill_range(typed: String) -> void:
	var edits: Array = []
	var relative := _model.is_relative(typed)
	for cell in selected_cells():
		if not relative:
			edits.append([cell, typed])
		elif _model.is_editable(cell):
			var text := _model.shifted(cell, typed)
			if not text.is_empty():
				edits.append([cell, text])
	commit(edits)


func copy_text() -> String:
	var range_ := selection()
	var out: Array[PackedStringArray] = []
	for y in range(range_.position.y, range_.end.y):
		var row := PackedStringArray()
		for x in range(range_.position.x, range_.end.x):
			var cell := Vector2i(x, y)
			row.append(text_of(cell) if _wrong.has(cell) else _model.edit_text(cell))
		out.append(row)
	return SheetText.format(out)


## Pastes `text` from the range's first cell on. One text fills the range, and a range that is a multiple of what was copied takes it as
## many times.
func paste_text(text: String) -> void:
	var read := SheetText.parse(text)
	if read.is_empty() or columns() == 0:
		return
	var wide := read[0].size()
	if read.size() * wide > SheetText.MAX_CELLS:
		message.emit(tr("That is too much to paste at once."))
		return
	var range_ := selection()
	var placed := _model.pasted(read, range_.position)
	if placed.has("refused"):
		message.emit(String(placed["refused"]))
		return
	if not placed.is_empty():
		_ask_or_do(placed["edits"], func() -> void:
			commit(placed["edits"])
			go_to(placed["edits"][0][0])
			if not String(placed["said"]).is_empty():
				message.emit(String(placed["said"])))
		return
	var times := Vector2i.ONE
	if range_.size.x % wide == 0 and range_.size.y % read.size() == 0:
		times = Vector2i(range_.size.x / wide, range_.size.y / read.size())
	var edits: Array = []
	var left_out := 0
	for y in read.size() * times.y:
		for x in wide * times.x:
			var cell := range_.position + Vector2i(x, y)
			var typed := read[y % read.size()][x % wide].strip_edges()
			if cell.x >= _model.max_columns() or cell.y >= _model.max_rows():
				left_out += int(not typed.is_empty())
				continue
			edits.append([cell, typed])
	_ask_or_do(edits, func() -> void:
		commit(edits)
		var end := range_.position + Vector2i(wide * times.x, read.size() * times.y) - Vector2i.ONE
		select_range(range_.position, end)
		if left_out > 0:
			message.emit(tr_n("%s value did not fit into the table and was left out.", "%s values did not fit into the table and were left out.", left_out)
				% Fmt.count(left_out)))


func _ask_or_do(edits: Array, action: Callable) -> void:
	var question := _model.paste_question(edits)
	if question.is_empty():
		action.call()
	else:
		asked.emit(question, action)


func clear_selection() -> void:
	var range_ := selection()
	if _whole_columns() and _model.remove_columns(range_.position.x, range_.end.x - 1):
		return
	if _whole_rows() and _model.remove_rows(range_.position.y, range_.end.y - 1):
		return
	var edits: Array = []
	for cell in selected_cells():
		edits.append([cell, ""])
	commit(edits)


## Copies the first row of the range down over it, or its first column to the right. With one cell chosen it takes the one above, or before.
func fill(to_right: bool) -> void:
	var range_ := selection()
	var step := Vector2i.RIGHT if to_right else Vector2i.DOWN
	if (range_.size.x if to_right else range_.size.y) == 1:
		if (range_.position.x if to_right else range_.position.y) == 0:
			return
		range_ = Rect2i(range_.position - step, range_.size + step)
	var edits: Array = []
	for y in range(range_.position.y, range_.end.y):
		for x in range(range_.position.x, range_.end.x):
			var from := Vector2i(range_.position.x, y) if to_right else Vector2i(x, range_.position.y)
			if from != Vector2i(x, y):
				edits.append([Vector2i(x, y), _model.edit_text(from)])
	commit(edits)


# --- the editor in the cell ---------------------------------------------------------------------------------------------------------------

func is_editing() -> bool:
	return _editing


func editor() -> LineEdit:
	return _editor


## Opens the cell of the cursor: on `typed`, which replaces its text, or on the text it has.
func begin_edit(typed := "", replace := false) -> void:
	if _model == null or columns() == 0 or _rows == 0:
		return
	if not _model.is_editable(_cursor):
		message.emit(tr("This cell cannot be changed here."))
		return
	_show_cell(_cursor)
	_typing = replace
	_editing = true
	_editor.text = typed if replace else (text_of(_cursor) if _wrong.has(_cursor) else _model.edit_text(_cursor))
	_editor.visible = true
	_place_editor()
	_editor.grab_focus()
	_editor.edit()
	_editor.caret_column = _editor.text.length()
	if not replace:
		_editor.select_all()


## Stores the text of the editor, for the whole range with `everywhere`, and moves by `step`.
func end_edit(step := Vector2i.ZERO, everywhere := false) -> void:
	if not _editing:
		return
	var typed := _editor.text.strip_edges()
	# The next cell is found by its name after the change, since the rows may be in another order then.
	var aim := _clamped(_cursor + step)
	var next := _model.key_of(aim)
	var was := _scroll.y
	_end_edit()
	if not _leaving:
		grab_focus()
	if everywhere or _model.is_relative(typed):
		fill_range(typed)
	else:
		commit([[_cursor, typed]])
	if step != Vector2i.ZERO:
		var to := _model.find(next)
		if to.x < 0:
			to = aim
		if to.y != aim.y:
			scroll_to(Vector2(_scroll.x, was + (to.y - aim.y) * ROW_PX))
		go_to(to)


func cancel_edit() -> void:
	if _editing:
		_end_edit()
		grab_focus()


func _end_edit() -> void:
	_editing = false  # first: hiding the editor takes its focus, which would store the text again
	_editor.visible = false
	_redraw_range()


## The focus went elsewhere, and stays there.
func _on_editor_left() -> void:
	_leaving = true
	end_edit()
	_leaving = false


func _place_editor() -> void:
	if not _editing:
		return
	var box := cell_rect(_cursor)
	var font := get_theme_font(&"font", &"LineEdit")
	var needs := font.get_string_size(_editor.text, HORIZONTAL_ALIGNMENT_LEFT, -1, _font_px()).x + 4.0 * PAD_PX
	_editor.add_theme_font_size_override(&"font_size", _font_px())
	_editor.position = box.position
	_editor.size = Vector2(clampf(needs, maxf(box.size.x, EDITOR_LEAST_PX), maxf(size.x - box.position.x, EDITOR_LEAST_PX)), box.size.y)
	_editor.position.y = box.position.y - 0.5 * (_editor.size.y - box.size.y)


## Ctrl+S, which a cell that is open would keep from the app.
static func is_save_key(key: InputEventKey) -> bool:
	return key.pressed and not key.echo and key.keycode == KEY_S and key.ctrl_pressed and not (key.shift_pressed or key.alt_pressed or key.meta_pressed)


func _on_editor_input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not key.pressed:
		return
	if is_save_key(key):
		_editor.accept_event()
		end_edit()
		save_wanted.emit()
		return
	var step := Vector2i.ZERO
	var take := true
	match key.keycode:
		KEY_ENTER, KEY_KP_ENTER:
			if key.ctrl_pressed:
				end_edit(Vector2i.ZERO, true)
			else:
				step = Vector2i.UP if key.shift_pressed else Vector2i.DOWN
		KEY_TAB:
			take = not key.ctrl_pressed
			step = Vector2i.ZERO if key.ctrl_pressed else (Vector2i.LEFT if key.shift_pressed else Vector2i.RIGHT)
		KEY_ESCAPE:
			cancel_edit()
		KEY_UP:
			step = Vector2i.UP
		KEY_DOWN:
			step = Vector2i.DOWN
		KEY_LEFT:
			take = _typing
			step = Vector2i.LEFT if _typing else Vector2i.ZERO
		KEY_RIGHT:
			take = _typing
			step = Vector2i.RIGHT if _typing else Vector2i.ZERO
		_:
			take = false
	if take:
		_editor.accept_event()
	if step == Vector2i.ZERO:
		return
	if key.keycode == KEY_TAB:
		_note_tab()
		end_edit(step)
	elif key.keycode == KEY_ENTER or key.keycode == KEY_KP_ENTER:
		if _tab_from >= 0:
			step.x = _tab_from - _cursor.x
		_tab_from = -1
		end_edit(step)
	else:
		_tab_from = -1
		end_edit(step)


# --- moving -------------------------------------------------------------------------------------------------------------------------------

func _step(step: Vector2i, extend := false) -> void:
	go_to(_cursor + step, extend)


func _note_tab() -> void:
	if _tab_from < 0:
		_tab_from = _cursor.x


## Enter: the next row, under the cell a row of Tabs began in.
func _enter(step: Vector2i) -> void:
	var next := _cursor + step
	if _tab_from >= 0:
		next.x = _tab_from
	_tab_from = -1
	go_to(next)


func _gui_input(event: InputEvent) -> void:
	if event is InputEventKey:
		if handle_key(event as InputEventKey):
			accept_event()
	elif event is InputEventMouseButton:
		_on_button(event as InputEventMouseButton)
	elif event is InputEventMouseMotion:
		_on_motion(event as InputEventMouseMotion)


## Does what a key asks for; false when it is not one of the table's.
func handle_key(key: InputEventKey) -> bool:
	if not key.pressed or _model == null or columns() == 0 or _rows == 0:
		return false
	if key.ctrl_pressed and not key.alt_pressed:
		return _handle_ctrl_key(key)
	if key.alt_pressed and not key.ctrl_pressed or key.meta_pressed:
		return false
	var step := Vector2i.ZERO
	var page := maxi(int((_body().size.y) / ROW_PX) - 1, 1)
	match key.keycode:
		KEY_LEFT:
			step = Vector2i.LEFT
		KEY_RIGHT:
			step = Vector2i.RIGHT
		KEY_UP:
			step = Vector2i.UP
		KEY_DOWN:
			step = Vector2i.DOWN
		KEY_PAGEUP:
			step = Vector2i(0, -page)
		KEY_PAGEDOWN:
			step = Vector2i(0, page)
		KEY_HOME:
			step = Vector2i(-_cursor.x, 0)
		KEY_END:
			step = Vector2i(_last_filled(_cursor.y) - _cursor.x, 0)
		KEY_TAB:
			_note_tab()
			_step(Vector2i.LEFT if key.shift_pressed else Vector2i.RIGHT)
			return true
		KEY_ENTER, KEY_KP_ENTER:
			_enter(Vector2i.UP if key.shift_pressed else Vector2i.DOWN)
			return true
		KEY_F2:
			begin_edit()
			return true
		KEY_BACKSPACE:
			begin_edit("", true)
			return true
		KEY_DELETE:
			clear_selection()
			return true
		KEY_ESCAPE:
			return _escape()
		_:
			if key.unicode >= 32 and key.unicode != 127:
				begin_edit(char(key.unicode), true)
				return true
			return false
	_tab_from = -1
	_step(step, key.shift_pressed)
	return true


func _handle_ctrl_key(key: InputEventKey) -> bool:
	var step := Vector2i.ZERO
	match key.keycode:
		KEY_C, KEY_INSERT:
			DisplayServer.clipboard_set(copy_text())
			return true
		KEY_X:
			DisplayServer.clipboard_set(copy_text())
			clear_selection()
			return true
		KEY_V:
			paste_text(DisplayServer.clipboard_get())
			return true
		KEY_D:
			if key.shift_pressed:
				return false
			fill(selection().size.y == 1 and selection().size.x > 1)
			return true
		KEY_R:
			fill(true)
			return true
		KEY_A:
			_anchor = Vector2i.ZERO
			_cursor = _clamped(Vector2i(columns(), _rows))
			_redraw_range()
			selection_changed.emit()
			return true
		KEY_HOME:
			go_to(Vector2i(_model.frozen_columns(), _model.frozen_rows()), key.shift_pressed)
			return true
		KEY_END:
			go_to(Vector2i(columns() - 1, _rows - 1), key.shift_pressed)
			return true
		KEY_LEFT:
			step = Vector2i.LEFT
		KEY_RIGHT:
			step = Vector2i.RIGHT
		KEY_UP:
			step = Vector2i.UP
		KEY_DOWN:
			step = Vector2i.DOWN
		_:
			return false
	_tab_from = -1
	go_to(_edge(_cursor, step), key.shift_pressed)
	return true


## Esc: ends a drag, else takes the refused texts of the range away. False when there was neither.
func _escape() -> bool:
	if _dragging_rows:
		_end_drag()
		return true
	var had := false
	for cell in selected_cells():
		had = _wrong.erase(cell) or had
	if had:
		wrong_changed.emit()
		redraw_cells()
	return had


func _last_filled(row: int) -> int:
	for column in range(columns() - 1, -1, -1):
		if not _model.text(Vector2i(column, row)).is_empty():
			return column
	return 0


# --- the pointer --------------------------------------------------------------------------------------------------------------------------

func _on_button(button: InputEventMouseButton) -> void:
	if button.pressed:
		match button.button_index:
			MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN, MOUSE_BUTTON_WHEEL_LEFT, MOUSE_BUTTON_WHEEL_RIGHT:
				var way := -1.0 if button.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_LEFT] else 1.0
				var across := button.shift_pressed or button.button_index in [MOUSE_BUTTON_WHEEL_LEFT, MOUSE_BUTTON_WHEEL_RIGHT]
				var by := way * WHEEL_ROWS * ROW_PX * (button.factor if button.factor > 0.0 else 1.0)
				scroll_to(_scroll + (Vector2(by, 0.0) if across else Vector2(0.0, by)))
				accept_event()
				return
	if button.button_index == MOUSE_BUTTON_LEFT:
		accept_event()
		if button.pressed:
			_press(button)
		else:
			_release()
	elif button.button_index == MOUSE_BUTTON_RIGHT and button.pressed:
		accept_event()
		grab_focus()
		var cell := cell_at(button.position)
		if zone_at(button.position) in [Zone.CELL, Zone.COLUMN_TITLE, Zone.ROW_TITLE]:
			if not selection().has_point(cell):
				_choose(zone_at(button.position), cell, false)
			menu_requested.emit(cell, button.position)


func _press(button: InputEventMouseButton) -> void:
	var zone := zone_at(button.position)
	grab_focus()  # an open editor stores its text as it loses the focus
	_tab_from = -1
	if zone == Zone.NONE or columns() == 0 or _rows == 0:
		return
	var cell := cell_at(button.position)
	_pressed = zone
	_press_at = button.position
	_press_row = -1
	if button.double_click and zone == Zone.CELL:
		_pressed = Zone.NONE
		begin_edit()
		return
	if zone == Zone.ROW_TITLE and _model.can_drag(cell.y):
		_press_row = cell.y
		if _whole_rows() and selection().has_point(Vector2i(0, cell.y)) and not button.shift_pressed:
			return  # the rows chosen are about to be dragged
	_choose(zone, cell, button.shift_pressed)


func _choose(zone: Zone, cell: Vector2i, extend: bool) -> void:
	match zone:
		Zone.CELL:
			go_to(cell, extend)
		Zone.COLUMN_TITLE:
			_anchor = Vector2i(_anchor.x if extend else cell.x, _rows - 1)
			_cursor = Vector2i(cell.x, 0)
		Zone.ROW_TITLE:
			_anchor = Vector2i(columns() - 1, _anchor.y if extend else cell.y)
			_cursor = Vector2i(0, cell.y)
		Zone.CORNER:
			_anchor = Vector2i(columns() - 1, _rows - 1)
			_cursor = Vector2i.ZERO
	if zone != Zone.CELL:
		_redraw_range()
		selection_changed.emit()


func _on_motion(motion: InputEventMouseMotion) -> void:
	if (motion.button_mask & MOUSE_BUTTON_MASK_LEFT) == 0 or _pressed == Zone.NONE:
		return
	var cell := cell_at(motion.position)
	if _press_row >= 0:
		if not _dragging_rows and motion.position.distance_to(_press_at) < DRAG_START_PX:
			return
		_dragging_rows = true
		_show_cell(Vector2i(_cursor.x, cell.y))
		var range_ := selection()
		var ok := _model.can_drop(range_.position.y, range_.end.y - 1, cell.y)
		_drop_row = cell.y if ok else -1
		mouse_default_cursor_shape = Control.CURSOR_CAN_DROP if ok else Control.CURSOR_FORBIDDEN
		_redraw_range()
		return
	match _pressed:
		Zone.CELL:
			if cell != _cursor:
				go_to(cell, true)
		Zone.COLUMN_TITLE:
			_cursor = Vector2i(cell.x, 0)
			_show_cell(Vector2i(cell.x, _model.frozen_rows()))
			_redraw_range()
			selection_changed.emit()
		Zone.ROW_TITLE:
			_cursor = Vector2i(0, cell.y)
			_show_cell(Vector2i(_model.frozen_columns(), cell.y))
			_redraw_range()
			selection_changed.emit()


func _release() -> void:
	var at := _drop_row
	var range_ := selection()
	var was_dragging := _dragging_rows
	var pressed_row := _press_row
	_end_drag()
	if was_dragging:
		if at >= 0:
			_model.drop(range_.position.y, range_.end.y - 1, at)
	elif pressed_row >= 0:
		_choose(Zone.ROW_TITLE, Vector2i(0, pressed_row), Input.is_key_pressed(KEY_SHIFT))
	_pressed = Zone.NONE


func _end_drag() -> void:
	_dragging_rows = false
	_drop_row = -1
	_press_row = -1
	_pressed = Zone.NONE
	mouse_default_cursor_shape = Control.CURSOR_ARROW
	_redraw_range()


func _get_tooltip(at: Vector2) -> String:
	if zone_at(at) != Zone.CELL:
		return ""
	var cell := cell_at(at)
	return reason_of(cell) if _wrong.has(cell) else _model.tip(cell)


# --- where the cells are ------------------------------------------------------------------------------------------------------------------

func _head() -> Vector2:
	return Vector2(_model.row_title_width() if _model != null else 0.0, TITLE_PX)


## The size of the fixed rows and columns.
func _frozen() -> Vector2:
	if _model == null:
		return Vector2.ZERO
	return Vector2(_lefts[mini(_model.frozen_columns(), columns())], mini(_model.frozen_rows(), _rows) * ROW_PX)


## The part of the grid the scrolling cells are in.
func _body() -> Rect2:
	var from := _head() + _frozen()
	var to := Vector2(size.x - (BAR_PX if _down.visible else 0.0), size.y - (BAR_PX if _across.visible else 0.0))
	return Rect2(from, (to - from).max(Vector2.ZERO))


## How far the cells can be scrolled.
func scroll_limit() -> Vector2:
	return (Vector2(_lefts[-1], _rows * ROW_PX) - _frozen() - _body().size).max(Vector2.ZERO)


func scroll() -> Vector2:
	return _scroll


func scroll_to(at: Vector2) -> void:
	_set_scroll(at.clamp(Vector2.ZERO, scroll_limit()))


func _set_scroll(at: Vector2) -> void:
	if at == _scroll:
		return
	_scroll = at
	_across.set_value_no_signal(at.x)
	_down.set_value_no_signal(at.y)
	for pane in _panes:
		pane.follow()
	_place_editor()
	queue_redraw()


func cell_rect(cell: Vector2i) -> Rect2:
	var at := _head() + Vector2(_lefts[cell.x], cell.y * ROW_PX)
	if cell.x >= _model.frozen_columns():
		at.x -= _scroll.x
	if cell.y >= _model.frozen_rows():
		at.y -= _scroll.y
	return Rect2(at, Vector2(_lefts[cell.x + 1] - _lefts[cell.x], ROW_PX))


## The cell nearest to the point `at`.
func cell_at(at: Vector2) -> Vector2i:
	var from := at - _head()
	var frozen := _frozen()
	if from.x >= frozen.x:
		from.x = maxf(from.x + _scroll.x, frozen.x)
	if from.y >= frozen.y:
		from.y = maxf(from.y + _scroll.y, frozen.y)
	return _clamped(Vector2i(_column_at(from.x), floori(from.y / ROW_PX)))


func zone_at(at: Vector2) -> Zone:
	var head := _head()
	var inside := at - head
	if at.x < head.x and at.y < head.y:
		return Zone.CORNER
	var frozen := _frozen()
	var last := Vector2(_lefts[-1], _rows * ROW_PX)
	if inside.x >= frozen.x:
		last.x -= _scroll.x
	if inside.y >= frozen.y:
		last.y -= _scroll.y
	if inside.x >= last.x or inside.y >= last.y:
		return Zone.NONE
	if at.y < head.y:
		return Zone.COLUMN_TITLE
	return Zone.ROW_TITLE if at.x < head.x else Zone.CELL


func _column_at(x: float) -> int:
	return _lefts.bsearch(x, false) - 1


func _show_cell(cell: Vector2i) -> void:
	var body := _body()
	var to := _scroll
	if cell.x >= _model.frozen_columns():
		var left := _lefts[cell.x] - _frozen().x
		to.x = clampf(to.x, _lefts[cell.x + 1] - _frozen().x - body.size.x, left)
	if cell.y >= _model.frozen_rows():
		var top := cell.y * ROW_PX - _frozen().y
		to.y = clampf(to.y, top + ROW_PX - body.size.y, top)
	scroll_to(to)


func _layout() -> void:
	var all := Vector2(_lefts[-1], _rows * ROW_PX) + _head()
	var wide := all.x > size.x
	var high := all.y > size.y - (BAR_PX if wide else 0.0)
	wide = all.x > size.x - (BAR_PX if high else 0.0)
	_across.visible = wide and _model != null
	_down.visible = high and _model != null
	var body := _body()
	var limit := scroll_limit()
	_across.position = Vector2(_head().x, size.y - BAR_PX)
	_across.size = Vector2(maxf(body.end.x - _head().x, 0.0), BAR_PX)
	_across.max_value = limit.x + body.size.x
	_across.page = body.size.x
	_down.position = Vector2(size.x - BAR_PX, TITLE_PX)
	_down.size = Vector2(BAR_PX, maxf(body.end.y - TITLE_PX, 0.0))
	_down.max_value = limit.y + body.size.y
	_down.page = body.size.y
	_scroll = _scroll.clamp(Vector2.ZERO, limit)
	_across.set_value_no_signal(_scroll.x)
	_down.set_value_no_signal(_scroll.y)
	var shape := Vector2i(columns(), _rows)
	var fixed := Vector2i(mini(_model.frozen_columns(), shape.x), mini(_model.frozen_rows(), shape.y)) if _model != null else Vector2i.ZERO
	var head := _head()
	var frozen := _frozen()
	_panes[0].place(body, fixed, shape)
	_panes[1].place(Rect2(body.position.x, head.y, body.size.x, frozen.y), Vector2i(fixed.x, 0), Vector2i(shape.x, fixed.y))
	_panes[2].place(Rect2(head.x, body.position.y, frozen.x, body.size.y), Vector2i(0, fixed.y), Vector2i(fixed.x, shape.y))
	_panes[3].place(Rect2(head, frozen), Vector2i.ZERO, fixed)
	_place_editor()
	queue_redraw()


# --- drawing ------------------------------------------------------------------------------------------------------------------------------

## The cells drawn so far, for the tests: scrolling draws those that come into sight.
func cells_drawn() -> int:
	return _cells_drawn


func count_cells(amount: int) -> void:
	_cells_drawn += amount


## The cells of the tiles in sight.
func cells_in_sight() -> int:
	var out := 0
	for pane in _panes:
		out += pane.cells_in_sight() if pane.visible else 0
	return out


## The left edge of a column, from that of the first; past the last one the right edge of the table.
func left_of(column: int) -> float:
	return _lefts[clampi(column, 0, _lefts.size() - 1)]


func column_under(x: float) -> int:
	return clampi(_column_at(x), 0, maxi(columns() - 1, 0))


## The row the dragged rows would go to, or -1.
func drop_row() -> int:
	return _drop_row


func ink() -> Color:
	return _ink


func paper() -> Color:
	return _paper


func _font_px() -> int:
	return maxi(get_theme_default_font_size() - 1, 8)


func _read_colours() -> void:
	_ink = get_theme_color(&"font_color", &"Label")
	var box := get_theme_stylebox(&"normal", &"LineEdit") as StyleBoxFlat
	_paper = box.bg_color if box != null else Color.WHITE
	# A see-through field, as on a floating panel, is no ground for cells that slide under others.
	if _paper.a < 0.99:
		_paper = Color.WHITE if _ink.get_luminance() < 0.5 else Color(0.12, 0.13, 0.15)


## The cells say something else, all of them maybe.
func redraw_cells() -> void:
	for pane in _panes:
		pane.redraw_cells()
	queue_redraw()


## The range or the cursor is another one.
func _redraw_range() -> void:
	for pane in _panes:
		pane.redraw_range()
	queue_redraw()


## The ground and the heads of the columns and rows; the cells are on the panes.
func _draw() -> void:
	draw_rect(Rect2(Vector2.ZERO, size), _paper)
	if _model == null or columns() == 0:
		return
	var body := _body()
	var frozen := Vector2i(mini(_model.frozen_columns(), columns()), mini(_model.frozen_rows(), _rows))
	var first := Vector2i(maxi(_column_at(_scroll.x + _frozen().x), frozen.x), frozen.y + floori(_scroll.y / ROW_PX))
	var last := Vector2i(mini(_column_at(_scroll.x + _frozen().x + body.size.x) + 1, columns()),
		mini(frozen.y + ceili((_scroll.y + body.size.y) / ROW_PX), _rows))
	_draw_titles(first, last, frozen)


func _bottom_edge() -> float:
	return _head().y + _rows * ROW_PX - (_scroll.y if _rows > _model.frozen_rows() else 0.0)


func _draw_titles(first: Vector2i, last: Vector2i, frozen: Vector2i) -> void:
	var chosen := selection()
	var head := _head()
	var title := Color(_paper.lerp(_ink, 0.09), 1.0)
	draw_rect(Rect2(0.0, 0.0, size.x, head.y), title)
	draw_rect(Rect2(0.0, 0.0, head.x, minf(size.y, maxf(_bottom_edge(), 0.0))), title)
	for part: Vector2i in [Vector2i(first.x, last.x), Vector2i(0, frozen.x)]:
		if part.x == 0 and frozen.x > 0:
			draw_rect(Rect2(head.x, 0.0, _frozen().x, head.y), title)
		for x in range(part.x, part.y):
			var box := cell_rect(Vector2i(x, 0))
			box = Rect2(box.position.x, 0.0, box.size.x, head.y)
			_draw_title(box, _model.column_title(x), x >= chosen.position.x and x < chosen.end.x)
	draw_rect(Rect2(0.0, 0.0, head.x, head.y), title)
	for part: Vector2i in [Vector2i(first.y, last.y), Vector2i(0, frozen.y)]:
		if part.x == 0 and frozen.y > 0:
			draw_rect(Rect2(0.0, head.y, head.x, _frozen().y), title)
		for y in range(part.x, part.y):
			var box := cell_rect(Vector2i(0, y))
			_draw_title(Rect2(0.0, box.position.y, head.x, ROW_PX), _model.row_title(y), y >= chosen.position.y and y < chosen.end.y)
	draw_rect(Rect2(0.0, 0.0, head.x, head.y), title)


func _draw_title(box: Rect2, text: String, chosen: bool) -> void:
	if chosen:
		draw_rect(box, Color(SELECT_COLOUR, 0.18))
	draw_rect(box, Color(_ink, 0.16), false, 1.0)
	if not text.is_empty():
		var line := line_of(text, box.size.x - 4.0, SheetModel.LOOK_CENTRE)
		line.draw(get_canvas_item(), Vector2(box.position.x + 2.0, box.position.y + 0.5 * (box.size.y - line.get_size().y)), Color(_ink, 0.75))


## The shaped text of a cell, kept for the next time.
func line_of(text: String, width: float, look: int) -> TextLine:
	var key := "%s|%d|%d" % [text, roundi(width), look & (SheetModel.LOOK_BOLD | SheetModel.LOOK_RIGHT | SheetModel.LOOK_CENTRE)]
	var held: TextLine = _lines.get(key)
	if held != null:
		return held
	if _lines.size() >= CACHE_MAX:
		_lines.clear()
	var line := TextLine.new()
	line.add_string(text, _bold() if look & SheetModel.LOOK_BOLD else get_theme_default_font(), _font_px())
	line.width = maxf(width, 1.0)
	line.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	if look & SheetModel.LOOK_RIGHT:
		line.alignment = HORIZONTAL_ALIGNMENT_RIGHT
	elif look & SheetModel.LOOK_CENTRE:
		line.alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lines[key] = line
	return line


var _bold_font: Font


func _bold() -> Font:
	if _bold_font == null:
		var font := FontVariation.new()
		font.base_font = get_theme_default_font()
		font.variation_embolden = 0.6
		_bold_font = font
	return _bold_font

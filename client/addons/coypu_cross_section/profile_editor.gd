class_name ProfileEditor
extends VBoxContainer
## The table of a parameter that changes along the track (T-321, contracts 1 and 2), under its row: the graph ([ProfileGraph]), the value
## at the shared cursor, and one line per point with its station and its value.
##
## A field, a dropped point, *Add at the cursor*, *Add a point* and the cross each change the table once. What goes out is not a table but
## the change to make, `(points: Array) -> Variant` ([member submit]): the region applies it to the table it holds then, which another edit,
## an undo or another connection may have changed. A change finds its point by its station and value, never by its place.
##
## A command first finishes what was typed before it ([method flush]). A text the project refuses stays in its field, marked, with the
## reason under it, and is not sent again until it is changed. The rows are kept over an edit, and the focus with them; Enter goes on to
## the next field.

signal change_wanted()
signal station_picked(station: float)

const VALUE_W := 76.0
const WRONG_COLOUR := Color(0.80, 0.16, 0.14)

## Coroutine `(op: Callable, quiet: bool) -> IpcEnvelope`: applies the change `op` to the region's table and sends it. `quiet`: this node says
## the refusal itself. Null: nothing was to change.
var submit := Callable()

var _points: Array = []
var _from := 0.0
var _to := 0.0
var _unit := ""
var _like := ""
var _cursor := NAN
var _graph := ProfileGraph.new()
var _now: Label
var _whole: Button
var _table: VBoxContainer
var _hint: Label
var _at_cursor: Button
var _rows: Array[Dictionary] = []  # {box, station, value, delete, error: Control, point: {station, value}, refused: [station, value] texts}


func _init() -> void:
	name = "Profile"
	add_theme_constant_override(&"separation", 4)
	var head := HBoxContainer.new()
	head.name = "Head"
	_now = Label.new()
	_now.name = "Now"
	_now.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_now.clip_text = true
	_now.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_now.mouse_filter = Control.MOUSE_FILTER_PASS
	_now.theme_type_variation = &"HintLabel"
	head.add_child(_now)
	_whole = Button.new()
	_whole.name = "Whole"
	_whole.toggle_mode = true
	_whole.text = tr("Whole region")
	_whole.tooltip_text = tr("Show the whole region in the graph instead of the stretch round the points.")
	_whole.add_theme_font_size_override(&"font_size", 12)
	_whole.toggled.connect(func(on: bool) -> void: _graph.show_all(on))
	head.add_child(_whole)
	add_child(head)
	add_child(_graph)
	_graph.point_moved.connect(_on_point_moved)
	_graph.point_dropped.connect(_on_point_dropped)
	_graph.point_wanted.connect(func(station: float, value: float) -> void: add_point(station, SectionValues.text_like(value, _like, _unit)))
	_graph.station_picked.connect(func(station: float) -> void: station_picked.emit(station))
	_hint = Label.new()
	_hint.name = "Hint"
	_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_hint.theme_type_variation = &"HintLabel"
	add_child(_hint)
	_table = VBoxContainer.new()
	_table.name = "Points"
	_table.add_theme_constant_override(&"separation", 2)
	add_child(_table)
	var actions := HFlowContainer.new()
	actions.name = "Actions"
	_at_cursor = _button("AtCursor", tr("Add at the cursor"), tr("Add a point at the shared cursor's station, with the value the parameter has there."))
	_at_cursor.pressed.connect(add_at_cursor)
	actions.add_child(_at_cursor)
	var add := _button("Add", tr("Add a point"), tr("Add a point after the last one, inside the region. Type its station and its value."))
	add.pressed.connect(add_after_last)
	actions.add_child(add)
	var change := _button("Change", tr("From here to there…"), tr("Ask where the value changes, to what and over how many metres, and write the points."))
	change.pressed.connect(func() -> void:
		flush()
		change_wanted.emit())
	actions.add_child(change)
	add_child(actions)


## A button that acts when it is pressed, not when it is let go: what a press ends (the typing in a field) may move the button away.
static func act_on_press(button: BaseButton) -> void:
	button.action_mode = BaseButton.ACTION_MODE_BUTTON_PRESS


func _button(node_name: String, text: String, tip: String) -> Button:
	var button := Button.new()
	button.name = node_name
	button.text = text
	button.tooltip_text = tip
	act_on_press(button)
	return button


## Keeps the graph's zoom and *Whole region* in `view`, a dictionary of the owner's that outlives this node.
func keep_view(view: Dictionary) -> void:
	_graph.keep_view(view)
	_whole.set_pressed_no_signal(_graph.is_whole())


## Shows `points` over the region from `from` to `to`; `unit` is the SI unit of the parameter, `like` an expression whose form the values
## written by a drag take. Only the rows that changed are written.
func show_points(points: Array, from: float, to: float, unit: String, like: String) -> void:
	if _graph.dragged_point() >= 0:
		_forget_typing(_rows[_graph.dragged_point()])  # the table changed under the drag, which ends with it
	_points = points.duplicate(true)
	_from = from
	_to = to
	_unit = unit
	_like = String((_points[0] as Dictionary)["value"]) if not _points.is_empty() else like
	var pairs := SectionValues.numbers(_points)
	_graph.visible = not pairs.is_empty()
	_graph.show_profile(pairs, from, to, _like, unit)
	_hint.text = ""
	if pairs.is_empty():
		_hint.text = tr("The graph shows plain values with their units, such as 1.7 m. This table holds a formula.")
	elif _points.size() == 1:
		_hint.text = tr("One point: the value is the same everywhere. Add another, or use From here to there….")
	_hint.visible = not _hint.text.is_empty()
	_show_rows()
	_show_now()


func set_curves(curves: Array) -> void:
	_graph.set_curves(curves)


func set_cursor(station: float) -> void:
	_cursor = station
	_graph.set_cursor(station)
	_show_now()


func graph() -> ProfileGraph:
	return _graph


func points() -> Array:
	return _points


func now_text() -> String:
	return _now.text


func whole_button() -> Button:
	return _whole


func station_field(index: int) -> StationField:
	return _rows[index]["station"] as StationField if index < _rows.size() else null


func value_field(index: int) -> LineEdit:
	return _rows[index]["value"] as LineEdit if index < _rows.size() else null


func delete_button(index: int) -> Button:
	return _rows[index]["delete"] as Button if index < _rows.size() else null


## The reason under the point `index`, or "".
func error_text(index: int) -> String:
	var label := _rows[index]["error"] as Label
	return label.text if label.visible else ""


# --- the changes ---------------------------------------------------------------------------------------------------

func add_at_cursor() -> void:
	if is_nan(_cursor) or _cursor < _from or _cursor > _to:
		return
	flush()
	var station := clampf(roundf(_cursor), _from, _to)
	var like := _like
	var unit := _unit
	_send(func(points: Array) -> Variant: return SectionValues.with_point_on(points, station, like, unit))


## A point after the last one: 20 m on, or half way to the region's end when that is nearer; never outside the region.
func add_after_last() -> void:
	flush()
	var from := _from
	var to := _to
	var like := _like
	var unit := _unit
	_send(func(points: Array) -> Variant: return SectionValues.with_one_more(points, from, to, like, unit))


func add_point(station: float, value: String) -> void:
	flush()
	_send(func(points: Array) -> Variant: return SectionValues.with_point(points, station, value))


func remove_point(index: int) -> void:
	_remove(_rows[index])


func _remove(row: Dictionary) -> void:
	_forget_typing(row)  # what was typed in a point that goes is of no use
	flush()
	var held: Dictionary = row["point"]
	_send(func(points: Array) -> Variant: return SectionValues.without(points, float(held["station"]), String(held["value"])))


func set_point(index: int, station: float, value: String) -> void:
	await _store(_rows[index], station, value)


## Finishes what was typed and not stored yet, so that what follows is done on it.
func flush() -> void:
	for row in _rows.duplicate():
		if _is_typed(row):
			_store_typed(row)


func _send(op: Callable, quiet := false) -> IpcEnvelope:
	if not submit.is_valid():
		return null
	return await submit.call(op, quiet)


## Coroutine. Sends the point of `row` as typed. A refusal is said under it, and the text stays.
func _store_typed(row: Dictionary) -> void:
	var station := row["station"] as StationField
	var value := row["value"] as LineEdit
	var texts := [station.text, value.text]
	if row["refused"] == texts:
		return
	var text := SectionValues.stored(value.text)
	if not station.is_valid():
		_refuse(row, texts, tr("This is no station: type km 13.306, or 13306 for metres."), station)
		return
	if text.is_empty():
		_refuse(row, texts, tr("Type a value with its unit, such as 1.7 m, or delete the point."), value)
		return
	await _store(row, station.value(), text)


func _store(row: Dictionary, station: float, value: String) -> void:
	var before: Dictionary = row["point"]
	if station == float(before["station"]) and value == String(before["value"]):
		_clear_refusal(row)
		return
	var texts := [(row["station"] as StationField).text, (row["value"] as LineEdit).text]
	row["point"] = {"station": station, "value": value}  # the next change of this row is made on this one
	_clear_refusal(row)
	# Two points at one station are sent as they are: the backend says which stations do not rise.
	var reply := await _send(func(points: Array) -> Variant:
		return SectionValues.replaced(points, float(before["station"]), String(before["value"]), station, value), true)
	if not is_instance_valid(self) or not _rows.has(row) or reply == null or reply.type == "res":
		return
	row["point"] = before
	_refuse(row, texts, SectionParameterForm.refusal_text(reply.error), row["value"])


func _refuse(row: Dictionary, texts: Array, sentence: String, field: LineEdit) -> void:
	row["refused"] = texts
	var label := row["error"] as Label
	label.text = sentence
	label.visible = true
	(row["station"] as LineEdit).remove_theme_color_override(&"font_color")
	(row["value"] as LineEdit).remove_theme_color_override(&"font_color")
	field.add_theme_color_override(&"font_color", WRONG_COLOUR)


func _clear_refusal(row: Dictionary) -> void:
	row["refused"] = []
	(row["error"] as Label).visible = false
	(row["station"] as LineEdit).remove_theme_color_override(&"font_color")
	(row["value"] as LineEdit).remove_theme_color_override(&"font_color")


func _is_typed(row: Dictionary) -> bool:
	var station := row["station"] as StationField
	var point: Dictionary = row["point"]
	return not station.is_valid() or station.value() != float(point["station"]) \
		or (row["value"] as LineEdit).text != SectionValues.shown(String(point["value"]))


## The points being typed and not stored: each with its texts, its refusal and which field has the focus (0 the station, 1 the value).
func drafts() -> Array:
	var out := []
	for index in _rows.size():
		var row := _rows[index]
		if index != _graph.dragged_point() and _is_typed(row):
			var fields := [row["station"], row["value"]]
			var focus := 0 if (fields[0] as LineEdit).has_focus() else 1 if (fields[1] as LineEdit).has_focus() else -1
			out.append({"key": _key(row["point"]), "texts": [(fields[0] as LineEdit).text, (fields[1] as LineEdit).text], "focus": focus,
				"caret": (fields[focus] as LineEdit).caret_column if focus >= 0 else 0, "error": (row["error"] as Label).text if not (row["refused"] as Array).is_empty() else ""})
	return out


func restore_drafts(typed: Array) -> void:
	for held: Dictionary in typed:
		for row in _rows:
			if _key(row["point"]) != held["key"]:
				continue
			var station := row["station"] as StationField
			var fields: Array[LineEdit] = [station, row["value"]]
			if station.text != held["texts"][0]:
				station.text = held["texts"][0]
				station.text_changed.emit(station.text)
			fields[1].text = held["texts"][1]
			if not String(held["error"]).is_empty():
				_refuse(row, held["texts"], held["error"], fields[1] if station.is_valid() else fields[0])
			if int(held["focus"]) >= 0 and is_visible_in_tree():
				fields[held["focus"]].grab_focus()
				fields[held["focus"]].caret_column = held["caret"]


func _forget_typing(row: Dictionary) -> void:
	var point: Dictionary = row["point"]
	(row["station"] as StationField).set_value(float(point["station"]))
	(row["value"] as LineEdit).text = SectionValues.shown(String(point["value"]))
	_clear_refusal(row)


# --- the graph -----------------------------------------------------------------------------------------------------

func _on_point_moved(index: int, station: float, value: float) -> void:
	station_field(index).set_value(station)
	value_field(index).text = SectionValues.shown(_moved_text(index, value))
	_now.text = tr("%s: %s", "a point of a table: its station and its value") % [Fmt.station(station), value_field(index).text]


## The text of point `index` at `value`: its own as long as the drag left its value alone.
func _moved_text(index: int, value: float) -> String:
	var held := String((_points[index] as Dictionary)["value"])
	return held if SectionValues.number_of(held) == value else SectionValues.text_like(value, held, _unit)


func _on_point_dropped(index: int, station: float, value: float) -> void:
	set_point(index, station, _moved_text(index, value))


func _show_now() -> void:
	var inside := not is_nan(_cursor) and _cursor >= _from and _cursor <= _to
	_at_cursor.disabled = not inside
	if not inside:
		_now.text = tr("The cursor is outside this region")
	else:
		var value := SectionValues.value_at(SectionValues.numbers(_points), _cursor)
		_now.text = tr("At the cursor: %s") % (SectionValues.label(value, _like, _unit) if not is_nan(value) else "–")
	_now.tooltip_text = _now.text


# --- the rows ------------------------------------------------------------------------------------------------------

## Writes the points into the rows. A row keeps its point, with its focus and what is being typed in it, wherever the point goes in the table.
func _show_rows() -> void:
	var by_point := {}
	for row in _rows:
		by_point[_key(row["point"])] = row
	var next: Array[Dictionary] = []
	for point: Dictionary in _points:
		var key := _key(point)
		next.append(by_point.get(key, {}))
		by_point.erase(key)
	var spare := _rows.filter(func(row: Dictionary) -> bool: return by_point.get(_key(row["point"])) == row)
	for index in next.size():
		if next[index].is_empty():
			next[index] = spare.pop_front() if not spare.is_empty() else _make_row()
			next[index]["point"] = (_points[index] as Dictionary).duplicate()
			_forget_typing(next[index])
	for row: Dictionary in spare:
		_table.remove_child(row["box"])
		(row["box"] as Node).free()
	_rows = next
	for index in _rows.size():
		var box := _rows[index]["box"] as Control
		if box.get_index() != index:
			_table.move_child(box, index)
		var tip := tr("Delete this point.") if _points.size() > 1 else tr("Delete this point: the value comes from the section again.")
		(_rows[index]["delete"] as Button).tooltip_text = tip


static func _key(point: Dictionary) -> String:
	return "%s|%s" % [String.num(float(point["station"]), 9), point["value"]]


func _make_row() -> Dictionary:
	var box := VBoxContainer.new()
	box.add_theme_constant_override(&"separation", 0)
	var line := HBoxContainer.new()
	box.add_child(line)
	var station := StationField.new()
	station.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	station.tooltip_text = tr("The station of this point.")
	line.add_child(station)
	var value := LineEdit.new()
	value.custom_minimum_size = Vector2(VALUE_W, 0.0)
	value.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	value.tooltip_text = tr("The value at this station, with its unit, such as 1.7 m, 5 % or 1:1.5.")
	line.add_child(value)
	var delete := Button.new()
	delete.flat = true
	delete.text = "×"
	act_on_press(delete)
	line.add_child(delete)
	var error := Label.new()
	error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	error.theme_type_variation = &"ErrorLabel"
	error.visible = false
	box.add_child(error)
	var row := {"box": box, "station": station, "value": value, "delete": delete, "error": error, "point": {}, "refused": []}
	station.focus_entered.connect(func() -> void: _graph.select_point(_rows.find(row)))
	value.focus_entered.connect(func() -> void: _graph.select_point(_rows.find(row)))
	delete.pressed.connect(func() -> void: _remove(row))
	station.text_submitted.connect(func(_text: String) -> void: _on_submitted(row, value))
	value.text_submitted.connect(func(_text: String) -> void: _on_submitted(row, null))
	station.focus_exited.connect(func() -> void: _on_field_left.call_deferred(row, value))
	value.focus_exited.connect(func() -> void: _on_field_left.call_deferred(row, station))
	_table.add_child(box)
	return row


## Enter stores the point and goes on: from a station to its value, from a value to the next point's station.
func _on_submitted(row: Dictionary, next: LineEdit) -> void:
	if _is_typed(row):
		_store_typed(row)
	if not is_inside_tree() or not (row["refused"] as Array).is_empty():
		return
	if next == null and _rows.find(row) + 1 < _rows.size():
		next = _rows[_rows.find(row) + 1]["station"]
	if next != null:
		next.grab_focus()
		next.select_all()


## A field was left: its point is stored, unless the focus went to the point's other field `sibling`, so typing a station and a value is
## one change.
func _on_field_left(row: Dictionary, sibling: Variant) -> void:
	if is_inside_tree() and _rows.has(row) and not (sibling as LineEdit).has_focus() and _is_typed(row):
		_store_typed(row)

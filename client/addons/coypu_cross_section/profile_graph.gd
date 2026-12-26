class_name ProfileGraph
extends Control
## The graph of a parameter that changes along a region (T-321, contract 2): its table's points joined by straight lines, the design's
## curves as shaded ranges (a transition curve lighter than the arc), and the shared cursor with the value there. It shows the stretch
## round the points; [method show_all] shows the whole region, and the wheel zooms at the pointer.
##
## A point dragged moves along the station, between its neighbours, and in value, in round steps of what a pixel stands for: `point_moved`
## while it moves and `point_dropped` once at the end. A double click where no point is asks for one there; a click puts the shared cursor
## there. Nothing here is geometry: the points are the table's, and the line between two of them is their straight run.

## A point is being dragged to this station and value (SI).
signal point_moved(index: int, station: float, value: float)
## The drag ended: the table takes the point.
signal point_dropped(index: int, station: float, value: float)
signal point_wanted(station: float, value: float)
signal station_picked(station: float)
signal point_selected(index: int)

const HEIGHT_PX := 116.0
const INSET := Vector2(8.0, 18.0)
const POINT_PX := 5.0
const GRAB_PX := 11.0
## A drag moves the point's station or its value once the pointer left the point by this much that way, so a pull along the track keeps
## the value to the last digit.
const LOCK_PX := 4.0
const ZOOM := 1.25
const MIN_VIEW_M := 2.0
const FIT_MARGIN := 0.35
const CURVE_COLOUR := Color(0.93, 0.58, 0.10)
const FONT_PX := 11

var _pairs: Array = []  # [station, value] per point
var _like := ""
var _unit := ""
var _range: Array[float] = [0.0, 1.0]
var _view: Array[float] = [0.0, 1.0]
var _low := 0.0
var _high := 1.0
var _curves: Array = []  # {ts_m, sc_m, cs_m, st_m, radius}
var _cursor := NAN
var _selected := -1
var _hover := -1
var _drag := -1
var _drag_from := Vector2.ZERO
var _drag_start: Array = []
var _whole := false
var _kept: Dictionary = {}  # `{whole: bool, zoomed: [from, to]}`: the user's view, in a dictionary of the owner's
var _drawn_curves: Array[Rect2] = []


func _init() -> void:
	name = "Graph"
	custom_minimum_size = Vector2(0.0, HEIGHT_PX)
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	clip_contents = true
	mouse_filter = Control.MOUSE_FILTER_STOP
	mouse_exited.connect(func() -> void: _set_hover(-1))
	resized.connect(queue_redraw)


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED:
		queue_redraw()


## Shows `pairs` ([method SectionValues.numbers]) over the region from `from` to `to`; `like` and `unit` say how a value is written.
func show_profile(pairs: Array, from: float, to: float, like: String, unit: String) -> void:
	_drag = -1  # a drag goes on in the table it began in
	_pairs = pairs.duplicate(true)
	_range = [from, maxf(to, from + MIN_VIEW_M)]
	_like = like
	_unit = unit
	_selected = clampi(_selected, -1, _pairs.size() - 1)
	if _pairs.size() > 0 and _kept.has("zoomed"):
		_view = [float(_kept["zoomed"][0]), float(_kept["zoomed"][1])]
		_fit_values()
		queue_redraw()
	else:
		fit()


## Takes the view from `view` and keeps it there: the user's zoom and *Whole region* outlive an edit and this node.
func keep_view(view: Dictionary) -> void:
	_kept = view
	_whole = bool(_kept.get("whole", false))


func set_curves(curves: Array) -> void:
	_curves = curves
	queue_redraw()


func set_cursor(station: float) -> void:
	_cursor = station
	queue_redraw()


func select_point(index: int) -> void:
	_selected = index
	queue_redraw()


func selected_point() -> int:
	return _selected


## The point being dragged, or -1.
func dragged_point() -> int:
	return _drag


func pairs() -> Array:
	return _pairs


func view_range() -> Array[float]:
	return _view


func is_whole() -> bool:
	return _whole


## The shaded ranges of the last draw: what the tests read.
func drawn_curves() -> Array[Rect2]:
	return _drawn_curves


func show_all(whole: bool) -> void:
	_whole = whole
	_kept["whole"] = whole
	_kept.erase("zoomed")
	fit()


## Fits the view to the points with a margin, or to the whole region, and the values with room above and below.
func fit() -> void:
	_view = [_range[0], _range[1]]
	if not _whole and _pairs.size() > 1:
		var first := float(_pairs[0][0])
		var last := float(_pairs[_pairs.size() - 1][0])
		var margin := maxf((last - first) * FIT_MARGIN, 5.0)
		_view = [maxf(first - margin, minf(_range[0], first)), minf(last + margin, maxf(_range[1], last))]
	_fit_values()
	queue_redraw()


func _fit_values() -> void:
	if _pairs.is_empty():
		_low = 0.0
		_high = 1.0
		return
	_low = INF
	_high = -INF
	for pair: Array in _pairs:
		_low = minf(_low, float(pair[1]))
		_high = maxf(_high, float(pair[1]))
	var room := (_high - _low) * 0.3
	if room <= 0.0:
		room = maxf(absf(_high) * 0.1, 0.05)
	_low -= room
	_high += room


func _plot() -> Rect2:
	return Rect2(INSET, Vector2(maxf(size.x - 2.0 * INSET.x, 1.0), maxf(size.y - 2.0 * INSET.y, 1.0)))


func to_pixel(station: float, value: float) -> Vector2:
	var plot := _plot()
	return Vector2(plot.position.x + float((station - _view[0]) / (_view[1] - _view[0])) * plot.size.x,
		plot.end.y - float((value - _low) / (_high - _low)) * plot.size.y)


func station_at(x: float) -> float:
	var plot := _plot()
	return _view[0] + (x - plot.position.x) / plot.size.x * (_view[1] - _view[0])


func value_at_pixel(y: float) -> float:
	var plot := _plot()
	return _low + (plot.end.y - y) / plot.size.y * (_high - _low)


func point_at(at: Vector2) -> int:
	var best := -1
	var best_d := GRAB_PX
	for i in _pairs.size():
		var d := to_pixel(float(_pairs[i][0]), float(_pairs[i][1])).distance_to(at)
		if d <= best_d:
			best_d = d
			best = i
	return best


## The round step (1, 2 or 5 times a power of ten) that is at least `size_per_pixel`.
static func round_step(size_per_pixel: float) -> float:
	if size_per_pixel <= 0.0 or not is_finite(size_per_pixel):
		return 1.0
	var power := pow(10.0, floorf(log(size_per_pixel) / log(10.0)))
	for factor: float in [1.0, 2.0, 5.0]:
		if power * factor >= size_per_pixel * 0.999:
			return power * factor
	return power * 10.0


## `value` in a round step of what a pixel stands for; a slope `1:n` is rounded in its n.
func _rounded_value(value: float) -> float:
	var per_pixel := (_high - _low) / _plot().size.y
	if _like.strip_edges().begins_with("1:") and value > 0.0:
		var n := 1.0 / value
		return 1.0 / maxf(snappedf(n, round_step(per_pixel * n * n)), 0.01)
	return snappedf(value, round_step(per_pixel))


func _dragged(at: Vector2) -> Array:
	var station := float(_drag_start[0])
	var value := float(_drag_start[1])
	var moved := at - _drag_from
	if absf(moved.x) > LOCK_PX:
		station = snappedf(station_at(at.x), round_step((_view[1] - _view[0]) / _plot().size.x))
	if absf(moved.y) > LOCK_PX:
		value = _rounded_value(value_at_pixel(at.y))
	var gap := maxf(round_step((_view[1] - _view[0]) / _plot().size.x), SectionValues.MIN_STEP_M)
	var low := float(_pairs[_drag - 1][0]) + gap if _drag > 0 else _range[0]
	var high := float(_pairs[_drag + 1][0]) - gap if _drag + 1 < _pairs.size() else _range[1]
	return [clampf(station, minf(low, float(_drag_start[0])), maxf(high, float(_drag_start[0]))), value]


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion:
		var at := (event as InputEventMouseMotion).position
		if _drag >= 0:
			var next := _dragged(at)
			_pairs[_drag] = next
			queue_redraw()
			point_moved.emit(_drag, float(next[0]), float(next[1]))
			accept_event()
			return
		_set_hover(point_at(at))
		return
	var button := event as InputEventMouseButton
	if button == null:
		return
	if button.button_index == MOUSE_BUTTON_LEFT:
		accept_event()
		if button.pressed and button.double_click and point_at(button.position) < 0:
			var station := snappedf(station_at(button.position.x), round_step((_view[1] - _view[0]) / _plot().size.x))
			point_wanted.emit(clampf(station, _range[0], _range[1]), _rounded_value(value_at_pixel(button.position.y)))
		elif button.pressed:
			var index := point_at(button.position)
			if index < 0:
				station_picked.emit(clampf(station_at(button.position.x), _range[0], _range[1]))
				return
			_drag = index
			_drag_from = button.position
			_drag_start = (_pairs[index] as Array).duplicate()
			_selected = index
			point_selected.emit(index)
			queue_redraw()
		elif _drag >= 0:
			var index := _drag
			_drag = -1
			var now: Array = _pairs[index]
			if float(now[0]) != float(_drag_start[0]) or float(now[1]) != float(_drag_start[1]):
				point_dropped.emit(index, float(now[0]), float(now[1]))
			queue_redraw()
	elif button.pressed and (button.button_index == MOUSE_BUTTON_WHEEL_UP or button.button_index == MOUSE_BUTTON_WHEEL_DOWN) and button.ctrl_pressed:
		accept_event()
		_zoom(button.position.x, 1.0 / ZOOM if button.button_index == MOUSE_BUTTON_WHEEL_UP else ZOOM)


func _zoom(x: float, factor: float) -> void:
	var at := station_at(x)
	var span := clampf((_view[1] - _view[0]) * factor, MIN_VIEW_M, _range[1] - _range[0])
	var share := (at - _view[0]) / (_view[1] - _view[0])
	var from := clampf(at - share * span, minf(_range[0], _view[0]), maxf(_range[1] - span, _range[0]))
	_view = [from, from + span]
	_kept["zoomed"] = [from, from + span]
	queue_redraw()


func _set_hover(index: int) -> void:
	mouse_default_cursor_shape = Control.CURSOR_DRAG if index >= 0 else Control.CURSOR_ARROW
	if index != _hover:
		_hover = index
		queue_redraw()


func _get_tooltip(at: Vector2) -> String:
	var index := point_at(at)
	if index >= 0:
		return tr("%s: %s", "a point of a table: its station and its value") % [Fmt.station(float(_pairs[index][0])),
			SectionValues.label(float(_pairs[index][1]), _like, _unit)]
	for curve: Dictionary in _curves:
		var station := station_at(at.x)
		if station >= float(curve["ts_m"]) and station <= float(curve["st_m"]):
			return tr("Curve, radius %s") % Fmt.length_m(float(curve["radius"]), 0) if float(curve.get("radius", 0.0)) > 0.0 else tr("Curve")
	return tr("Drag a point to move it. Double-click to add one. Ctrl+wheel zooms.")


func _draw() -> void:
	var plot := _plot()
	var ink := get_theme_color(&"font_color", &"Label")
	var muted := get_theme_color(&"font_color", &"MutedLabel")
	var accent := get_theme_color(&"font_pressed_color", &"RibbonButton")
	var font := get_theme_default_font()
	draw_rect(Rect2(Vector2.ZERO, size), Color(ink, 0.05))
	_drawn_curves.clear()
	for curve: Dictionary in _curves:
		_shade(float(curve["ts_m"]), float(curve["sc_m"]), 0.14)
		_shade(float(curve["sc_m"]), float(curve["cs_m"]), 0.28)
		_shade(float(curve["cs_m"]), float(curve["st_m"]), 0.14)
	draw_line(Vector2(plot.position.x, plot.end.y), plot.end, Color(ink, 0.35), 1.0)
	if _pairs.is_empty():
		return
	if not is_nan(_cursor) and _cursor >= _view[0] and _cursor <= _view[1]:
		var x := to_pixel(_cursor, _low).x
		draw_line(Vector2(x, INSET.y - 4.0), Vector2(x, plot.end.y), ink, 1.0)
	var line := PackedVector2Array([Vector2(0.0, to_pixel(_view[0], SectionValues.value_at(_pairs, _view[0])).y)])
	for pair: Array in _pairs:
		line.append(to_pixel(float(pair[0]), float(pair[1])))
	line.append(Vector2(size.x, to_pixel(_view[1], SectionValues.value_at(_pairs, _view[1])).y))
	draw_polyline(line, accent, 2.0, true)
	var surface := Color(1.0, 1.0, 1.0) if ink.get_luminance() < 0.5 else Color(0.07, 0.09, 0.12)
	for i in _pairs.size():
		var at := to_pixel(float(_pairs[i][0]), float(_pairs[i][1]))
		var grown := POINT_PX + (1.5 if i == _hover or i == _selected else 0.0)
		draw_circle(at, grown + 1.5, surface)
		draw_circle(at, grown, accent)
		if i != _selected:
			draw_circle(at, grown - 2.5, surface)
	if not is_nan(_cursor) and _cursor >= _view[0] and _cursor <= _view[1]:
		var at := to_pixel(_cursor, SectionValues.value_at(_pairs, _cursor))
		draw_circle(at, 3.0, ink)
		_text(font, at.x, INSET.y - 6.0, SectionValues.label(SectionValues.value_at(_pairs, _cursor), _like, _unit), ink, true)
	var decimals := 3
	_text(font, plot.position.x, size.y - 5.0, Fmt.station(_view[0], decimals), muted, false)
	var right := Fmt.station(_view[1], decimals)
	_text(font, plot.end.x - font.get_string_size(right, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_PX).x, size.y - 5.0, right, muted, false)


func _text(font: Font, x: float, y: float, text: String, colour: Color, centred: bool) -> void:
	var w := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_PX).x
	var left := clampf(x - w * 0.5 if centred else x, 2.0, maxf(size.x - w - 2.0, 2.0))
	draw_string(font, Vector2(left, y), text, HORIZONTAL_ALIGNMENT_LEFT, -1, FONT_PX, colour)


func _shade(from: float, to: float, alpha: float) -> void:
	var a := maxf(from, _view[0])
	var b := minf(to, _view[1])
	if b <= a:
		return
	var x0 := to_pixel(a, _low).x
	var rect := Rect2(x0, INSET.y - 4.0, to_pixel(b, _low).x - x0, _plot().end.y - INSET.y + 4.0)
	_drawn_curves.append(rect)
	draw_rect(rect, Color(CURVE_COLOUR, alpha))

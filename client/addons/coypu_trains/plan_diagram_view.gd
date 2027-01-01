class_name PlanDiagramView
extends Control
## The time-distance diagram on the screen (T-295): time across and distance up, or turned, distance across and time down, as timetables
## have it. The stops are bands with their names, every train a line, the followed one wider, and the marks warning signs.
##
## A train that runs against the stations has a dashed line, so the directions are told without their colours (T-360). The first two
## colours a plan gives its services by itself are drawn as the look's accent and ink; a colour a person chose is drawn as it is.
##
## The clock is a child that only moves, so a frame of play repaints nothing. A press or a drag beside the lines moves the clock
## ([signal scrubbed]); a click on a line chooses its train ([signal train_chosen]).

signal scrubbed(seconds: float)
signal train_chosen(index: int)

const AXIS_PX := 20.0
const TOP_PX := 14.0
const RIGHT_PX := 8.0
const NAMES_MAX_PX := 120.0
const LINE_PX := 1.6
const FOLLOWED_PX := 3.2
const MARK_PX := 14.0
const HIT_PX := 6.0
const CURSOR_PX := 2.0
const HANDLE_PX := 8.0
const DASH_PX := 6.0
## The first two of the colours the backend gives the services of a new plan (`run_plan.PALETTE`), and what the look draws for them.
const PLAN_COLOURS := {"1f77b4": &"accent", "d1495b": &"ink"}
const LABEL_GAP_PX := 14.0
const TICK_S: Array[float] = [10.0, 30.0, 60.0, 120.0, 300.0, 600.0, 900.0, 1800.0, 3600.0, 7200.0, 14400.0, 28800.0]

var _trains: Array[PlanTrain] = []
var _lines := {}  # train index -> its points (time, distance)
var _bands: Array[Dictionary] = []
var _marks: Array[Dictionary] = []
var _followed := -1
var _span := 0.0
var _from := 0.0
var _to := 1.0
var _turned := false
var _time := 0.0
var _dragging := false
var _draws := 0
var _cursor := ColorRect.new()
var _handle := ColorRect.new()


func _init() -> void:
	custom_minimum_size = Vector2(160.0, 120.0)
	mouse_filter = Control.MOUSE_FILTER_STOP
	clip_contents = true
	_cursor.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_cursor.visible = false
	add_child(_cursor)
	_handle.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_handle.size = Vector2.ONE * HANDLE_PX
	_cursor.add_child(_handle)
	resized.connect(_layout)
	theme_changed.connect(_read_cursor_colour)
	_read_cursor_colour()


func _read_cursor_colour() -> void:
	_cursor.color = CoypuLook.of(self, &"accent")
	_handle.color = _cursor.color


## Shows `diagram` for `trains` on a clock `span_s` long, with the marks it found; null clears it.
func show_diagram(diagram: PlanDiagram, trains: Array[PlanTrain], marks: Array[Dictionary], span_s: float) -> void:
	_trains = trains
	_lines.clear()
	_marks = marks
	_span = span_s
	_bands = []
	_cursor.visible = diagram != null
	if diagram != null:
		_bands = diagram.stop_bands(trains)
		var lo := INF
		var hi := -INF
		for i in diagram.trains_on(trains):
			_lines[i] = diagram.line(trains[i])
			for point: Vector2 in _lines[i]:
				lo = minf(lo, point.y)
				hi = maxf(hi, point.y)
		for band: Dictionary in _bands:
			lo = minf(lo, float(band["from"]))
			hi = maxf(hi, float(band["to"]))
		_from = lo
		_to = maxf(hi, lo + 1.0)
	_layout()


func set_followed(index: int) -> void:
	if index != _followed:
		_followed = index
		queue_redraw()


func set_turned(on: bool) -> void:
	_turned = on
	_layout()


func is_turned() -> bool:
	return _turned


func set_time(seconds: float) -> void:
	_time = seconds
	_place_cursor()


func time() -> float:
	return _time


func draw_count() -> int:
	return _draws


func line_count() -> int:
	return _lines.size()


# --- geometry -----------------------------------------------------------------------------------------------------------------------------

func plot_rect() -> Rect2:
	var left := 44.0 if _turned else _names_width() + 6.0
	var top := AXIS_PX if _turned else TOP_PX
	return Rect2(left, top, maxf(size.x - left - RIGHT_PX, 1.0), maxf(size.y - top - (TOP_PX if _turned else AXIS_PX), 1.0))


## Where the time `t` and the distance `d` are in the control.
func place_of(t: float, d: float) -> Vector2:
	var plot := plot_rect()
	var along := t / _span if _span > 0.0 else 0.0
	var up := (d - _from) / (_to - _from)
	if _turned:
		return plot.position + Vector2(up * plot.size.x, along * plot.size.y)
	return plot.position + Vector2(along * plot.size.x, (1.0 - up) * plot.size.y)


## The time and the distance at `at`.
func values_at(at: Vector2) -> Vector2:
	var plot := plot_rect()
	var part := ((at - plot.position) / plot.size).clamp(Vector2.ZERO, Vector2.ONE)
	if _turned:
		return Vector2(part.y * _span, lerpf(_from, _to, part.x))
	return Vector2(part.x * _span, lerpf(_from, _to, 1.0 - part.y))


## The train whose line passes within [constant HIT_PX] of `at`, or -1.
func train_at(at: Vector2) -> int:
	var best := -1
	var nearest := HIT_PX
	for i: int in _lines:
		var points: PackedVector2Array = _lines[i]
		for k in range(1, points.size()):
			var near := Geometry2D.get_closest_point_to_segment(at, place_of(points[k - 1].x, points[k - 1].y), place_of(points[k].x, points[k].y))
			if near.distance_to(at) <= nearest:
				nearest = near.distance_to(at)
				best = i
	return best


func _names_width() -> float:
	var widest := 40.0
	for band: Dictionary in _bands:
		widest = maxf(widest, _text_px(String(band["name"])))
	return minf(widest, NAMES_MAX_PX)


func _text_px(text: String) -> float:
	return get_theme_default_font().get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, _font_px()).x


func _font_px() -> int:
	return CoypuTokens.SIZE_NOTE


func _layout() -> void:
	_place_cursor()
	queue_redraw()


func _place_cursor() -> void:
	var plot := plot_rect()
	var at := place_of(_time, _from)
	if _turned:
		_cursor.position = Vector2(plot.position.x, at.y - 0.5 * CURSOR_PX)
		_cursor.size = Vector2(plot.size.x, CURSOR_PX)
		_handle.position = Vector2(plot.size.x, 0.5 * (CURSOR_PX - HANDLE_PX))
	else:
		_cursor.position = Vector2(at.x - 0.5 * CURSOR_PX, HANDLE_PX)
		_cursor.size = Vector2(CURSOR_PX, plot.end.y - HANDLE_PX)
		_handle.position = Vector2(0.5 * (CURSOR_PX - HANDLE_PX), -HANDLE_PX)


# --- the pointer --------------------------------------------------------------------------------------------------------------------------

func _gui_input(event: InputEvent) -> void:
	var button := event as InputEventMouseButton
	if button != null and button.button_index == MOUSE_BUTTON_LEFT:
		if button.pressed:
			press_at(button.position)
		else:
			_dragging = false
		accept_event()
	elif event is InputEventMouseMotion and _dragging:
		if ((event as InputEventMouseMotion).button_mask & MOUSE_BUTTON_MASK_LEFT) == 0:
			_dragging = false
			return
		scrubbed.emit(values_at((event as InputEventMouseMotion).position).x)
		accept_event()


## A press on a line chooses its train, unless it is on the clock; any other moves the clock there.
func press_at(at: Vector2) -> void:
	if _lines.is_empty():
		return
	var clock := place_of(_time, _from)
	var on_clock := absf(at.y - clock.y if _turned else at.x - clock.x) <= HIT_PX
	var index := -1 if on_clock else train_at(at)
	if index >= 0:
		train_chosen.emit(index)
		return
	_dragging = true
	scrubbed.emit(values_at(at).x)


func _get_tooltip(at_position: Vector2) -> String:
	if _lines.is_empty():
		return ""
	var here := values_at(at_position)
	var text := TimelineBar.hover_text(here.x, here.y)
	var index := train_at(at_position)
	return text if index < 0 else tr("%s\n%s") % [_trains[index].name, text]


# --- drawing ------------------------------------------------------------------------------------------------------------------------------

func _draw() -> void:
	_draws += 1
	if _lines.is_empty():
		return
	var plot := plot_rect()
	var ink := CoypuLook.of(self, &"ink_soft")
	_draw_times(plot, ink)
	_draw_bands(plot, ink)
	draw_line(Vector2(plot.position.x, plot.end.y), plot.end, CoypuLook.of(self, &"line_strong"), 1.0)
	for i: int in _lines:
		if i != _followed:
			_draw_line_of(i, LINE_PX)
	if _lines.has(_followed):
		_draw_line_of(_followed, FOLLOWED_PX)
	for mark: Dictionary in _marks:
		var at := place_of(float(mark["t"]), float(mark["distance"]))
		var box := Rect2(at - Vector2(0.5, 0.6) * MARK_PX, Vector2.ONE * MARK_PX)
		box.position = box.position.clamp(Vector2.ZERO, size - box.size)
		draw_texture_rect(CoypuLook.painted_sign(&"warning", CoypuLook.of(self, &"warning")), box, false)


func _draw_line_of(index: int, width: float) -> void:
	var points: PackedVector2Array = (_lines[index] as PackedVector2Array).duplicate()
	for k in points.size():
		points[k] = place_of(points[k].x, points[k].y)
	var colour := colour_of(self, _trains[index].colour)
	if is_dashed(_trains[index]):
		draw_multiline(CoypuLook.dashes(points, DASH_PX, DASH_PX * 0.5), colour, width, true)
	else:
		draw_polyline(points, colour, width, true)


## How the lines of a service are drawn: also what the legend shows.
static func colour_of(control: Control, colour: Color) -> Color:
	var look: Variant = PLAN_COLOURS.get(colour.to_html(false))
	return CoypuLook.of(control, look) if look != null else colour


static func is_dashed(train: PlanTrain) -> bool:
	return train.direction() < 0


func _draw_bands(plot: Rect2, ink: Color) -> void:
	var font := get_theme_default_font()
	var px := _font_px()
	var taken := -INF
	for band: Dictionary in _bands:
		var a := place_of(0.0, float(band["from"]))
		var b := place_of(_span, float(band["to"]))
		var box := Rect2(Vector2(minf(a.x, b.x), minf(a.y, b.y)), (b - a).abs())
		if _turned:
			box.size.x = maxf(box.size.x, 1.0)
		else:
			box.size.y = maxf(box.size.y, 1.0)
		draw_rect(box, Color(ink, 0.14))
		var middle := box.get_center().round()
		var strong := CoypuLook.of(self, &"line_strong")
		if _turned:
			draw_line(Vector2(middle.x, plot.position.y), Vector2(middle.x, plot.end.y), strong, 1.0)
		else:
			draw_line(Vector2(plot.position.x, middle.y), Vector2(plot.end.x, middle.y), strong, 1.0)
		var text := String(band["name"])
		if text.is_empty():
			continue
		if _turned:
			var width := _text_px(text)
			var x := clampf(box.get_center().x - 0.5 * width, 0.0, maxf(size.x - width, 0.0))
			if x >= taken:
				draw_string(font, Vector2(x, AXIS_PX - 6.0), text, HORIZONTAL_ALIGNMENT_LEFT, -1, px, ink)
				taken = x + width + LABEL_GAP_PX
		else:
			var y := -box.get_center().y
			if y >= taken:
				var line := TextLine.new()
				line.add_string(text, font, px)
				line.width = plot.position.x - 6.0
				line.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
				line.alignment = HORIZONTAL_ALIGNMENT_RIGHT
				line.draw(get_canvas_item(), Vector2(0.0, clampf(-y - 0.5 * line.get_size().y, 0.0, size.y)), ink)
				taken = y + px + 2.0


func _draw_times(plot: Rect2, ink: Color) -> void:
	var font := get_theme_default_font()
	var px := _font_px()
	var room := plot.size.y if _turned else plot.size.x
	var least := px + 8.0 if _turned else _text_px(Fmt.duration(_span, true)) + LABEL_GAP_PX
	var step := TICK_S[-1]
	for candidate: float in TICK_S:
		if candidate / maxf(_span, 1.0) * room >= least:
			step = candidate
			break
	var t := 0.0
	while t <= _span + 1e-6:
		var a := place_of(t, _from)
		var b := place_of(t, _to)
		draw_line(a, b, CoypuLook.of(self, &"line"), 1.0)
		var text := Fmt.duration(t, true)
		var width := _text_px(text)
		var at := Vector2(plot.position.x - width - 5.0, a.y + 0.35 * px) if _turned else Vector2(a.x - 0.5 * width, plot.end.y + px + 3.0)
		at.x = clampf(at.x, 0.0, maxf(size.x - width, 0.0))
		draw_string(font, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1, px, ink)
		t += step

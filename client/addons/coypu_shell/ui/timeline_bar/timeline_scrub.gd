class_name TimelineScrub
extends Control
## The strip along the line (T-351, the manual's alignment strip): the curvature of the run's track on a zero line, right curves above and
## left ones below, the stops as rings with their names, the run's speed under it, and one cursor. It runs over the chainage, which
## always grows to the right; a train that runs against it moves to the left.
##
## The curvature is the frame table's and the speed the run's, both baked by the backend. The static content is built once per
## [method bind_run], never per frame. The cursor is a child that only moves, so a frame of play repaints nothing here. A press or a drag
## seeks: the strip reports the time through [signal scrubbed], and [TimelineBar] makes the transport call, so this control holds no clock.

## A drag begins with a press on the row, and the bar pauses playback for it.
signal drag_started()
## The time under the pointer, in seconds, while the row is pressed or dragged.
signal scrubbed(seconds: float)
## The press is released, so the bar resumes if it was playing.
signal drag_ended()
## Left (-1) or Right (+1) on the focused row (T-162): the bar makes the step, as the transport's arrows do.
signal key_stepped(direction: int)

const MARGIN_PX := 12.0
const TOP_PX := 2.0
const NAMES_PX := 20.0
## The handle of the cursor, over the plot.
const GRIP_PX := 9.0
const CURVES_SHARE := 0.46
const RING_PX := 4.5
const RING_LINE_PX := 2.0
const LINE_PX := 1.5
const SPEED_PX := 2.0
const NAME_GAP_PX := 14.0
const MARKER_HIT_PX := 6.0
const PLAYHEAD_PX := 2.0
const MIN_HEIGHT_PX := 64.0
## The speed is sampled at this many instants, spread evenly over the run, and at every arrival and departure.
const TRACE_SAMPLES := 1024
## A point of the curvature is left out when the line between its neighbours passes this close to it, as a share of the sharpest curve.
const CURVE_TOL := 0.01
static var _COLOURS := CoypuLook.timeline()

var _run: RunTable
var _duration := 0.0
## The time the playhead stands at, in seconds: kept so that a resize puts the playhead back where it is.
var _time := 0.0
## One entry per stop the run reaches, as [method RunTable.stop_times] gives them.
var _stops: Array[Dictionary] = []
var _start_m := 0.0
var _end_m := 0.0
## The speed as points (station, share of the highest speed): built once per bind.
var _trace := PackedVector2Array()
## The curvature as points (station, share of the sharpest curve, right positive): built once per bind.
var _curves := PackedVector2Array()
var _rebuilds := 0
var _draws := 0
var _dragging := false
var _playhead: Control


## The playhead exists from construction, so a run can be bound before the row is in the tree.
func _init() -> void:
	custom_minimum_size = Vector2(0.0, MIN_HEIGHT_PX)
	mouse_filter = Control.MOUSE_FILTER_STOP
	# The row takes the focus for Tab and for Left and Right (T-162). A click on it keeps the view's focus when the view had it (UiShell).
	focus_mode = Control.FOCUS_ALL
	set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)
	# The focus box is drawn by the row itself (T-162), so a change of focus draws it again.
	focus_entered.connect(queue_redraw)
	focus_exited.connect(queue_redraw)
	_playhead = Control.new()
	_playhead.name = "Playhead"
	_playhead.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_playhead.draw.connect(_draw_playhead)
	_playhead.visible = false
	add_child(_playhead)
	resized.connect(_on_resized)


# --- binding ----------------------------------------------------------------------------------------------------------

## Shows `run` with its `stops` (the entries of [method RunTable.stop_times]) on its track's `table`, and builds the static content once.
func bind_run(run: RunTable, stops: Array[Dictionary], table: AlignmentTable = null) -> void:
	_run = run
	_duration = run.duration()
	var first := run.station_at(0.0)
	var last := run.station_at(_duration)
	_start_m = minf(first, last)
	_end_m = maxf(first, last)
	_curves = curve_points(table.stations(), table.curvature_column(), _start_m, _end_m) if table != null else PackedVector2Array()
	_stops = stops
	_rebuild_static()


func unbind_run() -> void:
	_run = null
	_duration = 0.0
	_time = 0.0
	_stops = []
	_trace = PackedVector2Array()
	_curves = PackedVector2Array()
	_playhead.visible = false
	queue_redraw()


func has_run() -> bool:
	return _run != null


## How many times the static content was built: the bind, and nothing while the run plays.
func rebuild_count() -> int:
	return _rebuilds


## How many times the row was painted: nothing while the run plays.
func draw_count() -> int:
	return _draws


func stop_count() -> int:
	return _stops.size()


## The time of stop `index`'s arrival, in seconds.
func arrival_s(index: int) -> float:
	return float(_stops[index]["arrive_s"])


func departure_s(index: int) -> float:
	return float(_stops[index]["depart_s"])


## The StopDTO dictionary of stop `index`.
func stop(index: int) -> Dictionary:
	return _stops[index]["stop"]


## The tooltip of stop `index`, the text a press on its marker shows.
func marker_tooltip(index: int) -> String:
	return TimelineBar.stop_text(stop(index))


## Moves the playhead to `seconds`. It is a position change on a child, so it repaints nothing.
func set_time(seconds: float) -> void:
	if _run == null:
		return
	_time = seconds
	_playhead.position.x = x_for_time(seconds) - GRIP_PX * 0.5


func playhead_x() -> float:
	return _playhead.position.x + GRIP_PX * 0.5


# --- geometry ---------------------------------------------------------------------------------------------------------

## The area of the curves and the speed, in the strip's own coordinates; the names are under it.
func plot_rect() -> Rect2:
	var top := TOP_PX + GRIP_PX
	return Rect2(MARGIN_PX, top, maxf(size.x - 2.0 * MARGIN_PX, 0.0), maxf(size.y - NAMES_PX - top, 0.0))


func x_for_station(station: float) -> float:
	var plot := plot_rect()
	if _end_m <= _start_m:
		return plot.position.x
	return plot.position.x + clampf((station - _start_m) / (_end_m - _start_m), 0.0, 1.0) * plot.size.x


func x_for_time(seconds: float) -> float:
	return x_for_station(_run.station_at(seconds)) if _run != null else plot_rect().position.x


## The time the train is first at column `x`, clamped to the run.
func time_at_x(x: float) -> float:
	var plot := plot_rect()
	if _run == null or plot.size.x <= 0.0:
		return 0.0
	var share := clampf((x - plot.position.x) / plot.size.x, 0.0, 1.0)
	var at := _run.time_at_station(lerpf(_start_m, _end_m, share))
	if is_nan(at):
		return 0.0 if (share < 0.5) == (_run.direction() >= 0) else _duration
	return clampf(at, 0.0, _duration)


## The index of the stop whose ring is at column `x`, the nearest first, or -1.
func stop_index_at(x: float) -> int:
	var best := -1
	var best_distance := MARKER_HIT_PX
	for i in _stops.size():
		var distance := absf(stop_x(i) - x)
		if distance <= best_distance:
			best = i
			best_distance = distance
	return best


## The column of stop `index`'s ring.
func stop_x(index: int) -> float:
	return x_for_time(arrival_s(index))


## What the row says for a pointer at `at`: the stop's text over its marker, else the time and the station under the pointer.
func tooltip_at(at: Vector2) -> String:
	if _run == null:
		return ""
	var index := stop_index_at(at.x)
	if index >= 0:
		return marker_tooltip(index)
	return TimelineBar.hover_text(time_at_x(at.x), _run.station_at(time_at_x(at.x)))


func _get_tooltip(at_position: Vector2) -> String:
	return tooltip_at(at_position)


# --- the drag ---------------------------------------------------------------------------------------------------------

func is_dragging() -> bool:
	return _dragging


## A press on the row: the drag begins and the time under `x` is scrubbed to.
func begin_drag_at(x: float) -> void:
	if _run == null:
		return
	_dragging = true
	drag_started.emit()
	scrubbed.emit(time_at_x(x))


func drag_to(x: float) -> void:
	if _dragging:
		scrubbed.emit(time_at_x(x))


func end_drag() -> void:
	if not _dragging:
		return
	_dragging = false
	drag_ended.emit()


func _gui_input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key != null:
		# Left and Right on the focused row step the run, as the transport's arrows do (T-162).
		if key.pressed and not (key.shift_pressed or key.ctrl_pressed or key.alt_pressed or key.meta_pressed):
			if key.keycode == KEY_LEFT or key.keycode == KEY_RIGHT:
				key_stepped.emit(-1 if key.keycode == KEY_LEFT else 1)
				accept_event()
		return
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index != MOUSE_BUTTON_LEFT:
			return
		if button.pressed:
			begin_drag_at(button.position.x)
		else:
			end_drag()
		accept_event()
	elif event is InputEventMouseMotion and _dragging:
		var motion := event as InputEventMouseMotion
		# A release the row did not see (the button came up outside it) ends the drag at the next motion (T-141).
		if (motion.button_mask & MOUSE_BUTTON_MASK_LEFT) == 0:
			end_drag()
			return
		drag_to(motion.position.x)
		accept_event()


## The window losing focus ends a drag too: the release may have gone to another window (T-141).
func _on_window_focus_lost() -> void:
	end_drag()


func _enter_tree() -> void:
	var window := get_window()
	if window != null and not window.focus_exited.is_connected(_on_window_focus_lost):
		window.focus_exited.connect(_on_window_focus_lost)


func _exit_tree() -> void:
	var window := get_window()
	if window != null and window.focus_exited.is_connected(_on_window_focus_lost):
		window.focus_exited.disconnect(_on_window_focus_lost)


# --- building and drawing ---------------------------------------------------------------------------------------------

func _rebuild_static() -> void:
	_rebuilds += 1
	_trace = PackedVector2Array()
	_playhead.visible = _run != null
	if _run != null:
		_trace = _build_trace()
		set_time(0.0)
	queue_redraw()


## The run's speed over the chainage, as shares of the highest speed.
func _build_trace() -> PackedVector2Array:
	var out := PackedVector2Array()
	if _run == null or _duration <= 0.0:
		return out
	var times := PackedFloat64Array()
	for k in TRACE_SAMPLES:
		times.append(_duration * float(k) / float(TRACE_SAMPLES - 1))
	for stop_time: Dictionary in _stops:
		times.append(clampf(float(stop_time["arrive_s"]), 0.0, _duration))
		times.append(clampf(float(stop_time["depart_s"]), 0.0, _duration))
	times.sort()
	var highest := _run.top_speed()
	for t: float in times:
		out.append(Vector2(_run.station_at(t), _run.speed_at(t) / highest if highest > 0.0 else 0.0))
	return out


## The `curvature` (left positive, as the backend bakes it) between two stations as points (station, share of the sharpest, right
## positive). Points on a straight line between their neighbours are left out, so a line of any length has a few hundred.
static func curve_points(stations: PackedFloat64Array, curvature: PackedFloat32Array, from_m: float, to_m: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	var count := mini(stations.size(), curvature.size())
	var sharpest := 0.0
	for k in count:
		if stations[k] >= from_m and stations[k] <= to_m:
			sharpest = maxf(sharpest, absf(curvature[k]))
	if sharpest <= 0.0:
		return out
	var held := -1  # the last point read and not yet written
	var low := -INF
	var high := INF
	for k in count:
		if stations[k] < from_m or stations[k] > to_m:
			continue
		var at := Vector2(stations[k], -curvature[k] / sharpest)
		if out.is_empty():
			out.append(at)
			continue
		var base := out[out.size() - 1]
		var run_m := at.x - base.x
		if held >= 0 and (run_m <= 0.0 or (at.y - base.y) / run_m < low or (at.y - base.y) / run_m > high):
			base = Vector2(stations[held], -curvature[held] / sharpest)
			out.append(base)
			run_m = at.x - base.x
			low = -INF
			high = INF
		held = k
		if run_m > 0.0:
			low = maxf(low, (at.y - CURVE_TOL - base.y) / run_m)
			high = minf(high, (at.y + CURVE_TOL - base.y) / run_m)
	if held >= 0:
		out.append(Vector2(stations[held], -curvature[held] / sharpest))
	return out


func curves() -> PackedVector2Array:
	return _curves


func trace() -> PackedVector2Array:
	return _trace


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED and _playhead != null:
		_playhead.queue_redraw()


func _on_resized() -> void:
	_layout_playhead()
	queue_redraw()


## Sizes the playhead to the plot and places it at the time it last showed, so a resize (or a preset switch) keeps it on its time (T-141).
func _layout_playhead() -> void:
	if _playhead == null:
		return
	var plot := plot_rect()
	_playhead.size = Vector2(GRIP_PX, plot.end.y - TOP_PX)
	_playhead.position = Vector2(x_for_time(_time) - GRIP_PX * 0.5, TOP_PX)
	_playhead.queue_redraw()


func _draw_playhead() -> void:
	var colour := _colour("playhead")
	_playhead.draw_rect(Rect2(0.0, 0.0, GRIP_PX, GRIP_PX), colour)
	_playhead.draw_rect(Rect2((GRIP_PX - PLAYHEAD_PX) * 0.5, 0.0, PLAYHEAD_PX, _playhead.size.y), colour)


func _draw() -> void:
	_draws += 1
	_draw_focus_box()
	if _run == null or _duration <= 0.0:
		return
	var plot := plot_rect()
	if plot.size.x <= 0.0 or plot.size.y <= 0.0:
		return
	var zero_y := plot.position.y + plot.size.y * CURVES_SHARE * 0.5
	_draw_curves(plot, zero_y)
	_draw_speed(plot)
	for i in _stops.size():
		var at := Vector2(stop_x(i), zero_y)
		draw_circle(at, RING_PX, _colour("ring"), true, -1.0, true)
		draw_circle(at, RING_PX, _colour("ink"), false, RING_LINE_PX, true)
	_draw_names(plot)


func _draw_curves(plot: Rect2, zero_y: float) -> void:
	var ink := _colour("ink")
	draw_line(Vector2(plot.position.x, zero_y), Vector2(plot.end.x, zero_y), ink, LINE_PX, true)
	if _curves.size() < 2:
		return
	var high := plot.size.y * CURVES_SHARE * 0.5 - LINE_PX
	var points := PackedVector2Array()
	for point: Vector2 in _curves:
		points.append(Vector2(x_for_station(point.x), zero_y - point.y * high))
	paint_curves(self, points, zero_y, _colour("curve"), ink, LINE_PX)


## Paints the curvature `points` on `item`, filled to the line at `zero_y`. The strip of the panel in VR paints with it too.
static func paint_curves(item: CanvasItem, points: PackedVector2Array, zero_y: float, fill: Color, ink: Color, line_px: float) -> void:
	for k in points.size() - 1:
		var a := points[k]
		var b := points[k + 1]
		if b.x <= a.x or (a.y == zero_y and b.y == zero_y):
			continue
		if (a.y - zero_y) * (b.y - zero_y) < 0.0:  # an S curve crosses the line here: two triangles
			var cross := Vector2(a.x + (b.x - a.x) * (a.y - zero_y) / (a.y - b.y), zero_y)
			_fill(item, PackedVector2Array([Vector2(a.x, zero_y), a, cross]), fill)
			_fill(item, PackedVector2Array([cross, b, Vector2(b.x, zero_y)]), fill)
		else:
			_fill(item, PackedVector2Array([Vector2(a.x, zero_y), a, b, Vector2(b.x, zero_y)]), fill)
	item.draw_polyline(points, ink, line_px, true)


static func _fill(item: CanvasItem, corners: PackedVector2Array, colour: Color) -> void:
	var colours := PackedColorArray()
	colours.resize(corners.size())
	colours.fill(colour)
	item.draw_primitive(corners, colours, PackedVector2Array())


func _draw_speed(plot: Rect2) -> void:
	draw_line(Vector2(plot.position.x, plot.end.y), Vector2(plot.end.x, plot.end.y), _colour("axis"), 1.0, true)
	if _trace.size() < 2:
		return
	var high := plot.size.y * (1.0 - CURVES_SHARE) - SPEED_PX
	var points := PackedVector2Array()
	for point: Vector2 in _trace:
		var at := Vector2(x_for_station(point.x), plot.end.y - point.y * high)
		if points.is_empty() or absf(at.x - points[points.size() - 1].x) >= 0.5 or absf(at.y - points[points.size() - 1].y) >= 0.5:
			points.append(at)
	if points.size() >= 2:
		draw_polyline(points, _colour("speed"), SPEED_PX, true)


func _draw_names(plot: Rect2) -> void:
	var font := get_theme_default_font()
	var font_size := CoypuTokens.SIZE_LABEL
	var baseline := plot.end.y + 3.0 + font.get_ascent(font_size)
	for entry: Dictionary in names():
		draw_string(font, Vector2(float(entry["x"]), baseline), String(entry["text"]), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, _colour("label"))


## What stands under the strip, from the left: `{text, x, width}`. The names of the stops, each under its ring and inside the strip; the first
## and the last, then the others from the left while they keep clear of those. A run without two named stops gets the chainage of its ends.
func names() -> Array[Dictionary]:
	var font := get_theme_default_font()
	var wanted: Array[Dictionary] = []
	for i in _stops.size():
		var text := String(stop(i).get("name", "")).strip_edges()
		if not text.is_empty():
			wanted.append({"text": text, "at": stop_x(i)})
	if wanted.size() < 2:
		wanted = [{"text": Fmt.station(_start_m), "at": x_for_station(_start_m)}, {"text": Fmt.station(_end_m), "at": x_for_station(_end_m)}]
	var plot := plot_rect()
	return placed_names(wanted, font, CoypuTokens.SIZE_LABEL, plot.position.x, plot.end.x, NAME_GAP_PX)


## The `wanted` names, each `{text, at}`, that fit between `left` and `right` at their columns: `{text, at, x, width}`, from the left.
static func placed_names(wanted: Array[Dictionary], font: Font, font_size: int, left: float, right: float, gap: float) -> Array[Dictionary]:
	if wanted.is_empty():
		return []
	wanted.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["at"]) < float(b["at"]))
	for entry: Dictionary in wanted:
		var width := font.get_string_size(String(entry["text"]), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		entry["width"] = width
		entry["x"] = clampf(float(entry["at"]) - width * 0.5, left, maxf(right - width, left))
	var order: Array[Dictionary] = [wanted[0]]
	if wanted.size() > 1:
		order.append(wanted[wanted.size() - 1])
	order.append_array(wanted.slice(1, wanted.size() - 1))
	var out: Array[Dictionary] = []
	for entry: Dictionary in order:
		var free := out.all(func(other: Dictionary) -> bool:
			return float(entry["x"]) >= float(other["x"]) + float(other["width"]) + gap \
				or float(other["x"]) >= float(entry["x"]) + float(entry["width"]) + gap)
		if free:
			out.append(entry)
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["x"]) < float(b["x"]))
	return out


## The row's focus box (T-162): the theme's accent box that the other controls draw when they have the focus.
func _draw_focus_box() -> void:
	if not has_focus():
		return
	var box := get_theme_stylebox(&"focus", &"Button") as StyleBoxFlat
	if box != null:
		draw_style_box(box, Rect2(Vector2.ZERO, size))


func _colour(item: String) -> Color:
	var name := StringName(item)
	if has_theme_color(name, &"TimelineScrub"):
		return get_theme_color(name, &"TimelineScrub")
	return _COLOURS[item]

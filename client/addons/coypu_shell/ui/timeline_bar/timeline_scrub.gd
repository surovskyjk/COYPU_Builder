class_name TimelineScrub
extends Control
## The scrub row of the timeline bar (T-141): the time axis with its "m:ss" labels, the run's speed trace drawn faintly behind it,
## the stop markers (a tick at each arrival, a shaded span to the departure, and a tooltip that names the stop) and the playhead.
##
## The static content (the trace, the markers and the axis) is built once per [method bind_run], never per frame. The playhead is
## a child that only moves, so a frame of play repaints nothing here. A press or a drag seeks: the row reports it through
## [signal scrubbed], and [TimelineBar] makes the transport call, so this control holds no clock of its own.

## A drag begins with a press on the row, and the bar pauses playback for it.
signal drag_started()
## The time under the pointer, in seconds, while the row is pressed or dragged.
signal scrubbed(seconds: float)
## The press is released, so the bar resumes if it was playing.
signal drag_ended()
## Left (-1) or Right (+1) on the focused row (T-162): the bar makes the step, as the transport's arrows do.
signal key_stepped(direction: int)

const MARGIN_PX := 16.0
const TRACE_TOP_PX := 4.0
const AXIS_PX := 22.0
const TICK_LEN_PX := 4.0
const LABEL_GAP_PX := 12.0
const TRACE_WIDTH_PX := 2.0
const MARKER_WIDTH_PX := 2.0
const MARKER_HIT_PX := 5.0
const PLAYHEAD_PX := 2.0
const MIN_HEIGHT_PX := 64.0
## The speed trace is sampled at this many points, spread evenly over the run.
const TRACE_SAMPLES := 512
const _COLOURS := {
	"trace": Color(0.2, 0.42, 0.72, 0.32),
	"span": Color(0.9, 0.5, 0.2, 0.22),
	"marker": Color(0.8, 0.36, 0.1),
	"axis": Color(0.5, 0.5, 0.5),
	"label": Color(0.2, 0.2, 0.2),
	"playhead": Color(0.15, 0.39, 0.92),
}
## The time ladder of the axis (T-141): the ticks are at the first of these steps whose spacing fits the labels. Past an hour the step is
## a whole number of hours.
const TICK_LADDER_S := [1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 60.0, 120.0, 300.0, 600.0, 900.0, 1800.0, 3600.0]
const HOUR_S := 3600.0

var _run: RunTable
var _duration := 0.0
## The time the playhead stands at, in seconds: kept so that a resize puts the playhead back where it is.
var _time := 0.0
## One entry per stop the run reaches, as [method RunTable.stop_times] gives them.
var _stops: Array[Dictionary] = []
## The speed trace as points (time fraction, speed fraction), both in [0, 1]: built once per bind.
var _trace := PackedVector2Array()
var _rebuilds := 0
var _draws := 0
var _dragging := false
var _playhead: ColorRect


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
	_playhead = ColorRect.new()
	_playhead.name = "Playhead"
	_playhead.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_playhead.color = _COLOURS["playhead"]
	_playhead.visible = false
	add_child(_playhead)
	resized.connect(_on_resized)


# --- binding ----------------------------------------------------------------------------------------------------------

## Shows `run` with its `stops` (the entries of [method RunTable.stop_times]), and builds the static content once.
func bind_run(run: RunTable, stops: Array[Dictionary]) -> void:
	_run = run
	_duration = run.duration()
	_stops = stops
	_rebuild_static()


func unbind_run() -> void:
	_run = null
	_duration = 0.0
	_time = 0.0
	_stops = []
	_trace = PackedVector2Array()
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
	_playhead.position.x = x_for_time(seconds) - PLAYHEAD_PX * 0.5


func playhead_x() -> float:
	return _playhead.position.x + PLAYHEAD_PX * 0.5


# --- geometry ---------------------------------------------------------------------------------------------------------

## The area of the axis and the trace, in the row's own coordinates: the axis runs along its bottom edge.
func plot_rect() -> Rect2:
	return Rect2(MARGIN_PX, TRACE_TOP_PX, maxf(size.x - 2.0 * MARGIN_PX, 0.0), maxf(size.y - AXIS_PX - TRACE_TOP_PX, 0.0))


func x_for_time(seconds: float) -> float:
	var plot := plot_rect()
	if _duration <= 0.0:
		return plot.position.x
	return plot.position.x + clampf(seconds / _duration, 0.0, 1.0) * plot.size.x


## The step between the axis ticks (T-141): the first of [constant TICK_LADDER_S] whose ticks are at least `min_px` apart over `px` pixels
## of plot. Past the ladder, a whole number of hours. Zero for an empty run or plot.
func tick_step(px: float, min_px: float) -> float:
	if _duration <= 0.0 or px <= 0.0:
		return 0.0
	for step: float in TICK_LADDER_S:
		if step / _duration * px >= min_px:
			return step
	return HOUR_S * ceilf(min_px * _duration / (px * HOUR_S))


## The time under column `x`, clamped to the run.
func time_at_x(x: float) -> float:
	var plot := plot_rect()
	if _duration <= 0.0 or plot.size.x <= 0.0:
		return 0.0
	return clampf((x - plot.position.x) / plot.size.x, 0.0, 1.0) * _duration


## The index of the stop at column `x`, or -1 (T-141): the stop whose arrival tick lies within [constant MARKER_HIT_PX] of `x`, nearest
## first; failing that, the stop whose shaded dwell span holds `x`, so its tooltip shows over the span as well as over the tick.
func stop_index_at(x: float) -> int:
	var best := -1
	var best_distance := MARKER_HIT_PX
	for i in _stops.size():
		var distance := absf(x_for_time(arrival_s(i)) - x)
		if distance <= best_distance:
			best = i
			best_distance = distance
	if best >= 0:
		return best
	for i in _stops.size():
		if x >= x_for_time(arrival_s(i)) and x < x_for_time(departure_s(i)):
			return i
	return -1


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


## The run's speed at [constant TRACE_SAMPLES] instants, as fractions of the duration and of the highest speed.
func _build_trace() -> PackedVector2Array:
	var out := PackedVector2Array()
	if _run == null or _duration <= 0.0:
		return out
	var count := TRACE_SAMPLES
	var speeds := PackedFloat64Array()
	speeds.resize(count)
	var highest := 0.0
	for k in count:
		var speed := _run.speed_at(_duration * float(k) / float(count - 1))
		speeds[k] = speed
		highest = maxf(highest, speed)
	out.resize(count)
	for k in count:
		var fraction := speeds[k] / highest if highest > 0.0 else 0.0
		out[k] = Vector2(float(k) / float(count - 1), fraction)
	return out


func _on_resized() -> void:
	_layout_playhead()
	queue_redraw()


## Sizes the playhead to the plot and places it at the time it last showed, so a resize (or a preset switch) keeps it on its time (T-141).
func _layout_playhead() -> void:
	if _playhead == null:
		return
	var plot := plot_rect()
	_playhead.size = Vector2(PLAYHEAD_PX, plot.size.y)
	_playhead.position = Vector2(x_for_time(_time) - PLAYHEAD_PX * 0.5, plot.position.y)


func _draw() -> void:
	_draws += 1
	_draw_focus_box()
	if _run == null or _duration <= 0.0:
		return
	var plot := plot_rect()
	if plot.size.x <= 0.0 or plot.size.y <= 0.0:
		return
	var axis_y := plot.end.y

	for i in _stops.size():
		var left := x_for_time(arrival_s(i))
		var right := x_for_time(departure_s(i))
		draw_rect(Rect2(left, plot.position.y, maxf(right - left, 1.0), plot.size.y), _colour("span"))

	if _trace.size() >= 2:
		var points := PackedVector2Array()
		points.resize(_trace.size())
		for k in _trace.size():
			points[k] = Vector2(plot.position.x + _trace[k].x * plot.size.x, axis_y - _trace[k].y * plot.size.y)
		draw_polyline(points, _colour("trace"), TRACE_WIDTH_PX, true)

	for i in _stops.size():
		var x := x_for_time(arrival_s(i))
		draw_line(Vector2(x, plot.position.y), Vector2(x, axis_y), _colour("marker"), MARKER_WIDTH_PX, true)

	draw_line(Vector2(plot.position.x, axis_y), Vector2(plot.end.x, axis_y), _colour("axis"), 1.0, true)
	_draw_axis_labels(plot, axis_y)


## The tick labels: "m:ss" at the first step of the time ladder that keeps them apart, measured with the widest label the duration gives.
func _draw_axis_labels(plot: Rect2, axis_y: float) -> void:
	var font := get_theme_default_font()
	var font_size := get_theme_default_font_size()
	var widest := font.get_string_size(TimelineBar.format_tick(_duration), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	var step := tick_step(plot.size.x, widest + LABEL_GAP_PX)
	for seconds: float in ProfilePanel.ticks_at(0.0, _duration, step):
		var x := x_for_time(seconds)
		draw_line(Vector2(x, axis_y), Vector2(x, axis_y + TICK_LEN_PX), _colour("axis"), 1.0, true)
		var text := TimelineBar.format_tick(seconds)
		var width := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		var baseline := Vector2(x - width * 0.5, axis_y + TICK_LEN_PX + font.get_ascent(font_size))
		draw_string(font, baseline, text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, _colour("label"))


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

class_name XrLineStrip
extends Control
## The strip along the line on the panel in VR (T-355, the manual's alignment strip): the curvature on a zero line, right curves above and
## left ones below, the stops as rings, each joined to its name, the train as a tick under the line, and a handle at the place shown.
##
## The ray chooses a place on it: a press or a drag moves the handle ([signal chosen]), and a press near a stop or on its name takes the stop itself.
## The curvature is the frame table's, baked by the backend; the chainage of a press is where it falls between the ends of the line.

## The ray chose the place at `station_m`.
signal chosen(station_m: float)
## The strip was pressed: the hand feels it, as a button.
signal pressed()

## Room on both sides, so the handle can stand at the ends of the line.
const MARGIN_PX := 22.0
const NAMES_PX := 50.0
## A press this near to a stop takes the stop: half of the least target ([constant XrPanelStyle.TARGET_DEG]).
const SNAP_PX := 35.0
const HANDLE_PX := 15.0
const STEM_PX := 6.0
const RING_PX := 11.0
const RING_LINE_PX := 4.0
const LINE_PX := 3.0
const TRAIN_PX := 16.0
const NAME_GAP_PX := 26.0

var _start_m := 0.0
var _end_m := 0.0
var _curves := PackedVector2Array()
var _stops: Array[Dictionary] = []
var _shown := NAN
var _train := NAN
var _pressed := false
var _hover := false


func _init() -> void:
	custom_minimum_size = Vector2(0.0, 150.0)
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	mouse_filter = Control.MOUSE_FILTER_STOP
	focus_mode = Control.FOCUS_NONE
	resized.connect(queue_redraw)
	mouse_entered.connect(_set_hover.bind(true))
	mouse_exited.connect(_set_hover.bind(false))


## Shows the line from `start_m` to `end_m` with its curves ([method TimelineScrub.curve_points]) and `stops`, each `{name, station_m}`.
func set_line(start_m: float, end_m: float, curves: PackedVector2Array, stops: Array[Dictionary]) -> void:
	_start_m = start_m
	_end_m = end_m
	_curves = curves
	_stops = stops
	queue_redraw()


func has_line() -> bool:
	return _end_m > _start_m


## Moves the handle to `station_m`, and the train's tick to `train_m`; NAN for none. It repaints when one of them moves by half a pixel.
func set_marks(station_m: float, train_m: float) -> void:
	if _same(station_m, _shown) and _same(train_m, _train):
		return
	_shown = station_m
	_train = train_m
	queue_redraw()


func _same(a: float, b: float) -> bool:
	return is_nan(a) and is_nan(b) or not is_nan(a) and not is_nan(b) and absf(x_of(a) - x_of(b)) < 0.5


func x_of(station_m: float) -> float:
	if not has_line():
		return MARGIN_PX
	return MARGIN_PX + clampf((station_m - _start_m) / (_end_m - _start_m), 0.0, 1.0) * (size.x - 2.0 * MARGIN_PX)


## The chainage at `at`: a stop's own on its name and where its ring is near.
func station_at(at: Vector2) -> float:
	var x := at.x
	if at.y >= size.y - NAMES_PX:
		for entry: Dictionary in names():
			if x >= float(entry["x"]) and x <= float(entry["x"]) + float(entry["width"]):
				return float(entry["station_m"])
	var best := -1
	var nearest := SNAP_PX
	for index in _stops.size():
		var away := absf(x_of(float(_stops[index]["station_m"])) - x)
		if away <= nearest:
			best = index
			nearest = away
	if best >= 0:
		return float(_stops[best]["station_m"])
	return lerpf(_start_m, _end_m, clampf((x - MARGIN_PX) / maxf(size.x - 2.0 * MARGIN_PX, 1.0), 0.0, 1.0))


func _set_hover(on: bool) -> void:
	_hover = on
	queue_redraw()


func _gui_input(event: InputEvent) -> void:
	var button := event as InputEventMouseButton
	var motion := event as InputEventMouseMotion
	if not has_line():
		return
	if button != null and button.button_index == MOUSE_BUTTON_LEFT:
		_pressed = button.pressed
		if _pressed:
			pressed.emit()
			chosen.emit(station_at(button.position))
		accept_event()
	elif motion != null and _pressed:
		_pressed = (motion.button_mask & MOUSE_BUTTON_MASK_LEFT) != 0
		if _pressed:
			chosen.emit(station_at(Vector2(motion.position.x, 0.0)))  # a drag goes along the line, over the names too
		accept_event()


func _draw() -> void:
	if not has_line():
		return
	var ink := XrPanelStyle.TEXT
	var bottom := size.y - NAMES_PX
	var zero_y := bottom * 0.5
	draw_line(Vector2(x_of(_start_m), zero_y), Vector2(x_of(_end_m), zero_y), ink, LINE_PX, true)
	if _curves.size() >= 2:
		var points := PackedVector2Array()
		for point: Vector2 in _curves:
			points.append(Vector2(x_of(point.x), zero_y - point.y * (zero_y - 2.0 * LINE_PX)))
		TimelineScrub.paint_curves(self, points, zero_y, XrPanelStyle.HOVER, ink, LINE_PX)
	var written := names()
	for entry: Dictionary in written:
		draw_line(Vector2(float(entry["at"]), zero_y), Vector2(float(entry["at"]), bottom + 6.0), XrPanelStyle.DIM, LINE_PX * 0.67)
	for stop: Dictionary in _stops:
		var at := Vector2(x_of(float(stop["station_m"])), zero_y)
		draw_circle(at, RING_PX, XrPanelStyle.BACKGROUND, true, -1.0, true)
		draw_circle(at, RING_PX, ink, false, RING_LINE_PX, true)
	if not is_nan(_train):
		var foot := Vector2(x_of(_train), zero_y + RING_PX + RING_LINE_PX)
		draw_colored_polygon(PackedVector2Array([foot, foot + Vector2(TRAIN_PX * 0.7, TRAIN_PX), foot + Vector2(-TRAIN_PX * 0.7, TRAIN_PX)]), ink)
	if not is_nan(_shown):
		var x := x_of(_shown)
		draw_line(Vector2(x, 0.0), Vector2(x, bottom), XrPanelStyle.HIGHLIGHT, STEM_PX)
		draw_circle(Vector2(x, zero_y), HANDLE_PX + 4.0, XrPanelStyle.BACKGROUND, true, -1.0, true)
		draw_circle(Vector2(x, zero_y), HANDLE_PX, ink if _hover else XrPanelStyle.HIGHLIGHT, true, -1.0, true)
	var font := get_theme_default_font()
	for entry: Dictionary in written:
		draw_string(font, Vector2(float(entry["x"]), bottom + 4.0 + font.get_ascent(XrPanelStyle.FONT_PX)), String(entry["text"]),
				HORIZONTAL_ALIGNMENT_LEFT, -1, XrPanelStyle.FONT_PX, ink)


## The names that fit under the strip, from the left, as [method TimelineScrub.placed_names] gives them.
func names() -> Array[Dictionary]:
	var wanted: Array[Dictionary] = []
	for stop: Dictionary in _stops:
		wanted.append({"text": String(stop["name"]), "at": x_of(float(stop["station_m"])), "station_m": float(stop["station_m"])})
	return TimelineScrub.placed_names(wanted, get_theme_default_font(), XrPanelStyle.FONT_PX, 0.0, size.x, NAME_GAP_PX)

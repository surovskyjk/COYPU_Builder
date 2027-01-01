class_name PlanRow
extends Control
## The row *Plan* above the profile (T-359): the curvature of the line over the stations of the plot below, read from the `horizontal`
## rows of `alignment.bands`. Right curves are above the line and left curves below, as in the strip along the line. It computes no
## geometry: an arc stands at its height in proportion to 1/R against the sharpest curve, and a transition is the ramp to it.

const HEIGHT_PX := 54.0
const AMPLITUDE_PX := 17.0
const SIDE_GAP_PX := 6.0
const LABEL_GAP_PX := 2.0

static var _COLOURS := CoypuLook.profile()

var _rows: Array = []
var _window := Vector2.ZERO
var _plot_x := 0.0
var _plot_w := 0.0
var _labels: Array = []


func _init() -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	custom_minimum_size.y = HEIGHT_PX


func set_rows(rows: Array) -> void:
	_rows = rows
	queue_redraw()


## The station window and where the plot lies across the row, as [method BandsStrip.set_view] takes them.
func set_view(window: Vector2, plot_x: float, plot_w: float) -> void:
	if window == _window and plot_x == _plot_x and plot_w == _plot_w:
		return
	_window = window
	_plot_x = plot_x
	_plot_w = plot_w
	queue_redraw()


## The radii the last drawing wrote, each with its `rect` and `text`.
func drawn_labels() -> Array:
	return _labels


func x_of(station: float) -> float:
	return _plot_x + (station - _window.x) / maxf(_window.y - _window.x, 1e-9) * _plot_w


## The element of `rows` at `station`, or an empty dictionary.
static func element_at(rows: Array, station: float) -> Dictionary:
	for row: Dictionary in rows:
		if station >= float(row["s0"]) and station <= float(row["s1"]) and float(row["s1"]) > float(row["s0"]):
			return row
	return {}


## The signed curvature (right positive) at the start and the end of the row `i`: a line has none, an arc its own, and a transition
## runs from its neighbour's to its curve's (an entry) or from its curve's to its neighbour's (an exit).
static func curvature_ends(rows: Array, i: int) -> Vector2:
	var row: Dictionary = rows[i]
	var kind := String(row["kind"])
	if kind == "line" or row.get("radius") == null or float(row["radius"]) <= 0.0:
		return Vector2.ZERO
	var k := 1.0 / float(row["radius"]) * (1.0 if String(row["direction"]) == "right" else -1.0)
	if kind == "arc":
		return Vector2(k, k)
	var previous: Dictionary = rows[i - 1] if i > 0 else {}
	var next: Dictionary = rows[i + 1] if i + 1 < rows.size() else {}
	if _same_curve(row, next):
		return Vector2(0.0, k)
	if _same_curve(row, previous):
		return Vector2(k, 0.0)
	if previous.is_empty() or String(previous["kind"]) == "line":
		return Vector2(0.0, k)
	return Vector2(k, 0.0)


## Whether `other` is the arc of the curve the transition `row` belongs to: an arc of the same R turning the same way.
static func _same_curve(row: Dictionary, other: Dictionary) -> bool:
	return not other.is_empty() and String(other["kind"]) == "arc" and other.get("radius") == row.get("radius") \
		and String(other["direction"]) == String(row["direction"])


## The diagram in the row's pixels: (x, y) points from the left edge of the plot to its right edge.
func diagram() -> PackedVector2Array:
	var points := PackedVector2Array()
	if _plot_w <= 0.0 or _window.y <= _window.x:
		return points
	var sharpest := 0.0
	for row: Dictionary in _rows:
		if row.get("radius") != null and float(row["radius"]) > 0.0:
			sharpest = maxf(sharpest, 1.0 / float(row["radius"]))
	var scale := AMPLITUDE_PX / sharpest if sharpest > 0.0 else 0.0
	var axis := size.y * 0.5
	for i in _rows.size():
		var s0 := float(_rows[i]["s0"])
		var s1 := float(_rows[i]["s1"])
		if s1 <= s0 or s1 < _window.x or s0 > _window.y:
			continue
		var ends := curvature_ends(_rows, i)
		for s: float in [maxf(s0, _window.x), minf(s1, _window.y)]:
			points.append(Vector2(x_of(s), axis - lerpf(ends.x, ends.y, (s - s0) / (s1 - s0)) * scale))
	return points


func _colour(item: StringName) -> Color:
	return get_theme_color(item, &"ProfilePanel") if has_theme_color(item, &"ProfilePanel") else _COLOURS[item]


func _draw() -> void:
	_labels = []
	var font := get_theme_default_font()
	var font_size := CoypuTokens.SIZE_NOTE
	var axis := size.y * 0.5
	var ascent := font.get_ascent(font_size)
	var line := font.get_height(font_size)
	for side: Array in [[tr("right", "side of a curve"), axis - AMPLITUDE_PX + LABEL_GAP_PX], [tr("left", "side of a curve"), axis + AMPLITUDE_PX - LABEL_GAP_PX]]:
		var width := font.get_string_size(side[0], HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		draw_string(font, Vector2(_plot_x - width - SIDE_GAP_PX, float(side[1]) - line * 0.5 + ascent).round(), side[0], HORIZONTAL_ALIGNMENT_LEFT, -1,
			font_size, _colour(&"label"))
	var points := diagram()
	if points.is_empty():
		return
	var ink := _colour(&"ink")
	_fill_runs(points, axis, _colour(&"curve"))
	draw_polyline(points, ink, 1.2, true)
	draw_line(Vector2(_plot_x, axis), Vector2(_plot_x + _plot_w, axis), ink, 1.0)
	var candidates: Array = []
	for row: Dictionary in _rows:
		if String(row["kind"]) != "arc" or row.get("radius") == null or float(row["s1"]) < _window.x or float(row["s0"]) > _window.y:
			continue
		var text := tr("R=%s") % Fmt.number(float(row["radius"]), 0)
		var width := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		var from := x_of(maxf(float(row["s0"]), _window.x))
		var to := x_of(minf(float(row["s1"]), _window.y))
		# Wider than its curve, it would stand over the next one.
		if width > to - from:
			continue
		var centre := 0.5 * (from + to)
		var top := axis + LABEL_GAP_PX if String(row["direction"]) == "right" else axis - LABEL_GAP_PX - line
		candidates.append({"rect": Rect2(centre - width * 0.5, top, width, line), "priority": 1, "text": text})
	_labels = BandsStrip.place_labels(candidates, _plot_x, _plot_x + _plot_w)
	for label: Dictionary in _labels:
		var rect: Rect2 = label["rect"]
		draw_string(font, Vector2(rect.position.x, rect.position.y + ascent).round(), label["text"], HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, _colour(&"label"))


## Fills between the line and each stretch of the diagram that leaves it. Consecutive points are never on two sides of the line except
## where two curves meet, and there the fill is split.
func _fill_runs(points: PackedVector2Array, axis: float, colour: Color) -> void:
	for i in range(1, points.size()):
		var a := points[i - 1]
		var b := points[i]
		if b.x - a.x < 0.01:
			continue
		if (a.y - axis) * (b.y - axis) < 0.0:
			var middle := Vector2(lerpf(a.x, b.x, (axis - a.y) / (b.y - a.y)), axis)
			_fill(a, middle, axis, colour)
			_fill(middle, b, axis, colour)
		else:
			_fill(a, b, axis, colour)


func _fill(a: Vector2, b: Vector2, axis: float, colour: Color) -> void:
	var polygon := ProfilePanel.clean_polygon(PackedVector2Array([Vector2(a.x, axis), a, b, Vector2(b.x, axis)]), ProfilePanel.AREA_MIN_PIXELS, ProfilePanel.EPS_PIXELS)
	if polygon.size() >= 3:
		draw_colored_polygon(polygon, colour)

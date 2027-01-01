class_name CabSheet
extends Control
## Everything flat on the driver's desk, drawn on one sheet that the fittings show in parts (T-327): the driver's display, the display beside it with
## the run's stops, the two gauges, the radio's display and the words on the keys. One sheet costs one small viewport and no draw call of the scene.
##
## The driver's display is arranged in the manner of an ETCS display, drawn anew here from its general idea. It is an illustration, not a certified
## display, and says so on its lowest line. Its values are [CabReadings]'.

const SIZE := Vector2i(1024, 600)
const DRIVER := Rect2(0, 0, 640, 480)
const SIDE := Rect2(640, 0, 384, 288)
const GAUGES: Array[Rect2] = [Rect2(640, 288, 192, 192), Rect2(832, 288, 192, 192)]
const RADIO := Rect2(640, 480, 240, 120)
const _KEY := Vector2(128, 104)

const BACK := Color(0.012, 0.067, 0.133)
const PANE := Color(0.024, 0.105, 0.19)
const WHITE := Color(1, 1, 1)
const GREY := Color(0.765, 0.765, 0.765)
const MID := Color(0.588, 0.588, 0.588)
const DARK := Color(0.333, 0.333, 0.333)
const SHADE := Color(0.10, 0.17, 0.26)
const YELLOW := Color(0.875, 0.875, 0.0)
const ORANGE := Color(0.918, 0.569, 0.0)
const GREEN := Color(0.25, 0.85, 0.40)
const AMBER := Color(1.0, 0.66, 0.16)

## The dials there are, in km/h; the smallest that holds the run's and the line's greatest speed is shown.
const DIALS: Array[int] = [60, 100, 140, 180, 250, 400]
const DIAL_FROM_DEG := -144.0
const DIAL_TO_DEG := 144.0
const _CENTRE := Vector2(196, 176)
const _DIAL_R := 126.0
## The planning strip: its field, and the distances its lines stand at.
const _PLAN := Rect2(346, 34, 284, 316)
const _PLAN_LINES: Array[int] = [0, 100, 200, 300, 400, 500, 1000, 2000, 4000]
const _BAR := Rect2(26, 66, 14, 232)

var readings := CabReadings.EMPTY.duplicate(true)
var switches: CabSwitches
var _font: Font
var _dial := 0


func _init() -> void:
	name = "CabSheet"
	size = Vector2(SIZE)
	mouse_filter = Control.MOUSE_FILTER_IGNORE


## `cell` in parts of the sheet, as the fittings' UV wants it.
static func part(cell: Rect2) -> Rect2:
	return Rect2(cell.position / Vector2(SIZE), cell.size / Vector2(SIZE))


static func key(index: int) -> Rect2:
	return Rect2(Vector2(index * _KEY.x, 480), Vector2(_KEY.x, _KEY.y))


## The dial for a greatest speed of `top_ms`.
static func dial_of(top_ms: float) -> int:
	for value in DIALS:
		if top_ms * CabReadings.KMH <= value + 0.5:
			return value
	return DIALS[-1]


static func angle_of(speed_kmh: float, dial: int) -> float:
	return deg_to_rad(lerpf(DIAL_FROM_DEG, DIAL_TO_DEG, clampf(speed_kmh / dial, 0.0, 1.0)))


## How far up the planning strip a distance lies, 0 to 1: even to 100 m and by its logarithm after that.
static func plan_height(metres: float) -> float:
	if metres <= 100.0:
		return 0.10 * maxf(metres, 0.0) / 100.0
	return minf(0.10 + 0.90 * log(metres / 100.0) / log(CabReadings.AHEAD_M / 100.0), 1.0)


func _draw() -> void:
	_font = ThemeDB.fallback_font
	draw_rect(Rect2(Vector2.ZERO, size), Color.BLACK)
	_draw_driver()
	_draw_side()
	_draw_gauges()
	_draw_radio()
	if switches != null:
		for i in CabSwitches.IDS.size():
			_draw_key(key(i), CabSwitches.IDS[i])


func _text(text: String, at: Vector2, px: int, color: Color, align := HORIZONTAL_ALIGNMENT_LEFT, wide := -1.0) -> void:
	draw_string(_font, at, text, align, wide, px, color)


## `text` with its middle at `at`.
func _middle(text: String, at: Vector2, px: int, color: Color) -> void:
	var box := _font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, px)
	draw_string(_font, at + Vector2(-box.x * 0.5, _font.get_ascent(px) * 0.36), text, HORIZONTAL_ALIGNMENT_LEFT, -1, px, color)


## `text` cut to `wide` pixels.
func _fitted(text: String, wide: float, px: int) -> String:
	if _font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, px).x <= wide:
		return text
	var cut := text
	while cut.length() > 1 and _font.get_string_size(cut + "…", HORIZONTAL_ALIGNMENT_LEFT, -1, px).x > wide:
		cut = cut.left(-1)
	return cut.strip_edges() + "…"


# --- the driver's display ---------------------------------------------------------------------------------------------


func _draw_driver() -> void:
	draw_rect(DRIVER, BACK)
	if not bool(readings["bound"]):
		_middle(tr("No run", "cab"), DRIVER.get_center(), 26, GREY)
		_draw_note()
		return
	_draw_target()
	_draw_dial()
	_draw_plan()
	_draw_lines()
	_middle(stale_text(readings), Vector2(_CENTRE.x + 26, 16), 20, ORANGE)
	_draw_note()


func _draw_note() -> void:
	draw_rect(Rect2(0, 456, 640, 24), PANE)
	_middle(tr("Illustration, not a certified display", "cab"), Vector2(320, 468), 18, GREY)


## The distance to the next lower speed or stop, in figures and as a bar up to 1 000 m.
func _draw_target() -> void:
	if readings["target"] == CabReadings.NO_TARGET:
		return
	var metres := float(readings["target_m"])
	_middle(Fmt.distance(metres), Vector2(50, 44), 24, WHITE)
	var top := _BAR.position.y
	for i in 11:
		var y := _BAR.end.y - _bar_height(i * 100.0)
		draw_line(Vector2(12 if i in [0, 5, 10] else 17, y), Vector2(23, y), GREY, 2.0 if i in [0, 5, 10] else 1.0)
	var high := _bar_height(minf(metres, 1000.0))
	draw_rect(Rect2(_BAR.position.x, _BAR.end.y - high, _BAR.size.x, high), GREY)
	if metres > 1000.0:
		draw_colored_polygon(PackedVector2Array([Vector2(_BAR.position.x - 3, top - 2), Vector2(_BAR.end.x + 3, top - 2), Vector2(_BAR.get_center().x, top - 10)]), GREY)


func _bar_height(metres: float) -> float:
	return _BAR.size.y * (metres / 100.0 * 0.22 if metres <= 100.0 else 0.22 + 0.78 * log(metres / 100.0) / log(10.0))


func _on_dial(speed_kmh: float, r: float) -> Vector2:
	var a := angle_of(speed_kmh, _dial)
	return _CENTRE + Vector2(sin(a), -cos(a)) * r


func _arc(from_kmh: float, to_kmh: float, inner: float, outer: float, color: Color) -> void:
	if to_kmh <= from_kmh:
		return
	var a := angle_of(from_kmh, _dial) - PI * 0.5
	var b := angle_of(to_kmh, _dial) - PI * 0.5
	draw_arc(_CENTRE, (inner + outer) * 0.5, a, b, maxi(4, int((b - a) * 24.0)), color, outer - inner, true)


## Whether the speed is marked as too high: only on a run that Builder computed for the design as it stands. Another run was not made for these speeds.
static func goes_too_fast(read: Dictionary) -> bool:
	return bool(read["judged"]) and float(read["speed_ms"]) * CabReadings.KMH > float(read["permitted_ms"]) * CabReadings.KMH + 1.0


func _draw_dial() -> void:
	_dial = dial_of(float(readings["top_ms"]))
	var speed := float(readings["speed_ms"]) * CabReadings.KMH
	var permitted := float(readings["permitted_ms"]) * CabReadings.KMH
	var known := not is_nan(permitted)
	var over := goes_too_fast(readings)
	var step := 10 if _dial <= 250 else 20
	var named := 20 if _dial <= 180 else 50
	if _dial <= 60:
		named = 10
	for value in range(0, _dial + 1, step if _dial > 60 else 5):
		var long := value % named == 0
		draw_line(_on_dial(value, _DIAL_R - (24.0 if long else 14.0)), _on_dial(value, _DIAL_R), WHITE, 2.5 if long else 1.5, true)
		if long:
			_middle(Fmt.count(value), _on_dial(value, _DIAL_R - 42.0), 20, WHITE)
	if known:
		var lower := float(readings["target_ms"]) * CabReadings.KMH if readings["target"] == CabReadings.TO_SPEED else permitted
		_arc(0.0, minf(lower, permitted), _DIAL_R + 4.0, _DIAL_R + 13.0, DARK)
		_arc(minf(lower, permitted), permitted, _DIAL_R + 4.0, _DIAL_R + 13.0, GREY)
		if over:
			_arc(permitted, speed, _DIAL_R - 8.0, _DIAL_R + 13.0, ORANGE)
		# The hook at the permitted speed.
		var end := angle_of(permitted, _dial) - PI * 0.5
		draw_arc(_CENTRE, _DIAL_R + 2.5, end - 0.035, end + 0.012, 4, GREY if not over else ORANGE, 21.0, true)
	var color := ORANGE if over else GREY
	var along := (_on_dial(speed, 1.0) - _CENTRE)
	var across := Vector2(-along.y, along.x)
	draw_colored_polygon(PackedVector2Array([_CENTRE + across * 6.5, _CENTRE + along * 74.0 + across * 6.5, _CENTRE + along * 86.0 + across * 2.0,
		_CENTRE + along * 107.0 + across * 2.0, _CENTRE + along * 107.0 - across * 2.0, _CENTRE + along * 86.0 - across * 2.0,
		_CENTRE + along * 74.0 - across * 6.5, _CENTRE - across * 6.5]), color)
	draw_circle(_CENTRE, 33.0, color, true, -1.0, true)
	_middle(Fmt.count(roundi(speed)), _CENTRE, 28, Color.BLACK)
	_middle("km/h", _CENTRE + Vector2(0, 92), 18, GREY)


## The line ahead up to 4 km: the gradients, the speeds that change and the stops.
func _draw_plan() -> void:
	draw_rect(_PLAN, PANE)
	var strip := Rect2(_PLAN.position.x + 58, _PLAN.position.y, 40, _PLAN.size.y)
	var up := func(metres: float) -> float: return _PLAN.end.y - 8.0 - (_PLAN.size.y - 16.0) * plan_height(metres)
	for metres in _PLAN_LINES:
		var y: float = up.call(metres)
		draw_line(Vector2(strip.position.x, y), Vector2(_PLAN.end.x - 6, y), GREY if metres in [0, 500, 4000] else DARK, 2.0 if metres == 0 else 1.0)
		if metres in [0, 100, 200, 500, 1000, 2000, 4000]:
			_text(Fmt.count(metres), Vector2(_PLAN.position.x + 2, y + 6), 18, GREY, HORIZONTAL_ALIGNMENT_RIGHT, 50)
	for row: Array in readings["gradients"]:
		var y1: float = up.call(minf(row[1], CabReadings.AHEAD_M))
		var y0: float = up.call(row[0])
		var box := Rect2(strip.position.x + 3, y1 + 0.5, strip.size.x - 6, maxf(y0 - y1 - 1.0, 1.0))
		var value: int = row[2]
		# As on the lines' own signs of gradient: light uphill, dark downhill.
		draw_rect(box, GREY if value >= 0 else DARK)
		if box.size.y >= 17.0:
			_middle(Fmt.count(absi(value)), box.get_center(), 17, Color.BLACK if value >= 0 else WHITE)
		if box.size.y >= 46.0 and value != 0:
			for y: float in [box.position.y + 9, box.end.y - 9]:
				_middle("+" if value > 0 else "−", Vector2(box.get_center().x, y), 15, Color.BLACK if value > 0 else WHITE)
	var x := strip.end.x + 14
	var used: Array[float] = []
	for change: Dictionary in readings["speeds"]:
		var y: float = up.call(change["m"])
		if used.any(func(other: float) -> bool: return absf(other - y) < 17.0):
			continue
		used.append(y)
		var lower := _is_lower(change)
		var tri := PackedVector2Array([Vector2(x - 7, y - 5), Vector2(x + 7, y - 5), Vector2(x, y + 6)]) if lower \
				else PackedVector2Array([Vector2(x - 7, y + 5), Vector2(x + 7, y + 5), Vector2(x, y - 6)])
		draw_colored_polygon(tri, YELLOW if lower and readings["target"] == CabReadings.TO_SPEED and is_equal_approx(change["ms"], readings["target_ms"]) else GREY)
		_text(Fmt.count(roundi(float(change["ms"]) * CabReadings.KMH)), Vector2(x + 10, y + 6), 18, WHITE)
	used.clear()
	for stop: Dictionary in readings["stops_ahead"]:
		var y: float = up.call(stop["m"])
		if used.any(func(other: float) -> bool: return absf(other - y) < 17.0):
			continue
		used.append(y)
		draw_rect(Rect2(x + 46, y - 6, 12, 12), YELLOW)
		_text(_fitted(String(stop["name"]) if not String(stop["name"]).is_empty() else tr("Stop", "cab"), 104, 17), Vector2(x + 63, y + 6), 17, WHITE)
	_text(tr("Ahead [m]", "cab"), Vector2(_PLAN.position.x + 2, _PLAN.position.y - 10), 17, GREY)


## Whether the speed falls at `change`, seen from the one before it.
func _is_lower(change: Dictionary) -> bool:
	var before := float(readings["permitted_ms"])
	for other: Dictionary in readings["speeds"]:
		if other == change:
			break
		before = float(other["ms"])
	return float(change["ms"]) < before


## The lines under the dial: what the target is, where the permitted speed comes from, the gradient, the place and the time.
func _draw_lines() -> void:
	draw_rect(Rect2(0, 356, 640, 100), PANE)
	var y := 381.0
	_text(_fitted(target_text(readings), 620, 24), Vector2(12, y), 24, WHITE)
	var permitted := float(readings["permitted_ms"])
	_text(_fitted(permitted_text(readings), 620, 20), Vector2(12, y + 28), 20, WHITE if not is_nan(permitted) else MID)
	_text(place_text(readings), Vector2(12, y + 63), 20, GREY)
	_text(time_text(readings), Vector2(330, y + 63), 22, WHITE, HORIZONTAL_ALIGNMENT_RIGHT, 298)


static func place_text(read: Dictionary) -> String:
	var place := Fmt.station(float(read["station_m"]))
	if is_nan(read["gradient"]):
		return place
	return place + "   " + TranslationServer.translate("Gradient %s ‰", "cab") % Fmt.signed(float(read["gradient"]), 1)


## What stands over the dial when the project changed after the run was made: the speeds, the stops and the time are then of before.
static func stale_text(read: Dictionary) -> String:
	return TranslationServer.translate("Run out of date", "cab") if bool(read["run_is_old"]) else ""


## The permitted speed and what it is: the track's, for the tier of the run.
static func permitted_text(read: Dictionary) -> String:
	if is_nan(read["permitted_ms"]):
		return TranslationServer.translate("No permitted speed for this run", "cab")
	var text := TranslationServer.translate("Track's permitted speed for %s: %s km/h", "cab") % [String(read["tier"]), Fmt.count(roundi(float(read["permitted_ms"]) * CabReadings.KMH))]
	return text + ", " + TranslationServer.translate("provisional", "cab") if bool(read["provisional"]) else text


static func target_text(read: Dictionary) -> String:
	var name := String(read["stop_name"])
	if bool(read["at_stop"]):
		return TranslationServer.translate("At the stop", "cab") + (": " + name if not name.is_empty() else "")
	match read["target"]:
		CabReadings.TO_SPEED:
			return TranslationServer.translate("Down to %s km/h in %s", "cab") % [Fmt.count(roundi(float(read["target_ms"]) * CabReadings.KMH)), Fmt.distance(float(read["target_m"]))]
		CabReadings.TO_STOP:
			return TranslationServer.translate("Stop in %s", "cab") % Fmt.distance(float(read["target_m"])) + (": " + name if not name.is_empty() else "")
	return ""


## The clock, and which clock it is: a run knows no time of the day, so its own time since its start is named so.
static func time_text(read: Dictionary) -> String:
	var clock := Fmt.duration(float(read["time_s"]), true)
	return (TranslationServer.translate("Plan's time %s", "cab") if bool(read["plan_clock"]) else TranslationServer.translate("Run time %s", "cab")) % clock


# --- the other parts ---------------------------------------------------------------------------------------------------


func _draw_side() -> void:
	draw_rect(SIDE, Color(0.02, 0.05, 0.075))
	var left := SIDE.position.x + 14.0
	draw_rect(Rect2(SIDE.position, Vector2(SIDE.size.x, 40)), Color(0.05, 0.20, 0.30))
	_text(_fitted(String(readings["train"]) if not String(readings["train"]).is_empty() else tr("Stops", "cab"), SIDE.size.x - 28, 19), Vector2(left, 27), 19, WHITE)
	var stops: Array = readings["stops"]
	if stops.is_empty():
		_text(tr("The run has no stops.", "cab") if bool(readings["bound"]) else "", Vector2(left, 74), 17, MID)
		return
	var next := 0
	while next < stops.size() - 1 and bool(stops[next]["passed"]):
		next += 1
	var first := clampi(next - 1, 0, maxi(stops.size() - 7, 0))
	for i in range(first, mini(first + 7, stops.size())):
		var stop: Dictionary = stops[i]
		var y := 68.0 + (i - first) * 33.0
		if i == next:
			draw_rect(Rect2(SIDE.position.x + 6, y - 21, SIDE.size.x - 12, 30), Color(0.09, 0.27, 0.38))
		var color := MID if bool(stop["passed"]) else WHITE
		var name := String(stop["name"]) if not String(stop["name"]).is_empty() else tr("Stop %s", "cab") % Fmt.count(i + 1)
		_text(_fitted(name, 250, 18), Vector2(left, y), 18, color)
		_text(Fmt.duration(float(stop["arrive_s"]), true), Vector2(SIDE.end.x - 104, y), 18, color, HORIZONTAL_ALIGNMENT_RIGHT, 90)


## The two gauges stand where a cab has those of its brake. The project has no pressures, so they show what the run has: the acceleration, and the
## force when the run carries one.
func _draw_gauges() -> void:
	_draw_gauge(GAUGES[0], float(readings["accel"]) if bool(readings["bound"]) else 0.0, 1.5, "m/s²", tr("Acceleration", "cab"), true)
	var top := float(readings["force_top_kn"])
	var has := not is_nan(readings["force_kn"]) and top > 0.0
	_draw_gauge(GAUGES[1], float(readings["force_kn"]) if has else 0.0, nice_top(top) if has else 1.0, "kN", tr("Force", "cab") if has else tr("No forces", "cab"), has)


## The end of a gauge that holds `value`: 1, 1.5, 2, 3, 4, 5 or 8 times a power of ten.
static func nice_top(value: float) -> float:
	var power := pow(10.0, floorf(log(maxf(value, 1e-3)) / log(10.0)))
	for step: float in [1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 8.0]:
		if value <= step * power * 1.0001:
			return step * power
	return 10.0 * power


func _draw_gauge(cell: Rect2, value: float, top: float, unit: String, title: String, live: bool) -> void:
	var c := cell.get_center()
	draw_rect(cell, Color(0.018, 0.018, 0.02))
	draw_circle(c, 93.0, Color(0.055, 0.057, 0.062), true, -1.0, true)
	var turn := func(v: float) -> Vector2:
		var a := deg_to_rad(125.0) * clampf(v / top, -1.05, 1.05)
		return Vector2(sin(a), -cos(a))
	draw_arc(c, 82.0, deg_to_rad(-215.0), deg_to_rad(-90.0), 24, Color(0.75, 0.24, 0.10), 5.0, true)
	draw_arc(c, 82.0, deg_to_rad(-90.0), deg_to_rad(35.0), 24, Color(0.20, 0.55, 0.30), 5.0, true)
	for i in range(-10, 11):
		var along: Vector2 = turn.call(top * i / 10.0)
		draw_line(c + along * (66.0 if i % 5 == 0 else 72.0), c + along * 80.0, WHITE, 3.0 if i % 5 == 0 else 1.5, true)
		if i % 5 == 0 and live:
			_middle(Fmt.number(absf(top * i / 10.0), -1), c + along * 50.0, 15, WHITE)
	_middle(unit, c + Vector2(0, 32), 15, GREY)
	_middle(_fitted(title, 118, 14), c + Vector2(0, 66), 14, GREY)
	var to: Vector2 = turn.call(value)
	var across := Vector2(-to.y, to.x)
	if live:
		draw_colored_polygon(PackedVector2Array([c - to * 16.0 + across * 4.0, c + to * 74.0 + across * 1.2, c + to * 74.0 - across * 1.2, c - to * 16.0 - across * 4.0]), Color(0.96, 0.96, 0.94))
	draw_circle(c, 8.0, Color(0.25, 0.26, 0.28), true, -1.0, true)


func _draw_radio() -> void:
	draw_rect(RADIO, Color(0.10, 0.17, 0.12))
	_middle(tr("Radio", "cab"), RADIO.position + Vector2(120, 40), 30, Color(0.62, 0.86, 0.58))
	_middle(tr("no connection", "cab"), RADIO.position + Vector2(120, 82), 20, Color(0.45, 0.62, 0.42))


## A key: its sign, its word, and a bar that is lit as far as the key is on.
func _draw_key(cell: Rect2, id: StringName) -> void:
	var at := switches.position(id)
	var last := int(CabSwitches.POSITIONS[id]) - 1
	draw_rect(cell, Color(0.045, 0.048, 0.055))
	var ink := AMBER if at > 0 else Color(0.80, 0.82, 0.84)
	_draw_sign(id, cell.position + Vector2(64, 32), ink)
	var word := CabSwitches.label(id)
	var px := 21
	while px > 13 and _font.get_string_size(word, HORIZONTAL_ALIGNMENT_LEFT, -1, px).x > 120.0:
		px -= 1
	_middle(word, cell.position + Vector2(64, 71), px, WHITE)
	var wide := 96.0 / last
	for i in last:
		draw_rect(Rect2(cell.position + Vector2(16 + i * wide + 2, 88), Vector2(wide - 4, 7)), AMBER if i < at else Color(0.16, 0.17, 0.18))


func _draw_sign(id: StringName, c: Vector2, ink: Color) -> void:
	match id:
		CabSwitches.HEADLIGHTS:
			draw_arc(c + Vector2(6, 0), 16, -PI * 0.5, PI * 0.5, 16, ink, 3.0, true)
			draw_line(c + Vector2(6, -17), c + Vector2(6, 17), ink, 3.0, true)
			for i in 4:
				draw_line(c + Vector2(-3, -13 + i * 8.6), c + Vector2(-24, -9 + i * 8.6), ink, 3.0, true)
		CabSwitches.CAB_LIGHT:
			draw_arc(c + Vector2(0, -3), 12, 0, TAU, 24, ink, 3.0, true)
			draw_line(c + Vector2(-5, 13), c + Vector2(5, 13), ink, 3.0, true)
			draw_line(c + Vector2(-4, 18), c + Vector2(4, 18), ink, 3.0, true)
			for i in 5:
				var a := PI + PI * i / 4.0
				draw_line(c + Vector2(0, -3) + Vector2(cos(a), sin(a)) * 17.0, c + Vector2(0, -3) + Vector2(cos(a), sin(a)) * 23.0, ink, 2.5, true)
		CabSwitches.WIPERS:
			draw_arc(c + Vector2(0, 18), 34, PI * 1.22, PI * 1.78, 20, ink, 3.0, true)
			draw_arc(c + Vector2(0, 18), 13, PI * 1.22, PI * 1.78, 10, ink, 3.0, true)
			draw_line(c + Vector2(0, 18), c + Vector2(15, -12), ink, 3.5, true)
		CabSwitches.SUN_BLIND:
			draw_rect(Rect2(c + Vector2(-24, -18), Vector2(48, 36)), ink, false, 3.0)
			draw_rect(Rect2(c + Vector2(-24, -18), Vector2(48, 17)), ink)
			draw_line(c + Vector2(0, -1), c + Vector2(0, 9), ink, 2.5)
		CabSwitches.BRIGHTNESS:
			draw_circle(c, 9.0, ink, true, -1.0, true)
			for i in 8:
				var a := TAU * i / 8.0
				draw_line(c + Vector2(cos(a), sin(a)) * 14.0, c + Vector2(cos(a), sin(a)) * 21.0, ink, 3.0, true)

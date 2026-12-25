class_name BandsStrip
extends Control
## The bands under the profile (T-175): the rows of a longitudinal profile drawing, read from `alignment.bands`. The strip shares the
## profile's horizontal scale and window: [method set_view] gives it the station window and the plot's left edge and width, and every
## band maps a station to the same x as the plot above it. It computes no geometry: each value drawn is a value of the reply, and the
## only arithmetic is the drawing's (station to x, a value to a band's height, text widths).
##
## The bands, top to bottom: Stations (a label every 100 m, km marks), Horizontal (the curvature diagram: straights on the axis, left
## curves above and right below, with R= and A= labels), Gradients (‰ and length per grade, the curve R at each VPI), Cant (the cant
## diagram, with mm at each plateau), Heights (design and ground at each tick, a dash where there is no ground) and Kilometrage (the
## chainage breaks), then Structures (T-195: each bridge, tunnel, culvert and wall a bar over its range, with its kind). An element's label sits at the middle of the part of it inside the window, so a long one keeps its label. Each band can be hidden; [method visibility] and [method set_visibility] are what the panel saves.
##
## Labels never overlap. All candidate labels of the strip are placed in priority order (km marks before 500 m, 500 m before 100 m,
## 100 m before element boundaries); a label that would touch one already placed, or leave the plot's width, is dropped. Text is
## drawn at the theme's default size and never smaller.
##
## Another addon may add rows after these ([method add_row], T-190: the checks): each brings its title, caption, height in lines and
## a drawer the strip calls inside its own draw. The rows are hidden and kept like the strip's own.

## The row keys changed (a row was added): the panel's menu and saved choice follow [method row_keys].
signal rows_changed()
## A row's height in lines changed ([method set_row_lines]): the panel makes room for the strip's new height.
signal heights_changed()
## The bands were replaced ([method set_bands]): a row that holds data of the design shown checks it again.
signal bands_changed()

const BAND_ORDER: Array[StringName] = [
	&"stations", &"horizontal", &"gradients", &"cant", &"heights", &"kilometrage", &"structures",
]
const BAND_LINES := {
	&"stations": 1.0, &"horizontal": 1.5, &"gradients": 1.0, &"cant": 1.0, &"heights": 2.0, &"kilometrage": 1.0,
	&"structures": 1.0,
}
const LINE_PAD_PX := 2.0
const BAND_PAD_PX := 3.0
const LABEL_GAP_PX := 4.0
const DIAGRAM_SHARE := 0.38
const CAPTION_PAD_PX := 4.0

const PRIORITY_KM := 5
const PRIORITY_HALF_KM := 4
const PRIORITY_100_M := 3
const PRIORITY_ELEMENT := 2
const PRIORITY_BOUNDARY := 1

const _COLOURS := {
	"rail": Color(0.12, 0.13, 0.16),
	"grid": Color(0.6, 0.62, 0.66, 0.6),
	"ground": Color(0.45, 0.32, 0.18),
	"band_left": Color(0.16, 0.42, 0.75),
	"band_right": Color(0.78, 0.33, 0.16),
	"structure": Color(0.36, 0.38, 0.44, 0.35),
}

var _bands: Dictionary = {}
var _visible := {}
var _window := Vector2.ZERO
var _plot_x := 0.0
var _plot_w := 0.0
var _caption_w := 0.0
var _drawn_rects: Array[Rect2] = []
var _drawn_texts := PackedStringArray()
var _font_size_used := 0
var _extra_rows: Array[Dictionary] = []


func _init() -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	for key: StringName in BAND_ORDER:
		_visible[key] = true


## The reply of `alignment.bands` (its result dictionary). An empty dictionary clears the strip.
func set_bands(result: Dictionary) -> void:
	_bands = result
	queue_redraw()
	bands_changed.emit()


func bands() -> Dictionary:
	return _bands


## The station window shown and where the plot lies across the strip: `plot_x` is the plot's left edge in the strip's own
## coordinates, `plot_w` its width. The band captions sit left of `plot_x`.
func set_view(window: Vector2, plot_x: float, plot_w: float) -> void:
	_window = window
	_plot_x = plot_x
	_plot_w = plot_w
	_caption_w = plot_x
	queue_redraw()


func window() -> Vector2:
	return _window


func is_band_visible(key: StringName) -> bool:
	return bool(_visible.get(key, false))


func set_band_visible(key: StringName, on: bool) -> void:
	if not _visible.has(key):
		return
	_visible[key] = on
	queue_redraw()


## Which bands are shown, by key: what the panel saves with its settings.
func visibility() -> Dictionary:
	return _visible.duplicate()


func set_visibility(choice: Dictionary) -> void:
	for key: StringName in row_keys():
		if choice.has(key):
			_visible[key] = bool(choice[key])
		elif choice.has(String(key)):
			_visible[key] = bool(choice[String(key)])
	queue_redraw()


## Adds a row after the strip's own (T-190). `drawer` is called as `drawer(strip, rect)` while the strip draws, with the row's
## rectangle, and draws through the strip's own draw calls. A key already used is refused. The row starts shown.
func add_row(key: StringName, title: String, caption: String, lines: float, drawer: Callable) -> bool:
	if row_keys().has(key):
		return false
	_extra_rows.append({"key": key, "title": title, "caption": caption, "lines": lines, "drawer": drawer})
	_visible[key] = true
	rows_changed.emit()
	queue_redraw()
	return true


## Sets the height of an added row in lines (T-199: a row with no data is one line high). A change emits [signal heights_changed].
func set_row_lines(key: StringName, lines: float) -> void:
	var row := _extra_row(key)
	if row.is_empty() or is_equal_approx(float(row["lines"]), lines):
		return
	row["lines"] = lines
	queue_redraw()
	heights_changed.emit()


## Every row, top to bottom: the strip's own bands, then the added rows.
func row_keys() -> Array[StringName]:
	var keys: Array[StringName] = BAND_ORDER.duplicate()
	for row: Dictionary in _extra_rows:
		keys.append(row["key"])
	return keys


## The title of a row as the panel's menu names it.
func row_title(key: StringName) -> String:
	var row := _extra_row(key)
	return String(row["title"]) if not row.is_empty() else band_title(key)


func _extra_row(key: StringName) -> Dictionary:
	for row: Dictionary in _extra_rows:
		if row["key"] == key:
			return row
	return {}


static func band_title(key: StringName) -> String:
	match key:
		&"stations":
			return TranslationServer.translate("Stations")
		&"horizontal":
			return TranslationServer.translate("Horizontal")
		&"gradients":
			return TranslationServer.translate("Gradients")
		&"cant":
			return TranslationServer.translate("Cant")
		&"heights":
			return TranslationServer.translate("Heights")
		&"structures":
			return TranslationServer.translate("Structures")
		_:
			return TranslationServer.translate("Kilometrage")


## The short caption written left of a band, in the plot's axis column.
static func band_caption(key: StringName) -> String:
	match key:
		&"stations":
			return TranslationServer.translate("km")
		&"horizontal":
			return TranslationServer.translate("Plan", "bands caption")
		&"gradients":
			return TranslationServer.translate("‰")
		&"cant":
			return TranslationServer.translate("Cant")
		&"heights":
			return TranslationServer.translate("H")
		&"structures":
			return TranslationServer.translate("Str.", "bands caption")
		_:
			return TranslationServer.translate("Chain.")


func line_height() -> float:
	return _font().get_height(_font_size()) + LINE_PAD_PX


## The height of one band, from the lines of text it holds.
func band_height(key: StringName) -> float:
	var lines: float = float(BAND_LINES[key]) if BAND_LINES.has(key) else float(_extra_row(key).get("lines", 1.0))
	return ceilf(lines * line_height() + 2.0 * BAND_PAD_PX)


## The strip's height: the visible bands stacked. Zero when every band is hidden.
func strip_height() -> float:
	var total := 0.0
	for key: StringName in row_keys():
		if is_band_visible(key):
			total += band_height(key)
	return total


## The rectangle of the band `key` in the strip's own coordinates, across the whole strip; empty when the band is hidden.
func band_rect(key: StringName) -> Rect2:
	var top := 0.0
	for each: StringName in row_keys():
		if not is_band_visible(each):
			continue
		var h := band_height(each)
		if each == key:
			return Rect2(0.0, top, size.x, h)
		top += h
	return Rect2()


## The rectangles of the labels the last draw placed, and their texts: what the tests check for overlaps.
func drawn_label_rects() -> Array[Rect2]:
	return _drawn_rects


func drawn_label_texts() -> PackedStringArray:
	return _drawn_texts


## The font size the last draw used: the theme's default size, which the strip never goes below.
func font_size_used() -> int:
	return _font_size_used


func x_of(station: float) -> float:
	var span := maxf(_window.y - _window.x, 1e-9)
	return _plot_x + (station - _window.x) / span * _plot_w


## Keeps the candidates that fit, in priority order: each candidate is a dictionary with `rect` (a [Rect2]) and `priority` (higher
## first; on a tie, the one further left first). A candidate whose rect, grown by [constant LABEL_GAP_PX] / 2 on each side, touches a
## kept one is dropped, and so is one that leaves [`lo`, `hi`] across. Returns the kept candidates.
static func place_labels(candidates: Array, lo: float, hi: float) -> Array:
	var order := candidates.duplicate()
	order.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		if int(a["priority"]) != int(b["priority"]):
			return int(a["priority"]) > int(b["priority"])
		return (a["rect"] as Rect2).position.x < (b["rect"] as Rect2).position.x)
	var kept: Array = []
	var taken: Array[Rect2] = []
	for candidate: Dictionary in order:
		var rect: Rect2 = candidate["rect"]
		if rect.position.x < lo or rect.end.x > hi:
			continue
		var grown := rect.grow(LABEL_GAP_PX * 0.5)
		var free := true
		for other: Rect2 in taken:
			if grown.intersects(other.grow(LABEL_GAP_PX * 0.5)):
				free = false
				break
		if free:
			taken.append(rect)
			kept.append(candidate)
	return kept


## The priority of a label at `station`: km marks first, then 500 m, then 100 m, then any other station (an element boundary).
static func station_priority(station: float) -> int:
	var metres := roundf(station)
	if absf(station - metres) > 1e-6:
		return PRIORITY_BOUNDARY
	var whole := int(metres)
	if whole % 1000 == 0:
		return PRIORITY_KM
	if whole % 500 == 0:
		return PRIORITY_HALF_KM
	if whole % 100 == 0:
		return PRIORITY_100_M
	return PRIORITY_BOUNDARY


## The text of a grade in per mille, signed: "+1.75 ‰", "−11.34 ‰".
static func grade_text(permille: float) -> String:
	var sign_text := "+" if permille > 0.0 else ("−" if permille < 0.0 else "")
	return "%s%s ‰" % [sign_text, Fmt.number(absf(permille), 2)]


## Every label the visible bands would draw at the current view, before placement: dictionaries with `rect`, `priority`, `band` and
## `parts` (an array of `[text, baseline]`, one per line of the label).
func label_candidates() -> Array:
	var out: Array = []
	if _bands.is_empty() or _plot_w <= 0.0 or _window.y <= _window.x:
		return out
	var font := _font()
	var font_size := _font_size()
	for key: StringName in BAND_ORDER:
		if not is_band_visible(key):
			continue
		var band := band_rect(key)
		match key:
			&"stations":
				_station_labels(out, band, font, font_size)
			&"horizontal":
				_horizontal_labels(out, band, font, font_size)
			&"gradients":
				_gradient_labels(out, band, font, font_size)
			&"cant":
				_cant_labels(out, band, font, font_size)
			&"heights":
				_height_labels(out, band, font, font_size)
			&"structures":
				_structure_labels(out, band, font, font_size)
			_:
				_chainage_labels(out, band, font, font_size)
	return out


## The labels the strip draws: [method label_candidates] after [method place_labels].
func placed_labels() -> Array:
	return place_labels(label_candidates(), _plot_x, _plot_x + _plot_w)


func _font() -> Font:
	return get_theme_default_font()


func _font_size() -> int:
	return get_theme_default_font_size()


func _colour(item: String) -> Color:
	var colour_name := StringName(item)
	if has_theme_color(colour_name, &"ProfilePanel"):
		return get_theme_color(colour_name, &"ProfilePanel")
	return _COLOURS[item]


func _in_window(s0: float, s1: float) -> bool:
	return s1 >= _window.x and s0 <= _window.y


## The x of the middle of the part of [`s0`, `s1`] inside the window.
func _visible_centre(s0: float, s1: float) -> float:
	return x_of(0.5 * (maxf(s0, _window.x) + minf(s1, _window.y)))


func _label(out: Array, band: StringName, lines: PackedStringArray, centre_x: float, top: float, priority: int, font: Font,
		font_size: int) -> void:
	var line_h := font.get_height(font_size)
	var width := 0.0
	for text: String in lines:
		width = maxf(width, font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x)
	var rect := Rect2(centre_x - width * 0.5, top, width, line_h * lines.size())
	var parts: Array = []
	for i in lines.size():
		var text_w := font.get_string_size(lines[i], HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		parts.append([lines[i], Vector2(centre_x - text_w * 0.5, top + line_h * i + font.get_ascent(font_size))])
	out.append({"rect": rect, "priority": priority, "band": band, "parts": parts})


func _station_labels(out: Array, band: Rect2, font: Font, font_size: int) -> void:
	var top := band.position.y + BAND_PAD_PX
	var first := ceili(_window.x / 100.0 - 1e-9)
	var last := floori(_window.y / 100.0 + 1e-9)
	for k in range(first, last + 1):
		var station := float(k) * 100.0
		var priority := station_priority(station)
		var text := Fmt.number(station / 1000.0, 0) if priority == PRIORITY_KM else Fmt.number(station / 1000.0, 1)
		if priority == PRIORITY_KM:
			text = tr("km %s") % text
		_label(out, &"stations", PackedStringArray([text]), x_of(station), top, priority, font, font_size)


func _horizontal_labels(out: Array, band: Rect2, font: Font, font_size: int) -> void:
	var line_h := font.get_height(font_size)
	var axis := band.position.y + band.size.y * 0.5
	for row: Dictionary in _bands.get("horizontal", []):
		var s0 := float(row["s0"])
		var s1 := float(row["s1"])
		if not _in_window(s0, s1):
			continue
		var kind := String(row["kind"])
		var left := String(row["direction"]) == "left"
		var text := ""
		var priority := PRIORITY_ELEMENT
		if kind == "arc" and row.get("radius") != null:
			text = tr("R=%s") % Fmt.number(float(row["radius"]), 0)
			priority = PRIORITY_100_M
		elif kind == "clothoid" and row.get("a") != null:
			text = tr("A=%s") % Fmt.number(float(row["a"]), 0)
		else:
			continue
		# A left curve's label sits above the axis, beside its diagram; a right curve's below.
		var top := axis - line_h - 1.0 if left else axis + 1.0
		_label(out, &"horizontal", PackedStringArray([text]), _visible_centre(s0, s1), top, priority, font, font_size)


func _gradient_labels(out: Array, band: Rect2, font: Font, font_size: int) -> void:
	var top := band.position.y + BAND_PAD_PX
	for row: Dictionary in _bands.get("vertical", []):
		var s0 := float(row["s0"])
		var s1 := float(row["s1"])
		if not _in_window(s0, s1):
			continue
		var centre := _visible_centre(s0, s1)
		if String(row["kind"]) == "grade":
			if s1 <= s0:
				continue
			# A grade shorter than half a metre (between two curves that nearly touch) is labelled with its grade alone.
			var text := grade_text(float(row["grade_permille"]))
			if s1 - s0 >= 0.5:
				text = "%s  %s" % [text, Fmt.length_m(s1 - s0, 0)]
			_label(out, &"gradients", PackedStringArray([text]), centre, top, PRIORITY_KM, font, font_size)
		elif row.get("radius") != null:
			var text := tr("R=%s") % Fmt.number(float(row["radius"]), 0)
			_label(out, &"gradients", PackedStringArray([text]), centre, top, PRIORITY_100_M, font, font_size)


func _cant_labels(out: Array, band: Rect2, font: Font, font_size: int) -> void:
	var top := band.position.y + BAND_PAD_PX
	for row: Dictionary in _bands.get("cant", []):
		var s0 := float(row["s0"])
		var s1 := float(row["s1"])
		var d0 := float(row["d0_mm"])
		if not _in_window(s0, s1) or d0 <= 0.0 or d0 != float(row["d1_mm"]):
			continue
		var text := tr("%s mm") % Fmt.number(d0, 0)
		_label(out, &"cant", PackedStringArray([text]), _visible_centre(s0, s1), top, PRIORITY_100_M, font, font_size)


func _height_labels(out: Array, band: Rect2, font: Font, font_size: int) -> void:
	var top := band.position.y + BAND_PAD_PX
	for tick: Dictionary in _bands.get("ticks", []):
		var station := float(tick["station"])
		if station < _window.x or station > _window.y:
			continue
		var design := float(tick["design_height"])
		var ground: Variant = tick.get("ground_height")
		var lines := PackedStringArray([Fmt.number(design, 2), "–" if ground == null else Fmt.number(float(ground), 2)])
		_label(out, &"heights", lines, x_of(station), top, station_priority(station), font, font_size)


func _chainage_labels(out: Array, band: Rect2, font: Font, font_size: int) -> void:
	var top := band.position.y + BAND_PAD_PX
	for item: Dictionary in _bands.get("chainage_breaks", []):
		var station := float(item["station"])
		if station < _window.x or station > _window.y:
			continue
		var text := tr("%s = %s") % [Fmt.number(float(item["back"]) / 1000.0, 3), Fmt.number(float(item["ahead"]) / 1000.0, 3)]
		_label(out, &"kilometrage", PackedStringArray([text]), x_of(station), top, PRIORITY_KM, font, font_size)


## The kind of each structure, at the middle of its part in the window (T-195).
func _structure_labels(out: Array, band: Rect2, font: Font, font_size: int) -> void:
	var top := band.position.y + BAND_PAD_PX
	for row: Dictionary in _bands.get("structures", []):
		var s0 := float(row["s0"])
		var s1 := float(row["s1"])
		if not _in_window(s0, s1):
			continue
		var text := structure_text(String(row.get("kind", "")))
		_label(out, &"structures", PackedStringArray([text]), _visible_centre(s0, s1), top, PRIORITY_KM, font, font_size)


## The word the Structures row writes for a kind.
static func structure_text(kind: String) -> String:
	match kind:
		"bridge":
			return TranslationServer.translate("Bridge")
		"tunnel":
			return TranslationServer.translate("Tunnel")
		"culvert":
			return TranslationServer.translate("Culvert")
		"wall":
			return TranslationServer.translate("Wall")
	return TranslationServer.translate("Structure")


## The bars of the Structures row, one per structure in the window, from its `s0` to its `s1` (T-195).
func structure_bars() -> Array[Rect2]:
	var bars: Array[Rect2] = []
	var band := band_rect(&"structures")
	if band.size.y <= 0.0:
		return bars
	for row: Dictionary in _bands.get("structures", []):
		var s0 := float(row["s0"])
		var s1 := float(row["s1"])
		if not _in_window(s0, s1):
			continue
		var x0 := _clip_x(x_of(s0))
		var x1 := _clip_x(x_of(s1))
		bars.append(Rect2(x0, band.position.y + 1.0, maxf(x1 - x0, 1.0), band.size.y - 2.0))
	return bars


# --- drawing --------------------------------------------------------------------------------------------------------

func _draw() -> void:
	_drawn_rects.clear()
	_drawn_texts = PackedStringArray()
	_font_size_used = _font_size()
	if _bands.is_empty() or _plot_w <= 0.0 or _window.y <= _window.x:
		return
	var font := _font()
	var font_size := _font_size()
	var ink := _colour("rail")
	var grid := _colour("grid")
	for key: StringName in row_keys():
		if not is_band_visible(key):
			continue
		var band := band_rect(key)
		draw_line(Vector2(0.0, band.position.y), Vector2(_plot_x + _plot_w, band.position.y), grid, 1.0)
		var extra := _extra_row(key)
		var caption := String(extra["caption"]) if not extra.is_empty() else band_caption(key)
		var caption_w := font.get_string_size(caption, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		if caption_w + CAPTION_PAD_PX <= _caption_w:
			var baseline := band.position.y + BAND_PAD_PX + font.get_ascent(font_size)
			draw_string(font, Vector2(_caption_w - caption_w - CAPTION_PAD_PX, baseline), caption, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, ink)
		if not extra.is_empty():
			(extra["drawer"] as Callable).call(self, band)
			continue
		match key:
			&"stations":
				_draw_station_ticks(band, grid)
			&"horizontal":
				_draw_curvature(band)
			&"gradients":
				_draw_grade_cells(band, grid)
			&"cant":
				_draw_cant(band)
			&"heights":
				_draw_tick_lines(band, grid)
			&"structures":
				_draw_structures()
			_:
				_draw_breaks(band)
	for label: Dictionary in placed_labels():
		for part: Array in label["parts"]:
			var text := String(part[0])
			var baseline: Vector2 = part[1]
			draw_string(font, baseline, text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, ink)
			var w := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
			_drawn_rects.append(Rect2(baseline.x, baseline.y - font.get_ascent(font_size), w, font.get_height(font_size)))
			_drawn_texts.append(text)


func _clip_x(x: float) -> float:
	return clampf(x, _plot_x, _plot_x + _plot_w)


func _draw_station_ticks(band: Rect2, colour: Color) -> void:
	var first := ceili(_window.x / 100.0 - 1e-9)
	var last := floori(_window.y / 100.0 + 1e-9)
	for k in range(first, last + 1):
		var x := x_of(float(k) * 100.0)
		var long := k % 10 == 0
		draw_line(Vector2(x, band.end.y - (band.size.y * 0.5 if long else 3.0)), Vector2(x, band.end.y), colour, 2.0 if long else 1.0)


## The curvature diagram: a straight on the axis, an arc at its height (left above, right below, in proportion to 1/R against the
## sharpest curve of the bands), and a transition as the ramp between its neighbours.
func _draw_curvature(band: Rect2) -> void:
	var rows: Array = _bands.get("horizontal", [])
	if rows.is_empty():
		return
	var axis := band.position.y + band.size.y * 0.5
	var amplitude := band.size.y * DIAGRAM_SHARE
	var sharpest := 0.0
	for row: Dictionary in rows:
		if row.get("radius") != null and float(row["radius"]) > 0.0:
			sharpest = maxf(sharpest, 1.0 / float(row["radius"]))
	draw_line(Vector2(_plot_x, axis), Vector2(_plot_x + _plot_w, axis), _colour("grid"), 1.0)
	var points := PackedVector2Array()
	for i in rows.size():
		var row: Dictionary = rows[i]
		var s0 := float(row["s0"])
		var s1 := float(row["s1"])
		if not _in_window(s0, s1):
			continue
		var ends := _curvature_ends(rows, i)
		var scale := amplitude / sharpest if sharpest > 0.0 else 0.0
		points.append(Vector2(_clip_x(x_of(s0)), axis - ends.x * scale))
		points.append(Vector2(_clip_x(x_of(s1)), axis - ends.y * scale))
	if points.size() >= 2:
		draw_polyline(points, _colour("band_left"), 1.5, true)


## The signed curvature (left positive) at the start and the end of the row `i`: a line has none, an arc its own, and a transition
## runs from its neighbour's to its curve's (an entry) or from its curve's to its neighbour's (an exit).
static func _curvature_ends(rows: Array, i: int) -> Vector2:
	var row: Dictionary = rows[i]
	var kind := String(row["kind"])
	if kind == "line" or row.get("radius") == null or float(row["radius"]) <= 0.0:
		return Vector2.ZERO
	var k := 1.0 / float(row["radius"]) * (1.0 if String(row["direction"]) == "left" else -1.0)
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
	return not other.is_empty() and String(other["kind"]) == "arc" and other.get("radius") == row.get("radius") 		and String(other["direction"]) == String(row["direction"])


func _draw_grade_cells(band: Rect2, colour: Color) -> void:
	for row: Dictionary in _bands.get("vertical", []):
		var s0 := float(row["s0"])
		var s1 := float(row["s1"])
		if not _in_window(s0, s1):
			continue
		var x0 := _clip_x(x_of(s0))
		var x1 := _clip_x(x_of(s1))
		draw_line(Vector2(x0, band.position.y), Vector2(x0, band.end.y), colour, 1.0)
		if String(row["kind"]) != "grade":
			draw_rect(Rect2(x0, band.position.y + 1.0, maxf(x1 - x0, 0.0), band.size.y - 2.0), Color(colour, colour.a * 0.35))
			continue
		var g := float(row["grade_permille"])
		if g > 0.0:
			draw_line(Vector2(x0, band.end.y - 1.0), Vector2(x1, band.position.y + 1.0), Color(colour, colour.a * 0.6), 1.0)
		elif g < 0.0:
			draw_line(Vector2(x0, band.position.y + 1.0), Vector2(x1, band.end.y - 1.0), Color(colour, colour.a * 0.6), 1.0)


func _draw_cant(band: Rect2) -> void:
	var rows: Array = _bands.get("cant", [])
	var most := 0.0
	for row: Dictionary in rows:
		most = maxf(most, maxf(absf(float(row["d0_mm"])), absf(float(row["d1_mm"]))))
	var base := band.end.y - BAND_PAD_PX
	var height := band.size.y * 0.5
	var points := PackedVector2Array()
	for row: Dictionary in rows:
		var s0 := float(row["s0"])
		var s1 := float(row["s1"])
		if not _in_window(s0, s1):
			continue
		var scale := height / most if most > 0.0 else 0.0
		points.append(Vector2(_clip_x(x_of(s0)), base - float(row["d0_mm"]) * scale))
		points.append(Vector2(_clip_x(x_of(s1)), base - float(row["d1_mm"]) * scale))
	if points.size() >= 2:
		draw_polyline(points, _colour("band_right"), 1.5, true)


func _draw_tick_lines(band: Rect2, colour: Color) -> void:
	for tick: Dictionary in _bands.get("ticks", []):
		var station := float(tick["station"])
		if station < _window.x or station > _window.y:
			continue
		var x := x_of(station)
		draw_line(Vector2(x, band.position.y), Vector2(x, band.position.y + 3.0), colour, 1.0)


func _draw_structures() -> void:
	for bar: Rect2 in structure_bars():
		draw_rect(bar, _colour("structure"))
		draw_rect(bar, _colour("rail"), false, 1.0)


func _draw_breaks(band: Rect2) -> void:
	for item: Dictionary in _bands.get("chainage_breaks", []):
		var station := float(item["station"])
		if station < _window.x or station > _window.y:
			continue
		var x := x_of(station)
		draw_line(Vector2(x, band.position.y), Vector2(x, band.end.y), _colour("band_right"), 2.0)

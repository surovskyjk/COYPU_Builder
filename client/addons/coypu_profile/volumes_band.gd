class_name VolumesBand
extends Node
## The volumes row of the bands under the profile (T-180, contract 5): "Volumes", after T-175's bands, with the cut (one colour) above its
## axis and the fill (another) below it as one bar per bin of `corridor.volumes` (100 m), the running mass haul (the cut less the fill from
## the corridor's start) as a line on a secondary scale of its own, labelled with its value where it leaves the window, and two lines of
## text under them: the corridor's totals, then the revision it was built at (marked when stale) and the bars' scale.
##
## The bars are scaled to the largest bin in the station window shown, so the bars in view fill the row; the haul line keeps the whole
## corridor's scale. The text never runs past the row: a piece that fits on neither line is left out, never cut ([method dropped_text]).
## The text and the line take the strip's own ink (the theme's `rail` colour of ProfilePanel), so they read in either preset; the haul
## label sits on a plate of the panel's background, as the profile's own labels do, so it reads over the bars.
##
## Every value drawn is a value of the reply: the bars are its bins and the line its `mass_haul_m3`. The only arithmetic is the drawing's
## (a station to x with the strip's own scale, a volume to a bar's height). The row is hidden and kept like the strip's own bands.

const ROW_KEY := &"volumes"
const ROW_LINES := 4.0
## The row without a corridor of the design shown: one line, with the note that none is built (T-199).
const NO_DATA_LINES := 1.0
## The lines of text under the plot; the plot takes the rest of the row.
const TEXT_LINES := 2
const INSET_PX := 2.0
const SEPARATOR := " · "
## The haul label's plate, as ProfilePanel's label plates.
const PLATE_PAD_PX := 2.0
const PLATE_ALPHA := 0.85
const BAR_GAP_PX := 1.0
const HAUL_WIDTH_PX := 1.5
const COLOURS := {
	"cut": Color(0.80, 0.42, 0.18),
	"fill": Color(0.20, 0.48, 0.72),
	"haul": Color(0.15, 0.15, 0.18),
	"axis": Color(0.6, 0.62, 0.66, 0.8),
	"stale": Color(0.70, 0.14, 0.09),
}

var _strip: BandsStrip
var _design_of := Callable()
var _result: Dictionary = {}
var _drawn_bars: Array[Dictionary] = []
var _drawn_haul := PackedVector2Array()
var _drawn_text: Array[Dictionary] = []
var _dropped_text := PackedStringArray()
var _drawn_scale := 0.0
var _drawn_note := ""


## Adds the row to `strip`; `design_of` returns the design the strip shows, and only that design's volumes are drawn.
func setup(strip: BandsStrip, design_of: Callable) -> void:
	name = "VolumesBand"
	_strip = strip
	_design_of = design_of
	strip.add_row(ROW_KEY, tr("Volumes"), tr("m³", "volumes band caption"), ROW_LINES, _draw_row)
	strip.bands_changed.connect(_sync_height)
	_sync_height()


func strip() -> BandsStrip:
	return _strip


## The reply of `corridor.volumes` (its result dictionary), or an empty one to clear the row.
func set_volumes(result: Dictionary) -> void:
	_result = result
	_sync_height()
	if _strip != null:
		_strip.queue_redraw()


## Whether the row holds the volumes of the design the strip shows: without them it is one line high and says none is built.
func has_data() -> bool:
	var design_id := String(_design_of.call()) if _design_of.is_valid() else ""
	return not _result.is_empty() and not design_id.is_empty() and String(_result.get("design_id", "")) == design_id


## The note the row draws in place of the bars when it has no data: empty when it has some.
func drawn_note() -> String:
	return _drawn_note


func _sync_height() -> void:
	if _strip != null:
		_strip.set_row_lines(ROW_KEY, ROW_LINES if has_data() else NO_DATA_LINES)


func volumes() -> Dictionary:
	return _result


## Marks the volumes shown stale or current (the corridor's surfaces follow the same flag).
func set_stale(on: bool) -> void:
	if _result.is_empty() or bool(_result.get("stale", false)) == on:
		return
	_result = _result.duplicate()
	_result["stale"] = on
	if _strip != null:
		_strip.queue_redraw()


## The bars the last draw placed, each `{station_from, station_to, kind, rect}`, and the mass-haul line's points: what the tests read.
func drawn_bars() -> Array[Dictionary]:
	return _drawn_bars


func drawn_haul() -> PackedVector2Array:
	return _drawn_haul


## The lines of text the last draw placed, each `{text, rect}` in the strip's coordinates, and the pieces it left out because they fit on
## no line: what the tests read.
func drawn_text() -> Array[Dictionary]:
	return _drawn_text


func dropped_text() -> PackedStringArray:
	return _dropped_text


## The volume a full-height bar stood for in the last draw: the largest cut or fill of the bins in the window.
func drawn_scale() -> float:
	return _drawn_scale


## The text under the plot, as two groups of pieces, each starting a line: the corridor's totals (the unit once, at the end), then the
## revision the corridor was built at, marked when it is stale, and the bars' scale (`bar_m3`, the volume of a full-height bar).
## While a terrain of the project is not available, the first group says so in place of the totals.
static func text_groups(result: Dictionary, bar_m3: float) -> Array:
	if result.is_empty():
		return []
	var volumes: Dictionary = result.get("volumes", {})
	var cut := float(volumes.get("cut_m3", 0.0))
	var fill := float(volumes.get("fill_m3", 0.0))
	var totals := PackedStringArray([
		TranslationServer.translate("Cut %s") % Fmt.number(cut, 0),
		TranslationServer.translate("Fill %s") % Fmt.number(fill, 0),
		TranslationServer.translate("Balance %s m³") % Fmt.number(cut - fill, 0),
	])
	var revision := Fmt.count(int(result.get("revision", 0)))
	var notes := PackedStringArray([
		TranslationServer.translate("Revision %s (stale)") % revision if bool(result.get("stale", false))
			else TranslationServer.translate("Revision %s") % revision,
	])
	var reason: Variant = result.get("stale_reason")
	if reason is Dictionary:  # T-302: zeros would read as a result
		var terrain := String(((reason as Dictionary).get("args", {}) as Dictionary).get("name", ""))
		return [PackedStringArray([TranslationServer.translate("No volumes"),
			TranslationServer.translate("the terrain '%s' is not available") % terrain]), notes]
	if bar_m3 > 0.0:
		notes.append(TranslationServer.translate("Bars to %s m³") % Fmt.number(bar_m3, 0))
	return [totals, notes]


## The text under the plot as one line, for a status message or a test.
static func footer_text(result: Dictionary) -> String:
	var parts := PackedStringArray()
	for group: PackedStringArray in text_groups(result, bar_scale(result.get("bins", []))):
		parts.append_array(group)
	return SEPARATOR.join(parts)


## Lays `groups` out on at most `lines` lines of `width` pixels: each group starts a line, and a piece goes on the line it continues when it
## fits there, else on the next. Returns `[lines, dropped]`: the lines' texts, and the pieces that fit on no line.
static func lay_out(groups: Array, width: float, font: Font, font_size: int, lines: int) -> Array:
	var placed := PackedStringArray()
	var dropped := PackedStringArray()
	for group: PackedStringArray in groups:
		var continues := false
		for piece: String in group:
			if continues:
				var joined := placed[placed.size() - 1] + SEPARATOR + piece
				if font.get_string_size(joined, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x <= width:
					placed[placed.size() - 1] = joined
					continue
			if placed.size() < lines and font.get_string_size(piece, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x <= width:
				placed.append(piece)
				continues = true
			else:
				dropped.append(piece)
	return [placed, dropped]


## The largest cut or fill of the `bins` that reach into `window` (stations; all of them when it is empty): the bars' scale.
static func bar_scale(bins: Array, window := Vector2.ZERO) -> float:
	var top := 0.0
	var any := window.y <= window.x
	for item: Dictionary in bins:
		if not any and (float(item.get("station_to", 0.0)) <= window.x or float(item.get("station_from", 0.0)) >= window.y):
			continue
		top = maxf(top, maxf(float(item.get("cut_m3", 0.0)), float(item.get("fill_m3", 0.0))))
	return top


## The smallest and the largest mass haul of `bins`, with zero: the line's secondary scale.
static func haul_range(bins: Array) -> Vector2:
	var low := 0.0
	var high := 0.0
	for item: Dictionary in bins:
		var haul := float(item.get("mass_haul_m3", 0.0))
		low = minf(low, haul)
		high = maxf(high, haul)
	return Vector2(low, high)


func _draw_row(strip_node: BandsStrip, band: Rect2) -> void:
	_drawn_bars.clear()
	_drawn_haul = PackedVector2Array()
	_drawn_text.clear()
	_dropped_text = PackedStringArray()
	_drawn_scale = 0.0
	_drawn_note = ""
	var font := strip_node.get_theme_default_font()
	var font_size := strip_node.get_theme_default_font_size()
	var line_h := strip_node.line_height()
	var ink := ink_of(strip_node)
	if not has_data():
		var note := tr("No corridor is built for this design yet.")
		var x := band.position.x + INSET_PX
		var fitted := SpeedBand.elide(font, font_size, note, band.size.x - 2.0 * INSET_PX)
		strip_node.draw_string(font, Vector2(x, band.position.y + (band.size.y - line_h) * 0.5 + font.get_ascent(font_size)), fitted,
			HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, ink)
		_drawn_note = fitted
		return
	var plot := Rect2(band.position.x, band.position.y + INSET_PX, band.size.x, band.size.y - TEXT_LINES * line_h - 2.0 * INSET_PX)
	var window := strip_node.window()
	var left := strip_node.x_of(window.x)
	var right := strip_node.x_of(window.y)
	var axis_y := plot.position.y + plot.size.y * 0.5
	var half := plot.size.y * 0.5
	strip_node.draw_line(Vector2(left, axis_y), Vector2(right, axis_y), COLOURS["axis"], 1.0)
	var bins: Array = _result.get("bins", [])
	var scale := bar_scale(bins, window)
	_drawn_scale = scale
	var stale := bool(_result.get("stale", false))
	var cut_colour: Color = COLOURS["cut"]
	var fill_colour: Color = COLOURS["fill"]
	if stale:
		cut_colour.a = 0.45
		fill_colour.a = 0.45
	for item: Dictionary in bins:
		var s0 := float(item.get("station_from", 0.0))
		var s1 := float(item.get("station_to", 0.0))
		if s1 < window.x or s0 > window.y or scale <= 0.0:
			continue
		var x0 := clampf(strip_node.x_of(s0), left, right) + BAR_GAP_PX
		var x1 := clampf(strip_node.x_of(s1), left, right) - BAR_GAP_PX
		if x1 <= x0:
			continue
		var cut_h := float(item.get("cut_m3", 0.0)) / scale * half
		var fill_h := float(item.get("fill_m3", 0.0)) / scale * half
		if cut_h > 0.0:
			var rect := Rect2(x0, axis_y - cut_h, x1 - x0, cut_h)
			strip_node.draw_rect(rect, cut_colour)
			_drawn_bars.append({"station_from": s0, "station_to": s1, "kind": "cut", "rect": rect})
		if fill_h > 0.0:
			var rect := Rect2(x0, axis_y, x1 - x0, fill_h)
			strip_node.draw_rect(rect, fill_colour)
			_drawn_bars.append({"station_from": s0, "station_to": s1, "kind": "fill", "rect": rect})
	var haul := haul_range(bins)
	var span := haul.y - haul.x
	var haul_end := 0.0
	if span > 0.0:
		for item: Dictionary in bins:
			var s1 := float(item.get("station_to", 0.0))
			if s1 < window.x or s1 > window.y:
				continue
			haul_end = float(item.get("mass_haul_m3", 0.0))
			var y := plot.end.y - (float(item.get("mass_haul_m3", 0.0)) - haul.x) / span * plot.size.y
			_drawn_haul.append(Vector2(strip_node.x_of(s1), y))
		if _drawn_haul.size() >= 2:
			strip_node.draw_polyline(_drawn_haul, ink, HAUL_WIDTH_PX, true)
		if not _drawn_haul.is_empty():
			_label_haul(strip_node, plot, Vector2(left, right), font, font_size, ink, haul_end)
	var width := maxf(right - left - 2.0 * INSET_PX, 1.0)
	var laid := lay_out(text_groups(_result, scale), width, font, font_size, TEXT_LINES)
	_dropped_text = laid[1]
	var text_ink: Color = COLOURS["stale"] if stale else ink
	var lines: PackedStringArray = laid[0]
	for i in lines.size():
		var top := plot.end.y + INSET_PX + i * line_h
		var baseline := top + font.get_ascent(font_size)
		var size := font.get_string_size(lines[i], HORIZONTAL_ALIGNMENT_LEFT, -1, font_size)
		strip_node.draw_string(font, Vector2(left + INSET_PX, baseline), lines[i], HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, text_ink)
		_drawn_text.append({"text": lines[i], "rect": Rect2(Vector2(left + INSET_PX, baseline - font.get_ascent(font_size)), size)})


## The label of the mass haul line: its value where it leaves the window.
static func haul_text(haul_m3: float) -> String:
	return TranslationServer.translate("Haul %s m³") % Fmt.number(haul_m3, 0)


## The strip's ink: the theme's `rail` colour of ProfilePanel, which the strip's own labels use, or a dark grey without a theme.
static func ink_of(strip_node: BandsStrip) -> Color:
	if strip_node.has_theme_color(&"rail", &"ProfilePanel"):
		return strip_node.get_theme_color(&"rail", &"ProfilePanel")
	return COLOURS["haul"]


## The plate under the haul label: the theme's `background` colour of ProfilePanel, or white without a theme, at the profile's label
## plate opacity.
static func plate_of(strip_node: BandsStrip) -> Color:
	var plate := Color.WHITE
	if strip_node.has_theme_color(&"background", &"ProfilePanel"):
		plate = strip_node.get_theme_color(&"background", &"ProfilePanel")
	return Color(plate.r, plate.g, plate.b, PLATE_ALPHA)


## Labels the haul line's last point with its value, right-aligned at the point and kept inside the plot and the window: above the point
## when it lies in the plot's lower half, else below it. The label is one of the drawn texts.
func _label_haul(strip_node: BandsStrip, plot: Rect2, span_x: Vector2, font: Font, font_size: int, ink: Color, value: float) -> void:
	var text := haul_text(value)
	var size := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size)
	if size.x > span_x.y - span_x.x - 2.0 * INSET_PX or size.y > plot.size.y:
		_dropped_text.append(text)
		return
	var end := _drawn_haul[_drawn_haul.size() - 1]
	var x := clampf(end.x - size.x - INSET_PX, span_x.x + INSET_PX, span_x.y - size.x - INSET_PX)
	var top := end.y - size.y - INSET_PX if end.y > plot.position.y + plot.size.y * 0.5 else end.y + INSET_PX
	top = clampf(top, plot.position.y, plot.end.y - size.y)
	strip_node.draw_rect(Rect2(Vector2(x, top), size).grow(PLATE_PAD_PX), plate_of(strip_node))
	strip_node.draw_string(font, Vector2(x, top + font.get_ascent(font_size)), text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, ink)
	_drawn_text.append({"text": text, "rect": Rect2(Vector2(x, top), size)})

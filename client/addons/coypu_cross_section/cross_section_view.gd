class_name CrossSectionView
extends VBoxContainer
## The cross-section view (T-180, contract 1): the body of the "Cross-section" dock panel. It shows `corridor.section` of the design at the
## shared cursor's station ([signal EventBus.station_hovered]): the ground, the components' links coloured by their link code, each point's
## code under the pointer, the daylight points, each track's plane through its rail heads (so a canted track shows tilted) and the track
## spacing to each target as a dimension. The footer names the station, the region's section and the section's cut and fill areas.
##
## Everything drawn is a value of the reply: offsets and heights the backend computed. The view's only arithmetic is the drawing's: an
## offset and a height to a pixel at the view's scale, a text's width, and the nearest drawn point to the pointer.
##
## The wheel steps the station by the corridor's spacing, Shift+wheel by 100 m, and the new station goes to the shared cursor. The scale
## stays as it is from one station to the next; "Fit" fits the section into the view again. Without a built corridor the view says so and
## offers "Build corridor".
##
## A click on a link selects that place of the corridor (T-260, contract 5): [signal link_clicked] names the link, and the controller
## selects it at the view's station. The selected link is drawn wider, at the station of the selection.
##
## At a station inside a structure the reply carries the structure's parts cut by the section (T-262, contract 3): each a closed
## polygon with its structure, part and material. They are drawn under the links, filled with their material's tint (concrete hatched
## too), and a legend in the canvas's lower left lists each structure's materials. A part may have holes, as a tunnel's lining with a
## thickness has its inside (T-294): they are not filled, and a click in one does not name the part. A part that holds a rail head
## outside its holes encloses the track, as a lining without a thickness (the family's face) does: it is drawn as a thick outline,
## unfilled, so the track inside shows, and only a click near that outline names it. A click on a part, away from every link, names its structure ([signal structure_clicked]), and the
## controller selects it as a click in the 3D view does.
##
## Fetching is coalesced: one request is in flight at a time, and when it answers the newest station asked for is fetched next, so the
## view never shows an older station after a newer one. Each request carries a sequence number, `max(previous + 1, Time.get_ticks_usec())`;
## an answer whose number is not the newest is dropped.
##
## The areas the section's file names (T-321: the ballast bed, the sub-ballast) come with the reply, each a polygon with its size: the one
## under the pointer is tinted and named with its size in m². The footer says when the shape is in the middle of a change: a parameter
## whose table runs from one value to another here ([method set_regions]), or two ballast beds that are parting.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

## "Build corridor" was pressed.
signal build_requested()
## The wheel moved the station: the controller sends it to the shared cursor.
signal station_stepped(station: float)
## A section was shown: its station and its reply.
signal section_shown(station: float)
## A link of the section shown was clicked (T-260): its index in `links`.
signal link_clicked(index: int)
## A structure's part in the section shown was clicked (T-262): the structure's id.
signal structure_clicked(id: String)

const CURSOR_SOURCE := &"cross_section"
const STEP_SHIFT_M := 100.0
const FIT_MARGIN := 0.12
const MIN_SCALE := 0.5
const MAX_SCALE := 400.0
## T-314: how far Ctrl+wheel zooms in, so that a scan's rail and the design's are told apart to the millimetre, and the factor of a step.
const ZOOM_MAX_SCALE := 8000.0
const ZOOM_STEP := 1.25
const HOVER_PX := 10.0
const POINT_PX := 2.5
const DAYLIGHT_PX := 5.0
const PLANE_EXTEND := 0.35
const DIMENSION_RISE_PX := 26.0
const TICK_PX := 5.0
const FLAG_NO_GROUND := 1
## The areas of a double track's ballast: the part under this track and the one under the second.
const BEDS: Array[String] = ["ballast", "ballast_2"]
const FLAG_STRUCTURE := 32
static var COLOURS := {
	"ground": Color(0.45, 0.32, 0.18),
	"point": CoypuLook.light(&"ink"),
	"daylight": Color(0.70, 0.14, 0.09),
	"plane": CoypuLook.light(&"accent"),
	"dimension": CoypuLook.light(&"ink_soft"),
	"top": Color(0.33, 0.45, 0.22),
	"slope": Color(0.58, 0.40, 0.20),
	"formation": Color(0.80, 0.60, 0.20),
	"berm": Color(0.55, 0.50, 0.25),
	"ditch": Color(0.20, 0.45, 0.65),
	"other": Color(0.35, 0.35, 0.40),
	"gauge": Color(0.45, 0.20, 0.55),
	"object": Color(0.40, 0.42, 0.47),
	"selected": CoypuLook.light(&"accent"),
	"structure": Color(0.28, 0.29, 0.32),
	"area": CoypuLook.light(&"accent", 0.2),
}
## The fill of a structure part by its material code (T-262); a code not listed takes "other".
const MATERIAL_TINTS := {
	"concrete": Color(0.66, 0.66, 0.63, 0.75),
	"backfill": Color(0.62, 0.48, 0.30, 0.45),
	"other": Color(0.55, 0.57, 0.62, 0.6),
}
## The spacing of a concrete part's hatch lines, in pixels.
const HATCH_PX := 7.0
## The width of the outline of a part that encloses the track.
const ENCLOSING_PX := 3.0
const LEGEND_SWATCH_PX := 10.0
const LEGEND_PAD_PX := 4.0
## A station of the view and of a selection this close are the same station.
const SAME_STATION_M := 0.0005

var _request := Callable()
var _design_id := ""
var _built := false
var _spacing_m := 1.0
var _station := NAN
var _wanted := NAN
var _seq := 0
var _in_flight := false
var _fetches := 0
var _dropped := 0
var _section: Dictionary = {}
var _section_seq := 0
var _scale := 0.0
var _centre := Vector2.ZERO  # offset, height above the section's datum
var _hover := -1
var _pointer := Vector2(NAN, NAN)  # in the canvas, NAN when it is outside
var _hover_area := -1  # index in the reply's `areas`
var _regions: Array = []  # the design's section regions (T-321)
var _drawn_points := PackedVector2Array()
var _drawn_planes: Array[PackedVector2Array] = []
var _drawn_dimensions: Array[Dictionary] = []
var _drawn_gauge := PackedVector2Array()
var _drawn_cuts: Array[Dictionary] = []
var _drawn_drainage: Array[Dictionary] = []  # T-330: `{id, part, points}` per part of the drainage drawn
var _drawn_cables: Array[Dictionary] = []  # T-282: `{id, part, points}` per part of a cable route drawn
var _drawn_structures: Array[Dictionary] = []  # T-262: `{id, part, material, points, holes, encloses}` per part drawn
var _legend: Array[Dictionary] = []  # T-262: `{text, material}` per row of the legend drawn
var _selection: Dictionary = {}  # the corridor selection (T-260): `{design_id, station, link_code, side, offset}`

var _header: HBoxContainer
var _title: Label
var _fit: Button
var _auto: CheckBox
var _canvas: Control
var _footer: Label
var _empty: VBoxContainer
var _empty_text: Label
var _build: Button


func _init() -> void:
	name = "CrossSectionView"
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 4)
	_header = HBoxContainer.new()
	_header.name = "Header"
	add_child(_header)
	_title = Label.new()
	_title.name = "Station"
	_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_title.clip_text = true
	_header.add_child(_title)
	_auto = CheckBox.new()
	_auto.name = "AutoRebuild"
	_auto.text = tr("Auto rebuild")
	_auto.tooltip_text = tr("Build the corridor again as soon as an edit makes it stale. Off: build it with Build corridor.")
	_header.add_child(_auto)
	_fit = Button.new()
	_fit.name = "Fit"
	_fit.text = tr("Fit", "cross-section")
	_fit.tooltip_text = tr("Fit the cross-section into the view. The scale then stays as it is from one station to the next. Ctrl+wheel zooms, the middle mouse button moves the picture.")
	_fit.pressed.connect(fit)
	_header.add_child(_fit)
	_canvas = Control.new()
	_canvas.name = "Canvas"
	_canvas.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_canvas.custom_minimum_size = Vector2(0.0, 160.0)
	_canvas.clip_contents = true
	_canvas.mouse_filter = Control.MOUSE_FILTER_STOP
	_canvas.draw.connect(_draw_canvas)
	_canvas.gui_input.connect(_on_canvas_input)
	# The scale is kept from station to station; a new size of the panel fits the section shown again.
	_canvas.resized.connect(func() -> void: if not _section.is_empty(): fit())
	_canvas.mouse_exited.connect(func() -> void: _hover_at(Vector2(NAN, NAN)))
	_canvas.resized.connect(func() -> void: _canvas.queue_redraw())
	add_child(_canvas)
	_footer = Label.new()
	_footer.name = "Footer"
	_footer.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_footer)
	_empty = VBoxContainer.new()
	_empty.name = "NoCorridor"
	_empty_text = Label.new()
	_empty_text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_empty.add_child(_empty_text)
	_build = Button.new()
	_build.name = "BuildCorridor"
	_build.text = tr("Build corridor")
	_build.tooltip_text = tr("Build the corridor of this design from its sections.")
	_build.pressed.connect(func() -> void: build_requested.emit())
	_empty.add_child(_build)
	add_child(_empty)
	_refresh_state()


func set_request(request: Callable) -> void:
	_request = request


func auto_rebuild_box() -> CheckBox:
	return _auto


func build_button() -> Button:
	return _build


func fit_button() -> Button:
	return _fit


func canvas() -> Control:
	return _canvas


func footer() -> Label:
	return _footer


## The row above the canvas, under which an addon puts the controls of what it draws over the section (T-314: a scan).
func header() -> HBoxContainer:
	return _header


func message() -> String:
	return _empty_text.text if _empty.visible else ""


## The design shown, and whether its corridor is built: without a corridor the view says so and offers "Build corridor". `spacing_m` is
## the corridor's spacing, the wheel's step.
func show_design(design_id: String, built: bool, spacing_m: float = 1.0) -> void:
	var changed := design_id != _design_id
	_design_id = design_id
	_built = built
	_spacing_m = spacing_m if spacing_m > 0.0 else 1.0
	if changed:
		_section = {}
		_scale = 0.0
		_station = NAN
	_refresh_state()
	if _built and not is_nan(_wanted):
		request_station(_wanted)


func design_id() -> String:
	return _design_id


func is_built() -> bool:
	return _built


## The station of the section shown, NaN before the first.
func station() -> float:
	return _station


func section() -> Dictionary:
	return _section


func view_scale() -> float:
	return _scale


func fetch_count() -> int:
	return _fetches


## The answers dropped because a newer station was asked for while they were in flight.
func dropped_count() -> int:
	return _dropped


func last_sequence() -> int:
	return _seq


## Coroutine. Asks for the section at `station`. While a request is in flight the station is only kept; the newest one kept is fetched when
## that request answers.
func request_station(station_m: float) -> void:
	if is_nan(station_m):
		return
	_wanted = station_m
	_seq = maxi(_seq + 1, Time.get_ticks_usec())
	if not _built or _design_id.is_empty() or _in_flight:
		return
	_in_flight = true
	while is_instance_valid(self) and _built and not _design_id.is_empty():
		var seq := _seq
		var asked := _wanted
		var design := _design_id
		_fetches += 1
		var request := _request if _request.is_valid() else Callable(Backend, "request")
		var envelope: IpcEnvelope = await request.call("corridor.section", {"design_id": design, "station": asked})
		if not is_instance_valid(self):
			return
		if seq != _seq or design != _design_id:
			_dropped += 1
			continue  # a newer station was asked for: fetch it now
		if envelope != null and envelope.type == "res":
			_show(envelope.result, seq)
		elif envelope != null:
			_footer.text = Messages.of_error(envelope.error)
		break
	_in_flight = false


## Refetches the section shown (the corridor was built again, or an edit moved it).
func refresh() -> void:
	if not is_nan(_wanted):
		await request_station(_wanted)


## Fits the section into the view: its points, its daylight points, the ground between them, and the gauge outline and
## every object cut at the station, so an outline taller than the section stays in the view. The section is fitted above the legend,
## whose rows lie along the canvas's lower edge (T-272); a legend taller than three quarters of the canvas covers its foot.
func fit() -> void:
	var bounds := _bounds()
	var legend := minf(legend_height(), _canvas.size.y * 0.75)
	var area := _canvas.size - Vector2(0.0, legend)
	if bounds.size.x <= 0.0 or area.x <= 0.0 or area.y <= 0.0:
		return
	var grown := bounds.grow_individual(bounds.size.x * FIT_MARGIN, bounds.size.y * FIT_MARGIN + 1.0,
		bounds.size.x * FIT_MARGIN, bounds.size.y * FIT_MARGIN + 1.0)
	_scale = clampf(minf(area.x / grown.size.x, area.y / maxf(grown.size.y, 1e-6)), MIN_SCALE, MAX_SCALE)
	_centre = grown.get_center() - Vector2(0.0, legend * 0.5 / _scale)
	_canvas.queue_redraw()


## The pixel of (offset, height) in the canvas: offsets left positive draw to the left, as seen looking along the track.
func to_canvas(offset: float, height: float) -> Vector2:
	var datum := _datum()
	return _canvas.size * 0.5 + Vector2(-(offset - _centre.x), -((height - datum) - _centre.y)) * _scale


## The points drawn by the last draw, the track planes and the spacing dimensions: what the tests read.
func drawn_points() -> PackedVector2Array:
	return _drawn_points


func drawn_planes() -> Array[PackedVector2Array]:
	return _drawn_planes


func drawn_dimensions() -> Array[Dictionary]:
	return _drawn_dimensions


## The index of the point under the pointer, or -1.
func hovered_point() -> int:
	return _hover


## The index of the named area under the pointer among the reply's `areas`, or -1 (T-321).
func hovered_area() -> int:
	return _hover_area


## The name and the size of area `index`, as shown at the pointer: "Ballast bed, 1.92 m²".
func area_text(index: int) -> String:
	var areas: Array = _section.get("areas", [])
	if index < 0 or index >= areas.size():
		return ""
	var area: Dictionary = areas[index]
	var code := String(area.get("code", ""))
	var size_m2 := float(area.get("area_m2", 0.0))
	var bed := _common_bed_m2()
	if code in BEDS and bed > 0.0:
		return tr("Half of the common bed, %s of %s m²", "the part of a ballast bed under one of two tracks, and the whole") % [
			Fmt.number(size_m2, 2), Fmt.number(bed, 2)]
	return tr("%s, %s m²", "an area of a cross-section: its name and its size") % [SectionParameterGroups.area_title(code), Fmt.number(size_m2, 2)]


## The size of the bed the two tracks share: the file names each track's part of it. 0 where each has its own, or there is one track only.
func _common_bed_m2() -> float:
	var whole := 0.0
	var parts := 0
	for area: Dictionary in _section.get("areas", []):
		if String(area.get("code", "")) in BEDS:
			whole += float(area.get("area_m2", 0.0))
			parts += 1
	var apart := float((_section.get("parameters", {}) as Dictionary).get(SectionParameterGroups.BED_SPLIT, 0.0)) >= 1.0
	return whole if parts == 2 and not apart else 0.0


## The area drawn under the canvas point `at`, the last of the file first, or -1.
func area_at(at: Vector2) -> int:
	var areas: Array = _section.get("areas", [])
	for i in range(areas.size() - 1, -1, -1):
		if Geometry2D.is_point_in_polygon(at, _canvas_ring((areas[i] as Dictionary).get("polygon", []))):
			return i
	return -1


## The section regions of the design shown, whose tables say which parameters change at the station (T-321).
func set_regions(regions: Array) -> void:
	_regions = regions
	if not _section.is_empty():
		_footer.text = footer_text(_section, _regions)


## The text shown for the point `index`: its code, else its component key.
func point_text(index: int) -> String:
	var codes: Array = _section.get("code", [])
	var keys: Array = _section.get("key", [])
	if index < 0 or index >= codes.size():
		return ""
	var code := String(codes[index])
	var key := String(keys[index]) if index < keys.size() else ""
	return code if not code.is_empty() else key


func _show(result: Dictionary, seq: int) -> void:
	var first := _section.is_empty() or _scale <= 0.0
	_section = result
	_section_seq = seq
	_station = float(result.get("station", _wanted))
	_hover = -1
	_hover_area = -1
	if first:
		_centre = Vector2.ZERO
		fit()
	_footer.text = footer_text(result, _regions)
	_title.text = Fmt.station(_station)
	_canvas.queue_redraw()
	if not is_nan(_pointer.x):
		_hover_at.call_deferred(_pointer)  # what lies under a resting pointer follows the station
	section_shown.emit(_station)


## The footer of a section: its section's region, its cut and fill areas, its cant, and why it has no earthworks when it has none.
static func footer_text(result: Dictionary, regions: Array = []) -> String:
	var parts := PackedStringArray()
	var flags := int(result.get("flags", 0))
	if flags & FLAG_STRUCTURE:
		parts.append(TranslationServer.translate("Inside a structure: no earthworks."))
	elif flags & FLAG_NO_GROUND:
		parts.append(TranslationServer.translate("No ground here: no earthworks."))
	else:
		parts.append(TranslationServer.translate("Cut %s m² · Fill %s m²") % [
			Fmt.number(float(result.get("cut_area", 0.0)), 2), Fmt.number(float(result.get("fill_area", 0.0)), 2)])
	parts.append(TranslationServer.translate("Region %s") % Fmt.count(int(result.get("region", 0)) + 1))
	var roll := float(result.get("roll", 0.0))
	if roll != 0.0:
		parts.append(TranslationServer.translate("Track plane %s°") % Fmt.number(rad_to_deg(roll), 2))
	var transition := float(result.get("transition", 1.0))
	if transition < 1.0:
		parts.append(TranslationServer.translate("Transition %s %%") % Fmt.number(transition * 100.0, 0))
	parts.append_array(change_texts(result, regions))
	for note: Variant in result.get("notes", []):
		if note is Dictionary:
			parts.append(Messages.ref_text(note as Dictionary))
	return " · ".join(parts)


## What changes at the section's station (T-321): each parameter of its region whose table runs from one value to another there, with the
## value it has, and the two ballast beds while they part.
static func change_texts(result: Dictionary, regions: Array) -> PackedStringArray:
	var parts := PackedStringArray()
	var index := int(result.get("region", 0))
	var station := float(result.get("station", NAN))
	var profiles := SectionValues.profiles_of(regions[index]) if index >= 0 and index < regions.size() else {}
	for parameter: String in profiles:
		var points: Array = profiles[parameter]
		var pairs := SectionValues.numbers(points)
		if parameter == SectionParameterGroups.BED_SPLIT or not SectionValues.is_changing(pairs, station):
			continue
		parts.append(TranslationServer.translate("%s is changing, here %s") % [SectionParameterGroups.title_of(parameter),
			SectionValues.label(SectionValues.value_at(pairs, station), String((points[0] as Dictionary)["value"]), "")])
	var split := float((result.get("parameters", {}) as Dictionary).get(SectionParameterGroups.BED_SPLIT, 0.0))
	if split > 0.0 and split < 1.0:
		parts.append(_parting_text(SectionValues.numbers(Array(profiles.get(SectionParameterGroups.BED_SPLIT, []))), station) % Fmt.number(split * 100.0, 0))
	# the shape of the bed in a curve, and its run-out before and behind it (T-320)
	var at: Dictionary = result.get("parameters", {})
	if BedGlance.wider_of(at) > BedGlance.EPS_M or BedGlance.higher_of(at) > BedGlance.EPS_M:
		var running := BedGlance.run_out_text(at)
		parts.append(TranslationServer.translate("Ballast on the way to the %s") % running if not running.is_empty() else
			TranslationServer.translate("Ballast in a curve: %s") % BedGlance.shape_title(BedGlance.shape_of(at)))
	return parts


## Whether the beds part or join at `station`, as the table `pairs` runs there; where no table says it, only how far they are apart.
static func _parting_text(pairs: Array, station: float) -> String:
	for i in range(1, pairs.size()):
		if station > float(pairs[i - 1][0]) and station < float(pairs[i][0]) and float(pairs[i - 1][1]) != float(pairs[i][1]):
			return TranslationServer.translate("The ballast beds are parting, %s %% apart") if float(pairs[i][1]) > float(pairs[i - 1][1]) else \
				TranslationServer.translate("The ballast beds are joining, %s %% apart")
	return TranslationServer.translate("The ballast beds are %s %% apart")


func _refresh_state() -> void:
	var shows := _built and not _design_id.is_empty()
	_canvas.visible = shows
	_footer.visible = shows
	_fit.disabled = not shows
	_empty.visible = not shows
	if _design_id.is_empty():
		_empty_text.text = tr("Select a design to see its cross-sections.")
		_build.visible = false
	elif not _built:
		_empty_text.text = tr("No corridor is built for this design yet.")
		_build.visible = true
	_title.text = Fmt.station(_station) if not is_nan(_station) else tr("Cross-section")


func _datum() -> float:
	var heights: Array = _section.get("height", [])
	return float(heights[0]) if not heights.is_empty() else 0.0


## The extent of the section in (offset, height above the datum): its points, its daylight points and its ground between them.
func _bounds() -> Rect2:
	var offsets: Array = _section.get("offset", [])
	var heights: Array = _section.get("height", [])
	if offsets.is_empty():
		return Rect2()
	var datum := _datum()
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for i in offsets.size():
		var p := Vector2(float(offsets[i]), float(heights[i]) - datum)
		lo = lo.min(p)
		hi = hi.max(p)
	var ground_offsets: Array = _section.get("ground_offset", [])
	var ground_heights: Array = _section.get("ground_height", [])
	for i in ground_offsets.size():
		var o := float(ground_offsets[i])
		if ground_heights[i] == null or o < lo.x or o > hi.x:
			continue
		var h := float(ground_heights[i]) - datum
		lo.y = minf(lo.y, h)
		hi.y = maxf(hi.y, h)
	for pair in _section.get("gauge", []):
		var g := Vector2(float(pair[0]), float(pair[1]) - datum)
		lo = lo.min(g)
		hi = hi.max(g)
	for cut: Dictionary in _section.get("objects", []):
		for pair in cut.get("polygon", []):
			var c := Vector2(float(pair[0]), float(pair[1]) - datum)
			lo = lo.min(c)
			hi = hi.max(c)
	for part: Dictionary in _section.get("structures", []) + _section.get("cables", []) + _section.get("drainage", []):
		for pair in part.get("polygon", []):
			var s := Vector2(float(pair[0]), float(pair[1]) - datum)
			lo = lo.min(s)
			hi = hi.max(s)
	return Rect2(lo, hi - lo)


func _colour_of(code: String) -> Color:
	return COLOURS.get(code, COLOURS["other"])


func _draw_canvas() -> void:
	_drawn_points = PackedVector2Array()
	_drawn_planes.clear()
	_drawn_dimensions.clear()
	_drawn_gauge = PackedVector2Array()
	_drawn_cuts.clear()
	_drawn_structures.clear()
	_legend.clear()
	if _section.is_empty() or _scale <= 0.0:
		return
	var font := _canvas.get_theme_default_font()
	var font_size := _canvas.get_theme_default_font_size()
	_draw_hovered_area()
	_draw_structures()
	_drawn_drainage = DrainageCuts.draw(_canvas, _section.get("drainage", []) as Array, to_canvas)
	_drawn_cables = CableCuts.draw(_canvas, _section.get("cables", []) as Array, to_canvas)
	_draw_ground()
	_draw_gauge()
	var offsets: Array = _section.get("offset", [])
	var heights: Array = _section.get("height", [])
	for i in offsets.size():
		_drawn_points.append(to_canvas(float(offsets[i]), float(heights[i])))
	var links: Array = _section.get("links", [])
	var link_codes: Array = _section.get("link_code", [])
	for i in links.size():
		var pair: Array = links[i]
		var a := int(pair[0])
		var b := int(pair[1])
		if a < 0 or b < 0 or a >= _drawn_points.size() or b >= _drawn_points.size():
			continue
		_canvas.draw_line(_drawn_points[a], _drawn_points[b], _colour_of(String(link_codes[i]) if i < link_codes.size() else ""), 2.0, true)
	var chosen := selected_link()
	if chosen >= 0:
		var ends: Array = links[chosen]
		_canvas.draw_line(_drawn_points[int(ends[0])], _drawn_points[int(ends[1])], COLOURS["selected"], 5.0, true)
	for p in _drawn_points:
		_canvas.draw_circle(p, POINT_PX, COLOURS["point"])
	_draw_planes()
	_draw_daylight()
	_draw_dimensions(font, font_size)
	_draw_legend(font, font_size)
	if _hover_area >= 0 and not is_nan(_pointer.x):
		_draw_name(font, font_size, _pointer + Vector2(14.0, 28.0), area_text(_hover_area))
	if _hover >= 0 and _hover < _drawn_points.size():
		_draw_name(font, font_size, _drawn_points[_hover] + Vector2(8.0, -8.0), point_text(_hover))
		_canvas.draw_circle(_drawn_points[_hover], POINT_PX + 2.0, COLOURS["daylight"], false, 1.5)


## A name on a light plate at `at`, kept inside the canvas.
func _draw_name(font: Font, font_size: int, at: Vector2, text: String) -> void:
	var w := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	at.x = maxf(minf(at.x, _canvas.size.x - w - 4.0), 4.0)
	at.y = clampf(at.y, font.get_ascent(font_size) + 2.0, maxf(_canvas.size.y - font.get_descent(font_size) - 2.0, 0.0))
	_canvas.draw_rect(Rect2(at - Vector2(2.0, font.get_ascent(font_size) + 1.0), Vector2(w + 4.0, font.get_height(font_size) + 2.0)),
		CoypuLook.light(&"surface", 0.92))
	_canvas.draw_string(font, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, COLOURS["point"])


## The named area under the pointer, tinted (T-321).
func _draw_hovered_area() -> void:
	var areas: Array = _section.get("areas", [])
	if _hover_area < 0 or _hover_area >= areas.size():
		return
	var ring := _canvas_ring((areas[_hover_area] as Dictionary).get("polygon", []))
	if ring.size() >= 3 and not Geometry2D.triangulate_polygon(ring).is_empty():
		_canvas.draw_colored_polygon(ring, COLOURS["area"])


## The mode's gauge outline and the objects' cuts at this station (T-203 Part B): drawn where the backend gives them, an
## infringing cut in the issue colour. The outline comes already widened and tilted by cant, in the section's plane.
func _draw_gauge() -> void:
	for pair in _section.get("gauge", []):
		_drawn_gauge.append(to_canvas(float(pair[0]), float(pair[1])))
	if _drawn_gauge.size() >= 2:
		_canvas.draw_polyline(_drawn_gauge + PackedVector2Array([_drawn_gauge[0]]), COLOURS["gauge"], 1.5, true)
	for cut: Dictionary in _section.get("objects", []):
		var points := PackedVector2Array()
		for pair in cut.get("polygon", []):
			points.append(to_canvas(float(pair[0]), float(pair[1])))
		if points.size() < 3:
			continue
		var infringes := bool(cut.get("infringes", false))
		var colour: Color = TrackDiagnostics.OVER_COLOUR if infringes else COLOURS["object"]
		_canvas.draw_polyline(points + PackedVector2Array([points[0]]), colour, 2.5 if infringes else 1.5, true)
		_drawn_cuts.append({"id": String(cut.get("id", "")), "infringes": infringes, "points": points})


## The parts of the structures the section cuts (T-262): each filled with its material's tint, a concrete one hatched, its holes left
## out, and outlined; one that encloses the track only outlined, thick, in its tint's colour.
func _draw_structures() -> void:
	var heads := _rail_heads()
	for part: Dictionary in _section.get("structures", []):
		var points := _canvas_ring(part.get("polygon", []))
		if points.size() < 3:
			continue
		var holes: Array[PackedVector2Array] = []
		for given: Array in part.get("holes", []):
			var hole := _canvas_ring(given)
			if hole.size() >= 3:
				holes.append(hole)
		var code := String(part.get("material", ""))
		var tint: Color = MATERIAL_TINTS.get(code, MATERIAL_TINTS["other"])
		var ring := points + PackedVector2Array([points[0]])
		var encloses := heads.any(func(head: Vector2) -> bool: return _in_part(head, points, holes))
		if encloses:
			_canvas.draw_polyline(ring, Color(tint, 1.0), ENCLOSING_PX + 2.0, true)
			_canvas.draw_polyline(ring, COLOURS["structure"], 1.0, true)
		else:
			var fill := keyhole(points, holes)
			if not Geometry2D.triangulate_polygon(fill).is_empty():
				_canvas.draw_colored_polygon(fill, tint)
			if code == "concrete":
				_draw_hatch(points, holes)
			for edge: PackedVector2Array in [points] + holes:
				_canvas.draw_polyline(edge + PackedVector2Array([edge[0]]), COLOURS["structure"], 1.5, true)
		_drawn_structures.append({"id": String(part.get("id", "")), "part": String(part.get("part", "")), "material": code,
			"points": points, "holes": holes, "encloses": encloses})


func _canvas_ring(pairs: Array) -> PackedVector2Array:
	var points := PackedVector2Array()
	for pair in pairs:
		points.append(to_canvas(float(pair[0]), float(pair[1])))
	return points


static func _in_part(at: Vector2, points: PackedVector2Array, holes: Array[PackedVector2Array]) -> bool:
	if not Geometry2D.is_point_in_polygon(at, points):
		return false
	return not holes.any(func(hole: PackedVector2Array) -> bool: return Geometry2D.is_point_in_polygon(at, hole))


## `points` with each hole joined to it by a bridge of no width at their nearest corners, the hole run the other way round: the one ring
## that `draw_colored_polygon`, which knows no holes, fills as the ring between them.
static func keyhole(points: PackedVector2Array, holes: Array[PackedVector2Array]) -> PackedVector2Array:
	var ring := points
	for hole in holes:
		var inner := hole.duplicate()
		if Geometry2D.is_polygon_clockwise(inner) == Geometry2D.is_polygon_clockwise(ring):
			inner.reverse()
		var from := 0
		var to := 0
		for i in ring.size():
			for j in inner.size():
				if ring[i].distance_squared_to(inner[j]) < ring[from].distance_squared_to(inner[to]):
					from = i
					to = j
		var round_hole := inner.slice(to) + inner.slice(0, to + 1)
		ring = ring.slice(0, from + 1) + round_hole + ring.slice(from)
	return ring


## The section's rail heads in canvas pixels.
func _rail_heads() -> Array[Vector2]:
	var heads: Array[Vector2] = []
	var codes: Array = _section.get("code", [])
	var offsets: Array = _section.get("offset", [])
	var heights: Array = _section.get("height", [])
	for i in mini(codes.size(), mini(offsets.size(), heights.size())):
		if String(codes[i]) == "rail_head" and offsets[i] != null and heights[i] != null:
			heads.append(to_canvas(float(offsets[i]), float(heights[i])))
	return heads


## Lines at 45° every [constant HATCH_PX] across the polygon `points`, clipped to it and out of its holes.
func _draw_hatch(points: PackedVector2Array, holes: Array[PackedVector2Array]) -> void:
	var box := Rect2(points[0], Vector2.ZERO)
	for p in points:
		box = box.expand(p)
	var reach := box.size.x + box.size.y
	var k := 0.0
	while k <= reach:
		var a := Vector2(box.position.x + k, box.position.y)
		var b := a + Vector2(-reach, reach)
		var pieces := Geometry2D.intersect_polyline_with_polygon(PackedVector2Array([a, b]), points)
		for hole in holes:
			var outside: Array[PackedVector2Array] = []
			for piece in pieces:
				outside.append_array(Geometry2D.clip_polyline_with_polygon(piece, hole))
			pieces = outside
		for piece: PackedVector2Array in pieces:
			if piece.size() >= 2:
				_canvas.draw_line(piece[0], piece[piece.size() - 1], COLOURS["structure"], 1.0, true)
		k += HATCH_PX


## The legend's rows for the section shown (T-262): one per structure and material.
func _legend_entries() -> Array[Dictionary]:
	var rows: Array[Dictionary] = []
	var seen := {}
	for part: Dictionary in _section.get("structures", []):
		var code := String(part.get("material", ""))
		var key := "%s|%s" % [String(part.get("id", "")), code]
		if seen.has(key):
			continue
		seen[key] = true
		var name_text := String(part.get("name", ""))
		if name_text.is_empty():
			name_text = String(part.get("family", ""))
		rows.append({"text": TranslationServer.translate("%s: %s") % [name_text, material_name(code)], "material": code,
			"id": String(part.get("id", ""))})
	return rows


static func _legend_row_height(font: Font, font_size: int) -> float:
	return maxf(font.get_height(font_size), LEGEND_SWATCH_PX) + 2.0


## The height the legend's box takes from the canvas's lower edge up, in pixels; 0 without a legend.
func legend_height() -> float:
	var count := _legend_entries().size()
	if count == 0:
		return 0.0
	return LEGEND_PAD_PX + 2.0 + count * _legend_row_height(_canvas.get_theme_default_font(), _canvas.get_theme_default_font_size())


## The legend of the structures drawn (T-262), in the canvas's lower left: each row a swatch and the structure's name with the
## material's, cut to the canvas's width.
func _draw_legend(font: Font, font_size: int) -> void:
	_legend = _legend_entries()
	if _legend.is_empty():
		return
	var row_h := _legend_row_height(font, font_size)
	var width := _canvas.size.x - 2.0 * LEGEND_PAD_PX - LEGEND_SWATCH_PX - 6.0
	var y := _canvas.size.y - LEGEND_PAD_PX - row_h * _legend.size()
	_canvas.draw_rect(Rect2(Vector2(LEGEND_PAD_PX - 2.0, y - 2.0), Vector2(_canvas.size.x - 2.0 * LEGEND_PAD_PX + 4.0,
		row_h * _legend.size() + 4.0)), CoypuLook.light(&"surface", 0.8))
	for row: Dictionary in _legend:
		var swatch := Rect2(Vector2(LEGEND_PAD_PX, y + (row_h - LEGEND_SWATCH_PX) * 0.5), Vector2.ONE * LEGEND_SWATCH_PX)
		_canvas.draw_rect(swatch, MATERIAL_TINTS.get(String(row["material"]), MATERIAL_TINTS["other"]))
		_canvas.draw_rect(swatch, COLOURS["structure"], false, 1.0)
		var text := fit_text(String(row["text"]), font, font_size, width)
		row["shown"] = text
		_canvas.draw_string(font, Vector2(LEGEND_PAD_PX + LEGEND_SWATCH_PX + 6.0, y + font.get_ascent(font_size) + 1.0), text,
			HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, COLOURS["point"])
		y += row_h


## `text` cut with an ellipsis to fit `width` pixels in `font` at `font_size`.
static func fit_text(text: String, font: Font, font_size: int, width: float) -> String:
	if width <= 0.0 or font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x <= width:
		return text
	var cut := text
	while cut.length() > 1 and font.get_string_size(cut + "…", HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x > width:
		cut = cut.left(cut.length() - 1)
	return cut + "…"


## The name of a structure material code, as the legend shows it.
static func material_name(code: String) -> String:
	match code:
		"concrete":
			return TranslationServer.translate("concrete")
		"backfill":
			return TranslationServer.translate("backfill")
	return code


## The structure parts drawn (T-262): `{id, part, material, points, holes, encloses}`, the points in canvas pixels, `encloses` true for a part
## drawn as an outline because it holds a rail head.
func drawn_structures() -> Array[Dictionary]:
	return _drawn_structures


## The legend's rows drawn (T-262): `{text, material, id, shown}`, `shown` the text as drawn (cut to fit).
func legend_rows() -> Array[Dictionary]:
	return _legend


## The id of the structure whose part drawn lies under the canvas point `at`, or "" (the last drawn wins, as it is drawn on top). A part
## that encloses the track lies under the point only within [constant HOVER_PX] of its outline.
func structure_at(at: Vector2) -> String:
	for i in range(_drawn_structures.size() - 1, -1, -1):
		var part: Dictionary = _drawn_structures[i]
		var points: PackedVector2Array = part["points"]
		if bool(part.get("encloses", false)):
			for k in points.size():
				var near := Geometry2D.get_closest_point_to_segment(at, points[k], points[(k + 1) % points.size()])
				if near.distance_to(at) <= HOVER_PX:
					return String(part["id"])
		elif _in_part(at, points, part["holes"]):
			return String(part["id"])
	return ""


## The parts of the drainage drawn (T-330), as [method DrainageCuts.draw] gives them.
func drawn_drainage() -> Array[Dictionary]:
	return _drawn_drainage


## The parts of the cable routes drawn (T-282), as [method CableCuts.draw] gives them.
func drawn_cables() -> Array[Dictionary]:
	return _drawn_cables


func drawn_gauge() -> PackedVector2Array:
	return _drawn_gauge


func drawn_cuts() -> Array[Dictionary]:
	return _drawn_cuts


func _draw_ground() -> void:
	var offsets: Array = _section.get("ground_offset", [])
	var heights: Array = _section.get("ground_height", [])
	var run := PackedVector2Array()
	for i in offsets.size():
		if heights[i] == null:
			if run.size() >= 2:
				_canvas.draw_polyline(run, COLOURS["ground"], 1.5, true)
			run = PackedVector2Array()
			continue
		run.append(to_canvas(float(offsets[i]), float(heights[i])))
	if run.size() >= 2:
		_canvas.draw_polyline(run, COLOURS["ground"], 1.5, true)


## Each track's plane: the line through its two rail heads, drawn a little past them. The rail heads lie in the plane the backend tilted
## by the track's cant, so a canted track's line is tilted.
func _draw_planes() -> void:
	var codes: Array = _section.get("code", [])
	var keys: Array = _section.get("key", [])
	var planes: Array = _section.get("plane", [])
	var heads := {}  # component -> point indices
	for i in codes.size():
		if String(codes[i]) != "rail_head" or (i < planes.size() and String(planes[i]) != "track"):
			continue
		var component := String(keys[i]).get_slice(".", 0) if i < keys.size() else ""
		if not heads.has(component):
			heads[component] = []
		(heads[component] as Array).append(i)
	for component: String in heads:
		var found: Array = heads[component]
		if found.size() != 2:
			continue
		var a := _drawn_points[int(found[0])]
		var b := _drawn_points[int(found[1])]
		var along := b - a
		var line := PackedVector2Array([a - along * PLANE_EXTEND, b + along * PLANE_EXTEND])
		_canvas.draw_dashed_line(line[0], line[1], COLOURS["plane"], 1.5, 6.0)
		_drawn_planes.append(line)


func _draw_daylight() -> void:
	var offsets: Array = _section.get("daylight_offset", [])
	var heights: Array = _section.get("daylight_height", [])
	for side in offsets.size():
		if offsets[side] == null or side >= heights.size() or heights[side] == null:
			continue
		var p := to_canvas(float(offsets[side]), float(heights[side]))
		var d := DAYLIGHT_PX
		_canvas.draw_colored_polygon(PackedVector2Array([p + Vector2(0, -d), p + Vector2(d, 0), p + Vector2(0, d), p + Vector2(-d, 0)]),
			COLOURS["daylight"])


## The spacing to each target the section binds: a dimension line from this track's centre (offset 0) to the target's, above the highest
## point, with the backend's offset as its text.
func _draw_dimensions(font: Font, font_size: int) -> void:
	var targets: Array = _section.get("targets", [])
	if targets.is_empty() or _drawn_points.is_empty():
		return
	var top := INF
	for p in _drawn_points:
		top = minf(top, p.y)
	var y := top - DIMENSION_RISE_PX
	var row := 0
	for target: Dictionary in targets:
		var offset := float(target.get("offset", 0.0))
		var x0 := to_canvas(0.0, _datum()).x
		var x1 := to_canvas(offset, _datum()).x
		var at := y - float(row) * (font.get_height(font_size) + 6.0)
		row += 1
		_canvas.draw_line(Vector2(x0, at), Vector2(x1, at), COLOURS["dimension"], 1.0)
		_canvas.draw_line(Vector2(x0, at - TICK_PX), Vector2(x0, at + TICK_PX), COLOURS["dimension"], 1.0)
		_canvas.draw_line(Vector2(x1, at - TICK_PX), Vector2(x1, at + TICK_PX), COLOURS["dimension"], 1.0)
		var text := Fmt.length_m(absf(offset), 3)
		var w := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		var tx := clampf((x0 + x1) * 0.5 - w * 0.5, 2.0, maxf(_canvas.size.x - w - 2.0, 2.0))
		_canvas.draw_string(font, Vector2(tx, at - 3.0), text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, COLOURS["dimension"])
		_drawn_dimensions.append({"role": String(target.get("role", "")), "offset": offset, "from": Vector2(x0, at), "to": Vector2(x1, at),
			"text": text})


func _on_canvas_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion:
		if (event as InputEventMouseMotion).button_mask & MOUSE_BUTTON_MASK_MIDDLE and _scale > 0.0:
			_centre += (event as InputEventMouseMotion).relative / _scale
			_canvas.queue_redraw()
			return
		_hover_at((event as InputEventMouseMotion).position)
		return
	var button := event as InputEventMouseButton
	if button == null or not button.pressed:
		return
	if button.button_index == MOUSE_BUTTON_LEFT:
		var link := link_at(button.position)
		if link >= 0:
			_canvas.accept_event()
			link_clicked.emit(link)
			return
		var structure := structure_at(button.position)
		if not structure.is_empty():
			_canvas.accept_event()
			structure_clicked.emit(structure)
		return
	if button.button_index != MOUSE_BUTTON_WHEEL_UP and button.button_index != MOUSE_BUTTON_WHEEL_DOWN:
		return
	_canvas.accept_event()
	if button.ctrl_pressed:
		zoom_at(button.position, ZOOM_STEP if button.button_index == MOUSE_BUTTON_WHEEL_UP else 1.0 / ZOOM_STEP)
		return
	step(1 if button.button_index == MOUSE_BUTTON_WHEEL_UP else -1, button.shift_pressed)


## Scales the section by `factor` about the canvas point `at`, which stays where it is (T-314). Fit fits the whole section again.
func zoom_at(at: Vector2, factor: float) -> void:
	if _scale <= 0.0:
		return
	var from := _canvas.size * 0.5 - at
	var next := clampf(_scale * factor, MIN_SCALE, ZOOM_MAX_SCALE)
	_centre += from / _scale - from / next
	_scale = next
	_canvas.queue_redraw()


## Steps the station by the spacing (`shift`: by 100 m) `direction` times, from the station asked for last.
func step(direction: int, shift: bool) -> void:
	var from := _wanted if not is_nan(_wanted) else _station
	if is_nan(from):
		return
	var next := from + float(direction) * (STEP_SHIFT_M if shift else _spacing_m)
	station_stepped.emit(next)
	request_station(next)


## The link drawn nearest to the canvas point `at`, within [constant HOVER_PX], or -1.
func link_at(at: Vector2) -> int:
	var best := -1
	var best_d := HOVER_PX
	var links: Array = _section.get("links", [])
	for i in links.size():
		var pair: Array = links[i]
		var a := int(pair[0])
		var b := int(pair[1])
		if a < 0 or b < 0 or a >= _drawn_points.size() or b >= _drawn_points.size():
			continue
		var d := at.distance_to(Geometry2D.get_closest_point_to_segment(at, _drawn_points[a], _drawn_points[b]))
		if d <= best_d:
			best_d = d
			best = i
	return best


## The canvas point at the middle of link `index`: where a test clicks it.
func link_midpoint(index: int) -> Vector2:
	var pair: Array = (_section.get("links", []) as Array)[index]
	return (_drawn_points[int(pair[0])] + _drawn_points[int(pair[1])]) * 0.5


## The place of link `index` of the section shown: `{design_id, station, link_code, region_id, offset, side}`, the offset its middle's.
func link_place(index: int) -> Dictionary:
	var place := link_of(_section, index)
	if not place.is_empty():
		place["design_id"] = _design_id
		place["station"] = _station
	return place


## Link `index` of the section `section` (a `corridor.section` reply): `{link_code, region_id, offset, side}`, the offset its middle's,
## side 1 left and -1 right. Empty for an index out of range.
static func link_of(section: Dictionary, index: int) -> Dictionary:
	var links: Array = section.get("links", [])
	var offsets: Array = section.get("offset", [])
	var codes: Array = section.get("link_code", [])
	if index < 0 or index >= links.size() or index >= codes.size():
		return {}
	var pair: Array = links[index]
	var offset := (float(offsets[int(pair[0])]) + float(offsets[int(pair[1])])) * 0.5
	return {"link_code": String(codes[index]), "region_id": int(section.get("region", 0)), "offset": offset,
		"side": 1 if offset >= 0.0 else -1}


## The link of `section` with code `code` on `side` (0: either) whose middle is nearest `offset` (NaN: the first), or -1.
static func link_for(section: Dictionary, code: String, side: int, offset: float) -> int:
	var best := -1
	var best_d := INF
	var codes: Array = section.get("link_code", [])
	for i in codes.size():
		if String(codes[i]) != code:
			continue
		var place := link_of(section, i)
		if side != 0 and int(place["side"]) != side:
			continue
		var d := 0.0 if is_nan(offset) else absf(float(place["offset"]) - offset)
		if d < best_d:
			best_d = d
			best = i
	return best


## Shows the corridor selection `detail` (`{}`: none): its link is drawn wider when the view shows its design at its station.
func set_selection(detail: Dictionary) -> void:
	_selection = detail.duplicate()
	_canvas.queue_redraw()


## The link of the section shown that the selection names ([method link_for]), or -1 when the view shows another design or station.
func selected_link() -> int:
	if _selection.is_empty() or _section.is_empty() or String(_selection.get("design_id", "")) != _design_id:
		return -1
	if absf(float(_selection.get("station", NAN)) - _station) > SAME_STATION_M:
		return -1
	return link_for(_section, String(_selection.get("link_code", "")), int(_selection.get("side", 0)), float(_selection.get("offset", NAN)))


func _nearest(at: Vector2) -> int:
	var best := -1
	var best_d := HOVER_PX
	for i in _drawn_points.size():
		var d := _drawn_points[i].distance_to(at)
		if d <= best_d:
			best_d = d
			best = i
	return best


## The pointer is at the canvas point `at` (NAN: outside): the point near it and the named area under it. Both are named: in a docked panel
## a ballast bed is so thin that a point is always near.
func _hover_at(at: Vector2) -> void:
	_pointer = at
	var point := _nearest(at) if not is_nan(at.x) else -1
	var area := area_at(at) if not is_nan(at.x) else -1
	if point == _hover and area == _hover_area and area < 0:
		return
	_hover = point
	_hover_area = area
	_canvas.queue_redraw()

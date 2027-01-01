class_name PlanAnnotations
extends Control
## The plan view's screen-space overlay (T-175), drawn over the 3D view's viewport: the track as its centreline and the outline of its
## formation, a chainage tick every 100 m (labelled every 500 m or every km, by zoom), the TS, SC, CS and ST marks, a label per curve
## with R and the transition lengths, a scale bar and a north arrow with its rotate buttons. In both the plan and the 3D view it also
## carries the shared cursor: the station the profile hovers is marked on the track, and hovering the track tells the profile the
## station under the pointer ([signal EventBus.station_hovered]).
##
## It computes no geometry. The stations and the curves are the rows of `alignment.bands`, a position is the frame table's at a station
## ([method AlignmentTable.position_at]), and the formation's outline is the frame's lateral axis times the formation's half-width. What
## it adds is the drawing's: projecting a position to the view, with the behind-camera and far-plane guards T-174's handles keep, and
## the pointer's nearest point on the projected line.

const TICK_PX := 4.0
## The smallest gap, in pixels, between two chainage ticks, and between a mark and its neighbours for the mark to be labelled.
const MIN_TICK_GAP_PX := 12.0
const MIN_MARK_GAP_PX := 24.0
const MARK_PX := 11.0
const HOVER_PICK_PX := 12.0
const MAX_LINE_POINTS := 2000
const MARKER_RADIUS_PX := 6.0
## Half the formation's width at formation level: the default of `alignment.ground_profile`'s template (6.0 m), so the outline is the
## formation the profile's cut and fill are computed for.
const FORMATION_HALF_WIDTH_M := 3.0
const LABEL_GAP_PX := 4.0
const SCALE_BAR_TARGET_PX := 120.0
const EDGE_PAD_PX := 14.0
const ARROW_PX := 22.0
const HOVER_SOURCE := &"view"

static var _COLOURS := {
	"centreline": Color(0.98, 0.84, 0.2),
	"outline": Color(0.95, 0.95, 0.95, 0.85),
	"tick": Color(1.0, 1.0, 1.0, 0.95),
	"mark": Color(0.98, 0.45, 0.1),
	"text": CoypuLook.dark(&"ink"),
	"plate": CoypuLook.dark(&"surface", 0.85),
	"marker": Color(0.1, 0.75, 0.95),
	"muted": Color(0.72, 0.74, 0.78, 0.55),
}

var _camera_source := Callable()
var _plan_source := Callable()
var _alignment_source := Callable()
var _table_source := Callable()
var _request := Callable()
var _rig: PlanViewMode
var _alignment_id := ""
var _bands: Dictionary = {}
var _bands_generation := 0
var _marker_station := NAN
var _hover_station := NAN
var _line: Array = []
var _edges: Array = [[], []]
var _line_key: Array = []
var _edges_key: Array = []
# The table's line in world space, sampled once per table: [stations, centre, left edge, right edge].
var _world: Array = []
var _other_designs := Callable()  # the other designs as {id, table, hidden} entries, read at each draw (T-207 B)
var _muted_drawn := PackedStringArray()  # the ids whose muted centrelines the last draw drew, for a test
var _world_key: Array = []
var _world_samplings := 0
var _drawn_rects: Array[Rect2] = []
var _drawn_texts := PackedStringArray()
# The view's pixels the floating panels cover this frame: nothing of the overlay is drawn inside them (T-199 item 1).
var _covered: Array[Rect2] = []
var _rotate_left: Button
var _rotate_right: Button
var _north: Button


func _init() -> void:
	name = "PlanAnnotations"
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	_request = Callable(Backend, "request")
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)


func _ready() -> void:
	_north = _small_button("N", tr("North up"))
	_north.pressed.connect(_on_north_pressed)
	_rotate_left = _small_button("↺", tr("Turn the plan a quarter anticlockwise"))
	_rotate_left.pressed.connect(_on_rotate.bind(-1))
	_rotate_right = _small_button("↻", tr("Turn the plan a quarter clockwise"))
	_rotate_right.pressed.connect(_on_rotate.bind(1))
	EventBus.station_hovered.connect(_on_station_hovered)
	Backend.document_changed.connect(_on_document_changed)
	_place_buttons()
	resized.connect(_place_buttons)


func _small_button(text: String, tip: String) -> Button:
	var button := Button.new()
	button.text = text
	button.tooltip_text = tip
	button.focus_mode = Control.FOCUS_NONE
	button.mouse_filter = Control.MOUSE_FILTER_STOP
	button.visible = false
	add_child(button)
	return button


## Wires the overlay: `camera` gives the active [Camera3D], `plan_active` whether the plan view is on, `alignment` the id of the
## alignment drawn and `table` its [AlignmentTable] (each a Callable with no arguments). `rig` is the plan view's camera, which the
## rotate buttons turn.
func setup(camera: Callable, plan_active: Callable, alignment: Callable, table: Callable, rig: PlanViewMode) -> void:
	_camera_source = camera
	_plan_source = plan_active
	_alignment_source = alignment
	_table_source = table
	_rig = rig


## Test seam: the Callable `(method, params) -> IpcEnvelope` the bands are read through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")


func is_plan_active() -> bool:
	return _plan_source.is_valid() and bool(_plan_source.call())


func camera() -> Camera3D:
	return _camera_source.call() if _camera_source.is_valid() else null


func table() -> AlignmentTable:
	return _table_source.call() if _table_source.is_valid() else null


func alignment_id() -> String:
	return _alignment_id


func bands() -> Dictionary:
	return _bands


func marker_station() -> float:
	return _marker_station


func hover_station() -> float:
	return _hover_station


func drawn_label_rects() -> Array[Rect2]:
	return _drawn_rects


func drawn_label_texts() -> PackedStringArray:
	return _drawn_texts


## Coroutine. Reads the bands of `alignment_id` (`alignment.bands`); a reply for an alignment no longer drawn is dropped.
func refresh_bands(alignment_id: String) -> void:
	_alignment_id = alignment_id
	_bands_generation += 1
	var generation := _bands_generation
	if alignment_id.is_empty():
		_bands = {}
		queue_redraw()
		return
	var envelope: IpcEnvelope = await _request.call("alignment.bands", {"alignment_id": alignment_id})
	if not is_instance_valid(self) or generation != _bands_generation:
		return
	_bands = envelope.result if envelope != null and envelope.type == "res" else {}
	_line_key = []
	queue_redraw()


func _on_document_changed(change: Dictionary) -> void:
	if _alignment_id.is_empty():
		return
	var touched := bool(change.get("full", false))
	for key in ["added", "changed", "removed"]:
		if (change.get(key, []) as Array).has(_alignment_id):
			touched = true
	if touched:
		await refresh_bands(_alignment_id)


func _process(_delta: float) -> void:
	var wanted := String(_alignment_source.call()) if _alignment_source.is_valid() else ""
	if wanted != _alignment_id:
		refresh_bands(wanted)
	var plan := is_plan_active()
	for button: Button in [_north, _rotate_left, _rotate_right]:
		if button != null:
			button.visible = plan and _rig != null
	# The compass and its buttons keep to the free rectangle, which a floating card moves (T-199 item 2): they are placed every frame.
	_place_buttons()
	queue_redraw()


# --- projection -----------------------------------------------------------------------------------------------------

## The view pixel of the world point `world`, or null when it is behind the camera or beyond its far plane (the guards T-174's
## handles keep).
static func project(cam: Camera3D, world: Vector3) -> Variant:
	if cam == null or cam.is_position_behind(world):
		return null
	var depth := -(cam.global_transform.affine_inverse() * world).z
	if depth > cam.far:
		return null
	return cam.unproject_position(world)


## The stations the line is drawn through: the frame table's rows, every `stride`-th, the last always kept.
static func line_stations(stations: PackedFloat64Array, max_points: int) -> PackedFloat64Array:
	var out := PackedFloat64Array()
	var count := stations.size()
	if count == 0:
		return out
	var stride := maxi(1, ceili(float(count) / float(maxi(max_points, 2))))
	for i in range(0, count, stride):
		out.append(stations[i])
	if out[out.size() - 1] != stations[count - 1]:
		out.append(stations[count - 1])
	return out


## The view pixels of `points` as [method project] gives them, with the camera's inverse taken once: the hover re-projects the
## whole line whenever the camera moves, so this runs per pointer move while a run is followed.
static func project_all(cam: Camera3D, points: PackedVector3Array) -> Array:
	var out: Array = []
	out.resize(points.size())
	var inverse := cam.global_transform.affine_inverse()
	for i in points.size():
		var world := points[i]
		if cam.is_position_behind(world) or -(inverse * world).z > cam.far:
			continue
		out[i] = cam.unproject_position(world)
	return out


## The projected centreline: an array of `[station, pixel or null]`, recomputed only when the camera, the table or the view moved. The
## table is sampled once per table; a camera move only projects again.
func projected_line() -> Array:
	var cam := camera()
	var tbl := table()
	if cam == null or tbl == null or tbl.row_count() == 0:
		return []
	var key := [cam.global_transform, cam.size, cam.fov, size, tbl, tbl.row_count()]
	if key == _line_key:
		return _line
	_line_key = key
	var world := _world_line(tbl)
	var stations: PackedFloat64Array = world[0]
	var pixels := project_all(cam, world[1])
	_line = []
	_line.resize(stations.size())
	for i in stations.size():
		_line[i] = [stations[i], pixels[i]]
	return _line


## The projected outline of the formation, left and right, for the camera [method projected_line] last used: arrays of pixels or
## null. Only the plan view draws it, so the hover in 3D never projects it.
func projected_edges() -> Array:
	projected_line()
	if _edges_key != _line_key:
		_edges_key = _line_key
		var cam := camera()
		var world := _world_line(table())
		_edges = [project_all(cam, world[2]), project_all(cam, world[3])]
	return _edges


## How many times a table was sampled into the world line (a test reads it: a camera move must not sample again).
func world_samplings() -> int:
	return _world_samplings


## The track's point at `station` in render space, where the camera is: a table's positions are base-relative (T-233).
static func _rendered(tbl: AlignmentTable, station: float) -> Vector3:
	return Origin.local_of(tbl.position64_at(station))


func _world_line(tbl: AlignmentTable) -> Array:
	var key := [tbl, tbl.row_count(), Origin.render_origin()]
	if key == _world_key:
		return _world
	_world_key = key
	_world_samplings += 1
	var stations := line_stations(tbl.stations(), MAX_LINE_POINTS)
	var centre := PackedVector3Array()
	var left := PackedVector3Array()
	var right := PackedVector3Array()
	for station: float in stations:
		var sample := tbl.sample(station)
		var lateral := Basis(sample.rotation).x * FORMATION_HALF_WIDTH_M
		var at := _rendered(tbl, station)
		centre.append(at)
		left.append(at - lateral)
		right.append(at + lateral)
	_world = [stations, centre, left, right]
	return _world


## The station of the track under the view pixel `at`: the nearest point of the projected centreline within [constant HOVER_PICK_PX],
## its station read along the segment it falls on. NaN when the track is not under the pointer.
static func station_under(line: Array, at: Vector2, radius_px: float) -> float:
	var best := NAN
	var best_d := radius_px
	for i in line.size() - 1:
		var a: Variant = line[i][1]
		var b: Variant = line[i + 1][1]
		if a == null or b == null:
			continue
		var pa: Vector2 = a
		var pb: Vector2 = b
		var closest := Geometry2D.get_closest_point_to_segment(at, pa, pb)
		var d := closest.distance_to(at)
		if d <= best_d:
			best_d = d
			var length := pa.distance_to(pb)
			var t := closest.distance_to(pa) / length if length > 0.0 else 0.0
			best = lerpf(float(line[i][0]), float(line[i + 1][0]), t)
	return best


# --- the shared cursor ------------------------------------------------------------------------------------------------

func _on_station_hovered(alignment_id: String, station: float, source: StringName) -> void:
	if source == HOVER_SOURCE:
		return
	_marker_station = station if alignment_id == _alignment_id else NAN
	queue_redraw()


func _input(event: InputEvent) -> void:
	if not (event is InputEventMouseMotion) or _alignment_id.is_empty() or not is_visible_in_tree():
		return
	hover_at((event as InputEventMouseMotion).position)


## The pointer at the view pixel `at`: when it is over the track, the profile is told the station under it; when it leaves the
## track, the profile is told once (a NaN station).
func hover_at(at: Vector2) -> void:
	var station := station_under(projected_line(), at, HOVER_PICK_PX)
	if is_nan(station):
		if not is_nan(_hover_station):
			_hover_station = NAN
			EventBus.station_hovered.emit(_alignment_id, NAN, HOVER_SOURCE)
		return
	_hover_station = station
	EventBus.station_hovered.emit(_alignment_id, station, HOVER_SOURCE)


# --- rotation -----------------------------------------------------------------------------------------------------------

func _on_north_pressed() -> void:
	if _rig != null:
		_rig.set_north_up()


func _on_rotate(steps: int) -> void:
	if _rig != null:
		_rig.rotate_quarter(steps)


func _place_buttons() -> void:
	if _north == null:
		return
	var centre := compass_centre()
	var y := centre.y + ARROW_PX + 8.0
	var buttons := [_rotate_left, _north, _rotate_right]
	for i in buttons.size():
		var button: Button = buttons[i]
		button.position = Vector2(centre.x + float(i - 1) * 34.0 - button.size.x * 0.5, y)


## The centre of the compass: the top right of the view, far enough in that the N above its tip stays inside the view.
func compass_centre() -> Vector2:
	var free := _free_area()
	return Vector2(free.end.x - EDGE_PAD_PX - 52.0, free.position.y + EDGE_PAD_PX + ARROW_PX + 18.0)


## The rectangle of this overlay the Sandbox shell leaves free of its floating docks, the open report and the status bar (T-199
## item 2): the compass and the scale bar keep to it. The whole overlay when no shell is in the tree.
func _free_area() -> Rect2:
	var whole := Rect2(Vector2.ZERO, size)
	if not is_inside_tree():
		return whole
	var shell: Node = get_tree().get_first_node_in_group(&"ui_shell")
	if shell == null or not shell.has_method("free_view_rect"):
		return whole
	var free: Rect2 = shell.call("free_view_rect")
	return free if free.has_area() else whole


## The bottom-left corner the scale bar stands on, inside the free rectangle (T-199 item 2).
func _bar_base() -> Vector2:
	var free := _free_area()
	return Vector2(free.position.x + EDGE_PAD_PX, free.end.y - EDGE_PAD_PX)


## The rectangles the overlay's own furniture takes: the compass with its N, the rotation buttons and the scale bar. No label is
## placed on them.
func reserved_rects(font: Font, font_size: int) -> Array[Rect2]:
	var out: Array[Rect2] = []
	var centre := compass_centre()
	out.append(Rect2(centre - Vector2(ARROW_PX + 6.0, ARROW_PX + 18.0), Vector2(2.0 * ARROW_PX + 12.0, 2.0 * ARROW_PX + 24.0)))
	if _north != null:
		var row := Rect2(_rotate_left.position, _rotate_left.size)
		row = row.merge(Rect2(_north.position, _north.size)).merge(Rect2(_rotate_right.position, _rotate_right.size))
		out.append(row.grow(2.0))
	var bar := _scale_bar_rect(font, font_size, _rig.metres_per_pixel() if _rig != null else 0.0)
	if bar.has_area():
		out.append(bar)
	return out


# --- labels -------------------------------------------------------------------------------------------------------------

## The step of the chainage ticks at `metres_per_px`: the first of 100 m, 500 m, 1 km and 5 km whose ticks are at least
## [constant MIN_TICK_GAP_PX] apart on the screen.
static func tick_step(metres_per_px: float) -> float:
	for step: float in [100.0, 500.0, 1000.0, 5000.0]:
		if metres_per_px > 0.0 and step / metres_per_px >= MIN_TICK_GAP_PX:
			return step
	return 5000.0


## The marks of `curve` that keep a label at `metres_per_px`: a mark is labelled when the elements either side of it are at least
## [constant MIN_MARK_GAP_PX] long on the screen, so its label cannot crowd its neighbour's. Pairs of [name, key].
static func labelled_marks(curve: Dictionary, metres_per_px: float) -> Array:
	var out: Array = []
	if metres_per_px <= 0.0:
		return out
	var l1 := float(curve["l1"]) / metres_per_px
	var arc := (float(curve["cs"]) - float(curve["sc"])) / metres_per_px
	var l2 := float(curve["l2"]) / metres_per_px
	var wide := MIN_MARK_GAP_PX
	if float(curve["l1"]) > 0.0 and l1 >= wide:
		out.append([TranslationServer.translate("TS", "key point"), "ts"])
	if (float(curve["l1"]) <= 0.0 or l1 >= wide) and arc >= wide:
		out.append([TranslationServer.translate("SC", "key point"), "sc"])
	if arc >= wide and (float(curve["l2"]) <= 0.0 or l2 >= wide):
		out.append([TranslationServer.translate("CS", "key point"), "cs"])
	if float(curve["l2"]) > 0.0 and l2 >= wide:
		out.append([TranslationServer.translate("ST", "key point"), "st"])
	return out


## The step the chainage labels take at `metres_per_px` of the view: every 500 m when 500 m spans at least 120 px, else every km.
static func label_step(metres_per_px: float) -> float:
	return 500.0 if metres_per_px > 0.0 and 500.0 / metres_per_px >= 120.0 else 1000.0


## The round length the scale bar shows at `metres_per_px`: 1, 2 or 5 times a power of ten, the one nearest [constant
## SCALE_BAR_TARGET_PX] pixels without going over it.
static func scale_bar_metres(metres_per_px: float) -> float:
	if metres_per_px <= 0.0:
		return 0.0
	var target := SCALE_BAR_TARGET_PX * metres_per_px
	var power := pow(10.0, floorf(log(target) / log(10.0)))
	var best := power
	for factor: float in [1.0, 2.0, 5.0]:
		if factor * power <= target:
			best = factor * power
	return best


## The curves of the bands: one per arc, with its R, its transitions' lengths and the stations of its TS, SC, CS and ST. A curve
## with no transition has its TS at its SC (and its ST at its CS); the marks are then the arc's ends.
static func curves_of(bands: Dictionary) -> Array:
	var rows: Array = bands.get("horizontal", [])
	var out: Array = []
	for i in rows.size():
		var row: Dictionary = rows[i]
		if String(row["kind"]) != "arc":
			continue
		var sc := float(row["s0"])
		var cs := float(row["s1"])
		var ts := sc
		var st := cs
		var l1 := 0.0
		var l2 := 0.0
		if i > 0 and _is_transition(rows[i - 1]):
			ts = float(rows[i - 1]["s0"])
			l1 = sc - ts
		if i + 1 < rows.size() and _is_transition(rows[i + 1]):
			st = float(rows[i + 1]["s1"])
			l2 = st - cs
		out.append({"radius": row.get("radius"), "direction": String(row["direction"]), "ts": ts, "sc": sc, "cs": cs, "st": st,
			"l1": l1, "l2": l2})
	return out


static func _is_transition(row: Dictionary) -> bool:
	var kind := String(row["kind"])
	return kind == "clothoid" or kind == "cubic_parabola" or kind == "bloss"


static func curve_text(curve: Dictionary) -> String:
	var parts := PackedStringArray()
	if curve.get("radius") != null:
		parts.append(TranslationServer.translate("R %s") % Fmt.length_m(float(curve["radius"]), 0))
	if float(curve["l1"]) > 0.0 or float(curve["l2"]) > 0.0:
		parts.append(TranslationServer.translate("L %s / %s") % [Fmt.number(float(curve["l1"]), 0), Fmt.number(float(curve["l2"]), 0)])
	return " · ".join(parts)


# --- drawing --------------------------------------------------------------------------------------------------------------

func _colour(item: String) -> Color:
	var colour_name := StringName(item)
	if has_theme_color(colour_name, &"PlanAnnotations"):
		return get_theme_color(colour_name, &"PlanAnnotations")
	return _COLOURS[item]


func _draw() -> void:
	_drawn_rects.clear()
	_drawn_texts = PackedStringArray()
	_muted_drawn = PackedStringArray()
	_covered = ViewClearance.blocked(self)
	var cam := camera()
	var tbl := table()
	if cam == null or tbl == null or tbl.row_count() == 0:
		return
	if is_plan_active():
		_draw_other_designs(cam)
		_draw_plan(cam, tbl)
	if not is_nan(_marker_station):
		var at: Variant = project(cam, _rendered(tbl, _marker_station))
		if at != null and ViewClearance.point_clear(at, _covered):
			draw_circle(at, MARKER_RADIUS_PX, _colour("marker"), false, 2.5, true)
			draw_circle(at, 2.0, _colour("marker"), true, -1.0, true)


func _draw_plan(cam: Camera3D, tbl: AlignmentTable) -> void:
	var font := get_theme_default_font()
	var font_size := get_theme_default_font_size()
	var line := projected_line()
	_draw_track(line)
	var mpp := _rig.metres_per_pixel() if _rig != null else 0.0
	var step := label_step(mpp)
	var taken := reserved_rects(font, font_size)
	var curves := curves_of(_bands)
	# The marks of every curve: TS, SC, CS and ST, a bar across the line. Their names go on the inside of the turn; the screen normal
	# points right of the line's direction, so a left turn's inside is against it.
	for curve: Dictionary in curves:
		for key: String in ["ts", "sc", "cs", "st"]:
			if (key == "ts" and float(curve["l1"]) <= 0.0) or (key == "st" and float(curve["l2"]) <= 0.0):
				continue
			var normal: Variant = _screen_normal(cam, tbl, float(curve[key]))
			if normal != null:
				draw_line(normal[0] - normal[1] * MARK_PX, normal[0] + normal[1] * MARK_PX, _colour("mark"), 2.0, true)
	# The labels, in priority order: each curve's R and L at the middle of its arc on the outside of the turn, then the chainage, then
	# the marks' names. A label that would touch one already placed, or the overlay's furniture, is dropped.
	for curve: Dictionary in curves:
		var side := -1.0 if String(curve["direction"]) == "left" else 1.0
		var normal_mid: Variant = _screen_normal(cam, tbl, 0.5 * (float(curve["sc"]) + float(curve["cs"])))
		if normal_mid != null:
			_place_beside(font, font_size, curve_text(curve), normal_mid[0], (normal_mid[1] as Vector2) * -side, MARK_PX + 6.0, taken)
	var tick := tick_step(mpp)
	var labels := maxf(step, tick)
	var first := ceili(tbl.station_start() / tick - 1e-9)
	var last := floori(tbl.station_end() / tick + 1e-9)
	for k in range(first, last + 1):
		var station := float(k) * tick
		var normal: Variant = _screen_normal(cam, tbl, station)
		if normal == null:
			continue
		var at: Vector2 = normal[0]
		var n: Vector2 = normal[1]
		if not Rect2(Vector2.ZERO, size).has_point(at) or not ViewClearance.point_clear(at, _covered):
			continue
		draw_line(at - n * TICK_PX, at + n * TICK_PX, _colour("tick"), 1.5, true)
		if is_zero_approx(fmod(station, labels)):
			_place_beside(font, font_size, tr("km %s") % Fmt.number(station / 1000.0, 1), at, n, TICK_PX + 4.0, taken)
	for curve: Dictionary in curves:
		var side := -1.0 if String(curve["direction"]) == "left" else 1.0
		for pair: Array in labelled_marks(curve, mpp):
			var normal: Variant = _screen_normal(cam, tbl, float(curve[pair[1]]))
			if normal != null:
				_place_beside(font, font_size, String(pair[0]), normal[0], (normal[1] as Vector2) * side, MARK_PX + 3.0, taken)
	_draw_scale_bar(font, font_size, mpp)
	_draw_north_arrow(cam, font, font_size)


## Places `text` beside the point `at`, `gap` pixels off it in the unit direction `direction`, with the whole text on that side.
func _place_beside(font: Font, font_size: int, text: String, at: Vector2, direction: Vector2, gap: float, taken: Array[Rect2]) -> void:
	var half := Vector2(font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x, font.get_height(font_size)) * 0.5
	var reach := absf(direction.x) * half.x + absf(direction.y) * half.y
	_place_text(font, font_size, text, at + direction * (gap + reach), taken)


func _draw_track(line: Array) -> void:
	var points := PackedVector2Array()
	for entry: Array in line:
		if entry[1] == null:
			if points.size() >= 2:
				draw_polyline(points, _colour("centreline"), 2.0, true)
			points = PackedVector2Array()
			continue
		points.append(entry[1])
	if points.size() >= 2:
		draw_polyline(points, _colour("centreline"), 2.0, true)
	for side: Array in projected_edges():
		var edge := PackedVector2Array()
		for at: Variant in side:
			if at == null:
				if edge.size() >= 2:
					draw_polyline(edge, _colour("outline"), 1.0, true)
				edge = PackedVector2Array()
				continue
			edge.append(at)
		if edge.size() >= 2:
			draw_polyline(edge, _colour("outline"), 1.0, true)


## Sets the source of the other designs: a Callable returning Array of `{id, table, hidden}` Dictionaries, read at each draw (T-207 B).
## Every design but the annotated one is drawn as a muted centreline unless it is hidden, so a design without a track mesh is seen too.
func set_other_designs(source: Callable) -> void:
	_other_designs = source
	queue_redraw()


## The ids whose muted centrelines the last draw drew, in the source's order (a test reads it).
func muted_centreline_ids() -> PackedStringArray:
	return _muted_drawn


## The other designs' centrelines in the muted colour (T-207 B). Each is its frame table's positions, projected as the track is: the
## overlay computes no geometry of its own. The annotated design is skipped, since its own annotations draw it.
func _draw_other_designs(cam: Camera3D) -> void:
	if not _other_designs.is_valid():
		return
	var selected := alignment_id()
	for entry: Dictionary in _other_designs.call():
		var id := String(entry.get("id", ""))
		var other := entry.get("table") as AlignmentTable
		if bool(entry.get("hidden", false)) or id == selected or other == null or other.row_count() == 0:
			continue
		_muted_drawn.append(id)
		var world := PackedVector3Array()
		for station: float in line_stations(other.stations(), MAX_LINE_POINTS):
			world.append(_rendered(other, station))
		var points := PackedVector2Array()
		for at: Variant in project_all(cam, world):
			if at == null:
				if points.size() >= 2:
					draw_polyline(points, _colour("muted"), 1.5, true)
				points = PackedVector2Array()
				continue
			points.append(at)
		if points.size() >= 2:
			draw_polyline(points, _colour("muted"), 1.5, true)


## The view pixel of the track at `station` and the unit normal of the projected line there, or null when the point is not in view.
func _screen_normal(cam: Camera3D, tbl: AlignmentTable, station: float) -> Variant:
	var here: Variant = project(cam, _rendered(tbl, station))
	var ahead: Variant = project(cam, _rendered(tbl, minf(station + 1.0, tbl.station_end())))
	var behind: Variant = project(cam, _rendered(tbl, maxf(station - 1.0, tbl.station_start())))
	if here == null or ahead == null or behind == null:
		return null
	var tangent: Vector2 = (ahead as Vector2) - (behind as Vector2)
	if tangent.length() <= 1e-6:
		return null
	tangent = tangent.normalized()
	return [here, Vector2(-tangent.y, tangent.x)]


## Draws `text` centred on `centre` on a plate, unless it would touch a label already drawn, leave the view, or lie under a floating panel
## (T-199 item 1: a translucent card would show it through).
func _place_text(font: Font, font_size: int, text: String, centre: Vector2, taken: Array[Rect2]) -> void:
	if text.is_empty():
		return
	var width := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	var height := font.get_height(font_size)
	var rect := Rect2(centre.x - width * 0.5, centre.y - height * 0.5, width, height)
	if not Rect2(Vector2.ZERO, size).encloses(rect) or not ViewClearance.rect_clear(rect, _covered):
		return
	for other: Rect2 in taken:
		if rect.grow(LABEL_GAP_PX * 0.5).intersects(other.grow(LABEL_GAP_PX * 0.5)):
			return
	taken.append(rect)
	draw_rect(rect.grow(2.0), _colour("plate"))
	draw_string(font, Vector2(rect.position.x, rect.position.y + font.get_ascent(font_size)), text, HORIZONTAL_ALIGNMENT_LEFT, -1,
		font_size, _colour("text"))
	_drawn_rects.append(rect)
	_drawn_texts.append(text)


## The plate of the scale bar at `mpp`, at the bottom left of the view; empty when there is no scale.
func _scale_bar_rect(font: Font, font_size: int, mpp: float) -> Rect2:
	var metres := scale_bar_metres(mpp)
	if metres <= 0.0:
		return Rect2()
	var base := _bar_base()
	return Rect2(base - Vector2(4.0, font.get_height(font_size) + 10.0), Vector2(metres / mpp + 8.0, font.get_height(font_size) + 14.0))


func _draw_scale_bar(font: Font, font_size: int, mpp: float) -> void:
	var metres := scale_bar_metres(mpp)
	if metres <= 0.0:
		return
	var px := metres / mpp
	var base := _bar_base()
	draw_rect(_scale_bar_rect(font, font_size, mpp), _colour("plate"))
	draw_line(base, base + Vector2(px, 0.0), _colour("text"), 2.0)
	draw_line(base, base - Vector2(0.0, 5.0), _colour("text"), 2.0)
	draw_line(base + Vector2(px, 0.0), base + Vector2(px, -5.0), _colour("text"), 2.0)
	var text := Fmt.length_m(metres, 0) if metres < 1000.0 else tr("%s km") % Fmt.number(metres / 1000.0, 0)
	draw_string(font, base + Vector2(0.0, -8.0), text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, _colour("text"))
	_drawn_texts.append(text)


## The north arrow: it points to where north lies on the screen, which the camera's own basis says, with an N beyond its tip.
func _draw_north_arrow(cam: Camera3D, font: Font, font_size: int) -> void:
	var centre := compass_centre()
	var on_screen := north_on_screen(cam)
	if on_screen == Vector2.ZERO:
		return
	draw_circle(centre, ARROW_PX, _colour("plate"))
	var tip := centre + on_screen * (ARROW_PX - 4.0)
	var tail := centre - on_screen * (ARROW_PX - 8.0)
	var side := Vector2(-on_screen.y, on_screen.x) * 6.0
	draw_colored_polygon(PackedVector2Array([tip, tail + side, centre, tail - side]), _colour("mark"))
	var letter := font.get_string_size("N", HORIZONTAL_ALIGNMENT_LEFT, -1, font_size)
	var letter_centre := centre + on_screen * (ARROW_PX + 9.0)
	draw_string(font, letter_centre + Vector2(-letter.x * 0.5, font.get_ascent(font_size) - letter.y * 0.5), "N", HORIZONTAL_ALIGNMENT_LEFT,
		-1, font_size, _colour("text"))


## The direction north points on the screen for `cam` (up the view is −y): what the north arrow draws.
static func north_on_screen(cam: Camera3D) -> Vector2:
	var basis := cam.global_transform.basis
	var north := Vector3(0.0, 0.0, -1.0)
	var v := Vector2(north.dot(basis.x), -north.dot(basis.y))
	return v.normalized() if v.length() > 1e-6 else Vector2.ZERO

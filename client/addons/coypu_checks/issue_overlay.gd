class_name IssueOverlay
extends Control
## The checks in the view (T-190, contract item 3): a screen-space overlay over the 3D view's viewport, as T-175's plan annotations
## are, so it draws in the 3D view and in the plan view alike. An issue with a station range is a coloured band along its object over
## the range (red error, amber warning, blue info: T-144's diagnostics colours for the first two); an issue at one station is a marker
## there, and one without a range a marker at the object's start. Hovering a band or a marker shows the issue's sentence. In the
## Checks view mode the scene is dimmed and only markers are drawn, one at the middle of each issue's range, so the places with
## issues stand out. An object check's issue (T-203) is a marker at its object's position, as the position source gives it.
##
## In a perspective view a band gets thinner with the distance (F433, [method band_width_px]): a band of one width on the screen looked
## like a bar standing at the horizon. A parallel view, the plan, has no distance and keeps the full width.
##
## It computes no geometry: a point of a band is the frame table's position at a station ([method AlignmentTable.render_at]) of the
## issue's own range, projected to the view with the behind-camera and far-plane guards T-174's handles keep.

const BAND_WIDTH_PX := 7.0
## A band has its full width up to this far from the camera, then a width in proportion to 1 / distance, never under the least one.
const BAND_FULL_WIDTH_M := 150.0
const BAND_MIN_WIDTH_PX := 1.5
## The soft edge either side of a band, and the least step on the screen between two points its ribbon is built through.
const BAND_FEATHER_PX := 1.0
const BAND_MIN_STEP_PX := 1.0
const ACCEPTED_ALPHA := 0.35
const MARKER_RADIUS_PX := 7.0
const HOVER_PICK_PX := 10.0
const MAX_BAND_POINTS := 64
const BAND_STEP_M := 5.0
const DIM_COLOUR := Color(0.0, 0.0, 0.0, 0.55)
static var PLATE_COLOUR := CoypuLook.dark(&"surface", 0.9)
static var TEXT_COLOUR := CoypuLook.dark(&"ink")
static var OUTLINE_COLOUR := CoypuLook.dark(&"ink", 0.9)
const PLATE_PAD_PX := 4.0

var _camera_source := Callable()
var _table_source := Callable()
var _position_source := Callable()
var _checks: ChecksSession
var _drawn: Array[Dictionary] = []
var _hovered := ""
var _covered: Array[Rect2] = []  # the view's pixels the floating panels cover this frame (T-199 item 1)
var _pointer := Vector2(-INF, -INF)
var _fetching := {}


func _init() -> void:
	name = "IssueOverlay"
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)


## `camera_source` returns the view's active [Camera3D]; `table_source(object_id)` the frame table an object's stations are on, or null;
## `position_source(issue)` the world position of an object check's object (a [Vector3]), or null when the issue has none.
func setup(checks: ChecksSession, camera_source: Callable, table_source: Callable, position_source := Callable()) -> void:
	_checks = checks
	_camera_source = camera_source
	_table_source = table_source
	_position_source = position_source
	checks.changed.connect(queue_redraw)
	EventBus.view_changed.connect(queue_redraw)
	Session.view().changed.connect(queue_redraw)


## Whether the Checks view mode is on: the scene dimmed under the markers.
static func dims() -> bool:
	return Session.view().mode() == ViewState.CHECKS


## Whether the markers and bands are drawn: only when the editing overlays are shown (T-234, ADR 0025 §3). The look's presentation
## hides them unless "Show editing overlays" is on; the overlay's own `visible` is never written.
static func drawn_when_shown() -> bool:
	return Session.view().overlays_shown()


## What the last draw drew, each `{id, kind ("band" or "marker"), severity, colour, s_from, s_to, points}`: what the tests compare
## with the result.
func drawn_items() -> Array[Dictionary]:
	return _drawn


## The issue under the pointer, by id, or "".
func hovered_id() -> String:
	return _hovered


## Sets the pointer (the view pixel) the hover is read at: the overlay reads the mouse itself, a test calls this.
func set_pointer(at: Vector2) -> void:
	_pointer = at
	_hovered = pick(_drawn, at, HOVER_PICK_PX)
	queue_redraw()


## The view pixel of the world point `world`, or null when it is behind the camera or beyond its far plane.
static func project(cam: Camera3D, world: Vector3) -> Variant:
	if cam == null or cam.is_position_behind(world):
		return null
	var depth := -(cam.global_transform.affine_inverse() * world).z
	if depth > cam.far:
		return null
	return cam.unproject_position(world)


## The stations a band is drawn through over [`s_from`, `s_to`]: every [constant BAND_STEP_M], at most [constant MAX_BAND_POINTS], both
## ends kept.
static func band_stations(s_from: float, s_to: float) -> PackedFloat64Array:
	var out := PackedFloat64Array()
	var count := clampi(ceili((s_to - s_from) / BAND_STEP_M), 1, MAX_BAND_POINTS - 1)
	for i in count + 1:
		out.append(lerpf(s_from, s_to, float(i) / float(count)))
	return out


## The width in pixels of a band at `distance_m` from a perspective camera: [constant BAND_WIDTH_PX] up to
## [constant BAND_FULL_WIDTH_M], then in proportion to 1 / distance, not under [constant BAND_MIN_WIDTH_PX].
static func band_width_px(distance_m: float) -> float:
	return clampf(BAND_WIDTH_PX * BAND_FULL_WIDTH_M / maxf(distance_m, BAND_FULL_WIDTH_M), BAND_MIN_WIDTH_PX, BAND_WIDTH_PX)


## `widths` with none wider than `points` is long on the screen, so a stretch seen end on, or a short one far away, is no bar across the
## track; not under [constant BAND_MIN_WIDTH_PX].
static func capped_widths(points: PackedVector2Array, widths: PackedFloat32Array) -> PackedFloat32Array:
	var length := 0.0
	for i in points.size() - 1:
		length += points[i].distance_to(points[i + 1])
	var out := PackedFloat32Array()
	for width: float in widths:
		out.append(minf(width, maxf(length, BAND_MIN_WIDTH_PX)))
	return out


## The issue of `drawn` within `radius_px` of `at`: a marker by its centre, a band by its nearest segment. The last drawn wins.
static func pick(drawn: Array[Dictionary], at: Vector2, radius_px: float) -> String:
	var found := ""
	for item: Dictionary in drawn:
		var points: PackedVector2Array = item["points"]
		if String(item["kind"]) == "marker":
			if not points.is_empty() and points[0].distance_to(at) <= radius_px:
				found = String(item["id"])
			continue
		for i in points.size() - 1:
			if Geometry2D.get_closest_point_to_segment(at, points[i], points[i + 1]).distance_to(at) <= radius_px:
				found = String(item["id"])
				break
	return found


func _process(_delta: float) -> void:
	if _checks == null or not is_visible_in_tree() or not drawn_when_shown():
		return
	if _checks.issues().is_empty() and _drawn.is_empty() and not dims():
		return
	var at := get_local_mouse_position()
	if at != _pointer:
		_pointer = at
		_hovered = pick(_drawn, at, HOVER_PICK_PX)
	queue_redraw()


func _draw() -> void:
	_drawn.clear()
	if _checks == null or not drawn_when_shown():
		return
	# Nothing of the overlay is drawn under a floating panel (T-199 item 1): a translucent card would show its markers through.
	_covered = ViewClearance.blocked(self)
	var dim := dims()
	if dim:
		draw_rect(Rect2(Vector2.ZERO, size), DIM_COLOUR)
	var cam: Camera3D = _camera_source.call() if _camera_source.is_valid() else null
	if cam == null:
		return
	var shown := _checks.issues().duplicate()
	shown.reverse()
	for item: Dictionary in shown:
		var severity := String(item.get("severity", ChecksSession.ERROR))
		var colour := ChecksSession.severity_colour(severity)
		if bool(item.get("accepted", false)):
			colour.a = ACCEPTED_ALPHA
		var position: Variant = _position_source.call(item) if _position_source.is_valid() and not ChecksSession.issue_objects(item).is_empty() else null
		if position is PackedFloat64Array:
			_draw_marker_at(item, cam, Origin.local_of(position), colour, severity)
			continue
		var table := _table_of(ChecksSession.issue_design(item))
		if table == null or table.row_count() == 0:
			continue
		var ranged := item.get("s_from") != null and item.get("s_to") != null
		# An issue at one station, such as a level crossing's (T-285), has no length to draw a band over: it is a marker there.
		if ranged and not dim and float(item["s_to"]) > float(item["s_from"]):
			_draw_band(item, table, cam, colour, severity)
		else:
			var at := (float(item["s_from"]) + float(item["s_to"])) * 0.5 if ranged else table.station_start()
			_draw_marker(item, table, cam, at, colour, severity)
	if not _hovered.is_empty():
		_draw_hover()


func _draw_band(item: Dictionary, table: AlignmentTable, cam: Camera3D, colour: Color, severity: String) -> void:
	var s_from := float(item["s_from"])
	var s_to := float(item["s_to"])
	var points := PackedVector2Array()
	var widths := PackedFloat32Array()
	var all := PackedVector2Array()
	var all_widths := PackedFloat32Array()
	var perspective := cam.projection != Camera3D.PROJECTION_ORTHOGONAL
	for station: float in band_stations(s_from, s_to):
		var world := table.render_at(station)
		var pixel: Variant = project(cam, world)
		if pixel == null:
			all_widths.append_array(_flush_band(points, widths, colour, perspective))
			points = PackedVector2Array()
			widths = PackedFloat32Array()
			continue
		points.append(pixel)
		widths.append(band_width_px(cam.global_position.distance_to(world)) if perspective else BAND_WIDTH_PX)
		all.append(pixel)
	all_widths.append_array(_flush_band(points, widths, colour, perspective))
	if all.is_empty():
		return
	_drawn.append({
		"id": String(item.get("id", "")), "kind": "band", "severity": severity, "colour": colour, "s_from": s_from, "s_to": s_to,
		"points": all, "widths": all_widths,
	})


## Draws one unbroken run of a band and returns the widths it drew, one per point.
func _flush_band(points: PackedVector2Array, widths: PackedFloat32Array, colour: Color, perspective: bool) -> PackedFloat32Array:
	var drawn := capped_widths(points, widths) if perspective else widths
	if points.size() == 1:
		draw_circle(points[0], drawn[0] * 0.5, colour)
	elif points.size() > 1 and drawn.count(BAND_WIDTH_PX) == drawn.size():
		draw_polyline(points, colour, BAND_WIDTH_PX, true)
	elif points.size() > 1:
		_draw_ribbon(points, drawn, colour)
	return drawn


## A band whose width changes along it: four vertices across at each point, the two outer ones transparent for a soft edge.
func _draw_ribbon(points: PackedVector2Array, widths: PackedFloat32Array, colour: Color) -> void:
	var ribbon := ribbon_of(points, widths)
	var vertices: PackedVector2Array = ribbon["vertices"]
	if vertices.is_empty():
		draw_circle(points[0], widths[0] * 0.5, colour)
		return
	var clear := Color(colour, 0.0)
	var colours := PackedColorArray()
	for i in vertices.size():
		colours.append(colour if i % 4 == 1 or i % 4 == 2 else clear)
	RenderingServer.canvas_item_add_triangle_array(get_canvas_item(), ribbon["indices"], vertices, colours)


## The ribbon through `points` with `widths`: `{vertices, indices}`, at each point the outer left, left, right and outer right vertex.
## A point under [constant BAND_MIN_STEP_PX] from the one before is left out, so far points that fall together give no jagged edge;
## the last point is always kept. Empty when every point falls on the first.
static func ribbon_of(points: PackedVector2Array, widths: PackedFloat32Array) -> Dictionary:
	var kept := PackedInt32Array([0])
	for i in range(1, points.size()):
		if points[i].distance_to(points[kept[kept.size() - 1]]) >= BAND_MIN_STEP_PX:
			kept.append(i)
	var last := points.size() - 1
	if kept[kept.size() - 1] != last:
		if kept.size() > 1:
			kept.resize(kept.size() - 1)
		if points[last] != points[kept[kept.size() - 1]]:
			kept.append(last)
	var vertices := PackedVector2Array()
	var indices := PackedInt32Array()
	if kept.size() < 2:
		return {"vertices": vertices, "indices": indices}
	for k in kept.size():
		var here := points[kept[k]]
		var before := points[kept[maxi(k - 1, 0)]]
		var after := points[kept[mini(k + 1, kept.size() - 1)]]
		var along := (here - before).normalized() + (after - here).normalized()
		if along.is_zero_approx():
			along = after - here if after != here else here - before
		var across := along.normalized().orthogonal()
		var half := widths[kept[k]] * 0.5
		vertices.append_array(PackedVector2Array([
			here + across * (half + BAND_FEATHER_PX), here + across * half, here - across * half, here - across * (half + BAND_FEATHER_PX),
		]))
		if k > 0:
			var a := 4 * (k - 1)
			for strip in 3:
				indices.append_array(PackedInt32Array([a + strip, a + strip + 1, a + strip + 4, a + strip + 1, a + strip + 5, a + strip + 4]))
	return {"vertices": vertices, "indices": indices}


func _draw_marker(item: Dictionary, table: AlignmentTable, cam: Camera3D, station: float, colour: Color, severity: String) -> void:
	_draw_marker_at(item, cam, table.render_at(station), colour, severity)


func _draw_marker_at(item: Dictionary, cam: Camera3D, world: Vector3, colour: Color, severity: String) -> void:
	var pixel: Variant = project(cam, world)
	if pixel == null or not ViewClearance.point_clear(pixel, _covered):
		return
	var at: Vector2 = pixel
	draw_circle(at, MARKER_RADIUS_PX + 1.5, OUTLINE_COLOUR)
	draw_circle(at, MARKER_RADIUS_PX, colour)
	var has_range := item.get("s_from") != null and item.get("s_to") != null
	_drawn.append({
		"id": String(item.get("id", "")), "kind": "marker", "severity": severity, "colour": colour,
		"s_from": float(item["s_from"]) if has_range else NAN, "s_to": float(item["s_to"]) if has_range else NAN,
		"points": PackedVector2Array([at]),
	})


func _draw_hover() -> void:
	var item := _checks.issue(_hovered)
	if item.is_empty():
		return
	var text := ChecksSession.sentence(item)
	var font := get_theme_default_font()
	var font_size := get_theme_default_font_size()
	var text_size := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size)
	var corner := _pointer + Vector2(14.0, 18.0)
	corner.x = clampf(corner.x, 0.0, maxf(size.x - text_size.x - 2.0 * PLATE_PAD_PX, 0.0))
	corner.y = clampf(corner.y, 0.0, maxf(size.y - text_size.y - 2.0 * PLATE_PAD_PX, 0.0))
	var plate := Rect2(corner, text_size + Vector2.ONE * 2.0 * PLATE_PAD_PX)
	if not ViewClearance.rect_clear(plate, _covered):
		return
	draw_rect(plate, PLATE_COLOUR)
	draw_string(font, corner + Vector2(PLATE_PAD_PX, PLATE_PAD_PX + font.get_ascent(font_size)), text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, TEXT_COLOUR)


## The table of `object_id`: the source's, else the session's cache; a table not cached yet is fetched once and drawn when it comes.
func _table_of(object_id: String) -> AlignmentTable:
	if object_id.is_empty():
		return null
	var table: AlignmentTable = _table_source.call(object_id) if _table_source.is_valid() else Session.alignment_table(object_id)
	if table == null and not _fetching.has(object_id) and is_inside_tree():
		_fetching[object_id] = true
		_fetch(object_id)
	return table


func _fetch(object_id: String) -> void:
	var table := await Session.fetch_alignment_table(object_id)
	if is_instance_valid(self) and table != null:
		_fetching.erase(object_id)
		queue_redraw()

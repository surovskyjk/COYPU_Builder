class_name JunctionPicks
extends RefCounted
## What the pointer is over, for the junction tool (T-188, contract item 2): a track and its station, the side of the track the pointer
## is on, and the crossing of two tracks nearest it. It uses the existing track pick, the same in 3D and in plan: each track's baked
## frame table projected to the view ([method PlanAnnotations.project] over [method PlanAnnotations.line_stations]) and the nearest point
## of the projected line ([method PlanAnnotations.station_under]). The projection is kept per camera pose, view size and table, as the
## plan overlay keeps its own.
##
## It computes no track geometry. A position is the frame table's at a station; the side is the sign of the pointer's offset across
## the projected line; a crossing is where two tables' polylines cross in plan, found to pick a station for the backend, which solves
## the diamond or the slip at the real crossing (and refuses with `junction.no_intersection` when there is none).

const PICK_RADIUS_PX := 14.0
const MAX_LINE_POINTS := 2000

var _lines := {}  # track id -> {key, line}


## The track under the view pixel `at` among `tracks` (id -> [AlignmentTable]): `{track, station, side, distance_px, station_start,
## station_end, position}`, or empty when none is within `radius_px`. Of two tracks under the pointer the nearer wins.
func track_under(cam: Camera3D, view_size: Vector2, at: Vector2, tracks: Dictionary, radius_px: float = PICK_RADIUS_PX) -> Dictionary:
	var best := {}
	var best_d := INF
	for track: String in tracks:
		var table: AlignmentTable = tracks[track]
		if table == null or table.row_count() < 2:
			continue
		var line := projected(cam, view_size, track, table)
		var station := PlanAnnotations.station_under(line, at, radius_px)
		if is_nan(station):
			continue
		var here: Variant = PlanAnnotations.project(cam, table.render_at(station))
		if here == null:
			continue
		var d := (here as Vector2).distance_to(at)
		if d >= best_d:
			continue
		best_d = d
		best = {
			"track": track,
			"station": station,
			"side": side_of(cam, table, station, at),
			"distance_px": d,
			"station_start": table.station_start(),
			"station_end": table.station_end(),
			"position": table.position64_at(station),
		}
	return best


## The side of `table`'s track at `station` the view pixel `at` lies on: +1 left, -1 right, seen towards increasing stations. The
## view's y runs down, so a point left of the line's direction has a negative cross product.
static func side_of(cam: Camera3D, table: AlignmentTable, station: float, at: Vector2) -> int:
	var ahead: Variant = PlanAnnotations.project(cam, table.render_at(minf(station + 1.0, table.station_end())))
	var behind: Variant = PlanAnnotations.project(cam, table.render_at(maxf(station - 1.0, table.station_start())))
	var here: Variant = PlanAnnotations.project(cam, table.render_at(station))
	if ahead == null or behind == null or here == null:
		return 1
	return side_on_screen((ahead as Vector2) - (behind as Vector2), at - (here as Vector2))


## The side of `offset` from a line running along `tangent` on the screen: +1 left, -1 right (the screen's y runs down).
static func side_on_screen(tangent: Vector2, offset: Vector2) -> int:
	return 1 if tangent.cross(offset) < 0.0 else -1


## The crossing of two of `tracks` nearest the render-space point `world` in plan, within `radius_m`: `{track, station, second, position,
## distance_m}`, where `track` is `prefer` when it is one of the two, else the first of the two by id. `position` is base-relative in
## float64. Empty when no two tracks cross within the radius. The point is taken to the base point in float64 first (T-233, Part B).
static func crossing_near(world: Vector3, tracks: Dictionary, radius_m: float, prefer: String = "") -> Dictionary:
	var base := Origin.render_to_base(world)
	var ids: Array = tracks.keys()
	ids.sort()
	var near := {}
	for track: String in ids:
		near[track] = _segments_near(tracks[track], Origin.vector_of(base), radius_m)
	var best := {}
	var best_d := radius_m
	var here := Vector2(base[0], base[2])
	for i in ids.size():
		for j in range(i + 1, ids.size()):
			var a_id: String = ids[i]
			var b_id: String = ids[j]
			for a: Array in near[a_id]:
				for b: Array in near[b_id]:
					var hit: Variant = Geometry2D.segment_intersects_segment(a[0], a[1], b[0], b[1])
					if hit == null:
						continue
					var d := here.distance_to(hit as Vector2)
					if d > best_d:
						continue
					best_d = d
					var main_id := a_id
					var main_seg := a
					var second_id := b_id
					if prefer == b_id:
						main_id = b_id
						main_seg = b
						second_id = a_id
					var length := (main_seg[0] as Vector2).distance_to(main_seg[1])
					var t := (main_seg[0] as Vector2).distance_to(hit) / length if length > 0.0 else 0.0
					var station := lerpf(float(main_seg[2]), float(main_seg[3]), t)
					var table: AlignmentTable = tracks[main_id]
					best = {"track": main_id, "station": station, "second": second_id, "position": table.position64_at(station), "distance_m": d}
	return best


## The world point under the view pixel `at` on the horizontal plane at height `y`, or null when the ray misses it.
static func ray_plane_hit(cam: Camera3D, at: Vector2, y: float) -> Variant:
	var origin := cam.project_ray_origin(at)
	var direction := cam.project_ray_normal(at)
	if absf(direction.y) < 1e-9:
		return null
	var t: float = (y - float(origin.y)) / float(direction.y)
	if t <= 0.0 or t > cam.far:
		return null
	return Vector3(float(origin.x) + float(direction.x) * t, y, float(origin.z) + float(direction.z) * t)


## The projected line of `track`: `[station, pixel or null]` rows, recomputed only when the camera, the view or the table changed.
func projected(cam: Camera3D, view_size: Vector2, track: String, table: AlignmentTable) -> Array:
	var key := [cam.global_transform, cam.size, cam.fov, view_size, table, table.row_count()]
	var held: Dictionary = _lines.get(track, {})
	if not held.is_empty() and held["key"] == key:
		return held["line"]
	var line: Array = []
	for station: float in PlanAnnotations.line_stations(table.stations(), MAX_LINE_POINTS):
		line.append([station, PlanAnnotations.project(cam, table.render_at(station))])
	_lines[track] = {"key": key, "line": line}
	return line


func forget() -> void:
	_lines.clear()


## The segments of a table's polyline within `radius_m` of `world` in plan: `[a, b, station_a, station_b]` each, a and b in plan (x, z).
static func _segments_near(table: AlignmentTable, world: Vector3, radius_m: float) -> Array:
	var out: Array = []
	if table == null:
		return out
	var stations := table.stations()
	var positions := table.positions()
	var here := Vector2(world.x, world.z)
	for i in stations.size() - 1:
		var a := Vector2(positions[i].x, positions[i].z)
		var b := Vector2(positions[i + 1].x, positions[i + 1].z)
		var closest := Geometry2D.get_closest_point_to_segment(here, a, b)
		if closest.distance_to(here) <= radius_m:
			out.append([a, b, stations[i], stations[i + 1]])
	return out

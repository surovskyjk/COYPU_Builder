class_name RadialPick
extends RefCounted
## The geometry of the radial menu's pick (T-274): the place on a frame table a view ray points at, and the station and offset of a point
## beside one. Every position is base-relative in float64, the tables' own frame; the results that leave are too.

## A pointer this close to the axis in plan, where the ray meets the track's level, is on the track: the ballast's half width.
const TRACK_HALF_M := 2.4
## A track seen from afar is hit within this many pixels of its axis.
const TRACK_PX := 9.0


## The place of `table` the ray points at, or `{}`: `{station, offset, t, position}`. The ray starts at `from` (base-relative) along the
## unit `direction`; `m_per_px` is `(t: float) -> float`, the metres a pixel covers at the distance `t`.
static func on_track(table: AlignmentTable, from: PackedFloat64Array, direction: Vector3, m_per_px: Callable) -> Dictionary:
	if table == null or table.row_count() < 2:
		return {}
	var found := StructureTool.nearest_on_track(table.stations(), table.positions(), Origin.vector_of(from), direction)
	if is_nan(found.x):
		return {}
	var axis := table.position64_at(found.x)
	var t := _along(from, direction, axis)
	# The pointer on the track's own level says how far beside the axis it is; a ray along the ground has no such point.
	if absf(direction.y) > 0.02:
		var level_t := (axis[1] - from[1]) / float(direction.y)
		if level_t > 0.0:
			var at := Origin.offset64(from, direction, level_t)
			var beside := beside_track(table, at)
			if not beside.is_empty() and absf(float(beside["offset"])) <= TRACK_HALF_M:
				return {"station": beside["station"], "offset": beside["offset"], "t": level_t, "position": at}
	var gap := Origin.vector_of(Origin.diff64(axis, Origin.offset64(from, direction, t))).length()
	if t <= 0.0 or gap > TRACK_PX * float(m_per_px.call(t)):
		return {}
	return {"station": found.x, "offset": 0.0, "t": t, "position": axis}


## The station and the offset (m, positive to the left) in plan of the point `at` beside `table`, or `{}` when it lies past an end:
## `{station, offset}`.
static func beside_track(table: AlignmentTable, at: PackedFloat64Array) -> Dictionary:
	if table == null or table.row_count() < 2:
		return {}
	var positions := table.positions()
	var stations := table.stations()
	var x := float(at[0])
	var z := float(at[2])
	var nearest := 0
	var nearest_sq := INF
	for i in positions.size():
		var dx := positions[i].x - x
		var dz := positions[i].z - z
		var sq := dx * dx + dz * dz
		if sq < nearest_sq:
			nearest_sq = sq
			nearest = i
	var best := {}
	var best_gap := INF
	for i: int in [nearest - 1, nearest]:
		if i < 0 or i + 1 >= positions.size():
			continue
		var a := table.position64_at(stations[i])
		var b := table.position64_at(stations[i + 1])
		var run := Vector2(b[0] - a[0], b[2] - a[2])
		var rel := Vector2(x - a[0], z - a[2])
		var length_sq := run.length_squared()
		if length_sq <= 0.0:
			continue
		var raw := rel.dot(run) / length_sq
		var u := clampf(raw, 0.0, 1.0)
		var gap := rel.distance_to(run * u)
		# Past the table's end there is no station; the corner between two segments has one.
		if i == 0 and raw < 0.0 or i + 2 == positions.size() and raw > 1.0:
			continue
		if gap < best_gap:
			best_gap = gap
			var left := Vector2(run.y, -run.x)
			best = {"station": lerpf(stations[i], stations[i + 1], u), "offset": gap * signf(rel.dot(left)) if gap > 1e-6 else 0.0}
	return best


## Where the ray meets a triangle of the meshes under `node` first, its distance, or INF. The bounds are tried before the triangles.
static func node_hit_t(node: Node3D, from: Vector3, direction: Vector3) -> float:
	var best := INF
	if node == null or not node.is_visible_in_tree():
		return best
	var drawn: Array[Node] = node.find_children("*", "MeshInstance3D", true, false)
	if node is MeshInstance3D:
		drawn.append(node)
	for found: Node in drawn:
		var instance := found as MeshInstance3D
		if instance.mesh == null or not instance.is_visible_in_tree():
			continue
		var placed := TerrainOcclusion.world_local(instance)
		var inverse := placed.affine_inverse()
		var local_from := inverse * from
		var local_direction := (inverse.basis * direction).normalized()
		if instance.mesh.get_aabb().intersects_ray(local_from, local_direction) == null and not instance.mesh.get_aabb().has_point(local_from):
			continue
		var triangles := instance.mesh.generate_triangle_mesh()
		if triangles == null:
			continue
		var hit := triangles.intersect_ray(local_from, local_direction)
		if not hit.is_empty():
			best = minf(best, from.distance_to(placed * (hit["position"] as Vector3)))
	return best


static func _along(from: PackedFloat64Array, direction: Vector3, to: PackedFloat64Array) -> float:
	return (to[0] - from[0]) * direction.x + (to[1] - from[1]) * direction.y + (to[2] - from[2]) * direction.z

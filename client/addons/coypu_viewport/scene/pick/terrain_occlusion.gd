class_name TerrainOcclusion
extends RefCounted
## The terrain's part in a click's pick (T-262, contract 4): where the view ray meets the shown terrain, so that what lies behind it
## is not selected. The terrain's own hit selects nothing; it only hides. A terrain layer that is hidden, or whose opacity is below
## [constant MIN_OPACITY], hides nothing, since what lies under it shows through.
##
## The ray meets the terrain as the tiles draw it: each shown [TerrainTile]'s 129 x 129 heights, two triangles per cell split as
## [HeightfieldMesh] splits them, tile-local and placed by [Origin]. The ray is taken into each tile's own frame and walked cell by cell
## (a grid traversal), nearest cell first, so the first triangle it meets in a tile is that tile's nearest hit. Only the stretch of the
## ray up to `max_t` is walked: a pick asks only whether the terrain lies before its nearest hit. A cell whose corner heights the ray
## passes wholly above or below is skipped without a triangle test, and a cell with a missing height (NaN) has no triangles, as in the
## mesh.

## The opacity from which the terrain hides what lies under it.
const MIN_OPACITY := 0.5
## A hit this far behind the terrain's still counts: a surface that lies on the ground, where the daylight meets it, stays pickable.
const BEHIND_SLACK_M := 0.3

var _tiles := Callable()


## `tiles` is `() -> Array`: the terrain tiles to test, [TerrainField]'s attached ones in the application.
func _init(tiles: Callable = Callable()) -> void:
	_tiles = tiles


## The occlusion of the terrain field `field`: its attached tiles.
static func of_field(field: TerrainField) -> TerrainOcclusion:
	return TerrainOcclusion.new(func() -> Array:
		var out: Array = []
		if field == null or not is_instance_valid(field):
			return out
		for key: Vector3i in field.attached_keys():
			out.append(field.tile_at(key))
		return out)


## Whether the terrain hides anything now: its layer shown at [constant MIN_OPACITY] or more.
static func hides() -> bool:
	return Session.layers().is_visible(TerrainField.LAYER_ID) and Session.layers().opacity(TerrainField.LAYER_ID) >= MIN_OPACITY


## Whether a hit at `t` along the ray lies behind the terrain's hit at `terrain_t` (by more than [constant BEHIND_SLACK_M]).
static func behind(t: float, terrain_t: float) -> bool:
	return t > terrain_t + BEHIND_SLACK_M


## The distance along the ray from `from` along `direction` (render space) to the first shown terrain it meets within `max_t`, or INF:
## none, or a terrain that hides nothing ([method hides]).
func hit_t(from: Vector3, direction: Vector3, max_t: float = INF) -> float:
	if not hides() or not _tiles.is_valid():
		return INF
	var best := INF
	for tile: Variant in _tiles.call():
		var shown := tile as TerrainTile
		if shown == null or not is_instance_valid(shown) or not shown.is_visible_in_tree():
			continue
		best = minf(best, tile_hit_t(shown, from, direction, minf(max_t, best)))
	return best


## The distance along the ray to the first triangle of `tile` it meets within `max_t`, or INF.
static func tile_hit_t(tile: TerrainTile, from: Vector3, direction: Vector3, max_t: float = INF) -> float:
	if tile.heights.size() != HeightfieldMesh.SAMPLES or tile.edge_m <= 0.0 or direction.is_zero_approx():
		return INF
	var inverse := tile.global_transform.affine_inverse()
	var o := inverse * from
	var d := inverse.basis * direction
	var step := tile.edge_m / HeightfieldMesh.CELLS
	# The ray in cell units: u along the columns (x), w along the rows (-z).
	var u0 := o.x / step
	var w0 := -o.z / step
	var du := d.x / step
	var dw := -d.z / step
	var span := _clip(u0, du, 0.0, max_t)
	span = _clip_span(span, w0, dw)
	if span.is_empty():
		return INF
	var t := span[0]
	var t_end := span[1]
	var n := float(HeightfieldMesh.CELLS)
	var c := clampi(int(floor(u0 + du * t)), 0, HeightfieldMesh.CELLS - 1)
	var r := clampi(int(floor(w0 + dw * t)), 0, HeightfieldMesh.CELLS - 1)
	var step_c := 1 if du > 0.0 else -1
	var step_r := 1 if dw > 0.0 else -1
	var next_c := INF if is_zero_approx(du) else ((float(c + (1 if du > 0.0 else 0)) - u0) / du)
	var next_r := INF if is_zero_approx(dw) else ((float(r + (1 if dw > 0.0 else 0)) - w0) / dw)
	var delta_c := INF if is_zero_approx(du) else absf(1.0 / du)
	var delta_r := INF if is_zero_approx(dw) else absf(1.0 / dw)
	while t <= t_end:
		var leave := minf(minf(next_c, next_r), t_end)
		var hit := _cell_hit(tile.heights, r, c, step, o, d, t, leave)
		if hit < INF:
			return hit
		if leave >= t_end:
			break
		if next_c < next_r:
			c += step_c
			t = next_c
			next_c += delta_c
		else:
			r += step_r
			t = next_r
			next_r += delta_r
		if c < 0 or r < 0 or c >= int(n) or r >= int(n):
			break
	return INF


## `[t0, t1]` of the ray with `t` in `[low, high]` where `p0 + dp t` lies within [0, CELLS]; empty when it never does.
static func _clip(p0: float, dp: float, low: float, high: float) -> PackedFloat64Array:
	var n := float(HeightfieldMesh.CELLS)
	if is_zero_approx(dp):
		if p0 < 0.0 or p0 > n:
			return PackedFloat64Array()
		return PackedFloat64Array([low, high])
	var a := (0.0 - p0) / dp
	var b := (n - p0) / dp
	var t0 := maxf(low, minf(a, b))
	var t1 := minf(high, maxf(a, b))
	return PackedFloat64Array() if t0 > t1 else PackedFloat64Array([t0, t1])


static func _clip_span(span: PackedFloat64Array, p0: float, dp: float) -> PackedFloat64Array:
	if span.is_empty():
		return span
	return _clip(p0, dp, span[0], span[1])


## The ray's first hit on the two triangles of cell `(r, c)` between `t0` and `t1`, or INF. The ray is in the tile's frame.
static func _cell_hit(heights: PackedFloat32Array, r: int, c: int, step: float, o: Vector3, d: Vector3, t0: float, t1: float) -> float:
	var i00 := r * HeightfieldMesh.SIDE + c
	var h00 := heights[i00]
	var h01 := heights[i00 + 1]
	var h10 := heights[i00 + HeightfieldMesh.SIDE]
	var h11 := heights[i00 + HeightfieldMesh.SIDE + 1]
	if is_nan(h00) or is_nan(h01) or is_nan(h10) or is_nan(h11):
		return INF
	var y0 := o.y + d.y * t0
	var y1 := o.y + d.y * t1
	if minf(y0, y1) > maxf(maxf(h00, h01), maxf(h10, h11)) or maxf(y0, y1) < minf(minf(h00, h01), minf(h10, h11)):
		return INF
	var x0 := float(c) * step
	var x1 := float(c + 1) * step
	var z0 := -float(r) * step
	var z1 := -float(r + 1) * step
	var p00 := Vector3(x0, h00, z0)
	var p01 := Vector3(x1, h01, z0)
	var p10 := Vector3(x0, h10, z1)
	var p11 := Vector3(x1, h11, z1)
	var best := INF
	for triangle: Array in [[p00, p11, p01], [p00, p10, p11]]:
		var at: Variant = Geometry3D.ray_intersects_triangle(o, d, triangle[0], triangle[1], triangle[2])
		if at == null:
			continue
		var along := (at as Vector3 - o).dot(d) / d.length_squared()
		if along >= 0.0 and along < best:
			best = along
	return best

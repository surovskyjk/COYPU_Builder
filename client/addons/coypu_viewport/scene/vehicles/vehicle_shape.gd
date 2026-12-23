class_name VehicleShape
extends RefCounted
## Collects the triangles of one vehicle mesh in six material slots and makes one [ArrayMesh] of them (T-276). The slots are the
## materials of [VehicleMaterials], shared by every car; the colour of a face is its vertex colour. A triangle is turned by its own
## normals, so a caller never has to think of the winding, and a triangle without area is dropped.

enum { PAINT, MATTE, GLASS, STEEL, HEAD, TAIL }

const SLOTS := 6
## Twice the area, squared, below which a triangle is dropped (1e-10 m4 is an area of 5 mm2).
const _NO_AREA := 1e-10

var _vertices: Array[PackedVector3Array] = []
var _normals: Array[PackedVector3Array] = []
var _colors: Array[PackedColorArray] = []


func _init() -> void:
	for i in SLOTS:
		_vertices.append(PackedVector3Array())
		_normals.append(PackedVector3Array())
		_colors.append(PackedColorArray())


func triangle_count() -> int:
	var count := 0
	for slot in SLOTS:
		count += int(_vertices[slot].size() / 3.0)
	return count


func is_empty() -> bool:
	return triangle_count() == 0


## One triangle with a normal per corner. Godot draws the clockwise side, so the corners are swapped when the normals look the other way.
func triangle(slot: int, a: Vector3, b: Vector3, c: Vector3, na: Vector3, nb: Vector3, nc: Vector3, color: Color) -> void:
	var face := (c - a).cross(b - a)
	if face.length_squared() < _NO_AREA:
		return
	var vertices := _vertices[slot]
	var normals := _normals[slot]
	var colors := _colors[slot]
	if face.dot(na + nb + nc) < 0.0:
		vertices.append(a)
		vertices.append(c)
		vertices.append(b)
		normals.append(na)
		normals.append(nc)
		normals.append(nb)
	else:
		vertices.append(a)
		vertices.append(b)
		vertices.append(c)
		normals.append(na)
		normals.append(nb)
		normals.append(nc)
	for i in 3:
		colors.append(color)


## A triangle of a window: its colour runs from `low_color` at the height `low` to `high_color` at `high`, as the sky stands in a pane.
func glass(a: Vector3, b: Vector3, c: Vector3, na: Vector3, nb: Vector3, nc: Vector3, low: float, high: float, low_color: Color, high_color: Color) -> void:
	var colors := _colors[GLASS]
	var before := colors.size()
	triangle(GLASS, a, b, c, na, nb, nc, low_color)
	for i in range(before, colors.size()):
		colors[i] = low_color.lerp(high_color, clampf((_vertices[GLASS][i].y - low) / maxf(high - low, 0.01), 0.0, 1.0))


## A flat four-sided face, its corners in order round it, looking to the side of `out`.
func quad(slot: int, a: Vector3, b: Vector3, c: Vector3, d: Vector3, out: Vector3, color: Color) -> void:
	var normal := (c - a).cross(b - d)
	if normal.length_squared() < 1e-14:
		return
	normal = normal.normalized()
	if normal.dot(out) < 0.0:
		normal = -normal
	quad_smooth(slot, a, b, c, d, normal, normal, normal, normal, color)


func quad_smooth(slot: int, a: Vector3, b: Vector3, c: Vector3, d: Vector3, na: Vector3, nb: Vector3, nc: Vector3, nd: Vector3, color: Color) -> void:
	triangle(slot, a, b, c, na, nb, nc, color)
	triangle(slot, a, c, d, na, nc, nd, color)


## A box, optionally narrowed at its top by `inset` on each side (a fairing), without a bottom face when `open` is set.
func box(slot: int, centre: Vector3, size: Vector3, color: Color, inset := Vector2.ZERO, open := false) -> void:
	var h := size * 0.5
	var low: Array[Vector3] = []
	var high: Array[Vector3] = []
	for corner: Vector2 in [Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1), Vector2(-1, 1)]:
		low.append(centre + Vector3(corner.x * h.x, -h.y, corner.y * h.z))
		high.append(centre + Vector3(corner.x * (h.x - inset.x), h.y, corner.y * (h.z - inset.y)))
	var sides: Array[Vector3] = [Vector3.FORWARD, Vector3.RIGHT, Vector3.BACK, Vector3.LEFT]
	for i in 4:
		var j := (i + 1) % 4
		quad(slot, low[i], low[j], high[j], high[i], sides[i], color)
	quad(slot, high[0], high[1], high[2], high[3], Vector3.UP, color)
	if not open:
		quad(slot, low[0], low[1], low[2], low[3], Vector3.DOWN, color)


## A round bar or cone from `a` to `b`, smooth round its side.
func rod(slot: int, a: Vector3, b: Vector3, radius_a: float, radius_b: float, segments: int, color: Color, cap_a := false, cap_b := false) -> void:
	var axis := (b - a).normalized()
	var x := axis.cross(Vector3.UP if absf(axis.y) < 0.9 else Vector3.RIGHT).normalized()
	var y := axis.cross(x)
	for i in segments:
		var n0 := x * cos(TAU * i / segments) + y * sin(TAU * i / segments)
		var n1 := x * cos(TAU * (i + 1) / segments) + y * sin(TAU * (i + 1) / segments)
		quad_smooth(slot, a + n0 * radius_a, a + n1 * radius_a, b + n1 * radius_b, b + n0 * radius_b, n0, n1, n1, n0, color)
		if cap_a:
			triangle(slot, a, a + n0 * radius_a, a + n1 * radius_a, -axis, -axis, -axis, color)
		if cap_b:
			triangle(slot, b, b + n0 * radius_b, b + n1 * radius_b, axis, axis, axis, color)


## A flat round plate looking along `normal`.
func disc(slot: int, centre: Vector3, normal: Vector3, radius: float, segments: int, color: Color) -> void:
	rod(slot, centre - normal * 0.001, centre, radius, radius, segments, color, false, true)


## A shape turned round the X axis at `centre`: `profile` holds (x, radius) pairs, flat between two of them. `shades` alternates the
## brightness of the segments of the pairs from `shade_from` on, so that a turning wheel is seen to turn.
func lathe_x(slot: int, centre: Vector3, profile: PackedVector2Array, segments: int, color: Color, shade_from := -1) -> void:
	for p in profile.size() - 1:
		var a := profile[p]
		var b := profile[p + 1]
		var along := Vector2(b.x - a.x, b.y - a.y).normalized()
		var normal := Vector2(-along.y, along.x)
		for i in segments:
			var t0 := TAU * i / segments
			var t1 := TAU * (i + 1) / segments
			var d0 := Vector3(0.0, cos(t0), sin(t0))
			var d1 := Vector3(0.0, cos(t1), sin(t1))
			var n0 := Vector3(normal.x, 0, 0) + d0 * normal.y
			var n1 := Vector3(normal.x, 0, 0) + d1 * normal.y
			var tone := color
			if shade_from >= 0 and p >= shade_from and posmod(i, 4) == 0:
				tone = color.lightened(0.25)
			quad_smooth(slot, centre + Vector3(a.x, 0, 0) + d0 * a.y, centre + Vector3(a.x, 0, 0) + d1 * a.y,
				centre + Vector3(b.x, 0, 0) + d1 * b.y, centre + Vector3(b.x, 0, 0) + d0 * b.y, n0, n1, n1, n0, tone)


## The collected triangles as one mesh, a surface per slot in use with its shared material, or null when there is none.
func build() -> ArrayMesh:
	if is_empty():
		return null
	var mesh := ArrayMesh.new()
	for slot in SLOTS:
		if _vertices[slot].is_empty():
			continue
		var arrays: Array = []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = _vertices[slot]
		arrays[Mesh.ARRAY_NORMAL] = _normals[slot]
		arrays[Mesh.ARRAY_COLOR] = _colors[slot]
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		mesh.surface_set_material(mesh.get_surface_count() - 1, VehicleMaterials.of(slot))
	return mesh

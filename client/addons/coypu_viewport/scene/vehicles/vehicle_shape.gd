class_name VehicleShape
extends RefCounted
## Collects the triangles of one vehicle mesh and makes one [ArrayMesh] of them (T-276, T-310). Every triangle has a slot, what it is made
## of. All slots but [constant GLASS] share one surface and one material, `vehicle_surface.gdshader`, which reads the slot from the corner
## (UV2.x); so a mesh costs one draw call, and one more where one looks through a window. The colour of a face is its vertex colour. A triangle
## is turned by its own normals, so a caller never has to think of the winding, and a triangle without area is dropped.
##
## The slots after [constant TAIL]: LIVERY is the body's paint, whose colour the shader takes from the car's livery; INNER the lining, SEAT and
## CEILING_LIGHT what is inside; RUBBER the seals; TREAD a wheel's polished ring; WINDOW an opaque window of the coarser levels; BEACON a lamp
## that always glows; GANGWAY the bellows, whose UV2.y is how far a corner lies from this car's end (0) to the next car's (1); ROOF the ribbed
## sheets over the cantrail.

enum { PAINT, MATTE, GLASS, STEEL, HEAD, TAIL, LIVERY, INNER, CEILING_LIGHT, RUBBER, SEAT, TREAD, WINDOW, BEACON, GANGWAY, ROOF }

const SLOTS := 16
## Twice the area, squared, below which a triangle is dropped (1e-10 m4 is an area of 5 mm2).
const _NO_AREA := 1e-10
## The distance to a joint of a face that has none, in metres.
const NO_JOINT := Vector2(9.0, 9.0)
const _LINING_INSET_M := 0.05

## The arrays of the opaque surface (0) and the glass (1).
var _vertices: Array[PackedVector3Array] = [PackedVector3Array(), PackedVector3Array()]
var _normals: Array[PackedVector3Array] = [PackedVector3Array(), PackedVector3Array()]
var _colors: Array[PackedColorArray] = [PackedColorArray(), PackedColorArray()]
var _uvs: Array[PackedVector2Array] = [PackedVector2Array(), PackedVector2Array()]
var _marks: Array[PackedVector2Array] = [PackedVector2Array(), PackedVector2Array()]
## While set, every wall drawn by [method wall] gets its lining: the same face, looking inwards. A window then shows an inside.
var lined := false
var lining := Color(0.66, 0.66, 0.63)
## The height under which no lining reaches, so that a wall that leans keeps it inside the body.
var lining_foot := -INF


func triangle_count() -> int:
	return int((_vertices[0].size() + _vertices[1].size()) / 3.0)


func is_empty() -> bool:
	return triangle_count() == 0


## One triangle with a normal per corner. Godot draws the clockwise side, so the corners are swapped when the normals look the other way.
## `ua` to `uc` are the corners' UV and `extra` the slot's own number, both read by the shader.
func triangle(slot: int, a: Vector3, b: Vector3, c: Vector3, na: Vector3, nb: Vector3, nc: Vector3, color: Color,
		ua := NO_JOINT, ub := NO_JOINT, uc := NO_JOINT, extra := 0.0) -> void:
	var face := (c - a).cross(b - a)
	if face.length_squared() < _NO_AREA:
		return
	var part := 1 if slot == GLASS else 0
	var vertices := _vertices[part]
	var normals := _normals[part]
	var colors := _colors[part]
	var uvs := _uvs[part]
	var marks := _marks[part]
	vertices.append(a)
	normals.append(na)
	uvs.append(ua)
	if face.dot(na + nb + nc) < 0.0:
		vertices.append(c)
		vertices.append(b)
		normals.append(nc)
		normals.append(nb)
		uvs.append(uc)
		uvs.append(ub)
	else:
		vertices.append(b)
		vertices.append(c)
		normals.append(nb)
		normals.append(nc)
		uvs.append(ub)
		uvs.append(uc)
	var mark := Vector2(slot, extra)
	for i in 3:
		colors.append(color)
		marks.append(mark)


## A triangle of a window: its colour runs from `low_color` at the height `low` to `high_color` at `high`, as the sky stands in a pane.
func glass(a: Vector3, b: Vector3, c: Vector3, na: Vector3, nb: Vector3, nc: Vector3, low: float, high: float, low_color: Color, high_color: Color) -> void:
	var colors := _colors[1]
	var before := colors.size()
	triangle(GLASS, a, b, c, na, nb, nc, low_color)
	for i in range(before, colors.size()):
		colors[i] = low_color.lerp(high_color, clampf((_vertices[1][i].y - low) / maxf(high - low, 0.01), 0.0, 1.0))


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


## A four-sided piece of the car's wall: as [method quad_smooth], with the corners' distances to the nearest joint, and with its lining while
## [member lined] is set.
func wall(slot: int, a: Vector3, b: Vector3, c: Vector3, d: Vector3, na: Vector3, nb: Vector3, nc: Vector3, nd: Vector3, color: Color,
		ua := NO_JOINT, ub := NO_JOINT, uc := NO_JOINT, ud := NO_JOINT) -> void:
	triangle(slot, a, b, c, na, nb, nc, color, ua, ub, uc)
	triangle(slot, a, c, d, na, nc, nd, color, ua, uc, ud)
	if lined:
		var i := _LINING_INSET_M
		var inner: Array[Vector3] = [a - na * i, b - nb * i, c - nc * i, d - nd * i]
		for k in 4:
			inner[k].y = maxf(inner[k].y, lining_foot)
		quad_smooth(INNER, inner[0], inner[1], inner[2], inner[3], -na, -nb, -nc, -nd, lining)


## A plate whose corners carry a place on it, (0, 0) at `a`, (1, 0) at `b` and (1, 1) at `c`, times the share `from` to `to` of its length.
func plate(slot: int, corners: Array[Vector3], normals: Array[Vector3], color: Color, from := 0.0, to := 1.0, extra := 0.0) -> void:
	var uv: Array[Vector2] = [Vector2(from, 0), Vector2(to, 0), Vector2(to, 1), Vector2(from, 1)]
	triangle(slot, corners[0], corners[1], corners[2], normals[0], normals[1], normals[2], color, uv[0], uv[1], uv[2], extra)
	triangle(slot, corners[0], corners[2], corners[3], normals[0], normals[2], normals[3], color, uv[0], uv[2], uv[3], extra)


## A face of the bellows between two cars. The corners' z is how far along the gap they lie, 0 to 1: it is kept as the corner's own number, and
## the corner itself is laid in the end's plane, from where the shader spreads it.
func fold(a: Vector3, b: Vector3, c: Vector3, normal: Vector3, color: Color) -> void:
	var face := (c - a).cross(b - a)
	var order := PackedVector3Array([a, c, b]) if face.dot(normal) < 0.0 else PackedVector3Array([a, b, c])
	for p in order:
		_vertices[0].append(Vector3(p.x, p.y, 0.0))
		_normals[0].append(normal)
		_colors[0].append(color)
		_uvs[0].append(NO_JOINT)
		_marks[0].append(Vector2(GANGWAY, p.z))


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


## A box with rounded edges, `size` large in the axes of `at` (T-327): 44 triangles, whose normals make the bevels look round.
func cushion(slot: int, at: Transform3D, size: Vector3, bevel: float, color: Color) -> void:
	var h := size * 0.5
	var r := minf(bevel, minf(h.x, minf(h.y, h.z)) * 0.98)
	var inner := h - Vector3.ONE * r
	var turn := at.basis
	var axes: Array[Vector3] = [Vector3.RIGHT, Vector3.UP, Vector3.BACK]
	for a in 3:
		var b := (a + 1) % 3
		var c := (a + 2) % 3
		for side: float in [-1.0, 1.0]:
			var out := axes[a] * side
			var face: Array[Vector3] = []
			for corner: Vector2 in [Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1), Vector2(-1, 1)]:
				face.append(at * (out * h[a] + axes[b] * inner[b] * corner.x + axes[c] * inner[c] * corner.y))
			var n := turn * out
			quad_smooth(slot, face[0], face[1], face[2], face[3], n, n, n, n, color)
			for other: float in [-1.0, 1.0]:
				var beside := axes[b] * other
				var corner := out * inner[a] + beside * inner[b]
				var along := axes[c] * inner[c]
				var nb := turn * beside
				quad_smooth(slot, at * (corner + out * r - along), at * (corner + out * r + along), at * (corner + beside * r + along), at * (corner + beside * r - along), n, n, nb, nb, color)
	for i in 8:
		var s := Vector3(1.0 if i & 1 else -1.0, 1.0 if i & 2 else -1.0, 1.0 if i & 4 else -1.0)
		var corner := inner * s
		triangle(slot, at * (corner + Vector3(r * s.x, 0, 0)), at * (corner + Vector3(0, r * s.y, 0)), at * (corner + Vector3(0, 0, r * s.z)),
			turn * Vector3(s.x, 0, 0), turn * Vector3(0, s.y, 0), turn * Vector3(0, 0, s.z), color)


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


## The collected triangles as one mesh, the opaque surface first and the glass after it, or null when there is none.
func build() -> ArrayMesh:
	if is_empty():
		return null
	var mesh := ArrayMesh.new()
	for part in 2:
		if _vertices[part].is_empty():
			continue
		var arrays: Array = []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = _vertices[part]
		arrays[Mesh.ARRAY_NORMAL] = _normals[part]
		arrays[Mesh.ARRAY_COLOR] = _colors[part]
		arrays[Mesh.ARRAY_TEX_UV] = _uvs[part]
		arrays[Mesh.ARRAY_TEX_UV2] = _marks[part]
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		mesh.surface_set_material(mesh.get_surface_count() - 1, VehicleMaterials.of(GLASS if part == 1 else PAINT))
	return mesh

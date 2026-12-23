class_name MeshParts
extends RefCounted
## Collects flat-shaded triangles for the small meshes of a track's sleepers and fastenings (T-279): quads, boxes, prisms and tubes of a
## few sides, each vertex with its face's normal and a colour. Every solid is given a point inside it, and a face is wound to look away
## from that point, so no caller thinks about winding.

var _vertices := PackedVector3Array()
var _normals := PackedVector3Array()
var _colours := PackedColorArray()


func triangle_count() -> int:
	return _vertices.size() / 3


func triangle(a: Vector3, b: Vector3, c: Vector3, inside: Vector3, colour: Color) -> void:
	var normal := (b - a).cross(c - a)
	if normal.length_squared() < 1e-18:
		return
	normal = normal.normalized()
	if normal.dot((a + b + c) / 3.0 - inside) < 0.0:
		normal = -normal
		var kept := b
		b = c
		c = kept
	# Godot's front face is the clockwise one, so the vertices go in the other way round from the outward normal's.
	for corner: Vector3 in [a, c, b]:
		_vertices.append(corner)
		_normals.append(normal)
		_colours.append(colour)


func quad(a: Vector3, b: Vector3, c: Vector3, d: Vector3, inside: Vector3, colour: Color) -> void:
	triangle(a, b, c, inside, colour)
	triangle(a, c, d, inside, colour)


## A box from `low` to `high` whose top is drawn in by `taper` (x and z, at each side). It has no underside unless `bottom` is set: what
## lies on the ground or on a sleeper never shows it.
func box(low: Vector3, high: Vector3, colour: Color, taper := Vector2.ZERO, bottom := false) -> void:
	var middle := (low + high) / 2.0
	var base: Array[Vector3] = [Vector3(low.x, low.y, low.z), Vector3(high.x, low.y, low.z),
			Vector3(high.x, low.y, high.z), Vector3(low.x, low.y, high.z)]
	var top: Array[Vector3] = [Vector3(low.x + taper.x, high.y, low.z + taper.y), Vector3(high.x - taper.x, high.y, low.z + taper.y),
			Vector3(high.x - taper.x, high.y, high.z - taper.y), Vector3(low.x + taper.x, high.y, high.z - taper.y)]
	quad(top[0], top[1], top[2], top[3], middle, colour)
	if bottom:
		quad(base[0], base[1], base[2], base[3], middle, colour)
	for i in 4:
		var j := (i + 1) % 4
		quad(base[i], base[j], top[j], top[i], middle, colour)


## An upright prism of `sides` sides on `foot`, `radius` wide and `height` high: a bolt's head, a nut, a washer.
func prism(foot: Vector3, radius: float, height: float, sides: int, colour: Color) -> void:
	var middle := foot + Vector3.UP * height * 0.5
	var crown := foot + Vector3.UP * height
	for i in sides:
		var a := TAU * float(i) / float(sides)
		var b := TAU * float(i + 1) / float(sides)
		var p := foot + Vector3(cos(a), 0.0, sin(a)) * radius
		var q := foot + Vector3(cos(b), 0.0, sin(b)) * radius
		quad(p, q, q + Vector3.UP * height, p + Vector3.UP * height, middle, colour)
		if i > 0 and i < sides - 1:
			var first := crown + Vector3(1.0, 0.0, 0.0) * radius
			triangle(first, p + Vector3.UP * height, q + Vector3.UP * height, middle, colour)


## A bar of `sides` sides and radius `radius` bent along `path`: a clamp or a clip.
func bar(path: Array[Vector3], radius: float, sides: int, colour: Color) -> void:
	var rings: Array[PackedVector3Array] = []
	for i in path.size():
		var along := (path[mini(i + 1, path.size() - 1)] - path[maxi(i - 1, 0)]).normalized()
		var across := along.cross(Vector3.UP)
		across = Vector3.RIGHT if across.length_squared() < 1e-6 else across.normalized()
		var up := across.cross(along)
		var ring := PackedVector3Array()
		for k in sides:
			var angle := TAU * (float(k) + 0.5) / float(sides)
			ring.append(path[i] + (across * cos(angle) + up * sin(angle)) * radius)
		rings.append(ring)
	for i in path.size() - 1:
		var middle := (path[i] + path[i + 1]) / 2.0
		for k in sides:
			var n := (k + 1) % sides
			quad(rings[i][k], rings[i][n], rings[i + 1][n], rings[i + 1][k], middle, colour)
	for k in range(1, sides - 1):
		triangle(rings[0][0], rings[0][k], rings[0][k + 1], path[1], colour)
		triangle(rings[-1][0], rings[-1][k], rings[-1][k + 1], path[-2], colour)


func mesh() -> ArrayMesh:
	var out := ArrayMesh.new()
	if _vertices.is_empty():
		return out
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = _vertices
	arrays[Mesh.ARRAY_NORMAL] = _normals
	arrays[Mesh.ARRAY_COLOR] = _colours
	out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return out

class_name XrTableGround
extends RefCounted
## The heights of the drawn ground and earthworks, read on a worker thread for the closed sides of the model (T-340). A display of what is
## already drawn: nothing of it goes back to the backend.
##
## The terrain is read from the shown tiles' own heights, along the same triangles the tile is drawn with. The earthworks are read from
## their meshes' triangles, sorted once per mesh into cells of [constant CELL_M]. The higher of the two is the ground; the track's bed, a mesh
## as well, is told apart, for its cut side is of stone.

const CELL_M := 4.0
## A triangle over more cells than this is kept once, for every place, under [constant LARGE].
const CELLS_MOST := 64
const LARGE := Vector2i(1 << 30, 1 << 30)

var _tiles: Array[Dictionary] = []  # {x, y, z (float64, the south-west corner), edge, heights}
var _meshes: Array[Dictionary] = []  # {x, y, z, id, bed, faces: [[vertices, indices], ...]}
var _cells := {}  # mesh id -> {cell -> PackedVector3Array of triangles}


func add_tile(anchor: PackedFloat64Array, edge_m: float, heights: PackedFloat32Array) -> void:
	_tiles.append({"x": anchor[0], "y": anchor[1], "z": anchor[2], "edge": edge_m, "heights": heights})


func add_mesh(anchor: PackedFloat64Array, id: int, faces: Array, bed: bool = false) -> void:
	_meshes.append({"x": anchor[0], "y": anchor[1], "z": anchor[2], "id": id, "faces": faces, "bed": bed})


## The cells of the meshes sorted before, so that a mesh is sorted once.
func use_cells(cells: Dictionary) -> void:
	for mesh in _meshes:
		if cells.has(mesh["id"]):
			_cells[mesh["id"]] = cells[mesh["id"]]


func cells() -> Dictionary:
	return _cells


## The heights of the ground (x) and of the track's bed (y) at the base-relative plan point (`x`, `z`), each NAN where there is none.
func heights_at(x: float, z: float) -> Vector2:
	var best := NAN
	var bed := NAN
	for tile in _tiles:
		var edge: float = tile["edge"]
		var u: float = x - tile["x"]
		var v: float = tile["z"] - z
		if u < 0.0 or v < 0.0 or u > edge or v > edge:
			continue
		var height := tile_height(tile["heights"], u / edge, v / edge) + float(tile["y"])
		if is_nan(best) or height > best:
			best = height
	for mesh in _meshes:
		var height := _mesh_height(mesh, x - float(mesh["x"]), z - float(mesh["z"])) + float(mesh["y"])
		if mesh["bed"]:
			bed = height if is_nan(bed) or height > bed else bed
		elif is_nan(best) or height > best:
			best = height
	return Vector2(best, bed)


## The height of a tile's drawn surface at (`u`, `v`), 0 to 1 to the east and to the north.
static func tile_height(heights: PackedFloat32Array, u: float, v: float) -> float:
	var n := roundi(sqrt(heights.size()))
	if n < 2:
		return NAN
	var x := u * (n - 1)
	var y := v * (n - 1)
	var c := clampi(floori(x), 0, n - 2)
	var r := clampi(floori(y), 0, n - 2)
	var fx := x - c
	var fy := y - r
	var a := heights[r * n + c]
	var b := heights[r * n + c + 1]
	var d := heights[(r + 1) * n + c]
	var e := heights[(r + 1) * n + c + 1]
	return a + (b - a) * fx + (e - b) * fy if fx > fy else a + (e - d) * fx + (d - a) * fy


func _mesh_height(mesh: Dictionary, x: float, z: float) -> float:
	var id: int = mesh["id"]
	if not _cells.has(id):
		_cells[id] = sorted_faces(mesh["faces"])
	var best := NAN
	for key: Vector2i in [Vector2i(floori(x / CELL_M), floori(z / CELL_M)), LARGE]:
		var there: PackedVector3Array = (_cells[id] as Dictionary).get(key, PackedVector3Array())
		for index in range(0, there.size(), 3):
			var height := height_in(there[index], there[index + 1], there[index + 2], x, z)
			if is_nan(best) or height > best:
				best = height
	return best


## The height of a triangle over (`x`, `z`), or NAN beside it.
static func height_in(a: Vector3, b: Vector3, c: Vector3, x: float, z: float) -> float:
	var det := (b.z - c.z) * (a.x - c.x) + (c.x - b.x) * (a.z - c.z)
	if absf(det) < 1.0e-9:
		return NAN
	var u := ((b.z - c.z) * (x - c.x) + (c.x - b.x) * (z - c.z)) / det
	var v := ((c.z - a.z) * (x - c.x) + (a.x - c.x) * (z - c.z)) / det
	if u < -1.0e-6 or v < -1.0e-6 or u + v > 1.0 + 1.0e-6:
		return NAN
	return u * a.y + v * b.y + (1.0 - u - v) * c.y


static func sorted_faces(faces: Array) -> Dictionary:
	var out := {}
	for one: Array in faces:
		var vertices: PackedVector3Array = one[0]
		var indices: PackedInt32Array = one[1]
		var count := indices.size() if not indices.is_empty() else vertices.size()
		for index in range(0, count - 2, 3):
			var a := vertices[indices[index]] if not indices.is_empty() else vertices[index]
			var b := vertices[indices[index + 1]] if not indices.is_empty() else vertices[index + 1]
			var c := vertices[indices[index + 2]] if not indices.is_empty() else vertices[index + 2]
			var low := Vector2(minf(a.x, minf(b.x, c.x)), minf(a.z, minf(b.z, c.z)))
			var high := Vector2(maxf(a.x, maxf(b.x, c.x)), maxf(a.z, maxf(b.z, c.z)))
			var from := Vector2i((low / CELL_M).floor())
			var over := Vector2i((high / CELL_M).floor()) - from + Vector2i.ONE
			if over.x * over.y > CELLS_MOST:
				_keep(out, LARGE, a, b, c)
				continue
			for cx in over.x:
				for cz in over.y:
					_keep(out, from + Vector2i(cx, cz), a, b, c)
	return out


static func _keep(cells_of: Dictionary, key: Vector2i, a: Vector3, b: Vector3, c: Vector3) -> void:
	var kept: PackedVector3Array = cells_of.get(key, PackedVector3Array())
	kept.append_array([a, b, c])
	cells_of[key] = kept

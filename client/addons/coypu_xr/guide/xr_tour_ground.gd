class_name XrTourGround
extends MeshInstance3D
## The ground the tour lays in a project that has none (T-326, contract 5): gentle waves round the user, level and just below the ballast
## beside the track. It is drawn only while the tour runs, and is never part of the project. What is pointed at is the same surface in
## [XrLevelGround], so it needs no collision of its own.

## A square of this many cells of the level ground's grid, laid anew once the user is this far from its middle.
const CELLS := 32
const FOLLOW_M := 160.0
const COLOUR := Color(0.36, 0.43, 0.27)

var _level: XrLevelGround
var _middle := Vector2i.ZERO


func _init() -> void:
	name = "TourGround"
	cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var material := StandardMaterial3D.new()
	material.albedo_color = COLOUR
	material.roughness = 1.0
	material.metallic_specular = 0.1
	material_override = material


## Lays the surface `level` round `at` (float64, base-relative).
func lay(level: XrLevelGround, at: PackedFloat64Array) -> void:
	_level = level
	_middle = _cell_of(at)
	var corner := _middle - Vector2i.ONE * (CELLS / 2)
	var side := CELLS + 1
	var base := level.corner(_middle)
	var heights := PackedFloat64Array()
	for row in side:
		for column in side:
			heights.append(level.corner(corner + Vector2i(column, row)))
	var points := PackedVector3Array()
	var normals := PackedVector3Array()
	var faces := PackedInt32Array()
	for row in side:
		for column in side:
			var index := points.size()
			points.append(Vector3((column - CELLS / 2) * XrLevelGround.CELL_M, heights[index] - base, (row - CELLS / 2) * XrLevelGround.CELL_M))
			var west := heights[index - 1] if column > 0 else heights[index]
			var east := heights[index + 1] if column < CELLS else heights[index]
			var north := heights[index - side] if row > 0 else heights[index]
			var south := heights[index + side] if row < CELLS else heights[index]
			normals.append(Vector3(west - east, 2.0 * XrLevelGround.CELL_M, north - south).normalized())
			if row < CELLS and column < CELLS:
				# The two triangles of XrLevelGround.height_at, clockwise from above.
				faces.append_array([index, index + 1, index + side + 1, index, index + side + 1, index + side])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = points
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_INDEX] = faces
	var made := ArrayMesh.new()
	made.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	mesh = made
	Origin.place(self, PackedFloat64Array([_middle.x * XrLevelGround.CELL_M, base, _middle.y * XrLevelGround.CELL_M]))


## Lays it anew when `at` has come far from its middle.
func follow(at: PackedFloat64Array) -> void:
	var here := _cell_of(at)
	if maxi(absi(here.x - _middle.x), absi(here.y - _middle.y)) * XrLevelGround.CELL_M > FOLLOW_M:
		lay(_level, at)


static func _cell_of(at: PackedFloat64Array) -> Vector2i:
	return Vector2i(roundi(at[0] / XrLevelGround.CELL_M), roundi(at[2] / XrLevelGround.CELL_M))

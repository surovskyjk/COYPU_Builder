class_name BuildingFacade
extends RefCounted
## The buildings of the presentation and VR looks (T-318): the backend's shell of each building (walls, eaves, roofs and parapets, the
## `shell` surface of `context.mesh`) drawn with one material, whose shader makes the windows, the doors and the coverings from the place
## on the wall. The LOD1 walls and roofs stay the building that is picked, measured and exported, and that the engineering look draws.
##
## A building's colours, bays and coverings come from [method seed_of], a hash of its id, so they stay when other buildings come or go, and
## on every start.

const SURFACE := "shell"
const KEY := "building_shell"
const SHADER := preload("res://addons/coypu_viewport/scene/context/building_facade.gdshader")
## The height of a storey the rows of windows are counted with (the shader's STOREY), and the share of one that already makes a row.
const STOREY_M := 3.0
const ROW_SHARE := 0.35

static var _material: ShaderMaterial


static func material() -> ShaderMaterial:
	if _material == null:
		_material = ShaderMaterial.new()
		_material.shader = SHADER
		_material.set_shader_parameter("select_colour", ContextMaterials.SELECT_COLOUR)
	return _material


## The building's own number in [0, 1), a multiple of 1/65536, from its id alone.
static func seed_of(id: String) -> float:
	return float(id.hash() & 0xffff) / 65536.0


## The rows of windows on a wall `eaves_m` high: the shader's `rows`, for the tests, as the shader's result is not read back.
static func rows_of(eaves_m: float) -> int:
	return maxi(1, floori(eaves_m / STOREY_M + ROW_SHARE))


## The arrays of the shell's mesh from a checked surface, its `facade` numbers and the building summaries: UV2 holds the building's index
## and its own number, CUSTOM0 the facade numbers. Empty when the numbers do not fit the vertices.
static func arrays_of(surface: Dictionary, objects: Array) -> Array:
	var positions: PackedVector3Array = surface["positions"]
	var facade: PackedFloat32Array = surface.get("facade", PackedFloat32Array())
	if facade.size() != 4 * positions.size():
		return []
	var seeds := PackedFloat32Array()
	for summary: Dictionary in objects:
		seeds.append(seed_of(String(summary.get("id", ""))))
	var object_of: PackedFloat32Array = surface["object_of_vertex"]
	var own := PackedVector2Array()
	own.resize(object_of.size())
	for vertex: int in object_of.size():
		var object := int(object_of[vertex])
		own[vertex] = Vector2(object_of[vertex], seeds[object] if object >= 0 and object < seeds.size() else 0.0)
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = positions
	arrays[Mesh.ARRAY_NORMAL] = surface["normals"]
	arrays[Mesh.ARRAY_TEX_UV2] = own
	arrays[Mesh.ARRAY_CUSTOM0] = facade
	arrays[Mesh.ARRAY_INDEX] = surface["indices"]
	return arrays


## The format flags [method ArrayMesh.add_surface_from_arrays] needs for the facade numbers: four full floats a vertex.
static func format() -> int:
	return Mesh.ARRAY_CUSTOM_RGBA_FLOAT << Mesh.ARRAY_FORMAT_CUSTOM0_SHIFT

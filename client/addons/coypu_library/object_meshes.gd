class_name ObjectMeshes
extends RefCounted
## The item meshes the library draws (T-193, contract item 4): `object.mesh` is fetched once per mesh key, and every ghost, layer and
## thumbnail that shows the key shares the one [ArrayMesh]. A second request for a key whose fetch is in flight waits for it instead of
## sending another. The mesh is the backend's, in its item's frame (x forward, y left, z up), wound clockwise from outside as Godot
## draws a front face; the instance transforms map that frame to Godot axes, so nothing here moves a vertex.
##
## A triangle's material names a colour from [method colour_of], or the RGBA the reply's `colors` gives it (an imported model's
## materials, T-192); one surface per material the mesh uses.
##
## T-264: a mesh with a sign material keeps its board's box ([method board_box]) as the meta [constant BOARD_META], in the item's frame,
## so [ObjectLayer] can write a post's text on the board's faces.

## A fetch of `key` ended; `mesh` is null when the backend refused it.
signal fetched(key: String, mesh: ArrayMesh)

const DEFAULT_COLOUR := Color(0.62, 0.63, 0.66)
const COLOURS := {
	"steel": Color(0.55, 0.58, 0.62),
	"concrete": Color(0.72, 0.71, 0.68),
	"wood": Color(0.52, 0.37, 0.22),
	"bark": Color(0.4, 0.28, 0.18),
	"foliage": Color(0.27, 0.48, 0.22),
	"insulator": Color(0.42, 0.24, 0.16),
	"mesh": Color(0.6, 0.64, 0.6),
	"signal_head": Color(0.12, 0.12, 0.13),
	# T-261: the sign materials a post's or a board's item names
	"sign_white": Color(0.92, 0.92, 0.9),
	"sign_yellow": Color(0.95, 0.78, 0.1),
	"sign_red": Color(0.78, 0.12, 0.1),
	"sign_black": Color(0.06, 0.06, 0.06),
}

## The meta of a built mesh that holds its board's [AABB] in the item's frame (T-264).
const BOARD_META := &"board"
const SIGN_PREFIX := "sign_"
## The sign material a board's text is never written on: a post's cap.
const CAP_MATERIAL := "sign_black"

var _request: Callable
var _meshes := {}  # key -> ArrayMesh
var _pending := {}  # key -> true while its fetch is in flight
var _fetches := 0
var _materials := {}  # material name -> StandardMaterial3D, shared by every mesh


func _init(request: Callable = Callable()) -> void:
	_request = request


func set_request(request: Callable) -> void:
	_request = request


## How many `object.mesh` requests were sent: one per key, however many callers asked.
func fetch_count() -> int:
	return _fetches


func has_mesh(key: String) -> bool:
	return _meshes.has(key)


## The mesh of `key` when it is in; null otherwise (no fetch is started).
func cached(key: String) -> ArrayMesh:
	return _meshes.get(key)


## Coroutine. The mesh of `key`: the cached one, the one a fetch in flight brings, or a new fetch. Null when the backend refuses.
func mesh(key: String) -> ArrayMesh:
	if _meshes.has(key):
		return _meshes[key]
	if _pending.has(key):
		while true:
			var got: Array = await fetched
			if String(got[0]) == key:
				return got[1]
	_pending[key] = true
	_fetches += 1
	var envelope: IpcEnvelope = await _request.call("object.mesh", {"key": key})
	_pending.erase(key)
	var built: ArrayMesh = null
	if envelope != null and envelope.type == "res":
		built = build(envelope)
		_meshes[key] = built
	fetched.emit(key, built)
	return built


## The [ArrayMesh] of an `object.mesh` reply: its positions, normals and indices as the backend sent them, one surface per material.
func build(envelope: IpcEnvelope) -> ArrayMesh:
	var positions: PackedVector3Array = envelope.blobs.get("positions", PackedVector3Array())
	var normals: PackedVector3Array = envelope.blobs.get("normals", PackedVector3Array())
	var indices: PackedInt32Array = envelope.blobs.get("indices", PackedInt32Array())
	var materials: Array = envelope.result.get("materials", [])
	var colours: Dictionary = envelope.result.get("colors", {}) if envelope.result.get("colors") is Dictionary else {}
	var per_triangle := triangle_materials(envelope.blobs.get("material", PackedByteArray()), indices.size() / 3)
	var by_material := {}
	for triangle in indices.size() / 3:
		var material := per_triangle[triangle] if triangle < per_triangle.size() else 0
		if not by_material.has(material):
			by_material[material] = PackedInt32Array()
		var held: PackedInt32Array = by_material[material]
		held.append(indices[3 * triangle])
		held.append(indices[3 * triangle + 1])
		held.append(indices[3 * triangle + 2])
		by_material[material] = held
	var mesh_built := ArrayMesh.new()
	var order := by_material.keys()
	order.sort()
	for material: int in order:
		var arrays := []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = positions
		arrays[Mesh.ARRAY_NORMAL] = normals
		arrays[Mesh.ARRAY_INDEX] = by_material[material]
		mesh_built.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		var material_name := String(materials[material]) if material < materials.size() else ""
		var surface_material := _material(material_name)
		if colours.has(material_name):
			surface_material = _model_material(material_name, colours[material_name])
		mesh_built.surface_set_material(mesh_built.get_surface_count() - 1, surface_material)
	# T-238 A: VR's pointing collision reads the triangles from here (a platform's swept mesh), not back from the graphics card.
	MeshFaces.keep(mesh_built, positions, indices)
	PresentationSurfaces.refresh(mesh_built)  # T-277: the presentation look's patterns
	var board: Variant = board_box(positions, by_material, materials)
	if board != null:
		mesh_built.set_meta(BOARD_META, board)
	return mesh_built


## The box of the mesh's board (T-264): of the triangles of its largest sign material, a post's cap left out unless it is the only one;
## null when the mesh has no sign material. `by_material` holds each material index's triangle indices.
static func board_box(positions: PackedVector3Array, by_material: Dictionary, materials: Array) -> Variant:
	var best: Variant = null
	var best_area := -1.0
	var cap: Variant = null
	for material: int in by_material:
		var material_name := String(materials[material]) if material < materials.size() else ""
		if not material_name.begins_with(SIGN_PREFIX):
			continue
		var held: PackedInt32Array = by_material[material]
		if held.is_empty():
			continue
		var box := AABB(positions[held[0]], Vector3.ZERO)
		for index in held:
			box = box.expand(positions[index])
		if material_name == CAP_MATERIAL:
			cap = box
			continue
		var area := maxf(box.size.x, box.size.y) * box.size.z
		if area > best_area:
			best_area = area
			best = box
	return best if best != null else cap


## Each triangle's material index from the `material` blob (`<u2`, which the envelope hands over as raw bytes).
static func triangle_materials(raw: Variant, count: int) -> PackedInt32Array:
	var out := PackedInt32Array()
	if raw is PackedByteArray:
		var bytes := raw as PackedByteArray
		for i in mini(count, bytes.size() / 2):
			out.append(bytes.decode_u16(2 * i))
	elif raw is PackedInt32Array:
		out = raw as PackedInt32Array
	return out


static func colour_of(material_name: String) -> Color:
	return COLOURS.get(material_name, DEFAULT_COLOUR)


## The 3 x 4 transform [R | t] at row `index` of a `transforms` blob (12 floats a row, row by row) as a [Transform3D]. Godot keeps a
## basis by columns, so column j is (R[0][j], R[1][j], R[2][j]); the numbers are the backend's, unchanged.
static func transform_of(rows: PackedFloat32Array, index: int) -> Transform3D:
	var at := 12 * index
	var basis := Basis(
		Vector3(rows[at], rows[at + 4], rows[at + 8]),
		Vector3(rows[at + 1], rows[at + 5], rows[at + 9]),
		Vector3(rows[at + 2], rows[at + 6], rows[at + 10]),
	)
	return Transform3D(basis, Vector3(rows[at + 3], rows[at + 7], rows[at + 11]))


## The material of an imported model's `material_name` in the colour `rgba` the backend sent, shared by name and colour; see-through
## when its alpha is below 1.
func _model_material(material_name: String, rgba: Variant) -> StandardMaterial3D:
	var values: Array = rgba if rgba is Array else []
	if values.size() != 4:
		return _material(material_name)
	var colour := Color(float(values[0]), float(values[1]), float(values[2]), float(values[3]))
	var key := "%s|%s" % [material_name, colour.to_html()]
	if not _materials.has(key):
		var made := StandardMaterial3D.new()
		made.albedo_color = colour
		made.roughness = 0.85
		if colour.a < 1.0:
			made.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_materials[key] = made
	return _materials[key]


func _material(material_name: String) -> StandardMaterial3D:
	if not _materials.has(material_name):
		var made := StandardMaterial3D.new()
		made.resource_name = PresentationSurfaces.OBJECT_PREFIX + material_name
		made.albedo_color = colour_of(material_name)
		made.roughness = 0.85
		_materials[material_name] = made
	return _materials[material_name]

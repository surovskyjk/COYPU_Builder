class_name ContextTile
extends Node3D
## One context tile (T-155, Part A): a node at the tile's origin, with one `MeshInstance3D` per surface of `context.mesh`, drawn
## with the material of its key (see [ContextMaterials]). Division of labour, as in [TerrainTile]: [method build_job] checks the
## surface arrays on a worker thread; [method set_built] makes the `ArrayMesh`es and the nodes on the main thread.
##
## The tile keeps each surface's arrays and its object summaries, so [method pick] can find the object under a ray without
## reading the renderer. Every triangle of an object lies in its `object_ranges` span of the surface's indices. Each vertex
## carries the index of its object in UV2.x (-1 for a vertex no object owns), so [method set_selected_object] can tint one object.

## The margin the quick reject box of a surface is grown by: a flat wall or roof must not make its box zero-thick.
const AABB_MARGIN_M := 0.5

var kind := ""
var tx := 0
var ty := 0
var revision := -1
var digest := ""
var objects: Array[Dictionary] = []
var _surfaces: Array[Dictionary] = []   # name, material, positions, normals, indices, object_ranges, aabb
var _instances: Dictionary = {}         # surface name -> MeshInstance3D, for the surfaces drawn


## Worker entry point (any thread). `job["surfaces"]` holds the raw arrays of each surface; `job["built"]` is set to the surfaces
## that pass the checks: non-empty, with normals for every vertex, whole triangles, indices that name a vertex, and object ranges
## that lie within the indices in order. A surface that fails is left out, so a crafted reply cannot index past its arrays.
static func build_job(job: Dictionary) -> void:
	var built: Array[Dictionary] = []
	for spec: Dictionary in job["surfaces"]:
		var surface := _checked_surface(spec)
		if not surface.is_empty():
			built.append(surface)
	job["built"] = built


static func _checked_surface(spec: Dictionary) -> Dictionary:
	var positions: PackedVector3Array = spec["positions"]
	var normals: PackedVector3Array = spec["normals"]
	var indices: PackedInt32Array = spec["indices"]
	var ranges: PackedInt32Array = spec["object_ranges"]
	if positions.is_empty() or indices.is_empty() or normals.size() != positions.size() or indices.size() % 3 != 0:
		return {}
	for index: int in indices:
		if index < 0 or index >= positions.size():
			return {}
	if not _ranges_fit(ranges, indices.size()):
		return {}
	var aabb := AABB(positions[0], Vector3.ZERO)
	for vertex: Vector3 in positions:
		aabb = aabb.expand(vertex)
	return {
		"name": String(spec["name"]),
		"material": String(spec["material"]),
		"positions": positions,
		"normals": normals,
		"indices": indices,
		"object_ranges": ranges,
		"object_of_vertex": _object_of_vertex(positions.size(), indices, ranges),
		"aabb": aabb.grow(AABB_MARGIN_M),
	}


## The object ranges start at 0, never decrease, and end within the indices (an empty range list names no object).
static func _ranges_fit(ranges: PackedInt32Array, index_count: int) -> bool:
	if ranges.is_empty():
		return true
	if ranges[0] != 0 or ranges[ranges.size() - 1] > index_count:
		return false
	for i in range(1, ranges.size()):
		if ranges[i] < ranges[i - 1]:
			return false
	return true


## The object of each vertex, from the ranges of the indices that reach it; -1 for a vertex no object owns.
static func _object_of_vertex(vertex_count: int, indices: PackedInt32Array, ranges: PackedInt32Array) -> PackedFloat32Array:
	var object_of := PackedFloat32Array()
	object_of.resize(vertex_count)
	object_of.fill(-1.0)
	for object: int in maxi(ranges.size() - 1, 0):
		for corner: int in range(ranges[object], ranges[object + 1]):
			object_of[indices[corner]] = float(object)
	return object_of


## Sets the tile's identity and its object summaries. Its node is placed at `tile_origin` (Godot axes relative to the base point).
func setup(tile_kind: String, tile_x: int, tile_y: int, tile_revision: int, tile_origin: Vector3, summaries: Array) -> void:
	kind = tile_kind
	tx = tile_x
	ty = tile_y
	revision = tile_revision
	position = tile_origin
	objects.assign(summaries)


## Main thread only. `built` is the list [method build_job] left in `job["built"]`. A surface whose material has no key is kept for
## picking, and not drawn.
func set_built(built: Array) -> void:
	for surface: Dictionary in built:
		_surfaces.append(surface)
		var material := ContextMaterials.for_key(String(surface["material"]))
		if material == null:
			continue
		var object_of: PackedFloat32Array = surface["object_of_vertex"]
		var object_uv := PackedVector2Array()
		object_uv.resize(object_of.size())
		for vertex: int in object_of.size():
			object_uv[vertex] = Vector2(object_of[vertex], 0.0)
		var arrays: Array = []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = surface["positions"]
		arrays[Mesh.ARRAY_NORMAL] = surface["normals"]
		arrays[Mesh.ARRAY_TEX_UV2] = object_uv
		arrays[Mesh.ARRAY_INDEX] = surface["indices"]
		var mesh := ArrayMesh.new()
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		var instance := MeshInstance3D.new()
		instance.name = String(surface["name"]).capitalize()
		instance.mesh = mesh
		instance.material_override = material
		instance.set_instance_shader_parameter("selected_object", -1)
		add_child(instance)
		_instances[String(surface["name"])] = instance


## The `MeshInstance3D` drawn for the surface `surface_name` ("walls", "roofs"), or null when it is not drawn.
func mesh_instance(surface_name: String) -> MeshInstance3D:
	return _instances.get(surface_name)


## Tints the surfaces of object `index` in this tile (decision 7), or clears the tint with -1. The tint is an instance
## uniform of each drawn surface, so the other tiles and their materials are not touched.
func set_selected_object(index: int) -> void:
	for instance: MeshInstance3D in _instances.values():
		instance.set_instance_shader_parameter("selected_object", index)


## The index the tint of the picked object is set to (-1 when none), as the first drawn surface reports it.
func selected_object() -> int:
	for instance: MeshInstance3D in _instances.values():
		return int(instance.get_instance_shader_parameter("selected_object"))
	return -1


## The number of surfaces the tile holds, drawn or not.
func surface_count() -> int:
	return _surfaces.size()


## The surface `surface_name` as the worker checked it: its vertex, normal and index arrays and its object ranges, or an empty Dictionary.
func surface_named(surface_name: String) -> Dictionary:
	for entry: Dictionary in _surfaces:
		if String(entry["name"]) == surface_name:
			return entry
	return {}


## The summary of object `index` (in `objects` order), or an empty Dictionary.
func object_summary(index: int) -> Dictionary:
	if index < 0 or index >= objects.size():
		return {}
	return objects[index]


## The nearest triangle of this tile that the ray `from` + `t * direction`, `t >= 0`, hits, as `{t, object, surface}`, or an empty
## Dictionary. `from` is in Godot axes relative to the base point, as the camera's ray is. The tile's node is not rotated, so the
## ray is moved into tile-local axes by its position alone.
func pick(from: Vector3, direction: Vector3) -> Dictionary:
	var local_from := from - position
	var best := {}
	var best_t := INF
	for entry: Dictionary in _surfaces:
		var aabb: AABB = entry["aabb"]
		if aabb.intersects_ray(local_from, direction) == null:
			continue
		var positions: PackedVector3Array = entry["positions"]
		var indices: PackedInt32Array = entry["indices"]
		var ranges: PackedInt32Array = entry["object_ranges"]
		for object: int in maxi(ranges.size() - 1, 0):
			for corner: int in range(ranges[object], ranges[object + 1], 3):
				var hit: Variant = Geometry3D.ray_intersects_triangle(
					local_from, direction, positions[indices[corner]], positions[indices[corner + 1]], positions[indices[corner + 2]]
				)
				if hit == null:
					continue
				var distance := (hit as Vector3 - local_from).dot(direction)
				if distance >= 0.0 and distance < best_t:
					best_t = distance
					best = {"t": distance, "object": object, "surface": String(entry["name"])}
	return best

class_name ContextTile
extends Node3D
## One context tile (T-155, Part A; Part B for the instance sets): a node at the tile's origin, with one `MeshInstance3D` per surface of
## `context.mesh`, drawn with the material of its key (see [ContextMaterials]), and one `MultiMeshInstance3D` per instance set (the
## trees and shrubs), each with its model from [TreeModels]. Division of labour, as in [TerrainTile]: [method build_job] checks the
## surface and instance arrays on a worker thread; [method set_built] and [method set_instance_sets] make the `ArrayMesh`es, the
## `MultiMesh`es and the nodes on the main thread.
##
## The tile keeps each surface's arrays, its instance transforms and its object summaries, so [method pick] can find the object under a
## ray without reading the renderer. Every triangle of an object lies in its `object_ranges` span of the surface's indices. Each vertex
## carries the index of its object in UV2.x (-1 for a vertex no object owns), so [method set_selected_object] can tint one object. A tree
## is picked as a vertical cylinder of its transform: the crown radius and the height its basis gives.

## The margin the quick reject box of a surface is grown by: a flat wall or roof must not make its box zero-thick.
const AABB_MARGIN_M := 0.5

## The side of a pick cluster: the instances of an instance set are grouped by their ground position in 32 m cells of x and z, so a
## pick tests only the clusters its ray crosses (review fix 2, F5).
const CLUSTER_CELL_M := 32.0

var kind := ""
var tx := 0
var ty := 0
var revision := -1
var digest := ""
## Whether the backend cut this tile's trees to its budget (`context.mesh` `thinned`): a woodland drawn with fewer trees than it has.
var thinned := false
var objects: Array[Dictionary] = []
var _surfaces: Array[Dictionary] = []   # name, material, positions, normals, indices, object_ranges, aabb, object_of_vertex
var _instances: Dictionary = {}         # surface name -> MeshInstance3D, for the surfaces drawn
var _instance_sets: Array[Dictionary] = []  # name, model, transforms (Array of Transform3D), object_index (PackedInt32Array)
var _instance_nodes: Dictionary = {}    # instance set name -> MultiMeshInstance3D, for the sets drawn
var _tested_instances := 0              # instances the last pick tested against its ray


## Worker entry point (any thread). `job["surfaces"]` holds the raw arrays of each surface; `job["built"]` is set to the surfaces
## that pass the checks: non-empty, with normals for every vertex, whole triangles, indices that name a vertex, and object ranges
## that lie within the indices in order. A surface that fails is left out, so a crafted reply cannot index past its arrays.
## `job["instance_specs"]` are the instance sets of the reply, checked against `job["object_count"]` into `job["instances"]`.
static func build_job(job: Dictionary) -> void:
	var built: Array[Dictionary] = []
	for spec: Dictionary in job["surfaces"]:
		var surface := _checked_surface(spec)
		if not surface.is_empty():
			built.append(surface)
	job["built"] = built
	var object_count := int(job.get("object_count", 0))
	var instances: Array[Dictionary] = []
	for spec: Dictionary in job.get("instance_specs", []):
		var checked := _checked_instances(spec, object_count)
		if not checked.is_empty():
			instances.append(checked)
	job["instances"] = instances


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


## One instance set, or an empty Dictionary when it fails a check: a model the client knows, a transform blob of whole 3x4 transforms, one
## object index per transform, and every index naming an object of the reply. The transforms are built here, off the main thread.
static func _checked_instances(spec: Dictionary, object_count: int) -> Dictionary:
	var model := String(spec["model"])
	var flat: PackedFloat32Array = spec["transforms"]
	var owners: PackedInt32Array = spec["object_index"]
	if not ContextMaterials.TREE_KEYS.has(model) or flat.size() % 12 != 0 or owners.size() != flat.size() / 12:
		return {}
	for named_object: int in owners:
		if named_object < 0 or named_object >= object_count:
			return {}
	var transforms: Array[Transform3D] = []
	for i in owners.size():
		var at := 12 * i
		var basis := Basis(
			Vector3(flat[at], flat[at + 1], flat[at + 2]),
			Vector3(flat[at + 3], flat[at + 4], flat[at + 5]),
			Vector3(flat[at + 6], flat[at + 7], flat[at + 8]),
		)
		transforms.append(Transform3D(basis, Vector3(flat[at + 9], flat[at + 10], flat[at + 11])))
	var cylinders := _cylinders_of(flat, owners.size())
	return {
		"name": String(spec["name"]),
		"model": model,
		"transforms": transforms,
		"object_index": owners,
		"buffer": _buffer_of(flat, owners),
		"cylinders": cylinders,
		"aabb": _aabb_of(cylinders),
		"clusters": _clusters_of(cylinders),
	}


## The pick clusters of an instance set: its instances grouped by the 32 m cell of their ground position, each with the box of its
## cylinders and the indices of its members (in the set's order). Built on the worker, so a pick tests only the clusters its ray crosses.
static func _clusters_of(cylinders: PackedFloat32Array) -> Array[Dictionary]:
	var cells := {}
	for i in cylinders.size() / 5:
		var cell := Vector2i(floori(cylinders[5 * i] / CLUSTER_CELL_M), floori(cylinders[5 * i + 2] / CLUSTER_CELL_M))
		if not cells.has(cell):
			cells[cell] = []
		(cells[cell] as Array).append(i)
	var clusters: Array[Dictionary] = []
	for cell: Vector2i in cells:
		var members: Array = cells[cell]
		var box := _cylinder_box(cylinders, int(members[0]))
		var indices := PackedInt32Array()
		for i: int in members:
			box = box.merge(_cylinder_box(cylinders, i))
			indices.append(i)
		clusters.append({"box": box, "members": indices})
	return clusters


## The pick's cylinders of an instance set, 5 floats an instance: the origin (ground level), the crown radius and the height, read from
## the transform's columns. Typed floats, so a pick does not copy a Transform3D per instance.
static func _cylinders_of(flat: PackedFloat32Array, count: int) -> PackedFloat32Array:
	var cylinders := PackedFloat32Array()
	cylinders.resize(5 * count)
	for i in count:
		var at := 12 * i
		var out := 5 * i
		cylinders[out] = flat[at + 9]
		cylinders[out + 1] = flat[at + 10]
		cylinders[out + 2] = flat[at + 11]
		cylinders[out + 3] = Vector3(flat[at], flat[at + 1], flat[at + 2]).length()
		cylinders[out + 4] = Vector3(flat[at + 3], flat[at + 4], flat[at + 5]).length()
	return cylinders


## The `MultiMesh` buffer of an instance set, 16 floats an instance: the 3x4 transform, then the custom data. Godot keeps a transform as
## three rows, each the basis row's three components and the origin's component, so the blob's columns are transposed here. The custom
## data is the colour variation (`r`) and the index of the instance's object (`g`, which a selected tree is tinted by). Built off the main
## thread, so the tile's install is one assignment.
static func _buffer_of(flat: PackedFloat32Array, owners: PackedInt32Array) -> PackedFloat32Array:
	var buffer := PackedFloat32Array()
	buffer.resize(16 * owners.size())
	for i in owners.size():
		var at := 12 * i
		var out := 16 * i
		for row in 3:
			buffer[out + 4 * row] = flat[at + row]
			buffer[out + 4 * row + 1] = flat[at + 3 + row]
			buffer[out + 4 * row + 2] = flat[at + 6 + row]
			buffer[out + 4 * row + 3] = flat[at + 9 + row]
		buffer[out + 12] = variation_of(i)
		buffer[out + 13] = float(owners[i])
	return buffer


## The box of an instance set's cylinders: each crown's square and its height from the ground. Its quick reject for a pick, as a
## surface's box is. Empty for an empty set.
static func _aabb_of(cylinders: PackedFloat32Array) -> AABB:
	var box := AABB()
	for i in cylinders.size() / 5:
		var item := _cylinder_box(cylinders, i)
		box = item if i == 0 else box.merge(item)
	return box


## The box of one cylinder of an instance set: its crown square on the ground and its height.
static func _cylinder_box(cylinders: PackedFloat32Array, i: int) -> AABB:
	var at := 5 * i
	var radius := cylinders[at + 3]
	return AABB(
		Vector3(cylinders[at] - radius, cylinders[at + 1], cylinders[at + 2] - radius),
		Vector3(2.0 * radius, cylinders[at + 4], 2.0 * radius),
	)


## The object of each vertex, from the ranges of the indices that reach it; -1 for a vertex no object owns.
static func _object_of_vertex(vertex_count: int, indices: PackedInt32Array, ranges: PackedInt32Array) -> PackedFloat32Array:
	var object_of := PackedFloat32Array()
	object_of.resize(vertex_count)
	object_of.fill(-1.0)
	for object: int in maxi(ranges.size() - 1, 0):
		for corner: int in range(ranges[object], ranges[object + 1]):
			object_of[indices[corner]] = float(object)
	return object_of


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


## Main thread only. Makes one `MultiMeshInstance3D` per instance set [method build_job] checked: its model's mesh, one transform per
## instance, and a colour variation per instance in its custom data (`INSTANCE_CUSTOM.r`, a value in [0, 1) seeded by the index). The
## sets are kept for picking, drawn or not.
func set_instance_sets(sets: Array) -> void:
	for entry: Dictionary in sets:
		_instance_sets.append(entry)
		var mesh := TreeModels.mesh_of(String(entry["model"]))
		if mesh == null:
			continue
		var transforms: Array[Transform3D] = entry["transforms"]
		var multimesh := MultiMesh.new()
		multimesh.transform_format = MultiMesh.TRANSFORM_3D
		multimesh.use_custom_data = true
		multimesh.instance_count = transforms.size()
		multimesh.mesh = mesh
		multimesh.buffer = entry["buffer"]
		var node := MultiMeshInstance3D.new()
		node.name = String(entry["name"]).capitalize()
		node.multimesh = multimesh
		node.material_override = ContextMaterials.for_key(String(entry["model"]))
		node.set_instance_shader_parameter("selected_object", -1)
		add_child(node)
		_instance_nodes[String(entry["name"])] = node


## The colour variation of instance `index`: a deterministic value in [0, 1), so a woodland's trees keep one shade each.
static func variation_of(index: int) -> float:
	var x := sin(float(index) * 12.9898 + 78.233) * 43758.5453
	return x - floorf(x)


## The `MeshInstance3D` drawn for the surface `surface_name` ("walls", "roofs"), or null when it is not drawn.
func mesh_instance(surface_name: String) -> MeshInstance3D:
	return _instances.get(surface_name)


## The `MultiMeshInstance3D` drawn for the instance set `set_name` ("tree_broadleaf", "shrub"), or null when it is not drawn.
func multimesh_instance(set_name: String) -> MultiMeshInstance3D:
	return _instance_nodes.get(set_name)


## The number of instances of the instance set `set_name`, drawn or not; 0 for a set the tile does not hold.
func instance_count(set_name: String) -> int:
	for entry: Dictionary in _instance_sets:
		if String(entry["name"]) == set_name:
			return (entry["transforms"] as Array).size()
	return 0


## The transform instance `index` of the instance set `set_name` was given, as the reply's blob named it, or the identity for an instance
## the tile does not hold. It is read from the tile's own copy, not from the `MultiMesh`: the headless renderer does not read a
## `MultiMesh` back, so the windowed capture is what checks the renderer's copy.
func instance_transform(set_name: String, index: int) -> Transform3D:
	for entry: Dictionary in _instance_sets:
		if String(entry["name"]) == set_name:
			var placed: Array = entry["transforms"]
			return placed[index] if index >= 0 and index < placed.size() else Transform3D.IDENTITY
	return Transform3D.IDENTITY


## The object each instance of `set_name` belongs to, as the reply's `object_index` named it; empty for a set the tile does not hold.
func instance_owners(set_name: String) -> PackedInt32Array:
	for entry: Dictionary in _instance_sets:
		if String(entry["name"]) == set_name:
			return entry["object_index"]
	return PackedInt32Array()


## Tints the object `index` in this tile, or clears the tint with -1: its surfaces, and its trees, shrubs and water. The tint is an
## instance uniform of each drawn node (a selection writes no instance data), so the other tiles and their materials are not touched.
func set_selected_object(index: int) -> void:
	for instance: MeshInstance3D in _instances.values():
		instance.set_instance_shader_parameter("selected_object", index)
	for node: MultiMeshInstance3D in _instance_nodes.values():
		node.set_instance_shader_parameter("selected_object", index)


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


## The nearest triangle or tree of this tile that the ray `from` + `t * direction`, `t >= 0`, hits, as `{t, object, surface}`, or an empty
## Dictionary. `from` is in Godot axes relative to the base point, as the camera's ray is. The tile's node is not rotated, so the
## ray is moved into tile-local axes by its position alone. A tree is a vertical cylinder of its transform's crown radius and height.
func pick(from: Vector3, direction: Vector3) -> Dictionary:
	var local_from := from - position
	var best := {}
	var best_t := INF
	_tested_instances = 0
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
	for entry: Dictionary in _instance_sets:
		var box: AABB = entry["aabb"]
		if box.intersects_ray(local_from, direction) == null:
			continue
		var cylinders: PackedFloat32Array = entry["cylinders"]
		var owners: PackedInt32Array = entry["object_index"]
		var clusters: Array[Dictionary] = entry["clusters"]
		# The clusters the ray crosses, nearest first. A cluster's box is a lower bound for its trees, and a hit counts only when nearer
		# than the best, so a cluster entered at or beyond the best hit so far holds no hit that counts, and the loop stops there.
		var order: Array[Vector2] = []
		for c in clusters.size():
			var hit: Variant = (clusters[c]["box"] as AABB).intersects_ray(local_from, direction)
			if hit == null:
				continue
			order.append(Vector2((hit as Vector3 - local_from).dot(direction), float(c)))
		order.sort_custom(func(a: Vector2, b: Vector2) -> bool: return a.x < b.x)
		for crossed: Vector2 in order:
			if crossed.x >= best_t:
				break
			var members: PackedInt32Array = clusters[int(crossed.y)]["members"]
			for i: int in members:
				_tested_instances += 1
				var at := 5 * i
				var origin := Vector3(cylinders[at], cylinders[at + 1], cylinders[at + 2])
				var distance := _cylinder_hit(local_from, direction, origin, cylinders[at + 3], cylinders[at + 4])
				if distance < best_t:
					best_t = distance
					best = {"t": distance, "object": int(owners[i]), "surface": String(entry["name"])}
	return best


## The number of instances the last [method pick] tested against its ray: the instances of the clusters the ray crossed, nothing else.
func tested_instances() -> int:
	return _tested_instances


## The nearest distance `t >= 0` at which the ray meets the tree's cylinder, or INF: its foot at `origin` (the ground), its crown
## `radius` and its `height`. A ray from above meets the top cap, which is the crown seen from above; a ray meeting the wall meets it
## at a height between the ground and the top. A hit behind the ray, or below the ground, is refused. A ray that starts inside the
## cylinder meets neither its wall nor its cap as a hit: the camera inside a crown does not select that tree (review fix 2, F3).
static func _cylinder_hit(from: Vector3, direction: Vector3, origin: Vector3, radius: float, height: float) -> float:
	var inside := Vector2(from.x - origin.x, from.z - origin.z).length() <= radius and from.y >= origin.y and from.y <= origin.y + height
	if inside:
		return INF
	var best := INF
	if direction.y < 0.0:
		var t_top := (origin.y + height - from.y) / direction.y
		var across := Vector2(from.x + t_top * direction.x - origin.x, from.z + t_top * direction.z - origin.z)
		if t_top >= 0.0 and across.length() <= radius:
			best = t_top
	var dx := direction.x
	var dz := direction.z
	var ox := from.x - origin.x
	var oz := from.z - origin.z
	var a := dx * dx + dz * dz
	if a < 1e-12:
		return best
	var b := 2.0 * (ox * dx + oz * dz)
	var c := ox * ox + oz * oz - radius * radius
	var discriminant := b * b - 4.0 * a * c
	if discriminant < 0.0:
		return best
	var root := sqrt(discriminant)
	for t: float in [(-b - root) / (2.0 * a), (-b + root) / (2.0 * a)]:
		if t < 0.0:
			continue
		var y := from.y + t * direction.y - origin.y
		if y >= 0.0 and y <= height:
			return minf(t, best)
	return best

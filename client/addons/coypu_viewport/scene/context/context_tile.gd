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
## is bounded by a vertical cylinder of its transform, and a ray that meets the cylinder is tested against the drawn shape of its variant
## ([method TreeModels.proxy_hit]).
##
## The trees' variants and levels (T-277): each instance carries its choice and its tone, both a hash of its place in the tile, and
## [method update_levels] gives each cell's node the detail level of its nearest tree's distance. Neither adds a node or a draw call.
##
## The look (T-245): every instance carries its set, 0 for today's trees and 1 for a woodland's extra set. Each cell draws its trees of
## set 0 in a node of their own, the node a reply without the extra set gives (its buffer, bounds and range centre alike), and its trees
## of set 1 in a second node after all of them. [method apply_look] shows or hides the second nodes and swaps each drawn node's material
## between today's and the presentation look's ([method ContextMaterials.drawn_material]: its procedural family, T-250, or else its
## opaque variant). It adds and removes no node. A tree of a set that is not drawn is not picked.

## The end range a node was given, before the drawing distance's part in it (T-340).
const RANGE_META := &"coypu_range"

## The margin the quick reject box of a surface is grown by: a flat wall or roof must not make its box zero-thick.
const AABB_MARGIN_M := 0.5

## The side of a pick cluster: the instances of an instance set are grouped by their ground position in 32 m cells of x and z, so a
## pick tests only the clusters its ray crosses (review fix 2, F5).
const CLUSTER_CELL_M := 32.0

## The side of a tree cell (T-155 Part C): an instance set is drawn as one `MultiMeshInstance3D` per 256 m cell of the tile's grid, so
## each node's bounds stay small and its distance culling is per cell. A cell's centre is within about 181 m of every tree it draws.
const CELL_M := 256.0

## The meta a tree cell's node keeps its tree set under (T-245): 0 for today's trees, 1 for the extra set, which [method apply_look]
## shows or hides.
const SET_META := &"coypu_tree_set"

var kind := ""
var tx := 0
var ty := 0
var revision := -1
var digest := ""
## Whether the backend cut this tile's trees to its budget (`context.mesh` `thinned`): a woodland drawn with fewer trees than it has.
var thinned := false
var objects: Array[Dictionary] = []
## The source ids of the tile's objects, each once (T-155 Part C): the sources the tile puts on screen, for the attribution.
var source_ids := PackedStringArray()
## The surfaces whose end range was dropped because they are too long for their range (T-155 Part C, the long-surface rule).
var long_surfaces := 0
var _surfaces: Array[Dictionary] = []   # name, material, positions, normals, indices, object_ranges, aabb, object_of_vertex
var _instances: Dictionary = {}         # surface name -> MeshInstance3D, for the surfaces drawn
var _instance_sets: Array[Dictionary] = []  # name, model, transforms (Array of Transform3D), object_index (PackedInt32Array)
var _instance_nodes: Dictionary = {}    # instance set name -> Array of MultiMeshInstance3D, one per tree cell, for the sets drawn
var _cell_members: Dictionary = {}      # instance set name -> Array (per cell node, in order) of the cell's instance indices (T-155 C)
var _cell_of: Dictionary = {}           # instance set name -> PackedInt32Array: each instance index's cell node, in _instance_nodes order
var _cell_centres: Dictionary = {}      # instance set name -> Array of Vector3: each cell node's centre, tile-local (for the range culling)
var _cell_boxes: Dictionary = {}        # instance set name -> Array of AABB: the box of each cell node's trees, tile-local (T-277)
var _tested_instances := 0              # instances the last pick tested against its ray
var _opaque := false                    # T-245: the drawn nodes take the opaque variant of their material
var _extra_drawn := false               # T-245: the extra tree set (set 1) is drawn and picked


## Worker entry point (any thread). `job["surfaces"]` holds the raw arrays of each surface; `job["built"]` is set to the surfaces
## that pass the checks: non-empty, with normals for every vertex, whole triangles, indices that name a vertex, and object ranges
## that lie within the indices in order. A surface that fails is left out, so a crafted reply cannot index past its arrays.
## `job["instance_specs"]` are the instance sets of the reply, checked against `job["object_count"]` into `job["instances"]`.
static func build_job(job: Dictionary) -> void:
	var built: Array[Dictionary] = []
	for spec: Dictionary in job["surfaces"]:
		var surface := _checked_surface(spec)
		if String(spec["name"]) == BuildingFacade.SURFACE and not surface.is_empty():  # T-318: the buildings as the looks draw them
			surface["facade"] = spec.get("facade", PackedFloat32Array())
			job["shell"] = {"arrays": BuildingFacade.arrays_of(surface, job.get("objects", [])), "aabb": surface["aabb"]}
			continue
		if not surface.is_empty():
			built.append(surface)
	job["built"] = built
	var object_count := int(job.get("object_count", 0))
	var instances: Array[Dictionary] = []
	for spec: Dictionary in job.get("instance_specs", []):
		var checked := _checked_instances(spec, object_count)
		if not checked.is_empty():
			TreeModels.prepare(String(checked["model"]))
			FoliageModels.prepare(String(checked["model"]))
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
	var sets := _sets_of(spec, owners.size())
	if sets.size() != owners.size():
		return {}
	var cylinders := _cylinders_of(flat, owners.size())
	return {
		"name": String(spec["name"]),
		"model": model,
		"transforms": transforms,
		"object_index": owners,
		"sets": sets,
		"cells": _cells_by_set(_cells_of(flat, owners, _buffer_of(flat, owners)), sets),
		"cylinders": cylinders,
		"aabb": _aabb_of(cylinders),
		"clusters": _clusters_of(cylinders),
	}


## The set of each instance of `spec` (T-245): its `set` blob, one byte an instance, or all 0 when it has none (a reply from before the
## extra set). A blob of another length, or a value other than 0 and 1, gives an empty array, which refuses the instance set.
static func _sets_of(spec: Dictionary, count: int) -> PackedByteArray:
	var raw: Variant = spec.get("set", PackedByteArray())
	var sets: PackedByteArray = raw if raw is PackedByteArray else PackedByteArray()
	if sets.is_empty():
		sets.resize(count)
		sets.fill(0)
		return sets
	if sets.size() != count:
		return PackedByteArray()
	for value: int in sets:
		if value > 1:
			return PackedByteArray()
	return sets


## The cells of [method _cells_of] split by tree set (T-245): each cell's instances of set 0, as a cell of their own in the set's order,
## then each cell's instances of set 1 the same way. Every cell carries its `set`. Without set 1 the cells are those of [method _cells_of].
static func _cells_by_set(cells: Array[Dictionary], sets: PackedByteArray) -> Array[Dictionary]:
	var today: Array[Dictionary] = []
	var extra: Array[Dictionary] = []
	for cell: Dictionary in cells:
		var members: Array = cell["members"]
		var buffer: PackedFloat32Array = cell["buffer"]
		var parts := [[], []]
		var buffers := [PackedFloat32Array(), PackedFloat32Array()]
		for at: int in members.size():
			var tree_set := int(sets[int(members[at])])
			(parts[tree_set] as Array).append(members[at])
			buffers[tree_set] = (buffers[tree_set] as PackedFloat32Array) + buffer.slice(16 * at, 16 * at + 16)
		for tree_set: int in 2:
			var part: Array = parts[tree_set]
			if part.is_empty():
				continue
			var split := {"key": cell["key"], "count": part.size(), "buffer": buffers[tree_set], "members": part, "set": tree_set}
			(today if tree_set == 0 else extra).append(split)
	return today + extra


## The tree cells of an instance set (T-155 Part C): its instances grouped by the [constant CELL_M] cell of their position on the tile's
## grid, in cell order. Each cell carries its own `MultiMesh` buffer (as [method _buffer_of]) for its instances, in the set's order.
## Built on the worker, with the pick clusters, so the main thread only makes the nodes.
static func _cells_of(flat: PackedFloat32Array, owners: PackedInt32Array, buffer: PackedFloat32Array) -> Array[Dictionary]:
	var members := {}  # cell -> Array of instance indices (an Array, which is shared by reference: a PackedInt32Array in a Dictionary is copied)
	for i in owners.size():
		var at := 12 * i
		var cell := Vector2i(floori(flat[at + 9] / CELL_M), floori(flat[at + 11] / CELL_M))
		if not members.has(cell):
			members[cell] = []
		(members[cell] as Array).append(i)
	var keys: Array = members.keys()
	keys.sort_custom(func(a: Vector2i, b: Vector2i) -> bool: return a.x < b.x or (a.x == b.x and a.y < b.y))
	var cells: Array[Dictionary] = []
	for key: Vector2i in keys:
		var indices: Array = members[key]
		var cell_buffer := PackedFloat32Array()
		for i: int in indices:
			cell_buffer.append_array(buffer.slice(16 * i, 16 * i + 16))
		cells.append({"key": key, "count": indices.size(), "buffer": cell_buffer, "members": indices})
	return cells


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
## data is the colour variation (`r`), the index of the instance's object (`g`, which a selected tree is tinted by), and the choice of its
## variant and its tone (`b`, `a`: T-277, [TreeModels]). Built off the main thread, so the tile's install is one assignment.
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
		buffer[out + 14] = TreeModels.choice_of(flat[at + 9], flat[at + 11])
		buffer[out + 15] = TreeModels.tone_of(flat[at + 9], flat[at + 11])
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


## Sets the tile's identity and its object summaries. Its node is placed through [Origin] at `anchor`, the tile's float64 origin in Godot
## axes relative to the base point (T-233).
func setup(tile_kind: String, tile_x: int, tile_y: int, tile_revision: int, anchor: PackedFloat64Array, summaries: Array) -> void:
	kind = tile_kind
	tx = tile_x
	ty = tile_y
	revision = tile_revision
	Origin.place(self, anchor)
	objects.assign(summaries)
	source_ids = PackedStringArray()
	for summary: Dictionary in objects:
		var id := String(summary.get("source_id", ""))
		if not id.is_empty() and not source_ids.has(id):
			source_ids.append(id)


## Main thread only. `built` is the list [method build_job] left in `job["built"]`. A surface whose material has no key is kept for
## picking, and not drawn. A surface gets its material's end range (T-155 Part C), or none when it is too long for it.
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
		var range_m := ContextMaterials.range_of(String(surface["material"]))
		var size: Vector3 = (surface["aabb"] as AABB).size
		if range_m > 0.0 and ContextMaterials.is_long_surface(size, range_m):
			range_m = 0.0
			long_surfaces += 1
		apply_range(instance, range_m)
		if WaterSurface.SPEEDS.has(String(surface["material"])):  # level water shades nothing, so it saves its draw in the shadow maps
			instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(instance)
		_instances[String(surface["name"])] = instance


## Main thread only. Adds the node of the buildings' shell (T-318) from what [method build_job] left in `job["shell"]`: drawn in place of
## the LOD1 walls and roofs while the look draws opaque, and never picked, since it stands where they do.
func set_shell(shell: Dictionary) -> void:
	var arrays: Array = shell.get("arrays", [])
	if arrays.is_empty():
		return
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, [], {}, BuildingFacade.format())
	var instance := MeshInstance3D.new()
	instance.name = "Shell"
	instance.mesh = mesh
	instance.material_override = BuildingFacade.material()
	instance.set_instance_shader_parameter("selected_object", -1)
	var range_m := ContextMaterials.RANGE_BUILDINGS_M
	apply_range(instance, 0.0 if ContextMaterials.is_long_surface((shell["aabb"] as AABB).size, range_m) else range_m)
	add_child(instance)
	_instances[BuildingFacade.SURFACE] = instance
	_choose_buildings()


## Draws the shell or the LOD1 walls and roofs, whichever the look asks for (T-318).
func _choose_buildings() -> void:
	var shell := _instances.get(BuildingFacade.SURFACE) as MeshInstance3D
	if shell == null:
		return
	shell.visible = _opaque
	for surface_name: String in ["walls", "roofs"]:
		if _instances.has(surface_name):
			(_instances[surface_name] as MeshInstance3D).visible = not _opaque


## The mesh a tree model's nodes draw in the tile's look (T-318).
func _tree_mesh(model: String) -> ArrayMesh:
	return FoliageModels.mesh_of(model) if _opaque else TreeModels.mesh_of(model)


## Sets the visibility range of a context node (T-155 Part C): its end at `range_m` metres, with the hysteresis margin of
## [constant ContextMaterials.RANGE_MARGIN] of it and no fade. A `range_m` of 0 is no end range. The end follows the drawing distance
## (T-340, [method DrawDistance.limit]), and the node keeps `range_m` itself under [constant RANGE_META].
static func apply_range(node: GeometryInstance3D, range_m: float) -> void:
	var end := DrawDistance.limit(range_m)
	node.set_meta(RANGE_META, range_m)
	node.visibility_range_begin = 0.0
	node.visibility_range_end = end
	node.visibility_range_end_margin = end * ContextMaterials.RANGE_MARGIN
	node.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_DISABLED


## Whether the renderer culls a node whose AABB centre is `centre` (tile-local) for a ray origin `from` (tile-local, as the pick's): the
## centre lies beyond the end of its range plus the hysteresis margin, the distance at which the renderer hides it. A node with no
## end range is never culled (N1).
static func range_culls(end_m: float, margin_m: float, centre: Vector3, from: Vector3) -> bool:
	if end_m <= 0.0:
		return false
	return centre.distance_to(from) > end_m + margin_m


## The centre of the box that holds the origins of one tree cell's instances, tile-local. The MultiMesh's own AABB is not set until a draw,
## so the range culling takes its centre from the instances the cell holds.
static func _cell_centre(buffer: PackedFloat32Array, count: int) -> Vector3:
	var low := Vector3(INF, INF, INF)
	var high := Vector3(-INF, -INF, -INF)
	for i in count:
		var at := 16 * i
		var origin := Vector3(buffer[at + 3], buffer[at + 7], buffer[at + 11])
		low = low.min(origin)
		high = high.max(origin)
	return (low + high) * 0.5


## Main thread only. Makes one `MultiMeshInstance3D` per tree cell of each instance set [method build_job] checked (see
## [method _cells_of]): its model's mesh, one transform per instance, and a colour variation and the owner per instance in its custom
## data. The sets are kept for picking, drawn or not. A cell node has the range of its tree model.
func set_instance_sets(sets: Array) -> void:
	for entry: Dictionary in sets:
		_instance_sets.append(entry)
		var mesh := _tree_mesh(String(entry["model"]))
		if mesh == null:
			continue
		var nodes: Array = []
		var members: Array = []
		var centres: Array = []
		var boxes: Array[AABB] = []
		for cell: Dictionary in entry["cells"]:
			members.append(cell["members"])
			centres.append(_cell_centre(cell["buffer"], int(cell["count"])))
			boxes.append(_members_box(entry["cylinders"], cell["members"]))
			var key: Vector2i = cell["key"]
			var multimesh := MultiMesh.new()
			multimesh.transform_format = MultiMesh.TRANSFORM_3D
			multimesh.use_custom_data = true
			multimesh.instance_count = int(cell["count"])
			multimesh.mesh = mesh
			multimesh.buffer = cell["buffer"]
			var tree_set := int(cell.get("set", 0))
			var node := MultiMeshInstance3D.new()
			node.name = "%s_%d_%d" % [String(entry["name"]).capitalize(), key.x, key.y] + ("_extra" if tree_set != 0 else "")
			node.multimesh = multimesh
			node.material_override = ContextMaterials.drawn_material(String(entry["model"]), _opaque)
			node.set_meta(SET_META, tree_set)
			node.visible = tree_set == 0 or _extra_drawn
			node.set_instance_shader_parameter("selected_object", -1)
			node.lod_bias = TreeModels.bias_of(0)
			apply_range(node, ContextMaterials.range_of(String(entry["model"])))
			add_child(node)
			nodes.append(node)
		_instance_nodes[String(entry["name"])] = nodes
		_cell_members[String(entry["name"])] = members
		_cell_centres[String(entry["name"])] = centres
		_cell_boxes[String(entry["name"])] = boxes
		var total := 0
		for cell: Dictionary in entry["cells"]:
			total += (cell["members"] as Array).size()
		var cell_of := PackedInt32Array()
		cell_of.resize(total)
		for index: int in (entry["cells"] as Array).size():
			for i: int in (entry["cells"][index]["members"] as Array):
				cell_of[i] = index
		_cell_of[String(entry["name"])] = cell_of


## Applies the look's choice to the tile (T-245): each drawn node's material for the presentation look without the fade
## ([method ContextMaterials.drawn_material]) or today's, and the extra tree set drawn or not. Only the materials and the extra set's
## nodes' `visible` change; no node is added or removed.
func apply_look(opaque: bool, extra_drawn: bool) -> void:
	_opaque = opaque
	_extra_drawn = extra_drawn
	for surface: Dictionary in _surfaces:
		var drawn := _instances.get(String(surface["name"])) as MeshInstance3D
		if drawn != null:
			drawn.material_override = ContextMaterials.drawn_material(String(surface["material"]), opaque)
	_choose_buildings()
	for entry: Dictionary in _instance_sets:
		for node: MultiMeshInstance3D in _instance_nodes.get(String(entry["name"]), []):
			node.material_override = ContextMaterials.drawn_material(String(entry["model"]), opaque)
			node.multimesh.mesh = _tree_mesh(String(entry["model"]))
			if int(node.get_meta(SET_META, 0)) != 0:
				node.visible = extra_drawn


## Draws each tree cell at the detail level of its nearest tree's distance from the camera at `from` (render space, as the tile's own
## position), by its node's `lod_bias` (T-277, [method TreeModels.bias_of]). Main thread; it sets only what changes.
func update_levels(from: Vector3) -> void:
	var local_from := from - position
	for set_name: String in _instance_nodes:
		var nodes: Array = _instance_nodes[set_name]
		var boxes: Array[AABB] = _cell_boxes[set_name]
		for index: int in nodes.size():
			var box := boxes[index]
			var bias := TreeModels.bias_of(TreeModels.level_at(local_from.distance_to(local_from.clamp(box.position, box.end))))
			var node := nodes[index] as MultiMeshInstance3D
			if node.lod_bias != bias:
				node.lod_bias = bias


## The box round the cylinders of the instances `members` names, tile-local.
static func _members_box(cylinders: PackedFloat32Array, members: Array) -> AABB:
	var box := _cylinder_box(cylinders, int(members[0]))
	for i: int in members:
		box = box.merge(_cylinder_box(cylinders, i))
	return box


## Whether the tile's nodes take the opaque variant of their materials (T-245).
func opaque() -> bool:
	return _opaque


## Whether the tile draws and picks the extra tree set (T-245).
func extra_drawn() -> bool:
	return _extra_drawn


## The number of instances of the instance set `set_name` in tree set `tree_set` (0 today's, 1 the extra set); 0 for a set the tile does
## not hold (T-245).
func set_count(set_name: String, tree_set: int) -> int:
	for entry: Dictionary in _instance_sets:
		if String(entry["name"]) == set_name:
			return (entry["sets"] as PackedByteArray).count(tree_set)
	return 0


## The colour variation of instance `index`: a deterministic value in [0, 1), so a woodland's trees keep one shade each.
static func variation_of(index: int) -> float:
	var x := sin(float(index) * 12.9898 + 78.233) * 43758.5453
	return x - floorf(x)


## The `MeshInstance3D` drawn for the surface `surface_name` ("walls", "roofs"), or null when it is not drawn.
func mesh_instance(surface_name: String) -> MeshInstance3D:
	return _instances.get(surface_name)


## The first tree cell's `MultiMeshInstance3D` drawn for the instance set `set_name` ("tree_broadleaf", "shrub"), or null when it is not
## drawn. A set with several cells has one node each: [method multimesh_instances] gives them all.
func multimesh_instance(set_name: String) -> MultiMeshInstance3D:
	var nodes := multimesh_instances(set_name)
	return nodes[0] if not nodes.is_empty() else null


## The `MultiMeshInstance3D` nodes of the instance set `set_name`, one per tree cell in cell order; empty when it is not drawn.
func multimesh_instances(set_name: String) -> Array[MultiMeshInstance3D]:
	var nodes: Array[MultiMeshInstance3D] = []
	for node: MultiMeshInstance3D in _instance_nodes.get(set_name, []):
		nodes.append(node)
	return nodes


## The number of tree cell nodes the tile draws, over every instance set.
func cell_count() -> int:
	var count := 0
	for nodes: Array in _instance_nodes.values():
		count += nodes.size()
	return count


## The 16 floats a cell's `MultiMesh` buffer holds for one instance, as the tile's own data gives them: the three rows of the transform
## (basis row r, then the origin's component r), the colour variation and object index of the instance, and the choice and the tone its
## place gives. [method _buffer_of] writes the same layout from the blob, so a test can check the two agree.
static func expected_row(placed: Transform3D, variation: float, owner: int) -> PackedFloat32Array:
	var row := PackedFloat32Array()
	row.resize(16)
	for r in 3:
		row[4 * r] = placed.basis.x[r]
		row[4 * r + 1] = placed.basis.y[r]
		row[4 * r + 2] = placed.basis.z[r]
		row[4 * r + 3] = placed.origin[r]
	row[12] = variation
	row[13] = float(owner)
	row[14] = TreeModels.choice_of(placed.origin.x, placed.origin.z)
	row[15] = TreeModels.tone_of(placed.origin.x, placed.origin.z)
	return row


## The MultiMesh readback (T-155 Part C, Notes for Part C item 2): reads the renderer's own copy of each cell node's buffer and compares up
## to `samples` evenly spaced instances of every cell with the tile's data, exactly (tolerance 0). Returns `{checked, mismatches}`. Only a
## windowed run reads the renderer's copy: a headless renderer reads back the identity, so the capture driver is the check.
func readback_check(samples: int) -> Dictionary:
	var checked := 0
	var mismatches := 0
	for set_name: String in _instance_nodes.keys():
		var nodes: Array = _instance_nodes[set_name]
		var member_lists: Array = _cell_members.get(set_name, [])
		var owners := instance_owners(set_name)
		for n in nodes.size():
			var node: MultiMeshInstance3D = nodes[n]
			var members: Array = member_lists[n]
			var count := mini(samples, members.size())
			if count <= 0:
				continue
			var renderer := RenderingServer.multimesh_get_buffer(node.multimesh.get_rid())
			for s in count:
				var j := (s * members.size()) / count
				var g: int = members[j]
				var expected := expected_row(instance_transform(set_name, g), variation_of(g), int(owners[g]))
				var actual := renderer.slice(16 * j, 16 * j + 16)
				checked += 1
				if actual != expected:
					mismatches += 1
	return {"checked": checked, "mismatches": mismatches}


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
	for nodes: Array in _instance_nodes.values():
		for node: MultiMeshInstance3D in nodes:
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


## The nearest triangle or tree of this tile that the ray `from` + `t * direction`, `t >= 0`, hits, as `{t, object, surface, instance}`
## (`instance` true for a tree, false for a surface), or an empty Dictionary. A surface or a tree cell the renderer culls at its
## distance is not hit (N1: see [method range_culls]). `from` is in Godot axes relative to the base point, as the camera's ray is.
## The tile's node is not rotated, so the ray is moved into tile-local axes by its position alone. A tree is bounded by a vertical
## cylinder of its transform's crown radius and height, and hit where its drawn proxies are (the crown, the cone, the trunk).
func pick(from: Vector3, direction: Vector3) -> Dictionary:
	var local_from := from - position
	var best := {}
	var best_t := INF
	_tested_instances = 0
	for entry: Dictionary in _surfaces:
		var aabb: AABB = entry["aabb"]
		if aabb.intersects_ray(local_from, direction) == null:
			continue
		var drawn := _instances.get(String(entry["name"])) as MeshInstance3D
		if drawn != null and range_culls(drawn.visibility_range_end, drawn.visibility_range_end_margin, drawn.transform * drawn.get_aabb().get_center(), local_from):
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
					best = {"t": distance, "object": object, "surface": String(entry["name"]), "instance": false}
	for entry: Dictionary in _instance_sets:
		var box: AABB = entry["aabb"]
		if box.intersects_ray(local_from, direction) == null:
			continue
		var cylinders: PackedFloat32Array = entry["cylinders"]
		var owners: PackedInt32Array = entry["object_index"]
		var clusters: Array[Dictionary] = entry["clusters"]
		var nodes: Array = _instance_nodes.get(String(entry["name"]), [])
		var centres: Array = _cell_centres.get(String(entry["name"]), [])
		var culled: Array[bool] = []
		for index: int in nodes.size():
			var node := nodes[index] as MultiMeshInstance3D
			culled.append(range_culls(node.visibility_range_end, node.visibility_range_end_margin, centres[index], local_from))
		var cell_of: PackedInt32Array = _cell_of.get(String(entry["name"]), PackedInt32Array())
		var sets: PackedByteArray = entry.get("sets", PackedByteArray())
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
				if not _extra_drawn and i < sets.size() and sets[i] != 0:
					continue
				_tested_instances += 1
				var cell: int = cell_of[i] if i < cell_of.size() else -1
				if cell >= 0 and cell < culled.size() and culled[cell]:
					continue
				var at := 5 * i
				var origin := Vector3(cylinders[at], cylinders[at + 1], cylinders[at + 2])
				var distance := _cylinder_hit(local_from, direction, origin, cylinders[at + 3], cylinders[at + 4])
				if distance >= best_t:
					continue
				# The cylinder bounds the tree; the tree is hit where its drawn shape is. The ray goes into the instance's unit model
				# space through the inverse transform, which keeps `t` (an affine map of the ray).
				var inverse := (entry["transforms"][i] as Transform3D).affine_inverse()
				var variant := TreeModels.variant_of(TreeModels.choice_of(origin.x, origin.z), TreeModels.variant_count(String(entry["model"])))
				distance = TreeModels.proxy_hit(String(entry["model"]), inverse * local_from, inverse.basis * direction, variant)
				if distance < best_t:
					best_t = distance
					best = {"t": distance, "object": int(owners[i]), "surface": String(entry["name"]), "instance": true}
	return best


## The number of instances the last [method pick] tested against its ray: the instances of the clusters the ray crossed, nothing else.
func tested_instances() -> int:
	return _tested_instances


## The nearest distance `t >= 0` at which the ray meets the tree's cylinder, or INF: its foot at `origin` (the ground), its crown
## `radius` and its `height`. A ray from above meets the top cap, which is the crown seen from above; a ray meeting the wall meets it
## at a height between the ground and the top. A hit behind the ray, or below the ground, is refused. A ray that starts inside the
## cylinder returns 0: the cylinder is only a bound, so such a ray goes on to the drawn proxies, which refuse a start inside a proxy
## (F3) and otherwise take the nearer hit (a camera under a crown picks the trunk beside it).
static func _cylinder_hit(from: Vector3, direction: Vector3, origin: Vector3, radius: float, height: float) -> float:
	var inside := Vector2(from.x - origin.x, from.z - origin.z).length() <= radius and from.y >= origin.y and from.y <= origin.y + height
	if inside:
		return 0.0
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

class_name StructureMeshes
extends Node3D
## The placed structures in the 3D view (T-195): one [MeshInstance3D] per structure, from `structure.mesh`. The triangles are the
## backend's, float32 in Godot axes relative to `mesh.origin` (tile-local), wound clockwise from outside: nothing is computed here.
##
## [method show_structures] takes the rows of `structure.list`; a structure whose row is unchanged keeps its mesh, one that is new or
## changed is fetched again, and one that is gone is freed. [method refetch_on] fetches the structures of a design again after an
## edit of the design that left their rows as they were (a vertical edit under a bridge).
##
## [method pick_ray] picks a structure (T-260, contract 6) through [PickBodies]: a body under the structure's mesh, made from its kept
## triangles the first time a ray passes near it.

const LAYER_ID := "structures"
const COLOUR := Color(0.62, 0.6, 0.56)

var _request := Callable()
var _instances: Dictionary = {}  # id -> MeshInstance3D
var _rows: Dictionary = {}  # id -> the row of `structure.list` its mesh was fetched for
var _material := StandardMaterial3D.new()
var _generation := 0
var _fetches := 0
var _in_flight := 0  # the `structure.mesh` requests awaiting their reply (T-235)


func _init() -> void:
	name = "StructureMeshes"
	Origin.origin_shifted.connect(func(_delta: Vector3) -> void: PickBodies.sync_under(self))
	EventBus.layers_changed.connect(_on_layers_changed)
	_material.resource_name = PresentationSurfaces.OBJECT_PREFIX + "concrete"  # T-277: the presentation look's pattern
	_material.set_meta(TexturedMaterials.NAMES_META, PackedStringArray(["structure", "concrete"]))
	_material.albedo_color = COLOUR
	_material.roughness = 0.9
	_material.cull_mode = BaseMaterial3D.CULL_DISABLED  # a tunnel is seen from inside as well as from outside


func _on_layers_changed() -> void:
	visible = Session.layers().is_visible(LAYER_ID)


## `request` is `(method, params) -> IpcEnvelope`.
func set_request(request: Callable) -> void:
	_request = request


## The mesh of one `structure.mesh` or `structure.preview` reply: its vertices, normals and indices, or null without a mesh.
static func mesh_of(mesh_info: Variant, blobs: Dictionary) -> ArrayMesh:
	if not (mesh_info is Dictionary) or int((mesh_info as Dictionary).get("index_count", 0)) <= 0:
		return null
	var vertices: PackedVector3Array = blobs.get("vertices", PackedVector3Array())
	var normals: PackedVector3Array = blobs.get("normals", PackedVector3Array())
	var indices: PackedInt32Array = blobs.get("indices", PackedInt32Array())
	if vertices.is_empty() or indices.is_empty() or normals.size() != vertices.size():
		return null
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	# T-238 A: VR's pointing collision reads the triangles from here, not back from the graphics card.
	MeshFaces.keep(mesh, vertices, indices)
	return mesh


## The origin of a mesh reply, in Godot axes relative to the base point.
static func origin_of(mesh_info: Variant) -> Vector3:
	if not (mesh_info is Dictionary):
		return Vector3.ZERO
	var at: Array = (mesh_info as Dictionary).get("origin", [0.0, 0.0, 0.0])
	return Vector3(float(at[0]), float(at[1]), float(at[2]))


## The mesh's origin in float64, base-relative (T-233, Part B): the anchor its node is placed at through [Origin].
static func anchor_of(mesh_info: Variant) -> PackedFloat64Array:
	if not (mesh_info is Dictionary):
		return PackedFloat64Array([0.0, 0.0, 0.0])
	return Origin.anchor_of((mesh_info as Dictionary).get("origin", [0.0, 0.0, 0.0]))


## Coroutine. Shows the structures of `rows` (the `structures` of `structure.list`).
func show_structures(rows: Array) -> void:
	_generation += 1
	var generation := _generation
	var wanted := {}
	for row: Dictionary in rows:
		wanted[String(row.get("id", ""))] = row
	for id: String in _instances.keys():
		if not wanted.has(id):
			_drop(id)
	for id: String in wanted:
		var row: Dictionary = wanted[id]
		if _rows.has(id) and _rows[id] == row:
			continue
		await _fetch(id, row)
		if generation != _generation:
			return


## Coroutine. Fetches again the meshes of the structures on `alignment_id`.
func refetch_on(alignment_id: String) -> void:
	for id: String in _rows.keys():
		var row: Dictionary = _rows[id]
		if String(row.get("alignment_id", "")) == alignment_id:
			await _fetch(id, row)


## The rows of `structure.list` the meshes were fetched for (T-313: the panel in VR lists the structures).
func rows() -> Array:
	return _rows.values()


func structure_ids() -> PackedStringArray:
	return PackedStringArray(_instances.keys())


func instance_of(id: String) -> MeshInstance3D:
	return _instances.get(id) as MeshInstance3D


## How many `structure.mesh` replies were applied: what the tests count.
func fetch_count() -> int:
	return _fetches


## True when no `structure.mesh` request is in flight (T-235, [ViewSettle]): a mesh is built the moment its reply arrives.
func settled() -> bool:
	return _in_flight == 0


func settle_name() -> String:
	return "structures"


func clear() -> void:
	_generation += 1
	for id: String in _instances.keys():
		_drop(id)


func _fetch(id: String, row: Dictionary) -> void:
	if not _request.is_valid():
		return
	_in_flight += 1
	var envelope: IpcEnvelope = await _request.call("structure.mesh", {"id": id})
	_in_flight -= 1
	if not is_instance_valid(self) or envelope == null or envelope.type != "res":
		return
	_rows[id] = row
	_fetches += 1
	var mesh := mesh_of(envelope.result.get("mesh"), envelope.blobs)
	if mesh == null:
		if _instances.has(id):
			(_instances[id] as MeshInstance3D).visible = false
		return
	var instance: MeshInstance3D = _instances.get(id)
	if instance == null:
		instance = MeshInstance3D.new()
		instance.name = "Structure_%s" % id.left(8)
		instance.material_override = _material
		add_child(instance)
		_instances[id] = instance
	instance.mesh = mesh
	Origin.place(instance, anchor_of(envelope.result.get("mesh")))
	instance.visible = true


func _drop(id: String) -> void:
	var instance: MeshInstance3D = _instances.get(id)
	if instance != null:
		remove_child(instance)
		instance.free()
	_instances.erase(id)
	_rows.erase(id)


## The structure the ray from `from` along `direction` (global space) meets first: `{id, t, position}`, or `{}` (T-260).
func pick_ray(from: Vector3, direction: Vector3, max_t: float = 20000.0) -> Dictionary:
	if not is_inside_tree() or direction.length_squared() == 0.0:
		return {}
	var unit := direction.normalized()
	for id: String in _instances:
		var instance: MeshInstance3D = _instances[id]
		if instance.is_visible_in_tree() and PickBodies.ray_meets(instance, instance.mesh, from, unit, max_t):
			var old := instance.get_node_or_null(NodePath(PickBodies.BODY_NAME)) as StaticBody3D
			if old != null and old.get_meta(&"mesh", null) != instance.mesh:
				# a refetched mesh: its body is made again from the new triangles
				instance.remove_child(old)
				old.free()
			PickBodies.ensure(instance, instance.mesh, {"kind": "structure", "id": id, "mesh": instance.mesh})
	var accept := func(body: StaticBody3D) -> bool:
		var owner_node: Variant = body.get_meta(&"owner_node", null)
		return String(body.get_meta(&"kind", "")) == "structure" and owner_node is Node3D and is_instance_valid(owner_node) \
			and (owner_node as Node3D).get_parent() == self and (owner_node as Node3D).is_visible_in_tree()
	var hits := PickBodies.cast_all(get_world_3d(), from, unit, max_t, accept)
	if hits.is_empty():
		return {}
	var body := hits[0]["collider"] as StaticBody3D
	return {"id": String(body.get_meta(&"id", "")), "t": float(hits[0]["t"]), "position": hits[0]["position"]}

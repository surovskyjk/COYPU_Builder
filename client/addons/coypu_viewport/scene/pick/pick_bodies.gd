class_name PickBodies
extends RefCounted
## The desktop's pick shapes (T-260, contract 4): a static body with a trimesh shape under a mesh the user can click, on the physics
## layer [constant LAYER_BIT] only, built from the triangles the mesh's builder kept on the CPU ([MeshFaces]), so a pick asks the
## backend nothing. A body is made the first time a ray comes near its mesh ([method ensure]), not when the mesh arrives: a long corridor
## costs no shape until it is pointed at.
##
## The body is the mesh node's child with an identity transform, so it follows the node when [Origin] re-places it. The scene tree
## hands a moved body's transform to the physics server only when it flushes, once a frame, so [method sync] gives it at once: after
## the body is made and after an origin shift, a ray cast the same frame meets the body where its mesh is drawn.
##
## The face soup keeps the mesh's triangle order, so the `face_index` of a hit names the mesh's triangle `face_index`: indices
## `3 · face_index` to `3 · face_index + 2`.

## The physics layer of the pick bodies: layer 21, which nothing else in the app uses (VR's pointing bodies are on layer 20).
const LAYER_BIT := 1 << 20
const BODY_NAME := &"PickBody"
## How many bodies one cast looks through, nearest first, for one that is visible and accepted.
const MAX_HITS := 8


## The pick body under `node`, made from `mesh`'s kept triangles the first time; null when the mesh kept none. `meta` goes on the
## body as metadata (`kind`, and what the owner needs to name the hit).
static func ensure(node: Node3D, mesh: Mesh, meta: Dictionary) -> StaticBody3D:
	var body := node.get_node_or_null(NodePath(BODY_NAME)) as StaticBody3D
	if body != null:
		return body
	var faces := faces_of(mesh)
	if faces.is_empty():
		return null
	body = StaticBody3D.new()
	body.name = BODY_NAME
	body.collision_layer = LAYER_BIT
	body.collision_mask = 0
	for key: String in meta:
		body.set_meta(StringName(key), meta[key])
	body.set_meta(&"owner_node", node)
	var shape := ConcavePolygonShape3D.new()
	shape.backface_collision = true
	shape.set_faces(faces)
	var holder := CollisionShape3D.new()
	holder.shape = shape
	body.add_child(holder)
	node.add_child(body)
	sync(body)
	return body


## The triangle soup of `mesh`'s kept triangles, in the mesh's own frame and the mesh's triangle order.
static func faces_of(mesh: Mesh) -> PackedVector3Array:
	var faces := PackedVector3Array()
	for kept: Array in MeshFaces.kept(mesh):
		var vertices: PackedVector3Array = kept[0]
		var indices: PackedInt32Array = kept[1] if kept[1] != null else PackedInt32Array()
		var count := indices.size() if not indices.is_empty() else vertices.size()
		count -= count % 3
		var at := faces.size()
		faces.resize(at + count)
		if indices.is_empty():
			for i in count:
				faces[at + i] = vertices[i]
		else:
			for i in count:
				faces[at + i] = vertices[indices[i]]
	return faces


## Gives the physics server `body`'s transform now, rather than at the tree's next flush.
static func sync(body: StaticBody3D) -> void:
	if body != null and is_instance_valid(body) and body.is_inside_tree():
		PhysicsServer3D.body_set_state(body.get_rid(), PhysicsServer3D.BODY_STATE_TRANSFORM, body.global_transform)


## Syncs every pick body at or under `root` (after an origin shift).
static func sync_under(root: Node) -> void:
	if root is StaticBody3D and root.name == BODY_NAME:
		sync(root as StaticBody3D)
		return
	for child in root.get_children():
		sync_under(child)


## Whether the ray from `from` along `direction` meets `node`'s mesh's bounds (global space) before `max_t`: which meshes are worth a body.
static func ray_meets(node: Node3D, mesh: Mesh, from: Vector3, direction: Vector3, max_t: float) -> bool:
	if mesh == null or not node.is_inside_tree():
		return false
	var box := node.global_transform * mesh.get_aabb()
	box = box.grow(0.5)
	if box.has_point(from):
		return true
	var hit: Variant = box.intersects_ray(from, direction)
	return hit != null and from.distance_to(hit as Vector3) <= max_t


## The hits of the ray from `from` along `direction` (global space, `direction` need not be unit) on the pick layer, nearest first, up
## to `max_t` and [constant MAX_HITS]: each `{collider, position, normal, face_index, t}`. `accept` is `(body: StaticBody3D) -> bool`:
## a body it refuses is passed through (one of another owner, or a hidden one).
static func cast_all(world: World3D, from: Vector3, direction: Vector3, max_t: float, accept: Callable) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	if world == null or direction.length_squared() == 0.0:
		return found
	var unit := direction.normalized()
	var to := from + unit * max_t
	var exclude: Array[RID] = []
	var space := world.direct_space_state
	for i in MAX_HITS:
		var query := PhysicsRayQueryParameters3D.create(from, to, LAYER_BIT, exclude)
		query.hit_back_faces = true
		query.collide_with_areas = false
		var hit := space.intersect_ray(query)
		if hit.is_empty():
			break
		var body := hit["collider"] as StaticBody3D
		exclude.append(hit["rid"])
		if body == null or not accept.call(body):
			continue
		found.append({"collider": body, "position": hit["position"], "normal": hit["normal"], "face_index": int(hit.get("face_index", -1)),
			"t": from.distance_to(hit["position"])})
	return found

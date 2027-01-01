class_name CableMeshes
extends Node3D
## The cable routes and the cables in the 3D view (T-282, contract 4), from one `cable.scene`: the backend's triangles, float32 in Godot
## axes relative to each group's origin, each group placed through [Origin]. Nothing is computed here.
##
## Troughs and poles are above the ground and always shown. The trenches, the pipes and the cables lie in it: they are drawn over the
## terrain, without a depth test, while the Cables layer is on or the view is in X-ray ([method underground_shown]). The trenches are a
## translucent band, and a cable has its system's colour, with a one-pixel line through its middle that stays visible from far away.
##
## Inside the train they are left out, since they would lie over the desk and the walls ([method set_inside_train]).
##
## Every group of one kind and system shares a material, and a group fades out past [constant FAR_M] (the lines past [constant LINE_FAR_M]),
## both by the drawing distance ([method DrawDistance.limit], T-340).

const LAYER_ID := "cables"
const ABOVE: Array[String] = ["trough", "pole"]
const CONCRETE := Color(0.66, 0.65, 0.62)
const TIMBER := Color(0.42, 0.33, 0.25)
const TRENCH := Color(0.86, 0.68, 0.38, 0.32)
const PIPE := Color(0.45, 0.47, 0.5, 0.6)
const FAR_M := 1500.0
const LINE_FAR_M := 6000.0
const FADE_M := 100.0
const RANGE_META := &"cable_range"

var _request := Callable()
var _above := Node3D.new()
var _below := Node3D.new()
var _materials := {}
var _wanted := false
var _inside_train := false
var _generation := 0
var _in_flight := 0
var _groups: Array = []
var _triangles := {}
var _pick_meshes := {}  # F435: mesh instance -> its TriangleMesh, made on the first ray near it


func _init() -> void:
	name = "CableMeshes"
	add_to_group(DrawDistance.FOLLOWERS)
	_above.name = "Above"
	_below.name = "Underground"
	add_child(_above)
	add_child(_below)
	_below.visible = false


## `request` is `(method, params) -> IpcEnvelope`.
func set_request(request: Callable) -> void:
	_request = request


## Coroutine. Reads `cable.scene` and draws it in place of the scene before.
func refresh() -> void:
	if not _request.is_valid():
		return
	_generation += 1
	var generation := _generation
	_in_flight += 1
	var envelope: IpcEnvelope = await _request.call("cable.scene", {})
	_in_flight -= 1
	if not is_instance_valid(self) or generation != _generation or envelope == null or envelope.type != "res":
		return
	show_scene(envelope.result.get("groups", []) as Array, envelope.blobs)


## Draws the groups of a `cable.scene` reply with its blobs.
func show_scene(groups: Array, blobs: Dictionary) -> void:
	clear()
	_groups = groups
	for index in groups.size():
		var group: Dictionary = groups[index]
		var mesh := mesh_of(group, blobs, index)
		if mesh == null:
			continue
		var kind := String(group.get("kind", ""))
		var instance := MeshInstance3D.new()
		instance.name = "%s_%d" % [kind, index]
		instance.mesh = mesh
		instance.material_override = material_of(kind, String(group.get("system", "")))
		instance.set_meta(RANGE_META, LINE_FAR_M if kind == "cable_lines" else FAR_M)
		instance.visibility_range_end = DrawDistance.limit(instance.get_meta(RANGE_META))
		instance.visibility_range_end_margin = FADE_M
		var above := ABOVE.has(kind)
		if not above:
			instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		(_above if above else _below).add_child(instance)
		Origin.place(instance, Origin.anchor_of(group.get("origin", [0.0, 0.0, 0.0])))
		if kind != "cable_lines":
			instance.set_meta(&"route_id", String(group.get("route_id", "")))
		@warning_ignore("integer_division")
		_triangles[kind] = int(_triangles.get(kind, 0)) + int(group.get("index_count", 0)) / 3


## The mesh of group `index`, or null when it has none.
static func mesh_of(group: Dictionary, blobs: Dictionary, index: int) -> ArrayMesh:
	var vertices: PackedVector3Array = blobs.get("vertices_%d" % index, PackedVector3Array())
	if vertices.is_empty():
		return null
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	var mesh := ArrayMesh.new()
	if String(group.get("kind", "")) == "cable_lines":
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arrays)
		return mesh
	var normals: PackedVector3Array = blobs.get("normals_%d" % index, PackedVector3Array())
	var indices: PackedInt32Array = blobs.get("indices_%d" % index, PackedInt32Array())
	if indices.is_empty() or normals.size() != vertices.size():
		return null
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_INDEX] = indices
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


## The shared material of a kind; a cable's is its system's.
func material_of(kind: String, system: String) -> StandardMaterial3D:
	var key := "%s/%s" % [kind, system]
	if _materials.has(key):
		return _materials[key]
	var material := StandardMaterial3D.new()
	match kind:
		"trough":
			material.albedo_color = CONCRETE
			material.roughness = 0.9
		"pole":
			material.albedo_color = TIMBER
			material.roughness = 0.9
		_:
			material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			material.no_depth_test = true
			material.cull_mode = BaseMaterial3D.CULL_DISABLED
			material.albedo_color = {"trench": TRENCH, "pipe": PIPE}.get(kind, CableText.colour(system))
			material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			material.render_priority = {"trench": 1, "pipe": 2}.get(kind, 3)
	_materials[key] = material
	return material


## Gives the groups their end range for the present drawing distance (T-340).
func follow_draw_distance() -> void:
	for parent: Node3D in [_above, _below]:
		for instance: MeshInstance3D in parent.get_children():
			instance.visibility_range_end = DrawDistance.limit(float(instance.get_meta(RANGE_META)))


## Shows or hides what lies in the ground.
func set_underground(shown: bool) -> void:
	_wanted = shown
	_below.visible = _wanted and not _inside_train


## Whether the view is taken inside the train: what is drawn without a depth test is left out there, and is as it was after it.
func set_inside_train(inside: bool) -> void:
	_inside_train = inside
	_below.visible = _wanted and not _inside_train


## The box of what is drawn of the route `route_id`, in render space, or an empty one.
func bounds_of(route_id: String) -> AABB:
	var box := AABB()
	for parent: Node3D in [_above, _below]:
		for instance: MeshInstance3D in parent.get_children():
			if instance.get_meta(&"route_id", "") != route_id:
				continue
			var part := instance.global_transform * instance.mesh.get_aabb()
			box = box.merge(part) if box.has_surface() else part
	return box


func underground_shown() -> bool:
	return _below.visible


func groups() -> Array:
	return _groups


## The triangles drawn, by kind.
func triangles() -> Dictionary:
	return _triangles


func clear() -> void:
	for parent: Node3D in [_above, _below]:
		for child in parent.get_children():
			parent.remove_child(child)
			child.free()
	_groups = []
	_triangles.clear()
	_pick_meshes.clear()


## The route the ray from `from` along `direction` (render space) meets first: `{id, t, on_top}`, or `{}` (F435). `on_top` says that it
## lies in the ground and is drawn over what is above it, so nothing hides it: such a route is met before one above the ground.
func pick_ray(from: Vector3, direction: Vector3) -> Dictionary:
	for parent: Node3D in [_below, _above]:
		var best := {}
		if not parent.is_visible_in_tree():
			continue
		for instance: MeshInstance3D in parent.get_children():
			if not instance.has_meta(&"route_id"):
				continue
			var t := _hit_t(instance, from, direction.normalized())
			if t <= DrawDistance.limit(FAR_M) and (best.is_empty() or t < float(best["t"])):
				best = {"id": String(instance.get_meta(&"route_id")), "t": t, "on_top": parent == _below}
		if not best.is_empty():
			return best
	return {}


func _hit_t(instance: MeshInstance3D, from: Vector3, direction: Vector3) -> float:
	var placed := instance.global_transform
	var inverse := placed.affine_inverse()
	var local_from := inverse * from
	var local_direction := (inverse.basis * direction).normalized()
	var box := instance.mesh.get_aabb().grow(0.01)
	if not box.has_point(local_from) and box.intersects_ray(local_from, local_direction) == null:
		return INF
	if not _pick_meshes.has(instance):
		_pick_meshes[instance] = instance.mesh.generate_triangle_mesh()
	var triangles: TriangleMesh = _pick_meshes[instance]
	var hit := triangles.intersect_ray(local_from, local_direction) if triangles != null else {}
	return from.distance_to(placed * (hit["position"] as Vector3)) if not hit.is_empty() else INF


## True when no `cable.scene` is in flight ([ViewSettle]).
func settled() -> bool:
	return _in_flight == 0


func settle_name() -> String:
	return "cables"

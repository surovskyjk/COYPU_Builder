class_name DrainageMeshes
extends Node3D
## The drainage in the 3D view (T-330, contract 4), from one `drainage.scene` or `drainage.preview`: the backend's triangles, float32 in
## Godot axes relative to each group's origin, each group placed through [Origin]. Nothing is computed here.
##
## Ditches, channels, covers, gratings, outfalls and the water in them are open to view and always shown. Trenches, pipes, manholes and
## the arrows of the flow belong to the Drainage layer: they are drawn over the terrain, without a depth test, while the layer is on or
## the view is in X-ray ([method underground_shown]). Every group of one kind shares a material, and a group fades out past
## [constant FAR_M] by the drawing distance ([method DrawDistance.limit], T-340).
##
## Inside the train nothing of that is drawn, nor the ghost or the mark of the selection, since they would lie over the desk and the walls
## ([method set_inside_train]).
##
## A group holds the elements of a tile one after the other; [method pick_ray] reads the element of the triangle a ray meets, and
## [method highlight] draws the selected element again in the selection's colour.

const LAYER_ID := "drainage"
const OPEN_KINDS: Array[String] = ["ditch", "lining", "channel", "cover", "grating", "outfall", "bore", "flow"]
const NOT_PICKED: Array[String] = ["arrow", "trench"]
const FAR_M := 1500.0
const FADE_M := 100.0
const GHOST := Color(0.35, 0.75, 1.0, 0.55)
const HIGHLIGHT := Color(1.0, 0.72, 0.1, 0.6)
const GHOST_PRIORITY := 5
const HIGHLIGHT_PRIORITY := 6
## The colours of what lies open: earth, concrete, iron and water.
const OPEN_COLOURS := {
	"ditch": Color(0.36, 0.42, 0.24), "lining": Color(0.66, 0.65, 0.62), "channel": Color(0.66, 0.65, 0.62), "cover": Color(0.56, 0.56, 0.54),
	"grating": Color(0.2, 0.21, 0.22), "outfall": Color(0.7, 0.69, 0.66), "bore": Color(0.06, 0.06, 0.07), "flow": Color(0.2, 0.45, 0.62),
}
## Those of what lies in the ground: water engineering's blue for the pipes, a green for the drains, and the arrows over them.
const BURIED_COLOURS := {
	"trench": Color(0.8, 0.66, 0.42, 0.22), "pipe": Color(0.12, 0.42, 0.85, 0.9), "drain": Color(0.05, 0.62, 0.55, 0.9),
	"manhole": Color(0.55, 0.6, 0.68, 0.8), "inlet": Color(0.55, 0.6, 0.68, 0.8), "soakaway": Color(0.3, 0.6, 0.75, 0.6),
	"arrow": Color(1.0, 1.0, 1.0, 0.95),
}
const BURIED_PRIORITY := {"trench": 1, "soakaway": 2, "drain": 2, "pipe": 2, "manhole": 3, "inlet": 3, "arrow": 4}

var _request := Callable()
var _above := Node3D.new()
var _below := Node3D.new()
var _ghost := Node3D.new()
var _marked := Node3D.new()
var _materials := {}
var _wanted := false
var _inside_train := false
var _generation := 0
var _in_flight := 0
var _groups: Array = []
var _blobs := {}
var _marked_id := ""
var _pick_meshes := {}  # mesh instance -> its TriangleMesh, made on the first ray near it


func _init() -> void:
	name = "DrainageMeshes"
	add_to_group(DrawDistance.FOLLOWERS)
	_above.name = "Above"
	_below.name = "Underground"
	_ghost.name = "Ghost"
	_marked.name = "Marked"
	for part: Node3D in [_above, _below, _ghost, _marked]:
		add_child(part)
	_below.visible = false


## `request` is `(method, params) -> IpcEnvelope`.
func set_request(request: Callable) -> void:
	_request = request


## Coroutine. Reads `drainage.scene` and draws it in place of the scene before.
func refresh() -> void:
	if not _request.is_valid():
		return
	_generation += 1
	var generation := _generation
	_in_flight += 1
	var envelope: IpcEnvelope = await _request.call("drainage.scene", {})
	_in_flight -= 1
	if not is_instance_valid(self) or generation != _generation or envelope == null or envelope.type != "res":
		return
	show_scene(envelope.result.get("groups", []) as Array, envelope.blobs)


## Draws the groups of a `drainage.scene` reply with its blobs.
func show_scene(groups: Array, blobs: Dictionary) -> void:
	_clear_scene()
	_groups = groups
	_blobs = blobs
	for index in groups.size():
		var group: Dictionary = groups[index]
		var kind := String(group.get("kind", ""))
		var open := OPEN_KINDS.has(kind)
		var instance := _instance(group, blobs, index, material_of(kind))
		if instance == null:
			continue
		if not open:
			instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		(_above if open else _below).add_child(instance)
		Origin.place(instance, Origin.anchor_of(group["origin"]))
		if kind not in NOT_PICKED:
			instance.set_meta(&"elements", group.get("elements", []))
	highlight(_marked_id)


## Draws the groups of a `drainage.preview` reply as the ghost; with none it clears it.
func show_ghost(groups: Array, blobs: Dictionary) -> void:
	_empty(_ghost)
	for index in groups.size():
		var group: Dictionary = groups[index]
		if String(group.get("kind", "")) == "trench":
			continue
		var instance := _instance(group, blobs, index, _overlay("ghost", GHOST, GHOST_PRIORITY))
		if instance == null:
			continue
		instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_ghost.add_child(instance)
		Origin.place(instance, Origin.anchor_of(group["origin"]))


func clear_ghost() -> void:
	_empty(_ghost)


func ghost_shown() -> bool:
	return _ghost.get_child_count() > 0


## Draws the element `id` again in the selection's colour, over everything; an empty id clears it.
func highlight(id: String) -> void:
	_marked_id = id
	_empty(_marked)
	if id.is_empty():
		return
	for index in _groups.size():
		var group: Dictionary = _groups[index]
		if String(group.get("kind", "")) in NOT_PICKED:
			continue
		for element: Dictionary in group.get("elements", []):
			if String(element["id"]) != id:
				continue
			var mesh := mesh_of(_blobs, index, int(element["first_index"]), int(element["index_count"]))
			if mesh == null:
				continue
			var instance := MeshInstance3D.new()
			instance.mesh = mesh
			instance.material_override = _overlay("highlight", HIGHLIGHT, HIGHLIGHT_PRIORITY)
			instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			_marked.add_child(instance)
			Origin.place(instance, Origin.anchor_of(group["origin"]))


func highlighted() -> bool:
	return _marked.get_child_count() > 0


func _instance(group: Dictionary, blobs: Dictionary, index: int, material: Material) -> MeshInstance3D:
	var mesh := mesh_of(blobs, index)
	if mesh == null:
		return null
	var instance := MeshInstance3D.new()
	instance.name = "%s_%d" % [group.get("kind", ""), index]
	instance.mesh = mesh
	instance.material_override = material
	instance.visibility_range_end = DrawDistance.limit(FAR_M)
	instance.visibility_range_end_margin = FADE_M
	return instance


## The mesh of group `index`, or of `count` of its indices from `first` on; null when it has none.
static func mesh_of(blobs: Dictionary, index: int, first := 0, count := -1) -> ArrayMesh:
	var vertices: PackedVector3Array = blobs.get("vertices_%d" % index, PackedVector3Array())
	var normals: PackedVector3Array = blobs.get("normals_%d" % index, PackedVector3Array())
	var indices: PackedInt32Array = blobs.get("indices_%d" % index, PackedInt32Array())
	if count >= 0:
		indices = indices.slice(first, first + count)
	if vertices.is_empty() or indices.is_empty() or normals.size() != vertices.size():
		return null
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


## The shared material of a kind.
func material_of(kind: String) -> StandardMaterial3D:
	if BURIED_COLOURS.has(kind):
		return _overlay(kind, BURIED_COLOURS[kind], BURIED_PRIORITY[kind])
	if not _materials.has(kind):
		var material := StandardMaterial3D.new()
		material.albedo_color = OPEN_COLOURS.get(kind, Color.GRAY)
		material.roughness = 0.15 if kind == "flow" else 0.9
		_materials[kind] = material
	return _materials[kind]


## A translucent material over the terrain, shaded a little so a pipe reads as round.
func _overlay(key: String, colour: Color, priority: int) -> StandardMaterial3D:
	if not _materials.has(key):
		var material := StandardMaterial3D.new()
		material.no_depth_test = true
		material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		material.albedo_color = colour
		material.render_priority = priority
		material.roughness = 0.8
		material.emission_enabled = true
		material.emission = Color(colour, 1.0)
		material.emission_energy_multiplier = 0.45
		if key in ["arrow", "ghost", "highlight", "trench"]:
			material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			material.emission_enabled = false
		_materials[key] = material
	return _materials[key]


## Gives the groups their end range for the present drawing distance (T-340).
func follow_draw_distance() -> void:
	for parent: Node3D in [_above, _below, _ghost]:
		for instance: MeshInstance3D in parent.get_children():
			instance.visibility_range_end = DrawDistance.limit(FAR_M)


## Shows or hides what lies in the ground.
func set_underground(shown: bool) -> void:
	_wanted = shown
	_show_overlays()


## Whether the view is taken inside the train: what is drawn without a depth test is left out there, and is as it was after it.
func set_inside_train(inside: bool) -> void:
	_inside_train = inside
	_show_overlays()


func _show_overlays() -> void:
	_below.visible = _wanted and not _inside_train
	_ghost.visible = not _inside_train
	_marked.visible = not _inside_train


func underground_shown() -> bool:
	return _below.visible


func groups() -> Array:
	return _groups


func clear() -> void:
	_generation += 1  # a scene still on its way is of the project or the network before
	_clear_scene()
	_empty(_ghost)
	_empty(_marked)
	_marked_id = ""


func _clear_scene() -> void:
	_empty(_above)
	_empty(_below)
	_groups = []
	_blobs = {}
	_pick_meshes.clear()


static func _empty(parent: Node3D) -> void:
	for child in parent.get_children():
		parent.remove_child(child)
		child.free()


## The element the ray from `from` along `direction` (render space) meets first: `{id, t, at, on_top}`, or `{}`. `on_top` says that it
## lies in the ground and is drawn over what is above it, so nothing hides it: such an element is met before one open to view.
func pick_ray(from: Vector3, direction: Vector3) -> Dictionary:
	for parent: Node3D in [_below, _above]:
		var best := {}
		if not parent.is_visible_in_tree():
			continue
		for instance: MeshInstance3D in parent.get_children():
			if not instance.has_meta(&"elements"):
				continue
			var hit := _hit(instance, from, direction.normalized())
			if not hit.is_empty() and float(hit["t"]) <= DrawDistance.limit(FAR_M) and (best.is_empty() or float(hit["t"]) < float(best["t"])):
				best = hit
				best["on_top"] = parent == _below
		if not best.is_empty():
			return best
	return {}


func _hit(instance: MeshInstance3D, from: Vector3, direction: Vector3) -> Dictionary:
	var placed := instance.global_transform
	var inverse := placed.affine_inverse()
	var local_from := inverse * from
	var local_direction := (inverse.basis * direction).normalized()
	var box := instance.mesh.get_aabb().grow(0.01)
	if not box.has_point(local_from) and box.intersects_ray(local_from, local_direction) == null:
		return {}
	if not _pick_meshes.has(instance):
		_pick_meshes[instance] = instance.mesh.generate_triangle_mesh()
	var triangles: TriangleMesh = _pick_meshes[instance]
	var hit := triangles.intersect_ray(local_from, local_direction) if triangles != null else {}
	if hit.is_empty():
		return {}
	var id := element_at(instance.get_meta(&"elements"), int(hit["face_index"]))
	var at := placed * (hit["position"] as Vector3)
	return {} if id.is_empty() else {"id": id, "t": from.distance_to(at), "at": at}


## The id of the element that owns the triangle `face` of its group.
static func element_at(elements: Array, face: int) -> String:
	var low := 0
	var high := elements.size()
	while low < high:
		@warning_ignore("integer_division")
		var middle := (low + high) / 2
		var element: Dictionary = elements[middle]
		if face * 3 < int(element["first_index"]):
			high = middle
		elif face * 3 >= int(element["first_index"]) + int(element["index_count"]):
			low = middle + 1
		else:
			return String(element["id"])
	return ""


## True when no `drainage.scene` is in flight ([ViewSettle]).
func settled() -> bool:
	return _in_flight == 0


func settle_name() -> String:
	return "drainage"

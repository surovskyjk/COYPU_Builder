class_name XrTableCut
extends RefCounted
## Ends the model at the table's edge, or at the circle of the drawing distance (T-340).
##
## What the world draws is known in parts: each node placed through [Origin] with all it draws, and each drawn node that hangs under none. A
## part whose bounding circle lies outside the cut is hidden, the others are drawn with the cut in their shaders ([XrTableCutShaders]),
## which costs the same for a part inside as leaving it out would. Parts that come while the table is in use are taken up in the frame they
## come, before they are drawn, and all are looked over again a slice at a time, for a mesh or a material that was changed.
##
## A [ShaderMaterial] keeps its values and is only given another shader in the renderer. A [BaseMaterial3D] gets a twin, which the renderer
## draws in its place on each instance; the nodes' own properties are never written, so [method end] gives back exactly what was there.
## A text ([Label3D]) cannot be cut: it shows whole while its anchor is on the table.

## A slice of the parts looked over again, once in [constant SWEEP_S].
const SWEEP_PARTS := 8
const SWEEP_S := 0.25


## One part: a placed node, or a drawn one under none.
class Part:
	extends RefCounted
	var node: Node3D
	var loose := false  # its bounds are not known to hold: never hidden
	var drawn: Array[GeometryInstance3D] = []
	var overrides: Array[Material] = []  # each drawn node's own material as it was last seen
	var labels: Array[GeometryInstance3D] = []
	var centre := Vector3.ZERO  # of the bounding circle, in the node's frame
	var radius := 0.0


var _active := false
var _world: Node3D
var _skip: Node
var _roots: Array[Node3D] = []
var _parts := {}  # node's instance id -> Part
var _coming: Array[Node] = []
var _tree: SceneTree
var _middle := Vector3.ZERO
var _way := Vector2.RIGHT
var _half := Vector2.ONE
var _radius := INF
var _hidden := {}  # instance id -> node this hid
var _dark := {}  # a label's instance id -> its layers
var _swapped := {}  # material's instance id -> its WeakRef, whose shader has the cut now
var _twins := {}  # material's instance id -> [WeakRef, its twin]
var _meshes := {}  # id -> WeakRef of a multimesh's mesh whose surfaces draw their twins
var _touched := {}  # the instance ids of the drawn nodes given a twin
var _since_sweep := 0.0
var _next_sweep := 0


func is_active() -> bool:
	return _active


func hidden_count() -> int:
	return _hidden.size()


## The parts known, and how many of them show.
func counts() -> Dictionary:
	return {"parts": _parts.size(), "hidden": _hidden.size(), "swapped": _swapped.size(), "twins": _twins.size()}


## Starts to cut what is drawn under `roots` (the world node and the layers beside it), except under `skip` (the rig).
func begin(world: Node3D, roots: Array[Node3D], skip: Node) -> void:
	end()
	_active = true
	_world = world
	_skip = skip
	_tree = world.get_tree() if world.is_inside_tree() else null
	if _tree != null:
		_tree.node_added.connect(_on_node_added)
	for root in roots:
		add_root(root)


## Another layer beside the world node.
func add_root(root: Node3D) -> void:
	if not _active or _roots.has(root):
		return
	_roots.append(root)
	_gather(root)


## Shows everything again, with its own materials.
func end() -> void:
	if not _active:
		return
	_active = false
	if _tree != null and _tree.node_added.is_connected(_on_node_added):
		_tree.node_added.disconnect(_on_node_added)
	for node: Variant in _hidden.values():
		if is_instance_valid(node):
			(node as Node3D).visible = true
	for id: int in _dark:
		var label := instance_from_id(id) as GeometryInstance3D
		if label != null:
			label.layers = _dark[id]
	for id: int in _touched:
		var drawn := instance_from_id(id) as GeometryInstance3D
		if drawn != null:
			_give_back(drawn)
	for held: WeakRef in _meshes.values():
		var mesh := held.get_ref() as Mesh
		if mesh != null:
			for surface in mesh.get_surface_count():
				RenderingServer.mesh_surface_set_material(mesh.get_rid(), surface, _rid_of(mesh.surface_get_material(surface)))
	for held: WeakRef in _swapped.values():
		var material := held.get_ref() as ShaderMaterial
		if material != null and material.shader != null:
			RenderingServer.material_set_shader(material.get_rid(), material.shader.get_rid())
	for kept: Variant in [_hidden, _dark, _touched, _swapped, _twins, _meshes, _parts, _coming, _roots]:
		kept.clear()
	_world = null
	_tree = null


## The table's middle in the room, the way of its long side in plan, half its sides ([constant XrTableCutShaders.NO_EDGE_M] for a model
## that ends at the circle alone) and the circle's radius, all in metres of the room.
func place(middle: Vector3, way: Vector2, half: Vector2, radius_m: float) -> void:
	_middle = middle
	_way = way
	_half = half
	_radius = radius_m
	XrTableCutShaders.place(middle, way, half, radius_m)


## How far the point `at` (the room) lies inside the cut in plan; negative outside. The twin of the shader's test.
func inside(at: Vector3) -> float:
	var off := Vector2(at.x - _middle.x, at.z - _middle.z)
	var along := absf(off.dot(_way))
	var across := absf(off.dot(Vector2(-_way.y, _way.x)))
	return minf(minf(_half.x - along, _half.y - across), _radius - off.length())


## The part of the ray from `from` along the unit vector `ray` (the room) that lies over the table: from and to, in metres; a `to` that is
## not after `from` means that the ray misses it.
func span_of(from: Vector3, ray: Vector3) -> Vector2:
	var off := Vector2(from.x - _middle.x, from.z - _middle.z)
	var way := Vector2(ray.x, ray.z)
	var span := Vector2(0.0, INF)
	for side: Array in [[_way, _half.x], [Vector2(-_way.y, _way.x), _half.y]]:
		var at := off.dot(side[0])
		var speed := way.dot(side[0])
		var half: float = side[1]
		if absf(speed) < 1.0e-9:
			if absf(at) > half:
				return Vector2.ZERO
			continue
		var a := (-half - at) / speed
		var b := (half - at) / speed
		span = Vector2(maxf(span.x, minf(a, b)), minf(span.y, maxf(a, b)))
	if is_finite(_radius):
		var a := way.length_squared()
		var b := off.dot(way)
		var c := off.length_squared() - _radius * _radius
		if a < 1.0e-12:
			return span if c <= 0.0 else Vector2.ZERO
		var root := b * b - a * c
		if root <= 0.0:
			return Vector2.ZERO
		span = Vector2(maxf(span.x, (-b - sqrt(root)) / a), minf(span.y, (-b + sqrt(root)) / a))
	return span if span.y > span.x else Vector2.ZERO


## One frame: what came is taken up, what is off the table is hidden, and what came back shows again.
func update(delta: float) -> void:
	if not _active:
		return
	_take_coming()
	_since_sweep += delta
	if _since_sweep >= SWEEP_S:
		_since_sweep = 0.0
		_sweep()
	var to_room := _world.transform
	var scale := to_room.basis.x.length()
	for id: int in _parts.keys():
		var part: Part = _parts[id]
		if not is_instance_valid(part.node):
			_parts.erase(id)
			_hidden.erase(id)
			continue
		if part.loose:
			_watch(part)
			continue
		var margin := inside(to_room * (part.node.transform * part.centre))
		var reach := part.radius * scale
		if margin < -reach:
			if part.node.visible:
				part.node.visible = false
				_hidden[id] = part.node
			continue
		if _hidden.has(id):
			_hidden.erase(id)
			part.node.visible = true
		if part.node.visible:
			_watch(part)


## What may change from frame to frame on a part that shows: a drawn node's own material, and where a text stands.
func _watch(part: Part) -> void:
	for index in part.drawn.size():
		var drawn := part.drawn[index]
		if is_instance_valid(drawn) and drawn.material_override != part.overrides[index]:
			part.overrides[index] = drawn.material_override
			_cut(drawn)
	for label in part.labels:
		if is_instance_valid(label):
			_show_label(label, inside(label.global_position) >= 0.0)


func _show_label(label: GeometryInstance3D, shown: bool) -> void:
	var id := label.get_instance_id()
	if shown and _dark.has(id):
		label.layers = _dark[id]
		_dark.erase(id)
	elif not shown and not _dark.has(id):
		_dark[id] = label.layers
		label.layers = 0


func _on_node_added(node: Node) -> void:
	if node is GeometryInstance3D:
		_coming.append(node)


func _take_coming() -> void:
	if _coming.is_empty():
		return
	var taken := _coming
	_coming = []
	for node: Variant in taken:
		if is_instance_valid(node) and (node as Node).is_inside_tree() and _is_ours(node):
			_take(node)


func _is_ours(node: Node) -> bool:
	if _skip != null and (_skip == node or _skip.is_ancestor_of(node)):
		return false
	return _roots.any(func(root: Variant) -> bool: return is_instance_valid(root) and (root as Node).is_ancestor_of(node))


func _gather(node: Node) -> void:
	for child in node.get_children():
		if child == _skip:
			continue
		if child is GeometryInstance3D:
			_take(child)
		_gather(child)


## Puts the drawn node `drawn` in its part, and cuts it.
func _take(drawn: GeometryInstance3D) -> void:
	var owner: Node3D = null
	var above: Node = drawn
	while above != null and not _roots.has(above):
		if above is Node3D and Origin.is_placed(above):
			owner = above
		above = above.get_parent()
	var holder := owner if owner != null else drawn as Node3D
	var id := holder.get_instance_id()
	if not _parts.has(id):
		var made := Part.new()
		made.node = holder
		made.loose = owner == null
		_parts[id] = made
	var part: Part = _parts[id]
	if drawn is Label3D or drawn is Sprite3D:
		if not part.labels.has(drawn):
			part.labels.append(drawn)
		return
	if not part.drawn.has(drawn):
		part.drawn.append(drawn)
		part.overrides.append(drawn.material_override)
	_measure(part)
	_cut(drawn)


## The circle, in plan and in the part's own frame, round all it draws.
func _measure(part: Part) -> void:
	if part.loose:
		return
	var box := AABB()
	var first := true
	var back := part.node.global_transform.affine_inverse()
	for drawn in part.drawn:
		if not is_instance_valid(drawn) or not drawn.is_inside_tree():
			continue
		var own := back * drawn.global_transform * drawn.get_aabb()
		box = own if first else box.merge(own)
		first = false
	part.centre = box.get_center()
	part.radius = box.size.length() * 0.5


## Looks some of the parts over again.
func _sweep() -> void:
	var ids := _parts.keys()
	if ids.is_empty():
		return
	for step in ceili(ids.size() / float(SWEEP_PARTS)):
		_next_sweep = (_next_sweep + 1) % ids.size()
		var part: Part = _parts[ids[_next_sweep]]
		if not is_instance_valid(part.node):
			continue
		for index in range(part.drawn.size() - 1, -1, -1):
			if not is_instance_valid(part.drawn[index]):
				part.drawn.remove_at(index)
				part.overrides.remove_at(index)
		part.labels = part.labels.filter(func(label: Variant) -> bool: return is_instance_valid(label))
		_measure(part)
		for drawn in part.drawn:
			_cut(drawn)
	for kept: Dictionary in [_swapped, _twins, _meshes]:
		for id: int in kept.keys():
			var held: WeakRef = kept[id][0] if kept[id] is Array else kept[id]
			if held.get_ref() == null:
				kept.erase(id)


## Draws what `drawn` draws with the cut: the renderer's own record of its materials changes, not the node's.
func _cut(drawn: GeometryInstance3D) -> void:
	var instance := drawn.get_instance()
	if drawn.material_overlay != null:
		var over := _cut_material(drawn.material_overlay)
		if over != null:
			RenderingServer.instance_geometry_set_material_overlay(instance, over.get_rid())
			_touched[drawn.get_instance_id()] = true
	var mesh := mesh_of(drawn)
	if drawn.material_override != null or mesh == null:
		var twin := _cut_material(drawn.material_override) if drawn.material_override != null else null
		if twin != null:
			RenderingServer.instance_geometry_set_material_override(instance, twin.get_rid())
			_touched[drawn.get_instance_id()] = true
		return
	for surface in mesh.get_surface_count():
		var own := surface_material(drawn, mesh, surface)
		var twin := _cut_material(own if own != null else _bare())
		if twin != null and drawn is MultiMeshInstance3D:  # the renderer keeps no surface override for these: the shared mesh takes it
			RenderingServer.mesh_surface_set_material(mesh.get_rid(), surface, twin.get_rid())
			_meshes[mesh.get_instance_id()] = weakref(mesh)
		elif twin != null:
			RenderingServer.instance_set_surface_override_material(instance, surface, twin.get_rid())
			_touched[drawn.get_instance_id()] = true


static var _bare_material: StandardMaterial3D


## What the engine draws a surface without a material as.
static func _bare() -> StandardMaterial3D:
	if _bare_material == null:
		_bare_material = StandardMaterial3D.new()
	return _bare_material


static func mesh_of(drawn: GeometryInstance3D) -> Mesh:
	if drawn is MeshInstance3D:
		return (drawn as MeshInstance3D).mesh
	if drawn is MultiMeshInstance3D and (drawn as MultiMeshInstance3D).multimesh != null:
		return (drawn as MultiMeshInstance3D).multimesh.mesh
	return null


static func surface_material(drawn: GeometryInstance3D, mesh: Mesh, surface: int) -> Material:
	if drawn is MeshInstance3D and surface < (drawn as MeshInstance3D).get_surface_override_material_count():
		var own := (drawn as MeshInstance3D).get_surface_override_material(surface)
		if own != null:
			return own
	return mesh.surface_get_material(surface)


## Gives `material` the cut. Returns the twin to draw in its place, or null when it draws itself.
func _cut_material(material: Material) -> ShaderMaterial:
	var id := material.get_instance_id()
	if material is ShaderMaterial:
		var own := (material as ShaderMaterial).shader
		if own != null and own.get_mode() == Shader.MODE_SPATIAL:
			RenderingServer.material_set_shader(material.get_rid(), XrTableCutShaders.variant_of(own).get_rid())
			_swapped[id] = weakref(material)
		return null
	if not material is BaseMaterial3D:
		return null
	if not _twins.has(id):
		_twins[id] = [weakref(material), XrTableCutShaders.standard(material)]
		return _twins[id][1]
	XrTableCutShaders.copy_values(material, _twins[id][1])
	return _twins[id][1]


## The renderer draws `drawn` with the node's own materials again.
static func _give_back(drawn: GeometryInstance3D) -> void:
	var instance := drawn.get_instance()
	RenderingServer.instance_geometry_set_material_override(instance, _rid_of(drawn.material_override))
	RenderingServer.instance_geometry_set_material_overlay(instance, _rid_of(drawn.material_overlay))
	var mesh := mesh_of(drawn)
	if mesh == null or not drawn is MeshInstance3D:
		return
	for surface in mesh.get_surface_count():
		var own: Material = null
		if surface < (drawn as MeshInstance3D).get_surface_override_material_count():
			own = (drawn as MeshInstance3D).get_surface_override_material(surface)
		RenderingServer.instance_set_surface_override_material(instance, surface, _rid_of(own))


static func _rid_of(material: Material) -> RID:
	return material.get_rid() if material != null else RID()

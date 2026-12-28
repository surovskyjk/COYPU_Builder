class_name XrTableCut
extends RefCounted
## Ends the model at the table's edge, or at the circle of the drawing distance (T-340).
##
## What the world draws is known in parts: each node placed through [Origin] with all it draws, and each drawn node that hangs under none. A
## part whose bounding circle lies outside the cut is not drawn, the others are drawn with the cut in their shaders ([XrTableCutShaders]),
## which costs the same for a part inside as leaving it out would. Parts that come while the table is in use are taken up in the frame they
## come, before they are drawn. A shown part is watched each frame for another mesh or material, and all are looked over again a few a
## frame, for what else was changed and for parts that move by themselves.
##
## A [ShaderMaterial] keeps its values and is only given another shader in the renderer. A [BaseMaterial3D] gets a twin, which the renderer
## draws in its place on each instance; what is off the table gets an empty layer mask in the renderer, which takes its shadow away too.
## The nodes' own properties, their visibility among them, are never written: whoever owns them may change them meanwhile, and [method end]
## gives back exactly what they say. A text ([Label3D]) cannot be cut: it shows whole while its anchor is on the table.

## All parts are looked over again about once in this time, and no more than so many in a frame.
const SWEEP_S := 0.5
const SWEEP_MOST := 48
## A part that moved by itself is looked at each frame until it has stood still for this many.
const STILL_FRAMES := 300


## One part: a placed node, or a drawn one under none.
class Part:
	extends RefCounted
	var node: Node3D
	var loose := false  # its bounds are not known to hold: never hidden
	var drawn: Array[GeometryInstance3D] = []
	var overrides: Array[Material] = []  # each drawn node's own material as it was last seen
	var meshes: Array[Mesh] = []  # and its mesh
	var labels: Array[GeometryInstance3D] = []
	var centre := Vector3.ZERO  # of the bounding circle, in the node's frame
	var radius := INF  # of the circle in the world's metres; INF while the size is not known
	var from := Transform3D.IDENTITY  # where the node stood when the circle was last placed
	var index := 0  # in the order of the parts
	var hidden := false
	var still := 0  # frames since it moved by itself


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
var _hidden := {}  # the index of each part that is not drawn -> it
var _showing := {}  # and of each other one
# By the part's index in the order: the circle's middle in plan in the world node's frame, its radius, and 1 for what is off the table.
var _ats := PackedVector2Array()
var _reaches := PackedFloat32Array()
var _offs := PackedByteArray()
var _movers: Array[Part] = []
var _dirty := true
var _last := []
var _dark := {}  # the instance ids of the texts that are not drawn
var _given := {}  # a drawn node's instance id -> {surface, or -1 and -2 for the override and the overlay -> what it draws}
var _origin := PackedFloat64Array()
var _order: Array = []  # the parts, for the sweep
var _pass := 0
var _swapped := {}  # material's instance id -> [its WeakRef, its own shader], which has the cut in the renderer now
var _twins := {}  # material's instance id -> [WeakRef, its twin, the pass its values were taken in]
var _meshes := {}  # id -> WeakRef of a multimesh's mesh whose surfaces draw their twins
var _next_sweep := 0


func is_active() -> bool:
	return _active


func hidden_count() -> int:
	return _hidden.size()


## Whether the drawn node `drawn` is not drawn now, as it lies off the table.
func is_off(drawn: Node3D) -> bool:
	if _dark.has(drawn.get_instance_id()):
		return true
	return _hidden.values().any(func(part: Part) -> bool: return part.drawn.has(drawn) or part.labels.has(drawn))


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
	for part: Part in _hidden.values():
		_draw(part, true)
	for id: int in _dark:
		var label := instance_from_id(id) as GeometryInstance3D
		if label != null:
			_mask(label, true)
	for id: int in _given:
		var drawn := instance_from_id(id) as GeometryInstance3D
		if drawn != null:
			_give_back(drawn)
	for held: WeakRef in _meshes.values():
		var mesh := held.get_ref() as Mesh
		if mesh != null:
			for surface in mesh.get_surface_count():
				RenderingServer.mesh_surface_set_material(mesh.get_rid(), surface, _rid_of(mesh.surface_get_material(surface)))
	for held: Array in _swapped.values():
		var material := (held[0] as WeakRef).get_ref() as ShaderMaterial
		if material != null and material.shader != null:
			RenderingServer.material_set_shader(material.get_rid(), material.shader.get_rid())
	_clear_order()
	for kept: Variant in [_dark, _given, _swapped, _twins, _meshes, _parts, _coming, _roots, _movers, _last]:
		kept.clear()
	_world = null
	_tree = null


func _clear_order() -> void:
	for kept: Variant in [_order, _hidden, _showing, _ats, _reaches, _offs]:
		kept.clear()
	_ats = PackedVector2Array()
	_reaches = PackedFloat32Array()
	_offs = PackedByteArray()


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


## One frame: what came is taken up, what is off the table is not drawn, and what came back is.
func update(delta: float) -> void:
	if not _active:
		return
	_take_coming()
	var origin := Origin.render_origin()
	if origin != _origin:  # every placed node stands anew
		_origin = origin
		for part: Part in _parts.values():
			_locate(part)
	_sweep(delta)
	for index in range(_movers.size() - 1, -1, -1):
		var part := _movers[index]
		if not is_instance_valid(part.node) or part.still > STILL_FRAMES:
			_movers.remove_at(index)
		elif part.node.transform == part.from:
			part.still += 1
		else:
			part.still = 0
			_locate(part)
	var to_room := _world.transform
	var state := [to_room, _middle, _way, _half, _radius]
	if _dirty or state != _last:
		_last = state
		_dirty = false
		_sort_out(to_room)
	for part: Part in _showing.values():
		if is_instance_valid(part.node):
			_watch(part)


## Finds the parts that lie off the table now. It runs over all of them while the model moves, so it reads packed values alone.
func _sort_out(to_room: Transform3D) -> void:
	# The middle of a circle along the table's long and short side, in metres of the room; the model only ever turns about the vertical.
	var across := Vector2(-_way.y, _way.x)
	var east := Vector2(to_room.basis.x.x, to_room.basis.x.z)
	var south := Vector2(to_room.basis.z.x, to_room.basis.z.z)
	var start := Vector2(to_room.origin.x - _middle.x, to_room.origin.z - _middle.z)
	var along_x := east.dot(_way)
	var along_z := south.dot(_way)
	var along_0 := start.dot(_way)
	var across_x := east.dot(across)
	var across_z := south.dot(across)
	var across_0 := start.dot(across)
	var scale := to_room.basis.x.length()
	for index in _ats.size():
		var at := _ats[index]
		var reach := _reaches[index] * scale
		var u := absf(at.x * along_x + at.y * along_z + along_0)
		var v := absf(at.x * across_x + at.y * across_z + across_0)
		var off := u > _half.x + reach or v > _half.y + reach or u * u + v * v > (_radius + reach) * (_radius + reach)
		if off != (_offs[index] == 1):
			_offs[index] = 1 if off else 0
			var part: Part = _order[index]
			_draw(part, not off)
			if off:
				_hidden[index] = part
				_showing.erase(index)
			else:
				_hidden.erase(index)
				_showing[index] = part


## What may change from frame to frame on a part that shows: a drawn node's own mesh and material, and where a text stands.
func _watch(part: Part) -> void:
	for index in part.drawn.size():
		var drawn := part.drawn[index]
		if is_instance_valid(drawn) and (drawn.material_override != part.overrides[index] or mesh_of(drawn) != part.meshes[index]):
			_look_at(part, index)
	for label in part.labels:
		if is_instance_valid(label):
			var shown := inside(label.global_position) >= 0.0
			var id := label.get_instance_id()
			if shown == _dark.has(id):
				_mask(label, shown)
				if shown:
					_dark.erase(id)
				else:
					_dark[id] = true


## Takes the drawn node of `part` at `index` as it is now.
func _look_at(part: Part, index: int) -> void:
	var drawn := part.drawn[index]
	var mesh := mesh_of(drawn)
	part.overrides[index] = drawn.material_override
	if mesh != part.meshes[index]:
		part.meshes[index] = mesh
		_given.erase(drawn.get_instance_id())
		_measure(part)
	_cut(drawn)


## Draws all of `part`, or none of it.
static func _draw(part: Part, shown: bool) -> void:
	part.hidden = not shown
	for one: Variant in part.drawn + part.labels:
		if is_instance_valid(one):
			_mask(one, shown)


static func _mask(drawn: GeometryInstance3D, shown: bool) -> void:
	RenderingServer.instance_set_layer_mask(drawn.get_instance(), drawn.layers if shown else 0)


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
		_enlist(made)
	var part: Part = _parts[id]
	if drawn is Label3D or drawn is Sprite3D:
		if not part.labels.has(drawn):
			part.labels.append(drawn)
			_mask(drawn, not part.hidden)
		return
	if not part.drawn.has(drawn):
		part.drawn.append(drawn)
		part.overrides.append(drawn.material_override)
		part.meshes.append(mesh_of(drawn))
	if part.hidden:
		_mask(drawn, false)
	_measure(part)
	_cut(drawn)


## The circle, in plan and in the part's own frame, round all it draws. It has no size while something it draws has no mesh yet.
func _measure(part: Part) -> void:
	if part.loose:
		return
	var box := AABB()
	var first := true
	var known := true
	var back := part.node.global_transform.affine_inverse()
	for index in part.drawn.size():
		var drawn := part.drawn[index]
		if not is_instance_valid(drawn) or not drawn.is_inside_tree():
			continue
		if part.meshes[index] == null and (drawn is MeshInstance3D or drawn is MultiMeshInstance3D):
			known = false
			continue
		var own := back * drawn.global_transform * drawn.get_aabb()
		box = own if first else box.merge(own)
		first = false
	part.centre = box.get_center()
	var stretch := part.node.transform.basis.get_scale().abs()
	part.radius = box.size.length() * 0.5 * maxf(stretch.x, maxf(stretch.y, stretch.z)) if known else INF
	_locate(part)


## Puts the circle where the node stands now.
func _locate(part: Part) -> void:
	if not is_instance_valid(part.node):
		return
	part.from = part.node.transform
	var middle := part.from * part.centre
	var at := Vector2(middle.x, middle.z)
	if _ats[part.index] != at or _reaches[part.index] != part.radius:
		_ats[part.index] = at
		_reaches[part.index] = part.radius
		_dirty = true


## Gives `part` its place in the order.
func _enlist(part: Part) -> void:
	part.index = _order.size()
	_order.append(part)
	_ats.append(Vector2.ZERO)
	_reaches.append(part.radius)
	_offs.append(1 if part.hidden else 0)
	(_hidden if part.hidden else _showing)[part.index] = part
	_dirty = true


## Looks a few of the parts over again.
func _sweep(delta: float) -> void:
	if _order.is_empty():
		return
	for step in clampi(ceili(_order.size() * delta / SWEEP_S), 1, SWEEP_MOST):
		_next_sweep += 1
		if _next_sweep >= _order.size():
			_next_sweep = 0
			_pass += 1
			_forget()
			if _order.is_empty():
				return
		var part: Part = _order[_next_sweep]
		if not is_instance_valid(part.node):
			continue
		for index in range(part.drawn.size() - 1, -1, -1):
			if not is_instance_valid(part.drawn[index]):
				part.drawn.remove_at(index)
				part.overrides.remove_at(index)
				part.meshes.remove_at(index)
			else:
				_given.erase(part.drawn[index].get_instance_id())  # its owner may have set the same material again since
				_look_at(part, index)
		part.labels = part.labels.filter(func(label: Variant) -> bool: return is_instance_valid(label))
		if not part.loose and part.node.transform != part.from and not _movers.has(part):
			part.still = 0
			_movers.append(part)
		_measure(part)


## Lets go of what is there no more.
func _forget() -> void:
	for id: int in _parts.keys():
		if not is_instance_valid((_parts[id] as Part).node):
			_parts.erase(id)
	if _parts.size() != _order.size():
		_clear_order()
		for part: Part in _parts.values():
			_enlist(part)
			_locate(part)
	for id: int in _given.keys():
		if not is_instance_id_valid(id):
			_given.erase(id)
	for id: int in _dark.keys():
		if not is_instance_id_valid(id):
			_dark.erase(id)
	for kept: Dictionary in [_swapped, _twins, _meshes]:
		for id: int in kept.keys():
			var held: WeakRef = kept[id][0] if kept[id] is Array else kept[id]
			if held.get_ref() == null:
				kept.erase(id)


## Draws what `drawn` draws with the cut: the renderer's own record of its materials changes, not the node's. What it was given before is
## not given again.
func _cut(drawn: GeometryInstance3D) -> void:
	var instance := drawn.get_instance()
	var id := drawn.get_instance_id()
	if not _given.has(id):
		_given[id] = {}
	var given: Dictionary = _given[id]
	var over := _cut_material(drawn.material_overlay) if drawn.material_overlay != null else null
	if given.get(-2) != over:
		given[-2] = over
		RenderingServer.instance_geometry_set_material_overlay(instance, _rid_of(over if over != null else drawn.material_overlay))
	var mesh := mesh_of(drawn)
	var twin := _cut_material(drawn.material_override) if drawn.material_override != null else null
	if given.get(-1) != twin:
		given[-1] = twin
		RenderingServer.instance_geometry_set_material_override(instance, _rid_of(twin if twin != null else drawn.material_override))
	if drawn.material_override != null or mesh == null:
		return
	for surface in mesh.get_surface_count():
		var own := surface_material(drawn, mesh, surface)
		twin = _cut_material(own if own != null else _bare())
		if given.get(surface) == twin:
			continue
		given[surface] = twin
		var drawn_as := _rid_of(twin if twin != null else own)
		if drawn is MultiMeshInstance3D:  # the renderer keeps no surface override for these: the shared mesh takes it
			RenderingServer.mesh_surface_set_material(mesh.get_rid(), surface, drawn_as)
			_meshes[mesh.get_instance_id()] = weakref(mesh)
		else:
			RenderingServer.instance_set_surface_override_material(instance, surface, drawn_as)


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
		if own != null and own.get_mode() == Shader.MODE_SPATIAL and (not _swapped.has(id) or _swapped[id][1] != own):
			RenderingServer.material_set_shader(material.get_rid(), XrTableCutShaders.variant_of(own).get_rid())
			_swapped[id] = [weakref(material), own]
		return null
	if not material is BaseMaterial3D:
		return null
	if not _twins.has(id):
		_twins[id] = [weakref(material), XrTableCutShaders.standard(material), _pass]
	elif _twins[id][2] != _pass:
		_twins[id][2] = _pass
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

class_name XrTableCut
extends RefCounted
## Ends the model at the table's edge, or at the circle of the drawing distance (T-340).
##
## What the world draws is known in parts: each node placed through [Origin] with all it draws, and each drawn node that hangs under none. A
## part whose bounding circle lies outside the cut is not drawn, the others are drawn with the cut in their shaders ([XrTableCutShaders]),
## which costs the same for a part inside as leaving it out would. Parts that come while the table is in use are taken up in the frame they
## come, before they are drawn. The shown parts are watched each frame for another mesh or material (of very many, a share each frame), and
## all are looked over again a few a frame, for what else was changed and for parts that move by themselves.
##
## Each material gets a twin with the cut, which the renderer draws in its place on each instance; what is off the table gets an empty layer
## mask in the renderer, which takes its shadow away too. Only what belongs to the instances under the world node is told to the renderer:
## a material or a mesh may be drawn elsewhere too, in a thumbnail or a preview, so neither is ever changed there. The renderer keeps no
## material for a surface of a [MultiMesh]'s instance, so one with several surfaces draws a copy of its mesh meanwhile.
##
## Taking up a whole scene is long, so with [member step_usec] it is spread over frames ([method is_opening]). Nothing under the roots is
## drawn from the moment it is found until all of it has its cut; then the parts on the table show, those with a shader not drawn before a
## few a frame, since the renderer compiles for it. Whoever begins the cut covers the view meanwhile.
##
## The nodes' own properties, their visibility among them, are never written: whoever owns them may change them meanwhile, and [method end]
## gives back exactly what they say. A text ([Label3D]) cannot be cut: it shows whole while its anchor is on the table.

## All parts are looked over again about once in this time, no more than so many in a frame, and no longer than so many microseconds: what
## matters at once is signalled or watched, so a long scene may take a few times as long. A part that began to move is found in this time.
const SWEEP_S := 0.5
const SWEEP_MOST := 48
const SWEEP_USEC := 200
## So many shown parts are watched for another mesh or material in a frame; when more show, each has its turn after a few frames.
const WATCH_MOST := 128
## A part that moved by itself is looked at each frame until it has stood still for this many.
const STILL_FRAMES := 300
## Each frame of the opening takes up at least so many nodes, unless it has taken this many times its share of time.
const OPEN_LEAST := 8
const OPEN_OVER := 3
## All that is taken up waits so many frames for the renderer's threads, which prepare its pipelines, before it shows.
const OPEN_WAIT := 3
## In a frame of the opening come parts with no more than so many shaders that were not drawn before.
const FRESH_MOST := 2
## The opening ends after so many of those frames, though more parts may still be coming.
const SHOW_MOST := 30
## Parts that stand close together are judged together, by the square of this many metres they stand in, or of so many of their own sizes.
const CELL_M := 256.0
const CELL_SIZES := 4.0
## What a drawn node was given beside its surfaces' materials, by key.
const _OVERRIDE := -1
const _OVERLAY := -2
const _MESH := -3


## One part: a placed node, or a drawn one under none.
class Part:
	extends RefCounted
	var node: Node3D
	var loose := false  # its bounds are not known to hold: never hidden
	var drawn: Array[GeometryInstance3D] = []
	var ids := {}  # their instance ids
	var overrides: Array[Material] = []  # each drawn node's own material as it was last seen
	var sources: Array[Resource] = []  # what it draws: its mesh, or its multimesh
	var meshes: Array[Mesh] = []  # and the mesh of that
	var labels: Array[GeometryInstance3D] = []
	var centre := Vector3.ZERO  # of the bounding circle, in the node's frame
	var radius := INF  # of the circle in the world's metres; INF while the size is not known
	var from := Transform3D.IDENTITY  # where the node stood when the circle was last placed
	var index := 0  # in the order of the parts
	var block: Block
	var hidden := false
	var unsized := false  # it waits to be measured
	var still := 0  # frames since it moved by itself


## The parts of one square and of about one size. While all of it lies on the table, or off it, none of its parts has to be looked at.
class Block:
	extends RefCounted
	enum { MIXED, ON, OFF }
	var key := Vector3i.ZERO
	var members: Array[int] = []  # by their index in the order
	var low := Vector2(INF, INF)  # the box round their middles, which only grows
	var high := Vector2(-INF, -INF)
	var reach := 0.0  # the largest of their circles
	var state := MIXED


## How long a frame of the opening may take, in microseconds; 0 takes the whole scene up in one.
var step_usec := 0

var _renderer: Object  # the rendering server; a test puts a recorder before it
var _active := false
var _world: Node3D
var _skip: Node
var _roots: Array[Node3D] = []
var _parts := {}  # node's instance id -> Part
var _coming: Array[Node] = []
var _opening := false
var _spread := false  # the opening did not fit in its first frame
var _walk: Array = []  # the nodes whose children are still to be looked at
var _unsized: Array[Part] = []  # the parts to be measured
var _uncut: Array = []  # the drawn nodes without their cut
var _wait := 0
var _shown_in := 0  # frames of the opening in which parts showed
var _waiting := {}  # the index of each part on the table that is not drawn yet, while opening -> it
var _drawn_shaders := {}  # the instance ids of the shaders that were drawn, kept from one opening to the next
var _tree: SceneTree
var _middle := Vector3.ZERO
var _way := Vector2.RIGHT
var _half := Vector2.ONE
var _radius := INF
var _hidden := {}  # the index of each part that is not drawn -> it
var _showing := {}  # and of each other one
var _with_texts := {}  # and of each that has texts -> true
# By the part's index in the order: the circle's middle in plan in the world node's frame, its radius, and 1 for what is off the table.
var _ats := PackedVector2Array()
var _reaches := PackedFloat32Array()
var _offs := PackedByteArray()
var _blocks := {}  # key -> Block
var _movers: Array[Part] = []
var _came_on: Array[Part] = []  # the parts that came over the table in this frame
var _dirty := true
var _last := []
var _dark := {}  # the instance ids of the texts that are not drawn
var _given := {}  # a drawn node's instance id -> {surface, or a key above -> the twin it draws, or null for its own material}
var _origin := PackedFloat64Array()
var _order: Array = []  # the parts, for the sweep
var _pass := 0
var _twins := {}  # material's instance id -> [WeakRef, its twin, the pass its values were taken in]
var _copies := {}  # mesh's instance id -> [WeakRef, its copy, {surface -> the twin it draws}, what the copy was made from]
var _many := {}  # id -> WeakRef of each multimesh that draws a copy
var _heard := {}  # mesh's instance id -> [WeakRef, what listens to its changes]
var _rebuilt := {}  # the ids of the meshes that changed since the last frame
var _next_sweep := 0
var _next_move := 0
var _next_watch := 0
var _anew := false  # something changed that may have made owners set their materials again
var _renew := 0  # so many parts of the sweep are given all their materials again
static var _unknown := ShaderMaterial.new()  # stands for what the renderer draws and nobody knows


func _init(renderer: Object = RenderingServer) -> void:
	_renderer = renderer


func is_active() -> bool:
	return _active


## Whether the scene is still being taken up: nothing of it, or a part of it, shows.
func is_opening() -> bool:
	return _opening


func hidden_count() -> int:
	return _hidden.size()


## Whether the drawn node `drawn` is not drawn now, as it lies off the table.
func is_off(drawn: Node3D) -> bool:
	if _dark.has(drawn.get_instance_id()):
		return true
	return _hidden.values().any(func(part: Part) -> bool: return part.drawn.has(drawn))


## The parts known, and how many of them show.
func counts() -> Dictionary:
	return {"parts": _parts.size(), "hidden": _hidden.size(), "twins": _twins.size(), "copies": _copies.size()}


## Starts to cut what is drawn under `roots` (the world node and the layers beside it), except under `skip` (the rig).
func begin(world: Node3D, roots: Array[Node3D], skip: Node) -> void:
	end()
	_active = true
	_opening = true
	_world = world
	_skip = skip
	_tree = world.get_tree() if world.is_inside_tree() else null
	if _tree != null:
		_tree.node_added.connect(_on_node_added)
	EventBus.view_changed.connect(_on_drawn_anew)
	EventBus.layers_changed.connect(_on_drawn_anew)
	EventBus.source_boundaries_changed.connect(_on_drawn_anew)
	for root in roots:
		add_root(root)


## Another layer beside the world node.
func add_root(root: Node3D) -> void:
	if not _active or _roots.has(root):
		return
	_roots.append(root)
	_walk.append(root)
	if not _opening:
		_take_up(0)


## Shows everything again, with its own materials.
func end() -> void:
	if not _active:
		return
	_active = false
	if _tree != null and _tree.node_added.is_connected(_on_node_added):
		_tree.node_added.disconnect(_on_node_added)
	for heard: Signal in [EventBus.view_changed, EventBus.layers_changed, EventBus.source_boundaries_changed]:
		heard.disconnect(_on_drawn_anew)
	for part: Part in _hidden.values() + _waiting.values():
		for drawn: Variant in part.drawn:
			if is_instance_valid(drawn):
				_mask(drawn, true)
	for id: int in _dark:
		var label := instance_from_id(id) as GeometryInstance3D
		if label != null:
			_mask(label, true)
	for id: int in _given:
		var drawn := instance_from_id(id) as GeometryInstance3D
		if drawn != null:
			_give_back(drawn)
	for held: WeakRef in _many.values():
		var many := held.get_ref() as MultiMesh
		if many != null:
			_renderer.multimesh_set_mesh(many.get_rid(), many.mesh.get_rid() if many.mesh != null else RID())
	for heard: Array in _heard.values():
		var mesh := (heard[0] as WeakRef).get_ref() as Mesh
		if mesh != null and mesh.changed.is_connected(heard[1]):
			mesh.changed.disconnect(heard[1])
	_clear_order()
	for kept: Variant in [_dark, _given, _twins, _copies, _many, _heard, _rebuilt, _parts, _coming, _walk, _unsized, _uncut, _waiting, _roots, _movers, _came_on, _last]:
		kept.clear()
	_opening = false
	_spread = false
	_wait = 0
	_shown_in = 0
	_anew = false
	_renew = 0
	_world = null
	_tree = null


func _clear_order() -> void:
	for kept: Variant in [_order, _hidden, _showing, _with_texts, _blocks, _ats, _reaches, _offs]:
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
		_take_values()  # and the patterns are laid anew
	if _opening and not _open_on():
		return
	var watch_all := _anew
	if _anew:
		_anew = false
		_take_values()
		_renew = _order.size() + 2 * SWEEP_MOST  # the first ones twice: some owners act a little after the signal
	if not _rebuilt.is_empty():
		_take_rebuilt()
	_sweep(delta)
	_find_movers(delta)
	for index in range(_movers.size() - 1, -1, -1):
		var part := _movers[index]
		if not is_instance_valid(part.node) or part.still > STILL_FRAMES:
			_movers.remove_at(index)
		elif part.node.transform == part.from:
			part.still += 1
		else:
			part.still = 0
			_locate(part)
	_sort_out_if_moved()
	for part in _came_on:  # nobody watched them while they were off
		if is_instance_valid(part.node):
			_watch(part)
	_came_on.clear()
	var shown := _showing.values()
	for turn in shown.size() if watch_all else mini(shown.size(), WATCH_MOST):
		_next_watch = (_next_watch + 1) % shown.size()
		if is_instance_valid((shown[_next_watch] as Part).node):
			_watch(shown[_next_watch])
	for index: int in _with_texts:
		if _showing.has(index):
			_watch_texts(_showing[index])


## A frame's share of the opening. Returns whether it has ended.
func _open_on() -> bool:
	if not _take_up(step_usec if _shown_in == 0 else 0):
		_spread = true
		_wait = OPEN_WAIT
		return false
	if _wait > 0:
		_wait -= 1
		return false
	_sort_out_if_moved()
	if not _waiting.is_empty():
		_shown_in += 1
		_show_waiting(_spread and _shown_in <= SHOW_MOST)
		if not _waiting.is_empty() or _spread and _shown_in <= SHOW_MOST:
			return false  # the last ones are drawn before the end is told
	_opening = false
	return true


## Takes up what was found: its parts, their sizes and their cut. With `usec` above 0 it stops after about that long; returns whether
## nothing is left.
func _take_up(usec: int) -> bool:
	var from := Time.get_ticks_usec()
	var done := 0
	while not (_walk.is_empty() and _unsized.is_empty() and _uncut.is_empty()):
		if usec > 0:
			var spent := Time.get_ticks_usec() - from
			if spent > usec * OPEN_OVER or spent > usec and done >= OPEN_LEAST:
				return false
		done += 1
		if not _walk.is_empty():
			_look_under(_walk.pop_back())
		elif not _unsized.is_empty():
			var part: Part = _unsized.pop_back()
			part.unsized = false
			if is_instance_valid(part.node):
				_measure(part)
		else:
			var drawn: Variant = _uncut.pop_back()
			if is_instance_valid(drawn):
				_cut(drawn)
	return true


## Shows the parts that wait on the table; when `few`, of those with shaders that were never drawn only a few.
func _show_waiting(few: bool) -> void:
	var fresh := 0
	for index: int in _waiting.keys():
		var part: Part = _waiting[index]
		var unseen := {}
		for drawn: Variant in part.drawn:
			if is_instance_valid(drawn):
				for twin: Variant in (_given.get(drawn.get_instance_id(), {}) as Dictionary).values():
					if twin is ShaderMaterial and twin.shader != null and not _drawn_shaders.has(twin.shader.get_instance_id()):
						unseen[twin.shader.get_instance_id()] = true
		if few and fresh > 0 and fresh + unseen.size() > FRESH_MOST:
			continue
		fresh += unseen.size()
		_drawn_shaders.merge(unseen)
		_waiting.erase(index)
		_draw(part, true)


func _sort_out_if_moved() -> void:
	var to_room := _world.transform
	var state := [to_room, _middle, _way, _half, _radius]
	if _dirty or state != _last:
		_last = state
		_dirty = false
		_sort_out(to_room)


## Finds the parts that lie off the table now. It runs in every frame in which the model moves, so it asks the blocks first, and only the
## parts of those that the edge crosses, or that changed their state, one by one.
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
	for block: Block in _blocks.values():
		var state := Block.ON
		if is_finite(block.reach):  # what has no known size is never off
			var middle := (block.low + block.high) * 0.5
			var u := absf(middle.x * along_x + middle.y * along_z + along_0)
			var v := absf(middle.x * across_x + middle.y * across_z + across_0)
			var from_middle := sqrt(u * u + v * v)
			var half := (block.high - block.low).length() * 0.5 * scale
			var reach := half + block.reach * scale
			if u > _half.x + reach or v > _half.y + reach or from_middle > _radius + reach:
				state = Block.OFF
			elif u + half > _half.x or v + half > _half.y or from_middle + half > _radius:
				state = Block.MIXED
		if state != Block.MIXED:
			if state != block.state:
				for index in block.members:
					_set_off(index, state == Block.OFF)
			block.state = state
			continue
		block.state = state
		for index in block.members:
			var at := _ats[index]
			var reach := _reaches[index] * scale
			var u := absf(at.x * along_x + at.y * along_z + along_0)
			var v := absf(at.x * across_x + at.y * across_z + across_0)
			var off := u > _half.x + reach or v > _half.y + reach or u * u + v * v > (_radius + reach) * (_radius + reach)
			if off != (_offs[index] == 1):
				_set_off(index, off)


func _set_off(index: int, off: bool) -> void:
	if off == (_offs[index] == 1):
		return
	_offs[index] = 1 if off else 0
	var part: Part = _order[index]
	if _opening and not off:
		_waiting[index] = part
	else:
		_waiting.erase(index)
		_draw(part, not off)
	if off:
		_hidden[index] = part
		_showing.erase(index)
	else:
		_hidden.erase(index)
		_showing[index] = part
		_came_on.append(part)


## What may change from frame to frame on a part that shows: a drawn node's own mesh and material.
func _watch(part: Part) -> void:
	var index := 0
	for drawn: Variant in part.drawn:
		if is_instance_valid(drawn):
			var source: Resource = drawn.mesh if drawn is MeshInstance3D else source_of(drawn)
			if drawn.material_override != part.overrides[index] or source != part.sources[index]:
				_look_at(part, index)
		index += 1


## And where its texts stand.
func _watch_texts(part: Part) -> void:
	for label in part.labels:
		if is_instance_valid(label):
			var shown := inside(label.global_position) >= 0.0
			if shown == _dark.has(label.get_instance_id()):
				_show_label(label, shown)


## Draws the text `label`, or does not, and keeps which: [member _dark] always says what the renderer was given.
func _show_label(label: GeometryInstance3D, shown: bool) -> void:
	_mask(label, shown)
	if shown:
		_dark.erase(label.get_instance_id())
	else:
		_dark[label.get_instance_id()] = true


## Takes the drawn node of `part` at `index` as it is now.
func _look_at(part: Part, index: int) -> void:
	var drawn := part.drawn[index]
	var mesh := mesh_of(drawn)
	part.overrides[index] = drawn.material_override
	part.sources[index] = source_of(drawn)
	if mesh != part.meshes[index]:
		part.meshes[index] = mesh
		_hear(mesh)
		_doubt(drawn)
		_measure(part)
	_cut(drawn)


## Draws all of `part`, but of its texts only those that stand on the table, or none of it.
func _draw(part: Part, shown: bool) -> void:
	part.hidden = not shown
	for drawn: Variant in part.drawn:
		if is_instance_valid(drawn):
			_mask(drawn, shown)
	for label: Variant in part.labels:
		if is_instance_valid(label):
			_show_label(label, shown and inside((label as Node3D).global_position) >= 0.0)


func _mask(drawn: GeometryInstance3D, shown: bool) -> void:
	_renderer.instance_set_layer_mask(drawn.get_instance(), drawn.layers if shown else 0)


## What the renderer draws `drawn` with is not known any more: all of it is given again at the next look.
func _doubt(drawn: GeometryInstance3D) -> void:
	var given: Dictionary = _given.get(drawn.get_instance_id(), {})
	given.erase(_MESH)
	for key: int in given:
		given[key] = _unknown


## The look, the layers or an overlay changed: an owner may set a material again that it had set before, which puts it in the twin's place
## without a trace on the node.
func _on_drawn_anew(_on := false) -> void:
	_anew = true


func _hear(mesh: Mesh) -> void:
	if mesh == null or _heard.has(mesh.get_instance_id()):
		return
	var listener := _on_mesh_changed.bind(mesh.get_instance_id())
	mesh.changed.connect(listener)
	_heard[mesh.get_instance_id()] = [weakref(mesh), listener]


func _on_mesh_changed(id: int) -> void:
	_rebuilt[id] = true


## Takes up the meshes that were built again, or given other materials, in place.
func _take_rebuilt() -> void:
	var rebuilt := _rebuilt
	_rebuilt = {}
	for part: Part in _order:
		for index in part.meshes.size():
			var mesh := part.meshes[index]
			if mesh != null and rebuilt.has(mesh.get_instance_id()) and is_instance_valid(part.drawn[index]):
				_doubt(part.drawn[index])
				_look_at(part, index)
				_measure(part)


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
	if not _opening:
		_take_up(0)


func _is_ours(node: Node) -> bool:
	if _skip != null and (_skip == node or _skip.is_ancestor_of(node)):
		return false
	return _roots.any(func(root: Variant) -> bool: return is_instance_valid(root) and (root as Node).is_ancestor_of(node))


func _look_under(node: Variant) -> void:
	if not is_instance_valid(node):
		return
	for child: Node in node.get_children():
		if child == _skip:
			continue
		if child is GeometryInstance3D:
			_take(child)
		if child.get_child_count() > 0:
			_walk.append(child)


## Puts the drawn node `drawn` in its part, to be measured and cut.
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
		made.hidden = _opening
		_parts[id] = made
		_enlist(made)
	var part: Part = _parts[id]
	if drawn is Label3D or drawn is Sprite3D:
		if not part.labels.has(drawn):
			part.labels.append(drawn)
			_with_texts[part.index] = true
			_show_label(drawn, not part.hidden)
		return
	if not part.ids.has(drawn.get_instance_id()):
		part.ids[drawn.get_instance_id()] = true
		part.drawn.append(drawn)
		part.overrides.append(drawn.material_override)
		part.sources.append(source_of(drawn))
		part.meshes.append(mesh_of(drawn))
		_hear(mesh_of(drawn))
	if part.hidden:
		_mask(drawn, false)
	if not part.unsized:
		part.unsized = true
		_unsized.append(part)
	_uncut.append(drawn)


## The circle, in plan and in the part's own frame, round all it draws. It has no size while something it draws has no mesh yet.
func _measure(part: Part) -> void:
	if part.loose or not part.node.is_inside_tree():  # it is taken up again when it comes back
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
		_put(part)


## Puts `part` in the block of its place and size, which is looked at anew.
func _put(part: Part) -> void:
	var at := _ats[part.index]
	var key := Vector3i.MAX
	if is_finite(part.radius):
		var size := ceili(log(maxf(part.radius, 1.0)) / log(2.0))
		var cell := maxf(CELL_M, CELL_SIZES * pow(2.0, size))
		key = Vector3i(floori(at.x / cell), floori(at.y / cell), size)
	var block := part.block
	if block == null or block.key != key:
		if block != null:
			block.members.erase(part.index)
			if block.members.is_empty():
				_blocks.erase(block.key)
		if not _blocks.has(key):
			_blocks[key] = Block.new()
			_blocks[key].key = key
		block = _blocks[key]
		block.members.append(part.index)
		part.block = block
	block.low = block.low.min(at)
	block.high = block.high.max(at)
	block.reach = maxf(block.reach, part.radius)
	block.state = Block.MIXED
	_dirty = true


## Gives `part` its place in the order.
func _enlist(part: Part) -> void:
	part.index = _order.size()
	_order.append(part)
	_ats.append(Vector2.ZERO)
	_reaches.append(part.radius)
	_offs.append(1 if part.hidden else 0)
	(_hidden if part.hidden else _showing)[part.index] = part
	if not part.labels.is_empty():
		_with_texts[part.index] = true
	part.block = null
	_put(part)


## Looks a few of the parts over again.
func _sweep(delta: float) -> void:
	if _order.is_empty():
		return
	var from := Time.get_ticks_usec()
	for step in clampi(ceili(_order.size() * delta / SWEEP_S), 1, SWEEP_MOST):
		if _renew == 0 and step > 0 and Time.get_ticks_usec() - from > SWEEP_USEC:
			return
		_renew = maxi(_renew - 1, 0)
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
				part.sources.remove_at(index)
				part.meshes.remove_at(index)
			else:
				if _renew > 0 or part.meshes[index] is ImmediateMesh:  # such a mesh is drawn anew without a signal
					_doubt(part.drawn[index])
				_look_at(part, index)
		part.labels = part.labels.filter(func(label: Variant) -> bool: return is_instance_valid(label))
		_measure(part)


## Finds the parts that began to move by themselves, a few a frame.
func _find_movers(delta: float) -> void:
	for step in mini(ceili(_order.size() * delta / SWEEP_S), _order.size()):
		_next_move = (_next_move + 1) % _order.size()
		var part: Part = _order[_next_move]
		if not part.loose and is_instance_valid(part.node) and part.node.transform != part.from and not _movers.has(part):
			part.still = 0
			_movers.append(part)
			_locate(part)


## Lets go of what is there no more: the parts after every pass of the sweep, and one of the other records after each.
func _forget() -> void:
	for id: int in _parts.keys():
		if not is_instance_valid((_parts[id] as Part).node):
			_parts.erase(id)
	if _parts.size() != _order.size():
		_clear_order()
		for part: Part in _parts.values():
			_enlist(part)
			_locate(part)
	var kept: Dictionary = [_given, _dark, _twins, _copies, _many, _heard][_pass % 6]  # each by the instance ids of what it is about
	for id: int in kept.keys():
		if not is_instance_id_valid(id):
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
	if given.get(_OVERLAY) != over:
		given[_OVERLAY] = over
		_renderer.instance_geometry_set_material_overlay(instance, _rid_of(over if over != null else drawn.material_overlay))
	var mesh := mesh_of(drawn)
	var whole := drawn.material_override
	if whole == null and drawn is MultiMeshInstance3D and mesh != null and mesh.get_surface_count() == 1:
		whole = _own_or_bare(mesh.surface_get_material(0))
	var twin := _cut_material(whole) if whole != null else null
	if given.get(_OVERRIDE) != twin:
		given[_OVERRIDE] = twin
		_renderer.instance_geometry_set_material_override(instance, _rid_of(twin if twin != null else drawn.material_override))
	if whole != null or mesh == null:
		return
	if drawn is MultiMeshInstance3D:
		_cut_copy((drawn as MultiMeshInstance3D).multimesh, mesh as ArrayMesh, given)
		return
	for surface in mesh.get_surface_count():
		var own := surface_material(drawn, mesh, surface)
		twin = _cut_material(_own_or_bare(own))
		if given.get(surface) == twin:
			continue
		given[surface] = twin
		_renderer.instance_set_surface_override_material(instance, surface, _rid_of(twin if twin != null else own))


## Lets `many` draw a copy of its `mesh` of several surfaces, one copy for all that share the mesh, whose surfaces have the cut.
func _cut_copy(many: MultiMesh, mesh: ArrayMesh, given: Dictionary) -> void:
	if mesh == null or mesh.get_surface_count() == 0:
		return
	var id := mesh.get_instance_id()
	var made_from := _form_of(mesh)
	if not _copies.has(id) or _copies[id][3] != made_from:
		_copies[id] = [weakref(mesh), mesh.duplicate(), {}, made_from]
	var copy: ArrayMesh = _copies[id][1]
	var worn: Dictionary = _copies[id][2]
	for surface in mesh.get_surface_count():
		var own := mesh.surface_get_material(surface)
		var twin := _cut_material(_own_or_bare(own))
		if not worn.has(surface) or worn[surface] != twin:
			worn[surface] = twin
			_renderer.mesh_surface_set_material(copy.get_rid(), surface, _rid_of(twin if twin != null else own))
	var drawn_as: Array = [many.get_instance_id(), copy.get_instance_id()]
	if given.get(_MESH) != drawn_as:
		given[_MESH] = drawn_as
		_renderer.multimesh_set_mesh(many.get_rid(), copy.get_rid())
		_many[many.get_instance_id()] = weakref(many)


## What tells a mesh built again in place from one that was only given other materials.
static func _form_of(mesh: ArrayMesh) -> Array:
	var out: Array = [mesh.get_aabb()]
	for surface in mesh.get_surface_count():
		out.append(Vector2i(mesh.surface_get_array_len(surface), mesh.surface_get_array_index_len(surface)))
	return out


static var _bare_material: StandardMaterial3D


## `own`, or for a surface without a material what the engine draws it as.
static func _own_or_bare(own: Material) -> Material:
	if own != null:
		return own
	if _bare_material == null:
		_bare_material = StandardMaterial3D.new()
	return _bare_material


## The mesh, or the multimesh, that `drawn` draws.
static func source_of(drawn: GeometryInstance3D) -> Resource:
	if drawn is MeshInstance3D:
		return (drawn as MeshInstance3D).mesh
	if drawn is MultiMeshInstance3D:
		return (drawn as MultiMeshInstance3D).multimesh
	return null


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


## The twin of `material` with the cut, to draw in its place; null when it has none and draws itself. Its values are taken once a pass.
func _cut_material(material: Material) -> ShaderMaterial:
	var id := material.get_instance_id()
	if not _twins.has(id):
		var made := XrTableCutShaders.twin_of(material)
		if made == null:
			return null
		_twins[id] = [weakref(material), made, _pass]
	elif _twins[id][2] != _pass:
		_twins[id][2] = _pass
		XrTableCutShaders.take_values(material, _twins[id][1])
	return _twins[id][1]


## Gives every twin the values its material has now.
func _take_values() -> void:
	for held: Array in _twins.values():
		var material := (held[0] as WeakRef).get_ref() as Material
		if material != null:
			XrTableCutShaders.take_values(material, held[1])


## The renderer draws `drawn` with the node's own materials again.
func _give_back(drawn: GeometryInstance3D) -> void:
	var instance := drawn.get_instance()
	_renderer.instance_geometry_set_material_override(instance, _rid_of(drawn.material_override))
	_renderer.instance_geometry_set_material_overlay(instance, _rid_of(drawn.material_overlay))
	var mesh := mesh_of(drawn)
	if mesh == null or not drawn is MeshInstance3D:
		return
	for surface in mesh.get_surface_count():
		var own: Material = null
		if surface < (drawn as MeshInstance3D).get_surface_override_material_count():
			own = (drawn as MeshInstance3D).get_surface_override_material(surface)
		_renderer.instance_set_surface_override_material(instance, surface, _rid_of(own))


static func _rid_of(material: Material) -> RID:
	return material.get_rid() if material != null else RID()

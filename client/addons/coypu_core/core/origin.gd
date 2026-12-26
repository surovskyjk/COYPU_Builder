extends Node
## Autoload `Origin`: the Project Base Point and the domain (E, N, H) <-> Godot axis mapping (ADR 0004), and the
## floating origin of the scene (ADR 0026 §3, T-233).
##
## The backend already maps every position it sends into Godot axes relative to the base point
## (`server/handlers.py` calls `points_to_godot` / `basis_to_godot`) — this autoload does [b]not[/b]
## transform incoming geometry; doing so would double-apply the mapping (ADR 0001). Its jobs are to hold
## the base point for display, map a Godot position [i]back[/i] to (E, N, H) for inspector/status
## readouts and picking, and be the one place the client knows the axis convention, pinned to the
## backend by `shared/golden/origin_mapping.json`.
##
## Precision: every computation below stays in GDScript's 64-bit [float] scalars until the final
## [Vector3]/[Basis] is constructed, mirroring `domain/crs.py`'s float64 math exactly. [method
## base_point] is for display only — round-tripping through it loses precision to the engine's
## single-precision [Vector3]; [method to_godot] and [method from_godot] never route through it.
##
## The render origin `O` (T-233): a float64 point, in Godot axes relative to the base point, that the scene is drawn
## around. A world position is drawn at `p - O`, subtracted in float64 and only then narrowed ([method local] and
## [method local_of]). A node in the world is placed with [method place] from its float64 anchor; the registry re-places
## every registered node when `O` moves ([method shift_to]), so a node's float32 position never grows with its distance
## from the base point. `O` is zero until the first shift, and follows the viewpoint once [member auto_shift] is on.

## The base point was set, moved or cleared. The scene listens (T-166 B2): everything the backend sent is relative to the
## base point, so a node that shows it fetches it again in the new local frame. [method clear_base_point] emits (0, 0, 0).
signal base_point_changed(easting: float, northing: float, height: float)

## The render origin moved (T-233): `delta` is the new origin minus the old one, in whole metres, so exact in float32. A
## listener that keeps render-space state (an orbit pivot, a drag start, a measuring point) subtracts it in its handler.
signal origin_shifted(delta: Vector3)

## A viewpoint farther than this from the render origin moves it (ADR 0026 §3).
const SHIFT_DISTANCE_M := 1024.0

## Whether [method follow] moves the render origin. Part A leaves it off; the desktop rigs switch it on (T-233, Part B).
var auto_shift := false

var _has_base_point := false
var _base_easting := 0.0
var _base_northing := 0.0
var _base_height := 0.0
var _render_origin := PackedFloat64Array([0.0, 0.0, 0.0])
var _world_ref: WeakRef
## The placed nodes by slot, with their float64 anchors and instance ids, and the slot of each instance id (T-233). A node is a plain
## Object reference, which does not keep it alive: a node that leaves the tree is dropped at once (`tree_exited`), and a freed one is
## dropped on the next shift (`is_instance_valid`).
var _nodes: Array = []
var _anchors: Array = []
var _ids: Array = []
var _slot_of := {}
var _chain_checks := 0


func set_base_point(easting: float, northing: float, height: float) -> void:
	_base_easting = easting
	_base_northing = northing
	_base_height = height
	_has_base_point = true
	_reset_render_origin()
	base_point_changed.emit(easting, northing, height)


## No base point: the backend then places everything against (0, 0, 0), and so does the mapping here (T-166 B2: an undo of the
## import that set it).
func clear_base_point() -> void:
	_base_easting = 0.0
	_base_northing = 0.0
	_base_height = 0.0
	_has_base_point = false
	_reset_render_origin()
	base_point_changed.emit(0.0, 0.0, 0.0)


func has_base_point() -> bool:
	return _has_base_point


## Whether the base point is exactly (easting, northing, height): the mirror sets it only when it moves (T-166 B2).
func is_at(easting: float, northing: float, height: float) -> bool:
	return _has_base_point and _base_easting == easting and _base_northing == northing and _base_height == height


## (E0, N0, H0) for display. See the precision note above — use [method to_godot]/[method from_godot]
## for anything that must stay exact against the golden vectors.
func base_point() -> Vector3:
	return Vector3(_base_easting, _base_northing, _base_height)


## (E, N, H) -> Godot. Present for readouts and tests, NOT for transforming backend geometry.
func to_godot(easting: float, northing: float, height: float) -> Vector3:
	var x := easting - _base_easting
	var y := height - _base_height
	var z := -(northing - _base_northing)
	return Vector3(x, y, z)


## Godot -> (E, N, H). Returns a Vector3 carrying (E, N, H) in that order.
func from_godot(godot_point: Vector3) -> Vector3:
	var easting := float(godot_point.x) + _base_easting
	var northing := _base_northing - float(godot_point.z)
	var height := float(godot_point.y) + _base_height
	return Vector3(easting, northing, height)


## The plan position (E, N) of the Godot point (`x`, any height, `z`), in 64-bit floats (T-176): the Draw design tool keeps
## a clicked point in 64 bits from the pick to the request, so no [Vector3] narrows it on the way.
func plan_of(x: float, z: float) -> PackedFloat64Array:
	return PackedFloat64Array([x + _base_easting, _base_northing - z])


## Domain frame columns -> Godot Basis, columns (right, up, back); -Z is the tangent.
func basis_from_frame(tangent: Vector3, left: Vector3, up: Vector3) -> Basis:
	var right := -_vector_to_godot(left)
	var up_col := _vector_to_godot(up)
	var back := -_vector_to_godot(tangent)
	return Basis(right, up_col, back)


## Direction mapping (no base-point translation): (E, N, H) -> (E, H, -N).
static func _vector_to_godot(v: Vector3) -> Vector3:
	return Vector3(v.x, v.z, -v.y)


## A base-relative height (Godot Y) as a render-space height: `y - O.y` (T-233, Part B). The plane of a pointer hit is a render-space plane.
func local_y(y: float) -> float:
	return y - _render_origin[1]


## The render origin `O` in Godot axes relative to the base point, float64. `[0, 0, 0]` until the first shift (T-233).
func render_origin() -> PackedFloat64Array:
	return _render_origin.duplicate()


## Binds the node every placed node sits under (`main.world_node()`, T-233). Null unbinds it. The binding is weak, so a scene that is
## freed takes it with it.
func bind_world(world: Node3D) -> void:
	_world_ref = weakref(world)


## The bound world node, or null while none is bound or it has been freed.
func world_node() -> Node3D:
	if _world_ref == null:
		return null
	return _world_ref.get_ref() as Node3D


## The Godot position of the float64 point (x, y, z) drawn under the render origin: `p - O`, subtracted in float64 and
## only then narrowed to a [Vector3] (T-233).
func local(x: float, y: float, z: float) -> Vector3:
	return Vector3(x - _render_origin[0], y - _render_origin[1], z - _render_origin[2])


## [method local] of a float64 point `p` given as `PackedFloat64Array` (x, y, z) in Godot axes relative to the base point.
func local_of(p: PackedFloat64Array) -> Vector3:
	return local(p[0], p[1], p[2])


## A render-space point (a Vector3 drawn under `O`) as its base-relative Godot point in float64: `v + O` (T-233).
func render_to_base(v: Vector3) -> PackedFloat64Array:
	return render_to_base64(PackedFloat64Array([float(v.x), float(v.y), float(v.z)]))


## [method render_to_base] of a render-space point given in float64 (T-233, Part B): a pick's hit, kept in 64 bits to the request.
func render_to_base64(render: PackedFloat64Array) -> PackedFloat64Array:
	return PackedFloat64Array([render[0] + _render_origin[0], render[1] + _render_origin[1], render[2] + _render_origin[2]])


## A render-space point as a base-relative [Vector3], for distances against base-relative data (the LOD choices of the terrain, context
## and track layers, T-233). The sum is in float64 and only the result narrows: one float32 rounding, about 1 mm at 15 km. A
## node is never placed with it: [method place] takes the float64 anchor.
func render_to_base_vector(v: Vector3) -> Vector3:
	var base := render_to_base(v)
	return Vector3(base[0], base[1], base[2])


## A render-space point as (E, N, H) in float64, for picking and readouts (T-233). The axis mapping is [method from_godot]'s.
func from_render(v: Vector3) -> PackedFloat64Array:
	return from_render64(PackedFloat64Array([float(v.x), float(v.y), float(v.z)]))


## [method from_render] of a render-space point given in float64 (T-233, Part B): a pick's hit, kept in 64 bits to the request.
func from_render64(render: PackedFloat64Array) -> PackedFloat64Array:
	return PackedFloat64Array([
		render[0] + _render_origin[0] + _base_easting,
		_base_northing - (render[2] + _render_origin[2]),
		render[1] + _render_origin[1] + _base_height,
	])


## The base-relative Godot point (float64) of (E, N, H), the inverse of [method from_godot] in 64 bits (T-233, Part B). Subtract the render
## origin with [method local_of] to draw it.
func to_base64(easting: float, northing: float, height: float) -> PackedFloat64Array:
	return PackedFloat64Array([easting - _base_easting, height - _base_height, -(northing - _base_northing)])


## A float64 anchor from a three-number array: a wire origin (`[x, y, z]` in Godot axes relative to the base point) (T-233).
static func anchor_of(values: Array) -> PackedFloat64Array:
	return PackedFloat64Array([float(values[0]), float(values[1]), float(values[2])])


## `p + v * scale` in float64: `v` is widened, the sum is not narrowed (T-233, Part B). The arithmetic of every per-frame evaluator and
## pivot is done with these, and only the result of a subtraction from `O` is narrowed.
static func offset64(p: PackedFloat64Array, v: Vector3, scale: float = 1.0) -> PackedFloat64Array:
	return PackedFloat64Array([p[0] + float(v.x) * scale, p[1] + float(v.y) * scale, p[2] + float(v.z) * scale])


## `a - b` in float64 (T-233, Part B). A difference of two base-relative points is small, so it narrows to a [Vector3] without loss.
static func diff64(a: PackedFloat64Array, b: PackedFloat64Array) -> PackedFloat64Array:
	return PackedFloat64Array([a[0] - b[0], a[1] - b[1], a[2] - b[2]])


## `a + (b - a) * t` in float64 (T-233, Part B): the linear interpolation the frame tables are read with.
static func lerp64(a: PackedFloat64Array, b: PackedFloat64Array, t: float) -> PackedFloat64Array:
	return PackedFloat64Array([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t])


## The float64 point halfway between `a` and `b` (T-233, Part B).
static func mid64(a: PackedFloat64Array, b: PackedFloat64Array) -> PackedFloat64Array:
	return lerp64(a, b, 0.5)


## A float64 point narrowed to a [Vector3]. Only a difference of two points, or a point already subtracted from `O`, may be narrowed (T-233).
static func vector_of(p: PackedFloat64Array) -> Vector3:
	return Vector3(p[0], p[1], p[2])


## The length of a float64 vector (T-233, Part B): taken in 64-bit scalars.
static func length64(v: PackedFloat64Array) -> float:
	return sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


## Places `node` at the float64 `anchor` (Godot axes relative to the base point): its position is `anchor - O`, and it is registered,
## so a shift re-places it. Its basis and scale are left alone. Calling it again updates the anchor. The node is unregistered when it
## leaves the tree (ADR 0026 §3). In debug builds the parents up to the world node must have identity transforms: a node already in
## the tree is checked here, and a node not yet in it is checked the moment it enters (its parents are only known then).
func place(node: Node3D, anchor: PackedFloat64Array) -> void:
	var id := node.get_instance_id()
	if _slot_of.has(id):
		_anchors[_slot_of[id]] = anchor.duplicate()
	else:
		_slot_of[id] = _nodes.size()
		_nodes.append(node)
		_anchors.append(anchor.duplicate())
		_ids.append(id)
		if not node.tree_exited.is_connected(_on_placed_left.bind(id)):
			node.tree_exited.connect(_on_placed_left.bind(id))
	if node.is_inside_tree():
		_check_chain(node)
	elif not node.tree_entered.is_connected(_check_chain.bind(node)):
		node.tree_entered.connect(_check_chain.bind(node))
	node.position = local_of(anchor)


## The debug check of a placed node's parent chain (T-233, criterion 2.4). Counted, so a test can see that the check runs.
func _check_chain(node: Node3D) -> void:
	_chain_checks += 1
	assert(chain_is_identity(node), "a placed node's parents must have identity transforms up to the world node")


## How many parent-chain checks have run (T-233): a test reads it to see that `place` and the tree entry both check.
func chain_checks() -> int:
	return _chain_checks


## Removes `node` from the registry; its position is left as it is.
func unplace(node: Node3D) -> void:
	_remove(node.get_instance_id())


## How many nodes the registry holds. A freed node is dropped here, as it is on the next shift.
func registered_count() -> int:
	_prune()
	return _nodes.size()


## Whether `node` is registered.
func is_placed(node: Node3D) -> bool:
	return _slot_of.has(node.get_instance_id())


## Whether each parent of `node`, up to the bound world node, has an identity transform. The world node itself may be transformed (its
## table-top is the one case, T-238), and so may `node`: only its parents are checked. A layer beside the world node may carry the world
## node's own transform (the table-top takes it along, T-325). Without a bound world node, the walk goes to the root.
func chain_is_identity(node: Node3D) -> bool:
	var world := world_node()
	var at := node.get_parent()
	while at != null and at != world:
		if at is Node3D and not (at as Node3D).transform.is_equal_approx(Transform3D.IDENTITY):
			if world == null or at.get_parent() != world.get_parent() or (at as Node3D).transform != world.transform:
				return false
		at = at.get_parent()
	return true


## Moves the render origin to the viewpoint when [member auto_shift] is on and `viewpoint` (render space) is farther than
## [constant SHIFT_DISTANCE_M] from the render origin. Returns whether it shifted (T-233, contract 5).
func follow(viewpoint: Vector3) -> bool:
	if not auto_shift or viewpoint.length() <= SHIFT_DISTANCE_M:
		return false
	var base := render_to_base(viewpoint)
	shift_to(base[0], base[1], base[2])
	return true


## Sets the render origin to (x, y, z), rounded to whole metres, re-places every registered node, and emits [signal origin_shifted]
## with the change (T-233).
func shift_to(x: float, y: float, z: float) -> void:
	var previous := _render_origin
	_render_origin = PackedFloat64Array([round(x), round(y), round(z)])
	_replace_all()
	var delta := Vector3(_render_origin[0] - previous[0], _render_origin[1] - previous[1], _render_origin[2] - previous[2])
	origin_shifted.emit(delta)


## Returns the render origin to zero, when it is not already there, and re-places the nodes. A moved base point makes the old origin
## meaningless (T-233, contract 3.7).
func _reset_render_origin() -> void:
	if _render_origin[0] == 0.0 and _render_origin[1] == 0.0 and _render_origin[2] == 0.0:
		return
	var previous := _render_origin
	_render_origin = PackedFloat64Array([0.0, 0.0, 0.0])
	_replace_all()
	origin_shifted.emit(Vector3(-previous[0], -previous[1], -previous[2]))


## The hot path of a shift (T-233, acceptance criterion 2): the render origin is read once, and each position is `anchor - O` in float64.
func _replace_all() -> void:
	var origin_x := _render_origin[0]
	var origin_y := _render_origin[1]
	var origin_z := _render_origin[2]
	var freed := false
	for slot in _nodes.size():
		if not is_instance_valid(_nodes[slot]):
			freed = true
			continue
		var node: Node3D = _nodes[slot]
		var anchor: PackedFloat64Array = _anchors[slot]
		node.position = Vector3(anchor[0] - origin_x, anchor[1] - origin_y, anchor[2] - origin_z)
	if freed:
		_prune()


func _prune() -> void:
	var nodes: Array = []
	var anchors: Array = []
	var ids: Array = []
	for slot in _nodes.size():
		if is_instance_valid(_nodes[slot]):
			nodes.append(_nodes[slot])
			anchors.append(_anchors[slot])
			ids.append(_ids[slot])
	_nodes = nodes
	_anchors = anchors
	_ids = ids
	_slot_of = {}
	for slot in _ids.size():
		_slot_of[_ids[slot]] = slot


## Removes the instance `id` from the registry: its slot is taken by the last node, so the arrays stay packed.
func _remove(id: int) -> void:
	if not _slot_of.has(id):
		return
	var slot: int = _slot_of[id]
	var last := _nodes.size() - 1
	if slot != last:
		_nodes[slot] = _nodes[last]
		_anchors[slot] = _anchors[last]
		_ids[slot] = _ids[last]
		_slot_of[_ids[slot]] = slot
	_nodes.resize(last)
	_anchors.resize(last)
	_ids.resize(last)
	_slot_of.erase(id)


func _on_placed_left(id: int) -> void:
	_remove(id)

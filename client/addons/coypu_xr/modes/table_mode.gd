class_name XrTableMode
extends RefCounted
## The table-top (T-238 B, contract 6; ADR 0026 §3 and §4): the scene as a model on a virtual table at waist height, moved, turned and
## scaled with both hands ([TableGesture]), and always level.
##
## **The table** is a box with its top of [constant TABLE_SIZE_M] at [constant TOP_HEIGHT_M] above the floor, set [constant DISTANCE_M]
## in front of the head, facing it, when the table-top is entered. It stands in the room (the 3D view's own frame, where the headset is),
## not in the world.
##
## **The model.** The world point at the table's centre is the focus: by default the head's ground point in the cab or the walk, or
## the desktop view's centre. Entering calls `Origin.shift_to(focus)`, so the model is drawn around the render origin. The world node is
## the only node transformed (ADR 0026 §3): `translate(table_top) · rotate_y(yaw) · scale(1 / denominator) · translate(−focus_render)`
## ([method TableGesture.world_transform]). The scale starts at 1 : [constant TableGesture.DEFAULT_DENOMINATOR]. The layers the editors
## hang beside the world node (the objects, the structures, the junctions, the cables: [method layers_beside]) take the same transform, so
## they stand on the table with the track (T-325).
##
## **The viewer** stays in the room. The room is laid at the 3D view's own origin, turned to the viewer's yaw, so the room's numbers stay
## small: the model's map multiplies them by the denominator. The XR origin is a child of the world node, so its transform there is the
## inverse of the world node's times its pose in the room, its position taken in float64 ([method TableGesture.room_to_world64],
## [method XrRig.ride64]): the headset, the hands, the panel and the table keep their size and place in the room, while the origin's
## transform relative to the world node is the tracking space in the world frame. So the head mapped into the world
## ([method XrRig.head_render]) is what the track's detail and the streaming follow, the pointer casts its ray mapped into the world,
## and the render origin follows the focus.
##
## **What is shown.** Each frame, every placed node under the world node whose anchor lies farther from the focus, in plan, than the
## footprint radius (the table's half-diagonal times the denominator, plus [constant FOOTPRINT_MARGIN_M]) is hidden; the granularity is
## the tile. A node is hidden only while it would be shown, and only those it hid are shown again when they come back inside, or on
## leaving.
##
## **The sun** turns with the model's yaw, and its shadow reaches the footprint as seen from the head. Leaving restores the world node's
## identity transform, every hidden node and the sun, and puts the viewer at full scale with the head over the focus, facing the world
## the way the model faced it.

const TABLE_SIZE_M := Vector2(1.2, 0.8)
const TOP_HEIGHT_M := 0.9
const DISTANCE_M := 0.6
const FOOTPRINT_MARGIN_M := 256.0
## The box's top lies this far below the model's ground at the focus, so the two never fight over the same depth.
const TOP_CLEARANCE_M := 0.002
## The list of placed nodes is walked again this often: a node placed meanwhile is classified from the next walk.
const RESCAN_S := 0.25
const TABLE_COLOUR := Color(0.36, 0.33, 0.3)
## Draws the table behind everything else, so the model's low ground is never under its top (T-325).
const TABLE_SHADER := preload("res://addons/coypu_xr/modes/table_top.gdshader")

var _gesture := TableGesture.new()
var _room := Transform3D.IDENTITY
var _table_basis := Basis()
var _table_node: MeshInstance3D
var _world: Node3D
var _active := false
var _beside: Array[Node3D] = []  # the layers beside the world node, given its transform
var _candidates: Array = []
var _since_scan := INF
var _hidden := {}  # instance id -> node this mode hid
var _sun: DirectionalLight3D
var _sun_base := Basis()
var _sun_written := Basis()
var _shadow_base := 0.0
var _shadow_written := -1.0


## Whether the table-top is in use.
func is_active() -> bool:
	return _active


func gesture() -> TableGesture:
	return _gesture


## The model's focus, float64 and base-relative.
func focus() -> PackedFloat64Array:
	return _gesture.focus.duplicate()


## The focus in render space (relative to the world node).
func focus_render() -> Vector3:
	return Origin.local_of(_gesture.focus)


func denominator() -> float:
	return _gesture.denominator


func yaw() -> float:
	return _gesture.yaw


## The table's centre on its top, in room space.
func table_top() -> Vector3:
	return Origin.vector_of(_gesture.table_top)


## The viewer's pose in the room: the XR origin's transform in the 3D view's own frame.
func room() -> Transform3D:
	return _room


## The table box, or null before the first entry.
func table_node() -> MeshInstance3D:
	return _table_node


## The world node's transform the model is drawn with now.
func world_transform() -> Transform3D:
	return _gesture.world_transform_at(focus_render())


## The footprint radius in the world, metres: the table's half-diagonal times the denominator, plus the tile margin.
func footprint_radius() -> float:
	return TABLE_SIZE_M.length() * 0.5 * _gesture.denominator + FOOTPRINT_MARGIN_M


## The nodes this mode hides now.
func hidden_count() -> int:
	return _hidden.size()


## Enters the table-top with the model's focus at `focus_at` (float64, base-relative): the render origin moves to it, the table is set
## in front of the head, the world node is transformed and the viewer stays in the room. `sun` (may be null) turns with the model.
func enter(rig: XrRig, focus_at: PackedFloat64Array, sun: DirectionalLight3D) -> void:
	_world = Origin.world_node()
	if _world == null or not is_instance_valid(_world):
		_world = rig.get_parent() as Node3D
	Origin.shift_to(focus_at[0], focus_at[1], focus_at[2])
	_room = Transform3D(Basis(Vector3.UP, rig.yaw()), Vector3.UP * rig.lift())
	var top := _set_before(rig.camera().transform)
	_gesture = TableGesture.new(focus_at, PackedFloat64Array([top.x, top.y, top.z]), 0.0, TableGesture.DEFAULT_DENOMINATOR)
	_place_table(rig)
	_sun = sun if sun != null and is_instance_valid(sun) else null
	if _sun != null:
		_sun_base = _sun.basis
		_sun_written = _sun.basis
		_shadow_base = _sun.directional_shadow_max_distance
		_shadow_written = -1.0
	_candidates = []
	_beside = layers_beside(_world)
	_since_scan = INF
	_hidden.clear()
	_active = true
	apply(rig)
	refresh_shown(rig, 0.0)


## Sets the table before the head again with the model as it is (T-313): Recentre, for a user who has walked away from it, turned round, or
## sat down.
func recentre(rig: XrRig) -> void:
	if not _active:
		return
	_room.origin.y = rig.lift()
	var top := _set_before(rig.camera().transform)
	_gesture.table_top = PackedFloat64Array([top.x, top.y, top.z])
	_gesture.release()
	_place_table(rig)
	apply(rig)


## Where the table's top stands for the head at `head`: [constant DISTANCE_M] before it, [constant TOP_HEIGHT_M] above the room's floor,
## turned to it.
func _set_before(head: Transform3D) -> Vector3:
	var at := _room * head
	var forward := -at.basis.z
	forward.y = 0.0
	forward = forward.normalized() if forward.length_squared() > 1e-8 else Vector3.FORWARD
	_table_basis = Basis(Vector3.UP, atan2(-forward.x, -forward.z))
	return Vector3(at.origin.x, TOP_HEIGHT_M, at.origin.z) + forward * DISTANCE_M


## Leaves the table-top: the world node's identity transform, every hidden node shown, the sun as it was, the table gone, and the viewer
## at full scale with the head over the focus, turned so that the world lies around it as the model lay before it.
func leave(rig: XrRig) -> void:
	if not _active:
		return
	_active = false
	_set_world(Transform3D.IDENTITY)
	_beside.clear()
	for node: Variant in _hidden.values():
		if is_instance_valid(node):
			(node as Node3D).visible = true
	_hidden.clear()
	_candidates = []
	if _sun != null and is_instance_valid(_sun):
		_sun.basis = _sun_base
		_sun.directional_shadow_max_distance = _shadow_base
	_sun = null
	if _table_node != null and is_instance_valid(_table_node):
		_table_node.visible = false
	_gesture.release()
	var forward := -_room.basis.z
	var yaw_now := atan2(-forward.x, -forward.z) - _gesture.yaw
	var head := Basis(Vector3.UP, yaw_now) * rig.camera().position
	var focus_at := _gesture.focus
	rig.place_at(PackedFloat64Array([focus_at[0] - float(head.x), focus_at[1] + rig.lift(), focus_at[2] - float(head.z)]), yaw_now)


## One frame of the gestures: the grips of both hands, read from `input` and taken to the room.
func update(rig: XrRig, input: XrInput) -> void:
	var hands := {}
	for side: StringName in XrInput.SIDES:
		hands[side] = room64(input.pose(side, &"grip").origin)
	_gesture.update(input.pressed(XrInput.LEFT, &"grip_click"), hands[XrInput.LEFT], input.pressed(XrInput.RIGHT, &"grip_click"),
			hands[XrInput.RIGHT])
	apply(rig)


## Draws the model as the gesture says: the world node's transform, the viewer kept in the room, the streaming viewpoint, the markers'
## size and the sun. Called after every change and after a shift of the render origin.
func apply(rig: XrRig) -> void:
	if not _active:
		return
	_set_world(world_transform())
	var turn := Basis(Vector3.UP, -_gesture.yaw).scaled(Vector3.ONE * _gesture.denominator)
	rig.ride64(_gesture.room_to_world64(room64(Vector3.ZERO)), turn * _room.basis)
	rig.stream_camera().transform = Transform3D(Basis(), rig.head_render())
	rig.set_marker_scale(_gesture.denominator)
	_turn_sun(rig)


## A comfort turn of `angle_rad` about the head's vertical: the viewer turns in the room, about the head, and the table and the model stay.
func turn(rig: XrRig, angle_rad: float) -> void:
	var head := _room * rig.camera().position
	var spin := Basis(Vector3.UP, angle_rad)
	_room = Transform3D(spin, head - spin * head) * _room
	apply(rig)


## Sets the scale to 1 : `value` (a panel preset), about the table's centre.
func set_denominator(rig: XrRig, value: float) -> void:
	_gesture.set_denominator(value)
	apply(rig)


## Shows the model at 1 : `value`, turned by `yaw_rad` from the viewer's own room: the table a VR that goes on had before.
func set_view(rig: XrRig, value: float, yaw_rad: float) -> void:
	_gesture.yaw = yaw_rad
	set_denominator(rig, value)


## Moves the focus to the world point `at` (float64, base-relative): the station jump's spot on the track.
func move_focus(rig: XrRig, at: PackedFloat64Array) -> void:
	_gesture.focus = at.duplicate()
	_gesture.release()
	Origin.shift_to(at[0], at[1], at[2])
	apply(rig)


## How far the pointer's ray reaches in the world frame: from the head mapped into the world to the far side of the footprint, and never
## farther than its reach in the room times the denominator.
func pointer_reach(rig: XrRig) -> float:
	var to_focus := rig.head_render().distance_to(focus_render())
	return minf(to_focus + footprint_radius(), XrPointer.MAX_M * _gesture.denominator)


## Hides the placed nodes beyond the footprint and shows again those this mode hid that came back inside. The list of placed nodes is
## walked every [constant RESCAN_S].
func refresh_shown(rig: XrRig, delta: float) -> void:
	if not _active or _world == null or not is_instance_valid(_world):
		return
	for ghost in ghosts_beside(_world):
		ghost.visible = false
	_since_scan += delta
	if _since_scan >= RESCAN_S:
		_since_scan = 0.0
		for layer in layers_beside(_world):
			if not _beside.has(layer):
				layer.transform = _world.transform
				_beside.append(layer)
		_candidates = placed_under(_world, rig)
		for layer: Variant in _beside:
			if is_instance_valid(layer):
				_candidates.append_array(placed_under(layer as Node, null))
	var centre := focus_render()
	var radius := footprint_radius()
	var radius_sq := radius * radius
	for item: Variant in _candidates:
		if not is_instance_valid(item):
			continue
		var node := item as Node3D
		var dx := node.position.x - centre.x
		var dz := node.position.z - centre.z
		var id := node.get_instance_id()
		if dx * dx + dz * dz > radius_sq:
			if node.visible:
				node.visible = false
				_hidden[id] = node
		elif _hidden.has(id):
			_hidden.erase(id)
			node.visible = true


## The layers that stand beside the `world` node in the 3D view and draw the world: every plain 3D node there with an identity transform.
## The lights, the cameras and the pointing's collision (kept at full scale, [XrPointingCollision]) are none.
static func layers_beside(world: Node3D) -> Array[Node3D]:
	var out: Array[Node3D] = []
	if world == null or world.get_parent() == null:
		return out
	for child in world.get_parent().get_children():
		var layer := child as Node3D
		if layer == null or layer == world or layer is Light3D or layer is Camera3D or layer is XrPointingCollision:
			continue
		if not layer.top_level and not Origin.is_placed(layer) and layer.transform.is_equal_approx(Transform3D.IDENTITY):
			out.append(layer)
	return out


## The desktop tools' ghosts that stand beside the `world` node, placed at full scale: of an object about to be placed, and of a junction.
## They are hidden at the table, where nothing is placed ([XrTableGuard]), and a tool shows its own again with the pointer's next move.
static func ghosts_beside(world: Node3D) -> Array[Node3D]:
	var out: Array[Node3D] = []
	if world == null or world.get_parent() == null:
		return out
	for child in world.get_parent().get_children():
		var ghost := child as Node3D
		if ghost != null and ghost != world and ghost.visible and Origin.is_placed(ghost) and not ghost is Light3D and not ghost is Camera3D:
			out.append(ghost)
	return out


## Gives the world node, and the layers beside it, the transform `at`. A model that stands still is not written again each frame: a write
## reaches every node under it.
func _set_world(at: Transform3D) -> void:
	if _world != null and is_instance_valid(_world) and _world.transform != at:
		_world.transform = at
	for layer: Variant in _beside:
		if is_instance_valid(layer) and (layer as Node3D).transform != at:
			(layer as Node3D).transform = at


## The placed nodes under `root`, not descending into a placed node (its parents are identities, so it holds what it draws), and leaving
## out `skip` (the XR rig, which stands in the room).
static func placed_under(root: Node, skip: Node) -> Array:
	var out: Array = []
	_collect(root, skip, out)
	return out


static func _collect(node: Node, skip: Node, out: Array) -> void:
	for child in node.get_children():
		if child == skip:
			continue
		if child is Node3D and Origin.is_placed(child):
			out.append(child)
		else:
			_collect(child, skip, out)


## The room point of `tracking` (a point of the tracking space), float64: the room's origin plus the point turned by its basis.
func room64(tracking: Vector3) -> PackedFloat64Array:
	return Origin.offset64(PackedFloat64Array([_room.origin.x, _room.origin.y, _room.origin.z]), _room.basis * tracking)


## The table box, a child of the rig drawn in the room ([member Node3D.top_level]).
func _place_table(rig: XrRig) -> void:
	if _table_node == null or not is_instance_valid(_table_node):
		_table_node = MeshInstance3D.new()
		_table_node.name = "Table"
		_table_node.top_level = true
		var box := BoxMesh.new()
		box.size = Vector3(TABLE_SIZE_M.x, TOP_HEIGHT_M - TOP_CLEARANCE_M, TABLE_SIZE_M.y)
		_table_node.mesh = box
		var material := ShaderMaterial.new()
		material.shader = TABLE_SHADER
		material.render_priority = Material.RENDER_PRIORITY_MIN
		material.set_shader_parameter(&"colour", TABLE_COLOUR)
		_table_node.material_override = material
		_table_node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		rig.add_child(_table_node)
	var top := table_top()
	var height := TOP_HEIGHT_M - TOP_CLEARANCE_M
	_table_node.transform = Transform3D(_table_basis, top - Vector3.UP * (TOP_CLEARANCE_M + height * 0.5))
	_table_node.visible = true


## Turns the sun with the model's yaw, and reaches its shadow to the footprint as seen from the head. A pose set meanwhile by the sun's
## own owner (a new time, a new look) is taken as the base.
func _turn_sun(rig: XrRig) -> void:
	if _sun == null or not is_instance_valid(_sun):
		return
	if not _sun.basis.is_equal_approx(_sun_written):
		_sun_base = _sun.basis
	_sun.basis = Basis(Vector3.UP, _gesture.yaw) * _sun_base
	_sun_written = _sun.basis
	if not is_equal_approx(_sun.directional_shadow_max_distance, _shadow_written):
		_shadow_base = _sun.directional_shadow_max_distance
	var head := _room * rig.camera().position
	_sun.directional_shadow_max_distance = head.distance_to(table_top()) + footprint_radius() / _gesture.denominator
	_shadow_written = _sun.directional_shadow_max_distance

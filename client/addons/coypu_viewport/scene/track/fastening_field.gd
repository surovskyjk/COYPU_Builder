class_name FasteningField
extends Node3D
## The fastenings of the sleepers within [constant NEAR_M] of the camera (T-279): one [MultiMeshInstance3D] for each sleeper type in
## sight, so a track costs one more draw call for each, and nothing farther away. [TrackCorridor] says where the camera is on the track; the
## field places the fastenings again when the camera has moved [constant STEP_M] or the track has changed.
##
## The instances are local to an anchor near the camera, subtracted in float64, and the nodes are placed at it through [Origin]
## (ADR 0004, ADR 0026 §3).

const NEAR_M := 60.0
const STEP_M := 6.0
## The sleepers one type can show near the camera: twice the reach at the closest spacing a section can sensibly give.
const MAX_INSTANCES := 600

var _nodes := {}  # a range's key -> its MultiMeshInstance3D
var _placed_at := Vector3.INF
var _dirty := true


## Whether the field must be placed again for a camera at `camera`, relative to the base point.
func wants(camera: Vector3) -> bool:
	return _dirty or camera.distance_to(_placed_at) >= STEP_M


## The track was built or patched, so the next [method wants] is true.
func track_changed() -> void:
	_dirty = true


## Takes every fastening away, as when the corridor is cleared.
func clear() -> void:
	for node: MultiMeshInstance3D in _nodes.values():
		remove_child(node)
		node.queue_free()
	_nodes.clear()
	_dirty = true


## The fastenings drawn now, over every type.
func instance_count() -> int:
	var total := 0
	for node: MultiMeshInstance3D in _nodes.values():
		total += node.multimesh.visible_instance_count
	return total


## Places the fastenings of the sleepers `ranges` have inside the station `windows`, each `[from, to)` on `table`, except in the
## `excluded` ranges. `camera` is where they are placed from, relative to the base point.
func place(
	table: AlignmentTable, ranges: Array[TrackRange], windows: Array[PackedFloat64Array], excluded: Array, camera: Vector3
) -> void:
	_placed_at = camera
	_dirty = false
	var anchor := PackedFloat64Array([roundf(camera.x), roundf(camera.y), roundf(camera.z)])
	var wanted := {}
	for i in ranges.size():
		var track := ranges[i]
		if not track.has_fastenings():
			continue
		var held: Array[Transform3D] = []
		for window in windows:
			var span := track.indices_in(window[0], window[1], i == ranges.size() - 1)
			held.append_array(SleeperField.range_transforms(table, track, span, anchor, excluded))
		if held.is_empty():
			continue
		var key := track.key()
		if not wanted.has(key):
			wanted[key] = {"track": track, "held": held}
		else:
			(wanted[key]["held"] as Array[Transform3D]).append_array(held)
	for key: String in _nodes.keys():
		if not wanted.has(key):
			(_nodes[key] as MultiMeshInstance3D).multimesh.visible_instance_count = 0
			(_nodes[key] as MultiMeshInstance3D).visible = false
	for key: String in wanted:
		var node := _node_of(key, wanted[key]["track"])
		var held: Array[Transform3D] = wanted[key]["held"]
		var count := mini(held.size(), MAX_INSTANCES)
		Origin.place(node, anchor)
		for i in count:
			node.multimesh.set_instance_transform(i, held[i])
		node.multimesh.visible_instance_count = count
		node.visible = true


func _node_of(key: String, track: TrackRange) -> MultiMeshInstance3D:
	if _nodes.has(key):
		return _nodes[key]
	var node := MultiMeshInstance3D.new()
	node.name = "Type%d" % _nodes.size()
	node.multimesh = MultiMesh.new()
	node.multimesh.transform_format = MultiMesh.TRANSFORM_3D
	node.multimesh.mesh = FasteningMeshes.of(track)
	node.multimesh.instance_count = MAX_INSTANCES
	node.multimesh.visible_instance_count = 0
	node.material_override = TrackMaterials.fastening_material()
	node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	# the instances keep near the anchor, so the box is known and is not read back from the instances at every placing
	node.custom_aabb = AABB(Vector3.ONE * -(NEAR_M + STEP_M + 5.0), Vector3.ONE * 2.0 * (NEAR_M + STEP_M + 5.0))
	add_child(node)
	_nodes[key] = node
	return node

class_name PlacementGhost
extends Node3D
## The ghost of a placement (T-193, contract items 1 to 3): the instances a preview returns, drawn semi-transparent, one [MultiMesh]
## per mesh key, reset in place for each reply. The rows are the backend's transforms, set as the MultiMesh buffer without a change:
## a row is the 3 x 4 [R | t] row by row, which is how Godot keeps a 3D instance transform. Nothing here computes a position.
##
## A mesh not in yet is fetched once ([ObjectMeshes]); its instances show from the next reply after it arrives.

const GHOST_ALPHA := 0.45
const GHOST_COLOUR := Color(0.25, 0.85, 1.0, GHOST_ALPHA)
const WARNING_COLOUR := Color(1.0, 0.62, 0.12, GHOST_ALPHA)
const RENDER_LAYER := 1 << 19

var _meshes: ObjectMeshes
var _nodes := {}  # mesh key -> MultiMeshInstance3D
var _buffers := {}  # mesh key -> PackedFloat32Array, as last set
var _material := StandardMaterial3D.new()
var _instances := 0
var _warning := false


## An editing overlay (T-234): drawn on the overlay layer, which the presentation look takes away from the cameras when the overlays are off.
func _enter_tree() -> void:
	ViewLook.tag_overlay(self)


func _init() -> void:
	name = "PlacementGhost"
	# The rows are base-relative: the node is placed at the origin, so they are drawn less the render origin, as the junction ghost's are.
	Origin.place(self, PackedFloat64Array([0.0, 0.0, 0.0]))
	_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_material.albedo_color = GHOST_COLOUR
	_material.render_priority = 15
	_material.cull_mode = BaseMaterial3D.CULL_DISABLED


func set_meshes(meshes: ObjectMeshes) -> void:
	_meshes = meshes


## Draws the rows of `transforms` (12 floats a row) by mesh key: `keys[i]` is the key of row i (an `object.preview` reply's
## `mesh_keys`). Fewer keys than rows draw only the keyed rows.
func show_keyed(keys: Array, transforms: PackedFloat32Array, warning: bool = false) -> void:
	var by_key := {}
	for index in mini(keys.size(), transforms.size() / 12):
		var key := String(keys[index])
		if not by_key.has(key):
			by_key[key] = PackedFloat32Array()
		var held: PackedFloat32Array = by_key[key]
		held.append_array(transforms.slice(12 * index, 12 * index + 12))
		by_key[key] = held
	_show(by_key, warning)


## Draws the groups of a `generator.preview` or `object.instances` reply: each `{mesh_key, first, count}` names its rows.
func show_groups(groups: Array, transforms: PackedFloat32Array, warning: bool = false) -> void:
	var by_key := {}
	for group: Dictionary in groups:
		var first := int(group.get("first", 0))
		var count := int(group.get("count", 0))
		var key := String(group.get("mesh_key", ""))
		var held: PackedFloat32Array = by_key.get(key, PackedFloat32Array())
		held.append_array(transforms.slice(12 * first, 12 * (first + count)))
		by_key[key] = held
	_show(by_key, warning)


func hide_ghost() -> void:
	for node: MultiMeshInstance3D in _nodes.values():
		node.visible = false
	_buffers.clear()
	_instances = 0
	visible = false


## The rows drawn for `key`, exactly as set on its MultiMesh.
func buffer(key: String) -> PackedFloat32Array:
	return _buffers.get(key, PackedFloat32Array())


func keys() -> Array:
	return _buffers.keys()


func instance_count() -> int:
	return _instances


func is_warning() -> bool:
	return _warning


## The MultiMesh node of `key`, or null.
func node_of(key: String) -> MultiMeshInstance3D:
	return _nodes.get(key)


func _show(by_key: Dictionary, warning: bool) -> void:
	_warning = warning
	_material.albedo_color = WARNING_COLOUR if warning else GHOST_COLOUR
	_buffers.clear()
	_instances = 0
	for key: String in _nodes:
		if not by_key.has(key):
			(_nodes[key] as MultiMeshInstance3D).visible = false
	for key: String in by_key:
		var rows: PackedFloat32Array = by_key[key]
		var node := _node(key)
		var multimesh := node.multimesh
		multimesh.instance_count = rows.size() / 12
		multimesh.buffer = rows
		if multimesh.mesh == null and _meshes != null:
			multimesh.mesh = _meshes.cached(key)
			if multimesh.mesh == null:
				_fetch(key)
		node.visible = true
		_buffers[key] = rows
		_instances += rows.size() / 12
	visible = _instances > 0


func _node(key: String) -> MultiMeshInstance3D:
	if _nodes.has(key):
		return _nodes[key]
	var multimesh := MultiMesh.new()
	multimesh.transform_format = MultiMesh.TRANSFORM_3D
	var node := MultiMeshInstance3D.new()
	node.name = "Ghost_%s" % key.left(12)
	node.multimesh = multimesh
	node.material_override = _material
	node.layers = RENDER_LAYER
	node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(node)
	_nodes[key] = node
	return node


func _fetch(key: String) -> void:
	var fetched := await _meshes.mesh(key)
	if fetched != null and _nodes.has(key) and is_instance_valid(_nodes[key]):
		(_nodes[key] as MultiMeshInstance3D).multimesh.mesh = fetched

extends GdUnitTestSuite
## The scene's pick dispatcher for VR's pointer (T-238 A, contract 2, acceptance 5): a ray at a mast resolves through `pick_ray` to the
## mast's entity id, the same as the desktop's pick at that point, and the hit comes back base-relative in float64. The render origin is
## shifted by a few kilometres and the masts stand there, so a pick that mixed render and base positions would miss. The dispatcher
## answers the nearest of its sources: a structure's pointing body in front of the mast wins, and one behind it does not.

const _MAIN := preload("res://scene/main.gd")
const MAST := "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1"
const TILE_M := 512.0
const _SHIFT := [3000.0, 0.0, -2000.0]
## The masts, base-relative, a few kilometres out: the rows' translations.
const _MAST_1 := [3010.0, 1.0, -2005.0]
const _MAST_2 := [3070.0, 1.5, -2009.0]
const _TURN := 0.3
## The point of mast 1's mesh aimed at, in its own frame: on the mesh's plane, inside its triangle.
const _ON_MAST := Vector3(0.0, 0.0, 4.0)

var _rows := PackedFloat32Array()
var _groups: Array = []
var _objects: Array = []
var _mock: MockXRInterface
var _rig: XrRig
var _collision: XrPointingCollision


func before_test() -> void:
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_set_state()


func after_test() -> void:
	if is_instance_valid(_rig):
		_rig.free()
	if is_instance_valid(_collision):
		_collision.free()
	_rig = null
	_collision = null
	MockXRInterface.unregister()
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


static func _row(at: Array) -> Array:
	var c := cos(_TURN)
	var s := sin(_TURN)
	return [c, 0.0, s, at[0], 0.0, 1.0, 0.0, at[1], -s, 0.0, c, at[2]]


## The two masts as the backend sends them: one group per 512 m tile, rows relative to the tile's origin.
func _set_state() -> void:
	_objects = []
	_groups = []
	_rows = PackedFloat32Array()
	var first := 0
	for pair: Array in [["mast-1", _MAST_1], ["mast-2", _MAST_2]]:
		var at: Array = pair[1]
		_objects.append({"id": pair[0], "ref": MAST, "placement": {"kind": "world", "e": 0.0, "n": 0.0, "h": 0.0}, "flags": [],
			"parameters": {}, "name": pair[0]})
		var tile := Vector2i(floori(at[0] / TILE_M), floori(at[2] / TILE_M))
		var origin := [tile.x * TILE_M, 0.0, tile.y * TILE_M]
		var relative := _row(at)
		relative[3] = float(relative[3]) - origin[0]
		relative[11] = float(relative[11]) - origin[2]
		_rows.append_array(PackedFloat32Array(relative))
		_groups.append({"mesh_key": "steel_pole", "tile": [tile.x, tile.y], "origin": origin, "first": first, "count": 1,
			"object_ids": [pair[0]]})
		first += 1


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	match method:
		"object.list":
			return _reply({"objects": _objects.duplicate(true), "generators": []})
		"object.instances":
			return _reply({"revision": 1, "groups": _groups.duplicate(true)}, {"transforms": _rows})
		"object.mesh":
			var positions := PackedVector3Array([Vector3(-0.5, 0, 0), Vector3(0.5, 0, 0), Vector3(0, 0, 8.0)])
			return _reply({"key": params["key"], "item": "i", "vertex_count": 3, "index_count": 3, "materials": ["steel"]},
				{"positions": positions, "normals": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP]),
				"indices": PackedInt32Array([0, 1, 2]), "material": PackedByteArray([0, 0])})
	return _reply({})


func _layer() -> ObjectLayer:
	var layer: ObjectLayer = auto_free(ObjectLayer.new())
	add_child(layer)
	layer.setup(Callable(self, "_fake"), ObjectMeshes.new(Callable(self, "_fake")), func(_ref: String) -> String: return "structure_part")
	await layer.refresh()
	for frame in 4:
		await get_tree().process_frame
	return layer


## The aimed point of mast 1, base-relative in float64.
static func _target64() -> PackedFloat64Array:
	return Origin.offset64(PackedFloat64Array(_MAST_1), Basis(Vector3.UP, _TURN) * _ON_MAST)


## A desktop camera above and beside the target, looking at it, and the screen point it is drawn at.
func _desktop(layer: ObjectLayer) -> Array:
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(800, 600)
	add_child(viewport)
	var camera := Camera3D.new()
	viewport.add_child(camera)
	var render := Origin.local_of(_target64())
	camera.global_position = render + Vector3(6.0, 12.0, 9.0)
	camera.look_at(render, Vector3.UP)
	camera.current = true
	await get_tree().process_frame
	var screen := camera.unproject_position(render)
	return [camera, screen, layer.pick(camera, screen)]


## Acceptance 5: the same ray through `pick_ray` resolves to the mast the desktop's pick finds, at the same base point.
func test_a_ray_at_a_mast_resolves_to_the_desktop_picks_entity() -> void:
	assert_float(Origin.length64(Origin.render_origin())).is_greater(3000.0)
	var layer := await _layer()
	var desktop: Array = await _desktop(layer)
	var camera: Camera3D = desktop[0]
	var screen: Vector2 = desktop[1]
	var picked: Dictionary = desktop[2]
	assert_str(String(picked.get("id", ""))).is_equal("mast-1")
	var hit := _MAIN.pick_ray_in(camera.project_ray_origin(screen), camera.project_ray_normal(screen), null, layer, null, null)
	assert_str(String(hit.get("entity_id", ""))).is_equal(String(picked["id"]))
	assert_str(String(hit.get("kind", ""))).is_equal("object")
	var at: PackedFloat64Array = hit["position"]
	var desktop_at := Origin.render_to_base(picked["point"])
	assert_float(Origin.length64(Origin.diff64(at, desktop_at))).is_less(0.001)
	assert_float(Origin.length64(Origin.diff64(at, _target64()))).is_less(0.01)


## Acceptance 5 through the headset: the right hand's ray at the mast, from a rig a few kilometres out, puts the mast's id on the pointer.
func test_the_pointer_of_the_rig_resolves_the_mast() -> void:
	var layer := await _layer()
	_mock = MockXRInterface.register(true)
	_rig = XrRig.new()
	add_child(_rig)
	_rig.set_pick_ray(_MAIN.pick_ray_in.bind(null, layer, null, null))
	var target := _target64()
	_rig.place_at(PackedFloat64Array([target[0] - 6.0, target[1] - 1.2, target[2] + 8.0]), 0.0)
	var hand := Vector3(0.2, 1.3, -0.3)
	var hand64 := Origin.offset64(_rig.anchor(), hand)
	var toward := Origin.vector_of(Origin.diff64(target, hand64)).normalized()
	var aim := Transform3D(Basis.looking_at(toward, Vector3.UP), hand)
	_mock.set_hand(XrInput.RIGHT, aim, aim)
	_rig.advance(1.0 / 90.0)
	var hit := _rig.pointer().hit()
	assert_str(String(hit.get("entity_id", ""))).is_equal("mast-1")
	assert_float(Origin.length64(Origin.diff64(hit["position"], target))).is_less(0.01)


## The dispatcher answers the nearest source: a structure's pointing body in front of the mast is hit first, one behind it is not.
func test_the_nearest_source_answers() -> void:
	var layer := await _layer()
	var desktop: Array = await _desktop(layer)
	var camera: Camera3D = desktop[0]
	var origin := camera.project_ray_origin(desktop[1])
	var direction := camera.project_ray_normal(desktop[1])
	_collision = XrPointingCollision.new()
	add_child(_collision)
	var wall := PackedVector3Array([Vector3(-3, -3, 0), Vector3(3, -3, 0), Vector3(3, 3, 0), Vector3(-3, -3, 0), Vector3(3, 3, 0), Vector3(-3, 3, 0)])
	var facing := Basis.looking_at(direction, Vector3.UP)
	var faced := PackedVector3Array()
	for point in wall:
		faced.append(facing * point)
	var target := _target64()
	var distance := Origin.length64(Origin.diff64(Origin.render_to_base(origin), target))
	_collision.add_static("front", faced, Origin.render_to_base(origin + direction * (distance * 0.5)), "bridge-1", "structure")
	var front := _MAIN.pick_ray_in(origin, direction, _collision, layer, null, null)
	assert_str(String(front.get("entity_id", ""))).is_equal("bridge-1")
	assert_str(String(front.get("kind", ""))).is_equal("structure")
	_collision.remove_static("front")
	_collision.add_static("behind", faced, Origin.render_to_base(origin + direction * (distance + 5.0)), "bridge-1", "structure")
	assert_str(String(_MAIN.pick_ray_in(origin, direction, _collision, layer, null, null).get("entity_id", ""))).is_equal("mast-1")

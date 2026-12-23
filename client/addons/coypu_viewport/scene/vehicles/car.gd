class_name Car
extends Node3D
## One consist car: [method body] (a box) rigidly spanning [method bogie_front]/[method bogie_rear]
## (T-122). The three are **siblings**, not nested -- `docs/data-contracts/trainset-chain.md` step 3 has
## the body follow the bogies (it chords between their two pivot positions), never the reverse, so nesting
## a bogie under the body would invert that dependency. T-123 poses all three every frame via
## [method apply_pose]; nothing here computes a pose itself (ADR 0007).
##
## Built once, at consist-assembly time, from a `CarSpecDTO` dictionary: [VehicleModel] makes its meshes from its dimensions and look
## (T-276); `CarSpec.mesh` stays `null`. The details, the middle and the far level are three more siblings posed with the body.

const _SCENE := preload("res://addons/coypu_viewport/scene/vehicles/car.tscn")

## The visual layer (bit 19) every car's body mesh is on, and only that layer (T-161, F66). The cab camera's cull mask leaves it out,
## so the cab never draws the lead car's own body; the orbit and wayside cameras keep the default mask, which includes it. It is not the
## editing overlays' layer (bit 20, [constant ViewLook.OVERLAY_LAYER]): hiding the overlays must not hide the trains (T-276).
const BODY_LAYER := 1 << 18
const GROUP := &"coypu_cars"

static var _vr_levels := false

var _index := 0
var _spec: Dictionary = {}
var _length_m := 0.0
var _pivot_distance_m := 0.0
var _body: MeshInstance3D
## The nodes posed as the body is: its details and its middle and far levels.
var _detail: MeshInstance3D
var _mid: MeshInstance3D
var _far: MeshInstance3D
var _bogie_front: Bogie
var _bogie_rear: Bogie


## `spec` is one `CarSpecDTO` dictionary (optionally carrying a merged-in `"gauge_mm"` -- see
## [CarMeshBuilder]'s header for why that field is not part of the schema itself). `index` is this car's
## position in the consist, front to back, used only for the node's own name.
static func from_spec(spec: Dictionary, index: int) -> Car:
	var car := _SCENE.instantiate() as Car
	car.name = "Car%d" % index
	car._index = index
	car._spec = spec.duplicate()
	car._length_m = float(spec.get("length_m", 0.0))
	car._pivot_distance_m = float(spec.get("bogie_pivot_distance_m", 0.0))

	car._body = car.get_node("CarBody")
	car._bogie_front = car.get_node("BogieFront")
	car._bogie_rear = car.get_node("BogieRear")

	# CarMeshBuilder.body_mesh already bakes the floor-height offset into the mesh's own vertices (see its
	# header) -- CarBody's own transform is left at the skeleton's identity, since apply_pose replaces it
	# wholesale every frame and a position set here would be silently lost the first time that happens.
	var model := VehicleModel.of(spec)
	car._body.mesh = model.body
	car._detail = car.get_node("CarDetail")
	car._detail.mesh = model.detail
	car._mid = car.get_node("CarBodyMid")
	car._mid.mesh = model.mid
	car._far = car.get_node("CarBodyFar")
	car._far.mesh = model.far
	for node: MeshInstance3D in [car._body, car._detail, car._mid, car._far]:
		node.layers = BODY_LAYER

	car._bogie_front.build(spec)
	car._bogie_rear.build(spec)
	car.add_to_group(GROUP)
	car._set_levels()

	return car


## The VR look draws every car from the middle level on, the near one being too heavy for it (T-276, ADR 0026 §5). Cars built later follow too.
static func set_vr_levels(vr: bool, tree: SceneTree) -> void:
	_vr_levels = vr
	if tree == null:
		return
	for node: Node in tree.get_nodes_in_group(GROUP):
		(node as Car)._set_levels()


func _set_levels() -> void:
	var near := not _vr_levels
	for node: MeshInstance3D in [_body, _detail]:
		node.visible = near
		node.visibility_range_end = VehicleModel.MID_FROM_M
	_mid.visibility_range_begin = VehicleModel.MID_FROM_M if near else 0.0
	_mid.visibility_range_end = VehicleModel.FAR_FROM_M
	_far.visibility_range_begin = VehicleModel.FAR_FROM_M
	_bogie_front.set_levels(near)
	_bogie_rear.set_levels(near)


func index() -> int:
	return _index


func length() -> float:
	return _length_m


## The `CarSpecDTO` dictionary this car was built from (T-161 G2): what the cab's eye offset is computed from, so the view never looks the
## spec up again in a cache that can be dropped.
func spec() -> Dictionary:
	return _spec


func pivot_distance() -> float:
	return _pivot_distance_m


func body() -> MeshInstance3D:
	return _body


func bogie_front() -> Node3D:
	return _bogie_front


func bogie_rear() -> Node3D:
	return _bogie_rear


## The nodes that carry the car's details and its middle and far levels, for the tests and the captures.
func levels() -> Array[MeshInstance3D]:
	return [_detail, _mid, _far]


## Turns the wheels for a lead station `station_m` (T-276). Like [method apply_pose], property writes only.
func roll_to(station_m: float) -> void:
	_bogie_front.roll_to(station_m)
	_bogie_rear.roll_to(station_m)


## Sets the three siblings' transforms directly -- T-123 calls this once per visible car per frame. Plain
## `Transform3D` property writes only, no construction of any kind, so this allocates nothing.
func apply_pose(body_xform: Transform3D, front_xform: Transform3D, rear_xform: Transform3D) -> void:
	_body.transform = body_xform
	_detail.transform = body_xform
	_mid.transform = body_xform
	_far.transform = body_xform
	_bogie_front.transform = front_xform
	_bogie_rear.transform = rear_xform

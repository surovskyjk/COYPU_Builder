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
var _display: MeshInstance3D
var _gangway: MeshInstance3D
var _lamp: SpotLight3D
var _model: VehicleModel
var _follower: Car
var _ahead: Car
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
	car._display = car.get_node("CarDisplay")
	car._display.mesh = model.display
	car._gangway = car.get_node("CarGangway")
	car._gangway.mesh = model.gangway
	for node: MeshInstance3D in car._drawn():
		node.layers = BODY_LAYER
	car._model = model
	car.paint(VehicleLivery.of(spec, model.look))

	car._bogie_front.build(spec)
	car._bogie_rear.build(spec)
	car.add_to_group(GROUP)
	car._set_levels()
	car.light_lamps(VehicleMaterials.evening())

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
	_display.visibility_range_end = VehicleModel.FAR_FROM_M
	_gangway.visibility_range_end = VehicleModel.FAR_FROM_M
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


## Every node posed with the body.
func _drawn() -> Array[MeshInstance3D]:
	return [_body, _detail, _mid, _far, _display, _gangway]


## Paints the body in the livery `pattern` (0 to 5, see `vehicle_livery.gdshaderinc`) in the car's own colours.
func paint(pattern: int) -> void:
	var paints := _model.paints()
	var cabs := Vector2(1.0 if _model.has_cab(1.0) else 0.0, 1.0 if _model.has_cab(-1.0) else 0.0)
	for node: MeshInstance3D in [_body, _detail, _mid, _far]:
		node.set_instance_shader_parameter(&"paint_main", paints[0])
		node.set_instance_shader_parameter(&"paint_light", paints[1])
		node.set_instance_shader_parameter(&"paint_dark", paints[2])
		node.set_instance_shader_parameter(&"seat_colour", _model.seat_color())
		node.set_instance_shader_parameter(&"bands", _model.bands)
		node.set_instance_shader_parameter(&"bands_in", _model.bands_in)
		node.set_instance_shader_parameter(&"livery", Vector4(_length_m * 0.5, pattern, cabs.x, cabs.y))


## Paints the car in the livery named `key`, or in the usual one of its look when it names none.
func repaint(key: String) -> void:
	_spec["livery"] = key
	paint(VehicleLivery.of(_spec, _model.look))


## Writes `text` on the car's destination displays.
func show_text(text: String) -> void:
	if _display.mesh != null:
		_display.material_override = VehicleDisplay.material_of(text, _model.display_aspect)


func display() -> MeshInstance3D:
	return _display


func gangway() -> MeshInstance3D:
	return _gangway


## The car behind this one, whose end the bellows reach to.
func set_follower(car: Car) -> void:
	_follower = car
	if car != null and _gangway.mesh != null:
		car._ahead = self
		var gap := float(_spec.get("gap_m", 0.0))
		var size := _gangway.mesh.get_aabb().grow(0.6)
		_gangway.custom_aabb = size.expand(size.end + Vector3(0, 0, gap))
		_bend(Transform3D.IDENTITY, Transform3D(Basis.IDENTITY, Vector3(0, 0, (_length_m + car._length_m) * 0.5 + gap)))


## The place of the next car's front end in the axes of this car's rear end, from the two bodies' poses.
static func bend_between(body: Transform3D, half: float, next_body: Transform3D, next_half: float) -> Transform3D:
	var here := body * Transform3D(Basis.IDENTITY, Vector3(0, 0, half))
	var there := next_body * Transform3D(Basis.IDENTITY, Vector3(0, 0, -next_half))
	return here.affine_inverse() * there


func _bend(body: Transform3D, next_body: Transform3D) -> void:
	var bend := bend_between(body, _length_m * 0.5, next_body, _follower._length_m * 0.5)
	var turn := bend.basis.get_rotation_quaternion()
	_gangway.transform = body * Transform3D(Basis.IDENTITY, Vector3(0, 0, _length_m * 0.5))
	_gangway.set_instance_shader_parameter(&"bend_turn", Vector4(turn.x, turn.y, turn.z, turn.w))
	_gangway.set_instance_shader_parameter(&"bend_to", bend.origin)


## Lights the track in front of the train's leading car as the evening comes; `value` runs from 0 by day to 1.
func light_lamps(value: float) -> void:
	var leads := int(_spec.get("set_index", 0)) == 0 and _model.lamp_spot != Vector3.ZERO
	if _lamp == null and leads and value > 0.0:
		_lamp = SpotLight3D.new()
		_lamp.name = "HeadLamps"
		_lamp.spot_range = 140.0
		_lamp.spot_angle = 48.0
		_lamp.spot_attenuation = 0.6
		_lamp.spot_angle_attenuation = 5.0
		_lamp.light_color = Color(1.0, 0.85, 0.62)
		_lamp.light_cull_mask = ~BODY_LAYER
		_lamp.distance_fade_enabled = true
		_lamp.distance_fade_begin = 350.0
		_lamp.distance_fade_length = 100.0
		add_child(_lamp)
		_place_lamp()
	if _lamp != null:
		_lamp.visible = value > 0.0
		_lamp.light_energy = 5.0 * value


func _place_lamp() -> void:
	var spot := Vector3(0.0, _model.lamp_spot.y, _model.lamp_spot.z - 0.1)
	_lamp.transform = _body.transform * Transform3D(Basis(Vector3.RIGHT, -0.13 if _model.look in VehicleLook.ROAD else -0.05), spot)


func lamp() -> SpotLight3D:
	return _lamp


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
	_display.transform = body_xform
	if _ahead != null:
		_ahead._bend(_ahead._body.transform, body_xform)
	if _lamp != null:
		_place_lamp()
	_bogie_front.transform = front_xform
	_bogie_rear.transform = rear_xform

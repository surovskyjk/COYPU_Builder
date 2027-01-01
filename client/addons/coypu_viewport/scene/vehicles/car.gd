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

## The visual layer (bit 19) every car's body mesh and its bogies are on, and only that layer (T-161, F66). The cab camera's cull mask leaves it out,
## so the cab never draws the lead car's own body; the orbit and wayside cameras keep the default mask, which includes it. It is not the
## editing overlays' layer (bit 20, [constant ViewLook.OVERLAY_LAYER]): hiding the overlays must not hide the trains (T-276).
const BODY_LAYER := 1 << 18
## The layer the car's inside and its cab are on (T-327): the cab's camera draws it, an exported film's does not.
const INSIDE_LAYER := 1 << 17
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
var _layout: CabLayout
var _layout_known := false
var _follower: Car
var _ahead: Car
var _bogie_front: Bogie
var _bogie_rear: Bogie
## The near body with its full interior and the driver's cab, made when a camera first goes in (T-327).
var _inside: MeshInstance3D
var _cab: CabInterior
var _is_inside := false
var _lamp_level := 1.0
var _evening := 0.0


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
	car._model = model
	car.paint(VehicleLivery.of(spec, model.look))

	car._bogie_front.build(spec)
	car._bogie_rear.build(spec)
	car.show_to_cab(false)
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
		node.visible = near and not _is_inside
		node.visibility_range_end = VehicleModel.MID_FROM_M
	_mid.visible = not _is_inside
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


## Draws the car from the inside while a camera is in it, and as it was from the outside when it has gone (T-327). A wagon has no inside.
func show_inside(on: bool) -> void:
	if on and _inside == null:
		var kit := CabKit.of(_spec)
		if kit == null:
			return
		_inside = MeshInstance3D.new()
		_inside.name = "CarInside"
		_inside.mesh = kit.inside()
		_inside.layers = INSIDE_LAYER
		add_child(_inside)
		paint(VehicleLivery.of(_spec, _model.look))
		if kit.layout != null:
			_cab = CabInterior.new()
			add_child(_cab)
			_cab.setup(kit.fittings(), _pivot_distance_m)
			_inside.set_instance_shader_parameter(&"cab_from", kit.layout.wall_f if not is_nan(kit.layout.wall_f) else -kit.layout.eye.z - 0.6)
			set_cab_light(0.0)
	if _inside == null or on == _is_inside:
		return
	_is_inside = on
	_inside.visible = on
	_inside.transform = _body.transform
	if _cab != null:
		_cab.visible = on
		_cab.transform = _body.transform
	_set_levels()


## Whether `point`, in the scene's own space, is in the car or in its half of the gangway.
func holds(point: Vector3) -> bool:
	var at := _body.global_transform.affine_inverse() * point
	return absf(at.z) <= _length_m * 0.5 + float(_spec.get("gap_m", 0.0)) * 0.5 and absf(at.x) <= _model.half_width() and at.y >= _model.floor_y() and at.y <= _model.top_y()


func is_inside_shown() -> bool:
	return _is_inside


## The front cab's layout, or null for a car without one. Found once, so that the cameras may ask each frame.
func cab_layout() -> CabLayout:
	if not _layout_known:
		_layout_known = true
		_layout = CabLayout.of(_spec)
	return _layout


## The car's front cab once its inside has been shown, or null.
func cab() -> CabInterior:
	return _cab


func inside() -> MeshInstance3D:
	return _inside


## Whether the cab's camera, which leaves [constant BODY_LAYER] out, sees this car: the cars behind a cab that is drawn round the driver (T-327).
func show_to_cab(on: bool) -> void:
	for node: MeshInstance3D in _drawn():
		node.layers = BODY_LAYER | (INSIDE_LAYER if on else 0)
	for bogie: Bogie in [_bogie_front, _bogie_rear]:
		bogie.set_layers(BODY_LAYER | (INSIDE_LAYER if on else 0))


## `mask` as a camera needs it that is outside the train, or with `inside` one that rides in it and shows nothing of it: a camera path's in the cab.
static func mask_of(mask: int, inside: bool) -> int:
	return mask & ~(BODY_LAYER | INSIDE_LAYER) if inside else mask | BODY_LAYER | INSIDE_LAYER


## Every node posed with the body.
func _drawn() -> Array[MeshInstance3D]:
	return [_body, _detail, _mid, _far, _display, _gangway]


## Paints the body in the livery `pattern` (0 to 5, see `vehicle_livery.gdshaderinc`) in the car's own colours.
func paint(pattern: int) -> void:
	var paints := _model.paints()
	var cabs := Vector2(1.0 if _model.has_cab(1.0) else 0.0, 1.0 if _model.has_cab(-1.0) else 0.0)
	for node: MeshInstance3D in [_body, _detail, _mid, _far, _inside]:
		if node == null:
			continue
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
	_evening = value
	value *= _lamp_level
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


## How bright the driver has set the head lamps: 0 off, 1 as they light by themselves, more for full beam (T-327).
func set_lamp_level(level: float) -> void:
	_lamp_level = level
	for node: MeshInstance3D in [_body, _detail, _mid, _far]:
		node.set_instance_shader_parameter(&"head_lamps", level)
	light_lamps(_evening)


## The light in the cab, 0 to 1, on the car's own lining there; the saloon's lamps do not reach it (T-327).
func set_cab_light(value: float) -> void:
	if _inside != null:
		_inside.set_instance_shader_parameter(&"cab_light", value)


func lamp_level() -> float:
	return _lamp_level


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
	if _is_inside:
		_inside.transform = body_xform
		if _cab != null:
			_cab.transform = body_xform
	if _ahead != null:
		_ahead._bend(_ahead._body.transform, body_xform)
	if _lamp != null:
		_place_lamp()
	_bogie_front.transform = front_xform
	_bogie_rear.transform = rear_xform

class_name Bogie
extends Node3D
## `BogieFront`/`BogieRear`: a rigid frame plus two wheelsets, one sibling of [member Car.body] under
## [Car] (T-122). Posed as a whole by [method Car.apply_pose] every frame -- position, orientation and
## roll are the track frame's own values (`docs/data-contracts/trainset-chain.md` step 2), so nothing here
## ever touches this node's own transform after [method build].
##
## The node skeleton (this node plus its children) comes from `car.tscn`; [method build] only assigns
## mesh/position to the children that already exist -- see [CarMeshBuilder] for the rail-head datum every
## offset here is measured from.
##
## Two levels (T-276): near, the detailed gear of [VehicleRunningGear] with wheelsets that turn by [method roll_to]; from
## [constant VehicleModel.MID_FROM_M], the plain frame box and round plates for wheels; nothing in the far level. A road vehicle's "bogie" is
## one axle, and so is a pair whose axles would touch: its second wheelset is hidden.

var _frame: MeshInstance3D
var _gear: MeshInstance3D
var _plain_wheels: MeshInstance3D
var _wheelsets: Array[MeshInstance3D] = []
var _radius := 0.5
var _single := false


## `spec` is the same `CarSpecDTO` dictionary (optionally carrying a merged-in `"gauge_mm"`, see
## [CarMeshBuilder]) that [Car] was built from. Called once per bogie at car-assembly time.
func build(spec: Dictionary) -> void:
	var look := VehicleLook.of(spec)
	_single = VehicleLook.has_single_axles(spec, look)
	_radius = maxf(float(spec["wheel_diameter_m"]) * 0.5, 0.01)
	_frame = get_node("BogieFrame")
	_gear = get_node("BogieGear")
	_plain_wheels = get_node("PlainWheels")
	_wheelsets = [get_node("Wheelset0"), get_node("Wheelset1")]

	_frame.mesh = CarMeshBuilder.bogie_frame_mesh(spec)
	_frame.set_surface_override_material(0, CarMeshBuilder.bogie_material())
	_frame.visible = false
	_frame.position = Vector3(0.0, CarMeshBuilder.bogie_frame_offset_m(spec), 0.0)
	_gear.mesh = VehicleRunningGear.bogie(spec, look)
	_plain_wheels.mesh = VehicleRunningGear.plain_wheels(spec, look)

	var wheel_mesh := VehicleRunningGear.wheelset(spec, look)
	var wheel_y := CarMeshBuilder.wheel_offset_m(spec)
	var half_spacing := 0.0 if _single else CarMeshBuilder.wheel_spacing_m(spec) * 0.5
	for i in _wheelsets.size():
		var sign_z := 1.0 if i == 0 else -1.0
		var wheelset := _wheelsets[i]
		wheelset.mesh = wheel_mesh
		wheelset.position = Vector3(0.0, wheel_y, sign_z * half_spacing)


## Draws the near level when `near` is set, else the middle one from the camera on (the VR look).
func set_levels(near: bool) -> void:
	_gear.visible = near and _gear.mesh != null
	_wheelsets[0].visible = near
	_wheelsets[1].visible = near and not _single
	for node: MeshInstance3D in [_gear, _wheelsets[0], _wheelsets[1]]:
		node.visibility_range_end = VehicleModel.MID_FROM_M
	_plain_wheels.visibility_range_begin = VehicleModel.MID_FROM_M if near else 0.0
	_plain_wheels.visibility_range_end = VehicleModel.FAR_FROM_M


## Puts the bogie on the visual layers `layers`, those of its car's body.
func set_layers(layers: int) -> void:
	for node: MeshInstance3D in [_frame, _gear, _plain_wheels, _wheelsets[0], _wheelsets[1]]:
		node.layers = layers


## Turns the wheels to where they stand after `distance_m` along the track, in the track's own direction (a bogie looks along the rising
## station whichever way the train runs). The angle is taken in float64 and kept under one turn, so it stays exact far along a line.
func roll_to(distance_m: float) -> void:
	var angle := fposmod(-distance_m / _radius, TAU)
	_wheelsets[0].rotation.x = angle
	_wheelsets[1].rotation.x = angle


func frame() -> MeshInstance3D:
	return _frame


func wheelset(i: int) -> MeshInstance3D:
	return _wheelsets[i]


func wheelset_count() -> int:
	return _wheelsets.size()

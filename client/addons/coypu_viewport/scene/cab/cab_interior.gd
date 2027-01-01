class_name CabInterior
extends Node3D
## The driver's cab as it is drawn round the camera (T-327): the fittings of one [CabModel] and the pieces that move. [Car] poses it with the car's
## body. It is shown only while a camera is in the cab. The levers and the wheel follow the run's readings; the keys follow [CabSwitches].
##
## [method control_at] is the one picking for the mouse and for a controller's ray: a ray in the car's own axes against the keys.

## The keys are picked a little larger than they are.
const PICK_MARGIN_M := 0.006
const LEVER_DEG := 30.0
## How fast a lever, the blind and a key move to their place, as the time constant of an ease in seconds.
const _LEVER_TAU_S := 0.22
const _BLIND_TAU_S := 0.28
const _KEY_TAU_S := 0.05
const _KEY_DOWN_M := 0.006
## The wipers rest pointing away from each other and stop short of each other at the end of a stroke.
const _WIPER_REST_DEG := 84.0
const _WIPER_REACH_DEG := 82.0
## The steering wheel turns this many times as far as the front wheels.
const _STEERING := 15.0

var _model: CabModel
var _switches: CabSwitches
var _body: MeshInstance3D
var _keys: Dictionary[StringName, MeshInstance3D] = {}
var _lever: MeshInstance3D
var _direction: MeshInstance3D
var _wheel: MeshInstance3D
var _wipers: Array[MeshInstance3D] = []
var _blind: MeshInstance3D
var _pointed := &""
var _down: Dictionary[StringName, float] = {}
var _lever_value := 0.0
var _lever_wanted := 0.0
var _bound := false
var _turn := 0.0
var _blind_down := 0.0
var _stroke := 0.0
var _wheelbase := 0.0


func setup(model: CabModel, wheelbase_m: float) -> void:
	name = "Cab"
	_model = model
	_wheelbase = wheelbase_m
	_body = _piece("Fittings", model.mesh, Transform3D.IDENTITY)
	for id in model.keys:
		_keys[id] = _piece("Key_%s" % id, model.key_meshes[id], model.keys[id])
		_down[id] = 0.0
	_lever = _piece("Lever", model.lever, model.lever_at)
	_direction = _piece("Direction", model.direction, model.direction_at)
	_wheel = _piece("Wheel", model.wheel, model.wheel_at)
	for i in model.wipers.size():
		_wipers.append(_piece("Wiper%d" % i, model.wiper, model.wipers[i]))
	_blind = _piece("SunBlind", model.glass_blind, Transform3D.IDENTITY)
	_blind.visible = false
	_pose_wipers()


func _piece(title: String, mesh: Mesh, at: Transform3D) -> MeshInstance3D:
	if mesh == null:
		return null
	var node := MeshInstance3D.new()
	node.name = title
	node.mesh = mesh
	node.layers = Car.INSIDE_LAYER
	node.transform = at
	node.set_instance_shader_parameter(&"stands_at", at.origin)
	add_child(node)
	return node


func model() -> CabModel:
	return _model


func set_switches(switches: CabSwitches) -> void:
	_switches = switches
	_blind_down = switches.blind_down()
	_show_blind()


## Takes the readings the levers and the wheel follow. `curvature` is the line's under the train, to the left positive.
func show_readings(readings: Dictionary, curvature: float) -> void:
	_bound = bool(readings["bound"])
	_lever_wanted = CabReadings.lever(readings)
	_turn = atan(curvature * _wheelbase) * _STEERING


## Moves what moves. `shift` is the frame's time in seconds.
func advance(shift: float) -> void:
	var ease_lever := 1.0 - exp(-shift / _LEVER_TAU_S)
	_lever_value = lerpf(_lever_value, _lever_wanted, ease_lever)
	if _lever != null:
		_lever.transform = _model.lever_at * Transform3D(Basis(Vector3.RIGHT, -deg_to_rad(LEVER_DEG) * _lever_value), Vector3.ZERO)
	if _direction != null:
		# Forward while a run is bound: the leading car always looks the way the run goes.
		_direction.transform = _model.direction_at * Transform3D(Basis(Vector3.UP, 0.0 if _bound else PI * 0.5), Vector3.ZERO)
	if _wheel != null:
		_wheel.transform = _model.wheel_at * Transform3D(Basis(Vector3.BACK, lerp_angle(_wheel_angle(), _turn, ease_lever)), Vector3.ZERO)
	for id in _keys:
		var at := lerpf(_down[id], 0.0, 1.0 - exp(-shift / (_KEY_TAU_S * 3.0)))
		_down[id] = at
		_keys[id].transform = _model.keys[id].translated_local(Vector3(0, -_KEY_DOWN_M * at, 0))
	if _switches == null:
		return
	if not is_equal_approx(_blind_down, _switches.blind_down()):
		_blind_down = lerpf(_blind_down, _switches.blind_down(), 1.0 - exp(-shift / _BLIND_TAU_S))
		if absf(_blind_down - _switches.blind_down()) < 0.002:
			_blind_down = _switches.blind_down()
		_show_blind()
	var strokes := _switches.wiper_strokes()
	if strokes > 0.0 or _stroke > 0.0:
		# A stroke that has begun is finished, so that the wipers always come to rest where they started.
		var before := _stroke
		_stroke = fposmod(_stroke + shift * (strokes if strokes > 0.0 else 0.6), 1.0)
		if strokes <= 0.0 and _stroke < before:
			_stroke = 0.0
		_pose_wipers()


func _wheel_angle() -> float:
	return (_model.wheel_at.basis.inverse() * _wheel.transform.basis).get_euler().z


func _show_blind() -> void:
	if _blind == null:
		return
	_blind.visible = _blind_down > 0.004
	_blind.set_instance_shader_parameter(&"down", _blind_down)


func _pose_wipers() -> void:
	var out := 0.5 - 0.5 * cos(TAU * _stroke)
	for i in _wipers.size():
		var side := -1.0 if i == 0 else 1.0
		_wipers[i].transform = _model.wipers[i] * Transform3D(Basis(Vector3.BACK, side * deg_to_rad(_WIPER_REST_DEG - _WIPER_REACH_DEG * out)), Vector3.ZERO)


## How far the wipers are through their stroke, 0 at rest.
func wiper_stroke() -> float:
	return _stroke


func blind_shown() -> float:
	return _blind_down


## Where the power and brake controller stands, 1 to −1.
func lever_value() -> float:
	return _lever_value


## The key the ray from `from` along `direction` meets first, in the axes of this node, or an empty name.
func control_at(from: Vector3, direction: Vector3) -> StringName:
	return StringName(hit(from, direction).get("id", &""))


## The first key on the ray as `{id, distance}`, or an empty dictionary.
func hit(from: Vector3, direction: Vector3) -> Dictionary:
	var best := {}
	var half := CabModel.KEY_SIZE * 0.5 + Vector3.ONE * PICK_MARGIN_M
	for id in _model.keys:
		var inverse := _model.keys[id].affine_inverse()
		var at: Variant = AABB(-half, half * 2.0).intersects_ray(inverse * from, inverse.basis * direction)
		if at != null:
			var far := (at as Vector3).distance_to(inverse * from)
			if best.is_empty() or far < float(best["distance"]):
				best = {"id": id, "distance": far}
	return best


## Marks the key the pointer is on; an empty name for none.
func point_at(id: StringName) -> void:
	if id == _pointed:
		return
	for each: StringName in [_pointed, id]:
		if _keys.has(each):
			_keys[each].set_instance_shader_parameter(&"pointed", 1.0 if each == id else 0.0)
	_pointed = id


func pointed() -> StringName:
	return _pointed


## The key goes down and comes up again.
func push(id: StringName) -> void:
	if _down.has(id):
		_down[id] = 1.0


## The pieces drawn, for the tests and the captures.
func pieces() -> Array[MeshInstance3D]:
	var out: Array[MeshInstance3D] = []
	for child in get_children():
		if child is MeshInstance3D:
			out.append(child)
	return out

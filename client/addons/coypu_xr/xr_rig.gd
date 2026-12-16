class_name XrRig
extends XROrigin3D
## The XR rig (T-237, contract 3; ADR 0011 decision 2): an [XROrigin3D] with the headset's [XRCamera3D] and two [XRController3D]s.
## It takes the place the cab rig was built to give it (T-124): the origin is posed in the world, and the head moves freely from it.
##
## The origin is placed through [Origin] from a float64 anchor ([method place_at]), so a shift of the render origin re-places it, and
## its yaw is kept in float64 too. Its basis is a turn about the vertical only: the view never pitches or rolls by itself. The yaw
## changes only through the comfort turns ([method turn_about_head]) or, later, the cab's own motion (T-238).
##
## Each frame, after its own update (the input, then the comfort rules), the rig calls [method Origin.follow] with the head's render
## position, so the render origin follows the viewer in VR as it follows the desktop camera on the desktop (ADR 0026 §3). Its
## `process_priority` is the camera manager's, so the shift lands after the playback and before drawing.

enum Mode { NONE }

const LEFT := XrInput.LEFT
const RIGHT := XrInput.RIGHT
## The hand nodes follow the `aim` pose: the pointer of T-238 casts along it.
const HAND_POSE := &"aim"
## The comfort vignette sits this far in front of the eyes, inside the near plane of nothing: it is drawn last, without depth.
const VIGNETTE_DISTANCE_M := 0.1
const VIGNETTE_SIZE_M := 1.0
const NEAR_M := CameraRig.NEAR_M
const FAR_M := CameraRig.FAR_M

## The review mode (T-238 adds CAB, WALK and TABLE).
var mode := Mode.NONE
## Whether the rig runs its frame (input, comfort, follow). Off while the desktop rig is in use.
var active := false

var _camera: XRCamera3D
var _hands := {}
var _anchor := PackedFloat64Array([0.0, 0.0, 0.0])
var _yaw := 0.0
var _turn_offset := PackedFloat64Array([0.0, 0.0, 0.0])
var _input := XrInput.new()
var _comfort: XrComfort
var _vignette: MeshInstance3D


func _init() -> void:
	name = "XrRig"
	process_priority = 1000
	_camera = XRCamera3D.new()
	_camera.name = "XRCamera3D"
	_camera.near = NEAR_M
	_camera.far = FAR_M
	add_child(_camera)
	for side: StringName in [LEFT, RIGHT]:
		var hand := XRController3D.new()
		hand.name = "LeftHand" if side == LEFT else "RightHand"
		hand.tracker = XrInput.TRACKERS[side]
		hand.pose = HAND_POSE
		add_child(hand)
		_hands[side] = hand
	_vignette = MeshInstance3D.new()
	_vignette.name = "Vignette"
	var quad := QuadMesh.new()
	quad.size = Vector2(VIGNETTE_SIZE_M, VIGNETTE_SIZE_M)
	_vignette.mesh = quad
	_vignette.position = Vector3(0.0, 0.0, -VIGNETTE_DISTANCE_M)
	_vignette.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var material := ShaderMaterial.new()
	material.shader = preload("res://addons/coypu_xr/vignette.gdshader")
	material.render_priority = Material.RENDER_PRIORITY_MAX
	_vignette.material_override = material
	_vignette.visible = false
	_camera.add_child(_vignette)
	_comfort = XrComfort.new()


func camera() -> XRCamera3D:
	return _camera


## The controller of the hand `side` (`left` or `right`).
func hand(side: StringName) -> XRController3D:
	return _hands.get(side)


## The inputs the rig reads, updated once per frame.
func input() -> XrInput:
	return _input


func comfort() -> XrComfort:
	return _comfort


## The comfort vignette, a quad in front of the eyes (its strength is a shader parameter).
func vignette() -> MeshInstance3D:
	return _vignette


## Places the origin at `anchor` (float64, Godot axes relative to the base point) turned `yaw_rad` about the vertical (contract 3). It
## goes through [method Origin.place], so a shift re-places it. The comfort rules start their motion history again.
func place_at(anchor: PackedFloat64Array, yaw_rad: float) -> void:
	_anchor = anchor.duplicate()
	_yaw = yaw_rad
	_turn_offset = PackedFloat64Array([0.0, 0.0, 0.0])
	basis = Basis(Vector3.UP, _yaw)
	Origin.place(self, _anchor)
	_comfort.reset_motion()


## Moves the origin to `anchor` keeping its yaw: the motion the comfort vignette sees (the cab's ride in T-238, a scripted walk in the
## tests). A teleport uses [method place_at] instead, which starts the motion history again.
func move_to(anchor: PackedFloat64Array) -> void:
	_anchor = anchor.duplicate()
	Origin.place(self, _anchor)


## The origin's anchor, float64 and base-relative.
func anchor() -> PackedFloat64Array:
	return _anchor.duplicate()


## The origin's yaw about the vertical, in radians.
func yaw() -> float:
	return _yaw


## The head's position, float64 and base-relative: the anchor plus the head's offset turned by the yaw.
func head_position64() -> PackedFloat64Array:
	return Origin.offset64(_anchor, basis * _camera.position)


## The head's position in render space, the point [method Origin.follow] is given.
func head_render() -> Vector3:
	return position + basis * _camera.position


## The origin's position without the moves the turns made: what the train or the walk moved it by, for the vignette's acceleration.
func motion_position64() -> PackedFloat64Array:
	return Origin.diff64(_anchor, _turn_offset)


## Turns the rig by `angle_rad` about the vertical through the head (contract 6): the head keeps its place in the world, and the origin
## moves around it. Positive turns to the left, as a yaw does.
func turn_about_head(angle_rad: float) -> void:
	var head_offset := _camera.position
	var before := basis * head_offset
	_yaw += angle_rad
	basis = Basis(Vector3.UP, _yaw)
	var after := basis * head_offset
	var moved := before - after
	_anchor = Origin.offset64(_anchor, moved)
	_turn_offset = Origin.offset64(_turn_offset, moved)
	Origin.place(self, _anchor)


## One frame of the rig: the inputs, the comfort turns and vignette, then the origin's follow (contract 3). The session calls it from
## `_process` while the rig is active; a test calls it directly.
func advance(delta: float) -> void:
	_input.update()
	_comfort.update(self, _input, delta)
	Origin.follow(head_render())


func _process(delta: float) -> void:
	if active:
		advance(delta)

class_name XrComfort
extends RefCounted
## The comfort rules in VR (T-237, contract 6; ADR 0026 §8, ADR 0011 decision 5). The view never rotates without the user's input: the
## rig's yaw changes only through the turns here (or the cab's own motion, T-238).
##
## - **Snap turn** (the default): the thumbstick of the pointing hand pushed past 0.7 to a side turns by [member snap_deg] about the head, once; the
##   stick must come back inside 0.3 before it turns again.
## - **Smooth turn** (off by default): while the stick is past 0.3, the rig turns at 90°/s about the head.
## - **The vignette** narrows the view while the rig accelerates horizontally by more than 0.5 m/s². The acceleration is taken from the
##   rig's float64 positions over the last three frames (its motion, not the head's own), filtered with a time constant of 0.25 s.
##   Its strength is `clamp((a − 0.5) / 1.0, 0, 1) · max_strength`; switched off, it stays 0.
##
## The choices are kept in [UserSettings]' `xr` section ([method apply_settings]).

const SNAP_FIRE := 0.7
const SNAP_REARM := 0.3
const SNAP_CHOICES: Array[int] = [15, 30, 45]
const SNAP_DEFAULT_DEG := 30
const SMOOTH_DEG_PER_S := 90.0
const VIGNETTE_FROM := 0.5
const VIGNETTE_RANGE := 1.0
const VIGNETTE_TAU_S := 0.25
## The strongest the vignette gets, at 1.5 m/s² and above.
const MAX_STRENGTH := 0.6
const STRENGTH_PARAM := &"strength"

var snap_deg := SNAP_DEFAULT_DEG
var smooth_turn := false
var vignette_on := true
var max_strength := MAX_STRENGTH
## What the stick has turned the user by so far, in radians, positive to the left.
var turned := 0.0

var _armed := true
## The last three motion positions (float64, base-relative) and the frame times between them.
var _positions: Array[PackedFloat64Array] = []
var _steps: Array[float] = []
var _acceleration := 0.0
var _strength := 0.0


## Takes the user's choices from `settings` (the `xr` section).
func apply_settings(settings: UserSettings) -> void:
	snap_deg = settings.xr_snap_deg()
	smooth_turn = settings.xr_smooth_turn()
	vignette_on = settings.xr_vignette()


## One frame: the turn the pointing hand's thumbstick asks for (none while the walk aims a jump with it, T-313), then the vignette for the
## rig's motion. The vignette node is shown only while its strength is above zero.
func update(rig: XrRig, input: XrInput, delta: float) -> void:
	var aiming := rig.mode == XrRig.Mode.WALK and rig.walk().is_aiming()
	if aiming:
		_armed = false
	var angle := 0.0 if aiming else turn_for(input.axis(input.pointing).x, delta)
	if angle != 0.0:
		turned += angle
		rig.turn_about_head(angle)
	var strength := feed_motion(rig.motion_position64(), delta)
	var node := rig.vignette()
	node.visible = strength > 0.0
	(node.material_override as ShaderMaterial).set_shader_parameter(STRENGTH_PARAM, strength)


## The turn, in radians, that the stick's `x` asks for in a frame of `delta` seconds (positive to the left). A snap turns once per push;
## a smooth turn turns while the stick is held.
func turn_for(x: float, delta: float) -> float:
	if smooth_turn:
		if absf(x) <= SNAP_REARM:
			_armed = true
			return 0.0
		return -signf(x) * deg_to_rad(SMOOTH_DEG_PER_S) * delta if _armed else 0.0
	if _armed and absf(x) > SNAP_FIRE:
		_armed = false
		return -signf(x) * deg_to_rad(float(snap_deg))
	if not _armed and absf(x) < SNAP_REARM:
		_armed = true
	return 0.0


## Takes the rig's motion position for a frame of `delta` seconds and returns the vignette's strength.
func feed_motion(position: PackedFloat64Array, delta: float) -> float:
	_positions.append(position.duplicate())
	_steps.append(delta)
	if _positions.size() > 3:
		_positions.remove_at(0)
		_steps.remove_at(0)
	if _positions.size() == 3 and _steps[1] > 0.0 and _steps[2] > 0.0:
		var raw := horizontal_acceleration(_positions[0], _positions[1], _positions[2], _steps[1], _steps[2])
		_acceleration += (raw - _acceleration) * (1.0 - exp(-delta / VIGNETTE_TAU_S))
	_strength = strength_for(_acceleration) if vignette_on else 0.0
	return _strength


## The vignette's strength for a filtered acceleration of `a` m/s².
func strength_for(a: float) -> float:
	return clampf((a - VIGNETTE_FROM) / VIGNETTE_RANGE, 0.0, 1.0) * max_strength


## The horizontal acceleration through three positions `dt1` and `dt2` seconds apart, in float64.
static func horizontal_acceleration(
	p0: PackedFloat64Array, p1: PackedFloat64Array, p2: PackedFloat64Array, dt1: float, dt2: float
) -> float:
	var ax := ((p2[0] - p1[0]) / dt2 - (p1[0] - p0[0]) / dt1) / ((dt1 + dt2) * 0.5)
	var az := ((p2[2] - p1[2]) / dt2 - (p1[2] - p0[2]) / dt1) / ((dt1 + dt2) * 0.5)
	return sqrt(ax * ax + az * az)


## The filtered acceleration, m/s².
func acceleration() -> float:
	return _acceleration


## The vignette's last strength, 0..[member max_strength].
func strength() -> float:
	return _strength


## Forgets the motion history: a teleport or a new placement is not an acceleration.
func reset_motion() -> void:
	_positions.clear()
	_steps.clear()
	_acceleration = 0.0
	_strength = 0.0

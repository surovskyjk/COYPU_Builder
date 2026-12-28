class_name TableGesture
extends RefCounted
## The table-top's gestures (T-238 B, contract 6; ADR 0026 §4): pure maths, from the grips to the model's focus, yaw and scale.
##
## The model is the world drawn on the table: the world point [member focus] (float64, base-relative) sits at the table's centre
## [member table_top] (room space: the 3D view's own frame, where the headset and the table are), turned by [member yaw] about the
## vertical and scaled down by [member denominator]. The world node's transform is [method world_transform]:
## `translate(table_top) · rotate_y(yaw) · scale(1 / denominator) · translate(−focus_render)`.
##
## [method update] takes one frame of the two grips, each hand's position in room space in float64:
## - **One hand** held over two frames drags the model: the focus moves by the hand's horizontal motion times the denominator, against
##   the motion, so the world point under the hand stays under it.
## - **Two hands** held over two frames scale the model by the ratio of their horizontal distance (twice as far apart halves the
##   denominator) and turn it by the change in the angle of the horizontal vector between them, both about their midpoint: the world
##   point under the old midpoint goes to the new one.
## - Only the horizontal parts of the hands are read, and the model is only ever turned about the vertical: pitch and roll never
##   change, so the model stays level. The hands never change the focus's height; it follows the ground by itself ([method follow_ground]).
##
## The denominator stays within [member min_denominator], the closest scale the user allows, and [constant MAX_DENOMINATOR]. A hand whose grip starts in a frame moves
## nothing in that frame; it moves the model from the next one.

const DEFAULT_DENOMINATOR := 500.0
## The closest scale there is; a user can set a farther one (T-340).
const MIN_DENOMINATOR := 10.0
const MAX_DENOMINATOR := 20000.0
## The panel's scale presets.
const PRESETS: Array[int] = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000]
## Two hands closer than this, horizontally, neither scale nor turn the model: their angle and ratio mean nothing.
const MIN_SPAN_M := 0.05
## The focus stays at its height until the ground under it is this far from the table's top, in the room. Then it goes there, by this time
## constant, until it is this close: near ground neither trembles nor climbs into the user's face (T-340).
const LEVEL_FROM_M := 0.02
const LEVEL_TO_M := 0.002
const LEVEL_TAU_S := 0.15

## The world point at the table's centre, float64, base-relative (Godot axes).
var focus := PackedFloat64Array([0.0, 0.0, 0.0])
## The table's centre on its top, float64, in room space.
var table_top := PackedFloat64Array([0.0, 0.0, 0.0])
## The model's turn about the vertical, radians, positive to the left as a Godot yaw is.
var yaw := 0.0
## The scale is 1 : denominator.
var denominator := DEFAULT_DENOMINATOR
## The closest scale the hands and the presets reach, 1 : this.
var min_denominator := MIN_DENOMINATOR

var _levelling := false
## Each hand's position in room space on the frame before, or an empty array while its grip was not held.
var _before := {XrInput.LEFT: PackedFloat64Array(), XrInput.RIGHT: PackedFloat64Array()}


func _init(focus_at: PackedFloat64Array = PackedFloat64Array([0.0, 0.0, 0.0]),
		top: PackedFloat64Array = PackedFloat64Array([0.0, 0.0, 0.0]), yaw_rad: float = 0.0,
		scale_denominator: float = DEFAULT_DENOMINATOR, closest: float = MIN_DENOMINATOR) -> void:
	min_denominator = closest
	focus = focus_at.duplicate()
	table_top = top.duplicate()
	yaw = yaw_rad
	denominator = clamp_denominator(scale_denominator, min_denominator)


## The denominator `value` within the table's range, whose closest scale is 1 : `closest`.
static func clamp_denominator(value: float, closest: float = MIN_DENOMINATOR) -> float:
	return clampf(value, closest, MAX_DENOMINATOR)


## The world node's transform for a table centre `top` (room space), a yaw, a scale of 1 : `scale_denominator` and the focus at
## `focus_render` (render space): `translate(top) · rotate_y(yaw) · scale(1 / denominator) · translate(−focus_render)`.
static func world_transform(top: Vector3, yaw_rad: float, scale_denominator: float, focus_render: Vector3) -> Transform3D:
	var turn := Basis(Vector3.UP, yaw_rad).scaled(Vector3.ONE / scale_denominator)
	return Transform3D(turn, top - turn * focus_render)


## The world node's transform for this gesture's state, with the focus at `focus_render` (render space): [method world_transform] of the
## table's centre, the yaw and the denominator. The model turns about the vertical only.
func world_transform_at(focus_render: Vector3) -> Transform3D:
	return world_transform(Vector3(table_top[0], table_top[1], table_top[2]), yaw, denominator, focus_render)


## The horizontal vector (`x`, `z`) turned by `angle` about the vertical, in float64, as `[x, z]`: what `Basis(Vector3.UP, angle)` does
## to it.
static func turned(x: float, z: float, angle: float) -> PackedFloat64Array:
	var c := cos(angle)
	var s := sin(angle)
	return PackedFloat64Array([x * c + z * s, -x * s + z * c])


## The world point (float64, base-relative) shown at the room point `room` (float64): the inverse of the world node's transform,
## taken in float64. Its height is the focus's plus the room height above the table's top times the denominator.
func room_to_world64(room: PackedFloat64Array) -> PackedFloat64Array:
	var offset := turned(room[0] - table_top[0], room[2] - table_top[2], -yaw)
	return PackedFloat64Array([
		focus[0] + offset[0] * denominator,
		focus[1] + (room[1] - table_top[1]) * denominator,
		focus[2] + offset[1] * denominator,
	])


## Sets the scale to 1 : `value`, clamped, about the table's centre: the focus stays where it is.
func set_denominator(value: float) -> void:
	denominator = clamp_denominator(value, min_denominator)


## The closest scale is 1 : `closest` from now on; a model that is closer goes back to it (T-340).
func set_closest(closest: float) -> void:
	min_denominator = closest
	denominator = clamp_denominator(denominator, closest)


## One frame of `delta` seconds over ground that is `height_m` high at the focus (base-relative): the focus goes there once it is far off.
func follow_ground(height_m: float, delta: float) -> void:
	var off := absf(height_m - focus[1]) / denominator
	if not is_finite(off) or off <= (LEVEL_TO_M if _levelling else LEVEL_FROM_M):
		_levelling = false
		return
	_levelling = true
	focus = PackedFloat64Array([focus[0], focus[1] + (height_m - focus[1]) * (1.0 - exp(-delta / LEVEL_TAU_S)), focus[2]])


## Forgets the hands of the frame before: the next frame's grips move nothing.
func release() -> void:
	for side: StringName in _before:
		_before[side] = PackedFloat64Array()


## One frame of the grips: whether each hand's grip is held and its position in room space (float64 x, y, z, read only while held).
func update(left_held: bool, left: PackedFloat64Array, right_held: bool, right: PackedFloat64Array) -> void:
	var left_before: PackedFloat64Array = _before[XrInput.LEFT]
	var right_before: PackedFloat64Array = _before[XrInput.RIGHT]
	var left_moved := left_held and not left_before.is_empty()
	var right_moved := right_held and not right_before.is_empty()
	if left_moved and right_moved:
		_two_hands(left_before, right_before, left, right)
	elif left_moved and not right_held:
		_one_hand(left_before, left)
	elif right_moved and not left_held:
		_one_hand(right_before, right)
	_before[XrInput.LEFT] = left.duplicate() if left_held else PackedFloat64Array()
	_before[XrInput.RIGHT] = right.duplicate() if right_held else PackedFloat64Array()


## A drag: the world point that was under the hand goes to where the hand is now.
func _one_hand(from: PackedFloat64Array, to: PackedFloat64Array) -> void:
	var moved := turned(to[0] - from[0], to[2] - from[2], -yaw)
	focus = PackedFloat64Array([focus[0] - moved[0] * denominator, focus[1], focus[2] - moved[1] * denominator])


## A pinch and a turn about the midpoint: the scale follows the ratio of the hands' horizontal distance, the yaw the change of the
## angle of the vector between them, and the world point under the old midpoint goes to the new one.
func _two_hands(a: PackedFloat64Array, b: PackedFloat64Array, a_now: PackedFloat64Array, b_now: PackedFloat64Array) -> void:
	var vx := b[0] - a[0]
	var vz := b[2] - a[2]
	var wx := b_now[0] - a_now[0]
	var wz := b_now[2] - a_now[2]
	var span := sqrt(vx * vx + vz * vz)
	var span_now := sqrt(wx * wx + wz * wz)
	var mid := PackedFloat64Array([(a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5, (a[2] + b[2]) * 0.5])
	var mid_now := PackedFloat64Array([(a_now[0] + b_now[0]) * 0.5, (a_now[1] + b_now[1]) * 0.5, (a_now[2] + b_now[2]) * 0.5])
	var held := room_to_world64(mid)
	if span >= MIN_SPAN_M and span_now >= MIN_SPAN_M:
		denominator = clamp_denominator(denominator * span / span_now, min_denominator)
		yaw += atan2(vz * wx - vx * wz, vx * wx + vz * wz)
	var offset := turned(mid_now[0] - table_top[0], mid_now[2] - table_top[2], -yaw)
	focus = PackedFloat64Array([held[0] - offset[0] * denominator, focus[1], held[2] - offset[1] * denominator])

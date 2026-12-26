class_name OrbitCamera
extends CameraRig
## Default camera (T-124): pivots about a focus point, mouse-drag to rotate, wheel to zoom, middle-drag to
## pan. Distance-scaled pan speed and multiplicative zoom keep it equally usable at 5 m and at 5 km, and
## the elevation is clamped a few degrees short of vertical so [method Node3D.look_at] never receives a
## view direction parallel to its up hint (the gimbal flip AC2 calls out) -- clamping is simpler and
## cheaper than special-casing the exact pole.
##
## Pitch convention: `_pitch` (and [method pitch]) is the camera's *elevation above the horizontal plane
## through the focus*, in radians. Positive is above, so the camera's height over the focus is
## `distance * sin(pitch)`. It is clamped to `[MIN_ELEVATION, MAX_PITCH]`: the camera never drops below
## the focus plane (once M3 adds terrain, a view from below the ground shows nothing). Dragging the mouse
## up (negative `relative.y`) raises the elevation, so the view becomes more top-down.
##
## "Follows the consist with damping": only the *chase* -- the anchor point easing toward the lead car's
## position -- is damped ([constant FOLLOW_TAU_SEC]); the user's own rotate/zoom/pan input is applied
## immediately, with no lag of its own, so the camera stays responsive to the mouse the way a sandbox
## game's does, rather than feeling like a CAD viewport waiting to catch up. A manual pan persists as an
## offset from the (still-following) anchor rather than fighting it every frame.

## Chosen so a mid-speed passing train (Kralupy's fixture runs at highway-ish speeds) drifts smoothly into
## frame over roughly half a second rather than snapping to its new position or trailing so far behind
## that a fast train visibly outruns the pivot.
const FOLLOW_TAU_SEC := 0.6

const MIN_DISTANCE_M := 1.0
const MAX_DISTANCE_M := 20000.0
const DEFAULT_DISTANCE_M := 60.0

const ROTATE_SPEED := 0.005
const ZOOM_STEP_FACTOR := 0.9
const PAN_SPEED := 0.0015

## Lowest elevation (about 1 degree) above the focus plane; the camera never goes below it.
const MIN_ELEVATION := 0.02

const DEFAULT_PITCH := 0.35

## The distance a fly-to keeps, clamped to these metres (T-156 B1): an object is neither lost in the view nor filling it.
const HOLD_MIN_DISTANCE_M := 80.0
const HOLD_MAX_DISTANCE_M := 400.0
## T-207 A: a span fly-to fits its ends in this share of the free rectangle's width and of its height (the span fills the view).
const SPAN_FILL := 0.8

## A few degrees short of PI/2: beyond that the view direction and the `Vector3.UP` hint `look_at` uses
## become parallel and the resulting basis degenerates (AC2's "no gimbal flip at the pole").
const MAX_PITCH := 1.45

var _trainset: TrainsetNode
var _table: AlignmentTable

## The pivot, base-relative in float64 (T-233, Part B, contract 4): the chase's anchor, its damped copy and the held point. The pan offset
## is a difference in world axes, not a position, so it stays a Vector3.
var _anchor64 := PackedFloat64Array([0.0, 0.0, 0.0])
var _damped64 := PackedFloat64Array([0.0, 0.0, 0.0])
var _pan_offset := Vector3.ZERO

var _yaw := -0.6
var _pitch := DEFAULT_PITCH
var _distance := DEFAULT_DISTANCE_M

var _rotating := false
var _panning := false

## The held focus (T-156 B1): while held, the camera eases to this point instead of following the train, until following resumes.
var _held := false
var _held64 := PackedFloat64Array([0.0, 0.0, 0.0])

## Whether a focus has been placed on the bound alignment (T-199 item 21): a rebuild of that alignment keeps it.
var _focused := false
var _focus_epoch := -1  # the project epoch the focus was taken in (T-199 item 21)


func distance() -> float:
	return _distance


func pitch() -> float:
	return _pitch


func yaw() -> float:
	return _yaw


## How far the user has moved the view from what it follows, in metres.
func pan_offset() -> Vector3:
	return _pan_offset


## Sets the view the rig looks from: the yaw in radians, and the pitch and the distance clamped as the mouse input clamps them (T-155 C
## fix 4: a capture shot names its orbit view through this). The focus and the pan are left as they are.
func set_view(yaw_rad: float, pitch_rad: float, distance_m: float) -> void:
	_yaw = yaw_rad
	_pitch = clampf(pitch_rad, MIN_ELEVATION, MAX_PITCH)
	_distance = clampf(distance_m, MIN_DISTANCE_M, MAX_DISTANCE_M)


## Stands the camera at `eye` (base-relative, float64) looking along `forward`, at once and held there (T-230: a review topic's viewpoint).
## The pitch is clamped as the mouse clamps it; the focus is put the rig's distance along the view, so the camera stands exactly at `eye`
## and turns about the point it looks at. A view that looks up or level keeps its place and looks down at the least pitch.
func look_from(eye: PackedFloat64Array, forward: Vector3) -> void:
	var look := forward.normalized()
	_yaw = atan2(-look.x, -look.z)
	_pitch = clampf(asin(clampf(-look.y, -1.0, 1.0)), MIN_ELEVATION, MAX_PITCH)
	var cos_pitch := cos(_pitch)
	_held = true
	_pan_offset = Vector3.ZERO
	_held64 = PackedFloat64Array([
		eye[0] - cos_pitch * sin(_yaw) * _distance,
		eye[1] - sin(_pitch) * _distance,
		eye[2] - cos_pitch * cos(_yaw) * _distance,
	])
	_damped64 = _held64.duplicate()


func bind_subject(trainset: TrainsetNode, _controller: PlaybackController) -> void:
	_trainset = trainset


## The corridor mesh itself is irrelevant to the orbit camera; only the table's station range matters, to
## give [method focus_station] something to place the pivot against as soon as one exists. A rebuild of the alignment already focused
## keeps the focus the user has (T-199 item 21): a Go to made while it runs is not undone when it binds.
## A bind of the alignment already focused is a rebuild (T-199 item 21): the focus, a Go to included, stays. Any other bind starts
## at the alignment's start.
func bind_corridor(_corridor: TrackCorridor, table: AlignmentTable) -> void:
	var rebuilt := _focused and _focus_epoch == Session.project_epoch() and _table != null and table != null \
		and _table.alignment_id() == table.alignment_id()
	_table = table
	if table != null and not rebuilt:
		focus_station(table.station_start())


func update_table(table: AlignmentTable) -> void:
	_table = table


func focus_station(s: float) -> void:
	_held = false
	if _table == null:
		return
	_anchor64 = _table.position64_at(s)
	_pan_offset = Vector3.ZERO
	_damped64 = _anchor64.duplicate()
	_focused = true
	_focus_epoch = Session.project_epoch()


## Holds the focus at `point` (T-156 B1): the camera eases there, at its current distance clamped to 80 to 400 m, and stays, until
## following resumes ([method resume_follow], a focus_station, or a mode change). `point` is base-relative and float64 (T-233).
## `offset_px` (T-156 B2, T-199 item 1) puts `point` that many pixels right of the view's centre and down by `offset_px.y` (left and up when
## negative), so a fly-to frames its target in the part of the view a window leaves free, vertically as well as horizontally. The focus moves
## the other way, along the camera's right and up, at the held distance.
func hold_at(point: PackedFloat64Array, offset_px: Vector2 = Vector2.ZERO) -> void:
	_distance = clampf(_distance, HOLD_MIN_DISTANCE_M, HOLD_MAX_DISTANCE_M)
	_hold(point, offset_px)


## Holds the middle of the span from `first` to `last` (T-207 A, the Compare dialog's Go to), at the distance that fits the span in the
## part of the view the panels leave: `free_px` is that part and `view_px` the whole view, both in pixels. The span's extent across
## and up the view is at most [constant SPAN_FILL] of the free rectangle, so its ends are inside it and it fills it. The distance is
## the one the camera keeps, clamped to [constant MIN_DISTANCE_M] and [constant MAX_DISTANCE_M], not to the hold's range. The points are
## base-relative and float64 (T-233); only their difference, the extent, is narrowed.
func hold_span(first: PackedFloat64Array, last: PackedFloat64Array, offset_px: Vector2, free_px: Vector2, view_px: Vector2) -> void:
	_distance = clampf(_span_distance(Origin.vector_of(Origin.diff64(last, first)), free_px, view_px), MIN_DISTANCE_M, MAX_DISTANCE_M)
	_hold(Origin.mid64(first, last), offset_px)


func _span_distance(extent: Vector3, free_px: Vector2, view_px: Vector2) -> float:
	if free_px.x <= 0.0 or free_px.y <= 0.0 or view_px.y <= 0.0:
		return _distance
	var across := absf(extent.dot(_camera_right())) * view_px.y / (SPAN_FILL * free_px.x)
	var up := absf(extent.dot(_camera_up())) * view_px.y / (SPAN_FILL * free_px.y)
	var height_m := maxf(across, up)
	return height_m / (2.0 * tan(deg_to_rad(_camera.fov) * 0.5))


func _hold(point: PackedFloat64Array, offset_px: Vector2) -> void:
	_held = true
	_pan_offset = Vector3.ZERO
	var shift := -_camera_right() * _shift_m(offset_px.x) + _camera_up() * _shift_m(offset_px.y)
	_held64 = Origin.offset64(point, shift)


## The camera's right and up directions in world axes, as [method update] places it.
func _camera_right() -> Vector3:
	return Vector3(cos(_yaw), 0.0, -sin(_yaw))


func _camera_up() -> Vector3:
	return Vector3(-sin(_pitch) * sin(_yaw), cos(_pitch), -sin(_pitch) * cos(_yaw))


## The distance along the camera's right or up, in metres, that moves a point `offset_px` pixels across the view at the held distance: the
## vertical field of view spans the view's height in pixels (the camera keeps the height). Zero when the rig is not in a viewport.
func _shift_m(offset_px: float) -> float:
	if offset_px == 0.0 or not _camera.is_inside_tree():
		return 0.0
	var viewport := _camera.get_viewport()
	var height := viewport.get_visible_rect().size.y if viewport != null else 0.0
	if height <= 0.0:
		return 0.0
	return offset_px * 2.0 * _distance * tan(deg_to_rad(_camera.fov) * 0.5) / height


## Whether the focus is held at a point rather than following the train (T-156 B1).
func is_held() -> bool:
	return _held


## The camera follows the train again (T-156 B1): the damped anchor eases back to it.
func resume_follow() -> void:
	_held = false


## The point the camera looks at, base-relative in float64: the damped anchor plus the pan offset (T-144 B, T-233).
func focus_point64() -> PackedFloat64Array:
	return Origin.offset64(_damped64, _pan_offset)


func activated() -> void:
	_held = false
	_damped64 = _target_anchor64()


func update(delta: float) -> void:
	_damped64 = CameraRig.damp64(_damped64, _target_anchor64(), delta, FOLLOW_TAU_SEC)
	# The look-at point is [method focus_point64], so the x-ray zone and the camera cannot disagree about it (T-144 B review item 4). The
	# camera's place is computed in float64 from the pivot and narrowed only after `O` is subtracted (T-233, Part B).
	var focus := focus_point64()
	var cos_pitch := cos(_pitch)
	var camera := PackedFloat64Array([
		focus[0] + cos_pitch * sin(_yaw) * _distance,
		focus[1] + sin(_pitch) * _distance,
		focus[2] + cos_pitch * cos(_yaw) * _distance,
	])
	_camera.global_position = Origin.local_of(camera)
	_camera.look_at(Origin.local_of(focus), Vector3.UP)


## Actions, not scancodes (`project.godot`'s `[input]` map: `camera_orbit_rotate`/`camera_orbit_pan`/
## `camera_zoom_in`/`camera_zoom_out`) -- so M4 can rebind mouse-drag rotate/pan and wheel zoom without
## touching this file.
func handle_input(event: InputEvent) -> void:
	if event.is_action_pressed("camera_follow_train"):
		resume_follow()
	elif event.is_action_pressed("camera_orbit_rotate"):
		_rotating = true
	elif event.is_action_released("camera_orbit_rotate"):
		_rotating = false
	elif event.is_action_pressed("camera_orbit_pan"):
		_panning = true
	elif event.is_action_released("camera_orbit_pan"):
		_panning = false
	elif event.is_action_pressed("camera_zoom_in"):
		_zoom(ZOOM_STEP_FACTOR)
	elif event.is_action_pressed("camera_zoom_out"):
		_zoom(1.0 / ZOOM_STEP_FACTOR)
	elif event is InputEventMouseMotion and (_rotating or _panning):
		var motion := (event as InputEventMouseMotion).relative
		if _rotating:
			_yaw -= motion.x * ROTATE_SPEED
			_pitch = clampf(_pitch - motion.y * ROTATE_SPEED, MIN_ELEVATION, MAX_PITCH)
		if _panning:
			pan_by(motion)


## Moves the view as a drag of `motion` pixels does.
func pan_by(motion: Vector2) -> void:
	var right := _camera.global_transform.basis.x
	var up := _camera.global_transform.basis.y
	_pan_offset += (-right * motion.x + up * motion.y) * PAN_SPEED * _distance


## Distance-scaled zoom (task requirement): a fixed *fraction* per wheel notch, not a fixed metre step, so
## a notch is equally meaningful whether the camera is 5 m or 5 km out.
func _zoom(factor: float) -> void:
	_distance = clampf(_distance * factor, MIN_DISTANCE_M, MAX_DISTANCE_M)


## The point the chase eases towards, base-relative. The lead car's body is read in render space and taken back to the base point, so the
## pivot is the same point whatever the render origin is (T-233, Part B).
func _target_anchor64() -> PackedFloat64Array:
	if _held:
		return _held64
	if _trainset != null and _trainset.car_count() > 0:
		return Origin.render_to_base(_trainset.car(0).body().global_position)
	return _anchor64

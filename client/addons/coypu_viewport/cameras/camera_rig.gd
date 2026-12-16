class_name CameraRig
extends Node3D
## Shared base for [OrbitCamera]/[WaysideCamera]/[CabCamera] (T-124): the one `Camera3D` each rig owns
## plus its near/far planes, and the one damping helper every mode's own follow/look-at logic uses. ADR
## 0004: every position handled by a rig is already base-point-relative Godot space -- nothing below (or
## in any subclass) ever calls `Origin.to_godot`; `Origin.from_godot` would only be legitimate for a
## display readout, and none of these rigs performs one. ADR 0007: [method update] is called once per
## frame by [CameraManager] and does local arithmetic only -- no RPC, no `await`, no per-frame allocation.
##
## The `Camera3D` child is built in [method _init], not [method Node3D._ready], so the rig's local structure exists
## before any tree does. Godot 4 reads a global transform only inside a live [SceneTree] (outside one it returns the
## identity), so a unit test that reads a rig's global position adds it to its tree first (`test_camera_rigs.gd`
## does, with `_in_tree`). Nothing here needs the tree except the automatic `_process`/`_unhandled_input` callbacks
## [CameraManager] itself uses.
##
## Near/far: 0.05 m lets the cab rig sit close to the car's own geometry without near-clipping; 20000 m
## covers the Kralupy corridor's full ~18 km span at the orbit camera's farthest zoom -- the same `far`
## the temporary T-103 camera already used, so this task does not change what is visible end to end, only
## how the viewpoint is controlled.

const NEAR_M := 0.05
const FAR_M := 20000.0

var _camera: Camera3D


func _init() -> void:
	_camera = Camera3D.new()
	_camera.name = "Camera3D"
	_camera.near = NEAR_M
	_camera.far = FAR_M
	add_child(_camera)


func camera() -> Camera3D:
	return _camera


## `trainset`/`controller` may be null (no run wired yet, or none ever will be for a bare LandXML import)
## -- every rig must tolerate that quietly, since [CameraManager] binds cameras as soon as each dependency
## exists, in whichever order that happens to be.
func bind_subject(_trainset: TrainsetNode, _controller: PlaybackController) -> void:
	pass


func bind_corridor(_corridor: TrackCorridor, _table: AlignmentTable) -> void:
	pass


## Takes `table` as the frame table of the alignment already bound, which an edit has patched (T-174): the rig keeps its station, its
## hold and its pan, unlike [method bind_corridor], which refocuses it on the start.
func update_table(_table: AlignmentTable) -> void:
	pass


## Repositions instantly (no easing) -- an explicit "go to this station" command, unlike the continuous
## damped following [method update] performs every frame during playback.
func focus_station(_s: float) -> void:
	pass


## The point this rig looks at or about, in render space (T-144 B, T-233): the x-ray zone is centred on it. It is the base-relative
## [method focus_point64] less the render origin, so it is the same point as the rig's float64 pivot, narrowed only here.
func focus_point() -> Vector3:
	return Origin.local_of(focus_point64())


## The point this rig looks at or about, base-relative in float64 (T-233, Part B, contract 4): a rig keeps its pivot in this frame, so a
## shift of the render origin leaves it where it is, and the camera's render position is derived from it each frame. The default is the
## camera's own position.
func focus_point64() -> PackedFloat64Array:
	return Origin.render_to_base(_camera.global_position)


## Takes `point` (base-relative, float64) as the focus, as the camera manager hands it over from the mode it leaves (T-175). A rig that
## has no focus of its own ignores it.
func take_focus(_point: PackedFloat64Array) -> void:
	pass


## Recomputes this rig's `Camera3D` transform for one frame. Called explicitly by [CameraManager], not
## via this node's own automatic `_process` -- see [CameraManager]'s header for why.
func update(_delta: float) -> void:
	pass


## Mouse/keyboard input specific to this rig (only [OrbitCamera] does anything with it).
## [CameraManager] forwards whatever input its own mode-switch actions did not consume to the active rig
## alone.
func handle_input(_event: InputEvent) -> void:
	pass


## Called by [CameraManager] whenever this rig becomes the active mode, so a rig can snap its own damped
## state to its immediate target instead of visibly easing in from a stale value nobody drove for however
## many frames it spent inactive.
func activated() -> void:
	pass


## Exponential smoothing towards `target`, frame-rate independent: `alpha = 1 - exp(-delta / tau)`. `tau`
## is the time constant (seconds to close ~63% of the remaining gap) -- see each subclass for the value
## it chose and why.
static func damp_vector(current: Vector3, target: Vector3, delta: float, tau: float) -> Vector3:
	if tau <= 0.0:
		return target
	return current.lerp(target, 1.0 - exp(-delta / tau))


## [method damp_vector] for a base-relative float64 point (T-233, Part B): the same smoothing, in 64-bit scalars.
static func damp64(current: PackedFloat64Array, target: PackedFloat64Array, delta: float, tau: float) -> PackedFloat64Array:
	if tau <= 0.0:
		return target.duplicate()
	return Origin.lerp64(current, target, 1.0 - exp(-delta / tau))

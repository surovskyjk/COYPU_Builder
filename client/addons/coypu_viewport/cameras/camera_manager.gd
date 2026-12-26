class_name CameraManager
extends Node3D
## Owns the camera rigs (T-124) and is the *only* place that flips a `Camera3D.current` or calls
## `TrackCorridor.update_lod` -- both per the task's invariants, so LOD can never be driven by a stale or
## inactive viewpoint. Replaces T-103's temporary free-look `Camera3D` in `scene/main.gd`.
##
## Each [CameraRig] computes its own transform in [method CameraRig.update], called explicitly from this
## node's own `_process` rather than relying on Godot's automatic per-node `_process` on the rigs
## themselves -- that keeps the per-frame ordering (rig transform, then the one `update_lod` call reading
## it) exact and same-frame, and keeps every rig's math callable directly from a test without first adding
## it to a live [SceneTree] (see [CameraRig]'s header).
##
## Mode-switch input (`camera_mode_orbit`/`camera_mode_wayside`/`camera_mode_cab`/`camera_mode_front`, defined in
## `project.godot`'s input map, not hard-coded scancodes, so M4 can rebind them) is handled here; any event
## a mode switch didn't consume is forwarded to the active rig alone ([method CameraRig.handle_input]) --
## only [OrbitCamera] currently does anything with it.
##
## Rig construction happens in [method _init], the same reason [CameraRig] builds its own `Camera3D` child
## there: [method set_mode]/[method bind_subject]/[method bind_corridor]/[method focus_station]/
## [method active_camera] all need to work on a freshly-constructed manager without it first being added
## to a live tree, since `client/tests/unit/test_camera_rigs.gd` exercises them that way.

## PLAN (T-175) is the plan view's rig, which the composition root installs ([method install_rig]): the manager builds those before it.
## FRONT rides in front of the train (T-327).
enum Mode { ORBIT, WAYSIDE, CAB, FRONT, PLAN }

signal mode_changed(mode: Mode)

var _mode := Mode.ORBIT
var _rigs: Array[CameraRig] = []
var _corridor: TrackCorridor
var _table: AlignmentTable
var _subject: TrainsetNode
var _controller: PlaybackController

## Whether the desktop calls [method Origin.follow] once per frame (T-233, contract 5). A VR rig turns it off and calls follow itself.
var follow_enabled := true
## Where the track's level of detail is chosen from, when not the active rig's camera: `() -> Vector3` in render space (T-238 A: the
## headset's head while in VR). Empty uses the active rig's camera.
var lod_viewpoint := Callable()


func _init() -> void:
	# The last `_process` of the frame, so a shift of the render origin lands before drawing and after the rigs and the playback (T-233).
	process_priority = 1000
	var orbit := OrbitCamera.new()
	orbit.name = "OrbitCamera"
	var wayside := WaysideCamera.new()
	wayside.name = "WaysideCamera"
	var cab := CabCamera.new()
	cab.name = "CabCamera"

	var front := FrontCamera.new()
	front.name = "FrontCamera"

	_rigs = [orbit, wayside, cab, front]
	for rig in _rigs:
		add_child(rig)
	_activate(Mode.ORBIT)


## Installs `rig` as the camera of `mode` (T-175: the plan view, from its own addon). Only the next free mode can be installed. The rig
## gets the subject and the corridor already bound.
func install_rig(mode: Mode, rig: CameraRig) -> void:
	if mode != _rigs.size():
		push_error("CameraManager: mode %d cannot be installed now" % mode)
		return
	_rigs.append(rig)
	add_child(rig)
	rig.camera().current = false
	ViewLook.apply_camera_overlays(rig.camera())
	rig.bind_subject(_subject, _controller)
	if _corridor != null:
		rig.bind_corridor(_corridor, _table)


## Whether `mode` has a camera: the plan view has one only once it is installed.
func has_mode(mode: Mode) -> bool:
	return mode >= 0 and mode < _rigs.size()


## Switches to `mode`. A rig that can take a focus (the plan view) starts where the mode it replaces looked, so switching between
## the plan and 3D keeps the place. A mode with no camera is ignored.
func set_mode(mode: Mode) -> void:
	if mode == _mode or not has_mode(mode):
		return
	var focus := _rigs[_mode].focus_point64()
	if _rigs[mode].has_method(&"take_focus"):
		_rigs[mode].call(&"take_focus", focus)
	_activate(mode)
	mode_changed.emit(mode)
	EventBus.camera_changed.emit(mode)


func mode() -> Mode:
	return _mode


func active_camera() -> Camera3D:
	return _rigs[_mode].camera()


## The focus of the active rig, in render space (T-144 B): the point the x-ray zone is centred on.
func focus_point() -> Vector3:
	return _rigs[_mode].focus_point()


## The focus of the active rig, base-relative in float64 (T-233, Part B).
func focus_point64() -> PackedFloat64Array:
	return _rigs[_mode].focus_point64()


## Testability accessor beyond the fixed contract above: lets a test confirm that switching modes leaves
## every *other* rig's `Camera3D.current` false, not just that the active one's is true.
func camera_for(mode: Mode) -> Camera3D:
	return _rigs[mode].camera()


func bind_subject(trainset: TrainsetNode, controller: PlaybackController) -> void:
	_subject = trainset
	_controller = controller
	for rig in _rigs:
		rig.bind_subject(trainset, controller)


func bind_corridor(corridor: TrackCorridor, table: AlignmentTable) -> void:
	_corridor = corridor
	_table = table
	for rig in _rigs:
		rig.bind_corridor(corridor, table)


## Gives every rig `table`, the patched frame table of the alignment already bound (T-174), without refocusing any of them: an edit
## leaves the view where the user put it.
func update_table(table: AlignmentTable) -> void:
	_table = table
	for rig in _rigs:
		rig.update_table(table)


## All modes reposition to this station -- see each rig's own `focus_station` for what "reposition" means
## to it (the cab rig has no station concept of its own and treats this as a no-op).
func focus_station(s: float) -> void:
	for rig in _rigs:
		rig.focus_station(s)


## Flies the orbit camera to `point` and holds it there (T-156 B1): the view switches to the orbit camera, which eases to the point
## and stays until following resumes. The point is base-relative and float64 (T-233). `offset_px` puts the point that many pixels right of
## the view's centre, and down by `offset_px.y` (T-199 item 1, see [method OrbitCamera.hold_at]).
func fly_to(point: PackedFloat64Array, offset_px: Vector2 = Vector2.ZERO) -> void:
	set_mode(Mode.ORBIT)
	_orbit().hold_at(point, offset_px)


## T-207 A: flies to the span from `first` to `last` and holds its middle, beside the panels: see [method OrbitCamera.hold_span].
func fly_to_span(first: PackedFloat64Array, last: PackedFloat64Array, offset_px: Vector2, free_px: Vector2, view_px: Vector2) -> void:
	set_mode(Mode.ORBIT)
	_orbit().hold_span(first, last, offset_px, free_px, view_px)


## Whether the orbit camera holds a point instead of following the train (T-156 B1).
func is_held() -> bool:
	return _orbit().is_held()


func _orbit() -> OrbitCamera:
	return _rigs[Mode.ORBIT] as OrbitCamera


func _activate(mode: Mode) -> void:
	_mode = mode
	for i in _rigs.size():
		_rigs[i].camera().current = i == mode
	ViewLook.apply_camera_overlays(_rigs[mode].camera())
	_rigs[mode].activated()


## Key events are not taken here (T-162): the shell's gate decides whether a camera key may act, and hands it to [method forward_input].
func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey:
		return
	forward_input(event)


## Hands `event` to the camera the view shows (T-156 B1, D2). The 3D view calls it for its own input; a window that holds the focus, such
## as the change report, passes its F key here, so F means the same in both.
func forward_input(event: InputEvent) -> void:
	if event.is_action_pressed("camera_mode_orbit"):
		set_mode(Mode.ORBIT)
	elif event.is_action_pressed("camera_mode_wayside"):
		set_mode(Mode.WAYSIDE)
	elif event.is_action_pressed("camera_mode_cab"):
		set_mode(Mode.CAB)
	elif event.is_action_pressed("camera_mode_front"):
		set_mode(Mode.FRONT)
	else:
		_rigs[_mode].handle_input(event)


func _process(delta: float) -> void:
	var rig := _rigs[_mode]
	rig.update(delta)
	# A shift moves the render origin, so the rig's camera is derived again in the new frame, before the LOD reads it (T-233, contract 5).
	if follow_enabled and Origin.follow(rig.camera().global_position):
		rig.update(0.0)
	if _corridor != null:
		_corridor.update_lod(lod_viewpoint.call() if lod_viewpoint.is_valid() else rig.camera().global_position)

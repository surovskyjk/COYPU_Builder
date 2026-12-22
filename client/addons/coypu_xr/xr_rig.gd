class_name XrRig
extends XROrigin3D
## The XR rig (T-237, contract 3; ADR 0011 decision 2): an [XROrigin3D] with the headset's [XRCamera3D] and two [XRController3D]s.
## It takes the place the cab rig was built to give it (T-124): the origin is posed in the world, and the head moves freely from it.
##
## The origin is placed through [Origin] from a float64 anchor ([method place_at]), so a shift of the render origin re-places it, and
## its yaw is kept in float64 too. Outside the cab its basis is a turn about the vertical only: the view never pitches or rolls by itself.
## The yaw changes only through the comfort turns ([method turn_about_head]) or the cab's own motion.
##
## The review modes (T-238 A, contracts 1 to 5; ADR 0026 §4): [method set_mode] switches between none, the cab ride ([XrCabMode]) and
## the walkthrough ([XrWalkMode]); the wrist panel ([XrWristPanel]) on the left hand and the pointer ([XrPointer]) on the right are the
## rig's own children. The panel's controls call the same APIs the desktop does: the [PlaybackController] bound with
## [method bind_subject], the rig's modes, and the session's Leave VR ([signal leave_requested]).
##
## Each frame, after its own update (the input, the panel, the mode, the comfort rules, then the pointer), the rig calls
## [method Origin.follow] with the head's render position, so the render origin follows the viewer in VR as it follows the desktop camera
## on the desktop (ADR 0026 §3). Its `process_priority` is the camera manager's, so the shift lands after the playback and before drawing.
##
## T-238 B adds the table-top ([XrTableMode], contract 6) and measuring ([XrMeasureTool], contract 7). In the table-top the world node is
## transformed, and the origin's transform relative to it is the inverse of the world node's times the viewer's pose in the room, so the
## viewer keeps its size and place in the room while [method tracking_to_world] and [method head_render] map the tracking space into
## the world frame. The render origin then follows the focus ([method viewpoint_render]), and the streaming layers choose their tiles
## from the head mapped into the world ([method stream_camera]). With Measure on, the right trigger at the scene sets the measuring
## points from the pointer's float64 hit.

## The mode changed.
signal mode_changed(mode: Mode)
## The panel's Leave VR was pressed: the session leaves.
signal leave_requested()

enum Mode { NONE, CAB, WALK, TABLE }

const LEFT := XrInput.LEFT
const RIGHT := XrInput.RIGHT
## The hand nodes follow the `aim` pose: the pointer casts along it.
const HAND_POSE := &"aim"
## The comfort vignette sits this far in front of the eyes, inside the near plane of nothing: it is drawn last, without depth.
const VIGNETTE_DISTANCE_M := 0.1
const VIGNETTE_SIZE_M := 1.0
## The teleport's fade sits just behind the vignette, as large.
const FADE_DISTANCE_M := 0.11
const NEAR_M := CameraRig.NEAR_M
const FAR_M := CameraRig.FAR_M
## Why a mode cannot be entered (contract 4): a key, as [XrSession]'s reasons are; [method reason_text] gives its sentence.
const CAB_NO_RUN := "xr.cab_no_run"
const MODE_NAMES := {Mode.NONE: &"", Mode.CAB: XrPanelUi.CAB, Mode.WALK: XrPanelUi.WALK, Mode.TABLE: XrPanelUi.TABLE}
## The panel's timing line is read from the monitor this often, and only while the panel shows.
const TIMING_REFRESH_S := 0.5

## The review mode.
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
var _fade: MeshInstance3D
var _panel := XrWristPanel.new()
var _pointer := XrPointer.new()
var _arc := TeleportArc.new()
var _cab := XrCabMode.new()
var _walk := XrWalkMode.new()
var _table_mode := XrTableMode.new()
var _measure: XrMeasureTool
var _measuring := false
## The camera the streaming layers read their viewpoint from in the table-top: a camera that never draws, kept at the head mapped into
## the world frame.
var _stream := Camera3D.new()
var _sun: DirectionalLight3D
var _desktop_focus := PackedFloat64Array()
var _collision: XrPointingCollision
var _subject: TrainsetNode
var _playback: PlaybackController
var _table: AlignmentTable
var _monitor: FrameTimingMonitor
var _since_timing := INF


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
	_vignette = _eye_quad("Vignette", VIGNETTE_DISTANCE_M, preload("res://addons/coypu_xr/vignette.gdshader"))
	_fade = _eye_quad("Fade", FADE_DISTANCE_M, null)
	_comfort = XrComfort.new()
	add_child(_panel)
	add_child(_pointer)
	add_child(_arc)
	_stream.name = "StreamViewpoint"
	_stream.top_level = true
	_stream.current = false
	add_child(_stream)
	_wire_panel()


func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE and _measure != null and is_instance_valid(_measure) and _measure.get_parent() == null:
		_measure.free()


## A quad in front of the eyes, drawn last and without depth: the vignette's shader, or a black fade when `shader` is null.
func _eye_quad(quad_name: String, distance_m: float, shader: Shader) -> MeshInstance3D:
	var node := MeshInstance3D.new()
	node.name = quad_name
	var quad := QuadMesh.new()
	quad.size = Vector2(VIGNETTE_SIZE_M, VIGNETTE_SIZE_M)
	node.mesh = quad
	node.position = Vector3(0.0, 0.0, -distance_m)
	node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if shader != null:
		var material := ShaderMaterial.new()
		material.shader = shader
		material.render_priority = Material.RENDER_PRIORITY_MAX
		node.material_override = material
	else:
		var flat := StandardMaterial3D.new()
		flat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		flat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		flat.no_depth_test = true
		flat.albedo_color = Color(0.0, 0.0, 0.0, 0.0)
		flat.render_priority = Material.RENDER_PRIORITY_MAX - 1
		node.material_override = flat
	node.visible = false
	_camera.add_child(node)
	return node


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


func panel() -> XrWristPanel:
	return _panel


func pointer() -> XrPointer:
	return _pointer


func arc() -> TeleportArc:
	return _arc


func cab() -> XrCabMode:
	return _cab


func walk() -> XrWalkMode:
	return _walk


func table_mode() -> XrTableMode:
	return _table_mode


## The measuring tool. It is made when first asked for, and put under the world node, beside the rig.
func measure() -> XrMeasureTool:
	if _measure == null or not is_instance_valid(_measure):
		_measure = XrMeasureTool.new()
		_measure.changed.connect(_refresh_panel)
	if _measure.get_parent() == null:
		var world := Origin.world_node()
		var parent: Node = world if world != null and is_instance_valid(world) and world.is_inside_tree() else get_parent()
		if parent != null:
			parent.add_child(_measure)
	return _measure


## The measuring markers' scale: the table-top's denominator, 1 elsewhere. Nothing is made for it.
func set_marker_scale(value: float) -> void:
	if _measure != null and is_instance_valid(_measure):
		_measure.set_marker_scale(value)


func is_measuring() -> bool:
	return _measuring


## Switches Measure on or off. Switched on, the tool's node goes under the world node, beside the rig. Switched off, the measurement
## stays until Clear.
func set_measuring(on: bool) -> void:
	_measuring = on
	if on:
		measure()
	_refresh_panel()


## Clears the measurement, if there is one.
func clear_measurement() -> void:
	if _measure != null and is_instance_valid(_measure):
		_measure.clear()


## The camera the terrain, the context and the drawn tracks choose their tiles from: the headset's, and in the table-top one kept at
## the head mapped into the world frame (contract 6), which never draws.
func stream_camera() -> Camera3D:
	return _stream if mode == Mode.TABLE else _camera


## The light of the sun, which the table-top turns with the model.
func set_sun(light: DirectionalLight3D) -> void:
	_sun = light


## The desktop view's centre when VR was entered (float64, base-relative): the table-top's focus when it is entered from no mode.
func set_desktop_focus(focus: PackedFloat64Array) -> void:
	_desktop_focus = focus.duplicate()


## The point the render origin follows and the pointing collision is built around (render space): the head, and in the table-top the
## model's focus.
func viewpoint_render() -> Vector3:
	return _table_mode.focus_render() if mode == Mode.TABLE else head_render()


## The frame-timing monitor whose last second the panel shows.
func set_monitor(monitor: FrameTimingMonitor) -> void:
	_monitor = monitor


## The pointing collision the pointer, the arc and the ground probes cast against.
func set_collision(collision: XrPointingCollision) -> void:
	_collision = collision
	_pointer.set_collision(collision)
	if collision != null:
		collision.set_viewpoint_source(viewpoint_render)


func collision() -> XrPointingCollision:
	return _collision


## The scene's pick dispatcher (`main.pick_ray`), for the pointer; `takes_reach` when it takes the reach as a third argument (T-240).
func set_pick_ray(pick_ray: Callable, takes_reach: bool = false) -> void:
	_pointer.set_pick_ray(pick_ray, takes_reach)


## The run the cab rides and the panel's transport drives: the consist, its playback, and the frame table it runs on. Nulls unbind it;
## the cab is then left for no mode.
func bind_subject(trainset: TrainsetNode, playback: PlaybackController, table: AlignmentTable) -> void:
	_subject = trainset
	_playback = playback
	_table = table
	if mode == Mode.CAB and not XrCabMode.available(_playback, _subject):
		set_mode(Mode.NONE)
	_refresh_panel()


func subject() -> TrainsetNode:
	return _subject


func playback() -> PlaybackController:
	return _playback


func table() -> AlignmentTable:
	return _table


## Why `wanted` cannot be entered now, as a key, or "" when it can. The cab needs a bound run ([constant CAB_NO_RUN]).
func mode_refusal(wanted: Mode) -> String:
	if wanted == Mode.CAB and not XrCabMode.available(_playback, _subject):
		return CAB_NO_RUN
	return ""


## The sentence of a refusal key, in the user's language.
static func reason_text(key: String) -> String:
	match key:
		CAB_NO_RUN:
			return TranslationServer.translate("The cab needs a run. Load a run with a trainset on the desktop first.")
	return ""


## Switches to `wanted` (contracts 4 to 6). Returns false, and changes nothing, when it cannot be entered. Entering the cab recentres the
## seat; entering the walk puts the user on the ground; entering the table-top sets the table in front of the head with the model's focus
## at its centre ([method table_focus]), and leaving it puts the world back at full scale first.
func set_mode(wanted: Mode) -> bool:
	if not mode_refusal(wanted).is_empty():
		return false
	var before := mode
	if wanted == Mode.TABLE and before == Mode.TABLE:
		return true
	var focus := table_focus(before) if wanted == Mode.TABLE else PackedFloat64Array()
	if before == Mode.TABLE:
		_table_mode.leave(self)
	mode = wanted
	_arc.hide_arc()
	# The headset does not draw the lead car's own body from the cab, as the desktop cab does not (T-161).
	# Only the body's bit changes: the look's overlay bit is the look's (ViewLook.set_camera_overlays).
	_camera.cull_mask = _camera.cull_mask & ~Car.BODY_LAYER if wanted == Mode.CAB else _camera.cull_mask | Car.BODY_LAYER
	match wanted:
		Mode.CAB:
			_cab.enter(self)
		Mode.WALK:
			_walk.enter(self, before)
		Mode.TABLE:
			_table_mode.enter(self, focus, _sun)
		Mode.NONE:
			if before == Mode.CAB:
				place_at(_anchor, _yaw_of_basis())
	if wanted != Mode.TABLE:
		set_marker_scale(1.0)
	_comfort.reset_motion()
	_refresh_panel()
	mode_changed.emit(mode)
	return true


## The table-top's default focus when it is entered from `from_mode` (contract 6): the head's ground point in the cab or the walk, the
## desktop view's centre from no mode (the head's ground point when none is known).
func table_focus(from_mode: Mode) -> PackedFloat64Array:
	if from_mode == Mode.NONE and _desktop_focus.size() == 3:
		return _desktop_focus.duplicate()
	var head := head_position64()
	return PackedFloat64Array([head[0], XrWalkMode.ground_below(self, head), head[2]])


## Recentres the view: in the cab the head goes back to the eye point, facing the direction of travel (contract 4). The other modes
## leave the user where they stand.
func recentre() -> void:
	if mode == Mode.CAB:
		_cab.recentre(self)


## A station jump from the panel: the train seeks to it in the cab, the walk teleports beside the track there, and the table-top shows
## the track there at the table's centre.
func station_jump(station_m: float) -> void:
	match mode:
		Mode.CAB:
			_cab.station_jump(self, station_m)
		Mode.WALK:
			_walk.station_jump(self, station_m)
		Mode.TABLE:
			if _table != null and _table.row_count() >= 2:
				_table_mode.move_focus(self, _table.position64_at(clampf(station_m, _table.station_start(), _table.station_end())))


## Places the origin at `anchor` (float64, Godot axes relative to the base point) turned `yaw_rad` about the vertical (contract 3). It
## goes through [method Origin.place], so a shift re-places it. The comfort rules start their motion history again.
func place_at(anchor: PackedFloat64Array, yaw_rad: float) -> void:
	_anchor = anchor.duplicate()
	_yaw = yaw_rad
	_turn_offset = PackedFloat64Array([0.0, 0.0, 0.0])
	basis = Basis(Vector3.UP, _yaw)
	Origin.place(self, _anchor)
	_comfort.reset_motion()


## Moves the origin to `anchor` keeping its yaw: the motion the comfort vignette sees (a scripted walk in the tests). A teleport uses
## [method place_at] instead, which starts the motion history again.
func move_to(anchor: PackedFloat64Array) -> void:
	_anchor = anchor.duplicate()
	Origin.place(self, _anchor)


## Poses the origin at `world` (render space relative to the world node), its whole basis included: the cab's ride. The position goes
## back to the base point in float64, so a shift re-places it; the yaw follows the basis.
func ride(world: Transform3D) -> void:
	ride64(Origin.render_to_base(world.origin), world.basis)


## [method ride] with the position given as a float64 anchor (base-relative): the table-top's pose, whose position is the room's
## origin mapped into the world in float64.
func ride64(anchor: PackedFloat64Array, rig_basis: Basis) -> void:
	_anchor = anchor.duplicate()
	basis = rig_basis
	_yaw = _yaw_of_basis()
	Origin.place(self, _anchor)


## The origin's anchor, float64 and base-relative.
func anchor() -> PackedFloat64Array:
	return _anchor.duplicate()


## The origin's yaw about the vertical, in radians.
func yaw() -> float:
	return _yaw


## The head's position, float64 and base-relative: the anchor plus the head's offset turned by the origin's basis.
func head_position64() -> PackedFloat64Array:
	return Origin.offset64(_anchor, basis * _camera.position)


## The head's position in render space, the point [method Origin.follow] is given.
func head_render() -> Vector3:
	return position + basis * _camera.position


## The tracking space in render space relative to the world node: the origin's transform there.
func tracking_to_world() -> Transform3D:
	return Transform3D(basis, Origin.local_of(_anchor))


## The origin's position without the moves the turns made: what the train or the walk moved it by, for the vignette's acceleration. In
## the table-top the viewer stands still in the room, whatever the model does.
func motion_position64() -> PackedFloat64Array:
	if mode == Mode.TABLE:
		return PackedFloat64Array([0.0, 0.0, 0.0])
	return Origin.diff64(_anchor, _turn_offset)


## Turns the rig by `angle_rad` about the vertical through the head (contract 6): the head keeps its place in the world, and the origin
## moves around it. Positive turns to the left, as a yaw does. In the cab the seat turns instead, about the head, as the train rides on.
func turn_about_head(angle_rad: float) -> void:
	if mode == Mode.TABLE:
		_table_mode.turn(self, angle_rad)
		return
	if mode == Mode.CAB:
		var riding := _anchor.duplicate()
		_cab.turn(self, angle_rad)
		_cab.update(self)
		_turn_offset = Origin.offset64(_turn_offset, Origin.vector_of(Origin.diff64(_anchor, riding)))
		return
	var head_offset := _camera.position
	var before := basis * head_offset
	_yaw += angle_rad
	basis = Basis(Vector3.UP, _yaw)
	var after := basis * head_offset
	var moved := before - after
	_anchor = Origin.offset64(_anchor, moved)
	_turn_offset = Origin.offset64(_turn_offset, moved)
	Origin.place(self, _anchor)


## The nearest pointing hit of the segment `from` → `to` (render space, world-node frame), or empty without a pointing collision.
func cast(from: Vector3, to: Vector3) -> Dictionary:
	return _collision.cast(from, to) if _collision != null else {}


## [method cast] as a Callable, for the teleport arc.
func cast_callable() -> Callable:
	return cast


## The teleport's fade: 0 clear, 1 black.
func set_fade(amount: float) -> void:
	_fade.visible = amount > 0.0
	(_fade.material_override as StandardMaterial3D).albedo_color = Color(0.0, 0.0, 0.0, clampf(amount, 0.0, 1.0))


func fade() -> float:
	return (_fade.material_override as StandardMaterial3D).albedo_color.a if _fade.visible else 0.0


## One frame of the rig: the inputs, the panel, the mode (the cab's ride, the walk's arc or the table's gestures), the comfort turns and
## vignette, the pointer and the measuring, then the origin's follow (contract 3). In the table-top the model is drawn again after a
## shift, and the nodes beyond its footprint are hidden. The session calls it from `_process` while the rig is active; a test calls it
## directly.
func advance(delta: float) -> void:
	_input.update()
	_panel.update(_input, _camera.transform)
	match mode:
		Mode.CAB:
			_cab.update(self)
		Mode.WALK:
			_walk.update(self, _input, delta)
		Mode.TABLE:
			_table_mode.update(self, _input)
	_comfort.update(self, _input, delta)
	var reach := _table_mode.pointer_reach(self) if mode == Mode.TABLE else XrPointer.MAX_M
	_pointer.update(_input.pose(RIGHT, &"aim"), tracking_to_world(), _panel, _input.pressed(RIGHT, &"trigger_click"), reach)
	if _measuring and not _pointer.on_panel() and _input.just_pressed(RIGHT, &"trigger_click"):
		measure().press(_pointer.hit())
	_refresh_panel()
	_since_timing += delta
	if _panel.visible and _since_timing >= TIMING_REFRESH_S and _monitor != null and is_instance_valid(_monitor):
		_since_timing = 0.0
		_panel.ui().set_timing(_monitor.live())
	if Origin.follow(viewpoint_render()) and mode == Mode.TABLE:
		_table_mode.apply(self)
	if mode == Mode.TABLE:
		_table_mode.refresh_shown(self, delta)


func _process(delta: float) -> void:
	if active:
		advance(delta)


func _yaw_of_basis() -> float:
	var forward := -basis.z
	return atan2(-forward.x, -forward.z)


func _wire_panel() -> void:
	var ui := _panel.ui()
	ui.play_pressed.connect(_transport.bind(&"toggle"))
	ui.slower_pressed.connect(_transport.bind(&"slower"))
	ui.faster_pressed.connect(_transport.bind(&"faster"))
	ui.station_entered.connect(station_jump)
	ui.viewpoint_pressed.connect(_on_viewpoint)
	ui.recentre_pressed.connect(recentre)
	ui.leave_pressed.connect(leave_requested.emit)
	ui.measure_pressed.connect(func() -> void: set_measuring(not _measuring))
	ui.clear_pressed.connect(clear_measurement)
	ui.scale_chosen.connect(_on_scale_chosen)


## Calls the transport method `method` of the bound playback, as the desktop's transport does.
func _transport(method: StringName) -> void:
	if _playback != null and is_instance_valid(_playback):
		_playback.call(method)


func _on_viewpoint(viewpoint: StringName) -> void:
	match viewpoint:
		XrPanelUi.CAB:
			set_mode(Mode.CAB)
		XrPanelUi.WALK:
			set_mode(Mode.WALK)
		XrPanelUi.TABLE:
			set_mode(Mode.TABLE)


func _on_scale_chosen(denominator: int) -> void:
	if mode == Mode.TABLE:
		_table_mode.set_denominator(self, float(denominator))
		_refresh_panel()


## Shows the rig's state on the panel: the transport, whether the cab can be entered, the mode, the table's scale and the measurement.
## Each setter changes its control only when the state differs.
func _refresh_panel() -> void:
	var ui := _panel.ui()
	var bound := _playback != null and is_instance_valid(_playback) and _playback.is_bound()
	ui.set_playing(bound and _playback.is_playing())
	ui.set_rate(_playback.rate() if bound else 1.0)
	var refusal := mode_refusal(Mode.CAB)
	ui.set_cab_enabled(refusal.is_empty(), reason_text(refusal))
	ui.set_viewpoint(MODE_NAMES[mode])
	ui.set_table_scale(_table_mode.denominator(), mode == Mode.TABLE)
	var tool := _measure if _measure != null and is_instance_valid(_measure) else null
	ui.set_measuring(_measuring, tool.text() if tool != null and (_measuring or tool.has_measurement()) else "")

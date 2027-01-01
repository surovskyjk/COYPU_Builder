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
##
## T-313 makes it explain itself: the controllers are drawn in the hands ([XrHandModel], or the runtime's own, [XrRuntimeModels]) with
## what each button does beside it ([XrButtonLabels], from [XrActions]), and the welcome and Show me how ([XrGuide]) stand on the panel.
## The hands have roles, `pointing` and `holding` ([XrInput]), which swap for a left-handed user. The menu button, or the holding hand's
## upper button, opens and closes the panel; held for [constant HOLD_S] it recentres, which brings the user back to a good position in
## every mode ([method recentre]). A seated user's eyes are raised to a standing height ([method lift]).

## The mode changed.
signal mode_changed(mode: Mode)
## The panel's Leave VR was pressed: the session leaves.
signal leave_requested()

## FRONT rides in front of the train (T-327).
enum Mode { NONE, CAB, WALK, TABLE, FRONT }

## The modes that ride on the train, and need a run.
const RIDES: Array[Mode] = [Mode.CAB, Mode.FRONT]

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
const MODE_NAMES := {Mode.NONE: &"", Mode.CAB: XrPanelUi.CAB, Mode.WALK: XrPanelUi.WALK, Mode.TABLE: XrPanelUi.TABLE,
	Mode.FRONT: XrPanelUi.FRONT}
## The panel's timing line is read from the monitor this often, and only while the panel shows.
const TIMING_REFRESH_S := 0.5
## Held this long, the button that opens the panel recentres instead.
const HOLD_S := 0.8
## The eyes of a standing person above the floor, which a seated user's are raised to, and the least a lift is ever for: a head lower than
## [constant LOST_HEAD_M] when a standing user recentres means that the runtime does not know the floor.
const STANDING_EYE_M := 1.65
const LOST_HEAD_M := 0.7
const MAX_LIFT_M := 1.4
## VR entered with the headset off the head begins anew once it is worn and the head has been calm for [constant SETTLE_S]: upright, and
## moving slower than these. A head that never is settles after [constant SETTLE_MOST_S].
const SETTLE_S := 0.25
const SETTLE_MOST_S := 3.0
const CALM_M_S := 0.35
const CALM_DEG_S := 60.0
const UPRIGHT := 0.6
## The vibrations: `[amplitude, seconds]` for the ray coming onto a button, a press, and a thing done.
const BUZZ_HOVER := [0.15, 0.012]
const BUZZ_PRESS := [0.45, 0.03]
const BUZZ_DONE := [0.6, 0.12]
const HAPTIC := "haptic"
## What the user did, counted for the tour ([method deeds]): what the app did by itself is none of it.
const RECENTRED := &"recentred"
const STARTED := &"started"
const STOPPED := &"stopped"
const SENT := &"sent"

## The review mode.
var mode := Mode.NONE
## Whether the rig runs its frame (input, comfort, follow). Off while the desktop rig is in use.
var active := false
## Whether the headset is on the user's head ([method XrSession.session_focused]); the session keeps it.
var worn := true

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
var _desk: CabRide
var _sun: DirectionalLight3D
var _desktop_focus := PackedFloat64Array()
var _collision: XrPointingCollision
var _subject: TrainsetNode
var _playback: PlaybackController
var _table: AlignmentTable
var _monitor: FrameTimingMonitor
var _since_timing := INF
var _settings: UserSettings
var _models := {}  # side -> XrHandModel
var _runtime_models := XrRuntimeModels.new()
var _labels := XrButtonLabels.new()
var _guide := XrGuide.new()
var _tour := XrTour.new()  # T-325
var _deeds := {}
var _sent_to := 0.0
var _lift := 0.0
var _turns := 0
var _held_s := 0.0
var _hold_done := false
var _entry_anchor := PackedFloat64Array()
var _entry_yaw := 0.0
var _seated := false
var _settle := false  # VR has just begun, and the head has not been seen yet
var _was_off := false  # it began with the headset off the head
var _worn_s := 0.0
var _calm_s := 0.0
var _seen := Transform3D.IDENTITY  # the head in the last frame, while it settles
var _resume := {}  # where a VR the runtime ended goes on ([method keep_place])
var _welcome := false
var _places := Callable()
var _line := Callable()
var _map_jump := XrMapJump.new()  # T-328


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
	for side: StringName in [LEFT, RIGHT]:
		var model := XrHandModel.new(side)
		add_child(model)
		_models[side] = model
	_runtime_models.name = "RuntimeModels"
	add_child(_runtime_models)
	add_child(_labels)
	add_child(_panel)
	add_child(_tour.card())
	add_child(_pointer)
	add_child(_arc)
	_stream.name = "StreamViewpoint"
	_stream.top_level = true
	_stream.current = false
	add_child(_stream)
	add_child(_table_mode.sides())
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
	if is_riding() and not XrCabMode.available(_playback, _subject):
		set_mode(Mode.NONE)
	refresh_places()
	_refresh_panel()


func subject() -> TrainsetNode:
	return _subject


func playback() -> PlaybackController:
	return _playback


## The frame table VR's places and chainages are on: the bound run's, or without a run the drawn line's.
func table() -> AlignmentTable:
	if _table == null and _line.is_valid():
		return _line.call()
	return _table


## Why `wanted` cannot be entered now, as a key, or "" when it can. The cab needs a bound run ([constant CAB_NO_RUN]).
func mode_refusal(wanted: Mode) -> String:
	if wanted in RIDES and not XrCabMode.available(_playback, _subject):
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
		Mode.CAB, Mode.FRONT:
			_cab.front = wanted == Mode.FRONT
			_cab.enter(self)
		Mode.WALK:
			_walk.enter(self, before)
		Mode.TABLE:
			_table_mode.enter(self, focus, _sun)
		Mode.NONE:
			if before in RIDES:
				place_at(_anchor, _yaw_of_basis())
	if wanted != Mode.TABLE:
		set_marker_scale(1.0)
	_comfort.reset_motion()
	_labels.restart()
	refresh_places()
	_panel.ui().set_choices(choice_texts())  # the drawing distance is the new mode's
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


## The one way back from a lost or odd position (T-313, contract 5), in every mode:
## - in the cab, and in front of the train, the head goes back to the eye point, facing the direction of travel (T-238, contract 4);
## - in the walk the user stands on the ground under them, or where they last stood when there is none;
## - on the table-top the table stands before the user again;
## - in no mode the user is back where VR was entered.
## A seated user's eyes are raised anew from where the head is now, and a panel in the room comes back before the user.
func recentre() -> void:
	_measure_lift()
	match mode:
		Mode.CAB, Mode.FRONT:
			_cab.recentre(self)
		Mode.WALK:
			_recentre_walk()
		Mode.TABLE:
			_table_mode.recentre(self)
		Mode.NONE:
			if _entry_anchor.size() == 3:
				_return_to_entry()
				stand_on_ground()
	if _panel.is_placed():
		_panel.place_in_room(_camera.transform, XrWristPanel.WELCOME_M if _guide.is_open() else XrWristPanel.ROOM_M)
	_tour.on_recentred(self)
	buzz(_input.holding, BUZZ_DONE)


## The user's own Recentre, by the button held or on the panel.
func _user_recentres() -> void:
	_count(RECENTRED)
	recentre()


## Where the user last sent the train from the panel, in metres along the line: a place of the list, or a chainage typed.
func sent_to() -> float:
	return _sent_to


## How often the user has done `deed`: [constant RECENTRED], [constant STARTED] or [constant STOPPED] the train, or [constant SENT] it
## somewhere.
func deeds(deed: StringName) -> int:
	return int(_deeds.get(deed, 0))


func _count(deed: StringName) -> void:
	_deeds[deed] = deeds(deed) + 1


func _recentre_walk() -> void:
	var head := head_position64()
	var spot := _walk.last_spot()
	if not XrWalkMode.hit_below(self, head).is_empty():
		spot = PackedFloat64Array([head[0], XrWalkMode.ground_below(self, head), head[2]])
	if spot.size() == 3:
		_walk.teleport_to(self, spot)


## Puts the user's feet on the ground under them when it is not where they stand: the tour's made-up ground came or went.
func stand_on_ground() -> void:
	if mode != Mode.NONE and mode != Mode.WALK:
		return
	var head := head_position64()
	var floor_y := _anchor[1] - _lift
	# From the eyes down: a bridge or a roof overhead is not the ground.
	var under := cast(Origin.local(head[0], maxf(head[1], floor_y + 1.0), head[2]), Origin.local(head[0], floor_y - XrWalkMode.PROBE_UP_M, head[2]))
	if under.is_empty():
		return
	var ground := Origin.render_to_base(under["position"])[1]
	if absf(ground - floor_y) < 0.02:
		return
	if mode == Mode.WALK:
		_walk.teleport_to(self, PackedFloat64Array([head[0], ground, head[2]]))
	else:
		place_at(PackedFloat64Array([_anchor[0], ground + _lift, _anchor[2]]), _yaw)


func _return_to_entry() -> void:
	var head := _camera.transform
	var forward := -head.basis.z
	var yaw_now := _entry_yaw - atan2(-forward.x, -forward.z)
	var offset := Basis(Vector3.UP, yaw_now) * Vector3(head.origin.x, 0.0, head.origin.z)
	place_at(PackedFloat64Array([_entry_anchor[0] - float(offset.x), _entry_anchor[1] + _lift, _entry_anchor[2] - float(offset.z)]), yaw_now)


## A station jump from the panel: the train seeks to it in the cab, the walk teleports beside the track there, and the table-top shows the
## track there at the table's centre. From no mode the walk begins there (T-313).
func station_jump(station_m: float) -> void:
	var line := table()
	if mode == Mode.NONE and line != null and line.row_count() >= 2:
		set_mode(Mode.WALK)
	match mode:
		Mode.CAB, Mode.FRONT:
			_cab.station_jump(self, station_m)
		Mode.WALK:
			_walk.station_jump(self, station_m)
		Mode.TABLE:
			if line != null and line.row_count() >= 2:
				_table_mode.move_focus(self, line.position64_at(clampf(station_m, line.station_start(), line.station_end())))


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
	_turns += 1
	if mode == Mode.TABLE:
		_table_mode.turn(self, angle_rad)
		return
	if is_riding():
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
## vignette, the pointer and the measuring, the controllers and their labels, then the origin's follow (contract 3). In the table-top the
## model is drawn again after a shift, and the nodes beyond its footprint are hidden. The session calls it from `_process` while the rig is
## active; a test calls it directly.
func advance(delta: float) -> void:
	_input.update()
	if _settle and _ready_to_settle(delta):
		_settle_in()
	_update_buttons(delta)
	_panel.update(_input, _camera.transform)
	match mode:
		Mode.CAB, Mode.FRONT:
			_cab.update(self)
		Mode.WALK:
			_walk.update(self, _input, delta)
		Mode.TABLE:
			_table_mode.update(self, _input)
			_table_mode.level(self, delta)
	if mode != Mode.TABLE:
		_table_mode.prepare(self)
	_comfort.update(self, _input, delta)
	var trigger := &"trigger_click"
	# While a jump is aimed only the arc shows: a ray to another place beside it would say two things.
	_pointer.visible = XrInput.has_pose(_input.pointing) and not (mode == Mode.WALK and _walk.is_aiming())
	var aim := _input.pose(_input.pointing, &"aim")
	var pulled := _input.pressed(_input.pointing, trigger)
	var span := _table_mode.pointer_span(self, aim) if mode == Mode.TABLE else Vector2(0.0, XrPointer.MAX_M)
	_pointer.update(aim, tracking_to_world(), _surface_before(aim, pulled), pulled, span.y, span.x)
	_work_desk(pulled)
	if _measuring and not _guide.is_open() and not _tour.holds_trigger() and not _pointer.on_panel() and _input.just_pressed(_input.pointing, trigger):
		measure().press(_pointer.hit())
		buzz(_input.pointing, BUZZ_PRESS)
	_guide.update(self, delta)
	_tour.update(self, delta)
	_map_jump.update(self, delta)
	_update_hands(delta)
	_refresh_panel()
	_since_timing += delta
	if _panel.visible and _since_timing >= TIMING_REFRESH_S and _monitor != null and is_instance_valid(_monitor):
		_since_timing = 0.0
		_panel.ui().set_timing(_monitor.live())
	if Origin.follow(viewpoint_render()) and mode == Mode.TABLE:
		_table_mode.apply(self)
	if mode == Mode.TABLE:
		_table_mode.refresh_shown(self, delta)


## Whether the user rides on the train, in its cab or in front of it.
func is_riding() -> bool:
	return mode in RIDES


## The keys of the driver's desk (T-327), which the ray points at and the trigger presses.
func set_desk(desk: CabRide) -> void:
	_desk = desk


## The desk under the ray, unless a panel is before it: the key is marked, and the trigger presses it.
func _work_desk(pulled: bool) -> void:
	if _desk == null or mode != Mode.CAB or not _pointer.visible:
		return
	var from := _pointer.global_position
	var along := -_pointer.global_basis.z.normalized()
	var was := _desk.pointed()
	var found := _desk.hit_on(from, along) if not _pointer.on_panel() else {}
	if found.is_empty():
		_desk.point_at_nothing()
		return
	_pointer.end_at(float(found["distance"]), pulled)
	_desk.point(from, along)
	if _desk.pointed() != was:
		buzz(_input.pointing, BUZZ_HOVER)
	if _input.just_pressed(_input.pointing, &"trigger_click") and _desk.press(from, along):
		buzz(_input.pointing, BUZZ_PRESS)


## The panel or the tour's card, whichever the ray from `aim` meets first; the other one learns that the ray is not on it.
func _surface_before(aim: Transform3D, trigger: bool) -> XrPointedSurface:
	var card := _tour.card()
	if not card.visible:
		return _panel
	var direction := -aim.basis.z
	var panel_first := _panel.visible and _panel.hit_distance(aim.origin, direction) < card.hit_distance(aim.origin, direction)
	(card if panel_first else _panel).miss(trigger)
	return _panel if panel_first else card


## The buttons that work the same in every mode (T-313): the panel's button pressed shortly opens and closes the panel, held it recentres;
## the holding hand's lower button is Help; and in the cab the pointing hand's lower button plays and pauses.
func _update_buttons(delta: float) -> void:
	var held := _input.pressed(LEFT, &"menu_button") or _input.pressed(RIGHT, &"menu_button") or _input.pressed(_input.holding, &"by_button")
	if held:
		_held_s += delta
		if _held_s >= HOLD_S and not _hold_done:
			_hold_done = true
			_user_recentres()
	elif _held_s > 0.0:
		if not _hold_done and not _guide.on_menu(self):
			_panel.toggle()
		_held_s = 0.0
		_hold_done = false
	if _input.just_pressed(_input.holding, &"ax_button"):
		_toggle_labels()
	if is_riding() and _input.just_pressed(_input.pointing, &"ax_button"):
		_transport(&"toggle")


## Help: labels that show go, whether always on or in the first seconds of a mode, and labels that do not show stay on.
func _toggle_labels() -> void:
	if _labels.is_shown(LEFT) or _labels.is_shown(RIGHT):
		_labels.dismiss()
		if not _labels.always:
			return
	_on_choice(XrPanelUi.LABELS)


## The controllers, their labels, and what the panel says of a controller that is not seen.
func _update_hands(delta: float) -> void:
	var wanted := _guide.wanted() if _guide.is_open() else _tour.wanted()
	for side: StringName in _models:
		var model: XrHandModel = _models[side]
		model.replaced = _runtime_models.draws(side)
		model.places = _runtime_models.places(side) if model.replaced else {}
		model.update(_input, delta)
		var grip := _input.pose(side, &"grip").origin
		var before_panel := _panel.is_behind(_camera.position, grip) or _tour.card().is_behind(_camera.position, grip)
		model.set_before_panel(before_panel)
		_runtime_models.set_before_panel(side, before_panel)
		model.set_hint(wanted["control"] if not wanted.is_empty() and XrActions.on_side({"hand": wanted["hand"]}, side, _input.pointing) else &"")
	var covered := _input.holding if _panel.visible and not _panel.is_placed() else &""
	_labels.update(_input, _camera.transform, _models, mode, tool(), covered, delta)
	_panel.ui().set_status(tracking_text())


## The tool that is on, as [XrActions] names it: `measure`, `markup` or empty.
func tool() -> StringName:
	if _panel.ui().is_markup_on():
		return &"markup"
	return &"measure" if _measuring else &""


## Which controller is not seen, in a sentence, or "" when both are.
static func tracking_text() -> String:
	var left := XrInput.tracked(LEFT)
	var right := XrInput.tracked(RIGHT)
	if left and right:
		return ""
	if not left and not right:
		return TranslationServer.translate("The headset does not see the controllers. Pick them up and press a button.")
	if not left:
		return TranslationServer.translate("The headset does not see the left controller. Pick it up and press a button.")
	return TranslationServer.translate("The headset does not see the right controller. Pick it up and press a button.")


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
	ui.station_entered.connect(func(station_m: float) -> void:
		if is_riding():
			_sent_to = station_m
			_count(SENT)
		station_jump(station_m))
	ui.viewpoint_pressed.connect(_on_viewpoint)
	ui.recentre_pressed.connect(_user_recentres)
	ui.leave_pressed.connect(leave_requested.emit)
	ui.measure_pressed.connect(func() -> void: set_measuring(not _measuring))
	ui.clear_pressed.connect(clear_measurement)
	ui.scale_chosen.connect(_on_scale_chosen)
	ui.choice_pressed.connect(_on_choice)
	ui.place_pressed.connect(_on_place)
	ui.show_me_pressed.connect(func() -> void: _guide.start(self))
	ui.hovered.connect(func() -> void: buzz(_input.pointing, BUZZ_HOVER))
	ui.pressed_any.connect(func() -> void: buzz(_input.pointing, BUZZ_PRESS))
	var pages := ui.guide_pages()
	pages.go_chosen.connect(_on_welcome_way)
	pages.show_me_chosen.connect(func() -> void: _guide.start(self))
	pages.tried.connect(_guide.try_pressed)
	pages.skip_pressed.connect(func() -> void: _guide.next(self))
	pages.end_pressed.connect(func() -> void: _guide.close(self))
	_wire_tour(ui, pages)


## The tour (T-325): it is taken from the welcome and from Help, through the list of its chapters, and driven by its card.
func _wire_tour(ui: XrPanelUi, pages: XrGuidePages) -> void:
	ui.tour_pressed.connect(func() -> void: _guide.chapters(self))
	pages.tour_chosen.connect(func() -> void: _guide.chapters(self))
	pages.chapters_left.connect(func() -> void: _guide.leave_chapters(self))
	pages.leave_pressed.connect(leave_requested.emit)
	pages.chapter_chosen.connect(func(chapter: XrTourChapters.Chapter) -> void:
		_guide.close(self)
		_tour.start(self, chapter))
	pages.forget_pressed.connect(func() -> void:
		var trouble: String = await _tour.steps().delete_remarks()
		if _guide.state() == XrGuide.State.CHAPTERS:
			_guide.chapters(self, trouble))
	var card := _tour.card()
	card.back_pressed.connect(func() -> void: _tour.back(self))
	card.skip_pressed.connect(func() -> void: _tour.skip(self))
	card.end_pressed.connect(func() -> void: _tour.end(self))
	card.leave_pressed.connect(leave_requested.emit)
	card.action_pressed.connect(func(id: StringName) -> void: _tour.act(self, id))
	card.ui().hovered.connect(func() -> void: buzz(_input.pointing, BUZZ_HOVER))
	card.ui().pressed_any.connect(func() -> void: buzz(_input.pointing, BUZZ_PRESS))


func tour() -> XrTour:
	return _tour


## Calls the transport method `method` of the bound playback, as the desktop's transport does.
func _transport(method: StringName) -> void:
	if _playback == null or not is_instance_valid(_playback):
		return
	var ran := _playback.is_playing()
	_playback.call(method)
	if _playback.is_playing() != ran:
		_count(STOPPED if ran else STARTED)


func _on_viewpoint(viewpoint: StringName) -> void:
	match viewpoint:
		XrPanelUi.CAB:
			set_mode(Mode.CAB)
		XrPanelUi.FRONT:
			set_mode(Mode.FRONT)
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
	ui.set_train(_playback.lead_station() if bound else NAN, _playback.current_speed() if bound else 0.0)
	var refusal := mode_refusal(Mode.CAB)
	ui.set_cab_enabled(refusal.is_empty(), reason_text(refusal))
	ui.set_viewpoint(MODE_NAMES[mode])
	ui.set_table_scale(_table_mode.denominator(), mode == Mode.TABLE)
	ui.set_playback_enabled(bound)
	ui.set_help(mode, _input.pointing, tool())
	var tool := _measure if _measure != null and is_instance_valid(_measure) else null
	ui.set_measuring(_measuring, tool.text() if tool != null and (_measuring or tool.has_measurement()) else "")


# --- T-313: the user's choices, the hands, and the first minutes. ---

## The user's settings: the comfort, the hand that points, the posture and the size of the text. Null keeps the defaults.
func set_settings(settings: UserSettings) -> void:
	if _settings != null and _settings.changed.is_connected(apply_settings):
		_settings.changed.disconnect(apply_settings)
	_settings = settings
	if _settings != null:
		_settings.changed.connect(apply_settings)
	apply_settings()


## Takes every choice from the settings, whichever side changed them: the panel, the welcome or the desktop's Settings.
func apply_settings() -> void:
	if _settings != null:
		_comfort.apply_settings(_settings)
		_input.set_left_handed(_settings.xr_flag(&"left_handed"))
		_labels.always = _settings.xr_flag(&"labels")
		_labels.text_scale = _settings.xr_text_scale()
		_panel.set_text_scale(_settings.xr_text_scale())
		_tour.card().set_text_scale(_settings.xr_text_scale())
		_table_mode.set_choices(self, float(_settings.table_closest()), _settings.xr_flag(&"table_edge"))
		_panel.ui().set_closest_scale(_settings.table_closest())
		if _settings.xr_flag(&"seated") != _seated:
			_seated = not _seated
			if active:
				_measure_lift()
	_panel.ui().set_choices(choice_texts())


## What the buttons of the choices say now.
func choice_texts() -> Dictionary:
	var left_handed := _input.pointing == LEFT
	var sizes := {1.0: tr("Text: normal"), 1.2: tr("Text: large"), 1.4: tr("Text: very large")}
	return {
		XrPanelUi.TURN: tr("Turning: smooth") if _comfort.smooth_turn else tr("Turning: by %s°") % Fmt.count(_comfort.snap_deg),
		XrPanelUi.VIGNETTE: tr("Dark edges in motion: on") if _comfort.vignette_on else tr("Dark edges in motion: off"),
		XrPanelUi.HAND: tr("Pointing hand: left") if left_handed else tr("Pointing hand: right"),
		XrPanelUi.POSTURE: tr("Posture: sitting") if is_seated() else tr("Posture: standing"),
		XrPanelUi.TEXT_SIZE: sizes[text_scale()],
		XrPanelUi.LABELS: tr("Button labels: always") if _labels.always else tr("Button labels: at first"),
		XrPanelUi.DISTANCE: _distance_text(),
		XrPanelUi.CLOSEST: tr("Closest scale: %s") % XrPanelUi.scale_text(_table_mode.closest),
		XrPanelUi.EDGE: tr("Cut at the table's edge: on") if _table_mode.edge else tr("Cut at the table's edge: off"),
	}


## The mode whose drawing distance the panel's button changes (T-340): before a mode is chosen the walk's, which VR has then.
func distance_mode() -> StringName:
	match mode:
		Mode.CAB, Mode.FRONT:
			return DrawDistance.CAB
		Mode.TABLE:
			return DrawDistance.TABLE
	return DrawDistance.WALK


func _distance_text() -> String:
	var metres := _settings.draw_distance_m(distance_mode()) if _settings != null else int(DrawDistance.DEFAULTS[distance_mode()])
	return tr("Drawing distance: %s km") % Fmt.number(metres / 1000.0, -1)


## The next value of `choice`, one of [constant XrPanelUi.CHOICES]: what its button does.
func choose(choice: StringName) -> void:
	_on_choice(choice)


## A choice's button: the next value of it, kept in the settings. Without settings nothing changes.
func _on_choice(choice: StringName) -> void:
	if _settings == null:
		return
	match choice:
		XrPanelUi.TURN:
			var steps := UserSettings.XR_SNAP_CHOICES
			var at := steps.find(_settings.xr_snap_deg())
			if _settings.xr_smooth_turn():
				_settings.set_xr_smooth_turn(false)
				_settings.set_xr_snap_deg(steps[0])
			elif at == steps.size() - 1:
				_settings.set_xr_smooth_turn(true)
			else:
				_settings.set_xr_snap_deg(steps[at + 1])
		XrPanelUi.VIGNETTE:
			_settings.set_xr_vignette(not _settings.xr_vignette())
		XrPanelUi.HAND:
			_settings.set_xr_flag(&"left_handed", not _settings.xr_flag(&"left_handed"))
		XrPanelUi.POSTURE:
			_settings.set_xr_flag(&"seated", not _settings.xr_flag(&"seated"))
		XrPanelUi.TEXT_SIZE:
			var sizes := UserSettings.XR_TEXT_SCALES
			_settings.set_xr_text_scale(sizes[(sizes.find(_settings.xr_text_scale()) + 1) % sizes.size()])
		XrPanelUi.LABELS:
			_settings.set_xr_flag(&"labels", not _settings.xr_flag(&"labels"))
		XrPanelUi.DISTANCE:
			_settings.set_draw_distance_m(distance_mode(), DrawDistance.next_preset(_settings.draw_distance_m(distance_mode())))
		XrPanelUi.CLOSEST:
			var scales := UserSettings.TABLE_CLOSEST_CHOICES
			_settings.set_table_closest(scales[(scales.find(_settings.table_closest()) + 1) % scales.size()])
		XrPanelUi.EDGE:
			_settings.set_xr_flag(&"table_edge", not _settings.xr_flag(&"table_edge"))
	_settings.save()


func is_seated() -> bool:
	return _seated


func text_scale() -> float:
	return _settings.xr_text_scale() if _settings != null else 1.0


## Whether Show me how has been offered before: the welcome marks it only the first time.
func guide_offered() -> bool:
	return _settings != null and _settings.xr_flag(&"guide_offered")


func set_guide_offered() -> void:
	if _settings != null and not guide_offered():
		_settings.set_xr_flag(&"guide_offered", true)
		_settings.save()


## How far the tracking space's floor stands above the ground the user walks on (contract 6): 0 for a standing user, and for a seated one
## what raises the eyes to [constant STANDING_EYE_M]. Every placement on the ground adds it.
func lift() -> float:
	return _lift


## Takes the lift anew from the head as it is tracked now: on entering, on recentring, and when the posture changes. A head that is not
## tracked yet says nothing.
func _measure_lift() -> void:
	if not head_tracked():
		return
	var height := _camera.position.y
	_change_lift(clampf(STANDING_EYE_M - height, 0.0, MAX_LIFT_M) if _seated or height < LOST_HEAD_M else 0.0)


## Whether the headset's own pose is known now.
static func head_tracked() -> bool:
	var tracker := XRServer.get_tracker(&"head") as XRPositionalTracker
	if tracker == null:
		return false
	var pose := tracker.get_pose(&"default")
	return pose != null and pose.has_tracking_data


func _change_lift(value: float) -> void:
	var change := value - _lift
	_lift = value
	if not active or is_zero_approx(change):
		return
	match mode:
		Mode.TABLE:
			_table_mode.recentre(self)
		Mode.NONE, Mode.WALK:
			move_to(Origin.offset64(_anchor, Vector3.UP, change))
			_comfort.reset_motion()


## The head's yaw in the world, radians.
func head_yaw() -> float:
	var forward := -(basis * _camera.basis).z
	return atan2(-forward.x, -forward.z)


## How many turns the user has made.
func turn_count() -> int:
	return _turns


func hand_model(side: StringName) -> XrHandModel:
	return _models.get(side)


func runtime_models() -> XrRuntimeModels:
	return _runtime_models


func labels() -> XrButtonLabels:
	return _labels


func guide() -> XrGuide:
	return _guide


## Begins VR at the pose the rig was just placed at ([method XrSession.enter]): Recentre in no mode comes back here. With `welcome` the
## welcome stands in front of the user. Both wait for the first frame that knows where the head is, and with the headset still on the
## desk until it is worn. `kept` ([method keep_place]) goes on where the runtime ended VR.
func begin(interface: XRInterface, welcome: bool, kept := {}) -> void:
	_entry_anchor = _anchor.duplicate()
	_entry_yaw = _yaw
	_held_s = 0.0
	_hold_done = false
	_lift = 0.0
	_settle = true
	_was_off = false
	_resume = kept
	_welcome = welcome if kept.is_empty() else bool(kept["guide"])
	_show_measurement(true)
	_labels.restart()
	_runtime_models.start(interface, _settings == null or _settings.xr_flag(&"runtime_models"))
	if kept.is_empty():
		_panel.ui().show_page(XrPanelUi.GO)
	refresh_places()


## Whether the head's pose can be taken for the user's. A headset on the desk is tracked too, with its height, place and direction there:
## so with the headset off, the wait is for it to be worn and for the head to be calm.
func _ready_to_settle(delta: float) -> bool:
	if not worn:
		_was_off = true
		_worn_s = 0.0
		_calm_s = 0.0
	if not worn or not head_tracked():
		return false
	if not _was_off:
		return true
	var head := _camera.transform
	var turned := rad_to_deg(_seen.basis.get_rotation_quaternion().angle_to(head.basis.get_rotation_quaternion()))
	var calm := head.basis.y.y >= UPRIGHT and head.origin.distance_to(_seen.origin) <= CALM_M_S * delta and turned <= CALM_DEG_S * delta
	_seen = head
	_worn_s += delta
	_calm_s = _calm_s + delta if calm else 0.0
	return _calm_s >= SETTLE_S or _worn_s >= SETTLE_MOST_S


## The head is known now: the height is measured, the user stands where VR was entered, facing as the desktop did, and the welcome comes.
## Once per entry.
func _settle_in() -> void:
	_settle = false
	var untouched := _anchor == _entry_anchor  # before the lift, which moves the anchor
	_measure_lift()
	match mode:
		Mode.NONE:
			if untouched or _was_off:
				_return_to_entry()
		Mode.CAB, Mode.FRONT when _was_off:
			_cab.recentre(self)
		Mode.WALK when _was_off:
			_recentre_walk()
		Mode.TABLE when _was_off:
			_table_mode.recentre(self)
	_labels.restart()
	if not _resume.is_empty():
		_go_on(_resume)
		_resume = {}
	if _welcome:
		_guide.welcome(self)


## Where the user is now, for a VR that goes on after the runtime ended it ([method begin]): the mode, the ground under the head and the way
## it faces, the table's model, and whether the panel or the guide was open. A headset that was never worn keeps what it was given.
func keep_place() -> Dictionary:
	_show_measurement(false)
	if _settle:
		return _resume
	var head := head_position64()
	var kept := {
		"epoch": Session.project_epoch(), "mode": mode, "spot": PackedFloat64Array([head[0], _anchor[1] - _lift, head[2]]), "yaw": head_yaw(),
		"panel": _panel.visible, "guide": _guide.is_open(), "tour": _tour.keep(),
	}
	if mode == Mode.TABLE:
		kept["spot"] = _table_mode.focus()
		kept["denominator"] = _table_mode.denominator()
	elif is_riding():
		kept["spot"][1] = XrWalkMode.ground_below(self, head, head[1] - STANDING_EYE_M)
	return kept


## Back to `kept`: the user already stands on its spot, facing its way. A cab that has gone meanwhile leaves them there.
func _go_on(kept: Dictionary) -> void:
	var wanted: Mode = kept["mode"]
	if wanted != Mode.NONE and set_mode(wanted):
		if wanted == Mode.WALK:
			_walk.teleport_to(self, kept["spot"])
		elif wanted == Mode.TABLE:
			_table_mode.set_view(self, float(kept["denominator"]), head_yaw() - float(kept["yaw"]))
	if bool(kept["panel"]):
		_panel.to_wrist(true)
	_tour.resume(self, kept["tour"])


## Forgets what a leave would otherwise keep: the measurement and its tool.
func drop_place() -> void:
	_resume = {}
	_tour.end(self)
	set_measuring(false)
	clear_measurement()


func _show_measurement(on: bool) -> void:
	if _measure != null and is_instance_valid(_measure):
		_measure.visible = on


## The train stands: the headset is not on the user's head any more. Only the user starts it again.
func pause_train() -> void:
	if _playback != null and is_instance_valid(_playback) and _playback.is_playing():
		_playback.toggle()


## Ends VR: the runtime's models go, and the panel and the guide close.
func end() -> void:
	_settle = false
	_runtime_models.stop()
	_guide.close(self)
	_tour.hide(self)
	_panel.to_wrist()


## The places of the line: `source` gives them as [method XrPlaces.gather] does, and `line` the drawn line's frame table, which stands in
## where no run is bound. The places are read on entering VR and each time a run or a mode changes.
func set_places(source: Callable, line := Callable()) -> void:
	_places = source
	_line = line
	refresh_places()


## The map and the figures of the panel (T-328): what they show, and a point on the map takes the user there.
func set_navigation(navigation: Navigation) -> void:
	_map_jump.setup(navigation.model)
	_panel.ui().map_page().set_navigation(navigation)
	_panel.ui().map_page().place_chosen.connect(func(at: Vector2, reach_m: float) -> void: _map_jump.go_to(self, at, reach_m))


func map_jump() -> XrMapJump:
	return _map_jump


## The user's place for the map: the head, and at the table the model's middle with the head seen from the model.
func nav_place() -> NavPlace:
	var place := NavPlace.new()
	place.eye = head_position64()
	place.about = _table_mode.focus() if mode == Mode.TABLE else place.eye
	place.yaw = head_yaw()
	place.rides = mode in RIDES and _playback != null and is_instance_valid(_playback) and _playback.is_bound()
	return place


func refresh_places() -> void:
	if _places.is_valid():
		var places: Array[Dictionary] = _places.call()
		var line := table()
		_panel.ui().set_places(places)
		if line == null or line.row_count() < 2:
			_panel.ui().set_line(0.0, 0.0, PackedVector2Array(), [])
		else:
			_panel.ui().set_line(line.station_start(), line.station_end(), TimelineScrub.curve_points(line.stations(), line.curvature_column(),
					line.station_start(), line.station_end()), places)


## A short vibration of the controller `side`: `strength` is one of the BUZZ constants.
func buzz(side: StringName, strength: Array) -> void:
	var one := hand(side)
	if active and one != null and one.is_inside_tree():
		one.trigger_haptic_pulse(HAPTIC, 0.0, float(strength[0]), float(strength[1]), 0.0)


func _on_place() -> void:
	if _panel.is_placed():
		_panel.to_wrist(true)
	else:
		_panel.place_in_room(_camera.transform)


## A way of the welcome: the mode begins, and the panel goes to the wrist.
func _on_welcome_way(viewpoint: StringName) -> void:
	_guide.close(self)
	if viewpoint != &"":
		_on_viewpoint(viewpoint)

class_name XrWristPanel
extends XrPointedSurface
## The panel (T-238, contract 1; T-313, contract 4; ADR 0026 §4, ADR 0011 decision 3): a [SubViewport] of 1024 × 768 px showing
## [XrPanelUi], drawn on a quad of [constant QUAD_M] at the wrist and larger in the room.
##
## It is a child of the rig, so it lives in the tracking space. **On the wrist**, each frame ([method update]) it is posed above the grip of
## the hand that holds it (the left; the right for a left-handed user) and turned to the head. It shows while that palm faces the head, or
## while the menu button has opened it ([method toggle]). **In the room** ([method place_in_room]) it stands where it was put, until
## [method to_wrist]; its size follows its distance, so it reads the same.
## How the ray drives it is [XrPointedSurface]'s.

const QUAD_M := XrPanelStyle.PANEL_M
const PALM_FACING := 0.6
## The panel's centre above the grip, in the tracking space's up.
const LIFT_M := 0.17
## How far in front of the eyes the panel stands in the room: the welcome, and where the user puts it.
const WELCOME_M := 1.5
const ROOM_M := 1.0

var _ui := XrPanelUi.new()
var _pinned := false
var _placed := false
## Closed by the button while the palm still faced the head: it stays closed until the palm has turned away.
var _dismissed := false
## The user's text size ([method UserSettings.xr_text_scale]): the panel is that much larger.
var _text_scale := 1.0
var _room_distance := ROOM_M


func _init() -> void:
	name = "WristPanel"
	_build_surface("PanelViewport", _ui, XrPanelUi.SIZE_PX, QUAD_M, 6)


func ui() -> XrPanelUi:
	return _ui


## Poses the panel from `input`'s holding grip and the head's pose `head` (both in the tracking space), and shows it while the palm faces the
## head or it is open. A panel in the room stays where it is.
func update(input: XrInput, head: Transform3D) -> void:
	var shown := true
	if not _placed:
		var grip := input.pose(input.holding, &"grip")
		var facing := XrInput.tracked(input.holding) and palm_faces(grip, head, input.holding)
		_dismissed = _dismissed and facing
		if XrInput.has_pose(input.holding):
			pose_at(grip, head)
		else:
			# No controller to hold it: an open panel stands in front of the user instead of on the floor.
			_pose_in_front(head, ROOM_M, 0.0, 0.0)
		shown = _pinned or facing and not _dismissed
	if not shown and _pressed:
		_release()
	visible = shown
	_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS if shown else SubViewport.UPDATE_DISABLED


## Opens the panel at the wrist, or closes it wherever it is, also while only the palm shows it.
func toggle() -> void:
	if _placed or _pinned or visible:
		_placed = false
		_pinned = false
		_dismissed = true
	else:
		_pinned = true
		_dismissed = false
	_ui.set_placed(false)


## Stands the panel in the room, `distance_m` in front of the head at eye height, turned `aside_deg` to the right.
func place_in_room(head: Transform3D, distance_m: float = ROOM_M, aside_deg: float = 0.0) -> void:
	_placed = true
	_pinned = false
	_pose_in_front(head, distance_m, aside_deg, 0.0 if distance_m == WELCOME_M else -0.1)
	_ui.set_placed(true)


## Lets a panel in the room go back to the wrist. `open` keeps it shown there.
func to_wrist(open: bool = false) -> void:
	_placed = false
	_pinned = open
	_dismissed = not open
	_ui.set_placed(false)


func is_placed() -> bool:
	return _placed


func set_text_scale(factor: float) -> void:
	_text_scale = factor
	if _placed:
		transform.basis = transform.basis.orthonormalized().scaled(Vector3.ONE * _scale_at(_room_distance))


func _scale_at(distance_m: float) -> float:
	return distance_m / XrPanelStyle.READ_M * _text_scale


func _pose_in_front(head: Transform3D, distance_m: float, aside_deg: float, raise_m: float) -> void:
	var forward := -head.basis.z
	forward.y = 0.0
	forward = forward.normalized() if forward.length_squared() > 1e-6 else Vector3.FORWARD
	forward = forward.rotated(Vector3.UP, -deg_to_rad(aside_deg))
	_room_distance = distance_m
	transform = Transform3D(Basis.looking_at(forward, Vector3.UP).scaled(Vector3.ONE * _scale_at(distance_m)),
			head.origin + forward * distance_m + Vector3.UP * raise_m)


## Puts the panel's centre [constant LIFT_M] above the grip, its face (+Z) turned to the head, and its edges level.
func pose_at(grip: Transform3D, head: Transform3D) -> void:
	var centre := grip.origin + Vector3.UP * LIFT_M * _text_scale
	var away := centre - head.origin
	if away.length_squared() < 1e-8 or absf(away.normalized().dot(Vector3.UP)) > 0.999:
		transform = Transform3D(Basis().scaled(Vector3.ONE * _text_scale), centre)
		return
	transform = Transform3D(Basis.looking_at(away, Vector3.UP).scaled(Vector3.ONE * _text_scale), centre)


## Whether the palm of the hand `side` faces the head: the grip's +X leaves the left palm, and its -X the right one (OpenXR).
static func palm_faces(grip: Transform3D, head: Transform3D, side: StringName = XrInput.LEFT) -> bool:
	var to_head := head.origin - grip.origin
	if to_head.length_squared() < 1e-8:
		return false
	var out_of_palm := grip.basis.x if side == XrInput.LEFT else -grip.basis.x
	return out_of_palm.normalized().dot(to_head.normalized()) > PALM_FACING


func is_pinned() -> bool:
	return _pinned

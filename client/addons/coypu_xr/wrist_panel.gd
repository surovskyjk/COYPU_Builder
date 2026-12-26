class_name XrWristPanel
extends Node3D
## The panel (T-238, contract 1; T-313, contract 4; ADR 0026 §4, ADR 0011 decision 3): a [SubViewport] of 1024 × 768 px showing
## [XrPanelUi], drawn on a quad of [constant QUAD_M] at the wrist and larger in the room.
##
## It is a child of the rig, so it lives in the tracking space. **On the wrist**, each frame ([method update]) it is posed above the grip of
## the hand that holds it (the left; the right for a left-handed user) and turned to the head. It shows while that palm faces the head, or
## while the menu button has opened it ([method toggle]). **In the room** ([method place_in_room]) it stands where it was put, until
## [method to_wrist]; its size follows its distance, so it reads the same.
##
## The pointing hand's ray meets the quad's plane analytically ([method hit_pixel]); a hit becomes an [InputEventMouseMotion], and the
## trigger an [InputEventMouseButton] with the left button, pushed into the [SubViewport] ([method point]). A ray outside the quad
## sends nothing, but one that has just left it takes the hover away.

const QUAD_M := XrPanelStyle.PANEL_M
const PALM_FACING := 0.6
## The panel's centre above the grip, in the tracking space's up.
const LIFT_M := 0.17
## How far in front of the eyes the panel stands in the room: the welcome, and where the user puts it.
const WELCOME_M := 1.5
const ROOM_M := 1.0
## A controller reaches this far around its grip.
const BEFORE_MARGIN_M := 0.12

var _viewport := SubViewport.new()
var _ui := XrPanelUi.new()
var _quad := MeshInstance3D.new()
var _pinned := false
var _placed := false
## Closed by the button while the palm still faced the head: it stays closed until the palm has turned away.
var _dismissed := false
## The user's text size ([method UserSettings.xr_text_scale]): the panel is that much larger.
var _text_scale := 1.0
var _room_distance := ROOM_M
var _pressed := false
var _over := false  # the ray was on the panel in the last frame
var _last_pixel := Vector2(-1.0, -1.0)
var _events := 0
## Test seam: replaces the push into the viewport, given each event.
var _push_seam := Callable()


func _init() -> void:
	name = "WristPanel"
	_viewport.name = "PanelViewport"
	_viewport.size = XrPanelUi.SIZE_PX
	_viewport.transparent_bg = true
	_viewport.disable_3d = true
	_viewport.render_target_update_mode = SubViewport.UPDATE_WHEN_VISIBLE
	_viewport.add_child(_ui)
	add_child(_viewport)
	_quad.name = "Quad"
	var mesh := QuadMesh.new()
	mesh.size = QUAD_M
	_quad.mesh = mesh
	_quad.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	material.albedo_texture = _viewport.get_texture()
	material.no_depth_test = true  # the ray meets it behind a wall or in a hill too, so it is seen there
	material.render_priority = 6
	_quad.material_override = material
	add_child(_quad)
	visible = false


func ui() -> XrPanelUi:
	return _ui


func viewport() -> SubViewport:
	return _viewport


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


## Where the ray from `from` along `direction` (the tracking space) meets the quad, in the viewport's pixels, or null when it misses
## the quad, runs along its plane or meets it behind its start.
func hit_pixel(from: Vector3, direction: Vector3) -> Variant:
	var inverse := transform.affine_inverse()
	var local_from := inverse * from
	var local_direction := inverse.basis * direction
	if absf(local_direction.z) < 1e-9:
		return null
	var t := -local_from.z / local_direction.z
	if t <= 0.0:
		return null
	var at := local_from + local_direction * t
	if absf(at.x) > QUAD_M.x * 0.5 or absf(at.y) > QUAD_M.y * 0.5:
		return null
	return Vector2((at.x / QUAD_M.x + 0.5) * XrPanelUi.SIZE_PX.x, (0.5 - at.y / QUAD_M.y) * XrPanelUi.SIZE_PX.y)


## Whether the shown panel lies behind the point `at` for an eye at `eye` (the tracking space), or is about to: the point is nearer, and
## within [constant BEFORE_MARGIN_M] of the panel in the eye's view.
func is_behind(eye: Vector3, at: Vector3) -> bool:
	if not visible:
		return false
	var inverse := transform.affine_inverse()
	var from := inverse * eye
	var to := inverse * at
	if from.z <= 1e-6 or to.z <= 0.0 or to.z >= from.z:
		return false
	var met := from + (to - from) * (from.z / (from.z - to.z))
	var margin := BEFORE_MARGIN_M * from.z / (from.z - to.z)
	return absf(met.x) <= QUAD_M.x * 0.5 + margin and absf(met.y) <= QUAD_M.y * 0.5 + margin


## The distance along the ray to the quad, in metres, or INF when it misses.
func hit_distance(from: Vector3, direction: Vector3) -> float:
	var pixel: Variant = hit_pixel(from, direction)
	if pixel == null:
		return INF
	return (point_of(pixel as Vector2) - from).length()


## The tracking-space point of the viewport pixel `pixel` on the quad.
func point_of(pixel: Vector2) -> Vector3:
	var local := Vector3((pixel.x / XrPanelUi.SIZE_PX.x - 0.5) * QUAD_M.x, (0.5 - pixel.y / XrPanelUi.SIZE_PX.y) * QUAD_M.y, 0.0)
	return transform * local


## Points the ray at the panel with the trigger `trigger` held: a hit moves the mouse in the viewport, and the trigger's edges press and
## release its left button there. Returns whether the ray hit the shown panel; a miss sends nothing (a press held from the panel is
## released where it was).
func point(from: Vector3, direction: Vector3, trigger: bool) -> bool:
	var pixel: Variant = hit_pixel(from, direction) if visible else null
	if pixel == null:
		if _pressed and not trigger:
			_release()
		if _over:
			_over = false
			# Off every control: the last one loses its hover. It is not an event of the user's, so it is not counted.
			var away := InputEventMouseMotion.new()
			away.position = Vector2(-10.0, -10.0)
			away.global_position = away.position
			_viewport.push_input(away)
		return false
	_over = true
	var at := pixel as Vector2
	if at != _last_pixel:
		var motion := InputEventMouseMotion.new()
		motion.position = at
		motion.global_position = at
		motion.relative = at - _last_pixel if _last_pixel.x >= 0.0 else Vector2.ZERO
		motion.button_mask = MOUSE_BUTTON_MASK_LEFT if _pressed else 0
		_push(motion)
		_last_pixel = at
	if trigger and not _pressed:
		_pressed = true
		_push(_button_event(at, true))
	elif not trigger and _pressed:
		_release()
	return true


## How many events the panel has pushed into its viewport.
func event_count() -> int:
	return _events


## Test seam: `seam` receives each event instead of the viewport. An empty Callable restores the viewport.
func set_push_seam(seam: Callable) -> void:
	_push_seam = seam


func _release() -> void:
	_pressed = false
	_push(_button_event(_last_pixel, false))


static func _button_event(at: Vector2, pressed: bool) -> InputEventMouseButton:
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.pressed = pressed
	event.position = at
	event.global_position = at
	event.button_mask = MOUSE_BUTTON_MASK_LEFT if pressed else 0
	return event


func _push(event: InputEvent) -> void:
	_events += 1
	if _push_seam.is_valid():
		_push_seam.call(event)
	else:
		_viewport.push_input(event, true)

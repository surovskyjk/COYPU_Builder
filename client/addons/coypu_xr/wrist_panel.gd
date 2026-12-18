class_name XrWristPanel
extends Node3D
## The wrist panel (T-238, contract 1; ADR 0026 §4, ADR 0011 decision 3): a [SubViewport] of 1024 × 768 px showing [XrPanelUi], drawn
## on a quad of 0.24 × 0.18 m held above the left wrist and turned to face the head.
##
## It is a child of the rig, so it lives in the tracking space: each frame ([method update]) it is posed from the left hand's `grip` pose
## and the head. It shows while the left palm faces the head (the palm's normal, the grip's +X for the left hand as OpenXR defines it,
## has a dot product above [constant PALM_FACING] with the direction to the head), or while the left menu button has pinned it.
##
## The right hand's ray meets the quad's plane analytically ([method hit_pixel]); a hit becomes an [InputEventMouseMotion], and the
## trigger an [InputEventMouseButton] with the left button, pushed into the [SubViewport] ([method point]). A ray outside the quad
## sends nothing.

const QUAD_M := Vector2(0.24, 0.18)
const PALM_FACING := 0.5
## The panel's centre above the grip, in the tracking space's up.
const LIFT_M := 0.12

var _viewport := SubViewport.new()
var _ui := XrPanelUi.new()
var _quad := MeshInstance3D.new()
var _pinned := false
var _pressed := false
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
	material.render_priority = 6
	_quad.material_override = material
	add_child(_quad)
	visible = false


func ui() -> XrPanelUi:
	return _ui


func viewport() -> SubViewport:
	return _viewport


## Poses the panel from `input`'s left grip and the head's pose `head` (both in the tracking space), and shows it while the palm faces
## the head or it is pinned. The left menu button pins and unpins it.
func update(input: XrInput, head: Transform3D) -> void:
	if input.just_pressed(XrInput.LEFT, &"menu_button"):
		_pinned = not _pinned
	var grip := input.pose(XrInput.LEFT, &"grip")
	pose_at(grip, head)
	var shown := _pinned or palm_faces(grip, head)
	if not shown and _pressed:
		_release()
	visible = shown
	_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS if shown else SubViewport.UPDATE_DISABLED


## Puts the panel's centre [constant LIFT_M] above the grip, its face (+Z) turned to the head, and its edges level.
func pose_at(grip: Transform3D, head: Transform3D) -> void:
	var centre := grip.origin + Vector3.UP * LIFT_M
	var away := centre - head.origin
	if away.length_squared() < 1e-8 or absf(away.normalized().dot(Vector3.UP)) > 0.999:
		transform = Transform3D(Basis(), centre)
		return
	transform = Transform3D(Basis.looking_at(away, Vector3.UP), centre)


## Whether the left palm (the grip's +X) faces the head.
static func palm_faces(grip: Transform3D, head: Transform3D) -> bool:
	var to_head := head.origin - grip.origin
	if to_head.length_squared() < 1e-8:
		return false
	return grip.basis.x.normalized().dot(to_head.normalized()) > PALM_FACING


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
		return false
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

class_name XrPointedSurface
extends Node3D
## A flat screen in the tracking space that a hand's ray drives (T-238; T-325): a [SubViewport] with controls, drawn on a quad. The panel
## ([XrWristPanel]) and the tour's card ([XrTourCard]) are two of them.
##
## The pointing hand's ray meets the quad's plane analytically ([method hit_pixel]); a hit becomes an [InputEventMouseMotion], and the
## trigger an [InputEventMouseButton] with the left button, pushed into the [SubViewport] ([method point]). A ray outside the quad
## sends nothing, but one that has just left it takes the hover away.

## A controller reaches this far around its grip.
const BEFORE_MARGIN_M := 0.12

var _viewport := SubViewport.new()
var _quad := MeshInstance3D.new()
var _material := StandardMaterial3D.new()
var _px := Vector2.ONE  # the viewport's size
var _quad_m := Vector2.ONE  # the quad's size, before the node's scale
var _pressed := false
var _over := false  # the ray was on the surface in the last frame
var _last_pixel := Vector2(-1.0, -1.0)
var _events := 0
## Test seam: replaces the push into the viewport, given each event.
var _push_seam := Callable()


## Builds the screen: `ui` in a viewport of `size_px`, on a quad of `quad_m` metres, drawn over everything with `priority`.
func _build_surface(viewport_name: String, ui: Control, size_px: Vector2i, quad_m: Vector2, priority: int) -> void:
	_px = Vector2(size_px)
	_quad_m = quad_m
	_viewport.name = viewport_name
	_viewport.size = size_px
	_viewport.transparent_bg = true
	_viewport.disable_3d = true
	_viewport.render_target_update_mode = SubViewport.UPDATE_WHEN_VISIBLE
	_viewport.add_child(ui)
	add_child(_viewport)
	_quad.name = "Quad"
	var mesh := QuadMesh.new()
	mesh.size = quad_m
	_quad.mesh = mesh
	_quad.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_material.albedo_texture = _viewport.get_texture()
	_material.no_depth_test = true  # the ray meets it behind a wall or in a hill too, so it is seen there
	_material.render_priority = priority
	_quad.material_override = _material
	add_child(_quad)
	visible = false


func viewport() -> SubViewport:
	return _viewport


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
	if absf(at.x) > _quad_m.x * 0.5 or absf(at.y) > _quad_m.y * 0.5:
		return null
	return Vector2((at.x / _quad_m.x + 0.5) * _px.x, (0.5 - at.y / _quad_m.y) * _px.y)


## Whether the shown surface lies behind the point `at` for an eye at `eye` (the tracking space), or is about to: the point is nearer, and
## within [constant BEFORE_MARGIN_M] of the surface in the eye's view.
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
	return absf(met.x) <= _quad_m.x * 0.5 + margin and absf(met.y) <= _quad_m.y * 0.5 + margin


## The distance along the ray to the quad, in metres, or INF when it misses.
func hit_distance(from: Vector3, direction: Vector3) -> float:
	var pixel: Variant = hit_pixel(from, direction)
	if pixel == null:
		return INF
	return (point_of(pixel as Vector2) - from).length()


## The tracking-space point of the viewport pixel `pixel` on the quad.
func point_of(pixel: Vector2) -> Vector3:
	var local := Vector3((pixel.x / _px.x - 0.5) * _quad_m.x, (0.5 - pixel.y / _px.y) * _quad_m.y, 0.0)
	return transform * local


## Points the ray at the surface with the trigger `trigger` held: a hit moves the mouse in the viewport, and the trigger's edges press and
## release its left button there. Returns whether the ray hit the shown surface; a miss sends nothing (a press held from the surface is
## released where it was).
func point(from: Vector3, direction: Vector3, trigger: bool) -> bool:
	var pixel: Variant = hit_pixel(from, direction) if visible else null
	if pixel == null:
		miss(trigger)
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


## The ray is not on the surface in this frame, with the trigger `trigger` held.
func miss(trigger: bool) -> void:
	if _pressed and not trigger:
		_release()
	if _over:
		_over = false
		# Off every control: the last one loses its hover. It is not an event of the user's, so it is not counted.
		var away := InputEventMouseMotion.new()
		away.position = Vector2(-10.0, -10.0)
		away.global_position = away.position
		_viewport.push_input(away)


## How many events the surface has pushed into its viewport.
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

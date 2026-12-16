class_name PiHandles
extends Node3D
## The PI handles in the 3D view (T-174, ADR 0013 §6, contract item 2): a marker at each PI, the tangent polygon between the
## PIs as a thin dashed line, and tick marks at TS, SC, CS and ST. A marker keeps its size on the screen. The handles draw over
## the terrain and the context: no depth test, in their own render layer. Picking uses a screen radius of 10 px.
##
## The handles only read the backend's values (positions in Godot axes, stations) and the frame table's positions. A press on
## a handle, or a Ctrl press on a tangent, is consumed here, so the camera does not orbit; any other press reaches the camera.
##
## The handles of a derived parallel track are locked (T-178, [method set_locked]): drawn in their own colour, a press on one starts no
## drag and inserts no PI, and the reason, which the editor shows as the handle's tooltip, says how to edit it.

## A press on a PI handle, with the Shift and Ctrl state of the press.
signal pressed(index: int, screen: Vector2, ctrl: bool, shift: bool)
## A Ctrl press on a tangent segment (the segment from PI `segment` to PI `segment + 1`).
signal segment_pressed(segment: int, screen: Vector2)
## The pointer moved while a press on a handle is held.
signal dragged(screen: Vector2)
## The button of a press on a handle was released.
signal released(screen: Vector2)
## The handle under the pointer changed; -1 when none is.
signal hovered(index: int, screen: Vector2)
## A press on a locked handle (T-178): it starts no drag. The press is consumed, so the camera does not orbit either.
signal locked_pressed(index: int, screen: Vector2)

const PICK_RADIUS_PX := 10.0
const INNER_MARKER_PX := 9.0
const END_MARKER_PX := 11.0
const TICK_MARKER_PX := 5.0
const DASHES_PER_SEGMENT := 40
const DASH_FILL := 0.5
const RENDER_LAYER := 1 << 19
const RENDER_PRIORITY := 10
const INNER_COLOUR := Color(1.0, 0.84, 0.2)
const END_COLOUR := Color(0.45, 0.95, 0.55)
const HOVER_COLOUR := Color(1.0, 1.0, 1.0)
const SELECTED_COLOUR := Color(1.0, 0.5, 0.15)
const TANGENT_COLOUR := Color(0.82, 0.82, 0.82, 0.75)
const TICK_COLOUR := Color(0.95, 0.4, 0.9)
const LOCKED_COLOUR := Color(0.55, 0.68, 0.85)

var _camera_source := Callable()
var _markers: Array[MeshInstance3D] = []
var _marker_px: Array[float] = []
var _ticks: Array[MeshInstance3D] = []
var _tangents := MeshInstance3D.new()
var _tangent_mesh := ImmediateMesh.new()
var _tangent_material := StandardMaterial3D.new()
var _inner_mesh := SphereMesh.new()
var _end_mesh := BoxMesh.new()
var _tick_mesh := SphereMesh.new()
## Each PI's float64 anchor, base-relative (T-233, Part B): every marker is placed through [Origin] from it.
var _anchors := []
var _segment_count := 0
var _hover := -1
var _selected := -1
var _pressing := false
var _pressed_index := -1
var _tangent_vertices := 0
var _lock_reason := ""


## An editing overlay (T-234): drawn on the overlay layer, which the presentation look takes away from the cameras when the overlays are off.
func _enter_tree() -> void:
	ViewLook.tag_overlay(self)


func _ready() -> void:
	_inner_mesh.radius = 0.5
	_inner_mesh.height = 1.0
	_inner_mesh.radial_segments = 12
	_inner_mesh.rings = 6
	_tick_mesh.radius = 0.5
	_tick_mesh.height = 1.0
	_tick_mesh.radial_segments = 8
	_tick_mesh.rings = 4
	_end_mesh.size = Vector3.ONE
	_tangent_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_tangent_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_tangent_material.vertex_color_use_as_albedo = true
	_tangent_material.no_depth_test = true
	_tangent_material.render_priority = RENDER_PRIORITY
	_tangents.mesh = _tangent_mesh
	_tangents.material_override = _tangent_material
	_tangents.layers = RENDER_LAYER
	_tangents.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_tangents)


## The camera the handles are drawn for and picked with: a Callable that returns the active [Camera3D].
func set_camera_source(source: Callable) -> void:
	_camera_source = source


func camera() -> Camera3D:
	if not _camera_source.is_valid():
		return null
	var found: Variant = _camera_source.call()
	if not (found is Camera3D) or not is_instance_valid(found):
		return null
	return found as Camera3D


## Rebuilds the markers, the tangents and the ticks from a design's PI positions (base-relative Godot axes) and its curve stations. `table`
## gives the tick positions; without it no ticks are drawn. Each marker is placed through [Origin] (T-233, Part B).
func rebuild(session: DesignSession, table: AlignmentTable) -> void:
	_clear_markers()
	_anchors = []
	var count := session.pi_count()
	for index in count:
		var marker := MeshInstance3D.new()
		var end := index == 0 or index == count - 1
		marker.mesh = _end_mesh if end else _inner_mesh
		marker.name = "PI%d" % index
		marker.layers = RENDER_LAYER
		marker.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		marker.material_override = _marker_material(END_COLOUR if end else INNER_COLOUR)
		var anchor := session.world_position64(index)
		_anchors.append(anchor)
		add_child(marker)
		Origin.place(marker, anchor)
		_markers.append(marker)
		_marker_px.append(END_MARKER_PX if end else INNER_MARKER_PX)
		if table != null:
			_add_ticks(session.pi_detail(index), table)
	_segment_count = maxi(count - 1, 0)
	_hover = -1
	_selected = -1
	_rebuild_tangents()
	_update_marker_colours()


func marker_count() -> int:
	return _markers.size()


func tick_count() -> int:
	return _ticks.size()


func tangent_vertex_count() -> int:
	return _tangent_vertices


func set_hover(index: int) -> void:
	_hover = index
	_update_marker_colours()


func set_selected(index: int) -> void:
	_selected = index
	_update_marker_colours()


## Locks the handles with `reason`, the sentence their tooltip shows, or unlocks them with "" (T-178: a derived track's PIs follow its
## reference). A locked handle is drawn in [constant LOCKED_COLOUR] and a press on it starts no drag.
func set_locked(reason: String) -> void:
	_lock_reason = reason
	if is_locked():
		_pressing = false
		_pressed_index = -1
	_update_marker_colours()


func is_locked() -> bool:
	return not _lock_reason.is_empty()


## The sentence a locked handle's tooltip shows; "" when the handles are not locked.
func lock_reason() -> String:
	return _lock_reason


## The PI whose handle is within [constant PICK_RADIUS_PX] of `screen`, the nearest one; -1 when none is. A handle behind the
## camera is never picked: its projection is a mirror image, a point the view does not show.
func pick(screen: Vector2) -> int:
	var cam := camera()
	if cam == null:
		return -1
	var best := -1
	var best_distance := PICK_RADIUS_PX
	for index in _markers.size():
		if cam.is_position_behind(_markers[index].global_position):
			continue
		var distance := cam.unproject_position(_markers[index].global_position).distance_to(screen)
		if distance <= best_distance:
			best = index
			best_distance = distance
	return best


## The tangent segment whose screen line passes within the pick radius of `screen`; -1 when none does. A segment with an end
## behind the camera is not picked.
func pick_segment(screen: Vector2) -> int:
	var cam := camera()
	if cam == null:
		return -1
	var best := -1
	var best_distance := PICK_RADIUS_PX
	for segment in _segment_count:
		if cam.is_position_behind(_markers[segment].global_position) or cam.is_position_behind(_markers[segment + 1].global_position):
			continue
		var a := cam.unproject_position(_markers[segment].global_position)
		var b := cam.unproject_position(_markers[segment + 1].global_position)
		var distance := distance_to_segment(screen, a, b)
		if distance <= best_distance:
			best = segment
			best_distance = distance
	return best


## Moves the marker of PI `index` to `base` (base-relative, float64) while its drag is live: the pointer's hit point, not a backend value.
func move_marker(index: int, base: PackedFloat64Array) -> void:
	if index >= 0 and index < _markers.size():
		Origin.place(_markers[index], base)


## Puts the marker of PI `index` back where the design has it (a drag cancelled by Esc).
func reset_marker(index: int) -> void:
	if index >= 0 and index < _markers.size() and index < _anchors.size():
		Origin.place(_markers[index], _anchors[index])


## The screen position of a PI's handle, or the zero vector for an unknown index. See [method in_view] for whether the view shows it.
func screen_position(index: int) -> Vector2:
	var cam := camera()
	if cam == null or index < 0 or index >= _markers.size():
		return Vector2.ZERO
	return cam.unproject_position(_markers[index].global_position)


## Whether the view shows the handle of PI `index`: it is in front of the active camera and its projection lies in the viewport.
func in_view(index: int) -> bool:
	var cam := camera()
	if cam == null or index < 0 or index >= _markers.size():
		return false
	var at := _markers[index].global_position
	if cam.is_position_behind(at):
		return false
	return cam.get_viewport().get_visible_rect().has_point(cam.unproject_position(at))


## The point where the pointer ray through `screen` meets the horizontal plane at `height` (Godot Y), or null when the ray
## meets it behind the camera, beyond the camera's far plane, or not at all (a ray parallel to it).
func plane_point(screen: Vector2, height: float) -> Variant:
	var hit: Variant = plane_point_64(screen, height)
	if hit == null:
		return null
	var at := hit as PackedFloat64Array
	return Vector3(at[0], at[1], at[2])


## [method plane_point] in 64-bit floats (T-176): the hit (x, y, z) in Godot axes as a [PackedFloat64Array], with the same
## refusals. The ray's parameter and the sum are taken in 64-bit scalars, so the Draw design tool's points are not narrowed.
func plane_point_64(screen: Vector2, height: float) -> Variant:
	var cam := camera()
	if cam == null:
		return null
	var origin := cam.project_ray_origin(screen)
	var direction := cam.project_ray_normal(screen)
	if absf(direction.y) < SAME_AXIS_EPSILON:
		return null
	var t: float = (height - float(origin.y)) / float(direction.y)
	if t <= 0.0 or t > cam.far:
		return null
	return PackedFloat64Array([float(origin.x) + float(direction.x) * t, height, float(origin.z) + float(direction.z) * t])


## The fraction along segment `segment` (0 at its start PI, 1 at its end) that the ray through `screen` passes closest to.
func segment_fraction(segment: int, screen: Vector2) -> float:
	var cam := camera()
	if cam == null or segment < 0 or segment + 1 >= _markers.size():
		return 0.0
	var a := _markers[segment].global_position
	var b := _markers[segment + 1].global_position
	return closest_fraction(a, b, cam.project_ray_origin(screen), cam.project_ray_normal(screen))


## The fraction along the segment a..b that the line through `origin` with `direction` passes closest to, clamped to [0, 1].
static func closest_fraction(a: Vector3, b: Vector3, origin: Vector3, direction: Vector3) -> float:
	var u := b - a
	var w := a - origin
	var uu := u.dot(u)
	var ud := u.dot(direction)
	var dd := direction.dot(direction)
	var uw := u.dot(w)
	var dw := direction.dot(w)
	var denominator := uu * dd - ud * ud
	if uu <= SAME_AXIS_EPSILON or denominator <= SAME_AXIS_EPSILON:
		return 0.0
	return clampf((ud * dw - dd * uw) / denominator, 0.0, 1.0)


## The distance from point `p` to the screen segment a..b.
static func distance_to_segment(p: Vector2, a: Vector2, b: Vector2) -> float:
	var ab := b - a
	var length_sq := ab.length_squared()
	if length_sq <= SAME_AXIS_EPSILON:
		return p.distance_to(a)
	var t := clampf((p - a).dot(ab) / length_sq, 0.0, 1.0)
	return p.distance_to(a + ab * t)


## The world size, in metres, of one pixel at `at`: the view's scale for a marker of a fixed size on the screen.
func metres_per_pixel(cam: Camera3D, at: Vector3) -> float:
	var a := cam.unproject_position(at)
	var b := cam.unproject_position(at + cam.global_transform.basis.x)
	var pixels := a.distance_to(b)
	return 1.0 / pixels if pixels > SAME_AXIS_EPSILON else 0.0


func _process(_delta: float) -> void:
	var cam := camera()
	if cam == null:
		return
	for index in _markers.size():
		var marker := _markers[index]
		var size := _marker_px[index] * metres_per_pixel(cam, marker.global_position)
		marker.scale = Vector3.ONE * size
	for tick in _ticks:
		tick.scale = Vector3.ONE * (TICK_MARKER_PX * metres_per_pixel(cam, tick.global_position))


func _input(event: InputEvent) -> void:
	if not visible or _markers.is_empty():
		return
	if event is InputEventMouseButton:
		_input_button(event as InputEventMouseButton)
	elif event is InputEventMouseMotion:
		_input_motion(event as InputEventMouseMotion)


func _input_button(button: InputEventMouseButton) -> void:
	if button.button_index != MOUSE_BUTTON_LEFT:
		return
	if not button.pressed:
		if _pressing:
			_pressing = false
			released.emit(button.position)
			get_viewport().set_input_as_handled()
		return
	var index := pick(button.position)
	if index >= 0 and is_locked():
		locked_pressed.emit(index, button.position)
		get_viewport().set_input_as_handled()
		return
	if index >= 0:
		_pressing = true
		_pressed_index = index
		pressed.emit(index, button.position, button.ctrl_pressed, button.shift_pressed)
		get_viewport().set_input_as_handled()
		return
	if button.ctrl_pressed and not is_locked():
		var segment := pick_segment(button.position)
		if segment >= 0:
			segment_pressed.emit(segment, button.position)
			get_viewport().set_input_as_handled()


func _input_motion(motion: InputEventMouseMotion) -> void:
	if _pressing:
		dragged.emit(motion.position)
		get_viewport().set_input_as_handled()
		return
	var index := pick(motion.position)
	if index != _hover:
		hovered.emit(index, motion.position)


## Ends a press the controller took over (a drag cancelled by Esc): the release that follows is then not the handles'.
func end_press() -> void:
	_pressing = false
	_pressed_index = -1


func pressed_index() -> int:
	return _pressed_index


func _add_ticks(detail: Dictionary, table: AlignmentTable) -> void:
	if detail.is_empty():
		return
	var ts := float(detail.get("ts_m", 0.0))
	var st := float(detail.get("st_m", 0.0))
	if st <= ts:
		return
	for key in ["ts_m", "sc_m", "cs_m", "st_m"]:
		var station := float(detail.get(key, 0.0))
		var tick := MeshInstance3D.new()
		tick.mesh = _tick_mesh
		tick.name = String(key)
		tick.layers = RENDER_LAYER
		tick.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		tick.material_override = _marker_material(TICK_COLOUR)
		add_child(tick)
		Origin.place(tick, table.position64_at(station))
		_ticks.append(tick)


## The tangent lines, tile-local (T-233, Part B): their vertices are relative to the first PI, and that node is placed through [Origin]
## at the PI's float64 anchor, so each vertex is a small float32 offset however far the design is from the base point.
func _rebuild_tangents() -> void:
	_tangent_mesh.clear_surfaces()
	_tangent_vertices = 0
	if _anchors.size() < 2:
		return
	var origin: PackedFloat64Array = _anchors[0]
	Origin.place(_tangents, origin)
	_tangent_mesh.surface_begin(Mesh.PRIMITIVE_LINES)
	for segment in range(_anchors.size() - 1):
		var a: PackedFloat64Array = _anchors[segment]
		var b: PackedFloat64Array = _anchors[segment + 1]
		for dash in DASHES_PER_SEGMENT:
			var t0 := float(dash) / DASHES_PER_SEGMENT
			var t1 := (float(dash) + DASH_FILL) / DASHES_PER_SEGMENT
			_tangent_mesh.surface_set_color(TANGENT_COLOUR)
			_tangent_mesh.surface_add_vertex(Origin.vector_of(Origin.diff64(Origin.lerp64(a, b, t0), origin)))
			_tangent_mesh.surface_set_color(TANGENT_COLOUR)
			_tangent_mesh.surface_add_vertex(Origin.vector_of(Origin.diff64(Origin.lerp64(a, b, t1), origin)))
			_tangent_vertices += 2
	_tangent_mesh.surface_end()


func _update_marker_colours() -> void:
	for index in _markers.size():
		var end := index == 0 or index == _markers.size() - 1
		var colour := END_COLOUR if end else INNER_COLOUR
		if is_locked():
			colour = LOCKED_COLOUR
		if index == _selected:
			colour = SELECTED_COLOUR
		elif index == _hover:
			colour = HOVER_COLOUR
		var material := _markers[index].material_override as StandardMaterial3D
		if material != null:
			material.albedo_color = colour


func _clear_markers() -> void:
	for child in get_children():
		if child == _tangents:
			continue
		remove_child(child)
		child.free()
	_markers.clear()
	_marker_px.clear()
	_ticks.clear()
	_anchors = []
	_tangent_mesh.clear_surfaces()


func _marker_material(colour: Color) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.no_depth_test = true
	material.render_priority = RENDER_PRIORITY
	material.albedo_color = colour
	return material


const SAME_AXIS_EPSILON := 1e-12

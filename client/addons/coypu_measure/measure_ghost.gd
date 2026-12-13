class_name MeasureGhost
extends Node3D
## The measure tool's ghost in the 3D and the plan view (T-202): the line through the measured points, closed for an area, a marker
## on each point, and a cross that follows the pointer every frame. The points are the backend's, in float64, placed in Godot axes
## through [Origin] relative to the base point; the line, the markers and the cross draw over the scene, a constant size on screen.

const LINE_COLOUR := Color(1.0, 0.84, 0.2)
const CLOSING_COLOUR := Color(1.0, 0.84, 0.2, 0.55)
const POINT_COLOUR := Color(1.0, 0.84, 0.2)
const NEXT_COLOUR := Color(0.2, 0.86, 1.0)
const POINT_PX := 9.0
const CROSS_PX := 14.0
const RENDER_PRIORITY := 10

var _camera_source := Callable()
var _line := MeshInstance3D.new()
var _line_mesh := ImmediateMesh.new()
var _cross := MeshInstance3D.new()
var _cross_mesh := ImmediateMesh.new()
var _point_mesh := SphereMesh.new()
var _committed_material := StandardMaterial3D.new()
var _next_material := StandardMaterial3D.new()
var _markers: Array[MeshInstance3D] = []
var _drawn: Array[Vector3] = []
var _closed := false
var _pointer := Vector3.ZERO
var _pointer_shown := false


func _init() -> void:
	name = "MeasureGhost"
	visible = false


func _ready() -> void:
	var line_material := StandardMaterial3D.new()
	line_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	line_material.vertex_color_use_as_albedo = true
	line_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	line_material.no_depth_test = true
	line_material.render_priority = RENDER_PRIORITY
	_line.name = "Line"
	_line.mesh = _line_mesh
	_line.material_override = line_material
	_line.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_line)
	_cross.name = "Cross"
	_cross.mesh = _cross_mesh
	_cross.material_override = line_material
	_cross.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_cross.visible = false
	add_child(_cross)
	_point_mesh.radius = 0.5
	_point_mesh.height = 1.0
	_point_mesh.radial_segments = 10
	_point_mesh.rings = 5
	for pair: Array in [[_committed_material, POINT_COLOUR], [_next_material, NEXT_COLOUR]]:
		var material := pair[0] as StandardMaterial3D
		material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		material.no_depth_test = true
		material.render_priority = RENDER_PRIORITY
		material.albedo_color = pair[1]


## `camera_source` returns the active [Camera3D]: the markers keep their size on its screen.
func set_camera_source(camera_source: Callable) -> void:
	_camera_source = camera_source


## Draws the line through `points` ((E, N, H) each, float64): the last one is the next point, in its own colour. `closed` adds the side
## back to the first point.
func show_points(points: Array[PackedFloat64Array], closed: bool) -> void:
	_drawn.clear()
	for point in points:
		_drawn.append(Origin.to_godot(point[0], point[1], point[2]))
	_closed = closed and _drawn.size() > 2
	_rebuild()
	visible = true


## The cross under the pointer, at the Godot position `at`; it follows every frame.
func set_pointer(at: Vector3) -> void:
	_pointer = at
	_pointer_shown = true
	_cross.visible = true
	visible = true


func hide_ghost() -> void:
	_drawn.clear()
	_pointer_shown = false
	_cross.visible = false
	_rebuild()
	visible = false


## The Godot positions the line runs through.
func drawn_points() -> Array[Vector3]:
	return _drawn.duplicate()


func is_closed() -> bool:
	return _closed


func pointer_position() -> Vector3:
	return _pointer


## The metres one screen pixel spans at `at`, seen from `camera`: a perspective and an orthographic (plan) camera alike.
static func metres_per_pixel(camera: Camera3D, at: Vector3) -> float:
	var viewport_h := maxf(float(camera.get_viewport().get_visible_rect().size.y), 1.0)
	if camera.projection == Camera3D.PROJECTION_ORTHOGONAL:
		return camera.size / viewport_h
	var distance := camera.global_position.distance_to(at)
	return distance * 2.0 * tan(deg_to_rad(camera.fov) * 0.5) / viewport_h


func _rebuild() -> void:
	_line_mesh.clear_surfaces()
	while _markers.size() > _drawn.size():
		var gone: MeshInstance3D = _markers.pop_back()
		remove_child(gone)
		gone.free()
	while _markers.size() < _drawn.size():
		var marker := MeshInstance3D.new()
		marker.mesh = _point_mesh
		marker.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(marker)
		_markers.append(marker)
	for index in _drawn.size():
		_markers[index].position = _drawn[index]
		_markers[index].material_override = _next_material if index == _drawn.size() - 1 else _committed_material
	if _drawn.size() < 2:
		return
	_line_mesh.surface_begin(Mesh.PRIMITIVE_LINES)
	for index in _drawn.size() - 1:
		_line_mesh.surface_set_color(LINE_COLOUR)
		_line_mesh.surface_add_vertex(_drawn[index])
		_line_mesh.surface_set_color(LINE_COLOUR)
		_line_mesh.surface_add_vertex(_drawn[index + 1])
	if _closed:
		_line_mesh.surface_set_color(CLOSING_COLOUR)
		_line_mesh.surface_add_vertex(_drawn[_drawn.size() - 1])
		_line_mesh.surface_set_color(CLOSING_COLOUR)
		_line_mesh.surface_add_vertex(_drawn[0])
	_line_mesh.surface_end()


func _process(_delta: float) -> void:
	if not visible:
		return
	var camera: Camera3D = _camera_source.call() if _camera_source.is_valid() else null
	if camera == null or not camera.is_inside_tree():
		return
	for marker in _markers:
		marker.scale = Vector3.ONE * POINT_PX * metres_per_pixel(camera, marker.global_position)
	if not _pointer_shown:
		return
	var arm := 0.5 * CROSS_PX * metres_per_pixel(camera, _pointer)
	_cross_mesh.clear_surfaces()
	_cross_mesh.surface_begin(Mesh.PRIMITIVE_LINES)
	for axis: Vector3 in [Vector3.RIGHT, Vector3.BACK]:
		_cross_mesh.surface_set_color(NEXT_COLOUR)
		_cross_mesh.surface_add_vertex(_pointer - axis * arm)
		_cross_mesh.surface_set_color(NEXT_COLOUR)
		_cross_mesh.surface_add_vertex(_pointer + axis * arm)
	_cross_mesh.surface_end()

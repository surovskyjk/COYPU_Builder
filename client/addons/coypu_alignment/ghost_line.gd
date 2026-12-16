class_name GhostLine
extends MeshInstance3D
## The ghost of a drag (T-174, ADR 0013 §6): the span polyline of a `design.preview`, drawn over the track in the ghost
## colour, or in the warning colour when the preview refuses the edit. One mesh, reset in place for each preview, so a drag
## makes no nodes. The points are the backend's (Godot axes, relative to the base point): nothing here is computed.

const GHOST_COLOUR := Color(0.2, 0.86, 1.0, 0.95)
const WARNING_COLOUR := Color(1.0, 0.62, 0.12, 0.98)
const RENDER_LAYER := 1 << 19

var _mesh := ImmediateMesh.new()
var _material := StandardMaterial3D.new()
var _vertex_count := 0
var _warning := false


## An editing overlay (T-234): drawn on the overlay layer, which the presentation look takes away from the cameras when the overlays are off.
func _enter_tree() -> void:
	ViewLook.tag_overlay(self)


func _ready() -> void:
	mesh = _mesh
	layers = RENDER_LAYER
	cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_material.no_depth_test = true
	_material.render_priority = 20
	_material.albedo_color = GHOST_COLOUR
	material_override = _material
	visible = false


## Draws `points` as one line strip, in the warning colour when `warning` is true. Fewer than two points hide the ghost.
func show_polyline(points: PackedVector3Array, warning: bool) -> void:
	_mesh.clear_surfaces()
	_vertex_count = points.size()
	_warning = warning
	_material.albedo_color = WARNING_COLOUR if warning else GHOST_COLOUR
	if points.size() < 2:
		visible = false
		return
	_mesh.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
	for point in points:
		_mesh.surface_add_vertex(point)
	_mesh.surface_end()
	visible = true


func hide_ghost() -> void:
	_mesh.clear_surfaces()
	_vertex_count = 0
	visible = false


func vertex_count() -> int:
	return _vertex_count


func is_warning() -> bool:
	return _warning


func colour() -> Color:
	return _material.albedo_color

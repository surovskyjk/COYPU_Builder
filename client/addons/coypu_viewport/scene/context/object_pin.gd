class_name ObjectPin
extends Node3D
## A pin marking where a removed context object stood (T-156 B1): an unshaded vertical bar built from the anchor alone, freed when its
## time is up. The client computes no geometry: the anchor is the backend's, and the bar only stands on it. The pin is placed through
## [Origin] from its float64 anchor (T-233), so a shift of the render origin keeps it where the object stood.

const HEIGHT_M := 30.0
const RADIUS_M := 0.6
const MIN_WIDTH_PX := 6.0
const COLOUR := Color(1.0, 0.55, 0.1)

var _remaining_s := 0.0
var _mesh: CylinderMesh


func _init(anchor: PackedFloat64Array, seconds: float) -> void:
	name = "ObjectPin"
	Origin.place(self, anchor)
	_remaining_s = seconds
	_mesh = CylinderMesh.new()
	_mesh.top_radius = RADIUS_M
	_mesh.bottom_radius = RADIUS_M
	_mesh.height = HEIGHT_M
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = COLOUR
	_mesh.material = material
	var bar := MeshInstance3D.new()
	bar.name = "Bar"
	bar.mesh = _mesh
	bar.position = Vector3(0.0, HEIGHT_M * 0.5, 0.0)
	add_child(bar)


## The seconds the pin still stands.
func remaining_s() -> float:
	return _remaining_s


## The bar's radius that keeps it at least MIN_WIDTH_PX wide on screen at `distance_m` (T-156 B1, D11): a held camera far away would
## otherwise draw a bar thinner than a pixel. The radius never drops below RADIUS_M.
static func radius_for_min_width(distance_m: float, fov_deg: float, view_height_px: float) -> float:
	if view_height_px <= 0.0 or distance_m <= 0.0:
		return RADIUS_M
	var half_height_m := distance_m * tan(deg_to_rad(fov_deg) * 0.5)
	return maxf(RADIUS_M, MIN_WIDTH_PX * half_height_m / view_height_px)


## One step of the pin's time (T-156 B1): `delta` seconds pass, the bar is kept visible from `camera` when there is one, and the pin is
## freed when its time is up. `_process` passes the frame's time; the tests pass fixed steps.
func advance(delta: float, camera: Camera3D = null) -> void:
	_remaining_s -= delta
	if camera != null and camera.is_inside_tree():
		var distance := global_position.distance_to(camera.global_position)
		var view_height := camera.get_viewport().get_visible_rect().size.y
		_mesh.top_radius = radius_for_min_width(distance, camera.fov, view_height)
		_mesh.bottom_radius = _mesh.top_radius
	if _remaining_s <= 0.0:
		queue_free()


func _process(delta: float) -> void:
	advance(delta, get_viewport().get_camera_3d())

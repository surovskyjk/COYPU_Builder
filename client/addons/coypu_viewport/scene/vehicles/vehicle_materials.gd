class_name VehicleMaterials
extends RefCounted
## The materials every vehicle is drawn with (T-276, T-310), made once and shared by all cars: the opaque surface, whose finishes the shader tells
## apart by the corners of the mesh, and the glass. A car's own colours, its livery and its heights are instance parameters
## ([method Car.from_spec]). [method set_evening] turns the lamps and the light inside up as the sun goes down.

const SURFACE := preload("res://addons/coypu_viewport/scene/vehicles/vehicle_surface.gdshader")
const GLASS := preload("res://addons/coypu_viewport/scene/vehicles/vehicle_glass.gdshader")
## The sun's height at and above which the lamps are at their daylight strength, and at and below which it is evening for a vehicle.
const DAY_ABOVE_DEG := 10.0
const EVENING_BELOW_DEG := 2.0
const SCENE_GROUP := &"coypu_cars"

static var _surface: ShaderMaterial
static var _glass: ShaderMaterial
static var _evening := 0.0


## The material of a slot of [VehicleShape]: the glass for [constant VehicleShape.GLASS], the opaque surface for every other.
static func of(slot: int) -> ShaderMaterial:
	if _surface == null:
		_surface = _make(SURFACE, "Vehicle_surface")
		_glass = _make(GLASS, "Vehicle_glass")
	return _glass if slot == VehicleShape.GLASS else _surface


static func _make(shader: Shader, title: String) -> ShaderMaterial:
	var material := ShaderMaterial.new()
	material.resource_name = title
	material.shader = shader
	material.set_shader_parameter("evening", _evening)
	return material


## How far the evening has come for a sun at `elevation_deg`: 0 by day, 1 when it is down.
static func evening_of(elevation_deg: float) -> float:
	return 1.0 - smoothstep(EVENING_BELOW_DEG, DAY_ABOVE_DEG, elevation_deg)


static func evening() -> float:
	return _evening


## Sets how far the evening has come, for every vehicle at once; the leading cars' head lamps in `tree` start to light the track.
static func set_evening(value: float, tree: SceneTree) -> void:
	value = clampf(value, 0.0, 1.0)
	if is_equal_approx(value, _evening):
		return
	_evening = value
	for material: ShaderMaterial in [of(VehicleShape.PAINT), of(VehicleShape.GLASS)]:
		material.set_shader_parameter("evening", value)
	CabMaterials.set_evening(value)
	if tree != null:
		tree.call_group(SCENE_GROUP, "light_lamps", value)

class_name CabMaterials
extends RefCounted
## The materials of the cab (T-327), one each, shared by every cab: the fittings' surface and the sun blind's cloth.

const BLIND := preload("res://addons/coypu_viewport/scene/cab/cab_blind.gdshader")

static var _surface: ShaderMaterial
static var _blind: ShaderMaterial


static func surface() -> ShaderMaterial:
	if _surface == null:
		_surface = ShaderMaterial.new()
		_surface.resource_name = "Cab_surface"
		_surface.shader = CabShape.SHADER
	return _surface


static func blind() -> ShaderMaterial:
	if _blind == null:
		_blind = ShaderMaterial.new()
		_blind.resource_name = "Cab_blind"
		_blind.shader = BLIND
	return _blind


static func set_evening(value: float) -> void:
	surface().set_shader_parameter("evening", value)
	blind().set_shader_parameter("evening", value)


## The sheet the desk shows, how bright, and the cab's lamp: 1 lit, 0 dark, standing at `lamp_at` in the car's axes.
static func set_desk(sheet: Texture2D, brightness: float, cab_light: float, lamp_at: Vector3) -> void:
	surface().set_shader_parameter("sheet", sheet)
	surface().set_shader_parameter("brightness", brightness)
	surface().set_shader_parameter("cab_light", cab_light)
	surface().set_shader_parameter("lamp_at", lamp_at)

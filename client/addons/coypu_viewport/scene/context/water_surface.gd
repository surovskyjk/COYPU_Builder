class_name WaterSurface
extends RefCounted
## The water of the presentation and VR looks (T-318): [WaterMaterial] draws the other looks' and gives this one its waves.

const SHADER := preload("res://addons/coypu_viewport/scene/context/water_surface.gdshader")
## A lake's and a river's drift in metres a second.
const SPEEDS := {"water": 0.12, "watercourse": 0.5}

static var _cache: Dictionary = {}


## The material of `key` (`water` or `watercourse`), made on first use, or null for any other key.
static func for_key(key: String) -> ShaderMaterial:
	if _cache.has(key):
		return _cache[key]
	if not SPEEDS.has(key):
		return null
	var material := ShaderMaterial.new()
	material.shader = SHADER
	material.set_shader_parameter("wave_normal", WaterMaterial._wave_texture())
	material.set_shader_parameter("speed", SPEEDS[key])
	material.set_shader_parameter("select_colour", ContextMaterials.SELECT_COLOUR)
	_cache[key] = material
	return material

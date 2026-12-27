class_name DaySky
extends RefCounted
## The sky of the VR look (T-318): one [Sky] with a cheap shader, made once and kept.

const SHADER := preload("res://addons/coypu_viewport/view_looks/day_sky.gdshader")

static var _sky: Sky


static func sky() -> Sky:
	if _sky == null:
		var material := ShaderMaterial.new()
		material.shader = SHADER
		_sky = Sky.new()
		_sky.radiance_size = Sky.RADIANCE_SIZE_32  # nothing reflects it, so its cube map stays the smallest
		_sky.sky_material = material
	return _sky

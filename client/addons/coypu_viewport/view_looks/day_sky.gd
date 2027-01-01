class_name DaySky
extends RefCounted
## The sky of the VR look (T-318): one [Sky] with a cheap shader, made once and kept.

const SHADER := preload("res://addons/coypu_viewport/view_looks/day_sky.gdshader")

## The horizon's colour, which the haze over the land has where the land ends (T-340).
const HORIZON_COLOUR := Color(0.77, 0.84, 0.89)
## The dip goes in steps, since each change draws the sky's own small map again: half of one is no more than the sky's own blending hides.
const DIP_STEP := 0.02

static var _sky: Sky


static func sky() -> Sky:
	if _sky == null:
		var material := ShaderMaterial.new()
		material.shader = SHADER
		_sky = Sky.new()
		_sky.radiance_size = Sky.RADIANCE_SIZE_32  # nothing reflects it, so its cube map stays the smallest
		_sky.sky_material = material
	return _sky


## How far below the horizon the land of an eye `height_m` above it ends that reaches `reach_m`: the sine of the angle, to
## the nearest step. An eye low over the land has none, and sees the sky as it was before the land ended in haze.
static func dip_for(height_m: float, reach_m: float) -> float:
	return clampf(roundf(maxf(height_m, 0.0) / maxf(reach_m, 1.0) / DIP_STEP) * DIP_STEP, 0.0, 0.95)


static func set_dip(dip: float) -> void:
	(sky().sky_material as ShaderMaterial).set_shader_parameter(&"dip", dip)

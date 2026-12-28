class_name BackgroundGradient
extends RefCounted
## The engineering look's background (T-306): a vertical gradient from the ground over the horizon to the zenith, lighter in the light
## interface style than in the dark one. One [Sky] is made and kept, and a style change only writes its three colours.
##
## The colours are bounded by what is drawn on them: the lines and marks over the 3D view (ghosts, handles, tangents, rings) keep at
## least 3 : 1, and text without a card 4.5 : 1, against every colour of both gradients (`test_first_look.gd` computes them with
## [method contrast]). Those marks are bright, so the light style's gradient is a slate, not a pale grey.

const SHADER := preload("res://addons/coypu_viewport/view_looks/background_gradient.gdshader")
## Zenith, horizon and ground, in this order.
const DARK: Array[Color] = [Color(0.09, 0.105, 0.13), Color(0.17, 0.195, 0.23), Color(0.115, 0.13, 0.15)]
const LIGHT: Array[Color] = [Color(0.2, 0.255, 0.33), Color(0.25, 0.285, 0.33), Color(0.225, 0.25, 0.28)]
const PARAMS: Array[StringName] = [&"zenith_colour", &"horizon_colour", &"ground_colour"]

static var _sky: Sky
static var _light := false


static func sky() -> Sky:
	if _sky == null:
		var material := ShaderMaterial.new()
		material.shader = SHADER
		_sky = Sky.new()
		_sky.radiance_size = Sky.RADIANCE_SIZE_32  # nothing reflects it (ViewLook), so its cube map stays the smallest
		_sky.sky_material = material
		_write_colours()
	return _sky


## Follows the interface style: `on` for the light one.
static func set_light(on: bool) -> void:
	_light = on
	if _sky != null:
		_write_colours()


static func is_light() -> bool:
	return _light


static func colours() -> Array[Color]:
	return LIGHT if _light else DARK


## How far below the horizon the land ends (T-340), as [method DaySky.dip_for] gives it: the horizon's colour, which its haze has, reaches
## down to there.
static func set_dip(dip: float) -> void:
	(sky().sky_material as ShaderMaterial).set_shader_parameter(&"dip", dip)


static func _write_colours() -> void:
	var material := _sky.sky_material as ShaderMaterial
	for index in PARAMS.size():
		material.set_shader_parameter(PARAMS[index], colours()[index])


## The contrast ratio of `mark`, blended over `background` by its alpha, against it: 1 to 21, from the relative luminances.
static func contrast(mark: Color, background: Color) -> float:
	var under := background.srgb_to_linear()
	var over := under.lerp(mark.srgb_to_linear(), mark.a)
	var a := over.r * 0.2126 + over.g * 0.7152 + over.b * 0.0722 + 0.05
	var b := under.r * 0.2126 + under.g * 0.7152 + under.b * 0.0722 + 0.05
	return maxf(a, b) / minf(a, b)

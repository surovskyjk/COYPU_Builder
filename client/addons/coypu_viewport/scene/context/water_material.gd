class_name WaterMaterial
extends RefCounted
## The water of the context scene (T-155, Part B): the material of the `water` surfaces (lakes and rivers' areas) and of the
## `watercourse` ribbons, which is a little darker. A simple water shader: an opaque colour that hides the terrain under it, a
## Fresnel tint that brightens the grazing angles, and a scrolling normal from a noise texture built in code.
##
## It reads no screen or depth texture, and keeps Godot's default back-face culling: its render mode does not disable it. It writes depth
## (`depth_draw_always`), as the trees do, so a tree in front of it is not covered by it (see [ContextMaterials]). It obeys
## the same view state as the context surfaces: the x-ray zone fades it, and diagnostics dims it to [constant DIAGNOSTICS_ALPHA].
## A selected water object is tinted by its index in UV2.x, as the surfaces are (see [ContextMaterials]).

const WATER := "water"
const WATERCOURSE := "watercourse"
## The colour of the lake and river areas, opaque enough to hide the bare ground under them.
const WATER_COLOUR := Color(0.20, 0.42, 0.55)
## A watercourse is a little darker than the water of an area.
const WATERCOURSE_COLOUR := Color(0.14, 0.30, 0.40)
const FRESNEL_COLOUR := Color(0.75, 0.90, 1.0)
const DIAGNOSTICS_ALPHA := 0.4
const WAVE_SIZE := 256
const WAVE_SCALE := 0.08
const WAVE_SPEED := 0.03

## The base code, in the alpha hash flavour; [method TerrainMaterial.flavour] makes the alpha-to-coverage one under MSAA.
const SHADER_CODE := """
shader_type spatial;
render_mode depth_draw_always;

uniform vec4 albedo_colour : source_color = vec4(0.2, 0.42, 0.55, 1.0);
uniform vec4 fresnel_colour : source_color = vec4(0.75, 0.9, 1.0, 1.0);
uniform sampler2D wave_normal : hint_normal, filter_linear_mipmap, repeat_enable;
uniform float wave_scale = 0.08;
uniform float wave_speed = 0.03;
uniform vec4 select_colour : source_color = vec4(1.0, 0.85, 0.2, 1.0);
instance uniform int selected_object = -1;
global uniform bool diagnostics_on;
""" + TerrainMaterial.XRAY_CODE + ("""

void fragment() {
	vec3 world = (INV_VIEW_MATRIX * vec4(VERTEX, 1.0)).xyz;
	vec2 uv = world_place(world).xz * wave_scale + TIME * wave_speed * vec2(1.0, 0.6);
	NORMAL_MAP = texture(wave_normal, uv).rgb;
	float facing = clamp(dot(normalize(NORMAL), normalize(VIEW)), 0.0, 1.0);
	float fresnel = pow(1.0 - facing, 3.0);
	vec3 colour = mix(albedo_colour.rgb, fresnel_colour.rgb, 0.5 * fresnel);
	if (selected_object >= 0 && abs(UV2.x - float(selected_object)) < 0.5) {
		colour = mix(colour, select_colour.rgb, 0.5);
	}
	ALBEDO = colour;
	ROUGHNESS = 0.2;
	float alpha = xray_zone(world);
	if (diagnostics_on) {
		alpha *= %s;
	}
	ALPHA = alpha;
	ALPHA_HASH_SCALE = 1.0;
}
""" % DIAGNOSTICS_ALPHA)

static var _cache: Dictionary = {}
static var _shader: Shader = null
static var _wave: NoiseTexture2D = null


## The material of `key` (`water` or `watercourse`), made on first use, or null for any other key.
static func for_key(key: String) -> Material:
	if _cache.has(key):
		return _cache[key]
	if key != WATER and key != WATERCOURSE:
		return null
	var colour := WATER_COLOUR if key == WATER else WATERCOURSE_COLOUR
	var material := ShaderMaterial.new()
	material.shader = _shared_shader()
	material.set_shader_parameter("albedo_colour", colour)
	material.set_shader_parameter("fresnel_colour", FRESNEL_COLOUR)
	material.set_shader_parameter("wave_normal", _wave_texture())
	material.set_shader_parameter("wave_scale", WAVE_SCALE)
	material.set_shader_parameter("wave_speed", WAVE_SPEED)
	material.set_shader_parameter("select_colour", ContextMaterials.SELECT_COLOUR)
	_cache[key] = material
	return material


## The shader code the water materials use, in the flavour for the MSAA setting (ADR 0011).
static func shader_code(coverage: bool) -> String:
	return TerrainMaterial.flavour(SHADER_CODE, coverage)


static func _shared_shader() -> Shader:
	if _shader == null:
		_shader = Shader.new()
		_shader.code = shader_code(TerrainMaterial.coverage_on())
	return _shader


## Switches the water shader to the flavour for MSAA on or off, as the context shader switches. Called from [method ContextMaterials.use_coverage].
static func use_coverage(on: bool) -> void:
	if _shader != null:
		_shader.code = shader_code(on)


## The scrolling normal map: a seamless noise texture, read as a normal map, built in code once and kept.
static func _wave_texture() -> NoiseTexture2D:
	if _wave == null:
		var noise := FastNoiseLite.new()
		noise.frequency = 0.02
		_wave = NoiseTexture2D.new()
		_wave.width = WAVE_SIZE
		_wave.height = WAVE_SIZE
		_wave.seamless = true
		_wave.as_normal_map = true
		_wave.noise = noise
	return _wave

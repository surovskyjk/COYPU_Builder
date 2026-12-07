class_name ContextMaterials
extends RefCounted
## The materials of the context objects (T-155, Part A and decisions 1 and 7): one shader material per material key of
## `context.mesh`, made once and kept. A key with no material here answers null, and its surface is kept for picking but not drawn.
##
## The shader takes the colour of its key and the view state the terrain reads: the x-ray zone fades the surfaces as the terrain
## fades ([constant TerrainMaterial.XRAY_CODE]), and diagnostics draws them at [constant DIAGNOSTICS_ALPHA]. Each instance sets
## `selected_object` to the object index of its picked object (UV2.x of the vertex), so that object is tinted; -1 tints none.

const BUILDING_WALL := "building_wall"
const BUILDING_ROOF := "building_roof"
## Walls a light warm grey, roofs a shade darker (T-155 Part A).
const WALL_COLOUR := Color(0.80, 0.77, 0.71)
const ROOF_COLOUR := Color(0.52, 0.50, 0.47)
const ROUGHNESS := 0.9
## The opacity of the surfaces in Diagnostics (T-155 decision 1), as a fraction of the x-ray zone.
const DIAGNOSTICS_ALPHA := 0.4
## The tint of a picked object's surfaces (decision 7): a warm yellow, mixed half way over the lit colour.
const SELECT_COLOUR := Color(1.0, 0.85, 0.2)

## The base code, in the alpha hash flavour; [method TerrainMaterial.flavour] makes the alpha-to-coverage one under MSAA.
const SHADER_CODE := """
shader_type spatial;
render_mode depth_draw_opaque;

uniform vec4 albedo_colour : source_color = vec4(0.8, 0.8, 0.8, 1.0);
uniform float roughness = 0.9;
uniform vec4 select_colour : source_color = vec4(1.0, 0.85, 0.2, 1.0);
instance uniform int selected_object = -1;
global uniform bool diagnostics_on;
""" + TerrainMaterial.XRAY_CODE + ("""

void fragment() {
	vec3 colour = albedo_colour.rgb;
	if (selected_object >= 0 && abs(UV2.x - float(selected_object)) < 0.5) {
		colour = mix(colour, select_colour.rgb, 0.5);
	}
	ALBEDO = colour;
	ROUGHNESS = roughness;
	vec3 world = (INV_VIEW_MATRIX * vec4(VERTEX, 1.0)).xyz;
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


## The material of `key`, made on first use, or null for a key with no material.
static func for_key(key: String) -> Material:
	if _cache.has(key):
		return _cache[key]
	var colour: Variant = _colour_of(key)
	if colour == null:
		return null
	var material := ShaderMaterial.new()
	material.shader = _shared_shader()
	material.set_shader_parameter("albedo_colour", colour)
	material.set_shader_parameter("roughness", ROUGHNESS)
	material.set_shader_parameter("select_colour", SELECT_COLOUR)
	_cache[key] = material
	return material


static func _shared_shader() -> Shader:
	if _shader == null:
		_shader = Shader.new()
		_shader.code = TerrainMaterial.flavour(SHADER_CODE, TerrainMaterial.coverage_on())
	return _shader


## Switches the context shader to the flavour for MSAA on or off, as the terrain and the sleepers switch theirs (ADR 0011). Called
## from `main.gd`'s `sync_coverage`, beside theirs.
static func use_coverage(on: bool) -> void:
	if _shader != null:
		_shader.code = TerrainMaterial.flavour(SHADER_CODE, on)


static func _colour_of(key: String) -> Variant:
	match key:
		BUILDING_WALL:
			return WALL_COLOUR
		BUILDING_ROOF:
			return ROOF_COLOUR
	return null

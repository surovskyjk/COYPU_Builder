class_name ContextMaterials
extends RefCounted
## The materials of the context objects (T-155, Part A and decisions 1 and 7; Part B for the canopy, the trees and the water): one
## material per material key of `context.mesh`, made once and kept. A key with no material here answers null, and its surface is kept
## for picking but not drawn.
##
## The shader takes the colour of its key and the view state the terrain reads: the x-ray zone fades the surfaces as the terrain
## fades ([constant TerrainMaterial.XRAY_CODE]), and diagnostics draws them at [constant DIAGNOSTICS_ALPHA]. Each instance sets
## `selected_object` to the object index of its picked object (UV2.x of the vertex), so that object is tinted; -1 tints none.
## A canopy's objects vary a little in colour: each object's share of the tint comes from its index (`variation`).
## The products of an imported IFC model (T-226) take the material of their class family ([constant MODEL_COLOURS]).
## The water keys are answered by [WaterMaterial], and a tree model by the tree shader below, which reads the colour variation
## each instance carries in its custom data.

const BUILDING_WALL := "building_wall"
const BUILDING_ROOF := "building_roof"
const CANOPY := "canopy"
const CANOPY_EDGE := "canopy_edge"
const TREE_KEYS: Array[String] = ["tree_broadleaf", "tree_conifer", "shrub"]
## Walls a light warm grey, roofs a shade darker (T-155 Part A).
const WALL_COLOUR := Color(0.80, 0.77, 0.71)
const ROOF_COLOUR := Color(0.52, 0.50, 0.47)
## A woodland's canopy a dark green, and its edge a shade darker (T-155 Part B).
const CANOPY_COLOUR := Color(0.16, 0.34, 0.15)
const CANOPY_EDGE_COLOUR := Color(0.12, 0.27, 0.12)
const CANOPY_VARIATION := 0.25
const TREE_COLOURS := {
	"tree_broadleaf": Color(0.22, 0.44, 0.18),
	"tree_conifer": Color(0.13, 0.30, 0.20),
	"shrub": Color(0.30, 0.46, 0.22),
}
## The class families of an imported IFC model (T-226), one key each: light neutral tones, as the other context, a family a
## shade apart from the next so a wall stands out from its slab and its column.
const MODEL_COLOURS := {
	"ifc_wall": Color(0.82, 0.80, 0.76),
	"ifc_slab": Color(0.66, 0.65, 0.62),
	"ifc_column": Color(0.74, 0.74, 0.72),
	"ifc_railing": Color(0.56, 0.58, 0.60),
	"ifc_geographic": Color(0.62, 0.60, 0.52),
	"ifc_other": Color(0.78, 0.76, 0.73),
}
const ROUGHNESS := 0.9
## The opacity of the surfaces in Diagnostics (T-155 decision 1), as a fraction of the x-ray zone.
const DIAGNOSTICS_ALPHA := 0.4
## The tint of a picked object's surfaces (decision 7): a warm yellow, mixed half way over the lit colour.
const SELECT_COLOUR := Color(1.0, 0.85, 0.2)

## The visibility end of each context node, in metres (T-155 Part C): the tree cells, the canopy, the buildings and the water. A node
## fades nothing (`VISIBILITY_RANGE_FADE_DISABLED`); its end margin is [constant RANGE_MARGIN] of its range, as hysteresis.
const RANGE_TREES_M := 1200.0
const RANGE_CANOPY_M := 3000.0
const RANGE_BUILDINGS_M := 2500.0
const RANGE_WATER_M := 3000.0
const RANGE_MARGIN := 0.1
## A surface whose horizontal half-diagonal is more than this share of its range gets no end range: a whole wood or lake baked in one
## tile would otherwise pop as its centre crosses the range (the long-surface rule, F82's case).
const LONG_SURFACE_SHARE := 1.0 / 3.0

## The base code, in the alpha hash flavour; [method TerrainMaterial.flavour] makes the alpha-to-coverage one under MSAA.
const SHADER_CODE := """
shader_type spatial;
render_mode depth_draw_always;

uniform vec4 albedo_colour : source_color = vec4(0.8, 0.8, 0.8, 1.0);
uniform float roughness = 0.9;
uniform float variation = 0.0;
uniform vec4 select_colour : source_color = vec4(1.0, 0.85, 0.2, 1.0);
instance uniform int selected_object = -1;
global uniform bool diagnostics_on;
""" + TerrainMaterial.XRAY_CODE + ("""

void fragment() {
	vec3 colour = albedo_colour.rgb;
	colour *= 1.0 + variation * (fract(sin(UV2.x * 12.9898) * 43758.5453) - 0.5);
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

## The tree models' code: the colour of each instance varies by its custom data (`INSTANCE_CUSTOM.r`, in [0, 1)), so a woodland's trees
## do not share one shade. Its owner index is `INSTANCE_CUSTOM.g`: the trees of the selected object (`selected_object`, an instance
## uniform of the node) are tinted. The view state is the same as the surfaces'. It writes depth (`depth_draw_always`), as the water does:
## both write ALPHA and so sort with the transparent surfaces, and without depth the water drawn after a tree covers it (T-155 C fix 3).
const TREE_CODE := """
shader_type spatial;
render_mode depth_draw_always;

uniform vec4 albedo_colour : source_color = vec4(0.22, 0.44, 0.18, 1.0);
uniform float roughness = 0.9;
uniform vec4 select_colour : source_color = vec4(1.0, 0.85, 0.2, 1.0);
instance uniform int selected_object = -1;
global uniform bool diagnostics_on;
varying float shade;
varying float owner;
""" + TerrainMaterial.XRAY_CODE + ("""

void vertex() {
	shade = INSTANCE_CUSTOM.r;
	owner = INSTANCE_CUSTOM.g;
}

void fragment() {
	vec3 colour = albedo_colour.rgb * (0.85 + 0.3 * shade);
	if (selected_object >= 0 && abs(owner - float(selected_object)) < 0.5) {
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
static var _tree_shader: Shader = null


## The material of `key`, made on first use, or null for a key with no material.
static func for_key(key: String) -> Material:
	if _cache.has(key):
		return _cache[key]
	if key == WaterMaterial.WATER or key == WaterMaterial.WATERCOURSE:
		return WaterMaterial.for_key(key)
	var material := _make(key)
	if material != null:
		_cache[key] = material
	return material


static func _make(key: String) -> Material:
	if TREE_KEYS.has(key):
		var tree := ShaderMaterial.new()
		tree.shader = _shared_tree_shader()
		tree.set_shader_parameter("albedo_colour", TREE_COLOURS[key])
		tree.set_shader_parameter("roughness", ROUGHNESS)
		tree.set_shader_parameter("select_colour", SELECT_COLOUR)
		return tree
	var colour: Variant = _colour_of(key)
	if colour == null:
		return null
	var material := ShaderMaterial.new()
	material.shader = _shared_shader()
	material.set_shader_parameter("albedo_colour", colour)
	material.set_shader_parameter("roughness", ROUGHNESS)
	material.set_shader_parameter("select_colour", SELECT_COLOUR)
	material.set_shader_parameter("variation", CANOPY_VARIATION if key == CANOPY or key == CANOPY_EDGE else 0.0)
	return material


## The end range in metres of a node drawn with material key `key` (a tree model's key counts too), or 0 for a key with no range.
static func range_of(key: String) -> float:
	if TREE_KEYS.has(key):
		return RANGE_TREES_M
	if key == BUILDING_WALL or key == BUILDING_ROOF:
		return RANGE_BUILDINGS_M
	if key == CANOPY or key == CANOPY_EDGE:
		return RANGE_CANOPY_M
	if key == WaterMaterial.WATER or key == WaterMaterial.WATERCOURSE:
		return RANGE_WATER_M
	return 0.0


## Whether a surface of bounding size `size` is too long for an end range of `range_m` metres: its horizontal half-diagonal is more than
## [constant LONG_SURFACE_SHARE] of the range. Such a surface gets no end range.
static func is_long_surface(size: Vector3, range_m: float) -> bool:
	var half_diagonal := Vector2(size.x, size.z).length() * 0.5
	return half_diagonal > range_m * LONG_SURFACE_SHARE


static func _shared_shader() -> Shader:
	if _shader == null:
		_shader = Shader.new()
		_shader.code = TerrainMaterial.flavour(SHADER_CODE, TerrainMaterial.coverage_on())
	return _shader


static func _shared_tree_shader() -> Shader:
	if _tree_shader == null:
		_tree_shader = Shader.new()
		_tree_shader.code = TerrainMaterial.flavour(TREE_CODE, TerrainMaterial.coverage_on())
	return _tree_shader


## Switches the context shaders, the trees' and the water's to the flavour for MSAA on or off, as the terrain and the sleepers switch
## theirs (ADR 0011). Called from `main.gd`'s `sync_coverage`, beside theirs.
static func use_coverage(on: bool) -> void:
	if _shader != null:
		_shader.code = TerrainMaterial.flavour(SHADER_CODE, on)
	if _tree_shader != null:
		_tree_shader.code = TerrainMaterial.flavour(TREE_CODE, on)
	WaterMaterial.use_coverage(on)


static func _colour_of(key: String) -> Variant:
	match key:
		BUILDING_WALL:
			return WALL_COLOUR
		BUILDING_ROOF:
			return ROOF_COLOUR
		CANOPY:
			return CANOPY_COLOUR
		CANOPY_EDGE:
			return CANOPY_EDGE_COLOUR
	return MODEL_COLOURS.get(key)

class_name FoliageModels
extends RefCounted
## The mesh, the shader and the materials of the trees and shrubs in the presentation and VR looks (T-318). [ContextTile] draws the same
## instances with them that the engineering look draws with [TreeModels]: the shapes come from [FoliageShapes], the pictures from
## [FoliagePictures].
##
## One mesh and one material a model serve every variant and every distance, so neither costs a draw call: the vertex shader reads the
## vertex of the instance's own variant, and beyond the near distance it drops every part but the square with the tree's far picture.
## The distance is jittered by the tree, so no ring of trees changes at once. The square faces whoever draws it, the sun's shadow camera
## included, and takes the picture taken from the nearest height.
##
## The leaves are cut out of their cards: by a threshold without MSAA, by alpha to coverage with it. Nothing is blended, and the trees cast
## shadows. The engine draws such a material in its alpha pass and once more for depth, so smooth edges cost a second draw a tree cell.

## Where a tree turns into its picture, in metres; each tree's own distance lies within [constant NEAR_JITTER] of it.
const NEAR_M := 95.0
const VR_NEAR_M := 60.0
const NEAR_JITTER := 0.18

const CODE := """
shader_type spatial;
render_mode world_vertex_coords, cull_disabled;

uniform vec4 albedo_colour : source_color = vec4(0.22, 0.44, 0.18, 1.0);
uniform vec4 select_colour : source_color = vec4(1.0, 0.85, 0.2, 1.0);
uniform highp sampler2D tree_vertices : filter_nearest, repeat_disable;
uniform sampler2D leaves : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D far_pictures : source_color, filter_linear_mipmap, repeat_disable;
uniform int variant_count = 1;
uniform int first_cell = 0;
uniform float far_rows = 1.0;
uniform float nominal_ratio = 0.3;
uniform float frame = 0.62;
uniform float near_m = 0.0;
uniform float sway_m = 0.0;
instance uniform int selected_object = -1;
varying vec3 facing;
varying vec3 tint;
varying float tone;
varying float shade;
varying flat float owner;
varying flat float kind;
varying float rise;
global uniform sampler2D coypu_ground_image : filter_linear_mipmap_anisotropic, repeat_enable;
#include "res://addons/coypu_viewport/view_looks/drawn_place.gdshaderinc"

const int VIEWS = 4;
const int COLUMNS = 16;
const float FAR = 9.0;

void vertex() {
	shade = INSTANCE_CUSTOM.r;
	owner = INSTANCE_CUSTOM.g;
	tone = INSTANCE_CUSTOM.a;
	int variant = clamp(int(INSTANCE_CUSTOM.b * float(variant_count)), 0, variant_count - 1);
	vec3 foot = MODEL_MATRIX[3].xyz;
	float height = length(MODEL_MATRIX[1].xyz);
	float crown = length(MODEL_MATRIX[0].xyz);
	float away = distance(foot + vec3(0.0, 0.5 * height, 0.0), MAIN_CAM_INV_VIEW_MATRIX[3].xyz) * coypu_metres_per_drawn;
	bool drawn_far = near_m > 0.0 && away > near_m * (1.0 + JITTER * (2.0 * fract(37.0 * tone + shade) - 1.0));
	bool square = UV2.x > 0.5;
	tint = vec3(1.0);
	kind = FAR;
	rise = 0.0;
	if (square != drawn_far) {
		VERTEX = foot;
	} else if (square) {
		// The square of the far picture: it faces the eye, or the sun where the sun's shadow map is drawn (an orthogonal camera).
		vec3 middle = foot + vec3(0.0, 0.5 * height, 0.0);
		vec3 to_eye = PROJECTION_MATRIX[3][3] > 0.5 ? INV_VIEW_MATRIX[2].xyz : normalize(INV_VIEW_MATRIX[3].xyz - middle);
		float up = clamp(to_eye.y, 0.0, 1.0);
		int view = int(round(asin(up) / 1.5707963 * float(VIEWS - 1)));
		vec3 right = abs(to_eye.y) > 0.999 ? vec3(1.0, 0.0, 0.0) : normalize(cross(vec3(0.0, 1.0, 0.0), to_eye));
		vec3 above = cross(to_eye, right);
		float across = crown / nominal_ratio;
		vec2 half_size = 2.0 * frame * vec2(across, mix(height, across, up));
		VERTEX = middle + right * (UV.x - 0.5) * half_size.x + above * (0.5 - UV.y) * half_size.y;
		facing = normalize(right * (UV.x - 0.5) * 1.7 + above * (0.62 - UV.y) * 1.5 + to_eye * 0.55 + vec3(0.0, 0.25, 0.0));
		int cell = first_cell + VIEWS * variant + view;
		UV.x = fract(8.0 * tone) > 0.5 ? 1.0 - UV.x : UV.x;
		UV = (vec2(float(cell % COLUMNS), float(cell / COLUMNS)) + mix(vec2(0.008), vec2(0.992), UV)) / vec2(float(COLUMNS), far_rows);
	} else {
		vec4 placed = texelFetch(tree_vertices, ivec2(VERTEX_ID, 2 * variant), 0);
		vec4 looking = texelFetch(tree_vertices, ivec2(VERTEX_ID, 2 * variant + 1), 0);
		uint bytes = uint(placed.a + 0.5);
		tint = vec3(float(bytes & 255u), float((bytes >> 8u) & 255u), float(bytes >> 16u)) / 255.0;
		kind = looking.a;
		rise = placed.y * height;
		VERTEX = (MODEL_MATRIX * vec4(placed.xyz, 1.0)).xyz;
		// The normal of the drawn tree: the crown and the height scale it by their inverses.
		facing = normalize(MODEL_MATRIX[0].xyz * looking.x / (crown * crown) + MODEL_MATRIX[1].xyz * looking.y / (height * height) + MODEL_MATRIX[2].xyz * looking.z / (crown * crown));
		if (kind > 1.5) {
			float cell = kind - 2.0;
			UV = 0.5 * (vec2(mod(cell, 2.0), floor(0.5 * cell)) + mix(vec2(0.01), vec2(0.99), UV));
		}
		if (kind > 0.5 && kind < 1.5) {
			UV *= 0.5;
		}
		if (sway_m > 0.0) {
			float at = 0.9 * TIME + 0.06 * (foot.x + 0.6 * foot.z) + 4.0 * tone;
			float gust = 0.6 * sin(at) + 0.4 * sin(2.3 * at + 1.7) + 0.35 * step(0.5, kind) * sin(3.1 * at + 9.0 * placed.y + 5.0 * placed.x);
			VERTEX += sway_m * 0.1 * height * placed.y * placed.y * gust * vec3(0.86, 0.0, 0.51);
		}
	}
	NORMAL = facing;
}

vec3 toned(vec3 leaf) {
	// Real leaves are greyer than a pure green, and no two trees agree on how yellow they are.
	leaf = mix(leaf, dot(leaf, vec3(0.25, 0.65, 0.10)) * vec3(1.02, 1.0, 0.52), 0.42);
	return leaf * mix(vec3(0.74, 0.86, 0.92), vec3(1.34, 1.10, 0.80), tone) * (0.86 + 0.28 * shade);
}

void fragment() {
	float cover = 1.0;
	float leafy = step(0.5, kind);
	vec3 colour;
	if (kind > FAR - 0.5) {
		vec4 picture = texture(far_pictures, UV);
		cover = picture.a;
		colour = toned(picture.rgb);
	} else if (kind > 1.5) {
		vec4 leaf = texture(leaves, UV);
		// A smaller image of the leaves thins them out: their share of cover is raised as the images shrink.
		float level = textureQueryLod(leaves, UV).x;
		cover = leaf.a * (1.0 + 0.28 * max(level - 1.0, 0.0));
		colour = toned(albedo_colour.rgb * 2.0 * tint * (0.45 + 0.85 * leaf.r));
	} else {
		colour = tint;
		if (kind > 0.5) {
			vec4 leaf = texture(leaves, UV);
			colour = toned(albedo_colour.rgb * 2.0 * tint * mix(0.45, 0.6 + 1.1 * leaf.r, leaf.a));
		} else {
			// Bark: ridges along the stem, longer than wide, by the way round it. The level is set here, since the angle jumps once a round.
			float level = clamp(log2(512.0 * fwidth(rise)) - 1.0, 0.0, 9.0);
			vec4 ridges = textureLod(coypu_ground_image, vec2(3.0 * atan(facing.z, facing.x) / 6.2831853 + tone, 0.16 * rise + shade), level);
			colour *= 0.35 + 1.3 * mix(ridges.g, ridges.r, 0.5);
		}
	}
	if (selected_object >= 0 && abs(owner - float(selected_object)) < 0.5) {
		colour = mix(colour, select_colour.rgb, 0.5);
	}
	ALBEDO = colour;
	ROUGHNESS = 0.92;
	SPECULAR = 0.15;
	NORMAL = normalize((VIEW_MATRIX * vec4(facing, 0.0)).xyz);
	// The sun through the leaves: the shaded side of a crown is lit yellow-green from behind.
	BACKLIGHT = leafy * colour * vec3(0.62, 0.66, 0.30);
	CUT
}
"""
const CUT := "ALPHA = cover;\n\tALPHA_SCISSOR_THRESHOLD = 0.42;"
const COVERAGE_CUT := "ALPHA = cover;\n\tALPHA_SCISSOR_THRESHOLD = 0.42;\n\tALPHA_ANTIALIASING_EDGE = 0.25;\n\tALPHA_TEXTURE_COORDINATE = UV * vec2(textureSize(leaves, 0));"

static var _meshes: Dictionary = {}
static var _materials: Dictionary = {}
static var _vertices: Dictionary = {}
static var _shader: Shader
static var _far: ImageTexture
static var _near_m := NEAR_M
static var _sway_m := 0.0


## The shader's code; with `coverage` (MSAA) the leaves' edges are smoothed by alpha to coverage.
static func code_of(coverage: bool) -> String:
	var code := CODE.replace("JITTER", "%.2f" % NEAR_JITTER)
	if coverage:
		code = code.replace("cull_disabled;", "cull_disabled, alpha_to_coverage;")
	return code.replace("CUT\n", (COVERAGE_CUT if coverage else CUT) + "\n")


## Switches the shader for MSAA on or off, as the other cut-out shaders switch ([method TerrainMaterial.use_coverage]).
static func use_coverage(on: bool) -> void:
	if _shader != null:
		_shader.code = code_of(on)


## The arrays of `model` made ahead on a worker.
static func prepare(model: String) -> void:
	if TreeSpecies.VARIANTS.has(model):
		FoliageShapes.packed_of(model)


## The mesh of `model`, or null for a model with none. Main thread only.
static func mesh_of(model: String) -> ArrayMesh:
	if _meshes.has(model):
		return _meshes[model]
	if not TreeSpecies.VARIANTS.has(model):
		return null
	var packed := FoliageShapes.packed_of(model)
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = packed["positions"]
	arrays[Mesh.ARRAY_NORMAL] = packed["normals"]
	arrays[Mesh.ARRAY_TEX_UV] = packed["uvs"]
	arrays[Mesh.ARRAY_TEX_UV2] = packed["marks"]
	arrays[Mesh.ARRAY_INDEX] = packed["indices"]
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	mesh.custom_aabb = AABB(Vector3(-1.2, -0.1, -1.2), Vector3(2.4, 1.2, 2.4))
	_meshes[model] = mesh
	return mesh


## The material of `model`'s trees, or null for a model with none. Main thread only.
static func material_of(model: String) -> ShaderMaterial:
	if _materials.has(model):
		return _materials[model]
	if not TreeSpecies.VARIANTS.has(model):
		return null
	if _shader == null:
		_shader = Shader.new()
		_shader.code = code_of(TerrainMaterial.coverage_on())
	var material := _material(model, _shader)
	material.set_shader_parameter("sway_m", _sway_m)
	_materials[model] = material
	_give_far(material)
	return material


## The material the far pictures are taken with: the same shader without light, always the near shape.
static func sitter_material(model: String) -> ShaderMaterial:
	var shader := Shader.new()
	shader.code = code_of(false).replace("cull_disabled;", "cull_disabled, unshaded;").replace("toned(vec3 leaf) {", "toned(vec3 leaf) {\n\treturn leaf;")
	return _material(model, shader)


static func _material(model: String, shader: Shader) -> ShaderMaterial:
	if not _vertices.has(model):
		_vertices[model] = ImageTexture.create_from_image(FoliageShapes.packed_of(model)["image"])
	var material := ShaderMaterial.new()
	material.shader = shader
	material.set_shader_parameter("albedo_colour", ContextMaterials.TREE_COLOURS[model])
	material.set_shader_parameter("select_colour", ContextMaterials.SELECT_COLOUR)
	material.set_shader_parameter("tree_vertices", _vertices[model])
	material.set_shader_parameter("leaves", FoliagePictures.leaves())
	material.set_shader_parameter("variant_count", TreeModels.variant_count(model))
	material.set_shader_parameter("first_cell", FoliagePictures.first_cell(model))
	material.set_shader_parameter("far_rows", float(FoliagePictures.rows()))
	material.set_shader_parameter("nominal_ratio", FoliagePictures.NOMINAL_RATIO[model])
	material.set_shader_parameter("frame", FoliagePictures.FRAME_OF[model])
	return material


## Lets the trees turn into their pictures from now on.
static func use_far_pictures(pictures: ImageTexture) -> void:
	_far = pictures
	for material: ShaderMaterial in _materials.values():
		_give_far(material)


## Sets the distance the trees turn into their pictures at.
static func set_near(near_m: float) -> void:
	if near_m == _near_m:
		return
	_near_m = near_m
	for material: ShaderMaterial in _materials.values():
		_give_far(material)


static func near_m() -> float:
	return _near_m


static func set_sway(reach: float) -> void:
	_sway_m = reach
	for material: ShaderMaterial in _materials.values():
		material.set_shader_parameter("sway_m", reach)


static func _give_far(material: ShaderMaterial) -> void:
	material.set_shader_parameter("far_pictures", _far)
	material.set_shader_parameter("near_m", _near_m if _far != null else 0.0)

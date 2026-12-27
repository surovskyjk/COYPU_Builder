class_name XrTableCutShaders
extends RefCounted
## The shader variants that end what they draw at the table's edge (T-340; the comparison of the ways to cut is in its specification).
##
## [method variant_of] gives a spatial shader with one test in its `fragment()`, after all it reads from textures (whose detail a pixel dropped
## before would spoil for its neighbours at the edge): a pixel whose place in the room lies outside
## the table's rectangle, or farther from its middle than the drawing distance, is discarded. The test also runs in the shadow pass, so
## what is cut casts no shadow. A shader drawn with alpha to coverage gets a soft edge one pixel wide. [method standard] makes the same for
## a [BaseMaterial3D], whose own shader the engine does not hand out: a shader of the properties such materials use here, and a material
## with their values. A [ShaderMaterial] gets a twin with the variant of its shader ([method twin_of]); no material is changed itself, since
## it may be drawn elsewhere too.
##
## Where the table is comes from two global parameters ([method place]), so no material is written while the model moves.

const PLACE_PARAM := &"coypu_table_place"
const SIZE_PARAM := &"coypu_table_size"
## Half a side of a table without an edge: the circle of the drawing distance alone cuts.
const NO_EDGE_M := 1.0e6
## On a twin: the values it was given last, which are compared at once.
const _TAKEN := &"coypu_taken"
const _STANDARD_PARAMS: Array[StringName] = [
	&"albedo", &"metallic", &"roughness", &"specular", &"uv1_scale", &"uv1_offset", &"albedo_texture", &"roughness_texture", &"metallic_texture",
	&"normal_texture", &"normal_scale", &"emission", &"emission_energy", &"emission_texture", &"scissor", &"grow_m", &"point_size",
]

const _TEST := """
global uniform vec4 coypu_table_place;  // the middle of the table (x, z), and the way of its long side (x, z)
global uniform vec4 coypu_table_size;  // half its sides, and the circle the model ends in

// How far a drawn place lies inside the cut, in metres of the room.
float coypu_inside_table(vec3 drawn) {
	vec2 off = drawn.xz - coypu_table_place.xy;
	vec2 way = coypu_table_place.zw;
	vec2 at = abs(vec2(dot(off, way), dot(off, vec2(-way.y, way.x))));
	return min(min(coypu_table_size.x - at.x, coypu_table_size.y - at.y), coypu_table_size.z - length(off));
}

"""
const _START := """
	float coypu_inside = coypu_inside_table((INV_VIEW_MATRIX * vec4(VERTEX, 1.0)).xyz);
	float coypu_edge = max(fwidth(coypu_inside), 1e-6);
"""
const _DISCARD := """
	if (coypu_inside < %s) {
		discard;
	}
"""
const _SOFT_END := "	ALPHA *= clamp(coypu_inside / coypu_edge + 0.5, 0.0, 1.0);\n"

static var _registered := false
static var _variants := {}  # shader's instance id -> its variant
static var _names := {}  # shader's instance id -> the names of its parameters
static var _standard := {}  # the key of a standard material's shader -> Shader
static var _place := Vector4.ZERO
static var _size := Vector4.ZERO


static func register() -> void:
	if _registered:
		return
	_registered = true
	RenderingServer.global_shader_parameter_add(PLACE_PARAM, RenderingServer.GLOBAL_VAR_TYPE_VEC4, _place)
	RenderingServer.global_shader_parameter_add(SIZE_PARAM, RenderingServer.GLOBAL_VAR_TYPE_VEC4, _size)


## The table's middle is at `middle` in the room, its long side runs along `way` (a unit vector in plan), and what lies outside `half` (half
## its sides) or beyond `radius_m` is cut.
static func place(middle: Vector3, way: Vector2, half: Vector2, radius_m: float) -> void:
	register()
	var at := Vector4(middle.x, middle.z, way.x, way.y)
	var sides := Vector4(half.x, half.y, radius_m, 0.0)
	if at != _place:
		_place = at
		RenderingServer.global_shader_parameter_set(PLACE_PARAM, at)
	if sides != _size:
		_size = sides
		RenderingServer.global_shader_parameter_set(SIZE_PARAM, sides)


## Makes the shader that a twin of `source` needs, unless there is one, and lets the renderer's threads compile it. Returns whether it made
## one. A material that first draws with it a few frames later waits for nothing.
static func prepare(source: Material) -> bool:
	if source is BaseMaterial3D:
		var before := _standard.size()
		_standard_shader(source).get_rid()
		return _standard.size() > before
	var own := (source as ShaderMaterial).shader if source is ShaderMaterial else null
	if own == null or _variants.has(own.get_instance_id()) or own.get_mode() != Shader.MODE_SPATIAL:
		return false
	variant_of(own).get_rid()
	return true


## The variant of `shader` with the cut, made once and kept; it follows a change of the shader's code.
static func variant_of(shader: Shader) -> Shader:
	var id := shader.get_instance_id()
	if not _variants.has(id):
		register()
		var made := Shader.new()
		_variants[id] = made
		_write(made, shader)
		shader.changed.connect(_rewrite.bind(id))
	return _variants[id]


static func _rewrite(id: int) -> void:
	_names.erase(id)
	_write(_variants[id], instance_from_id(id) as Shader)


static func _write(variant: Shader, shader: Shader) -> void:
	var code := with_cut(shader.code, shader.resource_path.get_base_dir())
	if variant.code != code:
		variant.code = code


## `code` with the cut in its `fragment()`. An include beside the shader is named by its whole path from `folder`: the variant has none.
static func with_cut(code: String, folder: String = "") -> String:
	var out := code
	if not folder.is_empty():
		var beside := RegEx.create_from_string("#include\\s+\"(?!res://)([^\"]+)\"")
		out = beside.sub(out, "#include \"%s/$1\"" % folder, true)
	var soft := out.contains("alpha_to_coverage")
	var discarding := _DISCARD % ("-0.5 * coypu_edge" if soft else "0.0")
	var found := RegEx.create_from_string("(?m)^void\\s+fragment\\s*\\(\\s*\\)\\s*\\{").search(out)
	if found == null:
		return out + "\n" + _TEST + "void fragment() {" + _START + discarding + "}\n"
	var close := _closing(out, found.get_end())
	var body := out.substr(found.get_end(), close - found.get_end())
	var leaves := RegEx.create_from_string("\\breturn\\b").search(body) != null
	if soft:
		body += _SOFT_END
	body = discarding + body if leaves else body + discarding
	return out.substr(0, found.get_start()) + _TEST + found.get_string() + _START + body + out.substr(close)


## Where the brace closes that was opened just before `from`.
static func _closing(code: String, from: int) -> int:
	var depth := 1
	for index in range(from, code.length()):
		var mark := code[index]
		if mark == "{":
			depth += 1
		elif mark == "}":
			depth -= 1
			if depth == 0:
				return index
	return code.length()


## The material with the cut to draw in the place of `source`, or null for one that has none. [method take_values] takes its values again.
static func twin_of(source: Material) -> ShaderMaterial:
	if source is BaseMaterial3D:
		return standard(source)
	var own := (source as ShaderMaterial).shader if source is ShaderMaterial else null
	if own == null or own.get_mode() != Shader.MODE_SPATIAL:
		return null
	var made := ShaderMaterial.new()
	take_values(source, made)
	return made


## Gives the twin `made` what `source` has now; only what differs is written.
static func take_values(source: Material, made: ShaderMaterial) -> void:
	if source is BaseMaterial3D:
		copy_values(source, made)
		return
	var from := source as ShaderMaterial
	if from.shader == null or from.shader.get_mode() != Shader.MODE_SPATIAL:
		return
	var variant := variant_of(from.shader)
	if made.shader != variant:
		made.shader = variant
	if made.render_priority != from.render_priority:
		made.render_priority = from.render_priority
	var names := _names_of(from.shader)
	var values := []
	for param: StringName in names:
		values.append(from.get_shader_parameter(param))
	_give(made, names, values)


## Gives `made` the `values` of the parameters `names`, but those it was given before.
static func _give(made: ShaderMaterial, names: Array, values: Array) -> void:
	if made.has_meta(_TAKEN) and made.get_meta(_TAKEN) == values:
		return
	made.set_meta(_TAKEN, values)
	for index in names.size():
		if made.get_shader_parameter(names[index]) != values[index]:
			made.set_shader_parameter(names[index], values[index])


static func _names_of(shader: Shader) -> Array:
	var id := shader.get_instance_id()
	if not _names.has(id):
		_names[id] = shader.get_shader_uniform_list().map(func(one: Dictionary) -> StringName: return StringName(one["name"]))
	return _names[id]


## A material that draws as `source` does, with the cut. [method copy_values] takes its values over again.
static func standard(source: BaseMaterial3D) -> ShaderMaterial:
	var made := ShaderMaterial.new()
	made.shader = _standard_shader(source)
	copy_values(source, made)
	return made


static func _standard_shader(source: BaseMaterial3D) -> Shader:
	register()
	var code := standard_code(source)
	if not _standard.has(code):
		var shader := Shader.new()
		shader.code = with_cut(code)
		_standard[code] = shader
	return _standard[code]


## The shader of a standard material with the properties `source` uses, without the cut.
static func standard_code(source: BaseMaterial3D) -> String:
	var modes: Array[String] = [["blend_mix", "blend_add", "blend_sub", "blend_mul", "blend_premul_alpha"][source.blend_mode],
		["cull_back", "cull_front", "cull_disabled"][source.cull_mode], ["depth_draw_opaque", "depth_draw_always", "depth_draw_never"][source.depth_draw_mode]]
	if source.shading_mode == BaseMaterial3D.SHADING_MODE_UNSHADED:
		modes.append("unshaded")
	if source.no_depth_test:
		modes.append("depth_test_disabled")
	if source.disable_receive_shadows:
		modes.append("shadows_disabled")
	var sampling := ("filter_nearest" if source.texture_filter == BaseMaterial3D.TEXTURE_FILTER_NEAREST else "filter_linear_mipmap_anisotropic") \
		+ (", repeat_enable" if source.texture_repeat else ", repeat_disable")
	var head := "shader_type spatial;\nrender_mode %s;\nuniform vec4 albedo : source_color;\nuniform float metallic;\nuniform float roughness;\nuniform float specular;\nuniform vec3 uv1_scale;\nuniform vec3 uv1_offset;\n" % ", ".join(modes)
	var vertex := "	UV = UV * uv1_scale.xy + uv1_offset.xy;\n"
	var fragment := "	vec4 colour = albedo;\n"
	if source.albedo_texture != null:
		head += "uniform sampler2D albedo_texture : source_color, %s;\n" % sampling
		fragment += "	colour *= texture(albedo_texture, UV);\n"
	if source.vertex_color_use_as_albedo:
		fragment += "	colour *= COLOR;\n"
		if source.vertex_color_is_srgb:
			vertex += "	COLOR.rgb = mix(pow((COLOR.rgb + 0.055) / 1.055, vec3(2.4)), COLOR.rgb / 12.92, lessThan(COLOR.rgb, vec3(0.04045)));\n"
	fragment += "	ALBEDO = colour.rgb;\n"
	if source.shading_mode != BaseMaterial3D.SHADING_MODE_UNSHADED:
		fragment += "	METALLIC = metallic;\n	ROUGHNESS = roughness;\n	SPECULAR = specular;\n"
		if source.roughness_texture != null:
			head += "uniform sampler2D roughness_texture : %s;\n" % sampling
			fragment += "	ROUGHNESS *= texture(roughness_texture, UV).%s;\n" % _channel(source.roughness_texture_channel)
		if source.metallic_texture != null:
			head += "uniform sampler2D metallic_texture : %s;\n" % sampling
			fragment += "	METALLIC *= texture(metallic_texture, UV).%s;\n" % _channel(source.metallic_texture_channel)
		if source.normal_enabled and source.normal_texture != null:
			head += "uniform sampler2D normal_texture : hint_normal, %s;\nuniform float normal_scale;\n" % sampling
			fragment += "	NORMAL_MAP = texture(normal_texture, UV).rgb;\n	NORMAL_MAP_DEPTH = normal_scale;\n"
	if source.emission_enabled:
		head += "uniform vec4 emission : source_color;\nuniform float emission_energy;\n"
		if source.emission_texture != null:
			head += "uniform sampler2D emission_texture : source_color, %s;\n" % sampling
			fragment += "	EMISSION = (emission.rgb %s texture(emission_texture, UV).rgb) * emission_energy;\n" % ("+" if source.emission_operator == BaseMaterial3D.EMISSION_OP_ADD else "*")
		else:
			fragment += "	EMISSION = emission.rgb * emission_energy;\n"
	match source.transparency:
		BaseMaterial3D.TRANSPARENCY_ALPHA, BaseMaterial3D.TRANSPARENCY_ALPHA_DEPTH_PRE_PASS:
			fragment += "	ALPHA = colour.a;\n"
		BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR:
			head += "uniform float scissor;\n"
			fragment += "	ALPHA = colour.a;\n	ALPHA_SCISSOR_THRESHOLD = scissor;\n"
		BaseMaterial3D.TRANSPARENCY_ALPHA_HASH:
			fragment += "	ALPHA = colour.a;\n	ALPHA_HASH_SCALE = 1.0;\n"
	if source.grow:
		head += "uniform float grow_m;\n"
		vertex += "	VERTEX += NORMAL * grow_m;\n"
	if source.use_point_size:
		head += "uniform float point_size;\n"
		vertex += "	POINT_SIZE = point_size;\n"
	if source.billboard_mode == BaseMaterial3D.BILLBOARD_ENABLED:
		vertex += "	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3])" \
			+ " * mat4(vec4(length(MODEL_MATRIX[0].xyz), 0.0, 0.0, 0.0), vec4(0.0, length(MODEL_MATRIX[1].xyz), 0.0, 0.0), vec4(0.0, 0.0, length(MODEL_MATRIX[2].xyz), 0.0), vec4(0.0, 0.0, 0.0, 1.0));\n"
	return "%s\nvoid vertex() {\n%s}\n\nvoid fragment() {\n%s}\n" % [head, vertex, fragment]


static func _channel(channel: BaseMaterial3D.TextureChannel) -> String:
	return ["r", "g", "b", "a", "r"][channel]


## Gives `made` the values `source` has now.
static func copy_values(source: BaseMaterial3D, made: ShaderMaterial) -> void:
	made.render_priority = source.render_priority
	_give(made, _STANDARD_PARAMS, [
		source.albedo_color, source.metallic, source.roughness, source.metallic_specular, source.uv1_scale, source.uv1_offset,
		source.albedo_texture, source.roughness_texture, source.metallic_texture, source.normal_texture, source.normal_scale, source.emission,
		source.emission_energy_multiplier, source.emission_texture, source.alpha_scissor_threshold, source.grow_amount, source.point_size,
	])

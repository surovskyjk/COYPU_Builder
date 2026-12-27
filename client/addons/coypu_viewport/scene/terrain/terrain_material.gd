class_name TerrainMaterial
extends ShaderMaterial
## Draped imagery for one terrain display tile (T-135, Part B): the tile's JPEG as albedo, its alpha blob (when
## some pixel is transparent) as a discard mask, and its source-index map as the source-boundary overlay. The
## shader is written here, not in a `.gdshader` file, and compiled once for every tile.
##
## Decoding is a worker job ([method decode_job]): `Image.load_jpg_from_buffer` runs off the main thread, and
## the textures are made from the decoded images on the main thread by [method for_images]. Nothing here touches
## the scene tree.
##
## Uniforms:
## - `albedo_tex`: the 512 x 512 imagery, row 0 north, so UV (0, 0) is the north-west corner. The JPEG is
##   decoded as stored, no colour conversion.
## - `alpha_tex` and `has_alpha`: the R8 alpha image, set only when the tile has transparent pixels. Texels under
##   0.5 are discarded, not blended, so an unimaged strip shows the scene behind it.
## - `source_tex`: the terrain tile's 129 x 129 source index (R8, 255 = none), nearest filtered. Sample `(uv * 128 +
##   0.5) / 129` puts a vertex at the centre of its texel, so the boundaries fall between height samples.
## - `show_boundaries`, `boundary_tint` (0.10) and `line_colour`: the overlay. Where a source index differs from
##   the one a pixel away (one screen pixel either side, from the derivatives), the pixel takes `line_colour`,
##   which gives a line about two pixels wide. Elsewhere each source's tint is mixed in at `boundary_tint`.
## - `palette_tex`: the overlay palette ([method palette_texture]), set by every material. The tint of index `i` is
##   the palette's pixel `i`, read as sRGB, so the tint on screen is the colour [method overlay_colour] gives.
##
## Overlay colours: source index `i` is the hue `fract(i * 0.618034)` (the golden ratio, so neighbouring indices
## differ widely) at saturation 0.55 and value 0.9, quantised to 8 bits per channel by [method overlay_colour]. The
## shader never computes them: the palette image holds them, and the Data sources swatches read the same function,
## so the two cannot drift apart. The line is [constant LINE_COLOUR] (white). Index 255 ("none") is never tinted.

const IMAGE_SIZE := 512
const SOURCE_SIZE := 129
const BOUNDARY_TINT := 0.10
const LINE_COLOUR := Color(1.0, 1.0, 1.0)
const HUE_STEP := 0.618034
const OVERLAY_SATURATION := 0.55
const OVERLAY_VALUE := 0.9
const NONE_INDEX := 255
## The width of the overlay palette: one pixel per source index, and the pixel of [constant NONE_INDEX] is never read.
const PALETTE_SIZE := 256
## The placeholder colour of the neutral tile material (see TerrainTile.neutral_material), for a tile whose
## boundaries show without imagery.
const NEUTRAL_COLOUR := Color(0.46, 0.52, 0.44)
## The terrain's grey in Diagnostics (T-144 C review item 4): its luminance times this. The shaders carry the same 0.45 literal.
const DIAGNOSTICS_DIM := 0.45

## The see-through zone of X-ray (T-144 B), shared by every terrain shader and the sleepers. The four global uniforms are set by
## `main.gd` once a frame (`xray_on`, `xray_focus`, `xray_radius`) and on a change (`terrain_opacity`, declared by the terrain shaders). The
## zone is horizontal, in world space: outside 0.75 of the radius the terrain is whole, inside it is 0.25, and it rises across the outer
## quarter. Off, it is 1 everywhere. The function returns 1 when `xray_on` is false, so a shot in any other mode is unchanged.
const XRAY_CODE := """
#include "res://addons/coypu_viewport/view_looks/drawn_place.gdshaderinc"
global uniform bool xray_on;
global uniform vec3 xray_focus;
global uniform float xray_radius;

float xray_zone(vec3 drawn) {
	if (!xray_on) {
		return 1.0;
	}
	float d = length(world_place(drawn).xz - xray_focus.xz);
	return mix(0.25, 1.0, smoothstep(0.75 * xray_radius, xray_radius, d));
}
"""

## The presentation and VR looks' ground (T-234, T-277, T-318): grassland where it lies flat ([GroundImage]) and bare earth where it is steep,
## from patterns made in code, so no texture file is needed. `facing` is the world normal, and `footprint` a pixel's size on the ground. The global
## `coypu_presentation_ground` is 1 in the presentation and VR looks. The undraped material draws it; the draped one draws it where its only
## imagery is the shaded relief (see [method relief_only_of]), so a real orthophoto keeps its photo.
const GROUND_CODE := """
global uniform float coypu_presentation_ground;

#include "res://addons/coypu_viewport/view_looks/surface_patterns.gdshaderinc"
#include "res://addons/coypu_viewport/view_looks/grassland.gdshaderinc"

// The ground's own normal, but the drawn face's where that is far steeper: a tile's skirt hangs from its edge with the edge's normals.
vec3 ground_facing(vec3 normal, vec3 across, vec3 down) {
	vec3 face = face_of(across, down, normal);
	return abs(face.y) < 0.5 * abs(normal.y) ? face : normal;
}

vec3 ground_colour(vec3 world, vec3 facing, float footprint) {
	vec3 place = world + coypu_world_shift;
	float ragged = 0.16 * (plane_noise(place.xz * 0.8).x - 0.5);
	float bare = 1.0 - smoothstep(0.70, 0.82, abs(facing.y) + ragged);
	vec3 colour = grassland(world.xz, abs(facing.y)) * (1.0 - bare);  // outside any branch: it reads an image by its derivatives
	if (bare > 0.0) {
		vec3 u;
		vec3 v;
		colour += pow(vec3(0.46, 0.38, 0.28), vec3(2.2)) * earth(surface_plane(place, facing, u, v), footprint) * bare;
	}
	return colour;
}
"""

const SHADER_CODE := """
shader_type spatial;
render_mode depth_draw_opaque;

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap, repeat_disable;
uniform bool relief_only = false;
uniform sampler2D alpha_tex : filter_linear, repeat_disable;
uniform bool has_alpha = false;
uniform sampler2D source_tex : filter_nearest, repeat_disable;
uniform bool show_boundaries = false;
uniform float boundary_tint = 0.1;
uniform vec3 line_colour = vec3(1.0, 1.0, 1.0);
uniform sampler2D palette_tex : source_color, filter_nearest, repeat_disable;
global uniform float terrain_opacity;
global uniform bool diagnostics_on;
""" + XRAY_CODE + GROUND_CODE + """

float index_at(vec2 uv) {
	return floor(texture(source_tex, (uv * 128.0 + 0.5) / 129.0).r * 255.0 + 0.5);
}

void fragment() {
	// The derivatives come before the discard: after it, in non-uniform flow, they are undefined for the pixels that stay.
	vec2 dx = dFdx(UV);
	vec2 dy = dFdy(UV);
	float footprint = length(fwidth(VERTEX)) * coypu_metres_per_drawn;
	vec3 drawn = (INV_VIEW_MATRIX * vec4(VERTEX, 1.0)).xyz;
	vec3 place = world_place(drawn);
	vec3 facing = ground_facing(normalize(world_way((INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz)), dFdx(place), dFdy(place));
	float alpha = texture(alpha_tex, UV).r;
	if (has_alpha && alpha < 0.5) {
		discard;
	}
	vec3 colour = texture(albedo_tex, UV).rgb;
	// The shaded relief is no photo: the presentation look draws the grass family over it (T-234).
	if (relief_only && coypu_presentation_ground > 0.5 && !diagnostics_on) {
		colour = ground_colour(place, facing, footprint);
	}
	if (show_boundaries) {
		float here = index_at(UV);
		bool edge = index_at(UV + dx) != here || index_at(UV - dx) != here
			|| index_at(UV + dy) != here || index_at(UV - dy) != here;
		if (here < 254.5) {
			vec3 tint = texelFetch(palette_tex, ivec2(int(here), 0), 0).rgb;
			colour = mix(colour, tint, boundary_tint);
		}
		if (edge) {
			colour = line_colour;
		}
	}
	if (diagnostics_on) {
		colour = vec3(dot(colour, vec3(0.2126, 0.7152, 0.0722)) * 0.45);
	}
	ALBEDO = colour;
	ROUGHNESS = 1.0;
	// Alpha hash, not blending (T-144 B, ADR 0011): the layer's opacity times the x-ray zone, dithered; depth is written as for an opaque surface.
	ALPHA = terrain_opacity * xray_zone(drawn);
	ALPHA_HASH_SCALE = 1.0;
}
"""

## The undraped look (T-144 B): the neutral colour, with the same opacity and x-ray zone as the imagery, so every terrain material fades alike.
const NEUTRAL_SHADER_CODE := """
shader_type spatial;
render_mode depth_draw_opaque;

uniform vec3 neutral_colour;
global uniform float terrain_opacity;
global uniform bool diagnostics_on;
""" + XRAY_CODE + GROUND_CODE + """

void fragment() {
	vec3 drawn = (INV_VIEW_MATRIX * vec4(VERTEX, 1.0)).xyz;
	vec3 world = world_place(drawn);
	vec3 base = neutral_colour;
	if (diagnostics_on) {
		base = vec3(dot(base, vec3(0.2126, 0.7152, 0.0722)) * 0.45);
	} else if (coypu_presentation_ground > 0.5) {
		vec3 facing = ground_facing(normalize(world_way((INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz)), dFdx(world), dFdy(world));
		base = ground_colour(world, facing, length(fwidth(VERTEX)) * coypu_metres_per_drawn);
	}
	ALBEDO = base;
	ROUGHNESS = 1.0;
	ALPHA = terrain_opacity * xray_zone(drawn);
	ALPHA_HASH_SCALE = 1.0;
}
"""

static var _shader: Shader
static var _neutral_shader: Shader
static var _palette: ImageTexture
## Whether the see-through shaders take alpha-to-coverage (MSAA on) rather than alpha hash (MSAA off), T-144 B review item 3.
static var _coverage := false


## The shader code of one flavour (T-144 B review item 3, ADR 0011 amended, F87). With `coverage` (MSAA on) every see-through
## shader draws depth always, with alpha-to-coverage, and writes ALPHA only; without it, the code keeps its ALPHA_HASH_SCALE and its
## own depth mode. Under coverage a see-through shader that kept `depth_draw_opaque` lost depth on the covered samples, so water in
## front of the sleepers hid them at MSAA 4 (F87); `depth_draw_always` makes the covered samples write depth, whatever the code's mode.
## Both flavours are alpha-tested, never blended.
static func flavour(code: String, coverage: bool) -> String:
	if not coverage:
		return code
	var out := code.replace("render_mode depth_draw_opaque;", "render_mode depth_draw_always, alpha_to_coverage;")
	out = out.replace("render_mode depth_draw_always;", "render_mode depth_draw_always, alpha_to_coverage;")
	return out.replace("	ALPHA_HASH_SCALE = 1.0;
", "")


## Switches every see-through terrain shader to the flavour for MSAA on or off (T-144 B review item 3). Changing the code recompiles the
## materials that use it once. Called from `main.gd`'s `apply_render_to`, so the flavour follows the 3D viewport's anti-aliasing.
static func use_coverage(on: bool) -> void:
	if _coverage == on:
		return
	_coverage = on
	if _shader != null:
		_shader.code = flavour(SHADER_CODE, on)
	if _neutral_shader != null:
		_neutral_shader.code = flavour(NEUTRAL_SHADER_CODE, on)


static func coverage_on() -> bool:
	return _coverage


## A colour's linear RGB as a shader uniform (T-144 B review item 1): a `uniform vec3` takes linear values, and the materials this replaces
## took sRGB, so the colours go through [method Color.srgb_to_linear] first.
static func linear_vec3(colour: Color) -> Vector3:
	var linear := colour.srgb_to_linear()
	return Vector3(linear.r, linear.g, linear.b)


## The luminance of a linear colour, the value both terrain shaders mix to when Diagnostics is on (T-144 C): Rec. 709 weights, one grey.
static func luminance_of(linear: Vector3) -> float:
	return linear.dot(Vector3(0.2126, 0.7152, 0.0722))


## The grey the terrain takes in Diagnostics (T-144 C review item 4): the luminance times [constant DIAGNOSTICS_DIM], so the neutral band
## of the overlay stands out against the ground.
static func diagnostics_grey_of(linear: Vector3) -> float:
	return luminance_of(linear) * DIAGNOSTICS_DIM


## The one shader resource every tile material shares.
static func shared_shader() -> Shader:
	if _shader == null:
		_shader = Shader.new()
		_shader.code = flavour(SHADER_CODE, _coverage)
	return _shader


## The CPU twin of the shader's `xray_zone` (T-144 B), for the tests: the alpha of a point `distance_m` from the focus, for a zone of
## `radius_m`. The GPU is not read back under the headless renderer, so the formula is tested here, and the shader text is tested to say the same.
static func xray_zone_at(distance_m: float, radius_m: float) -> float:
	var t := clampf((distance_m - 0.75 * radius_m) / (0.25 * radius_m), 0.0, 1.0)
	return lerpf(0.25, 1.0, t * t * (3.0 - 2.0 * t))


## The one shader resource of the undraped material (T-144 B), shared like [method shared_shader].
static func neutral_shader() -> Shader:
	if _neutral_shader == null:
		_neutral_shader = Shader.new()
		_neutral_shader.code = flavour(NEUTRAL_SHADER_CODE, _coverage)
	return _neutral_shader


## The overlay colour of a source index (255 has none: see [constant NONE_INDEX]). The HSV colour is quantised to 8 bits
## per channel, so the palette image holds it exactly. This is the only place the overlay colours are computed.
static func overlay_colour(index: int) -> Color:
	var hsv := Color.from_hsv(fposmod(index * HUE_STEP, 1.0), OVERLAY_SATURATION, OVERLAY_VALUE)
	return Color8(roundi(hsv.r * 255.0), roundi(hsv.g * 255.0), roundi(hsv.b * 255.0))


## The overlay palette the shader reads: a 256 x 1 RGB8 image whose pixel `i` is [method overlay_colour] of `i`, for
## every index below [constant NONE_INDEX]. Pixel 255 is black and never read. Built once and shared, like
## [method shared_shader]; main thread only.
static func palette_texture() -> ImageTexture:
	if _palette == null:
		var image := Image.create_empty(PALETTE_SIZE, 1, false, Image.FORMAT_RGB8)
		for index in NONE_INDEX:
			image.set_pixel(index, 0, overlay_colour(index))
		_palette = ImageTexture.create_from_image(image)
	return _palette


## Test seam (T-144 A): when true, [method decode_job] leaves the albedo uncompressed, as a build without the compressor does, so a
## test can reach the fallback. Nothing in the application sets it.
static var force_uncompressed := false


## Worker entry point (`WorkerThreadPool`). `job` carries `jpeg` (PackedByteArray), `alpha` (the alpha blob, empty
## when the tile is opaque) and `source_index` (the 129 x 129 blob) in; it receives `albedo` (Image), `alpha_image`
## (Image or null), `source_image` (Image), `compressed` (true when the albedo is BC1, F48; false when it stays RGB8, because
## the build cannot compress it) and `decode_error` (a sentence, or "" when all decoded).
static func decode_job(job: Dictionary) -> void:
	job["decode_error"] = ""
	job["compressed"] = false
	job["alpha_image"] = null
	var jpeg: PackedByteArray = job["jpeg"]
	# The start-of-image marker is checked first: the engine decoder logs its own error for any other bytes.
	if jpeg.size() < 4 or jpeg[0] != 0xFF or jpeg[1] != 0xD8:
		job["decode_error"] = "the imagery tile is not a JPEG"
		return
	var albedo := Image.new()
	if albedo.load_jpg_from_buffer(jpeg) != OK or albedo.get_width() != IMAGE_SIZE or albedo.get_height() != IMAGE_SIZE:
		job["decode_error"] = "the imagery tile is not a %d x %d JPEG" % [IMAGE_SIZE, IMAGE_SIZE]
		return
	albedo.generate_mipmaps()
	var alpha_bytes: PackedByteArray = job["alpha"]
	if not alpha_bytes.is_empty():
		if alpha_bytes.size() != IMAGE_SIZE * IMAGE_SIZE:
			job["decode_error"] = "the imagery alpha blob has %d bytes, not %d" % [alpha_bytes.size(), IMAGE_SIZE * IMAGE_SIZE]
			return
		job["alpha_image"] = Image.create_from_data(IMAGE_SIZE, IMAGE_SIZE, false, Image.FORMAT_R8, alpha_bytes)
	var index_bytes: PackedByteArray = job["source_index"]
	if index_bytes.size() != SOURCE_SIZE * SOURCE_SIZE:
		job["decode_error"] = "the source index blob has %d bytes, not %d" % [index_bytes.size(), SOURCE_SIZE * SOURCE_SIZE]
		return
	# The albedo is compressed only once every blob is known good (T-144 A, review item 7): a rejected job costs no compression.
	job["compressed"] = _compress_albedo(albedo)
	job["albedo"] = albedo
	job["source_image"] = _source_image(index_bytes)


## Test seam (T-144 A, review item 3): when valid, replaces the compressor call. It takes the albedo and returns the [enum Error] that
## [method Image.compress] would. Nothing in the application sets it.
static var compress_seam := Callable()

## Latched by the first refusal (a failed call, or an image that stays uncompressed; T-144 A, review item 3). Later tiles then skip the
## call, so a build without the compressor logs its engine error at most once per process. A test clears it.
static var compressor_refused := false


## The albedo as BC1 (F48), after its mipmaps are made: about 8:1 on video memory against RGB8. Returns whether it is compressed. A
## refused call, or an image that stays uncompressed, is the fallback the field reports once. Worker thread: the latch is one bool, and
## a race on it costs at most one more call.
##
## It compresses on the processor: `project.godot` turns `compress_with_gpu` off, and it has to stay off (T-341). The engine's GPU compressor
## is a task on the same worker threads, and lends its thread to other tasks while it waits for a picture. When it lent it to one of these jobs,
## the job waited for the compressor under it on the same thread, for ever, and every later picture with it.
static func _compress_albedo(albedo: Image) -> bool:
	if force_uncompressed or compressor_refused:
		return false
	var error: int = compress_seam.call(albedo) if compress_seam.is_valid() else albedo.compress(Image.COMPRESS_S3TC, Image.COMPRESS_SOURCE_SRGB)
	var compressed := error == OK and albedo.is_compressed()
	if not compressed:
		compressor_refused = true
	return compressed


## The source-index `Image` of a tile: the 129 x 129 blob, flipped once here. The heights are row 0 south and the image
## row 0 north, so the flip makes the map share the albedo's UV. Both the draped and the boundary-only material use it.
static func _source_image(index_bytes: PackedByteArray) -> Image:
	var source := Image.create_from_data(SOURCE_SIZE, SOURCE_SIZE, false, Image.FORMAT_R8, index_bytes)
	source.flip_y()
	return source


## Main thread only: the material for decoded images. `alpha` is null for an opaque tile, which leaves the
## `alpha_tex` parameter unset.
static func for_images(albedo: Image, alpha: Image, source: Image) -> TerrainMaterial:
	var material := TerrainMaterial.new()
	material.shader = shared_shader()
	material.set_shader_parameter("albedo_tex", ImageTexture.create_from_image(albedo))
	material.set_shader_parameter("source_tex", ImageTexture.create_from_image(source))
	material.set_shader_parameter("has_alpha", alpha != null)
	if alpha != null:
		material.set_shader_parameter("alpha_tex", ImageTexture.create_from_image(alpha))
	material.set_shader_parameter("boundary_tint", BOUNDARY_TINT)
	material.set_shader_parameter("line_colour", Vector3(LINE_COLOUR.r, LINE_COLOUR.g, LINE_COLOUR.b))
	material.set_shader_parameter("palette_tex", palette_texture())
	material.set_shader_parameter("show_boundaries", false)
	return material


## Main thread only: a material with no imagery, for a tile whose source boundaries are drawn while no imagery is
## shown. Its albedo is one flat neutral texel (the placeholder's colour), and its source map is the tile's own, made
## by [method _source_image] as in [method decode_job], with the overlay on.
static func for_boundaries(index_bytes: PackedByteArray) -> TerrainMaterial:
	var source := _source_image(index_bytes)
	var neutral := Image.create_empty(1, 1, false, Image.FORMAT_RGB8)
	neutral.fill(NEUTRAL_COLOUR)
	var material := for_images(neutral, null, source)
	material.set_boundaries(true)
	return material


func set_boundaries(on: bool) -> void:
	set_shader_parameter("show_boundaries", on)


## Whether the tile's imagery is the shaded relief alone (T-234): the presentation look then draws the grass family over it. A tile
## with a real imagery source keeps its photo, so `ids` counts only when every source that won a pixel is the relief.
static func relief_only_of(ids: PackedStringArray) -> bool:
	if ids.is_empty():
		return false
	for source_id in ids:
		if source_id != TerrainField.RELIEF_SOURCE:
			return false
	return true


func set_relief_only(on: bool) -> void:
	set_shader_parameter("relief_only", on)


func boundaries_on() -> bool:
	return bool(get_shader_parameter("show_boundaries"))


func has_alpha() -> bool:
	return bool(get_shader_parameter("has_alpha"))

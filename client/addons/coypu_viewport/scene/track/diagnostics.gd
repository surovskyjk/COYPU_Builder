class_name TrackDiagnostics
extends RefCounted
## Track diagnostics (T-144 C): curvature, cant and gradient drawn on the rails and the ballast as a colour ramp over the line's own
## range, or as limit bands against the limits the user sets. The baked frame table's three columns go into one float texture, one
## table row per texel: row `i` at `(i % 4096, i / 4096)`. The client computes nothing new (ADR 0007).
##
## The table is not uniform: key stations and the chord-refined curves add rows (backend `domain/sampling.py: bake_stations`), so a
## station cannot be turned into a row by a formula. The texture therefore carries the station in its alpha channel, and the shader
## finds the row by a binary search over it. [method row_at] and [method value_at] are the CPU twins of that search and interpolation,
## so the tests check the same arithmetic the GPU runs (the headless renderer cannot read the GPU back).

const ROW_WIDTH := 4096
const PALETTE_WIDTH := 256
const LIMIT_BAND_LOW := 0.8
const LIMIT_BAND_HIGH := 1.0

## The quantities in the order the shader's `quantity` uniform numbers them, and the channel each one takes from the texel.
const QUANTITY_INDEX := {ViewState.CURVATURE: 0, ViewState.CANT: 1, ViewState.GRADIENT: 2}

## The palette's ends. Curvature is blue where κ < 0 and red where κ > 0 (the spec's sign rule; the legend names the sides by the
## docs' convention, κ > 0 a left turn).
const CURVATURE_NEGATIVE := Color(0.13, 0.36, 0.84)
const CURVATURE_POSITIVE := Color(0.84, 0.16, 0.13)
const CANT_LIGHT := Color(0.97, 0.94, 0.80)
const CANT_DARK := Color(0.36, 0.08, 0.22)
const GRADIENT_FALLING := Color(0.18, 0.56, 0.28)
const GRADIENT_RISING := Color(0.55, 0.36, 0.17)
const ZERO_COLOUR := Color(1.0, 1.0, 1.0)

const NEUTRAL_COLOUR := Color(0.62, 0.64, 0.66)
const AMBER_COLOUR := Color(0.95, 0.62, 0.10)
const OVER_COLOUR := Color(0.84, 0.12, 0.10)

## The overlay (T-144 C review item 1): the track is drawn in the alpha pass at alpha 1 with the depth test off, so it shows through the
## terrain everywhere, in exactly the palette colours. The vertex stage widens each vertex along its horizontal normal by half of
## MIN_WIDTH_PX at its depth, so a rail stays at least that wide on the screen. Per eye, with no post effect (ADR 0011).
const MIN_WIDTH_PX := 2.5
const RENDER_PRIORITY := 127

const SHADER_CODE := """
shader_type spatial;
render_mode unshaded, blend_mix, depth_test_disabled;

uniform sampler2D data_tex : filter_nearest, repeat_disable;
uniform sampler2D palette_tex : source_color, filter_linear, repeat_disable;
uniform int row_count = 1;
uniform int quantity = 0;
uniform int scale_mode = 0;
uniform float extent = 1.0;
uniform float limit_value = 0.0;
uniform vec3 band_neutral = vec3(0.5);
uniform vec3 band_amber = vec3(1.0, 0.5, 0.0);
uniform vec3 band_over = vec3(1.0, 0.0, 0.0);
uniform float min_width_px = 2.5;

void vertex() {
	float depth = -(MODELVIEW_MATRIX * vec4(VERTEX, 1.0)).z;
	float metres_per_px = 2.0 * depth / (abs(PROJECTION_MATRIX[1][1]) * VIEWPORT_SIZE.y);
	vec2 lateral = NORMAL.xz;
	float len = length(lateral);
	if (len > 0.05) {
		VERTEX.xz += lateral / len * (0.5 * min_width_px * metres_per_px);
	}
}

vec4 texel_at(int row) {
	return texelFetch(data_tex, ivec2(row % 4096, row / 4096), 0);
}

int row_at(float station) {
	int lo = 0;
	int hi = row_count - 1;
	for (int k = 0; k < 24; k++) {
		if (lo >= hi) {
			break;
		}
		int mid = (lo + hi + 1) / 2;
		if (texel_at(mid).a <= station) {
			lo = mid;
		} else {
			hi = mid - 1;
		}
	}
	return lo;
}

vec3 values_at(float station) {
	float first = texel_at(0).a;
	float last = texel_at(row_count - 1).a;
	float s = clamp(station, first, last);
	int lo = row_at(s);
	vec4 a = texel_at(lo);
	if (lo >= row_count - 1) {
		return a.rgb;
	}
	vec4 b = texel_at(lo + 1);
	float span = b.a - a.a;
	float t = span > 0.0 ? (s - a.a) / span : 0.0;
	return mix(a.rgb, b.rgb, t);
}

float pick(vec3 v) {
	if (quantity == 0) {
		return v.r;
	}
	if (quantity == 1) {
		return v.g;
	}
	return v.b;
}

void fragment() {
	float v = pick(values_at(UV.y));
	vec3 colour;
	if (scale_mode == 1) {
		float ratio = limit_value > 0.0 ? abs(v) / limit_value : 0.0;
		if (ratio < 0.8) {
			colour = band_neutral;
		} else if (ratio <= 1.0) {
			colour = band_amber;
		} else {
			colour = band_over;
		}
	} else {
		float t = extent > 0.0 ? clamp(v / extent, -1.0, 1.0) : 0.0;
		float u = quantity == 1 ? abs(t) : 0.5 + 0.5 * t;
		colour = texture(palette_tex, vec2(u, (float(quantity) + 0.5) / 3.0)).rgb;
	}
	ALBEDO = colour;
	ALPHA = 1.0;
}
"""

static var _shader: Shader
static var _palette: ImageTexture
static var _material: ShaderMaterial
static var _material_source := 0


## The shader resource, shared by every diagnostics material.
static func shader() -> Shader:
	if _shader == null:
		_shader = Shader.new()
		_shader.code = SHADER_CODE
	return _shader


## The texture of one alignment: `FORMAT_RGBAF`, 4096 texels wide, one row per table row. R is curvature (1/m), G is cant (mm),
## B is gradient (dimensionless), A is the station (m), which the shader searches.
static func pack(table: AlignmentTable) -> Image:
	var stations := table.stations()
	var n := stations.size()
	var height := maxi(1, ceili(float(n) / ROW_WIDTH))
	var curvature := table.curvature_column()
	var cant := table.cant_mm_column()
	var gradient := table.gradient_column()
	var data := PackedFloat32Array()
	data.resize(ROW_WIDTH * height * 4)
	for row in n:
		var base := row * 4
		data[base] = curvature[row] if row < curvature.size() else 0.0
		data[base + 1] = cant[row] if row < cant.size() else 0.0
		data[base + 2] = gradient[row] if row < gradient.size() else 0.0
		data[base + 3] = stations[row]
	return Image.create_from_data(ROW_WIDTH, height, false, Image.FORMAT_RGBAF, data.to_byte_array())


## The texel that holds table row `row`: `(row % 4096, row / 4096)`.
static func texel_of(row: int) -> Vector2i:
	return Vector2i(row % ROW_WIDTH, row / ROW_WIDTH)


## The CPU twin of the shader's `row_at`: the last row whose station is at or below `station`, the station clamped to the table.
static func row_at(image: Image, row_count: int, station: float) -> int:
	var clamped := clampf(station, _station_at(image, 0), _station_at(image, row_count - 1))
	var lo := 0
	var hi := row_count - 1
	while lo < hi:
		var mid := (lo + hi + 1) / 2
		if _station_at(image, mid) <= clamped:
			lo = mid
		else:
			hi = mid - 1
	return lo


## The CPU twin of the shader's `values_at` for one channel (0 R, 1 G, 2 B): linear between the two rows that bracket `station`, as
## [method AlignmentTable.sample] does, and clamped to the first and the last row.
static func value_at(image: Image, row_count: int, station: float, channel: int) -> float:
	var clamped := clampf(station, _station_at(image, 0), _station_at(image, row_count - 1))
	var lo := row_at(image, row_count, clamped)
	var a := _texel(image, lo)
	if lo >= row_count - 1:
		return _component(a, channel)
	var b := _texel(image, lo + 1)
	var span := b.a - a.a
	var t := 0.0 if span <= 0.0 else (clamped - a.a) / span
	return lerpf(_component(a, channel), _component(b, channel), t)


## The colour of one value on the ramp, at `extent` the largest |value| of the line. Curvature is diverging, blue for κ < 0 and red for
## κ > 0, white at 0. Cant runs from light to dark over 0 to `extent`. Gradient diverges, green for falling and brown for rising.
static func ramp_colour(quantity: StringName, value: float, extent: float) -> Color:
	var t := 0.0 if extent <= 0.0 else clampf(value / extent, -1.0, 1.0)
	match quantity:
		ViewState.CANT:
			return CANT_LIGHT.lerp(CANT_DARK, absf(t))
		ViewState.GRADIENT:
			return ZERO_COLOUR.lerp(GRADIENT_FALLING, -t) if t < 0.0 else ZERO_COLOUR.lerp(GRADIENT_RISING, t)
	return ZERO_COLOUR.lerp(CURVATURE_NEGATIVE, -t) if t < 0.0 else ZERO_COLOUR.lerp(CURVATURE_POSITIVE, t)


## The colour of a limit band (T-144 C): neutral below 80 % of the limit, amber from 80 % to 100 %, red above it.
static func band_colour(ratio: float) -> Color:
	if ratio < LIMIT_BAND_LOW:
		return NEUTRAL_COLOUR
	if ratio <= LIMIT_BAND_HIGH:
		return AMBER_COLOUR
	return OVER_COLOUR


## |value| over the limit, or 0 when no limit is set (0 means none, so the band reads neutral).
static func band_ratio(value: float, limit: float) -> float:
	return 0.0 if limit <= 0.0 else absf(value) / limit


## The smallest and the largest value of one column over the whole alignment; (0, 0) for an empty table.
static func range_of(table: AlignmentTable, quantity: StringName) -> Vector2:
	var column := _column(table, quantity)
	if column.is_empty():
		return Vector2.ZERO
	var low := column[0]
	var high := column[0]
	for value in column:
		low = minf(low, value)
		high = maxf(high, value)
	return Vector2(low, high)


## The ramp's half-range: the largest |value| of a range, and 1 when that is 0, so the ramp never divides by zero.
static func extent_of(value_range: Vector2) -> float:
	var extent := maxf(absf(value_range.x), absf(value_range.y))
	return extent if extent > 0.0 else 1.0


## The limit of a quantity, in the quantity's unit, from one mode's limits (T-144 C): curvature as 1/R from the minimum radius, cant in mm,
## gradient as a dimensionless value from ‰. 0 when the limit is not set.
static func limit_for(quantity: StringName, limits: Dictionary) -> float:
	match quantity:
		ViewState.CANT:
			return maxf(float(limits.get("cant_mm", 0.0)), 0.0)
		ViewState.GRADIENT:
			return maxf(float(limits.get("gradient_permille", 0.0)), 0.0) / 1000.0
	var radius := float(limits.get("min_radius_m", 0.0))
	return 1.0 / radius if radius > 0.0 else 0.0


## The palette texture: 256 texels wide and three rows, one row per quantity in [constant QUANTITY_INDEX] order. Texel `j` of a row is
## the ramp colour at `u = (j + 0.5) / 256`: curvature and gradient take `2u − 1` of their extent, cant takes `u`. The shader samples it
## with `source_color`, so the colours are sRGB here and linear in the shader.
static func palette_image() -> Image:
	var image := Image.create(PALETTE_WIDTH, QUANTITY_INDEX.size(), false, Image.FORMAT_RGB8)
	for quantity in QUANTITY_INDEX:
		var row: int = QUANTITY_INDEX[quantity]
		for j in PALETTE_WIDTH:
			var u := (j + 0.5) / PALETTE_WIDTH
			var colour := ramp_colour(quantity, u if quantity == ViewState.CANT else 2.0 * u - 1.0, 1.0)
			image.set_pixel(j, row, colour)
	return image


static func palette_texture() -> ImageTexture:
	if _palette == null:
		_palette = ImageTexture.create_from_image(palette_image())
	return _palette


## The one material of the drawn alignment (cached per table instance): the packed texture, the palette and the band colours. Its
## quantity, scale, extent and limit are set by [method apply].
static func material_for(table: AlignmentTable) -> ShaderMaterial:
	if _material == null or _material_source != table.get_instance_id():
		_material = ShaderMaterial.new()
		_material.shader = shader()
		_material.set_shader_parameter(&"data_tex", ImageTexture.create_from_image(pack(table)))
		_material.set_shader_parameter(&"palette_tex", palette_texture())
		_material.set_shader_parameter(&"row_count", table.stations().size())
		_material.set_shader_parameter(&"band_neutral", TerrainMaterial.linear_vec3(NEUTRAL_COLOUR))
		_material.set_shader_parameter(&"band_amber", TerrainMaterial.linear_vec3(AMBER_COLOUR))
		_material.set_shader_parameter(&"band_over", TerrainMaterial.linear_vec3(OVER_COLOUR))
		_material.set_shader_parameter(&"min_width_px", MIN_WIDTH_PX)
		_material.render_priority = RENDER_PRIORITY
		_material_source = table.get_instance_id()
	return _material


## Sets what the material draws: the quantity, the scale (ramp or limits), the ramp's extent and the limit (0 for none).
static func apply(material: ShaderMaterial, quantity: StringName, scale: StringName, extent: float, limit: float) -> void:
	material.set_shader_parameter(&"quantity", int(QUANTITY_INDEX.get(quantity, 0)))
	material.set_shader_parameter(&"scale_mode", 1 if scale == ViewState.LIMITS else 0)
	material.set_shader_parameter(&"extent", extent)
	material.set_shader_parameter(&"limit_value", limit)


## The drawn alignment's column of one quantity.
static func _column(table: AlignmentTable, quantity: StringName) -> PackedFloat32Array:
	match quantity:
		ViewState.CANT:
			return table.cant_mm_column()
		ViewState.GRADIENT:
			return table.gradient_column()
	return table.curvature_column()


static func _station_at(image: Image, row: int) -> float:
	return _texel(image, row).a


static func _texel(image: Image, row: int) -> Color:
	var at := texel_of(row)
	return image.get_pixel(at.x, at.y)


static func _component(colour: Color, channel: int) -> float:
	match channel:
		0:
			return colour.r
		1:
			return colour.g
	return colour.b

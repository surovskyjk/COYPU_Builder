// A material with images (T-278): one image covers `size_m` metres, laid by one of three mappings. The mapping `world` projects it along
// the three axes of the base point's frame, `surface` lays it along the mesh's own coordinates, which the track, the roads and the corridor
// give in metres of offset and station, and `item` projects it in the item's own frame.
//
// `world_shift` is the render origin modulo the image's size, worked out in float64 on the client, so the image stays on its place in the
// project when the render origin moves, and no coordinate is ever a large float32.

#include "res://addons/coypu_viewport/view_looks/drawn_place.gdshaderinc"

uniform vec3 base_colour : source_color = vec3(1.0);
uniform float roughness : hint_range(0.0, 1.0) = 0.9;
uniform float metallic : hint_range(0.0, 1.0) = 0.0;
uniform float opacity : hint_range(0.0, 1.0) = 1.0;
uniform float glow = 0.0;
uniform float size_m = 1.0;
uniform vec3 world_shift = vec3(0.0);
uniform float grow_m = 0.0;
// 0 world, 1 surface, 2 item with its z axis up, 3 item with its y axis up
uniform int mapping = 0;
// 0 in the engineering look, which draws the colour image only; 1 in the presentation look
uniform float detail = 0.0;
uniform bool has_colour = false;
uniform bool has_normal = false;
uniform bool has_roughness = false;
uniform vec3 mean_colour : source_color = vec3(1.0);
uniform sampler2D colour_image : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_image : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D roughness_image : hint_default_white, filter_linear_mipmap_anisotropic, repeat_enable;

// Where the colour starts to fade to the image's mean and where it has reached it, in lengths of the image: the repeats are no longer seen.
const float FADE_FROM = 40.0;
const float FADE_TO = 160.0;

varying vec3 place;
varying vec3 facing;
varying mat3 to_view;

void vertex() {
	VERTEX += NORMAL * grow_m;
	if (mapping >= 2) {
		// The item's frame has x forward, y left and z up; the projection below takes y as up.
		mat3 upright = mapping == 2 ? mat3(vec3(1.0, 0.0, 0.0), vec3(0.0, 0.0, -1.0), vec3(0.0, 1.0, 0.0)) : mat3(1.0);
		place = upright * VERTEX;
		facing = upright * NORMAL;
		to_view = mat3(VIEW_MATRIX) * MODEL_NORMAL_MATRIX * transpose(upright);
	} else {
		place = world_place((MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz) + world_shift;
		facing = world_way(MODEL_NORMAL_MATRIX * NORMAL);
		to_view = mat3(VIEW_MATRIX) * transpose(mat3(coypu_drawn_to_world)) / coypu_metres_per_drawn;
	}
}

vec4 across(sampler2D image, vec3 p, vec3 w) {
	return texture(image, vec2(p.z, -p.y)) * w.x + texture(image, p.xz) * w.y + texture(image, vec2(p.x, -p.y)) * w.z;
}

vec3 slope_of(sampler2D image, vec2 uv) {
	return vec3(texture(image, uv).xy * 2.0 - 1.0, 0.0);
}

void shade(vec2 uv, vec3 view_position, bool front, inout vec3 normal, out vec3 colour, out float rough) {
	vec3 p = place / size_m;
	vec3 n = normalize(facing);
	vec3 w = pow(abs(n), vec3(6.0));
	w /= w.x + w.y + w.z;
	vec2 along = uv / size_m;
	float fade = smoothstep(FADE_FROM * size_m, FADE_TO * size_m, length(view_position) * coypu_metres_per_drawn);
	colour = base_colour;
	if (has_colour) {
		vec3 image = mapping == 1 ? texture(colour_image, along).rgb : across(colour_image, p, w).rgb;
		colour *= mix(image, mean_colour, fade);
	}
	rough = roughness;
	if (detail > 0.0 && has_roughness) {
		rough *= mapping == 1 ? texture(roughness_image, along).r : across(roughness_image, p, w).r;
	}
	if (detail > 0.0 && has_normal) {
		vec3 bent;
		if (mapping == 1) {
			// The directions the image's axes run in on the surface, from how the position and the coordinates change on the screen.
			vec3 dx = dFdx(view_position);
			vec3 dy = dFdy(view_position);
			vec2 du = dFdx(along);
			vec2 dv = dFdy(along);
			vec3 across_y = cross(dy, normal);
			vec3 across_x = cross(normal, dx);
			vec3 tangent = across_y * du.x + across_x * dv.x;
			vec3 downward = across_y * du.y + across_x * dv.y;
			float scale = inversesqrt(max(max(dot(tangent, tangent), dot(downward, downward)), 1e-20));
			vec3 slope = slope_of(normal_image, along);
			bent = normal + (tangent * slope.x - downward * slope.y) * scale * (1.0 - fade);
		} else {
			vec3 sx = slope_of(normal_image, vec2(p.z, -p.y));
			vec3 sy = slope_of(normal_image, p.xz);
			vec3 sz = slope_of(normal_image, vec2(p.x, -p.y));
			vec3 slope = vec3(0.0, sx.y, sx.x) * w.x + vec3(sy.x, 0.0, -sy.y) * w.y + vec3(sz.x, sz.y, 0.0) * w.z;
			bent = to_view * (n + slope * (1.0 - fade)) * (front ? 1.0 : -1.0);
		}
		normal = normalize(bent);
	}
}

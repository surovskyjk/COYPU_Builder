shader_type spatial;
render_mode cull_back;
// The water of the presentation and VR looks (T-318): a dark body under a sky that grows towards the grazing angles, with two layers of
// small waves that drift slowly across each other. It reads no screen texture; where the environment gives no reflection (VR) it draws a
// plain sky of its own (`coypu_own_sky`). A place keeps its waves when the render origin moves.

uniform vec4 body_colour : source_color = vec4(0.14, 0.18, 0.14, 1.0);
uniform vec4 shallow_colour : source_color = vec4(0.27, 0.33, 0.25, 1.0);
uniform sampler2D wave_normal : filter_linear_mipmap_anisotropic, repeat_enable;
uniform float speed = 0.35;
uniform vec4 select_colour : source_color = vec4(1.0, 0.85, 0.2, 1.0);
instance uniform int selected_object = -1;
#include "res://addons/coypu_viewport/view_looks/drawn_place.gdshaderinc"
global uniform vec3 coypu_world_shift;
global uniform float coypu_daylight;
global uniform float coypu_own_sky;

varying vec3 world;

void vertex() {
	world = world_place((MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz);
}

vec2 slope_at(vec2 scale_way, float size, vec2 drift) {
	vec2 way = normalize(scale_way);
	mat2 turn = mat2(way, vec2(-way.y, way.x));
	vec2 shift = fract(turn * coypu_world_shift.xz / size);
	return texture(wave_normal, turn * world.xz / size + shift + drift * TIME * speed / size).xy * 2.0 - 1.0;
}

void fragment() {
	float away = length(VERTEX) * coypu_metres_per_drawn;
	vec2 wide = slope_at(vec2(1.0, 0.0), 23.0, vec2(0.8, 0.5));
	vec2 fine = slope_at(vec2(0.6, 0.8), 6.1, vec2(-0.6, 0.9));
	vec2 slow = slope_at(vec2(-0.28, 0.96), 151.0, vec2(0.4, 0.2));
	// Gusts: stretches of ruffled water between smooth ones.
	float ruffled = 0.35 + 0.65 * smoothstep(-0.25, 0.35, slow.x + 0.5 * slow.y);
	vec2 slope = (0.10 * wide + 0.12 * fine * ruffled) / (1.0 + away * 0.02);
	vec3 up = normalize(vec3(slope.x, 1.0, slope.y));
	vec3 to_eye = world_way((INV_VIEW_MATRIX * vec4(VIEW, 0.0)).xyz);
	float facing = clamp(dot(up, to_eye), 0.0, 1.0);
	float fresnel = 0.03 + 0.97 * pow(1.0 - facing, 5.0);
	vec3 mirrored = reflect(-to_eye, up);
	vec3 sky = mix(vec3(0.33, 0.43, 0.52), vec3(0.14, 0.28, 0.52), smoothstep(0.0, 0.7, mirrored.y)) * mix(0.12, 1.0, coypu_daylight);
	vec3 colour = mix(body_colour.rgb, shallow_colour.rgb, clamp(0.35 + 0.6 * slow.y, 0.0, 1.0) * 0.6);
	if (selected_object >= 0 && abs(UV2.x - float(selected_object)) < 0.5) {
		colour = mix(colour, select_colour.rgb, 0.5);
	}
	ALBEDO = colour * (1.0 - fresnel);
	EMISSION = sky * min(fresnel, 0.7) * coypu_own_sky;
	NORMAL = normalize((VIEW_MATRIX * vec4(drawn_way(up), 0.0)).xyz);
	ROUGHNESS = 0.06 + 0.10 * ruffled;
	SPECULAR = 0.5;
	METALLIC = 0.0;
}

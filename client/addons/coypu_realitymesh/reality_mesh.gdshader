// A tile of a photogrammetric mesh (T-319). Its pictures hold the light of the day they were taken in, so it is drawn without the scene's.
// It writes depth and no alpha, so it needs no sorting: a mesh that is not opaque, and the x-ray zone, are thinned by a pattern.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled;

#include "res://addons/coypu_viewport/view_looks/drawn_place.gdshaderinc"

uniform sampler2D picture : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
instance uniform float opacity = 1.0;

global uniform bool diagnostics_on;
global uniform bool xray_on;
global uniform vec3 xray_focus;
global uniform float xray_radius;

varying vec3 world;

void vertex() {
	world = world_place((MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz);
}

void fragment() {
	float kept = opacity;
	if (xray_on) {
		kept *= mix(0.25, 1.0, smoothstep(0.75 * xray_radius, xray_radius, length(world.xz - xray_focus.xz)));
	}
	if (kept < 1.0 && fract(52.9829189 * fract(dot(floor(FRAGCOORD.xy), vec2(0.06711056, 0.00583715)))) >= kept) {
		discard;
	}
	vec3 shown = texture(picture, UV).rgb;
	if (diagnostics_on) {
		shown = vec3(dot(shown, vec3(0.2126, 0.7152, 0.0722)));
	}
	ALBEDO = shown;
}

// A tile of a scan (T-314): round points without light, as large as the distance between them on the screen. They write depth and no
// alpha, so they need no sorting; the x-ray zone thins them by a pattern, as it fades the other context.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled;

#include "point_cloud_colour.gdshaderinc"
#include "res://addons/coypu_viewport/view_looks/drawn_place.gdshaderinc"

uniform float point_scale = 1.0;
// A scan's points are strewn, not in a grid: discs half as wide again as their mean distance cover nine tenths of a surface.
const float COVER = 1.6;
uniform float least_px = 1.5;
uniform float most_px = 48.0;
instance uniform float spacing = 0.05;
instance uniform float tile_height = 0.0;

global uniform bool diagnostics_on;
global uniform bool xray_on;
global uniform vec3 xray_focus;
global uniform float xray_radius;

varying flat vec3 colour;
varying flat float kept;

void vertex() {
	colour = point_colour(CUSTOM0, CUSTOM1, tile_height + VERTEX.y);
	kept = class_hidden(class_of(CUSTOM0)) ? 0.0 : 1.0;
	vec3 world = world_place((MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz);
	if (xray_on) {
		kept *= mix(0.25, 1.0, smoothstep(0.75 * xray_radius, xray_radius, length(world.xz - xray_focus.xz)));
	}
	vec4 clip = PROJECTION_MATRIX * (MODELVIEW_MATRIX * vec4(VERTEX, 1.0));
	// a perspective's w is the distance, a parallel projection's is 1; the renderer turns the picture over, so the sign is dropped
	float px = spacing / coypu_metres_per_drawn * COVER * point_scale * abs(PROJECTION_MATRIX[1][1]) * 0.5 * VIEWPORT_SIZE.y / max(clip.w, 0.001);
	POINT_SIZE = kept > 0.0 ? clamp(px, least_px, most_px) : 0.0;
}

void fragment() {
	vec2 from_middle = POINT_COORD - vec2(0.5);
	if (kept <= 0.0 || dot(from_middle, from_middle) > 0.25) {
		discard;
	}
	if (kept < 1.0 && fract(52.9829189 * fract(dot(floor(FRAGCOORD.xy), vec2(0.06711056, 0.00583715)))) > kept) {
		discard;
	}
	vec3 shown = colour;
	if (diagnostics_on) {
		shown = vec3(dot(shown, vec3(0.299, 0.587, 0.114)));
	}
	ALBEDO = pow(shown, vec3(2.2));
}

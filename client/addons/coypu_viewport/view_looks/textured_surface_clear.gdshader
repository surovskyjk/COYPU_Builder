shader_type spatial;
render_mode cull_disabled, depth_draw_opaque;
// A material with images that lets what is behind it through (T-278): its opacity is below 1.

#include "res://addons/coypu_viewport/view_looks/textured_surface.gdshaderinc"

void fragment() {
	vec3 normal = NORMAL;
	vec3 colour;
	float rough;
	shade(UV, VERTEX, FRONT_FACING, normal, colour, rough);
	NORMAL = normal;
	ALBEDO = colour;
	ROUGHNESS = rough;
	METALLIC = metallic;
	EMISSION = colour * glow;
	ALPHA = opacity;
}

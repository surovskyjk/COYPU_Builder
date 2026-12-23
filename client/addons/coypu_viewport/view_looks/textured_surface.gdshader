shader_type spatial;
render_mode cull_disabled;
// A material with images that hides what is behind it (T-278).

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
}

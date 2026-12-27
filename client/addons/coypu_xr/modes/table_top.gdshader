shader_type spatial;
render_mode cull_back, depth_draw_never;
// VR's table (T-325): lit like any thing, and drawn behind all the rest. The model's ground lies lower than its focus wherever a valley or a
// cutting is, and a table drawn at its true depth would cover it there. It stands where it stands, so each eye sees it in its place, and
// what is drawn on it is never cut. It goes with the see-through things, the first of them (its render priority): the depth pass that comes
// before the solid ones would take the box's own depth.
uniform vec3 colour : source_color = vec3(0.36, 0.33, 0.3);

void fragment() {
	ALBEDO = colour;
	ROUGHNESS = 0.9;
	SPECULAR = 0.2;
	ALPHA = 1.0;
	DEPTH = 0.000001; // the far end of the reversed depth, just before the sky
}

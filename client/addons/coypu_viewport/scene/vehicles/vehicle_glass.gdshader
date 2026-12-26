shader_type spatial;
render_mode cull_back, depth_draw_never, shadows_disabled;
// A window near the camera (T-310): a slight grey-green tint one looks through straight on, and more of the sky the flatter one looks at it.
// It covers the panes only.
uniform float evening = 0.0;

void vertex() {
	COLOR.rgb = pow(COLOR.rgb, vec3(2.2));
}

void fragment() {
	float facing = clamp(dot(normalize(NORMAL), normalize(VIEW)), 0.0, 1.0);
	float grazing = pow(1.0 - facing, 4.0);
	ALBEDO = COLOR.rgb;
	ROUGHNESS = 0.03;
	METALLIC = 0.0;
	SPECULAR = 0.7;
	ALPHA = mix(mix(0.32, 0.18, evening), 0.95, grazing);
}

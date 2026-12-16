// The comfort vignette (T-237, contract 6): a quad just in front of the eyes, darkening the view outside a radius that narrows as the
// strength rises. The angle is measured per eye in view space, so both eyes darken alike and no screen-space pass is used (ADR 0011).
shader_type spatial;
render_mode unshaded, cull_disabled, depth_test_disabled, depth_draw_never, shadows_disabled, blend_mix;

// 0: no vignette; 1: the narrowest view.
uniform float strength : hint_range(0.0, 1.0) = 0.0;
// The clear half-angle at zero and at full strength, and the width of the soft edge, in degrees.
uniform float open_deg = 70.0;
uniform float narrow_deg = 25.0;
uniform float edge_deg = 12.0;

void fragment() {
	float angle = degrees(acos(clamp(-normalize(VERTEX).z, -1.0, 1.0)));
	float clear = mix(open_deg, narrow_deg, strength);
	float dark = smoothstep(clear, clear + edge_deg, angle) * step(0.0001, strength);
	ALBEDO = vec3(0.0);
	ALPHA = dark;
}

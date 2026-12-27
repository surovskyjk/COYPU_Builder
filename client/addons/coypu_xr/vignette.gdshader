// The comfort vignette (T-237, contract 6): a quad just in front of the eyes, darkening the view outside a radius that narrows as the
// strength rises. The angle is measured from each eye's own place, so both eyes darken alike and no screen-space pass is used (ADR 0011).
//
// VIEW is the direction from the fragment to the eye that draws it. In a multiview render the engine takes that eye's offset out of it,
// while VERTEX counts from the point between the eyes: on a quad 0.1 m away that point is 17.5 degrees off for each eye. Straight ahead
// the fragment lies along -Z, so VIEW is +Z and its z is the cosine of the angle.
shader_type spatial;
render_mode unshaded, cull_disabled, depth_test_disabled, depth_draw_never, shadows_disabled, blend_mix;

// 0: no vignette; 1: the narrowest view.
uniform float strength : hint_range(0.0, 1.0) = 0.0;
// The clear half-angle at zero and at full strength, and the width of the soft edge, in degrees.
uniform float open_deg = 70.0;
uniform float narrow_deg = 25.0;
uniform float edge_deg = 12.0;

void fragment() {
	float angle = degrees(acos(clamp(normalize(VIEW).z, -1.0, 1.0)));
	float clear = mix(open_deg, narrow_deg, strength);
	float dark = smoothstep(clear, clear + edge_deg, angle) * step(0.0001, strength);
	ALBEDO = vec3(0.0);
	ALPHA = dark;
}

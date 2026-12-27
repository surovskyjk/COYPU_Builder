shader_type spatial;
render_mode depth_draw_always;
// A controller drawn in one call (T-313): every vertex names its part (UV2.x) and whether it belongs to the head (UV2.y), which stands in
// the pointing direction while the handle follows the grip. A pressed part moves and lights up; the controller fades by leaving out pixels.
// It writes ALPHA, always 1, to be drawn among the transparent things, where its render priority can put it over the panel; it still tests
// and writes depth, so its own parts hide each other and a wall hides it.

const int PARTS = 7;
uniform mat4 head = mat4(1.0);
uniform vec3 shift[PARTS];
uniform float glow[PARTS];
uniform float hint[PARTS];
uniform float shown = 1.0;
uniform vec3 pressed_colour : source_color = vec3(0.25, 0.85, 1.0);
uniform vec3 hint_colour : source_color = vec3(1.0, 0.72, 0.2);

varying flat int part;

float threshold(vec2 at) {
	return fract(52.9829189 * fract(dot(floor(at), vec2(0.06711056, 0.00583715))));
}

void vertex() {
	part = int(UV2.x + 0.5);
	VERTEX += shift[part];
	if (UV2.y > 0.5) {
		VERTEX = (head * vec4(VERTEX, 1.0)).xyz;
		NORMAL = mat3(head) * NORMAL;
	}
}

void fragment() {
	if (threshold(FRAGCOORD.xy) >= shown) {
		discard;
	}
	vec3 colour = mix(mix(COLOR.rgb, hint_colour, hint[part]), pressed_colour, glow[part]);
	ALBEDO = colour;
	ALPHA = 1.0;
	ROUGHNESS = 0.7;
	// A little light from above whatever the scene's is, so the shape reads in a shadow and at night.
	float above = clamp((INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).y * 0.5 + 0.5, 0.0, 1.0);
	EMISSION = colour * (0.04 + 0.22 * above * above + 0.6 * max(glow[part], hint[part]));
}

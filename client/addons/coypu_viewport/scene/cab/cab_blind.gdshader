shader_type spatial;
render_mode cull_disabled, shadows_disabled;
// The windscreen's sun blind (T-327): a dark cloth that lets a little light through, drawn down to `down` of the window's height.
instance uniform float down = 0.0;
uniform float evening = 0.0;

void fragment() {
	float edge = 1.0 - down;
	if (UV.y < edge) {
		discard;
	}
	float bar = 1.0 - smoothstep(0.030, 0.034, UV.y - edge);
	ALBEDO = mix(vec3(0.045, 0.047, 0.052), vec3(0.30, 0.31, 0.32), bar);
	ROUGHNESS = mix(0.95, 0.4, bar);
	EMISSION = vec3(0.020, 0.018, 0.015) * (1.0 - bar) * (1.0 - evening);
	ALPHA = mix(0.88, 1.0, bar);
}

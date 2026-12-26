shader_type spatial;
render_mode cull_back;
// A destination display (T-310): a grid of amber lamps on black, one texel of `lamps` a lamp. From afar the lamps run together.
uniform sampler2D lamps : filter_nearest, repeat_disable;
uniform vec2 grid = vec2(120.0, 24.0);
uniform vec3 colour : source_color = vec3(1.0, 0.62, 0.10);

void fragment() {
	vec2 uv = vec2(UV.x, 1.0 - UV.y);
	vec2 at = uv * grid;
	float px = max(fwidth(at.x), fwidth(at.y));
	float lit = smoothstep(0.30, 0.62, texture(lamps, uv).r);
	// Several samples inside a pixel that covers more than one lamp.
	if (px > 0.8) {
		vec2 dx = dFdx(uv) * 0.25;
		vec2 dy = dFdy(uv) * 0.25;
		lit = 0.25 * (texture(lamps, uv + dx + dy).r + texture(lamps, uv - dx + dy).r + texture(lamps, uv + dx - dy).r + texture(lamps, uv - dx - dy).r);
	}
	float r = length(fract(at) - 0.5);
	float dot_shape = mix(1.0 - smoothstep(0.36, 0.48, r), 0.80, clamp(px * 1.6, 0.0, 1.0));
	ALBEDO = mix(vec3(0.012), vec3(0.03, 0.026, 0.02), dot_shape);
	EMISSION = colour * lit * dot_shape * 2.4;
	ROUGHNESS = 0.25;
}

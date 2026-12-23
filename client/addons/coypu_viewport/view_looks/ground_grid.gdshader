shader_type spatial;
// The level ground grid (T-306). The vertex stage moves the plane with the camera and puts it at the far end of the depth range, so
// every opaque surface covers it: it is never in front of a track and never fights with a corridor or a terrain for depth.
render_mode unshaded, blend_mix, depth_draw_never, cull_back, shadows_disabled, fog_disabled;

uniform vec4 line_colour : source_color = vec4(0.78, 0.84, 0.92, 1.0);
uniform float minor_alpha = 0.07;
uniform float major_alpha = 0.17;
uniform vec2 phase = vec2(0.0); // where the map's round 100 m lie in render space, in metres
uniform float reach_m = 1500.0;

varying vec3 on_ground;
varying flat float reach;

float line(vec2 at, float spacing, float width_px) {
	vec2 cell = at / spacing;
	vec2 pixel = max(fwidth(cell), vec2(1e-6));
	vec2 off = abs(fract(cell - 0.5) - 0.5) / pixel;
	vec2 drawn = clamp(vec2(0.5 * width_px + 0.5) - off, 0.0, 1.0);
	// Lines closer than a few pixels would run together, so they fade out first.
	drawn *= 1.0 - smoothstep(vec2(0.08), vec2(0.3), pixel);
	return max(drawn.x, drawn.y);
}

void vertex() {
	float above = abs(CAMERA_POSITION_WORLD.y - MODEL_MATRIX[3].y);
	reach = clamp(above * 12.0, reach_m, 20000.0);
	vec3 world = vec3(CAMERA_POSITION_WORLD.x + VERTEX.x * reach, MODEL_MATRIX[3].y, CAMERA_POSITION_WORLD.z + VERTEX.z * reach);
	on_ground = world;
	POSITION = PROJECTION_MATRIX * VIEW_MATRIX * vec4(world, 1.0);
	POSITION.z = 1e-7 * POSITION.w;
}

void fragment() {
	vec2 at = on_ground.xz - phase;
	float far = length(on_ground.xz - CAMERA_POSITION_WORLD.xz) / reach;
	float shown = max(line(at, 10.0, 1.0) * minor_alpha, line(at, 100.0, 1.3) * major_alpha);
	ALBEDO = line_colour.rgb;
	ALPHA = shown * (1.0 - smoothstep(0.15, 0.95, far));
}

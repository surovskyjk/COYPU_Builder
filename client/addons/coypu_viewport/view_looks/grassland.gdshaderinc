// The grassland of the presentation and VR looks (T-318). One image made in code ([GroundImage]) is laid down several times at sizes that
// share no common length and turned against each other, so the eye finds no repeat from 2 m to 2 km: blades and tufts underfoot, and
// two scales of colour above them, fresh to dry. The image's smaller copies average it, so each layer fades out by itself with distance.
//
// `world` is the drawn position. The render origin's own part of each layer is added as a fraction of the layer's size, so a layer lies
// still when the origin moves and stays sharp far from the base point.

global uniform sampler2D coypu_ground_image : filter_linear_mipmap_anisotropic, repeat_enable;

vec4 ground_layer(vec2 p, float size, vec2 way) {
	mat2 turn = mat2(way, vec2(-way.y, way.x));
	return texture(coypu_ground_image, turn * p / size + fract(turn * coypu_world_shift.xz / size));
}

// The grass's colour (linear) at the plan position `p`, on ground whose normal rises `level` (1 flat, 0 upright).
vec3 grassland(vec2 p, float level) {
	float blades = ground_layer(p, 1.7, vec2(1.0, 0.0)).r - 0.5;
	vec4 clumps = ground_layer(p, 4.7, vec2(0.28, 0.96)) - 0.5;
	vec4 tufts = ground_layer(p, 13.0, vec2(0.6, 0.8)) - 0.5;
	vec4 patches = ground_layer(p, 73.0, vec2(0.8, -0.6)) - 0.5;
	vec4 fields = ground_layer(p, 547.0, vec2(0.96, 0.28)) - 0.5;
	vec4 region = ground_layer(p, 3119.0, vec2(-0.352, 0.936)) - 0.5;
	// Dry on slopes and where the wide tones say so, fresh in the hollows between.
	float dry = 0.36 + 0.62 * fields.b + 0.5 * region.a + 0.34 * patches.b + 0.16 * tufts.b + 1.3 * (1.0 - level);
	vec3 fresh = vec3(0.052, 0.086, 0.018);
	vec3 plain = vec3(0.098, 0.122, 0.032);
	vec3 straw = vec3(0.205, 0.170, 0.070);
	vec3 colour = mix(mix(fresh, plain, smoothstep(0.0, 0.5, dry)), straw, 0.75 * smoothstep(0.45, 1.15, dry));
	// Herbs: darker, bluer cushions in the grass.
	colour = mix(colour, vec3(0.042, 0.074, 0.024), 0.4 * smoothstep(0.12, 0.32, 0.7 * tufts.a + 0.5 * patches.a));
	return colour * max(1.0 + 1.5 * blades + 0.5 * clumps.r, 0.25) * (1.0 + 0.9 * clumps.g) * (1.0 + 0.55 * tufts.g) * (1.0 + 0.2 * fields.a);
}

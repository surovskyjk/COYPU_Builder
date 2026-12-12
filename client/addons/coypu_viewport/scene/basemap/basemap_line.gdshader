shader_type spatial;
// Draws a base map's lines (T-183). They are unshaded, blended, and write no depth, so a faded line never punches a hole in what is
// behind it.
render_mode unshaded, cull_disabled, depth_draw_never, blend_mix;

// Each vertex moves toward the camera by this fraction of its distance (1 mm per metre at `camera_pull` 0.001). The displayed ground
// is a level-of-detail mesh that dips between the analysis vertices, so a line on it is pulled in front of that dip at every distance;
// a line behind a hill is still hidden, because the hill is higher than the pull.
uniform float camera_pull = 0.001;
// The fade runs on the sine of the elevation angle from the line to the camera: a line seen from above is full at any distance, and a
// line seen at a grazing angle (near the horizon) is gone, so a dense grid does not merge into a band. Beyond `cutoff_m` it is gone.
uniform float fade_low = 0.03;
uniform float fade_high = 0.05;
uniform float cutoff_m = 20000.0;

// The world position is interpolated, and the fade is evaluated per fragment. A per-vertex value would be interpolated across a
// segment that can run kilometres, and at the midpoint it would still hold the far ends' distance.
varying vec3 world_position;

void vertex() {
	vec3 camera_local = (inverse(MODEL_MATRIX) * vec4(CAMERA_POSITION_WORLD, 1.0)).xyz;
	VERTEX += (camera_local - VERTEX) * camera_pull;
	world_position = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec3 to_camera = CAMERA_POSITION_WORLD - world_position;
	float distance_m = length(to_camera);
	float sine = to_camera.y / max(distance_m, 0.000001);
	ALBEDO = COLOR.rgb;
	ALPHA = COLOR.a * smoothstep(fade_low, fade_high, sine) * (1.0 - step(cutoff_m, distance_m));
}

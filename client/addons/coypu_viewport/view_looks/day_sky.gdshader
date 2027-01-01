shader_type sky;
// The VR look's sky (T-318): a clear day in a few operations, since the headset draws it twice a frame. Pale towards the horizon, deeper
// blue above, thin high clouds from the ground's own image, and the ground's haze below. It lights nothing (`ViewLook`).

uniform vec3 zenith_colour : source_color = vec3(0.27, 0.44, 0.68);
uniform vec3 middle_colour : source_color = vec3(0.45, 0.62, 0.82);
uniform vec3 horizon_colour : source_color = vec3(0.77, 0.84, 0.89);
uniform vec3 ground_colour : source_color = vec3(0.52, 0.56, 0.46);
// How far below the horizon the land ends (T-340): the horizon's colour, which its haze has, reaches down to there.
uniform float dip = 0.0;
global uniform sampler2D coypu_ground_image : filter_linear_mipmap_anisotropic, repeat_enable;

void sky() {
	float up = EYEDIR.y;
	vec3 colour = mix(horizon_colour, middle_colour, smoothstep(0.0, 0.22, up));
	colour = mix(colour, zenith_colour, smoothstep(0.15, 0.85, up));
	if (up > 0.02) {
		vec2 high = EYEDIR.xz / (up + 0.12);
		float veil = texture(coypu_ground_image, high * vec2(0.055, 0.11)).b + 0.5 * texture(coypu_ground_image, high.yx * vec2(0.21, 0.13)).a;
		colour = mix(colour, vec3(0.93, 0.95, 0.97), 0.42 * smoothstep(0.78, 1.3, veil) * smoothstep(0.02, 0.25, up));
	}
	colour = mix(colour, ground_colour, smoothstep(0.0, -0.12, up + dip));
	COLOR = colour;
}

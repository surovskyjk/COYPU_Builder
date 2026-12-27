shader_type sky;
// The engineering look's background (T-306): a quiet vertical gradient with no sun, which lights nothing.

uniform vec3 zenith_colour : source_color = vec3(0.09, 0.105, 0.13);
uniform vec3 horizon_colour : source_color = vec3(0.17, 0.195, 0.23);
uniform vec3 ground_colour : source_color = vec3(0.115, 0.13, 0.15);
// How far below the horizon the land ends (T-340): the horizon's colour, which its haze has, reaches down to there.
uniform float dip = 0.0;

void sky() {
	float up = EYEDIR.y;
	COLOR = up >= 0.0
			? mix(horizon_colour, zenith_colour, smoothstep(0.0, 0.7, up))
			: mix(horizon_colour, ground_colour, smoothstep(0.0, 0.35, -up - dip));
}

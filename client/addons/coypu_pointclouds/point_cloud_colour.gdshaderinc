// The colour of a scan's point (T-314), shared by the 3D view and the cross-section: its own, by height, by intensity or by class
// (`colour_mode` 0 to 3, PointCloudStyle.MODES). `attributes` is red, green, blue and the class, `intensity` its two bytes, both 0 to 1.

uniform int colour_mode = 0;
uniform bool has_colour = true;
uniform vec2 height_range = vec2(0.0, 1.0);
uniform vec2 intensity_range = vec2(0.0, 1.0);
uniform int hidden_classes[8];
uniform sampler2D class_colours : filter_nearest, repeat_disable;

int class_of(vec4 attributes) {
	return int(attributes.a * 255.0 + 0.5);
}

bool class_hidden(int code) {
	return ((hidden_classes[code >> 5] >> (code & 31)) & 1) == 1;
}

float brightness(vec4 intensity) {
	float value = floor(intensity.r * 255.0 + 0.5) + 256.0 * floor(intensity.g * 255.0 + 0.5);
	return clamp((value - intensity_range.x) / max(intensity_range.y - intensity_range.x, 1.0), 0.0, 1.0);
}

// From blue at the foot over green and yellow to red at the top, each step as bright as the next.
vec3 height_ramp(float t) {
	const vec3 stops[6] = vec3[](vec3(0.19, 0.25, 0.68), vec3(0.13, 0.58, 0.86), vec3(0.17, 0.76, 0.55),
			vec3(0.72, 0.85, 0.25), vec3(0.98, 0.66, 0.18), vec3(0.80, 0.16, 0.13));
	float at = clamp(t, 0.0, 1.0) * 5.0;
	int below = min(int(at), 4);
	return mix(stops[below], stops[below + 1], at - float(below));
}

// The colour as the screen shows it (sRGB).
vec3 point_colour(vec4 attributes, vec4 intensity, float height) {
	if (colour_mode == 1) {
		vec3 ramp = height_ramp((height - height_range.x) / max(height_range.y - height_range.x, 0.001));
		// the shades of the scan keep the edges of what it shows
		return intensity_range.y > intensity_range.x ? ramp * (0.65 + 0.35 * brightness(intensity)) : ramp;
	}
	if (colour_mode == 2 || (colour_mode == 0 && !has_colour)) {
		return vec3(0.08 + 0.92 * brightness(intensity));
	}
	if (colour_mode == 3) {
		return texelFetch(class_colours, ivec2(class_of(attributes), 0), 0).rgb;
	}
	return attributes.rgb;
}

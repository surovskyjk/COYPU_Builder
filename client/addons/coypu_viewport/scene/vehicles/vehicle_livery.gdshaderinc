// The colours a car's body is painted with (T-310): a pattern over the whole body in the car's own axes, so it runs over panels, doors' ends
// and the nose alike and is as sharp as the picture. The six patterns are made up.
instance uniform vec4 paint_main : source_color = vec4(0.5, 0.5, 0.5, 1.0);
instance uniform vec4 paint_light : source_color = vec4(0.9, 0.9, 0.88, 1.0);
instance uniform vec4 paint_dark : source_color = vec4(0.2, 0.2, 0.2, 1.0);
instance uniform vec4 seat_colour : source_color = vec4(0.15, 0.2, 0.3, 1.0);
// Heights over the rails: the skirt's upper edge, the stripe's lower and upper edge, the upper edge of the windows.
instance uniform vec4 bands = vec4(0.9, 1.1, 1.3, 2.5);
// Inside the car: its half width, the floor, the windows' lower and upper edge.
instance uniform vec4 bands_in = vec4(1.3, 0.9, 1.5, 2.5);
// Half the car's length, the pattern, and whether the front and the rear end carry a cab (1 or 0).
instance uniform vec4 livery = vec4(13.0, 0.0, 1.0, 1.0);
instance uniform float dirt = 1.0;
instance uniform float window_light = 1.0;

float past(float edge, float x, float px) {
	return clamp((x - edge) / max(px, 1e-5) + 0.5, 0.0, 1.0);
}

float between(float a, float b, float x, float px) {
	return past(a, x, px) * (1.0 - past(b, x, px));
}

vec3 livery_colour(vec3 p) {
	float y = p.y;
	float px = fwidth(y);
	float f = -p.z;
	// How far the point lies from the nearest cab end; far away on a car without one.
	float cab = min(livery.z > 0.5 ? livery.x - f : 100.0, livery.w > 0.5 ? livery.x + f : 100.0);
	vec3 main = paint_main.rgb;
	vec3 light = paint_light.rgb;
	vec3 dark = paint_dark.rgb;
	int pattern = int(livery.y + 0.5);
	vec3 colour = main;
	if (pattern == 0) {
		// Band: the main colour, a light stripe under the windows, light above them, a dark foot.
		colour = mix(colour, light, between(bands.y, bands.z, y, px));
		colour = mix(colour, light, past(bands.w, y, px));
	} else if (pattern == 1) {
		// Sweep: a light car whose ends are drawn into the main colour along a slant, with a thin line beside it.
		float slant = cab - (y - bands.y) * 1.15;
		colour = light;
		colour = mix(colour, dark, between(4.55, 4.85, slant, fwidth(slant)));
		colour = mix(colour, main, 1.0 - past(4.2, slant, fwidth(slant)));
		colour = mix(colour, main, 1.0 - past(bands.y, y, px));
	} else if (pattern == 2) {
		// Halves: light above the stripe, the main colour below it, a dark line between.
		colour = mix(main, light, past(bands.z, y, px));
		colour = mix(colour, dark, between(bands.z - 0.05, bands.z + 0.03, y, px));
	} else if (pattern == 3) {
		// Ribbon: a light car with a ribbon that swings along it.
		float swing = bands.y - 0.05 + 0.32 * sin(f * 0.42 + 0.6);
		colour = light;
		colour = mix(colour, dark, between(swing - 0.16, swing - 0.05, y, px));
		colour = mix(colour, main, between(swing, swing + 0.5, y, px));
		colour = mix(colour, main, past(bands.w + 0.05, y, px));
	} else if (pattern == 4) {
		// Lined: an old style, the main colour with a light window band and two fine lines.
		colour = mix(colour, light, between(bands.z, bands.w + 0.12, y, px));
		colour = mix(colour, light, between(bands.y - 0.18, bands.y - 0.145, y, px));
		colour = mix(colour, dark, between(bands.z - 0.03, bands.z + 0.02, y, px));
	} else {
		// Slats: slanted light bars that thin out toward the middle of the car.
		float u = (cab < 50.0 ? cab : 1000.0) - (y - bands.y) * 0.7;
		float cell = floor(u / 0.9);
		float wide = clamp(0.72 - 0.13 * (cell - 3.0), 0.0, 0.72);
		float bar = cell >= 3.0 && u < 9.0 ? between(0.0, wide, fract(u / 0.9), fwidth(u) / 0.9) : 0.0;
		colour = mix(colour, light, bar);
		colour = mix(colour, light, past(bands.w + 0.02, y, px));
	}
	return mix(dark, colour, past(bands.x, y, px));
}

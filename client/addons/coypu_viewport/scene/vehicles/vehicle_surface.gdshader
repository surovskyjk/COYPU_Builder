shader_type spatial;
render_mode cull_back;
// The one opaque surface of every vehicle (T-310). What a face is made of comes with its corners: UV2.x is its finish (the slots of
// VehicleShape), UV the distances to the nearest joint between two panels (or the place on a lamp or an opaque window), COLOR its colour.
// The place on the car is the vertex itself: x across, y above the rails, -z forward.
#include "res://addons/coypu_viewport/scene/vehicles/vehicle_livery.gdshaderinc"

// 0 by day, 1 when the lamps and the light inside are on.
uniform float evening = 0.0;

// The gangway's bellows (GANGWAY): the place of the next car's end in this car's axes, as a turn and an origin.
instance uniform vec4 bend_turn = vec4(0.0, 0.0, 0.0, 1.0);
instance uniform vec3 bend_to = vec3(0.0);
// How bright the driver has set the head lamps (T-327): 0 off, 1 as they burn by themselves.
instance uniform float head_lamps = 1.0;
// The place forward from which the inside is the driver's cab, and the light there (T-327).
instance uniform float cab_from = 1.0e6;
instance uniform float cab_light = 0.0;

const int PAINT = 0;
const int MATTE = 1;
const int STEEL = 3;
const int HEAD = 4;
const int TAIL = 5;
const int LIVERY = 6;
const int INNER = 7;
const int CEILING_LIGHT = 8;
const int RUBBER = 9;
const int SEAT = 10;
const int TREAD = 11;
const int WINDOW = 12;
const int BEACON = 13;
const int GANGWAY = 14;
const int ROOF = 15;

//                               paint matte glass steel head  tail  liv.  inner light rubb. seat  tread window beacon gangway roof
const float ROUGHNESS_OF[16] = { 0.36, 0.86, 0.06, 0.48, 0.10, 0.10, 0.36, 0.75, 0.60, 0.80, 0.90, 0.24, 0.06, 0.25, 0.92, 0.88 };
const float METAL_OF[16] = { 0.0, 0.0, 0.2, 0.65, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.9, 0.0, 0.0, 0.0, 0.0 };
const float COAT_OF[16] = { 0.7, 0.0, 0.0, 0.0, 1.0, 1.0, 0.7, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0 };
// How much of the dirt a finish keeps.
const float DIRT_OF[16] = { 0.75, 1.0, 0.0, 1.0, 0.15, 0.15, 0.75, 0.0, 0.0, 0.8, 0.0, 0.0, 0.25, 0.0, 0.8, 1.0 };

varying vec3 place;
varying vec3 ray;
varying vec3 outward;
varying flat int finish;
varying flat float extra;

vec3 turned(vec4 q, vec3 v) {
	return v + 2.0 * cross(q.xyz, cross(q.xyz, v) + q.w * v);
}

void vertex() {
	COLOR.rgb = mix(COLOR.rgb / 12.92, pow((COLOR.rgb + 0.055) / 1.055, vec3(2.4)), step(0.04045, COLOR.rgb));
	finish = int(UV2.x + 0.5);
	extra = UV2.y;
	if (finish == GANGWAY) {
		// A corner lies in the plane of the first car's end; `extra` is how far it is along the gap, and each end follows its own car.
		float t = extra;
		vec3 there = turned(bend_turn, VERTEX) + bend_to;
		VERTEX = mix(VERTEX, there, t);
		NORMAL = normalize(mix(NORMAL, turned(bend_turn, NORMAL), t));
	}
	place = VERTEX;
	outward = NORMAL;
	ray = VERTEX - (inverse(MODEL_MATRIX) * vec4(CAMERA_POSITION_WORLD, 1.0)).xyz;
}

float hash(vec2 p) {
	p = fract(p * vec2(0.1031, 0.1030));
	p += dot(p, p.yx + 33.33);
	return fract((p.x + p.y) * p.x);
}

float value_noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}

// A lamp group: black glass with the lit parts drawn in it. `at` runs from the inner end (0) to the outer one (1) and upwards, `long` is its
// width over its height, `lit` whether it burns. A head group has round lenses and a thin daylight strip, a tail group rows of small lamps.
// A head group of a negative `long` has no strip.
vec4 lamp(vec2 at, float long, bool head, float lit, float px) {
	bool plain = long < 0.0;
	long = abs(long);
	vec2 p = vec2(at.x * long, at.y);
	vec3 glass = vec3(0.02, 0.022, 0.026);
	vec3 colour = glass;
	float glow = 0.0;
	float edge = min(min(p.x, long - p.x), min(p.y, 1.0 - p.y));
	if (long < 1.35) {
		// One round lamp: a reflector round a lens.
		float r = length(at - 0.5) * 2.0;
		float lens = 1.0 - smoothstep(0.80 - px, 0.80 + px, r);
		float ridge = 0.75 + 0.25 * sin(at.x * 60.0);
		colour = mix(vec3(0.55, 0.56, 0.58), (head ? vec3(0.78, 0.82, 0.86) : vec3(0.45, 0.02, 0.02)) * mix(ridge, 1.0, clamp(px * 6.0, 0.0, 1.0)), lens);
		glow = lens * (1.0 - 0.55 * r * r);
	} else if (head) {
		// One projector to each height of the housing, and up close a daylight strip with round ends along
		// its lower edge; from farther away the few bright pixels of it would only look torn.
		float count = floor(clamp(long * 0.75, 1.0, 3.0));
		vec2 q = vec2((fract(p.x / long * count) - 0.5) * long / count, p.y - 0.56);
		float r = length(q) / 0.36;
		float ring = smoothstep(1.0 + px, 1.0 - px, r);
		float lens = smoothstep(0.74 + px, 0.74 - px, r);
		colour = mix(colour, vec3(0.42, 0.43, 0.45), ring);
		colour = mix(colour, vec3(0.62, 0.68, 0.74) * (0.45 + 0.55 * smoothstep(-0.4, 0.4, q.y)), lens);
		float along = length(vec2(p.x - clamp(p.x, 0.16, long - 0.16), p.y - 0.12));
		float strip = plain ? 0.0 : smoothstep(0.055 + px, 0.055 - px, along) * (1.0 - smoothstep(0.03, 0.06, px));
		colour = mix(colour, vec3(0.75, 0.78, 0.8), strip);
		glow = max(lens * (1.0 - 0.5 * r * r), strip * 0.8);
	} else {
		vec2 q = vec2(p.x * 5.0, p.y * 4.0);
		vec2 c = fract(q) - 0.5;
		float dots = mix(smoothstep(0.42, 0.30, length(c)), 0.5, clamp(px * 3.0, 0.0, 1.0));
		colour = mix(vec3(0.10, 0.005, 0.005), vec3(0.42, 0.02, 0.02), dots);
		glow = 0.25 + 0.75 * dots;
	}
	colour = mix(vec3(0.03), colour, smoothstep(0.0, 0.05 + px, edge));
	return vec4(colour, glow * lit * smoothstep(0.0, 0.05 + px, edge));
}

// What stands behind an opaque window (the middle and far levels): the ray goes on into a car's inside with rows of seats, the lining and
// the windows of the other side, so that a window is never a black hole and never a real one.
vec3 behind_window(vec3 p, vec3 d) {
	float half_width = max(bands_in.x, 0.5);
	float floor_y = bands_in.y;
	float sill = bands_in.z;
	float head = bands_in.w;
	float side = p.x >= 0.0 ? 1.0 : -1.0;
	vec3 colour = vec3(0.045, 0.05, 0.055);
	if (abs(d.x) < 0.02 * abs(d.z)) {
		return colour;
	}
	// The near row of seats, the far one, then the far wall.
	for (int i = 0; i < 3; i++) {
		float x = i == 0 ? side * (half_width - 0.5) : (i == 1 ? -side * 0.45 : -side * (half_width - 0.08));
		float t = (x - p.x) / d.x;
		if (t <= 0.0) {
			continue;
		}
		vec3 at = p + d * t;
		float shade = exp(-0.35 * abs(at.z - p.z)) ;
		if (at.y < floor_y || at.y > head + 0.35) {
			return mix(colour, vec3(0.10, 0.10, 0.10), shade * 0.6);
		}
		if (i < 2) {
			float row = fract(at.z / 0.86);
			float back = smoothstep(0.0, 0.03, row) * smoothstep(0.24, 0.20, row);
			float cushion = step(at.y, floor_y + 0.45);
			if (at.y < floor_y + 1.18 && max(back, cushion) > 0.5) {
				return seat_colour.rgb * (0.30 + 0.35 * shade) * (i == 0 ? 1.0 : 0.7);
			}
		} else {
			float post = smoothstep(0.42, 0.46, abs(fract(at.z / 1.75) - 0.5));
			if (at.y > sill && at.y < head && post < 0.5) {
				return vec3(0.34, 0.40, 0.44) * (0.45 + 0.55 * shade);
			}
			return vec3(0.17, 0.17, 0.165) * (0.4 + 0.6 * shade);
		}
	}
	return colour;
}

void fragment() {
	int kind = finish;
	vec3 colour = COLOR.rgb;
	float rough = ROUGHNESS_OF[kind];
	float metal = METAL_OF[kind];
	float px = max(fwidth(place.y) + fwidth(place.z) + fwidth(place.x), 1e-5);
	float near_by = 1.0 - smoothstep(0.012, 0.05, px);
	vec3 emitted = vec3(0.0);
	if (kind == LIVERY) {
		colour = livery_colour(place);
	}
	if (kind == HEAD || kind == TAIL) {
		vec4 seen = lamp(UV, extra, kind == HEAD, COLOR.a, fwidth(UV.y) * 1.5);
		colour = seen.rgb;
		vec3 light = kind == HEAD ? vec3(1.0, 0.95, 0.84) : vec3(1.0, 0.045, 0.02);
		emitted = light * seen.a * (kind == HEAD ? head_lamps : 1.0) * mix(kind == HEAD ? 2.6 : 1.3, kind == HEAD ? 9.0 : 4.0, evening);
	} else if (kind == CEILING_LIGHT) {
		emitted = colour * vec3(1.0, 0.91, 0.76) * mix(0.05, 2.4, evening);
	} else if (kind == INNER || kind == SEAT) {
		if (kind == SEAT) {
			// Woven cloth, seen from a seat's distance.
			float weave = sin(place.x * 700.0) * sin((place.y + place.z) * 700.0);
			colour *= 1.0 + (0.14 * weave + 0.20 * (value_noise(vec2(place.x, place.y + place.z) * 46.0) - 0.5)) * (1.0 - smoothstep(0.002, 0.007, px));
		}
		// Lit by its own lamps in the evening; by day only what comes in through the windows.
		// Faces that look down from the lamps are lit best; what stands low or looks away from them is dimmer.
		float shade = 0.62 + 0.22 * outward.y + 0.16 * sin(place.z * 2.4) * near_by;
		emitted = colour * vec3(1.0, 0.86, 0.66) * 0.36 * shade * mix(evening, cab_light, smoothstep(cab_from - 0.05, cab_from + 0.05, -place.z));
		AO = 0.75;
		AO_LIGHT_AFFECT = 0.0;
	} else if (kind == BEACON) {
		emitted = colour * 0.7;
	} else if (kind == WINDOW) {
		vec3 inside = behind_window(place, normalize(ray));
		colour = inside * 0.55;
		emitted = inside * vec3(1.0, 0.86, 0.66) * 1.9 * evening * window_light;
	} else {
		// A thin joint between two panels, and the slight waves of sheet metal in what it mirrors.
		if (kind == PAINT || kind == LIVERY) {
			float joint = min(abs(UV.x), abs(UV.y));
			float line = 1.0 - smoothstep(0.004, 0.005 + px, joint);
			colour *= 1.0 - 0.55 * line * near_by;
			vec3 wave = vec3(sin(place.y * 5.1 + place.z * 1.3), sin(place.z * 2.3 + place.y * 2.0), sin(place.z * 3.7)) * 0.0035;
			NORMAL = normalize(NORMAL + (VIEW_MATRIX * MODEL_MATRIX * vec4(wave, 0.0)).xyz);
		}
		if (kind == ROOF) {
			// Sheets with a rib between them and a seam at every fourth, and the soot of the wire along the middle.
			float from_cab = min(livery.z > 0.5 ? livery.x + place.z : 100.0, livery.w > 0.5 ? livery.x - place.z : 100.0);
			float straight = smoothstep(2.4, 2.8, from_cab);
			float rib = (fract(place.z / 0.9) - 0.5) * 0.9;
			float seam = abs(fract(place.z / 3.6 + 0.375) - 0.5) * 3.6;
			float swell = exp(-rib * rib / 0.0009);
			float seen = straight * (1.0 - smoothstep(0.02, 0.09, px));
			NORMAL = normalize(NORMAL + (VIEW_MATRIX * MODEL_MATRIX * vec4(0.0, 0.0, sign(rib) * swell * 0.55 * seen, 0.0)).xyz);
			colour *= 1.0 + 0.10 * swell * seen;
			colour *= 1.0 - 0.45 * (1.0 - smoothstep(0.006, 0.012 + px, seam)) * seen;
			colour *= mix(1.04, 0.72, smoothstep(0.35, 0.97, outward.y + 0.10 * (value_noise(place.zx * vec2(1.3, 3.0)) - 0.5)));
		}
		if (kind == MATTE || kind == STEEL) {
			colour *= 0.86 + 0.28 * mix(0.5, value_noise(place.zy * 7.0 + place.x * 5.0), near_by);
			rough += 0.12 * value_noise(place.zy * 23.0 + place.x * 11.0) * near_by;
		}
	}
	// Dirt: thick at the bottom, thin streaks higher up, and a grey film on what looks upwards.
	float keeps = DIRT_OF[kind];
	if (keeps > 0.0) {
		vec2 at = vec2(place.z + place.x * 0.7, place.y);
		float cloud = value_noise(at * vec2(1.7, 2.6)) * 0.6 + value_noise(at * vec2(9.0, 3.0)) * 0.4;
		float low = 1.0 - smoothstep(0.25, 1.55, place.y + 0.35 * (cloud - 0.5));
		float up = clamp(outward.y, 0.0, 1.0);
		float amount = keeps * dirt * clamp(low * (0.10 + 0.50 * cloud) + 0.04 * cloud + up * 0.28 * cloud, 0.0, 0.8);
		colour = mix(colour, vec3(0.115, 0.098, 0.080), amount);
		rough = mix(rough, 0.92, amount);
		metal *= 1.0 - 0.7 * amount;
		CLEARCOAT = COAT_OF[kind] * (1.0 - amount);
	} else {
		CLEARCOAT = COAT_OF[kind];
	}
	CLEARCOAT_ROUGHNESS = 0.06;
	ALBEDO = colour;
	ROUGHNESS = rough;
	METALLIC = metal;
	SPECULAR = kind == INNER || kind == SEAT ? 0.2 : 0.5;
	EMISSION = emitted;
}

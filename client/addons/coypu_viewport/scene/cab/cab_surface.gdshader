shader_type spatial;
render_mode cull_back;
// The fittings of a driver's cab (T-327): what a face is made of comes with its corner, UV2.x (see CabShape). The desk's displays, gauges and
// keys show their place on one sheet.
uniform sampler2D sheet : source_color, filter_linear, repeat_disable;
// 0 by day, 1 in the evening: the displays and lamps are toned with the light outside.
uniform float evening = 0.0;
// How bright the displays are, 0 to 1, and whether the cab's lamp burns.
uniform float brightness = 0.8;
uniform float cab_light = 0.0;
// The lamp's place in the car's axes.
uniform vec3 lamp_at = vec3(0.0, 3.0, 0.0);
// 1 for the piece the pointer is on.
instance uniform float pointed = 0.0;
// Where a piece of its own stands in the car, for the lamp's light on it.
instance uniform vec3 stands_at = vec3(0.0);

const int PAINT = 0;
const int MATTE = 1;
const int STEEL = 3;
const int INNER = 7;
const int CEILING_LIGHT = 8;
const int RUBBER = 9;
const int SEAT = 10;
const int WINDOW = 12;

varying vec3 place;
varying vec3 outward;
varying flat int finish;

void vertex() {
	COLOR.rgb = mix(COLOR.rgb / 12.92, pow((COLOR.rgb + 0.055) / 1.055, vec3(2.4)), step(0.04045, COLOR.rgb));
	finish = int(UV2.x + 0.5);
	place = VERTEX;
	outward = NORMAL;
}

float hash(vec3 p) {
	p = fract(p * vec3(0.1031, 0.1030, 0.0973));
	p += dot(p, p.yxz + 33.33);
	return fract((p.x + p.y) * p.z);
}

float grain(vec3 p) {
	vec3 i = floor(p);
	vec3 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(mix(hash(i), hash(i + vec3(1, 0, 0)), f.x), mix(hash(i + vec3(0, 1, 0)), hash(i + vec3(1, 1, 0)), f.x), f.y),
		mix(mix(hash(i + vec3(0, 0, 1)), hash(i + vec3(1, 0, 1)), f.x), mix(hash(i + vec3(0, 1, 1)), hash(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}

void fragment() {
	vec3 colour = COLOR.rgb;
	float px = max(max(fwidth(place.x), fwidth(place.y)), max(fwidth(place.z), 1e-5));
	float near_by = 1.0 - smoothstep(0.0008, 0.003, px);
	float rough = 0.55;
	float metal = 0.0;
	float spec = 0.4;
	vec3 emitted = vec3(0.0);
	if (finish == PAINT) {
		rough = 0.48 + 0.10 * (grain(place * 700.0) - 0.5) * near_by;
	} else if (finish == MATTE || finish == INNER) {
		// A moulded surface with a fine leather grain.
		float g = grain(place * 420.0) - 0.5;
		colour *= 1.0 + 0.22 * g * near_by;
		rough = 0.80 + 0.12 * g * near_by;
		spec = 0.28;
	} else if (finish == STEEL) {
		metal = 0.85;
		rough = 0.34;
	} else if (finish == RUBBER) {
		rough = 0.9;
		spec = 0.2;
	} else if (finish == SEAT) {
		// Woven cloth.
		vec3 w = sin(place * 1900.0);
		colour *= 1.0 + 0.20 * (w.x * w.y + w.z * w.y) * 0.5 * near_by + 0.16 * (grain(place * 60.0) - 0.5);
		rough = 0.95;
		spec = 0.12;
	}
	float lit = 1.0;
	if (finish == WINDOW) {
		// Nine places of the pixel's own patch of the sheet, which has no smaller copies of itself.
		vec2 dx = dFdx(UV) / 3.0;
		vec2 dy = dFdy(UV) / 3.0;
		vec3 shown = vec3(0.0);
		for (int i = 0; i < 9; i++) {
			shown += texture(sheet, UV + dx * float(i % 3 - 1) + dy * float(i / 3 - 1)).rgb / 9.0;
		}
		colour = vec3(0.012);
		rough = 0.16;
		emitted = shown * mix(1.15, 0.42, evening) * mix(0.10, 1.0, brightness * brightness);
	} else if (finish == CEILING_LIGHT) {
		emitted = colour * vec3(1.0, 0.93, 0.80) * 3.2 * cab_light;
	} else {
		// The cab's lamp, reckoned here: it costs no light of the scene.
		vec3 to_lamp = lamp_at - place - stands_at;
		float far = max(length(to_lamp), 0.35);
		float facing = 0.30 + 0.70 * clamp(dot(normalize(outward), to_lamp / far), 0.0, 1.0);
		emitted = colour * vec3(1.0, 0.90, 0.74) * cab_light * facing * mix(0.9, 0.7, evening) / (0.5 + far * far * 0.45);
	}
	emitted += vec3(0.05, 0.30, 0.42) * pointed;
	ALBEDO = colour;
	ROUGHNESS = rough;
	METALLIC = metal;
	SPECULAR = spec;
	EMISSION = emitted;
	// The sky is seen through the windows only, so little of it reaches what looks down or lies low.
	AO = clamp(0.66 + 0.24 * outward.y, 0.4, 0.9);
	AO_LIGHT_AFFECT = 0.0;
}

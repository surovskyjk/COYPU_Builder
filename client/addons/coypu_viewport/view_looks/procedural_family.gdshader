shader_type spatial;
// The procedural material of one family (T-234, ADR 0025 §3): world-space value noise, so no texture file is needed.
// The family index selects the pattern's scale and its amplitude, and the uniforms carry the colour and the response.

uniform int family = 0;
uniform vec3 albedo : source_color = vec3(0.5);
uniform float roughness : hint_range(0.0, 1.0) = 0.8;
uniform float metallic : hint_range(0.0, 1.0) = 0.0;
uniform float variation : hint_range(0.0, 1.0) = 0.1;
// The selection tint of a context node (T-250): the object of each vertex is in UV2.x, as in the context shaders; -1 tints none.
uniform vec4 select_colour : source_color = vec4(1.0, 0.85, 0.2, 1.0);
instance uniform int selected_object = -1;

varying vec3 world_position;

float hash3(vec3 p) {
	p = fract(p * vec3(0.1031, 0.1030, 0.0973));
	p += dot(p, p.yxz + 33.33);
	return fract((p.x + p.y) * p.z);
}

float value_noise(vec3 p) {
	vec3 i = floor(p);
	vec3 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	float n000 = hash3(i);
	float n100 = hash3(i + vec3(1.0, 0.0, 0.0));
	float n010 = hash3(i + vec3(0.0, 1.0, 0.0));
	float n110 = hash3(i + vec3(1.0, 1.0, 0.0));
	float n001 = hash3(i + vec3(0.0, 0.0, 1.0));
	float n101 = hash3(i + vec3(1.0, 0.0, 1.0));
	float n011 = hash3(i + vec3(0.0, 1.0, 1.0));
	float n111 = hash3(i + vec3(1.0, 1.0, 1.0));
	return mix(mix(mix(n000, n100, f.x), mix(n010, n110, f.x), f.y), mix(mix(n001, n101, f.x), mix(n011, n111, f.x), f.y), f.z);
}

void vertex() {
	world_position = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	// Grain size per family: gravel and ballast are coarse, steel and water fine.
	float scale = 2.5;
	if (family == 0 || family == 5) {
		scale = 0.9;
	} else if (family == 2 || family == 8 || family == 6) {
		scale = 6.0;
	}
	float n = 0.65 * value_noise(world_position * scale) + 0.35 * value_noise(world_position * scale * 2.7);
	float shade = 1.0 + variation * (2.0 * n - 1.0);
	vec3 colour = albedo * shade;
	if (selected_object >= 0 && abs(UV2.x - float(selected_object)) < 0.5) {
		colour = mix(colour, select_colour.rgb, 0.5);
	}
	ALBEDO = colour;
	ROUGHNESS = roughness;
	METALLIC = metallic;
}

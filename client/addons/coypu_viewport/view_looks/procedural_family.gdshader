shader_type spatial;
// The procedural material of one family (T-234, T-277, ADR 0025 §3). The family index selects the pattern of
// `surface_patterns.gdshaderinc`, `part` a pattern of its own within the family, and the uniforms carry the colour and the response.

#include "res://addons/coypu_viewport/view_looks/surface_patterns.gdshaderinc"

uniform int family = 0;
// PART_*: what the surface is of. A wood's canopy and an item's leaves are of the grass family, a roof of the asphalt's, a wall of the
// concrete's.
uniform int part = 0;
uniform vec3 albedo : source_color = vec3(0.5);
uniform float roughness : hint_range(0.0, 1.0) = 0.8;
uniform float metallic : hint_range(0.0, 1.0) = 0.0;
uniform float variation : hint_range(0.0, 1.0) = 0.1;
// The surface is drawn this far out along its normal, in metres: a corridor's slope over the finished ground.
uniform float grow_m = 0.0;
// The selection tint of a context node (T-250): the object of each vertex is in UV2.x, as in the context shaders; -1 tints none.
uniform vec4 select_colour : source_color = vec4(1.0, 0.85, 0.2, 1.0);
instance uniform int selected_object = -1;

varying vec3 world_position;
varying vec3 world_normal;

void vertex() {
	VERTEX += NORMAL * grow_m;
	world_position = world_place((MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz);
	world_normal = world_way(MODEL_NORMAL_MATRIX * NORMAL);
}

void fragment() {
	vec3 facing = face_of(dFdx(world_position), dFdy(world_position), normalize(world_normal));
	vec3 u;
	vec3 v;
	vec3 at = world_position + coypu_world_shift;
	vec2 p = surface_plane(at, facing, u, v);
	float footprint = length(fwidth(world_position));
	float upright = 1.0 - smoothstep(0.6, 0.75, abs(facing.y));
	vec3 base = albedo;
	vec3 shade = vec3(1.0);
	vec2 tilt = vec2(0.0);
	float rough = roughness;
	float metal = metallic;
	if (family == 0) {
		shade = stones(p, footprint, 0.055, 1.0, tilt);
	} else if (family == 5) {
		shade = stones(p, footprint, 0.026, 0.75, tilt);
	} else if (family == 4) {
		if (part == PART_CANOPY) {
			// A wood of the leafy trees' own green (T-318): the drawn trees stand in front of it.
			base = mix(vec3(0.044, 0.076, 0.020), vec3(0.074, 0.098, 0.027), plane_noise(p * 0.013).x);
			shade = crowns(p, footprint, upright > 0.5 ? 4.5 : 6.0, tilt);
		} else if (part == PART_LEAVES) {
			shade = crowns(p, footprint, 0.45, tilt);
		} else {
			shade = meadow(p, footprint, tilt);
		}
	} else if (family == 3) {
		if (part == PART_ROOF) {
			// Each building's roof has its own covering: clay tiles, brown ones, or slate; a flat roof is a sheet of the family's colour.
			vec3 own = cell_hash(ivec3(int(UV2.x + 0.5), 5, 1));
			if (abs(facing.y) < 0.985) {
				base = own.x < 0.5 ? vec3(0.235, 0.075, 0.042) : (own.x < 0.72 ? vec3(0.12, 0.062, 0.043) : vec3(0.075, 0.08, 0.09));
				base *= 0.8 + 0.4 * own.y;
				shade = tiles(at, normalize(vec3(-facing.z, 0.0, facing.x)), footprint, tilt);
			} else {
				shade = concrete(p, footprint, 0.0, 0.0, tilt) * (0.9 + 0.5 * own.y);
			}
		} else {
			shade = asphalt(p, footprint, tilt);
		}
	} else if (family == 1) {
		if (part == PART_WALL) {
			// Each building's plaster has its own tint.
			vec3 own = cell_hash(ivec3(int(UV2.x + 0.5), 5, 2));
			base *= mix(vec3(1.10, 1.02, 0.88), vec3(1.0, 1.0, 1.02), own.x) * mix(vec3(1.0), vec3(1.12, 0.92, 0.66), step(0.72, own.z)) * (0.86 + 0.4 * own.y);
			shade = concrete(p, footprint, upright, 0.0, tilt);
		} else {
			shade = concrete(p, footprint, upright, 1.0, tilt);
		}
	} else if (family == 7) {
		shade = timber(p, footprint, upright, tilt);
	} else if (family == 8) {
		// The running surface is worn bright; the web and the foot rust.
		float worn = smoothstep(0.972, 0.99, facing.y);
		vec3 wide = plane_noise(p * vec2(9.0, 7.0));
		base = mix(mix(vec3(0.105, 0.062, 0.042), vec3(0.17, 0.092, 0.055), wide.x), albedo * 1.9, worn);
		rough = mix(0.9, 0.28, worn);
		metal = mix(0.15, metallic, worn);
	} else {
		vec3 wide = plane_noise(p * 1.7);
		shade = vec3(1.0 + 2.0 * variation * (wide.x - 0.5));
		rough = clamp(rough + 0.12 * (wide.y - 0.5), 0.0, 1.0);
	}
	vec3 colour = base * shade;
	if (selected_object >= 0 && abs(UV2.x - float(selected_object)) < 0.5) {
		colour = mix(colour, select_colour.rgb, 0.5);
	}
	NORMAL = normalize(NORMAL + (VIEW_MATRIX * vec4(drawn_way(u * tilt.x + v * tilt.y), 0.0)).xyz);
	ALBEDO = colour;
	ROUGHNESS = rough;
	METALLIC = metal;
}

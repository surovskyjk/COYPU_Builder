// The surfaces of the presentation look (T-277, ADR 0025 §3), one pattern a family, made from the world position: no texture file.
// The family shader and the terrain's shaders share them.
//
// Every pattern is a factor of the family's colour whose mean is 1, and a tilt of the normal. Each of its layers fades to that mean as
// its grain nears the size of a pixel (`grain_fade`, from the pixel's footprint on the surface), so nothing shimmers in the distance, and
// a layer that has faded is not computed.

// The render origin in whole metres: a pattern takes its place from the drawn position plus this, so it stays on its place in the project
// when the render origin moves (F408, `SurfaceGlobals`).
global uniform vec3 coypu_world_shift;
#include "res://addons/coypu_viewport/view_looks/drawn_place.gdshaderinc"

const int PART_PLAIN = 0;
const int PART_CANOPY = 1;
const int PART_LEAVES = 2;
const int PART_ROOF = 3;
const int PART_WALL = 4;

vec3 cell_hash(ivec3 cell) {
	uvec3 v = uvec3(cell) * 1664525u + 1013904223u;
	v.x += v.y * v.z;
	v.y += v.z * v.x;
	v.z += v.x * v.y;
	v ^= v >> uvec3(16u);
	v.x += v.y * v.z;
	v.y += v.z * v.x;
	v.z += v.x * v.y;
	return vec3(v & uvec3(0xffffu)) / 65535.0;
}

// Smooth noise in [0, 1] of cells of 1 m; its three values are independent.
vec3 plane_noise(vec2 p) {
	ivec2 i = ivec2(floor(p));
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(cell_hash(ivec3(i, 7)), cell_hash(ivec3(i + ivec2(1, 0), 7)), f.x),
		mix(cell_hash(ivec3(i + ivec2(0, 1), 7)), cell_hash(ivec3(i + ivec2(1, 1), 7)), f.x), f.y);
}

// The nearest of the jittered points of a grid of 1 m cells: the way to it (xy), its distance (z) and how much farther the next is (w).
// `id` is that point's three random values.
vec4 cells(vec2 p, out vec3 id) {
	ivec2 i = ivec2(floor(p));
	vec2 f = fract(p);
	vec4 best = vec4(0.0, 0.0, 9.0, 9.0);
	id = vec3(0.0);
	for (int y = -1; y <= 1; y++) {
		for (int x = -1; x <= 1; x++) {
			vec3 h = cell_hash(ivec3(i + ivec2(x, y), 3));
			vec2 way = vec2(float(x), float(y)) + 0.04 + 0.92 * h.xy - f;
			float d = length(way);
			if (d < best.z) {
				best = vec4(way, d, best.z);
				id = h.zxy;
			} else if (d < best.w) {
				best.w = d;
			}
		}
	}
	best.w -= best.z;
	return best;
}

// 1 where a grain of `size` metres is well larger than a pixel's `footprint`, 0 where it is not.
float grain_fade(float footprint, float size) {
	return 1.0 - smoothstep(0.3, 0.9, footprint / size);
}

// The way the drawn triangle faces, on the side of the vertex normal `facing`: a mesh with rounded normals still gets the plane of each face.
vec3 face_of(vec3 across, vec3 down, vec3 facing) {
	vec3 face = cross(across, down);
	float size = length(face);
	if (size < 1e-12) {
		return facing;
	}
	return face / size * (dot(face, facing) < 0.0 ? -1.0 : 1.0);
}

// The surface's own plane: the ground plan of what faces up or down, else the height and the way along the axis the wall runs nearer to. It
// is an axis and not the wall's own way, since a place kilometres from the base point turns a rounding of that way into metres.
vec2 surface_plane(vec3 world, vec3 facing, out vec3 u, out vec3 v) {
	vec3 a = abs(facing);
	if (a.y > 0.7) {
		u = vec3(1.0, 0.0, 0.0);
		v = vec3(0.0, 0.0, 1.0);
		return world.xz;
	}
	bool runs_z = a.x > a.z;
	u = runs_z ? vec3(0.0, 0.0, 1.0) : vec3(1.0, 0.0, 0.0);
	v = vec3(0.0, 1.0, 0.0);
	return vec2(runs_z ? world.z : world.x, world.y);
}

// Crushed stone, about `size` metres a stone: each a facet of its own tone and tilt, dark in the gaps between them.
vec3 stones(vec2 p, float footprint, float size, float contrast, inout vec2 tilt) {
	vec3 shade = vec3(1.0);
	float near = grain_fade(footprint, size);
	if (near > 0.0) {
		vec3 id;
		vec2 q = p / size;
		vec3 rough = plane_noise(q * 1.9);
		vec4 stone = cells(q + 0.45 * (rough.xy - 0.5), id);
		float size_of = mix(0.42, 0.8, id.z);
		float gap = smoothstep(0.0, 0.2, stone.w) * (1.0 - smoothstep(size_of, size_of + 0.22, stone.z));
		vec3 tone = mix(vec3(0.74, 0.75, 0.80), vec3(1.46, 1.38, 1.24), id.x) * mix(1.0, 0.7, step(0.84, id.y)) * (0.88 + 0.24 * rough.z);
		shade = mix(shade, mix(vec3(0.42), tone, gap) * 1.18, near * contrast);
		tilt += near * contrast * gap * ((id.yz - 0.5) * 1.5 - 0.7 * stone.xy);
	}
	float clump = grain_fade(footprint, 0.4);
	if (clump > 0.0) {
		shade *= 1.0 + clump * 0.34 * (plane_noise(p * 2.6).x - 0.5);
	}
	vec3 wide = plane_noise(p * 0.21);
	return shade * (1.0 + 0.2 * (wide.x - 0.5)) * mix(vec3(1.05, 1.0, 0.93), vec3(0.96, 1.0, 1.05), wide.y);
}

// A meadow: blades leaning one way in each patch, tufts, and patches of fresher and drier grass.
vec3 meadow(vec2 p, float footprint, inout vec2 tilt) {
	vec3 patches = plane_noise(p * 0.19 + 0.35 * plane_noise(p * 0.7).xy);
	vec3 fields = plane_noise(p * 0.043);
	float dry = clamp(0.62 * patches.x + 0.55 * fields.x - 0.08, 0.0, 1.0);
	vec3 shade = mix(vec3(0.74, 0.92, 0.78), vec3(1.34, 1.10, 0.92), smoothstep(0.2, 0.85, dry));
	float tufts = grain_fade(footprint, 0.3);
	if (tufts > 0.0) {
		vec3 tuft = 0.6 * plane_noise(p * 2.9) + 0.4 * plane_noise(vec2(0.8 * p.x - 0.6 * p.y, 0.6 * p.x + 0.8 * p.y) * 6.7);
		shade *= 1.0 + tufts * 0.6 * (tuft.x - 0.5);
		tilt += tufts * 0.35 * (tuft.yz - 0.5);
	}
	float blades = grain_fade(footprint, 0.028);
	if (blades > 0.0) {
		// Two sheaves of blades crossing at fixed angles; each patch leans to one of them.
		vec2 q = p + 0.035 * (plane_noise(p * 13.0).xy - 0.5);
		vec3 one = plane_noise(vec2(0.921 * q.x + 0.389 * q.y, 0.921 * q.y - 0.389 * q.x) * vec2(17.0, 71.0));
		vec3 two = plane_noise(vec2(0.454 * q.x - 0.891 * q.y, 0.454 * q.y + 0.891 * q.x) * vec2(19.0, 58.0));
		float leaning = smoothstep(0.3, 0.7, patches.y);
		float blade = max(one.x * mix(0.7, 1.0, leaning), two.x * mix(1.0, 0.7, leaning));
		shade *= mix(1.0, 0.42 + 1.06 * blade, blades);
		tilt += blades * 0.5 * (one.yz - 0.5);
	}
	return shade;
}

// Bare earth: clods and small stones.
vec3 earth(vec2 p, float footprint) {
	vec3 wide = plane_noise(p * 0.5);
	vec3 shade = mix(vec3(0.86, 0.84, 0.82), vec3(1.14, 1.12, 1.08), wide.x);
	float clods = grain_fade(footprint, 0.16);
	if (clods > 0.0) {
		vec3 clod = plane_noise(p * 6.3);
		shade *= 1.0 + clods * (0.42 * (clod.x - 0.5) + 0.3 * step(0.8, clod.y) - 0.06);
	}
	return shade;
}

// Tree crowns seen as a wood's outside: domes of about `size` metres, dark where they meet.
vec3 crowns(vec2 p, float footprint, float size, inout vec2 tilt) {
	vec3 id;
	vec4 crown = cells(p / size + 0.3 * (plane_noise(p * 2.7 / size).xy - 0.5), id);
	float round_one = grain_fade(footprint, size);
	float d = clamp(crown.z, 0.0, 1.0);
	vec3 tone = mix(vec3(0.76, 0.86, 0.92), vec3(1.34, 1.16, 0.94), id.x);
	vec3 shade = mix(vec3(1.0), tone * mix(1.20, 0.60, smoothstep(0.15, 0.85, d)) * 1.06, round_one);
	tilt -= round_one * 1.15 * crown.xy;
	float leaves = grain_fade(footprint, 0.5);
	if (leaves > 0.0) {
		vec3 clump = plane_noise(p * 2.1);
		shade *= 1.0 + leaves * 0.6 * (clump.x - 0.5);
		tilt += leaves * 0.6 * (clump.yz - 0.5);
	}
	return shade;
}

// Rolled asphalt: pale and dark aggregate, worn patches, and a few cracks.
vec3 asphalt(vec2 p, float footprint, inout vec2 tilt) {
	vec3 wide = plane_noise(p * 0.33);
	vec3 worn = plane_noise(p * 1.7 + 1.2 * wide.yz);
	vec3 shade = vec3(1.0 + 0.3 * (wide.x - 0.5) + 0.2 * (worn.x - 0.5));
	float grit = grain_fade(footprint, 0.013);
	if (grit > 0.0) {
		vec3 id;
		vec4 stone = cells(p / 0.013, id);
		shade *= mix(1.0, (0.68 + 0.5 * id.x + 0.75 * step(0.88, id.y)) * mix(0.75, 1.0, smoothstep(0.0, 0.2, stone.w)), grit);
		tilt += grit * 0.3 * (id.yz - 0.5);
	}
	float lines = grain_fade(footprint, 0.03) * step(0.56, wide.y);
	if (lines > 0.0) {
		vec3 id;
		vec4 plate = cells(p * 0.62 + 0.22 * worn.yz, id);
		shade *= 1.0 - lines * 0.4 * (1.0 - smoothstep(0.004, 0.016, plate.w));
	}
	return shade;
}

// Cast concrete: pores, faint joints every 2.5 m (`joints`), and on a wall the streaks water leaves.
vec3 concrete(vec2 p, float footprint, float upright, float joints, inout vec2 tilt) {
	vec3 wide = plane_noise(p * 0.6);
	vec3 shade = vec3(1.0 + 0.16 * (wide.x - 0.5)) * mix(vec3(1.02, 1.0, 0.96), vec3(0.98, 1.0, 1.03), wide.y);
	float streaks = grain_fade(footprint, 0.2) * upright;
	if (streaks > 0.0) {
		shade *= 1.0 - streaks * 0.12 * smoothstep(0.52, 0.95, plane_noise(vec2(p.x * 3.1, p.y * 0.22)).x);
	}
	float seam = grain_fade(footprint, 0.07) * joints;
	if (seam > 0.0) {
		vec2 away = abs(fract(p / 2.5 + 0.5) - 0.5) * 2.5;
		float width = max(0.012, footprint);
		shade *= 1.0 - seam * 0.3 * (1.0 - smoothstep(0.5 * width, 1.5 * width, min(away.x, away.y)));
	}
	float pores = grain_fade(footprint, 0.02);
	if (pores > 0.0) {
		vec3 pore = plane_noise(p * 47.0);
		shade *= 1.0 + pores * (0.14 * (pore.x - 0.5) - 0.24 * step(0.9, pore.y) + 0.03);
		tilt += pores * 0.1 * (pore.yz - 0.5);
	}
	return shade;
}

// Rows of roof tiles: a row's step every 0.33 m of height, each tile a tone of its own.
vec3 tiles(vec3 world, vec3 along, float footprint, inout vec2 tilt) {
	float row = world.y / 0.26;
	float course = floor(row);
	float across = dot(world, along) / 0.24 + 0.5 * mod(course, 2.0);
	vec3 id = cell_hash(ivec3(int(floor(across)), int(course), 11));
	vec3 wide = plane_noise(vec2(across * 0.09, row * 0.11));
	vec3 shade = vec3(1.0 + 0.24 * (wide.x - 0.5));
	float near = grain_fade(footprint, 0.22);
	if (near > 0.0) {
		float lip = smoothstep(0.0, 0.16, fract(row));
		float side = smoothstep(0.0, 0.1, abs(fract(across) - 0.5) * -1.0 + 0.5);
		shade *= mix(vec3(1.0), (0.86 + 0.3 * id.x) * mix(0.55, 1.0, lip) * mix(0.8, 1.0, side) * vec3(1.05), near);
		tilt.y += near * 0.25 * (1.0 - lip);
	}
	return shade;
}

// Sawn timber: grain along the piece's height, or along x on a face that lies flat, and a few cracks.
vec3 timber(vec2 p, float footprint, float upright, inout vec2 tilt) {
	vec2 q = upright > 0.5 ? p.xy : p.yx;
	vec3 wide = plane_noise(q * vec2(2.3, 0.7));
	vec3 shade = vec3(1.0 + 0.3 * (wide.x - 0.5));
	float grain = grain_fade(footprint, 0.02);
	if (grain > 0.0) {
		vec3 line = plane_noise(q * vec2(58.0, 1.6) + 3.0 * wide.yz);
		shade *= 1.0 + grain * (0.5 * (line.x - 0.5) - 0.35 * step(0.86, line.y) + 0.05);
		tilt.x += grain * 0.3 * (line.z - 0.5);
	}
	return shade;
}

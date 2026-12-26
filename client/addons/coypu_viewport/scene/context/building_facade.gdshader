shader_type spatial;
render_mode cull_disabled;
// A building of the presentation and VR looks (T-318), one material for all of them: plaster or brick with rows of windows, a door, a
// plinth and the eaves' shade on the walls, and tiles or felt on the roofs, all drawn from the place on the wall (CUSTOM0, the `facade`
// numbers of the backend) and from the building's own number (UV2.y). No texture file. Every detail fades to its mean as it nears a pixel.

#include "res://addons/coypu_viewport/view_looks/surface_patterns.gdshaderinc"

const float STOREY = 3.0;
const float WINDOW_SILL = 0.85;
const float PLINTH = 0.45;

uniform vec4 select_colour : source_color = vec4(1.0, 0.85, 0.2, 1.0);
instance uniform int selected_object = -1;
// 1 by day, 0 once the sun is down: lit windows show in the evening.
global uniform float coypu_daylight;

varying vec4 place;
varying vec3 world;
varying vec3 looking;

void vertex() {
	place = CUSTOM0;
	world = world_place((MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz);
	looking = world_way(MODEL_NORMAL_MATRIX * NORMAL);
}

// 1 inside the box of half size `h` round 0, its edge `w` wide.
float box(vec2 p, vec2 h, float w) {
	vec2 d = abs(p) - h;
	return 1.0 - smoothstep(-0.5 * w, 0.5 * w, max(d.x, d.y));
}

vec3 rgb(float r, float g, float b) {
	return pow(vec3(r, g, b), vec3(2.2));
}

vec3 plaster_of(float own) {
	float k = own * 9.0;
	if (k < 1.3) return rgb(0.80, 0.76, 0.67);
	if (k < 2.7) return rgb(0.77, 0.68, 0.50);
	if (k < 3.8) return rgb(0.72, 0.61, 0.44);
	if (k < 4.8) return rgb(0.68, 0.66, 0.61);
	if (k < 5.8) return rgb(0.70, 0.54, 0.45);
	if (k < 6.7) return rgb(0.62, 0.64, 0.52);
	if (k < 8.1) return rgb(0.74, 0.69, 0.58);
	return rgb(0.55, 0.37, 0.30);
}

vec3 tile_of(float own) {
	if (own < 0.30) return rgb(0.52, 0.32, 0.24);
	if (own < 0.52) return rgb(0.44, 0.27, 0.21);
	if (own < 0.72) return rgb(0.37, 0.28, 0.24);
	if (own < 0.86) return rgb(0.33, 0.31, 0.30);
	return rgb(0.34, 0.35, 0.37);
}

void fragment() {
	float seed = UV2.y;
	vec3 own = cell_hash(ivec3(int(seed * 65535.0), 31, 8));
	vec3 more = cell_hash(ivec3(int(seed * 65535.0), 47, 9));
	vec3 at = world + coypu_world_shift;
	float footprint = length(fwidth(world));
	vec3 n = normalize(looking);
	vec3 colour;
	vec3 glow = vec3(0.0);
	float rough = 0.92;
	float shine = 0.25;
	if (abs(place.z) > 0.0) {
		float wall = abs(place.z);
		float x = place.x + 0.5 * wall;
		float y = place.y;
		float eaves = place.w;
		float edge = max(footprint, 0.004);
		// Every wall takes its bays from its own length and its rows from its own height, so no window is cut by a corner or a roof.
		float rows = max(1.0, floor(eaves / STOREY + 0.35));
		float storey = eaves / rows;
		float bay = mix(2.5, 3.5, own.z);
		float bays = wall < 2.2 ? 0.0 : max(1.0, floor((wall - 0.8) / bay + 0.4));
		float pitch = (wall - 0.8) / max(bays, 1.0);
		float column = clamp(floor((x - 0.4) / pitch), 0.0, max(bays - 1.0, 0.0));
		float row = clamp(floor(y / storey), 0.0, rows - 1.0);
		vec2 p = vec2(x - 0.4 - (column + 0.5) * pitch, y - row * storey);
		vec2 half_window = vec2(min(mix(0.5, 0.75, more.x), 0.36 * pitch), min(mix(0.62, 0.78, more.y), 0.5 * (storey - 1.15)));
		if (eaves > 13.0 && more.z > 0.5) {
			half_window.x = min(1.05, 0.40 * pitch);
		}
		vec2 middle = vec2(0.0, WINDOW_SILL + half_window.y);
		bool shown = bays > 0.0 && y >= 0.0 && y < eaves;
		vec3 room = cell_hash(ivec3(int(column) + 64 * int(row), int(seed * 65535.0), int(abs(n.x) * 7.0 + 3.0 * n.z + 20.0)));
		shown = shown && (rows * bays < 3.0 || room.z > 0.05);
		// The door: in the middle bay of the front's ground floor.
		bool door = place.z < 0.0 && row < 0.5 && column == floor(0.5 * bays) && bays > 0.0 && y >= 0.0;
		// A gable's own small window under the ridge.
		if (y > eaves && wall > 5.5) {
			p = vec2(x - 0.5 * wall, y - eaves);
			half_window = vec2(0.42, 0.55);
			middle = vec2(0.0, 0.95);
			shown = true;
			room = own.yzx;
		}
		vec3 plaster = plaster_of(own.x) * (0.9 + 0.16 * own.y);
		vec3 stain = plane_noise(vec2(dot(at.xz, vec2(0.8, 0.6)), at.y) * vec2(0.35, 0.16));
		colour = plaster * (0.93 + 0.14 * stain.x);
		if (own.x > 0.9) {
			// Brick: its courses close by, its mean far away.
			float near = grain_fade(footprint, 0.06);
			if (near > 0.0) {
				vec2 b = vec2(x / 0.25, y / 0.075);
				b.x += 0.5 * mod(floor(b.y), 2.0);
				vec2 mortar = smoothstep(vec2(0.0), vec2(0.06, 0.16), 0.5 - abs(fract(b) - 0.5));
				float brick = 0.82 + 0.36 * cell_hash(ivec3(ivec2(floor(b)), 5)).x;
				colour = mix(colour, mix(rgb(0.62, 0.58, 0.53), colour * brick, mortar.x * mortar.y), near);
			}
		}
		float grain = grain_fade(footprint, 0.02);
		if (grain > 0.0) {  // the plaster's own coat, seen from a few steps: a wall without windows is no blank sheet
			vec2 q = vec2(x, y);
			colour *= 1.0 + grain * (0.22 * (plane_noise(q * 46.0).x - 0.5) + 0.16 * (plane_noise(q * vec2(7.0, 9.0)).y - 0.5));
		}
		float streaks = grain_fade(footprint, 0.25);
		if (streaks > 0.0) {
			colour *= 1.0 - 0.10 * streaks * smoothstep(0.55, 0.95, plane_noise(vec2(x * 2.6, y * 0.18) + 40.0 * own.xy).x);
		}
		// A band between the ground floor and the next, and the lighter strip under the eaves.
		if (rows > 1.5 && more.x > 0.45) {
			colour = mix(colour, plaster * 1.14, box(vec2(0.0, y - storey), vec2(1.0, 0.09), edge));
		}
		colour = mix(colour, plaster * 1.12, box(vec2(0.0, y - eaves + 0.12), vec2(1.0, 0.12), edge) * step(y, eaves));
		vec3 stone = mix(rgb(0.50, 0.48, 0.45), plaster * 0.55, step(0.5, more.z));
		colour = mix(colour, stone * (0.9 + 0.2 * stain.y), 1.0 - smoothstep(PLINTH - 0.5 * edge, PLINTH + 0.5 * edge, y));
		if (door) {
			vec2 q = vec2(p.x, y - 1.08);
			float wide = min(mix(0.52, 0.8, own.y), 0.4 * pitch);
			float surround = box(q, vec2(wide + 0.14, 1.20), edge);
			float leaf = box(q, vec2(wide, 1.08), edge);
			vec3 wood = own.z < 0.35 ? rgb(0.36, 0.24, 0.16) : (own.z < 0.6 ? rgb(0.22, 0.30, 0.25) : (own.z < 0.8 ? rgb(0.45, 0.46, 0.47) : rgb(0.42, 0.18, 0.14)));
			float panel = box(vec2(abs(q.x) - 0.5 * wide, abs(q.y + 0.1) - 0.48), vec2(0.34 * wide, 0.38), edge);
			colour = mix(colour, plaster * 1.2, surround);
			colour = mix(colour, wood * mix(1.0, 0.72, panel * grain_fade(footprint, 0.2)), leaf);
			rough = mix(rough, 0.55, leaf);
		} else if (shown) {
			vec2 q = p - middle;
			float surround = box(q, half_window + 0.13, edge) * step(more.y, 0.6);
			colour = mix(colour, plaster * 1.18, surround);
			// The sill, and the dark line of the reveal under the lintel, which gives the window its depth.
			float sill = box(q + vec2(0.0, half_window.y + 0.06), vec2(half_window.x + 0.1, 0.045), edge);
			float frame = box(q, half_window, edge);
			float glass_x = abs(abs(q.x) - 0.5 * half_window.x);
			float glass = box(vec2(glass_x, q.y), vec2(0.5 * half_window.x - 0.055, half_window.y - 0.075), edge);
			vec3 frame_colour = more.z < 0.7 ? rgb(0.88, 0.87, 0.84) : rgb(0.40, 0.29, 0.21);
			float reveal = smoothstep(half_window.y - 0.16, half_window.y, q.y) + smoothstep(half_window.x - 0.09, half_window.x, -q.x);
			// Behind the glass: a dark room, and in some rooms a pale curtain at the sides or a blind.
			float curtain = room.x < 0.45 ? smoothstep(0.45, 0.6, abs(q.x) / half_window.x) : (room.x < 0.6 ? step(0.1, q.y) : 0.0);
			vec3 inside = mix(rgb(0.13, 0.14, 0.16), rgb(0.55, 0.53, 0.48), curtain * 0.8);
			vec3 mirrored = reflect(-world_way((INV_VIEW_MATRIX * vec4(VIEW, 0.0)).xyz), n);
			vec3 sky = mix(vec3(0.30, 0.34, 0.33), vec3(0.42, 0.62, 0.86), smoothstep(-0.12, 0.35, mirrored.y + 0.06 * (room.y - 0.5)));
			float gleam = mix(0.16, 0.92, pow(1.0 - clamp(dot(VIEW, normalize(NORMAL)), 0.0, 1.0), 3.0)) * coypu_daylight;
			colour = mix(colour, frame_colour, frame);
			colour = mix(colour, inside * (1.0 - gleam), glass);
			colour *= 1.0 - 0.45 * clamp(reveal, 0.0, 1.0) * frame;
			colour = mix(colour, plaster * 1.25, sill);
			float lit = step(0.62, room.y) * (1.0 - coypu_daylight);
			glow = glass * (sky * gleam * 0.75 + lit * mix(vec3(0.42, 0.22, 0.07), vec3(0.46, 0.33, 0.17), room.z) * mix(0.75, 1.25, curtain));
			rough = mix(rough, 0.12, glass);
			shine = mix(shine, 0.6, glass);
		}
		// The eaves shade the top of the wall, and the ground's damp darkens its foot.
		colour *= mix(0.72, 1.0, smoothstep(0.0, 0.75, abs(eaves - y) + step(eaves, y)));
		colour *= mix(0.84, 1.0, smoothstep(-0.2, 0.5, y));
	} else if (place.w < 1.5) {
		vec3 tone = tile_of(own.y) * (0.85 + 0.3 * more.x);
		vec3 wide = plane_noise(at.xz * 0.5);
		colour = tone * (0.92 + 0.16 * wide.x);
		colour = mix(colour, tone * vec3(0.72, 0.80, 0.66), 0.5 * smoothstep(0.6, 0.95, plane_noise(at.xz * 1.9).y));
		// The courses keep their lines farther than the joints do, since a slope is mostly seen from below, along its fall.
		float courses = grain_fade(fwidth(place.y), 0.31);
		float near = grain_fade(fwidth(place.x), 0.24) * courses;
		if (courses > 0.0) {
			vec2 t = vec2(place.x / 0.24, place.y / 0.31);
			t.x += 0.5 * mod(floor(t.y), 2.0);
			float lip = smoothstep(0.0, 0.18, fract(t.y));
			float side = smoothstep(0.0, 0.14, 0.5 - abs(fract(t.x) - 0.5));
			colour *= mix(1.0, mix(0.55, 1.05, lip), courses);
			colour *= mix(1.0, (0.86 + 0.32 * cell_hash(ivec3(ivec2(floor(t)), 11)).x) * mix(0.72, 1.06, side), near);
		}
		rough = 0.85;
	} else if (place.w < 2.5) {
		vec3 wide = plane_noise(at.xz * 0.33);
		colour = mix(rgb(0.40, 0.40, 0.40), rgb(0.56, 0.54, 0.50), own.y) * (0.82 + 0.36 * wide.x);
		float seam = grain_fade(footprint, 0.1);
		colour *= 1.0 - 0.28 * seam * (1.0 - smoothstep(0.02, 0.05, abs(fract(place.x / 1.1) - 0.5) * 1.1));
	} else if (place.w > 3.5) {
		colour = rgb(0.47, 0.30, 0.24) * (0.8 + 0.4 * plane_noise(at.xy * 2.0 + at.z).x);
	} else {
		colour = more.y < 0.4 ? rgb(0.80, 0.78, 0.73) : (more.y < 0.75 ? rgb(0.42, 0.32, 0.25) : rgb(0.55, 0.55, 0.54));
		colour *= n.y < -0.5 ? 0.6 : 1.0;
	}
	if (selected_object >= 0 && abs(UV2.x - float(selected_object)) < 0.5) {
		colour = mix(colour, select_colour.rgb, 0.5);
	}
	ALBEDO = colour;
	EMISSION = glow;
	ROUGHNESS = rough;
	SPECULAR = shine;
}

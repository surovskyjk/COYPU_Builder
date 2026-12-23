shader_type spatial;
// A rail (T-290): dark steel with the bright band a running wheel keeps on its head (T-279).
//
// A rail's head is 7 cm wide. From the side it is seen at a slant, so past some 20 m its top is less than a pixel high and showed as
// dashes. The far edge of the head's top is therefore raised on the screen until the top is `min_width_px` wide; seen from along the
// track, where the head stands upright on the screen, each edge takes half of it. The near edge of a head seen from the side stays, so
// a rail never grows down over the paving in front of it.

uniform vec3 albedo : source_color = vec3(0.30, 0.31, 0.33);
uniform float metallic = 0.7;
uniform float roughness = 0.3;
// The texture coordinate u is the distance along the rail's outline from the edge of its running surface, in metres, so the band is the
// first `band_m` of it and the two edges of the head's top have a u under `edge_m`.
uniform float band_m = 0.05;
uniform float edge_m = 0.08;
// Half the width of the head's top, in metres.
uniform float half_top_m = 0.026;
// The factors of the band. It is less metallic, so it stays bright under a dark sky.
uniform float band_albedo = 7.0;
uniform float band_metallic = 0.4;
uniform float band_roughness = 1.3;
uniform float min_width_px = 1.6;
// The least width is full up to the first distance and gone at the second, so far tracks do not merge into a sheet.
uniform float full_to_m = 200.0;
uniform float gone_at_m = 800.0;
// A street's paving is level with the rail's top, so the rail is drawn nearer than it is by this fraction of its distance: 1 cm at 20 m.
// Z_CLIP_SCALE is not that: its shift is the same in the depth buffer at every distance, metres at 20 m, and showed the rail's side
// through the paving.
uniform float camera_pull = 0.0005;

void vertex() {
	vec3 here = (MODELVIEW_MATRIX * vec4(VERTEX, 1.0)).xyz;
	vec3 up = normalize((VIEW_MATRIX * vec4(0.0, 1.0, 0.0, 0.0)).xyz);
	vec3 facing = normalize(mat3(MODELVIEW_MATRIX) * NORMAL);
	float rise = dot(facing, up);
	float away = -here.z;
	vec3 moved = vec3(0.0);
	bool seen = PROJECTION_MATRIX[3][3] == 0.0 && !IN_SHADOW_PASS;
	if (seen && UV.x < edge_m && rise > 0.55 && away > 0.5) {
		vec3 out_dir = normalize(facing - up * rise);
		vec3 middle = here - out_dir * half_top_m;
		vec3 along = cross(up, out_dir);
		float depth = max(-middle.z, 0.5);
		// The directions along and across the rail on the screen, by the derivative of the projection.
		vec2 line = along.xy * depth + middle.xy * along.z;
		vec2 across = out_dir.xy * depth + middle.xy * out_dir.z;
		if (length(line) > 1e-5 * depth) {
			line = normalize(line);
			vec2 side = vec2(line.y, -line.x);
			float reach = dot(across, side);
			side *= reach < 0.0 ? -1.0 : 1.0;
			float px_per_m = 0.5 * VIEWPORT_SIZE.y * abs(PROJECTION_MATRIX[1][1]) / depth;
			float drawn_px = abs(reach) / depth * half_top_m * px_per_m;
			float least = min_width_px * (1.0 - smoothstep(full_to_m, gone_at_m, depth));
			float missing = least * (0.5 + 0.5 * side.y) - drawn_px;
			if (missing > 0.0) {
				moved = vec3(side * missing / px_per_m, 0.0);
			}
		}
	}
	if (seen) {
		VERTEX += transpose(mat3(MODELVIEW_MATRIX)) * (moved - (here + moved) * camera_pull);
	}
}

void fragment() {
	float edge = max(fwidth(UV.x), 1e-5);
	float band = 1.0 - smoothstep(band_m - 0.5 * edge, band_m + 0.5 * edge, UV.x);
	ALBEDO = albedo * mix(1.0, band_albedo, band);
	METALLIC = metallic * mix(1.0, band_metallic, band);
	ROUGHNESS = roughness * mix(1.0, band_roughness, band);
}

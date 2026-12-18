// The six faces of a 360° panorama turned into one equirectangular image (T-235 Part A, contract 3). Drawn on a rectangle that fills
// the output: UV runs left to right and top to bottom. The mapping is CubeToEquirect's (cube_to_equirect.gd), which the tests check:
// the centre column faces the heading (-Z), the middle row is the level horizon, longitude grows to the right, and each face is
// sampled bilinearly with its edges clamped.
shader_type canvas_item;
render_mode unshaded, blend_disabled;

uniform sampler2D face_px : filter_linear, repeat_disable;
uniform sampler2D face_nx : filter_linear, repeat_disable;
uniform sampler2D face_py : filter_linear, repeat_disable;
uniform sampler2D face_ny : filter_linear, repeat_disable;
uniform sampler2D face_pz : filter_linear, repeat_disable;
uniform sampler2D face_nz : filter_linear, repeat_disable;

vec2 face_uv(vec3 d, vec3 forward, vec3 up) {
	vec3 right = cross(forward, up);
	float depth = dot(d, forward);
	return vec2((dot(d, right) / depth + 1.0) * 0.5, (1.0 - dot(d, up) / depth) * 0.5);
}

void fragment() {
	float longitude = (UV.x - 0.5) * TAU;
	float latitude = (0.5 - UV.y) * PI;
	vec3 d = vec3(sin(longitude) * cos(latitude), sin(latitude), -cos(longitude) * cos(latitude));
	vec3 a = abs(d);
	vec4 colour;
	if (a.x >= a.y && a.x >= a.z) {
		if (d.x >= 0.0) {
			colour = texture(face_px, face_uv(d, vec3(1.0, 0.0, 0.0), vec3(0.0, 1.0, 0.0)));
		} else {
			colour = texture(face_nx, face_uv(d, vec3(-1.0, 0.0, 0.0), vec3(0.0, 1.0, 0.0)));
		}
	} else if (a.y >= a.z) {
		if (d.y >= 0.0) {
			colour = texture(face_py, face_uv(d, vec3(0.0, 1.0, 0.0), vec3(0.0, 0.0, 1.0)));
		} else {
			colour = texture(face_ny, face_uv(d, vec3(0.0, -1.0, 0.0), vec3(0.0, 0.0, -1.0)));
		}
	} else {
		if (d.z >= 0.0) {
			colour = texture(face_pz, face_uv(d, vec3(0.0, 0.0, 1.0), vec3(0.0, 1.0, 0.0)));
		} else {
			colour = texture(face_nz, face_uv(d, vec3(0.0, 0.0, -1.0), vec3(0.0, 1.0, 0.0)));
		}
	}
	COLOR = vec4(colour.rgb, 1.0);
}

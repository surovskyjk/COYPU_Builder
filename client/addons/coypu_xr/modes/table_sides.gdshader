shader_type spatial;
render_mode cull_back;
// The cut side of the ground on VR's table (T-340): a thin dark line of topsoil under the ground's line, then earth in faint layers that
// follow it. UV.x runs along the table's edge, UV.y down from the ground, both in metres of the room. UV2.x is 1 on the
// cut side of the track's bed: broken stone.

uniform vec3 topsoil : source_color = vec3(0.23, 0.19, 0.13);
uniform vec3 earth : source_color = vec3(0.52, 0.42, 0.30);
uniform vec3 stone : source_color = vec3(0.42, 0.40, 0.37);
uniform vec3 deep : source_color = vec3(0.40, 0.34, 0.27);

float grain(vec2 at) {
	vec2 cell = floor(at);
	return fract(sin(dot(cell, vec2(12.9898, 78.233))) * 43758.5453);
}

void fragment() {
	float down = UV.y;
	float px = max(fwidth(down), 1e-6);
	float layers = 0.5 + 0.5 * sin(down * 420.0 + 0.7 * sin(UV.x * 21.0) + 0.4 * sin(UV.x * 57.0));
	layers = mix(layers, 0.5, clamp(px * 200.0, 0.0, 1.0));
	vec3 colour = mix(earth, deep, smoothstep(0.004, 0.07, down)) * (0.93 + 0.12 * layers);
	colour = mix(topsoil, colour, smoothstep(0.0035 - px, 0.0035 + px, down));
	vec3 broken = stone * mix(0.65 + 0.55 * grain(UV * 330.0 + sin(UV.yx * 510.0) * 0.35), 0.93, clamp(px * 330.0, 0.0, 1.0));
	ALBEDO = mix(colour, broken, step(0.5, UV2.x));
	ROUGHNESS = 1.0;
	SPECULAR = 0.1;
}

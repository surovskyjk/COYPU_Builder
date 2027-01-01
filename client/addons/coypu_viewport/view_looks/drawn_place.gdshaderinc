// The place in the world of a drawn place (T-340). A pattern is laid in metres of the world, but on the table in VR the world is drawn small,
// turned and moved, so what a shader calls the world position is a place in the room there. Everywhere else the two are the same.
// `SurfaceGlobals.set_drawn_place` sets both; `coypu_metres_per_drawn` is 1 off the table.

#ifndef COYPU_DRAWN_PLACE
#define COYPU_DRAWN_PLACE
global uniform mat4 coypu_drawn_to_world;
global uniform float coypu_metres_per_drawn;

vec3 world_place(vec3 drawn) {
	return (coypu_drawn_to_world * vec4(drawn, 1.0)).xyz;
}

// The direction in the world of a drawn direction, and back.
vec3 world_way(vec3 drawn) {
	return mat3(coypu_drawn_to_world) * drawn / coypu_metres_per_drawn;
}

vec3 drawn_way(vec3 way) {
	return transpose(mat3(coypu_drawn_to_world)) * way / coypu_metres_per_drawn;
}
#endif

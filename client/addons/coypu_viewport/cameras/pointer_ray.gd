class_name PointerRay
extends RefCounted
## Where a pointer in the 3D view points (T-199 item 11): the ray of a camera through a screen position, met with a horizontal plane. The
## library's and the measure tool's pointers both read the ground this way, and the measure tool needs it without the library.


## Where the ray of `camera` through `screen` meets the horizontal plane at Godot height `y`: a [Vector3], or null when it runs along the
## plane, away from it, or past the far plane. A perspective and an orthographic (plan) camera alike.
static func plane_hit(camera: Camera3D, screen: Vector2, y: float) -> Variant:
	var origin := camera.project_ray_origin(screen)
	var direction := camera.project_ray_normal(screen)
	if absf(direction.y) < 1e-9:
		return null
	var t: float = (y - float(origin.y)) / float(direction.y)
	if t <= 0.0 or t > camera.far:
		return null
	return Vector3(float(origin.x) + float(direction.x) * t, y, float(origin.z) + float(direction.z) * t)

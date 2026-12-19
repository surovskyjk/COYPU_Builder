class_name ReviewCamera
extends RefCounted
## A review topic's camera between the Godot view and the world (T-230, ADR 0028 §5). The world camera is a dictionary:
##
## - `kind`: [constant PERSPECTIVE] or [constant ORTHOGONAL];
## - `position`: (E, N, H) in the project CRS, a [PackedFloat64Array];
## - `direction` and `up`: unit vectors in (E, N, H) axes, [PackedFloat64Array]s;
## - `fov_deg`: the vertical field of view in degrees (perspective), or `scale`: the height of the view in metres (orthogonal).
##
## [method from_godot] and [method to_godot] go through [Origin] (ADR 0026 §3): a render-space position becomes (E, N, H) with
## [method Origin.from_render], and (E, N, H) becomes a render position with [method Origin.to_base64] and [method Origin.local_of], so
## the floating origin's offset is added in float64 before anything is narrowed. A direction has no position, so its axes are only
## swapped: Godot (x, y, z) is (E, H, −N). The wire's `CameraDTO` names the lens `field_of_view` and `view_to_world_scale`
## ([method to_wire], [method from_wire]).
##
## [method apply_viewpoint] shows a world camera in the app: a perspective one through the orbit rig, which then stands at its
## position and looks along its direction, an orthogonal one through the plan view, centred under it at its height of view.

const PERSPECTIVE := "perspective"
const ORTHOGONAL := "orthogonal"
## The field of view a camera without one gets: the orbit rig's default.
const DEFAULT_FOV_DEG := 75.0
## The plan view stands its camera this far above the ground it looks at, at least and at most (`PlanViewMode`'s own limits).
const PLAN_MIN_ALTITUDE_M := 400.0
const PLAN_MAX_ALTITUDE_M := 15000.0


## The world camera of `camera`, as it is drawn now.
static func from_godot(camera: Camera3D) -> Dictionary:
	var pose := camera.global_transform if camera.is_inside_tree() else camera.transform
	var world := {
		"kind": ORTHOGONAL if camera.projection == Camera3D.PROJECTION_ORTHOGONAL else PERSPECTIVE,
		"position": Origin.from_render(pose.origin),
		"direction": world_vector(-pose.basis.z.normalized()),
		"up": world_vector(pose.basis.y.normalized()),
	}
	if world["kind"] == ORTHOGONAL:
		world["scale"] = float(camera.size)
	else:
		world["fov_deg"] = vertical_fov(camera)
	return world


## The world camera of a stored pose (T-239): [method from_godot]'s conversion, from a pose kept rather than a live camera. `position`
## is base-relative in float64 (Godot axes), so a shift of the render origin since the pose was kept changes nothing; `basis` gives the
## view's direction (−Z) and up (+Y); `fov_deg` is the vertical field of view. `aspect` (width over height) is kept as `aspect`; the
## wire's `CameraDTO` has no field for it, so [method to_wire] leaves it out.
static func from_pose(position: PackedFloat64Array, basis: Basis, fov_deg: float, aspect: float) -> Dictionary:
	return {
		"kind": PERSPECTIVE,
		"position": Origin.from_render64(Origin.diff64(position, Origin.render_origin())),
		"direction": world_vector(-basis.z.normalized()),
		"up": world_vector(basis.y.normalized()),
		"fov_deg": fov_deg,
		"aspect": aspect,
	}


## Applies the world camera `world` to `camera`: its pose, its projection and its lens.
static func to_godot(world: Dictionary, camera: Camera3D) -> void:
	var position: PackedFloat64Array = world["position"]
	var origin := Origin.local_of(Origin.to_base64(position[0], position[1], position[2]))
	var pose := Transform3D(look_basis(godot_vector(world["direction"]), godot_vector(world["up"])), origin)
	if camera.is_inside_tree():
		camera.global_transform = pose
	else:
		camera.transform = pose
	if String(world.get("kind", PERSPECTIVE)) == ORTHOGONAL:
		camera.projection = Camera3D.PROJECTION_ORTHOGONAL
		camera.size = float(world.get("scale", camera.size))
	else:
		camera.projection = Camera3D.PROJECTION_PERSPECTIVE
		camera.keep_aspect = Camera3D.KEEP_HEIGHT
		camera.fov = float(world.get("fov_deg", DEFAULT_FOV_DEG))


## The camera in Godot axes relative to the base point, float64 (`position`, `direction`, `up`), for a comparison with
## `shared/golden/bcf_camera.json`'s `godot` form. Nothing is narrowed.
static func to_base(world: Dictionary) -> Dictionary:
	var position: PackedFloat64Array = world["position"]
	return {
		"position": Origin.to_base64(position[0], position[1], position[2]),
		"direction": godot64(world["direction"]),
		"up": godot64(world["up"]),
	}


## The inverse of [method to_base]: a base-relative Godot camera (float64) as its world position and directions.
static func from_base(base: Dictionary) -> Dictionary:
	var at: PackedFloat64Array = base["position"]
	var origin := Origin.render_origin()
	return {
		"position": Origin.from_render64(Origin.diff64(at, origin)),
		"direction": world64(base["direction"]),
		"up": world64(base["up"]),
	}


## A Godot direction as (E, N, H): (x, −z, y), widened to float64.
static func world_vector(v: Vector3) -> PackedFloat64Array:
	return PackedFloat64Array([float(v.x), -float(v.z), float(v.y)])


## An (E, N, H) direction as a Godot direction: (E, H, −N).
static func godot_vector(v: PackedFloat64Array) -> Vector3:
	return Vector3(v[0], v[2], -v[1])


static func godot64(v: PackedFloat64Array) -> PackedFloat64Array:
	return PackedFloat64Array([v[0], v[2], -v[1]])


static func world64(v: PackedFloat64Array) -> PackedFloat64Array:
	return PackedFloat64Array([v[0], -v[2], v[1]])


## The basis of a camera that looks along `forward` with `up` as near its screen's up as the view allows. A `up` along the view is
## replaced by the world's up, or by north when the view looks straight up or down.
static func look_basis(forward: Vector3, up: Vector3) -> Basis:
	var back := -forward.normalized()
	var right := up.cross(back)
	if right.length_squared() < 1e-12:
		right = Vector3.UP.cross(back)
	if right.length_squared() < 1e-12:
		right = Vector3.FORWARD.cross(back)
	right = right.normalized()
	return Basis(right, back.cross(right), back)


## The vertical field of view of `camera` in degrees: its `fov` when it keeps its height, else the width's angle carried to the height
## through the viewport's aspect ratio.
static func vertical_fov(camera: Camera3D) -> float:
	if camera.keep_aspect == Camera3D.KEEP_HEIGHT or not camera.is_inside_tree():
		return float(camera.fov)
	var size := camera.get_viewport().get_visible_rect().size
	if size.x <= 0.0 or size.y <= 0.0:
		return float(camera.fov)
	return rad_to_deg(2.0 * atan(tan(deg_to_rad(camera.fov) * 0.5) * size.y / size.x))


## The wire's `CameraDTO` of a world camera.
static func to_wire(world: Dictionary) -> Dictionary:
	var orthogonal := String(world.get("kind", PERSPECTIVE)) == ORTHOGONAL
	return {
		"kind": ORTHOGONAL if orthogonal else PERSPECTIVE,
		"position": Array(world["position"]),
		"direction": Array(world["direction"]),
		"up": Array(world["up"]),
		"field_of_view": null if orthogonal else float(world.get("fov_deg", DEFAULT_FOV_DEG)),
		"view_to_world_scale": float(world.get("scale", 1.0)) if orthogonal else null,
	}


## A world camera of the wire's `CameraDTO`.
static func from_wire(dto: Dictionary) -> Dictionary:
	var orthogonal := String(dto.get("kind", PERSPECTIVE)) == ORTHOGONAL
	var world := {
		"kind": ORTHOGONAL if orthogonal else PERSPECTIVE,
		"position": _float64(dto.get("position", [])),
		"direction": _float64(dto.get("direction", [])),
		"up": _float64(dto.get("up", [])),
	}
	if orthogonal:
		world["scale"] = float(dto["view_to_world_scale"]) if dto.get("view_to_world_scale") != null else 1.0
	else:
		world["fov_deg"] = float(dto["field_of_view"]) if dto.get("field_of_view") != null else DEFAULT_FOV_DEG
	return world


static func _float64(values: Variant) -> PackedFloat64Array:
	var out := PackedFloat64Array([0.0, 0.0, 0.0])
	if values is Array or values is PackedFloat64Array or values is PackedFloat32Array:
		for index in mini(3, values.size()):
			out[index] = float(values[index])
	return out


## Shows `world` in the app through `manager`: a perspective camera through the orbit rig, which stands at its position and looks along
## its direction at once ([method OrbitCamera.look_from]); an orthogonal one through the plan view, when the manager holds one, centred
## under the camera at its height of view and turned to the quarter nearest its up. Returns the mode it shows.
static func apply_viewpoint(world: Dictionary, manager: CameraManager) -> CameraManager.Mode:
	var position: PackedFloat64Array = world["position"]
	var eye := Origin.to_base64(position[0], position[1], position[2])
	if String(world.get("kind", PERSPECTIVE)) == ORTHOGONAL and manager.has_mode(CameraManager.Mode.PLAN):
		manager.set_mode(CameraManager.Mode.PLAN)
		var plan := manager.camera_for(CameraManager.Mode.PLAN).get_parent()
		# The plan view is the Plan addon's rig, which this addon does not name: it is reached through its CameraRig methods.
		plan.call(&"set_view_size", float(world.get("scale", 1.0)))
		var altitude := clampf(float(plan.call(&"view_size")), PLAN_MIN_ALTITUDE_M, PLAN_MAX_ALTITUDE_M)
		plan.call(&"set_centre", PackedFloat64Array([eye[0], eye[1] - altitude, eye[2]]))
		plan.call(&"set_north_up")
		plan.call(&"rotate_quarter", plan_quarter(godot_vector(world["up"])))
		return CameraManager.Mode.PLAN
	manager.set_mode(CameraManager.Mode.ORBIT)
	var orbit := manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	orbit.look_from(eye, godot_vector(world["direction"]))
	return CameraManager.Mode.ORBIT



## The quarter turns of the plan view whose screen up is nearest `up` (Godot axes): 0 north, 1 east, 2 south, 3 west.
static func plan_quarter(up: Vector3) -> int:
	var flat := Vector2(up.x, -up.z)
	if flat.length_squared() < 1e-12:
		return 0
	return posmod(roundi(atan2(flat.x, flat.y) / (PI * 0.5)), 4)

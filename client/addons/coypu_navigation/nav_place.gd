class_name NavPlace
extends RefCounted
## Where the user is and which way they look (T-328): what the map draws and what the figures are of. Positions are float64 and
## base-relative, in Godot's axes.

## The user's eye.
var eye := PackedFloat64Array([0.0, 0.0, 0.0])
## What the view is about: the desktop view's centre, the model's middle at the table, else the eye itself. The map stands around it, and the
## nearest place on the track is the nearest to it.
var about := PackedFloat64Array([0.0, 0.0, 0.0])
## The direction of view about the vertical, in radians: 0 looks north, and it grows to the left.
var yaw := 0.0
## Whether the view rides with the train or follows it.
var rides := false

## The desktop view follows the train until it is moved this far from it.
const FOLLOWS_M := 30.0


## The place of the desktop view of `cameras`; `bound` is whether a run is bound.
static func of_desktop(cameras: CameraManager, bound: bool) -> NavPlace:
	var place := NavPlace.new()
	var camera := cameras.active_camera()
	place.eye = Origin.render_to_base(camera.global_position)
	place.about = cameras.focus_point64()
	place.yaw = yaw_of(camera.global_basis)
	match cameras.mode():
		CameraManager.Mode.CAB, CameraManager.Mode.FRONT:
			place.about = place.eye
			place.rides = bound
		CameraManager.Mode.WAYSIDE:
			place.rides = bound
		CameraManager.Mode.ORBIT:
			var orbit := camera.get_parent() as OrbitCamera
			place.rides = bound and not cameras.is_held() and (orbit == null or orbit.pan_offset().length() <= FOLLOWS_M)
	return place


## The direction of view of a camera with `basis`. One that looks straight down looks where the top of its picture points.
static func yaw_of(basis: Basis) -> float:
	var forward := -basis.z
	if Vector2(forward.x, forward.z).length() < 0.05 * forward.length():
		forward = basis.y if forward.y < 0.0 else -basis.y
	return atan2(-forward.x, -forward.z)


## The direction of view in the plan's axes (east, south), of length 1.
static func direction_of(yaw_rad: float) -> Vector2:
	return Vector2(-sin(yaw_rad), -cos(yaw_rad))

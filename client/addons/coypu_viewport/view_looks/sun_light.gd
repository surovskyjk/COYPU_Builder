class_name SunLight
extends Node
## The presentation look's sun (T-234, ADR 0025 §2): asks the backend for `scene.sun` and poses the directional light
## along it. It computes no astronomy (ADR 0001). The request is sent by [method refresh] only, when the project's place
## changes, never by a look switch; a switch poses the light from the answer it already has.
##
## A directional light needs no position, so it is not placed through [Origin]. Its direction is the answer's
## `direction`, in Godot axes, and the engineering look keeps the light's rest transform.

signal posed(below_horizon: bool)
## The backend answered `scene.sun` (T-234): the answer, for the Settings row to show.
signal answered(answer: Dictionary)
## The backend refused the sun time or the sun (T-234): the message, for the Settings row to show.
signal refused(message: String)

## The elevation from which the sun is white.
const SUN_WHITE_DEG := 22.0

var _light: DirectionalLight3D
var _rest_transform := Transform3D()
var _rest_energy := 1.0
var _rest_colour := Color.WHITE
var _request := Callable()
var _sun: Dictionary = {}
var _refreshing := false


## Keeps `light` and the request seam (a Callable of `(method, params)` that returns the envelope, as `Backend.request`).
func setup(light: DirectionalLight3D, request: Callable) -> void:
	_light = light
	_rest_transform = light.transform
	_rest_energy = light.light_energy
	_rest_colour = light.light_color
	_request = request


## The last answer of `scene.sun`, or an empty Dictionary before the first one.
func answer() -> Dictionary:
	return _sun


## Asks the backend for the sun at the project's place and poses the light for the current look (T-234). Answers true when
## the backend answered, false when it did not (the light then stays as it was); a request already in flight is not repeated.
func refresh() -> bool:
	if _refreshing or not _request.is_valid():
		return false
	_refreshing = true
	var envelope: Variant = await _request.call("scene.sun", {})
	_refreshing = false
	if envelope == null or envelope.type != "res":
		refused.emit(Messages.of_error(envelope.error) if envelope != null else "")
		return false
	_sun = envelope.result
	pose(Session.view().look())
	answered.emit(_sun)
	return true


## Sets the project's sun time to `utc` (an ISO 8601 UTC time) with `project.set_setting` and asks the sun again (T-234). A refused
## time is reported through [signal refused] and the light keeps its pose. Answers true when the sun was answered.
func set_time(utc: String) -> bool:
	if not _request.is_valid():
		return false
	var set: Variant = await _request.call("project.set_setting", {"key": "sun.utc", "value": utc})
	if set == null or set.type != "res":
		refused.emit(Messages.of_error(set.error) if set != null else "")
		return false
	return await refresh()


## Poses the light for `look`: presentation takes the sun's direction and energy, and every other look the rest pose.
## Sends no request.
func pose(look: StringName) -> void:
	if _light == null:
		return
	if look == ViewState.PRESENTATION and not _sun.is_empty():
		var elevation := float(_sun.get("elevation_deg", 0.0))
		_light.transform = pose_of(_sun.get("direction", [0.0, 1.0, 0.0]))
		_light.light_energy = energy_of(elevation)
		_light.light_color = colour_of(elevation)
		_light.set_meta(ViewLook.ELEVATION_META, elevation)
		posed.emit(bool(_sun.get("below_horizon", false)))
	else:
		_light.transform = _rest_transform
		_light.light_energy = _rest_energy
		_light.light_color = _rest_colour
		_light.set_meta(ViewLook.ELEVATION_META, ViewLook.SUN_FULL_ENERGY_DEG)


## The light's transform for a sun in `direction` (the unit vector towards the sun, Godot axes): a directional light shines
## along its own -Z, so its -Z is the sun's opposite direction.
static func pose_of(direction: Variant) -> Transform3D:
	var towards := Vector3(float(direction[0]), float(direction[1]), float(direction[2])).normalized()
	var target := -towards
	var up := Vector3.UP if absf(towards.y) < 0.999 else Vector3.FORWARD
	return Transform3D(Basis.looking_at(target, up), Vector3.ZERO)


## The light's energy for a sun at `elevation_deg`: full above [constant ViewLook.SUN_FULL_ENERGY_DEG], none below the horizon,
## so the sky alone lights the scene.
static func energy_of(elevation_deg: float) -> float:
	return clampf(elevation_deg / ViewLook.SUN_FULL_ENERGY_DEG, 0.0, 1.0)


## The light's colour for a sun at `elevation_deg` (T-318): white by day, and warmer the longer its way through the air as it sinks.
static func colour_of(elevation_deg: float) -> Color:
	return Color(1.0, 0.62, 0.36).lerp(Color.WHITE, smoothstep(0.0, SUN_WHITE_DEG, elevation_deg))

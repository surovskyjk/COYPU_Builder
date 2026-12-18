class_name XrWalkMode
extends RefCounted
## The walkthrough (T-238, contract 5; ADR 0026 §4 and §8): teleports along an arc to valid ground, and the comfort's snap turns.
##
## - The right thumbstick held forward (y above [constant AIM_THRESHOLD]) shows the [TeleportArc] from the right hand's aim pose, cast
##   against the pointing collision. Letting it go teleports to a valid target; an invalid one is shown red and does nothing.
## - A teleport moves the origin so that the head's floor point (the head's position, dropped to the origin's floor) lands on the target,
##   and never changes the yaw. A fade of [constant FADE_S] covers it.
## - Entering from the cab puts the user on the ground [constant SIDE_M] to the right of the track at the train's station, facing along
##   increasing stations; from the desktop (or no mode), on the ground below where the head is. A station jump goes to the same spot as
##   entering from the cab, at that station.
##
## Targets and the anchor are float64 and base-relative; only the arc and the pointing collision work in render space, near the viewer.

const AIM_THRESHOLD := 0.7
const SIDE_M := 3.5
const FADE_S := 0.1
## The ground under a point is looked for from this far above it to this far below.
const PROBE_UP_M := 50.0
const PROBE_DOWN_M := 2000.0

var _aiming := false
var _last := {}
var _fade_left := 0.0
var _teleports := 0


func enter(rig: XrRig, from_mode: int) -> void:
	_aiming = false
	_last = {}
	rig.arc().hide_arc()
	var playback := rig.playback()
	if from_mode == XrRig.Mode.CAB and rig.table() != null and playback != null and is_instance_valid(playback) and playback.is_bound():
		place_beside_track(rig, playback.lead_station())
		return
	var head := rig.head_position64()
	var ground := ground_below(rig, head)
	teleport_to(rig, PackedFloat64Array([head[0], ground, head[2]]))


## One frame: the arc while the stick is held forward, the teleport when it is let go, and the fade.
func update(rig: XrRig, input: XrInput, delta: float) -> void:
	_fade_left = maxf(_fade_left - delta, 0.0)
	rig.set_fade(_fade_left / FADE_S)
	if input.axis(XrInput.RIGHT).y > AIM_THRESHOLD:
		_aiming = true
		var aim := rig.tracking_to_world() * input.pose(XrInput.RIGHT, &"aim")
		_last = TeleportArc.trace(aim.origin, -aim.basis.z, rig.cast_callable())
		rig.arc().show_result(_last)
		return
	if not _aiming:
		return
	_aiming = false
	rig.arc().hide_arc()
	if bool(_last.get("valid", false)):
		teleport_to(rig, Origin.render_to_base((_last["hit"] as Dictionary)["position"]))
	_last = {}


func is_aiming() -> bool:
	return _aiming


## The last arc cast while aiming: `{points, hit, valid}`, or empty.
func last_arc() -> Dictionary:
	return _last.duplicate()


## How many teleports have landed.
func teleport_count() -> int:
	return _teleports


## Moves the origin so that the head's floor point lands on `target` (float64, base-relative), keeping the yaw, and starts the fade.
func teleport_to(rig: XrRig, target: PackedFloat64Array) -> void:
	var head := rig.basis * rig.camera().position
	rig.place_at(PackedFloat64Array([target[0] - float(head.x), target[1], target[2] - float(head.z)]), rig.yaw())
	_fade_left = FADE_S
	rig.set_fade(1.0)
	_teleports += 1


## Puts the head's floor point on the ground [constant SIDE_M] to the right of the track at `station_m`, facing along increasing
## stations.
func place_beside_track(rig: XrRig, station_m: float) -> void:
	var table := rig.table()
	if table == null or table.row_count() < 2:
		return
	var s := clampf(station_m, table.station_start(), table.station_end())
	var centre := table.position64_at(s)
	var ahead := table.position64_at(minf(s + 1.0, table.station_end()))
	var behind := table.position64_at(maxf(s - 1.0, table.station_start()))
	var forward := Vector3(ahead[0] - behind[0], 0.0, ahead[2] - behind[2]).normalized()
	var right := forward.cross(Vector3.UP).normalized()
	var spot := Origin.offset64(centre, right, SIDE_M)
	var ground := ground_below(rig, spot, centre[1])
	var yaw := atan2(-forward.x, -forward.z)
	rig.place_at(rig.anchor(), yaw)
	teleport_to(rig, PackedFloat64Array([spot[0], ground, spot[2]]))


func station_jump(rig: XrRig, station_m: float) -> void:
	place_beside_track(rig, station_m)


## The height (float64, base-relative) of the ground under the base-relative point `at`: the first pointing hit straight down from
## [constant PROBE_UP_M] above it, or `fallback` (the point's own height when not given) when nothing is there yet.
static func ground_below(rig: XrRig, at: PackedFloat64Array, fallback: float = NAN) -> float:
	var top := Origin.local(at[0], at[1] + PROBE_UP_M, at[2])
	var hit := rig.cast(top, top + Vector3.DOWN * (PROBE_UP_M + PROBE_DOWN_M))
	if hit.is_empty():
		return at[1] if is_nan(fallback) else fallback
	return Origin.render_to_base(hit["position"])[1]

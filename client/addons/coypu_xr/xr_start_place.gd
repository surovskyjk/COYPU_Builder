class_name XrStartPlace
extends RefCounted
## Where VR begins (T-326, contract 7): on the ground beside the track, a little ahead of the bound train and turned to its front; without a
## train, beside the track nearest to what the desktop camera looked at. Never inside a car, a building or a structure.
##
## Before VR begins the pointing collision has only the ground, so the meshes round a place are asked directly
## ([method XrPointingCollision.mesh_cast]), and the scene's own pick for the objects and the buildings.

## How far ahead of the train's front, the way it runs, or along the track from the place looked at, a place is looked for, in this order.
const AHEAD_M: Array[float] = [12.0, 8.0, 18.0, 30.0, 50.0, 80.0, 120.0, -10.0, -30.0]
const ALONG_M: Array[float] = [0.0, 10.0, -10.0, 25.0, -25.0, 60.0, -60.0, 120.0, -120.0]
## Without a line, how far from the place looked at.
const ROUND_M: Array[float] = [0.0, 8.0, 20.0, 50.0]
## The head's height, the free height above the feet a place needs, and the free width round the body.
const EYE_M := 1.6
const PROBE_M := 2.3
const OPEN_M := 40.0
const BODY_M := 0.6
const TRAIN_MARGIN_M := 0.6

var _rig: XrRig
var _pick := Callable()


## `pick` is the scene's dispatcher, `(origin, direction, max_m) -> Dictionary`, or invalid.
func _init(rig: XrRig, pick := Callable()) -> void:
	_rig = rig
	_pick = pick


## `{spot, yaw}` for a desktop camera at `eye` that looks at `focus` (both float64, base-relative) in the direction `yaw`: the floor under
## the user's feet, and where they face.
func find(eye: PackedFloat64Array, focus: PackedFloat64Array, yaw: float) -> Dictionary:
	var line := _rig.table()
	if line == null or line.row_count() < 2:
		return {"spot": _without_line(eye, focus), "yaw": yaw}
	var front := _train_front()
	var from := _rig.playback().lead_station() if not front.is_empty() else XrTourLine.station_near(line, focus)
	var side := 1.0 if XrTourLine.offset(line, eye, from) >= 0.0 else -1.0
	var way := float(_rig.playback().direction()) if not front.is_empty() else 1.0
	for open: bool in [true, false]:
		for ahead: float in (AHEAD_M if not front.is_empty() else ALONG_M):
			var station := clampf(from + ahead * way, line.station_start(), line.station_end())
			if absf(station - from - ahead * way) > 1.0:
				continue  # the line ends before
			for beside: float in XrWalkMode.SIDES_M:
				var spot := _stand(line, station, beside * side)
				if not spot.is_empty() and _is_free(spot, open, front):
					return {"spot": spot, "yaw": _yaw_to(spot, front, yaw)}
	return _on_track(line, from, way, front, yaw)


## The front of the bound train at eye height above the rails (float64, base-relative), or empty without one.
func _train_front() -> PackedFloat64Array:
	var playback := _rig.playback()
	var train := _rig.subject()
	if playback == null or not is_instance_valid(playback) or not playback.is_bound() or train == null or not is_instance_valid(train) \
			or train.car_count() == 0:
		return PackedFloat64Array()
	return Origin.render_to_base(XrCabMode.eye_transform(train).origin)


## The ground `beside` metres to the right of the track at `station`, or empty when there is none near the track's height.
func _stand(line: AlignmentTable, station: float, beside: float) -> PackedFloat64Array:
	var track := line.position64_at(station)
	var spot := Origin.offset64(track, XrTourLine.forward(line, station).cross(Vector3.UP), beside)
	spot[1] = track[1]
	var hit := _first(_render(spot, PROBE_M), _render(spot, -XrWalkMode.SIDE_HEIGHT_M))
	if not TeleportArc.is_valid(hit):
		return PackedFloat64Array()
	spot[1] = Origin.render_to_base(hit["position"])[1]
	return spot


## Whether a user fits at `spot`: outside every car, with nothing at arm's length. `open` asks for the sky above too, which a building or a
## tunnel does not give, and for a clear view of the train's `front`.
func _is_free(spot: PackedFloat64Array, open: bool, front: PackedFloat64Array) -> bool:
	var middle := _render(spot, 1.0)
	if XrWalkMode.is_in_train(_rig, middle, TRAIN_MARGIN_M):
		return false
	for way: Vector3 in [Vector3.RIGHT, Vector3.LEFT, Vector3.FORWARD, Vector3.BACK]:
		if not _first(middle, middle + way * BODY_M).is_empty():
			return false
	if not open:
		return true
	var eye := _render(spot, EYE_M)
	if not _first(eye, eye + Vector3.UP * OPEN_M).is_empty():
		return false
	return front.is_empty() or _first(eye, Origin.local(front[0], front[1], front[2])).is_empty()


## Where the ground beside the track is nowhere near it, as on a long bridge: on the track itself, ahead of the train or behind it.
func _on_track(line: AlignmentTable, from: float, way: float, front: PackedFloat64Array, yaw: float) -> Dictionary:
	var spot := line.position64_at(from)
	for ahead: float in (AHEAD_M if not front.is_empty() else [0.0]):
		var station := from + ahead * way
		if station < line.station_start() or station > line.station_end():
			continue
		var on := line.position64_at(station)
		if not XrWalkMode.is_in_train(_rig, _render(on, 1.0), TRAIN_MARGIN_M):
			return {"spot": on, "yaw": _yaw_to(on, front, yaw)}
	if not front.is_empty():
		spot = Origin.offset64(spot, XrTourLine.forward(line, from).cross(Vector3.UP), XrWalkMode.SIDE_M)
	return {"spot": spot, "yaw": _yaw_to(spot, front, yaw)}


## Without a line: on the ground at the place looked at or near it, else under the camera; where there is no ground, below the camera.
func _without_line(eye: PackedFloat64Array, focus: PackedFloat64Array) -> PackedFloat64Array:
	for centre: PackedFloat64Array in [focus, eye]:
		for radius in ROUND_M:
			for turn in (8 if radius > 0.0 else 1):
				var spot := Origin.offset64(centre, Vector3.FORWARD.rotated(Vector3.UP, turn * PI / 4.0), radius)
				spot[1] = maxf(centre[1], eye[1])
				var hit := _first(_render(spot, 0.0), _render(spot, -XrWalkMode.PROBE_DOWN_M))
				if TeleportArc.is_valid(hit):
					spot[1] = Origin.render_to_base(hit["position"])[1]
					if _is_free(spot, true, PackedFloat64Array()):
						return spot
	return Origin.offset64(eye, Vector3.DOWN, EYE_M)


## What the segment meets first: the ground, a mesh, an object or a building.
func _first(from: Vector3, to: Vector3) -> Dictionary:
	var best := _rig.cast(from, to)
	var length := from.distance_to(to)
	var others: Array[Dictionary] = []
	if _rig.collision() != null:
		others.append(_rig.collision().mesh_cast(from, to))
	if _pick.is_valid():
		var picked: Dictionary = _pick.call(from, (to - from).normalized(), length)
		if not picked.is_empty():
			picked = picked.duplicate()
			var at: PackedFloat64Array = picked["position"]
			picked["position"] = Origin.local(at[0], at[1], at[2])
			others.append(picked)
	for hit in others:
		if not hit.is_empty() and float(hit["distance"]) <= length and (_is_only_level(best) or float(hit["distance"]) < float(best["distance"])):
			best = hit
	return best


static func _is_only_level(hit: Dictionary) -> bool:
	return hit.is_empty() or hit["kind"] == XrLevelGround.KIND


static func _render(at: PackedFloat64Array, up_m: float) -> Vector3:
	return Origin.local(at[0], at[1] + up_m, at[2])


## Facing `front` from `spot`, or `yaw` without a train.
static func _yaw_to(spot: PackedFloat64Array, front: PackedFloat64Array, yaw: float) -> float:
	return atan2(spot[0] - front[0], spot[2] - front[2]) if not front.is_empty() else yaw

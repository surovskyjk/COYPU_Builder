class_name FasteningMeshes
extends RefCounted
## The fastenings of one sleeper (T-279), all its rail seats in one mesh, built once per type and size: the pad or the plate under the
## rail's foot, and on each side of the rail what holds it down. The frame is the sleeper's ([SleeperMeshes]): y = 0 at the rail seat, and
## the rail's foot at the fastening's height. With the sleeper's body they stay within [constant MAX_TRIANGLES].

const MAX_TRIANGLES := 700
## A pad's or a plate's half length along the rail.
const _PAD_HALF_M := 0.08

const PAD := Color(0.10, 0.10, 0.11)
const GUIDE := Color(0.19, 0.20, 0.21)
const SPRING := Color(0.36, 0.27, 0.20)
const BOLT := Color(0.46, 0.41, 0.36)
const PLATE := Color(0.33, 0.25, 0.20)

const BOTH_SIDES: Array[float] = [-1.0, 1.0]
const ONE_SIDE: Array[float] = [1.0]

static var _meshes := {}
static var _single := {}


static func of(track: TrackRange) -> ArrayMesh:
	var key := track.key()
	if not _meshes.has(key):
		_meshes[key] = parts_of(track).mesh()
	return _meshes[key]


## One seat of `track`'s fastening with the rail's axis at x = 0 (T-290), for a rail of a turnout on its bearer: on both sides of the
## rail, or on the side of +x alone, where another rail stands at the other.
static func single(track: TrackRange, both: bool) -> ArrayMesh:
	var key := "%s|%s" % [track.key(), both]
	if not _single.has(key):
		_single[key] = single_parts(track, both).mesh()
	return _single[key]


static func single_parts(track: TrackRange, both: bool) -> MeshParts:
	var parts := MeshParts.new()
	if track.has_fastenings():
		_seat(parts, track, Vector2.ZERO, 4, BOTH_SIDES if both else ONE_SIDE)
	return parts


static func parts_of(track: TrackRange) -> MeshParts:
	var parts := MeshParts.new()
	if not track.has_fastenings():
		return parts
	var seats := track.seats()
	# a sleeper with more than two seats has its bars three-sided, so it stays within the limit
	var sides := 4 if seats.size() <= 2 else 3
	for seat in seats:
		_seat(parts, track, seat, sides, BOTH_SIDES)
	return parts


## The fastening at one seat, on the sides `on` of the rail.
static func _seat(parts: MeshParts, track: TrackRange, seat: Vector2, sides: int, on: Array[float]) -> void:
	match track.fastening_type:
		TrackRange.ELASTIC_CLIP:
			_elastic_clip(parts, track, seat, sides, on)
		TrackRange.TENSION_CLAMP:
			_tension_clamp(parts, track, seat, sides, on)
		TrackRange.RIGID_PLATE:
			_rigid_plate(parts, track, seat, on)


## The top of the foot's edge, where a clamp rests.
static func _toe(track: TrackRange) -> float:
	return track.fastening_height_m + TrackRange.FOOT_EDGE_SHARE * track.rail_height_m


static func _pad(parts: MeshParts, track: TrackRange, seat: Vector2, low: float) -> void:
	var foot := track.rail_foot_width_m / 2.0
	if track.fastening_height_m > low:
		parts.box(Vector3(seat.x - foot, low, seat.y - _PAD_HALF_M), Vector3(seat.x + foot, track.fastening_height_m, seat.y + _PAD_HALF_M), PAD)


## The points of `path`, given as (outwards from the rail's centre, up, along the track), on the side `side` of the rail at `seat`.
static func _placed(path: Array[Vector3], seat: Vector2, side: float) -> Array[Vector3]:
	var out: Array[Vector3] = []
	for point in path:
		out.append(Vector3(seat.x + side * point.x, point.y, seat.y + point.z))
	return out


## A sprung bar on each side: one leg in a cast shoulder, bent round so that its end presses on the foot.
static func _elastic_clip(parts: MeshParts, track: TrackRange, seat: Vector2, sides: int, on: Array[float]) -> void:
	_pad(parts, track, seat, -0.004)
	var foot := track.rail_foot_width_m / 2.0
	var toe := _toe(track)
	var radius := 0.009
	var hole := toe + 0.012
	for side in on:
		var near := seat.x + side * (foot + 0.004)
		var far := seat.x + side * (foot + 0.075)
		parts.box(Vector3(minf(near, far), -0.004, seat.y - 0.045), Vector3(maxf(near, far), hole + 0.016, seat.y + 0.03), GUIDE,
				Vector2(0.018, 0.012))
		parts.bar(_placed([
			Vector3(foot + 0.04, hole, -0.075), Vector3(foot + 0.04, hole, 0.05), Vector3(foot + 0.022, hole + 0.02, 0.078),
			Vector3(foot - 0.008, hole + 0.024, 0.068), Vector3(foot - 0.02, toe + radius + 0.006, 0.02),
			Vector3(foot - 0.016, toe + radius, -0.035),
		], seat, side), radius, sides, SPRING)


## A W-shaped clamp on each side: its two ends press on the foot, its middle loop lies round a screw, and a guide plate holds the foot.
static func _tension_clamp(parts: MeshParts, track: TrackRange, seat: Vector2, sides: int, on: Array[float]) -> void:
	_pad(parts, track, seat, -0.004)
	var foot := track.rail_foot_width_m / 2.0
	var toe := _toe(track)
	var radius := 0.0075
	var plate := toe + 0.002
	for side in on:
		var near := seat.x + side * (foot + 0.003)
		var far := seat.x + side * (foot + 0.105)
		parts.box(Vector3(minf(near, far), -0.004, seat.y - 0.075), Vector3(maxf(near, far), plate, seat.y + 0.075), GUIDE, Vector2(0.004, 0.006))
		var low := plate + radius
		parts.bar(_placed([
			Vector3(foot - 0.018, toe + radius, -0.036), Vector3(foot + 0.02, low + 0.012, -0.07), Vector3(foot + 0.07, low + 0.006, -0.066),
			Vector3(foot + 0.088, low, -0.044), Vector3(foot + 0.068, low + 0.004, -0.024), Vector3(foot + 0.024, low + 0.01, -0.02),
			Vector3(foot + 0.024, low + 0.01, 0.02), Vector3(foot + 0.068, low + 0.004, 0.024), Vector3(foot + 0.088, low, 0.044),
			Vector3(foot + 0.07, low + 0.006, 0.066), Vector3(foot + 0.02, low + 0.012, 0.07), Vector3(foot - 0.018, toe + radius, 0.036),
		], seat, side), radius, sides, SPRING)
		var screw := Vector3(seat.x + side * (foot + 0.05), low + radius + 0.004, seat.y)
		parts.prism(screw, 0.026, 0.006, 6 if sides == 4 else 5, BOLT)
		parts.prism(screw + Vector3.UP * 0.006, 0.016, 0.028, 6 if sides == 4 else 5, BOLT)


## A ribbed plate screwed to the sleeper, with a clamp held down by a bolt on each side.
static func _rigid_plate(parts: MeshParts, track: TrackRange, seat: Vector2, on: Array[float]) -> void:
	var foot := track.rail_foot_width_m / 2.0
	var toe := _toe(track)
	var plate := maxf(track.fastening_height_m - 0.008, 0.004)
	_pad(parts, track, seat, plate)
	var plate_from := foot + 0.11 if on.has(-1.0) else foot
	parts.box(Vector3(seat.x - plate_from, -0.004, seat.y - 0.085), Vector3(seat.x + foot + 0.11, plate, seat.y + 0.085), PLATE, Vector2(0.004, 0.004))
	var bolt_sides := 6 if track.seats().size() <= 2 else 4
	for side in on:
		var near := seat.x + side * (foot + 0.004)
		var far := seat.x + side * (foot + 0.034)
		parts.box(Vector3(minf(near, far), plate, seat.y - 0.07), Vector3(maxf(near, far), toe + 0.006, seat.y + 0.07), PLATE)
		near = seat.x + side * (foot - 0.022)
		far = seat.x + side * (foot + 0.05)
		parts.box(Vector3(minf(near, far), toe, seat.y - 0.03), Vector3(maxf(near, far), toe + 0.02, seat.y + 0.03), GUIDE, Vector2(0.008, 0.004))
		var bolt := Vector3(seat.x + side * (foot + 0.019), toe + 0.02, seat.y)
		parts.prism(bolt, 0.018, 0.018, bolt_sides, BOLT)
		parts.prism(bolt + Vector3.UP * 0.018, 0.01, 0.022, bolt_sides, BOLT)
		for along: float in [-0.055, 0.055]:
			parts.prism(Vector3(seat.x + side * (foot + 0.078), plate, seat.y + along), 0.017, 0.024, bolt_sides, BOLT)

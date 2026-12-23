class_name SleeperMeshes
extends RefCounted
## The body of each sleeper type (T-279), built once per type and size: at most [constant MAX_TRIANGLES] triangles, drawn at every
## distance the sleepers show. The frame is the track's: x across it, y up, z along it, with y = 0 at the rail seat, where the pad or the
## plate lies. A section draws its ballast at the seat's height, so every part of a sleeper meant to be seen lies a few millimetres above
## it, and none in it.

const MAX_TRIANGLES := 60
## How far the flat top of a sleeper lies above its seat: less than the thinnest pad.
const LIFT_M := 0.006
## A concrete sleeper's top at its middle and its ends, and at the shoulders beside each seat.
const _MIDDLE_M := 0.008
const _SHOULDER_M := 0.022
## The seat of a concrete sleeper leans inwards, one in this many.
const _SEAT_LEAN := 40.0
const _SEAT_HALF_M := 0.19

static var _meshes := {}


static func body(track: TrackRange) -> ArrayMesh:
	var key := track.key()
	if not _meshes.has(key):
		_meshes[key] = parts_of(track).mesh()
	return _meshes[key]


static func parts_of(track: TrackRange) -> MeshParts:
	var parts := MeshParts.new()
	match track.sleeper_type:
		TrackRange.CONCRETE_MONO:
			_concrete_mono(parts, track)
		TrackRange.CONCRETE_TWIN:
			_concrete_twin(parts, track)
		TrackRange.STEEL_TROUGH:
			_steel_trough(parts, track)
		TrackRange.STEEL_Y:
			_steel_y(parts, track)
		TrackRange.SLAB_BLOCK:
			_blocks(parts, track, Vector2(0.03, 0.02), minf(track.length_m / 2.0, 2.0 * track.rail_centre_m - 0.05) - track.rail_centre_m)
		TrackRange.NONE:
			pass
		_:
			var half := Vector3(track.length_m, 0.0, track.width_m) / 2.0
			parts.box(Vector3(-half.x, -track.height_m, -half.z), Vector3(half.x, LIFT_M, half.z), Color.WHITE, Vector2(0.0, 0.006))
	return parts


## One tapered beam: a leaning seat under each rail between two shoulders, lower at its ends and in its middle, where it is narrower.
static func _concrete_mono(parts: MeshParts, track: TrackRange) -> void:
	var end := track.length_m / 2.0
	var seat := minf(track.rail_centre_m, end - 0.15)
	var outer := minf(seat + _SEAT_HALF_M, end - 0.05)
	var inner := seat - _SEAT_HALF_M
	var top := 0.36 * track.width_m
	var sections: Array[Vector3] = [  # x, top, half width of the top
		Vector3(end, _MIDDLE_M, top),
		Vector3(minf(outer + 0.05, end - 0.01), _SHOULDER_M, top),
		Vector3(outer, (outer - seat) / _SEAT_LEAN, top),
		Vector3(inner, (inner - seat) / _SEAT_LEAN, top),
		Vector3(inner - 0.05, _SHOULDER_M, top),
		Vector3(maxf(inner - 0.2, 0.05), _MIDDLE_M, 0.29 * track.width_m),
	]
	_beam(parts, track, sections, 0.5 * track.width_m)


## A beam along the track's width, symmetric about its middle, through `sections` of one half (x from the end inwards, the top's height
## and its half width); its foot is `foot` wide to each side and `height_m` below the seat.
static func _beam(parts: MeshParts, track: TrackRange, sections: Array[Vector3], foot: float) -> void:
	var all: Array[Vector3] = sections.duplicate()
	for i in range(sections.size() - 1, -1, -1):
		all.append(Vector3(-sections[i].x, sections[i].y, sections[i].z))
	var bottom := -track.height_m
	var inside := Vector3(0.0, bottom / 2.0, 0.0)
	for i in all.size() - 1:
		var a := all[i]
		var b := all[i + 1]
		var under := Vector3((a.x + b.x) / 2.0, bottom, 0.0)
		parts.quad(Vector3(a.x, a.y, -a.z), Vector3(b.x, b.y, -b.z), Vector3(b.x, b.y, b.z), Vector3(a.x, a.y, a.z), under, Color.WHITE)
	# each side is one face, a fan from the two ends of its foot
	for side: float in [-1.0, 1.0]:
		var near := Vector3(all[0].x, bottom, side * foot)
		var far := Vector3(all[-1].x, bottom, side * foot)
		var half := sections.size() - 1
		for i in all.size() - 1:
			var corner := near if i <= half - 1 else far
			parts.triangle(Vector3(all[i].x, all[i].y, side * all[i].z), Vector3(all[i + 1].x, all[i + 1].y, side * all[i + 1].z), corner,
					Vector3(corner.x, inside.y, 0.0), Color.WHITE)
		parts.triangle(Vector3(all[half].x, all[half].y, side * all[half].z), near, far, inside, Color.WHITE)
	for end: Vector3 in [all[0], all[-1]]:
		parts.quad(Vector3(end.x, end.y, -end.z), Vector3(end.x, end.y, end.z), Vector3(end.x, bottom, foot),
				Vector3(end.x, bottom, -foot), inside, Color.WHITE)


## Two blocks, one under each rail, joined by a steel bar.
static func _concrete_twin(parts: MeshParts, track: TrackRange) -> void:
	var half := track.length_m / 2.0 - track.rail_centre_m
	_blocks(parts, track, Vector2(0.03, 0.03), maxf(half, 0.12))
	var inner := track.rail_centre_m - maxf(half, 0.12) + 0.02
	parts.box(Vector3(-inner, -0.07, -0.03), Vector3(inner, LIFT_M + 0.004, 0.03), Color(0.42, 0.33, 0.27), Vector2(0.0, 0.004))


static func _blocks(parts: MeshParts, track: TrackRange, taper: Vector2, half: float) -> void:
	for side: float in [-1.0, 1.0]:
		var middle := side * track.rail_centre_m
		parts.box(Vector3(middle - half, -track.height_m, -track.width_m / 2.0), Vector3(middle + half, LIFT_M, track.width_m / 2.0),
				Color.WHITE, taper)


## A pressed trough: a flat top with sloping sides, bent down at its ends.
static func _steel_trough(parts: MeshParts, track: TrackRange) -> void:
	var end := track.length_m / 2.0
	var top := 0.3 * track.width_m
	var sections: Array[Vector3] = [Vector3(end, -0.7 * track.height_m, 0.42 * track.width_m), Vector3(end - 0.1, LIFT_M, top)]
	_beam(parts, track, sections, 0.5 * track.width_m)


## Two steel beams that run side by side under one rail and part towards the other, so the sleeper holds two seats there.
static func _steel_y(parts: MeshParts, track: TrackRange) -> void:
	var end := track.length_m / 2.0
	var bend := -0.25 * track.rail_centre_m
	var reach := track.spacing_m / 3.0
	for side: float in [-1.0, 1.0]:
		var axis: Array[Vector2] = [Vector2(-end, side * 0.075), Vector2(bend, side * 0.075),
				Vector2(track.rail_centre_m - 0.12, side * reach), Vector2(end, side * reach)]
		for i in axis.size() - 1:
			_flange(parts, axis[i], axis[i + 1], 0.07, track.height_m)
		for tip: Vector2 in [axis[0], axis[-1]]:
			var away := signf(tip.x)
			parts.quad(Vector3(tip.x, LIFT_M, tip.y - 0.07), Vector3(tip.x, LIFT_M, tip.y + 0.07), Vector3(tip.x, -track.height_m, tip.y + 0.07),
					Vector3(tip.x, -track.height_m, tip.y - 0.07), Vector3(tip.x - away, LIFT_M, tip.y), Color.WHITE)


## One straight piece of a steel beam from `a` to `b` (x, z): its top and its two sides.
static func _flange(parts: MeshParts, a: Vector2, b: Vector2, half: float, height: float) -> void:
	var inside := Vector3((a.x + b.x) / 2.0, -height / 2.0, (a.y + b.y) / 2.0)
	var across := Vector3(0.0, 0.0, half)
	var p := Vector3(a.x, LIFT_M, a.y)
	var q := Vector3(b.x, LIFT_M, b.y)
	parts.quad(p - across, q - across, q + across, p + across, inside, Color.WHITE)
	for side: float in [-1.0, 1.0]:
		parts.quad(p + side * across, q + side * across, q + side * across + Vector3.DOWN * (height + LIFT_M), p + side * across + Vector3.DOWN * (height + LIFT_M),
				inside, Color.WHITE)

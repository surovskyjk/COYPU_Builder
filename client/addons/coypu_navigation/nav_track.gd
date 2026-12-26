class_name NavTrack
extends RefCounted
## One track or road of the map (T-328): its frame table, the search for its nearest place, and its line at several levels of detail.

## The least distance between the points of the line at each level, in metres.
const SPACINGS_M: Array[float] = [2.0, 12.0, 80.0, 500.0]
## A line is drawn with a point about every so many pixels.
const PIXELS_PER_POINT := 5.0
const BLOCK := 64

var id := ""
var name := ""
var road := false
var table: AlignmentTable
var _finder: TrackFinder
var _levels := {}  # level -> {line: PackedVector2Array, boxes: Array[Rect2]}


static func create(track_id: String, track_name: String, is_road: bool, frames: AlignmentTable) -> NavTrack:
	var track := NavTrack.new()
	track.id = track_id
	track.name = track_name
	track.road = is_road
	track.table = frames
	return track


func finder() -> TrackFinder:
	if _finder == null:
		_finder = TrackFinder.new(table)
	return _finder


## The parts of the line that may meet `window`, in the plan's axes (east, south; metres from the base point), for a map of `metres_per_px`.
func parts(window: Rect2, metres_per_px: float) -> Array[PackedVector2Array]:
	var level := 0
	while level + 1 < SPACINGS_M.size() and SPACINGS_M[level + 1] <= metres_per_px * PIXELS_PER_POINT:
		level += 1
	if not _levels.has(level):
		var line := _thinned(SPACINGS_M[level])
		_levels[level] = {"line": line, "boxes": _boxes_of(line)}
	var points: PackedVector2Array = _levels[level]["line"]
	var boxes: Array[Rect2] = _levels[level]["boxes"]
	var out: Array[PackedVector2Array] = []
	var from := -1
	for block in boxes.size() + 1:
		var inside := block < boxes.size() and window.intersects(boxes[block], true)
		if inside and from < 0:
			from = block * BLOCK
		elif not inside and from >= 0:
			out.append(points.slice(from, mini(block * BLOCK + 1, points.size())))
			from = -1
	return out


static func _boxes_of(line: PackedVector2Array) -> Array[Rect2]:
	var out: Array[Rect2] = []
	for first in range(0, line.size() - 1, BLOCK):
		var box := Rect2(line[first], Vector2.ZERO)
		for index in range(first + 1, mini(first + BLOCK, line.size() - 1) + 1):
			box = box.expand(line[index])
		out.append(box)
	return out


func _thinned(spacing_m: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	var points := table.positions()
	for row in points.size():
		var at := Vector2(points[row].x, points[row].z)
		if out.is_empty() or row == points.size() - 1 or at.distance_squared_to(out[-1]) >= spacing_m * spacing_m:
			out.append(at)
	return out


## The place of `station` in the plan's axes.
func plan_at(station: float) -> Vector2:
	var at := table.position64_at(station)
	return Vector2(at[0], at[2])


## The direction of increasing stations at `station` in the plan's axes, of length 1.
func ahead_at(station: float) -> Vector2:
	var way := plan_at(station + 1.0) - plan_at(station - 1.0)
	return way.normalized() if way.length_squared() > 0.0 else Vector2.UP


## The stretch from `from_m` to `to_m` in the plan's axes.
func stretch(from_m: float, to_m: float) -> PackedVector2Array:
	var count := clampi(ceili((to_m - from_m) / 10.0), 1, 200)
	var out := PackedVector2Array()
	for step in count + 1:
		out.append(plan_at(lerpf(from_m, to_m, float(step) / count)))
	return out

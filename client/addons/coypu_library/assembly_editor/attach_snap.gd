class_name AttachSnap
extends RefCounted
## Snapping a dragged library entry onto an assembly in the editor's preview (T-194, contract item 1). The candidates are the attach
## points of the assembly as the backend's `assembly.preview` gives them: a name `<part>.<point>` and a 3 x 4 frame [R | t] in Godot
## axes. While an entry is dragged, the point nearest the pointer's ray is the candidate when the ray passes within [constant RADIUS_M]
## of it; a drop attaches the entry there by its own point ([method own_point]) and sends `add_part` with that pair. Beyond the radius
## nothing attaches.
##
## Nothing here composes a transform: a point's position is read from its frame's translation, and only distances are measured.

## How far from a point the pointer may pass for the point to be the candidate [m].
const RADIUS_M := 0.5
## The points an entry attaches by when it has them, in order of preference; otherwise its first point by name.
const OWN_POINTS: Array[String] = ["base", "root"]

var _names: Array[String] = []
var _positions := PackedVector3Array()


## The candidates: `names[i]` is the point of row i of `frames` (12 floats a row, as `assembly.preview`'s `points` blob).
func set_frames(names: Array, frames: PackedFloat32Array) -> void:
	_names.clear()
	_positions.clear()
	for index in mini(names.size(), frames.size() / 12):
		_names.append(String(names[index]))
		_positions.append(Vector3(frames[12 * index + 3], frames[12 * index + 7], frames[12 * index + 11]))


func names() -> Array[String]:
	return _names.duplicate()


## The position of the candidate `point_name` (Godot axes about the assembly's origin), or null.
func position_of(point_name: String) -> Variant:
	var at := _names.find(point_name)
	return _positions[at] if at >= 0 else null


## The candidate nearest the ray from `origin` along `direction` (normalized), when the ray passes within [constant RADIUS_M] of it:
## `{name, part, point, distance}`, or an empty dictionary. A point behind the ray's origin is measured from the origin.
func nearest_to_ray(origin: Vector3, direction: Vector3) -> Dictionary:
	var best := -1
	var best_distance := INF
	for index in _positions.size():
		var offset := _positions[index] - origin
		var along := maxf(offset.dot(direction), 0.0)
		var distance := (offset - direction * along).length()
		if distance < best_distance:
			best_distance = distance
			best = index
	return _hit(best, best_distance)


## The candidate nearest the point `at` (Godot axes about the assembly's origin) within [constant RADIUS_M], or an empty dictionary.
func nearest_to_point(at: Vector3) -> Dictionary:
	var best := -1
	var best_distance := INF
	for index in _positions.size():
		var distance := _positions[index].distance_to(at)
		if distance < best_distance:
			best_distance = distance
			best = index
	return _hit(best, best_distance)


func _hit(index: int, distance: float) -> Dictionary:
	if index < 0 or distance > RADIUS_M:
		return {}
	var full := _names[index]
	var dot := full.find(".")
	return {"name": full, "part": full.left(dot), "point": full.substr(dot + 1), "distance": distance}


## The point an entry attaches by: `base`, else `root`, else its first point by name; "" when it has none. `entry` is a catalogue entry
## with its `attach_points`.
static func own_point(entry: Dictionary) -> String:
	var points: Array = entry.get("attach_points", [])
	for preferred in OWN_POINTS:
		if points.has(preferred):
			return preferred
	var names := PackedStringArray()
	for point: Variant in points:
		names.append(String(point))
	names.sort()
	return names[0] if not names.is_empty() else ""

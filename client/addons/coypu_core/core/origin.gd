extends Node
## Autoload `Origin`: the Project Base Point and the domain (E, N, H) <-> Godot axis mapping (ADR 0004).
##
## The backend already maps every position it sends into Godot axes relative to the base point
## (`server/handlers.py` calls `points_to_godot` / `basis_to_godot`) — this autoload does [b]not[/b]
## transform incoming geometry; doing so would double-apply the mapping (ADR 0001). Its jobs are to hold
## the base point for display, map a Godot position [i]back[/i] to (E, N, H) for inspector/status
## readouts and picking, and be the one place the client knows the axis convention, pinned to the
## backend by `shared/golden/origin_mapping.json`.
##
## Precision: every computation below stays in GDScript's 64-bit [float] scalars until the final
## [Vector3]/[Basis] is constructed, mirroring `domain/crs.py`'s float64 math exactly. [method
## base_point] is for display only — round-tripping through it loses precision to the engine's
## single-precision [Vector3]; [method to_godot] and [method from_godot] never route through it.

## The base point was set, moved or cleared. The scene listens (T-166 B2): everything the backend sent is relative to the
## base point, so a node that shows it fetches it again in the new local frame. [method clear_base_point] emits (0, 0, 0).
signal base_point_changed(easting: float, northing: float, height: float)

var _has_base_point := false
var _base_easting := 0.0
var _base_northing := 0.0
var _base_height := 0.0


func set_base_point(easting: float, northing: float, height: float) -> void:
	_base_easting = easting
	_base_northing = northing
	_base_height = height
	_has_base_point = true
	base_point_changed.emit(easting, northing, height)


## No base point: the backend then places everything against (0, 0, 0), and so does the mapping here (T-166 B2: an undo of the
## import that set it).
func clear_base_point() -> void:
	_base_easting = 0.0
	_base_northing = 0.0
	_base_height = 0.0
	_has_base_point = false
	base_point_changed.emit(0.0, 0.0, 0.0)


func has_base_point() -> bool:
	return _has_base_point


## Whether the base point is exactly (easting, northing, height): the mirror sets it only when it moves (T-166 B2).
func is_at(easting: float, northing: float, height: float) -> bool:
	return _has_base_point and _base_easting == easting and _base_northing == northing and _base_height == height


## (E0, N0, H0) for display. See the precision note above — use [method to_godot]/[method from_godot]
## for anything that must stay exact against the golden vectors.
func base_point() -> Vector3:
	return Vector3(_base_easting, _base_northing, _base_height)


## (E, N, H) -> Godot. Present for readouts and tests, NOT for transforming backend geometry.
func to_godot(easting: float, northing: float, height: float) -> Vector3:
	var x := easting - _base_easting
	var y := height - _base_height
	var z := -(northing - _base_northing)
	return Vector3(x, y, z)


## Godot -> (E, N, H). Returns a Vector3 carrying (E, N, H) in that order.
func from_godot(local: Vector3) -> Vector3:
	var easting := float(local.x) + _base_easting
	var northing := _base_northing - float(local.z)
	var height := float(local.y) + _base_height
	return Vector3(easting, northing, height)


## The plan position (E, N) of the Godot point (`x`, any height, `z`), in 64-bit floats (T-176): the Draw design tool keeps
## a clicked point in 64 bits from the pick to the request, so no [Vector3] narrows it on the way.
func plan_of(x: float, z: float) -> PackedFloat64Array:
	return PackedFloat64Array([x + _base_easting, _base_northing - z])


## Domain frame columns -> Godot Basis, columns (right, up, back); -Z is the tangent.
func basis_from_frame(tangent: Vector3, left: Vector3, up: Vector3) -> Basis:
	var right := -_vector_to_godot(left)
	var up_col := _vector_to_godot(up)
	var back := -_vector_to_godot(tangent)
	return Basis(right, up_col, back)


## Direction mapping (no base-point translation): (E, N, H) -> (E, H, -N).
static func _vector_to_godot(v: Vector3) -> Vector3:
	return Vector3(v.x, v.z, -v.y)

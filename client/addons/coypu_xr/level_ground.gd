class_name XrLevelGround
extends RefCounted
## The ground VR works on in a project without terrain (T-326, contract 5): a level surface at the height of the track nearest to each
## point, which nothing draws. A ray that meets nothing else meets it ([method XrPointingCollision.cast]). While the tour lays its made-up
## ground ([XrTourGround]), the surface has that one's waves, so what is pointed at is what is seen.
##
## The heights are kept at the corners of a grid of [constant CELL_M] cells and run straight across each cell's two triangles, which are the
## ones the tour's ground is drawn with. All of it is in float64, base-relative. It is for display and pointing only: no part of the project.

const KIND := "level"
const CELL_M := 20.0
## The line is read as points this far apart, and the nearest is looked for among every [constant STRIDE]th first.
const LINE_STEP_M := 10.0
const STRIDE := 8
## The waves: like those of the tutorial's made-up ground on the desktop. Near the track the ground is level, below the ballast.
const WAVE_LENGTH_M := 70.0
const WAVE_HEIGHT_M := 0.9
const BELOW_M := 1.3
const BESIDE_BELOW_M := 1.0
const BESIDE_M := 30.0
const WAVES_FROM_M := 90.0
const MAX_CORNERS := 20000
const SOLVE_STEPS := 16
const SOLVED_M := 0.001

## The height where the project has no line: the floor VR began on. Not known at first, and then there is no ground.
var rest_y := NAN:
	set(value):
		rest_y = value
		_corners.clear()

var _table := Callable()  # () -> AlignmentTable or null
var _wanted := Callable()  # () -> bool
var _read: AlignmentTable
var _line := PackedVector3Array()
var _corners := {}  # Vector2i -> height
var _wavy := false


## `table` gives the line whose height the ground has, and `wanted` whether the project has no ground of its own.
func setup(table: Callable, wanted: Callable) -> void:
	_table = table
	_wanted = wanted


func is_wanted() -> bool:
	return _wanted.is_valid() and bool(_wanted.call())


## Whether the surface has the waves of the tour's ground.
func set_wavy(on: bool) -> void:
	if on != _wavy:
		_wavy = on
		_corners.clear()


func is_wavy() -> bool:
	return _wavy


## Where the segment `from` → `to` (render space, world-node frame) goes down through the surface, as [method XrPointingCollision.cast]
## gives a hit, or empty.
func cast(from: Vector3, to: Vector3) -> Dictionary:
	if from.y == to.y or not is_wanted():
		return {}
	var a := Origin.render_to_base(from)
	var b := Origin.render_to_base(to)
	var above := a[1] - height_at(a[0], a[2])
	var below := b[1] - height_at(b[0], b[2])
	if is_nan(above) or is_nan(below) or above <= 0.0 or below > 0.0:
		return {}
	var t0 := 0.0
	var t1 := 1.0
	var t := 0.0
	for step in SOLVE_STEPS:
		# The chord finds a level surface at once; every third step halves instead, so that a bend cannot hold it back.
		t = (t0 + t1) * 0.5 if step % 3 == 2 else lerpf(t0, t1, above / (above - below))
		var off := lerpf(a[1], b[1], t) - height_at(lerpf(a[0], b[0], t), lerpf(a[2], b[2], t))
		if absf(off) <= SOLVED_M:
			break
		if off > 0.0:
			t0 = t
			above = off
		else:
			t1 = t
			below = off
	var at := from.lerp(to, t)
	return {
		"position": at, "normal": _normal_at(lerpf(a[0], b[0], t), lerpf(a[2], b[2], t)), "entity_id": "", "kind": KIND,
		"distance": from.distance_to(at),
	}


## The surface's height at the plan position (`x`, `z`), or NAN where none is known.
func height_at(x: float, z: float) -> float:
	var cell := Vector2i(floori(x / CELL_M), floori(z / CELL_M))
	var fx := x / CELL_M - cell.x
	var fz := z / CELL_M - cell.y
	var near := corner(cell)
	var far := corner(cell + Vector2i.ONE)
	if fx >= fz:
		var beside := corner(cell + Vector2i(1, 0))
		return near + (beside - near) * fx + (far - beside) * fz
	var over := corner(cell + Vector2i(0, 1))
	return near + (over - near) * fz + (far - over) * fx


## The height at a corner of the grid.
func corner(at: Vector2i) -> float:
	_follow_line()
	if not _corners.has(at):
		if _corners.size() >= MAX_CORNERS:
			_corners.clear()
		_corners[at] = _corner_of(at.x * CELL_M, at.y * CELL_M)
	return _corners[at]


func _normal_at(x: float, z: float) -> Vector3:
	var step := 0.5
	return Vector3(height_at(x - step, z) - height_at(x + step, z), 2.0 * step, height_at(x, z - step) - height_at(x, z + step)).normalized()


func _corner_of(x: float, z: float) -> float:
	var track := _track_near(x, z)  # its height, and how far it is
	if not _wavy:
		return track.x
	var wave := BELOW_M - WAVE_HEIGHT_M * (sin(x / WAVE_LENGTH_M) + 0.3 * cos(z / WAVE_LENGTH_M))
	return track.x - lerpf(BESIDE_BELOW_M, wave, smoothstep(BESIDE_M, WAVES_FROM_M, track.y))


## Reads the line again when another one is drawn.
func _follow_line() -> void:
	var table: AlignmentTable = _table.call() if _table.is_valid() else null
	if table == _read and (table != null or _line.is_empty()):
		return
	_read = table
	_corners.clear()
	_line = PackedVector3Array()
	if table == null or table.row_count() < 2:
		return
	var steps := maxi(1, ceili((table.station_end() - table.station_start()) / LINE_STEP_M))
	for step in steps + 1:
		var at := table.position64_at(lerpf(table.station_start(), table.station_end(), float(step) / steps))
		_line.append(Vector3(at[0], at[1], at[2]))


## The height of the line's point nearest to (`x`, `z`) in plan, and its distance there; [member rest_y] without a line.
func _track_near(x: float, z: float) -> Vector2:
	var last := _line.size() - 1
	if last < 1:
		return Vector2(rest_y, INF)
	var best := 0
	var best_sq := INF
	for index in range(0, last + 1, STRIDE):
		var away := Vector2(_line[index].x - x, _line[index].z - z).length_squared()
		if away < best_sq:
			best_sq = away
			best = index
	var found := Vector2(rest_y, INF)
	best_sq = INF
	for index in range(maxi(best - STRIDE, 0), mini(best + STRIDE, last)):
		var a := _line[index]
		var along := Vector2(_line[index + 1].x - a.x, _line[index + 1].z - a.z)
		var off := Vector2(x - a.x, z - a.z)
		var t := clampf(off.dot(along) / along.length_squared(), 0.0, 1.0) if along.length_squared() > 0.0 else 0.0
		var away := (off - along * t).length_squared()
		if away < best_sq:
			best_sq = away
			found = Vector2(lerpf(a.y, _line[index + 1].y, t), sqrt(away))
	return found

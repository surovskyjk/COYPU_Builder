class_name AlignmentTable
extends RefCounted
## Client-side mirror of one `alignment.frame_table` response (ADR 0007): the backend bakes a dense,
## non-uniformly spaced station grid (`domain/sampling.py: bake_stations` — a uniform grid merged with
## every geometric key station and refined by chord error near curves), and this table only interpolates
## between rows the backend already produced. It never constructs geometry, evaluates a clothoid or
## recomputes cant roll itself (ADR 0001).
##
## `position`/`roll`/`pitch`/`cant_mm`/`curvature`/`gradient`/`elevation` interpolate linearly between
## the bracketing rows; `rotation` uses [method Quaternion.slerp], never a linear/Euler blend;
## `segment_index` takes the lower row's value — a category, not a quantity. A query outside
## `[station_start, station_end]` clamps to the first/last row rather than extrapolating.
##
## Positions and rotations arrive already base-point-relative and in Godot axes (ADR 0004) — never route
## them through the axis mapping of [Origin]; that would double-apply it. What is drawn is `p - O` (ADR 0026 §3): a node is placed
## from [method position64_at] through [method Origin.place], and a per-frame reader subtracts `O` with [method Origin.local_of].
##
## Pinned to `shared/golden/frame_eval.json` by `client/tests/unit/test_alignment_table.gd`.

var _alignment_id := ""
var _row_count := 0
var _station_start := 0.0
var _station_end := 0.0

var _stations: PackedFloat64Array
var _positions: PackedVector3Array
var _rotations: PackedFloat32Array        # flat (x, y, z, w) per row — cols=4 decodes flat, not Vector4
var _roll: PackedFloat32Array
var _pitch: PackedFloat32Array
var _cant_mm: PackedFloat32Array
var _curvature: PackedFloat32Array
var _gradient: PackedFloat32Array
var _elevation: PackedFloat32Array
var _segment_index: PackedInt32Array

## Forward-walk hint for [method index_of]: callers overwhelmingly query increasing stations frame to
## frame (camera follow, playback scrubbing forward), so the common case is an O(1) bounds check instead
## of a fresh binary search.
var _last_index := 0


## Built from an alignment.frame_table response: the result Dictionary plus the decoded blobs.
static func from_envelope(envelope: IpcEnvelope) -> AlignmentTable:
	var table := AlignmentTable.new()
	table._alignment_id = str(envelope.result.get("alignment_id", ""))
	table._row_count = int(envelope.result.get("row_count", 0))
	table._station_start = float(envelope.result.get("station_start", 0.0))
	table._station_end = float(envelope.result.get("station_end", 0.0))

	table._stations = exact_stations(envelope.blobs)
	table._positions = envelope.blobs.get("position", PackedVector3Array())
	table._rotations = envelope.blobs.get("rotation", PackedFloat32Array())
	table._roll = envelope.blobs.get("roll", PackedFloat32Array())
	table._pitch = envelope.blobs.get("pitch", PackedFloat32Array())
	table._cant_mm = envelope.blobs.get("cant_mm", PackedFloat32Array())
	table._curvature = envelope.blobs.get("curvature", PackedFloat32Array())
	table._gradient = envelope.blobs.get("gradient", PackedFloat32Array())
	table._elevation = envelope.blobs.get("elevation", PackedFloat32Array())
	table._segment_index = envelope.blobs.get("segment_index", PackedInt32Array())
	return table


## The stations of a frame table's blobs in 64 bits: each `station` with what its 32 bits left out, `station_rest` (T-309). 32 bits
## alone are up to 16 mm off at 300 km. A table without the rest (a test's) gives its `station` as it is.
static func exact_stations(blobs: Dictionary) -> PackedFloat64Array:
	var coarse: PackedFloat32Array = blobs.get("station", PackedFloat32Array())
	var rest: PackedFloat32Array = blobs.get("station_rest", PackedFloat32Array())
	var out := PackedFloat64Array()
	out.resize(coarse.size())
	var whole := rest.size() == coarse.size()
	for i in coarse.size():
		out[i] = coarse[i] + (rest[i] if whole else 0.0)
	return out


func alignment_id() -> String:
	return _alignment_id


func row_count() -> int:
	return _row_count


func station_start() -> float:
	return _station_start


func station_end() -> float:
	return _station_end


## Row index of the last station <= s. Binary search with the forward-walk cache above; -1 before the
## first row; the last row index at or beyond the final station (it never reports past-the-end).
func index_of(station: float) -> int:
	var n := _stations.size()
	if n == 0:
		return -1
	if station < _stations[0]:
		return -1
	if station >= _stations[n - 1]:
		_last_index = n - 1
		return n - 1

	if (
		_last_index >= 0
		and _last_index < n - 1
		and _stations[_last_index] <= station
		and station < _stations[_last_index + 1]
	):
		return _last_index

	var lo := 0
	var hi := n - 1
	while lo < hi:
		var mid := (lo + hi + 1) / 2
		if _stations[mid] <= station:
			lo = mid
		else:
			hi = mid - 1
	_last_index = lo
	return lo


## Interpolated sample at an absolute station, clamped to the table's range.
func sample(station: float) -> FrameSample:
	var fs := FrameSample.new()
	var n := _stations.size()
	if n == 0:
		return fs

	var clamped := clampf(station, _stations[0], _stations[n - 1])
	var i := index_of(clamped)
	if i < 0:
		i = 0
	fs.station = clamped

	if i >= n - 1:
		_fill_exact(fs, n - 1)
		return fs

	var s0 := _stations[i]
	var s1 := _stations[i + 1]
	var t := 0.0 if s1 <= s0 else (clamped - s0) / (s1 - s0)
	_fill_interpolated(fs, i, i + 1, t)
	return fs


## Position only — the hot path for camera follow; avoids building a FrameSample.
func position_at(station: float) -> Vector3:
	var n := _positions.size()
	if n == 0:
		return Vector3.ZERO

	var clamped := clampf(station, _stations[0], _stations[n - 1])
	var i := index_of(clamped)
	if i < 0:
		i = 0
	if i >= n - 1:
		return _positions[n - 1]

	var s0 := _stations[i]
	var s1 := _stations[i + 1]
	var t := 0.0 if s1 <= s0 else (clamped - s0) / (s1 - s0)
	return _positions[i].lerp(_positions[i + 1], t)


## The same position in 64-bit floats (T-233, Part B, contract 4): the float32 row positions widened, the weight in float64, the
## result not narrowed. Base-relative, in Godot axes, like [method position_at]. Placement, picking and the per-frame evaluators read
## this; [method position_at] keeps its float32 result for the readouts that take a Vector3.
func position64_at(station: float) -> PackedFloat64Array:
	var n := _positions.size()
	if n == 0:
		return PackedFloat64Array([0.0, 0.0, 0.0])

	var clamped := clampf(station, _stations[0], _stations[n - 1])
	var i := index_of(clamped)
	if i < 0:
		i = 0
	if i >= n - 1:
		return _row64(n - 1)

	var s0 := _stations[i]
	var s1 := _stations[i + 1]
	var t := 0.0 if s1 <= s0 else (clamped - s0) / (s1 - s0)
	return Origin.lerp64(_row64(i), _row64(i + 1), t)


## The position at `station` relative to the render origin, as a [Vector3] for projection and the view (T-233): `position64_at` less `O`.
func render_at(station: float) -> Vector3:
	return Origin.local_of(position64_at(station))


func _row64(i: int) -> PackedFloat64Array:
	var p := _positions[i]
	return PackedFloat64Array([float(p.x), float(p.y), float(p.z)])


## The poses at `count` stations from `from_station`, `spacing_m` apart: each the position and the rotation (as a basis) that
## [method sample] gives at that station, bit for bit, with no [FrameSample] and one forward walk over the rows instead of a search
## per station (T-185). The bulk path of the sleeper fields, which place thousands of them when a span patch rebuilds its chunks.
func poses(from_station: float, spacing_m: float, count: int) -> Array[Transform3D]:
	var out: Array[Transform3D] = []
	var n := _stations.size()
	if n == 0 or count <= 0:
		return out
	out.resize(count)
	var first := _stations[0]
	var last := _stations[n - 1]
	var i := maxi(index_of(clampf(from_station, first, last)), 0)
	for k in count:
		var clamped := clampf(from_station + float(k) * spacing_m, first, last)
		while i < n - 1 and _stations[i + 1] <= clamped:
			i += 1
		if i >= n - 1:
			out[k] = Transform3D(Basis(_quat_at(n - 1)), _positions[n - 1])
			continue
		var s0 := _stations[i]
		var s1 := _stations[i + 1]
		var t := 0.0 if s1 <= s0 else (clamped - s0) / (s1 - s0)
		out[k] = Transform3D(Basis(_quat_at(i).slerp(_quat_at(i + 1), t)), _positions[i].lerp(_positions[i + 1], t))
	return out


## Raw column access for bulk consumers (track meshing, diagnostics ramps). Do not mutate.
func stations() -> PackedFloat64Array:
	return _stations


## Raw column access for bulk consumers (track meshing, diagnostics ramps). Do not mutate.
func positions() -> PackedVector3Array:
	return _positions


## Raw column access for the diagnostics texture (T-144 C). Do not mutate.
func curvature_column() -> PackedFloat32Array:
	return _curvature


## Raw column access for the diagnostics texture (T-144 C). Do not mutate.
func cant_mm_column() -> PackedFloat32Array:
	return _cant_mm


## Raw column access for the diagnostics texture (T-144 C). Do not mutate.
func gradient_column() -> PackedFloat32Array:
	return _gradient


func _quat_at(i: int) -> Quaternion:
	var base := i * 4
	if base + 3 >= _rotations.size():
		return Quaternion.IDENTITY
	return Quaternion(_rotations[base], _rotations[base + 1], _rotations[base + 2], _rotations[base + 3])


func _f32(column: PackedFloat32Array, i: int) -> float:
	return column[i] if i < column.size() else 0.0


func _i32(column: PackedInt32Array, i: int) -> int:
	return column[i] if i < column.size() else 0


func _fill_exact(fs: FrameSample, i: int) -> void:
	fs.station = _stations[i]
	fs.position = _positions[i]
	fs.rotation = _quat_at(i)
	fs.roll = _f32(_roll, i)
	fs.pitch = _f32(_pitch, i)
	fs.cant_mm = _f32(_cant_mm, i)
	fs.curvature = _f32(_curvature, i)
	fs.gradient = _f32(_gradient, i)
	fs.elevation = _f32(_elevation, i)
	fs.segment_index = _i32(_segment_index, i)


func _fill_interpolated(fs: FrameSample, i: int, j: int, t: float) -> void:
	fs.position = _positions[i].lerp(_positions[j], t)
	fs.rotation = _quat_at(i).slerp(_quat_at(j), t)
	fs.roll = lerpf(_f32(_roll, i), _f32(_roll, j), t)
	fs.pitch = lerpf(_f32(_pitch, i), _f32(_pitch, j), t)
	fs.cant_mm = lerpf(_f32(_cant_mm, i), _f32(_cant_mm, j), t)
	fs.curvature = lerpf(_f32(_curvature, i), _f32(_curvature, j), t)
	fs.gradient = lerpf(_f32(_gradient, i), _f32(_gradient, j), t)
	fs.elevation = lerpf(_f32(_elevation, i), _f32(_elevation, j), t)
	# A category, not a quantity — takes the lower row's value rather than interpolating.
	fs.segment_index = _i32(_segment_index, i)

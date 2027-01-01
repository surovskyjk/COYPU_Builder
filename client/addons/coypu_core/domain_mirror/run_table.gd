class_name RunTable
extends RefCounted
## Client-side mirror of one `run.get` response (ADR 0007): a kinematics run resampled by
## `domain/kinematics.py: bake_run_table` onto a uniform time grid, so there is no time blob and no
## search — `t = i * dt` reconstructs the row index directly. Force blobs
## (`f_traction`/`f_braking`/`f_resistance`) are omitted from the wire entirely, never zero-filled, when
## the source run carries none; [method has_forces] reports that, and [method traction_at] returns `0.0`
## rather than faking a value when it does. `cant_deficiency` is omitted the same way when the backend holds no track for the run (T-328), and
## [method cant_source] says which cant it was worked out with.
##
## Pinned to `shared/golden/run_table.json` by `client/tests/unit/test_run_table.gd`.

## The tolerance of [method time_at_station], in metres (T-141, architect 2026-12-03): the column is float32, whose step near 100 km is
## about 8 mm.
const STATION_TOL_M := 0.01
## [method cant_source]: the track's own cant, the one designed for [method cant_tier], or none.
const CANT_OF_TRACK := "track"
const CANT_OF_DESIGN := "design"
const WITHOUT_CANT := "none"

var _run_id := ""
var _dt := 0.0
var _duration := 0.0
var _row_count := 0
var _direction := 1
var _stops: Array[Dictionary] = []

var _station: PackedFloat32Array
var _speed: PackedFloat32Array
var _accel: PackedFloat32Array
var _traction: PackedFloat32Array
var _braking: PackedFloat32Array
var _resistance: PackedFloat32Array
var _deficiency: PackedFloat32Array
var _design_cant: PackedFloat32Array
var _cant_source := ""
var _cant_tier := ""
var _has_forces := false
## Where the run lies on the clock (T-295): it starts at `_start` of a clock `_span` long. An unshifted run is its own clock.
var _start := 0.0
var _span := -1.0
var _top_speed := -1.0
var _top_force := -1.0


static func from_envelope(envelope: IpcEnvelope) -> RunTable:
	var table := RunTable.new()
	table._run_id = str(envelope.result.get("run_id", ""))
	table._dt = float(envelope.result.get("dt", 0.0))
	table._row_count = int(envelope.result.get("row_count", 0))
	table._duration = float(envelope.result.get("duration_s", 0.0))
	table._direction = int(envelope.result.get("direction", 1))

	for entry: Variant in envelope.result.get("stops", []):
		if entry is Dictionary:
			table._stops.append(entry)

	table._station = envelope.blobs.get("station", PackedFloat32Array())
	table._speed = envelope.blobs.get("speed", PackedFloat32Array())
	table._accel = envelope.blobs.get("accel", PackedFloat32Array())
	table._traction = envelope.blobs.get("f_traction", PackedFloat32Array())
	table._braking = envelope.blobs.get("f_braking", PackedFloat32Array())
	table._resistance = envelope.blobs.get("f_resistance", PackedFloat32Array())
	table._has_forces = envelope.blobs.has("f_traction")
	table._deficiency = envelope.blobs.get("cant_deficiency", PackedFloat32Array())
	table._design_cant = envelope.blobs.get("cant", PackedFloat32Array())
	var source: Variant = envelope.result.get("cant_source")
	table._cant_source = source if source is String else ""
	var tier: Variant = envelope.result.get("cant_tier")
	table._cant_tier = tier if tier is String else ""
	return table


## This run on another clock (T-295): it starts at `start_s` of a clock `span_s` long, as a service of a plan does. The columns are
## shared. Every time this table takes and gives is then the clock's; before its start the run stands at its first row, and after its end
## at its last, at no speed.
func shifted(start_s: float, span_s: float) -> RunTable:
	var out := RunTable.new()
	for field: String in ["_run_id", "_dt", "_duration", "_row_count", "_direction", "_stops", "_station", "_speed", "_accel", "_traction",
			"_braking", "_resistance", "_deficiency", "_design_cant", "_cant_source", "_cant_tier", "_has_forces"]:
		out.set(field, get(field))
	out._start = _start + start_s
	out._span = maxf(span_s, out._start + _duration)
	return out


## When the run starts and ends on its clock: 0 and [method duration] unless it is [method shifted].
func start_s() -> float:
	return _start


func end_s() -> float:
	return _start + _duration


func is_shifted() -> bool:
	return _span >= 0.0


## Whether the train is running (or stands at a stop) at `t`.
func is_under_way(t: float) -> bool:
	return t >= _start and t <= _start + _duration


func run_id() -> String:
	return _run_id


func dt() -> float:
	return _dt


## The length of the clock: the run's own duration, or the span it was [method shifted] onto.
func duration() -> float:
	return _span if _span >= 0.0 else _duration


func row_count() -> int:
	return _row_count


func direction() -> int:              # +1 forward, -1 reverse
	return _direction


func stops() -> Array[Dictionary]:
	return _stops


func has_forces() -> bool:
	return _has_forces


## O(1): i = t / dt, then lerp with the next row. Clamped at both ends.
func station_at(t: float) -> float:
	return _sample(_station, t)


func speed_at(t: float) -> float:
	return _sample(_speed, t) if not is_shifted() or is_under_way(t) else 0.0


func accel_at(t: float) -> float:
	return _sample(_accel, t) if not is_shifted() or is_under_way(t) else 0.0


## The cant deficiency in mm at `t`, negative for an excess (T-328): the backend's column. NAN without one, and before and after a
## [method shifted] run.
func cant_deficiency_at(t: float) -> float:
	if _deficiency.is_empty() or is_shifted() and not is_under_way(t):
		return NAN
	return _sample(_deficiency, t)


## The cant that [method cant_deficiency_at] was worked out with: [constant CANT_OF_TRACK], [constant CANT_OF_DESIGN] or
## [constant WITHOUT_CANT]; "" without the column, or from a backend that does not say.
func cant_source() -> String:
	return _cant_source


## The tier whose designed cant [method design_cant_at] gives, or "".
func cant_tier() -> String:
	return _cant_tier


## The cant in mm designed for [method cant_tier], at `t`; NAN where [method cant_deficiency_at] has none or another cant was taken.
func design_cant_at(t: float) -> float:
	if _design_cant.is_empty() or is_shifted() and not is_under_way(t):
		return NAN
	return _sample(_design_cant, t)


## The first time at which the lead station reaches `s` (T-141), interpolated between the two rows that bracket it. For
## direction +1 "reaches" is `station >= s − STATION_TOL_M`, for −1 it is `station <= s + STATION_TOL_M`: the column is float32, so a
## station can round just below a float64 `s`. NAN when `s` lies outside the run's station range, widened by the same tolerance. A
## dwell plateau gives its arrival, since the station column is monotonic. A binary search over the column: O(log n).
func time_at_station(s: float) -> float:
	var n := _station.size()
	if n == 0 or _dt <= 0.0:
		return NAN
	var first := _station[0]
	var last := _station[n - 1]
	if s < minf(first, last) - STATION_TOL_M or s > maxf(first, last) + STATION_TOL_M:
		return NAN
	var lo := 0
	var hi := n - 1
	while lo < hi:
		var mid := (lo + hi) >> 1
		if _reaches(_station[mid], s):
			hi = mid
		else:
			lo = mid + 1
	if lo == 0:
		return _start
	var before := _station[lo - 1]
	var after := _station[lo]
	var frac := clampf((s - before) / (after - before), 0.0, 1.0)
	return _start + (float(lo - 1) + frac) * _dt


## The last time at which the lead stands at `s` (T-295): the departure of a dwell there, else [method time_at_station]. NAN outside the
## run's stations, and the run's end at its last one.
func time_leaving_station(s: float) -> float:
	var arrive := time_at_station(s)
	if is_nan(arrive):
		return NAN
	var lo := 0
	var hi := _station.size()
	while lo < hi:
		var mid := (lo + hi) >> 1
		if (_station[mid] < s - STATION_TOL_M) if _direction < 0 else (_station[mid] > s + STATION_TOL_M):
			hi = mid
		else:
			lo = mid + 1
	if lo == _station.size():
		return end_s()
	return maxf(arrive, _start + float(maxi(lo - 1, 0)) * _dt)


## One entry per stop the run reaches, in time order: `{stop, arrive_s, depart_s}`, where `stop` is the StopDTO dictionary. When the
## StopDTO carries `arrive_s` and `depart_s` (T-149: `run.get` sets them from the source's dwell rows) they are used as given, and a wire
## arrival is kept even when the station lies past the run's end: a terminal stop can sit up to 1.5 m beyond its last row (T-141 re-review).
## Otherwise `arrive_s` is [method time_at_station] of the station, and a stop the run never reaches is left out. `depart_s` is the
## arrival plus the dwell, clamped to the duration, unless the wire gives it. Each time is read on its own, so a stop with one wire time
## and one null takes the other from here.
func stop_times() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for stop: Dictionary in _stops:
		var arrive := _start + _wire_time(stop, "arrive_s", NAN)
		if is_nan(arrive):
			arrive = time_at_station(float(stop.get("station_m", 0.0)))
			if is_nan(arrive):
				continue
		var depart := _start + _wire_time(stop, "depart_s", minf(arrive - _start + float(stop.get("dwell_s", 0.0)), _duration))
		out.append({"stop": stop, "arrive_s": arrive, "depart_s": depart})
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["arrive_s"]) < float(b["arrive_s"]))
	return out


## The time under `key` in the StopDTO, or `fallback` when it is absent or null: an unset time arrives as JSON null.
static func _wire_time(stop: Dictionary, key: String, fallback: float) -> float:
	var value: Variant = stop.get(key)
	return float(value) if value is float else fallback


func _reaches(station: float, s: float) -> bool:
	return station <= s + STATION_TOL_M if _direction < 0 else station >= s - STATION_TOL_M


## 0.0 when the run carries no force data; check [method has_forces] first.
func traction_at(t: float) -> float:
	if not _has_forces or (is_shifted() and not is_under_way(t)):
		return 0.0
	return _sample(_traction, t)


## The braking force's column, as the run carries it; 0.0 when the run has no force data.
func braking_at(t: float) -> float:
	if not _has_forces or (is_shifted() and not is_under_way(t)):
		return 0.0
	return _sample(_braking, t)


## The run's greatest speed, in m/s (T-327: how far a speed dial reaches).
func top_speed() -> float:
	if _top_speed < 0.0:
		_top_speed = _greatest(_speed)
	return _top_speed


## The greatest force of the run, driving or braking, in kN; 0.0 without force data.
func top_force() -> float:
	if _top_force < 0.0:
		_top_force = maxf(_greatest(_traction), _greatest(_braking))
	return _top_force


static func _greatest(column: PackedFloat32Array) -> float:
	var most := 0.0
	for value in column:
		most = maxf(most, absf(value))
	return most


## During a dwell the source column is flat and speed is zero — lerping two equal-ish neighbouring rows
## is itself flat, so no dwell/boundary special case is needed here.
func _sample(column: PackedFloat32Array, t: float) -> float:
	var n := column.size()
	if n == 0:
		return 0.0
	if n == 1 or _dt <= 0.0:
		return column[0]

	var clamped := clampf(t - _start, 0.0, _duration)
	var f := clamped / _dt
	var i := int(floor(f))
	if i >= n - 1:
		return column[n - 1]
	if i < 0:
		i = 0
	var frac := f - float(i)
	return lerpf(column[i], column[i + 1], frac)

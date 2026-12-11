class_name DesignPatch
extends RefCounted
## The span-local patch of a design's frame table after an edit (T-174, contract item 5, ADR 0013 §7). Pure: it takes the table
## the client holds, the rows the backend returned for the changed span, and the span, and returns the table to hold next. No
## request and no node, so the splice is tested on its own.
##
## The stations are float32 on the wire, so the split between the head, the span and the tail is made on those values. The head
## is the rows before the span's start, which the edit does not touch. The span rows are the backend's own. The tail is the rows
## after the span's old end: kept when the change in length is zero, and refetched with the span otherwise (see [method splice]).

const STATIONS := "station"


## The rows of `old` before `span_start` (the head), then the rows of `fresh` (the backend's rows for the span, or for the span and
## the tail), then, when `keep_tail` is true, the rows of `old` after `span_end_before`. Each blob is cut at its row boundaries, so
## a blob of several values per row (rotation) keeps its rows whole. The result is an envelope shaped as an
## `alignment.frame_table` reply, so [method AlignmentTable.from_envelope] reads it.
static func splice(old: IpcEnvelope, fresh: IpcEnvelope, span_start: float, span_end_before: float, keep_tail: bool) -> IpcEnvelope:
	var old_stations: PackedFloat32Array = old.blobs.get(STATIONS, PackedFloat32Array())
	var fresh_stations: PackedFloat32Array = fresh.blobs.get(STATIONS, PackedFloat32Array())
	var rows := old_stations.size()
	var head := _count_before(old_stations, span_start)
	var tail_from := _count_upto(old_stations, span_end_before)
	# The fresh rows set the boundaries: the backend cuts its grid in float64 while the held table is float32, so a row at the
	# span's end can round onto the same float32 value and be left out of both the fresh rows and the tail (T-174 round 2).
	if not fresh_stations.is_empty():
		head = _count_before(old_stations, fresh_stations[0])
		tail_from = _count_upto(old_stations, fresh_stations[fresh_stations.size() - 1])
	var out := IpcEnvelope.new()
	out.type = "res"
	out.error = {}
	out.blobs = {}
	for name: String in old.blobs:
		if not fresh.blobs.has(name):
			continue
		var before: Variant = old.blobs[name]
		var width := _width(before, rows)
		var part: Variant = _cut(before, 0, head * width)
		part = _join(part, fresh.blobs[name])
		if keep_tail:
			part = _join(part, _cut(before, tail_from * width, rows * width))
		out.blobs[name] = part
	var kept: PackedFloat32Array = out.blobs.get(STATIONS, PackedFloat32Array())
	var end_station := float(old.result.get("station_end", 0.0)) if keep_tail else float(fresh.result.get("station_end", 0.0))
	out.result = {
		"alignment_id": String(old.result.get("alignment_id", "")),
		"row_count": kept.size(),
		"station_start": float(old.result.get("station_start", 0.0)),
		"station_end": end_station,
	}
	return out


## The indices of the track chunks (the `chunks` metadata of `alignment.track_mesh`) that overlap the station range `low`..`high`,
## sorted. With a finite `after`, every chunk that starts at or beyond it is named too.
static func chunks_overlapping(chunks: Array, low: float, high: float, after := INF) -> Array[int]:
	var found: Array[int] = []
	for info: Dictionary in chunks:
		var index := int(info.get("chunk_index", -1))
		var start := float(info.get("station_start", 0.0))
		var end := float(info.get("station_end", 0.0))
		var overlaps := end >= low and start <= high
		var trailing := is_finite(after) and start >= after
		if (overlaps or trailing) and index >= 0 and not found.has(index):
			found.append(index)
	found.sort()
	return found


## Whether a span changes the length, beyond rounding, so the tail moves in station.
static func changes_length(delta: float) -> bool:
	return absf(delta) > 1e-9


## How many of the sorted float32 stations lie strictly below `value` (its float32 value).
static func _count_before(stations: PackedFloat32Array, value: float) -> int:
	var cut := _as_float32(value)
	var count := 0
	for station in stations:
		if station >= cut:
			break
		count += 1
	return count


## How many of the sorted float32 stations lie at or below `value` (its float32 value).
static func _count_upto(stations: PackedFloat32Array, value: float) -> int:
	var cut := _as_float32(value)
	var count := 0
	for station in stations:
		if station > cut:
			break
		count += 1
	return count


static func _as_float32(value: float) -> float:
	var one := PackedFloat32Array([value])
	return one[0]


## The values per row of a blob: its size over the row count (1 for stations, 4 for rotations).
static func _width(blob: Variant, rows: int) -> int:
	if rows <= 0:
		return 1
	return maxi(_size_of(blob) / rows, 1)


static func _size_of(blob: Variant) -> int:
	if blob is PackedVector3Array:
		return (blob as PackedVector3Array).size()
	if blob is PackedFloat32Array:
		return (blob as PackedFloat32Array).size()
	if blob is PackedInt32Array:
		return (blob as PackedInt32Array).size()
	if blob is PackedFloat64Array:
		return (blob as PackedFloat64Array).size()
	return 0


static func _cut(blob: Variant, from: int, to: int) -> Variant:
	if blob is PackedVector3Array:
		return (blob as PackedVector3Array).slice(from, to)
	if blob is PackedFloat32Array:
		return (blob as PackedFloat32Array).slice(from, to)
	if blob is PackedInt32Array:
		return (blob as PackedInt32Array).slice(from, to)
	if blob is PackedFloat64Array:
		return (blob as PackedFloat64Array).slice(from, to)
	return blob


## The two blobs joined, as a new array of the same type.
static func _join(first: Variant, second: Variant) -> Variant:
	if first is PackedVector3Array and second is PackedVector3Array:
		return (first as PackedVector3Array) + (second as PackedVector3Array)
	if first is PackedFloat32Array and second is PackedFloat32Array:
		return (first as PackedFloat32Array) + (second as PackedFloat32Array)
	if first is PackedInt32Array and second is PackedInt32Array:
		return (first as PackedInt32Array) + (second as PackedInt32Array)
	if first is PackedFloat64Array and second is PackedFloat64Array:
		return (first as PackedFloat64Array) + (second as PackedFloat64Array)
	return first

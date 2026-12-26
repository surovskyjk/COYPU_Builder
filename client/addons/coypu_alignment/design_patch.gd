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
const REST := "station_rest"  # what the 32 bits of `station` leave out (T-309)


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


## The table to draw at once after a span patch that moved the stations after the span by `delta` (T-196): the rows of `old` before
## `span_start`, the rows of `fresh` (the backend's rows for the span alone), then the rows of `old` after `span_end_before`, their
## stations moved by `delta`. The tail's geometry did not change, only its stations: until it is read again ([method splice] with the
## tail), its stations are the old ones moved, in float32. The result is shaped as an `alignment.frame_table` reply.
static func splice_shifted(old: IpcEnvelope, fresh: IpcEnvelope, span_start: float, span_end_before: float, delta: float) -> IpcEnvelope:
	var out := splice(old, fresh, span_start, span_end_before, false)
	var old_stations: PackedFloat32Array = old.blobs.get(STATIONS, PackedFloat32Array())
	var fresh_stations: PackedFloat32Array = fresh.blobs.get(STATIONS, PackedFloat32Array())
	# The fresh rows end at a new station: the tail starts after it, moved back into the old stations.
	var tail_from := _count_upto(old_stations, span_end_before)
	if not fresh_stations.is_empty():
		tail_from = _count_upto(old_stations, fresh_stations[fresh_stations.size() - 1] - delta)
	for name: String in old.blobs:
		if not out.blobs.has(name):
			continue
		var before: Variant = old.blobs[name]
		var width := _width(before, old_stations.size())
		var tail: Variant = _cut(before, tail_from * width, old_stations.size() * width)
		if name == STATIONS:
			var moved := PackedFloat32Array(tail)
			var exact := _exact_tail(old, tail_from)
			for i in moved.size():
				moved[i] = exact[i] + delta
			tail = moved
		elif name == REST:
			var rest := PackedFloat32Array(tail)
			var exact := _exact_tail(old, tail_from)
			for i in rest.size():
				rest[i] = exact[i] + delta - _as_float32(exact[i] + delta)
			tail = rest
		out.blobs[name] = _join(out.blobs[name], tail)
	var kept: PackedFloat32Array = out.blobs.get(STATIONS, PackedFloat32Array())
	out.result["row_count"] = kept.size()
	out.result["station_end"] = float(old.result.get("station_end", 0.0)) + delta
	return out


static func _exact_tail(old: IpcEnvelope, from: int) -> PackedFloat64Array:
	return AlignmentTable.exact_stations(old.blobs).slice(from)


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


## The track chunks a span patch fetches (T-174, T-185), from the chunk list `chunks` after the edit, for the span `span` (a `SpanDTO`
## dictionary): those the span overlaps. When the length changed, also every chunk from the shorter of the old and the new end on,
## so the last chunk ends at the new end and the chunks a longer alignment gained are built; and, unless the chainage is kept, every
## chunk from the span's new end on, as the stations after it moved. Sorted.
static func span_chunks(chunks: Array, span: Dictionary, keep_chainage: bool) -> Array[int]:
	var low := float(span.get("after_start", span.get("before_start", 0.0)))
	var after_end := float(span.get("after_end", 0.0))
	var delta := float(span.get("delta", 0.0))
	if not changes_length(delta):
		return chunks_overlapping(chunks, low, after_end)
	var after := INF if keep_chainage else minf(after_end, float(span.get("before_end", 0.0)))
	var found := chunks_overlapping(chunks, low, after_end, after)
	var new_end := -INF
	for info: Dictionary in chunks:
		new_end = maxf(new_end, float(info.get("station_end", 0.0)))
	for index in chunks_overlapping(chunks, minf(new_end, new_end - delta), INF):
		if not found.has(index):
			found.append(index)
	found.sort()
	return found


## The track chunks a span patch leaves to its tail refresh (T-185 round 3): when the length changed and the chainage is kept, every
## chunk of the chunk list `chunks` after the last one the span `span` overlaps that `fetched` (the chunks the patch rebuilt) leaves
## out. Their stations moved by the change in length, so they meet their neighbours with a seam until they are rebuilt. Sorted; empty
## when the length did not change or the chainage is not kept, as [method span_chunks] then names them all.
static func tail_chunks(chunks: Array, span: Dictionary, keep_chainage: bool, fetched: Array[int]) -> Array[int]:
	var tail: Array[int] = []
	if not keep_chainage or not changes_length(float(span.get("delta", 0.0))):
		return tail
	var low := float(span.get("after_start", span.get("before_start", 0.0)))
	var overlapped := chunks_overlapping(chunks, low, float(span.get("after_end", 0.0)))
	var span_last: int = overlapped.back() if not overlapped.is_empty() else -1
	for index in chunk_count(chunks):
		if index > span_last and not fetched.has(index):
			tail.append(index)
	return tail


## How many chunks the chunk list `chunks` names: one past its largest `chunk_index`, 0 for an empty list.
static func chunk_count(chunks: Array) -> int:
	var count := 0
	for info: Dictionary in chunks:
		count = maxi(count, int(info.get("chunk_index", -1)) + 1)
	return count


## The chunks `indices` cut into runs for `alignment.track_mesh`'s `chunk_indices` (T-185), in their order, each run's blobs at
## most `max_bytes` by the counts the chunk list gives (float32 vertices, normals and UVs, int32 indices). A chunk larger than
## `max_bytes` on its own is a run of its own. One run when they all fit; none for no index.
static func track_batches(chunks: Array, indices: Array[int], max_bytes: int) -> Array:
	var bytes := {}
	for info: Dictionary in chunks:
		var index := int(info.get("chunk_index", -1))
		var size := int(info.get("vertex_count", 0)) * (12 + 12 + 8) + int(info.get("index_count", 0)) * 4
		bytes[index] = int(bytes.get(index, 0)) + size
	var batches: Array = []
	var batch: Array = []
	var held := 0
	for index in indices:
		var size := int(bytes.get(index, 0))
		if not batch.is_empty() and held + size > max_bytes:
			batches.append(batch)
			batch = []
			held = 0
		batch.append(index)
		held += size
	if not batch.is_empty():
		batches.append(batch)
	return batches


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

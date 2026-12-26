class_name NavModel
extends Node
## What the project has for the map and the figures (T-328): the tracks and roads, the stops of the bound run and the structures. One model
## feeds every map. A shown map and the figures call [method refresh], which looks at the project at most once in [constant LOOK_MS].

signal changed()

const LOOK_MS := 500
## Of tracks that run together the followed one is taken, unless another is nearer by this much.
const NEARER_M := 0.5

var tracks: Array[NavTrack] = []
## Each `{name, station_m, id, at: Vector2}`, along the track of the bound run.
var stops: Array[Dictionary] = []
## Each `{name, kind, id, line: PackedVector2Array}`; `kind` is `bridge`, `tunnel`, `culvert` or `wall`.
var structures: Array[Dictionary] = []

var _lines := Callable()
var _structures := Callable()
var _playback := Callable()
var _looked := -LOOK_MS
var _key := []


## The Callables of the composition root: `lines() -> Array` of `{id, name, road, table}`, `structures() -> Array` of `structure.list`'s rows, and
## `playback() -> PlaybackController`, which may be null.
func setup(lines: Callable, structure_rows: Callable, playback_source: Callable) -> void:
	name = "NavModel"
	_lines = lines
	_structures = structure_rows
	_playback = playback_source


## The bound playback, or null when no run is bound.
func playback() -> PlaybackController:
	var found: PlaybackController = _playback.call() if _playback.is_valid() else null
	return found if is_instance_valid(found) and found.is_bound() else null


func track(id: String) -> NavTrack:
	for one in tracks:
		if one.id == id:
			return one
	return null


func refresh(now_ms := Time.get_ticks_msec()) -> void:
	if now_ms - _looked < LOOK_MS or not _lines.is_valid():
		return
	_looked = now_ms
	var lines: Array = _lines.call()
	var rows: Array = _structures.call() if _structures.is_valid() else []
	var driven := playback()
	var run := driven.run_table() if driven != null else null
	var key := [run.get_instance_id() if run != null else 0, driven.alignment_id() if driven != null else "", rows.hash()]
	for entry: Dictionary in lines:
		key.append_array([entry["id"], entry["name"], entry["road"], (entry["table"] as AlignmentTable).get_instance_id()])
	if key == _key:
		return
	_key = key
	_read(lines, rows, driven)
	changed.emit()


func _read(lines: Array, rows: Array, driven: PlaybackController) -> void:
	var before := tracks
	tracks = []
	for entry: Dictionary in lines:
		var kept: NavTrack = null
		for one in before:
			if one.id == entry["id"] and one.table == entry["table"] and one.road == entry["road"]:
				kept = one
				kept.name = entry["name"]
		tracks.append(kept if kept != null else NavTrack.create(entry["id"], entry["name"], entry["road"], entry["table"]))
	stops = []
	var run_track := track(driven.alignment_id()) if driven != null else null
	if run_track != null:
		for stop: Dictionary in driven.run_table().stops():
			var station := float(stop.get("station_m", 0.0))
			stops.append({"name": String(stop.get("name", "")).strip_edges(), "station_m": station, "id": run_track.id, "at": run_track.plan_at(station)})
	structures = []
	for row: Dictionary in rows:
		var along := track(String(row.get("alignment_id", "")))
		if along != null:
			var from_m := float(row.get("s_from", 0.0))
			var to_m := float(row.get("s_to", from_m))
			structures.append({"name": String(row.get("name", "")), "kind": String(row.get("kind", "")), "id": along.id,
				"line": along.stretch(from_m, to_m)})


## The place nearest to (`x`, `z`) on any track, as `{track, station, distance}`, or empty without one within `within_m`. Tracks are preferred to
## roads of the same distance, and `preferred` to every other.
func nearest(x: float, z: float, preferred := "", within_m := INF) -> Dictionary:
	var best := {}
	for one in tracks:
		var reach := float(best["distance"]) + NEARER_M if not best.is_empty() else within_m
		var found := one.finder().nearest(x, z, reach)
		if found.is_empty():
			continue
		var off := found[1] - (NEARER_M if one.id == preferred else 0.0)
		if best.is_empty() or off < float(best["rank"]):
			best = {"track": one, "station": found[0], "distance": found[1], "rank": off}
	best.erase("rank")
	return best


## The place of the plan's point `at` for a view that goes there: `{at: PackedFloat64Array, track, station}`. Within `reach_m` of a track it is on the track;
## else `track` is null, and the height is that of the nearest track.
func place_at(at: Vector2, reach_m: float, preferred := "") -> Dictionary:
	var found := nearest(at.x, at.y, preferred)
	if found.is_empty():
		return {"at": PackedFloat64Array([at.x, 0.0, at.y]), "track": null, "station": NAN}
	var on_track := (found["track"] as NavTrack).table.position64_at(found["station"])
	if float(found["distance"]) <= reach_m:
		return {"at": on_track, "track": found["track"], "station": found["station"]}
	return {"at": PackedFloat64Array([at.x, on_track[1], at.y]), "track": null, "station": NAN}

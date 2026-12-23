class_name PlanDiagram
extends RefCounted
## The numbers of one time-distance diagram (T-295): its tracks from `run_plan.tracks`, a train's line, the stops' bands, and what is marked,
## two trains that meet on one track and a train too close behind another. Nothing here draws, so all of it is unit-tested.
##
## The distance is the station of the diagram's own alignment. A parallel track's stations are read onto it from the pairs the backend sent.

const MEET := "meet"
const FOLLOW := "follow"
## The points of a line, its stops' own beside them.
const LINE_POINTS := 240
## The stations at which two trains that follow each other are compared.
const FOLLOW_ROWS := 60
const MAX_MARKS := 100
## Stops nearer than this are one band.
const BAND_GAP_M := 30.0
## A gap this much under the headway is not marked: the runs are sampled in time.
const HEADWAY_TOL_S := 0.1

var root_id := ""
var name := ""
var _tracks := {}  # alignment id -> {name, stations, root}


## The diagram of a `PlanDiagramDTO`.
static func of(dto: Dictionary) -> PlanDiagram:
	var out := PlanDiagram.new()
	out.root_id = String(dto.get("root_id", ""))
	out.name = String(dto.get("name", ""))
	for track: Dictionary in dto.get("tracks", []):
		out._tracks[String(track["alignment_id"])] = {
			"name": String(track.get("name", "")),
			"stations": PackedFloat64Array(track["stations"]),
			"root": PackedFloat64Array(track["root_stations"]),
		}
	return out


func has_track(alignment_id: String) -> bool:
	return _tracks.has(alignment_id)


## The trains of `trains` that run on this diagram's tracks, by index.
func trains_on(trains: Array[PlanTrain]) -> PackedInt32Array:
	var out := PackedInt32Array()
	for i in trains.size():
		if has_track(trains[i].alignment_id()):
			out.append(i)
	return out


## The diagram's distance of the station `s` of a track.
func distance_of(alignment_id: String, s: float) -> float:
	var stations: PackedFloat64Array = _tracks[alignment_id]["stations"]
	var root: PackedFloat64Array = _tracks[alignment_id]["root"]
	var after := clampi(stations.bsearch(s), 1, stations.size() - 1)
	var from := stations[after - 1]
	var part := clampf((s - from) / maxf(stations[after] - from, 1e-9), 0.0, 1.0)
	return lerpf(root[after - 1], root[after], part)


## Whether another track than `alignment_id` lies beside `distance`, so that two trains can pass there.
func has_second_track(alignment_id: String, distance: float) -> bool:
	for other: String in _tracks:
		var root: PackedFloat64Array = _tracks[other]["root"]
		if other != alignment_id and distance >= root[0] and distance <= root[-1]:
			return true
	return false


## The train's line: points (the plan's time, the distance), in time order.
func line(train: PlanTrain) -> PackedVector2Array:
	var times := PackedFloat64Array()
	var start := train.run.start_s()
	var end := train.run.end_s()
	for k in LINE_POINTS + 1:
		times.append(lerpf(start, end, float(k) / LINE_POINTS))
	for entry: Dictionary in train.run.stop_times():
		for t: float in [entry["arrive_s"], entry["depart_s"]]:
			if t > start and t < end:
				times.append(t)
	times.sort()
	var out := PackedVector2Array()
	for t: float in times:
		out.append(Vector2(t, distance_of(train.alignment_id(), train.run.station_at(t))))
	return out


## The bands of the stops the trains make: `{name, from, to}`, where the train stands, from the lowest up. Those of one name that lie
## together, and those that overlap, are one.
func stop_bands(trains: Array[PlanTrain]) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var seen := {}
	for i in trains_on(trains):
		var train := trains[i]
		var key := "%s|%s" % [train.run.run_id(), train.alignment_id()]
		if seen.has(key):
			continue
		seen[key] = true
		for stop: Dictionary in train.run.stops():
			var front := float(stop.get("station_m", 0.0))
			var a := distance_of(train.alignment_id(), front)
			var b := distance_of(train.alignment_id(), front - train.direction() * train.length_m())
			found.append({"name": String(stop.get("name", "")).strip_edges(), "from": minf(a, b), "to": maxf(a, b)})
	found.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["from"]) < float(b["from"]))
	var out: Array[Dictionary] = []
	for band: Dictionary in found:
		if not out.is_empty() and float(band["from"]) <= float(out[-1]["to"]) + BAND_GAP_M \
				and (String(out[-1]["name"]) == String(band["name"]) or String(band["name"]).is_empty() or String(out[-1]["name"]).is_empty()):
			out[-1]["to"] = maxf(float(out[-1]["to"]), float(band["to"]))
			if String(out[-1]["name"]).is_empty():
				out[-1]["name"] = band["name"]
		else:
			out.append(band)
	return out


## What the diagram marks, in time order, at most [constant MAX_MARKS]: `{kind, a, b, t, distance, gap_s}` with the trains' indices, `a` the
## one ahead of `b` for [constant FOLLOW].
func marks(trains: Array[PlanTrain], headway_s: float) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var ways := {}  # "alignment|direction" -> the trains, by index
	for i in trains_on(trains):
		var key := "%s|%d" % [trains[i].alignment_id(), trains[i].direction()]
		if not ways.has(key):
			ways[key] = PackedInt32Array()
		ways[key].append(i)
	for key: String in ways:
		var same: PackedInt32Array = ways[key]
		for k in range(1, same.size()):
			var mark := follow_mark(trains, same[k - 1], same[k], headway_s)
			if not mark.is_empty():
				out.append(mark)
		if key.ends_with("|1"):
			for a in same:
				for b in ways.get("%s|-1" % trains[a].alignment_id(), PackedInt32Array()):
					var mark := meet_mark(trains, a, b)
					if not mark.is_empty():
						out.append(mark)
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["t"]) < float(b["t"]))
	if out.size() > MAX_MARKS:
		out.resize(MAX_MARKS)
	return out


## Where and when the train `a`, which runs with the stations, meets `b`, which runs against them, on the same track: `{t, station}`, or empty
## when they do not.
static func meeting(a: RunTable, b: RunTable) -> Dictionary:
	var lo := maxf(a.start_s(), b.start_s())
	var hi := minf(a.end_s(), b.end_s())
	if lo > hi or a.station_at(lo) > b.station_at(lo) or a.station_at(hi) < b.station_at(hi):
		return {}
	for step in 40:
		var mid := 0.5 * (lo + hi)
		if a.station_at(mid) >= b.station_at(mid):
			hi = mid
		else:
			lo = mid
	return {"t": hi, "station": 0.5 * (a.station_at(hi) + b.station_at(hi))}


func meet_mark(trains: Array[PlanTrain], a: int, b: int) -> Dictionary:
	var at := meeting(trains[a].run, trains[b].run)
	if at.is_empty():
		return {}
	var distance := distance_of(trains[a].alignment_id(), float(at["station"]))
	if has_second_track(trains[a].alignment_id(), distance):
		return {}
	return {"kind": MEET, "a": a, "b": b, "t": at["t"], "distance": distance, "gap_s": 0.0}


## The least time between two trains that run the same way on the same track, front to front at one place, over the stations both reach:
## `{gap_s, t, station, ahead}`, `ahead` 0 when `a` leads. 0 s when one catches the other up. Empty when they share no station.
static func least_gap(a: RunTable, b: RunTable) -> Dictionary:
	var ends_a := [a.station_at(a.start_s()), a.station_at(a.end_s())]
	var ends_b := [b.station_at(b.start_s()), b.station_at(b.end_s())]
	var from := maxf(minf(ends_a[0], ends_a[1]), minf(ends_b[0], ends_b[1]))
	var to := minf(maxf(ends_a[0], ends_a[1]), maxf(ends_b[0], ends_b[1]))
	if from > to:
		return {}
	var first := from if a.direction() > 0 else to
	var ahead := 0 if a.time_at_station(first) <= b.time_at_station(first) else 1
	var leader := a if ahead == 0 else b
	var follower := b if ahead == 0 else a
	var best := {}
	for k in FOLLOW_ROWS + 1:
		var s := lerpf(from, to, float(k) / FOLLOW_ROWS)
		var arrive := follower.time_at_station(s)
		var gap := minf(arrive - leader.time_at_station(s), follower.time_leaving_station(s) - leader.time_leaving_station(s))
		if is_nan(gap):
			continue
		if best.is_empty() or gap < float(best["gap_s"]):
			best = {"gap_s": gap, "t": arrive, "station": s, "ahead": ahead}
	if not best.is_empty():
		best["gap_s"] = maxf(float(best["gap_s"]), 0.0)
	return best


func follow_mark(trains: Array[PlanTrain], a: int, b: int, headway_s: float) -> Dictionary:
	var least := least_gap(trains[a].run, trains[b].run)
	if least.is_empty() or float(least["gap_s"]) >= headway_s - HEADWAY_TOL_S:
		return {}
	var leads := int(least["ahead"]) == 0
	return {"kind": FOLLOW, "a": a if leads else b, "b": b if leads else a, "t": least["t"],
		"distance": distance_of(trains[a].alignment_id(), float(least["station"])), "gap_s": least["gap_s"]}

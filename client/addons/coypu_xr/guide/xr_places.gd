class_name XrPlaces
extends RefCounted
## The places of a line that the panel in VR goes to (T-313, contract 4): its start, the stops of the run, the structures and the
## junctions, in the order of their chainage. Each is `{name, station_m}`, and a
## stop of the run has `stop` too, which the strip of the panel names.

const NEAR_M := 1.0


## The places of the alignment `alignment_id`, whose stations run from `start_m` to `end_m`. `stops` are the run's, each with `name` and
## `station_m`; `structures` and `junctions` are the project's, and those of other alignments are left out.
static func gather(alignment_id: String, start_m: float, end_m: float, stops: Array, structures: Array, junctions: Array) -> Array[Dictionary]:
	var out: Array[Dictionary] = [{"name": TranslationServer.translate("Start"), "station_m": start_m}]
	for stop: Dictionary in stops:
		var called := String(stop.get("name", ""))
		out.append({"name": called if not called.is_empty() else TranslationServer.translate("Stop"),
			"station_m": float(stop.get("station_m", start_m)), "stop": true})
	for structure: Dictionary in structures:
		if String(structure.get("alignment_id", "")) == alignment_id:
			out.append({"name": String(structure.get("name", structure.get("kind", ""))),
				"station_m": (float(structure.get("s_from", 0.0)) + float(structure.get("s_to", 0.0))) * 0.5})
	for junction: Dictionary in junctions:
		var placement: Dictionary = junction.get("placement", {})
		if String(placement.get("main", "")) == alignment_id:
			out.append({"name": String(junction.get("family_name", "")), "station_m": float(placement.get("station", start_m))})
	var kept: Array[Dictionary] = []
	for place in out:
		var station_m := float(place["station_m"])
		if station_m >= start_m - NEAR_M and station_m <= end_m + NEAR_M:
			kept.append(place)
	kept.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return float(a["station_m"]) < float(b["station_m"]) \
				or float(a["station_m"]) == float(b["station_m"]) and String(a["name"]) < String(b["name"]))
	return kept

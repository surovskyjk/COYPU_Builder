class_name PermittedSpeeds
extends Node
## The permitted speed of a track (T-328, T-327): the speeds computed for the track (`speeds.get`), those of one cant design tier, and nowhere above the
## design's own line speed (`design.get`). The driver's desk and the figures of the map read it here, so both name one value by one rule:
##
## - for a train, the speeds of its run's tier, while the run is not out of date ([method run_tier]). They are the track's as it is now, and no claim that
##   the run was computed with them; only of a run that Builder computed for the design as it stands may one say that it goes too fast ([method judges]);
## - for a place, those of [constant PLACE_TIER], whatever run plays.
##
## A track without computed speeds has none: the line speed alone is what its designer asks for, and a sharp curve permits less. A track is read in the
## background when it is first wanted, and again after a compute. The backend calls computed speeds stale after any change of the document; here
## the ones read stay until the track itself changes, and stale ones are not taken.
##
## A track that is no design has no line speed (`E_NOT_FOUND`). Any other failure means that it is not known: then there is no permitted speed, since
## it might be too high, and the backend is asked again after a pause that grows.

const SPEEDS_METHOD := "speeds.get"
const DESIGN_METHOD := "design.get"
## The tier of a place, the lowest one.
const PLACE_TIER := "I100"
## The pause after the first failure, doubled after each further one, in seconds.
const AGAIN_S := 2.0
const LONGEST_PAUSE_S := 30.0
const _NOT_FOUND := "E_NOT_FOUND"

var _request := Callable()
var _tracks := {}  # alignment id -> {tier -> {tier, converged, station, speed_ms}}
var _reading := {}  # alignment id -> the number of its last read
var _due := {}  # the tracks to read again
var _reads := 0


func _init() -> void:
	name = "PermittedSpeeds"
	_request = Callable(Backend, "request")


func _ready() -> void:
	Backend.document_changed.connect(_on_document_changed)
	EventBus.runs_changed.connect(_on_runs_changed)
	EventBus.project_changed.connect(forget)


## The Callable `(method, params) -> IpcEnvelope` the reads go through.
func set_request_override(override: Callable) -> void:
	_request = override


func forget() -> void:
	_tracks = {}
	_reading = {}
	_due = {}


func _on_runs_changed() -> void:
	for known: Dictionary in [_tracks, _reading]:
		for id: String in known:
			_due[id] = true


func _on_document_changed(change: Dictionary) -> void:
	if bool(change.get("full", false)):
		forget()
		return
	for key: String in ["added", "changed", "removed"]:
		for id: Variant in change.get(key, []):
			_tracks.erase(String(id))
			_reading.erase(String(id))


## Reads the speeds of `alignment_id` in the background, unless they are read already or being read.
func want(alignment_id: String) -> void:
	if alignment_id.is_empty() or _reading.has(alignment_id) or _tracks.has(alignment_id) and not _due.has(alignment_id):
		return
	_due.erase(alignment_id)
	_read(alignment_id)


## The permitted speeds along `alignment_id` for `tier` as [method CabReadings.read] takes them, or empty when there are none or they are not read yet. It
## asks for nothing.
func profile(alignment_id: String, tier: String) -> Dictionary:
	return (_tracks.get(alignment_id, {}) as Dictionary).get(tier, {})


## The permitted speed in km/h at `station` of `alignment_id` for `tier` (for a place's when it is empty), or NAN when there is none or it is not read
## yet. Where the speed steps, the one that lies ahead in the direction `way` counts.
func kmh(alignment_id: String, tier: String, station: float, way := 1.0) -> float:
	want(alignment_id)
	var found := profile(alignment_id, tier if not tier.is_empty() else PLACE_TIER)
	return CabReadings.speed_at(found["station"], found["speed_ms"], station, way) * CabReadings.KMH if not found.is_empty() else NAN


## The permitted speed in km/h for the train of `run` at `station` of `alignment_id`, or NAN.
func of_run_kmh(run: RunTable, alignment_id: String, station: float) -> float:
	var tier := run_tier(run.run_id(), alignment_id)
	return kmh(alignment_id, tier, station, 1.0 if run.direction() >= 0 else -1.0) if not tier.is_empty() else NAN


## Coroutine. Reads the track until the backend has said what its speeds are.
func _read(alignment_id: String) -> void:
	_reads += 1
	var own := _reads
	_reading[alignment_id] = own
	var pause := AGAIN_S
	while true:
		var speeds: IpcEnvelope = await _request.call(SPEEDS_METHOD, {"alignment_id": alignment_id})
		if not is_instance_valid(self) or _reading.get(alignment_id) != own:
			return
		if speeds != null and speeds.type != "res" and String(speeds.error.get("code", "")) == _NOT_FOUND:
			_tracks[alignment_id] = {}
			break
		if speeds != null and speeds.type == "res":
			if bool(speeds.result.get("stale", false)):
				if not _tracks.has(alignment_id):
					_tracks[alignment_id] = {}
				break
			var design: IpcEnvelope = await _request.call(DESIGN_METHOD, {"design_id": alignment_id})
			if not is_instance_valid(self) or _reading.get(alignment_id) != own:
				return
			var line_ms := line_speed_of(design)
			if not is_nan(line_ms):
				_tracks[alignment_id] = profiles_of(speeds.result, speeds.blobs, line_ms)
				break
		_tracks.erase(alignment_id)
		if not is_inside_tree():
			break
		await get_tree().create_timer(pause).timeout
		if not is_instance_valid(self) or _reading.get(alignment_id) != own:
			return
		pause = minf(pause * 2.0, LONGEST_PAUSE_S)
	_reading.erase(alignment_id)


# --- the rule -----------------------------------------------------------------------------------------------------------


static func _summary_of(run_id: String, alignment_id: String) -> Dictionary:
	for run: Dictionary in Session.runs():
		if String(run.get("run_id", "")) == run_id and str(run.get("alignment_id", "")) == alignment_id and not bool(run.get("stale", false)):
			return run
	return {}


## The cant design tier of the run `run_id` on the alignment `alignment_id`, or empty when it has none, is out of date or is not known.
static func run_tier(run_id: String, alignment_id: String) -> String:
	var tier: Variant = _summary_of(run_id, alignment_id).get("tier")
	return tier if tier is String else ""


## Whether the run may be told that it goes too fast: Builder computed it for the design as it stands. An imported run was made elsewhere, with speeds
## that nobody here knows.
static func judges(run_id: String, alignment_id: String) -> bool:
	return String(_summary_of(run_id, alignment_id).get("origin", "")) == "computed"


## The speeds of every tier in a `speeds.get` reply, nowhere above `line_ms`.
static func profiles_of(result: Dictionary, blobs: Dictionary, line_ms: float) -> Dictionary:
	var stations: PackedFloat32Array = blobs.get("station", PackedFloat32Array())
	var speeds: PackedFloat32Array = blobs.get("speed", PackedFloat32Array())
	var out := {}
	for row: Variant in result.get("tiers", []):
		if not row is Dictionary:
			continue
		var offset := int(row.get("offset", 0))
		var count := int(row.get("count", 0))
		if offset < 0 or count < 2 or offset + count > mini(stations.size(), speeds.size()):
			continue
		var tier := String(row.get("tier", ""))
		out[tier] = capped({"tier": tier, "converged": bool(row.get("converged", true)), "station": PackedFloat64Array(Array(stations.slice(offset, offset + count))),
			"speed_ms": PackedFloat64Array(Array(speeds.slice(offset, offset + count)))}, line_ms)
	return out


## The line speed in a `design.get` reply in metres a second: INF for a design without one and for a track that is no design, NAN when the reply does
## not say.
static func line_speed_of(reply: IpcEnvelope) -> float:
	if reply == null or reply.type != "res":
		return INF if reply != null and String(reply.error.get("code", "")) == "E_NOT_FOUND" else NAN
	var line: Variant = reply.result.get("line_speed_kmh")
	return float(line) / CabReadings.KMH if line is float or line is int else INF


## `permitted` nowhere above `line_ms`, with a station more wherever its speed passes that.
static func capped(permitted: Dictionary, line_ms: float) -> Dictionary:
	if not is_finite(line_ms):
		return permitted
	var stations: PackedFloat64Array = permitted["station"]
	var speeds: PackedFloat64Array = permitted["speed_ms"]
	var out := permitted.duplicate()
	var to_stations := PackedFloat64Array()
	var to_speeds := PackedFloat64Array()
	for i in stations.size():
		if i > 0 and (speeds[i - 1] > line_ms) != (speeds[i] > line_ms) and stations[i] > stations[i - 1]:
			to_stations.append(lerpf(stations[i - 1], stations[i], (line_ms - speeds[i - 1]) / (speeds[i] - speeds[i - 1])))
			to_speeds.append(line_ms)
		to_stations.append(stations[i])
		to_speeds.append(minf(speeds[i], line_ms))
	out["station"] = to_stations
	out["speed_ms"] = to_speeds
	return out

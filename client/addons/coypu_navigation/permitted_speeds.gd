class_name PermittedSpeeds
extends Node
## The speed a project permits at a place of a track (T-328): the speeds computed for the track (`speeds.get`), those of the run's cant
## design tier, and never above the design's own line speed (`design.get`). A track without either has none.
##
## A track is read in the background when it is first asked for, and again after a compute. The backend calls computed speeds stale after
## any change of the document; here the ones read stay until the track itself changes, and stale ones are not taken.

## The tier of a place without a computed run, the lowest one.
const DEFAULT_TIER := "I100"

var _request := Callable()
var _tracks := {}  # alignment id -> {tiers: {tier -> {station, speed_ms}}, line_kmh}
var _reading := {}  # alignment id -> the number of its last read
var _due := {}  # the tracks to read again
var _reads := 0


func _init() -> void:
	name = "PermittedSpeeds"
	_request = Callable(Backend, "request")


func _ready() -> void:
	Backend.document_changed.connect(_on_document_changed)
	EventBus.runs_changed.connect(func() -> void:
		for id: String in _tracks:
			_due[id] = true)
	EventBus.project_changed.connect(forget)


## Test seam: the Callable `(method, params) -> IpcEnvelope` the reads go through.
func set_request_override(override: Callable) -> void:
	_request = override


func forget() -> void:
	_tracks = {}
	_reading = {}
	_due = {}


func _on_document_changed(change: Dictionary) -> void:
	if bool(change.get("full", false)):
		forget()
		return
	for key: String in ["added", "changed", "removed"]:
		for id: Variant in change.get(key, []):
			_tracks.erase(String(id))
			_reading.erase(String(id))


## The permitted speed in km/h at `station` of `alignment_id` for `tier`, or NAN when there is none or it is not read yet.
func kmh(alignment_id: String, tier: String, station: float) -> float:
	if not _reading.has(alignment_id) and (not _tracks.has(alignment_id) or _due.erase(alignment_id)):
		_read(alignment_id)
	if not _tracks.has(alignment_id):
		return NAN
	var track: Dictionary = _tracks[alignment_id]
	var tiers: Dictionary = track["tiers"]
	var line: float = track["line_kmh"]
	var found: Dictionary = tiers.get(tier if tiers.has(tier) else DEFAULT_TIER, {})
	var speed := speed_at(found["station"], found["speed_ms"], station) * 3.6 if not found.is_empty() else NAN
	if is_nan(speed) or is_nan(line):
		return line if is_nan(speed) else speed
	return minf(speed, line)


## The value of the column `speeds` at `station`, linear between the two stations around it; NAN outside them.
static func speed_at(stations: PackedFloat64Array, speeds: PackedFloat64Array, station: float) -> float:
	var n := mini(stations.size(), speeds.size())
	if n == 0 or is_nan(station) or station < stations[0] or station > stations[n - 1]:
		return NAN
	var after := stations.bsearch(station)
	if after == 0:
		return speeds[0]
	var span := stations[after] - stations[after - 1]
	return lerpf(speeds[after - 1], speeds[after], (station - stations[after - 1]) / span) if span > 0.0 else speeds[after - 1]


func _read(alignment_id: String) -> void:
	_reads += 1
	var own := _reads
	_reading[alignment_id] = own
	var speeds: IpcEnvelope = await _request.call("speeds.get", {"alignment_id": alignment_id})
	if not is_instance_valid(self) or _reading.get(alignment_id) != own:
		return
	var design: IpcEnvelope = await _request.call("design.get", {"design_id": alignment_id})
	if not is_instance_valid(self) or _reading.get(alignment_id) != own:
		return
	_reading.erase(alignment_id)
	var track: Dictionary = _tracks.get(alignment_id, {"tiers": {}, "line_kmh": NAN})
	if speeds != null and speeds.type == "res" and not bool(speeds.result.get("stale", false)):
		track["tiers"] = {}
		for entry: Dictionary in SpeedBand.tier_arrays(speeds.result, speeds.blobs):
			track["tiers"][entry["tier"]] = entry
	var line: Variant = design.result.get("line_speed_kmh") if design != null and design.type == "res" else null
	track["line_kmh"] = float(line) if line is float or line is int else NAN
	_tracks[alignment_id] = track

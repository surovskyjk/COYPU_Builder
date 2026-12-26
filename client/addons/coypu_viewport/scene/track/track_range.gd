class_name TrackRange
extends RefCounted
## One stretch of a track with the same sleepers, fastening and rails (T-279): an entry of `alignment.track_mesh`'s `ranges`, which
## the backend reads from the design's sections. The names and the sizes are the backend's; the client only draws them.

const CONCRETE_MONO := "concrete_mono"
const CONCRETE_TWIN := "concrete_twin"
const TIMBER := "timber"
const STEEL_TROUGH := "steel_trough"
const STEEL_Y := "steel_y"
const SLAB_BLOCK := "slab_block"
const ELASTIC_CLIP := "elastic_clip"
const TENSION_CLAMP := "tension_clamp"
const RIGID_PLATE := "rigid_plate"
const NONE := "none"
## The part of the rail's height that is the edge of its foot, as the backend draws it (`coypu_io_mesh.profiles`): a clamp rests there.
const FOOT_EDGE_SHARE := 0.07

var station_from := 0.0
var station_to := 0.0
var sleeper_type := NONE
var length_m := 0.0
var width_m := 0.0
var height_m := 0.0
var spacing_m := 0.0
var grid_start := 0.0
var fastening_type := NONE
var fastening_height_m := 0.0
var rail_profile := ""
var rail_height_m := 0.0
var rail_head_width_m := 0.0
var rail_foot_width_m := 0.0
var rail_centre_m := 0.0
var ballast_half_width_m := 0.0
var ballast_run := 0.0
## What the sections' own ballast beds along the whole track are made from (T-320): another text is another drawn bed.
var beds_key := ""


static func from_wire(entry: Dictionary) -> TrackRange:
	var made := TrackRange.new()
	made.station_from = float(entry.get("station_from", 0.0))
	made.station_to = float(entry.get("station_to", 0.0))
	made.sleeper_type = String(entry.get("sleeper_type", NONE))
	made.length_m = float(entry.get("sleeper_length_m", 0.0))
	made.width_m = float(entry.get("sleeper_width_m", 0.0))
	made.height_m = float(entry.get("sleeper_height_m", 0.0))
	made.spacing_m = float(entry.get("spacing_m", 0.0))
	made.grid_start = float(entry.get("grid_start", 0.0))
	made.fastening_type = String(entry.get("fastening_type", NONE))
	made.fastening_height_m = float(entry.get("fastening_height_m", 0.0))
	made.rail_profile = String(entry.get("rail_profile", ""))
	made.rail_head_width_m = float(entry.get("rail_head_width_m", 0.0))
	made.rail_height_m = float(entry.get("rail_height_m", 0.0))
	made.rail_foot_width_m = float(entry.get("rail_foot_width_m", 0.0))
	made.rail_centre_m = float(entry.get("rail_centre_m", 0.0))
	made.ballast_half_width_m = float(entry.get("ballast_half_width_m", 0.0))
	made.ballast_run = float(entry.get("ballast_run", 0.0))
	made.beds_key = String(entry.get("beds_key", ""))
	return made


## Every entry of a reply's `ranges`, in station order.
static func list_from(entries: Array) -> Array[TrackRange]:
	var out: Array[TrackRange] = []
	for entry: Variant in entries:
		if entry is Dictionary:
			out.append(from_wire(entry))
	return out


func has_sleepers() -> bool:
	return sleeper_type != NONE and spacing_m > 0.0


func has_fastenings() -> bool:
	return has_sleepers() and fastening_type != NONE


## The depth of the sleeper's rail seat below the track plane: the rail and the fastening under its foot.
func seat_depth_m() -> float:
	return rail_height_m + fastening_height_m


## What the drawn sleeper and its fastenings depend on: two ranges with one key share their meshes.
func key() -> String:
	return "%s|%s|%.4f|%.4f|%.4f|%.4f|%.4f|%.4f|%.4f|%.4f" % [sleeper_type, fastening_type, length_m, width_m, height_m, spacing_m,
			fastening_height_m, rail_height_m, rail_foot_width_m, rail_centre_m]


## What the rails' and the ballast's meshes depend on.
func rail_key() -> String:
	return "%s|%.4f|%.4f|%.4f|%.4f|%.4f|%s" % [rail_profile, rail_height_m, rail_head_width_m, rail_foot_width_m, ballast_half_width_m,
			ballast_run, beds_key]


## The rail seats of one sleeper, each `(x across the track, z along it)`. The Y sleeper has one on its stem and one on each arm, and
## the arms are a third of the spacing off its middle, so with every other sleeper turned round each rail rests at even steps.
func seats() -> Array[Vector2]:
	if sleeper_type == STEEL_Y:
		return [Vector2(-rail_centre_m, 0.0), Vector2(rail_centre_m, -spacing_m / 3.0), Vector2(rail_centre_m, spacing_m / 3.0)]
	return [Vector2(-rail_centre_m, 0.0), Vector2(rail_centre_m, 0.0)]


## The index range `[k0, k1)` of the sleepers `grid_start + k * spacing_m` this range has in `[lo, hi)`. `last` says the range is the
## track's last, which also takes the station at its end (the rule of `coypu_design.track.sleepers.run_stations`).
func indices_in(lo: float, hi: float, last: bool) -> Vector2i:
	if not has_sleepers():
		return Vector2i.ZERO
	var from := maxf(lo, station_from)
	var to := minf(hi, station_to)
	var takes_end := last and hi >= station_to - 1e-9
	var k0 := maxi(int(floor((from - grid_start) / spacing_m)) - 1, 0)
	while grid_start + float(k0) * spacing_m < from:
		k0 += 1
	var k1 := k0
	while true:
		var station := grid_start + float(k1) * spacing_m
		if not (station < to or (takes_end and station <= station_to + 1e-9)):
			break
		k1 += 1
	return Vector2i(k0, k1)


func station_of(k: int) -> float:
	return grid_start + float(k) * spacing_m

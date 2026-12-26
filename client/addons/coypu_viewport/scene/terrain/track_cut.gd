class_name TrackCut
extends Node
## The ground cut away under a track, for the view only (T-318, F410). Where the bare ground stands above the rails and no corridor is
## built, the terrain would cover the track, so [TerrainField] draws its tiles with a slot along it: a floor below the sleepers and
## steep sides. The heights the backend owns are untouched, and so are the profile, the quantities and every export.
##
## The ground comes from `alignment.ground_profile`, the profile panel's own answer, read again when the terrain or an alignment changes.
## Ground deeper than [constant MAX_DEPTH_M] over the rails is left standing: a tunnel is likelier there than a cutting. The user is told
## once for each finding, in the status bar.

## A new cut is ready: the places of the last one and of this one have to be drawn again.
signal changed(before: PackedVector3Array, after: PackedVector3Array)

## Ground higher than this over the sleepers' tops hides them; the level is measured from the rails' top.
const HIDES_ABOVE_M := -0.2
const MAX_DEPTH_M := 12.0
## The slot's floor under the rails' top, and half its width: the ballast's foot stands free.
const FLOOR_M := 0.62
const HALF_WIDTH_M := 2.4
## The sides rise this much a metre, so the trees and houses beside the track keep their ground.
const SIDE_SLOPE := 4.0
const PROFILE_SPACING_M := 10.0
const POINT_SPACING_M := 2.0
## Tiles whose samples stand wider apart are seen from so far that the track is a line; they stay whole.
const MAX_STEP_M := 8.0

var _places := PackedVector3Array()
var _spans: Array[Dictionary] = []
var _generation := 0
var _told := ""
var _corridor: CorridorSurfaces
var _field: TerrainField


func _ready() -> void:
	EventBus.terrain_listed.connect(func(_terrain: int, _imagery: int) -> void: refresh())
	EventBus.alignments_changed.connect(refresh)


## Cuts the ground `field` draws; without a tile in it there is nothing to ask for.
func follow_terrain(field: TerrainField) -> void:
	_field = field
	changed.connect(field.set_cut)


## Leaves the ground under the design of the built corridor to it, from its next build on.
func follow_corridor(surfaces: CorridorSurfaces) -> void:
	_corridor = surfaces
	surfaces.surfaces_shown.connect(func(_design: String, _fetched: int) -> void: refresh())


## The places the ground is cut at: points on the rails' level, base-relative, [constant POINT_SPACING_M] apart.
func places() -> PackedVector3Array:
	return _places


## The spans found: `alignment_id`, `name`, `from` and `to` (stations) and `above`, the ground's greatest height over the rails.
func spans() -> Array[Dictionary]:
	return _spans


## Coroutine. Reads the ground under every track again; a later call takes the place of one still running.
func refresh() -> void:
	_generation += 1
	var generation := _generation
	await get_tree().process_frame  # a listing and an alignment change of one import make one reading
	if generation != _generation:
		return
	var found: Array[Dictionary] = []
	var places_now := PackedVector3Array()
	var with_corridor := _corridor.design_id() if _corridor != null else ""
	for alignment: Dictionary in Session.alignments() if _has_ground() else []:
		var id := String(alignment.get("alignment_id", ""))
		if id.is_empty() or id == with_corridor:
			continue
		var profile := await Session.fetch_ground_profile(id, PROFILE_SPACING_M, true)
		if generation != _generation:
			return
		var own := spans_of(profile.get("station", PackedFloat64Array()), profile.get("rail_h", PackedFloat64Array()), profile.get("ground_h", PackedFloat64Array()))
		if own.is_empty():
			continue
		var table := await Session.fetch_alignment_table(id)
		if generation != _generation:
			return
		if table == null:
			continue
		for span in own:
			span["alignment_id"] = id
			span["name"] = String(alignment.get("name", id))
			found.append(span)
			var count := maxi(1, ceili((float(span["to"]) - float(span["from"])) / POINT_SPACING_M))
			for k in count + 1:
				places_now.append(table.position_at(lerpf(span["from"], span["to"], float(k) / float(count))))
	_spans = found
	var before := _places
	if places_now != before:
		_places = places_now
		changed.emit(before, places_now)
	_tell()


## The stretches of a ground profile where the ground hides the track: `from`, `to` and `above`, half a sample wider at each end.
static func spans_of(stations: PackedFloat64Array, rail: PackedFloat64Array, ground: PackedFloat64Array) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var open: Dictionary = {}
	for index in mini(stations.size(), mini(rail.size(), ground.size())):
		var above := ground[index] - rail[index]
		if is_nan(above) or above <= HIDES_ABOVE_M or above > MAX_DEPTH_M:
			open = {}
			continue
		if open.is_empty():
			open = {"from": maxf(stations[0], stations[index] - 0.5 * PROFILE_SPACING_M), "above": above}
			out.append(open)
		open["to"] = minf(stations[stations.size() - 1], stations[index] + 0.5 * PROFILE_SPACING_M)
		open["above"] = maxf(open["above"], above)
	return out


## The places that reach the tile whose south-west corner is `anchor` and whose edge is `edge_m` long, relative to `anchor`.
static func near(all: PackedVector3Array, anchor: PackedFloat64Array, edge_m: float) -> PackedVector3Array:
	var out := PackedVector3Array()
	var step := edge_m / HeightfieldMesh.CELLS
	if step > MAX_STEP_M:
		return out
	var reach := _reach_m(step)
	for place in all:
		var x := place.x - anchor[0]
		var south := anchor[2] - place.z
		if x > -reach and south > -reach and x < edge_m + reach and south < edge_m + reach:
			out.append(Vector3(x, place.y - anchor[1], -south))
	return out


## `heights` ([HeightfieldMesh]) lowered into the slot along `slot`, places relative to the tile; the array itself when none is lowered.
static func lowered(heights: PackedFloat32Array, edge_m: float, slot: PackedVector3Array) -> PackedFloat32Array:
	if slot.is_empty() or heights.size() != HeightfieldMesh.SAMPLES:
		return heights
	var out := heights.duplicate()
	var step := edge_m / HeightfieldMesh.CELLS
	var half := _half_m(step)
	var reach := _reach_m(step)
	for place in slot:
		var column := place.x / step
		var row := -place.z / step
		var cells := reach / step
		for r in range(maxi(0, ceili(row - cells)), mini(HeightfieldMesh.CELLS, floori(row + cells)) + 1):
			for c in range(maxi(0, ceili(column - cells)), mini(HeightfieldMesh.CELLS, floori(column + cells)) + 1):
				var away := step * Vector2(c - column, r - row).length()
				if away > reach:
					continue
				var index := r * HeightfieldMesh.SIDE + c
				var level := place.y - FLOOR_M + SIDE_SLOPE * maxf(0.0, away - half)
				if out[index] > level:  # false for a sample without data, which stays one
					out[index] = level
	return out


## Half the floor's width for samples `step` metres apart: no triangle with a corner outside the floor reaches the ballast.
static func _half_m(step: float) -> float:
	return HALF_WIDTH_M + 1.25 * step


static func _reach_m(step: float) -> float:
	return _half_m(step) + (MAX_DEPTH_M + FLOOR_M) / SIDE_SLOPE


func _has_ground() -> bool:
	return _field == null or not TerrainField._is_empty(_field.lists())


func _tell() -> void:
	if _spans.is_empty():
		_told = ""
		return
	var first := _spans[0]
	var text := tr("The ground lies above the track %s from %s to %s, up to %s over the rails. No corridor is built there, so the view alone cuts the ground away.") % [
		first["name"], Fmt.station(first["from"], 0), Fmt.station(first["to"], 0), Fmt.length_m(maxf(0.0, first["above"]), 1),
	]
	if _spans.size() > 1:
		text += " " + tr("Places like it: %s.") % Fmt.count(_spans.size())
	if text != _told:
		_told = text
		EventBus.status_message.emit(text)

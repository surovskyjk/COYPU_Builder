class_name TrackCorridor
extends Node3D
## Owns every chunk of one alignment's track mesh (T-120's `alignment.track_mesh`) plus the sleeper fields
## placed from its [AlignmentTable] (ADR 0007). Each chunk's three surface meshes ([TrackChunk]) and its
## [SleeperField]s share a wrapper [Node3D] so LOD can hide or show a whole chunk in one write; the
## wrapper itself stays at the scene origin -- the tile origin lives on each child's own `position`
## (ADR 0004), never on the wrapper, or the translation would be applied twice.
##
## **F17**: the full Kralupy corridor's `alignment.track_mesh` response (`chunk_index: null`, all chunks
## at once) measures 24.62 MB against `IpcWebSocketClient.INBOUND_BUFFER_SIZE` (16 MiB) -- one frame the
## client cannot receive. [method build] therefore never sends `chunk_index: null`; it requests
## `chunk_index` one at a time (~337 KB each for a 250 m chunk), instantiating as each page arrives.
##
## **F18**: how many pages there are is the backend's to say, not the client's. [method build] first asks
## `alignment.track_mesh` with `metadata_only: true` ([method Session.fetch_track_mesh_chunks]) for every
## chunk's info (a few tens of KB), then pages over the distinct `chunk_index` values it was handed. This
## file holds no expression of how the backend chunks an alignment (a fixed length today, perhaps a vertex
## budget or key-station-aligned cuts tomorrow): a client that guessed the count would silently render a
## truncated corridor, which looks like the data ending early rather than like a bug.
##
## **T-196**: [method build] keeps up to [constant PIPELINE_DEPTH] chunk requests in flight, the chunks nearest the camera first, and a
## newer build or [method clear] drops the requests it has not sent yet. A span patch that moves the stations after it keeps the
## chunks there as they are drawn and re-keys them by the change in length ([method rekey]): each chunk keeps the table its stations
## were read from and the shift since, so [method station_at] reads the new stations of a re-keyed chunk exactly. They stay until the
## chunks fetched for them cover them ([method drop_covered_stale]).
##
## **T-265**: a corridor draws a track mesh only for an alignment of a rail mode ([method has_track_mesh]). For a trolleybus or road
## alignment it keeps the table and the alignment, so the cameras bind to it, and draws nothing: [RoadStrips] draws the street.
##
## **T-279**: a reply lists the track's [TrackRange]s, its sleeper types, fastenings and rails from the design's sections. A chunk has one
## [SleeperField] for each range it reaches, and the corridor one [FasteningField] for the sleepers near the camera. When a change of
## the project gives other ranges, the corridor is built again.

## Emitted when one of a build's request lines ends (T-196); [method build] waits on it.
signal _pipeline_step

const LAYER_ID := "track"

## The chunk length *requested from* the backend -- never the basis for a chunk count (F18).
const CHUNK_LENGTH_M := 250.0
const FRAME_SPACING_M := 1.0
const SLEEPER_SPACING_M := SleeperField.DEFAULT_SPACING_M

## Beyond this distance the sleeper field -- the expensive per-instance geometry -- hides; rails and
## ballast stay visible. Beyond [constant CHUNK_LOD_FAR_M] the whole chunk hides. Both are plain distance
## checks against the chunk's own tile origin, not decimation: T-120 emits a single detail level, and
## Phase 1 does not need a mesh-simplification pipeline on top of it.
const SLEEPER_LOD_NEAR_M := 400.0
const CHUNK_LOD_FAR_M := 3000.0
var _lod_scale := 1.0
var _last_camera_render := Vector3.ZERO
## How many chunk requests a build keeps in flight (T-196).
const PIPELINE_DEPTH := 4
## The most time the track builds spend building chunks in one frame before they wait for the next (T-196, as T-185's tail refresh): a
## reply from [Session]'s cache arrives at once, and a whole corridor built in one frame would stall it. The budget is one for every
## corridor and every refresh ([method frame_budget_left]), so two tracks loading or refreshing together share it.
const BUILD_FRAME_BUDGET_USEC := 4000
## How near two stations must be to count as the same, in the station arithmetic of a re-keyed corridor (T-196).
const STATION_EPS_M := 1e-6

var _alignment_id := ""
var _wrappers: Array[Node3D] = []
var _sleeper_fields: Array = []  # per chunk, its sleeper fields (T-279: one for each range it reaches)
var _ranges: Array[TrackRange] = []
var _excluded: Array = []
var _fastenings: FasteningField
var _tile_origins := PackedVector3Array()
var _chunk_indices := PackedInt32Array()
var _vertex_counts := PackedInt32Array()
var _total_vertex_count := 0
var _table: AlignmentTable
var _diagnostics_on := false
# Per chunk shown, beside the arrays above (T-196): the table its stations were read from, its station range in that table, the shift
# of its stations since, and whether it is a re-keyed chunk waiting to be replaced.
var _pick_tables: Array[AlignmentTable] = []
var _pick_ranges := PackedFloat64Array()  # (from, to) per chunk
var _shifts := PackedFloat64Array()
var _stale := PackedByteArray()
var _build_generation := 0
var _building := 0  # the builds running, superseded ones included until they return (T-235)
var _list_source := Callable()
var _page_source := Callable()
var _ranges_source := Callable()
var _focus_source := Callable()
var _mode_source := Callable()
# The frame the shared build budget was last charged in, what was charged in it, and the last charge.
static var _budget_frame := -1
static var _budget_used_usec := 0
static var _last_charge_usec := 0
# The ids of the alignments seen so far: a change names a removed one after the project has forgotten it.
static var _known_alignments := {}


func _ready() -> void:
	EventBus.layers_changed.connect(_on_layers_changed)
	_on_layers_changed()


func alignment_id() -> String:
	return _alignment_id


## Whether a design of `mode` is drawn as a track mesh (T-207 B): the rail modes are. A road or a trolleybus street has no track mesh: it is
## drawn as its carriageway by [RoadStrips] (T-265). `mode` is the backend's Mode value (coypu_kernel/modes.py).
static func has_track_mesh(mode: String) -> bool:
	return mode == "heavy_rail" or mode == "light_rail_tram"


## The mode of the alignment `id` as [method Session.alignments] lists it (T-265), or the mode the source set by
## [method set_mode_source] gives; an alignment not listed is taken as a rail one, as a junction's leg is.
func mode_of(id: String) -> String:
	if _mode_source.is_valid():
		return String(_mode_source.call(id))
	for alignment: Dictionary in Session.alignments():
		if String(alignment.get("alignment_id", "")) == id:
			return String(alignment.get("mode", "heavy_rail"))
	return "heavy_rail"


## Test seam (T-265): a Callable `(alignment_id) -> String`, the mode of an alignment. Empty reads [method Session.alignments].
func set_mode_source(source: Callable) -> void:
	_mode_source = source


## Whether the corridor draws a track mesh for its alignment: false for a street (T-265).
func draws_track() -> bool:
	return has_track_mesh(mode_of(_alignment_id))


## The frame table the corridor was built from, or null before the build (T-144 C).
func table() -> AlignmentTable:
	return _table


## The range of one diagnostics quantity over the drawn alignment (T-144 C); (0, 0) before the build.
func diagnostics_range(quantity: StringName) -> Vector2:
	return TrackDiagnostics.range_of(_table, quantity) if _table != null else Vector2.ZERO


## Shows the view's diagnostics on the rails and the ballast, and hides the sleepers, when the view is Diagnostics (T-144 C). Any other
## mode gives every surface its own look back. `limits` is the drawn alignment's limits (see [method UserSettings.diagnostics_limits]).
func apply_diagnostics(view: ViewState, limits: Dictionary) -> void:
	_diagnostics_on = view.mode() == ViewState.DIAGNOSTICS and _table != null
	var material: ShaderMaterial = null
	if _diagnostics_on:
		material = TrackDiagnostics.material_for(_table)
		var extent := TrackDiagnostics.extent_of(TrackDiagnostics.range_of(_table, view.quantity()))
		TrackDiagnostics.apply(material, view.quantity(), view.scale(), extent, TrackDiagnostics.limit_for(view.quantity(), limits))
	for wrapper in _wrappers:
		for child in wrapper.get_children():
			if child is TrackChunk:
				(child as TrackChunk).set_diagnostics(material)
	if _diagnostics_on:
		for fields: Array in _sleeper_fields:
			for field: SleeperField in fields:
				field.visible = false
		_fastening_field().visible = false


func chunk_count() -> int:
	return _wrappers.size()


## The `chunk_index` of every chunk shown, ascending.
func chunk_indices() -> PackedInt32Array:
	return _chunk_indices


## Test seam (T-196): `list` is a Callable `(alignment_id, chunk_length_m, spacing_m) -> Array` and `page` one
## `(alignment_id, chunk_index, chunk_length_m, spacing_m) -> IpcEnvelope`, both coroutines. Empty Callables restore [Session]'s.
func set_sources(list: Callable, page: Callable) -> void:
	_list_source = list
	_page_source = page


## Test seam (T-279): a coroutine `(alignment_id, chunk_length_m, spacing_m) -> Array` in the place of [method Session.fetch_track_ranges].
func set_ranges_source(source: Callable) -> void:
	_ranges_source = source


## Where a build starts: a Callable `() -> Vector3` giving the point the nearest chunks are asked for first. Empty uses the viewport's
## camera.
func set_focus_source(source: Callable) -> void:
	_focus_source = source


## Whether the `i`-th chunk shown is re-keyed and waits to be replaced ([method rekey]).
func is_stale_at(i: int) -> bool:
	return _stale[i] != 0


## How many re-keyed chunks wait to be replaced.
func stale_count() -> int:
	return _stale.count(1)


## The `i`-th chunk shown: its wrapper node, which keeps its surfaces and its sleepers.
func wrapper_at(i: int) -> Node3D:
	return _wrappers[i]


## The station at `point` (Godot axes, base-point-relative) on the track drawn: the nearest chunk's own table, projected onto its
## nearest row pair, plus the shift of that chunk's stations since it was built (T-196). NAN when nothing is drawn. A re-keyed chunk
## gives its old station plus the change in length, in float64, so a pick there reads the new station exactly.
func station_at(point: Vector3) -> float:
	var best := INF
	var station := NAN
	for i in _wrappers.size():
		var found := project_onto(_pick_tables[i], point, _pick_ranges[2 * i], _pick_ranges[2 * i + 1])
		if found[0] < best:
			best = found[0]
			station = found[1] + _shifts[i]
	return station


## The nearest point of `table` to `point` among its rows with a station in [from, to]: [distance, station], the station interpolated
## in float64 between the two rows it falls between. [INF, NAN] when no row lies in the range.
static func project_onto(table: AlignmentTable, point: Vector3, from: float, to: float) -> PackedFloat64Array:
	var found := PackedFloat64Array([INF, NAN])
	if table == null or table.row_count() == 0:
		return found
	var stations := table.stations()
	var positions := table.positions()
	var first := maxi(table.index_of(from), 0)
	var last := table.index_of(to)
	if last < first:
		return found
	var nearest := first
	var nearest_d2 := INF
	for i in range(first, last + 1):
		var d2 := positions[i].distance_squared_to(point)
		if d2 < nearest_d2:
			nearest_d2 = d2
			nearest = i
	found[0] = sqrt(nearest_d2)
	found[1] = stations[nearest]
	for j in [nearest - 1, nearest + 1]:
		if j < first or j > last:
			continue
		var a := positions[mini(nearest, j)]
		var b := positions[maxi(nearest, j)]
		var along := b - a
		var length2 := along.length_squared()
		if length2 <= 0.0:
			continue
		var t := clampf(along.dot(point - a) / length2, 0.0, 1.0)
		var d := (a + along * t).distance_to(point)
		if d < found[0]:
			var s0: float = stations[mini(nearest, j)]
			var s1: float = stations[maxi(nearest, j)]
			found[0] = d
			found[1] = s0 + t * (s1 - s0)
	return found




## Chunk `i`'s tile origin (Godot axes, relative to the base point), narrowed to a Vector3 for distances and display. It is not the
## position of that chunk's nodes once the render origin is not zero: they are placed from the float64 anchor, at the anchor minus `O`
## (T-233, `Origin.place`), so never place a node with this value (ADR 0004).
func tile_origin_at(i: int) -> Vector3:
	return _tile_origins[i]


## Total vertex count actually instantiated across every surface of every chunk (report-back figure, not
## used by rendering itself).
func total_vertex_count() -> int:
	return _total_vertex_count


## Total sleeper instance count across every chunk's [SleeperField] (report-back figure).
func sleeper_instance_count() -> int:
	var total := 0
	for fields: Array in _sleeper_fields:
		for field: SleeperField in fields:
			total += field.multimesh.instance_count
	return total


## The track's ranges as the last reply listed them (T-279), in station order.
func ranges() -> Array[TrackRange]:
	return _ranges


## The sleepers whose fastenings are drawn now, those near the camera (T-279).
func fastening_count() -> int:
	return _fastenings.instance_count() if _fastenings != null else 0


## The corridor's fastenings (T-279), made when they are first asked for.
func _fastening_field() -> FasteningField:
	if _fastenings == null:
		_fastenings = FasteningField.new()
		_fastenings.name = "Fastenings"
		add_child(_fastenings)
	return _fastenings


## Builds the corridor again when a change of the project gives its track other sleepers or rails (T-279). The scene's main corridor
## and the designs drawn beside it follow their sections so; a junction's legs are built again with the junction.
func follow_sections() -> void:
	if not Backend.document_changed.is_connected(_on_document_changed):
		Backend.document_changed.connect(_on_document_changed)


## The ranges are asked for again, without the meshes, and the corridor is built again only when they differ. A change that moves the
## axis lists its spans: its editor patches those chunks, and their replies bring the ranges.
func _on_document_changed(change: Dictionary) -> void:
	if _table == null or not draws_track() or not (change.get("spans", []) as Array).is_empty():
		return
	if not bool(change.get("full", false)) and not (change.get("changed", []) as Array).has(_alignment_id) \
			and not names_an_alignment(change):
		return
	var id := _alignment_id
	var generation := _build_generation
	var source := _ranges_source if _ranges_source.is_valid() else Callable(Session, "fetch_track_ranges")
	var found := TrackRange.list_from(await source.call(id, CHUNK_LENGTH_M, FRAME_SPACING_M))
	# A build started since then reads the new ranges itself. One still running may hold chunks of the old ones.
	if generation != _build_generation or found.is_empty() or (settled() and same_track(found, _ranges)):
		return
	Session.drop_track_mesh(id)
	await build(id, _table)


## Whether `change` names an alignment of the project and moves none: another design's section may carry this track as its second one
## (T-290), so its types may be others now.
static func names_an_alignment(change: Dictionary) -> bool:
	_note_alignments()
	if not (change.get("spans", []) as Array).is_empty():
		return false
	var named: Array = (change.get("changed", []) as Array) + (change.get("removed", []) as Array)
	return named.any(func(entity: Variant) -> bool: return _known_alignments.has(String(entity)))


static func _note_alignments() -> void:
	for entry in Session.alignments():
		_known_alignments[String(entry.get("alignment_id", ""))] = true


## Whether two lists of ranges draw the same track: the same types and sizes over the same stations.
static func same_track(a: Array[TrackRange], b: Array[TrackRange]) -> bool:
	if a.size() != b.size():
		return false
	for i in a.size():
		if a[i].key() != b[i].key() or a[i].rail_key() != b[i].rail_key() or absf(a[i].station_from - b[i].station_from) > STATION_EPS_M:
			return false
		if i < a.size() - 1 and absf(a[i].station_to - b[i].station_to) > STATION_EPS_M:
			return false
	return true


## Coroutine. Replaces any previously built corridor with `alignment_id`'s track mesh: asks the backend for
## the chunk list (F18), pages each listed chunk by `chunk_index` (see F17 above) and places its
## sleepers from `table`. `chunk_length_m` is only the value passed to the backend; the
## number of chunks built is whatever the backend lists. Up to [constant PIPELINE_DEPTH] requests are in flight at once, the chunks
## nearest the focus ([method set_focus_source]) asked for first, and each chunk is built as its reply arrives (T-196). A newer build
## or [method clear] supersedes this one: it sends nothing more and builds no reply that arrives after.
func build(alignment_id: String, table: AlignmentTable, chunk_length_m: float = CHUNK_LENGTH_M) -> void:
	_building += 1
	_note_alignments()
	await _build(alignment_id, table, chunk_length_m)
	_building -= 1


## True when no build is running (T-235, [ViewSettle]): every chunk a build lists is built as its reply arrives, so a build that has
## ended has built them all.
func settled() -> bool:
	return _building == 0


func settle_name() -> String:
	return "track"


func _build(alignment_id: String, table: AlignmentTable, chunk_length_m: float) -> void:
	_clear()
	_build_generation += 1
	var generation := _build_generation
	_alignment_id = alignment_id
	_table = table
	if not draws_track():
		EventBus.track_mesh_ready.emit(alignment_id)
		return

	var listed: Array = await _list(alignment_id, chunk_length_m)
	if generation != _build_generation:
		return
	var line := {"queue": nearest_first(listed, _focus()), "running": 0}
	for i in mini(PIPELINE_DEPTH, (line["queue"] as Array).size()):
		line["running"] = int(line["running"]) + 1
		_request_line(line, generation, alignment_id, table, chunk_length_m)
	while int(line["running"]) > 0:
		await _pipeline_step
	if generation != _build_generation:
		return

	EventBus.track_mesh_ready.emit(alignment_id)


## The distinct chunk indices of the chunk list `listed`, the chunk whose tile origin is nearest `focus` first (ties by index).
static func nearest_first(listed: Array, focus: Vector3) -> Array[int]:
	var distance := {}
	for info: Dictionary in listed:
		var index := int(info.get("chunk_index", 0))
		var origin: Array = info.get("tile_origin", [0.0, 0.0, 0.0])
		var d := focus.distance_to(Vector3(origin[0], origin[1], origin[2]))
		distance[index] = minf(float(distance.get(index, INF)), d)
	var order: Array[int] = []
	for index: int in distance:
		order.append(index)
	order.sort_custom(func(a: int, b: int) -> bool:
		return distance[a] < distance[b] or (distance[a] == distance[b] and a < b))
	return order


## Coroutine, started without `await` by [method build]: one of its request lines. It takes the next chunk of the build's queue, asks
## for it, builds it when it arrives, and goes on until the queue is empty, a request fails, or a newer build supersedes this one.
func _request_line(line: Dictionary, generation: int, alignment_id: String, table: AlignmentTable, chunk_length_m: float) -> void:
	var queue: Array = line["queue"]
	while not queue.is_empty() and generation == _build_generation:
		var chunk_index: int = queue.pop_front()
		var envelope: IpcEnvelope = await _page(alignment_id, chunk_index, chunk_length_m)
		if generation != _build_generation:
			break
		if envelope == null:
			queue.clear()
			break
		while is_inside_tree() and not frame_budget_left() and generation == _build_generation:
			await get_tree().process_frame
		if generation != _build_generation:
			break
		var started := Time.get_ticks_usec()
		_build_chunk_group(envelope, table)
		StreamingClock.count(&"track_chunk")
		charge_frame_budget(Time.get_ticks_usec() - started)
	line["running"] = int(line["running"]) - 1
	_pipeline_step.emit()


## Whether this frame's track builds, of every corridor and refresh, have time left of [constant BUILD_FRAME_BUDGET_USEC] for one more
## chunk (T-196): the first chunk of a frame always, a further one when a chunk as long as the last one charged still fits.
static func frame_budget_left() -> bool:
	_roll_frame_budget()
	return _budget_used_usec == 0 or _budget_used_usec + _last_charge_usec <= BUILD_FRAME_BUDGET_USEC


## Charges `usec` spent building track chunks to this frame's budget.
static func charge_frame_budget(usec: int) -> void:
	_roll_frame_budget()
	_budget_used_usec += usec
	_last_charge_usec = usec
	StreamingClock.charge(usec)


static func _roll_frame_budget() -> void:
	var frame := Engine.get_process_frames()
	if frame != _budget_frame:
		_budget_frame = frame
		_budget_used_usec = 0


func _list(alignment_id: String, chunk_length_m: float) -> Array:
	if _list_source.is_valid():
		return await _list_source.call(alignment_id, chunk_length_m, FRAME_SPACING_M)
	return await Session.fetch_track_mesh_chunks(alignment_id, chunk_length_m, FRAME_SPACING_M)


func _page(alignment_id: String, chunk_index: int, chunk_length_m: float) -> IpcEnvelope:
	if _page_source.is_valid():
		return await _page_source.call(alignment_id, chunk_index, chunk_length_m, FRAME_SPACING_M)
	return await Session.fetch_track_mesh(alignment_id, chunk_index, chunk_length_m, FRAME_SPACING_M)


func _focus() -> Vector3:
	if _focus_source.is_valid():
		return _focus_source.call()
	var viewport := get_viewport() if is_inside_tree() else null
	var camera := viewport.get_camera_3d() if viewport != null else null
	return camera.global_position if camera != null else Vector3.ZERO


## Removes the built corridor and forgets its alignment (T-166 B2: an undo took the alignment away). A build still running sends
## nothing more.
func clear() -> void:
	_build_generation += 1
	_clear()
	_alignment_id = ""
	_table = null


## Replaces the chunks that `envelopes` carry (T-174, the span patch of an edit): each `alignment.track_mesh` reply carries one
## chunk or, by `chunk_indices`, several (T-185). A chunk shown now is removed and built again from its entries against `table`,
## the frame table the edit patched. The other chunks stay, except that with a `chunk_count` (the backend's count after the edit)
## every chunk at or beyond it is removed, as a shorter alignment has fewer chunks.
func rebuild_chunks(table: AlignmentTable, envelopes: Array, chunk_count: int = -1) -> void:
	_table = table
	if not draws_track():
		return
	if chunk_count >= 0:
		for i in range(_chunk_indices.size() - 1, -1, -1):
			if _chunk_indices[i] >= chunk_count:
				_remove_chunk_at(i)
	for envelope: IpcEnvelope in envelopes:
		var by_chunk := {}
		var order: Array[int] = []
		for info: Dictionary in envelope.result.get("chunks", []):
			var chunk_index := int(info.get("chunk_index", 0))
			if not by_chunk.has(chunk_index):
				by_chunk[chunk_index] = []
				order.append(chunk_index)
			(by_chunk[chunk_index] as Array).append(info)
		for chunk_index in order:
			_remove_chunk(chunk_index)
			_build_chunk_group(envelope, table, by_chunk[chunk_index])


## Replaces chunk `chunk_index` from its entries in `envelope` alone, against `table` (T-185 round 3): a tail refresh rebuilds the
## chunks of a reply one by one, so that no frame builds more than a few. Nothing changes when `envelope` does not carry the chunk.
func rebuild_chunk(table: AlignmentTable, envelope: IpcEnvelope, chunk_index: int) -> void:
	var infos: Array = []
	for info: Dictionary in envelope.result.get("chunks", []):
		if int(info.get("chunk_index", -1)) == chunk_index:
			infos.append(info)
	if infos.is_empty():
		return
	_table = table
	if not draws_track():
		return
	_remove_chunk(chunk_index)
	_build_chunk_group(envelope, table, infos)


## The station range the `i`-th chunk shown covers now, its shift included (T-196): (start, end) in float64.
func station_range_at(i: int) -> PackedFloat64Array:
	return PackedFloat64Array([_pick_ranges[2 * i] + _shifts[i], _pick_ranges[2 * i + 1] + _shifts[i]])


## What [method rekey] would do for a span from `span_start` to `span_end_before` (its old end), without doing it: [the lowest station a
## removed chunk covers, the lowest station a kept chunk starts at], each INF when there is none.
func rekey_plan(span_start: float, span_end_before: float) -> PackedFloat64Array:
	var plan := PackedFloat64Array([INF, INF])
	for i in _wrappers.size():
		var start := _pick_ranges[2 * i] + _shifts[i]
		var end := _pick_ranges[2 * i + 1] + _shifts[i]
		if start >= span_end_before - STATION_EPS_M:
			plan[1] = minf(plan[1], start)
		elif end >= span_start - STATION_EPS_M:
			plan[0] = minf(plan[0], start)
	return plan


## The station ranges of the re-keyed chunks that wait to be replaced, each (start, end) as they are now.
func stale_ranges() -> Array[PackedFloat64Array]:
	var found: Array[PackedFloat64Array] = []
	for i in _wrappers.size():
		if _stale[i] != 0:
			found.append(station_range_at(i))
	return found


## A span patch that moved the stations after it, before its chunks are rebuilt (T-196): the chunks that start at or after the span's
## old end `span_end_before` keep their meshes and are re-keyed by `delta` (their stations move; their geometry did not), and wait to be
## replaced; every other chunk that reaches the span's start `span_start` goes, as the span changed it. Returns the lowest station the
## removed chunks covered (INF when none was removed), from which the replacements are needed.
func rekey(span_start: float, span_end_before: float, delta: float) -> float:
	var removed_from := INF
	for i in range(_wrappers.size() - 1, -1, -1):
		var start := _pick_ranges[2 * i] + _shifts[i]
		var end := _pick_ranges[2 * i + 1] + _shifts[i]
		if start >= span_end_before - STATION_EPS_M:
			_shifts[i] += delta
			_stale[i] = 1
			for child in _wrappers[i].get_children():
				if child is TrackChunk:
					(child as TrackChunk).shift_stations(delta)
		elif end >= span_start - STATION_EPS_M:
			removed_from = minf(removed_from, start)
			_remove_chunk_at(i)
	return removed_from


## Removes the re-keyed chunks that the other chunks shown now cover from end to end (T-196): their replacements are in.
func drop_covered_stale() -> void:
	var fresh: Array[PackedFloat64Array] = []
	for i in _wrappers.size():
		if _stale[i] == 0:
			fresh.append(station_range_at(i))
	fresh.sort_custom(func(a: PackedFloat64Array, b: PackedFloat64Array) -> bool: return a[0] < b[0])
	for i in range(_wrappers.size() - 1, -1, -1):
		if _stale[i] != 0 and _covered(fresh, station_range_at(i)):
			_remove_chunk_at(i)


## Removes every re-keyed chunk still shown (T-196): the refresh that replaces them has ended.
func drop_stale() -> void:
	for i in range(_wrappers.size() - 1, -1, -1):
		if _stale[i] != 0:
			_remove_chunk_at(i)


## Whether the ranges `sorted` (by start) cover `wanted` with no gap wider than [constant STATION_EPS_M].
static func _covered(sorted: Array[PackedFloat64Array], wanted: PackedFloat64Array) -> bool:
	var reached := wanted[0]
	for part in sorted:
		if part[0] > reached + STATION_EPS_M:
			return false
		reached = maxf(reached, part[1])
		if reached >= wanted[1] - STATION_EPS_M:
			return true
	return false


## Removes the chunk `chunk_index` built from the current stations; a re-keyed chunk of the same index stays until it is covered.
func _remove_chunk(chunk_index: int) -> void:
	for i in range(_chunk_indices.size() - 1, -1, -1):
		if _chunk_indices[i] == chunk_index and _stale[i] == 0:
			_remove_chunk_at(i)


## Removes the `i`-th chunk shown, its surfaces and its sleepers, and takes its vertices off [method total_vertex_count].
func _remove_chunk_at(i: int) -> void:
	remove_child(_wrappers[i])
	_wrappers[i].queue_free()
	_total_vertex_count -= _vertex_counts[i]
	_wrappers.remove_at(i)
	_sleeper_fields.remove_at(i)
	_tile_origins.remove_at(i)
	_chunk_indices.remove_at(i)
	_vertex_counts.remove_at(i)
	_pick_tables.remove_at(i)
	_pick_ranges.remove_at(2 * i + 1)
	_pick_ranges.remove_at(2 * i)
	_shifts.remove_at(i)
	_stale.remove_at(i)
	if _fastenings != null:
		_fastenings.track_changed()


func set_visible_layer(should_be_visible: bool) -> void:
	visible = should_be_visible


## Distance-based visibility only (see [constant SLEEPER_LOD_NEAR_M]/[constant CHUNK_LOD_FAR_M]) -- no
## decimation, no mesh rebuilding. `camera_position` is in render space (T-233): it is converted to the base-relative frame that
## `_tile_origins` is kept in, once, before the loop. Called from `_process`, which is legal (ADR 0007: this is local
## arithmetic against already-baked node positions, not an RPC); the loop does not allocate, it only indexes
## the packed arrays [method build] already populated.
func update_lod(camera_position: Vector3) -> void:
	_last_camera_render = camera_position
	var camera := Origin.render_to_base_vector(camera_position)
	var near := SLEEPER_LOD_NEAR_M * _lod_scale
	var far := DrawDistance.track_limit(CHUNK_LOD_FAR_M * _lod_scale)
	for i in _wrappers.size():
		var distance := camera.distance_to(_tile_origins[i])
		var chunk_visible := distance <= far
		_wrappers[i].visible = chunk_visible
		if chunk_visible:
			for field: SleeperField in _sleeper_fields[i]:
				field.visible = not _diagnostics_on and distance <= near
	_update_fastenings(camera)


## Moves the fastenings to the sleepers around the camera (T-279), at `camera` relative to the base point. The field places them again
## only when the camera has moved a few metres or the track has changed.
func _update_fastenings(camera: Vector3) -> void:
	if _ranges.is_empty() or _wrappers.is_empty():
		if _fastenings != null:
			_fastenings.clear()
		return
	var field := _fastening_field()
	field.visible = not _diagnostics_on
	if _diagnostics_on or not field.wants(camera):
		return
	var reach := FasteningField.NEAR_M
	var windows: Array[PackedFloat64Array] = []
	for i in _wrappers.size():
		# a re-keyed chunk waits for its replacement, whose sleepers may stand elsewhere
		if _stale[i] != 0 or camera.distance_to(_tile_origins[i]) > CHUNK_LENGTH_M + reach:
			continue
		var found := project_onto(_pick_tables[i], camera, _pick_ranges[2 * i], _pick_ranges[2 * i + 1])
		if found[0] < reach:
			var from := _pick_ranges[2 * i]
			var to := _pick_ranges[2 * i + 1]
			# the nearest point of a chunk the camera is not beside is its end, and the distance to it is already spent
			var beside := found[1] > from + STATION_EPS_M and found[1] < to - STATION_EPS_M
			var half := sqrt(reach * reach - found[0] * found[0]) if beside else reach - found[0]
			windows.append(PackedFloat64Array([maxf(found[1] - half, from), minf(found[1] + half, to)]))
	field.place(_table, _ranges, windows, _excluded, camera)


## The far LOD distances' scale (T-234): 1 in engineering, 2 in presentation (the distances doubled). Set by the look.
func set_lod_scale(scale: float) -> void:
	_lod_scale = scale
	update_lod(_last_camera_render)


func _on_layers_changed() -> void:
	set_visible_layer(Session.layers().is_visible(LAYER_ID))


## The chunks leave the tree at once, not at the end of the frame: a build straight after, from cached pages, adds its chunks in the
## same frame, and a `ChunkN` still in the tree would rename the new one, which [method rebuild_chunks] then could not find (T-178).
func _clear() -> void:
	for wrapper in _wrappers:
		if is_instance_valid(wrapper):
			if wrapper.get_parent() == self:
				remove_child(wrapper)
			wrapper.queue_free()
	_wrappers.clear()
	_sleeper_fields.clear()
	_tile_origins.clear()
	_chunk_indices.clear()
	_vertex_counts.clear()
	_total_vertex_count = 0
	_pick_tables.clear()
	_pick_ranges.clear()
	_shifts.clear()
	_stale.clear()
	_ranges = []
	_excluded = []
	if _fastenings != null:
		_fastenings.clear()


## One chunk's surfaces (up to 3: rail_left, rail_right, ballast) plus the [SleeperField]s that span the same station range,
## all parented under one wrapper [Node3D]. The surfaces are the `chunks` entries of `envelope`, or all of its entries when `chunks`
## is empty (a one-chunk page); a reply of several chunks (T-185) is built one chunk's entries at a time.
func _build_chunk_group(envelope: IpcEnvelope, table: AlignmentTable, chunks: Array = []) -> void:
	if chunks.is_empty():
		chunks = envelope.result.get("chunks", [])
	if chunks.is_empty():
		return

	var chunk_index := int(chunks[0].get("chunk_index", 0))
	var wrapper := Node3D.new()
	wrapper.name = "Chunk%d" % chunk_index
	add_child(wrapper)

	var tile_anchor := PackedFloat64Array([0.0, 0.0, 0.0])
	var vertex_count := 0
	var station_start := INF
	var station_end := -INF

	for info: Dictionary in chunks:
		var surface: String = info.get("surface", "")
		var suffix := "%d_%s" % [chunk_index, surface]
		var vertices: PackedVector3Array = envelope.blobs.get("vertices_%s" % suffix, PackedVector3Array())
		var normals: PackedVector3Array = envelope.blobs.get("normals_%s" % suffix, PackedVector3Array())
		var uvs := _decode_uvs(envelope.blobs.get("uvs_%s" % suffix, PackedFloat32Array()))
		var indices: PackedInt32Array = envelope.blobs.get("indices_%s" % suffix, PackedInt32Array())
		if vertices.is_empty() or indices.is_empty():
			continue  # T-188: a junction's leg can lie wholly inside the junction's excluded range, so a surface can be empty

		var mesh_chunk := TrackChunk.build(info, vertices, normals, uvs, indices, TrackMaterials.for_surface(surface))
		wrapper.add_child(mesh_chunk)
		vertex_count += vertices.size()

		tile_anchor = Origin.anchor_of(info.get("tile_origin", [0.0, 0.0, 0.0]))
		station_start = minf(station_start, mesh_chunk.station_start())
		station_end = maxf(station_end, mesh_chunk.station_end())

	# The junctions' extents carry no sleepers (T-188): the backend leaves the rails out there, and the junction's bearers stand in.
	_excluded = envelope.result.get("excluded", [])
	_ranges = TrackRange.list_from(envelope.result.get("ranges", []))
	var fields := _sleepers_of_chunk(table, station_start, station_end, tile_anchor)
	for field in fields:
		wrapper.add_child(field)
	if _fastenings != null:
		_fastenings.track_changed()

	# The chunks are kept in the order of their index, whatever order they arrive in (T-196).
	var at := _chunk_indices.size()
	while at > 0 and _chunk_indices[at - 1] > chunk_index:
		at -= 1
	_wrappers.insert(at, wrapper)
	_sleeper_fields.insert(at, fields)
	_tile_origins.insert(at, Vector3(tile_anchor[0], tile_anchor[1], tile_anchor[2]))
	_chunk_indices.insert(at, chunk_index)
	_vertex_counts.insert(at, vertex_count)
	_total_vertex_count += vertex_count
	_pick_tables.insert(at, table)
	_pick_ranges.insert(2 * at, station_end)
	_pick_ranges.insert(2 * at, station_start)
	_shifts.insert(at, 0.0)
	_stale.insert(at, 0)


## The sleepers of a chunk `[from, to)`: one field for each range that has any there, or one on the plain grid when the reply lists none.
func _sleepers_of_chunk(table: AlignmentTable, from: float, to: float, anchor: PackedFloat64Array) -> Array[SleeperField]:
	var fields: Array[SleeperField] = []
	if _ranges.is_empty():
		var plain := SleeperField.new()
		plain.name = "Sleepers"
		plain.populate(table, from, to, SLEEPER_SPACING_M, anchor, _excluded)
		fields.append(plain)
		return fields
	for i in _ranges.size():
		var track := _ranges[i]
		if not track.has_sleepers() or track.station_to < from - STATION_EPS_M or track.station_from > to + STATION_EPS_M:
			continue
		var field := SleeperField.new()
		field.name = "Sleepers%d" % i
		field.populate_range(table, track, from, to, i == _ranges.size() - 1, anchor, _excluded)
		if field.multimesh.instance_count == 0:
			field.free()
			continue
		fields.append(field)
	return fields


## `uvs_<i>_<surface>` decodes to a flat `PackedFloat32Array` (`IpcEnvelope._decode_array` only builds a
## `PackedVector3Array` for a 3-column blob) -- this repacks the (n, 2) pairs the wire actually sent.
func _decode_uvs(flat: PackedFloat32Array) -> PackedVector2Array:
	var uvs := PackedVector2Array()
	uvs.resize(flat.size() / 2)
	for i in uvs.size():
		uvs[i] = Vector2(flat[i * 2], flat[i * 2 + 1])
	return uvs

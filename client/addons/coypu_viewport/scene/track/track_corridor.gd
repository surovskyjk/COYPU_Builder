class_name TrackCorridor
extends Node3D
## Owns every chunk of one alignment's track mesh (T-120's `alignment.track_mesh`) plus the sleeper fields
## placed from its [AlignmentTable] (ADR 0007). Each chunk's three surface meshes ([TrackChunk]) and its
## one [SleeperField] share a wrapper [Node3D] so LOD can hide or show a whole chunk in one write; the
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

var _alignment_id := ""
var _wrappers: Array[Node3D] = []
var _sleeper_fields: Array[SleeperField] = []
var _tile_origins := PackedVector3Array()
var _chunk_indices := PackedInt32Array()
var _vertex_counts := PackedInt32Array()
var _total_vertex_count := 0
var _table: AlignmentTable
var _diagnostics_on := false


func _ready() -> void:
	EventBus.layers_changed.connect(_on_layers_changed)
	_on_layers_changed()


func alignment_id() -> String:
	return _alignment_id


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
		for field in _sleeper_fields:
			field.visible = false


func chunk_count() -> int:
	return _wrappers.size()


## The `chunk_index` of every chunk shown, in the order they were built.
func chunk_indices() -> PackedInt32Array:
	return _chunk_indices


## Chunk `i`'s tile origin (Godot axes, base-point-relative) -- the same value every one of that chunk's
## TrackChunk/SleeperField nodes carries as its own `position` (ADR 0004).
func tile_origin_at(i: int) -> Vector3:
	return _tile_origins[i]


## Total vertex count actually instantiated across every surface of every chunk (report-back figure, not
## used by rendering itself).
func total_vertex_count() -> int:
	return _total_vertex_count


## Total sleeper instance count across every chunk's [SleeperField] (report-back figure).
func sleeper_instance_count() -> int:
	var total := 0
	for field in _sleeper_fields:
		total += field.multimesh.instance_count
	return total


## Coroutine. Replaces any previously built corridor with `alignment_id`'s track mesh: asks the backend for
## the chunk list (F18), pages each listed chunk by `chunk_index` (see F17 above) and places one
## [SleeperField] per chunk from `table`. `chunk_length_m` is only the value passed to the backend; the
## number of chunks built is whatever the backend lists.
func build(alignment_id: String, table: AlignmentTable, chunk_length_m: float = CHUNK_LENGTH_M) -> void:
	_clear()
	_alignment_id = alignment_id
	_table = table

	var listed := await Session.fetch_track_mesh_chunks(alignment_id, chunk_length_m, FRAME_SPACING_M)
	var chunk_indices: Array[int] = []
	for info: Dictionary in listed:
		var listed_index := int(info.get("chunk_index", 0))
		if not chunk_indices.has(listed_index):
			chunk_indices.append(listed_index)
	chunk_indices.sort()

	for chunk_index in chunk_indices:
		var envelope := await Session.fetch_track_mesh(alignment_id, chunk_index, chunk_length_m, FRAME_SPACING_M)
		if envelope == null:
			break
		_build_chunk_group(envelope, table)

	EventBus.track_mesh_ready.emit(alignment_id)


## Removes the built corridor and forgets its alignment (T-166 B2: an undo took the alignment away).
func clear() -> void:
	_clear()
	_alignment_id = ""
	_table = null


## Replaces the chunks that `envelopes` carry (T-174, the span patch of an edit): each `alignment.track_mesh` reply carries one
## chunk or, by `chunk_indices`, several (T-185). A chunk shown now is removed and built again from its entries against `table`,
## the frame table the edit patched. The other chunks stay, except that with a `chunk_count` (the backend's count after the edit)
## every chunk at or beyond it is removed, as a shorter alignment has fewer chunks.
func rebuild_chunks(table: AlignmentTable, envelopes: Array, chunk_count: int = -1) -> void:
	_table = table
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
	_remove_chunk(chunk_index)
	_build_chunk_group(envelope, table, infos)


func _remove_chunk(chunk_index: int) -> void:
	for i in range(_chunk_indices.size() - 1, -1, -1):
		if _chunk_indices[i] == chunk_index:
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


func set_visible_layer(should_be_visible: bool) -> void:
	visible = should_be_visible


## Distance-based visibility only (see [constant SLEEPER_LOD_NEAR_M]/[constant CHUNK_LOD_FAR_M]) -- no
## decimation, no mesh rebuilding. Called from `_process`, which is legal (ADR 0007: this is local
## arithmetic against already-baked node positions, not an RPC); it must not allocate, so it only indexes
## the packed arrays [method build] already populated.
func update_lod(camera_position: Vector3) -> void:
	for i in _wrappers.size():
		var distance := camera_position.distance_to(_tile_origins[i])
		var chunk_visible := distance <= CHUNK_LOD_FAR_M
		_wrappers[i].visible = chunk_visible
		if chunk_visible:
			_sleeper_fields[i].visible = not _diagnostics_on and distance <= SLEEPER_LOD_NEAR_M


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


## One chunk's surfaces (up to 3: rail_left, rail_right, ballast) plus the one [SleeperField] that spans the same station range,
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

	var tile_origin := Vector3.ZERO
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

		var origin_arr: Array = info.get("tile_origin", [0.0, 0.0, 0.0])
		tile_origin = Vector3(origin_arr[0], origin_arr[1], origin_arr[2])
		station_start = minf(station_start, mesh_chunk.station_start())
		station_end = maxf(station_end, mesh_chunk.station_end())

	var sleeper_field := SleeperField.new()
	sleeper_field.name = "Sleepers"
	# The junctions' extents carry no sleepers (T-188): the backend leaves the rails out there, and the junction's bearers stand in.
	sleeper_field.populate(table, station_start, station_end, SLEEPER_SPACING_M, tile_origin, envelope.result.get("excluded", []))
	wrapper.add_child(sleeper_field)

	_wrappers.append(wrapper)
	_sleeper_fields.append(sleeper_field)
	_tile_origins.append(tile_origin)
	_chunk_indices.append(chunk_index)
	_vertex_counts.append(vertex_count)
	_total_vertex_count += vertex_count


## `uvs_<i>_<surface>` decodes to a flat `PackedFloat32Array` (`IpcEnvelope._decode_array` only builds a
## `PackedVector3Array` for a 3-column blob) -- this repacks the (n, 2) pairs the wire actually sent.
func _decode_uvs(flat: PackedFloat32Array) -> PackedVector2Array:
	var uvs := PackedVector2Array()
	uvs.resize(flat.size() / 2)
	for i in uvs.size():
		uvs[i] = Vector2(flat[i * 2], flat[i * 2 + 1])
	return uvs

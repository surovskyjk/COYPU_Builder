extends Node
## Autoload `Session`: the client's read-only mirror of backend document state (ADR 0007 — the client
## interpolates baked tables and computes no geometry of its own). T-103 populates project identity and
## alignment summaries from `project.get`/`project.new`/`import.landxml`; T-115 adds the alignment/run
## table caches, the vehicle catalogue, the entity registry and layer state; T-135 adds the terrain tile
## calls [TerrainField] pages through (no cache: the revision moves when the sources change, so the field
## owns what it has built); T-121 adds the
## `alignment.track_mesh` page cache [TrackCorridor] pages through; T-122 adds the trainset cache
## [TrainsetNode] builds from.
##
## Every `fetch_*` coroutine resolves even on `err` — returning `null`/`false` and emitting
## [signal EventBus.backend_error] — so no caller can hang waiting on a dead backend. Table caching is by
## id: a second fetch of the same id with the same parameters returns the cached table without a round
## trip to the backend.

## A frame table's request has its answer (F404).
signal _table_request_done()

## The longest a `kinematics.compute` is waited for (T-170 B2): the backend's own deadline is 600 s, and the request may queue behind
## an import first.
const COMPUTE_TIMEOUT_SEC := 900.0

var _project_id := ""
## The mirror's project epoch (F72): the backend's count of the project.open and project.new that completed. -1 until a
## project info or an event says it.
var _epoch := -1
var _crs := ""


## The mirror's project epoch (F72): -1 before a project is open. It rises when a project opens or a new project is made.
func project_epoch() -> int:
	return _epoch
var _alignments: Array[Dictionary] = []
var _runs: Array[Dictionary] = []
var _catalogue: Array[Dictionary] = []

## alignment_id -> {"spacing_m": float, "table": AlignmentTable}
var _alignment_tables: Dictionary = {}
var _table_changes := {}  # F404: alignment id -> how often its table was dropped
var _table_epoch := 0  # F404: how often every table was dropped
var _table_requests := {}  # F404: the tables on their way, by id, spacing and change: {} until the answer's "table" is in
var _table_request_override := Callable()
## run_id -> {"dt": float, "table": RunTable}
var _run_tables: Dictionary = {}

## alignment_id -> {page_key (int; a real chunk_index, or -1 for "all chunks") -> {"chunk_length_m": float,
## "spacing_m": float, "envelope": IpcEnvelope}}
var _track_mesh_pages: Dictionary = {}
## alignment_id -> {"chunk_length_m": float, "spacing_m": float, "chunks": Array[Dictionary]} -- the
## metadata-only chunk list (F18), cached alongside the pages it indexes.
var _track_mesh_chunk_lists: Dictionary = {}

## trainset_id -> TrainsetDTO dictionary, as decoded from `trainset.create`/`trainset.get`.
var _trainsets: Dictionary = {}
## alignment_id -> `coypu.scenarios` result (T-255): the archive's scenario cells, the vehicles and the tiers a compute chooses from.
var _scenarios: Dictionary = {}

## Test seam (T-135): `(method: String, params: Dictionary) -> IpcEnvelope or null`. When valid, it is asked
## first for every terrain request; a returned envelope is used instead of the backend, and `null` lets the
## request go to the backend. The override may also be a coroutine (T-135 Part C, F52): it is awaited, so it can hold
## a reply until a test releases it, and then return the envelope or `null`. A plain function keeps working. Nothing
## in the application sets it.
var _terrain_request_override := Callable()
## Test seam (T-155): `(method: String, params: Dictionary) -> IpcEnvelope or null`, asked first for `context.tiles` and
## `context.mesh`, as the terrain seam is. Nothing in the application sets it.
var _context_request_override := Callable()
## The summary of the context object selected in the 3D view (T-155), kept while its selection lasts: `id`, `kind`, `source_name`
## and the `context.mesh` object summary. Empty when no context object is selected.
var _context_object: Dictionary = {}

## Whether the terrain's source boundaries are drawn (T-135 Part B): set by the shell from the user's setting, read
## by [TerrainField].
var _source_boundaries := false
## The data sources of the terrain and imagery in view, published by [TerrainField] (T-135 Part B).
var _data_sources: Array[Dictionary] = []
## The data sources of the context sources with an attached tile, published by [ContextField] (T-155 Part C).
var _context_data_sources: Array[Dictionary] = []
## The imagery warnings of the last listing, published by [TerrainField] (T-136 Part C3); empty while none apply.
var _imagery_warnings := PackedStringArray()

## "alignment_id|spacing_m" -> the decoded `alignment.ground_profile` result (T-137 B). Cleared when the project, the
## alignments or the terrain change: the client does not track the terrain revision, so these events stand in for it.
var _ground_profiles: Dictionary = {}
## Bumped on every clear, so a fetch that was in flight when the cache was cleared is not stored.
var _ground_profile_generation := 0
var _ground_profile_error := ""
## Test seam (T-137 B): `(params: Dictionary) -> IpcEnvelope or null`, asked first for `alignment.ground_profile`, as the
## terrain seam is. Nothing in the application sets it.
var _ground_profile_override := Callable()

var _entities := EntityRegistry.new()
var _layers := LayerState.new()

## The open project's `ProjectInfoResult` as last given (T-145 B), and its state: `project_id`, `name`, `path` (null
## until the file is saved) and `dirty`. The state follows the `project.state` event.
var _project_info: Dictionary = {}
var _project_state: Dictionary = {"project_id": "", "name": tr("Untitled"), "path": null, "dirty": false}
## The warnings of the last `project.open`: raised again on each open, never saved, kept across the reload (T-145 B).
var _project_warnings := PackedStringArray()
## The title each provider has in `import.formats`, by provider id (T-156 B2, fix round 1, N2): read once, and used to name a snapshot.
var _provider_titles: Dictionary = {}
## A sentence to show on the next shell, once a reload has replaced the scene that failed to show it (T-145 B).
var _pending_message := ""
## A status note the next shell shows once, after a reload that an assistant's change made (F70). Not a failure: no dialog.
var _pending_status := ""
## The first step of the next scene after a New project's start (T-176), see [method set_pending_start].
var _pending_start: Dictionary = {}
## The `--project` of the command line, taken once per process (T-145 B). Null until first asked.
var _startup_project: Variant = null

## The project's sources as `source.list` last gave them, in its order (T-142): each `SourceSummary` as a Dictionary.
var _sources: Array[Dictionary] = []
## Bumped by every fetch and every project drop, so a `source.list` reply that is superseded is dropped (T-142).
var _sources_generation := 0
## The one selected object of the client (T-142): written by the Layers panel, read by the Inspector.
var _selection := SelectionState.new()
## How the 3D view draws the scene (T-144): the ribbon's Mode menu writes it, the scene and Settings read it.
var _view := ViewState.new()
## Test seam (T-142): `(method: String, params: Dictionary) -> IpcEnvelope or null`, asked first for `source.list`,
## `source.update` and `source.remove`, as the terrain seam is. Nothing in the application sets it.
var _source_request_override := Callable()
## source_id -> the `SourceDatasetDTO` as `source.get` last gave it (T-143). Dropped by `source_list_changed` and by a project drop.
var _source_details: Dictionary = {}
## Bumped by every drop, so a `source.get` reply in flight across a drop is not stored (T-143).
var _source_detail_generation := 0
## Object GUID -> the `ContextOverrideDTO` as `context.overrides` last gave it (T-156 B1). Replaced per source by [method fetch_overrides].
var _overrides: Dictionary = {}
## Test seam (F70): `(method: String, params: Dictionary) -> IpcEnvelope or null`, asked first for `project.get` and `run.list`,
## the requests of a refresh of the mirror. Nothing in the application sets it.
var _mirror_request_override := Callable()
## Whether a refresh of the mirror is queued for this frame (F70): every `project.state` of one frame makes one refresh.
var _refresh_queued := false
## Whether a switch to another project is announced this frame (F70): every replacing `project.state` of one frame makes one reload.
var _switch_queued := false
## Whether the latest save of an assistant (F72) is the change that the next refresh's note names, rather than a change.
var _save_noted := false
## The document's revision (T-166 B1): the one the last `document.changed` event or history step reported.
var _document_revision := 0
## Whether the refresh queued by a `document.changed` event is quiet: an undo or redo has its own status note, so the
## refresh shows none. An assistant's change clears it, so its note still shows.
var _refresh_quiet := false
## Whether a refresh queued by a change another connection made is pending (T-166 B1, decision 1). Only such a refresh takes a
## moved base point as a switch to another project: the reply of this connection's own change has already updated the scene.
var _refresh_foreign := false
## Whether the ODbL note (T-154 C) has been said this session: once per session, on the first save or export of a project that holds
## an OpenStreetMap source.
## Test seam (T-182): when valid, the history, variant, stage and design-object requests call it (method, params) instead of the
## backend; it returns an [IpcEnvelope], or anything else to fall through to the backend.
var _design_request_override := Callable()
## The variants as `variant.list` gave them, and the one this session edits in (T-182).
var _variants: Array[Dictionary] = []
var _active_variant := ""
## Raised by each variant move, so a listing that was in flight across one is dropped.
var _variants_generation := 0
var _variants_queued := false
## The entries one page of the History tab holds (T-182): the backend's default.
const HISTORY_PAGE := 200
var _odbl_noted := false
var _odbl_checking := false  # an odbl_note_due call is awaiting its source details; an overlapping call says false

## The provider id of OpenStreetMap through Overpass (T-154 C), and the note its data carries when a project holding it is saved or
## exported. The licence is ODbL 1.0: data derived from it stays under it.
const OSM_PROVIDER_ID := "osm-overpass"
## An ISO 8601 UTC time to the second, with a fraction or a "+00:00" offset allowed: the form the backend writes, and the only one read.
const SNAPSHOT_TIME_PATTERN := "^(\\d{4})-(\\d{2})-(\\d{2})T(\\d{2}):(\\d{2}):(\\d{2})(?:\\.\\d+)?(?:Z|\\+00:00)$"


func _ready() -> void:
	_layers.layer_changed.connect(_on_layer_changed)
	EventBus.project_changed.connect(_clear_project_caches)
	EventBus.alignments_changed.connect(_clear_ground_profiles)
	EventBus.sources_changed.connect(_on_ground_profile_sources_changed)
	EventBus.sources_changed.connect(_on_sources_changed_fetch)
	EventBus.project_changed.connect(_on_project_changed_selection)
	_view.changed.connect(_on_view_changed)
	EventBus.alignments_changed.connect(_on_alignments_changed_selection)
	EventBus.source_list_changed.connect(_clear_source_details)
	_selection.changed.connect(_on_selection_changed)
	Backend.state_changed.connect(_on_backend_state_changed)
	Backend.event_received.connect(_on_backend_event)
	Backend.document_changed.connect(_on_document_changed)
	Backend.document_changed.connect(_on_document_changed_variants)
	Backend.event_received.connect(_on_variant_event)
	EventBus.project_changed.connect(_on_project_changed_variants)
	Origin.base_point_changed.connect(_on_base_point_changed)


func project_id() -> String:
	return _project_id


func crs() -> String:
	return _crs


## `AlignmentSummary` dictionaries, as they arrive on the wire (alignment_id, name, mode, station_start,
## station_end, length, warnings).
func alignments() -> Array[Dictionary]:
	return _alignments


## `result` is a `ProjectInfoResult` dictionary (project.new/project.get/import.landxml's enclosing
## project). Also updates Origin's base point and emits EventBus signals.
func set_project_info(result: Dictionary) -> void:
	_mirror_project(result)
	EventBus.project_changed.emit()
	EventBus.alignments_changed.emit()


## The project mirror, without a signal but the project state's (T-145 B): the ids, the CRS, the alignments and the base point.
## Shared by [method set_project_info] and [method stage_project_switch].
func _mirror_project(result: Dictionary) -> void:
	_project_id = result.get("project_id", "")
	_epoch = int(result.get("epoch", -1))
	var crs_value: Variant = result.get("crs")
	_crs = crs_value if crs_value is String else ""
	_project_info = result.duplicate(true)

	_alignments.clear()
	for entry: Variant in result.get("alignments", []):
		if entry is Dictionary:
			_alignments.append(entry)

	# The base point is set only when it moves, so [signal Origin.base_point_changed] means the scene must be placed again
	# (T-166 B2). A project without one is placed against (0, 0, 0), as the backend places it.
	var base: Variant = result.get("base_point")
	if base is Dictionary:
		var easting := float(base.get("easting", 0.0))
		var northing := float(base.get("northing", 0.0))
		var height := float(base.get("height", 0.0))
		if not Origin.is_at(easting, northing, height):
			Origin.set_base_point(easting, northing, height)
	elif Origin.has_base_point():
		Origin.clear_base_point()

	# A project that is not there has no id: the mirror's state says so, rather than keeping the old one (review item 8).
	var state := result.duplicate()
	state["project_id"] = String(result.get("project_id", ""))
	set_project_state(state)


## The open project's `ProjectInfoResult` as last given to [method set_project_info] or [method replace_project].
func project_info() -> Dictionary:
	return _project_info.duplicate(true)


## The project's state: `project_id`, `name`, `path` (null until the project is saved), `dirty` and `read_only`.
func project_state() -> Dictionary:
	return _project_state.duplicate()


## The project's state from a `project.state` event, or from a `project.save`'s result. Emits
## [signal EventBus.project_state_changed] only when something changed.
func set_project_state(state: Dictionary) -> void:
	var name_value: Variant = state.get("name")
	# A project that was never saved has no name yet: "Untitled" is then the app's word, not the user's (T-315).
	var unnamed: bool = not name_value is String or String(name_value).is_empty() \
			or (state.get("path") == null and String(name_value) == "Untitled")
	var next := {
		"project_id": String(state.get("project_id", _project_state.get("project_id", ""))),
		"name": tr("Untitled") if unnamed else String(name_value),
		"path": state.get("path"),
		"dirty": bool(state.get("dirty", false)),
	}
	# A `project.state` event does not say it: it holds until the project or its file changes (T-343).
	var same: bool = next["project_id"] == _project_state.get("project_id") and next["path"] == _project_state.get("path")
	next["read_only"] = bool(state.get("read_only", same and bool(_project_state.get("read_only", false))))
	if next == _project_state:
		return
	_project_state = next
	EventBus.project_state_changed.emit()


## The project was replaced (`project.new`, `project.open`, or the start of Open COYPU run…, T-145 B). Its runs are
## dropped (see [method fetch_runs]), the open warnings are stored for the new shell, and the new state is set: that clears
## the per-project caches, through [signal EventBus.project_changed].
func replace_project(result: Dictionary, warnings: PackedStringArray) -> void:
	_runs.clear()
	_project_warnings = PackedStringArray(warnings)
	set_project_info(result)


## The mirror of a project switch whose scene is about to be reloaded (T-145 B, decision 5): the same state as
## [method replace_project], but no signal except [signal EventBus.project_state_changed] (for the title). The old scene
## finds nothing new to react to, and the reloaded scene fills the mirror and emits when it bootstraps.
func stage_project_switch(result: Dictionary, warnings: PackedStringArray) -> void:
	_runs.clear()
	_project_warnings = PackedStringArray(warnings)
	_drop_project_caches()
	_mirror_project(result)


## The warnings of the last `project.open`, one sentence each; empty after a `project.new`.
func project_warnings() -> PackedStringArray:
	return PackedStringArray(_project_warnings)


## A sentence the next shell shows, set when the scene is about to be replaced (T-145 B). Taken once.
func set_pending_message(text: String) -> void:
	_pending_message = text


func take_pending_message() -> String:
	var text := _pending_message
	_pending_message = ""
	return text


## A status note for the next shell, shown once with `show_message` (F70). Unlike [method set_pending_message] it opens no dialog.
func set_pending_status(text: String) -> void:
	_pending_status = text


func take_pending_status() -> String:
	var text := _pending_status
	_pending_status = ""
	return text


## What the next scene does first after a New project's start (T-176): `{"kind": "draw"}` opens the Draw design tool,
## `{"kind": "edit", "design_id": id}` selects that design and edits it. Taken once; empty when there is nothing to do.
func set_pending_start(start: Dictionary) -> void:
	_pending_start = start.duplicate()


func take_pending_start() -> Dictionary:
	var start := _pending_start
	_pending_start = {}
	return start


## The `--project` of the command line, returned the first time only (T-145 B): a scene reload must not open it again.
func take_startup_project() -> String:
	if _startup_project == null:
		_startup_project = String(CliArgs.from_cmdline().get("project", ""))
	var path := String(_startup_project)
	_startup_project = ""
	return path


## Coroutine. The runs of the current project (`run.list`) into [method runs]. Emits [signal EventBus.runs_changed] when
## there are any. A project with no project open is not an error: the list is empty.
func fetch_runs() -> bool:
	var started := _project_id
	var envelope := await _mirror_request("run.list", {})
	if _project_id != started:
		return true  # the project was replaced while the list was read: its reply is not stored (F70)
	if envelope.type != "res":
		if envelope.error.get("code", "") != "E_NO_PROJECT":
			EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
			return false
	var before := _runs.duplicate(true)
	_runs.clear()
	if envelope.type == "res":
		for entry: Variant in envelope.result.get("runs", []):
			if entry is Dictionary:
				_runs.append(entry)
	if _runs != before:
		# A compute may have designed a cant for a track without any: a run that was baked without one is read anew (T-328).
		for run_id: String in _run_tables.keys():
			if (_run_tables[run_id]["table"] as RunTable).cant_source() == RunTable.WITHOUT_CANT:
				_run_tables.erase(run_id)
		EventBus.runs_changed.emit()
	return true


## `RunSummary` dictionaries (run_id, name, alignment_id, trainset_id, direction, station_start,
## station_end, duration_s, sample_count, stop_count), populated by [method import_coypu].
func runs() -> Array[Dictionary]:
	return _runs


## `VehicleSpecDTO` dictionaries, populated by [method fetch_catalogue].
func vehicle_catalogue() -> Array[Dictionary]:
	return _catalogue


func entities() -> EntityRegistry:
	return _entities


func layers() -> LayerState:
	return _layers


## Cached table for `alignment_id`, or `null` when it has never been fetched. Use
## [method fetch_alignment_table] to populate it.
func alignment_table(alignment_id: String) -> AlignmentTable:
	if not _alignment_tables.has(alignment_id):
		return null
	return _alignment_tables[alignment_id]["table"]


## Coroutine. Bakes (or returns the cached) frame table for `alignment_id` at `spacing_m`. Resolves to
## `null` and emits [signal EventBus.backend_error] on failure rather than hanging.
func fetch_alignment_table(alignment_id: String, spacing_m: float = 1.0) -> AlignmentTable:
	if _alignment_tables.has(alignment_id):
		var cached: Dictionary = _alignment_tables[alignment_id]
		if cached["spacing_m"] == spacing_m:
			return cached["table"]

	return await _request_alignment_table(alignment_id, spacing_m, false)


## Coroutine. One request at a time for a table: a second caller waits for the first one's answer (F404). An answer that comes after the
## alignment changed again is returned, but not kept. `quiet` reports no failure: nobody asked for that table.
func _request_alignment_table(alignment_id: String, spacing_m: float, quiet: bool) -> AlignmentTable:
	var change := _table_change_of(alignment_id)
	var key := "%s|%s|%s" % [alignment_id, str(spacing_m), change]
	if _table_requests.has(key):
		var answer: Dictionary = _table_requests[key]
		while not answer.has("table"):
			await _table_request_done
		if answer["table"] != null or quiet:
			return answer["table"]
		return await _request_alignment_table(alignment_id, spacing_m, false)
	var own := {}
	_table_requests[key] = own
	var params := {"alignment_id": alignment_id, "spacing_m": spacing_m}
	var envelope: IpcEnvelope
	if _table_request_override.is_valid():
		envelope = await _table_request_override.call(params)
	else:
		envelope = await Backend.request("alignment.frame_table", params)
	var table: AlignmentTable = null
	if envelope.type == "res":
		table = AlignmentTable.from_envelope(envelope)
		if _table_change_of(alignment_id) == change:
			_alignment_tables[alignment_id] = {"spacing_m": spacing_m, "table": table}
	elif not quiet:
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
	own["table"] = table
	_table_requests.erase(key)
	_table_request_done.emit()
	if table != null:
		EventBus.alignment_table_ready.emit(alignment_id)
	return table


## What a table on its way belongs to: another value once the alignment changed or every table was dropped.
func _table_change_of(alignment_id: String) -> String:
	return "%d.%d" % [_table_epoch, int(_table_changes.get(alignment_id, 0))]


func _drop_alignment_tables() -> void:
	_alignment_tables.clear()
	_table_epoch += 1


## Test seam: `func(params: Dictionary) -> IpcEnvelope` answers `alignment.frame_table`; an invalid callable restores the backend.
func set_table_request_override(override: Callable) -> void:
	_table_request_override = override


## Cached table for `run_id`, or `null` when it has never been fetched. Use [method fetch_run_table] to
## populate it.
func run_table(run_id: String) -> RunTable:
	if not _run_tables.has(run_id):
		return null
	return _run_tables[run_id]["table"]


## Coroutine. Resamples (or returns the cached) run table for `run_id` at `dt`. Resolves to `null` and
## emits [signal EventBus.backend_error] on failure rather than hanging.
func fetch_run_table(run_id: String, dt: float = 0.05) -> RunTable:
	if _run_tables.has(run_id):
		var cached: Dictionary = _run_tables[run_id]
		if cached["dt"] == dt:
			return cached["table"]

	var envelope := await Backend.request("run.get", {"run_id": run_id, "dt": dt})
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return null

	var table := RunTable.from_envelope(envelope)
	_run_tables[run_id] = {"dt": dt, "table": table}
	EventBus.run_table_ready.emit(run_id)
	return table


## Coroutine. Fetches (or returns the cached) `alignment.track_mesh` page for `alignment_id`.
## `chunk_index` selects one chunk's three surfaces; `null` requests every chunk in a single response and
## must only be used for a short alignment -- [TrackCorridor] never passes `null` for a real corridor,
## since a long one's all-chunks response can exceed
## `IpcWebSocketClient.INBOUND_BUFFER_SIZE` (see F17 in docs/tasks/task_121_client_track_scene.md and
## docs/data-contracts/track-mesh.md). Resolves to `null` and emits [signal EventBus.backend_error] on
## failure rather than hanging. Returns the raw envelope: `result.chunks` carries the per-(chunk_index,
## surface) metadata, `blobs` the geometry, named per docs/data-contracts/track-mesh.md.
func fetch_track_mesh(
	alignment_id: String, chunk_index: Variant = null, chunk_length_m: float = 250.0, spacing_m: float = 1.0
) -> IpcEnvelope:
	var page_key: int = chunk_index if chunk_index != null else -1
	var pages: Dictionary = _track_mesh_pages.get(alignment_id, {})
	if pages.has(page_key):
		var cached: Dictionary = pages[page_key]
		if cached["chunk_length_m"] == chunk_length_m and cached["spacing_m"] == spacing_m:
			return cached["envelope"]

	var params := {"alignment_id": alignment_id, "chunk_length_m": chunk_length_m, "spacing_m": spacing_m}
	if chunk_index != null:
		params["chunk_index"] = chunk_index

	var envelope := await Backend.request("alignment.track_mesh", params)
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return null

	pages[page_key] = {"chunk_length_m": chunk_length_m, "spacing_m": spacing_m, "envelope": envelope}
	_track_mesh_pages[alignment_id] = pages
	return envelope


## Coroutine. Fetches (or returns the cached) chunk list for `alignment_id` -- every
## `TrackMeshChunkInfo` dictionary the backend would produce for these `chunk_length_m`/`spacing_m`, with no
## blobs (`alignment.track_mesh` with `metadata_only: true`, F18). The backend owns how an alignment is
## chunked, so this list -- never client-side arithmetic -- is what a caller pages [method fetch_track_mesh]
## over. Resolves to an empty array and emits [signal EventBus.backend_error] on failure rather than hanging.
func fetch_track_mesh_chunks(
	alignment_id: String, chunk_length_m: float = 250.0, spacing_m: float = 1.0
) -> Array:
	var cached: Dictionary = _track_mesh_chunk_lists.get(alignment_id, {})
	if not cached.is_empty() and cached["chunk_length_m"] == chunk_length_m and cached["spacing_m"] == spacing_m:
		return cached["chunks"]

	var params := {
		"alignment_id": alignment_id,
		"chunk_length_m": chunk_length_m,
		"spacing_m": spacing_m,
		"metadata_only": true,
	}
	var envelope := await Backend.request("alignment.track_mesh", params)
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return []

	var chunks: Array = envelope.result.get("chunks", [])
	_track_mesh_chunk_lists[alignment_id] = {
		"chunk_length_m": chunk_length_m, "spacing_m": spacing_m, "chunks": chunks
	}
	return chunks


## Coroutine. The sleepers, fastenings and rails along `alignment_id` as the backend has them now (T-279): the `ranges` of
## `alignment.track_mesh` with `metadata_only: true`, never from a cache. An empty array when the backend refuses, as it does for an
## alignment that a change has just removed.
func fetch_track_ranges(alignment_id: String, chunk_length_m: float = 250.0, spacing_m: float = 1.0) -> Array:
	var envelope := await Backend.request("alignment.track_mesh", {
		"alignment_id": alignment_id, "chunk_length_m": chunk_length_m, "spacing_m": spacing_m, "metadata_only": true,
	})
	if envelope.type != "res":
		return []
	return envelope.result.get("ranges", [])


## Forgets the cached track-mesh pages of `alignment_id` (T-279): its sections gave it other sleepers or rails.
func drop_track_mesh(alignment_id: String) -> void:
	_track_mesh_pages.erase(alignment_id)
	_track_mesh_chunk_lists.erase(alignment_id)


## Test seam (T-135): see [member _terrain_request_override]. An invalid Callable restores the backend.
func set_terrain_request_override(override: Callable) -> void:
	_terrain_request_override = override


## Coroutine. `terrain.tiles` for one level (0 to 4): the `IpcEnvelope` as the backend answered it, so the
## caller can read `result` (`revision`, `tiles`, `source_ids`) on `res` and the code on `err`. `E_BUSY` and
## `E_NOT_FOUND` are the caller's to handle (back off, re-list), and `E_NO_PROJECT` and `E_NO_SESSION` are the
## expected state before a project opens (`project_changed` re-lists); none of the four is reported as a backend
## error, and neither is `E_BAD_PARAMS` from `terrain.tiles` or `imagery.tiles` (too many tiles to list): the field shows
## its own status message for it. Any other failure emits [signal EventBus.backend_error]. Always resolves.
func fetch_terrain_tiles(level: int) -> IpcEnvelope:
	var envelope := await _terrain_request("terrain.tiles", {"level": level})
	_report_terrain_failure(envelope)
	return envelope


## Coroutine. `terrain.tile` for one listed tile of `revision`: the `IpcEnvelope` as the backend answered it.
## On `res`, `result` holds `tile_origin`, `edge_m`, `valid_fraction` and `source_ids`, and `blobs` holds
## `heights` (`PackedFloat32Array`, 129 x 129, row-major) and `source_index` (`PackedByteArray`). A stale
## revision or an unlisted tile is `E_NOT_FOUND`, which the caller answers by listing again. Error reporting
## is as for [method fetch_terrain_tiles].
func fetch_terrain_tile(level: int, ix: int, iy: int, revision: int) -> IpcEnvelope:
	var params := {"level": level, "ix": ix, "iy": iy, "revision": revision}
	var envelope := await _terrain_request("terrain.tile", params)
	_report_terrain_failure(envelope)
	return envelope


func _terrain_request(method: String, params: Dictionary) -> IpcEnvelope:
	if _terrain_request_override.is_valid():
		var replaced: Variant = await _terrain_request_override.call(method, params)
		if replaced is IpcEnvelope:
			return replaced
	return await Backend.request(method, params)


func _report_terrain_failure(envelope: IpcEnvelope) -> void:
	if envelope.type == "res":
		return
	var code := String(envelope.error.get("code", "E_INTERNAL"))
	if code == "E_BUSY" or code == "E_NOT_FOUND" or code == "E_NO_PROJECT" or code == "E_NO_SESSION":
		return
	# A listing refused for too many tiles is one status message from the field, not a backend error (T-135 Part C).
	if code == "E_BAD_PARAMS" and (envelope.method == "terrain.tiles" or envelope.method == "imagery.tiles"):
		return
	EventBus.backend_error.emit(code, Messages.of_error(envelope.error))


## Coroutine. `imagery.tiles` for one level (0 to 4): the `IpcEnvelope` as the backend answered it, so the caller can
## read `result` (`revision`, `terrain_revision`, `tiles`, `attributions`, `notices`) on `res`. The error rules are
## those of [method fetch_terrain_tiles]. Always resolves.
func fetch_imagery_tiles(level: int) -> IpcEnvelope:
	var envelope := await _terrain_request("imagery.tiles", {"level": level})
	_report_terrain_failure(envelope)
	return envelope


## Coroutine. `source.list` (T-135 Part B): the `IpcEnvelope` as the backend answered it; on `res`, `result.sources`
## holds each source's `id`, `kind`, `name` and `attribution`. The terrain field reads it once per listing, to name the
## sources in view. Error reporting is as for [method fetch_terrain_tiles].
func fetch_source_list() -> IpcEnvelope:
	var envelope := await _terrain_request("source.list", {})
	_report_terrain_failure(envelope)
	return envelope


## Coroutine. `imagery.tile` for one listed tile of `revision` (T-135 Part B): on `res`, `result` holds `has_alpha` and
## `source_ids`, and `blobs` holds `image` (the JPEG) and, only when `has_alpha`, `alpha`. Error reporting is as for
## [method fetch_terrain_tile].
func fetch_imagery_tile(level: int, ix: int, iy: int, revision: int) -> IpcEnvelope:
	var params := {"level": level, "ix": ix, "iy": iy, "revision": revision}
	var envelope := await _terrain_request("imagery.tile", params)
	_report_terrain_failure(envelope)
	return envelope


## Coroutine. `context.tiles` for every context kind (T-155): the `IpcEnvelope` as the backend answered it, so the caller
## reads `result.tiles` on `res`. `E_BUSY`, `E_NOT_FOUND`, `E_NO_PROJECT` and `E_NO_SESSION` are the caller's to handle and are
## not reported; any other failure emits [signal EventBus.backend_error]. Always resolves.
func fetch_context_tiles() -> IpcEnvelope:
	var envelope := await _context_request("context.tiles", {})
	_report_context_failure(envelope)
	return envelope


## Coroutine. `context.mesh` for one listed tile (T-155): on `res`, `result` holds the surfaces, the objects and the origin, and
## `blobs` the arrays. A tile the backend refuses (`E_BAD_PARAMS`) is the caller's to mark, and is not reported. The other
## errors are as for [method fetch_context_tiles]. `part` asks for a later part of a tile the backend answers in `parts` (T-246);
## part 0 sends no `part`.
func fetch_context_mesh(kind: String, tx: int, ty: int, part: int = 0) -> IpcEnvelope:
	var params := {"kind": kind, "tx": tx, "ty": ty}
	if part > 0:
		params["part"] = part
	var envelope := await _context_request("context.mesh", params)
	_report_context_failure(envelope)
	return envelope


## Coroutine. One page of a base map (T-183, `basemap.get`): the tiles from `offset` that fit `max_bytes`. On `res`, `result` holds the
## tiles, `next_offset` (null on the last page) and `total_tiles`; `blobs` the arrays. The other errors are as for [method fetch_context_mesh].
func fetch_basemap_page(source_id: String, offset: int, max_bytes: int) -> IpcEnvelope:
	var envelope := await _context_request("basemap.get", {"source_id": source_id, "offset": offset, "max_bytes": max_bytes})
	_report_context_failure(envelope)
	return envelope


## Test seam (T-155): see [member _context_request_override]. An invalid Callable restores the backend.
func set_context_request_override(override: Callable) -> void:
	_context_request_override = override


func _context_request(method: String, params: Dictionary) -> IpcEnvelope:
	if _context_request_override.is_valid():
		var replaced: Variant = await _context_request_override.call(method, params)
		if replaced is IpcEnvelope:
			return replaced
	return await Backend.request(method, params)


func _report_context_failure(envelope: IpcEnvelope) -> void:
	if envelope.type == "res":
		return
	var code := String(envelope.error.get("code", "E_INTERNAL"))
	if code == "E_BUSY" or code == "E_NOT_FOUND" or code == "E_NO_PROJECT" or code == "E_NO_SESSION":
		return
	if code == "E_BAD_PARAMS" and envelope.method == "context.mesh":
		return
	EventBus.backend_error.emit(code, Messages.of_error(envelope.error))


## The context object selected in the 3D view (T-155), or an empty Dictionary. Its `id` is the selection's id.
func context_object() -> Dictionary:
	return _context_object


## Selects a context object picked in the 3D view (T-155): keeps its summary and selects it as [constant SelectionState.KIND_CONTEXT].
## A summary that changed for the object already selected (a refreshed card, T-156 B1) is announced too, since the selection itself
## does not change then.
func select_context_object(info: Dictionary) -> void:
	var object_id := String(info.get("id", ""))
	var refreshed := _selection.kind() == SelectionState.KIND_CONTEXT and _selection.id() == object_id and _context_object != info
	_context_object = info.duplicate(true)
	_selection.select(SelectionState.KIND_CONTEXT, object_id)
	if refreshed:
		EventBus.selection_changed.emit()


## Whether the terrain's source boundaries are drawn (T-135 Part B).
func source_boundaries() -> bool:
	return _source_boundaries


## Records the boundary overlay state and tells the terrain scene. Emits only on a change.
func set_source_boundaries(on: bool) -> void:
	if on == _source_boundaries:
		return
	_source_boundaries = on
	EventBus.source_boundaries_changed.emit(on)


## The data sources in view: dictionaries of `source_id`, `attribution` (which may be empty) and `notices`. The terrain sources
## come first, in the order the terrain field gave them, then the context ones (T-155 Part C) sorted by source id, each one that
## no terrain entry shares an id with (a terrain entry wins over a context entry for the same id), then the imagery sources, so
## no terrain source is listed after an imagery one. A context entry may carry a `link` (an OpenStreetMap copyright page).
func data_sources() -> Array[Dictionary]:
	var terrain: Array[Dictionary] = []
	var imagery: Array[Dictionary] = []
	var terrain_ids := {}
	for entry: Dictionary in _data_sources:
		terrain_ids[String(entry.get("source_id", ""))] = true
		if String(entry.get("kind", "")) == "imagery":
			imagery.append(entry)
		else:
			terrain.append(entry)
	var context: Array[Dictionary] = []
	for entry: Dictionary in _context_data_sources:
		if not terrain_ids.has(String(entry.get("source_id", ""))):
			context.append(entry)
	context.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return String(a.get("source_id", "")) < String(b.get("source_id", "")))
	terrain.append_array(context)
	terrain.append_array(imagery)
	return terrain


## Replaces the data sources in view (called by [TerrainField]) and emits [signal EventBus.data_sources_changed]
## when they differ from the ones held.
func set_data_sources(entries: Array[Dictionary]) -> void:
	if entries == _data_sources:
		return
	var copy: Array[Dictionary] = []
	for entry: Dictionary in entries:
		copy.append(entry.duplicate(true))
	_data_sources = copy
	EventBus.data_sources_changed.emit()


## Replaces the context data sources in view (called by [ContextField], T-155 Part C) and emits [signal EventBus.data_sources_changed]
## when they differ from the ones held. [method data_sources] merges them with the terrain's.
func set_context_data_sources(entries: Array[Dictionary]) -> void:
	if entries == _context_data_sources:
		return
	var copy: Array[Dictionary] = []
	for entry: Dictionary in entries:
		copy.append(entry.duplicate(true))
	_context_data_sources = copy
	EventBus.data_sources_changed.emit()


## The imagery warnings in view, as `imagery.tiles` gave them: plain sentences that name no source (T-136 Part C3).
func imagery_warnings() -> PackedStringArray:
	return _imagery_warnings


## Replaces the imagery warnings (called by [TerrainField]). Stores a copy, and emits [signal EventBus.data_sources_changed]
## only when the list changed.
func set_imagery_warnings(warnings: PackedStringArray) -> void:
	if warnings == _imagery_warnings:
		return
	_imagery_warnings = PackedStringArray(warnings)
	EventBus.data_sources_changed.emit()


## Coroutine. Replaces [method vehicle_catalogue] from `catalogue.vehicles`. Leaves the previous
## catalogue in place and emits [signal EventBus.backend_error] on failure rather than hanging.
func fetch_catalogue() -> void:
	var envelope := await Backend.request("catalogue.vehicles", {})
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return

	_catalogue.clear()
	for entry: Variant in envelope.result.get("vehicles", []):
		if entry is Dictionary:
			_catalogue.append(entry)
	EventBus.catalogue_ready.emit()


## Cached `TrainsetDTO` dictionary for `trainset_id`, or `null` when it has never been fetched or created.
## Use [method fetch_trainset] or [method create_trainset] to populate it.
func trainset(trainset_id: String) -> Variant:
	return _trainsets.get(trainset_id)


## Coroutine. Returns the cached `TrainsetDTO` dictionary for `trainset_id`, fetching it via `trainset.get`
## on a cache miss. Resolves to `null` and emits [signal EventBus.backend_error] on failure rather than
## hanging.
func fetch_trainset(trainset_id: String) -> Variant:
	if _trainsets.has(trainset_id):
		return _trainsets[trainset_id]

	var envelope := await Backend.request("trainset.get", {"trainset_id": trainset_id})
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return null

	_trainsets[trainset_id] = envelope.result
	EventBus.trainset_ready.emit(trainset_id)
	return envelope.result


## Coroutine. Creates a new trainset from catalogue entry `spec_key` via `trainset.create` (`units` repeats
## the whole spec back to back; `name` overrides the default), caching and returning the resulting
## `TrainsetDTO` dictionary. Resolves to `null` and emits [signal EventBus.backend_error] on failure rather
## than hanging.
func create_trainset(spec_key: String, units: int = 1, name: String = "") -> Variant:
	var envelope := await Backend.request(
		"trainset.create", {"spec_key": spec_key, "units": units, "name": name}
	)
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return null

	var trainset_id := str(envelope.result.get("trainset_id", ""))
	_trainsets[trainset_id] = envelope.result
	EventBus.trainset_ready.emit(trainset_id)
	return envelope.result


## Coroutine. Paints a trainset's cars in `livery` via `trainset.set_livery` (T-310), an undoable change; "" gives each car the usual livery
## of its look. False, with [signal EventBus.backend_error], when the backend refuses it.
func set_livery(trainset_id: String, livery: String) -> bool:
	var envelope := await Backend.request("trainset.set_livery", {"trainset_id": trainset_id, "livery": livery})
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return false
	_trainsets[trainset_id] = envelope.result
	EventBus.trainset_ready.emit(trainset_id)
	return true


## Coroutine. `alignment.ground_profile` (T-137 B) at `spacing_m` for one alignment: the ground line, cut and fill per
## station and the volumes, as a dictionary of the result's fields (`terrain_revision`, `template`, `source_names`,
## `attributions`, `no_ground_spans`, ...) plus the decoded blobs: `station`, `rail_h`, `ground_h`, `cut_area` and `fill_area`
## as [PackedFloat64Array], `source` and `flags` as [PackedByteArray]. Cached by alignment and spacing until the project,
## the alignments or the terrain change. Resolves to `{}` and emits [signal EventBus.backend_error] on failure, and the
## sentence of that failure is then [method ground_profile_error]. `quiet` reports no failure: nobody asked for that profile (T-318).
func fetch_ground_profile(alignment_id: String, spacing_m: float = 10.0, quiet := false) -> Dictionary:
	var key := "%s|%s" % [alignment_id, str(spacing_m)]
	if _ground_profiles.has(key):
		return _ground_profiles[key]

	var generation := _ground_profile_generation
	var envelope := await _ground_profile_request({"alignment_id": alignment_id, "spacing_m": spacing_m})
	if envelope.type != "res" and quiet:
		return {}
	if envelope.type != "res":
		var message := Messages.of_error(envelope.error)
		_ground_profile_error = message
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), message)
		return {}

	_ground_profile_error = ""
	var profile := _decode_ground_profile(envelope)
	if generation == _ground_profile_generation:
		_ground_profiles[key] = profile
	return profile


## Forgets the cached ground profiles of `alignment_id` (T-195): its structures changed without a change to the design itself, so
## the next [method fetch_ground_profile] reads it again.
func forget_ground_profile(alignment_id: String) -> void:
	var dropped := false
	for key: String in _ground_profiles.keys():
		if key.begins_with(alignment_id + "|"):
			_ground_profiles.erase(key)
			dropped = true
	if dropped:
		_ground_profile_generation += 1


## The sentence of the last failed [method fetch_ground_profile], or "" after a success.
func ground_profile_error() -> String:
	return _ground_profile_error


## Test seam (T-137 B): see [member _ground_profile_override]. An invalid Callable restores the backend.
func set_ground_profile_request_override(override: Callable) -> void:
	_ground_profile_override = override


func _ground_profile_request(params: Dictionary) -> IpcEnvelope:
	if _ground_profile_override.is_valid():
		var replaced: Variant = await _ground_profile_override.call(params)
		if replaced is IpcEnvelope:
			return replaced
	return await Backend.request("alignment.ground_profile", params)


func _decode_ground_profile(envelope: IpcEnvelope) -> Dictionary:
	var profile: Dictionary = envelope.result.duplicate(true)
	for blob_name: String in ["station", "rail_h", "ground_h", "cut_area", "fill_area"]:
		profile[blob_name] = envelope.blobs.get(blob_name, PackedFloat64Array())
	profile["source"] = envelope.blobs.get("source", PackedByteArray())
	profile["flags"] = envelope.blobs.get("flags", PackedByteArray())
	return profile


func _clear_ground_profiles() -> void:
	_ground_profiles.clear()
	_ground_profile_generation += 1


func _on_ground_profile_sources_changed(kind: String) -> void:
	if kind == "terrain":
		_clear_ground_profiles()


## Coroutine. Imports a `.coypu` archive (its LandXML alignment(s), kinematics runs and stops) into the
## current project, replacing [method alignments] and [method runs]. `params` adds to `{"path": path}` (T-137 B:
## `profile_idealised`). Returns `false` and emits [signal EventBus.backend_error] on failure rather than hanging.
## It runs as a job (T-163 Part B): `params.job_id`, or a new id, names it for [method cancel_job]; a cancelled import
## returns `false` and reports nothing, since the user asked for it.
func import_coypu(path: String, params: Dictionary = {}) -> bool:
	var request := params.duplicate()
	request["path"] = path
	if not request.has("job_id"):
		request["job_id"] = new_job_id()
	var envelope := await Backend.request("import.coypu", request)
	if envelope.type != "res":
		if not Backend.is_cancelled(envelope):
			EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return false
	set_import_coypu_result(envelope.result)
	return true


## Coroutine. `kinematics.compute` of `alignment_id` (T-170 B2): the shared engines run on it, with the project's vehicles, as a job
## named `job_id` that [method cancel_job] stops. `choices` adds the compute's choices (T-255): `vehicle_ids`, `tiers`, `pattern` and
## `directions`; an absent one is the backend's default. On success the archive's scenarios and then the runs are read again
## ([method fetch_scenarios], [method fetch_runs]), so the computed runs reach the picker with their scenario cells. Returns the reply:
## the caller shows its outcome, and a cancelled or failed compute changes no run.
func compute_runs(alignment_id: String, job_id: String, choices: Dictionary = {}) -> IpcEnvelope:
	var started := _project_id
	var params := {"alignment_id": alignment_id, "job_id": job_id}
	params.merge(choices, true)
	var envelope := await Backend.request("kinematics.compute", params, COMPUTE_TIMEOUT_SEC)
	if envelope.type == "res" and _project_id == started:
		await fetch_scenarios(alignment_id)
		await fetch_runs()
	return envelope


## Coroutine. `coypu.scenarios` of `alignment_id` (T-255): the cells of the archive's scenario matrix with the computed runs that match
## them, and the vehicles and tiers a compute chooses from. Keeps the result for [method scenarios] and returns it; an empty dictionary
## when the read failed, with the reply's sentence under `error`.
func fetch_scenarios(alignment_id: String) -> Dictionary:
	var started := _project_id
	var envelope := await Backend.request("coypu.scenarios", {"alignment_id": alignment_id})
	if envelope.type != "res":
		return {"error": Messages.of_error(envelope.error)}
	if _project_id == started:
		_scenarios[alignment_id] = envelope.result
	return envelope.result


## The last [method fetch_scenarios] result of `alignment_id`, or an empty dictionary.
func scenarios(alignment_id: String) -> Dictionary:
	return _scenarios.get(alignment_id, {})


## The scenario cell whose computed run is `run_id` (T-255), from the kept [method scenarios]; an empty dictionary when none names it.
func scenario_cell(run_id: String) -> Dictionary:
	if run_id.is_empty():
		return {}
	for result: Variant in _scenarios.values():
		for cell: Variant in (result as Dictionary).get("cells", []):
			if cell is Dictionary and (cell as Dictionary).get("run_id") is String and String((cell as Dictionary)["run_id"]) == run_id:
				return cell
	return {}


## Test seam: puts `result` as the kept `coypu.scenarios` of `alignment_id`, as [method fetch_scenarios] would.
func set_scenarios(alignment_id: String, result: Dictionary) -> void:
	if result.is_empty():
		_scenarios.erase(alignment_id)
	else:
		_scenarios[alignment_id] = result


## A new `job_id` for a long request (T-163 Part B); see [method Backend.new_job_id].
func new_job_id() -> String:
	return Backend.new_job_id()


## Coroutine. Cancels the request sent under [param job_id] (T-163 Part B); see [method Backend.cancel_job].
func cancel_job(job_id: String) -> IpcEnvelope:
	return await Backend.cancel_job(job_id)


## Takes the alignments and runs of an `import.coypu` result (`ImportCoypuResult`) into the mirror and emits the signals
## that wire them. Shared by [method import_coypu] and the File group's Open COYPU run (T-145 B).
func set_import_coypu_result(result: Dictionary) -> void:
	_alignments.clear()
	for entry: Variant in result.get("alignments", []):
		if entry is Dictionary:
			_alignments.append(entry)
	_runs.clear()
	for entry: Variant in result.get("runs", []):
		if entry is Dictionary:
			_runs.append(entry)

	EventBus.alignments_changed.emit()
	EventBus.runs_changed.emit()


## A `project.state` event from the backend (ADR 0003): the title and the unsaved-changes marker follow it. A change another
## connection made (`by_you` false, F70) also brings the panes up to date. Another project (another id, or another epoch) is
## switched to, as on open; the same project is read again, once per frame. A save of the same project (F72) moves the title and
## the path only, and shows [constant tr("An assistant saved the project.")]: to a new path, or to its own path when the unsaved flag clears. An event without `by_you` (an older backend) is taken as
## this app's own. The epoch of each event is kept for the next one.
func _on_backend_event(envelope: IpcEnvelope) -> void:
	if envelope.method != "project.state":
		return
	var replaced := _replaces_project(envelope.result)
	var saved := _saves_project(envelope.result)
	set_project_state(envelope.result)
	if envelope.result.has("epoch"):
		_epoch = int(envelope.result["epoch"])
	if bool(envelope.result.get("by_you", true)):
		return
	if replaced:
		_save_noted = false
		_queue_switch()
	elif saved:
		_save_noted = true
		EventBus.status_message.emit(tr("An assistant saved the project."))
	else:
		_save_noted = false
		_refresh_quiet = false
		_refresh_foreign = true
		_queue_refresh()


## A `document.changed` event (T-166 B1): the revision moves, and the panes read again what the change named. The entities it
## names lose their cached tables and trainsets, the sources their cached details, and the mirror is read again through the
## requests the panels already use ([method refresh_mirror]). The refresh is quiet: an undo or redo shows its own note. A change
## made by this connection's own command arrives here too, so its panes follow it.
func _on_document_changed(change: Dictionary) -> void:
	_document_revision = int(change.get("revision", _document_revision))
	# A command such as section.assign changes a design and not its summary, so no reader asks for the dropped table (F404).
	var again := {}
	for key in ["added", "changed", "removed"]:
		for entity_id: Variant in change.get(key, []):
			var id := String(entity_id)
			if key == "changed" and _alignment_tables.has(id):
				again[id] = float(_alignment_tables[id]["spacing_m"])
			var repainted: bool = key == "changed" and _trainsets.has(id)
			_drop_entity_caches(id)
			if repainted:  # an undone livery (T-310): the trains that show it are painted once it is read again
				fetch_trainset.call_deferred(id)
	for id: String in again:
		_request_alignment_table(id, again[id], true)
	if not (change.get("sources", []) as Array).is_empty() or bool(change.get("full", false)):
		_clear_source_details()
	if bool(change.get("full", false)):
		_clear_ground_profiles()
	_refresh_quiet = true
	if not bool(change.get("own", false)):
		_refresh_foreign = true
	_queue_refresh()


## The base point moved within the same project (T-166 B2: an own undo or redo of the import that set it): every cached table
## holds positions relative to the old base point, so the alignment, run and track-mesh tables go and are fetched again by the
## scene, which listens to the same signal. Connected before any scene node, so the caches are gone when the scene refetches.
func _on_base_point_changed(_easting: float, _northing: float, _height: float) -> void:
	_drop_alignment_tables()
	_run_tables.clear()
	_track_mesh_pages.clear()
	_track_mesh_chunk_lists.clear()


## Drops what the cache keeps of one entity: its alignment, run and track-mesh tables, its trainset (T-166 B1), the tables of the runs on
## it, whose cant deficiency is that of its curves and cant (T-328), and its ground
## profiles (T-175: a VPI edit changes a design's rail heights without changing its summary, so nothing else would drop them).
func _drop_entity_caches(entity_id: String) -> void:
	if _alignment_tables.erase(entity_id) or not _table_requests.is_empty():
		_table_changes[entity_id] = int(_table_changes.get(entity_id, 0)) + 1
	_run_tables.erase(entity_id)
	for summary in _runs:
		if summary.get("alignment_id") == entity_id:
			_run_tables.erase(summary.get("run_id"))
	_trainsets.erase(entity_id)
	_track_mesh_pages.erase(entity_id)
	_track_mesh_chunk_lists.erase(entity_id)
	var dropped := false
	for key: String in _ground_profiles.keys():
		if key.begins_with(entity_id + "|"):
			_ground_profiles.erase(key)
			dropped = true
	if dropped:
		_ground_profile_generation += 1


## The document's revision as the last `document.changed` event or history step gave it (T-166 B1).
func document_revision() -> int:
	return _document_revision


## Coroutine. `history.undo` (T-166 B1): undoes the last change. Returns true when it applied; the panes follow the
## `document.changed` event that the undo sends. With nothing to undo, the reason goes to [signal EventBus.status_message] and
## the result is false; any other error goes to [signal EventBus.backend_error].
func undo() -> bool:
	return await _history_step("history.undo", tr("Undid the last change."))


## Coroutine. `history.redo` (T-166 B1): re-applies the entry after the cursor. Returns true when it applied, with the same
## reporting as [method undo].
func redo() -> bool:
	return await _history_step("history.redo", tr("Redid the change."))


func _history_step(method: String, done_text: String) -> bool:
	var envelope := await Backend.request(method, {})
	if envelope.type != "res":
		if String(envelope.error.get("code", "")) == "E_BAD_PARAMS":
			EventBus.status_message.emit(Messages.of_error(envelope.error))  # nothing to do, or an untracked entry
		else:
			EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return false
	_document_revision = int(envelope.result.get("revision", _document_revision))
	EventBus.status_message.emit(done_text)
	return true


# --- the history list, variants, stages and design objects (T-182) ---------------------------------------------------

## Test seam (T-182): see [member _design_request_override]. An invalid Callable restores the backend.
func set_design_request_override(override: Callable) -> void:
	_design_request_override = override


## Coroutine. One request of the history, variant, stage or design-object methods, through the seam. The reply is returned as it
## came: the caller shows a refusal where the user acted, by its code or key, never by its English.
func design_request(method: String, params: Dictionary = {}) -> IpcEnvelope:
	if _design_request_override.is_valid():
		var replaced: Variant = await _design_request_override.call(method, params)
		if replaced is IpcEnvelope:
			return replaced
	return await Backend.request(method, params)


## Coroutine. `history.list` (T-182): the page of entries before `before_seq`, or the latest page when it is negative.
func history_list(before_seq: int = -1, limit: int = HISTORY_PAGE) -> IpcEnvelope:
	var params := {"limit": limit}
	if before_seq >= 0:
		params["before_seq"] = before_seq
	return await design_request("history.list", params)


## Coroutine. `history.goto` (T-182): undoes or redoes until `seq` is the last applied entry, in one request. The panes follow the one
## `document.changed` it sends. The reply is returned, so a refusal (`E_HISTORY_BLOCKED`) is shown where the user asked.
func history_goto(seq: int) -> IpcEnvelope:
	var envelope := await design_request("history.goto", {"seq": seq})
	if envelope.type == "res":
		_document_revision = int(envelope.result.get("revision", _document_revision))
	return envelope


## The project's variants as `VariantDTO` dictionaries, in the backend's order, as the last `variant.list` gave them.
func variants() -> Array[Dictionary]:
	return _variants


## The id of the variant this session edits in, or "" before the first listing.
func active_variant_id() -> String:
	return _active_variant


## The name of the variant this session edits in, or "" before the first listing.
func active_variant_name() -> String:
	return String(variant_by_id(_active_variant).get("name", ""))


## The listed variant with `variant_id`, or an empty Dictionary.
func variant_by_id(variant_id: String) -> Dictionary:
	for variant: Dictionary in _variants:
		if String(variant.get("id", "")) == variant_id:
			return variant
	return {}


## Coroutine. `variant.list` (T-182): the mirror takes the variants and the active one, and [signal EventBus.variants_changed] is
## emitted. A failure keeps the mirror and is silent: the status bar's variant label stays as it was. Returns true when it listed.
func fetch_variants() -> bool:
	var started := _project_id
	var generation := _variants_generation
	var envelope := await design_request("variant.list", {})
	if envelope.type != "res" or started != _project_id or generation != _variants_generation:
		return false
	_variants.clear()
	for variant: Variant in envelope.result.get("variants", []):
		if variant is Dictionary:
			_variants.append(variant)
	_active_variant = String(envelope.result.get("active", ""))
	EventBus.variants_changed.emit()
	return true


## Coroutine. `variant.activate` (T-182): the session edits in `variant_id` from now on. The document views are read again as after
## an open ([method refresh_mirror]: the alignments, which hold the variant's designs, the runs and the sources), but the camera, the
## clock and the view are kept. Returns the reply; on a refusal nothing moves.
func activate_variant(variant_id: String) -> IpcEnvelope:
	var envelope := await design_request("variant.activate", {"id": variant_id})
	if envelope.type != "res":
		return envelope
	_variants_generation += 1
	_active_variant = String(envelope.result.get("id", variant_id))
	EventBus.variants_changed.emit()
	_refresh_quiet = true
	await refresh_mirror()
	return envelope


## A `session.variant_changed` event (T-182): another connection, or this one, moved the session's variant. A move the mirror
## already holds is ignored; another one reads the views again, as [method activate_variant] does.
func _on_variant_event(envelope: IpcEnvelope) -> void:
	if envelope.method != "session.variant_changed":
		return
	var variant_id := String(envelope.result.get("variant_id", ""))
	if variant_id.is_empty() or variant_id == _active_variant:
		return
	_variants_generation += 1
	_active_variant = variant_id
	EventBus.variants_changed.emit()
	_refresh_quiet = true
	_queue_refresh()


## A document change that is not itemised (a variant or a stage row, T-167) lists the variants again, once per frame.
func _on_document_changed_variants(change: Dictionary) -> void:
	if bool(change.get("full", false)):
		_queue_variants()


func _on_project_changed_variants() -> void:
	_variants.clear()
	_active_variant = ""
	_variants_generation += 1
	EventBus.variants_changed.emit()
	_queue_variants()


func _queue_variants() -> void:
	if _variants_queued:
		return
	_variants_queued = true
	_run_queued_variants.call_deferred()


func _run_queued_variants() -> void:
	_variants_queued = false
	if not _project_id.is_empty():
		await fetch_variants()


## Coroutine. A command on the variants (`variant.create`, `variant.rename`, `variant.set_note`, `variant.set_preferred` or
## `variant.delete`): each is one history entry. On success the variants are listed again before the reply is returned.
func variant_command(method: String, params: Dictionary) -> IpcEnvelope:
	var envelope := await design_request(method, params)
	if envelope.type == "res":
		_variants_generation += 1
		await fetch_variants()
	return envelope


## Whether a `project.state` names another project than the mirror's (F70, F72): another id, or another epoch, which a completed
## `project.open` or `project.new` raises. An event without `epoch` (an older backend) is judged by its path, as a copy of the same
## file opened is. Read before the state is set, which replaces the mirror's path.
func _replaces_project(state: Dictionary) -> bool:
	if String(state.get("project_id", "")) != _project_id:
		return true
	if state.has("epoch"):
		return int(state["epoch"]) != _epoch
	return state.get("path") != _project_state.get("path")


## Whether a `project.state` is a save of the mirror's project (F72): the same id and epoch, at a new path, or at the same path
## with the unsaved-changes flag cleared. Only `project.save` clears the flag without raising the epoch. Read before the state
## is set.
func _saves_project(state: Dictionary) -> bool:
	if not state.has("epoch") or _replaces_project(state):
		return false
	var new_path: bool = state.get("path") != _project_state.get("path")
	var cleared := bool(_project_state.get("dirty", false)) and not bool(state.get("dirty", false))
	return new_path or cleared


func _queue_refresh() -> void:
	if _refresh_queued:
		return
	_refresh_queued = true
	_run_queued_refresh.call_deferred()


func _run_queued_refresh() -> void:
	_refresh_queued = false
	await refresh_mirror()


## Announces, once per frame, that another project replaced the backend's (F70): the File group reloads the scene to mirror it.
func _queue_switch() -> void:
	if _switch_queued:
		return
	_switch_queued = true
	_run_queued_switch.call_deferred()


func _run_queued_switch() -> void:
	_switch_queued = false
	EventBus.project_switched_elsewhere.emit()


## Coroutine (F70). Reads the project again after a joined connection changed it, the project's id unchanged. The mirror takes
## the new project state and alignments; each list that changed is told to its panes: the alignments
## ([signal EventBus.alignments_changed]), the runs and the sources ([signal EventBus.source_list_changed], which the terrain
## relists on). Ground profiles go when the sources changed. The view, the camera and the clock are left alone, and the selection
## goes only when its object is gone. A base point that moved is a switch instead: the terrain is placed against it. Each await is
## followed by a check that the project is still the one read, so a late reply never writes into another project. A refresh that
## completes shows [constant tr("An assistant changed the project.")] once, or [constant tr("An assistant saved the project.")] when an assistant saved meanwhile (F72).
func refresh_mirror() -> void:
	var quiet := _refresh_quiet  # read once: an early return must not leave the next refresh quiet (T-166 B1)
	_refresh_quiet = false
	var foreign := _refresh_foreign
	_refresh_foreign = false
	var started := _project_id
	var got := await _mirror_request("project.get", {})
	if _project_id != started:
		return  # the project was replaced meanwhile: its own `project.state` reloads the shell
	if got.type != "res":
		var code := String(got.error.get("code", "E_INTERNAL"))
		if code != "E_NO_PROJECT" and code != "E_NO_SESSION":
			EventBus.backend_error.emit(code, Messages.of_error(got.error))
		return
	if String(got.result.get("project_id", "")) != started:
		return
	if foreign and got.result.get("base_point") != _project_info.get("base_point"):
		_queue_switch()
		return
	var alignments_before := _alignments.duplicate(true)
	var sources_before := _sources.duplicate(true)
	_mirror_project(got.result)
	if _alignments != alignments_before:
		EventBus.alignments_changed.emit()
	await fetch_runs()
	if _project_id != started:
		return
	await _fetch_sources(false)
	if _project_id != started:
		return
	if _sources != sources_before:
		_clear_ground_profiles()
	if not quiet:
		EventBus.status_message.emit(tr("An assistant saved the project.") if _save_noted else tr("An assistant changed the project."))
	_save_noted = false


## Test seam (F70): see [member _mirror_request_override]. An invalid Callable restores the backend.
func set_mirror_request_override(override: Callable) -> void:
	_mirror_request_override = override


func _mirror_request(method: String, params: Dictionary) -> IpcEnvelope:
	if _mirror_request_override.is_valid():
		var replaced: Variant = await _mirror_request_override.call(method, params)
		if replaced is IpcEnvelope:
			return replaced
	return await Backend.request(method, params)


## Clears every cache that belongs to one project (T-145 B): the alignment, run and trainset tables, the ground profiles, the
## data sources in view and the imagery warnings. The track-mesh pages go too. The project's warnings and runs are not caches:
## see [method replace_project] and [method fetch_runs].
func _clear_project_caches() -> void:
	_drop_project_caches()
	EventBus.data_sources_changed.emit()


## The clearing of [method _clear_project_caches] without its signal (see [method stage_project_switch]).
func _drop_project_caches() -> void:
	_drop_alignment_tables()
	_run_tables.clear()
	_trainsets.clear()
	_scenarios.clear()
	_track_mesh_pages.clear()
	_track_mesh_chunk_lists.clear()
	_clear_ground_profiles()
	_data_sources.clear()
	_context_data_sources.clear()
	_imagery_warnings = PackedStringArray()
	# A fetch in flight belongs to the project that was dropped, so its reply is dropped too (T-142).
	_sources_generation += 1
	_sources.clear()
	_clear_source_details()
	_selection.clear()


func _on_layer_changed(_layer_id: String) -> void:
	EventBus.layers_changed.emit()


## The project's sources (T-142) as `SourceSummary` dictionaries, in the order `source.list` gives them: terrain in precedence
## order, imagery finest first, other kinds in import order. Hidden and unavailable sources are in the list.
func sources() -> Array[Dictionary]:
	return _sources


## The one selected object of the client (T-142): the Layers panel writes it, the Inspector reads it.
func selection() -> SelectionState:
	return _selection


## The view's mode, quantity and scale (T-144). Emits `EventBus.view_changed` on every change.
func view() -> ViewState:
	return _view


## Test seam (T-142): see [member _source_request_override]. An invalid Callable restores the backend.
func set_source_request_override(override: Callable) -> void:
	_source_request_override = override


func _source_request(method: String, params: Dictionary) -> IpcEnvelope:
	if _source_request_override.is_valid():
		var replaced: Variant = await _source_request_override.call(method, params)
		if replaced is IpcEnvelope:
			return replaced
	return await Backend.request(method, params)


## Coroutine. `source.list` (T-142) into [method sources], which it replaces, and emits [signal EventBus.source_list_changed].
## A second fetch started while one is in flight supersedes it: the older reply is dropped. A project that is not open is not
## an error, and the list is then empty. Returns false on an error, which goes to [signal EventBus.backend_error].
func fetch_sources() -> bool:
	return await _fetch_sources(true)


## [method fetch_sources]. With `emit_unchanged` false, [signal EventBus.source_list_changed] is left out when the list is the
## same as before (F70: a refresh tells the terrain only of a change).
func _fetch_sources(emit_unchanged: bool) -> bool:
	_sources_generation += 1
	var generation := _sources_generation
	var envelope := await _source_request("source.list", {})
	if generation != _sources_generation:
		return true
	if envelope.type != "res":
		var code := String(envelope.error.get("code", "E_INTERNAL"))
		if code == "E_NO_PROJECT" or code == "E_NO_SESSION":
			_sources.clear()
			_after_sources_replaced()
			return true
		EventBus.backend_error.emit(code, Messages.of_error(envelope.error))
		return false
	var before := _sources.duplicate(true)
	_sources.clear()
	for entry: Variant in envelope.result.get("sources", []):
		if entry is Dictionary:
			_sources.append(entry)
	await _name_snapshot_providers()
	if generation != _sources_generation:
		return true
	if emit_unchanged or _sources != before:
		_after_sources_replaced()
	return true


## Coroutine (T-156 B2): each snapshot source (one with a `fetched_at`) gets the `provider_id` of its origin, so its row and the
## Inspector can name the provider its data came from. The origin is read through the detail cache; a source that is not a snapshot
## gets no key, and a source whose detail cannot be read keeps none.
func _name_snapshot_providers() -> void:
	var snapshots := PackedStringArray()
	for summary: Dictionary in _sources:
		if is_snapshot_summary(summary):
			snapshots.append(String(summary.get("id", "")))
	if snapshots.is_empty():
		return
	# The titles come from the catalogue, read once; a provider it does not list is named by its id (fix round 1, N2).
	if _provider_titles.is_empty():
		for info: Dictionary in await fetch_provider_catalogue():
			_provider_titles[String(info.get("provider_id", ""))] = String(info.get("title", ""))
	for source_id: String in snapshots:
		var detail: Dictionary = await fetch_source_detail(source_id)
		var origin: Variant = detail.get("origin")
		var index := _index_of_source(source_id)
		if index >= 0 and origin is Dictionary and (origin as Dictionary).has("provider_id"):
			var provider_id := String((origin as Dictionary).get("provider_id", ""))
			_sources[index]["provider_id"] = provider_id
			var title := String(_provider_titles.get(provider_id, ""))
			_sources[index]["provider_name"] = title if not title.is_empty() else provider_id


## Whether a source summary is a provider snapshot: it carries a `fetched_at` time (T-156 A2).
static func is_snapshot_summary(summary: Dictionary) -> bool:
	var fetched: Variant = summary.get("fetched_at")
	return fetched is String and not String(fetched).is_empty()


## Coroutine. `source.update` (T-142) with `fields`: any of name, attribution, licence, surface_model and shown. On success it
## replaces that source in [method sources] with the returned summary and emits [signal EventBus.source_list_changed]. When
## `fields` holds `shown` or `surface_model`, it also emits [signal EventBus.sources_changed] with the source's kind, so the
## terrain relists and the ground profiles clear. Returns the summary, or null on an error, which goes to
## [signal EventBus.backend_error].
func update_source(source_id: String, fields: Dictionary) -> Variant:
	var params := fields.duplicate()
	params["source_id"] = source_id
	var envelope := await _source_request("source.update", params)
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return null
	var summary: Dictionary = envelope.result.duplicate(true)
	var index := _index_of_source(source_id)
	if index >= 0:
		_sources[index] = summary
	EventBus.source_list_changed.emit()
	if fields.has("shown") or fields.has("surface_model"):
		EventBus.sources_changed.emit(String(summary.get("kind", "")))
	return summary


## Coroutine. `source.remove` (T-142): drops the source from [method sources] and clears the selection when it named the
## source. Then it emits [signal EventBus.source_list_changed] and [signal EventBus.sources_changed] with the removed source's
## kind. Returns true, or false on an error, which goes to [signal EventBus.backend_error].
func remove_source(source_id: String) -> bool:
	var envelope := await _source_request("source.remove", {"source_id": source_id})
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return false
	var kind := String(envelope.result.get("kind", ""))
	var index := _index_of_source(source_id)
	if index >= 0:
		_sources.remove_at(index)
	if _selection.kind() == SelectionState.KIND_SOURCE and _selection.id() == source_id:
		_selection.clear()
	EventBus.source_list_changed.emit()
	EventBus.sources_changed.emit(kind)
	return true


## Coroutine. `alignment.update` (T-143) with `fields`: `name` and `profile_idealised`. On success it replaces that entry of
## [method alignments] with the returned summary and emits [signal EventBus.alignments_changed]. Returns the summary, or null on an
## error, which goes to [signal EventBus.backend_error].
func update_alignment(alignment_id: String, fields: Dictionary) -> Variant:
	var params := fields.duplicate()
	params["alignment_id"] = alignment_id
	var envelope := await _source_request("alignment.update", params)
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return null
	var summary: Dictionary = envelope.result.duplicate(true)
	for index in _alignments.size():
		if String(_alignments[index].get("alignment_id", "")) == alignment_id:
			_alignments[index] = summary
			break
	EventBus.alignments_changed.emit()
	return summary


## Coroutine. `source.get` (T-143): the `SourceDatasetDTO` as a Dictionary, cached per id until a `source_list_changed` or a
## project drop. Returns an empty Dictionary on an error, which goes to [signal EventBus.backend_error].
func fetch_source_detail(source_id: String) -> Dictionary:
	if _source_details.has(source_id):
		return _source_details[source_id]
	var generation := _source_detail_generation
	var envelope := await _source_request("source.get", {"source_id": source_id})
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return {}
	var detail: Dictionary = envelope.result.duplicate(true)
	if generation == _source_detail_generation:
		_source_details[source_id] = detail
	return detail


## Coroutine (T-156 B1): `source.changes` for `source_id`: the source's last change report (the wire's `ChangeReportWire`) as a
## Dictionary, or an empty Dictionary when it has none. An error goes to [signal EventBus.backend_error] and gives an empty one.
func fetch_source_changes(source_id: String) -> Dictionary:
	var envelope := await _source_request("source.changes", {"source_id": source_id})
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return {}
	var changes: Variant = envelope.result.get("changes")
	return (changes as Dictionary).duplicate(true) if changes is Dictionary else {}


## Coroutine (T-156 B2): `project.get` again, so [method project_warnings] holds the warnings the project has now. A re-import that repairs
## an unavailable source drops the warning that named it. [signal EventBus.project_warnings_changed] is emitted, so the Inspector is drawn
## again; the sources are not listed again (fix round 1, N3), so the terrain and the context fields do not re-read them. A failure keeps
## the warnings there were.
func refresh_project_warnings() -> void:
	var envelope := await _source_request("project.get", {})
	if envelope.type != "res":
		return
	var warnings := PackedStringArray()
	for warning: Variant in envelope.result.get("warnings", []):
		warnings.append(String(warning))
	_project_warnings = warnings
	EventBus.project_warnings_changed.emit()


## Coroutine (T-156 B2): the context and terrain providers `import.formats` lists, each with its `server` (the scheme and host it
## fetches from, "" for Overpass). An error goes to [signal EventBus.backend_error] and gives an empty list.
func fetch_provider_catalogue() -> Array[Dictionary]:
	var listed: Array[Dictionary] = []
	for entry: Dictionary in (await read_provider_catalogue())["providers"]:
		listed.append(entry)
	return listed


## Coroutine (T-156 B2, fix round 2): the provider catalogue and whether the backend answered it. `answered` is false when the call failed
## or timed out, so a provider missing from the list is told apart from a catalogue nobody could read. Returns
## `{"answered": bool, "providers": Array of Dictionary}`.
func read_provider_catalogue() -> Dictionary:
	var listed: Array = []
	var envelope := await _source_request("import.formats", {})
	if envelope.type != "res":
		EventBus.backend_error.emit(envelope.error.get("code", "E_INTERNAL"), Messages.of_error(envelope.error))
		return {"answered": false, "providers": listed}
	for entry: Variant in envelope.result.get("providers", []):
		if entry is Dictionary:
			listed.append((entry as Dictionary).duplicate(true))
	return {"answered": true, "providers": listed}


## The snapshot date of a provider source (T-156 B2): `{"name": "OSM", "date": "2026-12-06", "time": "14:03"}`, the provider's short name,
## and the UTC date and time its newest response was fetched at. Empty when the source is not a snapshot, or its `fetched_at` is not an
## ISO 8601 UTC time the client can read: the time is untrusted input, and a bad one shows nothing.
static func snapshot_parts(source: Dictionary) -> Dictionary:
	var provider_id := String(source.get("provider_id", ""))
	var fetched: Variant = source.get("fetched_at")
	if provider_id.is_empty() or not fetched is String:
		return {}
	var found := RegEx.create_from_string(SNAPSHOT_TIME_PATTERN).search(String(fetched))
	if found == null:
		return {}
	var parts := [int(found.get_string(1)), int(found.get_string(2)), int(found.get_string(3)),
		int(found.get_string(4)), int(found.get_string(5)), int(found.get_string(6))]
	# A day that does not exist (the 30th of February) is refused rather than rolled over, before the engine's time conversion sees it.
	if not _is_calendar_time(parts):
		return {}
	return {
		"name": String(source.get("provider_name", provider_id)),
		"date": "%04d-%02d-%02d" % [parts[0], parts[1], parts[2]],
		"time": "%02d:%02d" % [parts[3], parts[4]],
	}


## Whether year, month, day, hour, minute and second form a real UTC time (T-156 B2): a month of 1 to 12, a day that month has (leap years
## included), and a time of day with no leap second.
static func _is_calendar_time(parts: Array) -> bool:
	var year: int = parts[0]
	var month: int = parts[1]
	var day: int = parts[2]
	if month < 1 or month > 12 or day < 1:
		return false
	var leap := (year % 4 == 0 and year % 100 != 0) or year % 400 == 0
	var days := [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
	if day > int(days[month - 1]):
		return false
	return int(parts[3]) <= 23 and int(parts[4]) <= 59 and int(parts[5]) <= 59


## The line a snapshot source's row and card show: "OSM data of 2026-12-06". Empty when [method snapshot_parts] gives nothing.
static func snapshot_date_text(source: Dictionary) -> String:
	var parts := snapshot_parts(source)
	if parts.is_empty():
		return ""
	return TranslationServer.translate("%s data of %s") % [String(parts["name"]), String(parts["date"])]


## The time of a snapshot, for a tooltip: "fetched at 14:03 UTC". Empty when [method snapshot_parts] gives nothing.
static func snapshot_time_text(source: Dictionary) -> String:
	var parts := snapshot_parts(source)
	if parts.is_empty():
		return ""
	return TranslationServer.translate("fetched at %s UTC") % String(parts["time"])


## Coroutine (T-156 B1): `context.overrides` for `source_id`, or for every source when it is "". The cache keeps them: the overrides of
## that source are replaced, or all of them are when `source_id` is empty. Returns the overrides the reply listed, or an empty array when
## the call fails (the failure is not reported: a project that is not open has none).
func fetch_overrides(source_id: String = "") -> Array[Dictionary]:
	var params := {} if source_id.is_empty() else {"source_id": source_id}
	var envelope := await _context_request("context.overrides", params)
	var listed: Array[Dictionary] = []
	if envelope.type != "res":
		if source_id.is_empty():
			_overrides.clear()
		return listed
	if source_id.is_empty():
		_overrides.clear()
	else:
		for object_id: Variant in _overrides.keys():
			if String((_overrides[object_id] as Dictionary).get("source_id", "")) == source_id:
				_overrides.erase(object_id)
	for entry: Variant in envelope.result.get("overrides", []):
		if entry is Dictionary:
			listed.append((entry as Dictionary).duplicate(true))
			_overrides[String((entry as Dictionary).get("object_id", ""))] = (entry as Dictionary).duplicate(true)
	return listed


## The user's override of one context object (T-156 B1), as the cache holds it: a Dictionary with `object_id`, `source_id`, `hidden`,
## `height_m` and `note`, or an empty Dictionary when the object has none.
func override_of(object_id: String) -> Dictionary:
	return _overrides.get(object_id, {})


## The cached overrides of one source (T-156 B1), in no particular order.
func overrides_of_source(source_id: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for entry: Variant in _overrides.values():
		if String((entry as Dictionary).get("source_id", "")) == source_id:
			found.append(entry)
	return found


## Coroutine (T-156 B1): `context.override` with the object's whole state, so every field is sent: `hidden`, `height_m` (null for none)
## and `note`. The defaults of all three clear the override. On success the cache takes the answer, and a `sources_changed` of the
## object's `kind` relists its tiles; the result is `{"override": <the DTO or null>}`. A failure is `{"error": code, "message": text}`, and
## the caller shows the message: it is not sent to [signal EventBus.backend_error].
func set_context_override(object_id: String, kind: String, hidden: bool, height_m: Variant, note: String) -> Dictionary:
	var params := {"object_id": object_id, "hidden": hidden, "height_m": null if height_m == null else float(height_m), "note": note}
	var envelope := await _context_request("context.override", params)
	if envelope.type != "res":
		return {"error": envelope.error.get("code", "E_INTERNAL"), "message": Messages.of_error(envelope.error), "key": String(envelope.error.get("key", "")), "args": envelope.error.get("args", {})}
	var override: Variant = envelope.result.get("override")
	if override is Dictionary:
		_overrides[object_id] = (override as Dictionary).duplicate(true)
	else:
		_overrides.erase(object_id)
	EventBus.sources_changed.emit(kind)
	return {"override": (override as Dictionary).duplicate(true) if override is Dictionary else null}


## The ODbL note that a save or an export shows once per session (T-154 C).
func odbl_note() -> String:
	return tr("This project holds OpenStreetMap data (ODbL 1.0): if you share it, that part stays under the ODbL.")


## Coroutine (T-154 C): true once per session, the first time the project holds an OpenStreetMap source, so a save or an export
## says the ODbL note once. The sources' provenance comes from [method fetch_source_detail], cached per id. A project with no such
## source is not marked, so a later save that holds one still says it.
func odbl_note_due() -> bool:
	if _odbl_noted or _odbl_checking:
		return false
	_odbl_checking = true
	for source in sources():
		var detail := await fetch_source_detail(String(source.get("id", "")))
		var origin: Variant = detail.get("origin")
		if origin is Dictionary and String((origin as Dictionary).get("provider_id", "")) == OSM_PROVIDER_ID:
			_odbl_checking = false
			_odbl_noted = true
			return true
	_odbl_checking = false
	return false


func _clear_source_details() -> void:
	_source_details.clear()
	_source_detail_generation += 1


func _index_of_source(source_id: String) -> int:
	for index in _sources.size():
		if String(_sources[index].get("id", "")) == source_id:
			return index
	return -1


## After a listing: a selected source that is no longer listed is cleared (T-142).
func _after_sources_replaced() -> void:
	if _selection.kind() == SelectionState.KIND_SOURCE and _index_of_source(_selection.id()) < 0:
		_selection.clear()
	EventBus.source_list_changed.emit()


func _on_project_changed_selection() -> void:
	_selection.clear()
	fetch_sources()
	fetch_overrides()


func _on_alignments_changed_selection() -> void:
	if _selection.kind() != SelectionState.KIND_ALIGNMENT:
		return
	for alignment: Dictionary in _alignments:
		if String(alignment.get("alignment_id", "")) == _selection.id():
			return
	_selection.clear()


func _on_selection_changed() -> void:
	if _selection.kind() != SelectionState.KIND_CONTEXT or _selection.id() != String(_context_object.get("id", "")):
		_context_object = {}
	EventBus.selection_changed.emit()


func _on_view_changed() -> void:
	EventBus.view_changed.emit()


func _on_sources_changed_fetch(_kind: String) -> void:
	fetch_sources()


func _on_backend_state_changed(state: Backend.State) -> void:
	if state == Backend.State.READY:
		fetch_sources()

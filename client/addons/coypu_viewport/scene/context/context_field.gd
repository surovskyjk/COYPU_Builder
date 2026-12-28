class_name ContextField
extends Node3D
## The context scene (T-155, Part A and the review's decisions): streams the backend's context tiles around the active camera
## (`context.tiles` and `context.mesh`), draws them as one layer per kind, and tints the object the picker selected.
##
## Division of labour, as in [TerrainField] (ADR 0007: no RPC from `_process`):
## - `_process` selects the listed tiles within [constant CONTEXT_RANGE_M] of the camera, nearest first, at most [constant
##   MAX_CONTEXT_TILES] of each kind. It queues the ones it lacks, never for a hidden kind, attaches up to [constant ATTACH_PER_FRAME]
##   finished jobs, frees the least recently used tiles of a kind beyond the cap and shows the selected tiles of the shown kinds. It
##   sends no request.
## - A listing coroutine lists `context.tiles` when asked. Two fetch lanes request `context.mesh` for the queue, so at most
##   [constant MAX_REQUESTS] are in flight. `E_BUSY` and `E_TIMEOUT` wait out an exponential backoff.
## - A finished reply goes to a `WorkerThreadPool` task ([method ContextTile.build_job]); the `ArrayMesh`es and the nodes are made
##   on the main thread when the field attaches the tile.
## - A dense models tile is answered in parts (T-246): the first answer gives `parts`, the lane asks for the others one by one, and the
##   worker task merges them ([method merge_parts]) into the one tile they make, so a pick sees one tile as it would unsplit.
##
## The listing gives each tile its origin, edge and digest (`ContextTileInfo`, the backend's fingerprint of the tile's mesh). A tile is
## refetched only when its digest differs from the one it was drawn with, so a re-list that changes one source fetches only the tiles
## of that source. A tile of an older revision stays on screen until its replacement attaches. A (tile, kind) the backend refuses
## (`E_BAD_PARAMS`) is marked refused and is not requested again until the next listing.
##
## Picking is in [ContextPicker]: it selects the object under a click, and the field tints the selected object's tile.
##
## Layers: one layer per kind in `Session.layers()` ([constant KINDS]), defined here. A hidden kind's tiles are not drawn and are
## not requested.
##
## The look (T-245): [ViewLook] decides, from the view's look and mode, whether the tiles take the opaque variant of their materials
## (so the buildings and trees cast shadows) and whether they draw the woodlands' extra tree set. The field applies that choice to every
## attached tile and to each tile as it attaches, on every view change. A switch sends no request and adds or removes no node.

const KINDS: Array[String] = ["buildings", "vegetation", "water", "models"]
const CONTEXT_TITLES := {"buildings": "Buildings", "vegetation": "Vegetation", "water": "Water", "models": "Models"}
## The status-bar sentence while an attached woodland is drawn with fewer trees than it has (T-155 Part B, launch note 4).
static func thinned_message() -> String:
	return TranslationServer.translate("Some trees are not drawn: a tile's tree budget is full. A wider tree spacing at import uses fewer trees, so all of them fit.")
## The attribution of an OpenStreetMap source (T-155 Part C). A source is OpenStreetMap when its `format_id` is [constant OSM_FORMAT_ID]. The
## link is this constant and nothing else: a link never comes from source data, a licence or the backend.
const OSM_FORMAT_ID := "osm-xml"
const OSM_COPYRIGHT_URL := "https://www.openstreetmap.org/copyright"
const CONTEXT_RANGE_M := 2500.0
const ATTACH_PER_FRAME := 2
## The trees' detail levels follow the camera once in this many frames (T-277).
const LEVEL_EVERY_FRAMES := 6
const MAX_CONTEXT_TILES := 96
const MAX_REQUESTS := 2
const BUSY_BACKOFF_START_SEC := 0.1
const BUSY_BACKOFF_MAX_SEC := 2.0
## The most parts a tile is asked for (T-246): a 512 m tile of 20 000 products takes two; a reply that claims more is cut here.
const MAX_PARTS := 64
const IDLE_POLL_SEC := 0.05

## The tiles the field may attach at once, per kind (a test lowers it).
var max_tiles := MAX_CONTEXT_TILES
## The range of the selection in metres (a test changes it).
var range_m := CONTEXT_RANGE_M

var _camera: Camera3D
var _listed: Dictionary = {}          # key Vector3i(kind index, tx, ty) -> {origin, edge_m, digest}, from the last listing
var _revision := -1                   # the listing revision, -1 before the first listing
var _terrain_revision := -1           # the terrain revision the context was last listed against
var _tiles: Dictionary = {}           # key -> ContextTile, attached
var _last_used: Dictionary = {}       # key -> frame of the last selection that wanted it; the keys are the attached tiles
var _selected: Dictionary = {}        # key -> true for the tiles the selection wants this frame
var _pending: Dictionary = {}         # key -> true from the request until attached or dropped
var _refused: Dictionary = {}         # key -> true after a refusal or a failure, until the next listing
var _status_shown := ""               # the status-bar message the field last sent: the refusals, the thinned woods, or "" for none
var _request_queue: Array[Vector3i] = []
var _ready_queue: Array = []          # finished jobs, in completion order, waiting to attach
var _jobs: Dictionary = {}            # WorkerThreadPool task id -> job, until the task completes
var _highlighted := false             # a picked object's tile is tinted
var _highlight_key := Vector3i.ZERO
var _highlight_id := ""               # the picked object's id: a replaced tile is tinted by it, not by a row index (T-156 B1, D3)
var _relist_wanted := true
var _listing := false
var _busy_streak := 0
var _frame := 0
var _closing := false
var _picker: ContextPicker
var _occlusion: TerrainOcclusion  # T-262: the terrain's part in a click, kept for the picker's Callable
var _sources_dirty := false           # the attached sources changed: the attribution is published again on the next frame
## The object a fly-to selects once its tile loads (T-156 B1): {"id", "waited", "timeout"}, or empty when nothing waits.
var _select_wait: Dictionary = {}
var _refresh_elapsed_s := 0.0
const SELECTION_REFRESH_S := 0.25
var _opaque := false                  # T-245: the tiles take the opaque variant of their materials
var _extra_trees := false             # T-245: the tiles draw the extra tree set


## Backoff before the retry after the `streak`-th consecutive `E_BUSY`: 0.1 s, doubling, capped at 2 s.
## The attribution line of an OpenStreetMap source (T-155 Part C).
static func osm_attribution() -> String:
	return TranslationServer.translate("© OpenStreetMap contributors")


static func busy_backoff_sec(streak: int) -> float:
	return minf(BUSY_BACKOFF_MAX_SEC, BUSY_BACKOFF_START_SEC * pow(2.0, streak))


## The key of a tile: its kind's index in [constant KINDS], then its grid indices.
static func key_of(kind: String, tx: int, ty: int) -> Vector3i:
	return Vector3i(KINDS.find(kind), tx, ty)


static func kind_of(key: Vector3i) -> String:
	return KINDS[key.x]


## The status-bar sentence for `count` refused building tiles (T-155 review, decision 9).
static func refusal_message(count: int) -> String:
	return TranslationServer.translate_plural(
		"Some buildings could not be shown: %s tile is too dense or took too long to build. Import a smaller area or fewer sources.",
		"Some buildings could not be shown: %s tiles are too dense or took too long to build. Import a smaller area or fewer sources.", count
	) % Fmt.count(count)


## The tiles of `listed` (key -> {origin, edge_m, digest, extent}) within `limit_m` metres of `camera`, nearest first, ties by key. The
## distance is to the tile's extent, the bounds of its members (T-155 Part B), or to its square when the listing gives none.
static func select_tiles(camera: Vector3, listed: Dictionary, limit_m: float) -> Array[Vector3i]:
	var found: Array = []
	for key: Vector3i in listed.keys():
		var tile: Dictionary = listed[key]
		var distance := distance_of(camera, tile)
		if distance <= limit_m:
			found.append([distance, key])
	found.sort_custom(func(a: Array, b: Array) -> bool: return _before(a, b))
	var selected: Array[Vector3i] = []
	for entry: Array in found:
		selected.append(entry[1])
	return selected


## The horizontal distance from `camera` to a listed tile: to its extent when the listing gives one, else to its square.
static func distance_of(camera: Vector3, tile: Dictionary) -> float:
	var extent: Array = tile.get("extent", [])
	if extent.size() == 4:
		return distance_to_extent(camera, extent)
	return TerrainLod.distance_to_tile(camera, float(tile["edge_m"]), tile["origin"])


## The horizontal distance from `camera` to the rectangle `extent` (min x, min z, max x, max z), zero inside it.
static func distance_to_extent(camera: Vector3, extent: Array) -> float:
	var dx := maxf(0.0, maxf(float(extent[0]) - camera.x, camera.x - float(extent[2])))
	var dz := maxf(0.0, maxf(float(extent[1]) - camera.z, camera.z - float(extent[3])))
	return sqrt(dx * dx + dz * dz)


## The `count` least recently used keys of `last_used` (key -> frame) that `keep` does not hold, oldest first, ties by key.
static func lru_victims(last_used: Dictionary, keep: Dictionary, count: int) -> Array[Vector3i]:
	var victims: Array[Vector3i] = []
	if count <= 0:
		return victims
	var candidates: Array = []
	for key: Vector3i in last_used.keys():
		if not keep.has(key):
			candidates.append([int(last_used[key]), key])
	candidates.sort_custom(func(a: Array, b: Array) -> bool: return _lru_before(a, b))
	for entry: Array in candidates:
		if victims.size() >= count:
			break
		victims.append(entry[1])
	return victims


static func _before(a: Array, b: Array) -> bool:
	var da: float = a[0]
	var db: float = b[0]
	if da != db:
		return da < db
	return _key_before(a[1], b[1])


static func _lru_before(a: Array, b: Array) -> bool:
	if a[0] != b[0]:
		return a[0] < b[0]
	return _key_before(a[1], b[1])


static func _key_before(a: Vector3i, b: Vector3i) -> bool:
	if a.x != b.x:
		return a.x < b.x
	if a.y != b.y:
		return a.y < b.y
	return a.z < b.z


func _ready() -> void:
	add_to_group(DrawDistance.FOLLOWERS)
	for kind: String in KINDS:
		Session.layers().define(kind, CONTEXT_TITLES[kind])
	_picker = ContextPicker.new()
	_picker.setup(self)
	add_child(_picker)
	EventBus.project_changed.connect(relist)
	Origin.base_point_changed.connect(_on_base_point_changed)  # a moved base point: placed again (T-166 B2)
	EventBus.backend_state_changed.connect(_on_backend_state_changed)
	EventBus.sources_changed.connect(_on_sources_changed)
	EventBus.source_list_changed.connect(_on_source_list_changed)
	EventBus.terrain_listed.connect(_on_terrain_listed)
	EventBus.view_changed.connect(_on_view_look_changed)
	_on_view_look_changed()
	_run_listing()
	_run_fetch_lane()
	_run_fetch_lane()


func _exit_tree() -> void:
	_closing = true
	for task_id: int in _jobs.keys():
		WorkerThreadPool.wait_for_task_completion(task_id)
	_jobs.clear()
	_ready_queue.clear()
	Session.set_context_data_sources([] as Array[Dictionary])


## The camera whose position drives the selection and whose rays pick. The scene passes the active rig's camera.
func set_camera(camera: Camera3D) -> void:
	_camera = camera


## The camera the picker rays come from, or null.
func pick_camera() -> Camera3D:
	return _camera


## Asks for a new listing before the next tile request.
func relist() -> void:
	_relist_wanted = true


## The revision of the listing the field works from, or -1 before the first listing.
func revision() -> int:
	return _revision


## The number of tiles the last listing named.
func listed_count() -> int:
	return _listed.size()


## The attached tile for `key`, or null.
func tile_at(key: Vector3i) -> ContextTile:
	return _tiles.get(key)


## The attached tiles by key. A copy: the picker reads it, and does not change the field.
func attached_tiles() -> Dictionary:
	return _tiles.duplicate()


func attached_count() -> int:
	return _tiles.size()


func attached_keys() -> Array[Vector3i]:
	var keys: Array[Vector3i] = []
	for key: Vector3i in _tiles.keys():
		keys.append(key)
	return keys


## The keys of the tiles marked refused, until the next listing.
func refused_keys() -> Array[Vector3i]:
	var keys: Array[Vector3i] = []
	for key: Vector3i in _refused.keys():
		keys.append(key)
	return keys


## True when the field has nothing in flight and every tile of a shown kind that the selection wants is attached or refused. The
## capture waits for it before its shots (T-155 Part C).
func settled() -> bool:
	if _listing or _relist_wanted or not _pending.is_empty() or not _jobs.is_empty() or not _ready_queue.is_empty():
		return false
	for key: Vector3i in _selected.keys():
		if _kind_shown(key) and _needs_fetch(key):
			return false
	return true


## The name [ViewSettle] reports this field under while it is not [method settled] (T-235).
func settle_name() -> String:
	return "context"


## The object under the screen point `screen`, as the picker finds it ([method ContextPicker.hit_at]): `{info, key, object}`, or empty.
## The capture driver uses it to choose the objects of the selection check (T-155 Part C).
func pick_at(screen: Vector2) -> Dictionary:
	return _picker.hit_at(screen) if _picker != null else {}


## The object the ray from `from` along `direction` (render space) meets first, as the picker finds it ([method ContextPicker.hit_ray]):
## `{info, key, object, instance, t}`, or empty. VR's pointer picks through it (T-238 A).
func pick_ray(from: Vector3, direction: Vector3) -> Dictionary:
	return _picker.hit_ray(from, direction) if _picker != null else {}


## Adds another scene's pick to the clicks on the 3D view (T-260, [method ContextPicker.add_source]).
func add_pick_source(source: Callable) -> void:
	if _picker != null:
		_picker.add_source(source)


## Lets the terrain hide what lies behind it in a click on the 3D view (T-262, [method ContextPicker.set_occluder]); null: nothing hides.
## The field keeps `occlusion`, whose [method TerrainOcclusion.hit_t] the picker calls.
func set_terrain_occlusion(occlusion: TerrainOcclusion) -> void:
	_occlusion = occlusion
	if _picker != null:
		_picker.set_occluder(Callable(occlusion, "hit_t") if occlusion != null else Callable())


## The occluder a click on the 3D view uses ([method set_terrain_occlusion]), for the other picks that must hide what the terrain hides,
## VR's pointer among them (T-268): `(from, direction, max_t) -> float`, or an invalid Callable when nothing hides.
func occluder() -> Callable:
	return Callable(_occlusion, "hit_t") if _occlusion != null else Callable()


## The MultiMesh readback of every attached tile (T-155 Part C): `{checked, mismatches}` summed over the tiles, sampling up to `samples`
## instances of each cell node. See [method ContextTile.readback_check].
func readback_check(samples: int) -> Dictionary:
	var checked := 0
	var mismatches := 0
	for tile: ContextTile in _tiles.values():
		var result := tile.readback_check(samples)
		checked += int(result["checked"])
		mismatches += int(result["mismatches"])
	return {"checked": checked, "mismatches": mismatches}


## The counts of the field (T-155 Part C): the attached tiles, the tree cell nodes they draw, and the surfaces too long for their end
## range (drawn while their tile is attached).
func statistics() -> Dictionary:
	var cells := 0
	var long_surfaces := 0
	for tile: ContextTile in _tiles.values():
		cells += tile.cell_count()
		long_surfaces += tile.long_surfaces
	return {"tiles": _tiles.size(), "cells": cells, "long_surfaces": long_surfaces}


## The sources the attached tiles' objects name, each once, in the order the tiles hold them (T-155 Part C).
func attached_source_ids() -> Array[String]:
	var ids: Array[String] = []
	for tile: ContextTile in _tiles.values():
		for id: String in tile.source_ids:
			if not ids.has(id):
				ids.append(id)
	return ids


## The data-source entries of the context sources in `ids` (T-155 Part C): one per id that `sources` (`Session.sources()`, the
## `SourceSummary` dictionaries) names with a context kind. Each entry has the source's name, attribution and licence, and no swatch
## (`overlay_index` -1). An OpenStreetMap source (`format_id` [constant OSM_FORMAT_ID]) also carries [constant OSM_COPYRIGHT_URL].
static func source_entries(ids: Array, sources: Array[Dictionary]) -> Array[Dictionary]:
	var entries: Array[Dictionary] = []
	for source: Dictionary in sources:
		var source_id := String(source.get("id", ""))
		var kind := String(source.get("kind", ""))
		if not ids.has(source_id) or not KINDS.has(kind):
			continue
		var entry := {
			"source_id": source_id,
			"kind": kind,
			"name": String(source.get("name", "")),
			"attribution": String(source.get("attribution", "")),
			"notices": PackedStringArray(),
			"licence": String(source.get("licence", "")),
			"overlay_index": -1,
		}
		if String(source.get("format_id", "")) == OSM_FORMAT_ID:
			entry["link"] = OSM_COPYRIGHT_URL
		entries.append(entry)
	return entries


## Tints object `object_id` of the tile `key` (decision 7). The tint moves with the tile when the tile is replaced, and follows the object's
## id, so a hidden or vanished object tints nothing.
func set_highlight(key: Vector3i, object_id: String) -> void:
	clear_highlight()
	_highlighted = true
	_highlight_key = key
	_highlight_id = object_id
	if _tiles.has(key):
		_tint(_tiles[key] as ContextTile)


func _tint(tile: ContextTile) -> void:
	tile.set_selected_object(_index_of_highlight(tile))


## The index of the highlighted object in `tile`, or -1 when the tile no longer holds it. A linear scan of the tile's objects: O(objects),
## with no index kept, and run once per tile change or pick.
func _index_of_highlight(tile: ContextTile) -> int:
	for index in tile.objects.size():
		if String(tile.objects[index].get("id", "")) == _highlight_id:
			return index
	return -1


## Clears the tint of the picked object. Its tile's instances are set back to no object; no other tile is touched.
func clear_highlight() -> void:
	if _highlighted and _tiles.has(_highlight_key):
		(_tiles[_highlight_key] as ContextTile).set_selected_object(-1)
	_highlighted = false


## The loaded object `object_id` (T-156 B1): `{"key", "index", "tile"}`, or an empty Dictionary when no attached tile holds it. A scan of
## every attached tile's objects: O(objects), with no index kept.
func find_object(object_id: String) -> Dictionary:
	for key: Vector3i in _tiles.keys():
		var tile: ContextTile = _tiles[key]
		for index in tile.objects.size():
			if String(tile.objects[index].get("id", "")) == object_id:
				return {"key": key, "index": index, "tile": tile}
	return {}


## Selects the loaded object `object_id` as a pick would (T-156 B1): the Inspector shows its card and the object is tinted. False when no
## attached tile holds it.
func select_object(object_id: String) -> bool:
	var found := find_object(object_id)
	if found.is_empty():
		return false
	var tile: ContextTile = found["tile"]
	var info := tile.object_summary(int(found["index"])).duplicate(true)
	info["kind"] = tile.kind
	info["source_name"] = ContextPicker.source_name_of(String(info.get("source_id", "")))
	Session.select_context_object(info)
	set_highlight(found["key"], String(info.get("id", "")))
	return true


## Selects `object_id` now if its tile is loaded, else once its tile arrives, for at most `timeout_s` seconds (T-156 B1). After that the
## status line says the object is not in a loaded tile.
func request_select(object_id: String, timeout_s: float) -> void:
	_select_wait.clear()
	if select_object(object_id):
		return
	_select_wait = {"id": object_id, "waited": 0.0, "timeout": timeout_s}


## Drops a fly-to that still waits for its tile and the tint of the picked object (T-156 B1, fix round 6): a removed object has no card, so
## nothing of the previous selection may be selected or tinted after it.
func clear_selection() -> void:
	_select_wait.clear()
	clear_highlight()


## A removed object's marker: a pin at its anchor for `seconds` (T-156 B1). The anchor is the backend's, base-relative and float64 (T-233).
func show_pin(anchor: PackedFloat64Array, seconds: float) -> void:
	add_child(ObjectPin.new(anchor, seconds))


## One frame's timing (T-156 B1): the pending selection's wait and the card's refresh, each advanced by `delta` seconds. `_process` passes
## the frame's time; the tests pass fixed steps, so the 10 s wait and the card's 0.25 s throttle need no wall clock.
func advance(delta: float) -> void:
	_select_pending_object(delta)
	_refresh_selected_object(delta)


## Runs every frame while a fly-to waits (at most its timeout): each frame scans the attached tiles, O(objects) with no index kept.
func _select_pending_object(delta: float) -> void:
	if _select_wait.is_empty():
		return
	if select_object(String(_select_wait["id"])):
		_select_wait.clear()
		return
	_select_wait["waited"] = float(_select_wait["waited"]) + delta
	if float(_select_wait["waited"]) >= float(_select_wait["timeout"]):
		_select_wait.clear()
		EventBus.status_message.emit(tr("The object is not in a loaded tile, so it cannot be selected yet."))


## The selected object's card follows its tile (T-156 B1): a relisted tile can carry a new summary (an override changed its height), and the
## selection is then taken again from it. Checked every [constant SELECTION_REFRESH_S], so no frame pays for the search.
func _refresh_selected_object(delta: float) -> void:
	if Session.selection().kind() != SelectionState.KIND_CONTEXT or Session.context_object().is_empty():
		return
	_refresh_elapsed_s += delta
	if _refresh_elapsed_s < SELECTION_REFRESH_S:
		return
	_refresh_elapsed_s = 0.0
	var object_id := Session.selection().id()
	var found := find_object(object_id)
	if found.is_empty():
		return
	var summary := (found["tile"] as ContextTile).object_summary(int(found["index"]))
	var info := Session.context_object()
	for key: Variant in summary.keys():
		if info.get(key) != summary[key]:
			select_object(object_id)
			return


func _process(_delta: float) -> void:
	var started := Time.get_ticks_usec()
	_frame += 1
	_poll_jobs()
	_attach_ready()
	advance(get_process_delta_time())
	_select()
	_apply_visibility()
	if _frame % LEVEL_EVERY_FRAMES == 0:
		_update_levels()
	if _highlighted and Session.context_object().is_empty():
		clear_highlight()
	if _sources_dirty:
		_sources_dirty = false
		_publish_sources()
	# T-240: the frame's streaming work, for the VR budget's 2 ms.
	StreamingClock.charge(Time.get_ticks_usec() - started)


## Publishes the attached sources' credit to the Session: their names and attributions as the source list gives them now (F04).
func _publish_sources() -> void:
	Session.set_context_data_sources(source_entries(attached_source_ids(), Session.sources()))


## The selection of this frame: the listed tiles in range, nearest first, at most [member max_tiles] of each kind. A tile the field
## lacks is queued, unless its kind is hidden.
func _select() -> void:
	_selected = {}
	_request_queue.clear()
	if _camera == null or not is_instance_valid(_camera) or not Origin.has_base_point():
		return
	var centre := Origin.render_to_base_vector(DrawDistance.centre(_camera.global_position))
	var nearest := select_tiles(centre, _listed, minf(DrawDistance.limit(range_m), DrawDistance.reach()))
	var per_kind := {}
	for key: Vector3i in nearest:
		var taken: int = per_kind.get(key.x, 0)
		if taken >= max_tiles:
			continue
		per_kind[key.x] = taken + 1
		_selected[key] = true
		if _tiles.has(key):
			_last_used[key] = _frame
		if _kind_shown(key) and _needs_fetch(key):
			_request_queue.append(key)
	if _frame % LEVEL_EVERY_FRAMES == 0:
		_free_beyond_reach(centre)
	_evict()
	_report_status()


## A tile is wanted when it is listed, not pending and not refused, and it is not attached with the digest the listing gives.
func _needs_fetch(key: Vector3i) -> bool:
	if _pending.has(key) or _refused.has(key) or not _listed.has(key):
		return false
	if not _tiles.has(key):
		return true
	return (_tiles[key] as ContextTile).digest != String(_listed[key]["digest"])


func _kind_shown(key: Vector3i) -> bool:
	return Session.layers().is_visible(kind_of(key))


## Shows the selected tiles of the shown kinds, and hides the rest at once.
func _apply_visibility() -> void:
	for key: Vector3i in _tiles.keys():
		(_tiles[key] as ContextTile).visible = _selected.has(key) and _kind_shown(key)


## Gives the shown tiles' trees the detail level of their distance (T-277).
func _update_levels() -> void:
	if _camera == null or not is_instance_valid(_camera):
		return
	var from := _camera.global_position
	for tile: ContextTile in _tiles.values():
		if tile.visible:
			tile.update_levels(from)


## Frees the tiles the view no longer reaches (T-340), a little later than it stops asking for them.
func _free_beyond_reach(centre: Vector3) -> void:
	for key: Vector3i in _tiles.keys():
		if not _selected.has(key) and _listed.has(key) and distance_of(centre, _listed[key]) > DrawDistance.reach() * DrawDistance.KEEP:
			_free_tile(key)


## Gives what the attached tiles draw its end range for the present drawing distance (T-340).
func follow_draw_distance() -> void:
	for node: GeometryInstance3D in find_children("*", "GeometryInstance3D", true, false):
		if node.has_meta(ContextTile.RANGE_META):
			ContextTile.apply_range(node, float(node.get_meta(ContextTile.RANGE_META)))


## Frees the least recently used tiles beyond the cap of each kind. A tile the selection wants is never freed.
func _evict() -> void:
	for kind_index in KINDS.size():
		var held := {}
		for key: Vector3i in _tiles.keys():
			if key.x == kind_index:
				held[key] = int(_last_used.get(key, 0))
		var excess: int = held.size() - max_tiles
		if excess <= 0:
			continue
		for key: Vector3i in lru_victims(held, _selected, excess):
			_free_tile(key)


func _free_tile(key: Vector3i) -> void:
	if _tiles.has(key):
		(_tiles[key] as ContextTile).queue_free()
	_tiles.erase(key)
	_last_used.erase(key)
	_sources_dirty = true


## The project's sources changed (a name, an attribution or a removal): the attribution in view is published again.
func _on_source_list_changed() -> void:
	_sources_dirty = true


func _on_backend_state_changed(state: int) -> void:
	if state == Backend.State.READY:
		relist()


func _on_sources_changed(_kind: String) -> void:
	relist()


## The terrain's revision moves the context meshes too (the bare-ground heights they are draped on), so a new terrain revision lists again.
func _on_terrain_listed(terrain_revision: int, _imagery_revision: int) -> void:
	if terrain_revision != _terrain_revision:
		_terrain_revision = terrain_revision
		relist()


## The listing coroutine: lists `context.tiles` when asked, once the backend is ready, and idles otherwise.
func _run_listing() -> void:
	while not _closing and is_inside_tree():
		if _relist_wanted and Backend.state() == Backend.State.READY:
			_relist_wanted = false
			_listing = true
			await _list()
			_listing = false
		else:
			await get_tree().create_timer(IDLE_POLL_SEC).timeout


## One fetch lane: takes the first queued tile and requests it, or idles. Two lanes make at most two requests in flight. No request
## goes out while a listing is wanted or running.
func _run_fetch_lane() -> void:
	while not _closing and is_inside_tree():
		if _listing or _relist_wanted or _request_queue.is_empty() or Backend.state() != Backend.State.READY:
			await get_tree().create_timer(IDLE_POLL_SEC).timeout
		else:
			var key: Vector3i = _request_queue.pop_front()
			await _fetch(key)


func _list() -> void:
	var envelope := await Session.fetch_context_tiles()
	if _closing or not is_inside_tree():
		return
	if envelope.type != "res":
		var code := String(envelope.error.get("code", ""))
		if code == "E_NO_PROJECT" or code == "E_NO_SESSION":
			_apply_listing({})
		elif code == "E_BUSY" or code == "E_TIMEOUT":
			_relist_wanted = true
			await get_tree().create_timer(busy_backoff_sec(_busy_streak)).timeout
			_busy_streak += 1
		return
	_busy_streak = 0
	_apply_listing(listing_of(envelope.result))


## The listed tiles of a `context.tiles` reply: key -> {origin, edge_m, digest, extent}. A tile of an unknown kind or with no edge is left out.
static func listing_of(result: Dictionary) -> Dictionary:
	var listed := {}
	for entry: Variant in result.get("tiles", []):
		var info: Dictionary = entry
		var kind := String(info.get("kind", ""))
		var edge := float(info.get("edge_m", 0.0))
		if not KINDS.has(kind) or edge <= 0.0:
			continue
		var key := key_of(kind, int(info.get("tx", 0)), int(info.get("ty", 0)))
		listed[key] = {
			"origin": _vector3_of(info.get("origin", [0.0, 0.0, 0.0])),
			"edge_m": edge,
			"digest": String(info.get("digest", "")),
			"extent": _extent_of(info.get("extent", [])),
		}
	return listed


## A new listing: a new revision, refusals cleared (and the refusal message with them), and the attached tiles it no longer names
## are freed at once.
func _apply_listing(listed: Dictionary) -> void:
	_listed = listed
	_revision += 1
	_refused.clear()
	if _status_shown != "":
		_status_shown = ""
		EventBus.status_message.emit("")
	for key: Vector3i in _tiles.keys():
		if not _listed.has(key):
			_free_tile(key)


func _fetch(key: Vector3i) -> void:
	if _pending.has(key):
		return
	_pending[key] = true
	var revision := _revision
	var envelope := await Session.fetch_context_mesh(kind_of(key), key.y, key.z)
	if _closing or not is_inside_tree():
		return
	var code := String(envelope.error.get("code", ""))
	if envelope.type == "res" and part_count(envelope.result) > 1:
		_busy_streak = 0
		await _fetch_parts(key, envelope, revision)
	elif envelope.type == "res":
		_pending.erase(key)
		_busy_streak = 0
		if revision == _revision:
			_start_job(key, envelope, revision)
	elif code == "E_BUSY" or code == "E_TIMEOUT":
		var delay := busy_backoff_sec(_busy_streak)
		_busy_streak += 1
		await get_tree().create_timer(delay).timeout
		_pending.erase(key)
	else:
		_pending.erase(key)
		if code == "E_NOT_FOUND":
			relist()
		elif code == "E_BAD_PARAMS":
			_refuse(key)
		else:
			_refused[key] = true


## The number of parts a `context.mesh` answer says its tile has (T-246): 1 when it says none, at most [constant MAX_PARTS].
static func part_count(result: Dictionary) -> int:
	return clampi(int(result.get("parts", 1)), 1, MAX_PARTS)


## The rest of a tile answered in parts (T-246), after its `first` answer: parts 1 to `parts` - 1, asked for one by one in this lane.
## `E_BUSY` and `E_TIMEOUT` wait out the backoff and ask for the same part again; any other failure ends the tile as a failed first
## answer would. A new listing meanwhile drops the parts. All parts in hand go to one worker job.
func _fetch_parts(key: Vector3i, first: IpcEnvelope, revision: int) -> void:
	var parts := part_count(first.result)
	var answers: Array[IpcEnvelope] = [first]
	while answers.size() < parts:
		if _closing or not is_inside_tree():
			return
		if revision != _revision:
			_pending.erase(key)
			return
		var envelope := await Session.fetch_context_mesh(kind_of(key), key.y, key.z, answers.size())
		if _closing or not is_inside_tree():
			return
		var code := String(envelope.error.get("code", ""))
		if envelope.type == "res":
			_busy_streak = 0
			answers.append(envelope)
		elif code == "E_BUSY" or code == "E_TIMEOUT":
			var delay := busy_backoff_sec(_busy_streak)
			_busy_streak += 1
			await get_tree().create_timer(delay).timeout
		else:
			_pending.erase(key)
			if code == "E_NOT_FOUND":
				relist()
			elif code == "E_BAD_PARAMS":
				_refuse(key)
			else:
				_refused[key] = true
			return
	_pending.erase(key)
	if revision == _revision:
		_start_split_job(key, answers, revision)


## The refusal of a tile: marked, not requested again until the next listing. The building tiles refused in a listing are counted on
## the status bar; the kinds with no builder yet are refused silently, as they are expected to be.
func _refuse(key: Vector3i) -> void:
	_refused[key] = true
	if kind_of(key) == "buildings":
		_report_status()


## The status-bar message of the field, sent when it changes: the refused building tiles of a shown kind if there are any (their count,
## T-155 review decision 9), else the thinned woods of a shown kind (launch note 4), else nothing. Hiding a kind clears its message, and so
## does a count of none.
func _report_status() -> void:
	var refused := 0
	for refused_key: Vector3i in _refused.keys():
		if kind_of(refused_key) == "buildings" and _kind_shown(refused_key):
			refused += 1
	var thinned := 0
	for key: Vector3i in _tiles.keys():
		if kind_of(key) == "vegetation" and _kind_shown(key) and (_tiles[key] as ContextTile).thinned:
			thinned += 1
	var message := ""
	if refused > 0:
		message = refusal_message(refused)
	elif thinned > 0:
		message = thinned_message()
	if message == _status_shown:
		return
	_status_shown = message
	EventBus.status_message.emit(message)


func _start_job(key: Vector3i, envelope: IpcEnvelope, revision: int) -> void:
	var specs := surface_specs(envelope.result, envelope.blobs)
	var instance_specs := instance_specs_of(envelope.result, envelope.blobs)
	var job := {
		"key": key,
		"revision": revision,
		"digest": String(_listed[key]["digest"]) if _listed.has(key) else "",
		"anchor": Origin.anchor_of(envelope.result.get("origin", [0.0, 0.0, 0.0])),
		"objects": envelope.result.get("objects", []),
		"object_count": (envelope.result.get("objects", []) as Array).size(),
		"surfaces": specs,
		"instance_specs": instance_specs,
		"thinned": bool(envelope.result.get("thinned", false)),
		"built": [],
	}
	_pending[key] = true
	var task_id := WorkerThreadPool.add_task(ContextTile.build_job.bind(job))
	_jobs[task_id] = job


## The surfaces of one `context.mesh` answer as the worker job takes them: name, material and the four arrays of each.
static func surface_specs(result: Dictionary, blobs: Dictionary) -> Array:
	var specs: Array = []
	for surface: Variant in result.get("surfaces", []):
		var info: Dictionary = surface
		var surface_name := String(info.get("name", ""))
		specs.append({
			"name": surface_name,
			"material": String(info.get("material", "")),
			"positions": blobs.get("%s.positions" % surface_name, PackedVector3Array()),
			"normals": blobs.get("%s.normals" % surface_name, PackedVector3Array()),
			"indices": blobs.get("%s.indices" % surface_name, PackedInt32Array()),
			"object_ranges": blobs.get("%s.object_ranges" % surface_name, PackedInt32Array()),
			"facade": blobs.get("%s.facade" % surface_name, PackedFloat32Array()),
		})
	return specs


## The instance sets of one `context.mesh` answer as the worker job takes them.
static func instance_specs_of(result: Dictionary, blobs: Dictionary) -> Array:
	var specs: Array = []
	for instance_set: Variant in result.get("instances", []):
		var set_info: Dictionary = instance_set
		var set_name := String(set_info.get("name", ""))
		specs.append({
			"name": set_name,
			"model": String(set_info.get("model", "")),
			"transforms": blobs.get("%s.transforms" % set_name, PackedFloat32Array()),
			"object_index": blobs.get("%s.object_index" % set_name, PackedInt32Array()),
			"set": blobs.get("%s.set" % set_name, PackedByteArray()),
		})
	return specs


## A job for a tile answered in parts (T-246): the parts' results and blobs, merged on the worker by [method build_split_job].
func _start_split_job(key: Vector3i, answers: Array[IpcEnvelope], revision: int) -> void:
	var results: Array = []
	var blobs: Array = []
	for answer: IpcEnvelope in answers:
		results.append(answer.result)
		blobs.append(answer.blobs)
	var job := {
		"key": key,
		"revision": revision,
		"digest": String(_listed[key]["digest"]) if _listed.has(key) else "",
		"anchor": Origin.anchor_of(answers[0].result.get("origin", [0.0, 0.0, 0.0])),
		"part_results": results,
		"part_blobs": blobs,
		"built": [],
	}
	_pending[key] = true
	var task_id := WorkerThreadPool.add_task(ContextField.build_split_job.bind(job))
	_jobs[task_id] = job


## Worker entry point (any thread) for a tile answered in parts: merges them ([method merge_parts]), then builds the tile as
## [method ContextTile.build_job] builds one answer.
static func build_split_job(job: Dictionary) -> void:
	var merged := merge_parts(job["part_results"], job["part_blobs"])
	var result: Dictionary = merged["result"]
	var blobs: Dictionary = merged["blobs"]
	job["objects"] = result.get("objects", [])
	job["object_count"] = (result.get("objects", []) as Array).size()
	job["surfaces"] = surface_specs(result, blobs)
	job["instance_specs"] = instance_specs_of(result, blobs)
	job["thinned"] = bool(result.get("thinned", false))
	job.erase("part_results")
	job.erase("part_blobs")
	ContextTile.build_job(job)


## The parts of one tile (T-246) as the one answer they make: the objects in part order, and per surface (by name, in the order the
## names first appear) the positions and normals end to end, the indices moved by the vertices before them, and the object ranges
## moved by the indices before them, so every object keeps its own triangles. A part without a surface gives its objects empty ranges
## there. Instance sets are joined the same way, their object indices moved by the objects before them, and their `set` bytes
## (T-245) end to end, a part without them giving set 0 to its instances; a tile none of whose parts has them gets none.
static func merge_parts(results: Array, blobs: Array) -> Dictionary:
	var names: Array[String] = []
	var materials := {}
	var set_names: Array[String] = []
	var models := {}
	for result: Dictionary in results:
		for surface: Variant in result.get("surfaces", []):
			var surface_name := String((surface as Dictionary).get("name", ""))
			if not names.has(surface_name):
				names.append(surface_name)
				materials[surface_name] = String((surface as Dictionary).get("material", ""))
		for instance_set: Variant in result.get("instances", []):
			var set_name := String((instance_set as Dictionary).get("name", ""))
			if not set_names.has(set_name):
				set_names.append(set_name)
				models[set_name] = String((instance_set as Dictionary).get("model", ""))
	var objects: Array = []
	var merged_blobs := {}
	var positions := {}
	var normals := {}
	var indices := {}
	var ranges := {}
	for surface_name in names:
		positions[surface_name] = PackedVector3Array()
		normals[surface_name] = PackedVector3Array()
		indices[surface_name] = PackedInt32Array()
		ranges[surface_name] = PackedInt32Array([0])
	var transforms := {}
	var owners := {}
	var sets := {}
	var has_sets := {}
	for set_name in set_names:
		transforms[set_name] = PackedFloat32Array()
		owners[set_name] = PackedInt32Array()
		sets[set_name] = PackedByteArray()
	var thinned := false
	var skipped := 0
	for at in results.size():
		var result: Dictionary = results[at]
		var part_blobs: Dictionary = blobs[at]
		var part_objects: Array = result.get("objects", [])
		var object_offset := objects.size()
		objects.append_array(part_objects)
		thinned = thinned or bool(result.get("thinned", false))
		skipped += int(result.get("skipped", 0))
		var present := {}
		for surface: Variant in result.get("surfaces", []):
			present[String((surface as Dictionary).get("name", ""))] = true
		for surface_name in names:
			var index_offset: int = (indices[surface_name] as PackedInt32Array).size()
			var merged_ranges: PackedInt32Array = ranges[surface_name]
			var part_ranges: PackedInt32Array = part_blobs.get("%s.object_ranges" % surface_name, PackedInt32Array()) if present.has(surface_name) else PackedInt32Array()
			if part_ranges.size() == part_objects.size() + 1:
				for i in range(1, part_ranges.size()):
					merged_ranges.append(part_ranges[i] + index_offset)
			else:
				for i in part_objects.size():
					merged_ranges.append(index_offset)
			ranges[surface_name] = merged_ranges
			if not present.has(surface_name):
				continue
			var vertex_offset: int = (positions[surface_name] as PackedVector3Array).size()
			var part_indices: PackedInt32Array = part_blobs.get("%s.indices" % surface_name, PackedInt32Array())
			var moved := PackedInt32Array()
			moved.resize(part_indices.size())
			for i in part_indices.size():
				moved[i] = part_indices[i] + vertex_offset
			# A packed array read from a Dictionary is a copy: each is appended to and stored back.
			var merged_indices: PackedInt32Array = indices[surface_name]
			merged_indices.append_array(moved)
			indices[surface_name] = merged_indices
			var merged_positions: PackedVector3Array = positions[surface_name]
			merged_positions.append_array(part_blobs.get("%s.positions" % surface_name, PackedVector3Array()))
			positions[surface_name] = merged_positions
			var merged_normals: PackedVector3Array = normals[surface_name]
			merged_normals.append_array(part_blobs.get("%s.normals" % surface_name, PackedVector3Array()))
			normals[surface_name] = merged_normals
		for set_name in set_names:
			var part_owners: PackedInt32Array = part_blobs.get("%s.object_index" % set_name, PackedInt32Array())
			var moved_owners := PackedInt32Array()
			moved_owners.resize(part_owners.size())
			for i in part_owners.size():
				moved_owners[i] = part_owners[i] + object_offset
			var merged_owners: PackedInt32Array = owners[set_name]
			merged_owners.append_array(moved_owners)
			owners[set_name] = merged_owners
			var merged_transforms: PackedFloat32Array = transforms[set_name]
			merged_transforms.append_array(part_blobs.get("%s.transforms" % set_name, PackedFloat32Array()))
			transforms[set_name] = merged_transforms
			var part_sets: PackedByteArray = part_blobs.get("%s.set" % set_name, PackedByteArray())
			if part_sets.size() == part_owners.size() and not part_sets.is_empty():
				has_sets[set_name] = true
			else:
				part_sets = PackedByteArray()
				part_sets.resize(part_owners.size())
				part_sets.fill(0)
			var merged_sets: PackedByteArray = sets[set_name]
			merged_sets.append_array(part_sets)
			sets[set_name] = merged_sets
	var surfaces: Array = []
	for surface_name in names:
		surfaces.append({"name": surface_name, "material": materials[surface_name]})
		merged_blobs["%s.positions" % surface_name] = positions[surface_name]
		merged_blobs["%s.normals" % surface_name] = normals[surface_name]
		merged_blobs["%s.indices" % surface_name] = indices[surface_name]
		merged_blobs["%s.object_ranges" % surface_name] = ranges[surface_name]
	var instances: Array = []
	for set_name in set_names:
		instances.append({"name": set_name, "model": models[set_name]})
		merged_blobs["%s.transforms" % set_name] = transforms[set_name]
		merged_blobs["%s.object_index" % set_name] = owners[set_name]
		if has_sets.has(set_name):
			merged_blobs["%s.set" % set_name] = sets[set_name]
	var first: Dictionary = results[0] if not results.is_empty() else {}
	var result := {
		"kind": first.get("kind", ""),
		"tx": first.get("tx", 0),
		"ty": first.get("ty", 0),
		"origin": first.get("origin", [0.0, 0.0, 0.0]),
		"surfaces": surfaces,
		"instances": instances,
		"objects": objects,
		"skipped": skipped,
		"thinned": thinned,
		"part": 0,
		"parts": 1,
	}
	return {"result": result, "blobs": merged_blobs}


func _poll_jobs() -> void:
	for task_id: int in _jobs.keys():
		if WorkerThreadPool.is_task_completed(task_id):
			WorkerThreadPool.wait_for_task_completion(task_id)
			_ready_queue.append(_jobs[task_id])
			_jobs.erase(task_id)


func _attach_ready() -> void:
	var attached := 0
	while attached < ATTACH_PER_FRAME and not _ready_queue.is_empty():
		var job: Dictionary = _ready_queue.pop_front()
		var key: Vector3i = job["key"]
		_pending.erase(key)
		if int(job["revision"]) != _revision or not _listed.has(key):
			continue
		if String(job["digest"]) != String(_listed[key]["digest"]):
			continue
		_install(job)
		attached += 1


## Makes the tile's nodes on the main thread and replaces the tile it stands for. A tile of the highlighted object gets its tint.
func _install(job: Dictionary) -> void:
	var key: Vector3i = job["key"]
	var fresh := ContextTile.new()
	var objects: Array = job["objects"]
	fresh.setup(kind_of(key), key.y, key.z, int(job["revision"]), job["anchor"], objects)
	fresh.digest = String(job["digest"])
	fresh.thinned = bool(job.get("thinned", false))
	fresh.set_built(job["built"])
	fresh.set_shell(job.get("shell", {}))
	fresh.set_instance_sets(job.get("instances", []))
	fresh.apply_look(_opaque, _extra_trees)
	add_child(fresh)
	StreamingClock.count(&"context_tile")
	if _tiles.has(key):
		(_tiles[key] as ContextTile).queue_free()
	_tiles[key] = fresh
	_last_used[key] = _frame
	_sources_dirty = true
	if _highlighted and key == _highlight_key:
		_tint(fresh)


static func _vector3_of(value: Variant) -> Vector3:
	var components: Array = value
	return Vector3(float(components[0]), float(components[1]), float(components[2]))


## The extent of a listed tile as four numbers (min x, min z, max x, max z), or an empty Array when the listing gives none.
static func _extent_of(value: Variant) -> Array:
	var bounds: Array = value
	if bounds.size() != 4:
		return []
	return [float(bounds[0]), float(bounds[1]), float(bounds[2]), float(bounds[3])]


## The look's choice for the context (T-245, see [method ViewLook.apply_context]): the opaque variant of the materials, and the extra
## tree set drawn. Applied to every attached tile at once, and to each tile that attaches later. A repeat of the same choice does nothing.
func set_look_state(opaque: bool, extra_trees: bool) -> void:
	if opaque == _opaque and extra_trees == _extra_trees:
		return
	_opaque = opaque
	_extra_trees = extra_trees
	for tile: ContextTile in _tiles.values():
		tile.apply_look(opaque, extra_trees)


## Whether the tiles take the opaque variant of their materials (T-245).
func opaque_materials() -> bool:
	return _opaque


## Whether the tiles draw the woodlands' extra tree set (T-245).
func extra_trees_drawn() -> bool:
	return _extra_trees


func _on_view_look_changed() -> void:
	ViewLook.apply_context(self, Session.view())


## The base point moved (T-166 B2): the tiles are placed against it, so the listing is read again.
func _on_base_point_changed(_easting: float, _northing: float, _height: float) -> void:
	relist()

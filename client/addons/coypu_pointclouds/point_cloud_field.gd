class_name PointCloudField
extends Node3D
## The scans in the 3D view (T-314): lists the project's point clouds (`pointcloud.list`), reads each cloud's tree of display tiles
## (`pointcloud.tiles`) and streams the tiles the view needs (`pointcloud.tile`) within the budget of points of its [PointCloudStyle].
##
## Division of labour, as in [ContextField] (ADR 0007: no request from `_process`):
## - `_process` starts the choice of tiles on a worker thread when the camera has moved ([method PointCloudTree.choose]), takes its answer,
##   shows the chosen tiles it has, queues the ones it lacks and attaches up to [constant ATTACH_PER_FRAME] finished ones.
## - A listing coroutine lists the clouds when asked, and prepares the tree of each shown one. The first preparation of a cloud on a computer
##   can take minutes: it runs as a job, and the status bar shows how far it is.
## - [constant LANES] fetch lanes request the queued tiles. A tile's bytes go into its mesh as they came, so making it takes about a
##   millisecond and stays on the main thread.
##
## A tile is requested once: it is queued only while it is neither attached nor on its way. The tiles of a cloud that is hidden, by its own
## eye or its group's, are freed at once. The others stay until the tiles held pass the budget by [constant KEEP_SHARE], and those shown
## longest ago go first.
##
## The clouds and their classes are layers ([constant PointCloudStyle.LAYER_ID] and one per class), defined here while there is a cloud. The
## tiles are placed at their float64 origins through [Origin].

## The clouds listed changed, or one of them is ready.
signal clouds_changed()

const LANES := 3
const ATTACH_PER_FRAME := 2
const KEEP_SHARE := 1.3
const IDLE_POLL_SEC := 0.05
const CHOOSE_EVERY_SEC := 0.12
const BUSY_BACKOFF_SEC := 0.25
const PREPARE_TIMEOUT_SEC := 7200.0
const TILE_TIMEOUT_SEC := 30.0

## How close the points of a tile may be on the screen, in pixels, before the tiles below it are left out. A measurement sets it to 0, so
## that the whole budget is drawn.
var finest_px := PointCloudTree.FINEST_PX

var _request := Callable()
var _style: PointCloudStyle
var _camera: Camera3D
var _clouds: Array[Dictionary] = []   # `pointcloud.list`
var _trees: Dictionary = {}           # cloud id -> PointCloudTree
var _failed: Dictionary = {}          # cloud id -> the key whose tree could not be read, until the project's sources change
var _materials: Dictionary = {}       # cloud id -> ShaderMaterial
var _tiles: Dictionary = {}           # "id/tile" -> {node, points, used}
var _pending: Dictionary = {}         # "id/tile" -> true from the request until attached or dropped
var _wanted: Dictionary = {}          # "id/tile" -> spacing, of the last choice
var _queue: Array[Array] = []         # [name, cloud id, tile], the most wanted first
var _ready_queue: Array[Dictionary] = []
var _choice: Dictionary = {}          # {task, ids, out} of the choice on its worker thread
var _chosen_view: Dictionary = {}     # the view the last choice was made for
var _choose_wanted := true
var _since_choice := 0.0
var _drawn_points := 0
var _relist_wanted := true
var _listing := false
var _preparing := {}                  # {id, key, job, project, name, told, cancelled} while a cloud's tree is asked for
var _fetches := 0
var _layer_codes := PackedInt32Array()
var _generation := 0
var _closing := false


func _init(style: PointCloudStyle = null) -> void:
	name = "PointClouds"
	_style = style if style != null else PointCloudStyle.new()


func _ready() -> void:
	_style.changed.connect(_on_style_changed)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.sources_changed.connect(_on_sources_changed)
	EventBus.source_list_changed.connect(relist)
	EventBus.layers_changed.connect(_on_layers_changed)
	EventBus.backend_state_changed.connect(func(state: int) -> void: if state == Backend.State.READY: relist())
	Origin.base_point_changed.connect(_on_base_point_changed)
	Backend.job_progress.connect(_on_job_progress)
	_run_listing()
	_run_preparing()
	for lane in LANES:
		_run_lane()


func _exit_tree() -> void:
	_closing = true
	_cancel_preparing()
	if not _choice.is_empty():
		WorkerThreadPool.wait_for_task_completion(_choice["task"])
		_choice.clear()
	_undefine_layers()


## Test seam: the Callable `(method, params, timeout) -> IpcEnvelope` the field asks through. Empty restores `Backend.request`.
func set_request(request: Callable) -> void:
	_request = request


func style() -> PointCloudStyle:
	return _style


## The camera the tiles are chosen for: the active rig's, or the headset's.
func set_camera(camera: Camera3D) -> void:
	_camera = camera


func relist() -> void:
	_relist_wanted = true


## The project's clouds, as `pointcloud.list` gave them.
func clouds() -> Array[Dictionary]:
	return _clouds


## Whether the project has a cloud that is shown.
func has_shown() -> bool:
	return _clouds.any(_is_shown)


func attached_count() -> int:
	return _tiles.size()


## The points of the tiles shown now.
func drawn_points() -> int:
	return _drawn_points


## The tiles requested since the start.
func fetch_count() -> int:
	return _fetches


func tree_of(cloud_id: String) -> PointCloudTree:
	return _trees.get(cloud_id)


## The attached tile `index` of a cloud, or null.
func tile_node(cloud_id: String, index: int) -> MeshInstance3D:
	return (_tiles.get(_name_of(cloud_id, index), {}) as Dictionary).get("node")


## True when nothing is on its way and every chosen tile is shown: a capture waits for it.
func settled() -> bool:
	if _relist_wanted or _listing or not _preparing.is_empty() or not _unprepared().is_empty() or _choose_wanted or not _choice.is_empty() or not _pending.is_empty() or not _queue.is_empty():
		return false
	return _ready_queue.is_empty()


func settle_name() -> String:
	return "pointclouds"


static func _name_of(cloud_id: String, index: int) -> String:
	return "%s/%d" % [cloud_id, index]


static func _is_shown(cloud: Dictionary) -> bool:
	return bool(cloud.get("shown", true)) and Session.layers().is_visible(PointCloudStyle.LAYER_ID)


# --- the frame ---------------------------------------------------------------------------------------------------------------------


func _process(delta: float) -> void:
	if _clouds.is_empty() and _tiles.is_empty():
		_choose_wanted = false
		return
	var started := Time.get_ticks_usec()
	_since_choice += delta
	_take_choice()
	_attach_ready()
	_start_choice()
	StreamingClock.charge(Time.get_ticks_usec() - started)


## The view of the camera as [method PointCloudTree.choose] takes it, or empty without a camera.
func view_now() -> Dictionary:
	if _camera == null or not is_instance_valid(_camera) or not _camera.is_inside_tree() or not Origin.has_base_point():
		return {}
	var eye := Origin.render_to_base_vector(_camera.global_position)
	var shift := Origin.render_to_base_vector(Vector3.ZERO)
	var planes: Array[Plane] = []
	var height := float(_camera.get_viewport().get_visible_rect().size.y)
	var parallel := _camera.projection == Camera3D.PROJECTION_ORTHOGONAL
	if Session.view().look() == ViewState.VR:
		# the head turns faster than tiles load, so in VR only what lies behind the viewer is left out
		planes.append(Plane(_camera.global_basis.z, eye))
	else:
		for plane in _camera.get_frustum():
			planes.append(Plane(plane.normal, plane.d + plane.normal.dot(shift)))
	var scale := height / maxf(_camera.size, 0.01) if parallel else 0.5 * height / tan(deg_to_rad(clampf(_camera.fov, 5.0, 150.0)) * 0.5)
	return {"eye": eye, "planes": planes, "scale": scale, "parallel": parallel, "finest_px": finest_px, "basis": _camera.global_basis}


static func _same_view(a: Dictionary, b: Dictionary) -> bool:
	if a.is_empty() or b.is_empty():
		return a.is_empty() == b.is_empty()
	return (a["eye"] as Vector3).distance_squared_to(b["eye"]) < 0.0025 and (a["basis"] as Basis).is_equal_approx(b["basis"]) \
		and is_equal_approx(a["scale"], b["scale"]) and a["parallel"] == b["parallel"]


func _start_choice() -> void:
	if not _choice.is_empty() or _since_choice < CHOOSE_EVERY_SEC:
		return
	var view := view_now()
	if not _choose_wanted and _same_view(view, _chosen_view):
		return
	_choose_wanted = false
	_since_choice = 0.0
	_chosen_view = view
	var trees: Array = []
	var ids := PackedStringArray()
	for cloud in _clouds:
		var tree: PointCloudTree = _trees.get(String(cloud["id"]))
		if tree != null and _is_shown(cloud):
			trees.append(tree)
			ids.append(tree.id)
	if view.is_empty() or trees.is_empty():
		_apply_choice({"tiles": [] as Array[Vector2i], "spacings": PackedFloat32Array(), "points": 0}, ids)
		return
	var out := {}
	var budget := _style.budget_for(Session.view().look())
	var task := WorkerThreadPool.add_task(func() -> void: out["found"] = PointCloudTree.choose(trees, view, budget))
	_choice = {"task": task, "ids": ids, "out": out, "generation": _generation}


func _take_choice() -> void:
	if _choice.is_empty() or not WorkerThreadPool.is_task_completed(_choice["task"]):
		return
	WorkerThreadPool.wait_for_task_completion(_choice["task"])
	var done := _choice
	_choice = {}
	if done["generation"] != _generation:
		_choose_wanted = true
		return
	_apply_choice(done["out"]["found"], done["ids"])


## Shows the chosen tiles that are attached, hides the others and queues the ones that are missing.
func _apply_choice(found: Dictionary, ids: PackedStringArray) -> void:
	_wanted.clear()
	_queue.clear()
	var frame := Engine.get_process_frames()
	var tiles: Array[Vector2i] = found["tiles"]
	for i in tiles.size():
		var cloud_id := ids[tiles[i].x]
		var tile_name := _name_of(cloud_id, tiles[i].y)
		_wanted[tile_name] = found["spacings"][i]
		if _tiles.has(tile_name):
			_tiles[tile_name]["used"] = frame
		elif not _pending.has(tile_name):
			_queue.append([tile_name, cloud_id, tiles[i].y])
	_show_wanted()
	_evict()


func _show_wanted() -> void:
	_drawn_points = 0
	for tile_name: String in _tiles:
		var tile: Dictionary = _tiles[tile_name]
		var node: MeshInstance3D = tile["node"]
		node.visible = _wanted.has(tile_name)
		if node.visible:
			_drawn_points += int(tile["points"])
			node.set_instance_shader_parameter(&"spacing", _wanted[tile_name])


## Frees the tiles shown longest ago while those held have more points than the budget and its share.
func _evict() -> void:
	var held := 0
	var spare: Array[Array] = []
	for tile_name: String in _tiles:
		held += int(_tiles[tile_name]["points"])
		if not _wanted.has(tile_name):
			spare.append([_tiles[tile_name]["used"], tile_name])
	var most := KEEP_SHARE * _style.budget_for(Session.view().look())
	if held <= most:
		return
	spare.sort()
	for entry in spare:
		if held <= most:
			return
		held -= int(_tiles[entry[1]]["points"])
		_free_tile(entry[1])


func _free_tile(tile_name: String) -> void:
	var node: Node = _tiles[tile_name]["node"]
	_tiles.erase(tile_name)
	remove_child(node)
	node.queue_free()


# --- the clouds --------------------------------------------------------------------------------------------------------------------


func _ask(method: String, params: Dictionary, timeout_s: float) -> IpcEnvelope:
	if _request.is_valid():
		return await _request.call(method, params, timeout_s)
	return await Backend.request(method, params, timeout_s)


func _run_listing() -> void:
	while not _closing and is_inside_tree():
		if _relist_wanted and (_request.is_valid() or Backend.state() == Backend.State.READY):
			_relist_wanted = false
			_listing = true
			await _list()
			_listing = false
		else:
			await get_tree().create_timer(IDLE_POLL_SEC).timeout


func _list() -> void:
	var generation := _generation
	var envelope := await _ask("pointcloud.list", {}, TILE_TIMEOUT_SEC)
	if _closing or not is_inside_tree() or generation != _generation:
		return
	if envelope.type != "res":
		var code := String(envelope.error.get("code", ""))
		if code == "E_NO_PROJECT" or code == "E_NO_SESSION":
			_take_clouds([])
		elif code == "E_BUSY" or code == "E_TIMEOUT":
			_relist_wanted = true
			await get_tree().create_timer(BUSY_BACKOFF_SEC).timeout
		return
	_take_clouds(envelope.result.get("clouds", []))


func _take_clouds(listed: Array) -> void:
	_clouds.clear()
	var keys := {}
	for entry: Variant in listed:
		var cloud: Dictionary = entry
		_clouds.append(cloud)
		keys[String(cloud["id"])] = String(cloud["key"])
	if not _preparing.is_empty() and not _is_wanted(_preparing["id"], _preparing["key"]):
		_cancel_preparing()  # its source is gone, hidden or another one now
	for cloud_id: String in _trees.keys():
		if keys.get(cloud_id, "") != (_trees[cloud_id] as PointCloudTree).key:
			_drop_cloud(cloud_id)
	_define_layers()
	_free_hidden()
	_choose_wanted = true
	clouds_changed.emit()


func _drop_cloud(cloud_id: String) -> void:
	_generation += 1
	_trees.erase(cloud_id)
	_materials.erase(cloud_id)
	for tile_name: String in _tiles.keys():
		if tile_name.begins_with(cloud_id + "/"):
			_free_tile(tile_name)


## Prepares the trees one after another, beside the listing: a list never waits for tiles that are being made.
func _run_preparing() -> void:
	while not _closing and is_inside_tree():
		var cloud := {} if _relist_wanted or _listing else _unprepared()
		if cloud.is_empty() or not (_request.is_valid() or Backend.state() == Backend.State.READY):
			await get_tree().create_timer(IDLE_POLL_SEC).timeout
		else:
			await _prepare(cloud)


## The first shown cloud whose tree is not read yet, or empty.
func _unprepared() -> Dictionary:
	for cloud in _clouds:
		var cloud_id := String(cloud["id"])
		if not _trees.has(cloud_id) and _is_shown(cloud) and _failed.get(cloud_id, "") != String(cloud["key"]):
			return cloud
	return {}


func _is_wanted(cloud_id: String, key: String) -> bool:
	return _clouds.any(func(cloud: Dictionary) -> bool: return cloud["id"] == cloud_id and cloud["key"] == key and _is_shown(cloud))


func _cancel_preparing() -> void:
	if _preparing.is_empty() or bool(_preparing["cancelled"]):
		return
	_preparing["cancelled"] = true
	if _request.is_valid():
		_request.call("job.cancel", {"job_id": _preparing["job"]}, TILE_TIMEOUT_SEC)
	else:
		Backend.cancel_job(_preparing["job"])


## Reads the tree of a shown cloud that has none yet. The backend makes the display tiles first when this computer has none.
func _prepare(cloud: Dictionary) -> void:
	var cloud_id := String(cloud["id"])
	var generation := _generation
	var job := Backend.new_job_id()
	var told := not bool(cloud.get("ready", true))
	_preparing = {"job": job, "id": cloud_id, "key": String(cloud["key"]), "name": String(cloud.get("name", "")), "told": told,
		"project": Session.project_id(), "cancelled": false}
	if told:
		_report_progress(0)
	var envelope := await _ask("pointcloud.tiles", {"cloud_id": cloud_id, "job_id": job}, PREPARE_TIMEOUT_SEC)
	_preparing = {}
	if _closing or not is_inside_tree() or generation != _generation or not _is_wanted(cloud_id, String(cloud["key"])):
		return
	if envelope.type != "res":
		if Backend.is_cancelled(envelope):
			return
		if String(envelope.error.get("code", "")) == "E_BUSY":
			await get_tree().create_timer(BUSY_BACKOFF_SEC).timeout
			return
		_failed[cloud_id] = String(cloud["key"])
		EventBus.status_message.emit(Messages.of_error(envelope.error))
		return
	if told:
		EventBus.status_message.emit(tr("The point cloud “%s” is ready.") % String(cloud.get("name", "")))
	var tree := PointCloudTree.of(envelope.result, envelope.blobs)
	if tree == null:
		_failed[cloud_id] = String(cloud["key"])
		return
	_trees[cloud_id] = tree
	_materials[cloud_id] = PointCloudMaterials.for_tiles(cloud, _style)
	_choose_wanted = true
	clouds_changed.emit()  # its points can be searched now, so the cross-section asks again


func _on_job_progress(job_id: String, progress: Dictionary) -> void:
	if not _preparing.is_empty() and job_id == _preparing["job"] and bool(_preparing["told"]):
		_report_progress(int(progress.get("done", 0)))


func _report_progress(percent: int) -> void:
	EventBus.status_message.emit(tr("Preparing the point cloud “%s” for display: %s %%") % [_preparing["name"], Fmt.count(percent)])


## A source of a kind came or was read again: the trees of this kind are read again, since a reload may have made new tiles.
func _on_sources_changed(kind: String) -> void:
	if kind == "pointcloud":
		_failed.clear()
		for cloud_id: String in _trees.keys():
			_drop_cloud(cloud_id)
	relist()


## The project or something in it was replaced: a cloud whose key is the same keeps its tiles.
func _on_project_changed() -> void:
	_failed.clear()
	if not _preparing.is_empty() and _preparing["project"] != Session.project_id():
		_cancel_preparing()
	relist()


## The tiles' origins are relative to the base point, so every tree is read again.
func _on_base_point_changed(_easting: float, _northing: float, _height: float) -> void:
	_generation += 1
	for cloud_id: String in _trees.keys():
		_drop_cloud(cloud_id)
	_clouds.clear()
	_queue.clear()
	_wanted.clear()
	_drawn_points = 0
	relist()


func _on_style_changed() -> void:
	for material: ShaderMaterial in _materials.values():
		PointCloudMaterials.apply(material, _style)
	_choose_wanted = true


func _on_layers_changed() -> void:
	for material: ShaderMaterial in _materials.values():
		PointCloudMaterials.apply(material, _style)
	_free_hidden()
	if not _preparing.is_empty() and not _is_wanted(_preparing["id"], _preparing["key"]):
		_cancel_preparing()  # it was hidden
	_choose_wanted = true
	if _clouds.any(func(cloud: Dictionary) -> bool: return _is_shown(cloud) and not _trees.has(String(cloud["id"]))):
		relist()


## Frees the tiles of the clouds that are not shown.
func _free_hidden() -> void:
	var shown := {}
	for cloud in _clouds:
		if _is_shown(cloud):
			shown[String(cloud["id"])] = true
	_queue = _queue.filter(func(entry: Array) -> bool: return shown.has(entry[1]))
	for tile_name: String in _tiles.keys():
		if not shown.has(tile_name.get_slice("/", 0)):
			_free_tile(tile_name)
	for tile_name: String in _wanted.keys():
		if not shown.has(tile_name.get_slice("/", 0)):
			_wanted.erase(tile_name)
	_show_wanted()


## One layer for the clouds, and one per class any of them holds; none without a cloud. A layer that stays keeps its eye.
func _define_layers() -> void:
	var codes := {}
	for cloud in _clouds:
		for entry: Dictionary in cloud.get("classes", []):
			codes[int(entry["code"])] = true
	var wanted := PackedInt32Array(codes.keys())
	wanted.sort()
	if wanted == _layer_codes:
		return
	var layers := Session.layers()
	var known := _layer_codes
	_layer_codes = wanted
	for code in known:
		if not codes.has(code):
			layers.undefine(PointCloudStyle.class_layer(code))
	if wanted.is_empty():
		layers.undefine(PointCloudStyle.LAYER_ID)
		return
	if known.is_empty():
		layers.define(PointCloudStyle.LAYER_ID, tr("Point clouds"))
	for code in wanted:
		if not known.has(code):
			layers.define(PointCloudStyle.class_layer(code), PointCloudStyle.class_title(code))


func _undefine_layers() -> void:
	if _layer_codes.is_empty():
		return
	for code in _layer_codes:
		Session.layers().undefine(PointCloudStyle.class_layer(code))
	Session.layers().undefine(PointCloudStyle.LAYER_ID)
	_layer_codes = PackedInt32Array()


# --- the tiles ---------------------------------------------------------------------------------------------------------------------


func _run_lane() -> void:
	while not _closing and is_inside_tree():
		if _queue.is_empty() or not (_request.is_valid() or Backend.state() == Backend.State.READY):
			await get_tree().create_timer(IDLE_POLL_SEC).timeout
		else:
			var next: Array = _queue.pop_front()
			await _fetch(next[0], next[1], next[2])


func _fetch(tile_name: String, cloud_id: String, index: int) -> void:
	var tree: PointCloudTree = _trees.get(cloud_id)
	if tree == null or _pending.has(tile_name) or _tiles.has(tile_name):
		return
	_pending[tile_name] = true
	_fetches += 1
	var generation := _generation
	var envelope := await _ask("pointcloud.tile", {"cloud_id": cloud_id, "tile": index, "key": tree.key}, TILE_TIMEOUT_SEC)
	if _closing or not is_inside_tree():
		return
	if envelope.type != "res" or generation != _generation:
		_pending.erase(tile_name)
		_choose_wanted = true
		var code := String(envelope.error.get("code", ""))
		if code == "E_NOT_FOUND" and generation == _generation:  # the cache was emptied, or the cloud changed
			_drop_cloud(cloud_id)
			relist()
		elif envelope.type != "res":
			await get_tree().create_timer(BUSY_BACKOFF_SEC).timeout
		return
	_ready_queue.append({
		"name": tile_name, "cloud_id": cloud_id, "index": index, "generation": generation, "points": int(envelope.result.get("count", 0)),
		"xyz": envelope.blobs.get("xyz", PackedVector3Array()), "colour": envelope.blobs.get("colour", PackedByteArray()),
		"intensity": envelope.blobs.get("intensity", PackedByteArray()),
	})


## The points of a tile as a mesh, or null for a reply whose arrays do not agree. The bytes go to the vertices' custom data as they came.
static func mesh_of(xyz: PackedVector3Array, colour: PackedByteArray, intensity: PackedByteArray) -> ArrayMesh:
	if xyz.is_empty() or colour.size() != 4 * xyz.size() or intensity.size() != 4 * xyz.size():
		return null
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = xyz
	arrays[Mesh.ARRAY_CUSTOM0] = colour
	arrays[Mesh.ARRAY_CUSTOM1] = intensity
	var format := (Mesh.ARRAY_CUSTOM_RGBA8_UNORM << Mesh.ARRAY_FORMAT_CUSTOM0_SHIFT) | (Mesh.ARRAY_CUSTOM_RGBA8_UNORM << Mesh.ARRAY_FORMAT_CUSTOM1_SHIFT)
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_POINTS, arrays, [], {}, format)
	return mesh


func _attach_ready() -> void:
	for turn in mini(ATTACH_PER_FRAME, _ready_queue.size()):
		_attach(_ready_queue.pop_front())


func _attach(job: Dictionary) -> void:
	var tile_name: String = job["name"]
	_pending.erase(tile_name)
	var tree: PointCloudTree = _trees.get(job["cloud_id"])
	if job["generation"] != _generation or tree == null:
		_choose_wanted = true
		return
	var cloud_id: String = job["cloud_id"]
	if not _clouds.any(func(cloud: Dictionary) -> bool: return String(cloud["id"]) == cloud_id and _is_shown(cloud)):
		return  # hidden while the tile was on its way
	var mesh := mesh_of(job["xyz"], job["colour"], job["intensity"])
	if mesh == null:
		return
	var origin := tree.origin_of(job["index"])
	var node := MeshInstance3D.new()
	node.mesh = mesh
	node.material_override = _materials[cloud_id]
	node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	node.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	node.set_instance_shader_parameter(&"tile_height", origin[1])
	Origin.place(node, origin)
	add_child(node)
	StreamingClock.count(&"point_tile")
	_tiles[tile_name] = {"node": node, "points": job["points"], "used": Engine.get_process_frames()}
	node.visible = _wanted.has(tile_name)
	if node.visible:
		_drawn_points += int(job["points"])
		node.set_instance_shader_parameter(&"spacing", _wanted[tile_name])


# --- the point under the pointer ----------------------------------------------------------------------------------------------------


## Coroutine. The scan's point under `screen` (pixels of `camera`'s view) within `reach_px`: (E, N, H) in float64, or empty when there is
## none. The backend searches every point of the shown clouds, so a point that is not loaded is found too.
func pick(camera: Camera3D, screen: Vector2, reach_px: float = 6.0) -> PackedFloat64Array:
	if camera == null or not has_shown():
		return PackedFloat64Array()
	var from := camera.project_ray_origin(screen)
	var along := camera.project_ray_normal(screen)
	var height := camera.get_viewport().get_visible_rect().size.y
	var aperture := reach_px * 2.0 * tan(deg_to_rad(camera.fov) * 0.5) / height
	if camera.projection == Camera3D.PROJECTION_ORTHOGONAL:
		var drop := maxf(1.0, Origin.render_to_base(from)[1] - _middle_height())
		aperture = reach_px * camera.size / height / drop
	var at := Origin.from_render(from)
	var envelope := await _ask("pointcloud.pick", {
		"origin": [at[0], at[1], at[2]], "direction": [along.x, -along.z, along.y], "aperture": clampf(aperture, 1e-5, 0.2),
		"reach_m": 5000.0, "hidden_classes": Array(PointCloudStyle.hidden_classes()),
	}, TILE_TIMEOUT_SEC)
	var point: Variant = envelope.result.get("point") if envelope != null and envelope.type == "res" else null
	if point == null:
		return PackedFloat64Array()
	return PackedFloat64Array([float(point["e"]), float(point["n"]), float(point["h"])])


func _middle_height() -> float:
	var total := 0.0
	var shown := 0
	for cloud in _clouds:
		if _is_shown(cloud):
			total += (float(cloud["bounds"][1]) + float(cloud["bounds"][4])) * 0.5
			shown += 1
	return total / maxf(1.0, shown)

class_name RealityMeshField
extends Node3D
## The photogrammetric meshes in the 3D view (T-319): lists the project's meshes (`realitymesh.list`), reads each mesh's tree of display tiles
## (`realitymesh.tiles`) and streams the tiles the view needs (`realitymesh.tile`) within the budget of triangles and of picture memory of its
## [RealityMeshStyle].
##
## The division of labour is that of [PointCloudField]: `_process` starts the choice of tiles on a worker thread when the camera has moved and
## takes its answer, a listing coroutine lists the meshes and prepares their trees (as a job, when this computer has no tiles yet), and
## [constant LANES] fetch lanes request the queued tiles. A tile's JPEG is decoded and given its smaller copies on a worker thread; one tile a
## frame enters the scene.
##
## A tile is drawn instead of those below it, so what is drawn at any time is [method RealityMeshTree.cover]: the chosen tiles, and in place of
## one that is still on its way a coarser one, never both. The tiles of a hidden mesh are freed at once. The others stay until the tiles held
## pass the budget by [constant KEEP_SHARE], and those used longest ago go first.
##
## The tiles are placed at their float64 origins through [Origin]. A mesh is context: nothing of it can be selected or moved.

## The meshes listed changed, or one of them is ready.
signal meshes_changed()

const TILE_SHADER := preload("res://addons/coypu_realitymesh/reality_mesh.gdshader")
const LANES := 3
const KEEP_SHARE := 1.5
const IDLE_POLL_SEC := 0.05
const CHOOSE_EVERY_SEC := 0.12
const BUSY_BACKOFF_SEC := 0.25
const PREPARE_TIMEOUT_SEC := 7200.0
const TILE_TIMEOUT_SEC := 30.0
const PICK_REACH_M := 5000.0

var _request := Callable()
var _style: RealityMeshStyle
var _camera: Camera3D
var _meshes: Array[Dictionary] = []   # `realitymesh.list`
var _trees: Dictionary = {}           # mesh id -> RealityMeshTree
var _failed: Dictionary = {}          # mesh id -> the key whose tree could not be read, until the project's sources change
var _tiles: Dictionary = {}           # "id/tile" -> {node, mesh_id, index, triangles, pixels, used}
var _pending: Dictionary = {}         # "id/tile" -> true from the request until attached or dropped
var _cuts: Dictionary = {}            # mesh id -> the chosen tiles, a set
var _wanted: Dictionary = {}          # "id/tile" -> true: the chosen tiles and those above them
var _queue: Array[Array] = []         # [name, mesh id, tile], the coarsest first
var _decoding: Array[Dictionary] = [] # {task, job} of the pictures on their worker threads
var _choice: Dictionary = {}          # {task, ids, out} of the choice on its worker thread
var _chosen_view: Dictionary = {}     # the view the last choice was made for
var _choose_wanted := true
var _since_choice := 0.0
var _drawn := Vector2i.ZERO           # the tiles and the triangles shown now
var _relist_wanted := true
var _listing := false
var _preparing := {}                  # {id, key, job, project, name, told, cancelled} while a mesh's tree is asked for
var _fetches := 0
var _layer_defined := false
var _generation := 0
var _closing := false


func _init(style: RealityMeshStyle = null) -> void:
	name = "RealityMeshes"
	_style = style if style != null else RealityMeshStyle.new()


func _ready() -> void:
	_style.changed.connect(func() -> void: _choose_wanted = true)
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
	for entry in _decoding:
		WorkerThreadPool.wait_for_task_completion(entry["task"])
	_decoding.clear()
	if _layer_defined:
		Session.layers().undefine(RealityMeshStyle.LAYER_ID)


## Test seam: the Callable `(method, params, timeout) -> IpcEnvelope` the field asks through. Empty restores `Backend.request`.
func set_request(request: Callable) -> void:
	_request = request


func style() -> RealityMeshStyle:
	return _style


## The camera the tiles are chosen for: the active rig's, or the headset's.
func set_camera(camera: Camera3D) -> void:
	_camera = camera


func relist() -> void:
	_relist_wanted = true


## The project's meshes, as `realitymesh.list` gave them.
func meshes() -> Array[Dictionary]:
	return _meshes


## Whether the project has a mesh that is shown.
func has_shown() -> bool:
	return _meshes.any(_is_shown)


func attached_count() -> int:
	return _tiles.size()


func drawn_tiles() -> int:
	return _drawn.x


## The triangles of the tiles shown now.
func drawn_triangles() -> int:
	return _drawn.y


## The tiles requested since the start.
func fetch_count() -> int:
	return _fetches


## The attached tile `index` of a mesh, or null.
func tile_node(mesh_id: String, index: int) -> MeshInstance3D:
	return (_tiles.get(_name_of(mesh_id, index), {}) as Dictionary).get("node")


## True when nothing is on its way and every chosen tile is shown: a capture waits for it.
func settled() -> bool:
	if _relist_wanted or _listing or not _preparing.is_empty() or not _unprepared().is_empty() or _choose_wanted or not _choice.is_empty() or not _pending.is_empty() or not _queue.is_empty():
		return false
	return _decoding.is_empty()


func settle_name() -> String:
	return "realitymeshes"


static func _name_of(mesh_id: String, index: int) -> String:
	return "%s/%d" % [mesh_id, index]


static func _is_shown(mesh: Dictionary) -> bool:
	return bool(mesh.get("shown", true)) and float(mesh.get("opacity", 1.0)) > 0.0 and Session.layers().is_visible(RealityMeshStyle.LAYER_ID)


# --- the frame ---------------------------------------------------------------------------------------------------------------------


func _process(delta: float) -> void:
	if _meshes.is_empty() and _tiles.is_empty() and _decoding.is_empty():
		_choose_wanted = false
		return
	var started := Time.get_ticks_usec()
	_since_choice += delta
	_take_choice()
	_attach_next()
	_start_choice()
	StreamingClock.charge(Time.get_ticks_usec() - started)


## The view of the camera as [method RealityMeshTree.choose] takes it, or empty without a camera.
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
	return {"eye": eye, "planes": planes, "scale": scale, "parallel": parallel, "basis": _camera.global_basis}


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
	for mesh in _meshes:
		var tree: RealityMeshTree = _trees.get(String(mesh["id"]))
		if tree != null and _is_shown(mesh):
			trees.append(tree)
			ids.append(tree.id)
	if view.is_empty() or trees.is_empty():
		_apply_choice([], ids)
		return
	var out := {}
	var budget := _style.budget_for(Session.view().look())
	var task := WorkerThreadPool.add_task(func() -> void: out["found"] = RealityMeshTree.choose(trees, view, budget))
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
	_apply_choice(done["out"]["found"]["tiles"], done["ids"])


## Takes the chosen tiles: draws what stands for them now, and queues the ones that are missing.
func _apply_choice(tiles: Array, ids: PackedStringArray) -> void:
	_cuts.clear()
	_wanted.clear()
	_queue.clear()
	for entry: Vector2i in tiles:
		var cut: Dictionary = _cuts.get_or_add(ids[entry.x], {})
		cut[entry.y] = true
	var frame := Engine.get_process_frames()
	for mesh_id: String in _cuts:
		for tile in (_trees[mesh_id] as RealityMeshTree).wanted_for(_cuts[mesh_id]):
			var tile_name := _name_of(mesh_id, tile)
			_wanted[tile_name] = true
			if _tiles.has(tile_name):
				_tiles[tile_name]["used"] = frame
			elif not _pending.has(tile_name):
				_queue.append([tile_name, mesh_id, tile])
	_show_cover()
	_evict()


func _show_cover() -> void:
	var drawn := {}
	for mesh_id: String in _cuts:
		var tree: RealityMeshTree = _trees.get(mesh_id)
		if tree == null:
			continue
		var loaded := {}
		for tile: Dictionary in _tiles.values():
			if tile["mesh_id"] == mesh_id:
				loaded[tile["index"]] = true
		for index in tree.cover(_cuts[mesh_id], loaded):
			drawn[_name_of(mesh_id, index)] = true
	_drawn = Vector2i.ZERO
	for tile_name: String in _tiles:
		var tile: Dictionary = _tiles[tile_name]
		(tile["node"] as MeshInstance3D).visible = drawn.has(tile_name)
		if drawn.has(tile_name):
			_drawn += Vector2i(1, tile["triangles"])


## Frees the tiles used longest ago while those held pass the budget and its share.
func _evict() -> void:
	var held := Vector2.ZERO
	var spare: Array[Array] = []
	for tile_name: String in _tiles:
		var tile: Dictionary = _tiles[tile_name]
		held += Vector2(tile["triangles"], tile["pixels"])
		if not _wanted.has(tile_name) and not (tile["node"] as MeshInstance3D).visible:
			spare.append([tile["used"], tile_name])
	var budget := _style.budget_for(Session.view().look())
	var most := KEEP_SHARE * Vector2(budget["triangles"], budget["pixels"])
	spare.sort()
	for entry in spare:
		if held.x <= most.x and held.y <= most.y:
			return
		var tile: Dictionary = _tiles[entry[1]]
		held -= Vector2(tile["triangles"], tile["pixels"])
		_free_tile(entry[1])


func _free_tile(tile_name: String) -> void:
	var node: Node = _tiles[tile_name]["node"]
	_tiles.erase(tile_name)
	remove_child(node)
	node.queue_free()


# --- the meshes --------------------------------------------------------------------------------------------------------------------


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
	var envelope := await _ask("realitymesh.list", {}, TILE_TIMEOUT_SEC)
	if _closing or not is_inside_tree() or generation != _generation:
		return
	if envelope.type != "res":
		var code := String(envelope.error.get("code", ""))
		if code == "E_NO_PROJECT" or code == "E_NO_SESSION":
			_take_meshes([])
		elif code == "E_BUSY" or code == "E_TIMEOUT":
			_relist_wanted = true
			await get_tree().create_timer(BUSY_BACKOFF_SEC).timeout
		return
	_take_meshes(envelope.result.get("meshes", []))


func _take_meshes(listed: Array) -> void:
	_meshes.clear()
	var keys := {}
	var opacities := {}
	for entry: Variant in listed:
		var mesh: Dictionary = entry
		_meshes.append(mesh)
		keys[String(mesh["id"])] = String(mesh["key"])
		opacities[String(mesh["id"])] = float(mesh.get("opacity", 1.0))
	if not _preparing.is_empty() and not _is_wanted(_preparing["id"], _preparing["key"]):
		_cancel_preparing()  # its source is gone, hidden or another one now
	for mesh_id: String in _trees.keys():
		if keys.get(mesh_id, "") != (_trees[mesh_id] as RealityMeshTree).key:
			_drop_mesh(mesh_id)
	for tile: Dictionary in _tiles.values():
		(tile["node"] as MeshInstance3D).set_instance_shader_parameter(&"opacity", opacities.get(tile["mesh_id"], 1.0))
	if _layer_defined == _meshes.is_empty():
		_layer_defined = not _meshes.is_empty()
		if _layer_defined:
			Session.layers().define(RealityMeshStyle.LAYER_ID, tr("Photogrammetric meshes"))
		else:
			Session.layers().undefine(RealityMeshStyle.LAYER_ID)
	_free_hidden()
	_choose_wanted = true
	meshes_changed.emit()


func _drop_mesh(mesh_id: String) -> void:
	_generation += 1
	_trees.erase(mesh_id)
	_cuts.erase(mesh_id)
	for tile_name: String in _tiles.keys():
		if _tiles[tile_name]["mesh_id"] == mesh_id:
			_free_tile(tile_name)


## Prepares the trees one after another, beside the listing: a list never waits for tiles that are being made.
func _run_preparing() -> void:
	while not _closing and is_inside_tree():
		var mesh := {} if _relist_wanted or _listing else _unprepared()
		if mesh.is_empty() or not (_request.is_valid() or Backend.state() == Backend.State.READY):
			await get_tree().create_timer(IDLE_POLL_SEC).timeout
		else:
			await _prepare(mesh)


## The first shown mesh whose tree is not read yet, or empty.
func _unprepared() -> Dictionary:
	for mesh in _meshes:
		var mesh_id := String(mesh["id"])
		if not _trees.has(mesh_id) and _is_shown(mesh) and _failed.get(mesh_id, "") != String(mesh["key"]):
			return mesh
	return {}


func _is_wanted(mesh_id: String, key: String) -> bool:
	return _meshes.any(func(mesh: Dictionary) -> bool: return mesh["id"] == mesh_id and mesh["key"] == key and _is_shown(mesh))


func _cancel_preparing() -> void:
	if _preparing.is_empty() or bool(_preparing["cancelled"]):
		return
	_preparing["cancelled"] = true
	if _request.is_valid():
		_request.call("job.cancel", {"job_id": _preparing["job"]}, TILE_TIMEOUT_SEC)
	else:
		Backend.cancel_job(_preparing["job"])


## Reads the tree of a shown mesh that has none yet. The backend makes the display tiles first when this computer has none.
func _prepare(mesh: Dictionary) -> void:
	var mesh_id := String(mesh["id"])
	var generation := _generation
	var job := Backend.new_job_id()
	var told := not bool(mesh.get("ready", true))
	_preparing = {"job": job, "id": mesh_id, "key": String(mesh["key"]), "name": String(mesh.get("name", "")), "told": told,
		"project": Session.project_id(), "cancelled": false}
	if told:
		_report_progress(0)
	var envelope := await _ask("realitymesh.tiles", {"mesh_id": mesh_id, "job_id": job}, PREPARE_TIMEOUT_SEC)
	_preparing = {}
	if _closing or not is_inside_tree() or generation != _generation or not _is_wanted(mesh_id, String(mesh["key"])):
		return
	if envelope.type != "res":
		if Backend.is_cancelled(envelope):
			return
		if String(envelope.error.get("code", "")) == "E_BUSY":
			await get_tree().create_timer(BUSY_BACKOFF_SEC).timeout
			return
		_failed[mesh_id] = String(mesh["key"])
		EventBus.status_message.emit(Messages.of_error(envelope.error))
		return
	if told:
		EventBus.status_message.emit(tr("The photogrammetric mesh “%s” is ready.") % String(mesh.get("name", "")))
	var tree := RealityMeshTree.of(envelope.result, envelope.blobs)
	if tree == null:
		_failed[mesh_id] = String(mesh["key"])
		return
	_trees[mesh_id] = tree
	_choose_wanted = true
	meshes_changed.emit()


func _on_job_progress(job_id: String, progress: Dictionary) -> void:
	if not _preparing.is_empty() and job_id == _preparing["job"] and bool(_preparing["told"]):
		_report_progress(int(progress.get("done", 0)))


func _report_progress(percent: int) -> void:
	EventBus.status_message.emit(tr("Preparing the photogrammetric mesh “%s” for display: %s %%") % [_preparing["name"], Fmt.count(percent)])


## A source of a kind came or was read again: the trees of this kind are read again, since a reload may have made new tiles.
func _on_sources_changed(kind: String) -> void:
	if kind == "reality_mesh":
		_failed.clear()
		for mesh_id: String in _trees.keys():
			_drop_mesh(mesh_id)
	relist()


## The project or something in it was replaced: a mesh whose key is the same keeps its tiles.
func _on_project_changed() -> void:
	_failed.clear()
	if not _preparing.is_empty() and _preparing["project"] != Session.project_id():
		_cancel_preparing()
	relist()


## The tiles' origins are relative to the base point, so every tree is read again.
func _on_base_point_changed(_easting: float, _northing: float, _height: float) -> void:
	_generation += 1
	for mesh_id: String in _trees.keys():
		_drop_mesh(mesh_id)
	_meshes.clear()
	_queue.clear()
	_wanted.clear()
	_drawn = Vector2i.ZERO
	relist()


func _on_layers_changed() -> void:
	_free_hidden()
	if not _preparing.is_empty() and not _is_wanted(_preparing["id"], _preparing["key"]):
		_cancel_preparing()  # it was hidden
	_choose_wanted = true
	if _meshes.any(func(mesh: Dictionary) -> bool: return _is_shown(mesh) and not _trees.has(String(mesh["id"]))):
		relist()


## Frees the tiles of the meshes that are not shown.
func _free_hidden() -> void:
	var shown := _shown_ids()
	_queue = _queue.filter(func(entry: Array) -> bool: return shown.has(entry[1]))
	for tile_name: String in _tiles.keys():
		if not shown.has(_tiles[tile_name]["mesh_id"]):
			_free_tile(tile_name)
	for mesh_id: String in _cuts.keys():
		if not shown.has(mesh_id):
			_cuts.erase(mesh_id)
	_show_cover()


func _shown_ids() -> Dictionary:
	var shown := {}
	for mesh in _meshes:
		if _is_shown(mesh):
			shown[String(mesh["id"])] = float(mesh.get("opacity", 1.0))
	return shown


# --- the tiles ---------------------------------------------------------------------------------------------------------------------


func _run_lane() -> void:
	while not _closing and is_inside_tree():
		if _queue.is_empty() or _decoding.size() >= 2 * LANES or not (_request.is_valid() or Backend.state() == Backend.State.READY):
			await get_tree().create_timer(IDLE_POLL_SEC).timeout
		else:
			var next: Array = _queue.pop_front()
			await _fetch(next[0], next[1], next[2])


func _fetch(tile_name: String, mesh_id: String, index: int) -> void:
	var tree: RealityMeshTree = _trees.get(mesh_id)
	if tree == null or _pending.has(tile_name) or _tiles.has(tile_name):
		return
	_pending[tile_name] = true
	_fetches += 1
	var generation := _generation
	var envelope := await _ask("realitymesh.tile", {"mesh_id": mesh_id, "tile": index, "key": tree.key}, TILE_TIMEOUT_SEC)
	if _closing or not is_inside_tree():
		return
	if envelope.type != "res" or generation != _generation:
		_pending.erase(tile_name)
		_choose_wanted = true
		if envelope.type != "res" and String(envelope.error.get("code", "")) == "E_NOT_FOUND" and generation == _generation:
			_drop_mesh(mesh_id)  # the cache was emptied, or the mesh changed
			relist()
		elif envelope.type != "res":
			await get_tree().create_timer(BUSY_BACKOFF_SEC).timeout
		return
	var job := {"name": tile_name, "mesh_id": mesh_id, "index": index, "generation": generation, "blobs": envelope.blobs}
	job["pixels"] = tree.pixels[index]
	var task := WorkerThreadPool.add_task(func() -> void: job["picture"] = decoded(job["blobs"].get("picture", PackedByteArray()), job["pixels"]))
	_decoding.append({"task": task, "job": job})


## The picture with its smaller copies, or null when the bytes are not the JPEG of `pixels` that the tree announced.
static func decoded(bytes: PackedByteArray, pixels: int) -> Image:
	var image := Image.new()
	if bytes.is_empty() or image.load_jpg_from_buffer(bytes) != OK or image.get_width() * image.get_height() != pixels:
		return null
	image.generate_mipmaps()
	return image


## The triangles of a tile, or null for a reply whose arrays do not agree.
static func mesh_of(blobs: Dictionary) -> ArrayMesh:
	var xyz: PackedVector3Array = blobs.get("xyz", PackedVector3Array())
	var normals: PackedVector3Array = blobs.get("normals", PackedVector3Array())
	var pairs: PackedFloat32Array = blobs.get("uvs", PackedFloat32Array())
	var indices: PackedInt32Array = blobs.get("indices", PackedInt32Array())
	if xyz.is_empty() or normals.size() != xyz.size() or pairs.size() != 2 * xyz.size() or indices.is_empty() or indices.size() % 3 != 0:
		return null
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = xyz
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = pairs.to_byte_array().to_vector2_array()
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


func _attach_next() -> void:
	for at in _decoding.size():
		if WorkerThreadPool.is_task_completed(_decoding[at]["task"]):
			var entry: Dictionary = _decoding.pop_at(at)
			WorkerThreadPool.wait_for_task_completion(entry["task"])
			_attach(entry["job"])
			return


func _attach(job: Dictionary) -> void:
	var tile_name: String = job["name"]
	var mesh_id: String = job["mesh_id"]
	_pending.erase(tile_name)
	var tree: RealityMeshTree = _trees.get(mesh_id)
	if job["generation"] != _generation or tree == null:
		_choose_wanted = true
		return
	var shown := _shown_ids()
	var mesh := mesh_of(job["blobs"]) if shown.has(mesh_id) else null
	if mesh == null or job["picture"] == null:
		return  # hidden while the tile was on its way, or not what the tree announced
	var material := ShaderMaterial.new()
	material.shader = TILE_SHADER
	material.set_shader_parameter(&"picture", ImageTexture.create_from_image(job["picture"]))
	var node := MeshInstance3D.new()
	node.mesh = mesh
	node.material_override = material
	node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	node.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	node.set_instance_shader_parameter(&"opacity", shown[mesh_id])
	Origin.place(node, tree.origin_of(job["index"]))
	node.visible = false
	add_child(node)
	StreamingClock.count(&"mesh_tile")
	_tiles[tile_name] = {
		"node": node, "mesh_id": mesh_id, "index": job["index"], "triangles": tree.triangles[job["index"]], "pixels": job["pixels"],
		"used": Engine.get_process_frames(),
	}
	_show_cover()


# --- the point under the pointer ----------------------------------------------------------------------------------------------------


## Coroutine. The first point of the shown meshes' surfaces under `screen` (pixels of `camera`'s view): (E, N, H) in float64, or empty when
## there is none. The backend searches the meshes themselves, so the point is exact where a coarse tile is drawn.
func pick(camera: Camera3D, screen: Vector2) -> PackedFloat64Array:
	if camera == null or not has_shown():
		return PackedFloat64Array()
	var at := Origin.from_render(camera.project_ray_origin(screen))
	var along := camera.project_ray_normal(screen)
	var envelope := await _ask("realitymesh.pick", {
		"origin": [at[0], at[1], at[2]], "direction": [along.x, -along.z, along.y], "reach_m": PICK_REACH_M,
	}, TILE_TIMEOUT_SEC)
	var point: Variant = envelope.result.get("point") if envelope != null and envelope.type == "res" else null
	if point == null:
		return PackedFloat64Array()
	return PackedFloat64Array([float(point["e"]), float(point["n"]), float(point["h"])])

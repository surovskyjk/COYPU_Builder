class_name XrPointingCollision
extends Node3D
## The collision VR points with (T-238, contract 3; ADR 0026 §4, ADR 0007): built from what the client already holds, and used for
## pointing only. Nothing moves against it and nothing collides with it; it answers ray casts ([method cast]).
##
## - **The terrain** is cast analytically against the displayed tiles' height grids ([method heightfield_hit]): each tile's 129 × 129
##   heights, in the triangles [HeightfieldMesh] draws, NaN cells left open. It costs nothing to build, follows the tiles as they stream,
##   and needs no physics shape, so no cell size and no hole has to be mapped onto a [HeightMapShape3D].
## - **The meshes** nearby (the track, the corridor's surfaces, the structures and the platforms, each from a source the scene registers
##   with [method add_source]) become static bodies on the collision layer [constant LAYER_NAME] only, with trimesh shapes. A mesh is
##   taken while its bounds lie within [constant NEAR_M] of the viewpoint, and its body is freed beyond [constant FAR_M].
##
## A body carries `entity_id` and `kind` as metadata and is placed through [Origin] at its mesh's float64 anchor, under this node, which
## keeps an identity transform: it sits beside the world node, not under it, so a transformed world node (T-238 B's table-top) never
## scales it. Positions in and out of [method cast] are in this node's frame: render space, relative to the world node.
##
## The scene tree hands a moved body's transform to the physics server only when it flushes its transform notifications, once a frame.
## A ray cast right after a placement or a shift would meet the body where it was, so each placement, and each shift, gives the server
## the body's transform at once ([method _sync]).
##
## The faces are prepared on a worker thread (the triangles in the anchor's frame, cut into pieces of [constant PIECE_TRIANGLES]), as a
## high-priority task, so the ray meets the rails even while the engine's few ordinary places are taken by its shaders (F547). The
## main thread takes the mesh's arrays and makes the shapes, and spends at most [constant FRAME_BUDGET_USEC] µs a frame on it all: it
## starts a read or a shape only when its predicted cost fits in what is left of the frame's budget. The cost is predicted from the
## size (vertices read, triangles shaped) at the rate measured so far, which rises at once with a slower sample and falls slowly. The
## time it spent is kept per frame ([method frame_times_usec]), and the time of each kind of step ([method step_times_usec]).
##
## The budget is shared with the rest of the frame's streaming (T-240, ADR 0026 §5): what the terrain, the context and the track builds
## have charged to [StreamingClock] before the step is taken from it, so the step's own work fits in what the frame has left.
##
## The arrays are the ones the mesh's builder kept on the CPU ([MeshFaces]): the track's chunks, the structures' and the platforms'
## meshes keep theirs. A mesh without them is read back from the renderer, which on Forward+ copies it from the graphics card: with
## the track read back, the upkeep's p99 on the target PC was 11 ms a frame. Such a read's cost is predicted, so it runs alone.

const LAYER_NAME := "pointing"
## The physics layer of the pointing bodies: layer 20, which nothing else in the app uses.
const LAYER_BIT := 1 << 19
const NEAR_M := 300.0
const FAR_M := 400.0
const FRAME_BUDGET_USEC := 2000
## The part of the budget kept free of predicted work, for the error of the prediction: a step is not cut off once started.
const MARGIN_USEC := 300
const PIECE_TRIANGLES := 512
## The first rates, µs per vertex read and per triangle shaped, before any is measured: on the slow side.
const READ_USEC_PER_VERTEX := 0.2
const SHAPE_USEC_PER_TRIANGLE := 1.5
## How fast a measured rate lower than the current one pulls it down.
const RATE_EASE := 0.05
## A pass over the sources starts at most this often, or when the viewpoint moved this far. A pass is cut into slices of at most
## [constant SCAN_SLICE_USEC] µs a frame, so a long line's many meshes never cost one frame more than a slice.
const RESCAN_S := 0.25
const RESCAN_MOVE_M := 10.0
const SCAN_SLICE_USEC := 400
const TIMING_SAMPLES := 4096
const KIND_TERRAIN := "terrain"

var active := false

var _sources: Array[Dictionary] = []  # {kind, provider}
var _terrain_source := Callable()
var _viewpoint_source := Callable()
var _level: XrLevelGround
var _entries := {}  # mesh instance id -> entry (see _entry_for)
var _queue: Array[int] = []
var _jobs := {}  # WorkerThreadPool task id -> mesh instance id
var _since_scan := INF
var _scanned_at := Vector3(INF, INF, INF)
var _pass_items: Array[Dictionary] = []  # {node, entity_id, kind}: the sources' roots, as the pass listed them
var _pass_at := 0
var _pass_seen := {}
var _frame_usec := PackedInt32Array()
var _step_usec := {"scan": PackedInt32Array(), "read": PackedInt32Array(), "shape": PackedInt32Array(), "drop": PackedInt32Array()}
var _read_rate := READ_USEC_PER_VERTEX
var _worked := false
var _shared_usec := 0  # the frame's streaming time charged before this step (T-240)
var _shape_rate := SHAPE_USEC_PER_TRIANGLE
var _closing := false


func _init() -> void:
	name = "PointingSpace"


## Registers a source of meshes of `kind` (`corridor`, `structure`, `platform`): `provider` is `() -> Array` of `{node: Node3D,
## entity_id: String}`. Every [MeshInstance3D] at or under a node is taken; a [MultiMeshInstance3D] (sleepers, trees) is not.
func add_source(kind: String, provider: Callable) -> void:
	_sources.append({"kind": kind, "provider": provider})


## The displayed terrain tiles: `source` is `() -> Array` of [TerrainTile] (the visible ones).
func set_terrain_source(source: Callable) -> void:
	_terrain_source = source


## The ground of a project without terrain: what a ray meets that meets nothing else (T-326). Null: none.
func set_level_ground(level: XrLevelGround) -> void:
	_level = level


func level_ground() -> XrLevelGround:
	return _level


## Where the viewer is: `source` is `() -> Vector3`, render space in this node's frame (the head).
func set_viewpoint_source(source: Callable) -> void:
	_viewpoint_source = source


func _process(delta: float) -> void:
	_since_scan += delta
	if active and _viewpoint_source.is_valid():
		step(_viewpoint_source.call())


func _enter_tree() -> void:
	if not Origin.origin_shifted.is_connected(_on_origin_shifted):
		Origin.origin_shifted.connect(_on_origin_shifted)


func _exit_tree() -> void:
	if Origin.origin_shifted.is_connected(_on_origin_shifted):
		Origin.origin_shifted.disconnect(_on_origin_shifted)
	_closing = true
	for task_id: int in _jobs.keys():
		WorkerThreadPool.wait_for_task_completion(task_id)
	_jobs.clear()


## One frame of the upkeep around `viewpoint` (render space): the sources are listed again when due, finished faces become shapes, the
## next mesh's arrays are read for the worker, and the bodies beyond [constant FAR_M] are freed. Stops starting work once the frame's
## budget is nearly spent. The time it took is recorded.
func step(viewpoint: Vector3) -> void:
	var started := Time.get_ticks_usec()
	_worked = false
	_shared_usec = StreamingClock.frame_usec()
	var passing := _pass_at < _pass_items.size()
	if passing or _since_scan >= RESCAN_S or viewpoint.distance_to(_scanned_at) >= RESCAN_MOVE_M:
		if not passing:
			_start_pass(viewpoint)
		_scan_slice(viewpoint, started)
		_log_step("scan", Time.get_ticks_usec() - started)
	_poll_jobs()
	_attach(started)
	_start_reads(started)
	var spent := Time.get_ticks_usec() - started
	_record(spent)
	StreamingClock.charge(spent)


## Whether a step predicted to take `predicted_usec` fits in what is left of the frame's budget, after the streaming charged before this
## step. A step larger than the whole budget (one large mesh's read) still runs, alone, in a frame in which this step has done nothing
## else yet.
func _fits(started: int, predicted_usec: float) -> bool:
	var spent := float(Time.get_ticks_usec() - started)
	return spent + predicted_usec <= float(FRAME_BUDGET_USEC - MARGIN_USEC - _shared_usec) or (not _worked and spent < MARGIN_USEC)


## The rate after a sample: a slower sample is taken at once, a faster one eases it down.
static func _rated(rate: float, sample: float) -> float:
	return sample if sample > rate else rate + (sample - rate) * RATE_EASE


func _log_step(kind: String, usec: int) -> void:
	var times: PackedInt32Array = _step_usec[kind]
	times.append(usec)
	if times.size() > TIMING_SAMPLES:
		_step_usec[kind] = times.slice(times.size() - TIMING_SAMPLES)


## The time [method step] took in each frame since the last [method reset_timing], µs, oldest first (at most the last 4096 frames).
func frame_times_usec() -> PackedInt32Array:
	return _frame_usec.duplicate()


## The time of each step of each kind since the last [method reset_timing], µs: `scan` (listing the sources), `read` (one mesh's
## arrays), `shape` (one piece's trimesh shape) and `drop` (freeing a body), each at most the last 4096.
func step_times_usec() -> Dictionary:
	var out := {}
	for kind: String in _step_usec:
		out[kind] = (_step_usec[kind] as PackedInt32Array).duplicate()
	return out


func reset_timing() -> void:
	_frame_usec.clear()
	for kind: String in _step_usec:
		(_step_usec[kind] as PackedInt32Array).clear()


## How many bodies exist, and how many of them have all their shapes.
func body_count() -> int:
	var count := 0
	for entry: Dictionary in _entries.values():
		if entry["body"] != null:
			count += 1
	return count


func built_count() -> int:
	var count := 0
	for entry: Dictionary in _entries.values():
		if String(entry["state"]) == "built":
			count += 1
	return count


## Whether nothing is queued, read or prepared: every mesh in range has its body.
func settled() -> bool:
	if not _queue.is_empty() or not _jobs.is_empty() or _pass_at < _pass_items.size():
		return false
	for entry: Dictionary in _entries.values():
		if String(entry["state"]) != "built":
			return false
	return true


## Adds a static body of `faces` (a triangle soup relative to `anchor`, float64 and base-relative), as a scene source's mesh would be,
## with `entity_id` and `kind`. It stays until [method remove_static]. The tests build synthetic ground, decks and walls with it.
func add_static(key: String, faces: PackedVector3Array, anchor: PackedFloat64Array, entity_id: String, kind: String) -> StaticBody3D:
	remove_static(key)
	var body := _new_body(entity_id, kind)
	body.name = "Static_%s" % key.validate_node_name()
	for piece in _cut(faces):
		_add_shape(body, piece)
	_place(body, anchor)
	_entries["static:" + key] = {"state": "built", "body": body, "static": true}
	return body


func remove_static(key: String) -> void:
	var entry: Dictionary = _entries.get("static:" + key, {})
	if not entry.is_empty():
		_free_body(entry)
		_entries.erase("static:" + key)


## The nearest hit of the segment `from` → `to` (render space, this node's frame) on the terrain or a pointing body: `{position: Vector3,
## normal: Vector3, entity_id: String, kind: String, distance: float}`, or an empty dictionary. Where it meets neither, the level ground of a
## project without terrain answers.
func cast(from: Vector3, to: Vector3) -> Dictionary:
	var best := body_cast(from, to)
	var ground := terrain_cast(from, to)
	if not ground.is_empty() and (best.is_empty() or float(ground["distance"]) < float(best["distance"])):
		best = ground
	return best if not best.is_empty() else level_cast(from, to)


## The hit of the segment on the level ground, as [method cast] gives it, kind `level`; empty in a project with terrain.
func level_cast(from: Vector3, to: Vector3) -> Dictionary:
	return _level.cast(from, to) if _level != null else {}


## The nearest hit of the segment on the sources' meshes themselves, whether their bodies are built or not, as [method cast] gives it. It
## makes the triangles of each mesh the segment's box touches, so it is for a single question (where VR begins), not for each frame.
func mesh_cast(from: Vector3, to: Vector3) -> Dictionary:
	var best := {}
	for source: Dictionary in _sources:
		for item: Dictionary in (source["provider"] as Callable).call():
			var root := item["node"] as Node3D
			if root == null or not is_instance_valid(root) or not root.is_visible_in_tree():
				continue
			var parts: Array[Node] = root.find_children("*", "MeshInstance3D", true, false)
			if root is MeshInstance3D:
				parts.append(root)
			for part: MeshInstance3D in parts:
				if part.mesh == null or not part.is_visible_in_tree():
					continue
				var pose := world_local(part)
				var a := pose.affine_inverse() * from
				var b := pose.affine_inverse() * to
				if part.mesh.get_aabb().grow(0.01).intersects_segment(a, b) == null:
					continue
				var triangles := part.mesh.generate_triangle_mesh()
				var met := triangles.intersect_segment(a, b) if triangles != null else {}
				if met.is_empty():
					continue
				var at := pose * (met["position"] as Vector3)
				if best.is_empty() or from.distance_to(at) < float(best["distance"]):
					best = {"position": at, "normal": (pose.basis * (met["normal"] as Vector3)).normalized(),
						"entity_id": String(item["entity_id"]), "kind": String(source["kind"]), "distance": from.distance_to(at)}
	return best


## The nearest hit of the segment on a pointing body, as [method cast] gives it, the terrain left out (T-268: a pick that lets the terrain
## hide what it hides asks for both); empty when it misses.
func body_cast(from: Vector3, to: Vector3) -> Dictionary:
	var best := {}
	if is_inside_tree():
		var query := PhysicsRayQueryParameters3D.create(from, to, LAYER_BIT)
		query.hit_back_faces = true
		var found := get_world_3d().direct_space_state.intersect_ray(query)
		if not found.is_empty():
			var collider := found["collider"] as Object
			best = {
				"position": found["position"],
				"normal": found["normal"],
				"entity_id": String(collider.get_meta(&"entity_id", "")) if collider != null else "",
				"kind": String(collider.get_meta(&"kind", "")) if collider != null else "",
				"distance": from.distance_to(found["position"]),
			}
	return best


## The nearest hit of the segment on the displayed terrain tiles, as [method cast] gives it, kind `terrain`; empty when it misses.
func terrain_cast(from: Vector3, to: Vector3) -> Dictionary:
	if not _terrain_source.is_valid():
		return {}
	var best := {}
	var best_d := INF
	var length := from.distance_to(to)
	for item: Variant in _terrain_source.call():
		var tile := item as TerrainTile
		if tile == null or not is_instance_valid(tile) or not tile.is_visible_in_tree():
			continue
		var at := world_local(tile).origin
		var hit := heightfield_hit(tile.heights, tile.edge_m, from - at, to - at)
		if hit.is_empty():
			continue
		var d := float(hit["t"]) * length
		if d < best_d:
			best_d = d
			best = {"position": (hit["position"] as Vector3) + at, "normal": hit["normal"], "entity_id": "", "kind": KIND_TERRAIN, "distance": d}
	return best


## Where the segment `a` → `b`, in a tile's own axes, first meets its height grid (`heights`, 129 × 129 row-major, row 0 south, column 0
## west, NaN for no data; `edge_m` wide): `{t, position, normal}` with `t` the fraction of the segment, or empty. The cells are walked in
## the order the segment crosses them in plan, so the first cell hit holds the nearest hit; each cell is the two triangles the drawn mesh
## has, and its normal faces up.
static func heightfield_hit(heights: PackedFloat32Array, edge_m: float, a: Vector3, b: Vector3) -> Dictionary:
	var n := HeightfieldMesh.CELLS
	if heights.size() != HeightfieldMesh.SAMPLES or edge_m <= 0.0:
		return {}
	var step := edge_m / n
	var ua := a.x / step
	var wa := -a.z / step
	var du := b.x / step - ua
	var dw := -b.z / step - wa
	var span := _clip(ua, du, float(n), _clip(wa, dw, float(n), Vector2(0.0, 1.0)))
	if span.x > span.y:
		return {}
	var c := clampi(floori(ua + du * span.x), 0, n - 1)
	var r := clampi(floori(wa + dw * span.x), 0, n - 1)
	var step_c := 1 if du > 0.0 else -1
	var step_r := 1 if dw > 0.0 else -1
	var next_c := INF if du == 0.0 else (float(c + (1 if du > 0.0 else 0)) - ua) / du
	var next_r := INF if dw == 0.0 else (float(r + (1 if dw > 0.0 else 0)) - wa) / dw
	var delta_c := INF if du == 0.0 else 1.0 / absf(du)
	var delta_r := INF if dw == 0.0 else 1.0 / absf(dw)
	while true:
		var hit := _cell_hit(heights, step, c, r, a, b)
		if not hit.is_empty():
			return hit
		if next_c < next_r:
			if next_c > span.y:
				break
			c += step_c
			next_c += delta_c
		else:
			if next_r > span.y:
				break
			r += step_r
			next_r += delta_r
		if c < 0 or c >= n or r < 0 or r >= n:
			break
	return {}


## The part of `span` (fractions of the segment) where `start + delta · t` lies within 0 .. `limit`.
static func _clip(start: float, delta: float, limit: float, span: Vector2) -> Vector2:
	if delta == 0.0:
		return span if start >= 0.0 and start <= limit else Vector2(1.0, 0.0)
	var t0 := (0.0 - start) / delta
	var t1 := (limit - start) / delta
	return Vector2(maxf(span.x, minf(t0, t1)), minf(span.y, maxf(t0, t1)))


static func _cell_hit(heights: PackedFloat32Array, step: float, c: int, r: int, a: Vector3, b: Vector3) -> Dictionary:
	var side := HeightfieldMesh.SIDE
	var i00 := r * side + c
	var h00 := heights[i00]
	var h01 := heights[i00 + 1]
	var h10 := heights[i00 + side]
	var h11 := heights[i00 + side + 1]
	if is_nan(h00) or is_nan(h01) or is_nan(h10) or is_nan(h11):
		return {}
	var v00 := Vector3(c * step, h00, -r * step)
	var v01 := Vector3((c + 1) * step, h01, -r * step)
	var v10 := Vector3(c * step, h10, -(r + 1) * step)
	var v11 := Vector3((c + 1) * step, h11, -(r + 1) * step)
	var best := {}
	var length := a.distance_to(b)
	for triangle: Array in [[v00, v11, v01], [v00, v10, v11]]:
		var found: Variant = Geometry3D.segment_intersects_triangle(a, b, triangle[0], triangle[1], triangle[2])
		if found == null:
			continue
		var t := a.distance_to(found as Vector3) / length if length > 0.0 else 0.0
		if best.is_empty() or t < float(best["t"]):
			var normal := ((triangle[1] as Vector3) - (triangle[0] as Vector3)).cross((triangle[2] as Vector3) - (triangle[0] as Vector3)).normalized()
			best = {"t": t, "position": found, "normal": normal if normal.y >= 0.0 else -normal}
	return best


## `node`'s transform relative to the world node (render space): its global transform with the world node's own transform taken off.
static func world_local(node: Node3D) -> Transform3D:
	var world := Origin.world_node()
	if world == null or not world.is_inside_tree() or not node.is_inside_tree():
		return node.global_transform if node.is_inside_tree() else node.transform
	return world.global_transform.affine_inverse() * node.global_transform


## Starts a pass over the sources: lists their roots, to be walked slice by slice.
func _start_pass(viewpoint: Vector3) -> void:
	_since_scan = 0.0
	_scanned_at = viewpoint
	_pass_items.clear()
	_pass_at = 0
	_pass_seen = {}
	for source: Dictionary in _sources:
		var provider: Callable = source["provider"]
		if not provider.is_valid():
			continue
		for item: Variant in provider.call():
			var listed := item as Dictionary
			if listed != null:
				_pass_items.append({"node": listed.get("node"), "entity_id": String(listed.get("entity_id", "")), "kind": source["kind"]})


## Walks the pass's roots while the slice lasts: a mesh in range and not yet known is queued, a mesh whose resource changed is taken
## again, and a body whose mesh lies beyond [constant FAR_M] is freed. At the pass's end, the bodies of meshes it did not meet go.
func _scan_slice(viewpoint: Vector3, started: int) -> void:
	while _pass_at < _pass_items.size() and Time.get_ticks_usec() - started < SCAN_SLICE_USEC:
		var listed := _pass_items[_pass_at]
		_pass_at += 1
		var root := listed["node"] as Node3D
		if root == null or not is_instance_valid(root) or not root.is_inside_tree():
			continue
		for instance: MeshInstance3D in _meshes_under(root, []):
			if instance.mesh == null or not instance.is_visible_in_tree():
				continue
			var id := instance.get_instance_id()
			_pass_seen[id] = true
			var distance := _distance_to(instance, viewpoint)
			var entry: Dictionary = _entries.get(id, {})
			if not entry.is_empty() and entry["mesh"] != instance.mesh:
				_drop(id)
				entry = {}
			if entry.is_empty():
				if distance <= NEAR_M:
					_entries[id] = _entry_for(instance, String(listed["entity_id"]), String(listed["kind"]))
					_queue.append(id)
			elif distance > FAR_M:
				_drop(id)
	if _pass_at < _pass_items.size():
		return
	for id: Variant in _entries.keys():
		if id is int and not _pass_seen.has(id):
			_drop(id)
	_pass_items.clear()
	_pass_at = 0


func _entry_for(instance: MeshInstance3D, entity_id: String, kind: String) -> Dictionary:
	return {"state": "queued", "node": instance, "mesh": instance.mesh, "entity_id": entity_id, "kind": kind, "body": null, "pieces": []}


## Reads the arrays of queued meshes for the worker while the frame's budget lasts.
func _start_reads(started: int) -> void:
	while not _queue.is_empty():
		var id: int = _queue.front()
		var entry: Dictionary = _entries.get(id, {})
		if entry.is_empty() or String(entry["state"]) != "queued":
			_queue.pop_front()
			continue
		var instance := entry["node"] as MeshInstance3D
		if not is_instance_valid(instance) or not instance.is_inside_tree():
			_queue.pop_front()
			_drop(id)
			continue
		var kept := not MeshFaces.kept(instance.mesh).is_empty()
		var vertices := _vertex_count(instance.mesh)
		if not _fits(started, 0.0 if kept else vertices * _read_rate):
			return
		_queue.pop_front()
		var read_from := Time.get_ticks_usec()
		var placed := world_local(instance)
		var job := {
			"surfaces": _surfaces_of(instance.mesh),
			"basis": placed.basis,
			"faces": PackedVector3Array(),
		}
		var took := Time.get_ticks_usec() - read_from
		_log_step("read", took)
		_worked = true
		if not kept:
			_read_rate = _rated(_read_rate, float(took) / maxf(float(vertices), 1.0))
		entry["anchor"] = Origin.render_to_base(placed.origin)
		entry["state"] = "preparing"
		var task_id := WorkerThreadPool.add_task(_prepare_job.bind(job), true, "pointing faces")
		_jobs[task_id] = [id, job]


## The vertices and indices a read back of `mesh`'s triangle surfaces copies, from the lengths the mesh reports without reading.
static func _vertex_count(mesh: Mesh) -> int:
	var count := 0
	for surface in mesh.get_surface_count():
		if mesh.surface_get_primitive_type(surface) == Mesh.PRIMITIVE_TRIANGLES:
			count += mesh.surface_get_array_len(surface) + mesh.surface_get_array_index_len(surface)
	return count


## The triangle sets of `mesh`: the arrays its builder kept ([MeshFaces]), else its arrays read back from the renderer, which on
## Forward+ copies them from the graphics card and is slow.
static func _surfaces_of(mesh: Mesh) -> Array:
	var kept := MeshFaces.kept(mesh)
	if not kept.is_empty():
		return kept
	var out: Array = []
	for surface in mesh.get_surface_count():
		if mesh.surface_get_primitive_type(surface) != Mesh.PRIMITIVE_TRIANGLES:
			continue
		var arrays := mesh.surface_get_arrays(surface)
		out.append([arrays[Mesh.ARRAY_VERTEX], arrays[Mesh.ARRAY_INDEX]])
	return out


## Worker: the triangle soup of the job's surfaces in the anchor's frame (the mesh's vertices turned by its basis), cut into pieces.
static func _prepare_job(job: Dictionary) -> void:
	var basis: Basis = job["basis"]
	var faces := PackedVector3Array()
	for surface: Array in job["surfaces"]:
		var vertices: PackedVector3Array = surface[0]
		var indices: PackedInt32Array = surface[1] if surface[1] != null else PackedInt32Array()
		var count := indices.size() if not indices.is_empty() else vertices.size()
		count -= count % 3
		var at := faces.size()
		faces.resize(at + count)
		for i in count:
			faces[at + i] = basis * vertices[indices[i] if not indices.is_empty() else i]
	job["pieces"] = _cut(faces)


static func _cut(faces: PackedVector3Array) -> Array[PackedVector3Array]:
	var pieces: Array[PackedVector3Array] = []
	var size := PIECE_TRIANGLES * 3
	var at := 0
	while at < faces.size():
		pieces.append(faces.slice(at, mini(at + size, faces.size())))
		at += size
	return pieces


func _poll_jobs() -> void:
	for task_id: int in _jobs.keys():
		if not WorkerThreadPool.is_task_completed(task_id):
			continue
		WorkerThreadPool.wait_for_task_completion(task_id)
		var pair: Array = _jobs[task_id]
		_jobs.erase(task_id)
		var entry: Dictionary = _entries.get(pair[0], {})
		if entry.is_empty() or String(entry["state"]) != "preparing":
			continue
		entry["pieces"] = (pair[1] as Dictionary).get("pieces", [])
		entry["state"] = "attaching"


## Makes shapes of the prepared pieces while the frame's budget lasts: one piece at a time, the body first.
func _attach(started: int) -> void:
	for id: Variant in _entries.keys():
		var entry: Dictionary = _entries[id]
		if String(entry["state"]) != "attaching":
			continue
		while not (entry["pieces"] as Array).is_empty():
			var piece: PackedVector3Array = (entry["pieces"] as Array).front()
			var triangles := piece.size() / 3.0
			if not _fits(started, triangles * _shape_rate):
				return
			var shape_from := Time.get_ticks_usec()
			if entry["body"] == null:
				var body := _new_body(String(entry["entity_id"]), String(entry["kind"]))
				_place(body, entry["anchor"])
				entry["body"] = body
			_add_shape(entry["body"] as StaticBody3D, (entry["pieces"] as Array).pop_front())
			var took := Time.get_ticks_usec() - shape_from
			_log_step("shape", took)
			_worked = true
			_shape_rate = _rated(_shape_rate, float(took) / maxf(triangles, 1.0))
		entry["state"] = "built"


## Places `body` at `anchor` through [Origin], adds it, and gives the physics server its transform at once.
func _place(body: StaticBody3D, anchor: PackedFloat64Array) -> void:
	Origin.place(body, anchor)
	add_child(body)
	_sync(body)


## Gives the physics server `body`'s transform now, rather than at the tree's next flush.
static func _sync(body: StaticBody3D) -> void:
	if body.is_inside_tree():
		PhysicsServer3D.body_set_state(body.get_rid(), PhysicsServer3D.BODY_STATE_TRANSFORM, body.global_transform)


func _on_origin_shifted(_delta: Vector3) -> void:
	for child in get_children():
		var body := child as StaticBody3D
		if body != null:
			_sync(body)


func _new_body(entity_id: String, kind: String) -> StaticBody3D:
	var body := StaticBody3D.new()
	body.collision_layer = LAYER_BIT
	body.collision_mask = 0
	body.set_meta(&"entity_id", entity_id)
	body.set_meta(&"kind", kind)
	return body


static func _add_shape(body: StaticBody3D, faces: PackedVector3Array) -> void:
	var shape := ConcavePolygonShape3D.new()
	shape.backface_collision = true
	shape.set_faces(faces)
	var holder := CollisionShape3D.new()
	holder.shape = shape
	body.add_child(holder)


func _drop(id: Variant) -> void:
	var entry: Dictionary = _entries.get(id, {})
	if entry.is_empty() or entry.get("static", false):
		return
	var from := Time.get_ticks_usec()
	var had_body: bool = entry["body"] != null
	_free_body(entry)
	_entries.erase(id)
	if had_body:
		_log_step("drop", Time.get_ticks_usec() - from)


static func _free_body(entry: Dictionary) -> void:
	var body := entry.get("body") as StaticBody3D
	if body != null and is_instance_valid(body):
		if body.get_parent() != null:
			body.get_parent().remove_child(body)
		body.free()
	entry["body"] = null


## The distance from `viewpoint` to `instance`'s bounds, both in this node's frame.
static func _distance_to(instance: MeshInstance3D, viewpoint: Vector3) -> float:
	var box := world_local(instance) * instance.get_aabb()
	var nearest := Vector3(
		clampf(viewpoint.x, box.position.x, box.end.x),
		clampf(viewpoint.y, box.position.y, box.end.y),
		clampf(viewpoint.z, box.position.z, box.end.z),
	)
	return nearest.distance_to(viewpoint)


static func _meshes_under(node: Node, found: Array) -> Array:
	if node is MeshInstance3D:
		found.append(node)
	for child in node.get_children():
		_meshes_under(child, found)
	return found


func _record(usec: int) -> void:
	_frame_usec.append(usec)
	if _frame_usec.size() > TIMING_SAMPLES:
		_frame_usec = _frame_usec.slice(_frame_usec.size() - TIMING_SAMPLES)

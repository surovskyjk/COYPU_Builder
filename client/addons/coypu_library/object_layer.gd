class_name ObjectLayer
extends Node3D
## The placed objects in the 3D view (T-193, contract item 4): `object.instances` fills one [MultiMesh] per kind, mesh key and tile,
## and `object.mesh` is fetched once per key ([ObjectMeshes]). The rows are the backend's transforms, set as the MultiMesh buffer as
## they arrive (a row is the 3 x 4 [R | t] row by row, how Godot keeps an instance transform), so what is drawn is exactly what the
## backend placed.
##
## A refresh after a change reads the instances again and patches: a group whose objects and rows are unchanged keeps its node and
## buffer, and only the groups that hold a changed object are rebuilt. A follow after a track edit is one patch. Nothing is rebuilt
## per frame.
##
## The tile is the backend's 512 m context tile (T-233): each group's rows are relative to its tile's `origin`, which the group node is
## placed at, so a large array or scatter is cut into nodes the renderer can cull, and every position stays within one tile of its
## origin. The kind
## is the object's catalogue kind; each kind has its own layer, `objects.<kind>`, under the `objects` layer (the Layers panel's
## Objects group). An object with a flag (its station left its track) shows a marker, and the Inspector says why. An object with a
## `text`, a post's station (T-261), shows it on both broad faces of its board (T-264): the box of its mesh's sign material
## ([constant ObjectMeshes.BOARD_META]), turned with its row, under its kind's root, so it hides with its kind. Nothing floats above
## the post; a text whose mesh has not arrived yet is written when it does.
##
## T-278: the objects with their own materials are groups of their own, one for each set of materials ([method TexturedMaterials.own_mesh]).
##
## T-240: a pick with a reach ([method pick_ray]'s `max_m`, VR's pointer every frame) tests only the instances in the cells of
## [constant PICK_CELL_M] the ray's reach crosses, from an index of the instances' bounds built on the first such pick after a change.
## It answers as the pick over every instance does, within the reach.

signal patched(changed_groups: int)

const LAYER_ID := "objects"
const KIND_LAYER_PREFIX := "objects."
const DEFAULT_KIND := "equipment"
const MARKER_COLOUR := Color(1.0, 0.36, 0.2)
const MARKER_LIFT_M := 1.5
const MARKER_RADIUS_M := 0.6
## The plan cell of the bounded pick's index, metres.
const PICK_CELL_M := 64.0
const TEXT_FONT_PX := 64
## How far a board's text stands off its face, so it is drawn over the board and not into it.
const TEXT_GAP_M := 0.004
## The share of the board's height and width the text may take.
const TEXT_HEIGHT_SHARE := 0.55
const TEXT_WIDTH_SHARE := 0.85
## A glyph's width as a share of the font size, for the fit of the text across the board.
const GLYPH_WIDTH_SHARE := 0.62
const TEXT_COLOUR := Color(0.04, 0.04, 0.04)

var _request: Callable
var _meshes: ObjectMeshes
var _kind_of := Callable()  # (ref) -> kind
var _group_of := Callable()  # (object entry) -> kind or ""
var _groups := {}  # group key -> {kind, mesh_key, tile, origin: PackedFloat64Array, ids: PackedStringArray, buffer: PackedFloat32Array, node}
var _kind_roots := {}  # kind -> Node3D
var _objects := {}  # object id -> ObjectDTO dictionary
var _generators := {}  # generator id -> GeneratorDTO dictionary
var _rows := {}  # object id -> Array of [mesh_key, row]: row is the 12 floats of the instance, base-relative, in float64 (T-233)
var _markers := {}  # object id -> MeshInstance3D
var _texts := {}  # object id -> Array of Label3D, one per broad face of the board
var _marker_mesh := SphereMesh.new()
var _marker_material := StandardMaterial3D.new()
var _patches := 0
var _builds := 0
var _last_changed := 0
var _refreshing := false
var _refresh_again := false
var _attaching := 0  # the groups waiting for their mesh (T-235)
var _revision := -1
var _layers: LayerState
var _elsewhere := {}  # object id -> true: drawn by another layer in place of its instance (T-198)
var _elsewhere_of := {}  # owner -> {object id -> true}: who draws them (T-280)
var _last_listed := {}
var _last_instances: IpcEnvelope
## The bounded pick's index (T-240): plan cell -> Array of [object id, pair index], base-relative; rebuilt when the rows change or a
## mesh it lacked arrives.
var _pick_cells := {}
var _pick_dirty := true
var _pick_missing := {}  # mesh key -> true: a mesh not fetched yet when the index was built


func _init() -> void:
	name = "ObjectLayer"
	_marker_mesh.radius = MARKER_RADIUS_M
	_marker_mesh.height = 2.0 * MARKER_RADIUS_M
	_marker_mesh.radial_segments = 12
	_marker_mesh.rings = 6
	_marker_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_marker_material.albedo_color = MARKER_COLOUR
	_marker_material.no_depth_test = true
	_marker_material.render_priority = 12


## `request` is `(method, params) -> IpcEnvelope`; `meshes` fetches each key once; `kind_of` maps a definition's SHA-256 to its kind.
func setup(request: Callable, meshes: ObjectMeshes, kind_of: Callable = Callable(), layers: LayerState = null) -> void:
	_request = request
	_meshes = meshes
	_kind_of = kind_of
	_layers = layers
	if _layers != null and not _layers.layer_changed.is_connected(_on_layer_changed):
		_layers.layer_changed.connect(_on_layer_changed)
	if _meshes != null and not _meshes.fetched.is_connected(_on_mesh_fetched):
		_meshes.fetched.connect(_on_mesh_fetched)


func set_request(request: Callable) -> void:
	_request = request


## `group_of` maps an `object.list` entry to the kind it is grouped and shown by instead of its item's kind, or "" (T-280: a level
## crossing's parts are one layer).
func set_group_of(group_of: Callable) -> void:
	_group_of = group_of


## The kind `object_id` is grouped and shown by.
func kind_of(object_id: String) -> String:
	return _kind(object_id)


## How many patches ran ([method refresh] or [method apply]).
func patch_count() -> int:
	return _patches


## How many MultiMesh nodes were built since the layer was made: a patch builds only the groups it changed.
func build_count() -> int:
	return _builds


## The groups the last patch rebuilt or removed.
func last_changed_groups() -> int:
	return _last_changed


func revision() -> int:
	return _revision


func group_count() -> int:
	return _groups.size()


## The draws the objects cost: one MultiMesh per kind, mesh key and tile.
func draw_count() -> int:
	var count := 0
	for group: Dictionary in _groups.values():
		if (group["node"] as MultiMeshInstance3D).is_visible_in_tree():
			count += 1
	return count


func object_ids() -> Array:
	return _objects.keys()


## The `object.list` entry of `object_id`, or an empty dictionary.
func object(object_id: String) -> Dictionary:
	return _objects.get(object_id, {})


## The `object.list` generator `generator_id`, or an empty dictionary.
func generator(generator_id: String) -> Dictionary:
	return _generators.get(generator_id, {})


func generator_ids() -> Array:
	return _generators.keys()


## The transforms of `object_id`: one [Transform3D] per instance, base-relative, in the order of its groups. The translations are narrowed
## to float32 here, for the readouts; picking and placement read [method rows_of] and the float64 rows instead (T-233).
func transforms_of(object_id: String) -> Array:
	var found: Array = []
	for pair: Array in _rows.get(object_id, []):
		found.append(_transform_of(pair[1]))
	return found


## The base-relative origin of `object_id`'s first instance in float64 (T-233, Part B), or an empty array when the layer holds no instance of it.
func anchor_of(object_id: String) -> PackedFloat64Array:
	var rows: Array = _rows.get(object_id, [])
	if rows.is_empty():
		return PackedFloat64Array()
	var row: PackedFloat64Array = rows[0][1]
	return PackedFloat64Array([row[3], row[7], row[11]])


## The centre of `object_id` (T-203: where a check's marker sits and the camera flies), base-relative in float64: the middle of its first
## instance's mesh bounds placed by its row, or the instance's origin while the mesh is not fetched; null when the layer has no instance of it.
func centre_of(object_id: String) -> Variant:
	var rows: Array = _rows.get(object_id, [])
	if rows.is_empty():
		return null
	var row: PackedFloat64Array = rows[0][1]
	var anchor := PackedFloat64Array([row[3], row[7], row[11]])
	var mesh := _meshes.cached(String(rows[0][0])) if _meshes != null else null
	if mesh == null:
		return anchor
	return Origin.offset64(anchor, _basis_of(row) * mesh.get_aabb().get_center())


## The box round the tallest part of `object_id`, which a ray on it picks (T-325): `{at, size, basis}` with the middle `at` in float64 and
## base-relative, or empty while one of its meshes is not fetched.
func box_of(object_id: String) -> Dictionary:
	var tallest := {}
	for pair: Array in _rows.get(object_id, []):
		var mesh := _meshes.cached(String(pair[0])) if _meshes != null else null
		if mesh == null:
			return {}
		var row: PackedFloat64Array = pair[1]
		var turned := _basis_of(row)
		var bounds := mesh.get_aabb()
		var height := (Transform3D(turned, Vector3.ZERO) * bounds).size.y
		if tallest.is_empty() or height > float(tallest["height"]):
			tallest = {"at": Origin.offset64(PackedFloat64Array([row[3], row[7], row[11]]), turned * bounds.get_center()),
					"size": bounds.size * turned.get_scale(), "basis": turned.orthonormalized(), "height": height}
	return tallest


## How far the first mesh of `object_id` reaches along its own x axis, which is its track's direction, in metres; 0 while its mesh is not
## fetched (T-274: the step from an object to its copy).
func size_of(object_id: String) -> float:
	var rows: Array = _rows.get(object_id, [])
	var mesh := _meshes.cached(String(rows[0][0])) if not rows.is_empty() and _meshes != null else null
	return float(mesh.get_aabb().size.x) if mesh != null else 0.0


## Whether the ray hits a triangle of `object_id` itself, not only its bounds ([method pick_ray]): the radial menu asks it before an object
## with a wide reach, such as a mast with its bracket, hides the track below it (T-274).
func is_hit_exactly(object_id: String, origin: Vector3, direction: Vector3) -> bool:
	for pair: Array in _rows.get(object_id, []):
		var mesh := _meshes.cached(String(pair[0])) if _meshes != null else null
		if mesh == null or _hit_of(pair, origin, direction).is_empty():
			continue
		var inverse := _render_transform(pair[1]).affine_inverse()
		var triangles := mesh.generate_triangle_mesh()
		if triangles != null and not triangles.intersect_ray(inverse * origin, (inverse.basis * direction).normalized()).is_empty():
			return true
	return false


## The material names of `object_id`'s meshes, sorted (T-278): the parts an own material can be given to.
func material_names_of(object_id: String) -> PackedStringArray:
	var found := {}
	for pair: Array in _rows.get(object_id, []):
		var mesh := _meshes.cached(String(pair[0])) if _meshes != null else null
		for material_name in TexturedMaterials.mesh_names(mesh):
			found[material_name] = true
	var names := PackedStringArray(found.keys())
	names.sort()
	return names


## The rows drawn for `object_id` in the base point's frame, 12 floats each, in float64: the MultiMesh buffer's rows with their group's
## origin added to the translation before any narrowing (T-233, F150).
func rows_of(object_id: String) -> PackedFloat64Array:
	var out := PackedFloat64Array()
	for group: Dictionary in _sorted_groups():
		var ids: PackedStringArray = group["ids"]
		var buffer: PackedFloat32Array = group["buffer"]
		var origin: PackedFloat64Array = group["origin"]
		for index in ids.size():
			if ids[index] == object_id:
				out.append_array(_base_row64(buffer.slice(12 * index, 12 * index + 12), origin))
	return out


## The instances of `object_id` as `[mesh key, row]` pairs, the rows base-relative in float64, also of an object drawn elsewhere.
func base_rows_of(object_id: String) -> Array:
	return _rows.get(object_id, [])


## Whether the objects of `kind` are shown by their layers.
func shows(kind: String) -> bool:
	return _shown(kind)


## Every group's node, buffer and members, for the tests and the capture driver.
func groups() -> Array:
	return _sorted_groups()


func marker_count() -> int:
	return _markers.size()


## The first label of the object's `text` (its board's front face), or null when it has none drawn.
func text_label(object_id: String) -> Label3D:
	var labels: Array = _texts.get(object_id, [])
	return labels[0] as Label3D if not labels.is_empty() else null


## The labels of the object's `text`, one per broad face of its board.
func text_labels(object_id: String) -> Array:
	return (_texts.get(object_id, []) as Array).duplicate()


func text_count() -> int:
	return _texts.size()


func has_marker(object_id: String) -> bool:
	return _markers.has(object_id)


## Coroutine. Reads the objects and their instances again and patches the groups that changed. A refresh asked for while one runs
## runs once more after it.
func refresh() -> void:
	if _refreshing:
		_refresh_again = true
		return
	_refreshing = true
	while true:
		_refresh_again = false
		var listed: IpcEnvelope = await _request.call("object.list", {})
		var instances: IpcEnvelope = await _request.call("object.instances", {})
		if listed != null and listed.type == "res" and instances != null and instances.type == "res":
			apply(listed.result, instances)
		if not _refresh_again:
			break
	_refreshing = false


func is_refreshing() -> bool:
	return _refreshing


## Objects another layer draws in place of their instance (T-198: a platform section's swept mesh). They keep their rows for picking
## and the Inspector, but no MultiMesh draws them. A change patches the layer at once. Each `owner` names its own objects, and one owner's
## list leaves the others' alone (T-280).
func set_drawn_elsewhere(ids: Array, owner_key: StringName = &"swept") -> void:
	var own := {}
	for object_id: Variant in ids:
		own[String(object_id)] = true
	_elsewhere_of[owner_key] = own
	var next := {}
	for held: Dictionary in _elsewhere_of.values():
		next.merge(held)
	if next == _elsewhere:
		return
	_elsewhere = next
	if _last_instances != null:
		apply(_last_listed, _last_instances)


func is_drawn_elsewhere(object_id: String) -> bool:
	return _elsewhere.has(object_id)


## Applies an `object.list` result and an `object.instances` reply: one patch. The reply's groups come split by tile, each with its
## origin, so the layer keeps them as they are and splits a group only by kind.
func apply(listed: Dictionary, instances: IpcEnvelope) -> void:
	_last_listed = listed
	_last_instances = instances
	_objects.clear()
	for entry: Dictionary in listed.get("objects", []):
		_objects[String(entry.get("id", ""))] = entry
	_generators.clear()
	for entry: Dictionary in listed.get("generators", []):
		_generators[String(entry.get("id", ""))] = entry
	var transforms: PackedFloat32Array = instances.blobs.get("transforms", PackedFloat32Array())
	var wanted := {}
	_rows.clear()
	_pick_dirty = true
	for group: Dictionary in instances.result.get("groups", []):
		var key := String(group.get("mesh_key", ""))
		var first := int(group.get("first", 0))
		var tile := _tile_of(group)
		var origin := Origin.anchor_of(group.get("origin", [0.0, 0.0, 0.0]))
		var ids: Array = group.get("object_ids", [])
		for offset in ids.size():
			var object_id := String(ids[offset])
			var at := first + offset
			var row := transforms.slice(12 * at, 12 * at + 12)
			if not _rows.has(object_id):
				_rows[object_id] = []
			(_rows[object_id] as Array).append([key, _base_row64(row, origin)])
			if _elsewhere.has(object_id):
				continue
			var kind := _kind(object_id)
			var own: Dictionary = (_objects.get(object_id, {}) as Dictionary).get("materials", {})
			var group_key := "%s|%s|%d|%d|%s" % [kind, key, tile.x, tile.y, TexturedMaterials.signature(own)]
			if not wanted.has(group_key):
				wanted[group_key] = {
					"kind": kind,
					"mesh_key": key,
					"tile": tile,
					"own": own,
					"origin": origin,
					"ids": PackedStringArray(),
					"buffer": PackedFloat32Array(),
					"aspects": group.get("aspect_keys", {}),  # aspect -> mesh key (T-281), for PlaybackSignals
				}
			# Packed arrays are values: each is taken out, grown and put back.
			var held: Dictionary = wanted[group_key]
			var ids_held: PackedStringArray = held["ids"]
			ids_held.append(object_id)
			held["ids"] = ids_held
			var buffer: PackedFloat32Array = held["buffer"]
			buffer.append_array(row)
			held["buffer"] = buffer
	var changed := 0
	for group_key: String in _groups.keys():
		if not wanted.has(group_key):
			var gone: Dictionary = _groups[group_key]
			(gone["node"] as Node).queue_free()
			_groups.erase(group_key)
			changed += 1
	for group_key: String in wanted:
		var next: Dictionary = wanted[group_key]
		if _groups.has(group_key):
			var held: Dictionary = _groups[group_key]
			if held["ids"] == next["ids"] and held["buffer"] == next["buffer"] and held["origin"] == next["origin"]:
				continue
			Origin.place(held["node"] as MultiMeshInstance3D, next["origin"])
			_fill(held["node"] as MultiMeshInstance3D, next)
			next["node"] = held["node"]
		else:
			next["node"] = _build(next)
		_groups[group_key] = next
		changed += 1
	_revision = int(instances.result.get("revision", _revision))
	_update_markers()
	_update_texts()
	_patches += 1
	_last_changed = changed
	_apply_visibility()
	patched.emit(changed)


## The object whose instance the ray through `screen` hits first, with the hit point in render space: `{id, point}`, or an empty
## dictionary. The ray is tested against each instance's mesh bounds, transformed by its row; each row is taken to render space in
## float64 first (T-233, Part B), so a far instance is tested at its own precision.
func pick(camera: Camera3D, screen: Vector2) -> Dictionary:
	if camera == null:
		return {}
	return pick_ray(camera.project_ray_origin(screen), camera.project_ray_normal(screen))


## The object whose instance the ray from `origin` along `direction` (render space) hits first, as [method pick] answers: the pick of
## the desktop's view ray, and of VR's pointer (T-238 A). With a finite `max_m` (T-240) only the hits within it count, and only the
## instances in the plan cells the reach crosses are tested.
func pick_ray(origin: Vector3, direction: Vector3, max_m: float = INF) -> Dictionary:
	if is_finite(max_m):
		return _pick_within(origin, direction, max_m)
	var best := {}
	var best_distance := INF
	for object_id: String in _rows:
		if not _shown(String(_kind(object_id))):
			continue
		for pair: Array in _rows[object_id]:
			var hit := _hit_of(pair, origin, direction)
			if not hit.is_empty() and float(hit["distance"]) < best_distance:
				best_distance = float(hit["distance"])
				best = {"id": object_id, "point": hit["point"]}
	return best


## Where the ray meets one instance's mesh bounds: `{point, distance}` in render space, or empty (also for a mesh not fetched yet).
func _hit_of(pair: Array, origin: Vector3, direction: Vector3) -> Dictionary:
	var mesh := _meshes.cached(String(pair[0])) if _meshes != null else null
	if mesh == null:
		return {}
	var transform := _render_transform(pair[1])
	var inverse := transform.affine_inverse()
	var hit: Variant = mesh.get_aabb().intersects_ray(inverse * origin, inverse.basis * direction)
	if hit == null:
		return {}
	var point: Vector3 = transform * (hit as Vector3)
	return {"point": point, "distance": origin.distance_to(point)}


## The reach is walked in pieces of [constant PICK_CELL_M], nearest first: a hit at distance d lies in a cell of the piece holding d, and
## every instance whose bounds reach that cell is listed under it, so the walk stops after the first piece that ends beyond the best hit.
func _pick_within(origin: Vector3, direction: Vector3, max_m: float) -> Dictionary:
	_index_for_pick()
	if _pick_cells.is_empty():
		return {}
	var start := Origin.render_to_base(origin)
	var ray := direction.normalized()
	var shown := {}
	var seen := {}
	var best := {}
	var best_distance := INF
	var near := 0.0
	while near < max_m and near <= best_distance:
		var far := minf(near + PICK_CELL_M, max_m)
		var a_x := start[0] + float(ray.x) * near
		var a_z := start[2] + float(ray.z) * near
		var b_x := start[0] + float(ray.x) * far
		var b_z := start[2] + float(ray.z) * far
		for cx in range(floori(minf(a_x, b_x) / PICK_CELL_M), floori(maxf(a_x, b_x) / PICK_CELL_M) + 1):
			for cz in range(floori(minf(a_z, b_z) / PICK_CELL_M), floori(maxf(a_z, b_z) / PICK_CELL_M) + 1):
				for entry: Array in _pick_cells.get(Vector2i(cx, cz), []):
					var object_id := String(entry[0])
					var seen_key := "%s#%d" % [object_id, int(entry[1])]
					if seen.has(seen_key):
						continue
					seen[seen_key] = true
					if not shown.has(object_id):
						shown[object_id] = _shown(String(_kind(object_id)))
					if not bool(shown[object_id]):
						continue
					var hit := _hit_of((_rows[object_id] as Array)[int(entry[1])], origin, direction)
					if not hit.is_empty() and float(hit["distance"]) <= max_m and float(hit["distance"]) < best_distance:
						best_distance = float(hit["distance"])
						best = {"id": object_id, "point": hit["point"]}
		near = far
	return best


## Builds the bounded pick's index when the rows changed, or a mesh it lacked has arrived: each instance under every plan cell that its
## bounds' sphere covers, centred on its row's translation (base-relative).
func _index_for_pick() -> void:
	if not _pick_dirty and _meshes != null:
		for key: String in _pick_missing:
			if _meshes.cached(key) != null:
				_pick_dirty = true
				break
	if not _pick_dirty:
		return
	_pick_dirty = false
	_pick_cells.clear()
	_pick_missing.clear()
	var radius_of := {}
	for object_id: String in _rows:
		var pairs: Array = _rows[object_id]
		for index in pairs.size():
			var key := String(pairs[index][0])
			var mesh := _meshes.cached(key) if _meshes != null else null
			if mesh == null:
				_pick_missing[key] = true
				continue
			if not radius_of.has(key):
				var aabb := mesh.get_aabb()
				var far := 0.0
				for corner in 8:
					far = maxf(far, aabb.get_endpoint(corner).length())
				radius_of[key] = far
			var row: PackedFloat64Array = pairs[index][1]
			# The basis's Frobenius norm bounds how far it moves a point, shear included.
			var norm := sqrt(row[0] * row[0] + row[1] * row[1] + row[2] * row[2] + row[4] * row[4] + row[5] * row[5]
					+ row[6] * row[6] + row[8] * row[8] + row[9] * row[9] + row[10] * row[10])
			var radius := float(radius_of[key]) * norm
			for cx in range(floori((row[3] - radius) / PICK_CELL_M), floori((row[3] + radius) / PICK_CELL_M) + 1):
				for cz in range(floori((row[11] - radius) / PICK_CELL_M), floori((row[11] + radius) / PICK_CELL_M) + 1):
					var cell := Vector2i(cx, cz)
					if not _pick_cells.has(cell):
						_pick_cells[cell] = []
					(_pick_cells[cell] as Array).append([object_id, index])


func _kind(object_id: String) -> String:
	var entry: Dictionary = _objects.get(object_id, {})
	if _group_of.is_valid():
		var group := String(_group_of.call(entry))
		if not group.is_empty():
			return group
	var kind := ""
	if _kind_of.is_valid():
		kind = String(_kind_of.call(String(entry.get("ref", ""))))
	return kind if not kind.is_empty() else DEFAULT_KIND


func _build(group: Dictionary) -> MultiMeshInstance3D:
	var multimesh := MultiMesh.new()
	multimesh.transform_format = MultiMesh.TRANSFORM_3D
	var node := MultiMeshInstance3D.new()
	var tile: Vector2i = group["tile"]
	node.name = "%s_%d_%d" % [String(group["mesh_key"]).left(12), tile.x, tile.y]
	node.multimesh = multimesh
	var origin: PackedFloat64Array = group["origin"]
	Origin.place(node, origin)
	_kind_root(String(group["kind"])).add_child(node)
	_fill(node, group)
	return node


## The tile of a group of `object.instances` (T-233): the backend's 512 m context tile, `[tx, ty]`.
static func _tile_of(group: Dictionary) -> Vector2i:
	var cell: Array = group.get("tile", [0, 0])
	return Vector2i(int(cell[0]), int(cell[1]))


## A row of a group's buffer (relative to the group's origin) in the base point's frame, 12 floats in float64: the translation is the
## origin plus the row's translation, summed before any narrowing (T-233).
static func _base_row64(row: PackedFloat32Array, origin: PackedFloat64Array) -> PackedFloat64Array:
	var out := PackedFloat64Array()
	out.resize(12)
	for index in 12:
		out[index] = float(row[index])
	out[3] = origin[0] + float(row[3])
	out[7] = origin[1] + float(row[7])
	out[11] = origin[2] + float(row[11])
	return out


static func _basis_of(row: PackedFloat64Array) -> Basis:
	return Basis(
		Vector3(float(row[0]), float(row[4]), float(row[8])),
		Vector3(float(row[1]), float(row[5]), float(row[9])),
		Vector3(float(row[2]), float(row[6]), float(row[10])),
	)


## The base-relative transform of a float64 row, narrowed for the readouts (see [method transforms_of]).
static func _transform_of(row: PackedFloat64Array) -> Transform3D:
	return Transform3D(_basis_of(row), Vector3(float(row[3]), float(row[7]), float(row[11])))


## The render-space transform of a float64 row: its translation is taken to render space in float64 and only then narrowed (T-233).
static func _render_transform(row: PackedFloat64Array) -> Transform3D:
	return Transform3D(_basis_of(row), Origin.local(row[3], row[7], row[11]))


func _fill(node: MultiMeshInstance3D, group: Dictionary) -> void:
	_builds += 1
	var buffer: PackedFloat32Array = group["buffer"]
	var multimesh := node.multimesh
	multimesh.instance_count = buffer.size() / 12
	multimesh.buffer = buffer
	var key := String(group["mesh_key"])
	if multimesh.mesh == null and _meshes != null:
		multimesh.mesh = TexturedMaterials.own_mesh(_meshes.cached(key), group["own"])
		if multimesh.mesh == null:
			_attach_mesh(node, key, group["own"])


func _attach_mesh(node: MultiMeshInstance3D, key: String, own: Dictionary) -> void:
	_attaching += 1
	var fetched := await _meshes.mesh(key)
	_attaching -= 1
	if fetched != null and is_instance_valid(node):
		node.multimesh.mesh = TexturedMaterials.own_mesh(fetched, own)


## True when no refresh runs and no group waits for its mesh (T-235, [ViewSettle]).
func settled() -> bool:
	return not _refreshing and _attaching == 0


func settle_name() -> String:
	return "objects"


func _kind_root(kind: String) -> Node3D:
	if _kind_roots.has(kind):
		return _kind_roots[kind]
	var root := Node3D.new()
	root.name = kind.capitalize().replace(" ", "")
	add_child(root)
	_kind_roots[kind] = root
	if _layers != null and not _layers.layers().any(func(layer: Dictionary) -> bool: return String(layer["layer_id"]) == KIND_LAYER_PREFIX + kind):
		_layers.define(KIND_LAYER_PREFIX + kind, kind.capitalize())
	root.visible = _shown(kind)
	return root


## The kinds the layer holds, sorted.
func kinds() -> PackedStringArray:
	var found := PackedStringArray(_kind_roots.keys())
	found.sort()
	return found


func kind_root(kind: String) -> Node3D:
	return _kind_roots.get(kind)


func _shown(kind: String) -> bool:
	if _layers == null:
		return true
	return _layers.is_visible(LAYER_ID) and _layers.is_visible(KIND_LAYER_PREFIX + kind)


func _apply_visibility() -> void:
	for kind: String in _kind_roots:
		(_kind_roots[kind] as Node3D).visible = _shown(kind)
	for object_id: String in _markers:
		(_markers[object_id] as Node3D).visible = _shown(_kind(object_id))


func _on_layer_changed(layer_id: String) -> void:
	if layer_id == LAYER_ID or layer_id.begins_with(KIND_LAYER_PREFIX):
		_apply_visibility()


func _update_markers() -> void:
	for object_id: String in _markers.keys():
		var flags: Array = (_objects.get(object_id, {}) as Dictionary).get("flags", [])
		if flags.is_empty() or not _rows.has(object_id):
			(_markers[object_id] as Node).queue_free()
			_markers.erase(object_id)
	for object_id: String in _objects:
		var flags: Array = (_objects[object_id] as Dictionary).get("flags", [])
		if flags.is_empty() or not _rows.has(object_id):
			continue
		var marker: MeshInstance3D = _markers.get(object_id)
		if marker == null:
			marker = MeshInstance3D.new()
			marker.name = "Flag_%s" % object_id.left(12)
			marker.mesh = _marker_mesh
			marker.material_override = _marker_material
			marker.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			add_child(marker)
			_markers[object_id] = marker
		var first: PackedFloat64Array = (_rows[object_id] as Array)[0][1]
		Origin.place(marker, Origin.offset64(PackedFloat64Array([first[3], first[7], first[11]]), Vector3.UP * MARKER_LIFT_M))


func _update_texts() -> void:
	for object_id: String in _texts.keys():
		if String((_objects.get(object_id, {}) as Dictionary).get("text", "")).is_empty() or _board_of(object_id).is_empty():
			_drop_texts(object_id)
	for object_id: String in _objects:
		var text := String((_objects[object_id] as Dictionary).get("text", ""))
		var board := _board_of(object_id)
		if text.is_empty() or board.is_empty():
			continue
		var faces := board_faces(board[0] as PackedFloat64Array, board[1] as AABB)
		var labels: Array = _texts.get(object_id, [])
		if labels.size() != faces.size():
			_drop_texts(object_id)
			labels = []
			for index in faces.size():
				var label := Label3D.new()
				label.name = "Text_%s_%d" % [object_id.left(12), index]
				label.font_size = TEXT_FONT_PX
				label.outline_size = 0
				label.modulate = TEXT_COLOUR
				label.double_sided = false
				label.shaded = true
				label.no_depth_test = false
				_kind_root(_kind(object_id)).add_child(label)
				labels.append(label)
			_texts[object_id] = labels
		for index in faces.size():
			var label: Label3D = labels[index]
			var face: Array = faces[index]
			label.text = text
			label.pixel_size = text_pixel_size(text, float(face[2]), float(face[3]))
			Origin.place(label, face[0] as PackedFloat64Array)
			label.basis = face[1] as Basis


func _drop_texts(object_id: String) -> void:
	for label: Variant in _texts.get(object_id, []):
		if is_instance_valid(label):
			(label as Node).queue_free()
	_texts.erase(object_id)


## The row and the board of the object's first instance whose mesh has a board: `[row, AABB]`, or empty while none has (no mesh yet,
## or no sign material).
func _board_of(object_id: String) -> Array:
	if _meshes == null or not _rows.has(object_id):
		return []
	for pair: Array in _rows[object_id]:
		var mesh := _meshes.cached(String(pair[0]))
		if mesh != null and mesh.has_meta(ObjectMeshes.BOARD_META):
			return [pair[1], mesh.get_meta(ObjectMeshes.BOARD_META)]
	return []


func _on_mesh_fetched(_key: String, _mesh: ArrayMesh) -> void:
	if not _objects.is_empty():
		_update_texts()


## The two broad faces of `board` (an [AABB] in the item's frame: x forward, y left, z up) of an instance whose row is `row` (the 12
## base-relative floats [R | t], row by row): each is `[anchor, basis, width, height]`, the anchor a float64 point a little off the
## face's centre, the basis a label's (x along the face, y up, z out of the face), and the face's width and height in metres.
static func board_faces(row: PackedFloat64Array, board: AABB) -> Array:
	var turn := Basis(Vector3(row[0], row[4], row[8]), Vector3(row[1], row[5], row[9]), Vector3(row[2], row[6], row[10]))
	var at := PackedFloat64Array([row[3], row[7], row[11]])
	var size := board.size
	var across_x := size.x <= size.y
	var axis := Vector3(1.0, 0.0, 0.0) if across_x else Vector3(0.0, 1.0, 0.0)
	var half := 0.5 * (size.x if across_x else size.y) + TEXT_GAP_M
	var width := size.y if across_x else size.x
	var faces: Array = []
	for side: float in [1.0, -1.0]:
		var out := axis * side
		var up := Vector3(0.0, 0.0, 1.0)
		var face := Basis(up.cross(out), up, out)
		var centre := board.get_center() + out * half
		faces.append([Origin.offset64(at, turn * centre), (turn * face).orthonormalized(), width, size.z])
	return faces


## The pixel size that fits `text` on a face `width` by `height` metres: as tall as [constant TEXT_HEIGHT_SHARE] of the face, narrower
## when the text would not fit across it.
static func text_pixel_size(text: String, width: float, height: float) -> float:
	var by_height := TEXT_HEIGHT_SHARE * height / float(TEXT_FONT_PX)
	var glyphs := maxf(1.0, float(text.length()))
	var by_width := TEXT_WIDTH_SHARE * width / (glyphs * GLYPH_WIDTH_SHARE * float(TEXT_FONT_PX))
	return maxf(1e-5, minf(by_height, by_width))


func _sorted_groups() -> Array:
	var keys := _groups.keys()
	keys.sort()
	var out: Array = []
	for key: String in keys:
		out.append(_groups[key])
	return out

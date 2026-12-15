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
## Objects group). An object with a flag (its station left its track) shows a marker, and the Inspector says why.

signal patched(changed_groups: int)

const LAYER_ID := "objects"
const KIND_LAYER_PREFIX := "objects."
const DEFAULT_KIND := "equipment"
const MARKER_COLOUR := Color(1.0, 0.36, 0.2)
const MARKER_LIFT_M := 1.5
const MARKER_RADIUS_M := 0.6

var _request: Callable
var _meshes: ObjectMeshes
var _kind_of := Callable()  # (ref) -> kind
var _groups := {}  # group key -> {kind, mesh_key, tile, origin: PackedFloat64Array, ids: PackedStringArray, buffer: PackedFloat32Array, node}
var _kind_roots := {}  # kind -> Node3D
var _objects := {}  # object id -> ObjectDTO dictionary
var _generators := {}  # generator id -> GeneratorDTO dictionary
var _rows := {}  # object id -> Array of [mesh_key, Transform3D]
var _markers := {}  # object id -> MeshInstance3D
var _marker_mesh := SphereMesh.new()
var _marker_material := StandardMaterial3D.new()
var _patches := 0
var _builds := 0
var _last_changed := 0
var _refreshing := false
var _refresh_again := false
var _revision := -1
var _layers: LayerState
var _elsewhere := {}  # object id -> true: drawn by another layer in place of its instance (T-198)
var _last_listed := {}
var _last_instances: IpcEnvelope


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


func set_request(request: Callable) -> void:
	_request = request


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


## The transforms drawn for `object_id`: one [Transform3D] per instance, in the order of its groups.
func transforms_of(object_id: String) -> Array:
	var found: Array = []
	for pair: Array in _rows.get(object_id, []):
		found.append(pair[1])
	return found


## The centre of `object_id` in the view (T-203: where a check's marker sits and the camera flies): the middle of its first instance's
## mesh bounds placed by its transform, or the instance's origin while the mesh is not fetched; null when the layer has no instance of it.
func centre_of(object_id: String) -> Variant:
	var rows: Array = _rows.get(object_id, [])
	if rows.is_empty():
		return null
	var transform: Transform3D = rows[0][1]
	var mesh := _meshes.cached(String(rows[0][0])) if _meshes != null else null
	return transform * mesh.get_aabb().get_center() if mesh != null else transform.origin


## The rows drawn for `object_id` in the base point's frame, 12 floats each: the MultiMesh buffer's rows with their group's origin added to
## the translation, in float64 before the narrowing (T-233).
func rows_of(object_id: String) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	for group: Dictionary in _sorted_groups():
		var ids: PackedStringArray = group["ids"]
		var buffer: PackedFloat32Array = group["buffer"]
		var origin: PackedFloat64Array = group["origin"]
		for index in ids.size():
			if ids[index] == object_id:
				out.append_array(_base_row(buffer.slice(12 * index, 12 * index + 12), origin))
	return out


## Every group's node, buffer and members, for the tests and the capture driver.
func groups() -> Array:
	return _sorted_groups()


func marker_count() -> int:
	return _markers.size()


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
## and the Inspector, but no MultiMesh draws them. A change patches the layer at once.
func set_drawn_elsewhere(ids: Array) -> void:
	var next := {}
	for object_id: Variant in ids:
		next[String(object_id)] = true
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
			(_rows[object_id] as Array).append([key, _base_transform(row, origin)])
			if _elsewhere.has(object_id):
				continue
			var kind := _kind(object_id)
			var group_key := "%s|%s|%d|%d" % [kind, key, tile.x, tile.y]
			if not wanted.has(group_key):
				wanted[group_key] = {
					"kind": kind,
					"mesh_key": key,
					"tile": tile,
					"origin": origin,
					"ids": PackedStringArray(),
					"buffer": PackedFloat32Array(),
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
			(held["node"] as MultiMeshInstance3D).position = Origin.local_of(next["origin"])
			_fill(held["node"] as MultiMeshInstance3D, next)
			next["node"] = held["node"]
		else:
			next["node"] = _build(next)
		_groups[group_key] = next
		changed += 1
	_revision = int(instances.result.get("revision", _revision))
	_update_markers()
	_patches += 1
	_last_changed = changed
	_apply_visibility()
	patched.emit(changed)


## The object whose instance the ray through `screen` hits first, with the hit point: `{id, point}`, or an empty dictionary. The
## ray is tested against each instance's mesh bounds, transformed by its row.
func pick(camera: Camera3D, screen: Vector2) -> Dictionary:
	if camera == null:
		return {}
	var origin := camera.project_ray_origin(screen)
	var direction := camera.project_ray_normal(screen)
	var best := {}
	var best_distance := INF
	for object_id: String in _rows:
		if not _shown(String(_kind(object_id))):
			continue
		for pair: Array in _rows[object_id]:
			var mesh := _meshes.cached(String(pair[0])) if _meshes != null else null
			if mesh == null:
				continue
			var transform: Transform3D = pair[1]
			var local_origin := transform.affine_inverse() * origin
			var local_direction := (transform.affine_inverse().basis * direction)
			var hit: Variant = mesh.get_aabb().intersects_ray(local_origin, local_direction)
			if hit == null:
				continue
			var point: Vector3 = transform * (hit as Vector3)
			var distance := origin.distance_to(point)
			if distance < best_distance:
				best_distance = distance
				best = {"id": object_id, "point": point}
	return best


func _kind(object_id: String) -> String:
	var entry: Dictionary = _objects.get(object_id, {})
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
	node.position = Origin.local_of(origin)
	_kind_root(String(group["kind"])).add_child(node)
	_fill(node, group)
	return node


## The tile of a group of `object.instances` (T-233): the backend's 512 m context tile, `[tx, ty]`.
static func _tile_of(group: Dictionary) -> Vector2i:
	var cell: Array = group.get("tile", [0, 0])
	return Vector2i(int(cell[0]), int(cell[1]))


## A row of a group's buffer (relative to the group's origin) in the base point's frame: its translation plus the origin, in float64.
static func _base_row(row: PackedFloat32Array, origin: PackedFloat64Array) -> PackedFloat32Array:
	var out := row.duplicate()
	out[3] = row[3] + origin[0]
	out[7] = row[7] + origin[1]
	out[11] = row[11] + origin[2]
	return out


## The transform of one row of a group (relative to its origin), in the base point's frame (T-233).
static func _base_transform(row: PackedFloat32Array, origin: PackedFloat64Array) -> Transform3D:
	return ObjectMeshes.transform_of(_base_row(row, origin), 0)


func _fill(node: MultiMeshInstance3D, group: Dictionary) -> void:
	_builds += 1
	var buffer: PackedFloat32Array = group["buffer"]
	var multimesh := node.multimesh
	multimesh.instance_count = buffer.size() / 12
	multimesh.buffer = buffer
	var key := String(group["mesh_key"])
	if multimesh.mesh == null and _meshes != null:
		multimesh.mesh = _meshes.cached(key)
		if multimesh.mesh == null:
			_attach_mesh(node, key)


func _attach_mesh(node: MultiMeshInstance3D, key: String) -> void:
	var fetched := await _meshes.mesh(key)
	if fetched != null and is_instance_valid(node):
		node.multimesh.mesh = fetched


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
		var first: Transform3D = (_rows[object_id] as Array)[0][1]
		marker.position = Origin.local(first.origin.x, first.origin.y, first.origin.z) + Vector3.UP * MARKER_LIFT_M


func _sorted_groups() -> Array:
	var keys := _groups.keys()
	keys.sort()
	var out: Array = []
	for key: String in keys:
		out.append(_groups[key])
	return out

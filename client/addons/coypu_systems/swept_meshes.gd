class_name SweptMeshes
extends Node3D
## The swept meshes of the rule generators (T-198, contract item 5): a platform section is a straight extrusion in its item, so on a curve
## or with cant the backend bakes its drawing, `generator.mesh`, the section's profile swept along its edge. Each chunk is drawn as
## received: its vertices, normals and triangles are the blobs, set on an [ArrayMesh] without a change, and the node stands at the chunk's
## `tile_origin`. The generated object keeps its straight instance in [ObjectLayer] for picking and the Inspector; the layer leaves its
## rows out ([method ObjectLayer.set_drawn_elsewhere]), so the section is drawn once, swept.
##
## The meshes are read again on each patch of the object layer (a generator's run, a follow after a track edit, an undo), one generator at
## a time; a chunk whose blobs did not change keeps its node.

## A refresh ended: `generators` is how many generators have a swept mesh.
signal refreshed(generators: int)

## The rule kinds whose generators are drawn swept.
const SWEPT_KINDS: Array[String] = [SystemsText.PLATFORM]
const LAYER_ID := "objects"

var _request := Callable()
var _layer: ObjectLayer
var _meshes: ObjectMeshes
var _kind_of := Callable()  # (rule sha256) -> rule kind
var _layers: LayerState
var _chunks := {}  # object id -> {node: MeshInstance3D, generator: String, vertices: PackedVector3Array, indices: PackedInt32Array}
var _refreshing := false
var _again := false
var _fetches := 0
var _builds := 0
var _hiding := false


func _init() -> void:
	name = "SweptMeshes"


## `request` is `(method, params) -> IpcEnvelope`; `layer` is the placed objects' layer; `meshes` builds an [ArrayMesh] from blobs; `kind_of`
## maps a rule's SHA-256 to its kind.
func setup(request: Callable, layer: ObjectLayer, meshes: ObjectMeshes, kind_of: Callable, layers: LayerState = null) -> void:
	_request = request
	_layer = layer
	_meshes = meshes
	_kind_of = kind_of
	_layers = layers
	if not _layer.patched.is_connected(_on_patched):
		_layer.patched.connect(_on_patched)
	if _layers != null and not _layers.layer_changed.is_connected(_on_layer_changed):
		_layers.layer_changed.connect(_on_layer_changed)


func set_request(request: Callable) -> void:
	_request = request


## The objects drawn swept.
func object_ids() -> Array:
	return _chunks.keys()


func chunk_count() -> int:
	return _chunks.size()


## The node of `object_id`'s swept mesh, or null.
func node_of(object_id: String) -> MeshInstance3D:
	var chunk: Dictionary = _chunks.get(object_id, {})
	return chunk.get("node")


## The vertex buffer drawn for `object_id`, read back from its mesh's surfaces (one per material), in order.
func vertex_buffer(object_id: String) -> PackedVector3Array:
	var node := node_of(object_id)
	if node == null or node.mesh == null:
		return PackedVector3Array()
	var arrays := node.mesh.surface_get_arrays(0)
	return arrays[Mesh.ARRAY_VERTEX]


## How many `generator.mesh` requests were sent, and how many chunk nodes were (re)built.
func fetch_count() -> int:
	return _fetches


func build_count() -> int:
	return _builds


## Whether `generator` is drawn swept: a rule generator whose rule sweeps a section.
func sweeps(generator: Dictionary) -> bool:
	if not SystemsText.is_rule_generator(generator) or not _kind_of.is_valid():
		return false
	return SWEPT_KINDS.has(String(_kind_of.call(SystemsText.rule_sha(generator))))


## Coroutine. Reads the swept meshes of every generator that sweeps and draws them; the objects they draw leave the layer's buffers. A
## refresh asked for while one runs runs once more after it.
func refresh() -> void:
	if _refreshing:
		_again = true
		return
	_refreshing = true
	while true:
		_again = false
		await _refresh_once()
		if not _again:
			break
	_refreshing = false


func is_refreshing() -> bool:
	return _refreshing


## True when no refresh runs (T-235, [ViewSettle]): each swept mesh is drawn as its reply arrives.
func settled() -> bool:
	return not _refreshing


func settle_name() -> String:
	return "swept"


func _refresh_once() -> void:
	var drawn := {}
	var generators := 0
	for generator_id: String in _layer.generator_ids():
		var generator := _layer.generator(generator_id)
		if not sweeps(generator):
			continue
		_fetches += 1
		var envelope: IpcEnvelope = await _request.call("generator.mesh", {"id": generator_id})
		if envelope == null or envelope.type != "res":
			continue
		generators += 1
		apply(envelope, drawn)
	for object_id: String in _chunks.keys():
		if not drawn.has(object_id):
			(_chunks[object_id]["node"] as Node).queue_free()
			_chunks.erase(object_id)
	# The layer patches when the set changes; that patch is this refresh's own, not a change to read again.
	_hiding = true
	_layer.set_drawn_elsewhere(drawn.keys())
	_hiding = false
	_apply_visibility()
	refreshed.emit(generators)


## Draws one `generator.mesh` reply; `drawn` collects the object ids it drew.
func apply(envelope: IpcEnvelope, drawn: Dictionary = {}) -> void:
	var materials: Array = envelope.result.get("materials", [])
	for chunk: Dictionary in envelope.result.get("chunks", []):
		var index := int(chunk.get("chunk_index", 0))
		var object_id := String(chunk.get("object_id", ""))
		var vertices: PackedVector3Array = envelope.blobs.get("vertices_%d" % index, PackedVector3Array())
		var indices: PackedInt32Array = envelope.blobs.get("indices_%d" % index, PackedInt32Array())
		var origin_values: Array = chunk.get("tile_origin", [0.0, 0.0, 0.0])
		var origin := Origin.anchor_of(origin_values)
		drawn[object_id] = true
		var own: Dictionary = _layer.object(object_id).get("materials", {}) if _layer != null else {}
		var held: Dictionary = _chunks.get(object_id, {})
		if not held.is_empty() and held["vertices"] == vertices and held["indices"] == indices and held.get("origin") == origin:
			Origin.place(held["node"] as Node3D, origin)
			TexturedMaterials.wear((held["node"] as MeshInstance3D).mesh, own)  # T-278
			continue
		var blobs := {
			"positions": vertices,
			"normals": envelope.blobs.get("normals_%d" % index, PackedVector3Array()),
			"indices": indices,
			"material": envelope.blobs.get("material_%d" % index, PackedByteArray()),
		}
		var mesh_envelope := IpcEnvelope.new()
		mesh_envelope.type = "res"
		mesh_envelope.result = {"materials": materials}
		mesh_envelope.blobs = blobs
		var node: MeshInstance3D = held.get("node")
		if node == null:
			node = MeshInstance3D.new()
			node.name = "Swept_%s" % object_id.left(12)
			add_child(node)
		node.mesh = _meshes.build(mesh_envelope)
		TexturedMaterials.wear(node.mesh, own)  # T-278: the object's own materials
		Origin.place(node, origin)
		_builds += 1
		_chunks[object_id] = {"node": node, "generator": String(envelope.result.get("generator_id", "")), "vertices": vertices, "indices": indices, "origin": origin}


func _on_patched(_changed: int) -> void:
	if not _hiding:
		refresh()


func _apply_visibility() -> void:
	visible = _layers == null or _layers.is_visible(LAYER_ID)


func _on_layer_changed(layer_id: String) -> void:
	if layer_id == LAYER_ID:
		_apply_visibility()

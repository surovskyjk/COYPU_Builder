class_name RoadStrips
extends Node3D
## The trolleybus and road alignments drawn as roads (T-265, contract 1): each a carriageway strip on its profile, in the road material,
## with no rails. The strip's width is the backend's (`alignment.paved_widths`: the sections' carriageway edges, or the mode's default
## width where no section is assigned); the client only offsets the frame table's rows by it, left by `-basis.x` and right by `basis.x`,
## so it computes no geometry the backend owns. A strip is cut into chunks of [constant CHUNK_LENGTH_M], each a [MeshInstance3D]
## whose vertices are relative to its own anchor, the row at its first station, placed by [method Origin.place] (ADR 0026 §3).
##
## A design whose built corridor is shown ([method set_replaced]) hides its strip: the corridor's surfaces replace it, as they replace
## a rail design's ballast. The strips are the layer [constant LAYER_ID], "Road" in the Layers panel.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

const LAYER_ID := "road"
const CHUNK_LENGTH_M := 250.0
## The strip lies this far above the profile, so ground at the same height does not flicker through it.
const LIFT_M := 0.05
const STATION_EPS_M := 1e-6
const KIND_META := &"mesh_kind"
const KIND := "road"

var _request := Callable()
var _table_source := Callable()
var _strips := {}  # alignment id -> {"node": Node3D, "spans": Array, "table": AlignmentTable}
var _replaced := ""
var _busy := 0
var _serials := {}  # alignment id -> the count of its loads: a newer load supersedes an older one


func _init() -> void:
	name = "RoadStrips"


func _ready() -> void:
	EventBus.layers_changed.connect(_on_layers_changed)
	_on_layers_changed()


func set_request(request: Callable) -> void:
	_request = request


## Test seam: a Callable `(alignment_id) -> AlignmentTable` (a coroutine). Empty reads [method Session.fetch_alignment_table].
func set_table_source(source: Callable) -> void:
	_table_source = source


## Whether `mode` is drawn as a road: the street modes, trolleybus and road_service (the backend's Mode values).
static func is_road_mode(mode: String) -> bool:
	return mode == "trolleybus" or mode == "road_service"


## The ids of the strips shown, sorted.
func ids() -> Array[String]:
	var found: Array[String] = []
	for id: String in _strips:
		found.append(id)
	found.sort()
	return found


func has_strip(id: String) -> bool:
	return _strips.has(id)


## The node that holds the chunks of the strip `id`, or null.
func strip(id: String) -> Node3D:
	return _strips[id]["node"] if _strips.has(id) else null


## The spans the strip `id` was built from (`alignment.paved_widths`), or empty.
func spans(id: String) -> Array:
	return _strips[id]["spans"] if _strips.has(id) else []


## The chunks of the strip `id`, in station order.
func chunks(id: String) -> Array[MeshInstance3D]:
	var found: Array[MeshInstance3D] = []
	var node := strip(id)
	if node != null:
		for child in node.get_children():
			if child is MeshInstance3D:
				found.append(child)
	return found


## Coroutine. Shows the strips of `wanted` and only those: a strip not wanted goes, and a wanted one not shown is built.
func show_only(wanted: Array[String]) -> void:
	for id in ids():
		if not wanted.has(id):
			_remove(id)
	for id in wanted:
		if not _strips.has(id):
			await refresh(id)


## Coroutine. Builds the strip `id` again from a fresh table and fresh widths.
func refresh(id: String) -> void:
	_busy += 1
	_serials[id] = int(_serials.get(id, 0)) + 1
	var serial := int(_serials[id])
	var table: AlignmentTable = null
	if _table_source.is_valid():
		table = await _table_source.call(id)
	else:
		table = await Session.fetch_alignment_table(id)
	var widths: IpcEnvelope = null
	if _request.is_valid():
		widths = await _request.call("alignment.paved_widths", {"alignment_id": id})
	_busy -= 1
	if serial != int(_serials.get(id, 0)) or not is_inside_tree():
		return
	if table == null or widths == null or widths.type != "res":
		return
	var found: Array = widths.result.get("spans", [])
	_remove(id)
	if found.is_empty():
		return
	var node := Node3D.new()
	node.name = "Road_%s" % id.left(8)
	add_child(node)
	_strips[id] = {"node": node, "spans": found, "table": table}
	var start := float(found[0].get("station_from", table.station_start()))
	var end := float(found[found.size() - 1].get("station_to", table.station_end()))
	var at := start
	var index := 0
	while at < end - STATION_EPS_M:
		var to := minf(at + CHUNK_LENGTH_M, end)
		var chunk := build_chunk(table, found, at, to)
		if chunk != null:
			chunk.name = "Chunk%d" % index
			node.add_child(chunk)
			Origin.place(chunk, chunk.get_meta(&"anchor"))
		at = to
		index += 1
	node.visible = id != _replaced


## Coroutine. Brings the strips to `change` (a `document.changed` result): a strip the change names, or every strip on a full change,
## is built again; a removed alignment's strip goes.
func apply_change(change: Dictionary) -> void:
	var full := bool(change.get("full", false))
	for id in ids():
		if (change.get("removed", []) as Array).has(id):
			_remove(id)
			continue
		var named := full or (change.get("changed", []) as Array).has(id) or (change.get("added", []) as Array).has(id)
		for span: Dictionary in change.get("spans", []):
			named = named or String(span.get("alignment_id", "")) == id
		if named:
			await refresh(id)


## The design whose built corridor is shown (CorridorSurfaces), "" for none: its strip hides, the others show.
func set_replaced(design_id: String) -> void:
	_replaced = design_id
	for id: String in _strips:
		(_strips[id]["node"] as Node3D).visible = id != design_id


func replaced() -> String:
	return _replaced


func clear() -> void:
	for id in ids():
		_remove(id)


## True when no strip is being fetched ([ViewSettle]).
func settled() -> bool:
	return _busy == 0


func settle_name() -> String:
	return "road"


## The width either side of the axis at `station`, from `spans` (`{station_from, station_to, left_m, right_m}` in station order): the span
## that holds the station, the next one at a boundary.
static func width_at(found: Array, station: float) -> Vector2:
	var picked: Dictionary = found[0] if not found.is_empty() else {}
	for span: Dictionary in found:
		if float(span.get("station_from", 0.0)) <= station + STATION_EPS_M:
			picked = span
	return Vector2(float(picked.get("left_m", 0.0)), float(picked.get("right_m", 0.0)))


## The stations a chunk from `from` to `to` is built at: the table's own rows inside it, its ends, and the spans' ends inside it.
static func chunk_stations(table: AlignmentTable, found: Array, from: float, to: float) -> PackedFloat64Array:
	var out := PackedFloat64Array([from])
	var rows := table.stations()
	for i in rows.size():
		var s := float(rows[i])
		if s > from + STATION_EPS_M and s < to - STATION_EPS_M:
			out.append(s)
	for span: Dictionary in found:
		var edge := float(span.get("station_from", 0.0))
		if edge > from + STATION_EPS_M and edge < to - STATION_EPS_M:
			out.append(edge)
	out.append(to)
	out.sort()
	return out


## One chunk of a strip from `from` to `to`: two vertices per station, the left and the right edge, lifted by [constant LIFT_M]
## along the frame's up axis, relative to the anchor (the row at `from`, stored in the `anchor` meta). Null with fewer than two stations.
static func build_chunk(table: AlignmentTable, found: Array, from: float, to: float) -> MeshInstance3D:
	var stations := chunk_stations(table, found, from, to)
	if stations.size() < 2:
		return null
	var anchor := table.position64_at(from)
	var vertices := PackedVector3Array()
	var normals := PackedVector3Array()
	var indices := PackedInt32Array()
	for i in stations.size():
		var s := stations[i]
		var sample := table.sample(s)
		var basis := Basis(sample.rotation)
		var width := width_at(found, s)
		var here := Origin.vector_of(Origin.diff64(table.position64_at(s), anchor)) + basis.y * LIFT_M
		vertices.append(here - basis.x * width.x)
		vertices.append(here + basis.x * width.y)
		normals.append(basis.y)
		normals.append(basis.y)
		if i > 0:
			var a := 2 * (i - 1)
			indices.append_array(PackedInt32Array([a, a + 2, a + 1, a + 1, a + 2, a + 3]))
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	mesh.surface_set_material(0, TrackMaterials.road_material())
	var chunk := MeshInstance3D.new()
	chunk.mesh = mesh
	chunk.set_meta(KIND_META, KIND)
	chunk.set_meta(&"anchor", anchor)
	chunk.set_meta(&"station_range", PackedFloat64Array([from, to]))
	return chunk


func _remove(id: String) -> void:
	if not _strips.has(id):
		return
	var node: Node3D = _strips[id]["node"]
	_strips.erase(id)
	# Hidden at once and freed at the end of the frame, in the tree until then; no lookup is by name, so a strip built again in the same
	# frame does not need the old one gone.
	if is_instance_valid(node):
		node.visible = false
		node.queue_free()


func _on_layers_changed() -> void:
	visible = Session.layers().is_visible(LAYER_ID)

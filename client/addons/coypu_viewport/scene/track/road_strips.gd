class_name RoadStrips
extends Node3D
## The trolleybus and road alignments drawn as roads (T-265, contract 1): each a carriageway strip on its profile, in the road material,
## with no rails. The strip's width is the backend's (`alignment.paved_widths`: the carriageway edges of the street's sections, else of
## its mode's section, else a fixed width the reply names); the client only offsets the frame table's rows by it, left by `-basis.x` and
## right by `basis.x`, so it computes no geometry the backend owns. A strip is cut into chunks of [constant CHUNK_LENGTH_M], each a
## [MeshInstance3D] whose vertices are relative to its own anchor, the row at its first station, placed by [method Origin.place]
## (ADR 0026 §3).
##
## A design whose built corridor is shown ([method set_replaced]) hides its strip: the corridor's surfaces replace it, as they replace
## a rail design's ballast. The strips are the layer [constant LAYER_ID], "Road" in the Layers panel.
##
## **No shadow (T-270, F364).** A strip lies on its profile with nothing drawn under it, so where the ground falls away its shadow on
## the ground beside it read as the strip's vertical side. The strip and its panels cast no shadow; side slopes down to the ground are
## the backend's to give and are not drawn.
##
## **Tram crossings (T-270).** Where a tram street crossing takes the street, the backend's spans leave a gap (`gaps` of the reply), and
## no chunk is built inside it: chunks run over each stretch of spans that join, from the spans' own stations. Each gap is drawn as a
## paved panel ([constant PANEL_KIND]) at the tram's rail head, [constant PANEL_BELOW_HEAD_M] under it, so the rails show over the whole
## crossing and no hole opens down to the ground. The panel is the street's rows over the gap offset by the gap's reach and lifted by
## the backend's rise of the rail head over the street's profile at the gap's corners, taken linearly between them. Over the last
## [constant RAMP_M] before a gap the strip runs from its own surface ([constant LIFT_M] over the profile) to the panel's edge (T-290), so
## no seam shows the ground between them and no step stands in front of the rails.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

const LAYER_ID := "road"
const CHUNK_LENGTH_M := 250.0
## The strip lies this far above the profile, so ground at the same height does not flicker through it.
const LIFT_M := 0.05
const STATION_EPS_M := 1e-6
const KIND_META := &"mesh_kind"
const KIND := "road"
const PANEL_KIND := "road_panel"
## A crossing's panel lies this far under the tram's rail head, so the rail heads show above it without flickering.
const PANEL_BELOW_HEAD_M := 0.005
## The strip meets a gap's panel over this length.
const RAMP_M := 1.5

var _request := Callable()
var _table_source := Callable()
var _strips := {}  # alignment id -> {"node": Node3D, "spans": Array, "gaps": Array, "table": AlignmentTable}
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


## The gaps the strip `id` was built with (`alignment.paved_widths`' `gaps`: the tram crossings), or empty.
func gaps(id: String) -> Array:
	return _strips[id]["gaps"] if _strips.has(id) else []


## The chunks of the strip `id`, in station order.
func chunks(id: String) -> Array[MeshInstance3D]:
	return _meshes_of(id, KIND)


## The paved panels of the strip `id`, one per gap, in station order.
func panels(id: String) -> Array[MeshInstance3D]:
	return _meshes_of(id, PANEL_KIND)


func _meshes_of(id: String, kind: String) -> Array[MeshInstance3D]:
	var found: Array[MeshInstance3D] = []
	var node := strip(id)
	if node != null:
		for child in node.get_children():
			if child is MeshInstance3D and String(child.get_meta(KIND_META, "")) == kind:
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
	var cuts: Array = widths.result.get("gaps", [])
	var level: Array = widths.result.get("level_crossings", [])
	_remove(id)
	if found.is_empty():
		return
	var node := Node3D.new()
	node.name = "Road_%s" % id.left(8)
	add_child(node)
	_strips[id] = {"node": node, "spans": found, "gaps": cuts, "table": table, "level": level}
	var index := 0
	var stretches := runs(found)
	for k in range(0, stretches.size(), 2):
		var at := stretches[k]
		var end := stretches[k + 1]
		while at < end - STATION_EPS_M:
			var to := minf(at + CHUNK_LENGTH_M, end)
			var chunk := build_chunk(table, found, at, to, cuts)
			if chunk != null:
				chunk.name = "Chunk%d" % index
				node.add_child(chunk)
				Origin.place(chunk, chunk.get_meta(&"anchor"))
			at = to
			index += 1
	for i in cuts.size():
		var panel := build_panel(table, cuts[i])
		if panel != null:
			panel.name = "Panel%d" % i
			node.add_child(panel)
			Origin.place(panel, panel.get_meta(&"anchor"))
	node.visible = id != _replaced


## Coroutine. Brings the strips to `change` (a `document.changed` result): a strip the change names, or every strip on a full change,
## is built again; a removed alignment's strip goes. A strip is built again too when the change names a crossing or a tram track one of
## its gaps holds, or adds anything that is not a strip, which may be a new crossing (T-270): the backend says where a street is cut.
func apply_change(change: Dictionary) -> void:
	var full := bool(change.get("full", false))
	var added: Array = change.get("added", [])
	var shown := ids()
	var anything_new := false
	for entity: Variant in added:
		anything_new = anything_new or not shown.has(String(entity))
	var named_ids := {}
	for key in ["added", "changed", "removed"]:
		for entity: Variant in change.get(key, []):
			named_ids[String(entity)] = true
	for id in shown:
		if (change.get("removed", []) as Array).has(id):
			_remove(id)
			continue
		var named := full or anything_new or named_ids.has(id)
		for span: Dictionary in change.get("spans", []):
			named = named or String(span.get("alignment_id", "")) == id
		for crossing: Variant in _strips[id].get("level", []):
			named = named or named_ids.has(String(crossing))
		for gap: Dictionary in gaps(id):
			for other: Variant in (gap.get("junction_ids", []) as Array) + (gap.get("track_ids", []) as Array):
				named = named or named_ids.has(String(other))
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


## The stretches of `found` (spans in station order) that join, as pairs `from, to` in 64 bits: a gap between two spans ends one and starts
## the next, so no chunk is built across it.
static func runs(found: Array) -> PackedFloat64Array:
	var out := PackedFloat64Array()
	for span: Dictionary in found:
		var from := float(span.get("station_from", 0.0))
		var to := float(span.get("station_to", from))
		if not out.is_empty() and from <= out[out.size() - 1] + STATION_EPS_M:
			out[out.size() - 1] = maxf(out[out.size() - 1], to)
		else:
			out.append(from)
			out.append(to)
	return out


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


## The height of a gap's panel over the street's profile at `station`, `offset` metres right of the axis (left is negative).
static func panel_rise(gap: Dictionary, station: float, offset: float) -> float:
	var from := float(gap.get("station_from", 0.0))
	var to := float(gap.get("station_to", from))
	var rise: Array = gap.get("rise_m", [0.0, 0.0, 0.0, 0.0])
	var left := float(gap.get("left_m", 0.0))
	var width := left + float(gap.get("right_m", 0.0))
	var t := clampf((station - from) / (to - from), 0.0, 1.0) if to - from > STATION_EPS_M else 0.0
	var u := clampf((offset + left) / width, 0.0, 1.0) if width > STATION_EPS_M else 0.0
	return lerpf(lerpf(float(rise[0]), float(rise[2]), t), lerpf(float(rise[1]), float(rise[3]), t), u) - PANEL_BELOW_HEAD_M


## The height of the strip over the street's profile at `station`, `offset` metres right of the axis: [constant LIFT_M], and on the ramp to
## the nearest of `cuts` a linear run to its panel's edge.
static func lift_at(cuts: Array, station: float, offset: float) -> float:
	var nearest := RAMP_M
	var lift := LIFT_M
	for gap: Dictionary in cuts:
		var from := float(gap.get("station_from", 0.0))
		var to := float(gap.get("station_to", from))
		var beside := maxf(maxf(from - station, station - to), 0.0)
		if to - from > STATION_EPS_M and beside < nearest:
			nearest = beside
			lift = lerpf(panel_rise(gap, station, offset), LIFT_M, beside / RAMP_M)
	return lift


## One chunk of a strip from `from` to `to`: two vertices per station, the left and the right edge, lifted by [method lift_at]
## along the frame's up axis, relative to the anchor (the row at `from`, stored in the `anchor` meta). Null with fewer than two stations.
static func build_chunk(table: AlignmentTable, found: Array, from: float, to: float, cuts: Array = []) -> MeshInstance3D:
	var edges := found.duplicate()
	for gap: Dictionary in cuts:  # a ramp starts at a station of its own
		edges.append({"station_from": float(gap.get("station_from", 0.0)) - RAMP_M})
		edges.append({"station_from": float(gap.get("station_to", 0.0)) + RAMP_M})
	var stations := chunk_stations(table, edges, from, to)
	if stations.size() < 2:
		return null
	var anchor := table.position64_at(from)
	var vertices := PackedVector3Array()
	var normals := PackedVector3Array()
	var uvs := PackedVector2Array()  # the offset and the station in metres (T-278), as the track's and the corridor's
	var indices := PackedInt32Array()
	for i in stations.size():
		var s := stations[i]
		var sample := table.sample(s)
		var basis := Basis(sample.rotation)
		var width := width_at(found, s)
		var here := Origin.vector_of(Origin.diff64(table.position64_at(s), anchor))
		vertices.append(here - basis.x * width.x + basis.y * lift_at(cuts, s, -width.x))
		vertices.append(here + basis.x * width.y + basis.y * lift_at(cuts, s, width.y))
		uvs.append(Vector2(-width.x, s))
		uvs.append(Vector2(width.y, s))
		normals.append(basis.y)
		normals.append(basis.y)
		if i > 0:
			var a := 2 * (i - 1)
			indices.append_array(PackedInt32Array([a, a + 2, a + 1, a + 1, a + 2, a + 3]))
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	mesh.surface_set_material(0, TrackMaterials.road_material())
	var chunk := MeshInstance3D.new()
	chunk.mesh = mesh
	chunk.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	chunk.set_meta(KIND_META, KIND)
	chunk.set_meta(&"anchor", anchor)
	chunk.set_meta(&"station_range", PackedFloat64Array([from, to]))
	return chunk


## The paved panel over one gap (`{station_from, station_to, left_m, right_m, rise_m}`): two vertices per station, the table's rows inside
## the gap and its ends, the gap's reach either side of the row, lifted along the frame's up axis by the rise of the rail head there less
## [constant PANEL_BELOW_HEAD_M]. The rise at the gap's corners is the backend's, (from, left), (from, right), (to, left), (to, right), taken
## linearly between its ends. Relative to the anchor, the row at the gap's start; null for a gap shorter than [constant STATION_EPS_M].
static func build_panel(table: AlignmentTable, gap: Dictionary) -> MeshInstance3D:
	var from := float(gap.get("station_from", 0.0))
	var to := float(gap.get("station_to", from))
	if to - from <= STATION_EPS_M:
		return null
	var left := float(gap.get("left_m", 0.0))
	var right := float(gap.get("right_m", 0.0))
	var stations := chunk_stations(table, [], from, to)
	var anchor := table.position64_at(from)
	var vertices := PackedVector3Array()
	var normals := PackedVector3Array()
	var uvs := PackedVector2Array()
	var indices := PackedInt32Array()
	for i in stations.size():
		var s := stations[i]
		var sample := table.sample(s)
		var basis := Basis(sample.rotation)
		var here := Origin.vector_of(Origin.diff64(table.position64_at(s), anchor))
		vertices.append(here - basis.x * left + basis.y * panel_rise(gap, s, -left))
		vertices.append(here + basis.x * right + basis.y * panel_rise(gap, s, right))
		uvs.append(Vector2(-left, s))
		uvs.append(Vector2(right, s))
		normals.append(basis.y)
		normals.append(basis.y)
		if i > 0:
			var a := 2 * (i - 1)
			indices.append_array(PackedInt32Array([a, a + 2, a + 1, a + 1, a + 2, a + 3]))
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	mesh.surface_set_material(0, TrackMaterials.road_material())
	var panel := MeshInstance3D.new()
	panel.mesh = mesh
	panel.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	panel.set_meta(KIND_META, PANEL_KIND)
	panel.set_meta(&"anchor", anchor)
	panel.set_meta(&"station_range", PackedFloat64Array([from, to]))
	return panel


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

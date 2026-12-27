class_name JunctionLayer
extends Node3D
## The placed junctions in the 3D view (T-188, contract item 4). Each sound junction draws `junction.mesh`, one surface per material the
## reply names (the rail roles and the bearers), at its tile origin. Its legs are designs, and draw as tracks through the existing design
## path: a [TrackCorridor] each, built from the leg's frame table and track mesh. A flagged junction has no mesh (the backend refuses it):
## it is drawn as the outline of its stored extent, with a warning marker at its node. The selected junction's outline is drawn too.
##
## It computes no geometry. The mesh is the backend's, unchanged and tile-local; an outline is the frame table's positions over the
## extent's stations, offset along the frame's lateral axis by a fixed half-width, as the plan overlay draws the formation's outline;
## a junction's anchor (its node: the toe of a turnout, the crossing of a diamond) is the frame table's position at its station.
##
## [method refresh] reads `junction.list` again and rebuilds only what changed: a junction whose record changed, or whose tracks the
## change names (an edit of its main track moves its rails), gets its mesh again. A change of another design's sections gives every
## junction its mesh again too, since such a section may carry the junction's track as its second one (T-290).
##
## The bearers hold the rails with the fastening of the main track's section (T-290): the reply lists the seats, and the layer draws the
## fastening's mesh at each, in at most two [MultiMeshInstance3D]s a junction, near the camera only.

## The junctions were read again: `count` of them.
signal refreshed(count: int)

const LAYER_ID := "junctions"
const OUTLINE_HALF_WIDTH_M := 2.0
const OUTLINE_STEP_M := 2.0
const WARNING_COLOUR := Color(1.0, 0.62, 0.12, 0.95)
const SELECTED_COLOUR := Color(0.1, 0.75, 0.95, 0.95)
const MARKER_TEXT := "⚠"
const MARKER_LIFT_M := 4.0
const PICK_RADIUS_PX := 28.0
const BEARER := "bearer"
## A check rail carries no wheel on its top, so it has no bright band.
const CHECK := "check"
## The top of a junction's rail head, in metres; its edges are square, so the band leaves a narrow dark line at one side.
const HEAD_TOP_M := 0.07
const HEAD_BAND_M := 0.062
## The fastenings are drawn within this distance of the junction's bounds, as the track's are ([constant FasteningField.NEAR_M]).
const FASTENINGS_NEAR_M := 60.0
const SEAT_FLOATS := 10
## The junction meshes fetched at once (T-205 E), the same limit as the corridor's chunks (T-180).
const MESH_IN_FLIGHT := 4

var _request := Callable()
var _revision := -1
var _junctions := {}  # id -> JunctionDTO as a dictionary
var _order: Array[String] = []
var _meshes := {}  # id -> Node3D (the mesh's chunks)
var _mesh_keys := {}  # id -> the record its mesh was built from
var _markers := {}  # id -> Label3D
var _corridors := {}  # leg design id -> TrackCorridor
var _outline := MeshInstance3D.new()
var _outline_mesh := ImmediateMesh.new()
var _outline_material := StandardMaterial3D.new()
var _materials := {}  # role, and a bearer's sleeper type -> Material
var _selected := ""
var _refreshing := false
var _again := {}
var _fetch_count := 0
var _mesh_in_flight := MESH_IN_FLIGHT
var _tables_override := {}  # test seam: design id -> AlignmentTable, read instead of the Session's cache


func _init() -> void:
	# The outline is the frame tables' positions, base-relative and static to within ADR 0026 §3's error, so the node is placed at the
	# origin and draws at them less the render origin (T-233, Part B).
	Origin.place(_outline, PackedFloat64Array([0.0, 0.0, 0.0]))
	name = "JunctionLayer"
	_outline.name = "Outlines"
	_outline.mesh = _outline_mesh
	_outline_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_outline_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_outline_material.vertex_color_use_as_albedo = true
	_outline_material.no_depth_test = true
	_outline_material.render_priority = 10
	_outline.material_override = _outline_material
	_outline.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_outline)


func _ready() -> void:
	EventBus.layers_changed.connect(_on_layers_changed)
	_on_layers_changed()


func setup(request: Callable) -> void:
	_request = request


func set_request(request: Callable) -> void:
	_request = request


## Test seam: how many junction meshes are fetched at once; 1 fetches them one after another.
func set_mesh_in_flight(limit: int) -> void:
	_mesh_in_flight = maxi(1, limit)


## Test seam: the frame tables to read instead of the Session's (design id -> [AlignmentTable]); empty restores the Session's.
func set_tables_override(tables: Dictionary) -> void:
	_tables_override = tables


## The frame table of a design: the Session's cached one, or null before it is fetched.
func table_of(design_id: String) -> AlignmentTable:
	if not _tables_override.is_empty():
		return _tables_override.get(design_id)
	return Session.alignment_table(design_id)


func revision() -> int:
	return _revision


## The junctions, in the order `junction.list` gave them: each a `JunctionDTO` as a dictionary.
func junctions() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for id in _order:
		out.append(_junctions[id])
	return out


func junction(id: String) -> Dictionary:
	return _junctions.get(id, {})


func is_flagged(id: String) -> bool:
	return String(junction(id).get("status", "")) == "flagged"


## The node of `id`'s drawn mesh, or null (a flagged junction has none).
func mesh_node(id: String) -> Node3D:
	return _meshes.get(id)


## The warning marker of a flagged junction, or null.
func marker(id: String) -> Label3D:
	return _markers.get(id)


## The corridor a leg design draws through, or null.
func leg_corridor(design_id: String) -> TrackCorridor:
	return _corridors.get(design_id)


func leg_corridors() -> Dictionary:
	return _corridors


## How many `junction.mesh` replies were built: a test reads it to see that an unchanged junction is not fetched again.
func mesh_fetches() -> int:
	return _fetch_count


## The surfaces of `id`'s mesh, by material role.
func mesh_roles(id: String) -> PackedStringArray:
	var out := PackedStringArray()
	var node: Node3D = _meshes.get(id)
	if node == null:
		return out
	for child in node.get_children():
		if child is MeshInstance3D:
			var instance := child as MeshInstance3D
			for surface in instance.mesh.get_surface_count():
				out.append(String(instance.mesh.surface_get_material(surface).resource_name).trim_prefix("Junction_"))
	return out


## The base-relative point of a junction's node in float64: its main track's frame-table position at its station. Null before the table is in.
func anchor_of(id: String) -> Variant:
	var record := junction(id)
	var placement: Dictionary = record.get("placement", {})
	var table := table_of(String(placement.get("main", "")))
	if table == null or table.row_count() == 0:
		return null
	return table.position64_at(float(placement.get("station", 0.0)))


## The unit direction of `id`'s main track at its node, in the junction's direction, in world axes. Zero before the table is in.
func heading_of(id: String) -> Vector3:
	var record := junction(id)
	var placement: Dictionary = record.get("placement", {})
	var table := table_of(String(placement.get("main", "")))
	if table == null or table.row_count() < 2:
		return Vector3.ZERO
	var station := float(placement.get("station", 0.0))
	var ahead := table.position_at(minf(station + 1.0, table.station_end()))
	var behind := table.position_at(maxf(station - 1.0, table.station_start()))
	return (ahead - behind).normalized() * float(int(placement.get("direction", 1)))


## The junction under the view pixel `at`: the nearest whose node projects within `radius_px`, or "".
func junction_at(cam: Camera3D, at: Vector2, radius_px: float = PICK_RADIUS_PX) -> String:
	var best := ""
	var best_d := radius_px
	for id in _order:
		var anchor: Variant = anchor_of(id)
		if anchor == null:
			continue
		var here: Variant = PlanAnnotations.project(cam, Origin.local_of(anchor))
		if here == null:
			continue
		var d := (here as Vector2).distance_to(at)
		if d <= best_d:
			best_d = d
			best = id
	return best


## Marks `id` as the selected junction: its outline is drawn.
func set_selected(id: String) -> void:
	if id == _selected:
		return
	_selected = id
	_draw_outlines()


func selected() -> String:
	return _selected


## Coroutine. Reads `junction.list` and brings the drawing to it. `change` is the `document.changed` event that asked for it, if any:
## the tracks it names get their junctions' meshes again.
func refresh(change: Dictionary = {}) -> void:
	if _refreshing:
		_again = change if _again.is_empty() else _merge(_again, change)
		if _again.is_empty():
			_again = {"full": true}
		return
	_refreshing = true
	await _refresh_once(change)
	while not _again.is_empty():
		var next := _again
		_again = {}
		await _refresh_once(next)
	_refreshing = false


## True when no refresh runs (T-235, [ViewSettle]): a refresh fetches the meshes and builds the legs' tracks before it ends.
func settled() -> bool:
	return not _refreshing


func settle_name() -> String:
	return "junctions"


func clear() -> void:
	for id in _meshes.keys():
		_free_node(_meshes[id])
	for id in _markers.keys():
		_free_node(_markers[id])
	for id in _corridors.keys():
		_free_node(_corridors[id])
	_meshes.clear()
	_mesh_keys.clear()
	_markers.clear()
	_corridors.clear()
	_junctions.clear()
	_order.clear()
	_revision = -1
	_selected = ""
	_outline_mesh.clear_surfaces()


func _refresh_once(change: Dictionary) -> void:
	if not _request.is_valid():
		return
	var envelope: IpcEnvelope = await _request.call("junction.list", {})
	if envelope == null or envelope.type != "res":
		return
	_revision = int(envelope.result.get("revision", _revision))
	var named := {}
	for key in ["added", "changed", "removed"]:
		for entity: Variant in change.get(key, []):
			named[String(entity)] = true
	var full := bool(change.get("full", false))
	var sections := TrackCorridor.names_an_alignment(change)
	var seen := {}
	_junctions.clear()
	_order.clear()
	for record: Dictionary in envelope.result.get("junctions", []):
		var id := String(record.get("id", ""))
		_junctions[id] = record
		_order.append(id)
		seen[id] = true
	# Every track a junction is on, and every leg, needs its frame table for the anchor and the outline.
	for id in _order:
		for track in _tracks_of(_junctions[id]):
			if table_of(track) == null and _tables_override.is_empty():
				await Session.fetch_alignment_table(track)
	for id in _meshes.keys():
		if not seen.has(id):
			_free_node(_meshes[id])
			_meshes.erase(id)
			_mesh_keys.erase(id)
	for id in _markers.keys():
		if not seen.has(id) or not is_flagged(id):
			_free_node(_markers[id])
			_markers.erase(id)
	var pending: Array = []  # [id, key] of each mesh to fetch
	for id in _order:
		var record: Dictionary = _junctions.get(id, {})
		if record.is_empty():
			continue
		if is_flagged(id):
			if _meshes.has(id):
				_free_node(_meshes[id])
				_meshes.erase(id)
				_mesh_keys.erase(id)
			_place_marker(id)
			continue
		var key := JSON.stringify(record)
		var touched := full or sections or named.has(id)
		for track in _tracks_of(record):
			touched = touched or named.has(track)
		if _meshes.has(id) and _mesh_keys.get(id, "") == key and not touched:
			continue
		pending.append([id, key])
	await _fetch_meshes(pending)
	await _sync_legs(named, full)
	_draw_outlines()
	if is_inside_tree():
		await get_tree().process_frame  # the nodes this refresh freed are gone when it returns
	refreshed.emit(_order.size())


## Coroutine. Fetches the meshes of `pending` ([id, key] pairs), at most [constant MESH_IN_FLIGHT] at once (T-205 E). Each reply is built
## within the frame budget the track builds share (T-196), so a frame never takes more than its share.
func _fetch_meshes(pending: Array) -> void:
	var state := {"running": 0}
	for pair: Array in pending:
		while int(state["running"]) >= _mesh_in_flight and is_inside_tree():
			await get_tree().process_frame
		state["running"] = int(state["running"]) + 1
		_fetch_mesh_into(String(pair[0]), String(pair[1]), state)
	while int(state["running"]) > 0 and is_inside_tree():
		await get_tree().process_frame


func _fetch_mesh_into(id: String, key: String, state: Dictionary) -> void:
	var envelope: IpcEnvelope = await _request.call("junction.mesh", {"id": id})
	while is_inside_tree() and not TrackCorridor.frame_budget_left():
		await get_tree().process_frame
	if not is_inside_tree():
		state["running"] = int(state["running"]) - 1
		return
	var started := Time.get_ticks_usec()
	_adopt_mesh(id, key, envelope)
	TrackCorridor.charge_frame_budget(Time.get_ticks_usec() - started)
	state["running"] = int(state["running"]) - 1


func _adopt_mesh(id: String, key: String, envelope: IpcEnvelope) -> void:
	if not _junctions.has(id):
		return
	if _meshes.has(id):
		_free_node(_meshes[id])
		_meshes.erase(id)
		_mesh_keys.erase(id)
	if envelope == null or envelope.type != "res":
		return
	_fetch_count += 1
	var node := build_mesh(envelope, Callable(self, "material_for").bind(String(envelope.result.get("sleeper_type", TrackRange.TIMBER))))
	node.name = "Junction_%s" % id.left(8)
	add_child(node)
	_meshes[id] = node
	_mesh_keys[id] = key


## The node of a `junction.mesh` reply: one [MeshInstance3D] per chunk at its tile origin, with one surface per material the triangles
## use. The arrays go in unchanged; a surface holds the triangles whose `material_<i>` value is its material's index.
static func build_mesh(envelope: IpcEnvelope, material_of: Callable) -> Node3D:
	var root := Node3D.new()
	var materials: Array = envelope.result.get("materials", [])
	for info: Dictionary in envelope.result.get("chunks", []):
		var index := int(info.get("chunk_index", 0))
		var vertices: PackedVector3Array = envelope.blobs.get("vertices_%d" % index, PackedVector3Array())
		var normals: PackedVector3Array = envelope.blobs.get("normals_%d" % index, PackedVector3Array())
		var flat_uvs: PackedFloat32Array = envelope.blobs.get("uvs_%d" % index, PackedFloat32Array())
		var indices: PackedInt32Array = envelope.blobs.get("indices_%d" % index, PackedInt32Array())
		var per_triangle: PackedByteArray = envelope.blobs.get("material_%d" % index, PackedByteArray())
		var uvs := PackedVector2Array()
		uvs.resize(flat_uvs.size() / 2)
		for i in uvs.size():
			uvs[i] = Vector2(flat_uvs[2 * i], flat_uvs[2 * i + 1])
		var by_material := {}
		for triangle in indices.size() / 3:
			var material := per_triangle.decode_u16(2 * triangle) if 2 * triangle + 1 < per_triangle.size() else 0
			if not by_material.has(material):
				by_material[material] = PackedInt32Array()
			var held: PackedInt32Array = by_material[material]
			held.append(indices[3 * triangle])
			held.append(indices[3 * triangle + 1])
			held.append(indices[3 * triangle + 2])
			by_material[material] = held
		var mesh := ArrayMesh.new()
		var keys: Array = by_material.keys()
		keys.sort()
		for material: int in keys:
			var arrays: Array = []
			arrays.resize(Mesh.ARRAY_MAX)
			arrays[Mesh.ARRAY_VERTEX] = vertices
			if normals.size() == vertices.size():
				arrays[Mesh.ARRAY_NORMAL] = normals
			if uvs.size() == vertices.size():
				arrays[Mesh.ARRAY_TEX_UV] = uvs
			arrays[Mesh.ARRAY_INDEX] = by_material[material]
			mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
			var role := String(materials[material]) if material < materials.size() else ""
			mesh.surface_set_material(mesh.get_surface_count() - 1, material_of.call(role))
		var instance := MeshInstance3D.new()
		instance.name = "Chunk%d" % index
		instance.mesh = mesh
		Origin.place(instance, Origin.anchor_of(info.get("tile_origin", [0.0, 0.0, 0.0])))
		root.add_child(instance)
		var seats: PackedFloat32Array = envelope.blobs.get("seats_%d" % index, PackedFloat32Array())
		var track: Variant = envelope.result.get("track")
		if track is Dictionary and not seats.is_empty():
			for node in fastening_nodes(seats, TrackRange.from_wire(track), mesh.get_aabb()):
				node.name = "Fastenings%d_%d" % [index, root.get_child_count()]
				Origin.place(node, Origin.anchor_of(info.get("tile_origin", [0.0, 0.0, 0.0])))
				root.add_child(node)
	return root


## The fastenings at `seats` (rows of [constant SEAT_FLOATS]: the seat, the direction across the rail, up, and 1 for both sides of the
## rail or 0 for one), as one node for those of both sides and one for those of one side. `bounds` is the junction's mesh.
static func fastening_nodes(seats: PackedFloat32Array, track: TrackRange, bounds: AABB) -> Array[MultiMeshInstance3D]:
	var out: Array[MultiMeshInstance3D] = []
	if not track.has_fastenings():
		return out
	for both: bool in [true, false]:
		var held: Array[Transform3D] = []
		for row in seats.size() / SEAT_FLOATS:
			var at := row * SEAT_FLOATS
			if (seats[at + 9] > 0.5) != both:
				continue
			var across := Vector3(seats[at + 3], seats[at + 4], seats[at + 5])
			var up := Vector3(seats[at + 6], seats[at + 7], seats[at + 8])
			held.append(Transform3D(Basis(across, up, across.cross(up)), Vector3(seats[at], seats[at + 1], seats[at + 2])))
		if held.is_empty():
			continue
		var node := MultiMeshInstance3D.new()
		node.multimesh = MultiMesh.new()
		node.multimesh.transform_format = MultiMesh.TRANSFORM_3D
		node.multimesh.mesh = FasteningMeshes.single(track, both)
		node.multimesh.instance_count = held.size()
		for i in held.size():
			node.multimesh.set_instance_transform(i, held[i])
		node.material_override = TrackMaterials.fastening_material()
		node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		node.custom_aabb = bounds
		node.visibility_range_end = FASTENINGS_NEAR_M + bounds.size.length() / 2.0
		out.append(node)
	return out


## The material of a role of the junction's mesh: the bearers take the look of the main track's sleepers (T-279), a rail a wheel runs on
## the running rail's with its bright band (T-290), a check rail the plain rail's. Each is its own instance, so a role can be told apart.
func material_for(role: String, sleeper_type: String = TrackRange.TIMBER) -> Material:
	var key := "%s|%s" % [role, sleeper_type] if role == BEARER else role
	if _materials.has(key):
		return _materials[key]
	var material: Material
	if role == BEARER or role == CHECK:
		material = (TrackMaterials.for_sleeper(sleeper_type) if role == BEARER else TrackMaterials.rail_material()).duplicate()
		material.resource_name = "Junction_%s" % role
	else:
		material = TrackMaterials.running_rail("Junction_%s" % role, role, HEAD_BAND_M, HEAD_TOP_M / 2.0)
	_materials[key] = material
	return material


func _place_marker(id: String) -> void:
	var anchor: Variant = anchor_of(id)
	if anchor == null:
		return
	var label: Label3D = _markers.get(id)
	if label == null:
		label = Label3D.new()
		label.name = "Warning_%s" % id.left(8)
		label.text = MARKER_TEXT
		label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		label.no_depth_test = true
		label.fixed_size = true
		label.pixel_size = 0.0025
		label.font_size = 48
		label.outline_size = 10
		label.modulate = WARNING_COLOUR
		label.render_priority = 12
		add_child(label)
		_markers[id] = label
	Origin.place(label, Origin.offset64(anchor, Vector3.UP * MARKER_LIFT_M))
	label.set_meta(&"reason", JunctionMessages.text_of(junction(id).get("reason", {}) if junction(id).get("reason") is Dictionary else {}))


## The legs drawn as tracks: a corridor per leg of every junction, built again when the change names its design.
func _sync_legs(named: Dictionary, full: bool) -> void:
	var wanted := {}
	for id in _order:
		for design: Variant in (junction(id).get("legs", {}) as Dictionary).values():
			wanted[String(design)] = true
	for design: String in _corridors.keys():
		if not wanted.has(design):
			_free_node(_corridors[design])
			_corridors.erase(design)
	for design: String in wanted:
		if _corridors.has(design) and not full and not named.has(design):
			continue
		var table := await Session.fetch_alignment_table(design)
		if table == null:
			continue
		var corridor: TrackCorridor = _corridors.get(design)
		if corridor == null:
			corridor = TrackCorridor.new()
			corridor.name = "Leg_%s" % design.left(8)
			add_child(corridor)
			_corridors[design] = corridor
		await corridor.build(design, table)


func _draw_outlines() -> void:
	_outline_mesh.clear_surfaces()
	var lines: Array = []
	for id in _order:
		var colour := Color.TRANSPARENT
		if is_flagged(id):
			colour = WARNING_COLOUR
		elif id == _selected:
			colour = SELECTED_COLOUR
		else:
			continue
		for extent: Dictionary in junction(id).get("extent", []):
			var outline := extent_outline(table_of(String(extent.get("track", ""))), float(extent.get("station_start", 0.0)),
				float(extent.get("station_end", 0.0)), OUTLINE_HALF_WIDTH_M)
			if outline.size() >= 2:
				lines.append([outline, colour])
	if lines.is_empty():
		return
	_outline_mesh.surface_begin(Mesh.PRIMITIVE_LINES)
	for entry: Array in lines:
		var points: PackedVector3Array = entry[0]
		var colour: Color = entry[1]
		for k in points.size():
			_outline_mesh.surface_set_color(colour)
			_outline_mesh.surface_add_vertex(points[k])
			_outline_mesh.surface_set_color(colour)
			_outline_mesh.surface_add_vertex(points[(k + 1) % points.size()])
	_outline_mesh.surface_end()


## The closed outline of a track's stretch from `from_station` to `to_station`: the frame table's positions offset by `half_width_m`
## along each frame's lateral axis, out along the left edge and back along the right. Empty without a table.
static func extent_outline(table: AlignmentTable, from_station: float, to_station: float, half_width_m: float) -> PackedVector3Array:
	var out := PackedVector3Array()
	if table == null or table.row_count() < 2:
		return out
	var lo := maxf(minf(from_station, to_station), table.station_start())
	var hi := minf(maxf(from_station, to_station), table.station_end())
	if hi < lo:
		return out
	var count := maxi(2, ceili((hi - lo) / OUTLINE_STEP_M) + 1)
	var left := PackedVector3Array()
	var right := PackedVector3Array()
	for i in count:
		var sample := table.sample(lerpf(lo, hi, float(i) / float(count - 1)))
		var lateral := Basis(sample.rotation).x * half_width_m
		left.append(sample.position - lateral)
		right.append(sample.position + lateral)
	out.append_array(left)
	right.reverse()
	out.append_array(right)
	return out


static func _tracks_of(record: Dictionary) -> PackedStringArray:
	var out := PackedStringArray()
	var placement: Dictionary = record.get("placement", {})
	for key in ["main", "second"]:
		var track: Variant = placement.get(key)
		if track != null and not String(track).is_empty() and not out.has(String(track)):
			out.append(String(track))
	for extent: Dictionary in record.get("extent", []):
		var track := String(extent.get("track", ""))
		if not track.is_empty() and not out.has(track):
			out.append(track)
	return out


static func _merge(a: Dictionary, b: Dictionary) -> Dictionary:
	var out := {"full": bool(a.get("full", false)) or bool(b.get("full", false))}
	for key in ["added", "changed", "removed"]:
		var merged: Array = []
		merged.append_array(a.get(key, []))
		merged.append_array(b.get(key, []))
		out[key] = merged
	return out


func _free_node(node: Variant) -> void:
	if node is Node and is_instance_valid(node):
		if (node as Node).get_parent() == self:
			remove_child(node)
		(node as Node).queue_free()


func _on_layers_changed() -> void:
	visible = Session.layers().is_visible(LAYER_ID)

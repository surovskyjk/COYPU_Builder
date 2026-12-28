class_name DrainageDrawTool
extends Node3D
## The Draw… tool of the drainage (T-330, contract 8): the user clicks the points of a pipe, a drain, a ditch, a channel or a culvert in
## the direction of flow, and the backend adds the nodes and the links (`drainage.add_path`). A point is a node of the network, a ditch's
## end, a station and an offset beside a track (`object.preview` snaps it), or a plan point on open ground. The corners of a ditch over
## open ground are points of one link; every other point is a node.
##
## The draft is previewed with `drainage.preview` at each move of the pointer, so the ghost, its lengths and its falls are the backend's.
## [method draft] makes the request of the points.

## The path was made: the ids of its nodes and of its links.
signal created(node_ids: Array, link_ids: Array)
## The backend refused the points, or there are too few; the points stay.
signal refused(sentence: String)
## The tool ended: a path was made, or Esc.
signal ended()
## A point was placed or removed, or the pointer moved to another place.
signal changed()
## The ghost of the draft: the reply of `drainage.preview`, or an empty one.
signal previewed(envelope: IpcEnvelope)

const RENDER_PRIORITY := 7
const POINT_COLOUR := Color(0.75, 0.93, 1.0)
const LINE_COLOUR := Color(0.35, 0.75, 1.0)
const POINT_RADIUS_M := 0.3
const STATION_STEP_M := 1.0
const OFFSET_STEP_M := 0.1
## The built-in item `object.preview` snaps with: it stands on a track or on the ground.
const SNAP_ITEM := "feeding_cabinet"
const BENT_KINDS: Array[String] = ["ditch", "channel"]
const AS_THE_OTHERS := "same"
## How long [method finish] waits for the levels of the points clicked last.
const LEVELS_WAIT_MS := 3000

var link_kind := "pipe"
var link_part := ""
var node_kind := "manhole"
var node_part := ""
## The kind of the last point when it is new: an outfall, a soakaway, or [constant AS_THE_OTHERS].
var last_kind := "outfall"
var last_part := ""
## How far the invert of the next new node lies below the track's level, or below the ground away from a track. A point keeps the depth
## and the kind of node that were chosen when it was clicked.
var depth_m := 1.5
var structure_id := ""

var _request := Callable()
var _snap_loop: PlacementPreviewLoop
var _ghost_loop: PlacementPreviewLoop
var _active := false
var _sending := false
var _snapped := false  # the pointer is at a node or at a ditch's end, so a late reply of the track's snap is not its place
var _stops: Array[Dictionary] = []
var _pointer := {}
var _hit := PackedFloat64Array()
var _levels := {}  # the key of a stop on open ground -> the invert the backend answered for it
var _error := ""
var _rows := {"nodes": [], "links": []}
var _line := MeshInstance3D.new()
var _line_mesh := ImmediateMesh.new()
var _point_mesh := SphereMesh.new()
var _point_material: StandardMaterial3D
var _markers: Array[MeshInstance3D] = []


func _init() -> void:
	name = "DrainageDrawTool"
	visible = false
	_line.mesh = _line_mesh
	_line.material_override = _overlay(LINE_COLOUR)
	_line.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_line)
	_point_material = _overlay(POINT_COLOUR)
	_point_mesh.radius = POINT_RADIUS_M
	_point_mesh.height = 2.0 * POINT_RADIUS_M
	_point_mesh.radial_segments = 10
	_point_mesh.rings = 5


static func _overlay(colour: Color) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.no_depth_test = true
	material.render_priority = RENDER_PRIORITY
	material.albedo_color = colour
	return material


func setup(request: Callable) -> void:
	_request = request
	_snap_loop = PlacementPreviewLoop.new(request, "object.preview", _on_snapped)
	_ghost_loop = PlacementPreviewLoop.new(request, "drainage.preview", _on_previewed)


func set_request(request: Callable) -> void:
	_request = request
	_snap_loop.set_request(request)
	_ghost_loop.set_request(request)


func is_active() -> bool:
	return _active


func begin() -> void:
	_active = true
	visible = true
	_reset()
	_snap_loop.begin()
	_ghost_loop.begin()
	changed.emit()


## Ends the tool without a path.
func cancel() -> void:
	if _active:
		_end()


func _end() -> void:
	_active = false
	visible = false
	_snap_loop.stop()
	_ghost_loop.stop()
	_reset()
	previewed.emit(null)
	ended.emit()


func _reset() -> void:
	_stops.clear()
	_pointer = {}
	_levels.clear()
	_error = ""
	_rows = {"nodes": [], "links": []}
	_rebuild()


## The points placed: `{id, track, s, y, e, n, h, ditch}`; `id` names a node of the network, `track` is "" on open ground, and `ditch`
## says that the point is a ditch's end, whose level the node takes; `depth`, `node_kind` and `node_part` are those of the click.
func stops() -> Array[Dictionary]:
	return _stops


func pointer() -> Dictionary:
	return _pointer


## The rows the last preview answered: `{nodes, links}`.
func rows() -> Dictionary:
	return _rows


## Why the last draft has no ghost, or "".
func error_text() -> String:
	return _error


## The pointer's hit (E, N, H) in 64 bits, or `at` when it is at a node or at a ditch's end.
func set_pointer(e: float, n: float, h: float, at := {}) -> void:
	if not _active:
		return
	_snapped = not at.is_empty()
	if _snapped:
		_pointer = at
		_moved()
		return
	_hit = PackedFloat64Array([e, n, h])
	_snap_loop.set_params({
		"ref": SNAP_ITEM,
		"pointer": {"e": e, "n": n, "h": h},
		"snap": {"track": true, "station_step": STATION_STEP_M, "offset_step": OFFSET_STEP_M, "attach": false, "height_ref": null},
		"heading": 0.0,
	})
	_snap_loop.pump()


func _on_snapped(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type != "res" or _snapped:
		return
	var reply := envelope.result
	var track: Variant = reply.get("track_id")
	var on_track: bool = track is String and reply.get("s") != null and String(reply.get("snap_kind", "")) == "track"
	_pointer = stop_at(_hit[0], _hit[1], _hit[2], String(track) if on_track else "", float(reply["s"]) if on_track else 0.0,
		float(reply.get("y", 0.0)) if on_track else 0.0)
	_moved()


static func stop_at(e: float, n: float, h: float, track := "", s := 0.0, y := 0.0, id := "", ditch := false) -> Dictionary:
	return {"id": id, "track": track, "s": s, "y": y, "e": e, "n": n, "h": h, "ditch": ditch}


func _moved() -> void:
	_draw_line()
	update_ghost()
	changed.emit()


## Places the pointer's point. False before the first snap, or at the point before.
func click() -> bool:
	return not _pointer.is_empty() and add_stop(_pointer)


func add_stop(stop: Dictionary) -> bool:
	if not _active or _sending or (not _stops.is_empty() and _same(_stops[-1], stop)):
		return false
	_stops.append(_chosen(stop))
	_rebuild()
	update_ghost()
	changed.emit()
	return true


## `stop` with the depth and the node that are chosen now.
func _chosen(stop: Dictionary) -> Dictionary:
	return stop.merged({"depth": depth_m, "node_kind": node_kind, "node_part": node_part})


static func _same(a: Dictionary, b: Dictionary) -> bool:
	return absf(float(a["e"]) - float(b["e"])) < 0.05 and absf(float(a["n"]) - float(b["n"])) < 0.05


func remove_last() -> void:
	if _active and not _sending and not _stops.is_empty():
		_stops.pop_back()
		_rebuild()
		update_ghost()
		changed.emit()


## What the level of a stop on open ground depends on.
static func _key(stop: Dictionary) -> String:
	return "%.3f:%.3f:%.3f" % [stop["e"], stop["n"], stop["depth"]]


## The nodes and the links of a path through `through`, as `drainage.preview` takes them: the invert of a point on open ground is given
## over the ground there, and the backend answers its height.
func draft(through: Array[Dictionary]) -> Dictionary:
	var nodes: Array = []
	var links: Array = []
	var from := ""
	var points: Array = []
	for index in through.size():
		var stop := through[index]
		var last := index == through.size() - 1
		var id := String(stop["id"])
		if id.is_empty() and link_kind in BENT_KINDS and String(stop["track"]).is_empty() and index > 0 and not last:
			points.append([stop["e"], stop["n"]])
			continue
		if id.is_empty():
			id = "new-%d/%s" % [index, _key(stop)]
			var node := _node_of(stop, last and last_kind != AS_THE_OTHERS)
			node["id"] = id
			nodes.append(node)
		if index > 0:
			links.append({"id": "path-%d" % links.size(), "kind": link_kind, "from_id": from, "to_id": id, "part": link_part if link_kind != "culvert" else "",
				"points": points, "course": "straight" if not points.is_empty() else "", "structure_id": structure_id if link_kind == "culvert" else ""})
			points = []
		from = id
	return {"nodes": nodes, "links": links}


func _node_of(stop: Dictionary, outlet: bool) -> Dictionary:
	var kind := last_kind if outlet else String(stop["node_kind"])
	var node := {"kind": kind, "part": "" if kind == "joint" else (last_part if outlet else String(stop["node_part"]))}
	var depth := float(stop["depth"])
	node.merge(place_of(stop))
	if bool(stop["ditch"]):
		node["invert"] = {"from": "ditch", "value": 0.0}
	elif not String(stop["track"]).is_empty():
		node["invert"] = {"from": "track", "value": -depth}
	else:
		node["invert"] = {"from": "surface", "value": -depth}
	return node


static func place_of(stop: Dictionary) -> Dictionary:
	if String(stop["track"]).is_empty():
		return {"e": stop["e"], "n": stop["n"]}
	return {"alignment_id": stop["track"], "s": stop["s"], "y": stop["y"]}


## Asks for the ghost of the points placed and the pointer's.
func update_ghost() -> void:
	if not _active:
		return
	var through := _stops.duplicate()
	if not _pointer.is_empty() and (_stops.is_empty() or not _same(_stops[-1], _pointer)):
		through.append(_chosen(_pointer))
	var wanted := draft(through)
	if (wanted["links"] as Array).is_empty() and (wanted["nodes"] as Array).is_empty():
		previewed.emit(null)
		return
	_ghost_loop.set_params(wanted)
	_ghost_loop.pump()


func _on_previewed(_seq: int, envelope: IpcEnvelope) -> void:
	var error: Variant = envelope.error if envelope.type != "res" else envelope.result.get("error")
	_error = ""
	if envelope.type != "res":
		_error = Messages.of_error(envelope.error)
	elif error is Dictionary:
		_error = Messages.ref_text(error as Dictionary)
	_rows = {"nodes": [], "links": []}
	if _error.is_empty():
		_rows = {"nodes": envelope.result.get("nodes", []), "links": envelope.result.get("links", [])}
	for row: Dictionary in _rows["nodes"]:
		_levels[String(row["id"]).get_slice("/", 1)] = (row["node"] as Dictionary)["invert"]
	previewed.emit(envelope if _error.is_empty() else null)
	changed.emit()


## Coroutine. Adds the path. A refusal keeps the points.
func finish() -> IpcEnvelope:
	if not _active or _sending:
		return null
	if _stops.size() < 2:
		refused.emit(tr("Click at least two points, from the upper end to the lower one."))
		return null
	_sending = true
	var path := draft(_stops)
	if not await _take_levels(path):
		_sending = false
		refused.emit(_error if not _error.is_empty() else tr("The ground under a point is not known yet. Try again."))
		return null
	var envelope: IpcEnvelope = await _request.call("drainage.add_path", path)
	_sending = false
	if envelope == null or envelope.type != "res":
		refused.emit(Messages.of_error(envelope.error) if envelope != null else tr("The drainage could not be added."))
		return envelope
	_end()
	created.emit(envelope.result.get("node_ids", []), envelope.result.get("link_ids", []))
	return envelope


## Coroutine. Writes the inverts the backend answered for the points on open ground into `path`, waiting for the last ones. False when
## one has none.
func _take_levels(path: Dictionary) -> bool:
	var deadline := Time.get_ticks_msec() + LEVELS_WAIT_MS
	for node: Dictionary in path["nodes"]:
		if String((node["invert"] as Dictionary)["from"]) != "surface":
			continue
		var key := String(node["id"]).get_slice("/", 1)
		while not _levels.has(key):
			if _ghost_loop.in_flight() == 0 or Time.get_ticks_msec() > deadline:
				return false
			await get_tree().process_frame
		node["invert"] = _levels[key]
	return true


# --- drawing ---------------------------------------------------------------------------------------------------------

static func anchor_of(stop: Dictionary) -> PackedFloat64Array:
	return Origin.to_base64(float(stop["e"]), float(stop["n"]), float(stop["h"]))


func _rebuild() -> void:
	for marker in _markers:
		remove_child(marker)
		marker.free()
	_markers.clear()
	for stop in _stops:
		var marker := MeshInstance3D.new()
		marker.mesh = _point_mesh
		marker.material_override = _point_material
		marker.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(marker)
		Origin.place(marker, anchor_of(stop))
		_markers.append(marker)
	_draw_line()


func _draw_line() -> void:
	_line_mesh.clear_surfaces()
	var shown := _stops.duplicate()
	if not _pointer.is_empty():
		shown.append(_pointer)
	if _stops.is_empty() or shown.size() < 2:
		return
	var origin := anchor_of(shown[0])
	Origin.place(_line, origin)
	_line_mesh.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
	for stop: Dictionary in shown:
		_line_mesh.surface_add_vertex(Origin.vector_of(Origin.diff64(anchor_of(stop), origin)))
	_line_mesh.surface_end()

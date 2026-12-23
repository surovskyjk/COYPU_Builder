class_name CableRouteTool
extends Node3D
## The Draw route tool (T-282, contract 8): the user clicks where a cable route turns, and the backend adds the route
## (`cable.add_route`). `object.preview` snaps each point to the nearest track within its reach, so a point is a station and an offset
## beside a track, or a plan point on open ground. [method pieces_of] makes the route's pieces of the points:
##
## - two points beside one track: a piece along it, at the first point's offset;
## - two points on two sides of one track: a crossing under it at the first point's station, then a piece along the other side;
## - anything else: a straight line over the ground.
##
## The tool draws the clicked points and the line between them, no trench: the route's own line and heights are the backend's, and are
## drawn when it is made.

## The route `route_id` was made.
signal created(route_id: String)
## The backend refused the points, or there are too few; the points stay.
signal refused(sentence: String)
## The tool ended: a route was made, or Esc.
signal ended()
## A point was placed or removed, or the pointer moved to another station.
signal changed()

const RENDER_PRIORITY := 6
const LINE_COLOUR := Color(1.0, 0.82, 0.2)
const POINT_COLOUR := Color(1.0, 0.95, 0.6)
const POINT_RADIUS_M := 0.35
const STATION_STEP_M := 1.0
const OFFSET_STEP_M := 0.1
## The built-in item `object.preview` snaps with: it stands on a track or on the ground.
const SNAP_ITEM := "feeding_cabinet"
## Up to this distance from its track a piece takes its level from the track, which its earthworks follow; farther out, from the ground.
const TRACK_LEVEL_M := 6.0
const LEAST_ALONG_M := 0.5

var route_type := "trench_cable"
var crossing_type := "crossing_pipes"
var route_name := ""

var _request := Callable()
var _loop: PlacementPreviewLoop
var _active := false
var _sending := false
var _stops: Array[Dictionary] = []
var _pointer := {}
var _hit := PackedFloat64Array()
var _line := MeshInstance3D.new()
var _line_mesh := ImmediateMesh.new()
var _point_mesh := SphereMesh.new()
var _point_material: StandardMaterial3D
var _markers: Array[MeshInstance3D] = []


func _init() -> void:
	name = "CableRouteTool"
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
	_loop = PlacementPreviewLoop.new(request, "object.preview", _on_snapped)


func set_request(request: Callable) -> void:
	_request = request
	_loop.set_request(request)


func is_active() -> bool:
	return _active


func begin() -> void:
	_active = true
	visible = true
	_stops.clear()
	_pointer = {}
	_loop.begin()
	_rebuild()
	changed.emit()


## Ends the tool without a route.
func cancel() -> void:
	if not _active:
		return
	_end()


func _end() -> void:
	_active = false
	visible = false
	_loop.stop()
	_stops.clear()
	_pointer = {}
	_rebuild()
	ended.emit()


## The points placed: `{track, s, y, e, n, h}`, with `track` "" on open ground.
func stops() -> Array[Dictionary]:
	return _stops


func pointer() -> Dictionary:
	return _pointer


## The pointer's hit (E, N, H) in 64 bits.
func set_pointer(e: float, n: float, h: float) -> void:
	if not _active:
		return
	_hit = PackedFloat64Array([e, n, h])
	_loop.set_params({
		"ref": SNAP_ITEM,
		"pointer": {"e": e, "n": n, "h": h},
		"snap": {"track": true, "station_step": STATION_STEP_M, "offset_step": OFFSET_STEP_M, "attach": false, "height_ref": null},
		"heading": 0.0,
	})
	_loop.pump()


func _on_snapped(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type != "res":
		return
	_pointer = stop_of(envelope.result, _hit)
	_draw_line()
	changed.emit()


## The point a snap gives: its track, station and offset, and the pointer's place `hit`.
static func stop_of(reply: Dictionary, hit: PackedFloat64Array) -> Dictionary:
	var track: Variant = reply.get("track_id")
	var on_track: bool = track is String and reply.get("s") != null and String(reply.get("snap_kind", "")) == "track"
	return {
		"track": String(track) if on_track else "", "s": float(reply["s"]) if on_track else 0.0,
		"y": float(reply.get("y", 0.0)) if on_track else 0.0, "e": hit[0], "n": hit[1], "h": hit[2],
	}


## Places the pointer's point. False before the first snap.
func click() -> bool:
	if not _active or _sending or _pointer.is_empty():
		return false
	if not _stops.is_empty() and _same(_stops[-1], _pointer):
		return false
	_stops.append(_pointer.duplicate())
	_rebuild()
	changed.emit()
	return true


static func _same(a: Dictionary, b: Dictionary) -> bool:
	return absf(float(a["e"]) - float(b["e"])) < 0.05 and absf(float(a["n"]) - float(b["n"])) < 0.05


func remove_last() -> void:
	if _active and not _sending and not _stops.is_empty():
		_stops.pop_back()
		_rebuild()
		changed.emit()


## The pieces of a route through `stops`, as `cable.add_route` takes them.
static func pieces_of(stops: Array[Dictionary], type: String, crossing: String) -> Array[Dictionary]:
	var pieces: Array[Dictionary] = []
	if stops.is_empty():
		return pieces
	var at := stops[0].duplicate()
	for index in range(1, stops.size()):
		var to: Dictionary = stops[index]
		var track := String(at["track"])
		if track.is_empty() or track != String(to["track"]):
			_join_points(pieces, type, at, to)
			at = to.duplicate()
			continue
		if float(at["y"]) * float(to["y"]) < 0.0:
			pieces.append({
				"kind": "cross", "type": crossing, "alignment_id": track, "s_from": float(at["s"]), "s_to": float(at["s"]),
				"y_from": float(at["y"]), "y_to": float(to["y"]), "level": "track",
			})
			at["y"] = to["y"]
		if absf(float(to["s"]) - float(at["s"])) >= LEAST_ALONG_M:
			pieces.append({
				"kind": "along", "type": type, "alignment_id": track, "s_from": float(at["s"]), "s_to": float(to["s"]),
				"offset": float(at["y"]), "level": "track" if absf(float(at["y"])) <= TRACK_LEVEL_M else "ground",
			})
		var y: float = at["y"]
		at = to.duplicate()
		at["y"] = y
	return pieces


static func _join_points(pieces: Array[Dictionary], type: String, at: Dictionary, to: Dictionary) -> void:
	var end := [float(to["e"]), float(to["n"])]
	if not pieces.is_empty() and String(pieces[-1]["kind"]) == "points":
		(pieces[-1]["points"] as Array).append(end)
		return
	pieces.append({"kind": "points", "type": type, "points": [[float(at["e"]), float(at["n"])], end], "level": "ground"})


## Coroutine. Adds the route. A refusal keeps the points.
func finish() -> IpcEnvelope:
	if not _active or _sending:
		return null
	var pieces := pieces_of(_stops, route_type, crossing_type)
	if pieces.is_empty():
		refused.emit(tr("Click at least two points of the route."))
		return null
	_sending = true
	var envelope: IpcEnvelope = await _request.call("cable.add_route", {"pieces": pieces, "name": route_name})
	_sending = false
	if envelope == null or envelope.type != "res":
		refused.emit(Messages.of_error(envelope.error) if envelope != null else tr("The route could not be added."))
		return envelope
	var id := String(envelope.result.get("id", ""))
	_end()
	created.emit(id)
	return envelope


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

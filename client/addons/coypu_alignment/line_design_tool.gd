class_name LineDesignTool
extends Node3D
## "Make a design from this line" (T-283, contract 4): the user clicks a line of an attached drawing in the 3D view, the backend reads it as
## straights and arcs (`dxf.line_at`), the tool draws the design it would make over the drawing, and [LineDesignDialog] says what it
## found and how far it lies from the line. Its Make design button makes the design (`design.from_line`), one undo step.
##
## The click's ray meets the shown terrain, on which a drawing is draped, or the horizontal plane at the base point's height where there is
## none. The point is kept in 64-bit floats from the ray to the request. Nothing here computes geometry (ADR 0001).

signal created(design_id: String, result: Dictionary)
signal ended

const CATCH_PX := 14.0
const CATCH_MIN_M := 0.5
const CATCH_MAX_M := 100.0
const RENDER_LAYER := GhostLine.RENDER_LAYER

var _handles: PiHandles
var _request := Callable()
var _terrain_t := Callable()  # (from, direction, max_t) -> float, INF for none
var _active := false
var _busy := false
var _dialog: LineDesignDialog
var _ghost := GhostLine.new()


func _init() -> void:
	name = "LineDesignTool"
	add_child(_ghost)


## `handles` gives the camera and the plane pick, `request` is `(method, params) -> IpcEnvelope`, `dialog` the report, which the caller
## has put in the tree, and `terrain_t` the ray's distance to the shown terrain ([method TerrainOcclusion.hit_t]).
func setup(handles: PiHandles, request: Callable, dialog: LineDesignDialog, terrain_t: Callable = Callable()) -> void:
	_handles = handles
	_request = request
	_terrain_t = terrain_t
	_dialog = dialog
	_dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope: return await _request.call(method, params)
	_dialog.read_line.connect(_on_line_read)
	_dialog.made.connect(_on_made)
	_dialog.closed.connect(_on_dialog_closed)


func set_request(request: Callable) -> void:
	_request = request


func dialog() -> LineDesignDialog:
	return _dialog


func ghost() -> GhostLine:
	return _ghost


func is_active() -> bool:
	return _active


func begin() -> void:
	_active = true
	EventBus.status_message.emit(tr("Click a line of an attached drawing. Esc cancels."))


func cancel() -> void:
	if not _active:
		return
	_active = false
	_ghost.hide_ghost()
	if _dialog.visible:
		_dialog.hide()
	EventBus.status_message.emit("")
	ended.emit()


func point_at(screen: Vector2) -> Dictionary:
	return ground_point(_handles, _terrain_t, screen)


## The plan point `[E, N]` under `screen`, the same point base-relative and the catch radius there in metres, as `{e, n, base, radius_m}`,
## or empty when the ray meets nothing.
static func ground_point(handles: PiHandles, terrain_t: Callable, screen: Vector2) -> Dictionary:
	var cam := handles.camera() if handles != null else null
	if cam == null:
		return {}
	var from := cam.project_ray_origin(screen)
	var direction := cam.project_ray_normal(screen)
	var t: float = terrain_t.call(from, direction, cam.far) if terrain_t.is_valid() else INF
	var hit: Variant = null
	if is_finite(t):
		hit = PackedFloat64Array([
			float(from.x) + float(direction.x) * t, float(from.y) + float(direction.y) * t, float(from.z) + float(direction.z) * t,
		])
	else:
		hit = handles.plane_point_64(screen, Origin.local_y(0.0))
	if hit == null:
		return {}
	var at := hit as PackedFloat64Array
	var plan := Origin.from_render64(at)
	var reach := CATCH_PX * handles.metres_per_pixel(cam, Origin.vector_of(at))
	return {"e": plan[0], "n": plan[1], "base": Origin.render_to_base64(at), "radius_m": clampf(reach, CATCH_MIN_M, CATCH_MAX_M)}


## Coroutine. The line at `screen`: with one the report opens, without one the status line says so. Resolves to whether a line was found.
func pick(screen: Vector2) -> bool:
	if not _active or _busy:
		return false
	var at := point_at(screen)
	if at.is_empty():
		return false
	return await pick_plan(float(at["e"]), float(at["n"]), float(at["radius_m"]))


## Coroutine. [method pick] at a plan point.
func pick_plan(easting: float, northing: float, radius_m: float) -> bool:
	_busy = true
	var reply: IpcEnvelope = await _request.call("dxf.line_at", {
		"e": easting, "n": northing, "radius_m": radius_m, "tolerance_m": _dialog.tolerance_m(),
	})
	_busy = false
	if not _active:
		return false
	if reply == null or reply.type != "res":
		EventBus.status_message.emit(Messages.of_error(reply.error) if reply != null else tr("No answer from the calculation service."))
		return false
	if not bool(reply.result.get("found", false)):
		EventBus.status_message.emit(tr("No line of an attached drawing is here. Click nearer to one, or zoom in."))
		return false
	_dialog.show_line(reply.result)
	return true


func _input(event: InputEvent) -> void:
	if not _active or _dialog.visible or not (event is InputEventMouseButton):
		return
	var button := event as InputEventMouseButton
	if button.button_index != MOUSE_BUTTON_LEFT or not button.pressed:
		return
	get_viewport().set_input_as_handled()
	pick(button.position)


func handle_key(key: InputEventKey) -> bool:
	if not _active or key == null or not key.pressed or key.echo or key.keycode != KEY_ESCAPE:
		return false
	cancel()
	return true


## Draws the axis of the design `result` describes over the drawing, local to its first point (T-233, Part B).
func _on_line_read(result: Dictionary) -> void:
	var points: Array = result.get("points", [])
	if points.size() < 2:
		_ghost.hide_ghost()
		return
	var first: Array = points[0]
	var origin := Origin.to_base64(float(first[0]), float(first[1]), float(first[2]))
	var local := PackedVector3Array()
	for point: Array in points:
		local.append(Origin.vector_of(Origin.diff64(Origin.to_base64(float(point[0]), float(point[1]), float(point[2])), origin)))
	_ghost.show_polyline(local, false)
	Origin.place(_ghost, origin)


func _on_made(design_id: String, result: Dictionary) -> void:
	_active = false
	_ghost.hide_ghost()
	created.emit(design_id, result)
	ended.emit()


## The report was closed without a design: the tool stays, for another line.
func _on_dialog_closed() -> void:
	_ghost.hide_ghost()

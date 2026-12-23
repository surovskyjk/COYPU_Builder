class_name DrawDesignTool
extends Node3D
## The Draw design tool (T-176): the user clicks the points of a new design in the 3D view, and the backend makes the design
## (`design.create_from_points`). A click places a point; a double click or Enter finishes; Esc cancels; Backspace removes the
## last point. The tool draws the polygon of the clicked points only: no curve, no ghost, no geometry of its own (ADR 0001).
##
## A point is the hit of the pointer ray on the horizontal drawing plane, taken with [method PiHandles.plane_point_64]: a hit
## behind the camera or past its far plane is refused, as for a PI drag. The hit is render space; it is kept in 64-bit floats, as the
## base-relative point ([method Origin.render_to_base64]) and as the plan position ([method Origin.from_render64]), from the pick to the
## request. Each marker is placed through [Origin], and the polygon is drawn tile-local from the first point (T-233, Part B).
##
## A refused design keeps the points and the tool, and [signal refused] gives the backend's sentence, so the user can move on
## from where they were.

## The backend made the design `design_id` from the points.
signal created(design_id: String)
## The backend refused the points; `sentence` says why. The points stay.
signal refused(sentence: String)
## The tool ended without a design: Esc, or a finish with too few points that the user then cancelled.
signal cancelled
## The points changed: one was placed or removed.
signal points_changed(count: int)
## The pointer moved to `screen` while the tool draws (T-299: the read-out follows it).
signal pointer_moved(screen: Vector2)

const MIN_POINTS := 2
const POINT_PX := 8.0
const RENDER_LAYER := PiHandles.RENDER_LAYER
const RENDER_PRIORITY := PiHandles.RENDER_PRIORITY
const LINE_COLOUR := Color(0.45, 0.95, 0.55)
const POINT_COLOUR := Color(1.0, 0.84, 0.2)
## A PI whose curve does not fit (T-299): larger too, so that it does not depend on the colour alone.
const BAD_COLOUR := Color(1.0, 0.35, 0.3)
const BAD_SCALE := 1.8

## The height of the drawing plane in Godot Y (relative to the base point's height).
var drawing_height := 0.0  # the drawing plane's height, base-relative (0 is the base point's height); the hit is taken in render space

var _handles: PiHandles
var _request := Callable()
var _active := false
var _sending := false
var _name := ""
var _template := ""
var _plan := PackedFloat64Array()  # E0, N0, E1, N1, … in 64 bits
var _anchors: Array[PackedFloat64Array] = []  # each point, base-relative in float64: placed through Origin
var _local := PackedVector3Array()  # the same points, base-relative as Vector3 (for local_points)
var _line := MeshInstance3D.new()
var _line_mesh := ImmediateMesh.new()
var _line_material := StandardMaterial3D.new()
var _point_mesh := SphereMesh.new()
var _markers: Array[MeshInstance3D] = []
var _last_sentence := ""
var _bad: Array[int] = []


func _init() -> void:
	name = "DrawDesignTool"
	visible = false


func _ready() -> void:
	_line_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_line_material.vertex_color_use_as_albedo = true
	_line_material.no_depth_test = true
	_line_material.render_priority = RENDER_PRIORITY
	_line.mesh = _line_mesh
	_line.material_override = _line_material
	_line.layers = RENDER_LAYER
	_line.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_line)
	_point_mesh.radius = 0.5
	_point_mesh.height = 1.0
	_point_mesh.radial_segments = 10
	_point_mesh.rings = 5


## `handles` gives the camera and the plane pick; `request` is `(method, params) -> IpcEnvelope`.
func setup(handles: PiHandles, request: Callable) -> void:
	_handles = handles
	_request = request


func set_request(request: Callable) -> void:
	_request = request


## Starts drawing a design called `design_name`. `template` names the template its curves take; "" uses the project's own.
func begin(design_name: String, template: String = "") -> void:
	_name = design_name
	_template = template
	_active = true
	_sending = false
	_last_sentence = ""
	_clear_points()
	visible = true


func is_active() -> bool:
	return _active


func is_sending() -> bool:
	return _sending


func point_count() -> int:
	return _plan.size() / 2


## The clicked points as (E, N) pairs, each a 64-bit [PackedFloat64Array].
func points() -> Array[PackedFloat64Array]:
	var found: Array[PackedFloat64Array] = []
	for index in point_count():
		found.append(PackedFloat64Array([_plan[2 * index], _plan[2 * index + 1]]))
	return found


## The Godot positions the polygon is drawn through.
func local_points() -> PackedVector3Array:
	return _local.duplicate()


## Marks the points `indices` as PIs whose curve does not fit, and no others.
func set_bad(indices: Array[int]) -> void:
	_bad = indices.duplicate()
	for index in _markers.size():
		(_markers[index].material_override as StandardMaterial3D).albedo_color = BAD_COLOUR if _bad.has(index) else POINT_COLOUR


func bad() -> Array[int]:
	return _bad


func design_name() -> String:
	return _name


func template() -> String:
	return _template


## The plan position (E, N) under `screen` on the drawing plane, or null: what a click there would place.
func plan_at(screen: Vector2) -> Variant:
	if not _active or _handles == null:
		return null
	var hit: Variant = _handles.plane_point_64(screen, Origin.local_y(drawing_height))
	return null if hit == null else Origin.from_render64(hit as PackedFloat64Array)


## The PIs a refusal names: the `pi` of its arguments, or of each of its references.
static func refused_pis(error: Dictionary) -> Array[int]:
	var found: Array[int] = []
	for source: Variant in [error] + (error.get("refs", []) as Array):
		var args: Variant = (source as Dictionary).get("args", {}) if source is Dictionary else null
		if args is Dictionary and (args as Dictionary).has("pi"):
			found.append(int(args["pi"]))
	return found


func last_sentence() -> String:
	return _last_sentence


## The params of `design.create_from_points` for the points so far.
func request_params() -> Dictionary:
	var pairs: Array = []
	for index in point_count():
		pairs.append([_plan[2 * index], _plan[2 * index + 1]])
	var params := {"name": _name, "points": pairs}
	if not _template.is_empty():
		params["template"] = _template
	return params


## Places a point where the pointer ray through `screen` meets the drawing plane. False when the plane is not hit in front
## of the camera within its far plane, and nothing is placed.
func place_at(screen: Vector2) -> bool:
	if not _active or _sending or _handles == null:
		return false
	var hit: Variant = _handles.plane_point_64(screen, Origin.local_y(drawing_height))
	if hit == null:
		return false
	var at := hit as PackedFloat64Array
	var plan := Origin.from_render64(at)
	var base := Origin.render_to_base64(at)
	_plan.append(plan[0])
	_plan.append(plan[1])
	_anchors.append(base)
	_local.append(Origin.vector_of(base))
	_rebuild()
	points_changed.emit(point_count())
	return true


func remove_last() -> void:
	if not _active or _sending or _local.is_empty():
		return
	_plan.resize(_plan.size() - 2)
	_anchors.pop_back()
	_local.remove_at(_local.size() - 1)
	_rebuild()
	points_changed.emit(point_count())


## Ends without a design: the points go, and nothing is sent.
func cancel() -> void:
	if not _active:
		return
	_active = false
	_sending = false
	_clear_points()
	visible = false
	cancelled.emit()


## Coroutine. Sends the points. With fewer than [constant MIN_POINTS] nothing is sent and the sentence says so. A design the
## backend makes ends the tool; a refusal keeps the points and the tool.
func finish() -> IpcEnvelope:
	if not _active or _sending:
		return null
	if point_count() < MIN_POINTS:
		_refuse(tr("Click at least two points: the start and the end of the design."))
		return null
	_sending = true
	var envelope: IpcEnvelope = await _request.call("design.create_from_points", request_params())
	_sending = false
	if not _active:
		return envelope
	if envelope == null or envelope.type != "res":
		var message := tr("The design could not be made.")
		if envelope != null and not Messages.of_error(envelope.error).is_empty():
			message = Messages.of_error(envelope.error)
			set_bad(refused_pis(envelope.error))
		_refuse(message)
		return envelope
	_active = false
	_clear_points()
	visible = false
	created.emit(String(envelope.result.get("design_id", "")))
	return envelope


## The tool's keys: Enter finishes, Esc cancels, Backspace removes the last point. True when the key was the tool's.
func handle_key(key: InputEventKey) -> bool:
	if not _active or key == null or not key.pressed or key.echo:
		return false
	match key.keycode:
		KEY_ENTER, KEY_KP_ENTER:
			finish()
			return true
		KEY_ESCAPE:
			cancel()
			return true
		KEY_BACKSPACE:
			remove_last()
			return true
	return false


func _input(event: InputEvent) -> void:
	if _active and event is InputEventMouseMotion:
		pointer_moved.emit((event as InputEventMouseMotion).position)
	if not _active or not (event is InputEventMouseButton):
		return
	var button := event as InputEventMouseButton
	if button.button_index != MOUSE_BUTTON_LEFT or not button.pressed:
		return
	get_viewport().set_input_as_handled()
	if button.double_click:
		finish()
	else:
		place_at(button.position)


func _process(_delta: float) -> void:
	if not visible or _handles == null:
		return
	var cam := _handles.camera()
	if cam == null:
		return
	for index in _markers.size():
		var marker := _markers[index]
		marker.scale = Vector3.ONE * (BAD_SCALE if _bad.has(index) else 1.0) * POINT_PX * _handles.metres_per_pixel(cam, marker.global_position)


func _refuse(sentence: String) -> void:
	_last_sentence = sentence
	refused.emit(sentence)


func _clear_points() -> void:
	_plan.clear()
	_anchors.clear()
	_local.clear()
	_rebuild()


func _rebuild() -> void:
	_bad.clear()
	for marker in _markers:
		remove_child(marker)
		marker.free()
	_markers.clear()
	_line_mesh.clear_surfaces()
	for at in _anchors:
		var marker := MeshInstance3D.new()
		marker.mesh = _point_mesh
		marker.layers = RENDER_LAYER
		marker.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var material := StandardMaterial3D.new()
		material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		material.no_depth_test = true
		material.render_priority = RENDER_PRIORITY
		material.albedo_color = POINT_COLOUR
		marker.material_override = material
		add_child(marker)
		Origin.place(marker, at)
		_markers.append(marker)
	if _anchors.size() < 2:
		return
	var origin: PackedFloat64Array = _anchors[0]
	Origin.place(_line, origin)
	_line_mesh.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
	for at in _anchors:
		_line_mesh.surface_set_color(LINE_COLOUR)
		_line_mesh.surface_add_vertex(Origin.vector_of(Origin.diff64(at, origin)))
	_line_mesh.surface_end()

class_name ObjectGizmo
extends Node3D
## The gizmo of the selected object (T-193, contract item 5). An object on a track has three handles: the station (along the track),
## the offset (across it) and the height. An object in the world has two: the plane (east and north) and the yaw. A drag goes through
## `object.preview` (one in flight, the newest winning) and the ghost shows each reply; the release commits one `object.move` with the
## placement the last reply drew, so Ctrl+Z undoes it as one step.
##
## The backend keeps what a handle does not move: the station handle sends `keep_y` and `keep_z`, so the offset and the height stay as
## they were while the station follows the pointer; the offset handle keeps the station and the height; the height handle keeps the
## station and the offset. Its own arithmetic is the pointer's: the hit on the drag plane, its difference from where the drag began,
## and the yaw handle's angle about the object. The handles keep their size on the screen and draw over the scene.

signal drag_started(handle: StringName)
## A drag ended with `object.move` answered (`envelope`), or with nothing sent (null).
signal drag_ended(handle: StringName, envelope: IpcEnvelope)

const STATION := &"station"
const OFFSET := &"offset"
const HEIGHT := &"height"
const PLANE := &"plane"
const YAW := &"yaw"
## The whole object on its track, station and offset together: dragged by [method LibraryEditor.start_move], with no handle drawn (T-274).
const MOVE := &"move"
const PICK_RADIUS_PX := 12.0
const HANDLE_REACH_PX := 70.0
const HANDLE_PX := 13.0
const RENDER_LAYER := 1 << 19
const RENDER_PRIORITY := 14
const COLOURS := {
	STATION: Color(0.95, 0.3, 0.3), OFFSET: Color(0.35, 0.85, 0.4), HEIGHT: Color(0.35, 0.55, 1.0),
	PLANE: Color(0.95, 0.85, 0.3), YAW: Color(0.85, 0.45, 0.95),
}
const SAME_AXIS_EPSILON := 1e-9

var _camera_source := Callable()
var _request: Callable
var _loop: PlacementPreviewLoop
var _on_ghost := Callable()
var _object: Dictionary = {}
var _frame := Transform3D.IDENTITY
## The object's origin, base-relative in float64 (T-233, Part B): the handles are placed from it and every pointer is read against it.
var _origin64 := PackedFloat64Array([0.0, 0.0, 0.0])
var _handles := {}  # handle -> MeshInstance3D
var _lines := MeshInstance3D.new()
var _line_mesh := ImmediateMesh.new()
var _dragging: StringName = &""
var _start_hit := Vector3.ZERO
var _start_angle := 0.0
var _reply: Dictionary = {}
var _committing := false
var _moves := 0


## An editing overlay (T-234): drawn on the overlay layer, which the presentation look takes away from the cameras when the overlays are off.
func _enter_tree() -> void:
	ViewLook.tag_overlay(self)


func _init(request: Callable = Callable(), on_ghost: Callable = Callable()) -> void:
	name = "ObjectGizmo"
	_request = request
	_on_ghost = on_ghost
	_loop = PlacementPreviewLoop.new(request, "object.preview", Callable(self, "_on_reply"))
	visible = false


func _ready() -> void:
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.vertex_color_use_as_albedo = true
	material.no_depth_test = true
	material.render_priority = RENDER_PRIORITY
	_lines.mesh = _line_mesh
	_lines.material_override = material
	_lines.layers = RENDER_LAYER
	_lines.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_lines)


func set_request(request: Callable) -> void:
	_request = request
	_loop.set_request(request)


func set_on_ghost(on_ghost: Callable) -> void:
	_on_ghost = on_ghost


## The camera the handles are drawn for and picked with: a Callable that returns the active [Camera3D].
func set_camera_source(source: Callable) -> void:
	_camera_source = source


func camera() -> Camera3D:
	if not _camera_source.is_valid():
		return null
	var found: Variant = _camera_source.call()
	return found as Camera3D if found is Camera3D and is_instance_valid(found) else null


func loop() -> PlacementPreviewLoop:
	return _loop


## Shows the handles of `object` (an `object.list` entry) at `frame`, the transform the layer draws its first instance with. `origin` is
## that transform's origin in float64, base-relative; without it the frame's own origin is used (T-233, Part B).
func bind(object: Dictionary, frame: Transform3D, origin := PackedFloat64Array()) -> void:
	_object = object.duplicate(true)
	_frame = frame
	_origin64 = origin.duplicate() if origin.size() == 3 else PackedFloat64Array([frame.origin.x, frame.origin.y, frame.origin.z])
	_rebuild()
	visible = true


func clear() -> void:
	if is_dragging():
		cancel()
	_object = {}
	for node: Node in _handles.values():
		node.queue_free()
	_handles.clear()
	_line_mesh.clear_surfaces()
	visible = false


func object_id() -> String:
	return String(_object.get("id", ""))


func is_lrs() -> bool:
	return String((_object.get("placement", {}) as Dictionary).get("kind", "")) == "lrs"


## The handles the bound object has.
func handle_names() -> Array[StringName]:
	if _object.is_empty():
		return []
	if is_lrs():
		return [STATION, OFFSET, HEIGHT]
	return [PLANE, YAW]


## The position of a handle in render space (the view's own axes).
func handle_position(handle: StringName) -> Vector3:
	return Origin.local_of(handle_position64(handle))


## The position of a handle, base-relative in float64: the object's origin moved along the handle's axis by its reach on the screen.
func handle_position64(handle: StringName) -> PackedFloat64Array:
	var reach := HANDLE_REACH_PX * _metres_per_pixel(_origin_render())
	var axes := _axes()
	match handle:
		STATION:
			return Origin.offset64(_origin64, axes[0] * reach)
		OFFSET:
			return Origin.offset64(_origin64, axes[1] * reach)
		HEIGHT:
			return Origin.offset64(_origin64, Vector3.UP * reach)
		YAW:
			return Origin.offset64(_origin64, axes[0] * reach)
	return _origin64.duplicate()


## The object's origin in render space.
func _origin_render() -> Vector3:
	return Origin.local_of(_origin64)


## The handle within [constant PICK_RADIUS_PX] of `screen`, the nearest; &"" when none is.
func pick(screen: Vector2) -> StringName:
	var cam := camera()
	if cam == null or _object.is_empty():
		return &""
	var best: StringName = &""
	var best_distance := PICK_RADIUS_PX
	for handle in handle_names():
		var at := handle_position(handle)
		if cam.is_position_behind(at):
			continue
		var distance := cam.unproject_position(at).distance_to(screen)
		if distance <= best_distance:
			best = handle
			best_distance = distance
	return best


func is_dragging() -> bool:
	return not _dragging.is_empty()


func dragging() -> StringName:
	return _dragging


func moves_sent() -> int:
	return _moves


## The newest preview reply drawn during the drag.
func reply() -> Dictionary:
	return _reply


## Starts dragging `handle` from `screen`. False when the pointer misses the handle's drag plane.
func begin_drag(handle: StringName, screen: Vector2) -> bool:
	if _object.is_empty() or not (handle_names().has(handle) or handle == MOVE and is_lrs()) or _committing:
		return false
	var hit: Variant = _plane_hit(handle, screen)
	if hit == null:
		return false
	_dragging = handle
	_start_hit = hit
	_start_angle = _angle_about_origin(hit)
	_reply = {}
	_loop.begin()
	drag_started.emit(handle)
	return true


## The pointer moved to `screen` during a drag: a new preview of where the handle puts the object.
func drag_to(screen: Vector2) -> void:
	if not is_dragging():
		return
	var hit: Variant = _plane_hit(_dragging, screen)
	if hit == null:
		return
	_loop.set_params(drag_params(hit as Vector3))
	_loop.pump()


## The `object.preview` params for the drag plane's hit `hit` (Godot axes).
func drag_params(hit: Vector3) -> Dictionary:
	var placement: Dictionary = _object.get("placement", {})
	var params := {
		"ref": String(_object.get("ref", "")),
		"parameters": (_object.get("parameters", {}) as Dictionary).duplicate(),
	}
	match _dragging:
		STATION, OFFSET, MOVE:
			var moved := Origin.offset64(_origin64, hit - _start_hit)
			params["pointer"] = _pointer_of(moved, _height_of(placement))
			params["snap"] = _track_snap()
			params["heading"] = float(placement.get("heading_offset", 0.0))
			params["keep_z"] = float(placement.get("z", 0.0))
			if _dragging == STATION:
				params["keep_y"] = float(placement.get("y", 0.0))
			elif _dragging == OFFSET:
				params["keep_s"] = float(placement.get("s", 0.0))
		HEIGHT:
			params["pointer"] = _pointer_of(_origin64, _height_of(placement))
			params["snap"] = _track_snap()
			params["heading"] = float(placement.get("heading_offset", 0.0))
			params["keep_s"] = float(placement.get("s", 0.0))
			params["keep_y"] = float(placement.get("y", 0.0))
			params["keep_z"] = float(placement.get("z", 0.0)) + float(hit.y - _start_hit.y)
		PLANE:
			var moved := Origin.offset64(_origin64, Vector3(hit.x - _start_hit.x, 0.0, hit.z - _start_hit.z))
			var plan := Origin.plan_of(moved[0], moved[2])
			params["pointer"] = {"e": plan[0], "n": plan[1], "h": float(placement.get("h", 0.0))}
			params["snap"] = _free_snap()
			params["heading"] = float(placement.get("yaw", 0.0))
		YAW:
			params["pointer"] = {"e": float(placement.get("e", 0.0)), "n": float(placement.get("n", 0.0)), "h": float(placement.get("h", 0.0))}
			params["snap"] = _free_snap()
			params["heading"] = float(placement.get("yaw", 0.0)) + angle_difference(_start_angle, _angle_about_origin(hit))
	return params


## Coroutine. Ends the drag with one `object.move` to the placement the last reply drew. Nothing is sent, and null is returned, when no
## reply was drawn.
func release() -> IpcEnvelope:
	if not is_dragging():
		return null
	var handle := _dragging
	_dragging = &""
	_loop.stop()
	var placement: Variant = _reply.get("placement")
	if not (placement is Dictionary) or _committing:
		drag_ended.emit(handle, null)
		return null
	_committing = true
	_moves += 1
	var envelope: IpcEnvelope = await _request.call("object.move", {"ids": [object_id()], "placement": (placement as Dictionary).duplicate()})
	_committing = false
	drag_ended.emit(handle, envelope)
	return envelope


## Esc during a drag: nothing is sent.
func cancel() -> void:
	if not is_dragging():
		return
	var handle := _dragging
	_dragging = &""
	_loop.stop()
	drag_ended.emit(handle, null)


func _process(_delta: float) -> void:
	if not visible or _handles.is_empty():
		return
	_place_handles()


func _on_reply(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type != "res":
		return
	_reply = envelope.result
	if _on_ghost.is_valid():
		_on_ghost.call(_reply, envelope)


func _track_snap() -> Dictionary:
	return {"track": true, "station_step": 0.0, "offset_step": 0.0, "height_ref": "top_of_rail", "attach": false}


func _free_snap() -> Dictionary:
	return {"track": false, "station_step": 0.0, "offset_step": 0.0, "height_ref": "absolute", "attach": false}


## The pointer (E, N, H) of the base-relative Godot point `at` (float64): E and N in 64 bits from the base point.
func _pointer_of(at: PackedFloat64Array, h: float) -> Dictionary:
	var plan := Origin.plan_of(at[0], at[2])
	return {"e": plan[0], "n": plan[1], "h": h}


func _height_of(placement: Dictionary) -> float:
	return float(_origin64[1]) + float(Origin.base_point().z) if not placement.has("h") else float(placement["h"])


## The hit of the ray through `screen` on the handle's drag plane: horizontal through the object for every handle but the height,
## whose plane is upright, holds the vertical through the object and faces the camera.
func _plane_hit(handle: StringName, screen: Vector2) -> Variant:
	var cam := camera()
	if cam == null:
		return null
	var origin := cam.project_ray_origin(screen)
	var direction := cam.project_ray_normal(screen)
	var plane: Plane
	var at := _origin_render()
	if handle == HEIGHT:
		var facing := Vector3(cam.global_transform.basis.z.x, 0.0, cam.global_transform.basis.z.z)
		if facing.length_squared() < SAME_AXIS_EPSILON:
			return null
		plane = Plane(facing.normalized(), at)
	else:
		plane = Plane(Vector3.UP, at)
	return plane.intersects_ray(origin, direction)


## The angle about the object's origin of a point of the horizontal plane, counter-clockwise from east (E = x, N = -z). Both points are
## render space, so the difference is taken between nearby values.
func _angle_about_origin(at: Vector3) -> float:
	var centre := _origin_render()
	return atan2(-(at.z - centre.z), at.x - centre.x)


func _axes() -> Array[Vector3]:
	var forward := Vector3(_frame.basis.x.x, 0.0, _frame.basis.x.z)
	if forward.length_squared() < SAME_AXIS_EPSILON:
		forward = Vector3.RIGHT
	forward = forward.normalized()
	return [forward, Vector3(forward.z, 0.0, -forward.x)]


func _metres_per_pixel(at: Vector3) -> float:
	var cam := camera()
	if cam == null:
		return 0.05
	var a := cam.unproject_position(at)
	var b := cam.unproject_position(at + cam.global_transform.basis.x)
	var pixels := a.distance_to(b)
	return 1.0 / pixels if pixels > SAME_AXIS_EPSILON else 0.05


func _rebuild() -> void:
	for node: Node in _handles.values():
		node.queue_free()
	_handles.clear()
	for handle in handle_names():
		var marker := MeshInstance3D.new()
		marker.name = String(handle).capitalize()
		var shape: PrimitiveMesh
		if handle == PLANE:
			var box := BoxMesh.new()
			box.size = Vector3(1.0, 0.15, 1.0)
			shape = box
		else:
			var sphere := SphereMesh.new()
			sphere.radius = 0.5
			sphere.height = 1.0
			sphere.radial_segments = 12
			sphere.rings = 6
			shape = sphere
		marker.mesh = shape
		var material := StandardMaterial3D.new()
		material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		material.no_depth_test = true
		material.render_priority = RENDER_PRIORITY
		material.albedo_color = COLOURS[handle]
		marker.material_override = material
		marker.layers = RENDER_LAYER
		marker.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(marker)
		_handles[handle] = marker
	_place_handles()


func _place_handles() -> void:
	var size := HANDLE_PX * _metres_per_pixel(_origin_render())
	_line_mesh.clear_surfaces()
	_line_mesh.surface_begin(Mesh.PRIMITIVE_LINES)
	# The lines are drawn from the object's origin, tile-local: the lines node is placed there and each end is an offset from it (T-233).
	Origin.place(_lines, _origin64)
	for handle: StringName in _handles:
		var marker: MeshInstance3D = _handles[handle]
		var at := handle_position64(handle)
		Origin.place(marker, at)
		marker.scale = Vector3.ONE * size
		if handle != PLANE:
			_line_mesh.surface_set_color(COLOURS[handle])
			_line_mesh.surface_add_vertex(Vector3.ZERO)
			_line_mesh.surface_set_color(COLOURS[handle])
			_line_mesh.surface_add_vertex(Origin.vector_of(Origin.diff64(at, _origin64)))
	_line_mesh.surface_end()

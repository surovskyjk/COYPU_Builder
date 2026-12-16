class_name StructureTool
extends Node3D
## The Structure tool (T-195): with a family picked, the user clicks the start and then the end of a structure on a design's track.
## Between the two clicks the pointer's station drives `structure.preview`, and its layout and mesh are the ghost: nothing here
## computes a layout or a mesh (ADR 0001). The second click sends `structure.place`; Esc cancels.
##
## The station under the pointer is the track row nearest the pointer's ray, by angle from the camera, within [constant PICK_PX]
## pixels, refined along the segment to its neighbour ([method nearest_on_track]) and rounded to the whole metre. The track is the
## design's frame table, in Godot axes relative to the base point.
##
## Previews are coalesced: one is in flight at a time, and while it runs only the newest hover is kept, so the ghost follows the pointer
## as fast as the backend answers and never shows a stale range after a newer one.

## The backend placed the structure `structure_id`.
signal placed(structure_id: String)
## The backend refused the placement; `sentence` says why. The tool stays, with its start.
signal refused(sentence: String)
## The tool ended without a structure (Esc, or the ribbon button pressed again).
signal cancelled
## The ghost changed: a preview reply was applied.
signal ghost_updated(count: int)

enum Step { IDLE, START, END, SENDING }

const PICK_PX := 24.0
const SNAP_M := 1.0
const GHOST_COLOUR := Color(0.2, 0.86, 1.0, 0.45)
const WARNING_COLOUR := Color(1.0, 0.62, 0.12, 0.6)
const MARKER_PX := 10.0

var _request := Callable()
var _camera_source := Callable()
var _step := Step.IDLE
var _design_id := ""
var _family := ""
var _family_name := ""
var _table: AlignmentTable
var _start := NAN
var _end := NAN
var _seq := 0
var _preview_busy := false
var _pending := NAN
var _ghost := MeshInstance3D.new()
var _ghost_material := StandardMaterial3D.new()
var _marker := MeshInstance3D.new()
var _marker_mesh := SphereMesh.new()
var _ghost_updates := 0
var _last_preview: Dictionary = {}
var _last_sentence := ""


func _init() -> void:
	name = "StructureTool"
	visible = false


func _ready() -> void:
	_ghost_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_ghost_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_ghost_material.cull_mode = BaseMaterial3D.CULL_DISABLED
	_ghost_material.albedo_color = GHOST_COLOUR
	_ghost.material_override = _ghost_material
	_ghost.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_ghost.visible = false
	add_child(_ghost)
	_marker_mesh.radius = 0.5
	_marker_mesh.height = 1.0
	var marker_material := StandardMaterial3D.new()
	marker_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	marker_material.no_depth_test = true
	marker_material.albedo_color = Color(1.0, 0.84, 0.2)
	_marker.mesh = _marker_mesh
	_marker.material_override = marker_material
	_marker.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_marker.visible = false
	add_child(_marker)


## `request` is `(method, params) -> IpcEnvelope`; `camera_source` returns the active [Camera3D].
func setup(request: Callable, camera_source: Callable) -> void:
	_request = request
	_camera_source = camera_source


func set_request(request: Callable) -> void:
	_request = request


## Starts the tool on `design_id`'s track `table`, placing structures of the family `family` (its SHA-256 or name).
func begin(design_id: String, family: String, table: AlignmentTable, family_name: String = "") -> void:
	_design_id = design_id
	_family = family
	_family_name = family_name if not family_name.is_empty() else family
	_table = table
	_start = NAN
	_end = NAN
	_pending = NAN
	_last_preview = {}
	_last_sentence = ""
	_step = Step.START
	_ghost.visible = false
	_marker.visible = false
	visible = true


func is_active() -> bool:
	return _step != Step.IDLE


func step() -> Step:
	return _step


func design_id() -> String:
	return _design_id


func family() -> String:
	return _family


func start_station() -> float:
	return _start


func ghost_update_count() -> int:
	return _ghost_updates


func ghost() -> MeshInstance3D:
	return _ghost


## The last preview reply applied: its layout, or its key and message when the range cannot be taken.
func last_preview() -> Dictionary:
	return _last_preview


func last_sentence() -> String:
	return _last_sentence


## The sentence the status bar shows for the current step.
func prompt() -> String:
	match _step:
		Step.START:
			return tr("Structure %s: click its start on the track. Esc cancels.") % _family_name
		Step.END:
			return tr("Structure %s: click its end on the track. Esc cancels.") % _family_name
	return ""


## Ends without a structure.
func cancel() -> void:
	if _step == Step.IDLE:
		return
	_step = Step.IDLE
	_ghost.visible = false
	_marker.visible = false
	visible = false
	cancelled.emit()


## The station on the track nearest the ray from `origin` along the unit `direction`, by the angle seen from `origin`, and that
## angle's tangent: `Vector2(station, tangent)`, or `Vector2(NAN, INF)` when no row lies in front of the ray. The nearest row is
## refined along the segment to the neighbour on the side the ray passes.
static func nearest_on_track(stations: PackedFloat32Array, positions: PackedVector3Array, origin: Vector3, direction: Vector3) -> Vector2:
	var best := -1
	var best_tan := INF
	for i in positions.size():
		var v := positions[i] - origin
		var along := v.dot(direction)
		if along <= 0.0:
			continue
		var tangent := (v - direction * along).length() / along
		if tangent < best_tan:
			best_tan = tangent
			best = i
	if best < 0:
		return Vector2(NAN, INF)
	var station := float(stations[best])
	var refined_tan := best_tan
	for j: int in [best - 1, best + 1]:
		if j < 0 or j >= positions.size():
			continue
		var t := segment_fraction(positions[best], positions[j], origin, direction)
		if t <= 0.0:
			continue
		var point := positions[best].lerp(positions[j], t)
		var v := point - origin
		var along := v.dot(direction)
		if along <= 0.0:
			continue
		var tangent := (v - direction * along).length() / along
		if tangent < refined_tan:
			refined_tan = tangent
			station = lerpf(float(stations[best]), float(stations[j]), t)
	return Vector2(station, refined_tan)


## The fraction along the segment `a`–`b` of its point closest to the ray from `origin` along `direction`, in [0, 1].
static func segment_fraction(a: Vector3, b: Vector3, origin: Vector3, direction: Vector3) -> float:
	var u := b - a
	var w := a - origin
	var uu := u.dot(u)
	var ud := u.dot(direction)
	var denom := uu - ud * ud
	if uu <= 0.0 or absf(denom) < 1e-12:
		return 0.0
	return clampf((ud * w.dot(direction) - u.dot(w)) / denom, 0.0, 1.0)


static func snap(station: float) -> float:
	return roundf(station / SNAP_M) * SNAP_M


## The whole-metre station under the screen point `screen`, or NAN when the pointer is not over the track.
func station_at(screen: Vector2) -> float:
	var cam: Camera3D = _camera_source.call() if _camera_source.is_valid() else null
	if cam == null or _table == null:
		return NAN
	var origin := cam.project_ray_origin(screen)
	var direction := cam.project_ray_normal(screen)
	# The table's positions are base-relative, so the ray's origin is taken to the base point first (T-233, Part B).
	var found := nearest_on_track(_table.stations(), _table.positions(), Origin.render_to_base_vector(origin), direction)
	var viewport_h := maxf(float(cam.get_viewport().get_visible_rect().size.y), 1.0)
	var per_pixel := 2.0 * tan(deg_to_rad(cam.fov) * 0.5) / viewport_h
	if is_nan(found.x) or found.y > PICK_PX * per_pixel:
		return NAN
	return clampf(snap(found.x), _table.station_start(), _table.station_end())


## The pointer is over the track at `station`: between the clicks, the ghost follows it.
func hover_station(station: float) -> void:
	if _step != Step.END or is_nan(station):
		return
	_end = station
	_pending = station
	if not _preview_busy:
		await _run_previews()


## A click on the track at `station`: the first is the start, the second the end, which places the structure.
func click_station(station: float) -> IpcEnvelope:
	if is_nan(station):
		return null
	match _step:
		Step.START:
			_start = station
			_step = Step.END
			_show_marker(station)
			EventBus.status_message.emit(prompt())
			return null
		Step.END:
			if station == _start:
				return null
			_end = station
			return await place()
	return null


## Coroutine. Sends `structure.place` for the range picked. A placed structure ends the tool; a refusal keeps it and its start.
func place() -> IpcEnvelope:
	if _step != Step.END or is_nan(_start) or is_nan(_end):
		return null
	_step = Step.SENDING
	var params := {
		"alignment_id": _design_id, "family": _family, "s_from": minf(_start, _end), "s_to": maxf(_start, _end),
	}
	var envelope: IpcEnvelope = await _request.call("structure.place", params)
	if _step != Step.SENDING:
		return envelope
	if envelope == null or envelope.type != "res":
		var message := tr("The structure could not be placed.")
		if envelope != null and not Messages.of_error(envelope.error).is_empty():
			message = Messages.of_error(envelope.error)
		_last_sentence = message
		_step = Step.END
		refused.emit(message)
		return envelope
	_step = Step.IDLE
	_ghost.visible = false
	_marker.visible = false
	visible = false
	placed.emit(String(envelope.result.get("structure_id", "")))
	return envelope


func _run_previews() -> void:
	_preview_busy = true
	while not is_nan(_pending) and _step == Step.END:
		var station := _pending
		_pending = NAN
		_seq = Backend.next_preview_seq()
		var params := {
			"alignment_id": _design_id, "family": _family, "s_from": minf(_start, station), "s_to": maxf(_start, station),
			"seq": _seq,
		}
		var envelope: IpcEnvelope = await _request.call("structure.preview", params)
		if not is_instance_valid(self) or _step != Step.END:
			break
		if envelope == null or envelope.type != "res" or bool(envelope.result.get("superseded", false)):
			continue
		_apply_preview(envelope)
	_preview_busy = false


func _apply_preview(envelope: IpcEnvelope) -> void:
	_last_preview = envelope.result
	_ghost_updates += 1
	var mesh := StructureMeshes.mesh_of(envelope.result.get("mesh"), envelope.blobs)
	if mesh == null:
		_ghost.visible = false
		_last_sentence = Messages.of_error(envelope.result)
	else:
		_ghost.mesh = mesh
		Origin.place(_ghost, StructureMeshes.anchor_of(envelope.result.get("mesh")))
		var layout: Variant = envelope.result.get("layout")
		var warned := layout is Dictionary and not ((layout as Dictionary).get("warnings", []) as Array).is_empty()
		_ghost_material.albedo_color = WARNING_COLOUR if warned else GHOST_COLOUR
		_ghost.visible = true
		_last_sentence = ""
	ghost_updated.emit(_ghost_updates)


func _show_marker(station: float) -> void:
	if _table == null:
		return
	Origin.place(_marker, _table.position64_at(station))
	_marker.visible = true


func _input(event: InputEvent) -> void:
	if _step == Step.IDLE:
		return
	if event is InputEventKey:
		var key := event as InputEventKey
		if key.pressed and not key.echo and key.keycode == KEY_ESCAPE:
			get_viewport().set_input_as_handled()
			cancel()
		return
	if event is InputEventMouseMotion:
		hover_station(station_at((event as InputEventMouseMotion).position))
		return
	if not (event is InputEventMouseButton):
		return
	var button := event as InputEventMouseButton
	if button.button_index != MOUSE_BUTTON_LEFT or not button.pressed:
		return
	var station := station_at(button.position)
	if is_nan(station):
		return
	get_viewport().set_input_as_handled()
	click_station(station)


func _process(_delta: float) -> void:
	if not _marker.visible:
		return
	var cam: Camera3D = _camera_source.call() if _camera_source.is_valid() else null
	if cam == null:
		return
	var distance := cam.global_position.distance_to(_marker.global_position)
	var viewport_h := maxf(float(cam.get_viewport().get_visible_rect().size.y), 1.0)
	_marker.scale = Vector3.ONE * MARKER_PX * distance * 2.0 * tan(deg_to_rad(cam.fov) * 0.5) / viewport_h

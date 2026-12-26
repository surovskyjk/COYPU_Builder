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
##
## T-257: the previews and the placement carry the family's parameters as the tool's panel sets them ([method set_parameters]). A wall
## whose side is left to the click takes the side of the track the first click lands on ([method side_of]): left of the track's
## direction is 1, right is -1.

## The backend placed the structure `structure_id`.
signal placed(structure_id: String)
## The backend refused the placement; `sentence` says why. The tool stays, with its start.
signal refused(sentence: String)
## The tool ended without a structure (Esc, or the ribbon button pressed again).
signal cancelled
## The ghost changed: a preview reply was applied.
signal ghost_updated(count: int)

enum Step { IDLE, START, END, SENDING, EDIT }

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
var _pending_from := NAN
var _pending_to := NAN
var _ghost := MeshInstance3D.new()
var _ghost_material := StandardMaterial3D.new()
var _marker := MeshInstance3D.new()
var _marker_mesh := SphereMesh.new()
var _ghost_updates := 0
var _last_preview: Dictionary = {}
var _last_sentence := ""
var _overrides: Dictionary = {}
var _side_from_click := false
var _click_side := 0.0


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
	_pending_from = NAN
	_pending_to = NAN
	_last_preview = {}
	_last_sentence = ""
	_click_side = 0.0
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


## The parameters the previews and the placement carry: `overrides` (the values that differ from the family's), and, when
## `side_from_click`, the side the first click lands on. A change between the clicks shows in the next preview.
func set_parameters(overrides: Dictionary, side_from_click := false) -> void:
	_overrides = overrides.duplicate()
	_side_from_click = side_from_click
	if _step == Step.END and not is_nan(_end):
		hover_station(_end)
	elif _step == Step.EDIT:
		preview_range(_start, _end)


## Starts the live ghost of a placed structure being edited (T-257 contract 2): no clicks, the previews follow [method edit_to].
## `overrides` are the structure's own parameters.
func begin_edit(design_id: String, family: String, table: AlignmentTable, family_name: String, s_from: float, s_to: float,
		overrides: Dictionary = {}) -> void:
	begin(design_id, family, table, family_name)
	_step = Step.EDIT
	_start = s_from
	_end = s_to
	_overrides = overrides.duplicate()
	_side_from_click = false


func is_editing() -> bool:
	return _step == Step.EDIT


## The edit is now the range `s_from` to `s_to` with the parameters `overrides`: one preview shows it.
func edit_to(s_from: float, s_to: float, overrides: Dictionary) -> void:
	if _step != Step.EDIT:
		return
	_overrides = overrides.duplicate()
	await preview_range(s_from, s_to)


## The edited range is now `s_from` to `s_to`: the ghost shows it with the parameters set.
func preview_range(s_from: float, s_to: float) -> void:
	if _step != Step.EDIT or is_nan(s_from) or is_nan(s_to):
		return
	_start = minf(s_from, s_to)
	_end = maxf(s_from, s_to)
	_pending_from = _start
	_pending_to = _end
	if not _preview_busy:
		await _run_previews()


## Ends an edit: the ghost goes, the tool is idle again. Unlike [method cancel], it emits nothing.
func end_edit() -> void:
	if _step != Step.EDIT:
		return
	_step = Step.IDLE
	_ghost.visible = false
	_marker.visible = false
	visible = false


## The parameters sent now: the overrides, with the click's side once the first click gave one.
func parameters() -> Dictionary:
	var out := _overrides.duplicate()
	if _side_from_click and _click_side != 0.0:
		out["side"] = _click_side
	return out


## The side of the track the first click landed on (1 left, -1 right), or 0 before it.
func click_side() -> float:
	return _click_side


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
		Step.EDIT:
			return tr("Structure %s: change its range or its parameters, then Apply. Esc cancels.") % _family_name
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
static func nearest_on_track(stations: PackedFloat64Array, positions: PackedVector3Array, origin: Vector3, direction: Vector3) -> Vector2:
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


## The side of the track the ray from `origin` along the unit `direction` passes at `station` (T-257): 1 when it passes left of the
## track's direction there, -1 right, 0 when it passes over the axis. The track is its rows `stations` and `positions` (Godot axes: the
## left of a direction `t` is up × `t`).
static func side_of(stations: PackedFloat64Array, positions: PackedVector3Array, station: float, origin: Vector3, direction: Vector3) -> float:
	if positions.size() < 2 or is_nan(station):
		return 0.0
	var i := clampi(stations.bsearch(station), 1, positions.size() - 1)
	var a := positions[i - 1]
	var b := positions[i]
	var span := float(stations[i]) - float(stations[i - 1])
	var point := a.lerp(b, clampf((station - float(stations[i - 1])) / span, 0.0, 1.0) if span > 0.0 else 0.0)
	var along := (point - origin).dot(direction)
	var nearest := origin + direction * along
	var left := Vector3.UP.cross((b - a).normalized())
	var across := (nearest - point).dot(left)
	if absf(across) < 1e-6:
		return 0.0
	return 1.0 if across > 0.0 else -1.0


## What lies under the screen point `screen`: `Vector2(station, side)`, the whole-metre station and the side of the track there
## ([method side_of]), or `Vector2(NAN, 0)` when the pointer is not over the track.
func pick_at(screen: Vector2) -> Vector2:
	var cam: Camera3D = _camera_source.call() if _camera_source.is_valid() else null
	if cam == null or _table == null:
		return Vector2(NAN, 0.0)
	# The table's positions are base-relative, so the ray's origin is taken to the base point first (T-233, Part B).
	var origin := Origin.render_to_base_vector(cam.project_ray_origin(screen))
	var direction := cam.project_ray_normal(screen)
	var found := nearest_on_track(_table.stations(), _table.positions(), origin, direction)
	var viewport_h := maxf(float(cam.get_viewport().get_visible_rect().size.y), 1.0)
	var per_pixel := 2.0 * tan(deg_to_rad(cam.fov) * 0.5) / viewport_h
	if is_nan(found.x) or found.y > PICK_PX * per_pixel:
		return Vector2(NAN, 0.0)
	var side := side_of(_table.stations(), _table.positions(), found.x, origin, direction)
	return Vector2(clampf(snap(found.x), _table.station_start(), _table.station_end()), side)


## The whole-metre station under the screen point `screen`, or NAN when the pointer is not over the track.
func station_at(screen: Vector2) -> float:
	return _on_table(pick_at(screen).x)


## A picked station in 64 bits: a `Vector2` rounds the track's own end by up to 16 mm, which the backend refuses as beyond it (F464).
func _on_table(picked: float) -> float:
	if is_nan(picked) or _table == null:
		return picked
	for end: float in [_table.station_start(), _table.station_end()]:
		if absf(picked - end) < 0.04:
			return end
	return picked


## The pointer is over the track at `station`: between the clicks, the ghost follows it.
func hover_station(station: float) -> void:
	if _step != Step.END or is_nan(station):
		return
	_end = station
	_pending_from = minf(_start, station)
	_pending_to = maxf(_start, station)
	if not _preview_busy:
		await _run_previews()


## A click on the track at `station`, on its `side` (1 left, -1 right, 0 on the axis): the first is the start, and gives a wall left
## to the click its side; the second is the end, which places the structure.
func click_station(station: float, side := 0.0) -> IpcEnvelope:
	if is_nan(station):
		return null
	match _step:
		Step.START:
			_start = station
			if side != 0.0:
				_click_side = side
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
	var chosen := parameters()
	if not chosen.is_empty():
		params["parameters"] = chosen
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
	while not is_nan(_pending_from) and (_step == Step.END or _step == Step.EDIT):
		var s_from := _pending_from
		var s_to := _pending_to
		_pending_from = NAN
		_pending_to = NAN
		_seq = Backend.next_preview_seq()
		var params := {"alignment_id": _design_id, "family": _family, "s_from": s_from, "s_to": s_to, "seq": _seq}
		var chosen := parameters()
		if not chosen.is_empty():
			params["parameters"] = chosen
		var envelope: IpcEnvelope = await _request.call("structure.preview", params)
		if not is_instance_valid(self) or not (_step == Step.END or _step == Step.EDIT):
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
	if _step == Step.EDIT:
		var escape := event as InputEventKey
		if escape != null and escape.pressed and not escape.echo and escape.keycode == KEY_ESCAPE:
			get_viewport().set_input_as_handled()
			cancel()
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
	var picked := pick_at(button.position)
	if is_nan(picked.x):
		return
	get_viewport().set_input_as_handled()
	click_station(_on_table(picked.x), picked.y)


func _process(_delta: float) -> void:
	if not _marker.visible:
		return
	var cam: Camera3D = _camera_source.call() if _camera_source.is_valid() else null
	if cam == null:
		return
	var distance := cam.global_position.distance_to(_marker.global_position)
	var viewport_h := maxf(float(cam.get_viewport().get_visible_rect().size.y), 1.0)
	_marker.scale = Vector3.ONE * MARKER_PX * distance * 2.0 * tan(deg_to_rad(cam.fov) * 0.5) / viewport_h

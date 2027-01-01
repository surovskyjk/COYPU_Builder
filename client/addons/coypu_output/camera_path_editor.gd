class_name CameraPathEditor
extends VBoxContainer
## The camera paths of the active variant (T-235 Part B; ADR 0025 §4), in the Output mode's Video tab: the list, a timeline with the
## path's keyframes and a playhead, "Add keyframe" from the current view, and a preview.
##
## A path is a variant entity the backend keeps (`camera_path.create`, `.set`, `.delete`, `.list`); every change is one history entry.
## Three kinds are made here: a fly-through from the current view (`keyframes`), a ride along the track (`along_track`, on the alignment
## the playback shows, from its lead station) and a ride with the run (`follow_run`, the bound run from its clock, in the cab).
##
## The preview never evaluates the spline: it asks for the baked table (`camera_path.bake`) and poses its camera on the row nearest the
## playhead, through [method Origin.local_of] ([method VideoWriter.PathTable.pose_camera]). While it runs, the view shows that camera and
## its streaming follows it ([member _use_camera]).

## The path chosen in the list changed: its id, or "" for none.
signal path_selected(path_id: String)

const PREVIEW_FPS := 30
## A keyframe added after the last one is this much later.
const KEYFRAME_STEP_S := 5.0
## Keyframes closer than this to the playhead count as at it.
const KEYFRAME_SNAP_S := 0.05
const RIDE_LENGTH_M := 1000.0
const RIDE_SPEED_MPS := 20.0
const FOLLOW_SPAN_S := 30.0
const REQUEST_TIMEOUT_S := 60.0

var _request := Callable()
## `() -> Camera3D`: the camera the view draws from, for "Add keyframe" and a new fly-through.
var _camera_source := Callable()
## `(camera: Camera3D) -> void`: the view shows `camera` and streams around it; null gives the view its own camera back.
var _use_camera := Callable()
## `() -> PlaybackController`, for a ride along the track or with the run.
var _playback_source := Callable()
var _paths: Array[Dictionary] = []
var _selected := ""
var _playhead_s := 0.0
var _table: VideoWriter.PathTable
var _preview_camera: Camera3D
var _previewing := false

var _list := ItemList.new()
var _name := LineEdit.new()
var _timeline := PathTimeline.new()
var _time_label := Label.new()
var _new_menu := MenuButton.new()
var _add_key := Button.new()
var _remove_key := Button.new()
var _preview := CheckButton.new()
var _delete := Button.new()
var _status := Label.new()


func _init() -> void:
	name = "CameraPathEditor"
	add_theme_constant_override(&"separation", 4)
	_build()


func _exit_tree() -> void:
	stop_preview()


## Wires the editor to the view's camera, how the view takes another camera, and the playback.
func setup(camera_source: Callable, use_camera: Callable = Callable(), playback_source: Callable = Callable()) -> void:
	_camera_source = camera_source
	_use_camera = use_camera
	_playback_source = playback_source


## Test seam: `(method, params, timeout) -> IpcEnvelope` in place of [method Backend.request].
func set_request_override(request: Callable) -> void:
	_request = request


func paths() -> Array[Dictionary]:
	return _paths.duplicate(true)


func selected_id() -> String:
	return _selected


## The entry of the chosen path (`{id, name, kind, duration_s, spec}`), or `{}`.
func selected_entry() -> Dictionary:
	for entry in _paths:
		if String(entry.get("id", "")) == _selected:
			return entry
	return {}


func playhead() -> float:
	return _playhead_s


func preview_camera() -> Camera3D:
	return _preview_camera


func is_previewing() -> bool:
	return _previewing


## The baked table the preview shows, or null.
func table() -> VideoWriter.PathTable:
	return _table


## Coroutine. Reads the paths of the active variant again; the choice stays when the path does. Returns false on a failed read.
func refresh() -> bool:
	var envelope := await _call("camera_path.list", {})
	if envelope.type != "res":
		_show_error(envelope.error)
		return false
	_paths.clear()
	for entry: Dictionary in envelope.result.get("paths", []):
		_paths.append(entry)
	var keep := _selected
	_list.clear()
	_selected = ""
	for entry in _paths:
		var index := _list.add_item(_title(entry))
		_list.set_item_metadata(index, String(entry["id"]))
		if String(entry["id"]) == keep:
			_list.select(index)
			_selected = keep
	if _selected != keep:
		stop_preview()
	_sync()
	return true


## Chooses the path `path_id` ("" for none) and shows its keyframes; the preview, if on, shows the new path.
func select(path_id: String) -> void:
	if path_id == _selected:
		return
	_selected = path_id
	_list.deselect_all()
	for index in _list.item_count:
		if String(_list.get_item_metadata(index)) == path_id:
			_list.select(index)
	_playhead_s = 0.0
	_table = null
	_sync()
	path_selected.emit(path_id)
	if _previewing:
		await start_preview()


## Coroutine. A new fly-through from the current view: two keyframes at it, 0 s and [constant KEYFRAME_STEP_S] apart. Returns its id or "".
func create_from_view() -> String:
	var camera := _view_camera()
	if camera == null:
		return ""
	var spec := {
		"name": _free_name(tr("Fly-through")), "kind": "keyframes",
		"keyframes": [keyframe_of(camera, 0.0), keyframe_of(camera, KEYFRAME_STEP_S)],
	}
	return await _create(spec)


## Coroutine. A new ride along the alignment the playback shows (else the first one), from its lead station (else its start), for
## [constant RIDE_LENGTH_M] at [constant RIDE_SPEED_MPS], 3 m over the track looking 50 m ahead. Returns its id or "".
func create_along_track() -> String:
	var alignment := _ride_alignment()
	if alignment.is_empty():
		_status.text = tr("There is no alignment to ride along.")
		return ""
	var start := float(alignment.get("station_start", 0.0))
	var finish := float(alignment.get("station_end", start))
	var playback := _playback()
	if playback != null and playback.is_bound() and playback.alignment_id() == String(alignment["alignment_id"]):
		start = clampf(playback.lead_station(), start, finish)
	var s_to := minf(start + RIDE_LENGTH_M, finish)
	if s_to - start < 1.0:
		s_to = start
		start = maxf(float(alignment.get("station_start", 0.0)), finish - RIDE_LENGTH_M)
	var spec := {
		"name": _free_name(tr("Along the track")), "kind": "along_track",
		"along_track": {"alignment_id": String(alignment["alignment_id"]), "s_from": start, "s_to": s_to, "speed_mps": RIDE_SPEED_MPS},
	}
	return await _create(spec)


## Coroutine. A new ride in the cab of the bound run, from its clock for [constant FOLLOW_SPAN_S]. Returns its id or "".
func create_following_run() -> String:
	var playback := _playback()
	if playback == null or not playback.is_bound() or playback.run_table() == null:
		_status.text = tr("Choose a run to follow first.")
		return ""
	# In a service plan the clock is the plan's (T-295), and the path keeps the run's own time.
	var run := playback.run_table()
	var length := run.end_s() - run.start_s()
	var t_from := clampf(playback.time() - run.start_s(), 0.0, length)
	var t_to := minf(t_from + FOLLOW_SPAN_S, length)
	if t_to - t_from < 1.0:
		t_from = maxf(0.0, t_to - FOLLOW_SPAN_S)
	var spec := {
		"name": _free_name(tr("In the cab")), "kind": "follow_run",
		"follow_run": {"run_id": playback.run_table().run_id(), "view": "cab", "t_from": t_from, "t_to": t_to},
	}
	return await _create(spec)


## Coroutine. Adds a keyframe from the current view to the chosen fly-through: at the playhead, or [constant KEYFRAME_STEP_S] after the
## last keyframe when the playhead is at one or at 0 s. Returns whether the path changed.
func add_keyframe_from_view() -> bool:
	var entry := selected_entry()
	var camera := _view_camera()
	if entry.is_empty() or String(entry.get("kind", "")) != "keyframes" or camera == null:
		return false
	var spec: Dictionary = (entry["spec"] as Dictionary).duplicate(true)
	var keys: Array = spec.get("keyframes", [])
	var t := _playhead_s
	var last := float((keys.back() as Dictionary).get("t", 0.0)) if not keys.is_empty() else 0.0
	if t <= KEYFRAME_SNAP_S or keys.any(func(key: Dictionary) -> bool: return absf(float(key.get("t", 0.0)) - t) <= KEYFRAME_SNAP_S):
		t = last + KEYFRAME_STEP_S
	keys.append(keyframe_of(camera, t))
	keys.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["t"]) < float(b["t"]))
	spec["keyframes"] = keys
	spec.erase("duration_s")
	_playhead_s = t
	return await _set_spec(spec)


## Coroutine. Removes the keyframe nearest the playhead, keeping two. Returns whether the path changed.
func remove_keyframe() -> bool:
	var entry := selected_entry()
	if entry.is_empty() or String(entry.get("kind", "")) != "keyframes":
		return false
	var spec: Dictionary = (entry["spec"] as Dictionary).duplicate(true)
	var keys: Array = spec.get("keyframes", [])
	if keys.size() <= 2:
		_status.text = tr("A camera path keeps at least two keyframes.")
		return false
	var nearest := 0
	for index in keys.size():
		if absf(float(keys[index]["t"]) - _playhead_s) < absf(float(keys[nearest]["t"]) - _playhead_s):
			nearest = index
	keys.remove_at(nearest)
	if nearest == 0:
		var shift := float(keys[0]["t"])
		for key: Dictionary in keys:
			key["t"] = float(key["t"]) - shift
	spec["keyframes"] = keys
	spec.erase("duration_s")
	return await _set_spec(spec)


## Coroutine. Renames the chosen path.
func rename(new_name: String) -> bool:
	var entry := selected_entry()
	var text := new_name.strip_edges()
	if entry.is_empty() or text.is_empty() or text == String(entry.get("name", "")):
		return false
	var spec: Dictionary = (entry["spec"] as Dictionary).duplicate(true)
	spec["name"] = text
	return await _set_spec(spec)


## Coroutine. Deletes the chosen path.
func delete_selected() -> bool:
	if _selected.is_empty():
		return false
	var envelope := await _call("camera_path.delete", {"id": _selected})
	if envelope.type != "res":
		_show_error(envelope.error)
		return false
	stop_preview()
	_selected = ""
	await refresh()
	path_selected.emit("")
	return true


## Coroutine. Bakes the chosen path and shows the view from its row at the playhead. Returns false when there is nothing to show or the
## bake is refused (a missing source says so in the status line).
func start_preview() -> bool:
	if _selected.is_empty():
		return false
	var envelope := await _call("camera_path.bake", {"id": _selected, "fps": PREVIEW_FPS})
	if envelope.type != "res":
		_show_error(envelope.error)
		stop_preview()
		return false
	_table = VideoWriter.PathTable.from_envelope(envelope)
	if _preview_camera == null:
		_preview_camera = Camera3D.new()
		_preview_camera.name = "PathPreviewCamera"
		add_child(_preview_camera)
		var view := _view_camera()
		if view != null:
			_preview_camera.near = view.near
			_preview_camera.far = view.far
			_preview_camera.environment = view.environment
			_preview_camera.attributes = view.attributes
			_preview_camera.cull_mask = view.cull_mask
	_preview_camera.cull_mask = Car.mask_of(_preview_camera.cull_mask, VideoWriter.view_of(selected_entry().get("spec", {})) == VideoWriter.CAB_VIEW)
	_previewing = true
	_preview.set_pressed_no_signal(true)
	_timeline.set_duration(_table.duration_s)
	preview_at(_playhead_s)
	if _use_camera.is_valid():
		_use_camera.call(_preview_camera)
	return true


## Puts the preview camera on the row nearest `t` seconds and moves the playhead there.
func preview_at(t: float) -> void:
	_playhead_s = maxf(0.0, t)
	_timeline.set_playhead(_playhead_s)
	_time_label.text = Messages.fill(tr("{time} s"), {"time": Fmt.number(_playhead_s, 2)})
	if _table == null or _preview_camera == null or _table.frame_count <= 0:
		return
	_table.pose_camera(_preview_camera, _table.row_at(_playhead_s))


## Ends the preview; the view takes its own camera again.
func stop_preview() -> void:
	var was := _previewing
	_previewing = false
	_preview.set_pressed_no_signal(false)
	if was and _use_camera.is_valid():
		_use_camera.call(null)
	if _preview_camera != null:
		_preview_camera.queue_free()
		_preview_camera = null


## A keyframe of `camera`'s pose at `t` seconds (contract 5): its position (E, N, H), its heading clockwise from grid north, its pitch,
## its roll (positive lowers the right side) and its vertical field of view.
static func keyframe_of(camera: Camera3D, t: float) -> Dictionary:
	var position := Origin.from_render(camera.global_position)
	var basis := camera.global_transform.basis.orthonormalized()
	var forward_godot := -basis.z
	var right_godot := basis.x
	var forward := Vector3(forward_godot.x, -forward_godot.z, forward_godot.y)  # (E, N, H)
	var right := Vector3(right_godot.x, -right_godot.z, right_godot.y)
	var heading := rad_to_deg(atan2(forward.x, forward.y))
	var pitch := rad_to_deg(asin(clampf(forward.z, -1.0, 1.0)))
	var level_right := Vector3(forward.y, -forward.x, 0.0)
	if level_right.length() < 1e-9:
		level_right = Vector3(1.0, 0.0, 0.0)
	level_right = level_right.normalized()
	var level_up := level_right.cross(forward).normalized()
	var roll := rad_to_deg(atan2(-right.dot(level_up), right.dot(level_right)))
	return {
		"t": t, "position": [position[0], position[1], position[2]], "heading_deg": fposmod(heading, 360.0), "pitch_deg": pitch,
		"roll_deg": roll, "fov_deg": camera.fov,
	}


func _create(spec: Dictionary) -> String:
	var envelope := await _call("camera_path.create", {"spec": spec})
	if envelope.type != "res":
		_show_error(envelope.error)
		return ""
	var path_id := String(envelope.result.get("id", ""))
	await refresh()
	await select(path_id)
	_status.text = ""
	return path_id


func _set_spec(spec: Dictionary) -> bool:
	var envelope := await _call("camera_path.set", {"id": _selected, "spec": spec})
	if envelope.type != "res":
		_show_error(envelope.error)
		return false
	await refresh()
	_status.text = ""
	if _previewing:
		await start_preview()
	return true


func _call(method: String, params: Dictionary) -> IpcEnvelope:
	if _request.is_valid():
		return await _request.call(method, params, REQUEST_TIMEOUT_S)
	return await Backend.request(method, params, REQUEST_TIMEOUT_S)


func _view_camera() -> Camera3D:
	return _camera_source.call() as Camera3D if _camera_source.is_valid() else null


func _playback() -> PlaybackController:
	return _playback_source.call() as PlaybackController if _playback_source.is_valid() else null


func _ride_alignment() -> Dictionary:
	var playback := _playback()
	var wanted := playback.alignment_id() if playback != null and playback.is_bound() else ""
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == wanted:
			return entry
	return Session.alignments()[0] if not Session.alignments().is_empty() else {}


## `base`, or `base 2`, `base 3`… when a path has that name.
func _free_name(base: String) -> String:
	var taken := {}
	for entry in _paths:
		taken[String(entry.get("name", ""))] = true
	if not taken.has(base):
		return base
	var count := 2
	while taken.has("%s %d" % [base, count]):
		count += 1
	return "%s %d" % [base, count]


func _title(entry: Dictionary) -> String:
	return Messages.fill(tr("{name} ({duration} s)"), {"name": String(entry.get("name", "")), "duration": Fmt.number(float(entry.get("duration_s", 0.0)), 1)})


func _show_error(error: Dictionary) -> void:
	_status.text = Messages.of_error(error)


func _sync() -> void:
	var entry := selected_entry()
	var has := not entry.is_empty()
	var keyframes := has and String(entry.get("kind", "")) == "keyframes"
	_name.editable = has
	_name.text = String(entry.get("name", "")) if has else ""
	_add_key.disabled = not keyframes
	_remove_key.disabled = not keyframes
	_preview.disabled = not has
	_delete.disabled = not has
	var times: Array[float] = []
	if keyframes:
		for key: Dictionary in (entry["spec"] as Dictionary).get("keyframes", []):
			times.append(float(key.get("t", 0.0)))
	_timeline.set_keys(times)
	_timeline.set_duration(float(entry.get("duration_s", 0.0)) if has else 0.0)
	_timeline.set_playhead(_playhead_s)


func _build() -> void:
	_list.name = "Paths"
	_list.custom_minimum_size = Vector2(0.0, 84.0)
	_list.tooltip_text = tr("The camera paths of the active variant.")
	_list.item_selected.connect(func(index: int) -> void: select(String(_list.get_item_metadata(index))))
	add_child(_list)

	var row := HBoxContainer.new()
	row.name = "PathRow"
	_new_menu.name = "NewPath"
	_new_menu.text = tr("New", "camera path")
	_new_menu.flat = false
	_new_menu.tooltip_text = tr("Make a camera path.")
	var popup := _new_menu.get_popup()
	popup.add_item(tr("Fly-through from the view"), 0)
	popup.add_item(tr("Along the track"), 1)
	popup.add_item(tr("With the run, in the cab"), 2)
	popup.id_pressed.connect(_on_new)
	row.add_child(_new_menu)
	_name.name = "PathName"
	_name.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_name.placeholder_text = tr("Name")
	_name.text_submitted.connect(func(text: String) -> void: rename(text))
	row.add_child(_name)
	_delete.name = "DeletePath"
	_delete.text = tr("Delete")
	_delete.tooltip_text = tr("Delete the camera path.")
	_delete.pressed.connect(func() -> void: delete_selected())
	row.add_child(_delete)
	add_child(row)

	_timeline.name = "Timeline"
	_timeline.custom_minimum_size = Vector2(0.0, 26.0)
	_timeline.tooltip_text = tr("The path's time. Click to move the playhead; the marks are its keyframes.")
	_timeline.scrubbed.connect(func(t: float) -> void: preview_at(t))
	add_child(_timeline)

	var keys := HBoxContainer.new()
	keys.name = "KeyRow"
	_add_key.name = "AddKeyframe"
	_add_key.text = tr("Add keyframe")
	_add_key.tooltip_text = tr("Add a keyframe at the playhead from the current view.")
	_add_key.pressed.connect(func() -> void: add_keyframe_from_view())
	keys.add_child(_add_key)
	_remove_key.name = "RemoveKeyframe"
	_remove_key.text = tr("Remove")
	_remove_key.tooltip_text = tr("Remove the keyframe nearest the playhead.")
	_remove_key.pressed.connect(func() -> void: remove_keyframe())
	keys.add_child(_remove_key)
	_time_label.name = "Time"
	_time_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_time_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	keys.add_child(_time_label)
	add_child(keys)

	_preview.name = "Preview"
	_preview.text = tr("Preview")
	_preview.tooltip_text = tr("Show the view from the camera path at the playhead.")
	_preview.toggled.connect(func(on: bool) -> void:
		if on:
			start_preview()
		else:
			stop_preview())
	add_child(_preview)
	_status.name = "PathStatus"
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_status)
	_sync()


func _on_new(id: int) -> void:
	match id:
		0:
			await create_from_view()
		1:
			await create_along_track()
		2:
			await create_following_run()


## The path's timeline: a bar over its duration with a mark per keyframe and the playhead. A click or a drag moves the playhead.
class PathTimeline:
	extends Control

	signal scrubbed(t: float)

	var _duration := 0.0
	var _keys: Array[float] = []
	var _playhead := 0.0

	func _init() -> void:
		mouse_filter = Control.MOUSE_FILTER_STOP

	func set_duration(seconds: float) -> void:
		_duration = maxf(0.0, seconds)
		queue_redraw()

	func set_keys(times: Array[float]) -> void:
		_keys = times.duplicate()
		queue_redraw()

	func set_playhead(t: float) -> void:
		_playhead = t
		queue_redraw()

	func duration() -> float:
		return _duration

	func keys() -> Array[float]:
		return _keys.duplicate()

	func time_at(x: float) -> float:
		if size.x <= 0.0 or _duration <= 0.0:
			return 0.0
		return clampf(x / size.x, 0.0, 1.0) * _duration

	func _gui_input(event: InputEvent) -> void:
		var press := event is InputEventMouseButton and (event as InputEventMouseButton).button_index == MOUSE_BUTTON_LEFT \
				and (event as InputEventMouseButton).pressed
		var drag := event is InputEventMouseMotion and ((event as InputEventMouseMotion).button_mask & MOUSE_BUTTON_MASK_LEFT) != 0
		if press or drag:
			scrubbed.emit(time_at((event as InputEventMouse).position.x))
			accept_event()

	func _draw() -> void:
		var bar := Rect2(Vector2(0.0, size.y * 0.35), Vector2(size.x, size.y * 0.3))
		draw_rect(bar, Color(get_theme_color(&"font_color", &"Label"), 0.18))
		if _duration <= 0.0:
			return
		for t in _keys:
			var x := clampf(t / _duration, 0.0, 1.0) * size.x
			draw_rect(Rect2(Vector2(x - 2.0, size.y * 0.2), Vector2(4.0, size.y * 0.6)), ThemeText.colour(self, ThemeText.WARNING))
		var head := clampf(_playhead / _duration, 0.0, 1.0) * size.x
		draw_line(Vector2(head, 0.0), Vector2(head, size.y), get_theme_color(&"checkbox_checked_color", &"CheckBox"), 2.0)

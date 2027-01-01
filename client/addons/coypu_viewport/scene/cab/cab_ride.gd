class_name CabRide
extends Node3D
## Draws the train from the inside while a camera is in it (T-327): it finds the car the view's camera is in, has that car and its neighbours show
## their inside, and in the leading cab keeps the desk alive: its displays, levers, wipers and keys.
##
## The displays are one sheet in a small viewport, drawn anew at most five times a second and only while the cab shows. The permitted speeds are
## asked for ([PermittedSpeeds]) when a run is bound and when the project's speeds may have changed, never from a frame (ADR 0007). The gradients are
## those of the track as it is now ([DrivenLine]), as on the map's card; everything else is the run's.
##
## In the group [constant ViewClearance.COVER_GROUP] it says what of the view the desk and the walls take up, so that no name is written over them.

const REDRAW_S := 0.2
const FULL_BEAM := 1.7
const _NAME_ABOVE_M := 0.055
## The speeds are asked for this long after the last change.
const _SETTLE_S := 0.3
## The desk and the walls are looked for with rays through the corners of so many cells of the view, and no farther than a car is long.
const _COVER_CELLS := Vector2i(24, 15)
const _COVER_REACH_M := 40.0
## The same view of the cab: its eye and its axes have moved by less.
const _COVER_STILL := 2e-3

## A switch was pressed, by the mouse or by a controller.
signal pressed(id: StringName)

var switches := CabSwitches.new()
var _trainset: TrainsetNode
var _playback: PlaybackController
var _line: AlignmentTable  # the one the train was bound with
var _track := DrivenLine.new()
var _camera := Callable()
var _in_cab := Callable()
var _by_mouse := Callable()
var _speeds := PermittedSpeeds.new()
var _asked := 0
var _to_build: Array[Callable] = []
var _view: SubViewport
var _sheet: CabSheet
var _name: Label3D
var _until_redraw := 0.0
var _shown := -1
var _cab_shown := false
var _riding := false
var _readings := CabReadings.EMPTY.duplicate(true)
var _cover: Array[Rect2] = []
var _cover_of := []  # the cab's model, the camera in the car's axes, its projection and the view's size


func _init() -> void:
	name = "CabRide"
	# After the playback has posed the train and the cameras have moved.
	process_priority = 1001
	add_to_group(ViewClearance.COVER_GROUP)
	_view = SubViewport.new()
	_view.name = "Desk"
	_view.size = CabSheet.SIZE
	_view.disable_3d = true
	_view.render_target_update_mode = SubViewport.UPDATE_DISABLED
	add_child(_view)
	add_child(_speeds)
	_sheet = CabSheet.new()
	_sheet.switches = switches
	_view.add_child(_sheet)
	_name = Label3D.new()
	_name.name = "SwitchName"
	_name.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_name.no_depth_test = true
	_name.shaded = false
	_name.fixed_size = false
	_name.font_size = 48
	_name.outline_size = 14
	_name.pixel_size = 0.00042
	_name.modulate = Color(1, 1, 1)
	_name.outline_modulate = Color(0.02, 0.05, 0.08, 0.95)
	_name.visible = false
	add_child(_name)
	switches.changed.connect(_on_switch_changed)


## `camera` gives the camera the view is drawn from, `in_cab` whether it rides in the driver's seat, `by_mouse` whether the mouse works the desk
## (not while the headset is on), and `request` asks the backend.
func setup(camera: Callable, in_cab: Callable, by_mouse: Callable, request: Callable) -> void:
	_camera = camera
	_in_cab = in_cab
	_by_mouse = by_mouse
	_speeds.set_request_override(request)
	EventBus.runs_changed.connect(_on_speeds_maybe_changed)
	EventBus.alignments_changed.connect(_on_speeds_maybe_changed)
	Backend.document_changed.connect(func(_change: Dictionary) -> void: _on_speeds_maybe_changed())
	EventBus.project_changed.connect(_on_project_changed)


## Binds the desk to the train of `trainset`, whose run `playback` plays on `line`.
func bind(trainset: TrainsetNode, playback: PlaybackController, line: AlignmentTable) -> void:
	_leave()
	_trainset = trainset
	_playback = playback
	_line = line
	_set_lamps()
	_to_build = _parts_of(trainset, _is_by_mouse())
	_ask_for_speeds()


## The models of the cars of the project before are let go. The cars that stay keep theirs, and what their insides need is built again a part at a time.
func _on_project_changed() -> void:
	CabKit.forget_all()
	VehicleModel.forget_all()
	VehicleRunningGear.forget_all()
	_to_build = _parts_of(_trainset, _is_by_mouse()) if _has_train() else ([] as Array[Callable])


## What the insides of a train need built, each kind of car once. It is built one part a frame after the train came, so that entering the cab, which in VR
## must not halt the picture, finds it ready. `with_cover` is for the desktop, whose names in the view keep off the cab ([method view_cover]).
static func _parts_of(trainset: TrainsetNode, with_cover: bool) -> Array[Callable]:
	var out: Array[Callable] = []
	var seen := {}
	for i in trainset.car_count() if trainset != null else 0:
		var spec := trainset.car(i).spec()
		var key := VehicleModel.key_of(spec)
		if seen.has(key):
			continue
		seen[key] = true
		out.append(func() -> void: CabKit.of(spec))
		out.append(func() -> void: CabKit.build_part(spec, false))
		if i == 0:
			out.append(func() -> void: CabKit.build_part(spec, true))
			if with_cover:
				out.append(func() -> void: CabKit.build_cover(spec))
	return out


func readings() -> Dictionary:
	return _readings


func sheet() -> CabSheet:
	return _sheet


## The leading car's cab while it is drawn, or null.
func cab() -> CabInterior:
	return _trainset.car(0).cab() if _cab_shown and _has_train() else null


func _is_by_mouse() -> bool:
	return _by_mouse.is_valid() and bool(_by_mouse.call())


func _has_train() -> bool:
	return _trainset != null and is_instance_valid(_trainset) and _trainset.car_count() > 0


# --- the permitted speeds ------------------------------------------------------------------------------------------------


func _on_speeds_maybe_changed() -> void:
	_ask_for_speeds(_SETTLE_S)


## Coroutine. Has the speeds of the bound run's track read after `wait_s`. A later change overtakes it, so a row of edits asks once.
func _ask_for_speeds(wait_s := 0.0) -> void:
	_asked += 1
	var asked := _asked
	if wait_s > 0.0:
		if not is_inside_tree():
			return
		await get_tree().create_timer(wait_s).timeout
		if not is_instance_valid(self) or asked != _asked:
			return
	if _has_train() and is_instance_valid(_playback) and _playback.is_bound() and not PermittedSpeeds.run_tier(_playback.run_table().run_id(), _playback.alignment_id()).is_empty():
		_speeds.want(_playback.alignment_id())


## The permitted speeds the project has read so far for the desk.
func speeds() -> PermittedSpeeds:
	return _speeds


# --- each frame --------------------------------------------------------------------------------------------------------


func _process(delta: float) -> void:
	if not _has_train():
		if _shown >= 0:
			_leave()
		return
	advance(delta)


## One frame's work; the tests and the captures call it themselves.
func advance(delta: float) -> void:
	if not _to_build.is_empty():
		(_to_build.pop_front() as Callable).call()
	_riding = _in_cab.is_valid() and bool(_in_cab.call())
	var at := _car_of_view()
	if at != _shown:
		_show_round(at)
	if not _cab_shown:
		return
	var lead := _trainset.car(0).cab()
	lead.advance(delta)
	if lead.pointed() != &"":
		# The train runs on under a pointer that rests.
		_place_name(lead, lead.pointed())
	_until_redraw -= delta
	if _until_redraw <= 0.0:
		_until_redraw = REDRAW_S
		_refresh(lead)


## The index of the car whose inside the view's camera shows, or −1. Riding in a leading car without a front cab shows none: there is no driver's seat, and
## the whole train is left out (T-161). So it is for a camera that leaves the insides out, as a camera path's in the cab does.
func _car_of_view() -> int:
	if _riding:
		return 0 if _trainset.car(0).cab_layout() != null else -1
	var camera := _camera.call() as Camera3D if _camera.is_valid() else null
	if camera == null or not camera.is_inside_tree() or camera.cull_mask & Car.INSIDE_LAYER == 0:
		return -1
	var eye := camera.global_position
	for i in _trainset.car_count():
		if _trainset.car(i).holds(eye):
			return i
	return -1


## Shows the inside of car `at` and of the cars beside it, and the outside of every other.
func _show_round(at: int) -> void:
	_shown = at
	for i in _trainset.car_count():
		var car := _trainset.car(i)
		car.show_inside(at >= 0 and absi(i - at) <= 1)
	var lead := _trainset.car(0)
	_cab_shown = lead.is_inside_shown() and lead.cab() != null
	# The cars behind a cab that is drawn are seen from it; a cab view without one still leaves the whole train out (T-161).
	for i in _trainset.car_count():
		_trainset.car(i).show_to_cab(_cab_shown and i > 0)
	_view.render_target_update_mode = SubViewport.UPDATE_DISABLED
	_until_redraw = 0.0
	if _cab_shown:
		lead.cab().set_switches(switches)
		_dress(lead.cab())
	else:
		point_at_nothing()


func _leave() -> void:
	if _has_train():
		_show_round(-1)
	_shown = -1
	_cab_shown = false
	_name.visible = false
	_view.render_target_update_mode = SubViewport.UPDATE_DISABLED


func _refresh(lead: CabInterior) -> void:
	var run := _playback.run_table() if _playback != null and is_instance_valid(_playback) and _playback.is_bound() else null
	var stops: Array[Dictionary] = _playback.stop_times() if run != null else ([] as Array[Dictionary])
	var id := _playback.alignment_id() if run != null else ""
	var permitted := _speeds.profile(id, PermittedSpeeds.run_tier(run.run_id(), id)) if run != null else {}
	if run != null:
		_track.look(id, run.run_id(), _line)
	_readings = CabReadings.read(run, _track.table, stops, _playback.time() if run != null else 0.0, permitted)
	if run != null:
		_readings["judged"] = PermittedSpeeds.judges(run.run_id(), id)
		_readings["run_is_old"] = _track.run_is_old
		_readings["plan_clock"] = _playback.plan() != null
		_readings["train"] = _playback.trainset_name()
	lead.show_readings(_readings, _curvature())
	show_on_desk(_readings)


## Draws `readings` on the desk's sheet once.
func show_on_desk(values: Dictionary) -> void:
	_sheet.readings = values
	_sheet.queue_redraw()
	_view.render_target_update_mode = SubViewport.UPDATE_ONCE


func _curvature() -> float:
	if _line == null or _playback == null or not _playback.is_bound() or not is_finite(float(_readings["station_m"])):
		return 0.0
	return _line.sample(float(_readings["station_m"])).curvature * (1.0 if _playback.run_table().direction() >= 0 else -1.0)


# --- what the cab takes up of the view ---------------------------------------------------------------------------------


## The height of the desk's highest place in the view between `from` and `to`, shares of the view's width; a share of its height from the top, INF
## where no desk is.
func desk_top(from: float, to: float) -> float:
	var lead := cab()
	var camera := _camera.call() as Camera3D if _camera.is_valid() else null
	if lead == null or camera == null:
		return INF
	var into := Projection(camera.global_transform.affine_inverse() * lead.global_transform)
	var clip := camera.get_camera_projection() * into
	var top := INF
	for line in lead.model().top_lines:
		for i in line.size() - 1:
			var a := clip * Vector4(line[i].x, line[i].y, line[i].z, 1.0)
			var b := clip * Vector4(line[i + 1].x, line[i + 1].y, line[i + 1].z, 1.0)
			if maxf(a.w, b.w) <= camera.near:
				continue
			if a.w < camera.near:
				a = a.lerp(b, (camera.near - a.w) / (b.w - a.w))
			elif b.w < camera.near:
				b = b.lerp(a, (camera.near - b.w) / (a.w - b.w))
			var left := Vector2(a.x / a.w * 0.5 + 0.5, 0.5 - a.y / a.w * 0.5)
			var right := Vector2(b.x / b.w * 0.5 + 0.5, 0.5 - b.y / b.w * 0.5)
			if left.x > right.x:
				var other := left
				left = right
				right = other
			if right.x < from or left.x > to:
				continue
			var span := maxf(right.x - left.x, 1e-9)
			for x: float in [maxf(from, left.x), minf(to, right.x)]:
				top = minf(top, lerpf(left.y, right.y, (x - left.x) / span))
	return top


## The parts of the desktop's view that the desk and the walls take up, in its pixels: whole cells of a grid, each with a corner that does not look out
## through a window. They stay the same while the train runs, so they are looked for again only when the user looks round. In VR there is no such view.
func view_cover() -> Array[Rect2]:
	var lead := cab()
	var camera := _camera.call() as Camera3D if lead != null and _camera.is_valid() else null
	if camera == null or camera is XRCamera3D or not camera.is_inside_tree():
		return []
	var eye := lead.global_transform.affine_inverse() * camera.global_transform
	var of := [lead.model(), eye, camera.get_camera_projection(), camera.get_viewport().get_visible_rect().size]
	if _cover_of.is_empty() or of[0] != _cover_of[0] or of[2] != _cover_of[2] or of[3] != _cover_of[3] or not _is_still(eye, _cover_of[1]):
		_cover_of = of
		_cover = _find_cover(CabKit.of(_trainset.car(0).spec()).solid(), eye, of[2], of[3])
	return _cover


static func _is_still(a: Transform3D, b: Transform3D) -> bool:
	return a.origin.distance_to(b.origin) < _COVER_STILL and a.basis.z.distance_to(b.basis.z) < _COVER_STILL and a.basis.x.distance_to(b.basis.x) < _COVER_STILL


static func _find_cover(solid: TriangleMesh, eye: Transform3D, projection: Projection, view: Vector2) -> Array[Rect2]:
	var across := _COVER_CELLS.x + 1
	var hits := PackedByteArray()
	for j in _COVER_CELLS.y + 1:
		for i in across:
			var way := eye.basis * Vector3((2.0 * i / _COVER_CELLS.x - 1.0) / projection.x.x, (1.0 - 2.0 * j / _COVER_CELLS.y) / projection.y.y, -1.0).normalized()
			hits.append(0 if solid.intersect_segment(eye.origin, eye.origin + way * _COVER_REACH_M).is_empty() else 1)
	var cell := view / Vector2(_COVER_CELLS)
	var out: Array[Rect2] = []
	var above := {}  # the runs of the row before: Vector2i(first, last) -> its rectangle in `out`
	for j in _COVER_CELLS.y:
		var row := {}
		var first := -1
		for i in across:
			var at := j * across + i
			var taken := i < _COVER_CELLS.x and (hits[at] | hits[at + 1] | hits[at + across] | hits[at + across + 1]) == 1
			if taken and first < 0:
				first = i
			elif not taken and first >= 0:
				var run := Vector2i(first, i)
				if above.has(run):
					out[above[run]].size.y += cell.y
					row[run] = above[run]
				else:
					row[run] = out.size()
					out.append(Rect2(Vector2(first, j) * cell, Vector2(i - first, 1) * cell))
				first = -1
		above = row
	return out


# --- the switches ----------------------------------------------------------------------------------------------------


func _dress(lead: CabInterior) -> void:
	_trainset.car(0).set_cab_light(float(switches.position(CabSwitches.CAB_LIGHT)))
	CabMaterials.set_desk(_view.get_texture(), switches.brightness(), float(switches.position(CabSwitches.CAB_LIGHT)), lead.model().lamp_at)


func _set_lamps() -> void:
	if _has_train():
		_trainset.car(0).set_lamp_level([0.0, 1.0, FULL_BEAM][switches.position(CabSwitches.HEADLIGHTS)])


func _on_switch_changed(id: StringName) -> void:
	if id == CabSwitches.HEADLIGHTS:
		_set_lamps()
	var lead := cab()
	if lead != null:
		_dress(lead)
		_until_redraw = 0.0
		if lead.pointed() == id:
			_write_name(lead, id)


## The switch a ray in the scene's own space meets first, or an empty name.
func control_on(from: Vector3, direction: Vector3) -> StringName:
	return StringName(hit_on(from, direction).get("id", &""))


## The first switch on the ray as `{id, distance}`, or an empty dictionary.
func hit_on(from: Vector3, direction: Vector3) -> Dictionary:
	var lead := cab()
	if lead == null:
		return {}
	var into := lead.global_transform.affine_inverse()
	return lead.hit(into * from, into.basis * direction)


## Marks the switch the ray meets and writes its name over it. True when there is one.
func point(from: Vector3, direction: Vector3) -> bool:
	var id := control_on(from, direction)
	var lead := cab()
	if lead == null:
		return false
	if id != lead.pointed():
		lead.point_at(id)
		_name.visible = id != &""
		if id != &"":
			_write_name(lead, id)
	elif id != &"":
		_place_name(lead, id)
	return id != &""


## The switch the ray is on, or an empty name.
func pointed() -> StringName:
	var lead := cab()
	return lead.pointed() if lead != null else &""


func point_at_nothing() -> void:
	_name.visible = false
	if _has_train() and _trainset.car(0).cab() != null:
		_trainset.car(0).cab().point_at(&"")


## Presses the switch the ray meets. True when there is one.
func press(from: Vector3, direction: Vector3) -> bool:
	var id := control_on(from, direction)
	if id == &"":
		return false
	cab().push(id)
	switches.press(id)
	pressed.emit(id)
	return true


func _write_name(lead: CabInterior, id: StringName) -> void:
	_name.text = TranslationServer.translate("%s: %s", "cab") % [CabSwitches.label(id), switches.state_text(id)]
	_place_name(lead, id)


func _place_name(lead: CabInterior, id: StringName) -> void:
	_name.global_position = lead.global_transform * (lead.model().keys[id].origin + Vector3(0, _NAME_ABOVE_M, 0))


func _input(event: InputEvent) -> void:
	if not event is InputEventMouse or not _cab_shown or not _riding or not _is_by_mouse():
		return
	var camera := _camera.call() as Camera3D
	if camera == null:
		return
	var at := (event as InputEventMouse).position
	var from := camera.project_ray_origin(at)
	var along := camera.project_ray_normal(at)
	if event is InputEventMouseMotion:
		point(from, along)
	elif event is InputEventMouseButton and event.is_pressed() and (event as InputEventMouseButton).button_index == MOUSE_BUTTON_LEFT and press(from, along):
		get_viewport().set_input_as_handled()

class_name CabRide
extends Node3D
## Draws the train from the inside while a camera is in it (T-327): it finds the car the view's camera is in, has that car and its neighbours show
## their inside, and in the leading cab keeps the desk alive: its displays, levers, wipers and keys.
##
## The displays are one sheet in a small viewport, drawn anew at most five times a second and only while the cab shows. The permitted speeds are
## read from the project (`speeds.get`, and `design.get` for the line speed, which no permitted speed is above) when a run is bound and when the project's speeds may have changed, never from a frame (ADR 0007).

const REDRAW_S := 0.2
const FULL_BEAM := 1.7
const _NAME_ABOVE_M := 0.055
const SPEEDS_METHOD := "speeds.get"
const DESIGN_METHOD := "design.get"
## The speeds are asked for this long after the last change, and again this long after a refusal, so many times in all.
const _SETTLE_S := 0.3
const _AGAIN_S := 2.0
const _TRIES := 4

## A switch was pressed, by the mouse or by a controller.
signal pressed(id: StringName)

var switches := CabSwitches.new()
var _trainset: TrainsetNode
var _playback: PlaybackController
var _line: AlignmentTable
var _camera := Callable()
var _in_cab := Callable()
var _by_mouse := Callable()
var _request := Callable()
var _permitted: Dictionary = {}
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


func _init() -> void:
	name = "CabRide"
	# After the playback has posed the train and the cameras have moved.
	process_priority = 1001
	_view = SubViewport.new()
	_view.name = "Desk"
	_view.size = CabSheet.SIZE
	_view.disable_3d = true
	_view.render_target_update_mode = SubViewport.UPDATE_DISABLED
	add_child(_view)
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
	_request = request
	EventBus.runs_changed.connect(_on_speeds_maybe_changed)
	EventBus.alignments_changed.connect(_on_speeds_maybe_changed)
	Backend.document_changed.connect(func(_change: Dictionary) -> void: _on_speeds_maybe_changed())


## Binds the desk to the train of `trainset`, whose run `playback` plays on `line`.
func bind(trainset: TrainsetNode, playback: PlaybackController, line: AlignmentTable) -> void:
	_leave()
	_trainset = trainset
	_playback = playback
	_line = line
	_permitted = {}
	_set_lamps()
	_to_build = _parts_of(trainset)
	_read_speeds()


## What the insides of a train need built, each kind of car once. It is built one part a frame after the train came, so that entering the cab, which in VR
## must not halt the picture, finds it ready.
static func _parts_of(trainset: TrainsetNode) -> Array[Callable]:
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
	return out


func readings() -> Dictionary:
	return _readings


func sheet() -> CabSheet:
	return _sheet


## The leading car's cab while it is drawn, or null.
func cab() -> CabInterior:
	return _trainset.car(0).cab() if _cab_shown and _has_train() else null


func _has_train() -> bool:
	return _trainset != null and is_instance_valid(_trainset) and _trainset.car_count() > 0


# --- the permitted speeds ------------------------------------------------------------------------------------------------


func _on_speeds_maybe_changed() -> void:
	_permitted = {}
	_read_speeds(_SETTLE_S)


## Coroutine. The permitted speeds of the bound run, asked for after `wait_s`: those of its own tier, while neither the run nor the speeds are out of
## date. A request that a later change overtakes is dropped, so a row of edits asks once. A busy backend is asked again.
func _read_speeds(wait_s := 0.0) -> void:
	_asked += 1
	var asked := _asked
	_permitted = {}
	for i in _TRIES:
		if wait_s > 0.0:
			await get_tree().create_timer(wait_s).timeout
			if not is_instance_valid(self) or asked != _asked:
				return
		if not _has_train() or _playback == null or not _playback.is_bound() or not _request.is_valid():
			return
		var id := _playback.alignment_id()
		var tier := run_tier(_playback.run_table().run_id(), id)
		if id.is_empty() or tier.is_empty():
			return
		var envelope: IpcEnvelope = await _request.call(SPEEDS_METHOD, {"alignment_id": id})
		if not is_instance_valid(self) or asked != _asked:
			return
		if envelope != null and envelope.type == "res":
			var permitted := permitted_of(envelope.result, envelope.blobs, tier)
			if permitted.is_empty():
				return
			var design: IpcEnvelope = await _request.call(DESIGN_METHOD, {"design_id": id})
			if not is_instance_valid(self) or asked != _asked:
				return
			var line_ms := line_speed_of(design)
			if not is_nan(line_ms):
				_permitted = capped(permitted, line_ms)
				return
		wait_s = _AGAIN_S


## The tier the run `run_id` was computed for on the alignment `alignment_id`, or empty when it has none, is out of date or is not known.
static func run_tier(run_id: String, alignment_id: String) -> String:
	for run: Dictionary in Session.runs():
		if String(run.get("run_id", "")) == run_id and String(run.get("alignment_id", "")) == alignment_id and not bool(run.get("stale", false)):
			var tier: Variant = run.get("tier")
			return tier if tier is String else ""
	return ""


## The permitted speeds of `tier` in a `speeds.get` reply, as [method CabReadings.read] takes them; empty when there are none or they are stale.
static func permitted_of(result: Dictionary, blobs: Dictionary, tier: String) -> Dictionary:
	if bool(result.get("stale", false)):
		return {}
	var stations: PackedFloat32Array = blobs.get("station", PackedFloat32Array())
	var speeds: PackedFloat32Array = blobs.get("speed", PackedFloat32Array())
	for row: Variant in result.get("tiers", []):
		if not row is Dictionary or String(row.get("tier", "")) != tier:
			continue
		var offset := int(row.get("offset", 0))
		var count := int(row.get("count", 0))
		if offset < 0 or count < 2 or offset + count > mini(stations.size(), speeds.size()):
			return {}
		return {"tier": tier, "converged": bool(row.get("converged", true)), "station": PackedFloat64Array(Array(stations.slice(offset, offset + count))),
			"speed_ms": PackedFloat64Array(Array(speeds.slice(offset, offset + count)))}
	return {}


## The line speed in a `design.get` reply in metres a second: INF for a design without one and for a track that is no design, NAN when the reply does
## not say.
static func line_speed_of(reply: IpcEnvelope) -> float:
	if reply == null or reply.type != "res":
		return INF if reply != null and String(reply.error.get("code", "")) == "E_NOT_FOUND" else NAN
	var line: Variant = reply.result.get("line_speed_kmh")
	return float(line) / CabReadings.KMH if line is float or line is int else INF


## `permitted` nowhere above `line_ms`, with a station more wherever its speed passes that.
static func capped(permitted: Dictionary, line_ms: float) -> Dictionary:
	if not is_finite(line_ms):
		return permitted
	var stations: PackedFloat64Array = permitted["station"]
	var speeds: PackedFloat64Array = permitted["speed_ms"]
	var out := permitted.duplicate()
	var to_stations := PackedFloat64Array()
	var to_speeds := PackedFloat64Array()
	for i in stations.size():
		if i > 0 and (speeds[i - 1] > line_ms) != (speeds[i] > line_ms) and stations[i] > stations[i - 1]:
			to_stations.append(lerpf(stations[i - 1], stations[i], (line_ms - speeds[i - 1]) / (speeds[i] - speeds[i - 1])))
			to_speeds.append(line_ms)
		to_stations.append(stations[i])
		to_speeds.append(minf(speeds[i], line_ms))
	out["station"] = to_stations
	out["speed_ms"] = to_speeds
	return out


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


## The index of the car the view's camera is in, or −1.
func _car_of_view() -> int:
	if _riding:
		return 0
	var camera := _camera.call() as Camera3D if _camera.is_valid() else null
	if camera == null or not camera.is_inside_tree():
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
	_readings = CabReadings.read(run, _line, stops, _playback.time() if run != null else 0.0, _permitted)
	if run != null:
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
	if not event is InputEventMouse or not _cab_shown or not _riding or not (_by_mouse.is_valid() and bool(_by_mouse.call())):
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

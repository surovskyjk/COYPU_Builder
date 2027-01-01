class_name RunPlansEditor
extends Node
## Several trains at once (T-295): reads the project's service plans, plays the chosen one and wires the Trains tab, the timeline's picker and
## the click on a train. `main.gd` adds it beside the other editors and binds the playback to the followed train
## ([signal plan_bound], [signal plan_ended]).
##
## A plan plays as one [TimelineState] with a [PlanTrain] per departure. The [PlaybackController] is bound to the followed one's run on that
## clock, and the [PlanPlayback] poses the others. Plans and runs are read again after every change of the document; the one that plays is
## built again, at the same time and with the same train followed, when what it plays has changed.

## The playback is to be bound to `train` on `clock`.
signal plan_bound(train: PlanTrain, clock: TimelineState)
## The plan that played is gone: the playback goes back to a run, the followed train's `run_id` first.
signal plan_ended(run_id: String)

const TAB := &"trains"
const CLICK_PX := 4.0

var _main: Node
var _shell: UiShell
var _world: SubViewport
var _request := Callable()
var _panel := RunPlansPanel.new()
var _dialog := PlanDialog.new()
var _timetable := TimetableEditor.new()  # T-311: where a plan can come from
var _trains := PlanPlayback.new()
var _entries: Array[Dictionary] = []  # `run_plan.list`'s
var _playing := ""  # the plan that plays, or ""
var _clock: TimelineState
var _built := ""  # what the plan was built from, to build it again only when that changed
var _generation := 0
var _reading := false
var _read_again := false
var _pressed_at := Vector2.INF
var _other_tool: WeakRef


func _init() -> void:
	name = "RunPlansEditor"
	add_child(_trains)
	add_child(_timetable)


func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	_request = Callable(Backend, "request")
	_trains.setup(main.world_node(), func() -> Camera3D: return _main.view_camera())
	_trains.followed.connect(_on_followed)
	_shell.add_bottom_tab(TAB, _panel, tr("Trains"))
	_timetable.setup(_shell, func() -> Array: return _entries.map(func(entry: Dictionary) -> String: return String(entry["id"])))
	_timetable.plan_made.connect(show_plan)
	_shell.add_child(_dialog)  # a window takes the app's theme from a Control above it
	_dialog.visible = false
	_dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope: return await _request.call(method, params)
	_dialog.stored.connect(_on_stored)
	_panel.make_requested.connect(open_make)
	_panel.edit_requested.connect(open_edit)
	_panel.delete_requested.connect(delete_plan)
	_panel.play_requested.connect(func(plan_id: String) -> void: play(plan_id))
	_panel.train_chosen.connect(func(index: int) -> void: _trains.follow(index))
	_panel.scrubbed.connect(_on_scrubbed)
	_panel.visibility_changed.connect(func() -> void:
		if _clock != null:
			_on_time(_clock.time()))
	_shell.timeline_bar().plan_chosen.connect(func(plan_id: String) -> void: play(plan_id))
	world.add_child(_WorldInput.new(self))
	EventBus.project_changed.connect(refresh)
	EventBus.runs_changed.connect(refresh)
	EventBus.playback_time_changed.connect(_on_time)
	EventBus.tool_started.connect(func(owner: Object) -> void: _other_tool = weakref(owner))
	Backend.document_changed.connect(func(_change: Dictionary) -> void: refresh())


## Test seam: the Callable `(method, params) -> IpcEnvelope` the plans are read and changed through.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")


func panel() -> RunPlansPanel:
	return _panel


func timetable() -> TimetableEditor:
	return _timetable


func dialog() -> PlanDialog:
	return _dialog


func playback() -> PlanPlayback:
	return _trains


func entries() -> Array[Dictionary]:
	return _entries


func playing() -> String:
	return _playing


func is_playing() -> bool:
	return not _playing.is_empty()


# --- reading ------------------------------------------------------------------------------------------------------------------------------

## Coroutine. Reads the plans again. A change that arrives while they are read is read after it.
func refresh() -> void:
	if Session.project_id().is_empty():
		return
	if _reading:
		_read_again = true
		return
	_reading = true
	_read_again = true
	while _read_again:
		_read_again = false
		var reply: IpcEnvelope = await _request.call("run_plan.list", {})
		if not is_inside_tree():
			return
		if reply != null and reply.type == "res":
			_entries.assign(reply.result.get("plans", []))
	_reading = false
	if is_playing():
		if entry_of(_playing).is_empty():
			end_plan()
		elif _source_key(entry_of(_playing)) != _built:
			await play(_playing, true)
	_show_plans()


func entry_of(plan_id: String) -> Dictionary:
	for entry: Dictionary in _entries:
		if String(entry["id"]) == plan_id:
			return entry
	return {}


func _show_plans() -> void:
	var listed: Array[Dictionary] = []
	for entry: Dictionary in _entries:
		listed.append({"id": String(entry["id"]), "name": String(entry["plan"]["name"])})
	_shell.timeline_bar().set_plans(listed, _playing)
	_panel.show_plans(listed, _playing, not Session.runs().is_empty())


## What a plan's trains are built from: its services and the runs they have now.
static func _source_key(entry: Dictionary) -> String:
	return JSON.stringify([entry.get("plan", {}), entry.get("runs", [])])


# --- playing ------------------------------------------------------------------------------------------------------------------------------

## Coroutine. Plays the plan `plan_id` from its start, paused; `again` keeps the clock and the followed train of the plan that plays. The
## services whose run is not there are left out, and the status bar says how many. Returns whether it plays.
func play(plan_id: String, again := false) -> bool:
	_generation += 1
	var generation := _generation
	var entry := entry_of(plan_id)
	if entry.is_empty():
		return false
	var key := _source_key(entry)
	var tables := {}
	var runs: Array = entry["runs"]
	for now: Dictionary in runs:
		if not now.get("run_id") is String or tables.has(now["run_id"]):
			continue
		var table := await Session.fetch_alignment_table(String(now["alignment_id"]))
		var run := await Session.fetch_run_table(String(now["run_id"])) if table != null else null
		var trainset: Variant = await Session.fetch_trainset(String(now["trainset_id"])) if run != null else null
		if trainset is Dictionary:
			tables[now["run_id"]] = [table, run, trainset]
	var tracks: IpcEnvelope = await _request.call("run_plan.tracks", {"id": plan_id})
	if generation != _generation or not is_inside_tree():
		return false
	var made := make_trains(entry, tables)
	if made.is_empty():
		EventBus.status_message.emit(tr("The plan has no run to play. Compute its runs, then choose it again."))
		if again:
			end_plan()
		_show_plans()
		return false
	var missing := runs.filter(func(now: Dictionary) -> bool: return not tables.has(now.get("run_id"))).size()
	if missing > 0:
		EventBus.status_message.emit(tr_n("%s service of the plan has no run now and is left out.",
			"%s services of the plan have no run now and are left out.", missing) % Fmt.count(missing))
	var followed := 0
	var before := _trains.train(_trains.followed_index()) if again else null
	if before != null:
		for i in made.size():
			if made[i].service == before.service and made[i].repeat == before.repeat:
				followed = i
	var clock := TimelineState.new()
	var old := _clock if _clock != null else (_main.timeline() as TimelineState)
	clock.set_duration(made[0].run.duration())
	if old != null:
		clock.set_rate(old.rate())
		clock.set_loop(old.is_looping())
	if again and _clock != null:
		clock.seek(_clock.time())
	var was_playing := again and _clock != null and _clock.is_playing()
	_playing = plan_id
	_built = key
	_clock = clock
	_trains.bind(made, clock, followed)
	if was_playing:
		clock.play()
	var diagrams: Array[PlanDiagram] = []
	if tracks != null and tracks.type == "res":
		for dto: Dictionary in tracks.result.get("diagrams", []):
			var diagram := PlanDiagram.of(dto)
			if not diagram.trains_on(made).is_empty():
				diagrams.append(diagram)
	_show_plans()
	_panel.show_trains(made, diagrams, float(entry["plan"]["headway_s"]), clock.duration())
	_panel.set_followed(followed)
	_panel.set_time(clock.time())
	return true


## The trains of a plan, one per departure, the earliest first. `tables` holds `[AlignmentTable, RunTable, TrainsetDTO]` by run id; a service
## whose run is not in it makes none. All share one clock, as long as the last arrival.
static func make_trains(entry: Dictionary, tables: Dictionary) -> Array[PlanTrain]:
	var out: Array[PlanTrain] = []
	var starts := []
	var span := 0.0
	var services: Array = entry["plan"]["services"]
	for index in services.size():
		var held: Variant = tables.get(entry["runs"][index].get("run_id"))
		if held == null:
			continue
		var service: Dictionary = services[index]
		var every: Variant = service.get("repeat_s")
		for repeat in int(service.get("trains", 1)):
			var start := float(service.get("departure_s", 0.0)) + repeat * (float(every) if every != null else 0.0)
			span = maxf(span, start + (held[1] as RunTable).duration())
			starts.append([start, index, repeat])
	starts.sort()
	for start: Array in starts:
		var service: Dictionary = services[start[1]]
		var held: Array = tables[entry["runs"][start[1]]["run_id"]]
		var train := PlanTrain.new()
		train.table = held[0]
		train.run = (held[1] as RunTable).shifted(start[0], span)
		train.trainset = held[2]
		train.colour = Color(String(service.get("colour", "#1f77b4")))
		train.service = start[1]
		train.repeat = start[2]
		train.service_name = PlanText.service_name(service, start[1])
		train.name = PlanText.train_name(service, start[1], start[2])
		out.append(train)
	return out


func _on_followed(train: PlanTrain) -> void:
	plan_bound.emit(train, _clock)
	_panel.set_followed(_trains.followed_index())
	if _shell != null:
		_show_plans()


## The playback took a run on its own: the plan stops and its trains go. The plan's own nodes go with it, so call it once the playback, the
## cameras and VR hold another train.
func leave() -> void:
	if not _trains.is_bound():
		return
	_generation += 1
	_playing = ""
	_built = ""
	_clock = null
	_trains.clear()
	_show_plans()


## The plan that plays is gone, by an undo or a delete.
func end_plan() -> void:
	var train := _trains.train(_trains.followed_index())
	_playing = ""
	_built = ""
	plan_ended.emit(train.run.run_id() if train != null else "")


func _on_time(seconds: float) -> void:
	if is_playing() and _panel.is_visible_in_tree():
		_panel.set_time(seconds)


func _on_scrubbed(seconds: float) -> void:
	if _clock != null:
		_clock.seek(seconds)


# --- the commands -------------------------------------------------------------------------------------------------------------------------

func open_make() -> void:
	var taken := PackedStringArray()
	for entry: Dictionary in _entries:
		taken.append(String(entry["plan"]["name"]))
	_dialog.make_plan(Session.runs(), taken)


func open_edit() -> void:
	var entry := entry_of(_playing)
	if not entry.is_empty():
		_dialog.edit_plan(entry, Session.runs())


## Coroutine. Deletes the plan that plays; an undo brings it back.
func delete_plan() -> void:
	if not is_playing():
		return
	var reply: IpcEnvelope = await _request.call("run_plan.remove", {"id": _playing})
	if reply == null or reply.type != "res":
		if reply != null:
			EventBus.status_message.emit(Messages.of_error(reply.error))
		return
	await refresh()


## Coroutine. Plays a plan that was just made and opens its diagram (T-311).
func show_plan(plan_id: String) -> void:
	_shell.select_bottom_tab(TAB)
	await _on_stored(plan_id)


func _on_stored(plan_id: String) -> void:
	await refresh()
	while _reading:
		await get_tree().process_frame
	if plan_id != _playing:
		await play(plan_id)


# --- the click on a train -----------------------------------------------------------------------------------------------------------------

## A click without a drag on a drawn train follows it. The event is never taken, so an orbit that starts on a train still turns the view.
func handle_world_event(event: InputEvent) -> void:
	var button := event as InputEventMouseButton
	if button == null or button.button_index != MOUSE_BUTTON_LEFT or not is_playing():
		return
	if button.pressed:
		_pressed_at = button.position
	elif button.position.distance_to(_pressed_at) <= CLICK_PX and not _tool_active():
		var camera: Camera3D = _main.view_camera()
		if camera != null:
			_trains.follow(_trains.pick(camera.project_ray_origin(button.position), camera.project_ray_normal(button.position)))


func _tool_active() -> bool:
	var owner: Object = _other_tool.get_ref() if _other_tool != null else null
	if owner == null:
		return false
	if owner.has_method(&"active_tool"):
		return not String(owner.call(&"active_tool")).is_empty()
	return owner.has_method(&"is_active") and bool(owner.call(&"is_active"))


class _WorldInput:
	extends Node

	var _editor: RunPlansEditor

	func _init(editor: RunPlansEditor) -> void:
		name = "RunPlansWorldInput"
		_editor = editor

	func _input(event: InputEvent) -> void:
		_editor.handle_world_event(event)

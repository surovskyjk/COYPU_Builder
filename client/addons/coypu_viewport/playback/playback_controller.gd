class_name PlaybackController
extends Node
## Drives one [TrainsetNode] from one [TimelineState] and [RunTable] (T-123, ADR 0007). The transport (T-141, ADR 0011) is
## the API every client drives playback through: the timeline bar, the keys, the Profile tab and, later, MCP and XR tools. None
## of them touches [TimelineState] directly.
##
## Every change of the clock poses the consist at once: [method _on_timeline_changed] runs for each [signal TimelineState.changed],
## so [method lead_station] and [method current_speed] are current in the same call as a seek, not from the next frame. `_process`
## only advances the clock; the consist is posed from the run table's own time axis (never re-integrating speed itself, stops
## included), via [TrainsetKinematics.pose] into the reused pose array, with no [method Backend.request] and no `await` on this path.

## The playback rates the transport offers (T-141): a seek or a rate change snaps to the nearest of them.
const RATES := [0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0]
## A stop counts as next or previous only when it lies this far from the playhead, so a stop the playhead is at is not picked again.
const STOP_EPS_S := 0.05

## The rate or the loop changed (T-141). The bar reads them again only then, not on every tick of the clock.
signal rate_or_loop_changed()

var _table: AlignmentTable
var _run: RunTable
var _trainset_node: TrainsetNode
var _timeline: TimelineState
var _trainset: Dictionary
var _direction := 1
var _poses: Array = []
var _stop_times: Array[Dictionary] = []

var _lead_station := 0.0
var _speed := 0.0
var _bound := false
var _own: Array[PlanTrain] = []  # the bound run as the one train of its clock (T-295)
var _plan: PlanPlayback
var _was_playing := false
var _shown_rate := 1.0
var _shown_loop := false


## `trainset_node`'s `TrainsetDTO` (with `cars`/`coupling_gap_m`, needed by [TrainsetKinematics.pose]) is read back from
## `Session.trainset(trainset_node.trainset_id())` -- the cache T-122's `Session.fetch_trainset`/`create_trainset` already populated
## before the node was built -- since [TrainsetNode] itself keeps no reference to the dictionary it was assembled from. Sets the
## timeline's duration from `run.duration()`, pre-sizes the reused pose array to `trainset_node.car_count()` and caches the run's
## stop times (T-141). The clock starts where it was, and the consist is posed at that time.
func bind(table: AlignmentTable, run: RunTable, trainset_node: TrainsetNode, timeline: TimelineState) -> void:
	unbind()
	if table == null or run == null or trainset_node == null or timeline == null:
		return

	_table = table
	_run = run
	_trainset_node = trainset_node
	_timeline = timeline
	_direction = run.direction()

	var dto: Variant = Session.trainset(trainset_node.trainset_id())
	_trainset = dto if dto is Dictionary else {}

	_poses.clear()
	for i in trainset_node.car_count():
		_poses.append(TrainsetKinematics.CarPose.new())

	_timeline.set_duration(run.duration())
	_stop_times = run.stop_times()
	trainset_node.set_destination(VehicleDisplay.last_stop(_stop_times))
	var own := PlanTrain.new()
	own.run = run
	own.table = table
	own.trainset = _trainset
	own.node = trainset_node
	_own = [own]
	_was_playing = _timeline.is_playing()
	_shown_rate = _timeline.rate()
	_shown_loop = _timeline.is_looping()
	_timeline.changed.connect(_on_timeline_changed)
	Origin.origin_shifted.connect(_on_origin_shifted)
	_bound = true
	_refresh_pose()


func unbind() -> void:
	if _timeline != null and _timeline.changed.is_connected(_on_timeline_changed):
		_timeline.changed.disconnect(_on_timeline_changed)
	if Origin.origin_shifted.is_connected(_on_origin_shifted):
		Origin.origin_shifted.disconnect(_on_origin_shifted)

	_bound = false
	_table = null
	_run = null
	_trainset_node = null
	_timeline = null
	_trainset = {}
	_poses.clear()
	_stop_times = []
	_own = []
	_lead_station = 0.0
	_speed = 0.0


func is_bound() -> bool:
	return _bound


## Whether the bound run's train stands in the scene: a plan hides the one it follows before it leaves and after it arrives.
func is_train_shown() -> bool:
	return _bound and is_instance_valid(_trainset_node) and _trainset_node.visible


## The way the bound run goes along the line: 1 towards increasing stations, -1 against them.
func direction() -> int:
	return _direction


## The service plan whose followed train is the bound run (T-295), or null for a run on its own. It outlives a [method bind], since following
## another train binds again.
func set_plan(plan: PlanPlayback) -> void:
	_plan = plan


func plan() -> PlanPlayback:
	return _plan


## Every train on the clock (T-295): the plan's, or the bound run alone; empty when unbound. The level crossings and the signals react to all.
func trains() -> Array[PlanTrain]:
	if _bound and is_instance_valid(_plan) and _plan.is_bound():
		return _plan.trains()
	return _own


func lead_station() -> float:
	return _lead_station


## The alignment the bound table was baked from (T-137 B: the Profile tab shows the same alignment), or "" when unbound.
func alignment_id() -> String:
	return _table.alignment_id() if _table != null else ""


## The frame table of the track the bound run is on, or null.
func alignment_table() -> AlignmentTable:
	return _table if _bound else null


## The bound run table (T-141: the timeline bar draws its speed trace from it), or null when unbound.
func run_table() -> RunTable:
	return _run


func current_speed() -> float:
	return _speed


## The clock's time in seconds, 0 when unbound.
func time() -> float:
	return _timeline.time() if _bound else 0.0


## The bound run's duration in seconds, 0 when unbound.
func duration() -> float:
	return _timeline.duration() if _bound else 0.0


func rate() -> float:
	return _timeline.rate() if _bound else 1.0


func is_playing() -> bool:
	return _bound and _timeline.is_playing()


func loops() -> bool:
	return _bound and _timeline.is_looping()


## The bound trainset's name, trimmed, or "" when unbound or unnamed. A run may carry no name of its own (T-141).
func trainset_name() -> String:
	return String(_trainset.get("name", "")).strip_edges() if _bound else ""


## The bound trainset's id, "" when unbound (T-310).
func trainset_id() -> String:
	return String(_trainset.get("trainset_id", "")) if _bound else ""


## The bound trainset's length in metres, 0 when unbound (T-280: when its rear has left a level crossing).
func trainset_length_m() -> float:
	return float(_trainset.get("length_m", 0.0)) if _bound else 0.0


## The bound run's stops that it reaches, in time order (see [method RunTable.stop_times]), cached at bind. Empty when unbound.
func stop_times() -> Array[Dictionary]:
	return _stop_times


## Each transport method below is a no-op until [method bind] (T-141: "Unbound").

## At the end of the run the clock stands still (ADR 0011), so a play from there starts again from 0. A run of no duration cannot play.
func play() -> void:
	if not _bound or _timeline.duration() <= 0.0:
		return
	if _timeline.time() >= _timeline.duration():
		_timeline.seek(0.0)
	_timeline.play()


func pause() -> void:
	if _bound:
		_timeline.pause()


func toggle() -> void:
	if not _bound:
		return
	if _timeline.is_playing():
		_timeline.pause()
	else:
		play()


## Clamped to [0, duration].
func seek(t: float) -> void:
	if _bound:
		_timeline.seek(t)


## Seeks to the first moment the whole train stands on the track (T-299): a run starts with the train's front at its first stop, which is
## often the track's end, so the rest of the train would hang in the air behind it. A run that starts well inside the track stays at 0.
func show_whole_train() -> void:
	if not _bound:
		return
	var length := _trainset_node.total_length()
	var whole := _table.station_start() + length if _run.direction() >= 0 else _table.station_end() - length
	var t := _run.time_at_station(whole)
	if not is_nan(t):
		_timeline.seek(t)


## Seeks to the first time the lead reaches `s`. A station outside the run goes to the nearer end of the run.
func seek_station(s: float) -> void:
	if not _bound:
		return
	var t := _run.time_at_station(s)
	if is_nan(t):
		var start := _run.station_at(0.0)
		var finish := _run.station_at(_run.duration())
		t = 0.0 if absf(s - start) <= absf(s - finish) else _run.duration()
	_timeline.seek(t)


## Moves the clock by `seconds`, backwards for a negative value. Playing or paused stays as it is.
func step(seconds: float) -> void:
	if _bound:
		_timeline.seek(_timeline.time() + seconds)


## Snaps `x` to the nearest of [constant RATES].
func set_rate(x: float) -> void:
	if _bound:
		_timeline.set_rate(RATES[_nearest_rate_index(x)])


## The next rate up in [constant RATES], if there is one.
func faster() -> void:
	if not _bound:
		return
	var index := _nearest_rate_index(_timeline.rate())
	if index < RATES.size() - 1:
		_timeline.set_rate(RATES[index + 1])


## The next rate down in [constant RATES], if there is one.
func slower() -> void:
	if not _bound:
		return
	var index := _nearest_rate_index(_timeline.rate())
	if index > 0:
		_timeline.set_rate(RATES[index - 1])


func set_loop(enabled: bool) -> void:
	if _bound:
		_timeline.set_loop(enabled)


## Seeks to the first stop whose arrival is more than [constant STOP_EPS_S] after the playhead. Nothing happens past the last stop.
func next_stop() -> void:
	if not _bound:
		return
	var now := _timeline.time()
	for entry: Dictionary in _stop_times:
		var arrive := float(entry["arrive_s"])
		if arrive > now + STOP_EPS_S:
			_timeline.seek(arrive)
			return


## Seeks to the last stop whose arrival is more than [constant STOP_EPS_S] before the playhead, or to 0 when there is none.
func previous_stop() -> void:
	if not _bound:
		return
	var now := _timeline.time()
	var target := 0.0
	for entry: Dictionary in _stop_times:
		var arrive := float(entry["arrive_s"])
		if arrive < now - STOP_EPS_S:
			target = maxf(target, arrive)
	_timeline.seek(target)


func _nearest_rate_index(x: float) -> int:
	var best := 0
	for i in RATES.size():
		if absf(float(RATES[i]) - x) < absf(float(RATES[best]) - x):
			best = i
	return best


func _process(delta: float) -> void:
	if not _bound:
		return
	_timeline.advance(delta)


## Reads the lead station and the speed off the run table at the clock's time, and poses the consist there.
func _refresh_pose() -> void:
	var t := _timeline.time()
	_lead_station = _run.station_at(t)
	_speed = _run.speed_at(t)

	TrainsetKinematics.pose(_table, _trainset, _lead_station, _direction, _poses)
	for i in _trainset_node.car_count():
		var car_pose: TrainsetKinematics.CarPose = _poses[i]
		_trainset_node.car(i).apply_pose(car_pose.body, car_pose.bogie_front, car_pose.bogie_rear)
		_trainset_node.car(i).roll_to(_lead_station)


## The render origin moved (T-233, Part B): the cars are placed per frame as `p - O`, and they are not registered nodes, so the consist is
## posed again at once. The shift is in the same frame as the camera's follow, so nothing is drawn with the old origin.
func _on_origin_shifted(_delta: Vector3) -> void:
	if _bound:
		_refresh_pose()


## `TimelineState.changed` fires on every mutation (time advancing, seek, play/pause, rate, loop) without saying which. The pose is
## refreshed first, so a listener of `playback_time_changed` reads the new lead station. `playback_time_changed` mirrors every one of
## those (the timeline bar and the Profile cursor want every tick); `playback_state_changed` only fires when
## [method TimelineState.is_playing] actually flips, so a UI's play/pause button doesn't get spurious signals for pure time movement.
func _on_timeline_changed() -> void:
	_refresh_pose()
	EventBus.playback_time_changed.emit(_timeline.time())
	var playing := _timeline.is_playing()
	if playing != _was_playing:
		_was_playing = playing
		EventBus.playback_state_changed.emit()
	if _timeline.rate() != _shown_rate or _timeline.is_looping() != _shown_loop:
		_shown_rate = _timeline.rate()
		_shown_loop = _timeline.is_looping()
		rate_or_loop_changed.emit()

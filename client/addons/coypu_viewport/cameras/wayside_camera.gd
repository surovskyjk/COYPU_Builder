class_name WaysideCamera
extends CameraRig
## Fixed trackside observer (T-124): sits [constant LATERAL_OFFSET_M] to the side and
## [constant HEIGHT_OFFSET_M] above the rail at one station, offset along [AlignmentTable.sample]'s own
## `left`/`up` (not world axes) so it stays correctly clear of the corridor through curves and gradients,
## and eases its look-at onto the lead car as the train approaches/passes ([constant LOOK_AT_TAU_SEC]).
##
## The observer's own position is never damped: it is physically one fixed vantage point until a re-seat
## picks the next one, so easing the position itself would only blur an intentional jump into a slow,
## meaningless drift rather than removing it. Only the look-at target eases.
##
## Re-seat direction is inferred from the sign of consecutive [method PlaybackController.lead_station]
## readings rather than a `direction()` getter on the controller -- the contract this task inherits
## (`docs/tasks/task_124_cameras.md` Preconditions) only promises `lead_station()`, and inferring the sign
## client-side keeps this rig honest about "cameras read T-123's poses, they never re-derive a station
## from a position": the *station* is always read straight from the controller, never recomputed from a
## world position, only its recent trend is examined.

const LATERAL_OFFSET_M := 8.0
const HEIGHT_OFFSET_M := 2.5

## Chosen to visibly ease rather than snap over a typical multi-second flyby without lagging so far behind
## that the camera is still swinging onto the train well after it has passed out of frame.
const LOOK_AT_TAU_SEC := 0.4

## How far ahead (station metres, along the direction of travel) a re-seat places the next vantage point.
const RESEAT_AHEAD_M := 300.0

## How far behind the observer's own station the lead must travel before a re-seat triggers -- large
## enough that small back-and-forth movement near the seat (e.g. a dwell) can't flicker between re-seats.
const RESEAT_TRIGGER_M := 40.0

var _table: AlignmentTable
var _controller: PlaybackController
var _focused := false
var _focus_epoch := -1  # the project epoch the focus was taken in (T-199 item 21)

var _station := 0.0
## The eased look-at point, base-relative in float64 (T-233, Part B, contract 4): the observer's place and its target are both derived from it
## each frame, so a shift of the render origin leaves them where they are.
var _damped_look64 := PackedFloat64Array([0.0, 0.0, 0.0])
var _has_look_at := false

var _prev_lead_station := 0.0
var _has_prev_lead := false
var _travel_sign := 1.0


## A bind of the alignment already focused is a rebuild (T-199 item 21): the observer keeps its station. Any other bind starts at the
## alignment's start.
func bind_corridor(_corridor: TrackCorridor, table: AlignmentTable) -> void:
	var rebuilt := _focused and _focus_epoch == Session.project_epoch() and _table != null and table != null \
		and _table.alignment_id() == table.alignment_id()
	_table = table
	if table != null and not rebuilt:
		focus_station(table.station_start())


## The observer keeps its station, held inside the patched table's range, and stands where the patched table puts it.
func update_table(table: AlignmentTable) -> void:
	_table = table
	if table != null:
		_station = clampf(_station, table.station_start(), table.station_end())


func bind_subject(_trainset: TrainsetNode, controller: PlaybackController) -> void:
	_controller = controller
	_has_prev_lead = false


func station() -> float:
	return _station


## The eased look-at point in render space (T-144 B).
func damped_look_at() -> Vector3:
	return Origin.local_of(_damped_look64)


## The point the camera looks at, base-relative in float64: the eased look-at point (T-144 B, T-233).
func focus_point64() -> PackedFloat64Array:
	return _damped_look64.duplicate()


func focus_station(s: float) -> void:
	if _table == null:
		return
	_station = clampf(s, _table.station_start(), _table.station_end())
	_focused = true
	_focus_epoch = Session.project_epoch()
	_place_observer()
	_has_look_at = false


func activated() -> void:
	_has_look_at = false


func update(delta: float) -> void:
	if _table == null:
		return
	_place_observer()

	var target := _lead_position64()
	if _has_look_at:
		_damped_look64 = CameraRig.damp64(_damped_look64, target, delta, LOOK_AT_TAU_SEC)
	else:
		_damped_look64 = target
		_has_look_at = true
	var look := Origin.local_of(_damped_look64)
	if not _camera.global_position.is_equal_approx(look):
		_camera.look_at(look, Vector3.UP)

	_maybe_reseat()


func _lead_position64() -> PackedFloat64Array:
	if _controller != null:
		return _table.position64_at(_controller.lead_station())
	return _table.position64_at(_station)


## `fs.rotation`'s basis columns are (right, up, back) with `right = -left` (`Origin.gd`,
## `docs/data-contracts/coordinate-conventions.md`), so `left = -basis.x`.
func _place_observer() -> void:
	var fs := _table.sample(_station)
	var basis := Basis(fs.rotation)
	var left := -basis.x
	var up := basis.y
	var observer := Origin.offset64(_table.position64_at(_station), left * LATERAL_OFFSET_M + up * HEIGHT_OFFSET_M)
	_camera.global_position = Origin.local_of(observer)


func _maybe_reseat() -> void:
	if _controller == null:
		return
	var lead := _controller.lead_station()
	if _has_prev_lead:
		var delta_station := lead - _prev_lead_station
		if absf(delta_station) > 1e-4:
			_travel_sign = signf(delta_station)
	_has_prev_lead = true
	_prev_lead_station = lead

	var passed := (
		(_travel_sign > 0.0 and lead > _station + RESEAT_TRIGGER_M)
		or (_travel_sign < 0.0 and lead < _station - RESEAT_TRIGGER_M)
	)
	if not passed:
		return

	var next_station := clampf(
		_station + _travel_sign * RESEAT_AHEAD_M, _table.station_start(), _table.station_end()
	)
	if next_station != _station:
		focus_station(next_station)

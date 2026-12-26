class_name XrMapJump
extends RefCounted
## Where a point on the panel's map takes the user (T-328): beside the track or to the ground there on foot, along the train's track in the cab, and
## the model's middle at the table. Off the train's track the cab is left for the walk, and before a mode is chosen the walk begins there.
##
## The ground of a far place is not loaded yet when the user points at it. The user then stands at the height of the nearest track, and comes to
## the ground as soon as it is there, unless they have moved on.

## The ground is looked for from this far above the nearest track to as far below it.
const PROBE_M := 400.0
const LOOK_S := 0.25
const WAIT_S := 20.0
## A step to the ground smaller than this is left out.
const LEVEL_M := 0.05

var _model: NavModel
var _wait := {}  # the place stood at without ground: {at, teleports, left_s, next_s}


func setup(model: NavModel) -> void:
	_model = model


func go_to(rig: XrRig, at: Vector2, reach_m: float) -> void:
	_wait = {}
	var line := rig.table()
	var bound := line.alignment_id() if line != null else ""
	var place := _model.place_at(at, reach_m, bound)
	var track: NavTrack = place["track"]
	if rig.mode == XrRig.Mode.TABLE:
		rig.table_mode().move_focus(rig, place["at"])
		return
	if track != null and track.id == bound:
		rig.station_jump(place["station"])
		return
	if rig.mode != XrRig.Mode.WALK and not rig.set_mode(XrRig.Mode.WALK):
		return
	var spot: PackedFloat64Array = place["at"]
	if track != null:
		var ahead := track.ahead_at(place["station"])
		spot = Origin.offset64(spot, Vector3(-ahead.y, 0.0, ahead.x), XrWalkMode.SIDE_M)
	var ground := _ground(rig, spot)
	rig.walk().teleport_to(rig, spot if is_nan(ground) else PackedFloat64Array([spot[0], ground, spot[2]]))
	if is_nan(ground):
		_wait = {"at": spot, "teleports": rig.walk().teleport_count(), "left_s": WAIT_S, "next_s": LOOK_S}


## Whether the user stands somewhere whose ground has not come yet.
func is_waiting() -> bool:
	return not _wait.is_empty()


func update(rig: XrRig, delta: float) -> void:
	if _wait.is_empty():
		return
	_wait["left_s"] -= delta
	_wait["next_s"] -= delta
	if rig.mode != XrRig.Mode.WALK or rig.walk().teleport_count() != int(_wait["teleports"]) or float(_wait["left_s"]) <= 0.0:
		_wait = {}
		return
	if float(_wait["next_s"]) > 0.0:
		return
	_wait["next_s"] = LOOK_S
	var spot: PackedFloat64Array = _wait["at"]
	var ground := _ground(rig, spot)
	if is_nan(ground):
		return
	_wait = {}
	if absf(ground - spot[1]) > LEVEL_M:
		rig.walk().teleport_to(rig, PackedFloat64Array([spot[0], ground, spot[2]]))


## The height of the ground at `at`, or NAN while none is loaded.
static func _ground(rig: XrRig, at: PackedFloat64Array) -> float:
	var top := Origin.local(at[0], at[1] + PROBE_M, at[2])
	var hit := rig.cast(top, top + Vector3.DOWN * 2.0 * PROBE_M)
	return Origin.render_to_base(hit["position"])[1] if not hit.is_empty() else NAN

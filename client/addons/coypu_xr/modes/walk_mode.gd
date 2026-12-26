class_name XrWalkMode
extends RefCounted
## The walkthrough (T-238, contract 5; ADR 0026 §4 and §8): teleports along an arc to valid ground, and the comfort's snap turns.
##
## - The pointing hand's thumbstick held forward (y above [constant AIM_THRESHOLD]) shows the [TeleportArc] from that hand's aim pose, cast
##   against the pointing collision. Letting it go teleports to a valid target; an invalid one is shown red with its reason and does
##   nothing.
## - While the arc shows, turning the stick chooses which way the user will face there (T-313): forward keeps the present heading, and the
##   arrow on the ground shows it. The turn goes in steps of [constant FACING_STEP_DEG] and is made by the jump, never before it.
## - A teleport moves the origin so that the head's floor point (the head's position, dropped to the origin's floor) lands on the target. A
##   fade of [constant FADE_S] covers it.
## - Entering from the cab puts the user on the ground beside the track at the train's station, facing along increasing stations:
##   [constant SIDE_M] to the right, or the first of [constant SIDES_M] with ground to stand on near the track's height (T-313); from the desktop (or no mode), on the ground below where the head is. A station jump goes to the same spot as
##   entering from the cab, at that station.
##
## Targets and the anchor are float64 and base-relative; only the arc and the pointing collision work in render space, near the viewer.

const AIM_THRESHOLD := 0.7
## The stick held at least this far out still aims; nearer the middle it has been let go.
const AIM_HOLD := 0.4
const FACING_STEP_DEG := 15.0
## A car's body box reaches down to the rails.
const UNDER_CAR_M := 1.3
const SIDE_M := 3.5
## Where to stand beside the track, metres to the right (negative: to the left), the first that is ground to stand on.
const SIDES_M: Array[float] = [SIDE_M, -SIDE_M, 5.0, -5.0, 7.0, -7.0]
## Ground this much above or below the track is not beside it.
const SIDE_HEIGHT_M := 2.5
const FADE_S := 0.1
## The ground under a point is looked for from this far above it to this far below.
const PROBE_UP_M := 50.0
const PROBE_DOWN_M := 2000.0

var _aiming := false
var _aim_ready := true  # the stick came back to the middle since it last did something else
var _jumps := 0
var _spot := PackedFloat64Array()  # where the user last came to stand
var _facing := 0.0  # radians, how far the jump turns the user, positive to the left
var _last := {}
var _fade_left := 0.0
var _teleports := 0


func enter(rig: XrRig, from_mode: int) -> void:
	_aiming = false
	_aim_ready = false
	_facing = 0.0
	_last = {}
	rig.arc().hide_arc()
	var playback := rig.playback()
	if from_mode == XrRig.Mode.CAB and rig.table() != null and playback != null and is_instance_valid(playback) and playback.is_bound():
		place_beside_track(rig, playback.lead_station())
		return
	var head := rig.head_position64()
	var ground := ground_below(rig, head)
	teleport_to(rig, PackedFloat64Array([head[0], ground, head[2]]))


## One frame: the arc while the stick is held forward, the teleport when it is let go, and the fade.
func update(rig: XrRig, input: XrInput, delta: float) -> void:
	_fade_left = maxf(_fade_left - delta, 0.0)
	rig.set_fade(_fade_left / FADE_S)
	var stick := input.axis(input.pointing)
	var held := stick.length()
	if not _aiming:
		if held < AIM_HOLD:
			_aim_ready = true
		elif absf(stick.x) > AIM_THRESHOLD:
			_aim_ready = false
	if _aiming and held >= AIM_HOLD or not _aiming and _aim_ready and stick.y > AIM_THRESHOLD:
		_aiming = true
		# A stick on its way back to the middle no longer says where to face.
		if held > AIM_THRESHOLD:
			_facing = facing_of(stick)
		var aim := rig.tracking_to_world() * input.pose(input.pointing, &"aim")
		_last = TeleportArc.trace(aim.origin, -aim.basis.z, cast_with_train.bind(rig))
		_last["facing"] = rig.head_yaw() + _facing
		rig.arc().show_result(_last, rig.head_render(), rig.text_scale())
		return
	if not _aiming:
		return
	_aiming = false
	rig.arc().hide_arc()
	if bool(_last.get("valid", false)):
		if _facing != 0.0:
			rig.turn_about_head(_facing)
		_jumps += 1
		teleport_to(rig, Origin.render_to_base((_last["hit"] as Dictionary)["position"]))
	_facing = 0.0
	_last = {}


## How far a jump turns the user for the stick at `stick`: none straight forward, and the stick's own angle from there, in steps.
static func facing_of(stick: Vector2) -> float:
	return -deg_to_rad(snappedf(rad_to_deg(atan2(stick.x, stick.y)), FACING_STEP_DEG))


func is_aiming() -> bool:
	return _aiming


## The last arc cast while aiming: `{points, hit, valid}`, or empty.
func last_arc() -> Dictionary:
	return _last.duplicate()


## How many teleports have landed.
func teleport_count() -> int:
	return _teleports


## How many of them the user made with the arc: Show me how waits for one.
func jump_count() -> int:
	return _jumps


## Where the user last came to stand (float64, base-relative), or empty: Recentre returns there when nothing lies under them.
func last_spot() -> PackedFloat64Array:
	return _spot


## Moves the origin so that the head's floor point lands on `target` (float64, base-relative), keeping the yaw, and starts the fade.
func teleport_to(rig: XrRig, target: PackedFloat64Array) -> void:
	var head := rig.basis * rig.camera().position
	rig.place_at(PackedFloat64Array([target[0] - float(head.x), target[1] + rig.lift(), target[2] - float(head.z)]), rig.yaw())
	_spot = target.duplicate()
	_fade_left = FADE_S
	rig.set_fade(1.0)
	_teleports += 1


## Puts the head's floor point on the ground [constant SIDE_M] to the right of the track at `station_m`, facing along increasing
## stations.
func place_beside_track(rig: XrRig, station_m: float) -> void:
	var table := rig.table()
	if table == null or table.row_count() < 2:
		return
	var s := clampf(station_m, table.station_start(), table.station_end())
	var centre := table.position64_at(s)
	var ahead := table.position64_at(minf(s + 1.0, table.station_end()))
	var behind := table.position64_at(maxf(s - 1.0, table.station_start()))
	var forward := Vector3(ahead[0] - behind[0], 0.0, ahead[2] - behind[2]).normalized()
	var right := forward.cross(Vector3.UP).normalized()
	var spot := Origin.offset64(centre, right, SIDE_M)
	var ground := ground_below(rig, spot, centre[1])
	for side in SIDES_M:
		var candidate := Origin.offset64(centre, right, side)
		var hit := hit_below(rig, candidate)
		if TeleportArc.is_valid(hit) and absf(Origin.render_to_base(hit["position"])[1] - centre[1]) <= SIDE_HEIGHT_M:
			spot = candidate
			ground = Origin.render_to_base(hit["position"])[1]
			break
	var yaw := atan2(-forward.x, -forward.z)
	rig.place_at(rig.anchor(), yaw)
	teleport_to(rig, PackedFloat64Array([spot[0], ground, spot[2]]))


func station_jump(rig: XrRig, station_m: float) -> void:
	place_beside_track(rig, station_m)


## The height (float64, base-relative) of the ground under the base-relative point `at`: the first pointing hit straight down from
## [constant PROBE_UP_M] above it, or `fallback` (the point's own height when not given) when nothing is there yet.
static func ground_below(rig: XrRig, at: PackedFloat64Array, fallback: float = NAN) -> float:
	var hit := hit_below(rig, at)
	if hit.is_empty():
		return at[1] if is_nan(fallback) else fallback
	return Origin.render_to_base(hit["position"])[1]


## [method XrRig.cast] with the bound train in the way (T-313): the pointing collision has no vehicles, and a jump must not end in or under
## the train. Each car is the box of its body, down to the rails.
static func cast_with_train(from: Vector3, to: Vector3, rig: XrRig) -> Dictionary:
	var hit := rig.cast(from, to)
	var trainset := rig.subject()
	if trainset == null or not is_instance_valid(trainset):
		return hit
	for index in trainset.car_count():
		var body := trainset.car(index).body()
		var pose := XrPointingCollision.world_local(body)
		var inside := pose.affine_inverse()
		var box := body.get_aabb()
		box.position.y -= UNDER_CAR_M
		box.size.y += UNDER_CAR_M
		# A user who is inside a car can leave it, but not land in it again.
		if box.has_point(inside * from):
			if not hit.is_empty() and box.has_point(inside * (hit["position"] as Vector3)):
				hit["kind"] = "train"
			continue
		var met: Variant = box.intersects_segment(inside * from, inside * to)
		if met == null:
			continue
		var at := pose * (met as Vector3)
		if hit.is_empty() or from.distance_to(at) < from.distance_to(hit["position"]):
			hit = {"position": at, "normal": Vector3.UP, "kind": "train", "distance": from.distance_to(at)}
	return hit


## Whether the point `at` (render space, world-node frame) is inside a car of any drawn train, or nearer to its sides than `margin_m`.
static func is_in_train(rig: XrRig, at: Vector3, margin_m: float) -> bool:
	var trains: Array = [rig.subject()]
	var playback := rig.playback()
	var plan := playback.plan() if playback != null and is_instance_valid(playback) else null
	if plan != null:
		for index in plan.drawn():
			trains.append(plan.train(index).node)
	for train: Variant in trains:
		if train == null or not is_instance_valid(train):
			continue
		for index in (train as TrainsetNode).car_count():
			var body := (train as TrainsetNode).car(index).body()
			var box := body.get_aabb()
			box.position.y -= UNDER_CAR_M
			box.size.y += UNDER_CAR_M
			if box.grow(margin_m).has_point(XrPointingCollision.world_local(body).affine_inverse() * at):
				return true
	return false


## The first pointing hit under the point `at`, probed from above it, or empty.
static func hit_below(rig: XrRig, at: PackedFloat64Array) -> Dictionary:
	var top := Origin.local(at[0], at[1] + PROBE_UP_M, at[2])
	return rig.cast(top, top + Vector3.DOWN * (PROBE_UP_M + PROBE_DOWN_M))

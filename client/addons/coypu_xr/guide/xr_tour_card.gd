class_name XrTourCard
extends XrPointedSurface
## The tour's one card (T-325, contract 2): what to do now, the button to do it with, and *Back*, *Skip*, *End* and *Leave VR*. It is a
## child of the rig, so it lives in the tracking space and rides, jumps and turns with the user.
##
## **Where it stands** ([method place_for]): at [constant DISTANCE_M] from the eyes, a little below their height, to the side of the free
## hand, and beside whatever the step points out. **It never hangs on the head**: it stands still while the user looks at it or at
## anything near it, whatever the head does. Only when it has been far to the side for [constant AWAY_S] (or behind, or left behind by a
## step), or hides what the step points out, does it move, at [constant SPEED_DEG_S] at the most where it is seen, starting and stopping
## softly; it comes round the user's back rather than across their view, and stops there as soon as they look at it. A head that comes through it
## sees it fade.
##
## Its pixels cover the panel's angles ([XrPanelStyle]) at that distance, times the user's text size.

signal back_pressed()
signal skip_pressed()
signal end_pressed()
signal leave_pressed()
## One of the step's own buttons was pressed: its id.
signal action_pressed(id: StringName)

const SIZE_PX := Vector2i(960, 540)
const PRIORITY := 2
const DISTANCE_M := 1.4
const NEAREST_M := 1.2
const FARTHEST_M := 1.6
## The card's middle below the eyes.
const BELOW_DEG := 9.0
## Between straight ahead and the card's near edge, and how much farther out it may stand to keep clear of a marked thing.
const CLEAR_DEG := 11.0
const FARTHER_DEG: Array[float] = [0.0, 12.0, 24.0]
## Kept free round a marked thing when a place is chosen.
const MARGIN_DEG := 4.0
## Farther to the side than this it is out of sight, and follows after a while.
const AWAY_DEG := 62.0
## Higher or lower than its place by more than this, because the user sat down or stood up, it follows too.
const HIGH_DEG := 14.0
const AWAY_S := 0.7
## The ray on it holds it, unless the ray is meant for what lies behind it: then it makes way after this long.
const UNDER_RAY_S := 1.5
## Out of reach by more than this it follows too, looked at or not.
const TOO_NEAR_M := 0.6
const TOO_FAR_M := 2.2
const SPEED_DEG_S := 45.0
## Beside and behind the user, where nobody sees it.
const UNSEEN_DEG := 75.0
const UNSEEN_DEG_S := 150.0
const SLOWEST_DEG_S := 6.0
const SPEED_M_S := 0.8
## A head this near sees through the card, and nearer it does not see it at all.
const FADE_FROM_M := 0.5
const FADE_TO_M := 0.3
const APPEAR_S := 0.25
## The card draws itself again in this many of the app's frames after something on it changed.
const FRESH_FRAMES := 4
## A marked thing outside these is out of the view: the card's arrow shows the way.
const VIEW_AZ_DEG := 38.0
const VIEW_EL_DEG := 32.0

var _ui := XrTourCardUi.new()
var _text_scale := 1.0
var _goal := Vector2.ZERO  # azimuth about the vertical and elevation, degrees, seen from the head
var _goal_yaw := 0.0  # the heading the goal is seen from
var _speed := 0.0
var _moving := false
var _behind := false  # the way there leads round the user's back
var _away_s := 0.0
var _appeared := 0.0
var _fresh_until := 0
var _was_hovered := false
var _keep_clear := PackedVector3Array()
var _side := -1.0


func _init() -> void:
	name = "TourCard"
	_build_surface("CardViewport", _ui, SIZE_PX, quad_m(), PRIORITY)
	_ui.changed.connect(_refresh)
	_ui.back_pressed.connect(back_pressed.emit)
	_ui.skip_pressed.connect(skip_pressed.emit)
	_ui.end_pressed.connect(end_pressed.emit)
	_ui.leave_pressed.connect(leave_pressed.emit)
	_ui.action_pressed.connect(action_pressed.emit)


func ui() -> XrTourCardUi:
	return _ui


## The card's size at [constant DISTANCE_M]: a pixel covers the angle it covers on the panel.
static func quad_m() -> Vector2:
	return Vector2(SIZE_PX) / XrPanelStyle.SIZE_PX.x * XrPanelStyle.PANEL_M.x * DISTANCE_M / XrPanelStyle.READ_M


## Half the card's width and height, in degrees, with the text `scale`.
static func half_deg(scale_of_text: float) -> Vector2:
	var half := quad_m() * scale_of_text * 0.5
	return Vector2(rad_to_deg(atan(half.x / DISTANCE_M)), rad_to_deg(atan(half.y / DISTANCE_M)))


func set_text_scale(value: float) -> void:
	if value == _text_scale:
		return
	_text_scale = value
	scale = Vector3.ONE * value


## Shows the card at once where it belongs for the head at `head`: at the start, after Recentre, and when the headset is put on again.
## `keep_clear` are the points of the tracking space it must not hide, and `side` the free hand's: -1 left, 1 right.
func open_at(head: Transform3D, keep_clear: PackedVector3Array, side: float) -> void:
	visible = true
	_keep_clear = keep_clear
	_side = side
	_moving = false
	_away_s = 0.0
	_appeared = 0.0
	_refresh()
	_pose(head, place_for(head, keep_clear, side, _text_scale), DISTANCE_M)
	_draw_state(head)


func close() -> void:
	visible = false
	_was_hovered = false
	_viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED


## One frame. `hovered` is whether the ray is on the card: it never moves away from under it.
func update(head: Transform3D, keep_clear: PackedVector3Array, side: float, hovered: bool, delta: float) -> void:
	if not visible:
		return
	_keep_clear = keep_clear
	_side = side
	_appeared = minf(_appeared + delta, APPEAR_S)
	_follow(head, hovered, delta)
	_draw_state(head)
	if _was_hovered and not hovered:
		_refresh()  # the button the ray has left is drawn without its light
	_was_hovered = hovered
	_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS if hovered or Engine.get_process_frames() < _fresh_until \
			else SubViewport.UPDATE_DISABLED


func _refresh() -> void:
	_fresh_until = Engine.get_process_frames() + FRESH_FRAMES


func is_moving() -> bool:
	return _moving


func _follow(head: Transform3D, hovered: bool, delta: float) -> void:
	var seen := angles_of(head, position)
	var distance := position.distance_to(head.origin)
	var hides := hides_any(head)
	var out_of_reach := distance < TOO_NEAR_M or distance > TOO_FAR_M
	var looked_at := hovered or hit_distance(head.origin, -head.basis.z) != INF
	if _moving:
		if looked_at and _behind and not hides and distance >= NEAREST_M and distance <= FARTHEST_M:
			_moving = false
			return
		_step(head, seen, distance, delta)
		return
	var in_place := absf(seen.x) <= AWAY_DEG and absf(seen.y + BELOW_DEG) <= HIGH_DEG and distance >= NEAREST_M and distance <= FARTHEST_M
	var wanted := hides or out_of_reach or not in_place and not looked_at
	_away_s = _away_s + delta if wanted else 0.0
	if _away_s >= (AWAY_S if not hovered else UNDER_RAY_S if hides else INF):
		_away_s = 0.0
		_moving = true
		_speed = 0.0
		_goal = place_for(head, _keep_clear, _side, _text_scale)
		_goal_yaw = yaw_of(head)
		_behind = absf(seen.x) > AWAY_DEG


## One frame of a move round the head, faster in the middle than at its ends.
func _step(head: Transform3D, seen: Vector2, distance: float, delta: float) -> void:
	var turned := rad_to_deg(angle_difference(yaw_of(head), _goal_yaw))
	var goal := Vector2(_goal.x - turned, _goal.y)
	if absf(goal.x) > AWAY_DEG:
		_goal = place_for(head, _keep_clear, _side, _text_scale)
		_goal_yaw = yaw_of(head)
		goal = _goal
	var round_by := wrapf(goal.x - seen.x, -180.0, 180.0)
	if _behind and goal.x * seen.x < 0.0:
		round_by = goal.x - seen.x + (360.0 if seen.x > 0.0 else -360.0)
	var left := Vector2(round_by, goal.y - seen.y)
	var most := UNSEEN_DEG_S if absf(seen.x) > UNSEEN_DEG else SPEED_DEG_S
	_speed = minf(_speed + SPEED_DEG_S * 2.0 * delta, clampf(left.length() * 2.5, SLOWEST_DEG_S, most))
	var by := left.limit_length(_speed * delta)
	var nearer := move_toward(distance, DISTANCE_M, SPEED_M_S * delta)
	_pose(head, seen + by, nearer)
	if left.length() <= by.length() + 1e-4 and is_equal_approx(nearer, DISTANCE_M):
		_moving = false


## Where the card belongs for the head at `head`, as azimuth (to the right) and elevation in degrees: on the free hand's `side`, beside
## the points `keep_clear`, or on the other side, or where it hides the fewest of them.
static func place_for(head: Transform3D, keep_clear: PackedVector3Array, side: float, scale_of_text: float) -> Vector2:
	var half := half_deg(scale_of_text)
	var best := Vector2(side * (half.x + CLEAR_DEG), -BELOW_DEG)
	var fewest := keep_clear.size() + 1
	for to_side: float in [side, -side]:
		for farther in FARTHER_DEG:
			var place := Vector2(to_side * (half.x + CLEAR_DEG + farther), -BELOW_DEG)
			var hidden := 0
			for point in keep_clear:
				if covers(place, half, angles_of(head, point), MARGIN_DEG):
					hidden += 1
			if hidden < fewest:
				fewest = hidden
				best = place
	return best


## Whether a card of `half` degrees at `place` covers what is seen at `seen`, with `margin` degrees round it.
static func covers(place: Vector2, half: Vector2, seen: Vector2, margin: float) -> bool:
	return absf(wrapf(seen.x - place.x, -180.0, 180.0)) <= half.x + margin and absf(seen.y - place.y) <= half.y + margin


## Whether the card, where it stands now, hides one of the points it should keep clear of.
func hides_any(head: Transform3D) -> bool:
	for point in _keep_clear:
		var to := point - head.origin
		if hit_distance(head.origin, to.normalized()) < to.length():
			return true
	return false


## The head's heading about the vertical, radians, also for a head that looks straight down or up.
static func yaw_of(head: Transform3D) -> float:
	var forward := -head.basis.z
	if Vector2(forward.x, forward.z).length() < 0.2:
		forward = head.basis.y * (1.0 if forward.y < 0.0 else -1.0)
	return atan2(-forward.x, -forward.z)


## Where the point `at` is seen from `head`: degrees to the right of the head's heading, and above the eyes' level.
static func angles_of(head: Transform3D, at: Vector3) -> Vector2:
	var to := Basis(Vector3.UP, -yaw_of(head)) * (at - head.origin)
	return Vector2(rad_to_deg(atan2(to.x, -to.z)), rad_to_deg(atan2(to.y, Vector2(to.x, to.z).length())))


## Which way the point `at` lies when it is out of the view of `head`: a unit vector, x to the right and y up; zero when it is in view.
static func way_to(head: Transform3D, at: Vector3) -> Vector2:
	var seen := angles_of(head, at)
	var gaze := angles_of(head, head.origin - head.basis.z)
	if absf(seen.x) > VIEW_AZ_DEG:
		return Vector2(signf(seen.x), 0.0)
	if absf(seen.y - gaze.y) > VIEW_EL_DEG:
		return Vector2(0.0, signf(seen.y - gaze.y))
	return Vector2.ZERO


func _pose(head: Transform3D, seen: Vector2, distance: float) -> void:
	var turn := Basis(Vector3.UP, yaw_of(head) - deg_to_rad(seen.x)) * Basis(Vector3.RIGHT, deg_to_rad(seen.y))
	transform = Transform3D(turn.scaled(Vector3.ONE * _text_scale), head.origin - turn.z * distance)


func _draw_state(head: Transform3D) -> void:
	var near := smoothstep(FADE_TO_M, FADE_FROM_M, position.distance_to(head.origin))
	_material.albedo_color = Color(1.0, 1.0, 1.0, near * _appeared / APPEAR_S)

class_name DrawDistance
extends RefCounted
## How far the 3D view draws (T-340): one distance in metres for each mode of looking, chosen by the user, and what follows from it.
##
## The composition root says each frame which mode is in use and what it reaches from where ([method use], [method set_reach]). Everything
## that has a limit of its own reads it here: the terrain and the surroundings choose and free their tiles by [method reach] around
## [method centre], and the cables, the names, the trees and the buildings keep their own proportions through [method limit].
##
## The land ends in haze ([method set_haze]), a term of each surface's own shader and no screen effect. Its curve is that of the air the looks
## had before at the far preset, and it is steeper for a short distance, so that what is near stays clear.

const VIEW := &"view"
const CAB := &"cab"
const WALK := &"walk"
const TABLE := &"table"
const MODES: Array[StringName] = [VIEW, CAB, WALK, TABLE]
const NEAR_M := 1500
const MEDIUM_M := 5000
const FULL_M := 20000
const PRESETS: Array[int] = [NEAR_M, MEDIUM_M, FULL_M]
const DEFAULTS := {VIEW: FULL_M, CAB: MEDIUM_M, WALK: MEDIUM_M, TABLE: FULL_M}
## The group of the nodes with limits of their own that are set once and not each frame: each has `follow_draw_distance()`.
const FOLLOWERS := &"coypu_draw_distance"
const LEAST_M := 500
const MOST_M := 20000
## What is already drawn stays until it is this much farther away than the reach, so that a step back and forth loads nothing twice.
const KEEP := 1.15
## The far plane lies just behind the end of the haze.
const FAR_PLANE := 1.02
## The haze's curve at the shortest distances and at the far preset.
const CURVE_NEAR := 1.5
const CURVE_FAR := 0.75
## Where the haze of the engineering look begins, as a part of the reach: its land stays clear before.
const PLAIN_FROM := 0.7

static var _mode := VIEW
static var _setting := float(FULL_M)
static var _reach := INF
static var _centre: Variant = null
static var _track_least := 0.0


## The distance `metres` as a mode can have it: a whole number of metres in the range.
static func clamp_m(metres: float) -> int:
	return clampi(roundi(metres), LEAST_M, MOST_M)


## The mode in use is `mode`, set to `metres`. Returns whether that changed anything.
static func use(mode: StringName, metres: float) -> bool:
	if mode == _mode and metres == _setting:
		return false
	_mode = mode
	_setting = metres
	return true


static func mode() -> StringName:
	return _mode


static func setting() -> float:
	return _setting


## How the separate limits follow the setting: 1 at the mode's default, by the cube root of the ratio beside it, so that near things
## do not vanish with a short distance.
static func follow() -> float:
	return pow(_setting / float(DEFAULTS[_mode]), 1.0 / 3.0)


## The limit of a thing that has the limit `own_m` of its own; 0 stays 0, which is none.
static func limit(own_m: float) -> float:
	return minf(own_m * follow(), _setting)


## The view reaches `reach_m` from `centre` (render space), or from the eye when that is null. `track_least_m` is how far from the eye the
## track shows at least: on the table the eye is far above a small model.
static func set_reach(reach_m: float, centre_at: Variant = null, track_least_m: float = 0.0) -> void:
	_reach = reach_m
	_centre = centre_at
	_track_least = track_least_m


static func reach() -> float:
	return _reach


## The point the reach is measured from (render space), for an eye at `eye`.
static func centre(eye: Vector3) -> Vector3:
	return eye if _centre == null else _centre as Vector3


## How far from the eye a piece of track shows that has the limit `own_m`.
static func track_limit(own_m: float) -> float:
	return maxf(limit(own_m), _track_least)


## Back to what a process starts with, for the tests.
static func reset() -> void:
	_mode = VIEW
	_setting = float(FULL_M)
	set_reach(INF)


## The curve of the haze for a view that reaches `reach_m`.
static func curve_for(reach_m: float) -> float:
	var t := clampf(log(reach_m / MEDIUM_M) / log(float(FULL_M) / MEDIUM_M), 0.0, 1.0)
	return lerpf(CURVE_NEAR, CURVE_FAR, t)


## The share of haze over a thing `distance_m` away, as the renderer works it out.
static func haze_at(distance_m: float, reach_m: float, plain: bool) -> float:
	return pow(smoothstep(PLAIN_FROM * reach_m if plain else 0.0, reach_m, distance_m), 1.0 if plain else curve_for(reach_m))


## Ends the land of `environment` in haze at `reach_m`; `plain` is the engineering look's, which only fades out the end. A view without
## an end (the plan) has none.
static func set_haze(environment: Environment, reach_m: float, plain: bool) -> void:
	var end := reach_m if is_finite(reach_m) else 1.0e9
	var begin := PLAIN_FROM * end if plain else 0.0
	if environment.fog_mode == Environment.FOG_MODE_DEPTH and is_equal_approx(environment.fog_depth_end, end) and is_equal_approx(environment.fog_depth_begin, begin):
		return
	environment.fog_mode = Environment.FOG_MODE_DEPTH
	environment.fog_density = 1.0
	environment.fog_depth_begin = begin
	environment.fog_depth_end = end
	environment.fog_depth_curve = 1.0 if plain else curve_for(end)


## The names of the modes, as Settings and the panel in VR write them.
static func mode_name(of_mode: StringName) -> String:
	match of_mode:
		CAB:
			return TranslationServer.translate("Cab")
		WALK:
			return TranslationServer.translate("Walk")
		TABLE:
			return TranslationServer.translate("Table", "table-top")
	return TranslationServer.translate("3D view")


## The name of the preset `metres` is, or "" when it is none.
static func preset_name(metres: int) -> String:
	match metres:
		NEAR_M:
			return TranslationServer.translate("Near", "drawing distance")
		MEDIUM_M:
			return TranslationServer.translate("Medium", "drawing distance")
		FULL_M:
			return TranslationServer.translate("Far", "drawing distance")
	return ""


## The next preset after `metres`, from the farthest back to the nearest: what the panel's button chooses.
static func next_preset(metres: int) -> int:
	for preset in PRESETS:
		if preset > metres:
			return preset
	return PRESETS[0]

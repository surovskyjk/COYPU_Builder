class_name SurfaceGlobals
extends RefCounted
## The values every patterned surface of the presentation and VR looks shares (T-318), as global shader parameters:
## - `coypu_world_shift`: the render origin in whole metres. A pattern is made from the drawn position plus this shift, the place in the
##   project, so no pattern moves when the render origin does (F408). Whole metres are exact in float32, so a pattern that adds the
##   shift's own fraction of a tile to a small drawn position loses nothing far from the base point.
## - `coypu_daylight`: 1 by day, falling to 0 as the sun goes down; lit windows show as it falls.
## - `coypu_drawn_to_world` and `coypu_metres_per_drawn`: from what is drawn to the world, for a model on VR's table (T-340), whose
##   patterns are laid in metres of the world like all others. The identity and 1 everywhere else.
## - `coypu_own_sky`: 1 where the environment gives surfaces no sky to reflect (VR), so water and glass add a sky of their own.

const SHIFT_PARAM := &"coypu_world_shift"
const PLACE_PARAM := &"coypu_drawn_to_world"
const METRES_PARAM := &"coypu_metres_per_drawn"
const DAYLIGHT_PARAM := &"coypu_daylight"
const OWN_SKY_PARAM := &"coypu_own_sky"
## The sun's elevations between which the daylight goes: lamps are lit well before the sun has set.
const DUSK_DEG := 3.0
const DAY_DEG := 9.0

static var _registered := false
static var _values := {SHIFT_PARAM: Vector3.ZERO, DAYLIGHT_PARAM: 1.0, OWN_SKY_PARAM: 0.0, PLACE_PARAM: Transform3D.IDENTITY, METRES_PARAM: 1.0}


## Registers the parameters once per process and follows the render origin from then on.
static func register() -> void:
	if _registered:
		return
	_registered = true
	RenderingServer.global_shader_parameter_add(SHIFT_PARAM, RenderingServer.GLOBAL_VAR_TYPE_VEC3, _values[SHIFT_PARAM])
	RenderingServer.global_shader_parameter_add(DAYLIGHT_PARAM, RenderingServer.GLOBAL_VAR_TYPE_FLOAT, _values[DAYLIGHT_PARAM])
	RenderingServer.global_shader_parameter_add(OWN_SKY_PARAM, RenderingServer.GLOBAL_VAR_TYPE_FLOAT, _values[OWN_SKY_PARAM])
	RenderingServer.global_shader_parameter_add(PLACE_PARAM, RenderingServer.GLOBAL_VAR_TYPE_TRANSFORM, _values[PLACE_PARAM])
	RenderingServer.global_shader_parameter_add(METRES_PARAM, RenderingServer.GLOBAL_VAR_TYPE_FLOAT, _values[METRES_PARAM])
	Origin.origin_shifted.connect(_follow_origin)
	_follow_origin(Vector3.ZERO)


## The value last set, as the shaders have it.
static func value(param: StringName) -> Variant:
	return _values[param]


## The share of daylight at a sun `elevation_deg` high.
static func daylight_at(elevation_deg: float) -> float:
	return smoothstep(DUSK_DEG, DAY_DEG, elevation_deg)


static func set_daylight(share: float) -> void:
	_write(DAYLIGHT_PARAM, share)


static func set_own_sky(on: bool) -> void:
	_write(OWN_SKY_PARAM, 1.0 if on else 0.0)


## The world is drawn by `world_node`, the world node's transform, one drawn metre being `metres` of it.
static func set_drawn_place(world_node: Transform3D, metres: float) -> void:
	_write(PLACE_PARAM, world_node.affine_inverse())
	_write(METRES_PARAM, metres)


static func _follow_origin(_delta: Vector3) -> void:
	var origin := Origin.render_origin()
	_write(SHIFT_PARAM, Vector3(origin[0], origin[1], origin[2]))


static func _write(param: StringName, value: Variant) -> void:
	if _values[param] == value:
		return
	_values[param] = value
	RenderingServer.global_shader_parameter_set(param, value)

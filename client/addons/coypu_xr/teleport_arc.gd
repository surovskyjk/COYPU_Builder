class_name TeleportArc
extends Node3D
## The teleport arc of the walkthrough (T-238, contract 5): a parabola from the pointing hand's aim pose, thrown at [constant SPEED_M_S] with
## gravity [constant GRAVITY_M_S2], sampled every [constant SAMPLE_S] for at most [constant MAX_S]. Each segment between two samples is
## cast against the pointing collision, and the arc stops at the first hit.
##
## A hit is valid ground when its normal is within [constant MAX_SLOPE_DEG] of up and its kind is one of [constant VALID_KINDS]. The
## node draws the arc to its end as a ribbon, and at the target a disc with an arrow the way the user will face, in the valid colour, or
## a red ring with the reason beside it (T-313).
##
## The samples are the throw's offsets from the aim point, computed in 64-bit scalars ([method offsets]); only a sample's sum with the
## aim point is narrowed. The node draws in render space relative to the world node, as the pointing collision casts.

const SPEED_M_S := 8.0
const GRAVITY_M_S2 := 9.81
const SAMPLE_S := 0.05
const MAX_S := 2.0
const MAX_SLOPE_DEG := 30.0
const VALID_KINDS: Array[String] = ["terrain", "corridor", "structure", "platform", "context_ground", XrLevelGround.KIND]
## What is below the level ground by no more than this is stood on instead, such as the foot of a bank.
const UNDER_LEVEL_M := 3.0
static var VALID_COLOUR := CoypuLook.dark(&"accent")
static var INVALID_COLOUR := CoypuLook.dark(&"error")
const RING_RADIUS_M := 0.3
const RING_WIDTH_M := 0.045
const RING_SEGMENTS := 32
const RIBBON_M := 0.02
const ARROW_M := 0.62
## The reason's text: this high for the eye, in degrees, however far the target is.
const REASON_DEG := 1.5
## Why a target is refused ([method reason_of]); [method reason_text] gives its sentence.
const NOTHING := "xr.arc_nothing"
const STEEP := "xr.arc_steep"
const NOT_GROUND := "xr.arc_not_ground"

var _mesh := ImmediateMesh.new()
var _drawn := MeshInstance3D.new()
var _material := StandardMaterial3D.new()
var _result := {}
var _reason := Label3D.new()


func _init() -> void:
	name = "TeleportArc"
	top_level = true
	_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_material.vertex_color_use_as_albedo = true
	_material.no_depth_test = true
	_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_material.cull_mode = BaseMaterial3D.CULL_DISABLED
	_material.render_priority = 8
	_drawn.name = "Arc"
	_drawn.mesh = _mesh
	_drawn.material_override = _material
	_drawn.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_drawn)
	_reason.name = "Reason"
	_reason.no_depth_test = true
	_reason.render_priority = 10
	_reason.outline_render_priority = 9
	_reason.font_size = 48
	_reason.outline_size = 14
	_reason.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_reason.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_reason)
	visible = false


## The number of samples of a full arc: one every [constant SAMPLE_S] from 0 to [constant MAX_S], both ends included.
static func sample_count() -> int:
	return int(round(MAX_S / SAMPLE_S)) + 1


## The arc's offsets from the aim point, x, y, z per sample, in 64-bit scalars: `d · v · t − ½ · g · t² · up` at `t = i · SAMPLE_S`.
static func offsets(direction: Vector3) -> PackedFloat64Array:
	var d := direction.normalized()
	var dx := float(d.x)
	var dy := float(d.y)
	var dz := float(d.z)
	var out := PackedFloat64Array()
	out.resize(3 * sample_count())
	for i in sample_count():
		var t := float(i) * SAMPLE_S
		out[3 * i] = dx * SPEED_M_S * t
		out[3 * i + 1] = dy * SPEED_M_S * t - 0.5 * GRAVITY_M_S2 * t * t
		out[3 * i + 2] = dz * SPEED_M_S * t
	return out


## The arc's samples from `origin` (render space) thrown along `direction`.
static func samples(origin: Vector3, direction: Vector3) -> PackedVector3Array:
	var steps := offsets(direction)
	var out := PackedVector3Array()
	out.resize(sample_count())
	for i in sample_count():
		out[i] = Vector3(float(origin.x) + steps[3 * i], float(origin.y) + steps[3 * i + 1], float(origin.z) + steps[3 * i + 2])
	return out


## Casts the arc from `origin` along `direction`, segment by segment, with `cast` (`(from: Vector3, to: Vector3) -> Dictionary`, the
## pointing collision's [method XrPointingCollision.cast]). Returns `{points, hit, valid}`: the samples up to the hit, the hit itself
## at the end, the hit (empty when the arc met nothing) and whether it is valid ground. The level ground of a project without terrain counts
## only where the arc meets nothing to stand on just below it.
static func trace(origin: Vector3, direction: Vector3, cast: Callable) -> Dictionary:
	var all := samples(origin, direction)
	var points := PackedVector3Array([all[0]])
	var level := {}
	for i in range(1, all.size()):
		var hit: Dictionary = cast.call(all[i - 1], all[i])
		if not level.is_empty():
			var under: Vector3 = level["hit"]["position"]
			if under.y - all[i - 1].y > UNDER_LEVEL_M:
				break
			if is_valid(hit):
				points.append(hit["position"])
				return {"points": points, "hit": hit, "valid": true}
		elif String(hit.get("kind", "")) == XrLevelGround.KIND:
			level = {"points": points + PackedVector3Array([hit["position"]]), "hit": hit, "valid": is_valid(hit)}
		elif not hit.is_empty():
			points.append(hit["position"])
			return {"points": points, "hit": hit, "valid": is_valid(hit)}
		points.append(all[i])
	if not level.is_empty():
		return level
	return {"points": points, "hit": {}, "valid": false}


## Whether `hit` is ground to stand on: its normal within [constant MAX_SLOPE_DEG] of up, and its kind one of [constant VALID_KINDS].
static func is_valid(hit: Dictionary) -> bool:
	if hit.is_empty() or not VALID_KINDS.has(String(hit.get("kind", ""))):
		return false
	var normal: Vector3 = hit.get("normal", Vector3.ZERO)
	if normal.length_squared() == 0.0:
		return false
	return normal.normalized().dot(Vector3.UP) >= cos(deg_to_rad(MAX_SLOPE_DEG)) - 1e-9


## Why `result` is not a place to stand, as a key, or "" when it is.
static func reason_of(result: Dictionary) -> String:
	if bool(result.get("valid", false)):
		return ""
	var hit: Dictionary = result.get("hit", {})
	if hit.is_empty():
		return NOTHING
	return STEEP if VALID_KINDS.has(String(hit.get("kind", ""))) else NOT_GROUND


static func reason_text(key: String) -> String:
	match key:
		NOTHING:
			return TranslationServer.translate("Too far: aim nearer")
		STEEP:
			return TranslationServer.translate("Too steep to stand on")
		NOT_GROUND:
			return TranslationServer.translate("Not a place to stand")
	return ""


func shown_reason() -> String:
	return _reason.text if _reason.visible else ""


## Shows `result` (a [method trace] result, with `facing`, the yaw the user will have there): the arc, and at its end the place to stand, or
## why it is none. `eye` is the head (render space), for the size of the reason's text, times `text_scale`.
func show_result(result: Dictionary, eye := Vector3.ZERO, text_scale := 1.0) -> void:
	_result = result
	var world := Origin.world_node()
	global_transform = world.global_transform if world != null and world.is_inside_tree() else Transform3D.IDENTITY
	var valid := bool(result.get("valid", false))
	var colour := VALID_COLOUR if valid else INVALID_COLOUR
	var points: PackedVector3Array = result.get("points", PackedVector3Array())
	var hit: Dictionary = result.get("hit", {})
	_mesh.clear_surfaces()
	if points.size() >= 2:
		_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
		_ribbon(points, colour)
		if not hit.is_empty():
			_target(hit["position"], (hit.get("normal", Vector3.UP) as Vector3), colour, float(result.get("facing", 0.0)) if valid else NAN)
		_mesh.surface_end()
	_reason.visible = not valid
	if not valid and not points.is_empty():
		_reason.text = reason_text(reason_of(result))
		_reason.modulate = Color.WHITE
		var at := points[points.size() - 1]
		var distance := maxf(at.distance_to(eye), 0.5)
		_reason.pixel_size = 2.0 * distance * tan(deg_to_rad(REASON_DEG * text_scale * 0.5)) / _reason.font_size
		_reason.position = at + Vector3.UP * distance * 0.06
	visible = true


## The arc as a level ribbon across its own direction, so it shows from behind and from above.
func _ribbon(points: PackedVector3Array, colour: Color) -> void:
	var along := points[points.size() - 1] - points[0]
	var across := Vector3(-along.z, 0.0, along.x)
	across = (across.normalized() if across.length_squared() > 1e-8 else Vector3.RIGHT) * RIBBON_M * 0.5
	for i in range(1, points.size()):
		_quad(points[i - 1] - across, points[i] - across, points[i] + across, points[i - 1] + across, colour)


## The ring at the target, lying on the ground, filled lightly and with an arrow towards `facing` when the user can stand there.
func _target(at: Vector3, normal: Vector3, colour: Color, facing: float) -> void:
	var up := normal.normalized() if normal.length_squared() > 1e-8 else Vector3.UP
	var side := up.cross(Vector3.FORWARD if absf(up.dot(Vector3.FORWARD)) < 0.9 else Vector3.RIGHT).normalized()
	var other := side.cross(up)
	var centre := at + up * 0.03
	var inner := RING_RADIUS_M - RING_WIDTH_M
	for i in RING_SEGMENTS:
		var a := TAU * float(i) / RING_SEGMENTS
		var b := TAU * float(i + 1) / RING_SEGMENTS
		var from := side * cos(a) + other * sin(a)
		var to := side * cos(b) + other * sin(b)
		_quad(centre + from * inner, centre + from * RING_RADIUS_M, centre + to * RING_RADIUS_M, centre + to * inner, colour)
		if not is_nan(facing):
			_triangle(centre, centre + from * inner, centre + to * inner, Color(colour, 0.25))
	if is_nan(facing):
		return
	var forward := Basis(Vector3.UP, facing) * Vector3.FORWARD
	forward = (forward - up * forward.dot(up)).normalized()
	var right := forward.cross(up)
	# An arrowhead with a notch, from inside the disc to beyond the ring, so its direction reads from a low view too.
	var middle := centre + up * 0.01
	var tip := middle + forward * ARROW_M
	var notch := middle + forward * 0.12
	_triangle(notch, middle - forward * 0.08 + right * 0.2, tip, colour)
	_triangle(notch, tip, middle - forward * 0.08 - right * 0.2, colour)


func _quad(a: Vector3, b: Vector3, c: Vector3, d: Vector3, colour: Color) -> void:
	_triangle(a, b, c, colour)
	_triangle(a, c, d, colour)


func _triangle(a: Vector3, b: Vector3, c: Vector3, colour: Color) -> void:
	for at: Vector3 in [a, b, c]:
		_mesh.surface_set_color(colour)
		_mesh.surface_add_vertex(at)


func hide_arc() -> void:
	_result = {}
	_mesh.clear_surfaces()
	_reason.visible = false
	visible = false


## The last result shown, or empty while hidden.
func result() -> Dictionary:
	return _result


func is_shown() -> bool:
	return visible

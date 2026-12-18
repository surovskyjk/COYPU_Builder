class_name TeleportArc
extends Node3D
## The teleport arc of the walkthrough (T-238, contract 5): a parabola from the right hand's aim pose, thrown at [constant SPEED_M_S] with
## gravity [constant GRAVITY_M_S2], sampled every [constant SAMPLE_S] for at most [constant MAX_S]. Each segment between two samples is
## cast against the pointing collision, and the arc stops at the first hit.
##
## A hit is valid ground when its normal is within [constant MAX_SLOPE_DEG] of up and its kind is one of [constant VALID_KINDS]. The
## node draws the arc to its end and a ring at the target, in the valid colour or in red.
##
## The samples are the throw's offsets from the aim point, computed in 64-bit scalars ([method offsets]); only a sample's sum with the
## aim point is narrowed. The node draws in render space relative to the world node, as the pointing collision casts.

const SPEED_M_S := 8.0
const GRAVITY_M_S2 := 9.81
const SAMPLE_S := 0.05
const MAX_S := 2.0
const MAX_SLOPE_DEG := 30.0
const VALID_KINDS: Array[String] = ["terrain", "corridor", "structure", "platform", "context_ground"]
const VALID_COLOUR := Color(0.25, 0.85, 1.0)
const INVALID_COLOUR := Color(1.0, 0.2, 0.15)
const RING_RADIUS_M := 0.3
const RING_SEGMENTS := 24

var _mesh := ImmediateMesh.new()
var _drawn := MeshInstance3D.new()
var _material := StandardMaterial3D.new()
var _result := {}


func _init() -> void:
	name = "TeleportArc"
	top_level = true
	_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_material.vertex_color_use_as_albedo = true
	_material.no_depth_test = true
	_material.render_priority = 8
	_drawn.name = "Arc"
	_drawn.mesh = _mesh
	_drawn.material_override = _material
	_drawn.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_drawn)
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
## at the end, the hit (empty when the arc met nothing) and whether it is valid ground.
static func trace(origin: Vector3, direction: Vector3, cast: Callable) -> Dictionary:
	var all := samples(origin, direction)
	var points := PackedVector3Array([all[0]])
	for i in range(1, all.size()):
		var hit: Dictionary = cast.call(all[i - 1], all[i])
		if not hit.is_empty():
			points.append(hit["position"])
			return {"points": points, "hit": hit, "valid": is_valid(hit)}
		points.append(all[i])
	return {"points": points, "hit": {}, "valid": false}


## Whether `hit` is ground to stand on: its normal within [constant MAX_SLOPE_DEG] of up, and its kind one of [constant VALID_KINDS].
static func is_valid(hit: Dictionary) -> bool:
	if hit.is_empty() or not VALID_KINDS.has(String(hit.get("kind", ""))):
		return false
	var normal: Vector3 = hit.get("normal", Vector3.ZERO)
	if normal.length_squared() == 0.0:
		return false
	return normal.normalized().dot(Vector3.UP) >= cos(deg_to_rad(MAX_SLOPE_DEG)) - 1e-9


## Shows `result` (a [method trace] result): the arc, and a ring at its hit, in the valid colour or red.
func show_result(result: Dictionary) -> void:
	_result = result
	var world := Origin.world_node()
	global_transform = world.global_transform if world != null and world.is_inside_tree() else Transform3D.IDENTITY
	var colour := VALID_COLOUR if bool(result.get("valid", false)) else INVALID_COLOUR
	var points: PackedVector3Array = result.get("points", PackedVector3Array())
	_mesh.clear_surfaces()
	if points.size() >= 2:
		_mesh.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
		for point in points:
			_mesh.surface_set_color(colour)
			_mesh.surface_add_vertex(point)
		_mesh.surface_end()
	var hit: Dictionary = result.get("hit", {})
	if not hit.is_empty():
		var centre: Vector3 = hit["position"]
		_mesh.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
		for i in RING_SEGMENTS + 1:
			var angle := TAU * float(i) / RING_SEGMENTS
			_mesh.surface_set_color(colour)
			_mesh.surface_add_vertex(centre + Vector3(cos(angle), 0.02, sin(angle)) * Vector3(RING_RADIUS_M, 1.0, RING_RADIUS_M))
		_mesh.surface_end()
	visible = true


func hide_arc() -> void:
	_result = {}
	_mesh.clear_surfaces()
	visible = false


## The last result shown, or empty while hidden.
func result() -> Dictionary:
	return _result


func is_shown() -> bool:
	return visible

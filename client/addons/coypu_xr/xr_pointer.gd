class_name XrPointer
extends Node3D
## The pointing hand's ray (T-238, contract 2): what it points at, a thin beam drawn to it and a dot where it ends (T-313).
##
## Each frame ([method update]) the ray leaves the hand's `aim` pose along its −Z. The wrist panel comes first: a ray that meets the
## shown panel drives it ([method XrPointedSurface.point]) and stops there. Otherwise the scene is asked through the pick dispatcher the scene
## injects ([method set_pick_ray], `main.pick_ray`), which casts against the pointing collision for the distance and resolves the entity
## the desktop would pick at that point. Without a dispatcher the pointing collision alone answers.
##
## [method hit] is `{position: PackedFloat64Array, normal: Vector3, entity_id: String, kind: String, distance: float}`, the position
## base-relative in float64 ([method Origin.render_to_base]), or an empty dictionary. The beam is drawn to the hit, or [constant FREE_M]
## long, fading out, when nothing is hit.
##
## In the table-top (T-238 B) the tracking space maps into the world frame with the model's scale, so the ray is cast in the world
## frame and its reach there is given to [method update]. A dispatcher set as taking the reach as a third argument (`main.pick_ray`) is
## asked once for the whole of it (T-240). Otherwise the dispatcher answers within [constant MAX_M] of where it is asked, so a longer
## reach is cast in pieces of that length, nearest first.

const MAX_M := 200.0
static var COLOUR := CoypuLook.dark(&"ink", 0.85)
const PANEL_KIND := "panel"
## The beam drawn when the ray meets nothing.
const FREE_M := 4.0
## The beam starts this wide, and stays about this wide for the eye, in radians, farther out; the dot is this large, in radians.
const BEAM_M := 0.0022
const BEAM_RAD := 0.0016
const DOT_RAD := 0.011
static var PRESSED_COLOUR := CoypuLook.dark(&"accent")

var _pick_ray := Callable()
var _takes_reach := false
var _collision: XrPointingCollision
var _hit := {}
var _on_desk := false
var _surface: XrPointedSurface  # the panel or the card the ray is on, or null
var _line := MeshInstance3D.new()
var _mesh := ImmediateMesh.new()
var _dot := MeshInstance3D.new()
var _dot_material := StandardMaterial3D.new()


func _init() -> void:
	name = "Pointer"
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	material.vertex_color_use_as_albedo = true
	material.cull_mode = BaseMaterial3D.CULL_DISABLED
	material.no_depth_test = true  # over the panel, which is drawn over everything; the dot is at the hit, so nothing of the beam lies beyond
	material.render_priority = 8
	_line.name = "Line"
	_line.mesh = _mesh
	_line.material_override = material
	_line.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_line)
	var ball := SphereMesh.new()
	ball.radius = 0.5
	ball.height = 1.0
	ball.radial_segments = 16
	ball.rings = 8
	_dot_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_dot_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_dot_material.no_depth_test = true
	_dot_material.render_priority = 9
	_dot.name = "Dot"
	_dot.mesh = ball
	_dot.material_override = _dot_material
	_dot.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_dot.visible = false  # until it meets something: it is a metre large and stands where the desktop camera may be
	add_child(_dot)


## The scene's pick dispatcher: `(origin: Vector3, direction: Vector3) -> Dictionary`, render space relative to the world node, answering
## as [method hit] does, or with `takes_reach` `(origin, direction, reach_m: float) -> Dictionary`, answering within the reach.
func set_pick_ray(pick_ray: Callable, takes_reach: bool = false) -> void:
	_pick_ray = pick_ray
	_takes_reach = takes_reach


func set_collision(collision: XrPointingCollision) -> void:
	_collision = collision


## The last frame's scene hit, or an empty dictionary (also while the ray is on the panel).
func hit() -> Dictionary:
	return _hit.duplicate()


## Whether the last frame's ray met the panel, or the tour's card (T-325): a trigger pulled there means nothing in the scene.
## A key on the driver's desk ([method end_at], T-327) is such a place too.
func on_panel() -> bool:
	return _surface != null or _on_desk


## Ends the ray `distance` metres out, on a key of the driver's desk: nothing behind it is hit.
func end_at(distance: float, trigger: bool) -> void:
	_on_desk = true
	_hit = {}
	_draw(distance, true, trigger)


func is_on(surface: XrPointedSurface) -> bool:
	return _surface == surface


## One frame: the ray from `aim` (the right hand's aim pose in the tracking space), the panel first, then the scene. `to_world` takes the
## tracking space to render space relative to the world node (the rig's transform there); `reach_m` is how far the ray reaches there.
## Nothing is met before `from_m` (T-340: where the ray comes over the table), nor at all when that is not before the reach.
func update(aim: Transform3D, to_world: Transform3D, panel: XrPointedSurface, trigger: bool, reach_m: float = MAX_M, from_m: float = 0.0) -> void:
	transform = aim
	_on_desk = false
	var direction := -aim.basis.z.normalized()
	_surface = panel if panel != null and panel.point(aim.origin, direction, trigger) else null
	if _surface != null:
		_hit = {}
		_draw(panel.hit_distance(aim.origin, direction), true, trigger)
		return
	var world_aim := to_world * aim
	var ray := -world_aim.basis.z.normalized()
	_hit = cast(world_aim.origin + ray * from_m, ray, reach_m - from_m) if from_m < reach_m else {}
	if not _hit.is_empty():
		_hit["distance"] = float(_hit["distance"]) + from_m
	_draw(float(_hit["distance"]) / to_world.basis.get_scale().x if not _hit.is_empty() else FREE_M, not _hit.is_empty(), trigger)


## The scene hit of the ray from `origin` along `direction` (render space, world-node frame), within `reach_m`, with its position
## taken to the base point in float64. A reach beyond [constant MAX_M] is cast in pieces of [constant MAX_M], nearest first, unless the
## dispatcher takes the reach.
func cast(origin: Vector3, direction: Vector3, reach_m: float = MAX_M) -> Dictionary:
	var ray := direction.normalized()
	if _pick_ray.is_valid() and _takes_reach:
		var whole: Dictionary = _pick_ray.call(origin, ray, reach_m)
		return whole if not whole.is_empty() and float(whole.get("distance", INF)) <= reach_m else {}
	var start := 0.0
	while start < reach_m:
		var found := _cast_piece(origin + ray * start, ray, minf(MAX_M, reach_m - start))
		if not found.is_empty():
			found["distance"] = float(found["distance"]) + start
			return found
		start += MAX_M
	return {}


func _cast_piece(origin: Vector3, direction: Vector3, length_m: float) -> Dictionary:
	var found := {}
	if _pick_ray.is_valid():
		found = _pick_ray.call(origin, direction)
	elif _collision != null:
		var near := _collision.cast(origin, origin + direction * length_m)
		if not near.is_empty():
			found = near.duplicate()
			found["position"] = Origin.render_to_base(near["position"])
	if found.is_empty() or float(found.get("distance", INF)) > length_m:
		return {}
	return found


## The beam as two crossed ribbons, so it shows from every side, and the dot at its end when it `meets` something.
func _draw(length: float, meets: bool, pressed: bool) -> void:
	var far := minf(length, MAX_M)
	var colour := PRESSED_COLOUR if pressed else COLOUR
	var end_colour := colour if meets else Color(colour, 0.0)
	var near_half := BEAM_M * 0.5
	var far_half := maxf(near_half, far * BEAM_RAD * 0.5)
	_mesh.clear_surfaces()
	_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	for across: Vector3 in [Vector3.RIGHT, Vector3.UP]:
		var a := -across * near_half
		var b := across * near_half
		var c := across * far_half + Vector3.FORWARD * far
		var d := -across * far_half + Vector3.FORWARD * far
		for corner: Array in [[a, colour], [b, colour], [c, end_colour], [a, colour], [c, end_colour], [d, end_colour]]:
			_mesh.surface_set_color(corner[1])
			_mesh.surface_add_vertex(corner[0])
	_mesh.surface_end()
	_dot.visible = meets
	if meets:
		_dot.position = Vector3.FORWARD * far
		_dot.scale = Vector3.ONE * maxf(far * DOT_RAD, 0.004)
		_dot_material.albedo_color = colour

class_name CrossingMarks
extends Node3D
## What the systems editor draws over the views for the level crossings (T-280): a ring at each place where a road crosses a track, while a
## crossing is chosen, and the sight triangles of the selected crossing (`crossing.sight`). The views share one world, so both show in 3D
## and in plan. The points are the backend's, base-relative; the client works none of them out.
##
## A triangle runs from the road user's eye along the track. The part of the track that is seen is green; from the first point the ground
## hides, it is red.

const RING_M := 5.0
const RING_WIDTH_M := 0.9
const RING_LIFT_M := 0.3
const SEGMENTS := 40
## How near the pointer must be to a mark, in pixels.
const REACH_PX := 48.0
const RING_COLOUR := Color(0.2, 0.62, 1.0, 0.9)
const TAKEN_COLOUR := Color(0.6, 0.64, 0.68, 0.9)
const HOVER_COLOUR := Color(1.0, 0.75, 0.1, 1.0)
const SEEN_COLOUR := Color(0.2, 0.8, 0.35, 0.3)
const HIDDEN_COLOUR := Color(1.0, 0.25, 0.18, 0.45)

var _candidates: Array = []
var _rings: Array[MeshInstance3D] = []
var _hovered := -1
var _sight: MeshInstance3D
var _ring_mesh: ArrayMesh


func _init() -> void:
	name = "CrossingMarks"
	_ring_mesh = _ring()


## An editing overlay: the presentation look and the video take it away with the others (T-234).
func _enter_tree() -> void:
	ViewLook.tag_overlay(self)


## Draws a ring at each of `candidates` (`crossing.candidates` entries); none for an empty list.
func show_candidates(candidates: Array) -> void:
	for ring: MeshInstance3D in _rings:
		ring.visible = false
		ring.queue_free()
	_rings.clear()
	_candidates = candidates.duplicate(true)
	_hovered = -1
	for candidate: Dictionary in _candidates:
		var ring := MeshInstance3D.new()
		ring.mesh = _ring_mesh
		ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		ring.material_override = _material(_colour_of(candidate))
		add_child(ring)
		Origin.place(ring, anchor_of(candidate))
		_rings.append(ring)
	_tag()


func ring_count() -> int:
	return _rings.size()


func hovered() -> int:
	return _hovered


## The candidate whose mark is nearest `screen` in `camera`'s view, within [constant REACH_PX]; -1 when none is.
func nearest(camera: Camera3D, screen: Vector2) -> int:
	var best := -1
	var best_px := REACH_PX
	if camera == null:
		return best
	for index in _candidates.size():
		var at := Origin.local_of(anchor_of(_candidates[index]))
		if camera.is_position_behind(at):
			continue
		var far := camera.unproject_position(at).distance_to(screen)
		if far <= best_px:
			best_px = far
			best = index
	return best


## Marks the candidate under the pointer.
func hover(index: int) -> void:
	if index == _hovered:
		return
	if _hovered >= 0 and _hovered < _rings.size():
		(_rings[_hovered].material_override as StandardMaterial3D).albedo_color = _colour_of(_candidates[_hovered])
	_hovered = index
	if index >= 0 and index < _rings.size():
		(_rings[index].material_override as StandardMaterial3D).albedo_color = HOVER_COLOUR


static func anchor_of(candidate: Dictionary) -> PackedFloat64Array:
	var at: Array = candidate.get("position", [0.0, 0.0, 0.0])
	return PackedFloat64Array([float(at[0]), float(at[1]) + RING_LIFT_M, float(at[2])])


## Draws the triangles of a `crossing.sight` result; an empty one takes them away.
func show_sight(result: Dictionary) -> void:
	if _sight != null:
		_sight.queue_free()
		_sight = null
	var looks: Array = result.get("sights", [])
	if looks.is_empty():
		return
	var eye: Array = (looks[0] as Dictionary)["outline"][0]
	var anchor := PackedFloat64Array([float(eye[0]), float(eye[1]), float(eye[2])])
	var faces := {SEEN_COLOUR: PackedVector3Array(), HIDDEN_COLOUR: PackedVector3Array()}
	for look: Dictionary in looks:
		for face: Array in sight_faces(look, anchor):
			var held: PackedVector3Array = faces[face[0]]
			held.append_array(face[1] as PackedVector3Array)
			faces[face[0]] = held
	var mesh := ArrayMesh.new()
	for colour: Color in faces:
		if (faces[colour] as PackedVector3Array).is_empty():
			continue
		var arrays := []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = faces[colour]
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		mesh.surface_set_material(mesh.get_surface_count() - 1, _material(colour))
	_sight = MeshInstance3D.new()
	_sight.name = "Sight"
	_sight.mesh = mesh
	_sight.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_sight)
	Origin.place(_sight, anchor)
	_tag()


func _tag() -> void:
	if is_inside_tree():
		ViewLook.tag_overlay(self)


func has_sight() -> bool:
	return _sight != null


func sight_node() -> MeshInstance3D:
	return _sight


## One look's triangles, `[colour, vertices]` each: the eye with each step along the track, relative to `anchor`. A step whose outer point
## lies beyond `seen_m`'s last seen point is drawn as hidden, since what is seen again behind a gap does not count.
static func sight_faces(look: Dictionary, anchor: PackedFloat64Array) -> Array:
	var outline: Array = look.get("outline", [])
	var hidden: Array = look.get("hidden", [])
	var out: Array = []
	var blocked := false
	for index in range(1, outline.size() - 1):
		blocked = blocked or bool(hidden[index - 1]) or bool(hidden[index])
		var vertices := PackedVector3Array()
		for corner: Array in [outline[0], outline[index], outline[index + 1]]:
			vertices.append(Origin.vector_of(Origin.diff64(PackedFloat64Array([float(corner[0]), float(corner[1]), float(corner[2])]), anchor)))
		out.append([HIDDEN_COLOUR if blocked else SEEN_COLOUR, vertices])
	return out


## The sentences of a `crossing.sight` result: one per approach, the least of its looks, then what is not known.
static func sight_texts(result: Dictionary) -> PackedStringArray:
	var out := PackedStringArray()
	for approach: String in ["before", "after"]:
		var worst := {}
		for look: Dictionary in result.get("sights", []):
			if String(look.get("approach", "")) != approach:
				continue
			if worst.is_empty() or _missing(look) > _missing(worst):
				worst = look
		if worst.is_empty():
			continue
		var name_text := TranslationServer.translate("Before the crossing")
		if approach == "after":
			name_text = TranslationServer.translate("After the crossing")
		out.append(TranslationServer.translate("%s: %s needed at %s, %s seen") % [name_text, Fmt.length_m(float(worst["needed_m"]), 0),
			Fmt.speed_kmh(float(worst["speed_kmh"]) / 3.6), Fmt.length_m(float(worst["seen_m"]), 0)])
	if not (result.get("no_speed", []) as Array).is_empty():
		out.append(TranslationServer.translate("A track has no line speed, so it has no sight triangle: set the speed on the design."))
	if not out.is_empty() and not bool(result.get("terrain", false)) and not (result.get("sights", []) as Array).is_empty():
		out.append(TranslationServer.translate("The project has no terrain: the ground is taken as flat."))
	return out


static func _missing(look: Dictionary) -> float:
	return float(look.get("needed_m", 0.0)) - float(look.get("seen_m", 0.0))


static func _colour_of(candidate: Dictionary) -> Color:
	return TAKEN_COLOUR if candidate.get("generator_id") != null else RING_COLOUR


static func _material(colour: Color) -> StandardMaterial3D:
	var made := StandardMaterial3D.new()
	made.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	made.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	made.cull_mode = BaseMaterial3D.CULL_DISABLED
	made.albedo_color = colour
	made.no_depth_test = true
	made.render_priority = 11
	return made


static func _ring() -> ArrayMesh:
	var vertices := PackedVector3Array()
	for index in SEGMENTS:
		var a := TAU * index / SEGMENTS
		var b := TAU * (index + 1) / SEGMENTS
		var from := Vector3(cos(a), 0.0, sin(a))
		var to := Vector3(cos(b), 0.0, sin(b))
		var inner := RING_M - RING_WIDTH_M
		vertices.append_array(PackedVector3Array([from * inner, from * RING_M, to * RING_M, from * inner, to * RING_M, to * inner]))
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh

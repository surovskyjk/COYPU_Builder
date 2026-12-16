class_name JunctionGhost
extends MeshInstance3D
## The ghost of a junction (T-188, contract item 3): a feasible preview's leg centre lines, rails and bearers, as lines in the ghost
## colour, and a refused one's extent alone, in the refusal colour. Every point drawn is a point of the preview's blobs, in their order,
## unchanged: `leg_points` split by each leg's `count`, `rail_points` by each rail's `count`, and `bearer_quads` four corners a bearer,
## each drawn as a closed outline. Nothing here computes a position (criterion 8).
##
## A refused preview carries no extent, so the editor hands the extent's line in ([method show_refused]): the main track's frame table
## between the placement's station and the family's reach.
##
## While the tool is active it also draws the tracks the pointer can pick, thin, so they can be found where the view does not draw
## them: each a run of its frame table's positions ([method show_tracks]).

const GHOST_COLOUR := GhostLine.GHOST_COLOUR
const RAIL_COLOUR := Color(0.75, 0.95, 1.0, 0.95)
const BEARER_COLOUR := Color(0.2, 0.86, 1.0, 0.55)
const REFUSAL_COLOUR := Color(1.0, 0.45, 0.42, 0.95)
const TRACK_COLOUR := Color(1.0, 1.0, 1.0, 0.35)
const MARKER_COLOUR := GhostLine.GHOST_COLOUR
const MARKER_HALF_M := 3.0
const RENDER_LAYER := GhostLine.RENDER_LAYER

var _mesh := ImmediateMesh.new()
var _material := StandardMaterial3D.new()
var _tracks := MeshInstance3D.new()
var _track_mesh := ImmediateMesh.new()
var _drawn := PackedVector3Array()
var _strips: Array[PackedVector3Array] = []
var _refused := false
var _updates := 0


## An editing overlay (T-234): drawn on the overlay layer, which the presentation look takes away from the cameras when the overlays are off.
func _enter_tree() -> void:
	ViewLook.tag_overlay(self)


func _init() -> void:
	name = "JunctionGhost"
	# The ghost's own points are the backend's and the frame tables', base-relative and static to within ADR 0026 §3's error: the node
	# is placed at the origin, so it draws at them less the render origin (T-233, Part B).
	Origin.place(self, PackedFloat64Array([0.0, 0.0, 0.0]))
	_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_material.vertex_color_use_as_albedo = true
	_material.no_depth_test = true
	_material.render_priority = 20
	mesh = _mesh
	material_override = _material
	layers = RENDER_LAYER
	cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_tracks.name = "PickableTracks"
	_tracks.mesh = _track_mesh
	_tracks.material_override = _material
	_tracks.layers = RENDER_LAYER
	_tracks.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_tracks)
	visible = false


## Draws a feasible `junction.preview` reply: its legs, rails and bearers from the envelope's blobs.
func show_preview(reply: Dictionary, envelope: IpcEnvelope) -> void:
	var leg_points: PackedVector3Array = _points(envelope, "leg_points")
	var rail_points: PackedVector3Array = _points(envelope, "rail_points")
	var quads: PackedVector3Array = _points(envelope, "bearer_quads")
	var strips: Array[PackedVector3Array] = []
	var colours: Array[Color] = []
	var first := 0
	for leg: Dictionary in reply.get("legs", []):
		var count := int(leg.get("count", 0))
		strips.append(leg_points.slice(first, first + count))
		colours.append(GHOST_COLOUR)
		first += count
	first = 0
	for rail: Dictionary in reply.get("rails", []):
		var count := int(rail.get("count", 0))
		strips.append(rail_points.slice(first, first + count))
		colours.append(RAIL_COLOUR)
		first += count
	for bearer in quads.size() / 4:
		strips.append(quads.slice(4 * bearer, 4 * bearer + 4))
		colours.append(BEARER_COLOUR)
	_draw_strips(strips, colours, quads.size() / 4)
	_refused = false


## Draws a refused preview: only the extent's line, in the refusal colour.
func show_refused(extent_line: PackedVector3Array) -> void:
	var strips: Array[PackedVector3Array] = [extent_line]
	var colours: Array[Color] = [REFUSAL_COLOUR]
	_draw_strips(strips, colours, 0)
	_refused = true


## Marks the station a crossover's main track would get, before its second track is known: a short bar across the track at `at`,
## along its lateral axis `lateral`.
func show_marker(at: Vector3, lateral: Vector3) -> void:
	var bar := PackedVector3Array([at - lateral * MARKER_HALF_M, at + lateral * MARKER_HALF_M])
	var strips: Array[PackedVector3Array] = [bar]
	var colours: Array[Color] = [MARKER_COLOUR]
	_draw_strips(strips, colours, 0)
	_refused = false


## Draws the tracks the pointer can pick, each a polyline of frame-table positions; an empty array hides them.
func show_tracks(lines: Array[PackedVector3Array]) -> void:
	_track_mesh.clear_surfaces()
	var drawn := false
	for line in lines:
		if line.size() < 2:
			continue
		_track_mesh.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
		for point in line:
			_track_mesh.surface_set_color(TRACK_COLOUR)
			_track_mesh.surface_add_vertex(point)
		_track_mesh.surface_end()
		drawn = true
	_tracks.visible = drawn
	if drawn:
		visible = true


func hide_ghost() -> void:
	_mesh.clear_surfaces()
	_drawn = PackedVector3Array()
	_strips = []
	_refused = false
	_track_mesh.clear_surfaces()
	_tracks.visible = false
	visible = false


## Hides the junction's ghost and keeps the pickable tracks.
func clear_preview() -> void:
	_mesh.clear_surfaces()
	_drawn = PackedVector3Array()
	_strips = []
	_refused = false
	visible = _tracks.visible


## Every point drawn for the junction, in the order drawn: the legs, the rails, then the bearers' corners.
func drawn_points() -> PackedVector3Array:
	return _drawn


## The strips drawn: one per leg, rail and bearer, or the refused extent.
func strips() -> Array[PackedVector3Array]:
	return _strips


func is_refused() -> bool:
	return _refused


## How many times a preview or a refusal was drawn: the ghost's update count, for the rate.
func updates() -> int:
	return _updates


## All the strips in one surface of line segments (a mesh holds at most 256 surfaces, and a turnout has more bearers than that).
func _draw_strips(strips: Array[PackedVector3Array], colours: Array[Color], closed_from_end: int) -> void:
	_mesh.clear_surfaces()
	_drawn = PackedVector3Array()
	_strips = strips
	var closed_first := strips.size() - closed_from_end
	var any := false
	for strip in strips:
		if strip.size() >= 2:
			any = true
	if any:
		_mesh.surface_begin(Mesh.PRIMITIVE_LINES)
	for index in strips.size():
		var strip := strips[index]
		_drawn.append_array(strip)
		if strip.size() < 2:
			continue
		var colour := colours[index]
		for k in strip.size() - 1:
			_segment(strip[k], strip[k + 1], colour)
		if index >= closed_first:
			_segment(strip[strip.size() - 1], strip[0], colour)
	if any:
		_mesh.surface_end()
	_updates += 1
	visible = any or _tracks.visible


func _segment(a: Vector3, b: Vector3, colour: Color) -> void:
	_mesh.surface_set_color(colour)
	_mesh.surface_add_vertex(a)
	_mesh.surface_set_color(colour)
	_mesh.surface_add_vertex(b)


static func _points(envelope: IpcEnvelope, key: String) -> PackedVector3Array:
	if envelope == null:
		return PackedVector3Array()
	var value: Variant = envelope.blobs.get(key)
	return value if value is PackedVector3Array else PackedVector3Array()

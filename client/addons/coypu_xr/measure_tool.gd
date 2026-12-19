class_name XrMeasureTool
extends Node3D
## Measuring in VR (T-238 B, contract 7; ADR 0026 §4): two points picked with the right hand's ray, and the distance between them with
## its horizontal part and its height difference.
##
## With Measure on, the trigger sets point A ([method press] with the pointer's hit), then point B; a third press starts again from a new
## A. Clear ([method clear]) removes the measurement. The points are the pointer's float64 base-relative hits ([method XrPointer.hit]),
## and [method measure] works on them in 64-bit scalars only: at 15 km from the base point a float32 position is a millimetre coarse.
##
## The node sits under the world node with an identity transform, and draws a marker at each point and a line between them, each placed
## through [Origin] at its float64 anchor, so the points stay in the world while the viewer rides the cab, walks or turns the table. The
## markers keep their size in the room: the table-top scales them by its denominator ([method set_marker_scale]).

## The measurement changed: a point was set, or it was cleared.
signal changed()

const MARKER_RADIUS_M := 0.04
const COLOUR := Color(1.0, 0.8, 0.2)

var _a := PackedFloat64Array()
var _b := PackedFloat64Array()
var _markers: Array[MeshInstance3D] = []
var _line := MeshInstance3D.new()
var _line_mesh := ImmediateMesh.new()
var _marker_scale := 1.0


func _init() -> void:
	name = "XrMeasure"
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = COLOUR
	material.no_depth_test = true
	material.render_priority = 5
	for index in 2:
		var marker := MeshInstance3D.new()
		marker.name = "MarkerA" if index == 0 else "MarkerB"
		var sphere := SphereMesh.new()
		sphere.radius = MARKER_RADIUS_M
		sphere.height = MARKER_RADIUS_M * 2.0
		sphere.radial_segments = 16
		sphere.rings = 8
		marker.mesh = sphere
		marker.material_override = material
		marker.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		marker.visible = false
		add_child(marker)
		_markers.append(marker)
	_line.name = "Line"
	_line.mesh = _line_mesh
	_line.material_override = material
	_line.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_line.visible = false
	add_child(_line)


## A trigger press at the pointer's `hit` (a [method XrPointer.hit]): A, then B, then A again. A press that hits nothing changes nothing.
## Returns whether it set a point.
func press(hit: Dictionary) -> bool:
	if hit.is_empty() or not (hit.get("position") is PackedFloat64Array):
		return false
	var at := (hit["position"] as PackedFloat64Array).duplicate()
	if _a.is_empty() or not _b.is_empty():
		_a = at
		_b = PackedFloat64Array()
	else:
		_b = at
	_draw()
	changed.emit()
	return true


## Removes the measurement and its markers.
func clear() -> void:
	if _a.is_empty() and _b.is_empty():
		return
	_a = PackedFloat64Array()
	_b = PackedFloat64Array()
	_draw()
	changed.emit()


## Point A, float64 and base-relative, or an empty array.
func point_a() -> PackedFloat64Array:
	return _a.duplicate()


## Point B, or an empty array until it is set.
func point_b() -> PackedFloat64Array:
	return _b.duplicate()


func has_measurement() -> bool:
	return not _a.is_empty() and not _b.is_empty()


## `{distance, horizontal, height}` from A to B, in metres, or an empty dictionary until both are set.
func result() -> Dictionary:
	return measure(_a, _b) if has_measurement() else {}


## The distance from `a` to `b` (float64, base-relative, Godot axes), its horizontal part and the signed height difference H(B) − H(A),
## all in 64-bit scalars.
static func measure(a: PackedFloat64Array, b: PackedFloat64Array) -> Dictionary:
	var dx := b[0] - a[0]
	var dy := b[1] - a[1]
	var dz := b[2] - a[2]
	return {"distance": sqrt(dx * dx + dy * dy + dz * dz), "horizontal": sqrt(dx * dx + dz * dz), "height": dy}


## What the panel shows, to the millimetre: the distance, its horizontal part and the height difference; or what to do next.
func text() -> String:
	if _a.is_empty():
		return tr("Point at a spot and pull the trigger for point A.")
	if _b.is_empty():
		return tr("Point A is set. Pull the trigger at point B.")
	var found := result()
	var height := float(found["height"])
	return tr("Distance %s, horizontal %s, height %s") % [
		Fmt.length_m(float(found["distance"]), 3),
		Fmt.length_m(float(found["horizontal"]), 3),
		("+" if height > 0.0 else "") + Fmt.length_m(height, 3),
	]


## The markers' scale: 1 in the world, the table's denominator on the table-top, so they keep their size in the room.
func set_marker_scale(value: float) -> void:
	if value == _marker_scale:
		return
	_marker_scale = value
	for marker in _markers:
		marker.scale = Vector3.ONE * value


func marker_scale() -> float:
	return _marker_scale


## The marker of point A (0) or B (1).
func marker(index: int) -> MeshInstance3D:
	return _markers[index]


func _draw() -> void:
	var points: Array[PackedFloat64Array] = [_a, _b]
	for index in 2:
		var marker := _markers[index]
		var at: PackedFloat64Array = points[index]
		marker.visible = not at.is_empty()
		if at.is_empty():
			Origin.unplace(marker)
		else:
			Origin.place(marker, at)
	_line_mesh.clear_surfaces()
	_line.visible = has_measurement()
	if has_measurement():
		Origin.place(_line, _a)
		_line_mesh.surface_begin(Mesh.PRIMITIVE_LINES)
		_line_mesh.surface_add_vertex(Vector3.ZERO)
		_line_mesh.surface_add_vertex(Origin.vector_of(Origin.diff64(_b, _a)))
		_line_mesh.surface_end()
	else:
		Origin.unplace(_line)

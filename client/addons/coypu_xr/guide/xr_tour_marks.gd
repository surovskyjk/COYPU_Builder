class_name XrTourMarks
extends Node3D
## What the tour points out in the world (T-325, contract 3): rings on the ground, a marker in the air, two stretches of rail and a frame
## round an object, in one colour that nothing else in VR has.
##
## A mark is a dictionary: `kind` (one of the KINDS), `at` (float64, base-relative), and as its kind needs `size` and `basis` (a frame),
## `along` (a stretch), `scale` (the table's denominator) and `dim` (a ring that is done with). Each is placed through [Origin] at its own
## anchor, with its shape in metres round it, so it stays exact far from the base point. A shape is built again only when it changes.
##
## The node lies under the world node with an identity transform, as [XrMeasureTool] does.

const RING := &"ring"
const SPOT := &"spot"
const STRETCH := &"stretch"
const FRAME := &"frame"
const KINDS: Array[StringName] = [RING, SPOT, STRETCH, FRAME]
const MARKS_MOST := 4
const COLOUR := Color(1.0, 0.6, 0.1)
const RING_RADIUS_M := 0.45
const RING_WIDTH_M := 0.09
const RING_SEGMENTS := 40
## A ring is seen from far by the post of light above it.
const POST_M := 2.2
const POST_WIDTH_M := 0.05
const SPOT_M := 0.3
const STRETCH_M := 1.4
const STRETCH_WIDTH_M := 0.09
const FRAME_WIDTH_M := 0.05
## Between an object and the frame round it.
const FRAME_GAP_M := 0.1
## Drawn before the measuring marks and the card, so neither is ever covered by what is pointed out.
const PRIORITY := 1

var _nodes: Array[MeshInstance3D] = []
var _shown: Array[Dictionary] = []
var _shapes: Array[Array] = []


func _init() -> void:
	name = "XrTourMarks"
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	material.vertex_color_use_as_albedo = true
	material.cull_mode = BaseMaterial3D.CULL_DISABLED
	material.no_depth_test = true
	material.render_priority = PRIORITY
	for index in MARKS_MOST:
		var node := MeshInstance3D.new()
		node.name = "Mark%d" % index
		node.mesh = ImmediateMesh.new()
		node.material_override = material
		node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		node.visible = false
		add_child(node)
		_nodes.append(node)
		_shapes.append([])


## Shows `marks`, at most [constant MARKS_MOST], in the place of those shown before.
func show_marks(marks: Array[Dictionary]) -> void:
	if marks == _shown:
		return
	_shown = marks.duplicate(true)
	for index in MARKS_MOST:
		var node := _nodes[index]
		if index >= marks.size():
			if node.visible:
				node.visible = false
				Origin.unplace(node)
			continue
		var mark := marks[index]
		var shape := [mark["kind"], mark.get("size"), mark.get("basis"), mark.get("along"), mark.get("dim", false)]
		if shape != _shapes[index]:
			_shapes[index] = shape
			_build(node.mesh as ImmediateMesh, mark)
		node.scale = Vector3.ONE * float(mark.get("scale", 1.0))
		Origin.place(node, mark["at"])
		node.visible = true


func marks() -> Array[Dictionary]:
	return _shown


func _build(mesh: ImmediateMesh, mark: Dictionary) -> void:
	mesh.clear_surfaces()
	mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	match StringName(mark["kind"]):
		RING:
			_ring(mesh, bool(mark.get("dim", false)))
		SPOT:
			_spot(mesh)
		STRETCH:
			var along := (mark["along"] as Vector3).normalized() * STRETCH_M * 0.5
			_ribbon(mesh, -along, along, along.cross(Vector3.UP).normalized() * STRETCH_WIDTH_M * 0.5, COLOUR, COLOUR)
		FRAME:
			_frame(mesh, mark["size"], mark["basis"])
	mesh.surface_end()


static func _ring(mesh: ImmediateMesh, dim: bool) -> void:
	var colour := Color(COLOUR, 0.35 if dim else 1.0)
	for step in RING_SEGMENTS:
		var a := Vector3.FORWARD.rotated(Vector3.UP, TAU * step / RING_SEGMENTS)
		var b := Vector3.FORWARD.rotated(Vector3.UP, TAU * (step + 1) / RING_SEGMENTS)
		var inner := RING_RADIUS_M - RING_WIDTH_M
		_quad(mesh, a * inner, a * RING_RADIUS_M, b * RING_RADIUS_M, b * inner, colour, colour)
	if not dim:
		for across: Vector3 in [Vector3.RIGHT, Vector3.BACK]:
			_ribbon(mesh, Vector3.ZERO, Vector3.UP * POST_M, across * POST_WIDTH_M * 0.5, Color(COLOUR, 0.8), Color(COLOUR, 0.0))


static func _spot(mesh: ImmediateMesh) -> void:
	var around := [Vector3.RIGHT, Vector3.BACK, Vector3.LEFT, Vector3.FORWARD]
	for index in 4:
		for tip: Vector3 in [Vector3.UP, Vector3.DOWN]:
			var shade := COLOUR.darkened(0.1 * index + (0.25 if tip == Vector3.DOWN else 0.0))
			for corner: Vector3 in [around[index], around[(index + 1) % 4], tip * 1.4]:
				mesh.surface_set_color(shade)
				mesh.surface_add_vertex(corner * SPOT_M)


## The twelve edges of a box of `size` round the anchor, turned by `basis_of`, and an arrow above it that points down.
static func _frame(mesh: ImmediateMesh, size: Vector3, basis_of: Basis) -> void:
	var half := size * 0.5 + Vector3.ONE * FRAME_GAP_M
	for axis in 3:
		var along := Vector3.ZERO
		along[axis] = half[axis]
		for u: float in [-1.0, 1.0]:
			for v: float in [-1.0, 1.0]:
				var middle := Vector3.ZERO
				middle[(axis + 1) % 3] = half[(axis + 1) % 3] * u
				middle[(axis + 2) % 3] = half[(axis + 2) % 3] * v
				for wide in [(axis + 1) % 3, (axis + 2) % 3]:
					var across := Vector3.ZERO
					across[wide] = FRAME_WIDTH_M * 0.5
					_ribbon(mesh, basis_of * (middle - along), basis_of * (middle + along), basis_of * across, COLOUR, COLOUR)
	var tip := Vector3.UP * (half_height(size, basis_of) + FRAME_GAP_M + 0.15)
	for across: Vector3 in [Vector3.RIGHT, Vector3.BACK]:
		for corner: Vector3 in [tip, tip + Vector3.UP * 0.5 + across * 0.28, tip + Vector3.UP * 0.5 - across * 0.28]:
			mesh.surface_set_color(COLOUR)
			mesh.surface_add_vertex(corner)


## Half the height of a box of `size` turned by `basis_of`.
static func half_height(size: Vector3, basis_of: Basis) -> float:
	return (absf(basis_of.x.y) * size.x + absf(basis_of.y.y) * size.y + absf(basis_of.z.y) * size.z) * 0.5


static func _ribbon(mesh: ImmediateMesh, from: Vector3, to: Vector3, half: Vector3, from_colour: Color, to_colour: Color) -> void:
	_quad(mesh, from - half, from + half, to + half, to - half, from_colour, to_colour)


static func _quad(mesh: ImmediateMesh, a: Vector3, b: Vector3, c: Vector3, d: Vector3, from_colour: Color, to_colour: Color) -> void:
	for corner: Array in [[a, from_colour], [b, from_colour], [c, to_colour], [a, from_colour], [c, to_colour], [d, to_colour]]:
		mesh.surface_set_color(corner[1])
		mesh.surface_add_vertex(corner[0])

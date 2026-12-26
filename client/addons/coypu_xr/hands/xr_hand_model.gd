class_name XrHandModel
extends MeshInstance3D
## A controller in the user's hand (T-313, contract 1): a neutral shape made in code, at the hand's true `grip` pose, with its head turned
## to the `aim` pose as a real controller's is. The trigger, the grip button, the stick and the buttons move and light up as they are
## pressed. It is drawn in one call: every part is in one mesh, and the shader moves them.
##
## It is hidden while the runtime draws its own model of the controller ([XrRuntimeModels]). Without tracking it fades out where it was
## last seen, over [constant FADE_S].

const FADE_S := 0.4
## The panel is drawn over everything ([XrWristPanel]), so a controller held before it is drawn after it, and one elsewhere before the labels.
const BEFORE_PANEL := 7
## The parts, in the shader's order; the first is the body.
const PARTS: Array[StringName] = [
	&"body", XrActions.TRIGGER, XrActions.GRIP, XrActions.STICK, XrActions.LOWER, XrActions.UPPER, XrActions.MENU,
]
## The head's place on the handle, in the grip's frame.
const HEAD_AT := Vector3(0.0, 0.0, -0.035)
const BODY_COLOUR := Color(0.09, 0.1, 0.115)
const PLATE_COLOUR := Color(0.03, 0.035, 0.04)
const BUTTON_COLOUR := Color(0.5, 0.53, 0.56)
const STICK_TRAVEL_M := 0.005
## Where each control is, for the right hand, in the frame of the head, but the grip button in the handle's; the left hand mirrors X.
## Seen from above, the stick is on the outer side of the head and the two buttons on the inner, the upper one farther out along the thumb;
## the small button lies before the stick (T-325, after photographs of the controllers of the headset the tests are planned with).
const PLACES := {
	XrActions.TRIGGER: Vector3(0.0, -0.014, -0.044),
	XrActions.GRIP: Vector3(-0.011, -0.014, -0.004),
	XrActions.STICK: Vector3(0.012, 0.027, -0.019),
	XrActions.LOWER: Vector3(-0.007, 0.018, -0.007),
	XrActions.UPPER: Vector3(-0.012, 0.018, -0.023),
	XrActions.MENU: Vector3(0.009, 0.017, 0.003),
}
## How far each control moves when it is pressed fully, in the same frames.
const TRAVELS := {
	XrActions.TRIGGER: Vector3(0.0, 0.0, 0.007), XrActions.GRIP: Vector3(0.004, 0.0, 0.0), XrActions.LOWER: Vector3(0.0, -0.002, 0.0),
	XrActions.UPPER: Vector3(0.0, -0.002, 0.0), XrActions.MENU: Vector3(0.0, -0.0015, 0.0),
}

var side := XrInput.RIGHT
## The runtime draws this controller itself.
var replaced := false
## Where the runtime's model has each control, in the tracking space, while it is the one drawn (T-326).
var places := {}

var _shown := 0.0
var _head := Transform3D(Basis(), HEAD_AT)
var _glow := PackedFloat32Array()
var _shift := PackedVector3Array()
var _hint := PackedFloat32Array()
var _material := ShaderMaterial.new()


func _init(for_side: StringName = XrInput.RIGHT) -> void:
	side = for_side
	name = "LeftController" if side == XrInput.LEFT else "RightController"
	mesh = _build()
	_material.shader = preload("res://addons/coypu_xr/hands/hand_model.gdshader")
	material_override = _material
	cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_glow.resize(PARTS.size())
	_hint.resize(PARTS.size())
	_shift.resize(PARTS.size())
	visible = false


## One frame: the pose, the buttons and the fade, from `input`.
func update(input: XrInput, delta: float) -> void:
	var tracked := XrInput.tracked(side)
	_shown = move_toward(_shown, 1.0 if tracked else 0.0, delta / FADE_S)
	visible = _shown > 0.0 and not replaced
	if not XrInput.has_pose(side):
		return
	var grip := input.pose(side, &"grip")
	transform = grip
	_head = Transform3D(grip.basis.inverse() * input.pose(side, &"aim").basis, HEAD_AT)
	for index in range(1, PARTS.size()):
		var control := PARTS[index]
		var amount := _amount(input, control)
		_glow[index] = amount
		_shift[index] = _mirrored(TRAVELS.get(control, Vector3.ZERO)) * amount
	var stick := input.axis(side)
	_shift[PARTS.find(XrActions.STICK)] = Vector3(stick.x, 0.0, -stick.y) * STICK_TRAVEL_M
	_material.set_shader_parameter(&"head", _head)
	_material.set_shader_parameter(&"shift", _shift)
	_material.set_shader_parameter(&"glow", _glow)
	_material.set_shader_parameter(&"hint", _hint)
	_material.set_shader_parameter(&"shown", _shown)


## Whether the controller is between the eyes and the panel, and so drawn over it.
func set_before_panel(on: bool) -> void:
	_material.render_priority = BEFORE_PANEL if on else 0


## Lights `control` in the hint's colour: the button Show me how is waiting for. An empty name lights none.
func set_hint(control: StringName) -> void:
	for index in PARTS.size():
		_hint[index] = 1.0 if control != &"" and PARTS[index] == control else 0.0


## How much of the model is shown, 0 to 1.
func shown() -> float:
	return _shown


## How far `control` is lit, 0 to 1.
func glow_of(control: StringName) -> float:
	return _glow[PARTS.find(control)]


## Where `control` is in the tracking space: the end of its label's line.
func anchor_of(control: StringName) -> Vector3:
	if places.has(control):
		return places[control]
	var at := _mirrored(PLACES.get(control, Vector3.ZERO))
	return transform * (at if control == XrActions.GRIP else _head * at)


func _amount(input: XrInput, control: StringName) -> float:
	match control:
		XrActions.TRIGGER, XrActions.GRIP:
			var pressed := 1.0 if input.pressed(side, XrActions.CONTROLS[control]) else 0.0
			return maxf(pressed, clampf(input.value(side, control), 0.0, 1.0))
		XrActions.STICK:
			return clampf(input.axis(side).length(), 0.0, 1.0)
	return 1.0 if input.pressed(side, XrActions.CONTROLS[control]) else 0.0


func _mirrored(at: Vector3) -> Vector3:
	return Vector3(-at.x, at.y, at.z) if side == XrInput.LEFT else at


func _build() -> ArrayMesh:
	var tool := SurfaceTool.new()
	tool.begin(Mesh.PRIMITIVE_TRIANGLES)
	var along_z := Basis(Vector3.RIGHT, PI * 0.5)
	_add(tool, _cylinder(0.0125, 0.0165, 0.105), Transform3D(along_z, Vector3(0.0, 0.0, 0.022)), &"body", false)
	_add(tool, _sphere(0.0125), Transform3D(Basis(), Vector3(0.0, 0.0, 0.0745)), &"body", false)
	_add(tool, _sphere(0.021), Transform3D(Basis().scaled(Vector3(1.05, 0.85, 1.5)), Vector3(0.0, 0.0, -0.014)), &"body", true)
	_add(tool, _cylinder(0.0255, 0.0235, 0.007), Transform3D(Basis(), Vector3(0.0, 0.0125, -0.011)), &"body", true, PLATE_COLOUR)
	_add(tool, _box(Vector3(0.014, 0.021, 0.013)), Transform3D(Basis(Vector3.RIGHT, -0.3), _mirrored(PLACES[XrActions.TRIGGER])),
			XrActions.TRIGGER, true)
	_add(tool, _box(Vector3(0.008, 0.012, 0.024)), Transform3D(Basis(), _mirrored(PLACES[XrActions.GRIP])), XrActions.GRIP, false)
	var stick := _mirrored(PLACES[XrActions.STICK])
	_add(tool, _cylinder(0.0035, 0.0035, 0.009), Transform3D(Basis(), stick - Vector3(0.0, 0.0055, 0.0)), XrActions.STICK, true)
	_add(tool, _cylinder(0.008, 0.007, 0.0035), Transform3D(Basis(), stick), XrActions.STICK, true)
	for control: StringName in [XrActions.LOWER, XrActions.UPPER]:
		_add(tool, _cylinder(0.0055, 0.0055, 0.004), Transform3D(Basis(), _mirrored(PLACES[control])), control, true)
	if side == XrInput.LEFT:
		_add(tool, _cylinder(0.0035, 0.0035, 0.003), Transform3D(Basis(), _mirrored(PLACES[XrActions.MENU])), XrActions.MENU, true)
	return tool.commit()


## Adds `shape` at `at` as triangles of the part `part`, of the head or of the handle.
static func _add(tool: SurfaceTool, shape: PrimitiveMesh, at: Transform3D, part: StringName, head: bool,
		body := BODY_COLOUR) -> void:
	var arrays := shape.get_mesh_arrays()
	var points: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var normals: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
	var indices: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
	var turn := at.basis.inverse().transposed()
	for index in indices:
		tool.set_color(body if part == &"body" else BUTTON_COLOUR)
		tool.set_uv2(Vector2(PARTS.find(part), 1.0 if head else 0.0))
		tool.set_normal((turn * normals[index]).normalized())
		tool.add_vertex(at * points[index])


static func _cylinder(top: float, bottom: float, height: float) -> CylinderMesh:
	var shape := CylinderMesh.new()
	shape.top_radius = top
	shape.bottom_radius = bottom
	shape.height = height
	shape.radial_segments = 20
	shape.rings = 0
	return shape


static func _sphere(radius: float) -> SphereMesh:
	var shape := SphereMesh.new()
	shape.radius = radius
	shape.height = radius * 2.0
	shape.radial_segments = 20
	shape.rings = 10
	return shape


static func _box(size: Vector3) -> BoxMesh:
	var shape := BoxMesh.new()
	shape.size = size
	return shape

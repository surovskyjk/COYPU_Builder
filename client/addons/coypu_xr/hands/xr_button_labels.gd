class_name XrButtonLabels
extends Node3D
## What each button does, beside the controller, with a thin line to the button (T-313, contract 2). The texts are [XrActions]' rows for the
## present mode, tool and hand.
##
## The labels of a hand show for the first [constant FIRST_S] of each mode, whenever the user looks at the raised controller for
## [constant LOOK_S], and always while [member always] is on (Help). They stand beside the controller in a column turned to the head, so
## they are readable however the hand is held, and are drawn over what is behind them. Their size follows the distance: a line of text is
## [constant TEXT_DEG] high for the eye.

const FIRST_S := 20.0
const LOOK_S := 0.5
## Looking at a controller: it is this near the middle of the view, this near the head, and no lower than this below it.
const LOOK_DEG := 14.0
const LOOK_NEAR_M := 0.75
const LOOK_BELOW_M := 0.5
const TEXT_DEG := 1.3
const NEAREST_M := 0.25
## A hand this far to its own side of the view, in degrees, has its labels on the inner side, so that they stay in sight; they go back
## to the outer side below the second angle.
const INNER_FROM_DEG := 24.0
const INNER_UNTIL_DEG := 18.0
const FONT_PX := 48
## The column's distance from the controller, and the lines' width.
const ASIDE_M := 0.075
const LINE_M := 0.0011
static var PLATE_COLOUR := CoypuLook.dark(&"ground", 0.88)
static var LINE_COLOUR := CoypuLook.dark(&"ink", 0.9)

## Always show the labels: Help is on.
var always := false
## The user's text size ([method UserSettings.xr_text_scale]).
var text_scale := 1.0

var _sides := {}


## The labels of one hand.
class HandLabels extends RefCounted:
	var node := Node3D.new()
	var mesh := ImmediateMesh.new()
	var labels: Array[Label3D] = []
	var rows: Array[Dictionary] = []
	var age := 0.0
	var looking := 0.0
	var looked := false
	var dismissed := false
	var inner := false


func _init() -> void:
	name = "ButtonLabels"
	for side: StringName in XrInput.SIDES:
		var made := HandLabels.new()
		made.node.name = "Left" if side == XrInput.LEFT else "Right"
		made.node.visible = false
		var drawn := MeshInstance3D.new()
		drawn.name = "Plates"
		drawn.mesh = made.mesh
		drawn.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var material := StandardMaterial3D.new()
		material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		material.vertex_color_use_as_albedo = true
		material.cull_mode = BaseMaterial3D.CULL_DISABLED
		material.no_depth_test = true
		material.render_priority = 3
		drawn.material_override = material
		made.node.add_child(drawn)
		add_child(made.node)
		_sides[side] = made


## Whether the labels of the hand `side` stand on its inner side.
func is_inner(side: StringName) -> bool:
	return (_sides[side] as HandLabels).inner


## Starts the first seconds of a mode again: the mode or the tool changed.
func restart() -> void:
	for side: StringName in _sides:
		(_sides[side] as HandLabels).age = 0.0


## Hides the labels that show now: until the next mode or tool, a new look at the controller, or [member always].
func dismiss() -> void:
	for side: StringName in _sides:
		var one: HandLabels = _sides[side]
		one.age = FIRST_S
		one.dismissed = true
		one.looked = false
		one.looking = 0.0


## One frame of both hands: which rows hold, whether they show, and where. `head` is the head's pose in the tracking space, `models` the
## controller of each hand, whose anchors the lines end at, and `covered` the hand the panel stands above, or empty: its labels would
## stand behind the panel.
func update(input: XrInput, head: Transform3D, models: Dictionary, mode: XrRig.Mode, tool: StringName, covered: StringName,
		delta: float) -> void:
	for side: StringName in _sides:
		var one: HandLabels = _sides[side]
		var rows := XrActions.rows(mode, side, input.pointing, tool)
		if rows != one.rows:
			if not one.rows.is_empty():
				one.age = 0.0
			_set_rows(one, rows)
		var tracked := XrInput.tracked(side)
		var grip := input.pose(side, &"grip").origin
		_feed_look(one, tracked and looks_at(head, grip), delta)
		var shown := tracked and side != covered and (always or one.looked or one.age < FIRST_S)
		if tracked and side != covered:
			one.age += delta
		one.node.visible = shown
		if shown:
			_place(one, side, grip, head, models[side])


## Whether the labels of the hand `side` show now.
func is_shown(side: StringName) -> bool:
	return (_sides[side] as HandLabels).node.visible


## The texts beside the hand `side`, from the top.
func texts(side: StringName) -> PackedStringArray:
	var out := PackedStringArray()
	for label in (_sides[side] as HandLabels).labels:
		out.append(label.text)
	return out


## The height of a line of text for the eye `distance_m` away, in metres: [constant TEXT_DEG] times the user's text size.
func line_height(distance_m: float) -> float:
	return 2.0 * maxf(distance_m, NEAREST_M) * tan(deg_to_rad(TEXT_DEG * text_scale * 0.5))


## Whether the head looks at the raised controller at `grip`.
static func looks_at(head: Transform3D, grip: Vector3) -> bool:
	var to_hand := grip - head.origin
	var distance := to_hand.length()
	if distance < 1e-3 or distance > LOOK_NEAR_M or -to_hand.y > LOOK_BELOW_M:
		return false
	return rad_to_deg((-head.basis.z).angle_to(to_hand)) <= LOOK_DEG


## Looking for [constant LOOK_S] shows the labels, and looking away as long hides them.
func _feed_look(one: HandLabels, looking: bool, delta: float) -> void:
	if one.dismissed:
		one.dismissed = looking
		return
	if looking == one.looked:
		one.looking = 0.0
		return
	one.looking += delta
	if one.looking >= LOOK_S:
		one.looked = looking
		one.looking = 0.0


func _set_rows(one: HandLabels, rows: Array[Dictionary]) -> void:
	one.rows = rows
	for label in one.labels:
		label.free()
	one.labels.clear()
	for row in rows:
		var label := Label3D.new()
		label.text = XrActions.label(row["id"])
		label.font_size = FONT_PX
		label.outline_size = 0
		label.no_depth_test = true
		label.render_priority = 4
		label.modulate = Color.WHITE
		label.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
		one.node.add_child(label)
		one.labels.append(label)


func _place(one: HandLabels, side: StringName, grip: Vector3, head: Transform3D, model: XrHandModel) -> void:
	var away := grip - head.origin
	if away.length_squared() < 1e-6 or absf(away.normalized().dot(Vector3.UP)) > 0.98:
		away = -head.basis.z
	one.node.transform = Transform3D(Basis.looking_at(away, Vector3.UP), grip)
	var to_local := one.node.transform.affine_inverse()
	var height := line_height(grip.distance_to(head.origin))
	var pitch := height * 1.75
	var pixel := height / FONT_PX
	var outward := -1.0 if side == XrInput.LEFT else 1.0
	var seen := head.affine_inverse() * grip
	var aside := rad_to_deg(atan2(seen.x * outward, maxf(-seen.z, 0.01)))
	one.inner = aside > (INNER_UNTIL_DEG if one.inner else INNER_FROM_DEG)
	if one.inner:
		outward = -outward
	one.mesh.clear_surfaces()
	if one.labels.is_empty():
		return
	# The labels stand in the order of their buttons from the top, so that the lines do not cross.
	var ends: Array[Vector3] = []
	var order: Array[int] = []
	var middle := 0.0
	for index in one.labels.size():
		ends.append(to_local * model.anchor_of(one.rows[index]["control"]))
		order.append(index)
		middle += ends[index].y / one.labels.size()
	order.sort_custom(func(a: int, b: int) -> bool:
		return ends[a].y > ends[b].y + 1e-4 or absf(ends[a].y - ends[b].y) <= 1e-4 and a < b)
	one.mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	for row in order.size():
		var index := order[row]
		var label := one.labels[index]
		var y := middle + (float(order.size() - 1) * 0.5 - row) * pitch
		var x := outward * ASIDE_M
		label.pixel_size = pixel
		label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT if outward < 0.0 else HORIZONTAL_ALIGNMENT_LEFT
		label.position = Vector3(x, y, 0.0)
		var box := label.get_aabb()
		var pad := height * 0.35
		var from := Vector3(x + box.position.x - pad, y - height * 0.72, 0.0)
		var to := Vector3(x + box.end.x + pad, y + height * 0.72, 0.0)
		_quad(one.mesh, from, Vector3(to.x, from.y, 0.0), to, Vector3(from.x, to.y, 0.0), PLATE_COLOUR)
		var end := ends[index]
		var start := Vector3(to.x if outward < 0.0 else from.x, y, 0.0)
		var along := end - start
		var across := Vector3(-along.y, along.x, 0.0).normalized() * LINE_M * 0.5
		_quad(one.mesh, start - across, end - across, end + across, start + across, LINE_COLOUR)
	one.mesh.surface_end()


static func _quad(mesh: ImmediateMesh, a: Vector3, b: Vector3, c: Vector3, d: Vector3, colour: Color) -> void:
	for at: Vector3 in [a, b, c, a, c, d]:
		mesh.surface_set_color(colour)
		mesh.surface_add_vertex(at)

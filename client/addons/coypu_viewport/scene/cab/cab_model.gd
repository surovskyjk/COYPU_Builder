class_name CabModel
extends RefCounted
## The fittings of a driver's cab, modelled for one [CabLayout] (T-327): the desk that bends round the driver, the displays and gauges in it, the
## seat, the wall behind and the ceiling, in one mesh; and the pieces that move, each a mesh of its own with its place: the power and brake
## controller, the direction switch or the wheel, the keys, the wipers and the sun blind. A generic cab: it stands for no maker's product.

const PLASTIC := Color(0.30, 0.31, 0.33)
const DARK := Color(0.075, 0.08, 0.09)
const DESK := Color(0.225, 0.235, 0.25)
const LIGHT := Color(0.70, 0.70, 0.67)
const CLOTH := Color(0.10, 0.13, 0.19)
const RED := Color(0.78, 0.06, 0.05)
const YELLOW := Color(0.93, 0.72, 0.05)
const BARE := Color(0.72, 0.73, 0.75)

## The desk's section, (forward, up) from the driver's edge: the knee panel, the lip, the worktop, the slope with the displays, the hood.
const _SECTION: Array[Vector2] = [Vector2(0.15, -0.34), Vector2(0.10, -0.08), Vector2(0.012, -0.065), Vector2(0.0, -0.045), Vector2(0.0, -0.018),
	Vector2(0.018, 0.0), Vector2(0.33, 0.03), Vector2(0.45, 0.24), Vector2(0.455, 0.262), Vector2(0.475, 0.270), Vector2(0.60, 0.262), Vector2(0.62, 0.24), Vector2(0.62, -0.12)]
const _WORKTOP := 6
const _SLOPE := 7
const _HOOD := 9
const KEY_SIZE := Vector3(0.074, 0.016, 0.060)
const DISPLAY_SIZE := Vector2(0.300, 0.225)

var layout: CabLayout
var mesh: ArrayMesh
var glass_blind: ArrayMesh
var lever: ArrayMesh
var lever_at := Transform3D.IDENTITY
var direction: ArrayMesh
var direction_at := Transform3D.IDENTITY
var wheel: ArrayMesh
var wheel_at := Transform3D.IDENTITY
## The keys, all of the size [constant KEY_SIZE]: id -> the place of its middle, and its mesh.
var keys: Dictionary[StringName, Transform3D] = {}
var key_meshes: Dictionary[StringName, ArrayMesh] = {}
var wiper: ArrayMesh
## Each wiper's pivot; its arm points along Y and the glass lies behind −Z.
var wipers: Array[Transform3D] = []
var lamp_at := Vector3.ZERO
## The middle of the driver's display.
var display_at := Transform3D.IDENTITY
## Its size, in parts of [constant DISPLAY_SIZE].
var display_scale := 1.0
## The lines along the top of the desk, and along that of a display that stands on it: what a view from the seat ends at.
var top_lines: Array[PackedVector3Array] = []

var _shape: CabShape
var _frames: Array[Transform3D] = []
var _angles := PackedFloat64Array()
var _rises := PackedFloat64Array()


static func build(cab: CabLayout) -> CabModel:
	var model := CabModel.new()
	model.layout = cab
	model._shape = CabShape.new()
	if cab.kind == CabLayout.Kind.ROAD:
		model._draw_dashboard()
	else:
		model._draw_desk()
	model._draw_seat()
	model._draw_room()
	model._draw_wipers()
	model._draw_blind()
	model.mesh = model._shape.build_with(CabMaterials.surface())
	model._shape = null
	return model


# --- the desk of a rail vehicle ---------------------------------------------------------------------------------


func _draw_desk() -> void:
	var tram := layout.kind == CabLayout.Kind.TRAM
	var straight := 0.30 if tram else 0.36
	var round_m := 0.34
	var turn := deg_to_rad(56.0)
	var tail := 0.10 if tram else 0.26
	var edge := 0.40
	_add_frame(-turn, Vector2(-straight - sin(turn) * round_m - cos(turn) * tail, edge - round_m * (1.0 - cos(turn)) - sin(turn) * tail), 0.30)
	for i in 8:
		var a := -turn * (1.0 - i / 7.0)
		_add_frame(a, Vector2(-straight + sin(a) * round_m, edge - round_m * (1.0 - cos(a))), _rise(a))
	for i in 8:
		var a := turn * i / 7.0
		_add_frame(a, Vector2(straight + sin(a) * round_m, edge - round_m * (1.0 - cos(a))), _rise(a))
	_add_frame(turn, Vector2(straight + sin(turn) * round_m + cos(turn) * tail, edge - round_m * (1.0 - cos(turn)) - sin(turn) * tail), 0.30)
	_shape.sweep(VehicleShape.MATTE, _frames, PackedVector2Array(_SECTION.slice(0, 5)), DARK, _rises, 0.03, layout.fit)
	_shape.sweep(VehicleShape.PAINT, _frames, PackedVector2Array(_SECTION.slice(4, 7)), PLASTIC, _rises, 0.03, layout.fit)
	_shape.sweep(VehicleShape.MATTE, _frames, PackedVector2Array(_SECTION.slice(6)), DESK, _rises, 0.03, layout.fit)
	_keep_top(PackedVector2Array(_SECTION))
	# The cupboards under the wings; the driver's knees go between them.
	var depth := layout.desk_y - layout.floor_y
	var under := PackedVector2Array([Vector2(0.13, -depth), Vector2(0.13, -0.06)])
	for side in 2:
		var part: Array[Transform3D] = _frames.slice(0, 7) if side == 0 else _frames.slice(11)
		var flat := PackedFloat64Array()
		flat.resize(part.size())
		_shape.sweep(VehicleShape.PAINT, part, under, PLASTIC.darkened(0.35), flat, 0.03, layout.fit)
		var post := part[part.size() - 1] if side == 0 else part[0]
		_wall_between(layout.fit(post * Vector3(0, -depth, -0.13)), layout.fit(post * Vector3(0, -depth, -0.62)), depth - 0.05, 1.0 if side == 0 else -1.0)
	var middle := Transform3D(Basis.IDENTITY, Vector3(layout.eye.x, layout.desk_y, layout.eye.z - edge))
	var spread := DISPLAY_SIZE.x * 0.5 + 0.022
	display_at = _screen(middle, -spread, DISPLAY_SIZE, CabSheet.DRIVER)
	_screen(middle, spread, DISPLAY_SIZE, CabSheet.SIDE)
	for i in 2:
		_gauge(_frame_at(deg_to_rad(-18.0 - 20.0 * i), -straight, edge, round_m), CabSheet.GAUGES[i])
	_radio(_frame_at(deg_to_rad(30.0), straight, edge, round_m))
	_draw_keys(middle, 0.255, 0.104)
	var at := _frame_at(deg_to_rad(-20.0), -straight, edge, round_m)
	_draw_lever(at)
	_draw_direction(_frame_at(deg_to_rad(-46.0), -straight, edge, round_m))
	_draw_emergency(_frame_at(deg_to_rad(44.0), straight, edge, round_m))
	# A grip along the worktop's edge, and the pad the hand rests on.
	_shape.cushion(VehicleShape.MATTE, at * Transform3D(Basis.IDENTITY, Vector3(0, 0.012, -0.055)), Vector3(0.13, 0.03, 0.07), 0.013, DARK)
	_draw_footwell(0.62)


## Keeps the two edges of the hood, which [method CabShape.sweep] has drawn with the same section.
func _keep_top(section: PackedVector2Array) -> void:
	for p: Vector2 in [section[_HOOD], section[_HOOD + 1]]:
		var line := PackedVector3Array()
		for i in _frames.size():
			line.append(layout.fit(_frames[i] * Vector3(0, CabShape.risen(p.y, _rises[i], 0.03), -p.x)))
		top_lines.append(line)


static func _rise(angle: float) -> float:
	return lerpf(1.0, 0.42, smoothstep(deg_to_rad(38.0), deg_to_rad(56.0), absf(angle)))


func _add_frame(angle: float, at: Vector2, rise: float) -> void:
	_frames.append(_frame(angle, at))
	_angles.append(angle)
	_rises.append(rise)


## The desk's axes at a place of the driver's edge, `at` = (x, ahead) from the eye, looking `angle` to the right.
func _frame(angle: float, at: Vector2) -> Transform3D:
	return Transform3D(Basis(Vector3.UP, -angle), Vector3(layout.eye.x + at.x, layout.desk_y, layout.eye.z - at.y))


func _frame_at(angle: float, straight: float, edge: float, round_m: float) -> Transform3D:
	return _frame(angle, Vector2(straight + sin(angle) * round_m, edge - round_m * (1.0 - cos(angle))))


## The axes of the slope that carries the displays, `x` beside the middle of `frame`: X along it, Y up it and Z out of it.
func _on_slope(frame: Transform3D, x: float, up := 0.5, out := 0.0) -> Transform3D:
	var a := _SECTION[_WORKTOP]
	var b := _SECTION[_SLOPE]
	var along := (b - a).normalized()
	var at := a.lerp(b, up)
	var normal := Vector3(0, along.x, along.y)
	return frame * Transform3D(Basis(Vector3.RIGHT, Vector3(0, along.y, -along.x), normal), Vector3(x, at.y, -at.x) + normal * out)


func _screen(frame: Transform3D, x: float, size: Vector2, cell: Rect2) -> Transform3D:
	var at := _on_slope(frame, x, 0.5, 0.008)
	_shape.cushion(VehicleShape.MATTE, at, Vector3(size.x + 0.030, size.y + 0.030, 0.030), 0.007, DARK)
	var face := at * Transform3D(Basis.IDENTITY, Vector3(0, 0, 0.0156))
	_shape.picture(face, size, CabSheet.part(cell))
	return face


func _gauge(frame: Transform3D, cell: Rect2) -> void:
	var at := _on_slope(frame, 0.0, 0.50, 0.004)
	_ring(at, 0.062, 0.052, 0.014)
	_shape.round_picture(at * Transform3D(Basis.IDENTITY, Vector3(0, 0, 0.0065)), 0.053, CabSheet.part(cell))


## A metal ring standing `high` out of the face of `at`.
func _ring(at: Transform3D, outer: float, inner: float, high: float) -> void:
	var steps := 28
	for i in steps:
		var a := Vector3(cos(TAU * i / steps), sin(TAU * i / steps), 0)
		var b := Vector3(cos(TAU * (i + 1) / steps), sin(TAU * (i + 1) / steps), 0)
		var up := Vector3(0, 0, high)
		var na := at.basis * a
		var nb := at.basis * b
		var out := at.basis.z
		_shape.quad_smooth(VehicleShape.STEEL, at * (a * outer), at * (b * outer), at * (b * outer + up), at * (a * outer + up), na, nb, nb, na, BARE.darkened(0.45))
		_shape.quad_smooth(VehicleShape.STEEL, at * (a * outer + up), at * (b * outer + up), at * (b * inner + up), at * (a * inner + up), out, out, out, out, BARE.darkened(0.3))
		_shape.quad_smooth(VehicleShape.MATTE, at * (a * inner + up), at * (b * inner + up), at * (b * inner), at * (a * inner), -na, -nb, -nb, -na, DARK)


## The radio: a small display over its keys, and the handset on its rest with a coiled cord.
func _radio(frame: Transform3D) -> void:
	var at := _on_slope(frame, -0.045, 0.5, 0.005)
	_shape.cushion(VehicleShape.MATTE, at, Vector3(0.150, 0.200, 0.024), 0.006, DARK)
	_shape.picture(at * Transform3D(Basis.IDENTITY, Vector3(0, 0.050, 0.0126)), Vector2(0.128, 0.064), CabSheet.part(CabSheet.RADIO))
	for row in 4:
		for column in 3:
			_shape.cushion(VehicleShape.PAINT, at * Transform3D(Basis.IDENTITY, Vector3((column - 1) * 0.040, -0.006 - row * 0.024, 0.014)), Vector3(0.030, 0.016, 0.010), 0.004, PLASTIC.lightened(0.25))
	var rest := _on_slope(frame, 0.085, 0.5, 0.012)
	_shape.cushion(VehicleShape.MATTE, rest, Vector3(0.070, 0.205, 0.022), 0.008, DARK)
	_shape.cushion(VehicleShape.PAINT, rest * Transform3D(Basis.IDENTITY, Vector3(0, 0, 0.034)), Vector3(0.036, 0.190, 0.024), 0.011, Color(0.05, 0.05, 0.055))
	for end: float in [-1.0, 1.0]:
		_shape.cushion(VehicleShape.PAINT, rest * Transform3D(Basis.IDENTITY, Vector3(0, end * 0.074, 0.024)), Vector3(0.050, 0.046, 0.036), 0.012, Color(0.05, 0.05, 0.055))
	var before := Vector3.ZERO
	for i in 73:
		var t := i / 72.0
		var turn := t * TAU * 9.0
		var p := Vector3(0.006 * cos(turn) - 0.012 * sin(t * PI), -0.098 - 0.075 * t, 0.022 + 0.006 * sin(turn) + 0.02 * sin(t * PI))
		if i > 0:
			_shape.rod(VehicleShape.RUBBER, rest * before, rest * p, 0.0022, 0.0022, 4, Color(0.04, 0.04, 0.045))
		before = p


## The row of keys, `ahead` of the edge of `frame`, `step` apart. Each is a piece of its own, so that it can go down.
func _draw_keys(frame: Transform3D, ahead: float, step: float) -> void:
	var tilt := Basis(Vector3.RIGHT, deg_to_rad(14.0))
	var plate := frame * Transform3D(tilt, Vector3(0, 0.030, -ahead))
	var count := CabSwitches.IDS.size()
	_shape.cushion(VehicleShape.MATTE, plate, Vector3(step * count + 0.018, 0.022, KEY_SIZE.z + 0.026), 0.007, DARK)
	for i in count:
		var id := CabSwitches.IDS[i]
		keys[id] = plate * Transform3D(Basis.IDENTITY, Vector3((i - (count - 1) * 0.5) * step, 0.017, 0))
		var key := CabShape.new()
		var size := Vector3(step - 0.010, KEY_SIZE.y, KEY_SIZE.z)
		key.cushion(VehicleShape.PAINT, Transform3D.IDENTITY, size, 0.005, DARK.lightened(0.05))
		key.picture(Transform3D(Basis(Vector3.RIGHT, Vector3.FORWARD, Vector3.UP), Vector3(0, KEY_SIZE.y * 0.5 + 0.0006, 0)), Vector2(size.x - 0.010, size.z - 0.010), CabSheet.part(CabSheet.key(i)))
		key_meshes[id] = key.build_with(CabMaterials.surface())


## The power and brake controller: a lever in a slot, whose pivot lies under the worktop.
func _draw_lever(frame: Transform3D) -> void:
	var at := frame * Transform3D(Basis.IDENTITY, Vector3(0.0, 0.018, -0.205))
	_shape.cushion(VehicleShape.PAINT, at, Vector3(0.105, 0.016, 0.215), 0.006, DARK)
	_shape.cushion(VehicleShape.RUBBER, at * Transform3D(Basis.IDENTITY, Vector3(0, 0.004, 0)), Vector3(0.022, 0.014, 0.180), 0.004, Color(0.01, 0.01, 0.01))
	for i in 9:
		var z := (i - 4) * 0.020
		var color := Color(0.85, 0.86, 0.86) if i == 4 else (Color(0.25, 0.62, 0.32) if i < 4 else Color(0.85, 0.35, 0.10))
		_shape.cushion(VehicleShape.PAINT, at * Transform3D(Basis.IDENTITY, Vector3(0.034, 0.0082, z)), Vector3(0.022 if i == 4 else 0.014, 0.0025, 0.004), 0.001, color)
	lever_at = at * Transform3D(Basis.IDENTITY, Vector3(0, -0.050, 0))
	var arm := CabShape.new()
	arm.rod(VehicleShape.STEEL, Vector3(0, 0.03, 0), Vector3(0, 0.150, 0), 0.0075, 0.0065, 12, BARE)
	arm.cushion(VehicleShape.MATTE, Transform3D(Basis.IDENTITY, Vector3(0, 0.172, 0)), Vector3(0.086, 0.044, 0.042), 0.019, Color(0.04, 0.04, 0.045))
	arm.cushion(VehicleShape.PAINT, Transform3D(Basis.IDENTITY, Vector3(0, 0.1945, 0)), Vector3(0.030, 0.004, 0.018), 0.0018, Color(0.55, 0.57, 0.6))
	lever = arm.build_with(CabMaterials.surface())


## The direction switch: a short handle that turns.
func _draw_direction(frame: Transform3D) -> void:
	var at := frame * Transform3D(Basis.IDENTITY, Vector3(0.0, 0.016, -0.17))
	_shape.cushion(VehicleShape.PAINT, at, Vector3(0.10, 0.014, 0.10), 0.006, DARK)
	_shape.rod(VehicleShape.STEEL, at * Vector3(0, 0.005, 0), at * Vector3(0, 0.020, 0), 0.027, 0.025, 20, BARE.darkened(0.3), false, true)
	for i in 3:
		var a := deg_to_rad(-42.0 + 42.0 * i)
		_shape.cushion(VehicleShape.PAINT, at * Transform3D(Basis(Vector3.UP, -a), Vector3(sin(a) * 0.038, 0.0078, -cos(a) * 0.038)), Vector3(0.004, 0.002, 0.010), 0.0009, Color(0.85, 0.86, 0.86))
	direction_at = at * Transform3D(Basis.IDENTITY, Vector3(0, 0.020, 0))
	var handle := CabShape.new()
	handle.rod(VehicleShape.STEEL, Vector3.ZERO, Vector3(0, 0.018, 0), 0.011, 0.011, 12, BARE)
	handle.cushion(VehicleShape.MATTE, Transform3D(Basis.IDENTITY, Vector3(0, 0.026, -0.010)), Vector3(0.020, 0.018, 0.066), 0.008, Color(0.04, 0.04, 0.045))
	direction = handle.build_with(CabMaterials.surface())


## The emergency brake: a red mushroom on a yellow plate.
func _draw_emergency(frame: Transform3D) -> void:
	var at := frame * Transform3D(Basis.IDENTITY, Vector3(0.0, 0.016, -0.165))
	var up := at.basis.y
	_shape.rod(VehicleShape.PAINT, at.origin, at.origin + up * 0.008, 0.052, 0.050, 32, YELLOW, false, true)
	_shape.rod(VehicleShape.PAINT, at.origin + up * 0.008, at.origin + up * 0.036, 0.020, 0.020, 20, DARK)
	var rows: Array[Vector2] = [Vector2(0.030, 0.026), Vector2(0.036, 0.036), Vector2(0.046, 0.036), Vector2(0.054, 0.028), Vector2(0.058, 0.014), Vector2(0.059, 0.0005)]
	for i in rows.size() - 1:
		_shape.rod(VehicleShape.PAINT, at.origin + up * rows[i].x, at.origin + up * rows[i + 1].x, rows[i].y, rows[i + 1].y, 28, RED, i == 0)


## A footrest under the desk with the vigilance pedal in its middle, `ahead` of the eye.
func _draw_footwell(ahead: float) -> void:
	var tilt := Basis(Vector3.RIGHT, deg_to_rad(28.0))
	var at := Transform3D(tilt, Vector3(layout.eye.x, layout.floor_y + 0.11, layout.eye.z - ahead - 0.05))
	_shape.cushion(VehicleShape.MATTE, at, Vector3(0.62, 0.03, 0.36), 0.008, DARK.lightened(0.05))
	_shape.cushion(VehicleShape.STEEL, at * Transform3D(Basis.IDENTITY, Vector3(0, 0.032, 0.0)), Vector3(0.24, 0.018, 0.26), 0.006, BARE.darkened(0.25))
	for i in 7:
		_shape.cushion(VehicleShape.RUBBER, at * Transform3D(Basis.IDENTITY, Vector3(0, 0.043, (i - 3) * 0.033)), Vector3(0.21, 0.008, 0.012), 0.003, Color(0.03, 0.03, 0.03))


func _wall_between(a: Vector3, b: Vector3, high: float, side: float) -> void:
	var up := Vector3.UP * high
	_shape.quad(VehicleShape.PAINT, a, b, b + up, a + up, Vector3(side, 0, 0), PLASTIC.darkened(0.35))


# --- the dashboard of a road vehicle -------------------------------------------------------------------------------


func _draw_dashboard() -> void:
	var small := layout.look == VehicleLook.SERVICE_CAR
	var edge := 0.50 if small else 0.56
	var scale := 0.62 if small else 0.86
	var section := PackedVector2Array()
	for p in _SECTION:
		section.append(Vector2(p.x * (0.72 if small else 0.86), p.y))
	var steps := 16
	var half := layout.half_at(-layout.eye.z + edge, layout.desk_y)
	for i in steps + 1:
		var x := lerpf(-half, half, float(i) / steps)
		var near := 1.0 - smoothstep(0.24, 0.42, absf(x - layout.eye.x))
		_add_frame(0.0, Vector2(x - layout.eye.x, edge), scale * lerpf(0.42, 1.0, near))
	_shape.sweep(VehicleShape.MATTE, _frames, section.slice(0, 5), DARK, _rises, 0.03, layout.fit)
	_shape.sweep(VehicleShape.PAINT, _frames, section.slice(4, 7), PLASTIC, _rises, 0.03, layout.fit)
	_shape.sweep(VehicleShape.MATTE, _frames, section.slice(6), DESK, _rises, 0.03, layout.fit)
	var middle := _frame(0.0, Vector2(0.0, edge))
	display_scale = 0.62 if small else 0.80
	var size := DISPLAY_SIZE * display_scale
	# The display stands up from the dashboard behind the wheel.
	var lean := Basis(Vector3.RIGHT, deg_to_rad(-22.0))
	var at := middle * Transform3D(lean, Vector3(0, 0.095 + size.y * 0.5, -0.225 if small else -0.275))
	_shape.cushion(VehicleShape.MATTE, at, Vector3(size.x + 0.03, size.y + 0.03, 0.05), 0.010, DARK)
	display_at = at * Transform3D(Basis.IDENTITY, Vector3(0, 0, 0.0256))
	_shape.picture(display_at, size, CabSheet.part(CabSheet.DRIVER))
	_keep_top(section)
	var corner := size * 0.5 + Vector2.ONE * 0.015
	top_lines.append(PackedVector3Array([at * Vector3(-corner.x, corner.y, 0), at * Vector3(corner.x, corner.y, 0)]))
	var aside := minf(half - layout.eye.x - 0.34, 0.62)
	_draw_keys(_frame(0.0, Vector2(aside, edge)), 0.17, 0.082 if small else 0.092)
	# The hand brake's lever, and the emergency button beside the keys on a bus.
	if not small:
		_draw_emergency(_frame(0.0, Vector2(-0.40, edge)))
	_draw_wheel(edge, small)
	for i in 2:
		var pedal := Transform3D(Basis(Vector3.RIGHT, deg_to_rad(52.0)), layout.from_eye(0.05 + 0.15 * i, layout.floor_y + 0.13 - layout.eye.y, edge + 0.16))
		_shape.cushion(VehicleShape.RUBBER, pedal, Vector3(0.085, 0.018, 0.13 if i == 0 else 0.20), 0.006, Color(0.035, 0.035, 0.04))
		_shape.rod(VehicleShape.STEEL, pedal.origin, pedal.origin + Vector3(0, 0.05, -0.16), 0.008, 0.008, 6, BARE.darkened(0.4))


func _draw_wheel(edge: float, small: bool) -> void:
	var radius := 0.185 if small else 0.225
	var lean := deg_to_rad(62.0 if small else 42.0)
	# Z is the column: it points from the hub to the driver.
	wheel_at = Transform3D(Basis(Vector3.RIGHT, -lean), layout.from_eye(0.0, -0.46 if small else -0.60, edge - 0.10))
	var foot := wheel_at.origin - wheel_at.basis.z * 0.42
	_shape.rod(VehicleShape.MATTE, wheel_at.origin - wheel_at.basis.z * 0.03, foot, 0.040, 0.055, 14, DARK)
	var ring := CabShape.new()
	var around := 44
	var across := 10
	for i in around:
		for k in across:
			var corners: Array[Vector3] = []
			var normals: Array[Vector3] = []
			for pick: Vector2i in [Vector2i(i, k), Vector2i(i + 1, k), Vector2i(i + 1, k + 1), Vector2i(i, k + 1)]:
				var u := TAU * pick.x / around
				var v := TAU * pick.y / across
				var out := Vector3(cos(u), sin(u), 0)
				var n := out * cos(v) + Vector3(0, 0, sin(v))
				corners.append(out * radius + n * 0.0155)
				normals.append(n)
			ring.quad_smooth(VehicleShape.MATTE, corners[0], corners[1], corners[2], corners[3], normals[0], normals[1], normals[2], normals[3], Color(0.04, 0.04, 0.045))
	ring.cushion(VehicleShape.MATTE, Transform3D(Basis.IDENTITY, Vector3(0, -0.005, -0.015)), Vector3(0.15, 0.12, 0.045), 0.018, DARK)
	for angle: float in [0.0, PI, PI * 1.5]:
		var out := Vector3(cos(angle), sin(angle), 0)
		var spoke := Transform3D(Basis(Vector3.BACK, angle), out * (radius * 0.58) + Vector3(0, 0, -0.012))
		ring.cushion(VehicleShape.MATTE, spoke, Vector3(radius * 0.85, 0.034, 0.016), 0.007, DARK)
	wheel = ring.build_with(CabMaterials.surface())


# --- the seat, the walls and the ceiling -----------------------------------------------------------------------------


func _draw_seat() -> void:
	var low := layout.eye.y - 0.74
	var foot := Vector3(layout.eye.x, layout.floor_y, layout.eye.z)
	_shape.rod(VehicleShape.MATTE, foot, Vector3(foot.x, layout.floor_y + 0.05, foot.z), 0.20, 0.16, 20, DARK, false, true)
	_shape.rod(VehicleShape.STEEL, foot, Vector3(foot.x, low - 0.05, foot.z), 0.045, 0.045, 14, BARE.darkened(0.5))
	_shape.cushion(VehicleShape.PAINT, Transform3D(Basis.IDENTITY, layout.from_eye(0, -0.81, 0.0)), Vector3(0.40, 0.05, 0.40), 0.014, DARK)
	_shape.cushion(VehicleShape.SEAT, Transform3D(Basis(Vector3.RIGHT, deg_to_rad(4.0)), layout.from_eye(0, -0.73, 0.03)), Vector3(0.36, 0.11, 0.48), 0.035, CLOTH)
	for side: float in [-1.0, 1.0]:
		_shape.cushion(VehicleShape.SEAT, Transform3D(Basis(Vector3.RIGHT, deg_to_rad(4.0)) * Basis(Vector3.BACK, side * 0.28), layout.from_eye(side * 0.205, -0.715, 0.03)), Vector3(0.10, 0.12, 0.47), 0.035, CLOTH.darkened(0.25))
	var back := Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-9.0)), layout.from_eye(0, -0.37, -0.29))
	_shape.cushion(VehicleShape.SEAT, back, Vector3(0.34, 0.66, 0.11), 0.04, CLOTH)
	for side: float in [-1.0, 1.0]:
		_shape.cushion(VehicleShape.SEAT, back * Transform3D(Basis(Vector3.UP, -side * 0.35), Vector3(side * 0.20, -0.02, 0.022)), Vector3(0.10, 0.60, 0.12), 0.04, CLOTH.darkened(0.25))
		_shape.cushion(VehicleShape.MATTE, Transform3D(Basis.IDENTITY, layout.from_eye(side * 0.31, -0.50, -0.06)), Vector3(0.06, 0.045, 0.32), 0.018, DARK)
		_shape.rod(VehicleShape.STEEL, layout.from_eye(side * 0.31, -0.51, -0.18), layout.from_eye(side * 0.27, -0.66, -0.25), 0.014, 0.014, 8, BARE.darkened(0.5))
	_shape.cushion(VehicleShape.SEAT, back * Transform3D(Basis.IDENTITY, Vector3(0, 0.44, 0.0)), Vector3(0.27, 0.17, 0.09), 0.04, CLOTH)
	_shape.cushion(VehicleShape.PAINT, back * Transform3D(Basis.IDENTITY, Vector3(0, 0.02, 0.062)), Vector3(0.42, 0.78, 0.02), 0.009, DARK)


func _draw_room() -> void:
	var road := layout.kind == CabLayout.Kind.ROAD
	var tip := layout.glass_f(0.0, layout.sill_y)
	# The shelf between the desk and the windscreen, and the floor round the seat.
	_deck(layout.sill_y - 0.012, -layout.eye.z + 0.80, VehicleShape.MATTE, Color(0.055, 0.058, 0.065), 1.0)
	var back := layout.wall_f if not is_nan(layout.wall_f) else -layout.eye.z - 0.55
	_deck(layout.floor_y + 0.004, back, VehicleShape.RUBBER, Color(0.10, 0.105, 0.11), 1.0)
	var ceiling := layout.head_y + 0.06
	if layout.look != VehicleLook.SERVICE_CAR:
		_deck(ceiling, back, VehicleShape.INNER, LIGHT, -1.0)
	lamp_at = Vector3(layout.eye.x, ceiling - 0.03, layout.eye.z - 0.05)
	for x: float in ([-0.42, 0.42] if not road else [0.0]):
		var lamp := Vector3(layout.eye.x + x, ceiling, layout.eye.z - 0.05)
		_shape.cushion(VehicleShape.PAINT, Transform3D(Basis.IDENTITY, lamp), Vector3(0.16, 0.024, 0.34), 0.010, PLASTIC.lightened(0.4))
		_shape.cushion(VehicleShape.CEILING_LIGHT, Transform3D(Basis.IDENTITY, lamp - Vector3(0, 0.011, 0)), Vector3(0.13, 0.012, 0.31), 0.005, Color(0.93, 0.92, 0.88))
	# The housing the blind hangs from, along the head of the windscreen.
	var wide := layout.glass_half(layout.head_y - 0.05)
	var last := Vector3.ZERO
	var last_top := Vector3.ZERO
	for i in 13:
		var x := lerpf(-wide, wide, i / 12.0)
		var p := layout.shell.on_nose(layout.nose, x, layout.head_y - 0.01, -0.11)[0]
		var top := layout.shell.on_nose(layout.nose, x, layout.head_y + 0.075, -0.045)[0]
		if i > 0:
			# In front of the housing's round side, so that no light falls between the two.
			var out := Vector3(0, 0, 0.0315)
			_shape.quad(VehicleShape.MATTE, last + out, p + out, top + out, last_top + out, Vector3(0, -0.3, 1), DARK)
			_shape.rod(VehicleShape.MATTE, last, p, 0.032, 0.032, 10, DARK, i == 1, i == 12)
		last = p
		last_top = top
	if is_nan(layout.wall_f):
		_draw_partition()
	else:
		_draw_back_wall(ceiling)
	if tip > 0.0 and not road:
		# A fire extinguisher in the corner behind the driver.
		var place := Vector3(-minf(layout.half_at(back + 0.12, layout.floor_y + 0.5), 1.2) + 0.12, layout.floor_y + 0.10, -back - 0.13)
		_shape.rod(VehicleShape.PAINT, place, place + Vector3(0, 0.38, 0), 0.065, 0.065, 20, RED, true)
		_shape.rod(VehicleShape.PAINT, place + Vector3(0, 0.38, 0), place + Vector3(0, 0.43, 0), 0.065, 0.022, 20, RED)
		_shape.rod(VehicleShape.STEEL, place + Vector3(0, 0.43, 0), place + Vector3(0, 0.48, 0), 0.018, 0.018, 10, BARE.darkened(0.4), false, true)
		_shape.rod(VehicleShape.RUBBER, place + Vector3(0.02, 0.46, 0.0), place + Vector3(0.075, 0.20, 0.03), 0.009, 0.009, 8, Color(0.03, 0.03, 0.03))


## A level surface at the height `y` from the place `from` forward to the nose, between the walls; it looks up or, with `up` −1, down.
func _deck(y: float, from: float, slot: int, color: Color, up: float) -> void:
	var tip := layout.glass_f(0.0, y) - CabLayout.WALL_M
	if from >= tip:
		return
	var steps := 18
	for i in steps:
		var f0 := lerpf(from, tip, sin(PI * 0.5 * i / steps))
		var f1 := lerpf(from, tip, sin(PI * 0.5 * (i + 1) / steps))
		var w0 := layout.half_at(f0, y) + 0.012
		var w1 := layout.half_at(f1, y) + 0.012
		_shape.quad(slot, Vector3(-w0, y, -f0), Vector3(w0, y, -f0), Vector3(w1, y, -f1), Vector3(-w1, y, -f1), Vector3(0, up, 0), color)


## The wall behind the driver: panels, a cupboard and a door with a window one sees the saloon through.
func _draw_back_wall(ceiling: float) -> void:
	var f := layout.wall_f
	var foot := layout.floor_y
	var door := 0.36
	var sill := foot + 1.0
	var head := minf(ceiling - 0.12, foot + 1.85)
	var half := layout.half_at(f, foot + 0.3)
	var top_half := layout.half_at(f, ceiling - 0.02)
	for face: float in [1.0, -1.0]:
		var z := -f - face * 0.02
		var out := Vector3(0, 0, -face)
		for side: float in [-1.0, 1.0]:
			_shape.quad(VehicleShape.INNER, Vector3(side * door, foot, z), Vector3(side * half, foot, z), Vector3(side * top_half, ceiling, z), Vector3(side * door, ceiling, z), out, LIGHT)
		for part: Array in [[-door, door, foot, sill], [-door, door, head, ceiling], [-door, -0.22, sill, head], [0.22, door, sill, head]]:
			_shape.quad(VehicleShape.PAINT, Vector3(part[0], part[2], z), Vector3(part[1], part[2], z), Vector3(part[1], part[3], z), Vector3(part[0], part[3], z), out, LIGHT.darkened(0.12))
	var middle := (foot + ceiling) * 0.5
	for x: float in [-door, door]:
		_shape.cushion(VehicleShape.STEEL, Transform3D(Basis.IDENTITY, Vector3(x, middle, -f)), Vector3(0.035, ceiling - foot, 0.07), 0.008, BARE.darkened(0.2))
	for edge: Array in [[0.0, sill, 0.47, 0.03], [0.0, head, 0.47, 0.03], [-0.22, (sill + head) * 0.5, 0.03, head - sill], [0.22, (sill + head) * 0.5, 0.03, head - sill]]:
		_shape.cushion(VehicleShape.RUBBER, Transform3D(Basis.IDENTITY, Vector3(edge[0], edge[1], -f)), Vector3(edge[2], edge[3], 0.056), 0.008, Color(0.05, 0.05, 0.055))
	_shape.cushion(VehicleShape.STEEL, Transform3D(Basis.IDENTITY, Vector3(door - 0.07, foot + 0.98 - 0.06, -f - 0.05)), Vector3(0.022, 0.13, 0.03), 0.009, BARE)
	_shape.cushion(VehicleShape.PAINT, Transform3D(Basis.IDENTITY, Vector3((half + door) * 0.5, foot + 0.62, -f - 0.09)), Vector3(half - door - 0.10, 1.20, 0.16), 0.012, LIGHT.darkened(0.22))
	for side: float in [-1.0, 1.0]:
		_shape.cushion(VehicleShape.STEEL, Transform3D(Basis.IDENTITY, Vector3((half + door) * 0.5 + side * 0.03, foot + 0.75, -f - 0.18)), Vector3(0.012, 0.10, 0.014), 0.005, BARE)


## The half wall with a pane behind the driver of a road vehicle.
func _draw_partition() -> void:
	if layout.look == VehicleLook.SERVICE_CAR or layout.kind != CabLayout.Kind.ROAD:
		return
	var f := -layout.eye.z - 0.55
	var half := layout.half_at(f, layout.sill_y)
	var side := signf(layout.eye.x)
	var inner := layout.eye.x - side * 0.42
	var middle := (side * half + inner) * 0.5
	_shape.cushion(VehicleShape.PAINT, Transform3D(Basis.IDENTITY, Vector3(middle, (layout.floor_y + layout.sill_y) * 0.5, -f)), Vector3(absf(side * half - inner), layout.sill_y - layout.floor_y, 0.04), 0.012, LIGHT.darkened(0.2))
	_shape.rod(VehicleShape.STEEL, Vector3(inner, layout.floor_y, -f), Vector3(inner, layout.head_y + 0.05, -f), 0.018, 0.018, 12, YELLOW)


# --- the windscreen ---------------------------------------------------------------------------------------------------


func _draw_wipers() -> void:
	var wide := layout.glass_half(layout.sill_y + 0.05)
	var high := layout.head_y - layout.sill_y
	var long := minf(high * 0.86, wide * 0.92)
	var arm := CabShape.new()
	arm.rod(VehicleShape.STEEL, Vector3(0, 0, 0), Vector3(0, 0, 0.028), 0.020, 0.017, 12, DARK, false, true)
	arm.rod(VehicleShape.MATTE, Vector3(0, 0, 0.022), Vector3(0, long * 0.56, 0.024), 0.0085, 0.006, 8, Color(0.03, 0.03, 0.035))
	arm.cushion(VehicleShape.RUBBER, Transform3D(Basis.IDENTITY, Vector3(0, long * 0.60, 0.014)), Vector3(0.014, long * 0.74, 0.016), 0.005, Color(0.02, 0.02, 0.022))
	wiper = arm.build_with(CabMaterials.surface())
	for side: float in [-1.0, 1.0]:
		var x := side * wide * 0.10
		var foot := layout.shell.on_nose(layout.nose, x, layout.sill_y - 0.02, 0.012)[0]
		var tip := layout.shell.on_nose(layout.nose, x + side * long * 0.35, minf(layout.sill_y + long * 0.8, layout.head_y), 0.012)[0]
		var up := (tip - foot).normalized()
		var out := layout.shell.on_nose(layout.nose, x + side * long * 0.3, layout.sill_y + long * 0.4, 0.0)[1]
		var right := up.cross(out).normalized()
		out = right.cross(up).normalized()
		# Zero is the arm straight up the glass.
		var upright := (Vector3.UP - out * Vector3.UP.dot(out)).normalized()
		wipers.append(Transform3D(Basis(upright.cross(out).normalized(), upright, out), foot))


func _draw_blind() -> void:
	var cloth := VehicleShape.new()
	var low := layout.sill_y + 0.02
	var high := layout.head_y - 0.01
	var across := 12
	var rows := 8
	var uv := func(i: int, j: int) -> Vector2: return Vector2(float(i) / across, float(j) / rows)
	var point := func(i: int, j: int) -> Array[Vector3]:
		var y := lerpf(low, high, float(j) / rows)
		var wide := layout.glass_half(y) - 0.02
		return layout.shell.on_nose(layout.nose, lerpf(-wide, wide, float(i) / across), y, -0.085)
	for j in rows:
		for i in across:
			var a: Array[Vector3] = point.call(i, j)
			var b: Array[Vector3] = point.call(i + 1, j)
			var c: Array[Vector3] = point.call(i + 1, j + 1)
			var d: Array[Vector3] = point.call(i, j + 1)
			cloth.triangle(VehicleShape.MATTE, a[0], b[0], c[0], a[1], b[1], c[1], DARK, uv.call(i, j), uv.call(i + 1, j), uv.call(i + 1, j + 1))
			cloth.triangle(VehicleShape.MATTE, a[0], c[0], d[0], a[1], c[1], d[1], DARK, uv.call(i, j), uv.call(i + 1, j + 1), uv.call(i, j + 1))
	glass_blind = cloth.build()
	glass_blind.surface_set_material(0, CabMaterials.blind())

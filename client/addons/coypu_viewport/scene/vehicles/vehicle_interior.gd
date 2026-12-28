class_name VehicleInterior
extends RefCounted
## What is inside a car, seen through its windows near the camera (T-310): the floor and the ceiling with its light strips, rows of seats, poles at
## the doors and rails under the ceiling, the wall behind the driver, and the driver's desk and seat. It is drawn into the body's own mesh,
## so it costs no draw call. The walls' lining comes from [member VehicleShape.lined].

const FLOOR := Color(0.21, 0.22, 0.235)
const CEILING := Color(0.74, 0.74, 0.72)
const PANEL := Color(0.58, 0.58, 0.55)
const DESK := Color(0.09, 0.095, 0.105)
const RAIL := Color(0.78, 0.66, 0.16)
const LIGHT := Color(1.0, 0.95, 0.85)


## `doors` holds the side's door columns `[from, to, ...]`. A locomotive has cabs and no saloon.
static func draw(model: VehicleModel, shape: VehicleShape, shell: VehicleShell, doors: Array) -> void:
	var floor_y := model.inner_floor()
	var ceiling := shell.ys[VehicleShell.CANT] + 0.06
	var half := shell.half_width_at(floor_y + 0.4) - 0.07
	var look := model.look
	var loco := look == VehicleLook.LOCO_ELECTRIC or look == VehicleLook.LOCO_DIESEL
	var small := look == VehicleLook.SERVICE_CAR
	_plane(shape, half, shell.rear, shell.front, floor_y, Vector3.UP, FLOOR, VehicleShape.INNER)
	if not small:
		_plane(shape, half - 0.05, shell.rear, shell.front, ceiling, Vector3.DOWN, CEILING, VehicleShape.INNER)
	if loco:
		for facing: float in [1.0, -1.0]:
			draw_wall(shape, half, facing * (shell.half_length - 2.75), floor_y, ceiling, false)
	else:
		_saloon(model, shape, shell, doors, half, floor_y, ceiling, small)
	for facing: float in [1.0, -1.0]:
		if model.has_cab(facing):
			draw_cab(shape, shell, facing, half, floor_y, ceiling, loco, small)


static func _plane(shape: VehicleShape, half: float, f0: float, f1: float, y: float, up: Vector3, color: Color, slot: int) -> void:
	shape.quad(slot, Vector3(-half, y, -f0), Vector3(half, y, -f0), Vector3(half, y, -f1), Vector3(-half, y, -f1), up, color)


static func _saloon(model: VehicleModel, shape: VehicleShape, shell: VehicleShell, doors: Array, half: float, floor_y: float, ceiling: float, small: bool) -> void:
	var from := shell.rear + 0.25
	var to := shell.front - 0.25
	var local := model.look in VehicleLook.TRAMS or model.look in VehicleLook.ROAD
	if not small:
		var lights := maxi(1, int((to - from) / 2.6))
		for i in lights:
			var f := from + (i + 0.5) * (to - from) / lights
			for x: float in [-0.52, 0.52]:
				_strip(shape, x, f - 1.1 * (to - from) / lights / 2.6, f + 1.1 * (to - from) / lights / 2.6, ceiling - 0.012)
	var fabric := model.seat_color()
	var pitch := 0.80 if local else 0.86
	var wide := 0.44
	var places: Array[float] = [half - 0.26, half - 0.72, -half + 0.26, -half + 0.72]
	if half < 1.2:
		places = [half - 0.26, -half + 0.26, -half + 0.72]
	if small:
		places = [0.40, -0.40]
		pitch = 1.0
	var f := from + 0.35
	while f < to - 0.3:
		var at_door := false
		for door: Array in doors:
			if f > float(door[0]) - 0.45 and f < float(door[1]) + 0.35:
				at_door = true
		if not at_door:
			for x in places:
				_seat(shape, x, f, floor_y, wide, fabric)
		f += pitch
	if small:
		return
	for door: Array in doors:
		for edge: float in [float(door[0]) - 0.12, float(door[1]) + 0.12]:
			for side: float in [-1.0, 1.0]:
				shape.rod(VehicleShape.STEEL, Vector3(side * (half - 0.55), floor_y, -edge), Vector3(side * (half - 0.55), ceiling, -edge), 0.018, 0.018, 6, RAIL if local else Color(0.72, 0.73, 0.74))
	if local:
		for side: float in [-1.0, 1.0]:
			shape.rod(VehicleShape.STEEL, Vector3(side * 0.42, ceiling - 0.16, -from), Vector3(side * 0.42, ceiling - 0.16, -to), 0.016, 0.016, 5, RAIL)


static func _strip(shape: VehicleShape, x: float, f0: float, f1: float, y: float) -> void:
	shape.quad(VehicleShape.CEILING_LIGHT, Vector3(x - 0.07, y, -f0), Vector3(x + 0.07, y, -f0), Vector3(x + 0.07, y, -f1), Vector3(x - 0.07, y, -f1), Vector3.DOWN, LIGHT)


## A seat that looks forward: a foot, a cushion, a back with a head rest and the grip on its corner.
static func _seat(shape: VehicleShape, x: float, f: float, floor_y: float, wide: float, color: Color) -> void:
	shape.box(VehicleShape.SEAT, Vector3(x, floor_y + 0.19, -f), Vector3(wide * 0.5, 0.38, 0.22), DESK, Vector2.ZERO, true)
	shape.box(VehicleShape.SEAT, Vector3(x, floor_y + 0.42, -f - 0.02), Vector3(wide, 0.10, 0.44), color, Vector2(0.02, 0.03), true)
	shape.box(VehicleShape.SEAT, Vector3(x, floor_y + 0.80, -f + 0.22), Vector3(wide, 0.72, 0.09), color, Vector2(0.05, 0.01), true)


## The wall behind the driver's cab, seen from both sides, with a window in its door.
static func draw_wall(shape: VehicleShape, half: float, f: float, floor_y: float, ceiling: float, glazed: bool) -> void:
	var parts: Array = [[-half, half, floor_y, ceiling]]
	if glazed:
		var sill := floor_y + 1.0
		var head := minf(ceiling - 0.12, floor_y + 1.95)
		parts = [[-half, -0.38, floor_y, ceiling], [0.38, half, floor_y, ceiling], [-0.38, 0.38, floor_y, sill], [-0.38, 0.38, head, ceiling]]
	for part: Array in parts:
		for facing: float in [-1.0, 1.0]:
			var z := -f + facing * 0.02
			# The driver's side is dark, so that nothing shines in the windscreen.
			var color := DESK.lightened(0.10) if facing * f < 0.0 else PANEL
			shape.quad(VehicleShape.INNER, Vector3(part[0], part[2], z), Vector3(part[1], part[2], z), Vector3(part[1], part[3], z), Vector3(part[0], part[3], z), Vector3(0, 0, facing), color)


static func draw_cab(shape: VehicleShape, shell: VehicleShell, facing: float, half: float, floor_y: float, ceiling: float, loco: bool, small: bool) -> void:
	var start := shell.front if facing > 0.0 else -shell.rear
	var room := shell.half_length - start
	if not loco and not small:
		draw_wall(shape, half, facing * (start - 0.12), floor_y, ceiling, true)
	# The floor and the desk stand clear of the nose's round corners.
	var reach := start + room * 0.62
	shape.quad(VehicleShape.INNER, Vector3(-half * 0.8, floor_y, -facing * start), Vector3(half * 0.8, floor_y, -facing * start), Vector3(half * 0.62, floor_y, -facing * reach), Vector3(-half * 0.62, floor_y, -facing * reach), Vector3.UP, FLOOR)
	var top := minf(floor_y + 0.92, shell.ys[VehicleShell.WINDOW] + 0.02)
	var deep := clampf(room * 0.3, 0.25, 0.6)
	var middle := start + room * 0.42
	var wide := half * 1.45
	shape.box(VehicleShape.SEAT, Vector3(0, (floor_y + top) * 0.5, -facing * middle), Vector3(wide, top - floor_y, deep), DESK, Vector2(0.02, 0.05), true)
	shape.box(VehicleShape.SEAT, Vector3(0, top + 0.07, -facing * (middle + deep * 0.28)), Vector3(wide * 0.62, 0.14, deep * 0.3), DESK.lightened(0.06), Vector2(0.06, 0.03), true)
	var seat_f := middle - deep * 0.5 - 0.42
	var x := -0.38 * (1.0 if small else 0.0)
	var basis := Vector3(0, 0, facing)
	shape.box(VehicleShape.SEAT, Vector3(x, floor_y + 0.24, -facing * seat_f), Vector3(0.16, 0.48, 0.16), DESK, Vector2.ZERO, true)
	shape.box(VehicleShape.SEAT, Vector3(x, floor_y + 0.52, -facing * seat_f), Vector3(0.5, 0.12, 0.48), Color(0.16, 0.17, 0.2), Vector2(0.03, 0.03))
	shape.box(VehicleShape.SEAT, Vector3(x, floor_y + 0.96, -facing * seat_f) + basis * 0.24, Vector3(0.48, 0.8, 0.11), Color(0.16, 0.17, 0.2), Vector2(0.06, 0.02))

class_name CabLayout
extends RefCounted
## Where things are in a car's front cab (T-327): the driver's eye, the floor, the desk and the space between the walls. It is read off the car's own
## shell, so what one looks past from the seat is what one sees from outside. The axes are the body's: x to the right, y up from the rail head,
## −z forward; `f` is forward, `d` is forward from the eye.

enum Kind { RAIL, TRAM, ROAD }

const WALL_M := 0.06
## The eye over the floor, over the lower edge of the windscreen and under its upper one.
const _EYE_ABOVE_FLOOR_M := 1.42
const _EYE_ABOVE_SILL_M := 0.42
const _EYE_BELOW_HEAD_M := 0.25

var kind := Kind.RAIL
var look: StringName
var eye := Vector3.ZERO
var floor_y := 0.0
var desk_y := 0.0
var sill_y := 0.0
var head_y := 0.0
## The wall behind the driver, as a place forward; NAN where the cab is open to the saloon.
var wall_f := NAN
var shell: VehicleShell
var nose: VehicleShell.Nose


## The layout of the front cab of the car `spec`, or null when it has none.
static func of(spec: Dictionary) -> CabLayout:
	var kit := CabKit.of(spec)
	return kit.layout if kit != null else null


## `model` is an opened model ([method VehicleModel.opened]) with a front nose.
static func read(model: VehicleModel) -> CabLayout:
	var out := CabLayout.new()
	out.look = model.look
	out.shell = model.shell()
	out.nose = model.front_nose()
	var ys := out.shell.ys
	out.sill_y = ys[VehicleShell.WINDOW]
	out.head_y = ys[VehicleShell.CANT]
	out.floor_y = model.inner_floor()
	var loco := model.look == VehicleLook.LOCO_ELECTRIC or model.look == VehicleLook.LOCO_DIESEL
	var before_glass := 1.25
	var x := 0.30 if loco else 0.0
	var desk_under_eye := 0.62
	if model.look in VehicleLook.TRAMS:
		out.kind = Kind.TRAM
		before_glass = 1.05 if model.look == VehicleLook.TRAM_CLASSIC_END else 1.15
	elif model.look in VehicleLook.ROAD:
		out.kind = Kind.ROAD
		var small := model.look == VehicleLook.SERVICE_CAR
		before_glass = 0.75 if small else 0.95
		# Road vehicles keep to the right, so the driver sits on the left.
		x = -0.38 if small else -(out.shell.half_width_at(out.sill_y) - 0.62)
		desk_under_eye = 0.50 if small else 0.60
	var y := clampf(out.floor_y + _EYE_ABOVE_FLOOR_M, out.sill_y + _EYE_ABOVE_SILL_M, maxf(out.head_y - _EYE_BELOW_HEAD_M, out.sill_y + _EYE_ABOVE_SILL_M))
	out.eye = Vector3(x, y, -(out.glass_f(x, y) - before_glass))
	out.desk_y = y - desk_under_eye
	if loco:
		out.wall_f = out.shell.half_length - 2.75
	elif out.kind != Kind.ROAD:
		out.wall_f = minf(out.shell.front - 0.12, -out.eye.z - 0.62)
	return out


## How far forward the nose reaches at `x` and the height `y`.
func glass_f(x: float, y: float) -> float:
	return -shell.on_nose(nose, x, y)[0].z


## The half width between the walls at the place `f` and the height `y`; 0 ahead of the nose.
func half_at(f: float, y: float) -> float:
	if f <= shell.front:
		return shell.half_width_at(y) - WALL_M
	var row := 0
	while row < nose.heights.size() - 2 and y > nose.heights[row + 1]:
		row += 1
	var t := clampf((y - nose.heights[row]) / (nose.heights[row + 1] - nose.heights[row]), 0.0, 1.0)
	for k in nose.columns:
		var a := nose.points[row][k].lerp(nose.points[row + 1][k], t)
		var b := nose.points[row][k + 1].lerp(nose.points[row + 1][k + 1], t)
		if f >= -a.z and f <= -b.z:
			return maxf(lerpf(a.x, b.x, (f + a.z) / maxf(a.z - b.z, 1e-6)) - WALL_M, 0.0)
	return 0.0


## `p` moved so that it lies between the walls and behind the windscreen.
func fit(p: Vector3) -> Vector3:
	var f := minf(-p.z, glass_f(0.0, p.y) - 0.10)
	var half := maxf(half_at(f, p.y) - 0.015, 0.05)
	return Vector3(clampf(p.x, -half, half), p.y, -f)


## The point `x` beside, `y` above and `d` ahead of the eye.
func from_eye(x: float, y: float, d: float) -> Vector3:
	return eye + Vector3(x, y, -d)


## Half the width of the windscreen's glass in front of the driver, at the height `y`.
func glass_half(y: float) -> float:
	var row := 0
	while row < nose.bands.size() - 1 and y > nose.heights[row + 1]:
		row += 1
	for k in range(nose.columns - 1, -1, -1):
		if nose.glass[row][k] == 0:
			return nose.points[row][k + 1].x
	return nose.points[row][0].x

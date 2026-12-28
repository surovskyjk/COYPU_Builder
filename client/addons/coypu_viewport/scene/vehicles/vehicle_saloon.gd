class_name VehicleSaloon
extends RefCounted
## The passenger room as it is seen by someone who stands in it (T-327): seats in facing bays with tables, luggage racks, screens and grips at the
## doors, light bands, and an open gangway where the set can be walked through. It goes into the near body's own mesh, which [CabKit] builds only
## for a car a camera is in; from outside a car keeps the plain rows of [VehicleInterior].

const FLOOR := Color(0.20, 0.21, 0.23)
const AISLE := Color(0.30, 0.31, 0.32)
const CEILING := Color(0.80, 0.80, 0.78)
const PANEL := Color(0.72, 0.72, 0.69)
const TRIM := Color(0.36, 0.38, 0.41)
const DARK := Color(0.085, 0.09, 0.10)
const BARE := Color(0.70, 0.71, 0.73)
const GRIP := Color(0.90, 0.70, 0.12)
const FOLDS := Color(0.17, 0.175, 0.185)
const LIGHT := Color(1.0, 0.96, 0.88)

const _INNER := VehicleShape.INNER
const _STEEL := VehicleShape.STEEL
const _SEAT := VehicleShape.SEAT
const _BAY_M := 1.80
const _ROW_M := 0.84
const _TRAM_ROW_M := 0.80
const _SEAT_WIDE_M := 0.445
## Half the width and the height of the way through a gangway.
const _WAY_HALF_M := 0.52
const _WAY_HIGH_M := 2.02

var _model: VehicleModel
var _shape: VehicleShape
var _shell: VehicleShell
var _floor := 0.0
var _ceiling := 0.0
var _half := 0.0
var _from := 0.0
var _to := 0.0
var _local := false


## Draws the room of `model` into `shape`, up to the place `front_f` where the driver's cab begins, or to the car's end when it is NAN.
static func draw(model: VehicleModel, shape: VehicleShape, front_f := NAN) -> void:
	var room := VehicleSaloon.new()
	room._model = model
	room._shape = shape
	room._shell = model.shell()
	room._draw(front_f)


func _draw(front_f: float) -> void:
	var look := _model.look
	_floor = _model.inner_floor()
	_ceiling = _shell.ys[VehicleShell.CANT] + 0.06
	_half = _shell.half_width_at(_floor + 0.4) - 0.07
	_from = _shell.rear
	_to = _shell.front if is_nan(front_f) else front_f
	_local = look in VehicleLook.TRAMS or look in VehicleLook.ROAD
	var loco := look == VehicleLook.LOCO_ELECTRIC or look == VehicleLook.LOCO_DIESEL
	if look == VehicleLook.SERVICE_CAR:
		_draw_small_car()
		return
	if loco:
		VehicleInterior.draw_wall(_shape, _half, -(_shell.half_length - 2.75), _floor, _ceiling, false)
	if _model.has_cab(-1.0):
		VehicleInterior.draw_cab(_shape, _shell, -1.0, _half, _floor, _ceiling, loco, false)
		_from = _shell.rear + 0.14
	if loco:
		_level(-_half, _half, -_shell.half_length + 2.75, _shell.rear, _floor, 1.0, FLOOR)
		return
	_draw_surfaces()
	if not _model.has_cab(-1.0):
		_draw_end(-1.0)
	if is_nan(front_f):
		_draw_end(1.0)
	var spaces := _spaces()
	for space: Vector2 in spaces:
		if _local:
			_draw_rows(space)
		else:
			_draw_bays(space)
	for door: Array in _model.doors():
		_draw_door(float(door[0]), float(door[1]))
	if _local:
		_draw_straps(spaces)


## A level face between two sides and two places along the car, looking up or down.
func _level(x0: float, x1: float, f0: float, f1: float, y: float, up: float, color: Color, slot := _INNER) -> void:
	_shape.quad(slot, Vector3(x0, y, -f0), Vector3(x1, y, -f0), Vector3(x1, y, -f1), Vector3(x0, y, -f1), Vector3(0, up, 0), color)


func _piece(slot: int, at: Vector3, size: Vector3, bevel: float, color: Color, turn := Basis.IDENTITY) -> void:
	_shape.cushion(slot, Transform3D(turn, at), size, bevel, color)


## A bar along the car, from `f0` to `f1`.
func _bar(x: float, y: float, f0: float, f1: float, radius: float, color: Color, sides := 6) -> void:
	_shape.rod(_STEEL, Vector3(x, y, -f0), Vector3(x, y, -f1), radius, radius, sides, color)


## The spaces between the doors, where seats stand, as (from, to).
func _spaces() -> Array[Vector2]:
	var out: Array[Vector2] = []
	var from := _from + (0.12 if _local else 0.10)
	var doors := _model.doors().duplicate()
	doors.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) < float(b[0]))
	for door: Array in doors:
		var to := float(door[0]) - 0.16
		if to - from > 0.5:
			out.append(Vector2(from, to))
		from = float(door[1]) + 0.16
	if _to - 0.10 - from > 0.5:
		out.append(Vector2(from, _to - 0.10))
	return out


# --- floor, ceiling, lights and ends ---------------------------------------------------------------------------------


func _draw_surfaces() -> void:
	var aisle := 0.36
	for side: float in [-1.0, 1.0]:
		_level(side * aisle, side * _half, _from, _to, _floor, 1.0, FLOOR)
	_level(-aisle, aisle, _from, _to, _floor, 1.0, AISLE)
	# The ceiling's middle, its light bands, and the coves that lead down to the walls.
	var head := _shell.ys[VehicleShell.CANT]
	var top := _ceiling
	var band := minf(_half * 0.52, 0.66)
	var lamp := 0.075
	_level(-band + lamp, band - lamp, _from, _to, top, -1.0, CEILING)
	for side: float in [-1.0, 1.0]:
		_level(side * (band - lamp), side * (band + lamp), _from + 0.15, _to - 0.15, top - 0.008, -1.0, LIGHT, VehicleShape.CEILING_LIGHT)
		_level(side * (band - lamp), side * (band + lamp), _from, _to, top, -1.0, TRIM)
		for edge: float in [band - lamp, band + lamp]:
			_piece(_INNER, Vector3(side * edge, top - 0.004, -(_from + _to) * 0.5), Vector3(0.014, 0.024, _to - _from), 0.004, TRIM)
		var a := Vector2(band + lamp, top)
		var b := Vector2(_half - 0.10, top - 0.012)
		var c := Vector2(_shell.half_width_at(head - 0.10) - 0.045, head - 0.10)
		for strip: Array in [[a, b], [b, c]]:
			var p := strip[0] as Vector2
			var q := strip[1] as Vector2
			_shape.quad(_INNER, Vector3(side * p.x, p.y, -_from), Vector3(side * p.x, p.y, -_to), Vector3(side * q.x, q.y, -_to), Vector3(side * q.x, q.y, -_from), Vector3(-side * 0.4, -1, 0), CEILING)
		_draw_vents(side, band)


## The slots the fresh air comes from, beside the light bands.
func _draw_vents(side: float, band: float) -> void:
	var f := _from + 0.6
	while f + 0.9 < _to - 0.3:
		for i in 2:
			_level(side * (band + 0.16 + i * 0.035), side * (band + 0.178 + i * 0.035), f, f + 0.9, _ceiling - 0.004 - 0.012 * 0.3, -1.0, DARK)
		f += 1.5


## The room's end that looks to `facing`: open into the next car where the set can be walked through, a glazed door elsewhere.
func _draw_end(facing: float) -> void:
	var f := _shell.front if facing > 0.0 else _shell.rear
	var open := _model.walks_through(facing)
	var way := _WAY_HALF_M if open else 0.40
	var top := minf(_floor + _WAY_HIGH_M, _ceiling - 0.10)
	var head_half := _half - 0.02
	for part: Array in [[-_half, -way, _floor, _ceiling], [way, _half, _floor, _ceiling], [-way, way, top, _ceiling]]:
		_shape.quad(_INNER, Vector3(maxf(part[0], -head_half), part[2], -f), Vector3(minf(part[1], head_half), part[2], -f), Vector3(minf(part[1], head_half), part[3], -f),
			Vector3(maxf(part[0], -head_half), part[3], -f), Vector3(0, 0, facing), PANEL)
	var inside := -f + facing * 0.012
	for side: float in [-1.0, 1.0]:
		_piece(_INNER, Vector3(side * way, (_floor + top) * 0.5, inside), Vector3(0.07, top - _floor, 0.05), 0.012, TRIM)
	_piece(_INNER, Vector3(0, top, inside), Vector3(way * 2.0 + 0.07, 0.07, 0.05), 0.012, TRIM)
	if open:
		_draw_tunnel(facing, f, way, top)
		return
	_shape.quad(_INNER, Vector3(-way, _floor, -f), Vector3(way, _floor, -f), Vector3(way, top, -f), Vector3(-way, top, -f), Vector3(0, 0, facing), PANEL.darkened(0.12))
	_piece(VehicleShape.WINDOW, Vector3(0, _floor + 1.42, inside - facing * 0.006), Vector3(0.44, 0.80, 0.012), 0.004, Color.BLACK)
	for x: float in [-0.235, 0.235]:
		_piece(VehicleShape.RUBBER, Vector3(x, _floor + 1.42, inside), Vector3(0.03, 0.86, 0.02), 0.008, DARK)
	for y: float in [1.0, 1.84]:
		_piece(VehicleShape.RUBBER, Vector3(0, _floor + y, inside), Vector3(0.50, 0.03, 0.02), 0.008, DARK)
	_shape.rod(_STEEL, Vector3(0.31, _floor + 0.80, inside + facing * 0.035), Vector3(0.31, _floor + 1.25, inside + facing * 0.035), 0.012, 0.012, 8, BARE)


## The bellows seen from inside, to the middle of the gap, with the plate one walks on. The next car draws the other half.
func _draw_tunnel(facing: float, f: float, way: float, top: float) -> void:
	var reach := facing * (_model.half_length() + _model.gangway_size().w * 0.5 + 0.02)
	var folds := maxi(2, roundi(absf(reach - f) / 0.11))
	var middle := (_floor + top) * 0.5
	for i in folds:
		var f0 := lerpf(f, reach, float(i) / folds)
		var f1 := lerpf(f, reach, (i + 1.0) / folds)
		var fm := (f0 + f1) * 0.5
		for half: Array in [[f0, 0.0, fm, 0.06], [fm, 0.06, f1, 0.0]]:
			var a := float(half[1])
			var b := float(half[3])
			for side: float in [-1.0, 1.0]:
				_shape.quad(_INNER, Vector3(side * (way + a), _floor, -half[0]), Vector3(side * (way + a), top, -half[0]), Vector3(side * (way + b), top, -half[2]),
					Vector3(side * (way + b), _floor, -half[2]), Vector3(-side, 0, 0), FOLDS.lightened(0.05 if b > a else 0.0))
			_shape.quad(_INNER, Vector3(-way, top + a, -half[0]), Vector3(way, top + a, -half[0]), Vector3(way, top + b, -half[2]), Vector3(-way, top + b, -half[2]), Vector3(0, middle - top, 0), FOLDS)
	_level(-way - 0.02, way + 0.02, f - facing * 0.10, reach, _floor + 0.012, 1.0, BARE.darkened(0.45), _STEEL)
	for side: float in [-1.0, 1.0]:
		_shape.rod(_STEEL, Vector3(side * (way - 0.05), _floor + 0.75, -f + facing * 0.05), Vector3(side * (way - 0.05), _floor + 1.35, -f + facing * 0.05), 0.014, 0.014, 8, GRIP)


# --- a train's seats --------------------------------------------------------------------------------------------------


## Bays of two rows that face each other over a table, and one row more where half a bay is left.
func _draw_bays(space: Vector2) -> void:
	var long := space.y - space.x
	var bays := int(floorf(long / (_BAY_M - 0.10)))
	var left := long - bays * _BAY_M
	var rows := 1 if left >= _ROW_M else 0
	var stretch := clampf((long - rows * _ROW_M) / maxf(bays * _BAY_M, 0.1), 0.94, 1.12)
	var bay := _BAY_M * stretch
	var start := (space.x + space.y) * 0.5 - (bays * bay + rows * _ROW_M) * 0.5
	for side: float in [-1.0, 1.0]:
		var f := start
		for i in bays:
			_pair(side, f + 0.34, 1.0)
			_pair(side, f + bay - 0.34, -1.0)
			_table(side, f + bay * 0.5)
			f += bay
		for i in rows:
			_pair(side, f + 0.34, 1.0)
	_draw_rack(space)
	for side: float in [-1.0, 1.0]:
		# The window's ledge and the heater along the floor.
		var ledge := _shell.ys[VehicleShell.WINDOW] - 0.02
		_piece(_INNER, Vector3(side * (_shell.half_width_at(ledge) - 0.075), ledge, -(space.x + space.y) * 0.5), Vector3(0.07, 0.03, space.y - space.x), 0.010, TRIM)
		_piece(_INNER, Vector3(side * (_half - 0.03), _floor + 0.10, -(space.x + space.y) * 0.5), Vector3(0.10, 0.20, space.y - space.x), 0.014, TRIM.darkened(0.2))


## Two seats side by side, the backs towards −`facing`. `f` is the cushions' middle.
func _pair(side: float, f: float, facing: float) -> void:
	var outer := _half - 0.10 - _SEAT_WIDE_M * 0.5
	var fabric := _model.seat_color()
	for i in 2 if _half > 1.12 else 1:
		_seat(side * (outer - i * (_SEAT_WIDE_M + 0.02)), f, facing, fabric, side if i == 0 else -side)
	var middle := side * (outer - 0.5 * (_SEAT_WIDE_M + 0.02))
	_piece(_STEEL, Vector3(middle, _floor + 0.17, -f), Vector3(0.07, 0.34, 0.26), 0.02, TRIM)
	_piece(_STEEL, Vector3(middle, _floor + 0.345, -f), Vector3(0.80, 0.03, 0.30), 0.010, TRIM)


func _seat(x: float, f: float, facing: float, fabric: Color, aisle: float) -> void:
	var turn := Basis.IDENTITY if facing > 0.0 else Basis(Vector3.UP, PI)
	var frame := Transform3D(turn, Vector3(x, _floor, -f))
	var side := aisle * facing
	_shape.cushion(_SEAT, frame * Transform3D(Basis(Vector3.RIGHT, deg_to_rad(5.0)), Vector3(0, 0.415, -0.01)), Vector3(_SEAT_WIDE_M - 0.015, 0.11, 0.45), 0.035, fabric)
	var back := frame * Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-11.0)), Vector3(0, 0.76, 0.265))
	_shape.cushion(_SEAT, back, Vector3(_SEAT_WIDE_M - 0.025, 0.66, 0.085), 0.034, fabric)
	_shape.cushion(_SEAT, back * Transform3D(Basis.IDENTITY, Vector3(0, 0.355, -0.012)), Vector3(_SEAT_WIDE_M - 0.10, 0.19, 0.095), 0.034, fabric.darkened(0.42))
	# The shell behind the cushions, the arm rest, and the grip on the corner by the aisle.
	_shape.cushion(_INNER, back * Transform3D(Basis.IDENTITY, Vector3(0, 0.03, 0.048)), Vector3(_SEAT_WIDE_M, 0.80, 0.022), 0.010, TRIM.darkened(0.25))
	_shape.cushion(_INNER, frame * Transform3D(Basis.IDENTITY, Vector3(-side * _SEAT_WIDE_M * 0.5, 0.645, 0.06)), Vector3(0.040, 0.035, 0.30), 0.013, DARK)


## A table at the wall, with its foot.
func _table(side: float, f: float) -> void:
	var wide := 0.62 if _half > 1.12 else 0.40
	var x := side * (_half - 0.06 - wide * 0.5)
	_piece(_INNER, Vector3(x, _floor + 0.725, -f), Vector3(wide, 0.028, 0.40), 0.012, Color(0.62, 0.60, 0.56))
	_piece(_STEEL, Vector3(x, _floor + 0.706, -f), Vector3(wide - 0.03, 0.018, 0.37), 0.006, BARE.darkened(0.3))
	_piece(_STEEL, Vector3(side * (_half - 0.10), _floor + 0.45, -f), Vector3(0.05, 0.50, 0.05), 0.014, TRIM)
	_piece(_INNER, Vector3(side * (_half - 0.06), _floor + 0.60, -f), Vector3(0.05, 0.16, 0.20), 0.016, DARK)


## The luggage rack along the wall over the windows.
func _draw_rack(space: Vector2) -> void:
	var y := minf(_shell.ys[VehicleShell.CANT] - 0.06, _ceiling - 0.30)
	for side: float in [-1.0, 1.0]:
		var wall := _shell.half_width_at(y) - 0.055
		var edge := wall - 0.40
		var middle := -(space.x + space.y) * 0.5
		var long := space.y - space.x
		for i in 3:
			_bar(side * (edge + 0.07 + i * 0.09), y - 0.012 - i * 0.006, space.x, space.y, 0.007, BARE, 5)
		_piece(_STEEL, Vector3(side * edge, y + 0.012, middle), Vector3(0.028, 0.045, long), 0.010, BARE)
		_piece(_INNER, Vector3(side * (wall - 0.045), y - 0.03, middle), Vector3(0.09, 0.028, long), 0.010, TRIM)
		var count := maxi(1, roundi(long / _BAY_M))
		for i in count + 1:
			var f := lerpf(space.x + 0.03, space.y - 0.03, float(i) / count)
			_piece(_STEEL, Vector3(side * (wall + edge) * 0.5, y - 0.022, -f), Vector3(wall - edge, 0.026, 0.022), 0.007, BARE.darkened(0.15))


## What stands at a door: the screens that keep the draught off the seats, the grips, the header with its light strip, and a warning line.
func _draw_door(f0: float, f1: float) -> void:
	var middle := -(f0 + f1) * 0.5
	var wide := f1 - f0
	var pane := minf(_floor + 1.78, _shell.ys[VehicleShell.CANT] - 0.10)
	var deep := 0.46 if _local else 0.90
	var color := GRIP if _local else BARE
	for side: float in [-1.0, 1.0]:
		var wall := _half + 0.01
		_level(side * (_half - 0.10), side * (_half - 0.04), f0, f1, _floor + 0.003, 1.0, GRIP)
		var head := minf(_shell.ys[VehicleShell.CANT] - 0.02, _floor + 2.12)
		_piece(_INNER, Vector3(side * (_shell.half_width_at(head) - 0.11), head + 0.02, middle), Vector3(0.16, 0.20, wide + 0.10), 0.030, TRIM)
		for f: float in [f0 - 0.10, f1 + 0.10]:
			if f < _from + 0.05 or f > _to - 0.05:
				continue
			var x := side * (wall - deep * 0.5)
			_piece(_INNER, Vector3(x, _floor + 0.52, -f), Vector3(deep, 0.92, 0.030), 0.010, PANEL.darkened(0.10))
			for z: float in [-0.007, 0.007]:
				_shape.quad(VehicleShape.GLASS, Vector3(x - deep * 0.5, _floor + 0.98, -f + z), Vector3(x + deep * 0.5, _floor + 0.98, -f + z), Vector3(x + deep * 0.5, pane, -f + z),
					Vector3(x - deep * 0.5, pane, -f + z), Vector3(0, 0, signf(z)), Color(0.30, 0.36, 0.40))
			_piece(_STEEL, Vector3(x, pane, -f), Vector3(deep, 0.022, 0.026), 0.007, BARE)
			var post := side * (wall - deep)
			_shape.rod(_STEEL, Vector3(post, _floor, -f), Vector3(post, _ceiling, -f), 0.017, 0.017, 10, color)
	if not _local and wide > 1.0:
		_shape.rod(_STEEL, Vector3(0, _floor, middle), Vector3(0, _ceiling, middle), 0.019, 0.019, 12, BARE)


# --- a tram's and a bus's seats ----------------------------------------------------------------------------------------


func _draw_rows(space: Vector2) -> void:
	var count := int(floorf((space.y - space.x) / _TRAM_ROW_M))
	if count < 1:
		return
	var pitch := (space.y - space.x) / count
	for i in count:
		var f := space.x + (i + 0.5) * pitch
		_shell_seat(_half - 0.31, f)
		_shell_seat(-_half + 0.31, f)
		if _half > 1.12:
			_shell_seat(-_half + 0.31 + 0.46, f)
		if i % 2 == 1:
			var x := _half - 0.31 - 0.25
			_shape.rod(_STEEL, Vector3(x, _floor + 0.90, -f + 0.22), Vector3(x, _ceiling, -f + 0.22), 0.016, 0.016, 8, GRIP)
	for side: float in [-1.0, 1.0]:
		_piece(_INNER, Vector3(side * (_half - 0.02), _floor + 0.09, -(space.x + space.y) * 0.5), Vector3(0.10, 0.18, space.y - space.x), 0.014, TRIM.darkened(0.2))


## A seat of a tram or a bus: a moulded shell with thin cushions and a grip on its back.
func _shell_seat(x: float, f: float) -> void:
	var fabric := _model.seat_color()
	var frame := Transform3D(Basis.IDENTITY, Vector3(x, _floor, -f))
	_shape.cushion(_INNER, frame * Transform3D(Basis(Vector3.RIGHT, deg_to_rad(4.0)), Vector3(0, 0.40, 0)), Vector3(0.43, 0.045, 0.42), 0.018, TRIM)
	_shape.cushion(_SEAT, frame * Transform3D(Basis(Vector3.RIGHT, deg_to_rad(4.0)), Vector3(0, 0.432, -0.01)), Vector3(0.38, 0.045, 0.37), 0.018, fabric)
	var back := frame * Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-12.0)), Vector3(0, 0.70, 0.245))
	_shape.cushion(_INNER, back, Vector3(0.43, 0.60, 0.040), 0.018, TRIM)
	_shape.cushion(_SEAT, back * Transform3D(Basis.IDENTITY, Vector3(0, 0.0, -0.024)), Vector3(0.38, 0.50, 0.035), 0.016, fabric)
	_piece(_STEEL, Vector3(x, _floor + 0.19, -f + 0.05), Vector3(0.06, 0.38, 0.20), 0.018, TRIM.darkened(0.2))
	var y := _floor + 1.05
	for end: float in [-0.17, 0.17]:
		_shape.rod(_STEEL, Vector3(x + end, y - 0.10, -f + 0.29), Vector3(x + end, y, -f + 0.32), 0.012, 0.012, 6, GRIP)
	_shape.rod(_STEEL, Vector3(x - 0.17, y, -f + 0.32), Vector3(x + 0.17, y, -f + 0.32), 0.012, 0.012, 6, GRIP)


## The two bars under the ceiling and the straps on them.
func _draw_straps(spaces: Array[Vector2]) -> void:
	if spaces.is_empty():
		return
	var y := minf(_ceiling - 0.16, _floor + 1.98)
	for side: float in [-1.0, 1.0]:
		var x := side * 0.36
		_bar(x, y, _from + 0.2, _to - 0.2, 0.016, GRIP, 8)
		var f := _from + 0.45
		var i := 0
		while f < _to - 0.35:
			if i % 4 == 0:
				_shape.rod(_STEEL, Vector3(x, y, -f), Vector3(x, _ceiling, -f), 0.012, 0.012, 6, GRIP)
			else:
				_piece(VehicleShape.RUBBER, Vector3(x, y - 0.09, -f), Vector3(0.030, 0.20, 0.006), 0.0025, DARK)
				_piece(_INNER, Vector3(x, y - 0.215, -f), Vector3(0.026, 0.026, 0.115), 0.010, GRIP.darkened(0.1))
				for end: float in [-0.045, 0.045]:
					_piece(_INNER, Vector3(x, y - 0.175, -f + end), Vector3(0.018, 0.085, 0.018), 0.007, GRIP.darkened(0.1))
			f += 0.42
			i += 1


# --- a service car ------------------------------------------------------------------------------------------------------


## A passenger seat beside the driver's and a bench behind them. `_to` is just behind the driver.
func _draw_small_car() -> void:
	_level(-_half, _half, _shell.rear, _shell.front, _floor, 1.0, FLOOR)
	var fabric := _model.seat_color().darkened(0.3)
	_seat(0.38, _to + 0.42, 1.0, fabric, -1.0)
	var bench := _to - 0.45
	if bench - 0.4 > _shell.rear:
		for x: float in [-0.46, 0.0, 0.46]:
			_seat(x, bench, 1.0, fabric, 1.0)

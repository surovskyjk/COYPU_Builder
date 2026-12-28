class_name VehicleModel
extends RefCounted
## The meshes of one kind of car at three levels (T-276, T-310): the near body with its details beside it, glass and an inside; the middle one
## drawn from [constant MID_FROM_M], whose opaque windows show a stand-in for the inside; and the far one from [constant FAR_FROM_M]. They are built from the car's dimensions and look alone, once per kind,
## and kept, so equal cars share them. The body fits the box of [method CarMeshBuilder.body_mesh]'s contract (length, width, height, floor); what
## stands out of that box, the couplers, mirrors, skirts, underframe, lamps' glass and pantograph, is in the details' mesh.
##
## [VehicleShell] makes the lofted bodies and [VehicleInterior] what is inside; this class says, per look, where its rows, windows, doors and
## noses are. Beside the levels stand the plates of the destination displays and the bellows to the next car, which each car dresses itself.

## The levels go by the distance to a car's middle, so half a long car's length is added to the 30 m and 150 m a car's nearest part may be at.
const MID_FROM_M := 44.0
const FAR_FROM_M := 164.0
## The height of a contact wire above the rails or the road that a raised pantograph or pole reaches up to: the usual height, less a hair.
const CONTACT_WIRE_M := 5.5
const PANTOGRAPH_REACH_M := CONTACT_WIRE_M - 0.02

const ROOF_GREY := Color(0.43, 0.45, 0.47)
## The two flanks of a fold of the gangway's bellows: apart enough to be told from the side in any light.
const FOLD_LIGHT := Color(0.34, 0.345, 0.36)
const FOLD_DARK := Color(0.14, 0.14, 0.15)
const DARK := Color(0.12, 0.12, 0.13)
const FRAME := Color(0.2, 0.2, 0.21)
const BARE_STEEL := Color(0.55, 0.56, 0.57)
const INSULATOR := Color(0.42, 0.2, 0.12)
const AMBER := Color(1.0, 0.62, 0.12)
## The looks whose cars one walks through from end to end.
const WALK_THROUGH: Array[StringName] = [VehicleLook.EMU_END, VehicleLook.EMU_MID, VehicleLook.TRAM_LOWFLOOR_END, VehicleLook.TRAM_LOWFLOOR_MID]

static var _models: Dictionary = {}
static var _builds := 0

var body: ArrayMesh
var detail: ArrayMesh
var mid: ArrayMesh
var far: ArrayMesh
## The displays' plates, whose UV is the place on the text, and the bellows from this car's rear end to the next car.
var display: ArrayMesh
var gangway: ArrayMesh
## The width of the front display over its height, for the text on it.
var display_aspect := 6.0
var look: StringName
## What the shader paints the body by: see `vehicle_livery.gdshaderinc`.
var bands := Vector4(0.9, 1.1, 1.3, 2.5)
var bands_in := Vector4(1.3, 0.9, 1.5, 2.5)
## Where the head lamps stand on the front, in the body's axes; zero without any.
var lamp_spot := Vector3.ZERO

var _spec: Dictionary
var _shell: VehicleShell
var _body: VehicleShape
var _under: VehicleShape
var _near := true
var _fine := true
var _opened := false
var _sign: VehicleShape
var _bellows: VehicleShape
var _doors: Array = []
var _cabs: Array[bool] = [false, false]
var _pantographs := 0
var _leads := false
var _trails := false
var _length := 0.0
var _half := 0.0
var _w := 0.0
var _floor := 0.0
var _top := 0.0
var _roof := 0.0
var _pivot := 0.0
var _wheelbase := 0.0
var _wheel := 0.0
var _main := Color.WHITE
var _dark_main := Color.WHITE
var _light := Color.WHITE
var _accent := Color.WHITE
var _front_nose: VehicleShell.Nose
var _rear_nose: VehicleShell.Nose


## The model of the car `spec` (a `CarSpecDTO` dictionary with the set's fields), made on the first call for its kind and shared after it.
static func of(spec: Dictionary) -> VehicleModel:
	var key := key_of(spec)
	if not _models.has(key):
		var model := VehicleModel.new()
		model._make(spec)
		_models[key] = model
		_builds += 1
	return _models[key]


## How many models were built so far (T-276: equal cars build one).
static func builds() -> int:
	return _builds


static func forget_all() -> void:
	_models.clear()


## Everything a model's shape depends on: two cars with the same key are the same meshes.
static func key_of(spec: Dictionary) -> String:
	var kind := VehicleLook.of(spec)
	var index := int(spec.get("set_index", 0))
	var last := int(spec.get("set_count", 1)) - 1
	return "|".join([
		kind, spec.get("length_m"), spec.get("width_m"), spec.get("height_m"), spec.get("floor_height_m"),
		spec.get("bogie_pivot_distance_m"), spec.get("bogie_wheelbase_m"), spec.get("wheel_diameter_m"),
		str(spec.get("color", CarMeshBuilder.DEFAULT_BODY_COLOR)).to_lower(), VehicleLook.cabs(spec, kind),
		VehicleLook.pantographs(spec, kind), index == 0, index == last, spec.get("gap_m", 0.0),
	].map(func(item: Variant) -> String: return str(item)))


## A model whose shell and near body are drawn and kept, for what is built inside them ([CabKit], T-327). Nothing of it is shared or cached here.
static func opened(spec: Dictionary) -> VehicleModel:
	var model := VehicleModel.new()
	model._prepare(spec)
	model._body = VehicleShape.new()
	model._under = VehicleShape.new()
	model._opened = true
	model._draw()
	if model._shell != null:
		model._measure()
	return model


func shell() -> VehicleShell:
	return _shell


func front_nose() -> VehicleShell.Nose:
	return _front_nose


## The near body as it is being collected, while the model is [method opened].
func body_shape() -> VehicleShape:
	return _body


## The door columns of a side, `[from, to]` each.
func doors() -> Array:
	return _doors


## Whether the car's end looking to `facing` opens into the next car of its set.
func walks_through(facing: float) -> bool:
	return look in WALK_THROUGH and not has_cab(facing) and not (_leads if facing > 0.0 else _trails)


## The half width of the bellows, the heights of their foot and top, and the gap they span.
func gangway_size() -> Vector4:
	return Vector4(_w * 0.86, _floor + 0.12, lerpf(_shell.ys[VehicleShell.CANT + 1], _roof, 0.5), float(_spec.get("gap_m", 0.0)))


func _make(spec: Dictionary) -> void:
	_prepare(spec)
	_body = VehicleShape.new()
	_under = VehicleShape.new()
	_sign = VehicleShape.new()
	_bellows = VehicleShape.new()
	_draw()
	if _shell != null:
		_measure()
		VehicleInterior.draw(self, _body, _shell, _doors)
	_finish()


func _prepare(spec: Dictionary) -> void:
	_spec = spec
	look = VehicleLook.of(spec)
	_cabs = VehicleLook.cabs(spec, look)
	_pantographs = VehicleLook.pantographs(spec, look)
	_leads = int(spec.get("set_index", 0)) == 0
	_trails = int(spec.get("set_index", 0)) == int(spec.get("set_count", 1)) - 1
	_length = float(spec["length_m"])
	_half = _length * 0.5
	_w = float(spec["width_m"]) * 0.5
	_floor = float(spec["floor_height_m"])
	_top = _floor + float(spec["height_m"])
	_pivot = float(spec["bogie_pivot_distance_m"]) * 0.5
	_wheelbase = float(spec["bogie_wheelbase_m"])
	_wheel = float(spec["wheel_diameter_m"]) * 0.5
	_set_colors(Color(str(spec.get("color", CarMeshBuilder.DEFAULT_BODY_COLOR))))


func _finish() -> void:
	body = _body.build()
	detail = _under.build()
	display = _sign.build()
	gangway = _bellows.build()
	_sign = null
	_bellows = null
	_fine = false
	_body = VehicleShape.new()
	_under = _body
	_draw()
	mid = _body.build()
	_near = false
	_body = VehicleShape.new()
	_under = _body
	_draw()
	for side: float in [-1.0, 1.0]:
		VehicleRunningGear.draw_plain_wheels(_body, _spec, look, side * _pivot)
	far = _body.build()
	_shell = null
	_front_nose = null
	_rear_nose = null
	_body = null
	_under = null


## The heights the livery and the stand-in for the inside go by.
func _measure() -> void:
	var ys := _shell.ys
	var dark_foot := _shell.colors[0] == _dark_main
	bands = Vector4(ys[1] if dark_foot else 0.0, ys[VehicleShell.STRIPE], ys[VehicleShell.RAIL], ys[VehicleShell.CANT])
	bands_in = Vector4(_w, inner_floor(), ys[VehicleShell.WINDOW], ys[VehicleShell.CANT])


## The height of the floor the passengers stand on: under the windows by a seat's height, and never under the body's own floor.
func inner_floor() -> float:
	return maxf(_floor + 0.06, _shell.ys[VehicleShell.WINDOW] - 0.95)


## The stripe, the light parts and the dark parts all come from the car's one colour. A grey car gets a quiet blue-green accent.
func _set_colors(color: Color) -> void:
	_main = color
	_dark_main = color.darkened(0.45)
	_light = Color(0.92, 0.92, 0.9).lerp(color, 0.06)
	_accent = _light
	if color.s < 0.12:
		_accent = Color(0.1, 0.38, 0.44)
		if color.v > 0.55:
			_light = color.lightened(0.45)


func _draw() -> void:
	match look:
		VehicleLook.EMU_END, VehicleLook.EMU_MID:
			_draw_emu()
		VehicleLook.LOCO_ELECTRIC, VehicleLook.LOCO_DIESEL:
			_draw_loco()
		VehicleLook.COACH:
			_draw_coach()
		VehicleLook.TRAM_CLASSIC_END:
			_draw_classic_tram()
		VehicleLook.TRAM_LOWFLOOR_END, VehicleLook.TRAM_LOWFLOOR_MID:
			_draw_lowfloor_tram()
		VehicleLook.TROLLEYBUS, VehicleLook.BUS:
			_draw_bus()
		VehicleLook.SERVICE_CAR:
			_draw_service_car()
		VehicleLook.WAGON_COVERED, VehicleLook.WAGON_TANK, VehicleLook.WAGON_CONTAINER, VehicleLook.WAGON_OPEN, VehicleLook.WAGON_FLAT:
			VehicleWagons.draw(self, _body, _under, _near)
		_:
			_draw_railcar()


# --- the shell, common to all passenger looks -----------------------------------------------------------------


## Starts a shell whose roof is `gear` metres under the car's top. `part` gives the heights of the rows WAIST to the cantrail as parts of the shell's
## height, `lean` how far the wall leans in from the sill to the cantrail, and `tuck` how far the lower edge is drawn in.
func _start(gear: float, part: Array, lean: float, tuck: float, roundness: float) -> VehicleShell:
	var shell := VehicleShell.new()
	shell.body = _body
	shell.under = _under
	shell.near = _near
	shell.fine = _fine
	shell.reveals = _opened
	_body.lined = _fine
	_body.lining_foot = _floor
	_doors = []
	shell.half_length = _half
	shell.rear = -_half
	shell.front = _half
	shell.main_color = _main
	shell.light_color = _light
	shell.accent_color = _accent
	shell.door_color = _light
	_roof = _top - gear
	var high := _roof - _floor
	var levels := PackedFloat64Array([_floor])
	for value: float in part:
		levels.append(_floor + high * value)
	var widths := PackedFloat64Array([_w - tuck, _w, _w, _w, _w, _w - lean, _w - lean * 1.35])
	shell.set_profile(levels, widths, _roof, roundness, 7 if _fine else (5 if _near else 2))
	_shell = shell
	_front_nose = null
	_rear_nose = null
	return shell


## Noses where the cabs are and flat ends, a little inside the box, where the next car follows.
func _ends(nose_length: float, power: float, rake: Array, texts: Array, recess: float, low_power := 0.0) -> void:
	_shell.front = _half - (nose_length if _cabs[0] else recess)
	_shell.rear = -_half + (nose_length if _cabs[1] else recess)
	var columns := 14 if _fine else (8 if _near else 4)
	for i in 2:
		var facing := 1.0 if i == 0 else -1.0
		if _cabs[i]:
			var nose := _shell.make_nose(facing, power, rake, columns, low_power)
			_shell.draw_nose(nose, texts)
			if i == 0:
				_front_nose = nose
			else:
				_rear_nose = nose
		elif not (_opened and walks_through(facing)):
			_shell.flat_end(facing, _shell.front if i == 0 else _shell.rear, VehicleShape.MATTE, _dark_main if look == VehicleLook.COACH else Color(0.27, 0.275, 0.285))
			_gangway(facing, recess)
	if _near and look not in VehicleLook.ROAD:
		_shell.gutters(ROOF_GREY.darkened(0.45))


## Bellows from the flat end to the box's end; and, behind a car that another follows, those over the gap, which bend (see [method Car.apply_pose]).
func _gangway(facing: float, recess: float) -> void:
	var gap := float(_spec.get("gap_m", 0.0))
	var half_width := _w * 0.86
	var low := _floor + 0.12
	var high := lerpf(_shell.ys[VehicleShell.CANT + 1], _roof, 0.5)
	var folds := 5 if _near else 1
	var reach := recess
	for i in folds:
		var f0 := _half - reach + reach * i / folds
		var step := reach / folds
		var pinch := 0.05 if _near else 0.0
		if _fine:
			_still_fold(facing, f0, f0 + step, half_width, low, high)
		else:
			_bellow(_body, facing, f0, f0 + step, half_width, low, high, pinch)
	if gap <= 0.02:
		return
	if facing < 0.0 and not _trails and _bellows != null:
		var count := maxi(2, roundi(gap / 0.13))
		for i in count:
			_fold(_bellows, float(i) / count, float(i + 1) / count, half_width, low, high, 0.075)
	if not _near and (not _leads if facing > 0.0 else not _trails):
		_bellow(_under, facing, _half, _half + gap * 0.5, half_width, low, high, 0.0)


## The outline of the bellows: a rectangle with round corners.
func _bellows_ring(half_width: float, low: float, high: float) -> Array[Vector2]:
	var centre := Vector2(0, (low + high) * 0.5)
	var ring: Array[Vector2] = []
	for corner in 4:
		var sign_x := 1.0 if corner == 0 or corner == 3 else -1.0
		var sign_y := 1.0 if corner < 2 else -1.0
		for k in 4:
			var angle := PI * 0.5 * (corner + k / 3.0)
			ring.append(centre + Vector2(sign_x * (half_width - 0.3), sign_y * ((high - low) * 0.5 - 0.3)) + Vector2(cos(angle), sin(angle)) * 0.3)
	return ring


## A fold of the short bellows that stand still at a car's end, from `f0` to `f1`, with the plate that closes them.
func _still_fold(facing: float, f0: float, f1: float, half_width: float, low: float, high: float) -> void:
	var centre := Vector2(0, (low + high) * 0.5)
	var ring := _bellows_ring(half_width, low, high)
	var middle := (f0 + f1) * 0.5
	for i in ring.size():
		var a := ring[i]
		var b := ring[(i + 1) % ring.size()]
		var a_in := a - (a - centre).normalized() * 0.055
		var b_in := b - (b - centre).normalized() * 0.055
		var out := (a + b) * 0.5 - centre
		_body.quad(VehicleShape.MATTE, Vector3(a.x, a.y, -f0 * facing), Vector3(b.x, b.y, -f0 * facing), Vector3(b_in.x, b_in.y, -middle * facing), Vector3(a_in.x, a_in.y, -middle * facing), Vector3(out.x, out.y, 0), FOLD_LIGHT)
		_body.quad(VehicleShape.MATTE, Vector3(a_in.x, a_in.y, -middle * facing), Vector3(b_in.x, b_in.y, -middle * facing), Vector3(b.x, b.y, -f1 * facing), Vector3(a.x, a.y, -f1 * facing), Vector3(out.x, out.y, 0), FOLD_DARK)
		_body.triangle(VehicleShape.MATTE, Vector3(centre.x, centre.y, -f1 * facing), Vector3(a.x, a.y, -f1 * facing), Vector3(b.x, b.y, -f1 * facing), Vector3(0, 0, -facing), Vector3(0, 0, -facing), Vector3(0, 0, -facing), FOLD_DARK)


## One fold of the bending bellows, from `t0` to `t1` of the way to the next car. Its corners lie flat in this car's end; the shader spreads them.
func _fold(shape: VehicleShape, t0: float, t1: float, half_width: float, low: float, high: float, pinch: float) -> void:
	var centre := Vector2(0, (low + high) * 0.5)
	var ring := _bellows_ring(half_width, low, high)
	var middle := (t0 + t1) * 0.5
	for i in ring.size():
		var a := ring[i]
		var b := ring[(i + 1) % ring.size()]
		var a_in := a - (a - centre).normalized() * pinch
		var b_in := b - (b - centre).normalized() * pinch
		var out := ((a + b) * 0.5 - centre).normalized()
		for part: Array in [[a, b, t0, a_in, b_in, middle, -1.0], [a_in, b_in, middle, a, b, t1, 1.0]]:
			var normal := Vector3(out.x, out.y, part[6] * -0.9).normalized()
			_fold_face(shape, [part[0], part[1], part[4], part[3]], [part[2], part[2], part[5], part[5]], normal, FOLD_LIGHT if part[6] < 0.0 else FOLD_DARK)


## A face of a fold: the corners' places in the end's plane and how far along each lies. It is wound for a gap that runs along +Z.
func _fold_face(shape: VehicleShape, places: Array, along: Array, normal: Vector3, color: Color) -> void:
	for order: Array in [[0, 1, 2], [0, 2, 3]]:
		var p: Array[Vector3] = []
		for k: int in order:
			p.append(Vector3(places[k].x, places[k].y, along[k]))
		shape.fold(p[0], p[1], p[2], normal, color)


func _bellow(shape: VehicleShape, facing: float, f0: float, f1: float, half_width: float, low: float, high: float, pinch: float) -> void:
	var middle := (f0 + f1) * 0.5
	var color := FOLD_LIGHT.lerp(FOLD_DARK, 0.5)
	var corners := [Vector2(-half_width, low), Vector2(half_width, low), Vector2(half_width, high), Vector2(-half_width, high)]
	for part: Array in [[f0, 1.0, middle, 0.0], [middle, 0.0, f1, 1.0]] if pinch > 0.0 else [[f0, 1.0, f1, 1.0]]:
		for i in 4:
			var a := corners[i] as Vector2
			var b := corners[(i + 1) % 4] as Vector2
			var centre := Vector2(0, (low + high) * 0.5)
			var a0: Vector2 = a - (a - centre).normalized() * pinch * (1.0 - part[1])
			var b0: Vector2 = b - (b - centre).normalized() * pinch * (1.0 - part[1])
			var a1: Vector2 = a - (a - centre).normalized() * pinch * (1.0 - part[3])
			var b1: Vector2 = b - (b - centre).normalized() * pinch * (1.0 - part[3])
			var out := (a + b) * 0.5 - centre
			shape.quad(VehicleShape.MATTE, Vector3(a0.x, a0.y, -part[0] * facing), Vector3(b0.x, b0.y, -part[0] * facing),
				Vector3(b1.x, b1.y, -part[2] * facing), Vector3(a1.x, a1.y, -part[2] * facing), Vector3(out.x, out.y, 0), color)
	shape.quad(VehicleShape.MATTE, Vector3(-half_width, low, -f1 * facing), Vector3(half_width, low, -f1 * facing),
		Vector3(half_width, high, -f1 * facing), Vector3(-half_width, high, -f1 * facing), Vector3(0, 0, -facing), color.darkened(0.3))


## The columns of a side: the fixed parts `[centre, width, kind, ...]` at their places, and the space between them shared out in windows about
## `pane` wide with `post` between them. A space too short for a window stays wall.
func _columns(fixed: Array, pane: float, post: float, kind := "pane") -> Array:
	var from := _shell.rear
	var out: Array = []
	var parts := fixed.duplicate()
	parts.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])
	parts.append([_shell.front, 0.0, "end"])
	for part: Array in parts:
		var to: float = part[0] - part[1] * 0.5
		if to - from > 0.001:
			var count := int(floorf((to - from - post) / (pane + post) + 0.35))
			if count < 1 or pane <= 0.0:
				out.append([from, to, "wall"])
			else:
				var width := (to - from - post * (count + 1)) / count
				var f := from
				for i in count:
					out.append([f, f + post, "wall"])
					out.append([f + post, f + post + width, kind])
					f += post + width
				out.append([f, to, "wall"])
		if String(part[2]) != "end":
			var column := [to, part[0] + part[1] * 0.5]
			if String(part[2]).begins_with("door"):
				_doors.append(column.duplicate())
			column.append_array(part.slice(2))
			out.append(column)
			from = column[1]
	return out


func _both_sides(columns: Array) -> void:
	_shell.side_wall(1.0, columns)
	_shell.side_wall(-1.0, columns)
	_shell.floor_plate(-_half + 0.3, _half - 0.3)
	_body.lined = false


## Whether the end looking to `facing` is the front of the whole set, or its back.
func _is_lit(facing: float) -> bool:
	return _leads if facing > 0.0 else _trails


func _noses() -> Array:
	var out: Array = []
	if _front_nose != null:
		out.append(_front_nose)
	if _rear_nose != null:
		out.append(_rear_nose)
	return out


# --- rail passenger looks ---------------------------------------------------------------------------------------


func _draw_emu() -> void:
	var gear := 0.42
	_start(gear, [0.10, 0.17, 0.22, 0.30, 0.60, 0.72], 0.07, 0.05, 2.7)
	_shell.set_fills([
		[VehicleShape.PAINT, _dark_main], [VehicleShape.PAINT, _main], [VehicleShape.PAINT, _accent], [VehicleShape.PAINT, _main],
		[VehicleShape.PAINT, _shell.mask_color], [VehicleShape.PAINT, _light], [VehicleShape.ROOF, ROOF_GREY]])
	_shell.door_color = _light
	_ends(2.5, 2.7, [[0.0, 0.22], [0.12, 0.05], [0.2, 0.0], [0.30, 0.16], [0.6, 0.95], [0.72, 1.3], [1.0, 1.9]],
		["M", "M", "AAAMMMMM", "MMMmmmmm", "gggmgggg", "LLmmmmmm", "r"], 0.28)
	var doors: Array = []
	for f: float in ([-0.17, 0.27] if _length > 17.0 else [0.0]):
		doors.append([f * _length, 1.5, "door"])
	for i in 2:
		if _cabs[i]:
			doors.append([(1.0 if i == 0 else -1.0) * (_half - 3.0), 0.75, "pane"])
	_both_sides(_columns(doors, 1.75, 0.13))
	for f: float in [-0.33, -0.05, 0.12, 0.3]:
		_roof_unit(f * _length, 0.13 * _length, _w * 1.2, _top - (0.0 if f != 0.3 or _pantographs == 0 else 0.25), f < -0.2 or absf(f - 0.12) < 0.01)
	_skirts(0.32, 0.9, _dark_main)
	_lamps_strip(_shell.ys[VehicleShell.RAIL] + 0.03, _shell.ys[VehicleShell.WINDOW] - 0.07, 0.6, 1.13)
	_wipers(VehicleShell.WINDOW)
	_display(VehicleShell.CANT, 0.75)
	_automatic_couplers(0.95)
	_roof_ducts([-0.42, 0.42], 0.4)
	_antenna(0.18)
	_number(0.33)
	if _pantographs > 0:
		_pantograph(_pivot, true, 1.0)
	if _pantographs > 1:
		_pantograph(-_pivot, false, -1.0)
	_pods([[-0.12, 0.16], [0.08, 0.12]], 0.35, _floor)


func _draw_railcar() -> void:
	_start(0.24, [0.13, 0.20, 0.25, 0.33, 0.66, 0.77], 0.06, 0.06, 2.9)
	_shell.set_fills([
		[VehicleShape.PAINT, _dark_main], [VehicleShape.PAINT, _main], [VehicleShape.PAINT, _accent], [VehicleShape.PAINT, _main],
		[VehicleShape.PAINT, _main], [VehicleShape.PAINT, _main], [VehicleShape.ROOF, ROOF_GREY]])
	_shell.door_color = _light
	_shell.pane_radius = 0.12
	_ends(1.5, 3.4, [[0.0, 0.12], [0.2, 0.0], [0.33, 0.06], [0.66, 0.5], [0.77, 0.66], [1.0, 1.1]],
		["M", "M", "AAAMMMMM", "MMMMmmmm", "ggmggggg", "MMMmmmmm", "r"], 0.28)
	var doors: Array = [[-0.21 * _length, 1.3, "door"], [0.21 * _length, 1.3, "door"]]
	_both_sides(_columns(doors, 1.5, 0.16))
	for f: float in [-0.3, 0.0, 0.3]:
		_roof_unit(f * _length, 0.14 * _length, _w * 1.15, _top, f != 0.0)
	if _near:
		for side: float in [-1.0, 1.0]:
			_under.rod(VehicleShape.STEEL, Vector3(side * 0.35, _roof - 0.05, 0.13 * _length), Vector3(side * 0.35, _top + 0.12, 0.13 * _length), 0.06, 0.06, 8, DARK, false, true)
	_skirts(0.32, 0.85, _dark_main)
	_lamps_strip(1.46, 1.68, 0.66, 1.12)
	_roof_ducts([0.42], 0.4)
	_antenna(0.16)
	_number(0.33)
	_wipers(VehicleShell.WINDOW)
	_display(VehicleShell.CANT, 0.6)
	_buffers(false)
	_pods([[-0.14, 0.14], [0.06, 0.22]], 0.35, _floor)
	if _pantographs > 0:
		_pantograph(_pivot, true, 1.0)


func _draw_coach() -> void:
	_start(0.0, [0.08, 0.20, 0.235, 0.27, 0.62, 0.74], 0.03, 0.04, 2.35)
	_shell.set_fills([
		[VehicleShape.PAINT, _dark_main], [VehicleShape.PAINT, _main], [VehicleShape.PAINT, _accent], [VehicleShape.PAINT, _main],
		[VehicleShape.PAINT, _main], [VehicleShape.PAINT, _main], [VehicleShape.ROOF, ROOF_GREY]])
	_shell.door_color = _dark_main
	_shell.pane_radius = 0.11
	_ends(1.3, 4.0, [[0.0, 0.08], [0.27, 0.0], [0.62, 0.25], [1.0, 0.8]], ["M", "M", "A", "M", "MMMMgggg", "M", "r"], 0.2)
	_both_sides(_columns([[-_half + 1.25, 0.85, "door_high"], [_half - 1.25, 0.85, "door_high"], [_half - 2.35, 0.55, "pane"],
		[-_half + 2.35, 0.55, "pane"]], 1.2, 0.62))
	if _near:
		for i in 5:
			_shell.body.rod(VehicleShape.MATTE, Vector3(0, _top - 0.12, (i - 2) * 0.17 * _length), Vector3(0, _top - 0.004, (i - 2) * 0.17 * _length), 0.2, 0.14, 10, ROOF_GREY.darkened(0.2), false, true)
	_buffers(true)
	_steps([_half - 1.25, -_half + 1.25], 0.85)
	_pods([[-0.13, 0.12], [0.03, 0.10], [0.15, 0.07]], 0.42, _floor)
	_tail_discs(1.75)
	_number(0.0)


func _draw_loco() -> void:
	var electric := look == VehicleLook.LOCO_ELECTRIC
	_start(0.38, [0.16, 0.30, 0.37, 0.42, 0.72, 0.84], 0.1, 0.03, 3.6)
	_shell.set_fills([
		[VehicleShape.PAINT, _dark_main], [VehicleShape.PAINT, _main], [VehicleShape.PAINT, _accent], [VehicleShape.PAINT, _main],
		[VehicleShape.PAINT, _main], [VehicleShape.PAINT, _main], [VehicleShape.ROOF, ROOF_GREY]])
	_shell.door_color = _main.darkened(0.12)
	_shell.pane_radius = 0.07
	_cabs = [true, true]
	_ends(1.6, 4.2, [[0.0, 0.18], [0.16, 0.02], [0.3, 0.0], [0.42, 0.1], [0.72, 0.62], [0.84, 0.86], [1.0, 1.3]],
		[".", "M", "AAAAAAAA", "MMMMMMMM", "gMmggggg", "MMMMmmmm", "r"], 0.2)
	var fixed: Array = []
	for side: float in [-1.0, 1.0]:
		fixed.append([side * (_half - 2.25), 0.7, "door_high"])
		fixed.append([side * (_half - 1.72), 0.2, "wall"])
	var bays := 5
	var room := _length - 6.6
	for i in bays:
		fixed.append([(i - (bays - 1) * 0.5) * room / bays, room / bays - 0.35, "louver" if electric or i != 2 else "pane"])
	_both_sides(_columns(fixed, 0.0, 0.1))
	if _near:
		for side: float in [-1.0, 1.0]:
			for end: float in [-1.0, 1.0]:
				for d: float in [1.82, 2.68]:
					var z := end * (_half - d)
					_under.rod(VehicleShape.STEEL, Vector3(side * (_w + 0.05), _floor + 0.1, z), Vector3(side * (_w + 0.05), _floor + 1.5, z), 0.016, 0.016, 5, BARE_STEEL)
	if electric:
		_roof_unit(0.0, 0.2 * _length, _w * 1.1, _top, true)
		_roof_line(0.28 * _length)
	else:
		_roof_unit(-0.16 * _length, 0.24 * _length, _w * 1.3, _top, true)
		_roof_unit(0.16 * _length, 0.16 * _length, _w * 1.1, _top - 0.12, false)
		_body.rod(VehicleShape.MATTE, Vector3(0.3, _roof - 0.1, -0.02 * _length), Vector3(0.3, _top, -0.02 * _length), 0.16, 0.13, 10, DARK, false, true)
	_lamps_strip(_shell.ys[VehicleShell.WAIST] + 0.12, _shell.ys[VehicleShell.STRIPE] - 0.12, 0.72, 1.1)
	_top_lamp()
	_antenna(0.12)
	_number(0.0)
	_wipers(VehicleShell.WINDOW)
	_buffers(false)
	_plough(0.18)
	_steps([_half - 2.25, -_half + 2.25], 0.6)
	if _pantographs > 0:
		_pantograph(-_pivot, true, -1.0)
	if _pantographs > 1:
		_pantograph(_pivot, false, 1.0)
	_pods([[0.0, clampf((_pivot * 2.0 - _wheelbase - _wheel * 2.0 - 0.8) / _length, 0.05, 0.4)]], 0.3, _floor)


# --- trams -------------------------------------------------------------------------------------------------------


func _draw_classic_tram() -> void:
	_start(0.14, [0.02, 0.09, 0.115, 0.16, 0.68, 0.76], 0.05, 0.0, 2.3)
	_shell.set_fills([
		[VehicleShape.PAINT, _main], [VehicleShape.PAINT, _main], [VehicleShape.PAINT, _light], [VehicleShape.PAINT, _main],
		[VehicleShape.PAINT, _light], [VehicleShape.PAINT, _light], [VehicleShape.ROOF, ROOF_GREY]])
	_shell.door_color = _main
	_shell.pane_radius = 0.14
	_cabs = [true, true]
	_ends(1.55, 2.3, [[0.0, 0.0], [0.16, 0.05], [0.68, 0.42], [0.76, 0.56], [1.0, 1.25]],
		["M", "M", "L", "M", "LgLggLgg", "L", "r"], 0.2)
	var fixed: Array = [[_half - 2.35, 1.25, "door"], [0.0, 1.35, "door"], [-_half + 3.1, 1.35, "door"]]
	_shell.side_wall(1.0, _columns(fixed, 1.25, 0.16))
	_shell.side_wall(-1.0, _columns([], 1.25, 0.16))
	_shell.floor_plate(-_half + 0.5, _half - 0.5)
	_body.lined = false
	_arched_skirts(0.32, 0.72)
	_resistors(-0.13 * _length, 0.34 * _length)
	_roof_ducts([-0.62], 0.36)
	_number(0.18)
	for nose: VehicleShell.Nose in _noses():
		var facing := nose.facing
		for side: float in [-1.0, 1.0]:
			_round_lamp(nose, side * 0.62, _floor + 0.02, 0.12, facing > 0.0 and _is_lit(facing), VehicleShape.HEAD if facing > 0.0 else VehicleShape.TAIL)
			if _near:
				_round_lamp(nose, side * 0.92, _floor + 0.02, 0.055, facing < 0.0 and _is_lit(facing), VehicleShape.TAIL)
		if _near:
			_shell.nose_plate(_under, nose, -0.8, 0.8, _floor - 0.42, _floor - 0.42, 0.0, VehicleShape.STEEL, BARE_STEEL)
	_display(VehicleShell.CANT, 0.55)
	_wipers(VehicleShell.WINDOW)
	_mirrors(_shell.ys[VehicleShell.WINDOW] + 0.75, 0.0)
	if _near:
		for facing: float in [-1.0, 1.0]:
			_under.rod(VehicleShape.STEEL, Vector3(0, 0.55, -facing * (_half - 0.5)), Vector3(0, 0.5, -facing * (_half + 0.4)), 0.045, 0.045, 6, FRAME)
			_under.box(VehicleShape.MATTE, Vector3(0, 0.5, -facing * (_half + 0.45)), Vector3(0.18, 0.2, 0.16), FRAME)
	if _pantographs > 0:
		_pantograph(_pivot, true, -1.0)


func _draw_lowfloor_tram() -> void:
	_start(0.36, [0.06, 0.13, 0.18, 0.27, 0.71, 0.82], 0.06, 0.05, 3.2)
	_shell.set_fills([
		[VehicleShape.PAINT, _dark_main], [VehicleShape.PAINT, _main], [VehicleShape.PAINT, _main], [VehicleShape.PAINT, _main],
		[VehicleShape.PAINT, _shell.mask_color], [VehicleShape.PAINT, _main], [VehicleShape.ROOF, ROOF_GREY]])
	_shell.door_color = _light
	_shell.pane_radius = 0.1
	# A short module may carry its bogie right under its nose, which then has to be square enough at its foot to cover it.
	var foot := 4.4 if _pivot + _wheelbase * 0.5 + _wheel < _half - 0.35 else 9.0
	_ends(2.35, 2.75, [[0.0, 0.06], [0.1, 0.0], [0.16, 0.0], [0.27, 0.12], [0.71, 0.95], [0.82, 1.25], [1.0, 1.75]],
		["M", "MMMMMMMM", "MMMMMMMM", "MMmggggg", "ggmggggg", "MMmmmmmm", "r"], 0.3, foot)
	var reach := (_shell.front - _shell.rear)
	var middle := (_shell.front + _shell.rear) * 0.5
	var fixed: Array = []
	if reach > 6.5:
		fixed = [[middle - reach * 0.27, 1.35, "door"], [middle + reach * 0.27, 1.35, "door"]]
	else:
		fixed = [[middle, 1.35, "door"]]
	var windows := _columns([], 1.6, 0.12, "tall")
	_shell.side_wall(1.0, _columns(fixed, 1.6, 0.12, "tall"))
	# A set of sections has a cab at each end and doors on both sides; a car of its own turns in a loop and has them on its right alone.
	_shell.side_wall(-1.0, _columns(fixed, 1.6, 0.12, "tall") if _is_two_way() else windows)
	_shell.floor_plate(-_half + 0.6, _half - 0.6)
	_body.lined = false
	for f: float in [-0.25, 0.02, 0.27]:
		_roof_unit(middle + f * reach, 0.21 * reach, _w * 1.45, _top - (0.0 if f > -0.1 and f < 0.1 else 0.06), f > 0.1)
	_shell_roof_edge()
	_number(0.0)
	_skirts(minf(0.2, _floor - 0.1), 0.0, _dark_main)
	_lamps_strip(_floor + 0.42, _floor + 0.56, 0.6, 1.0)
	_display(VehicleShell.CANT, 0.7)
	_wipers(VehicleShell.WINDOW)
	_mirrors(_shell.ys[VehicleShell.WINDOW] + 1.0, 0.0)
	if _pantographs > 0:
		_pantograph(0.0, true, 1.0)
	if _pantographs > 1:
		_pantograph(-_pivot, false, -1.0)


func _is_two_way() -> bool:
	return int(_spec.get("set_count", 1)) > 1


## Low side panels along the roof that hide its equipment from below.
func _shell_roof_edge() -> void:
	var y := _shell.ys[VehicleShell.CANT + 1]
	for side: float in [-1.0, 1.0]:
		var x := (_shell.xs[VehicleShell.CANT + 1] - 0.05) * side
		_body.box(VehicleShape.PAINT, Vector3(x, y + 0.14, -(_shell.front + _shell.rear) * 0.5), Vector3(0.05, 0.36, _shell.front - _shell.rear - 0.2), _main, Vector2.ZERO, true)


# --- road ----------------------------------------------------------------------------------------------------------


func _draw_bus() -> void:
	var trolley := look == VehicleLook.TROLLEYBUS
	var arch := _wheel + 0.1
	var high := _top - 0.28 - _floor
	var waist := (_wheel * 2.0 + 0.14 - _floor) / high
	_start(0.28, [0.05, waist, waist + 0.02, waist + 0.045, 0.74, 0.84], 0.05, 0.0, 3.8)
	_shell.set_fills([
		[VehicleShape.PAINT, _main], [VehicleShape.PAINT, _main], [VehicleShape.PAINT, _accent], [VehicleShape.PAINT, _main],
		[VehicleShape.PAINT, _shell.mask_color], [VehicleShape.PAINT, _light], [VehicleShape.MATTE, _light.darkened(0.12)]])
	_shell.door_color = _shell.mask_color
	_shell.pane_radius = 0.07
	_cabs = [true, true]
	var glass := waist - 0.07
	_ends(0.85, 5.0, [[0.0, 0.1], [glass, 0.0], [waist, 0.03], [0.74, 0.22], [0.84, 0.28], [1.0, 0.5]],
		["M", "MMMMMMMM", "AAmggggg", "MMmggggg", "ggmggggg", "LLmmmmmm", "r"], 0.2)
	var wheels: Array = [[_pivot, arch * 2.0 + 0.1, "arch", arch], [-_pivot, arch * 2.0 + 0.1, "arch", arch]]
	var doors: Array = wheels.duplicate()
	var front_room := _half - _pivot - arch - 0.05
	doors.append([_pivot + arch + 0.05 + (front_room - 0.85) * 0.5 + 0.02, minf(1.2, front_room - 0.9), "door"])
	doors.append([0.0, 1.25, "door"])
	doors.append([-_pivot - arch - 0.85, 1.25, "door"])
	_shell.side_wall(1.0, _columns(doors, 1.4, 0.09))
	_shell.side_wall(-1.0, _columns(wheels, 1.4, 0.09))
	_shell.floor_plate(-_pivot + arch, _pivot - arch)
	_body.lined = false
	_roof_unit(0.12 * _length, 0.2 * _length, _w * 1.4, _top, true)
	_roof_unit(-0.16 * _length, 0.22 * _length, _w * 1.4, _top - 0.05, false)
	_lamps_strip(_floor + 0.3, _floor + 0.45, 0.72, 1.12)
	_display(VehicleShell.CANT, 0.8)
	_antenna(0.25)
	_number(-0.44)
	_wipers(VehicleShell.WINDOW)
	_mirrors(_shell.ys[VehicleShell.WINDOW] + 0.95, 0.12)
	for i in _pantographs if trolley else 0:
		_poles(-0.05 * _length - i * 0.6)


func _draw_service_car() -> void:
	var arch := _wheel + 0.06
	var high := _top - _floor
	var waist := (_wheel * 2.0 + 0.1 - _floor) / high
	_start(0.0, [0.06, waist, waist + 0.03, waist + 0.08, 0.86, 0.92], 0.12, 0.0, 4.5)
	_shell.set_fills([
		[VehicleShape.MATTE, DARK], [VehicleShape.PAINT, _main], [VehicleShape.PAINT, _accent], [VehicleShape.PAINT, _main],
		[VehicleShape.PAINT, _main], [VehicleShape.PAINT, _main], [VehicleShape.PAINT, _main]])
	_shell.pane_radius = 0.06
	_shell.door_color = _main
	_cabs = [true, true]
	var bonnet := minf(1.0, _length * 0.2)
	var front_rake := [[0.0, 0.06], [waist * 0.6, 0.0], [waist, 0.05], [waist + 0.08, bonnet], [0.86, bonnet + 0.65], [1.0, bonnet + 1.0]]
	var rear_rake := [[0.0, 0.05], [waist, 0.0], [waist + 0.08, 0.03], [0.86, 0.2], [1.0, 0.45]]
	_shell.front = _half - bonnet - 1.15
	_shell.rear = -_half + 0.6
	var columns := 14 if _fine else (8 if _near else 4)
	_front_nose = _shell.make_nose(1.0, 4.0, front_rake, columns)
	_shell.draw_nose(_front_nose, ["m", "MMMMMMMM", "MMMMMmmm", "MMMMMMMM", "ggmggggg", "M", "M"])
	_rear_nose = _shell.make_nose(-1.0, 5.0, rear_rake, columns)
	_shell.draw_nose(_rear_nose, ["m", "MMMMMMMM", "MMMMMMMM", "MMMMMMMM", "MMMggggg", "M", "M"])
	var front_wheel := minf(_pivot, _shell.front - 0.02)
	var wheels: Array = [[-_pivot, arch * 2.0 + 0.06, "arch", arch]]
	wheels.append([front_wheel, 0.02, "wall"])
	_both_sides(_columns(wheels, 0.95, 0.1))
	for side: float in [-1.0, 1.0]:
		# The front wheel stands under the bonnet, where the nose is not cut: a dark arch is laid on it.
		var middle := Vector3(side * (_w + 0.0004), _floor, -_pivot)
		for i in 10:
			var a := PI * i / 10.0
			var b := PI * (i + 1) / 10.0
			_under.triangle(VehicleShape.MATTE, middle, Vector3(middle.x, maxf(_floor, _wheel + sin(a) * arch), middle.z + cos(a) * arch),
				Vector3(middle.x, maxf(_floor, _wheel + sin(b) * arch), middle.z + cos(b) * arch), Vector3(side, 0, 0), Vector3(side, 0, 0), Vector3(side, 0, 0), DARK)
	_lamps_strip(_floor + high * waist * 0.72, _floor + high * waist * 0.92, 0.5, 0.8)
	_body.box(VehicleShape.BEACON, Vector3(0, _top - 0.03, 0.05 * _length), Vector3(_w * 0.9, 0.06, 0.16), AMBER, Vector2(0.03, 0.03))
	_mirrors(_shell.ys[VehicleShell.WINDOW] + 0.12, -0.4)


# --- parts --------------------------------------------------------------------------------------------------------------


## A box on the roof, its top at `top`, with grilles on its sides and, for a cooler, fans on it.
func _roof_unit(f: float, length: float, width: float, top: float, fans: bool) -> void:
	var low := _roof - 0.2
	var height := top - low - (0.02 if fans else 0.0)
	var color := ROOF_GREY.lightened(0.18)
	_body.box(VehicleShape.MATTE, Vector3(0, low + height * 0.5, -f), Vector3(width, height, length), color, Vector2(0.09, 0.14), true)
	if fans:
		var count := maxi(1, int(length / 1.1))
		for i in count:
			var z := -f + (i - (count - 1) * 0.5) * length / count
			_body.rod(VehicleShape.MATTE, Vector3(0, top - 0.05, z), Vector3(0, top, z), minf(0.36, width * 0.3), minf(0.34, width * 0.28), 14 if _near else 6, color.darkened(0.35), false, true)
			if _near:
				_body.rod(VehicleShape.MATTE, Vector3(0, top - 0.05, z), Vector3(0, top, z), 0.1, 0.1, 8, color, false, false)
	if not _near:
		return
	var slats := maxi(2, int(length / 0.45))
	for i in slats:
		var z0 := -f + length * 0.5 - 0.25 - (length - 0.5) * i / slats
		var z1 := z0 - (length - 0.5) / slats * 0.7
		for side: float in [-1.0, 1.0]:
			var x_low := side * (width * 0.5 - 0.03)
			var x_high := side * (width * 0.5 - 0.075)
			_body.quad(VehicleShape.MATTE, Vector3(x_low, low + height * 0.55, z0), Vector3(x_low, low + height * 0.55, z1),
				Vector3(x_high, low + height * 0.88, z1), Vector3(x_high, low + height * 0.88, z0), Vector3(side, 0.3, 0), color.darkened(0.55))


## Open resistor frames in a row on a classic tram's roof: rails on feet with banks of thin plates between them.
func _resistors(f: float, long: float) -> void:
	var low := _roof - 0.05
	var high := _top
	var half := _w * 0.42
	var count := 4
	for i in count:
		var from := -f - long * 0.5 + long * i / count + 0.05
		var to := from + long / count - 0.1
		if not _near:
			_body.box(VehicleShape.MATTE, Vector3(0, (low + high) * 0.5, (from + to) * 0.5), Vector3(half * 2.0, high - low, to - from), DARK)
			continue
		for x: float in [-half, half]:
			_body.box(VehicleShape.STEEL, Vector3(x, high - 0.02, (from + to) * 0.5), Vector3(0.04, 0.04, to - from), FRAME.lightened(0.2))
			for z: float in [from, to]:
				_body.box(VehicleShape.STEEL, Vector3(x, (low + high) * 0.5, z), Vector3(0.04, high - low, 0.04), FRAME.lightened(0.2))
		var plates := 11 if _fine else 5
		for k in plates:
			_body.box(VehicleShape.STEEL, Vector3(0, high - 0.055, lerpf(from + 0.05, to - 0.05, k / (plates - 1.0))), Vector3(half * 1.9, 0.09, 0.022 if _fine else 0.07), Color(0.36, 0.30, 0.25))


## Cable ducts along the roof at the parts `sides` of its half width, over the middle `reach` of the car to each side.
func _roof_ducts(sides: Array, reach: float) -> void:
	if not _fine:
		return
	for part: float in sides:
		var x := part * _w
		var row := VehicleShell.CANT + 1
		while row < _shell.xs.size() - 2 and _shell.xs[row + 1] > absf(x):
			row += 1
		var t := clampf((_shell.xs[row] - absf(x)) / maxf(_shell.xs[row] - _shell.xs[row + 1], 1e-6), 0.0, 1.0)
		var y := lerpf(_shell.ys[row], _shell.ys[row + 1], t)
		_body.box(VehicleShape.MATTE, Vector3(x, y + 0.015, 0), Vector3(0.14, 0.09, _length * reach * 2.0), ROOF_GREY.lightened(0.08), Vector2(0.02, 0.0), true)
		for i in 7:
			_body.box(VehicleShape.STEEL, Vector3(x, y + 0.02, (i - 3) * _length * reach / 3.2), Vector3(0.2, 0.05, 0.05), ROOF_GREY.darkened(0.25), Vector2.ZERO, true)


## A radio's flat antenna and the horns over the front window, `back` of the car's length behind the end of its straight part.
func _antenna(back: float) -> void:
	if not _fine:
		return
	for nose: VehicleShell.Nose in _noses():
		var f := (nose.start - 0.25 - back) * nose.facing
		_body.box(VehicleShape.MATTE, Vector3(0, _roof + 0.03, -f), Vector3(0.10, 0.10, 0.26), DARK, Vector2(0.03, 0.08), true)
		_body.rod(VehicleShape.RUBBER, Vector3(0.45, _roof - 0.06, -f), Vector3(0.45, _top - 0.02 if _top - _roof > 0.1 else _roof - 0.01, -f), 0.012, 0.008, 5, DARK, false, true)


## The car's made-up number on both sides under the windows, at `place` of its length, in a colour that stands out from the paint there.
func _number(place: float) -> void:
	if not _fine:
		return
	var text := VehicleLettering.number_of(look, int(_spec.get("set_index", 0)))
	# In the dark foot where the body has one, clear of the livery's lines, else in the middle of the lower wall.
	var foot := _shell.ys[VehicleShell.WAIST] - _shell.ys[VehicleShell.LOW]
	var row := VehicleShell.LOW if foot > 0.16 else VehicleShell.WAIST
	var tall := minf(0.13, foot * 0.55) if row == VehicleShell.LOW else 0.13
	var y := lerpf(_shell.ys[row], _shell.ys[row + 1], 0.5) - tall * 0.5
	for side: float in [-1.0, 1.0]:
		VehicleLettering.write(_under, text, side, Vector2(_shell.half_width_at(y), _shell.half_width_at(y + tall)) + Vector2(0.004, 0.004), y, place * _length, tall, _light if row == VehicleShell.LOW or _main.get_luminance() < 0.45 else DARK)


## The high-voltage line along a locomotive's roof: a bar on insulators.
func _roof_line(reach: float) -> void:
	if not _near:
		return
	var y := _top - 0.03
	_body.rod(VehicleShape.STEEL, Vector3(-0.55, y, -reach), Vector3(-0.55, y, reach), 0.022, 0.022, 6, Color(0.5, 0.33, 0.22))
	for i in 5:
		var z := reach * (i - 2) * 0.5
		_insulator(_body, Vector3(-0.55, _roof - 0.12, z), y)


func _insulator(shape: VehicleShape, foot: Vector3, top: float) -> void:
	shape.rod(VehicleShape.PAINT, foot, Vector3(foot.x, top, foot.z), 0.055, 0.04, 6, INSULATOR)
	for i in 3:
		var y := lerpf(foot.y, top, (i + 1) * 0.25)
		shape.rod(VehicleShape.PAINT, Vector3(foot.x, y - 0.015, foot.z), Vector3(foot.x, y + 0.015, foot.z), 0.085, 0.07, 6, INSULATOR, false, true)


## Skirts down to `low` on both sides, open for the bogies when `open_bogies` part of their length is left free, and under the noses.
func _skirts(low: float, open_bogies: float, color: Color) -> void:
	_shell.skirt_y = low
	if low >= _floor - 0.05:
		return
	var free := (_wheelbase * 0.5 + _wheel + 0.12) * open_bogies / 0.85
	var runs: Array = [[-_pivot + free, _pivot - free]]
	if open_bogies <= 0.0:
		runs = [[_shell.rear, _shell.front]]
	elif _pivot + free < _shell.front:
		runs.append([_pivot + free, _shell.front])
	if open_bogies > 0.0 and -_pivot - free > _shell.rear:
		runs.append([_shell.rear, -_pivot - free])
	for side: float in [-1.0, 1.0]:
		_shell.skirt(side, runs, VehicleShape.LIVERY, color)
	for nose: VehicleShell.Nose in _noses():
		_shell.nose_skirt(nose, VehicleShape.LIVERY, color)


## Skirts that follow the wheels in arches and hang down between them, on a car whose wheels end under its floor.
func _arched_skirts(low: float, open_bogies: float) -> void:
	var radius := _wheel + 0.09
	if not _near or _wheel + radius > _floor - 0.02:
		_skirts(low, open_bogies, _main)
		return
	_shell.skirt_y = low
	var axle := _wheelbase * 0.5
	for side: float in [-1.0, 1.0]:
		_shell.arched_skirt(side, _shell.rear, _shell.front, PackedFloat64Array([-_pivot - axle, -_pivot + axle, _pivot - axle, _pivot + axle]), _wheel, radius,
			16 if _fine else 6, VehicleShape.LIVERY, _main)
	for nose: VehicleShell.Nose in _noses():
		_shell.nose_skirt(nose, VehicleShape.LIVERY, _main)


## Equipment cases under the floor, `[place, length]` as parts of the car's length, down to `low`.
func _pods(cases: Array, low: float, high: float) -> void:
	for i in cases.size():
		var length: float = cases[i][1] * _length
		var width := _w * 1.62
		var drop := low + 0.04 * (i % 2)
		_under.box(VehicleShape.MATTE, Vector3(0, (drop + high) * 0.5, -cases[i][0] * _length), Vector3(width, high - drop, length), FRAME.lightened(0.05 * (i % 2)))
		if not _near:
			continue
		var doors := maxi(1, int(length / 0.9))
		for d in doors:
			var z: float = -cases[i][0] * _length + (d - (doors - 1) * 0.5) * length / doors
			for side: float in [-1.0, 1.0]:
				_under.box(VehicleShape.MATTE, Vector3(side * width * 0.5, (drop + high) * 0.5, z), Vector3(0.03, (high - drop) * 0.7, length / doors * 0.8), FRAME.lightened(0.12))
	if _near and high - low > 0.5 and cases.size() > 1:
		for z: float in [0.22 * _length, -0.24 * _length]:
			if absf(z) < _pivot - _wheelbase * 0.5 - _wheel - 0.6:
				_under.rod(VehicleShape.MATTE, Vector3(-_w * 0.6, high - 0.3, z), Vector3(_w * 0.6, high - 0.3, z), 0.2, 0.2, 10, FRAME, true, true)


## Lamp groups low on a nose: a black glass housing with the head lamps outside and the tail lamps inside them. What is in the glass, the lenses
## and the small red lamps, the shader draws.
func _lamps_strip(y0: float, y1: float, x0: float, x1: float) -> void:
	for nose: VehicleShell.Nose in _noses():
		var lit := _is_lit(nose.facing)
		var limit := _w * 0.9
		var a := x0 * limit / 1.25
		var b := x1 * limit / 1.25
		var middle := lerpf(a, b, 0.36)
		var pieces := 6 if _fine else (3 if _near else 1)
		var high := y1 - y0
		if nose.facing > 0.0:
			lamp_spot = _shell.on_nose(nose, (middle + b) * 0.5, (y0 + y1) * 0.5)[0]
		for side: float in [-1.0, 1.0]:
			if _near:
				_shell.nose_plate(_under, nose, side * (a - 0.035), side * (b + 0.035), y0 - 0.03, y1 + 0.03, 0.006, VehicleShape.RUBBER, _shell.mask_color, pieces)
			_shell.nose_plate(_under, nose, side * (middle + 0.012), side * b, y0, y1, 0.014, VehicleShape.HEAD, _lamp_colour(lit and nose.facing > 0.0), pieces, maxf((b - middle) * 1.12 / high, 1.4))
			_shell.nose_plate(_under, nose, side * a, side * (middle - 0.012), y0, y1, 0.014, VehicleShape.TAIL, _lamp_colour(lit and nose.facing < 0.0), pieces, maxf((middle - a) / high, 1.4))


## The colour of a lamp's face, whose alpha says whether it burns.
static func _lamp_colour(lit: bool) -> Color:
	return Color(1, 1, 1, 1.0 if lit else 0.0)


func _top_lamp() -> void:
	for nose: VehicleShell.Nose in _noses():
		var lit := _is_lit(nose.facing) and nose.facing > 0.0
		_shell.nose_plate(_under, nose, -0.17, 0.17, _shell.ys[VehicleShell.CANT] + 0.05, _shell.ys[VehicleShell.CANT] + 0.17, 0.012,
			VehicleShape.HEAD, _lamp_colour(lit), 2, -2.8)


## A round lamp with a bright rim. `slot` says whether it is a head or a tail lamp.
func _round_lamp(nose: VehicleShell.Nose, x: float, y: float, radius: float, lit: bool, slot: int) -> void:
	var spot := _shell.on_nose(nose, x, y, 0.0)
	var out := (spot[1] * Vector3(0.45, 1, 1)).normalized()
	var segments := 18 if _fine else (12 if _near else 6)
	if _near:
		_under.rod(VehicleShape.STEEL, spot[0] - out * 0.05, spot[0] + out * 0.04, radius * 1.25, radius * 1.1, segments, Color(0.78, 0.79, 0.8), false, false)
	if slot == VehicleShape.HEAD and nose.facing > 0.0:
		lamp_spot = Vector3(absf(spot[0].x), spot[0].y, spot[0].z)
	var right := out.cross(Vector3.UP).normalized()
	var up := right.cross(out)
	var middle := spot[0] + out * 0.045
	for i in segments:
		var d0 := Vector2(cos(TAU * i / segments), sin(TAU * i / segments))
		var d1 := Vector2(cos(TAU * (i + 1) / segments), sin(TAU * (i + 1) / segments))
		_under.triangle(slot, middle, spot[0] + out * 0.034 + (right * d0.x + up * d0.y) * radius * 1.1, spot[0] + out * 0.034 + (right * d1.x + up * d1.y) * radius * 1.1,
			out, out, out, _lamp_colour(lit), Vector2(0.5, 0.5), Vector2(0.5, 0.5) + d0 * 0.5, Vector2(0.5, 0.5) + d1 * 0.5, 1.0)


## Red tail discs on a flat end of the last car.
func _tail_discs(y: float) -> void:
	if not _trails or _cabs[1]:
		return
	for side: float in [-1.0, 1.0]:
		var middle := Vector3(side * _w * 0.72, y, _half + 0.012)
		for i in 12 if _near else 6:
			var n := 12.0 if _near else 6.0
			var d0 := Vector2(cos(TAU * i / n), sin(TAU * i / n))
			var d1 := Vector2(cos(TAU * (i + 1) / n), sin(TAU * (i + 1) / n))
			_under.triangle(VehicleShape.TAIL, middle, middle + Vector3(d0.x, d0.y, 0) * 0.09, middle + Vector3(d1.x, d1.y, 0) * 0.09, Vector3.BACK, Vector3.BACK, Vector3.BACK,
				_lamp_colour(true), Vector2(0.5, 0.5), Vector2(0.5, 0.5) + d0 * 0.5, Vector2(0.5, 0.5) + d1 * 0.5, 1.0)


## The destination displays: a dark plate in the band over the windscreen, and one over the first window of each side. [VehicleDisplay] writes on them.
func _display(band: int, half_width: float) -> void:
	if not _near:
		return
	var low := _shell.ys[band]
	var high := _shell.ys[band + 1]
	for nose: VehicleShell.Nose in _noses():
		var y0 := lerpf(low, high, 0.14)
		var y1 := lerpf(low, high, 0.9)
		_shell.nose_plate(_under, nose, -half_width - 0.05, half_width + 0.05, y0 - 0.03, y1 + 0.02, 0.006, VehicleShape.RUBBER, Color(0.02, 0.02, 0.025), 8 if _fine else 4)
		if _sign != null:
			display_aspect = half_width * 2.0 / (y1 - y0)
			_shell.nose_plate(_sign, nose, half_width * nose.facing, -half_width * nose.facing, y0, y1, 0.014, VehicleShape.PAINT, Color.WHITE, 8)
	if _sign == null:
		return
	var tall := minf((high - low) * 0.62, 0.24)
	var long := tall * display_aspect
	var y := (low + high) * 0.5
	for side: float in [-1.0, 1.0]:
		var x := _shell.half_width_at(y + tall * 0.5) + 0.016
		var foot := _shell.half_width_at(y - tall * 0.5) + 0.016
		var f0 := _shell.front - 0.35 - long
		var ends: Array = [f0, f0 + long] if side > 0.0 else [f0 + long, f0]
		var out := Vector3(side, 0, 0)
		_sign.plate(VehicleShape.PAINT, [Vector3(side * foot, y - tall * 0.5, -ends[0]), Vector3(side * foot, y - tall * 0.5, -ends[1]), Vector3(side * x, y + tall * 0.5, -ends[1]), Vector3(side * x, y + tall * 0.5, -ends[0])] as Array[Vector3],
			[out, out, out, out] as Array[Vector3], Color.WHITE)


func _wipers(band: int) -> void:
	if not _near:
		return
	for nose: VehicleShell.Nose in _noses():
		for side: float in [-1.0, 1.0]:
			var foot := _shell.on_nose(nose, side * 0.12, _shell.ys[band] - 0.03, 0.03)[0]
			var tip := _shell.on_nose(nose, side * minf(0.62, _w * 0.5), lerpf(_shell.ys[band], _shell.ys[band + 1], 0.55), 0.03)[0]
			_under.rod(VehicleShape.MATTE, foot, tip, 0.013, 0.01, 4, DARK)


## Mirrors on arms beside the front window; `ahead` moves them in front of the corner.
func _mirrors(y: float, ahead: float) -> void:
	if not _near or _front_nose == null:
		return
	for side: float in [-1.0, 1.0]:
		var root := Vector3(side * (_w - 0.06), y + 0.18, -_shell.front - 0.1)
		var tip := Vector3(side * (_w + 0.2), y + 0.14, -_shell.front - 0.25 - ahead)
		_under.rod(VehicleShape.MATTE, root, tip, 0.016, 0.016, 5, DARK)
		_under.box(VehicleShape.MATTE, tip + Vector3(0, -0.17, 0), Vector3(0.17, 0.34, 0.07), DARK)
		_under.quad(VehicleShape.TREAD, tip + Vector3(-0.07, -0.32, 0.037), tip + Vector3(0.07, -0.32, 0.037), tip + Vector3(0.07, -0.02, 0.037), tip + Vector3(-0.07, -0.02, 0.037), Vector3.BACK, Color(0.45, 0.52, 0.58))


## The end looking to `facing` may carry its couplers up to this far out: to the middle of the gap when another car follows.
func _coupler_room(facing: float) -> float:
	var outer := _leads if facing > 0.0 else _trails
	return 0.6 if outer else float(_spec.get("gap_m", 0.0)) * 0.5


## Side buffers and a hook at each end that has room for them; `gangway` adds the folding frame of a coach's end door.
func _buffers(gangway: bool) -> void:
	for facing: float in [-1.0, 1.0]:
		var room := _coupler_room(facing)
		if room < 0.2 or not _near:
			continue
		var z := -facing * _half
		var out := Vector3(0, 0, -facing)
		for side: float in [-1.0, 1.0]:
			var foot := Vector3(side * 0.875, 1.05, z)
			_under.box(VehicleShape.MATTE, foot - out * 0.1, Vector3(0.34, 0.34, 0.24), DARK)
			_under.rod(VehicleShape.STEEL, foot, foot + out * (room - 0.05), 0.09, 0.075, 8, FRAME)
			_under.rod(VehicleShape.STEEL, foot + out * (room - 0.05), foot + out * room, 0.23, 0.22, 18 if _fine else 12, FRAME.lightened(0.12), true, false)
			_under.rod(VehicleShape.STEEL, foot + out * (room - 0.002), foot + out * room, 0.22, 0.21, 18 if _fine else 12, Color(0.40, 0.40, 0.41), false, true)
			if _fine:
				_under.rod(VehicleShape.STEEL, foot, foot + out * 0.06, 0.14, 0.13, 12, FRAME.lightened(0.1), false, true)
		_screw_coupling(z, out, room)
		_under.box(VehicleShape.MATTE, Vector3(0, 0.95, z + facing * 0.1), Vector3(minf(2.3, _w * 1.7), 0.42, 0.18), DARK)
		for side: float in [-0.35, 0.4]:
			_under.rod(VehicleShape.MATTE, Vector3(side, 0.95, z), Vector3(side * 1.2, 0.55, z) + out * minf(room, 0.3), 0.025, 0.025, 5, Color(0.08, 0.08, 0.08))
		if gangway:
			_bellow(_under, facing, _half, _half + minf(room, 0.35), 0.72, _floor + 0.05, _floor + 2.15, 0.04)


## The draw hook and the screw coupling hanging from it.
func _screw_coupling(z: float, out: Vector3, room: float) -> void:
	var steel := Color(0.33, 0.33, 0.34)
	var hook := Vector3(0, 1.04, z) + out * minf(0.26, room * 0.6)
	_under.rod(VehicleShape.STEEL, Vector3(0, 1.04, z), hook, 0.05, 0.045, 7, steel)
	_under.rod(VehicleShape.STEEL, hook, hook + Vector3(0, 0.10, 0) + out * 0.05, 0.045, 0.02, 7, steel)
	if not _fine:
		return
	for side: float in [-0.07, 0.07]:
		_under.rod(VehicleShape.STEEL, hook + Vector3(side, 0, 0), hook + Vector3(side, -0.24, 0) + out * 0.02, 0.017, 0.017, 6, steel)
		_under.rod(VehicleShape.STEEL, hook + Vector3(side, -0.46, 0) + out * 0.02, hook + Vector3(side, -0.68, 0), 0.017, 0.017, 6, steel)
	_under.rod(VehicleShape.STEEL, hook + Vector3(0, -0.24, 0) + out * 0.02, hook + Vector3(0, -0.46, 0) + out * 0.02, 0.028, 0.028, 8, steel.lightened(0.15))
	_under.rod(VehicleShape.STEEL, hook + Vector3(-0.09, -0.68, 0), hook + Vector3(0.09, -0.68, 0), 0.02, 0.02, 6, steel)


## A central automatic coupler at each free end.
func _automatic_couplers(y: float) -> void:
	if not _near:
		return
	for nose: VehicleShell.Nose in _noses():
		if not _is_lit(nose.facing):
			continue
		var z := -nose.facing * _half
		_under.box(VehicleShape.MATTE, Vector3(0, y - 0.25, z + nose.facing * 0.12), Vector3(0.62, 0.36, 0.3), DARK)
		_under.rod(VehicleShape.STEEL, Vector3(0, y - 0.25, z), Vector3(0, y - 0.25, z - nose.facing * 0.22), 0.09, 0.09, 8, FRAME)
		_under.box(VehicleShape.STEEL, Vector3(0, y - 0.25, z - nose.facing * 0.3), Vector3(0.34, 0.26, 0.16), FRAME.lightened(0.15), Vector2(0.03, 0.02))


## The rail guard under a locomotive's or a power car's front.
func _plough(low: float) -> void:
	for facing: float in [-1.0, 1.0]:
		var z := -facing * (_half - 0.45)
		var out := -facing
		var wide := _w * 0.80
		var narrow := _w * 0.62
		var crest := 0.62
		_under.quad(VehicleShape.MATTE, Vector3(-wide, crest - 0.02, z + out * 0.05), Vector3(wide, crest - 0.02, z + out * 0.05), Vector3(wide, _floor, z + out * 0.05), Vector3(-wide, _floor, z + out * 0.05), Vector3(0, 0, out), DARK)
		for side: float in [-1.0, 1.0]:
			_under.quad(VehicleShape.STEEL, Vector3(side * wide, crest, z + out * 0.16), Vector3(0, crest, z + out * 0.34), Vector3(0, low, z + out * 0.46), Vector3(side * narrow, low, z + out * 0.2),
				Vector3(side * 0.3, 0, out), Color(0.27, 0.27, 0.28))
			_under.quad(VehicleShape.STEEL, Vector3(side * wide, crest, z + out * 0.16), Vector3(0, crest, z + out * 0.34), Vector3(0, crest, z + out * 0.05), Vector3(side * wide, crest, z + out * 0.05),
				Vector3.UP, Color(0.27, 0.27, 0.28))


func _steps(places: Array, width: float) -> void:
	if not _near:
		return
	for f: float in places:
		for side: float in [-1.0, 1.0]:
			for i in 2:
				var y := _floor - 0.28 * (i + 1)
				if y > 0.3:
					_under.box(VehicleShape.STEEL, Vector3(side * (_w - 0.12), y, -f), Vector3(0.24, 0.03, width), Color(0.4, 0.41, 0.42))
			for end: float in [-0.5, 0.5]:
				_under.rod(VehicleShape.MATTE, Vector3(side * (_w - 0.05), _floor, -f + end * width), Vector3(side * (_w - 0.05), maxf(_floor - 0.56, 0.3), -f + end * width), 0.018, 0.018, 4, DARK)


## A single-arm pantograph standing at `f`, its knee to the side of `knee` (+1 forward). Raised, its head is at [constant PANTOGRAPH_REACH_M].
func _pantograph(f: float, raised: bool, knee: float) -> void:
	var foot := _roof + 0.1
	var base := foot + 0.16
	var head := maxf(PANTOGRAPH_REACH_M, base + 0.35) if raised else base + 0.22
	var red := Color(0.55, 0.16, 0.12)
	var sides := 6 if _near else 3
	if _near:
		for x: float in [-0.45, 0.45]:
			for z: float in [-0.5, 0.5]:
				_insulator(_under, Vector3(x, foot - 0.14, -f + z), base)
			_under.rod(VehicleShape.PAINT, Vector3(x, base, -f - 0.7), Vector3(x, base, -f + 0.7), 0.03, 0.03, sides, red)
		for z: float in [-0.7, 0.0, 0.7]:
			_under.rod(VehicleShape.PAINT, Vector3(-0.45, base, -f + z), Vector3(0.45, base, -f + z), 0.03, 0.03, sides, red)
	var rise := head - base
	var root := Vector3(0, base, -f + knee * 0.6)
	var joint := Vector3(0, base + rise * 0.46, -f - knee * clampf(1.35 - rise * 0.16, 0.5, 1.2)) if raised else Vector3(0, base + 0.1, -f - knee * 0.85)
	var end := Vector3(0, head - 0.12, -f + knee * 0.25)
	_under.rod(VehicleShape.PAINT, root, joint, 0.05, 0.042, sides, red)
	for side: float in ([-1.0, 1.0] if _near else [0.0]):
		_under.rod(VehicleShape.PAINT, joint + Vector3(side * 0.05, 0, 0), end + Vector3(side * 0.38, 0, 0), 0.026, 0.02, sides, red)
	if _near:
		_under.rod(VehicleShape.STEEL, root + Vector3(0.12, 0.02, knee * 0.18), joint + Vector3(0.08, -0.08, 0), 0.014, 0.014, 4, BARE_STEEL)
		_under.rod(VehicleShape.STEEL, joint + Vector3(0, 0.05, 0), end + Vector3(0, -0.03, 0), 0.012, 0.012, 4, BARE_STEEL)
		_under.rod(VehicleShape.PAINT, end + Vector3(-0.42, 0, 0), end + Vector3(0.42, 0, 0), 0.02, 0.02, 5, red)
	for z: float in ([-0.17, 0.17] if _near else [0.0]):
		var strip := Vector3(0, head - 0.012, end.z + z)
		_under.box(VehicleShape.STEEL, strip, Vector3(1.1, 0.024, 0.045 if _near else 0.4), Color(0.25, 0.25, 0.26))
		for side: float in [-1.0, 1.0]:
			var a := strip + Vector3(side * 0.55, 0, 0)
			var b := a + Vector3(side * 0.2, -0.07, 0)
			_under.rod(VehicleShape.STEEL, a, b, 0.014, 0.014, sides, BARE_STEEL)
			if _near:
				_under.rod(VehicleShape.STEEL, b, b + Vector3(side * 0.06, -0.16, 0), 0.014, 0.012, sides, BARE_STEEL)


## A trolleybus's two poles from a base at `f`, sloping up and back to the wires.
func _poles(f: float) -> void:
	var foot := _top - 0.05
	var rise := maxf(PANTOGRAPH_REACH_M - foot, 0.4)
	var reach := sqrt(maxf(6.0 * 6.0 - rise * rise, 1.0))
	_under.box(VehicleShape.MATTE, Vector3(0, foot + 0.02, -f), Vector3(1.0, 0.16, 0.8), DARK, Vector2(0.06, 0.06))
	for side: float in [-1.0, 1.0]:
		var root := Vector3(side * 0.3, foot + 0.18, -f)
		var tip := Vector3(side * 0.3, foot + rise, -f + reach)
		_under.rod(VehicleShape.MATTE, root, tip, 0.045, 0.022, 6 if _near else 3, Color(0.16, 0.16, 0.17))
		if _near:
			_under.rod(VehicleShape.STEEL, root + Vector3(0, 0.05, 0.1), root.lerp(tip, 0.2) + Vector3(0, -0.1, 0), 0.02, 0.02, 4, BARE_STEEL)
			_under.box(VehicleShape.MATTE, tip + Vector3(0, 0.0, 0.05), Vector3(0.06, 0.06, 0.2), Color(0.5, 0.33, 0.22))
			_under.rod(VehicleShape.MATTE, tip + Vector3(0, -0.05, -0.5), Vector3(side * 0.3, _floor + 1.4, _half + 0.03), 0.008, 0.008, 3, DARK)


# --- what the wagons read --------------------------------------------------------------------------------------------------------


## Whether the level being drawn is the one seen up close.
func is_fine() -> bool:
	return _fine


func has_cab(facing: float) -> bool:
	return _cabs[0 if facing > 0.0 else 1]


## The seats' covers: a quiet shade of the car's own colour.
func seat_color() -> Color:
	return Color.from_hsv(_main.h, clampf(_main.s, 0.15, 0.55), 0.34)


## The livery's three colours: the main one, the light one and the dark one.
func paints() -> Array[Color]:
	return [_main, _light, _dark_main]


func half_length() -> float:
	return _half


func half_width() -> float:
	return _w


func floor_y() -> float:
	return _floor


func top_y() -> float:
	return _top


func pivot() -> float:
	return _pivot


func main_color() -> Color:
	return _main


func end_details() -> void:
	_buffers(false)
	_tail_discs(1.55)

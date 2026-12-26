class_name VehicleRunningGear
extends RefCounted
## Wheels and bogies (T-276): the wheelset that turns, the bogie round it and a plain pair of wheels for the middle level. A mesh is made
## once per kind and size and shared. A bogie's own origin is the rail head at its pivot; a wheelset's is the middle of its axle.

const DARK := Color(0.15, 0.15, 0.16)
const CAST := Color(0.24, 0.24, 0.25)
const TREAD := Color(0.62, 0.63, 0.64)
const WEB := Color(0.3, 0.29, 0.28)
const TYRE := Color(0.06, 0.06, 0.065)

static var _meshes: Dictionary = {}


static func forget_all() -> void:
	_meshes.clear()


static func _kept(key: Array, make: Callable) -> ArrayMesh:
	var name := "|".join(key.map(func(item: Variant) -> String: return str(item)))
	if not _meshes.has(name):
		var shape := VehicleShape.new()
		make.call(shape)
		_meshes[name] = shape.build()
	return _meshes[name]


## One axle with its two wheels, about its own middle: steel wheels with a flange inside, or tyres on a road vehicle.
static func wheelset(spec: Dictionary, look: StringName) -> ArrayMesh:
	var radius := float(spec["wheel_diameter_m"]) * 0.5
	var gauge := float(spec.get("gauge_mm", CarMeshBuilder.DEFAULT_GAUGE_MM)) / 1000.0
	var road := look in VehicleLook.ROAD
	var half_width := float(spec["width_m"]) * 0.5
	return _kept(["wheelset", radius, half_width if road else gauge, road, look == VehicleLook.SERVICE_CAR, look in VehicleLook.WAGONS], func(shape: VehicleShape) -> void:
		if road:
			_tyres(shape, radius, half_width, -0.02 if look == VehicleLook.SERVICE_CAR else 0.035)
		else:
			_steel_wheels(shape, radius, gauge * 0.5, look))


static func _steel_wheels(shape: VehicleShape, r: float, half_gauge: float, look: StringName) -> void:
	var axle := maxf(r * 0.17, 0.05)
	shape.rod(VehicleShape.STEEL, Vector3(-half_gauge - 0.2, 0, 0), Vector3(half_gauge + 0.2, 0, 0), axle, axle, 8, CAST)
	for side: float in [-1.0, 1.0]:
		# From the inner face outwards: the flange, the tread, the rim, the hollow web and the hub.
		var tread := PackedVector2Array([Vector2(0.0, r * 0.82), Vector2(0.0, r + 0.022), Vector2(0.03, r + 0.022), Vector2(0.042, r + 0.002), Vector2(0.135, r - 0.004), Vector2(0.135, r * 0.84)])
		var web := PackedVector2Array([Vector2(0.135, r * 0.84), Vector2(0.085, r * 0.78), Vector2(0.075, r * 0.42), Vector2(0.155, r * 0.36), Vector2(0.155, 0.0)])
		_wheel(shape, side, half_gauge, tread, 32, TREAD, -1)
		_wheel(shape, side, half_gauge, web, 28, WEB, 1)
		_wheel(shape, side, half_gauge, PackedVector2Array([Vector2(0.0, 0.0), Vector2(0.0, r * 0.82)]), 28, WEB, -1)
	if not look in VehicleLook.WAGONS and r > 0.25:
		for x: float in [-0.3, 0.3]:
			shape.rod(VehicleShape.STEEL, Vector3(x * half_gauge / 0.72 - 0.05, 0, 0), Vector3(x * half_gauge / 0.72 + 0.05, 0, 0), r * 0.68, r * 0.68, 24, Color(0.5, 0.48, 0.46), true, true)


static func _wheel(shape: VehicleShape, side: float, from: float, profile: PackedVector2Array, segments: int, color: Color, shade: int) -> void:
	var line := PackedVector2Array()
	if side > 0.0:
		for p in profile:
			line.append(Vector2(from + p.x, p.y))
	else:
		for i in range(profile.size() - 1, -1, -1):
			line.append(Vector2(-from - profile[i].x, profile[i].y))
	shape.lathe_x(VehicleShape.STEEL, Vector3.ZERO, line, segments, color, shade if side > 0.0 or shade < 0 else 0)


static func _tyres(shape: VehicleShape, r: float, half_width: float, inset: float) -> void:
	var wide := clampf(r * 0.62, 0.17, 0.3)
	for side: float in [-1.0, 1.0]:
		var outer := half_width - inset
		var tyre := PackedVector2Array([Vector2(outer - wide, r * 0.6), Vector2(outer - wide, r * 0.93), Vector2(outer - wide + 0.035, r), Vector2(outer - 0.035, r), Vector2(outer, r * 0.92), Vector2(outer, r * 0.62)])
		# A wheel that stands out of the body's side has a shallow rim, so that the side does not show through it.
		var deep := 1.0 if inset > 0.0 else 0.12
		var rim := PackedVector2Array([Vector2(outer, r * 0.62), Vector2(outer - 0.03 * deep, r * 0.58), Vector2(outer - 0.11 * deep, r * 0.5), Vector2(outer - 0.07 * deep, r * 0.24), Vector2(outer - 0.02 * deep, r * 0.2), Vector2(outer - 0.02 * deep, 0.0)])
		_wheel(shape, side, 0.0, tyre, 32, TYRE, -1)
		_wheel(shape, side, 0.0, rim, 28, Color(0.62, 0.63, 0.65), 1)
		for i in 8:
			var a := TAU * i / 8.0
			shape.box(VehicleShape.STEEL, Vector3(side * (outer - 0.055 * deep), cos(a) * r * 0.36, sin(a) * r * 0.36), Vector3(0.05 * deep, 0.05, 0.05), Color(0.3, 0.3, 0.31))
	shape.rod(VehicleShape.MATTE, Vector3(-half_width + 0.3, 0, 0), Vector3(half_width - 0.3, 0, 0), 0.07, 0.07, 6, DARK)


## Everything of a bogie that does not turn: its side frames, axle boxes, springs, dampers and cross beam. Null on a road vehicle.
static func bogie(spec: Dictionary, look: StringName) -> ArrayMesh:
	if look in VehicleLook.ROAD:
		return null
	var r := float(spec["wheel_diameter_m"]) * 0.5
	var base := float(spec["bogie_wheelbase_m"])
	var gauge := float(spec.get("gauge_mm", CarMeshBuilder.DEFAULT_GAUGE_MM)) / 1000.0
	var floor_y := float(spec["floor_height_m"])
	var single := VehicleLook.has_single_axles(spec, look)
	return _kept(["bogie", r, base, gauge, floor_y, look in VehicleLook.WAGONS, look in VehicleLook.TRAMS, single], func(shape: VehicleShape) -> void:
		_draw_bogie(shape, r, 0.0 if single else base, gauge * 0.5, floor_y, look))


static func _draw_bogie(shape: VehicleShape, r: float, base: float, half_gauge: float, floor_y: float, look: StringName) -> void:
	var x := half_gauge + 0.29
	var wagon := look in VehicleLook.WAGONS
	var tram := look in VehicleLook.TRAMS
	var beam := r * 0.42
	var top := maxf(minf(floor_y - 0.02, r * 2.0 + 0.25), r + 0.15)
	for side: float in [-1.0, 1.0]:
		var sx := side * x
		if base > 0.0:
			# The side frame drops between the axles and climbs over the axle boxes.
			var heights := [[-base * 0.5 - r * 0.85, r * 1.25], [-base * 0.5 + r * 0.3, r * 1.45], [-base * 0.24, r * 0.98], [base * 0.24, r * 0.98], [base * 0.5 - r * 0.3, r * 1.45], [base * 0.5 + r * 0.85, r * 1.25]]
			for i in heights.size() - 1:
				_bar(shape, sx, float(heights[i][0]), float(heights[i][1]), float(heights[i + 1][0]), float(heights[i + 1][1]), beam, 0.15)
		for axle: float in ([-base * 0.5, base * 0.5] if base > 0.0 else [0.0]):
			shape.box(VehicleShape.MATTE, Vector3(sx, r, axle), Vector3(0.19, r * 0.62, r * 0.7), DARK, Vector2(0.0, 0.05))
			shape.rod(VehicleShape.STEEL, Vector3(sx + side * 0.09, r, axle), Vector3(sx + side * 0.14, r, axle), r * 0.24, r * 0.2, 10, CAST.lightened(0.15), false, true)
			if not tram:
				for dz: float in ([-0.55, 0.55] if wagon else [-0.62, 0.62]):
					_spring(shape, Vector3(sx, r * 1.02, axle + dz * r), r * 0.5, r * 0.17)
			else:
				_spring(shape, Vector3(sx, r * 1.15, axle), r * 0.35, r * 0.2)
		if base > 0.0:
			if wagon:
				shape.box(VehicleShape.MATTE, Vector3(sx, r * 1.05, 0), Vector3(0.2, r * 0.9, base * 0.34), CAST, Vector2(0.0, 0.08))
				for dz: float in [-0.09, 0.09]:
					_spring(shape, Vector3(sx + side * 0.06, r * 0.62, dz * base), r * 0.7, r * 0.17)
			else:
				# A tram's skirt hangs over its springs, so they stand farther in.
				var spring_x := sx - side * (0.14 if tram else 0.0)
				shape.rod(VehicleShape.MATTE, Vector3(spring_x, r * 1.1, 0), Vector3(spring_x, top, 0), 0.2 if tram else 0.24, 0.21 if tram else 0.27, 12, Color(0.09, 0.09, 0.095), false, true)
				shape.rod(VehicleShape.STEEL, Vector3(sx + side * 0.1, r * 1.0, -base * 0.2), Vector3(sx + side * 0.1, top - 0.02, -base * 0.34), 0.035, 0.05, 7, Color(0.72, 0.58, 0.12))
				shape.rod(VehicleShape.STEEL, Vector3(sx + side * 0.08, r * 1.25, 0.1 * base), Vector3(sx + side * 0.08, r * 1.25, base * 0.42), 0.04, 0.04, 7, CAST.lightened(0.2))
			for z: float in ([-1.0, 1.0] if not tram else []):
				# A brake block's hanger in front of each wheel, and the guard iron at the bogie's end.
				shape.box(VehicleShape.MATTE, Vector3(side * (half_gauge + 0.07), r * 0.95, z * (base * 0.5 + r + 0.07)), Vector3(0.11, r * 0.7, 0.08), DARK)
	if base > 0.0:
		shape.box(VehicleShape.MATTE, Vector3(0, r * 1.05, 0), Vector3(x * 2.0, r * 0.45, base * 0.2), DARK)
		for z: float in ([-1.0, 1.0] if not tram else []):
			shape.rod(VehicleShape.MATTE, Vector3(-x, r * 1.25, z * (base * 0.5 + r * 0.82)), Vector3(x, r * 1.25, z * (base * 0.5 + r * 0.82)), 0.05, 0.05, 6, DARK)
		if look == VehicleLook.LOCO_ELECTRIC or look == VehicleLook.LOCO_DIESEL or look == VehicleLook.TRAM_CLASSIC_END:
			for z: float in [-1.0, 1.0]:
				shape.rod(VehicleShape.MATTE, Vector3(-half_gauge * 0.7, r * 1.05, z * base * 0.24), Vector3(half_gauge * 0.7, r * 1.05, z * base * 0.24), r * 0.5, r * 0.5, 10, CAST, true, true)


## A piece of a side frame between two points (along the car, up), `deep` high and `wide` across.
static func _bar(shape: VehicleShape, x: float, z0: float, y0: float, z1: float, y1: float, deep: float, wide: float) -> void:
	var h := deep * 0.5
	var w := wide * 0.5
	for side: float in [-1.0, 1.0]:
		shape.quad(VehicleShape.MATTE, Vector3(x + side * w, y0 - h, z0), Vector3(x + side * w, y1 - h, z1), Vector3(x + side * w, y1 + h, z1), Vector3(x + side * w, y0 + h, z0), Vector3(side, 0, 0), CAST)
		shape.quad(VehicleShape.MATTE, Vector3(x - w, y0 + side * h, z0), Vector3(x + w, y0 + side * h, z0), Vector3(x + w, y1 + side * h, z1), Vector3(x - w, y1 + side * h, z1), Vector3(0, side, 0), CAST)


## A coil spring, drawn as a stack of rings.
static func _spring(shape: VehicleShape, foot: Vector3, height: float, radius: float) -> void:
	for i in 3:
		var y := foot.y + height * (i + 0.15) / 3.0
		shape.rod(VehicleShape.STEEL, Vector3(foot.x, y, foot.z), Vector3(foot.x, y + height * 0.2, foot.z), radius, radius, 7, Color(0.34, 0.35, 0.36), false, i == 2)


## The wheels and the side frames of a whole bogie at the middle level in one mesh: they do not turn there.
static func plain_wheels(spec: Dictionary, look: StringName) -> ArrayMesh:
	var r := float(spec["wheel_diameter_m"]) * 0.5
	return _kept(["plain", r, spec["bogie_wheelbase_m"], spec.get("gauge_mm", 0), spec["width_m"], VehicleLook.has_single_axles(spec, look), look in VehicleLook.ROAD, look in VehicleLook.TRAMS],
		func(shape: VehicleShape) -> void: draw_plain_wheels(shape, spec, look, 0.0, 14))


## Draws those of the bogie `z` metres behind the car's middle into `shape`: round plates for wheels, a beam on each side.
static func draw_plain_wheels(shape: VehicleShape, spec: Dictionary, look: StringName, z: float, segments := 8) -> void:
	var r := float(spec["wheel_diameter_m"]) * 0.5
	var road := look in VehicleLook.ROAD
	var base := 0.0 if VehicleLook.has_single_axles(spec, look) else float(spec["bogie_wheelbase_m"])
	var x := float(spec["width_m"]) * 0.5 - 0.035 if road else float(spec.get("gauge_mm", CarMeshBuilder.DEFAULT_GAUGE_MM)) / 2000.0 + 0.135
	var wide := 0.25 if road else 0.135
	for axle: float in ([-base * 0.5, base * 0.5] if base > 0.0 else [0.0]):
		for side: float in [-1.0, 1.0]:
			var out := Vector3(side, 0, 0)
			var middle := Vector3(side * x, r, z + axle)
			shape.rod(VehicleShape.MATTE if road else VehicleShape.STEEL, middle - out * wide, middle, r, r, segments, TYRE if road else TREAD, true, false)
			shape.rod(VehicleShape.STEEL, middle - out * 0.01, middle, r, r * 0.98, segments, TYRE if road else WEB, false, true)
			if segments > 8:
				shape.rod(VehicleShape.STEEL, middle, middle + out * 0.03, r * (0.58 if road else 0.28), r * 0.2, segments, Color(0.6, 0.61, 0.63) if road else CAST, false, true)
	if road or segments <= 8:
		return
	for side: float in [-1.0, 1.0]:
		var sx := side * (x + 0.16)
		if base > 0.0:
			shape.box(VehicleShape.MATTE, Vector3(sx, r * 1.12, z), Vector3(0.15, r * 0.42, base + r * 1.6), CAST, Vector2(0.0, 0.08))
			shape.box(VehicleShape.MATTE, Vector3(sx, r * 1.5, z), Vector3(0.24, r * 0.6, base * 0.26), DARK)
		for axle: float in ([-base * 0.5, base * 0.5] if base > 0.0 else [0.0]):
			shape.box(VehicleShape.MATTE, Vector3(sx + side * 0.03, r, z + axle), Vector3(0.18, r * 0.62, r * 0.62), DARK, Vector2(0.0, 0.04))
	shape.box(VehicleShape.MATTE, Vector3(0, r * 1.1, z), Vector3(x * 2.0 + 0.3, r * 0.4, 0.4), DARK)

class_name VehicleWagons
extends RefCounted
## The freight wagons (T-276, T-310): covered, tank, container, open and flat, each with its load. [VehicleModel] calls these with its meshes; a wagon has no cab, no lamps but the
## tail discs of a last car, and its underframe lies in the lowest part of its box.

const _FRAME_HEIGHT := 0.22


static func draw(model: VehicleModel, body: VehicleShape, under: VehicleShape, near: bool) -> void:
	var w := model.half_width()
	var half := model.half_length()
	var low := model.floor_y()
	var deck := low + _FRAME_HEIGHT
	var main := model.main_color()
	_frame(body, w, half, low, near, model.look == VehicleLook.WAGON_CONTAINER)
	match model.look:
		VehicleLook.WAGON_TANK:
			_tank(body, w, half, deck, model.top_y(), main, near)
		VehicleLook.WAGON_CONTAINER:
			_containers(body, w, half, deck, model.top_y(), main, near)
		VehicleLook.WAGON_OPEN:
			_open(body, w, half, deck, model.top_y(), main, near, model.is_fine())
		VehicleLook.WAGON_FLAT:
			_flat(body, w, half, deck, model.top_y(), main, near, model.is_fine())
		_:
			_covered(body, w, half, deck, model.top_y(), main, near)
	if near:
		# The brake gear and the cable trough under the frame.
		under.rod(VehicleShape.MATTE, Vector3(-0.5, low - 0.25, 0.7), Vector3(0.5, low - 0.25, 0.7), 0.19, 0.19, 10, VehicleModel.FRAME, true, true)
		under.box(VehicleShape.MATTE, Vector3(0.45, low - 0.2, -0.8), Vector3(0.5, 0.4, 0.6), VehicleModel.FRAME)
		for side: float in [-1.0, 1.0]:
			under.box(VehicleShape.MATTE, Vector3(side * w * 0.9, low - 0.22, 1.9), Vector3(0.05, 0.44, 0.7), VehicleModel.FRAME.lightened(0.1))
			under.rod(VehicleShape.STEEL, Vector3(side * (w - 0.1), low - 0.4, half - 0.5), Vector3(side * (w - 0.1), low, half - 0.5), 0.02, 0.02, 4, VehicleModel.BARE_STEEL)
			under.box(VehicleShape.STEEL, Vector3(side * (w - 0.15), low - 0.42, half - 0.55), Vector3(0.25, 0.03, 0.35), VehicleModel.BARE_STEEL)
			under.box(VehicleShape.STEEL, Vector3(side * (w - 0.15), low - 0.42, -half + 0.55), Vector3(0.25, 0.03, 0.35), VehicleModel.BARE_STEEL)
		if model.is_fine():
			_brake_gear(under, model, w, half, low)
	if model.is_fine():
		_lettering(model, under, w, half, low, deck)
	model.end_details()


## The brake rods under the frame, the hand wheel that sets the brake from the side, the tie rings and the foot steps' handles at the corners.
static func _brake_gear(under: VehicleShape, model: VehicleModel, w: float, half: float, low: float) -> void:
	var steel := VehicleModel.FRAME.lightened(0.16)
	var reach := model.pivot() - 0.6
	under.rod(VehicleShape.STEEL, Vector3(0.18, low - 0.30, -reach), Vector3(0.18, low - 0.30, reach), 0.022, 0.022, 6, steel)
	under.rod(VehicleShape.STEEL, Vector3(-0.7, low - 0.12, -half + 0.4), Vector3(-0.7, low - 0.12, half - 0.4), 0.028, 0.028, 6, steel)
	for z: float in [-reach * 0.55, reach * 0.55]:
		under.rod(VehicleShape.STEEL, Vector3(-0.55, low - 0.28, z), Vector3(0.55, low - 0.28, z), 0.03, 0.03, 6, steel)
		under.box(VehicleShape.STEEL, Vector3(0.18, low - 0.2, z), Vector3(0.05, 0.34, 0.12), steel)
	for side: float in [-1.0, 1.0]:
		var hub := Vector3(side * (w - 0.03), low - 0.16, -model.pivot() * 0.52)
		_wheel_ring(under, hub, side, 0.21, Color(0.72, 0.12, 0.10))
		var rings := 6
		for i in rings:
			under.rod(VehicleShape.STEEL, Vector3(side * (w - 0.004), low + 0.06, (float(i) / (rings - 1) - 0.5) * half * 1.6), Vector3(side * (w - 0.004), low - 0.05, (float(i) / (rings - 1) - 0.5) * half * 1.6), 0.018, 0.018, 5, steel)
		for end: float in [-1.0, 1.0]:
			# The shunter's handle at each corner, a bent bar in yellow.
			var z := end * (half - 0.32)
			under.rod(VehicleShape.STEEL, Vector3(side * (w - 0.03), low + 0.18, z), Vector3(side * (w - 0.03), low + 0.95, z), 0.015, 0.015, 5, Color(0.85, 0.65, 0.08))


static func _wheel_ring(shape: VehicleShape, hub: Vector3, side: float, radius: float, color: Color) -> void:
	for i in 12:
		var a := TAU * i / 12.0
		var b := TAU * (i + 1) / 12.0
		shape.rod(VehicleShape.STEEL, hub + Vector3(0, cos(a), sin(a)) * radius, hub + Vector3(0, cos(b), sin(b)) * radius, 0.016, 0.016, 5, color)
		if i % 3 == 0:
			shape.rod(VehicleShape.STEEL, hub, hub + Vector3(0, cos(a), sin(a)) * radius, 0.012, 0.012, 4, color)
	shape.rod(VehicleShape.STEEL, hub - Vector3(side * 0.2, 0, 0), hub + Vector3(side * 0.01, 0, 0), 0.025, 0.025, 6, color)


## The wagon's made-up number, its own weight and the least a brake needs, as painted marks at the left of each side.
static func _lettering(model: VehicleModel, shape: VehicleShape, w: float, half: float, low: float, deck: float) -> void:
	var number := VehicleLettering.number_of(model.look, 0) + "-%d" % (absi(hash(String(model.look))) % 10)
	var white := Color(0.90, 0.90, 0.87)
	for side: float in [-1.0, 1.0]:
		var at := -side * half * 0.52
		match model.look:
			VehicleLook.WAGON_CONTAINER, VehicleLook.WAGON_TANK, VehicleLook.WAGON_FLAT:
				VehicleLettering.write(shape, number, side, Vector2(w + 0.004, w + 0.004), low + 0.05, at, 0.12, white)
				VehicleLettering.write(shape, "21 400 KG", side, Vector2(w + 0.004, w + 0.004), low + 0.05, at + side * 1.7, 0.08, white)
			_:
				var x := w + (0.004 if model.look == VehicleLook.WAGON_OPEN else 0.006)
				VehicleLettering.write(shape, number, side, Vector2(x, x), deck + 1.02, at, 0.17, white)
				VehicleLettering.write(shape, "24 500 KG", side, Vector2(x, x), deck + 0.82, at, 0.10, white)
				VehicleLettering.write(shape, "A 38.0 T  B 46.5 T  C 55.0 T", side, Vector2(x, x), deck + 0.64, at, 0.08, white)


static func _frame(body: VehicleShape, w: float, half: float, low: float, near: bool, skeleton: bool) -> void:
	var color := VehicleModel.FRAME.lightened(0.04)
	var y := low + _FRAME_HEIGHT * 0.5
	for side: float in [-1.0, 1.0]:
		body.box(VehicleShape.MATTE, Vector3(side * (w - 0.09), y, 0), Vector3(0.18, _FRAME_HEIGHT, half * 2.0), color)
	for end: float in [-1.0, 1.0]:
		body.box(VehicleShape.MATTE, Vector3(0, y, end * (half - 0.12)), Vector3(w * 2.0 - 0.36, _FRAME_HEIGHT, 0.24), color)
	var beams := 9 if near else 3
	for i in beams:
		body.box(VehicleShape.MATTE, Vector3(0, y, (float(i) / (beams - 1) - 0.5) * (half * 2.0 - 1.5)), Vector3(w * 2.0 - 0.36, _FRAME_HEIGHT * 0.7, 0.16), color)
	if not skeleton:
		body.box(VehicleShape.MATTE, Vector3(0, low + _FRAME_HEIGHT * 0.6, 0), Vector3(w * 2.0 - 0.3, _FRAME_HEIGHT * 0.3, half * 2.0 - 0.3), color)


static func _covered(body: VehicleShape, w: float, half: float, deck: float, top: float, main: Color, near: bool) -> void:
	var x := w - 0.05
	var wall := deck + (top - deck) * 0.78
	var steps := 5 if near else 3
	var line := PackedVector2Array([Vector2(x, deck), Vector2(x, wall)])
	for i in range(1, steps + 1):
		var t := PI * 0.5 * i / steps
		line.append(Vector2(x * pow(cos(t), 0.82) if i < steps else 0.0, wall + (top - wall) * pow(sin(t), 0.82)))
	var roof := main.lerp(Color(0.62, 0.63, 0.64), 0.75)
	var end := half - 0.08
	for side: float in [-1.0, 1.0]:
		for i in line.size() - 1:
			var a := line[i]
			var b := line[i + 1]
			var na := _across(line, i) if i > 0 else Vector2(1, 0)
			var nb := _across(line, i + 1) if i > 0 else Vector2(1, 0)
			body.quad_smooth(VehicleShape.PAINT if i == 0 else VehicleShape.MATTE, Vector3(side * a.x, a.y, end), Vector3(side * a.x, a.y, -end), Vector3(side * b.x, b.y, -end), Vector3(side * b.x, b.y, end),
				Vector3(side * na.x, na.y, 0), Vector3(side * na.x, na.y, 0), Vector3(side * nb.x, nb.y, 0), Vector3(side * nb.x, nb.y, 0), main if i == 0 else roof)
			for facing: float in [-1.0, 1.0]:
				body.quad(VehicleShape.PAINT, Vector3(side * a.x, a.y, facing * end), Vector3(0, a.y, facing * end), Vector3(0, b.y, facing * end), Vector3(side * b.x, b.y, facing * end), Vector3(0, 0, facing), main.darkened(0.12))
		# Two sliding walls a side: a rail over and under them, ribs, and a dark joint where they meet.
		body.box(VehicleShape.MATTE, Vector3(side * (x + 0.01), wall, 0), Vector3(0.08, 0.09, end * 2.0), VehicleModel.FRAME)
		body.box(VehicleShape.PAINT, Vector3(side * (x + 0.02), (deck + wall) * 0.5, 0), Vector3(0.05, wall - deck, 0.1), VehicleModel.DARK)
		if near:
			var ribs := maxi(4, int(half * 2.0 / 1.15))
			for i in ribs:
				var z := ((i + 0.5) / ribs - 0.5) * (end * 2.0)
				body.box(VehicleShape.PAINT, Vector3(side * (x + 0.018), (deck + wall) * 0.5, z), Vector3(0.05, wall - deck - 0.16, 0.09), main.darkened(0.1), Vector2(0.02, 0.0))
			for z: float in [-0.7, 0.7]:
				body.rod(VehicleShape.STEEL, Vector3(side * (w - 0.012), deck + 0.4, z), Vector3(side * (w - 0.012), deck + 1.7, z), 0.011, 0.011, 4, VehicleModel.BARE_STEEL)
	if near:
		for facing: float in [-1.0, 1.0]:
			for i in 3:
				body.box(VehicleShape.PAINT, Vector3((i - 1) * w * 0.6, (deck + wall) * 0.5, facing * (end + 0.03)), Vector3(0.1, wall - deck, 0.08), main.darkened(0.2))
			_ladder(body, Vector3(w * 0.62, deck, facing * (half - 0.03)), wall - deck, 0.18)


static func _across(line: PackedVector2Array, i: int) -> Vector2:
	if i >= line.size() - 1:
		return Vector2(0, 1)
	var t := line[i + 1] - line[maxi(i - 1, 0)]
	return Vector2(t.y, -t.x).normalized()


static func _ladder(shape: VehicleShape, foot: Vector3, height: float, half: float) -> void:
	for side: float in [-1.0, 1.0]:
		shape.rod(VehicleShape.STEEL, foot + Vector3(side * half, 0, 0), foot + Vector3(side * half, height, 0), 0.016, 0.016, 4, VehicleModel.BARE_STEEL)
	var rungs := int(height / 0.3)
	for i in rungs:
		var y := (i + 0.5) * height / rungs
		shape.rod(VehicleShape.STEEL, foot + Vector3(-half, y, 0), foot + Vector3(half, y, 0), 0.012, 0.012, 4, VehicleModel.BARE_STEEL)


static func _tank(body: VehicleShape, w: float, half: float, deck: float, top: float, main: Color, near: bool) -> void:
	var dome := 0.22
	var radius := minf(w - 0.06, (top - dome - deck + 0.1) * 0.5)
	var y := top - dome - radius
	var segments := 28 if near else 12
	var straight := half - 0.95
	var ends := [[0.0, 1.0], [0.16, 0.93], [0.3, 0.74], [0.38, 0.45], [0.42, 0.0]] if near else [[0.0, 1.0], [0.3, 0.7], [0.42, 0.0]]
	var rings: Array = []
	for i in range(ends.size() - 1, -1, -1):
		rings.append([-straight - float(ends[i][0]), float(ends[i][1]) * radius])
	for end: Array in ends:
		rings.append([straight + float(end[0]), float(end[1]) * radius])
	for i in rings.size() - 1:
		var a: Array = rings[i]
		var b: Array = rings[i + 1]
		var na := _ring_normal(rings, i)
		var nb := _ring_normal(rings, i + 1)
		for k in segments:
			var d0 := Vector3(cos(TAU * k / segments), sin(TAU * k / segments), 0)
			var d1 := Vector3(cos(TAU * (k + 1) / segments), sin(TAU * (k + 1) / segments), 0)
			var c := Vector3(0, y, 0)
			body.quad_smooth(VehicleShape.PAINT, c + d0 * float(a[1]) + Vector3(0, 0, a[0]), c + d1 * float(a[1]) + Vector3(0, 0, a[0]), c + d1 * float(b[1]) + Vector3(0, 0, b[0]), c + d0 * float(b[1]) + Vector3(0, 0, b[0]),
				d0 * na.x + Vector3(0, 0, na.y), d1 * na.x + Vector3(0, 0, na.y), d1 * nb.x + Vector3(0, 0, nb.y), d0 * nb.x + Vector3(0, 0, nb.y), main)
	for facing: float in [-1.0, 1.0]:
		body.box(VehicleShape.MATTE, Vector3(0, (deck + y - radius * 0.55) * 0.5, facing * straight * 0.8), Vector3(radius * 1.5, y - radius * 0.55 - deck, 0.5), VehicleModel.FRAME)
	body.rod(VehicleShape.PAINT, Vector3(0, y + radius - 0.06, 0), Vector3(0, top, 0), 0.32, 0.3, 14 if near else 6, main.darkened(0.12), false, true)
	if not near:
		return
	for z: float in [-0.62, -0.31, 0.31, 0.62]:
		_band(body, y, radius + 0.008, z * straight, main.darkened(0.25))
	# The walkway along the top, its rail, the ladder at the middle and the plates of its load.
	var walk := y + radius + 0.05
	for side: float in [-1.0, 1.0]:
		body.box(VehicleShape.STEEL, Vector3(side * 0.55, walk, 0), Vector3(0.36, 0.03, straight * 1.1), Color(0.48, 0.49, 0.5))
		body.box(VehicleShape.PAINT, Vector3(side * (radius * 0.985 + 0.012), y, straight * 0.45), Vector3(0.02, 0.35, 0.55), Color(0.95, 0.5, 0.08))
		body.box(VehicleShape.PAINT, Vector3(side * (radius * 0.985 + 0.014), y, straight * 0.45), Vector3(0.02, 0.015, 0.55), VehicleModel.DARK)
		VehicleLettering.write(body, "84.0 M3", side, Vector2(radius + 0.012, radius + 0.012), y - 0.1, straight * 0.46, 0.22, VehicleModel.DARK)
	_ladder_side(body, w - 0.02, deck, walk)
	_ladder_side(body, -(w - 0.02), deck, walk)
	for facing: float in [-1.0, 1.0]:
		for side: float in [-1.0, 1.0]:
			body.rod(VehicleShape.STEEL, Vector3(side * (w - 0.1), deck, facing * (half - 0.1)), Vector3(side * (w - 0.1), deck + 1.05, facing * (half - 0.1)), 0.02, 0.02, 5, VehicleModel.BARE_STEEL)
		body.rod(VehicleShape.STEEL, Vector3(-w + 0.1, deck + 1.05, facing * (half - 0.1)), Vector3(w - 0.1, deck + 1.05, facing * (half - 0.1)), 0.02, 0.02, 5, VehicleModel.BARE_STEEL)


static func _ring_normal(rings: Array, i: int) -> Vector2:
	var a: Array = rings[maxi(i - 1, 0)]
	var b: Array = rings[mini(i + 1, rings.size() - 1)]
	var along := Vector2(float(b[0]) - float(a[0]), float(b[1]) - float(a[1])).normalized()
	return Vector2(along.x, -along.y)


static func _band(body: VehicleShape, y: float, radius: float, z: float, color: Color) -> void:
	for k in 24:
		var d0 := Vector3(cos(TAU * k / 24.0), sin(TAU * k / 24.0), 0)
		var d1 := Vector3(cos(TAU * (k + 1) / 24.0), sin(TAU * (k + 1) / 24.0), 0)
		var c := Vector3(0, y, z)
		body.quad_smooth(VehicleShape.PAINT, c + d0 * radius + Vector3(0, 0, -0.05), c + d1 * radius + Vector3(0, 0, -0.05), c + d1 * radius + Vector3(0, 0, 0.05), c + d0 * radius + Vector3(0, 0, 0.05), d0, d1, d1, d0, color)


static func _ladder_side(body: VehicleShape, x: float, low: float, high: float) -> void:
	for z: float in [-0.2, 0.2]:
		body.rod(VehicleShape.STEEL, Vector3(x, low, z), Vector3(x, high - 0.6, z), 0.018, 0.018, 4, VehicleModel.BARE_STEEL)
		body.rod(VehicleShape.STEEL, Vector3(x, high - 0.6, z), Vector3(x * 0.42, high, z), 0.018, 0.018, 4, VehicleModel.BARE_STEEL)
	for i in 7:
		var y := lerpf(low + 0.15, high - 0.65, i / 6.0)
		body.rod(VehicleShape.STEEL, Vector3(x, y, -0.2), Vector3(x, y, 0.2), 0.013, 0.013, 4, VehicleModel.BARE_STEEL)


static func _containers(body: VehicleShape, w: float, half: float, deck: float, top: float, main: Color, near: bool) -> void:
	var width := minf(w * 2.0 - 0.1, 2.44)
	var long := half * 2.0 - 0.7
	var sizes: Array = [long * 0.665, long * 0.33] if half > 7.0 else [long]
	var tones := [main, Color.from_hsv(fposmod(main.h + 0.42, 1.0), clampf(main.s, 0.25, 0.6), 0.55), main.darkened(0.3)]
	var z := -half + 0.35
	for i in sizes.size():
		var length: float = sizes[i]
		_container(body, Vector3(0, deck + 0.02, z + length * 0.5), Vector3(width, top - deck - 0.02, length - 0.04), tones[i], near)
		z += length + long * 0.005


static func _container(body: VehicleShape, foot: Vector3, size: Vector3, color: Color, near: bool) -> void:
	var middle := foot + Vector3(0, size.y * 0.5, 0)
	var post := 0.14
	if not near:
		body.box(VehicleShape.PAINT, middle, size, color)
		return
	body.box(VehicleShape.PAINT, middle, size - Vector3(0.08, 0.02, 0.08), color)
	for x: float in [-0.5, 0.5]:
		for z: float in [-0.5, 0.5]:
			body.box(VehicleShape.PAINT, middle + Vector3(x * (size.x - post), 0, z * (size.z - post)), Vector3(post, size.y, post), color.darkened(0.15))
		for y: float in [0.06, size.y - 0.06]:
			body.box(VehicleShape.PAINT, foot + Vector3(x * (size.x - 0.08), y, 0), Vector3(0.08, 0.12, size.z), color.darkened(0.15))
		# The corrugated wall: ribs standing out of the plate.
		var ribs := int(size.z / 0.28)
		for i in ribs:
			var z := (i + 0.5) / ribs * (size.z - post * 2.0) - (size.z * 0.5 - post)
			var out := signf(x) * (size.x * 0.5 - 0.004)
			var inside := signf(x) * (size.x * 0.5 - 0.04)
			var y0 := foot.y + 0.12
			var y1 := foot.y + size.y - 0.12
			var a := foot.z + z
			body.quad(VehicleShape.PAINT, Vector3(out, y0, a - 0.05), Vector3(out, y0, a + 0.05), Vector3(out, y1, a + 0.05), Vector3(out, y1, a - 0.05), Vector3(x, 0, 0), color)
			body.quad(VehicleShape.PAINT, Vector3(inside, y0, a - 0.1), Vector3(out, y0, a - 0.05), Vector3(out, y1, a - 0.05), Vector3(inside, y1, a - 0.1), Vector3(x, 0, -1), color)
			body.quad(VehicleShape.PAINT, Vector3(out, y0, a + 0.05), Vector3(inside, y0, a + 0.1), Vector3(inside, y1, a + 0.1), Vector3(out, y1, a + 0.05), Vector3(x, 0, 1), color)
	for facing: float in [-1.0, 1.0]:
		# The doors at one end, with their locking bars, and plain ribs at the other.
		for i in 4:
			var x := (i - 1.5) * size.x * 0.2
			body.rod(VehicleShape.STEEL, Vector3(x, foot.y + 0.15, middle.z + facing * (size.z * 0.5 - 0.018)), Vector3(x, foot.y + size.y - 0.15, middle.z + facing * (size.z * 0.5 - 0.018)), 0.016, 0.016, 5, VehicleModel.BARE_STEEL if facing < 0.0 else color.darkened(0.1))


static func _open(body: VehicleShape, w: float, half: float, deck: float, top: float, main: Color, near: bool, fine: bool) -> void:
	# The walls end under the box's upper edge, which the coal reaches at the top of its heaps.
	var crest := top
	top -= 0.24
	var x := w - 0.08
	var end := half - 0.1
	var inside := main.darkened(0.5)
	for side: float in [-1.0, 1.0]:
		body.box(VehicleShape.PAINT, Vector3(side * (x - 0.03), (deck + top) * 0.5, 0), Vector3(0.06, top - deck, end * 2.0), main)
		body.box(VehicleShape.PAINT, Vector3(side * (w - 0.06), top - 0.06, 0), Vector3(0.12, 0.12, end * 2.0), main.darkened(0.12))
		var ribs := maxi(4, int(half * 2.0 / 1.35)) if near else 5
		for i in ribs:
			var z := (float(i) / (ribs - 1) - 0.5) * (end * 2.0 - 0.14)
			body.box(VehicleShape.PAINT, Vector3(side * (w - 0.05), (deck + top) * 0.5, z), Vector3(0.1, top - deck, 0.13), main.darkened(0.08))
		body.box(VehicleShape.PAINT, Vector3(0, (deck + top) * 0.5, side * (end - 0.03)), Vector3(x * 2.0, top - deck, 0.06), main.darkened(0.1))
		if near:
			_ladder(body, Vector3(w * 0.6, deck, side * (half - 0.03)), top - deck, 0.18)
			for i in 2:
				body.box(VehicleShape.PAINT, Vector3(0, lerpf(deck, top, 0.35 + 0.35 * i), side * (end + 0.03)), Vector3(x * 2.0, 0.12, 0.08), main.darkened(0.15))
	_coal(body, x - 0.05, end - 0.05, top - 0.16, crest, near, fine)


## A load of coal in a row of heaps, whose tops reach `crest`.
static func _coal(body: VehicleShape, x: float, end: float, low: float, crest: float, near: bool, fine: bool) -> void:
	var along := 56 if fine else (22 if near else 6)
	var across := 12 if fine else (6 if near else 2)
	var points: Array[PackedVector3Array] = []
	for i in along + 1:
		var row := PackedVector3Array()
		for k in across + 1:
			var u := float(i) / along
			var v := float(k) / across
			var heap := sin(PI * v) * sin(PI * minf(minf(u, 1.0 - u) * 8.0, 0.5)) * (0.72 + 0.28 * absf(sin(u * PI * 4.0)))
			var lump := (fposmod(sin(i * 12.9898 + k * 78.233) * 43758.5453, 1.0) - 0.5) if near else 0.0
			row.append(Vector3((v - 0.5) * x * 2.0, low + (crest - low - 0.07) * heap + 0.13 * lump * heap, (u - 0.5) * end * 2.0))
		points.append(row)
	points[int(along / 2.0) + int(along / 8.0)][int(across / 2.0)].y = crest
	for i in along:
		for k in across:
			var tone := Color(0.05, 0.05, 0.055).lightened(0.012 * ((i * 7 + k * 3) % 4))
			body.quad(VehicleShape.MATTE, points[i][k], points[i][k + 1], points[i + 1][k + 1], points[i + 1][k], Vector3.UP, tone)


## A flat wagon with stakes and two stacks of logs.
static func _flat(body: VehicleShape, w: float, half: float, deck: float, top: float, main: Color, near: bool, fine: bool) -> void:
	body.box(VehicleShape.MATTE, Vector3(0, deck + 0.03, 0), Vector3(w * 2.0 - 0.02, 0.06, half * 2.0 - 0.04), Color(0.30, 0.24, 0.18))
	var stacks := 2
	var room := (half * 2.0 - 0.8) / stacks
	var inside := w - 0.16
	var radius := 0.17
	var rows := int((top - deck - 0.12) / (radius * 1.74))
	for stack in stacks:
		var middle := (stack - (stacks - 1) * 0.5) * room
		var long := room - 0.5
		for side: float in [-1.0, 1.0]:
			for i in 4:
				var z := middle + (i / 3.0 - 0.5) * (long - 0.8)
				body.box(VehicleShape.PAINT, Vector3(side * (w - 0.055), (deck + top) * 0.5, z), Vector3(0.11, top - deck, 0.11), main.darkened(0.1))
		if not near:
			body.box(VehicleShape.MATTE, Vector3(0, (deck + top - 0.2) * 0.5, middle), Vector3(inside * 2.0, top - deck - 0.25, long), Color(0.33, 0.24, 0.16), Vector2(0.15, 0.0))
			continue
		for row in rows:
			var count := int(inside / radius) - (row % 2)
			for k in count:
				var pick := fposmod(sin((row * 31 + k * 17 + stack * 7) * 12.9898) * 43758.5453, 1.0)
				var r := radius * (0.86 + 0.14 * pick)
				var at := Vector2((k - (count - 1) * 0.5) * radius * 2.0, deck + 0.08 + radius + row * radius * 1.74)
				var shift := (pick - 0.5) * 0.24
				var bark := Color(0.27, 0.19, 0.13).lerp(Color(0.42, 0.32, 0.24), pick)
				var outer := row == rows - 1 or k == 0 or k == count - 1
				var sides := 10 if fine else 6
				var a := Vector3(at.x, at.y, middle - long * 0.5 + 0.13 + shift)
				var b := Vector3(at.x, at.y, middle + long * 0.5 - 0.13 + shift)
				if outer:
					body.rod(VehicleShape.MATTE, a, b, r, r * 0.92, sides, bark)
				for end: Array in [[a, Vector3.FORWARD, r], [b, Vector3.BACK, r * 0.92]]:
					body.disc(VehicleShape.MATTE, end[0], end[1], end[2], sides, Color(0.72, 0.57, 0.38).darkened(0.18 * pick))
					if fine:
						body.disc(VehicleShape.MATTE, (end[0] as Vector3) + (end[1] as Vector3) * 0.004, end[1], float(end[2]) * 0.45, 8, Color(0.60, 0.44, 0.27))
		if fine:
			for z: float in [-0.28, 0.28]:
				var strap := top - 0.05
				body.box(VehicleShape.RUBBER, Vector3(0, strap, middle + z * long), Vector3(inside * 2.0 + 0.2, 0.012, 0.06), Color(0.75, 0.42, 0.06))

class_name VehicleWagons
extends RefCounted
## The freight wagons (T-276): covered, tank, container and open. [VehicleModel] calls these with its meshes; a wagon has no cab, no lamps but the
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
			_open(body, w, half, deck, model.top_y(), main, near)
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
	model.end_details()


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
				body.box(VehicleShape.PAINT, Vector3(side * (w - 0.02), deck + 0.7, z * 3.2), Vector3(0.03, 0.4, 0.7), Color(0.88, 0.88, 0.86))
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
		body.box(VehicleShape.PAINT, Vector3(side * (radius * 0.985 + 0.012), y, -straight * 0.45), Vector3(0.02, 0.5, 0.9), Color(0.9, 0.9, 0.88))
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


static func _open(body: VehicleShape, w: float, half: float, deck: float, top: float, main: Color, near: bool) -> void:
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
			body.box(VehicleShape.PAINT, Vector3(side * (w - 0.075), deck + 0.75, half * 0.32), Vector3(0.03, 0.45, 0.8), Color(0.88, 0.88, 0.86))
			_ladder(body, Vector3(w * 0.6, deck, side * (half - 0.03)), top - deck, 0.18)
			for i in 2:
				body.box(VehicleShape.PAINT, Vector3(0, lerpf(deck, top, 0.35 + 0.35 * i), side * (end + 0.03)), Vector3(x * 2.0, 0.12, 0.08), main.darkened(0.15))
	# A load of broken stone in heaps, level with the upper edge at its highest.
	var along := 14 if near else 4
	var across := 6 if near else 2
	var heights: Array[PackedFloat64Array] = []
	for i in along + 1:
		var row := PackedFloat64Array()
		for k in across + 1:
			var u := float(i) / along
			var v := float(k) / across
			var edge := minf(sin(PI * v), 1.0)
			var bump := 0.5 + 0.5 * sin(u * 21.0) * cos(v * 5.0 + u * 9.0)
			row.append(top - 0.42 + edge * (0.26 * absf(sin(u * PI * 3.0)) + 0.1 * bump))
		heights.append(row)
	for i in along:
		for k in across:
			var p: Array[Vector3] = []
			for corner: Vector2i in [Vector2i(0, 0), Vector2i(1, 0), Vector2i(1, 1), Vector2i(0, 1)]:
				p.append(Vector3((float(k + corner.y) / across - 0.5) * (x * 2.0 - 0.1), heights[i + corner.x][k + corner.y], (float(i + corner.x) / along - 0.5) * (end * 2.0 - 0.1)))
			body.quad(VehicleShape.MATTE, p[0], p[1], p[2], p[3], Vector3.UP, Color(0.47, 0.44, 0.4).lerp(inside, 0.12 * ((i + k) % 3)))


static func draw_far(model: VehicleModel, body: VehicleShape) -> void:
	var w := model.half_width()
	var half := model.half_length()
	var low := model.floor_y()
	var deck := low + _FRAME_HEIGHT
	var top := model.top_y()
	var main := model.main_color()
	body.box(VehicleShape.MATTE, Vector3(0, low + _FRAME_HEIGHT * 0.5, 0), Vector3(w * 2.0, _FRAME_HEIGHT, half * 2.0), VehicleModel.FRAME)
	if model.look == VehicleLook.WAGON_TANK:
		var radius := minf(w - 0.06, (top - 0.22 - deck + 0.1) * 0.5)
		body.rod(VehicleShape.PAINT, Vector3(0, top - 0.22 - radius, half - 0.7), Vector3(0, top - 0.22 - radius, -half + 0.7), radius, radius, 10, main, true, true)
		body.box(VehicleShape.PAINT, Vector3(0, top - 0.15, 0), Vector3(0.6, 0.3, 0.6), main)
	else:
		body.box(VehicleShape.PAINT, Vector3(0, (deck + top) * 0.5, 0), Vector3(w * 1.94, top - deck, half * 1.98), main, Vector2(0.25, 0.0) if model.look == VehicleLook.WAGON_COVERED else Vector2.ZERO)

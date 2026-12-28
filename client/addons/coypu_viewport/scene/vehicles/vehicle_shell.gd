class_name VehicleShell
extends RefCounted
## A car body lofted from one cross-section (T-276): rows of the profile, from the lower edge to the middle of the roof, run along the
## car's straight part and round a shaped nose at each end that has a cab. Each side of the straight part is a list of columns (wall,
## window, door, louvre, wheel arch), and each nose is a grid whose cells a short text per band paints.
##
## Coordinates: `f` runs forward along the car (the body's local -Z), `y` up from the rail head, `x` to a side (`side` is +1 for the
## right). A band is the strip between two rows. The first [constant SKIRT] bands lie under the body's box and go to `under`, the mesh of the
## details, so that the body fits its box; the rest go to `body`.
##
## Three levels (T-310): `fine` is the one seen up close, with glass one looks through, the walls' lining, joints between the panels and smooth
## noses; `near` without it is the middle one, whose windows are opaque and show a stand-in for the inside; neither is the far one.

## The bands above the box's lower edge, in order; the bands of the roof follow [constant CANT].
enum { LOW, WAIST, STRIPE, RAIL, WINDOW, CANT, ROOF }

## How far the lining stands behind the glass, a little more than the lining's own inset.
const REVEAL_M := 0.055

## The fill of a wall cell: a slot of [VehicleShape] and a colour, per band.
var slots := PackedInt32Array()
var colors := PackedColorArray()
var under_color := Color(0.12, 0.12, 0.13)
var glass_low := Color(0.035, 0.045, 0.055)
var glass_high := Color(0.20, 0.255, 0.30)
var mask_color := Color(0.045, 0.048, 0.055)
var main_color := Color.WHITE
var light_color := Color.WHITE
var accent_color := Color.WHITE
var frame_color := Color(0.05, 0.05, 0.055)
var door_color := Color.WHITE
## The wall between the windows (the window band's own fill, unless a dark band runs through).
var pane_radius := 0.09
var pane_frame := 0.035

## The profile: height and half width of each row. `skirt_y` below 0 means the car has no skirt under its box.
var ys := PackedFloat64Array()
var xs := PackedFloat64Array()
var skirt_y := -1.0
var half_length := 0.0
## The straight part's ends, f from `rear` to `front`.
var rear := 0.0
var front := 0.0
var near := true
var fine := true
## Whether the windows have a tilting part at their top.
var vents := false
## Whether the edges of the windows are closed between the pane and the lining, for an eye inside the car (T-327).
var reveals := false
## The rows at which one panel ends and the next begins.
var joint_rows: Array[int] = [WAIST, ROOF]

var body: VehicleShape
var under: VehicleShape

## One nose: its grid of points and normals per row, its number of columns, the row texts, and the direction it looks to (+1 front).
class Nose:
	var facing := 1.0
	var start := 0.0
	var power := 4.0
	var columns := 8
	## The heights of its own rows, which are closer than the body's where the nose curves, and the body's band of each strip between two.
	var heights := PackedFloat64Array()
	var bands := PackedInt32Array()
	var rake := PackedFloat64Array()
	var points: Array[PackedVector3Array] = []
	var normals: Array[PackedVector3Array] = []
	## Per strip and column, 1 where the nose is glass ([method draw_nose]).
	var glass: Array[PackedByteArray] = []


## `levels`: the heights of the body's rows up to the cantrail (LOW's lower edge to CANT's upper edge, seven values), `widths` the half
## widths there, `top` the roof's height at the middle, `roof_power` the roof's roundness and `roof_steps` its bands.
func set_profile(levels: PackedFloat64Array, widths: PackedFloat64Array, top: float, roof_power: float, roof_steps: int) -> void:
	ys = levels.duplicate()
	xs = widths.duplicate()
	var base_y := levels[levels.size() - 1]
	var base_x := widths[widths.size() - 1]
	for i in range(1, roof_steps + 1):
		var t := PI * 0.5 * i / roof_steps
		xs.append(0.0 if i == roof_steps else base_x * pow(cos(t), 2.0 / roof_power))
		ys.append(top if i == roof_steps else base_y + (top - base_y) * pow(sin(t), 2.0 / roof_power))


func band_count() -> int:
	return ys.size() - 1


## The fill of the body's bands from LOW up; the last entry goes on for every band of the roof. What is painted in one of the car's own colours is
## drawn in its livery; the dark mask round the windows stays as it is.
func set_fills(fills: Array) -> void:
	slots.clear()
	colors.clear()
	for fill: Array in fills:
		slots.append(VehicleShape.LIVERY if fill[0] == VehicleShape.PAINT and fill[1] != mask_color else fill[0])
		colors.append(fill[1])


func _slot(band: int) -> int:
	return slots[mini(band, slots.size() - 1)]


func _color(band: int) -> Color:
	return colors[mini(band, colors.size() - 1)]


## The normal of a row on the straight part, in the plane across the car: (outwards, up).
func row_normal(row: int) -> Vector2:
	var last := ys.size() - 1
	if row == last:
		return Vector2(0, 1)
	var a := maxi(row - 1, 0)
	var b := mini(row + 1, last)
	# The wall and the roof meet in a visible edge at the cantrail when the roof is nearly flat there.
	var tangent := Vector2(xs[b] - xs[a], ys[b] - ys[a])
	return Vector2(tangent.y, -tangent.x).normalized()


## The half width of the straight body at height `y`.
func half_width_at(y: float) -> float:
	for i in ys.size() - 1:
		if y <= ys[i + 1]:
			return lerpf(xs[i], xs[i + 1], clampf((y - ys[i]) / (ys[i + 1] - ys[i]), 0.0, 1.0))
	return 0.0


static func at(side: float, x: float, y: float, f: float) -> Vector3:
	return Vector3(side * x, y, -f)


# --- the straight part --------------------------------------------------------------------------------------


## One side of the straight part. `columns` holds `[from, to, kind]` with kind one of wall, pane, tall (a window that also takes the
## band under it), door, door_high (a door glazed only in the window band), louver and arch, from the rear to the front without a gap.
func side_wall(side: float, columns: Array) -> void:
	if not near:
		_side_wall_simple(side, columns)
		return
	var posts := 0
	for column: Array in columns:
		var f0: float = column[0]
		var f1: float = column[1]
		var kind: String = column[2]
		var joint := NAN
		if kind == "wall" and f1 - f0 > 0.04:
			posts += 1
			if posts % 2 == 0:
				joint = (f0 + f1) * 0.5
		for band in band_count():
			match kind:
				"door", "door_high":
					if band <= WINDOW:
						if band == LOW:
							_door(side, f0, f1, kind == "door")
						continue
				"arch":
					if band <= WAIST:
						if band == LOW:
							_arch(side, f0, f1, column[3])
						continue
				"pane":
					if band == WINDOW:
						_pane(side, f0, f1, WINDOW, WINDOW + 1, _slot(WINDOW), _color(WINDOW), pane_radius, pane_frame)
						continue
				"tall":
					if band == RAIL:
						_pane(side, f0, f1, RAIL, WINDOW + 1, _slot(WINDOW), _color(WINDOW), pane_radius, pane_frame)
					if band == RAIL or band == WINDOW:
						continue
				"louver":
					if band == RAIL or band == WINDOW:
						_louver(side, f0, f1, band)
						continue
			_cell(side, f0, f1, band, _slot(band), _color(band), 0.0, joint)


func _side_wall_simple(side: float, columns: Array) -> void:
	for band in band_count():
		var from := NAN
		var slot := -1
		var color := Color.BLACK
		var last := 0.0
		for column: Array in columns:
			var kind: String = column[2]
			var s := _slot(band)
			var c := _color(band)
			if band == WINDOW and kind != "wall" and kind != "arch" and kind != "louver":
				s = VehicleShape.WINDOW
				c = glass_low
			elif kind.begins_with("door") and band < WINDOW:
				s = VehicleShape.PAINT
				c = door_color
			elif kind == "arch" and band <= WAIST:
				s = VehicleShape.MATTE
				c = under_color
			elif kind == "louver" and (band == RAIL or band == WINDOW):
				s = VehicleShape.MATTE
				c = Color(0.25, 0.26, 0.27)
			if s != slot or c != color:
				if slot >= 0:
					_cell(side, from, column[0], band, slot, color)
				from = column[0]
				slot = s
				color = c
			last = column[1]
		_cell(side, from, last, band, slot, color)


func _cell(side: float, f0: float, f1: float, band: int, slot: int, color: Color, out := 0.0, joint := NAN) -> void:
	var n0 := row_normal(band)
	var n1 := row_normal(band + 1)
	var v0 := Vector3(side * n0.x, n0.y, 0)
	var v1 := Vector3(side * n1.x, n1.y, 0)
	var a := at(side, xs[band], ys[band], f0) + v0 * out
	var b := at(side, xs[band], ys[band], f1) + v0 * out
	var c := at(side, xs[band + 1], ys[band + 1], f1) + v1 * out
	var d := at(side, xs[band + 1], ys[band + 1], f0) + v1 * out
	var u0 := 9.0 if is_nan(joint) else f0 - joint
	var u1 := 9.0 if is_nan(joint) else f1 - joint
	var high := ys[band + 1] - ys[band]
	var low_v := 0.0 if band in joint_rows else (high if band + 1 in joint_rows else 9.0)
	var high_v := 0.0 if band + 1 in joint_rows else (high if band in joint_rows else 9.0)
	body.wall(slot, a, b, c, d, v0, v0, v1, v1, color, Vector2(u0, low_v), Vector2(u1, low_v), Vector2(u1, high_v), Vector2(u0, high_v))


## A window in the cell between two rows: the wall round it, a rubber frame and a pane set back in it.
func _pane(side: float, f0: float, f1: float, row0: int, row1: int, slot: int, color: Color, radius: float, frame: float, margin := 0.0) -> void:
	var n0 := row_normal(row0)
	var n1 := row_normal(row1)
	var corners := PackedVector3Array([at(side, xs[row0], ys[row0], f0), at(side, xs[row0], ys[row0], f1),
		at(side, xs[row1], ys[row1], f1), at(side, xs[row1], ys[row1], f0)])
	pane(corners, Vector3(side * n0.x, n0.y, 0), Vector3(side * n1.x, n1.y, 0), slot, color, radius, frame, margin)


## A window in any four-cornered cell (lower rear, lower front, upper front, upper rear) with a normal at its lower and upper edge.
func pane(corners: PackedVector3Array, low: Vector3, high: Vector3, slot: int, color: Color, radius: float, frame: float, margin := 0.0) -> void:
	var width := corners[0].distance_to(corners[1])
	var height := corners[0].distance_to(corners[3])
	if width < 0.05 or height < 0.05:
		body.wall(slot, corners[0], corners[1], corners[2], corners[3], low, low, high, high, color)
		return
	var steps := (3 if fine else 2) if radius > 0.0 else 0
	var r := minf(radius, minf(width, height) * 0.4)
	var outline := _rounded(width, height, margin, r, steps)
	var inner := _rounded(width, height, margin + frame, maxf(r - frame, 0.0), steps)
	var outer := _rounded(width, height, 0.0, 0.0, steps)
	var inward := -(low + high).normalized() * 0.014
	var count := outline.size()
	var size := Vector2(width, height)
	var middle := _on(corners, Vector2(0.5, 0.5)) + inward
	var middle_n := (low + high).normalized()
	for i in count:
		var j := (i + 1) % count
		var o0 := _on(corners, outline[i] / size)
		var o1 := _on(corners, outline[j] / size)
		var no0 := low.lerp(high, outline[i].y / height)
		var no1 := low.lerp(high, outline[j].y / height)
		if margin > 0.0 or radius > 0.0:
			body.wall(slot, _on(corners, outer[i] / size), _on(corners, outer[j] / size), o1, o0,
				no0, no1, no1, no0, color)
		var i0 := _on(corners, inner[i] / size) + inward
		var i1 := _on(corners, inner[j] / size) + inward
		body.quad_smooth(VehicleShape.RUBBER, o0, o1, i1, i0, no0, no1, no1, no0, frame_color)
		if reveals:
			body.quad(VehicleShape.RUBBER, i0, i1, o1 - no1 * REVEAL_M, o0 - no0 * REVEAL_M, middle - (o0 + o1) * 0.5, frame_color.lightened(0.25))
		_glass(i0, i1, middle, no0, no1, middle_n, corners)
	if vents and fine and height > 0.6 and width > 0.8:
		# The frame of the tilting part along the upper third of the pane.
		var a := _on(corners, Vector2((margin + frame) / width, 0.71)) + inward * 0.6
		var b := _on(corners, Vector2(1.0 - (margin + frame) / width, 0.71)) + inward * 0.6
		var up := (corners[3] - corners[0]).normalized() * 0.03
		body.quad_smooth(VehicleShape.RUBBER, a, b, b + up, a + up, middle_n, middle_n, middle_n, middle_n, frame_color)


func _glass(a: Vector3, b: Vector3, c: Vector3, na: Vector3, nb: Vector3, nc: Vector3, corners: PackedVector3Array) -> void:
	if fine:
		body.glass(a, b, c, na, nb, nc, corners[0].y, corners[3].y, glass_low, glass_high)
	else:
		body.triangle(VehicleShape.WINDOW, a, b, c, na, nb, nc, glass_low)


static func _on(corners: PackedVector3Array, uv: Vector2) -> Vector3:
	return corners[0].lerp(corners[1], uv.x).lerp(corners[3].lerp(corners[2], uv.x), uv.y)


## The corner points of a rectangle set in by `margin` with rounded corners, `steps + 1` points a corner, from the lower left round.
static func _rounded(width: float, height: float, margin: float, radius: float, steps: int) -> PackedVector2Array:
	var out := PackedVector2Array()
	var centres := [Vector2(margin + radius, margin + radius), Vector2(width - margin - radius, margin + radius),
		Vector2(width - margin - radius, height - margin - radius), Vector2(margin + radius, height - margin - radius)]
	for corner in 4:
		for i in steps + 1:
			var angle := PI + PI * 0.5 * corner + (PI * 0.5 * i / steps if steps > 0 else 0.0)
			out.append((centres[corner] as Vector2) + Vector2(cos(angle), sin(angle)) * radius)
	return out


## A double door: two leaves, each with a kick plate and its window, dark gaps round and between them. It is as high as the window band.
func _door(side: float, f0: float, f1: float, glazed: bool) -> void:
	var gap := 0.03
	var leaves := 2 if f1 - f0 > 1.0 else 1
	var leaf := (f1 - f0 - gap * (leaves + 1)) / leaves
	var from := f0
	for i in leaves + 1:
		for band in WINDOW + 1:
			_cell(side, from, from + gap, band, VehicleShape.RUBBER, frame_color, -0.012)
		if i == leaves:
			break
		var a := from + gap
		var b := a + leaf
		_cell(side, a, b, LOW, VehicleShape.PAINT, door_color)
		if glazed:
			_pane(side, a, b, WAIST, WINDOW, VehicleShape.PAINT, door_color, 0.05, 0.02, 0.07)
		else:
			for band: int in [WAIST, STRIPE, RAIL]:
				_cell(side, a, b, band, VehicleShape.PAINT, door_color)
		_pane(side, a, b, WINDOW, WINDOW + 1, VehicleShape.PAINT, door_color, 0.05, 0.02, 0.07)
		from = b
	# A step edge under the door.
	var foot := at(side, xs[LOW] + 0.012, ys[LOW] - 0.02, (f0 + f1) * 0.5)
	under.box(VehicleShape.STEEL, foot, Vector3(0.06, 0.03, f1 - f0), Color(0.55, 0.56, 0.57))
	if fine:
		# A grab rail beside the opening on each side, and the button between the leaves.
		for f: float in [f0 - 0.06, f1 + 0.06]:
			var y := lerpf(ys[LOW], ys[CANT], 0.38)
			var low := at(side, half_width_at(y) + 0.022, y, f)
			under.rod(VehicleShape.STEEL, low, Vector3(low.x, lerpf(ys[LOW], ys[CANT], 0.72), low.z), 0.011, 0.011, 5, Color(0.75, 0.76, 0.77))
		if leaves == 1:
			return
		var button := lerpf(ys[LOW], ys[CANT], 0.42)
		var spot := at(side, half_width_at(button) + 0.004, button, (f0 + f1) * 0.5 + 0.07)
		under.rod(VehicleShape.RUBBER, spot, spot + Vector3(side * 0.008, 0, 0), 0.035, 0.03, 8, frame_color, false, true)
		under.disc(VehicleShape.BEACON, spot + Vector3(side * 0.011, 0, 0), Vector3(side, 0, 0), 0.016, 8, Color(0.2, 0.85, 0.35))


## Air intake slats over one band.
func _louver(side: float, f0: float, f1: float, band: int) -> void:
	var count := maxi(1, roundi((ys[band + 1] - ys[band]) / 0.11))
	for i in count:
		var t0 := float(i) / count
		var t1 := (i + 0.62) / count
		var low := at(side, lerpf(xs[band], xs[band + 1], t0), lerpf(ys[band], ys[band + 1], t0), f0)
		var high := at(side, lerpf(xs[band], xs[band + 1], t1), lerpf(ys[band], ys[band + 1], t1), f0)
		var run := Vector3(0, 0, f0 - f1)
		var inward := Vector3(-side * 0.02, 0, 0)
		var over := at(side, lerpf(xs[band], xs[band + 1], (i + 1.0) / count), lerpf(ys[band], ys[band + 1], (i + 1.0) / count), f0)
		body.quad(VehicleShape.MATTE, low, low + run, high + run + inward, high + inward, Vector3(side, 0.5, 0), Color(0.4, 0.41, 0.42))
		body.quad(VehicleShape.MATTE, high + inward, high + run + inward, over + run, over, Vector3(side, -0.2, 0), Color(0.07, 0.07, 0.075))


## A round wheel arch through the two lowest bands, the wheel's radius with some air, with a dark housing behind it.
func _arch(side: float, f0: float, f1: float, radius: float) -> void:
	var y0 := ys[LOW]
	var y1 := ys[STRIPE]
	var middle := (f0 + f1) * 0.5
	var half := (f1 - f0) * 0.5
	var centre_y := maxf(y0, radius - 0.1)
	var angles := PackedFloat64Array()
	for i in 13:
		angles.append(PI * i / 12.0)
	var normal := Vector3(side, 0, 0)
	var prev_in := Vector3.ZERO
	var prev_out := Vector3.ZERO
	for i in angles.size():
		var c := cos(angles[i])
		var s := sin(angles[i])
		var p := Vector2(middle + c * radius, centre_y + s * radius)
		if i == 0 or i == angles.size() - 1:
			p.y = y0
		# The same ray on the cell's edge.
		var reach := minf(half / maxf(absf(c), 1e-6), (y1 - centre_y) / maxf(s, 1e-6))
		var q := Vector2(middle + c * reach, y0 if i == 0 or i == angles.size() - 1 else centre_y + s * reach)
		if i == 3:
			q = Vector2(middle + half, y1)
		elif i == 9:
			q = Vector2(middle - half, y1)
		var inner := at(side, half_width_at(p.y), p.y, p.x)
		var outer := at(side, half_width_at(q.y), q.y, q.x)
		if i > 0:
			body.quad_smooth(_slot(WAIST), prev_out, outer, inner, prev_in, normal, normal, normal, normal, _color(WAIST))
			var depth := Vector3(-side * 0.55, 0, 0)
			var hub := at(side, 0, centre_y, middle) - at(side, 0, p.y, p.x)
			body.quad(VehicleShape.MATTE, prev_in, inner, inner + depth, prev_in + depth, hub, under_color)
			var back := at(side, xs[LOW], y0, middle) + depth
			body.triangle(VehicleShape.MATTE, prev_in + depth, inner + depth, back, normal, normal, normal, under_color.darkened(0.4))
		prev_in = inner
		prev_out = outer


## The skirt under the box, on one side: panels from the box's lower edge down to `skirt_y`, in the runs `[from, to]` that leave the wheels
## open.
func skirt(side: float, runs: Array, slot: int, color: Color) -> void:
	for run: Array in runs:
		var a := at(side, xs[LOW], ys[LOW], run[0])
		var b := at(side, xs[LOW], ys[LOW], run[1])
		var c := at(side, xs[LOW] - 0.05, skirt_y, run[1])
		var d := at(side, xs[LOW] - 0.05, skirt_y, run[0])
		under.quad(slot, a, b, c, d, Vector3(side, 0, 0), color)
		under.quad(VehicleShape.MATTE, a, b, c + Vector3(-side * 0.04, 0, 0), d + Vector3(-side * 0.04, 0, 0), Vector3(-side, 0, 0), under_color)


## The skirt of a side whose wheels show through round arches (T-310): it hangs down between the wheels too. `wheels` are the axles' places and
## `radius` that of the arch around an axle at `axle_y`; `steps` is how many pieces an arch is made of.
func arched_skirt(side: float, f0: float, f1: float, wheels: PackedFloat64Array, axle_y: float, radius: float, steps: int, slot: int, color: Color) -> void:
	var opens := acos(clampf((skirt_y - axle_y) / radius, -1.0, 1.0))
	var line := PackedVector2Array([Vector2(f0, skirt_y)])
	for wheel in wheels:
		for i in steps + 1:
			var angle := lerpf(-opens, opens, float(i) / steps)
			line.append(Vector2(wheel + sin(angle) * radius, axle_y + cos(angle) * radius))
	line.append(Vector2(f1, skirt_y))
	var inward := Vector3(-side * 0.04, 0, 0)
	for i in line.size() - 1:
		var p := line[i]
		var q := line[i + 1]
		var a := at(side, xs[LOW], ys[LOW], p.x)
		var b := at(side, xs[LOW], ys[LOW], q.x)
		var c := at(side, _skirt_x(q.y), q.y, q.x)
		var d := at(side, _skirt_x(p.y), p.y, p.x)
		under.quad(slot, a, b, c, d, Vector3(side, 0, 0), color)
		under.quad(VehicleShape.MATTE, a + inward, b + inward, c + inward, d + inward, Vector3(-side, 0, 0), under_color)
		var rim := (d - c).cross(inward)
		under.quad(VehicleShape.RUBBER, d, c, c + inward, d + inward, rim if rim.y < 0.0 else -rim, Color(0.1, 0.1, 0.1))


## The half width of the skirt at height `y`.
func _skirt_x(y: float) -> float:
	return xs[LOW] - 0.05 * clampf((ys[LOW] - y) / maxf(ys[LOW] - skirt_y, 0.01), 0.0, 1.0)


## The rain gutter along both sides, where the wall meets the roof (T-310).
func gutters(color: Color) -> void:
	var row := CANT + 1
	var out := minf(0.028, xs[STRIPE] - xs[row])
	if out < 0.008:
		return
	for side: float in [-1.0, 1.0]:
		body.box(VehicleShape.MATTE, Vector3(side * (xs[row] + out * 0.5 - 0.01), ys[row], -(front + rear) * 0.5), Vector3(out + 0.02, 0.035, front - rear), color)


# --- the noses ----------------------------------------------------------------------------------------------


## The grid of a nose from the straight part's end to the car's face. `rake` gives, per row, how far that row's foremost point lies behind the
## face; `power` is the roundness in plan (2 is round, 6 nearly square), and `low_power` that of the rows under the windows.
func make_nose(facing: float, power: float, rake: Array, columns: int, low_power := 0.0) -> Nose:
	var nose := Nose.new()
	nose.facing = facing
	nose.start = front if facing > 0.0 else -rear
	nose.power = power
	nose.columns = columns
	var widths := PackedFloat64Array()
	for band in band_count():
		var parts := maxi(1, roundi((ys[band + 1] - ys[band]) / 0.14)) if fine and band < ROOF else 1
		for i in parts:
			nose.heights.append(lerpf(ys[band], ys[band + 1], float(i) / parts))
			widths.append(lerpf(xs[band], xs[band + 1], float(i) / parts))
			nose.bands.append(band)
	nose.heights.append(ys[ys.size() - 1])
	widths.append(xs[xs.size() - 1])
	var least := INF
	for y in nose.heights:
		nose.rake.append(rake_at(rake, (y - ys[0]) / (ys[ys.size() - 1] - ys[0])))
		least = minf(least, nose.rake[nose.rake.size() - 1])
	for row in nose.heights.size():
		nose.rake[row] -= least
		var line := PackedVector3Array()
		var y := nose.heights[row]
		var round_by := lerpf(low_power, power, clampf((y - ys[LOW]) / (ys[WINDOW] - ys[LOW]), 0.0, 1.0)) if low_power > 0.0 else power
		for k in columns + 1:
			var angle := PI * 0.5 * k / columns
			var x := 0.0 if k == columns else widths[row] * pow(cos(angle), 2.0 / round_by)
			var tip := half_length - nose.rake[row]
			var f := nose.start + (tip - nose.start) * pow(sin(angle), 2.0 / round_by)
			line.append(Vector3(x, y, -f))
		nose.points.append(line)
	for row in nose.heights.size():
		var line := PackedVector3Array()
		for k in columns + 1:
			line.append(_nose_normal(nose, row, k))
		nose.normals.append(line)
	return nose


## How far behind the face the nose's middle line lies at `t`, a part of the shell's height: a smooth line through `points`, `[t, metres]` each,
## that never swings past them.
static func rake_at(points: Array, t: float) -> float:
	var last := points.size() - 1
	if t <= float(points[0][0]):
		return points[0][1]
	for i in last:
		if t > float(points[i + 1][0]):
			continue
		var h := float(points[i + 1][0]) - float(points[i][0])
		var u := (t - float(points[i][0])) / h
		var u2 := u * u
		var u3 := u2 * u
		var from := float(points[i][1])
		var to := float(points[i + 1][1])
		return (2.0 * u3 - 3.0 * u2 + 1.0) * from + (u3 - 2.0 * u2 + u) * _slope(points, i) * h + (3.0 * u2 - 2.0 * u3) * to + (u3 - u2) * _slope(points, i + 1) * h
	return points[last][1]


static func _slope(points: Array, i: int) -> float:
	var last := points.size() - 1
	var slopes: Array[float] = []
	for k: int in [i - 1, i]:
		if k >= 0 and k < last:
			slopes.append((float(points[k + 1][1]) - float(points[k][1])) / (float(points[k + 1][0]) - float(points[k][0])))
	if slopes.size() == 1:
		return slopes[0]
	return 0.0 if slopes[0] * slopes[1] <= 0.0 else 2.0 * slopes[0] * slopes[1] / (slopes[0] + slopes[1])


func _nose_normal(nose: Nose, row: int, k: int) -> Vector3:
	var last := nose.heights.size() - 1
	if row == last:
		return Vector3.UP
	var here := nose.points[row][k]
	var before := nose.points[row][k - 1] if k > 0 else here + Vector3(0, 0, 0.3)
	var after := nose.points[row][k + 1] if k < nose.columns else Vector3(-nose.points[row][k - 1].x, here.y, nose.points[row][k - 1].z)
	var low := nose.points[maxi(row - 1, 0)][k]
	var high := nose.points[mini(row + 1, last)][k]
	var normal := (after - before).cross(high - low)
	if k == nose.columns:
		normal.x = 0.0
	if normal.length_squared() < 1e-12:
		return Vector3.UP
	normal = normal.normalized()
	var out := Vector3(here.x, 0.2, here.z + nose.start - 0.5)
	return -normal if normal.dot(out) < 0.0 else normal


## A point of the nose in the body's axes: `side` mirrors it across the car, and a rear nose is turned to look back.
func _place(nose: Nose, p: Vector3, side: float) -> Vector3:
	return Vector3(p.x * side, p.y, p.z * nose.facing)


## Draws a nose. `texts` has a line per band from LOW up, a letter per column from the side to the middle: `.` the band's own fill, `g` glass,
## `m` the black mask, `M` the main colour, `L` the light one, `A` the accent, `r` the roof's colour. A shorter list leaves the bands above as they are.
func draw_nose(nose: Nose, texts: Array) -> void:
	var lining := body.lining
	# Dark, so that it does not shine in the windscreen; lighter for an eye inside, which looks at it from near.
	body.lining = Color(0.44, 0.445, 0.45) if reveals else Color(0.20, 0.205, 0.215)
	nose.glass.clear()
	for strip in nose.bands.size():
		var clear := PackedByteArray()
		clear.resize(nose.columns)
		nose.glass.append(clear)
		var band := nose.bands[strip]
		var text: String = texts[band] if band < texts.size() else "."
		for k in nose.columns:
			var letter := text[mini(int((k + 0.5) * text.length() / nose.columns), text.length() - 1)]
			var slot := _slot(band)
			var color := _color(band)
			nose.glass[strip][k] = 1 if letter == "g" else 0
			match letter:
				"g":
					slot = VehicleShape.GLASS
				"m":
					slot = VehicleShape.PAINT
					color = mask_color
				"M":
					slot = VehicleShape.LIVERY
					color = main_color
				"L":
					slot = VehicleShape.LIVERY
					color = light_color
				"A":
					slot = VehicleShape.LIVERY
					color = accent_color
				"r":
					slot = _slot(ROOF)
					color = _color(ROOF)
			for side: float in [1.0, -1.0]:
				var p := [nose.points[strip][k], nose.points[strip][k + 1], nose.points[strip + 1][k + 1], nose.points[strip + 1][k]]
				var n := [nose.normals[strip][k], nose.normals[strip][k + 1], nose.normals[strip + 1][k + 1], nose.normals[strip + 1][k]]
				for i in 4:
					p[i] = _place(nose, p[i], side)
					n[i] = _place(nose, n[i], side)
				if letter == "g" and not fine:
					body.triangle(VehicleShape.WINDOW, p[0], p[1], p[2], n[0], n[1], n[2], glass_low)
					body.triangle(VehicleShape.WINDOW, p[0], p[2], p[3], n[0], n[2], n[3], glass_low)
				elif letter == "g":
					body.glass(p[0], p[1], p[2], n[0], n[1], n[2], ys[STRIPE], ys[CANT], glass_low, glass_high)
					body.glass(p[0], p[2], p[3], n[0], n[2], n[3], ys[STRIPE], ys[CANT], glass_low, glass_high)
				else:
					body.wall(slot, p[0], p[1], p[2], p[3], n[0], n[1], n[2], n[3], color)
	body.lining = lining
	if reveals:
		_nose_reveals(nose)
	for k in nose.columns:
		var a := _place(nose, nose.points[0][k], 1.0)
		var b := _place(nose, nose.points[0][k + 1], 1.0)
		body.quad(VehicleShape.MATTE, a, b, Vector3(-b.x, b.y, b.z), Vector3(-a.x, a.y, a.z), Vector3.DOWN, under_color)


## Closes the edges of a nose's windows between the glass and the lining.
func _nose_reveals(nose: Nose) -> void:
	for strip in nose.bands.size():
		for k in nose.columns:
			if nose.glass[strip][k] == 0:
				continue
			var mid := (nose.points[strip][k] + nose.points[strip + 1][k + 1]) * 0.5
			for edge: Array in [[strip - 1, k, strip, k, strip, k + 1], [strip + 1, k, strip + 1, k, strip + 1, k + 1],
					[strip, k - 1, strip, k, strip + 1, k], [strip, k + 1, strip, k + 1, strip + 1, k + 1]]:
				var row: int = edge[0]
				var column: int = edge[1]
				if column == nose.columns or row >= 0 and row < nose.bands.size() and column >= 0 and nose.glass[row][column] == 1:
					continue
				var a := nose.points[edge[2]][edge[3]]
				var b := nose.points[edge[4]][edge[5]]
				var na := nose.normals[edge[2]][edge[3]] * REVEAL_M
				var nb := nose.normals[edge[4]][edge[5]] * REVEAL_M
				for side: float in [1.0, -1.0]:
					body.quad(VehicleShape.RUBBER, _place(nose, a, side), _place(nose, b, side), _place(nose, b - nb, side), _place(nose, a - na, side),
						_place(nose, mid - (a + b) * 0.5, side), frame_color)


## The point of a nose at height `y` and distance `x` from the middle, `out` metres off its surface; and the surface's normal there.
func on_nose(nose: Nose, x: float, y: float, out := 0.0) -> Array[Vector3]:
	var row := 0
	while row < nose.heights.size() - 2 and y > nose.heights[row + 1]:
		row += 1
	var t := clampf((y - nose.heights[row]) / (nose.heights[row + 1] - nose.heights[row]), 0.0, 1.0)
	# The grid's own chord is walked, not the curve, so that what is laid on the nose never sinks into it.
	for k in nose.columns:
		var a := nose.points[row][k].lerp(nose.points[row + 1][k], t)
		var b := nose.points[row][k + 1].lerp(nose.points[row + 1][k + 1], t)
		if absf(x) >= b.x - 1e-6 and a.x > b.x:
			var u := clampf((a.x - absf(x)) / (a.x - b.x), 0.0, 1.0)
			var normal := nose.normals[row][k].lerp(nose.normals[row + 1][k], t).lerp(nose.normals[row][k + 1].lerp(nose.normals[row + 1][k + 1], t), u).normalized()
			var side := -1.0 if x < 0.0 else 1.0
			return [_place(nose, a.lerp(b, u) + normal * out, side), _place(nose, normal, side)]
	var last := nose.points[row][nose.columns]
	return [_place(nose, last + Vector3(0, 0, -out), 1.0), _place(nose, Vector3.FORWARD, 1.0)]


## A plate laid on the nose between two distances from the middle and two heights, following its curve. Its UV runs from (0, 0) at `x0`, `y0`.
func nose_plate(shape: VehicleShape, nose: Nose, x0: float, x1: float, y0: float, y1: float, out: float, slot: int, color: Color, across := 4, extra := 0.0) -> void:
	for i in across:
		var a := lerpf(x0, x1, float(i) / across)
		var b := lerpf(x0, x1, float(i + 1) / across)
		var p0 := on_nose(nose, a, y0, out)
		var p1 := on_nose(nose, b, y0, out)
		var p2 := on_nose(nose, b, y1, out)
		var p3 := on_nose(nose, a, y1, out)
		shape.plate(slot, [p0[0], p1[0], p2[0], p3[0]] as Array[Vector3], [p0[1], p1[1], p2[1], p3[1]] as Array[Vector3], color, float(i) / across, float(i + 1) / across, extra)


## The skirt under a nose: its lowest row carried down to `skirt_y`, a little inwards.
func nose_skirt(nose: Nose, slot: int, color: Color) -> void:
	for k in nose.columns:
		for side: float in [1.0, -1.0]:
			var a := _place(nose, nose.points[0][k], side)
			var b := _place(nose, nose.points[0][k + 1], side)
			var pull := Vector3(0.94, 1.0, 1.0)
			var c := Vector3(b.x * pull.x, skirt_y, b.z + 0.03 * nose.facing)
			var d := Vector3(a.x * pull.x, skirt_y, a.z + 0.03 * nose.facing)
			var na := _place(nose, nose.normals[0][k], side)
			var nb := _place(nose, nose.normals[0][k + 1], side)
			under.quad_smooth(slot, a, b, c, d, na, nb, nb, na, color)


## A flat end across the car at `f`, in the bands' own colours or in `color`.
func flat_end(facing: float, f: float, slot: int, color: Color) -> void:
	for band in band_count():
		var a := at(1, xs[band], ys[band], f)
		var b := at(-1, xs[band], ys[band], f)
		var c := at(-1, xs[band + 1], ys[band + 1], f)
		var d := at(1, xs[band + 1], ys[band + 1], f)
		var out := Vector3(0, 0, -facing)
		body.wall(slot, a, b, c, d, out, out, out, out, color)


## The floor of the box, so that nothing looks through the car from below.
func floor_plate(f0: float, f1: float) -> void:
	body.quad(VehicleShape.MATTE, at(1, xs[LOW], ys[LOW], f0), at(1, xs[LOW], ys[LOW], f1), at(-1, xs[LOW], ys[LOW], f1),
		at(-1, xs[LOW], ys[LOW], f0), Vector3.DOWN, under_color)

class_name TreeSpecies
extends RefCounted
## The shapes of the vegetation's species (T-277), built in code: every variant of an instance model as one list of vertices, in the
## three levels the models are drawn at. [TreeModels] packs them for the renderer.
##
## A shape is made in a design frame of real proportions, 1 high with its widest crown [constant CROWN_RATIO] from the axis (the backend's
## share of a tree's height), and is then scaled to the unit model: 1 high, its crown's own width in x and z. So a lump is round on
## the tree the backend sizes, and a face's normal is a real one.
##
## A broadleaf's or a shrub's crown is one closed surface round the outline of a cluster of lumps: the vertex in a direction from the
## crown's centre lies where the ray leaves the farthest lump, so no face is hidden inside the crown. A pine's crown is a few flat
## lumps, each closed. A spruce's or a fir's is a stack of skirts with a jagged rim. The faces share their vertices; the shader gives
## each face its facet (see [ContextMaterials]).

const CROWN_RATIO := 0.3
const LEVELS := 3
const MAX_SKIRTS := 6
const TWIGS := 3
## The near level's crown: an icosahedron with every face split in 9.
const CROWN_FREQUENCY := 3

## The variants of each instance model, by the index [method TreeModels.variant_of] gives. The first of each model has the shape's
## full width. `seed` moves the lumps and the rim, so two variants of one species differ. `width` is the crown's radius in the unit model.
const VARIANTS := {
	"tree_broadleaf": [
		{"species": "lime", "seed": 11, "width": 1.0, "base": 0.24},
		{"species": "oak", "seed": 23, "width": 1.0, "base": 0.22},
		{"species": "maple", "seed": 37, "width": 0.86, "base": 0.18},
		{"species": "birch", "seed": 41, "width": 0.62, "base": 0.24},
		{"species": "poplar", "seed": 53, "width": 0.36, "base": 0.08},
		{"species": "oak", "seed": 67, "width": 0.95, "base": 0.26},
		{"species": "maple", "seed": 71, "width": 0.8, "base": 0.2},
		{"species": "birch", "seed": 83, "width": 0.56, "base": 0.2},
	],
	"tree_conifer": [
		{"species": "spruce", "seed": 13, "width": 1.0, "base": 0.2, "skirts": 5},
		{"species": "pine", "seed": 29, "width": 0.95, "base": 0.58},
		{"species": "fir", "seed": 31, "width": 0.62, "base": 0.08, "skirts": 6},
		{"species": "spruce", "seed": 43, "width": 0.78, "base": 0.1, "skirts": 5},
		{"species": "spruce", "seed": 59, "width": 0.88, "base": 0.14, "skirts": 4},
		{"species": "pine", "seed": 61, "width": 0.82, "base": 0.64},
	],
	"shrub": [
		{"species": "bush", "seed": 17, "width": 1.0, "base": 0.0},
		{"species": "bramble", "seed": 47, "width": 0.92, "base": 0.0},
		{"species": "hazel", "seed": 73, "width": 0.78, "base": 0.0},
	],
}
## Each species: its leaves' tint (a factor of the model's colour), its bark's colour, and its trunk's radius at breast height in the
## design frame.
const LEAF_TINTS := {
	"lime": Color(1.18, 1.05, 0.8), "oak": Color(1.0, 0.84, 0.8), "maple": Color(1.32, 0.98, 0.72), "birch": Color(1.5, 1.2, 0.95),
	"poplar": Color(0.95, 0.95, 1.05), "spruce": Color(0.95, 0.92, 0.9), "pine": Color(1.55, 1.25, 1.0), "fir": Color(0.8, 1.05, 1.15),
	"bush": Color(0.95, 0.88, 0.85), "bramble": Color(1.2, 0.8, 0.7), "hazel": Color(1.25, 1.02, 0.8),
}
const BARKS := {
	"lime": Color(0.34, 0.29, 0.24), "oak": Color(0.30, 0.25, 0.20), "maple": Color(0.40, 0.35, 0.29), "birch": Color(0.84, 0.82, 0.77),
	"poplar": Color(0.42, 0.39, 0.32), "spruce": Color(0.33, 0.24, 0.18), "pine": Color(0.36, 0.27, 0.22), "fir": Color(0.36, 0.33, 0.30),
}
const PINE_UPPER_BARK := Color(0.62, 0.36, 0.20)
const BIRCH_BAND := Color(0.24, 0.22, 0.21)
const TRUNK_RADII := {
	"lime": 0.022, "oak": 0.026, "maple": 0.02, "birch": 0.013, "poplar": 0.018, "spruce": 0.017, "pine": 0.018, "fir": 0.017,
}


## One level of one variant: its vertices in the unit model, their outward normals, their colours (linear; a leaf's is half the factor
## of the model's colour, a bark's is the colour itself), and each one's share of leaf (1) or bark (0), with its triangles' corners.
class Shape:
	var positions := PackedVector3Array()
	var normals := PackedVector3Array()
	var colours := PackedColorArray()
	var leaf := PackedFloat32Array()
	var indices := PackedInt32Array()

	func add(position: Vector3, normal: Vector3, colour: Color, is_leaf: bool) -> int:
		positions.append(position)
		normals.append(normal.normalized())
		colours.append(colour)
		leaf.append(1.0 if is_leaf else 0.0)
		return positions.size() - 1

	## Adds a triangle so that Godot draws it from the side `outward` points to (clockwise seen from there). `at` holds the corners of the
	## plain form the face is a face of, so the order does not depend on the variant and its variants share their triangles.
	func face(a: int, b: int, c: int, outward: Vector3, at: PackedVector3Array) -> void:
		var normal := (at[1] - at[0]).cross(at[2] - at[0])
		indices.append_array(PackedInt32Array([a, c, b] if normal.dot(outward) > 0.0 else [a, b, c]))

	## The number of triangles that draw something.
	func triangles() -> int:
		var count := 0
		for t in range(0, indices.size(), 3):
			var corner := positions[indices[t]]
			if (positions[indices[t + 1]] - corner).cross(positions[indices[t + 2]] - corner).length_squared() > 1e-14:
				count += 1
		return count


## The three levels (near, middle, far) of variant `index` of `model`.
static func levels_of(model: String, index: int) -> Array[Shape]:
	var spec: Dictionary = VARIANTS[model][index]
	var levels: Array[Shape] = []
	for level in LEVELS:
		var shape := Shape.new()
		match String(spec["species"]):
			"spruce", "fir":
				_skirted(shape, spec, level)
			"pine":
				_pine(shape, spec, level)
			"bush", "bramble", "hazel":
				_crown(shape, spec, _bush_lumps(spec), Vector3(0.0, 0.3, 0.0), level)
			_:
				_broadleaf(shape, spec, level)
		_fit(shape, float(spec["width"]))
		levels.append(shape)
	return levels


## Scales `shape` from the design frame to the unit model: its foot at 0, its top at 1, its farthest vertex `width` from the axis.
static func _fit(shape: Shape, width: float) -> void:
	var top := 0.0
	var radius := 0.0
	for position in shape.positions:
		top = maxf(top, position.y)
		radius = maxf(radius, Vector2(position.x, position.z).length())
	var scale := Vector3(width / radius, 1.0 / top, width / radius)
	for i in shape.positions.size():
		shape.positions[i] = shape.positions[i] * scale
		shape.normals[i] = (shape.normals[i] / scale).normalized()


static func _rng(spec: Dictionary, salt: int) -> RandomNumberGenerator:
	var rng := RandomNumberGenerator.new()
	rng.seed = int(spec["seed"]) * 7919 + salt
	return rng


# --- the broadleaves -----------------------------------------------------------------------------------------------------------------

static func _broadleaf(shape: Shape, spec: Dictionary, level: int) -> void:
	var species := String(spec["species"])
	var base := float(spec["base"])
	var fork := base + (0.14 if species != "poplar" else 0.1)
	_trunk(shape, species, fork + (0.0 if level > 0 else 0.06), level)
	var centre := Vector3(0.0, lerpf(base, 1.0, 0.5 if species != "maple" else 0.42), 0.0)
	if level == 0:
		_branches(shape, species, spec, fork - 0.05, centre)
	_crown(shape, spec, _lumps(spec), centre, level)


## The lumps of a broadleaf's crown, in the design frame: [centre, radius] each, `radius` a sphere's or an ellipsoid's half axes.
static func _lumps(spec: Dictionary) -> Array:
	var rng := _rng(spec, 1)
	var reach := CROWN_RATIO * float(spec["width"])
	var base := float(spec["base"])
	var height := 1.0 - base
	var out: Array = []
	match String(spec["species"]):
		"lime":  # a round head: a core and lumps on two rings
			out.append([Vector3(0.0, base + 0.5 * height, 0.0), Vector3(0.62 * reach, 0.4 * height, 0.62 * reach)])
			_ring(out, rng, 5, base + 0.34 * height, 0.58 * reach, 0.46 * reach)
			_ring(out, rng, 4, base + 0.68 * height, 0.46 * reach, 0.46 * reach)
			_ring(out, rng, 1, base + 0.86 * height, 0.1 * reach, 0.42 * reach)
		"oak":  # wide and heavy: a low flat ring of large lumps under a few high ones
			out.append([Vector3(0.0, base + 0.46 * height, 0.0), Vector3(0.74 * reach, 0.38 * height, 0.74 * reach)])
			_ring(out, rng, 5, base + 0.34 * height, 0.66 * reach, 0.42 * reach)
			_ring(out, rng, 3, base + 0.72 * height, 0.36 * reach, 0.5 * reach)
		"maple":  # an egg: widest below the middle, drawn to a point
			out.append([Vector3(0.0, base + 0.42 * height, 0.0), Vector3(0.86 * reach, 0.42 * height, 0.86 * reach)])
			out.append([Vector3(0.0, base + 0.72 * height, 0.0), Vector3(0.52 * reach, 0.28 * height, 0.52 * reach)])
			_ring(out, rng, 5, base + 0.32 * height, 0.6 * reach, 0.46 * reach)
			_ring(out, rng, 3, base + 0.62 * height, 0.42 * reach, 0.4 * reach)
		"birch":  # slender and loose: lumps strung round the stem, hanging a little
			out.append([Vector3(0.0, base + 0.55 * height, 0.0), Vector3(0.6 * reach, 0.45 * height, 0.6 * reach)])
			_ring(out, rng, 4, base + 0.24 * height, 0.62 * reach, 0.52 * reach)
			_ring(out, rng, 4, base + 0.5 * height, 0.5 * reach, 0.55 * reach)
			_ring(out, rng, 2, base + 0.76 * height, 0.3 * reach, 0.48 * reach)
		"poplar":  # a column
			out.append([Vector3(0.0, base + 0.5 * height, 0.0), Vector3(0.8 * reach, 0.5 * height, 0.8 * reach)])
			for k in 4:
				_ring(out, rng, 2, base + (0.2 + 0.19 * k) * height, 0.3 * reach, 0.7 * reach)
	# The cluster is stretched to reach from the crown's foot to the tree's top, where the pick's proxy has it.
	var low := INF
	var high := -INF
	for lump: Array in out:
		low = minf(low, (lump[0] as Vector3).y - (lump[1] as Vector3).y)
		high = maxf(high, (lump[0] as Vector3).y + (lump[1] as Vector3).y)
	var stretch := height / (high - low)
	for lump: Array in out:
		lump[0] = Vector3((lump[0] as Vector3).x, base + stretch * ((lump[0] as Vector3).y - low), (lump[0] as Vector3).z)
		lump[1] = (lump[1] as Vector3) * Vector3(1.0, stretch, 1.0)
	return out


static func _bush_lumps(spec: Dictionary) -> Array:
	var rng := _rng(spec, 1)
	var reach := CROWN_RATIO * float(spec["width"])
	var bramble := String(spec["species"]) == "bramble"
	if String(spec["species"]) == "hazel":  # T-318: several stems spreading from one foot, widest near its top
		var stems: Array = [[Vector3(0.0, 0.42, 0.0), Vector3(0.45 * reach, 0.5, 0.45 * reach)]]
		_ring(stems, rng, 5, 0.66, 0.6 * reach, 0.44 * reach)
		_ring(stems, rng, 3, 0.36, 0.42 * reach, 0.36 * reach)
		return stems
	var out: Array = [[Vector3(0.0, 0.36, 0.0), Vector3(0.7 * reach, 0.5 if bramble else 0.62, 0.7 * reach)]]
	for k in 6 if bramble else 5:
		var angle := TAU * (float(k) + rng.randf_range(-0.25, 0.25)) / (6.0 if bramble else 5.0)
		var out_r := reach * rng.randf_range(0.45, 0.66)
		var size := reach * rng.randf_range(0.36, 0.52)
		out.append([Vector3(cos(angle) * out_r, rng.randf_range(0.22, 0.6), sin(angle) * out_r), Vector3(size, 1.9 * size, size)])
	return out


## `count` round lumps on a ring of radius `ring` at height `y`, each about `size` in radius, jittered in place and size.
static func _ring(out: Array, rng: RandomNumberGenerator, count: int, y: float, ring: float, size: float) -> void:
	var turn := rng.randf_range(0.0, TAU)
	for k in count:
		var angle := turn + TAU * (float(k) + rng.randf_range(-0.22, 0.22)) / float(count)
		var radius := size * rng.randf_range(0.82, 1.14)
		var at := ring * rng.randf_range(0.86, 1.1)
		out.append([Vector3(cos(angle) * at, y + rng.randf_range(-0.05, 0.05), sin(angle) * at), radius * Vector3.ONE])


## The closed surface round `lumps`, seen from `centre`: an icosahedron split in 9 near, a sphere of 48 triangles in the middle, one of 20
## far away. Its colour is darker low in the crown and in the hollows between the lumps, and lighter on top.
static func _crown(shape: Shape, spec: Dictionary, lumps: Array, centre: Vector3, level: int) -> void:
	var rng := _rng(spec, 2)
	var tint: Color = LEAF_TINTS[spec["species"]]
	var directions := PackedVector3Array()
	var corners := PackedInt32Array()
	if level == 0:
		_icosphere(directions, corners, CROWN_FREQUENCY)
	elif level == 1:
		_globe(directions, corners, 8, 3)
	else:
		_globe(directions, corners, 5, 2)
	var turn := Basis(Vector3.UP, rng.randf_range(0.0, TAU))
	var first := shape.positions.size()
	var points := PackedVector3Array()
	var low := INF
	var high := -INF
	# The rays spread as the crown does, so a tall crown's top and foot get no more of them than its sides.
	var half := _half_extents(lumps)
	for direction in directions:
		var d := (turn * direction * half).normalized()
		var r := _exit(lumps, centre, d) * (1.0 + (rng.randf_range(-0.07, 0.07) if level == 0 else 0.0))
		var point := centre + d * r
		point.y = maxf(point.y, 0.0)
		points.append(point)
		low = minf(low, point.y)
		high = maxf(high, point.y)
	for i in directions.size():
		var d := turn * directions[i]
		# How far the vertex stands out against the plain ellipsoid of the crown's size: below its mean, about 0.85, in a hollow.
		var up := (points[i].y - low) / maxf(high - low, 0.001)
		var out := clampf(((points[i] - centre) / half).length(), 0.55, 1.15)
		var shade := lerpf(0.5, 1.12, smoothstep(0.0, 0.9, up)) * remap(out, 0.55, 1.15, 0.62, 1.24) * rng.randf_range(0.9, 1.1)
		shape.add(points[i], d / half * half.x + Vector3(0.0, 0.25, 0.0), _leaf(tint, shade), true)
	for t in range(0, corners.size(), 3):
		_globe_face(shape, first, directions, corners, t)


## Half the size of the box round `lumps`, taken as wide in z as in x.
static func _half_extents(lumps: Array) -> Vector3:
	var low := INF
	var high := -INF
	var reach := 0.0
	for lump: Array in lumps:
		var at: Vector3 = lump[0]
		var radii: Vector3 = lump[1]
		low = minf(low, maxf(at.y - radii.y, 0.0))
		high = maxf(high, at.y + radii.y)
		reach = maxf(reach, Vector2(at.x, at.z).length() + radii.x)
	return Vector3(reach, 0.5 * (high - low), reach)


## Where the ray from `centre` along `d` leaves the farthest of `lumps`; the first lump holds the centre, so there is always one.
static func _exit(lumps: Array, centre: Vector3, d: Vector3) -> float:
	var best := 0.0
	for lump: Array in lumps:
		var radii: Vector3 = lump[1]
		var o := (centre - (lump[0] as Vector3)) / radii
		var v := d / radii
		var a := v.dot(v)
		var b := o.dot(v)
		var disc := b * b - a * (o.dot(o) - 1.0)
		if disc > 0.0:
			best = maxf(best, (-b + sqrt(disc)) / a)
	return best


# --- the conifers --------------------------------------------------------------------------------------------------------------------

## A spruce or a fir: skirts from the crown's foot to its tip, each a low cone with a jagged rim whose branch tips hang, over a trunk.
static func _skirted(shape: Shape, spec: Dictionary, level: int) -> void:
	var rng := _rng(spec, 3)
	var species := String(spec["species"])
	var base := float(spec["base"])
	var reach := CROWN_RATIO * float(spec["width"])
	var tint: Color = LEAF_TINTS[species]
	_trunk(shape, species, base + 0.12, level)
	var skirts: int = [int(spec["skirts"]), 3, 2][level]
	var tips: int = [7, 4, 5][level]
	for k in [MAX_SKIRTS, 3, 2][level]:
		if k >= skirts:  # a skirt this variant has not: all at one point, so every skirted variant has the same triangles
			_skirt(shape, rng, 0.9, 0.9, 0.0, tips, 0.0, tint, 1.0, level)
			continue
		var low := lerpf(base, 1.0, float(k) / float(skirts))
		var t := (low - base) / (1.0 - base)
		var top := minf(low + (1.0 - base) * (1.0 / float(skirts)) * (1.75 if level < 2 else 1.3), 1.0)
		if k == skirts - 1:
			top = 1.0
		var radius := reach * pow(1.0 - t, 0.86 if species == "spruce" else 0.7) * (rng.randf_range(0.92, 1.06) if k > 0 else 1.0)
		var turn := rng.randf_range(0.0, TAU)
		_skirt(shape, rng, low, top, radius, tips, turn, tint, t, level)


static func _skirt(
	shape: Shape, rng: RandomNumberGenerator, low: float, top: float, radius: float, tips: int, turn: float, tint: Color, t: float, level: int
) -> void:
	var notched := level < 2
	var corners := 2 * tips if notched else tips
	var light := lerpf(0.72, 1.12, t)
	var apex := shape.add(Vector3(0.0, top, 0.0), Vector3.UP, _leaf(tint, 0.74 * light), true)
	var rim := PackedInt32Array()
	var under := PackedInt32Array()
	for corner in corners:
		var angle := turn + TAU * float(corner) / float(corners)
		var tip := not notched or corner % 2 == 0
		var r := radius * ((rng.randf_range(0.9, 1.0) if level == 0 else 1.0) if tip else 0.66)
		var y := low + (0.0 if tip else 0.16 * (top - low)) + (rng.randf_range(-0.012, 0.012) if level == 0 and t > 0.0 and radius > 0.0 else 0.0)
		var at := Vector3(cos(angle) * r, y, sin(angle) * r)
		var outward := Vector3(cos(angle), 0.75, sin(angle))
		rim.append(shape.add(at, outward, _leaf(tint, (1.22 if tip else 0.86) * light), true))
		under.append(shape.add(at, Vector3(0.35 * cos(angle), -1.0, 0.35 * sin(angle)), _leaf(tint, 0.42 * light), true))
	var hub := shape.add(Vector3(0.0, lerpf(low, top, 0.3), 0.0), Vector3.DOWN, _leaf(tint, 0.3 * light), true)
	for corner in corners:
		var next := (corner + 1) % corners
		var at := PackedVector3Array([Vector3.UP, _on_circle(corner, corners), _on_circle(next, corners)])
		shape.face(apex, rim[corner], rim[next], at[1] + at[2] + Vector3.UP, at)
		shape.face(hub, under[corner], under[next], Vector3.DOWN, at)


static func _on_circle(corner: int, corners: int) -> Vector3:
	var angle := TAU * float(corner) / float(corners)
	return Vector3(cos(angle), 0.0, sin(angle))


## A pine: a long bare trunk, rust-coloured above, and a flat, broken crown of a few lumps on bent branches.
static func _pine(shape: Shape, spec: Dictionary, level: int) -> void:
	var rng := _rng(spec, 4)
	var base := float(spec["base"])
	var reach := CROWN_RATIO * float(spec["width"])
	_trunk(shape, "pine", base + 0.22, level)
	var lumps: Array = []
	if level == 2:
		lumps = [[Vector3(0.0, 0.5 * (base + 1.0), 0.0), Vector3(reach, 0.5 * (1.0 - base), reach)]]
	elif level == 1:
		lumps = [
			[Vector3(0.18 * reach, 0.9, 0.0), Vector3(0.62 * reach, 0.1, 0.62 * reach)],
			[Vector3(-0.1 * reach, base + 0.13, 0.1 * reach), Vector3(0.9 * reach, 0.13, 0.82 * reach)],
		]
	else:
		var turn := rng.randf_range(0.0, TAU)
		lumps.append([Vector3(0.05 * reach, 0.905, 0.0), Vector3(0.56 * reach, 0.095, 0.52 * reach)])
		for k in 4:
			var angle := turn + TAU * (float(k) + rng.randf_range(-0.15, 0.15)) / 4.0
			var at := reach * rng.randf_range(0.42, 0.56)
			var size := reach * rng.randf_range(0.42, 0.52)
			var y := lerpf(base + 0.07, 0.86, float(k) / 3.6)
			lumps.append([Vector3(cos(angle) * at, y, sin(angle) * at), Vector3(size, 0.3 * size + 0.03, size)])
			_twig(shape, Vector3(0.0, y - 0.1, 0.0), Vector3(cos(angle) * at, y - 0.01, sin(angle) * at), 0.009, PINE_UPPER_BARK)
	for lump: Array in lumps:
		_lump(shape, rng, lump[0], lump[1], [7, 5, 5][level], LEAF_TINTS["pine"], base)


## One closed lump of `segments` × 4 triangles.
static func _lump(shape: Shape, rng: RandomNumberGenerator, centre: Vector3, radii: Vector3, segments: int, tint: Color, foot: float) -> void:
	var directions := PackedVector3Array()
	var corners := PackedInt32Array()
	_globe(directions, corners, segments, 2)
	var turn := Basis(Vector3.UP, rng.randf_range(0.0, TAU))
	var first := shape.positions.size()
	for direction in directions:
		var d := turn * direction
		var at := centre + d * radii * (rng.randf_range(0.9, 1.08) if segments > 5 else 1.0)
		var up := clampf((at.y - foot) / (1.0 - foot), 0.0, 1.0)
		shape.add(at, d / radii * radii.x, _leaf(tint, lerpf(0.55, 1.0, 0.5 + 0.5 * d.y) * lerpf(0.86, 1.14, up)), true)
	for t in range(0, corners.size(), 3):
		_globe_face(shape, first, directions, corners, t)


## Adds the triangle at `t` of `corners`, whose vertices follow `first` in the order of `directions` and face as the sphere's do.
static func _globe_face(shape: Shape, first: int, directions: PackedVector3Array, corners: PackedInt32Array, t: int) -> void:
	var at := PackedVector3Array([directions[corners[t]], directions[corners[t + 1]], directions[corners[t + 2]]])
	shape.face(first + corners[t], first + corners[t + 1], first + corners[t + 2], at[0] + at[1] + at[2], at)


# --- trunks and branches ------------------------------------------------------------------------------------------------------------

## A tapered trunk from the ground to `top`: five sides in three rings near, with a flare at its foot; three sides in the middle; three
## sides to a point far away.
static func _trunk(shape: Shape, species: String, top: float, level: int) -> void:
	var radius: float = TRUNK_RADII[species]
	var bark: Color = (BARKS[species] as Color).srgb_to_linear()
	var rings: Array = [[0.0, radius * 1.45], [0.045, radius * 1.05], [0.5 * top, radius * 0.84], [top, radius * 0.6]]
	if level > 0:
		rings = [[0.0, radius * 1.2], [top, radius * 0.7]]
	var sides: int = [5, 3, 3][level]
	var before := PackedInt32Array()
	for ring: Array in rings:
		var now := PackedInt32Array()
		for side in sides:
			var angle := TAU * float(side) / float(sides)
			var outward := Vector3(cos(angle), 0.0, sin(angle))
			var colour := bark
			if species == "pine" and float(ring[0]) > 0.3:
				colour = PINE_UPPER_BARK.srgb_to_linear()
			elif species == "birch" and (float(ring[0]) == 0.0 or side % 3 == 2 and float(ring[0]) > 0.1):
				colour = BIRCH_BAND.srgb_to_linear().lerp(bark, 0.35)
			if level == 2 and float(ring[0]) > 0.0:
				now.append(shape.add(Vector3(0.0, top, 0.0), Vector3.UP, colour, false))
				break
			now.append(shape.add(outward * float(ring[1]) + Vector3(0.0, float(ring[0]), 0.0), outward, colour, false))
		if not before.is_empty():
			for side in sides:
				var next := (side + 1) % sides
				var a := _on_circle(side, sides)
				var b := _on_circle(next, sides)
				if now.size() == 1:
					shape.face(before[side], before[next], now[0], a + b, PackedVector3Array([a, b, 0.5 * (a + b) + Vector3.UP]))
				else:
					shape.face(before[side], before[next], now[next], a + b, PackedVector3Array([a, b, b + Vector3.UP]))
					shape.face(before[side], now[next], now[side], a + b, PackedVector3Array([a, b + Vector3.UP, a + Vector3.UP]))
		before = now


## The branches a broadleaf's trunk forks into, each a three-sided spike into the crown: three of an oak, two of the others. A poplar's
## crown hides its own.
static func _branches(shape: Shape, species: String, spec: Dictionary, fork: float, centre: Vector3) -> void:
	var rng := _rng(spec, 5)
	var angle := rng.randf_range(0.0, TAU)
	var reach := CROWN_RATIO * float(spec["width"])
	var shown: int = {"oak": 3, "poplar": 0}.get(species, 2)
	for k in TWIGS:
		var a := angle + TAU * float(k) / float(maxi(shown, 1)) + rng.randf_range(-0.3, 0.3)
		var out := 0.55 * reach if k < shown else 0.0
		var end := Vector3(cos(a) * out, lerpf(fork, centre.y, 0.95), sin(a) * out)
		_twig(shape, Vector3(0.0, fork, 0.0), end, float(TRUNK_RADII[species]) * 0.62, BARKS[species], k < shown)


## A three-sided spike from `from` to `to`, `radius` thick at `from`; one not `shown` lies at one point.
static func _twig(shape: Shape, from: Vector3, to: Vector3, radius: float, bark: Color, shown := true) -> void:
	var along := (to - from).normalized() if shown else Vector3.UP
	var side := along.cross(Vector3.UP).normalized() if shown else Vector3.RIGHT
	var up := side.cross(along)
	var colour := bark.srgb_to_linear()
	var tip := shape.add(to if shown else from, along, colour, false)
	var foot := PackedInt32Array()
	for k in 3:
		var angle := TAU * float(k) / 3.0
		var normal := side * cos(angle) + up * sin(angle)
		foot.append(shape.add(from + (normal * radius if shown else Vector3.ZERO), normal, colour, false))
	for k in 3:
		var next := (k + 1) % 3
		var a := _on_circle(k, 3)
		var b := _on_circle(next, 3)
		shape.face(foot[k], foot[next], tip, a + b, PackedVector3Array([a, b, Vector3.UP]))


static func _leaf(tint: Color, shade: float) -> Color:
	return Color(clampf(0.5 * tint.r * shade, 0.0, 1.0), clampf(0.5 * tint.g * shade, 0.0, 1.0), clampf(0.5 * tint.b * shade, 0.0, 1.0))


# --- the unit spheres ---------------------------------------------------------------------------------------------------------------

## A sphere of `segments` meridians and `rings` parallels between its poles: 2 * segments * rings triangles.
static func _globe(directions: PackedVector3Array, corners: PackedInt32Array, segments: int, rings: int) -> void:
	directions.append(Vector3.UP)
	for ring in rings:
		var phi := PI * float(ring + 1) / float(rings + 1)
		for segment in segments:
			var theta := TAU * (float(segment) + 0.5 * float(ring % 2)) / float(segments)
			directions.append(Vector3(sin(phi) * cos(theta), cos(phi), sin(phi) * sin(theta)))
	directions.append(Vector3.DOWN)
	var last := directions.size() - 1
	for segment in segments:
		var next := (segment + 1) % segments
		corners.append_array(PackedInt32Array([0, 1 + segment, 1 + next]))
		for ring in rings - 1:
			var a := 1 + ring * segments
			var b := a + segments
			var facing := segment if ring % 2 == 0 else next  # the vertex below that lies between `segment` and `next`
			var other := next if ring % 2 == 0 else segment
			corners.append_array(PackedInt32Array([a + segment, a + next, b + facing, a + other, b + segment, b + next]))
		var c := 1 + (rings - 1) * segments
		corners.append_array(PackedInt32Array([last, c + segment, c + next]))


## An icosahedron with each edge split in `frequency`, its vertices on the unit sphere: 20 * frequency² triangles.
static func _icosphere(directions: PackedVector3Array, corners: PackedInt32Array, frequency: int) -> void:
	var g := (1.0 + sqrt(5.0)) / 2.0
	var base := PackedVector3Array([
		Vector3(-1, g, 0), Vector3(1, g, 0), Vector3(-1, -g, 0), Vector3(1, -g, 0), Vector3(0, -1, g), Vector3(0, 1, g),
		Vector3(0, -1, -g), Vector3(0, 1, -g), Vector3(g, 0, -1), Vector3(g, 0, 1), Vector3(-g, 0, -1), Vector3(-g, 0, 1),
	])
	var faces := PackedInt32Array([
		0, 11, 5, 0, 5, 1, 0, 1, 7, 0, 7, 10, 0, 10, 11, 1, 5, 9, 5, 11, 4, 11, 10, 2, 10, 7, 6, 7, 1, 8,
		3, 9, 4, 3, 4, 2, 3, 2, 6, 3, 6, 8, 3, 8, 9, 4, 9, 5, 2, 4, 11, 6, 2, 10, 8, 6, 7, 9, 8, 1,
	])
	var known := {}
	for f in range(0, faces.size(), 3):
		var a := base[faces[f]]
		var b := base[faces[f + 1]]
		var c := base[faces[f + 2]]
		var rows: Array[PackedInt32Array] = []
		for i in frequency + 1:
			var row := PackedInt32Array()
			for j in i + 1:
				var point := a + (b - a) * (float(i - j) / float(frequency)) + (c - a) * (float(j) / float(frequency))
				var key := Vector3i((point * 1000.0).round())
				if not known.has(key):
					known[key] = directions.size()
					directions.append(point.normalized())
				row.append(known[key])
			rows.append(row)
		for i in frequency:
			for j in i + 1:
				corners.append_array(PackedInt32Array([rows[i][j], rows[i + 1][j], rows[i + 1][j + 1]]))
				if j < i:
					corners.append_array(PackedInt32Array([rows[i][j], rows[i + 1][j + 1], rows[i][j + 1]]))

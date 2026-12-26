class_name FoliageShapes
extends RefCounted
## The trees and shrubs of the presentation and VR looks (T-318): the species and variants of [TreeSpecies], with leaf clumps, trunks and
## branches in place of closed faceted crowns. The engineering look keeps [TreeModels].
##
## Every variant of every model is built from the same parts in the same order, so one list of triangles draws them all and the vertex
## texture alone tells them apart, as in [TreeModels]:
## - a trunk and [constant BRANCHES] branches;
## - a dark core well inside the crown, so the eye does not see through the whole tree;
## - [constant CLUMPS] flat cards with a leaf picture ([FoliagePictures]) whose outline has holes, strewn over the crown's surface;
## - one square that holds the far picture of the whole tree, drawn alone beyond the near distance.
## A part a variant has not lies at one point, which draws nothing.
##
## The shapes are made in the design frame of [TreeSpecies] and fitted to the unit model the backend's transform sizes.

const CLUMPS := 64
const BRANCHES := 4
const TRUNK_SIDES := 5
const CORE_SEGMENTS := 8
const CORE_RINGS := 3
## The core's share of the crown's own reach.
const CORE_SHARE := 0.58
## The cells of the leaf picture: a cluster of broad leaves, one of small leaves, a bough of a spruce, and a tuft of long needles.
const LEAF_BROAD := 0
const LEAF_SMALL := 1
const LEAF_BOUGH := 2
const LEAF_TUFT := 3
const LEAF_OF := {
	"lime": LEAF_BROAD, "oak": LEAF_BROAD, "maple": LEAF_BROAD, "birch": LEAF_SMALL, "poplar": LEAF_SMALL, "spruce": LEAF_BOUGH,
	"fir": LEAF_BOUGH, "pine": LEAF_TUFT, "bush": LEAF_SMALL, "bramble": LEAF_BROAD, "hazel": LEAF_BROAD,
}
## Half a clump's size, as a share of the crown's radius.
const CLUMP_SIZE := {
	"lime": 0.46, "oak": 0.44, "maple": 0.48, "birch": 0.5, "poplar": 0.8, "pine": 0.42, "bush": 0.5, "bramble": 0.48, "hazel": 0.42,
}
## The kinds of the texture's fourth normal number: bark, the core, and a clump, whose leaf cell is added.
const KIND_BARK := 0.0
const KIND_CORE := 1.0
const KIND_CLUMP := 2.0

static var _mutex := Mutex.new()
static var _packed: Dictionary = {}


## The parts of one variant as they are collected: places, normals, colours and kinds, one a vertex.
class Parts:
	var positions := PackedVector3Array()
	var normals := PackedVector3Array()
	var colours := PackedColorArray()
	var kinds := PackedFloat32Array()
	var uvs := PackedVector2Array()
	var indices := PackedInt32Array()

	func add(position: Vector3, normal: Vector3, colour: Color, kind: float, uv := Vector2.ZERO) -> int:
		positions.append(position)
		normals.append(normal)
		colours.append(colour)
		kinds.append(kind)
		uvs.append(uv)
		return positions.size() - 1


## The arrays of `model`, made once (any thread): `positions`, `normals`, `uvs` and `indices` of the mesh, the vertex `image` with two rows
## a variant, and `marks`, UV2 of the mesh: x is 1 for the square of the far picture.
static func packed_of(model: String) -> Dictionary:
	_mutex.lock()
	if not _packed.has(model):
		_packed[model] = _pack(model)
	var packed: Dictionary = _packed[model]
	_mutex.unlock()
	return packed


static func _pack(model: String) -> Dictionary:
	var variants: Array[Parts] = []
	for index in (TreeSpecies.VARIANTS[model] as Array).size():
		variants.append(parts_of(model, index))
	var width := variants[0].positions.size()
	var data := PackedFloat32Array()
	data.resize(width * variants.size() * 8)
	for index in variants.size():
		var parts := variants[index]
		for vertex in width:
			var at := (2 * index * width + vertex) * 4
			var place := parts.positions[vertex]
			var normal := parts.normals[vertex]
			var colour := parts.colours[vertex]
			data[at] = place.x
			data[at + 1] = place.y
			data[at + 2] = place.z
			data[at + 3] = float(roundi(colour.r * 255.0) + 256 * roundi(colour.g * 255.0) + 65536 * roundi(colour.b * 255.0))
			at += width * 4
			data[at] = normal.x
			data[at + 1] = normal.y
			data[at + 2] = normal.z
			data[at + 3] = parts.kinds[vertex]
	# The far picture's square: its corners are its UV, so it needs no row of the texture.
	var positions := variants[0].positions.duplicate()
	var normals := variants[0].normals.duplicate()
	var uvs := variants[0].uvs.duplicate()
	var indices := variants[0].indices.duplicate()
	var marks := PackedVector2Array()
	marks.resize(width)
	for corner: Vector2 in [Vector2(0, 1), Vector2(1, 1), Vector2(1, 0), Vector2(0, 0)]:
		positions.append(Vector3(corner.x - 0.5, 1.0 - corner.y, 0.0))
		normals.append(Vector3.UP)
		uvs.append(corner)
		marks.append(Vector2(1.0, 0.0))
	indices.append_array(PackedInt32Array([width, width + 2, width + 1, width, width + 3, width + 2]))
	return {
		"positions": positions, "normals": normals, "uvs": uvs, "marks": marks, "indices": indices,
		"image": Image.create_from_data(width, 2 * variants.size(), false, Image.FORMAT_RGBAF, data.to_byte_array()),
	}


## The number of triangles of one tree near the camera, the far square not counted.
static func near_triangles() -> int:
	return 6 * TRUNK_SIDES + 6 * BRANCHES + 2 * CORE_SEGMENTS * CORE_RINGS + 2 * CLUMPS


## Every part of variant `index` of `model`, in the unit model.
static func parts_of(model: String, index: int) -> Parts:
	var spec: Dictionary = TreeSpecies.VARIANTS[model][index]
	var species := String(spec["species"])
	var rng := RandomNumberGenerator.new()
	rng.seed = int(spec["seed"]) * 104729 + 7
	var parts := Parts.new()
	match species:
		"spruce", "fir":
			_conifer(parts, rng, spec)
		"pine":
			_pine(parts, rng, spec)
		"bush", "bramble", "hazel":
			_shrub(parts, rng, spec)
		_:
			_broadleaf(parts, rng, spec)
	_fit(parts, float(spec["width"]))
	return parts


# --- the species --------------------------------------------------------------------------------------------------------------------

static func _broadleaf(parts: Parts, rng: RandomNumberGenerator, spec: Dictionary) -> void:
	var species := String(spec["species"])
	var base := float(spec["base"])
	var reach := TreeSpecies.CROWN_RATIO * float(spec["width"])
	var centre := Vector3(0.0, lerpf(base, 1.0, 0.5 if species != "maple" else 0.42), 0.0)
	var lumps := TreeSpecies._lumps(spec)
	_trunk(parts, rng, species, lerpf(base, 1.0, 0.45), 0.02 if species != "poplar" else 0.004)
	var turn := rng.randf_range(0.0, TAU)
	for k in BRANCHES:
		var angle := turn + TAU * (float(k) + rng.randf_range(-0.2, 0.2)) / BRANCHES
		var from := Vector3(0.0, base + 0.02 + 0.045 * k, 0.0)
		var tip := Vector3(cos(angle) * 0.62 * reach, from.y + rng.randf_range(0.16, 0.26), sin(angle) * 0.62 * reach)
		_branch(parts, from, tip, 0.5 * float(TreeSpecies.TRUNK_RADII[species]), TreeSpecies.BARKS[species], species != "poplar")
	_crown(parts, rng, species, lumps, centre, reach)


static func _shrub(parts: Parts, rng: RandomNumberGenerator, spec: Dictionary) -> void:
	var species := String(spec["species"])
	var reach := TreeSpecies.CROWN_RATIO * float(spec["width"])
	var hazel := species == "hazel"
	_trunk(parts, rng, "oak", 0.0, 0.0)
	var turn := rng.randf_range(0.0, TAU)
	for k in BRANCHES:
		var angle := turn + TAU * (float(k) + rng.randf_range(-0.2, 0.2)) / BRANCHES
		var tip := Vector3(cos(angle) * 0.7 * reach, 0.62, sin(angle) * 0.7 * reach)
		_branch(parts, Vector3(0.0, -0.02, 0.0), tip, 0.016, TreeSpecies.BARKS["maple"], hazel)
	_crown(parts, rng, species, TreeSpecies._bush_lumps(spec), Vector3(0.0, 0.5 if hazel else 0.34, 0.0), reach)


## The core and the clumps round the outline of `lumps`, seen from `centre`.
static func _crown(parts: Parts, rng: RandomNumberGenerator, species: String, lumps: Array, centre: Vector3, reach: float) -> void:
	var half := TreeSpecies._half_extents(lumps)
	var tint: Color = TreeSpecies.LEAF_TINTS[species]
	_core(parts, tint, func(direction: Vector3) -> Vector3:
		var d := (direction * half).normalized()
		var at := centre + d * TreeSpecies._exit(lumps, centre, d) * CORE_SHARE * (1.0 - (0.3 if direction.y > 0.0 else 0.5) * absf(direction.y))  # blunt: no tip shows
		return Vector3(at.x, maxf(at.y, 0.0), at.z))
	var size := reach * float(CLUMP_SIZE[species])
	var low := centre.y - half.y
	for k in CLUMPS:
		var direction := _spread(k, CLUMPS, rng)
		var d := (direction * half).normalized()
		var depth := rng.randf_range(0.66, 0.96)
		var at := centre + d * TreeSpecies._exit(lumps, centre, d) * depth
		var clump := size * rng.randf_range(0.8, 1.2)
		at.y = maxf(at.y, 0.45 * clump)
		var facing := (d + 0.75 * Vector3(rng.randf_range(-1, 1), rng.randf_range(-0.7, 1), rng.randf_range(-1, 1))).normalized()
		var up := clampf((at.y - low) / (2.0 * half.y), 0.0, 1.0)
		var shade := lerpf(0.58, 1.12, up) * lerpf(0.74, 1.12, (depth - 0.66) / 0.3) * rng.randf_range(0.88, 1.12)
		var outward := (d / half * half.x + Vector3(0.0, 0.3, 0.0)).normalized()
		_card(parts, at, facing, Vector3.UP, Vector2(clump, clump), outward, _leaf(tint, shade), int(LEAF_OF[species]), rng.randf_range(0.0, TAU))


## A spruce or a fir: boughs hanging like shingles round a dark cone, the lower ones long and drooping.
static func _conifer(parts: Parts, rng: RandomNumberGenerator, spec: Dictionary) -> void:
	var species := String(spec["species"])
	var base := float(spec["base"])
	var reach := TreeSpecies.CROWN_RATIO * float(spec["width"])
	var tint: Color = TreeSpecies.LEAF_TINTS[species]
	var power := 0.92 if species == "spruce" else 0.75
	_trunk(parts, rng, species, 0.94, 0.0)
	for k in BRANCHES:  # a few bare twigs under the crown
		var angle := TAU * float(k) / BRANCHES + rng.randf_range(-0.4, 0.4)
		var from := Vector3(0.0, base * rng.randf_range(0.6, 0.95), 0.0)
		_branch(parts, from, from + Vector3(cos(angle), 0.1, sin(angle)) * 0.4 * reach, 0.004, TreeSpecies.BARKS[species], base > 0.12)
	_core(parts, tint, func(direction: Vector3) -> Vector3:
		var t := clampf(0.5 + 0.5 * direction.y, 0.0, 1.0)
		var across := Vector2(direction.x, direction.z).normalized() if t > 0.0 and t < 1.0 else Vector2.ZERO
		var r := reach * 0.55 * pow(1.0 - t, power) * (1.0 if t > 0.0 else 0.0)
		return Vector3(across.x * r, lerpf(base + 0.02, 0.97, t), across.y * r))
	# The tiers thin out upwards: their clumps are dealt by the ring each has to close.
	var tiers := 11
	var weights := PackedFloat32Array()
	var total := 0.0
	for tier in tiers:
		var weight := 0.35 + pow(1.0 - float(tier) / float(tiers), power)
		weights.append(weight)
		total += weight
	var left := CLUMPS
	for tier in tiers:
		var count := left if tier == tiers - 1 else clampi(roundi(CLUMPS * weights[tier] / total), 3, left - 3 * (tiers - 1 - tier))
		left -= count
		var t := float(tier) / float(tiers)
		var radius := reach * pow(1.0 - t, power)
		var turn := rng.randf_range(0.0, TAU)
		var drop := (0.62 if species == "spruce" else 0.3) * radius
		for k in count:
			var angle := turn + TAU * (float(k) + rng.randf_range(-0.18, 0.18)) / float(count)
			var out := Vector3(cos(angle), 0.0, sin(angle))
			var length := radius * rng.randf_range(0.82, 1.08) + 0.012
			var y := lerpf(base, 1.0, t + 0.6 / float(tiers))
			var inner := out * 0.1 * length + Vector3(0.0, y + 0.3 * drop + 0.014, 0.0)
			var outer := out * length + Vector3(0.0, maxf(y - 0.7 * drop, 0.01), 0.0)
			var across := Vector3(-sin(angle), 0.0, cos(angle))
			var along := (outer - inner).normalized()
			var facing := across.cross(along)
			facing = facing if facing.dot(out + Vector3.UP) > 0.0 else -facing
			facing = facing.rotated(along, rng.randf_range(-0.3, 0.3))
			var half := Vector2(maxf(0.62 * length, 0.016), 0.5 * (outer - inner).length())
			var shade := lerpf(0.72, 1.12, t) * rng.randf_range(0.86, 1.14)
			_card(parts, 0.5 * (inner + outer), facing, inner - outer, half, (out + Vector3(0.0, 0.55, 0.0)).normalized(), _leaf(tint, shade), LEAF_BOUGH, 0.0)


## A pine: a tall bare stem, rust-coloured above, and clouds of needles on a few bent branches.
static func _pine(parts: Parts, rng: RandomNumberGenerator, spec: Dictionary) -> void:
	var base := float(spec["base"])
	var reach := TreeSpecies.CROWN_RATIO * float(spec["width"])
	var tint: Color = TreeSpecies.LEAF_TINTS["pine"]
	_trunk(parts, rng, "pine", lerpf(base, 1.0, 0.75), 0.02)
	var clouds: Array = [[Vector3(0.05 * reach, 0.9, 0.0), Vector3(0.52 * reach, 0.09, 0.5 * reach)]]
	var turn := rng.randf_range(0.0, TAU)
	for k in BRANCHES:
		var angle := turn + TAU * (float(k) + rng.randf_range(-0.15, 0.15)) / BRANCHES
		var out := reach * rng.randf_range(0.5, 0.62)
		var y := lerpf(base + 0.06, 0.85, float(k) / 3.4)
		var at := Vector3(cos(angle) * out, y, sin(angle) * out)
		clouds.append([at, Vector3(0.46 * reach, 0.07, 0.46 * reach)])
		_branch(parts, Vector3(0.0, y - 0.1, 0.0), at, 0.01, TreeSpecies.PINE_UPPER_BARK, true)
	_core(parts, tint, func(direction: Vector3) -> Vector3:
		return Vector3(0.05 * reach, 0.5 * (base + 1.0) + 0.04, 0.0) + direction * Vector3(0.42 * reach, 0.24 * (1.0 - base), 0.42 * reach))
	for k in CLUMPS:
		var cloud: Array = clouds[k % clouds.size()]
		var radii: Vector3 = cloud[1]
		var d := _spread(k / clouds.size(), CLUMPS / clouds.size() + 1, rng)
		var at := (cloud[0] as Vector3) + d * radii * 0.85
		var clump := reach * float(CLUMP_SIZE["pine"]) * rng.randf_range(0.8, 1.15)
		var facing := (d + 0.8 * Vector3(rng.randf_range(-1, 1), rng.randf_range(-0.3, 1), rng.randf_range(-1, 1))).normalized()
		var shade := lerpf(0.62, 1.12, 0.5 + 0.5 * d.y) * rng.randf_range(0.88, 1.12)
		var outward := (d + 0.4 * Vector3(at.x, 0.0, at.z) / reach + Vector3(0.0, 0.4, 0.0)).normalized()
		_card(parts, at, facing, Vector3.UP, Vector2(clump, 0.62 * clump), outward, _leaf(tint, shade), LEAF_TUFT, rng.randf_range(-0.4, 0.4))


# --- the parts ----------------------------------------------------------------------------------------------------------------------

## Direction `k` of `count` spread evenly over the sphere (a golden-angle spiral), a little jittered.
static func _spread(k: int, count: int, rng: RandomNumberGenerator) -> Vector3:
	var y := 1.0 - 2.0 * (float(k) + 0.5) / float(count)
	var r := sqrt(maxf(1.0 - y * y, 0.0))
	var angle := float(k) * 2.399963
	var jitter := Vector3(rng.randf_range(-1, 1), rng.randf_range(-1, 1), rng.randf_range(-1, 1)) * 0.16
	return (Vector3(cos(angle) * r, y, sin(angle) * r) + jitter).normalized()


## A trunk of three lengths that lean and taper, with a flare at its foot; a `top` of 0 draws none.
static func _trunk(parts: Parts, rng: RandomNumberGenerator, species: String, top: float, bend: float) -> void:
	var radius: float = TreeSpecies.TRUNK_RADII[species] if top > 0.0 else 0.0
	var bark: Color = (TreeSpecies.BARKS[species] as Color).srgb_to_linear()
	var lean := Vector3(rng.randf_range(-1, 1), 0.0, rng.randf_range(-1, 1)).normalized() * bend
	var rings: Array = [[0.0, 1.5, 0.0], [0.05, 1.02, 0.1], [0.5, 0.8, 1.0], [1.0, 0.34, 0.2]]
	var before := PackedInt32Array()
	for ring: Array in rings:
		var now := PackedInt32Array()
		var height := float(ring[0]) * top
		for side in TRUNK_SIDES:
			var angle := TAU * float(side) / TRUNK_SIDES
			var outward := Vector3(cos(angle), 0.0, sin(angle))
			var colour := bark
			if species == "pine" and height > 0.3:
				colour = TreeSpecies.PINE_UPPER_BARK.srgb_to_linear()
			elif species == "birch" and height == 0.0:
				colour = TreeSpecies.BIRCH_BAND.srgb_to_linear()
			now.append(parts.add(outward * radius * float(ring[1]) + lean * float(ring[2]) + Vector3(0.0, height, 0.0), outward, colour, KIND_BARK))
		if not before.is_empty():
			for side in TRUNK_SIDES:
				var next := (side + 1) % TRUNK_SIDES
				parts.indices.append_array(PackedInt32Array([before[side], now[side], now[next], before[side], now[next], before[next]]))
		before = now


## A three-sided branch from `from` to `to`, drawn out to a blunt tip.
static func _branch(parts: Parts, from: Vector3, to: Vector3, radius: float, bark: Color, shown: bool) -> void:
	var along := (to - from).normalized()
	var side := along.cross(Vector3.UP).normalized()
	var up := side.cross(along)
	var rows: Array[PackedInt32Array] = []
	for row: Array in [[from, radius], [to, 0.35 * radius]]:
		var ring := PackedInt32Array()
		for k in 3:
			var angle := TAU * float(k) / 3.0
			var normal := side * cos(angle) + up * sin(angle)
			ring.append(parts.add((row[0] as Vector3) + normal * float(row[1]) if shown else from, normal, bark.srgb_to_linear(), KIND_BARK))
		rows.append(ring)
	for k in 3:
		var next := (k + 1) % 3
		parts.indices.append_array(PackedInt32Array([rows[0][k], rows[1][k], rows[1][next], rows[0][k], rows[1][next], rows[0][next]]))


## The dark body inside the crown: a globe whose vertex in each direction lies where `place` says.
static func _core(parts: Parts, tint: Color, place: Callable) -> void:
	var directions := PackedVector3Array()
	var corners := PackedInt32Array()
	TreeSpecies._globe(directions, corners, CORE_SEGMENTS, CORE_RINGS)
	var first := parts.positions.size()
	for index in directions.size():
		# The core wears the thick of the leaves' picture, to and fro from one vertex to the next, so its leaves are the clumps' own size.
		var direction := directions[index]
		var uv := Vector2(0.18 if (index - 1) % CORE_SEGMENTS % 2 == 0 else 0.82, 0.18 if (index - 1) / CORE_SEGMENTS % 2 == 0 else 0.82)
		if index == 0 or index == directions.size() - 1:
			uv = Vector2(0.5, 0.82)
		parts.add(place.call(direction), (direction + Vector3(0.0, 0.3, 0.0)).normalized(), _leaf(tint, 0.54 + 0.14 * direction.y), KIND_CORE, uv)
	for corner in corners:
		parts.indices.append(first + corner)


## A clump: a card at `at` facing `facing`, its picture's top towards `top`, turned by `turn` in its plane; lit as the crown's round,
## `outward`.
static func _card(
	parts: Parts, at: Vector3, facing: Vector3, top: Vector3, half: Vector2, outward: Vector3, colour: Color, cell: int, turn: float
) -> void:
	var up := (top - facing * top.dot(facing))
	up = up.normalized() if up.length() > 0.01 else facing.cross(Vector3.RIGHT).normalized()
	up = up.rotated(facing, turn)
	var right := up.cross(facing).normalized()
	var first := parts.positions.size()
	for corner: Vector2 in [Vector2(0, 1), Vector2(1, 1), Vector2(1, 0), Vector2(0, 0)]:
		var place := at + right * (2.0 * corner.x - 1.0) * half.x + up * (1.0 - 2.0 * corner.y) * half.y
		# Each corner leans its light a little its own way, so a clump is not one flat tone.
		var normal := (outward + 0.35 * (right * (2.0 * corner.x - 1.0) + up * (1.0 - 2.0 * corner.y))).normalized()
		parts.add(place, normal, colour, KIND_CLUMP + float(cell), corner)
	parts.indices.append_array(PackedInt32Array([first, first + 2, first + 1, first, first + 3, first + 2]))


## Fits the parts to the unit model: the foot at 0, the top at 1, the farthest leaf `width` from the axis.
static func _fit(parts: Parts, width: float) -> void:
	var top := 0.0
	var radius := 0.0
	for vertex in parts.positions.size():
		var place := parts.positions[vertex]
		top = maxf(top, place.y)
		radius = maxf(radius, Vector2(place.x, place.z).length())
	var scale := Vector3(width / radius, 1.0 / top, width / radius)
	for vertex in parts.positions.size():
		parts.positions[vertex] *= scale
		parts.normals[vertex] = (parts.normals[vertex] / scale).normalized()


static func _leaf(tint: Color, shade: float) -> Color:
	return Color(clampf(0.5 * tint.r * shade, 0.0, 1.0), clampf(0.5 * tint.g * shade, 0.0, 1.0), clampf(0.5 * tint.b * shade, 0.0, 1.0))

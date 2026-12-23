class_name TreeModels
extends RefCounted
## The instance models of the vegetation layer (T-155, Part B; T-277): the broadleaf trees, the conifers and the shrubs, each in several
## variants of several species ([TreeSpecies] shapes them).
##
## Each is a unit model, 1 m tall within 1 m of its axis, so the transform the backend sends carries the tree's own size: its y column is
## the height and its x and z columns the crown radius. The client never sizes a tree. A slender species fills less than the crown
## radius. Its faces point outward, wound clockwise seen from outside, as Godot draws them.
##
## The variants (T-277). A tree's variant comes from a hash of its place in the tile ([method choice_of]), so it keeps its shape between
## runs and whichever other trees the tile holds. The renderer draws one mesh for every tree of a `MultiMesh`, so the variants of a model
## share one: [method mesh_of] holds the triangles, padded to the largest variant's, and the tree shader reads each vertex's place,
## normal and colour from [method texture_of], in the rows of the instance's variant (see [ContextMaterials]). So the species cost no
## draw call.
##
## The levels (T-277). The mesh holds three: at most [constant MAX_TRIANGLES] triangles near, [constant MAX_MIDDLE_TRIANGLES] beyond
## [constant MIDDLE_FROM_M] and [constant MAX_FAR_TRIANGLES] beyond [constant FAR_FROM_M]. They are the surface's detail levels, with
## edge lengths so far apart that a node's `lod_bias` alone picks one ([method bias_of]): [ContextTile] sets it from the distance of the
## node's own trees, which the engine's own choice, made for the whole cell, overestimates near a cell's middle.

const MAX_TRIANGLES := 220
const MAX_MIDDLE_TRIANGLES := 60
const MAX_FAR_TRIANGLES := 24
## The distances from which a cell's nearest tree is drawn in the middle and in the far level, in metres.
const MIDDLE_FROM_M := 120.0
const FAR_FROM_M := 500.0
const MODEL_BROADLEAF := "tree_broadleaf"
const MODEL_CONIFER := "tree_conifer"
const MODEL_SHRUB := "shrub"
## The proxies of the first variants, which the picks test: a broadleaf's trunk and the ellipsoid of its crown (its foot at y 0.24, its
## top at y 1.0), a conifer's cone, and a shrub's ellipsoid.
const TRUNK_RADIUS_M := 0.08
const TRUNK_TOP_M := 0.45
const BROADLEAF_CENTRE := Vector3(0.0, 0.62, 0.0)
const BROADLEAF_RADII := Vector3(1.0, 0.38, 1.0)
const SHRUB_CENTRE := Vector3(0.0, 0.5, 0.0)
const SHRUB_RADII := Vector3(1.0, 0.5, 1.0)
const CONE_BASE_Y_M := 0.2
const CONE_APEX_Y_M := 1.0
const CONE_BASE_RADIUS_M := 1.0
## The edge lengths of the middle and the far level, and the biases that pick each level at any distance and window size: powers
## of two, which a node's float32 property keeps as they are.
const _LEVEL_EDGES: Array[float] = [1.0e-6, 1.0e6]
const _LEVEL_BIASES: Array[float] = [8796093022208.0, 1.0, 1.0 / 8796093022208.0]
## The steps of [method choice_of]: a power of two, so a choice is exact in float32 and the shader's index is the client's.
const _CHOICES := 4096

static var _packed: Dictionary = {}  # model -> the packed arrays (see [method _pack])
static var _mutex := Mutex.new()
static var _cache: Dictionary = {}
static var _textures: Dictionary = {}


## The number of variants of `model`; 0 for an unknown one.
static func variant_count(model: String) -> int:
	return (TreeSpecies.VARIANTS.get(model, []) as Array).size()


## A tree's choice at `x`, `z` in its tile, in [0, 1): a hash of its place on a 1/8 m grid. The shader takes the variant from it, and
## [method tone_of] the colour, so both belong to the tree's place alone.
static func choice_of(x: float, z: float) -> float:
	return float(_hash(x, z) % _CHOICES) / float(_CHOICES)


## The colour value of the tree at `x`, `z`, in [0, 1): other bits of the same hash.
static func tone_of(x: float, z: float) -> float:
	return float((_hash(x, z) / _CHOICES) % _CHOICES) / float(_CHOICES)


## The variant a `choice` names, of `count`: the shader's `int(choice * float(count))`.
static func variant_of(choice: float, count: int) -> int:
	return int(choice * float(count))


static func _hash(x: float, z: float) -> int:
	var h := (floori(x * 8.0) * 73856093) ^ (floori(z * 8.0) * 19349663)
	h &= 0xffffffff
	h = ((h ^ (h >> 15)) * 0x2c1b3c6d) & 0xffffffff
	h = ((h ^ (h >> 12)) * 0x297a2d39) & 0xffffffff
	return h ^ (h >> 15)


## The level a tree is drawn at `distance_m` from the camera.
static func level_at(distance_m: float) -> int:
	return 0 if distance_m < MIDDLE_FROM_M else (1 if distance_m < FAR_FROM_M else 2)


## The `lod_bias` that draws a node at `level`.
static func bias_of(level: int) -> float:
	return _LEVEL_BIASES[level]


## Makes the arrays of `model` (any thread): [ContextTile] calls it on its worker, so the tile's install only makes the resources.
static func prepare(model: String) -> void:
	if variant_count(model) > 0:
		_packed_of(model)


## The mesh of `model`, made on first use and kept, or null for a model with no mesh. Main thread only.
static func mesh_of(model: String) -> ArrayMesh:
	if _cache.has(model):
		return _cache[model]
	if variant_count(model) == 0:
		return null
	var packed := _packed_of(model)
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = packed["positions"]
	arrays[Mesh.ARRAY_NORMAL] = packed["normals"]
	arrays[Mesh.ARRAY_INDEX] = packed["indices"][0]
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(
		Mesh.PRIMITIVE_TRIANGLES, arrays, [], {_LEVEL_EDGES[0]: packed["indices"][1], _LEVEL_EDGES[1]: packed["indices"][2]}
	)
	mesh.custom_aabb = AABB(Vector3(-1.0, 0.0, -1.0), Vector3(2.0, 1.0, 2.0))
	_cache[model] = mesh
	return mesh


## The vertex texture of `model` the tree shader reads, or null for a model with no mesh: one column a vertex and two rows a variant,
## the place with the colour (three bytes in one whole number), then the normal with the share of leaf. Main thread only.
static func texture_of(model: String) -> ImageTexture:
	if _textures.has(model):
		return _textures[model]
	if variant_count(model) == 0:
		return null
	_textures[model] = ImageTexture.create_from_image(_packed_of(model)["image"])
	return _textures[model]


static func _packed_of(model: String) -> Dictionary:
	_mutex.lock()
	if not _packed.has(model):
		_packed[model] = _pack(model)
	var packed: Dictionary = _packed[model]
	_mutex.unlock()
	return packed


## The arrays of `model`: `positions` and `normals` of the first variant, `indices` (three lists, one a level) and the `image` of every
## variant. The triangles name their vertices once for every instance, so variants built the same way share a block of vertices and its
## triangles, and a variant's vertices in another block all lie at one point, which draws nothing.
static func _pack(model: String) -> Dictionary:
	var count := variant_count(model)
	var variants: Array = []
	for index in count:
		variants.append(TreeSpecies.levels_of(model, index))
	var indices: Array[PackedInt32Array] = []
	var width := 0
	var starts: Array = []  # by level, then variant: the first column of its block
	for level in TreeSpecies.LEVELS:
		var list := PackedInt32Array()
		var blocks: Array = []  # [the shape's own indices, the block's first column]
		var of_variant := PackedInt32Array()
		for index in count:
			var shape: TreeSpecies.Shape = variants[index][level]
			var start := -1
			for block: Array in blocks:
				if block[0] == shape.indices:
					start = block[1]
			if start < 0:
				start = width
				blocks.append([shape.indices, start])
				for vertex in shape.indices:
					list.append(start + vertex)
				width += shape.positions.size()
			of_variant.append(start)
		indices.append(list)
		starts.append(of_variant)
	var data := PackedFloat32Array()
	data.resize(width * count * 2 * 4)
	var positions := PackedVector3Array()
	var normals := PackedVector3Array()
	positions.resize(width)
	normals.resize(width)
	normals.fill(Vector3.UP)
	for index in count:
		for level in TreeSpecies.LEVELS:
			var shape: TreeSpecies.Shape = variants[index][level]
			for vertex in shape.positions.size():
				var column: int = starts[level][index] + vertex
				var place := shape.positions[vertex]
				var normal := shape.normals[vertex]
				var colour := shape.colours[vertex]
				var at := (2 * index * width + column) * 4
				data[at] = place.x
				data[at + 1] = place.y
				data[at + 2] = place.z
				data[at + 3] = float(roundi(colour.r * 255.0) + 256 * roundi(colour.g * 255.0) + 65536 * roundi(colour.b * 255.0))
				at += width * 4
				data[at] = normal.x
				data[at + 1] = normal.y
				data[at + 2] = normal.z
				data[at + 3] = shape.leaf[vertex]
				if index == 0:
					positions[column] = place
					normals[column] = normal
	var image := Image.create_from_data(width, 2 * count, false, Image.FORMAT_RGBAF, data.to_byte_array())
	return {"positions": positions, "normals": normals, "indices": indices, "image": image}


## The proxy shape of variant `index` of `model`: its crown as an ellipsoid (`centre`, `radii`) or a cone (`base_y`, `radius`), and its
## trunk (`trunk_radius`, 0 for none, and `trunk_top`). The first variants keep the constants above.
static func proxy_of(model: String, index: int) -> Dictionary:
	var spec: Dictionary = TreeSpecies.VARIANTS[model][index]
	var width := float(spec["width"])
	var base := float(spec["base"])
	if model == MODEL_SHRUB:
		return {"centre": SHRUB_CENTRE, "radii": Vector3(width, SHRUB_RADII.y, width), "trunk_radius": 0.0, "trunk_top": 0.0}
	var trunk := TRUNK_RADIUS_M if index == 0 else float(TreeSpecies.TRUNK_RADII[spec["species"]]) / TreeSpecies.CROWN_RATIO
	if model == MODEL_CONIFER and spec.has("skirts"):
		return {"base_y": base, "radius": width, "trunk_radius": trunk, "trunk_top": base + 0.25}
	return {
		"centre": Vector3(0.0, 0.5 * (1.0 + base), 0.0), "radii": Vector3(width, 0.5 * (1.0 - base), width),
		"trunk_radius": trunk, "trunk_top": base + 0.21,
	}


## The distance `t >= 0` at which the ray `from` + `t * direction` meets the drawn shape of variant `index` of a `model` in its unit model
## space, or INF. The shape is the variant's proxies ([method proxy_of]): the ellipsoid of a crown or a shrub, or a conifer's cone (its
## side and its base cap), and the trunk. A start inside any proxy, trunk included, gives no hit at all: the camera inside a crown or a
## trunk does not select that tree (F3), even when the ray would leave the trunk's wall ahead. A start outside every proxy takes the
## nearest proxy it meets. The pick maps the ray into the instance's unit space with the inverse of its transform, which keeps `t`.
static func proxy_hit(model: String, from: Vector3, direction: Vector3, index := 0) -> float:
	if index >= variant_count(model):
		return INF
	var proxy := proxy_of(model, index)
	var trunk_radius: float = proxy["trunk_radius"]
	var trunk_top: float = proxy["trunk_top"]
	if trunk_radius > 0.0 and _inside_tube(from, trunk_radius, trunk_top):
		return INF
	var trunk := _tube_hit(from, direction, trunk_radius, trunk_top) if trunk_radius > 0.0 else INF
	if proxy.has("radii"):
		if _inside_ellipsoid(from, proxy["centre"], proxy["radii"]):
			return INF
		return minf(_ellipsoid_hit(from, direction, proxy["centre"], proxy["radii"]), trunk)
	if _inside_cone(from, proxy["base_y"], CONE_APEX_Y_M, proxy["radius"]):
		return INF
	return minf(_cone_hit(from, direction, proxy["base_y"], CONE_APEX_Y_M, proxy["radius"]), trunk)


static func _inside_ellipsoid(from: Vector3, centre: Vector3, radii: Vector3) -> bool:
	var o := _scaled(from - centre, radii)
	return o.dot(o) <= 1.0


static func _inside_tube(from: Vector3, radius: float, top: float) -> bool:
	return from.x * from.x + from.z * from.z <= radius * radius and from.y >= 0.0 and from.y <= top


static func _inside_cone(from: Vector3, base_y: float, apex_y: float, base_radius: float) -> bool:
	var k := base_radius / (apex_y - base_y)
	return Vector2(from.x, from.z).length() <= k * (apex_y - from.y) and from.y >= base_y and from.y <= apex_y


## The nearest `t >= 0` at which the ray meets the ellipsoid of `centre` and `radii`, or INF; a ray starting inside it meets it at no hit.
static func _ellipsoid_hit(from: Vector3, direction: Vector3, centre: Vector3, radii: Vector3) -> float:
	if _inside_ellipsoid(from, centre, radii):
		return INF
	var o := _scaled(from - centre, radii)
	var d := _scaled(direction, radii)
	# The quadratic is solved from the ray's point nearest the centre, so its terms stay small for a ray that starts far away.
	var a := d.dot(d)
	var nearest := -o.dot(d) / a
	var p := o + nearest * d
	for t: float in _quadratic_roots(a, 2.0 * p.dot(d), p.dot(p) - 1.0):
		if nearest + t >= 0.0:
			return nearest + t
	return INF


## The nearest `t >= 0` at which the ray meets the wall of a tube on the axis x = z = 0 from y = 0 to `top`, or INF. The tube has no caps:
## the drawn trunk is open at the ground and covered by the crown at its top. A ray starting inside the tube meets it at no hit.
static func _tube_hit(from: Vector3, direction: Vector3, radius: float, top: float) -> float:
	if _inside_tube(from, radius, top):
		return INF
	var a := direction.x * direction.x + direction.z * direction.z
	if a < 1e-12:
		return INF
	var nearest := -(from.x * direction.x + from.z * direction.z) / a
	var px := from.x + nearest * direction.x
	var pz := from.z + nearest * direction.z
	for t: float in _quadratic_roots(a, 2.0 * (px * direction.x + pz * direction.z), px * px + pz * pz - radius * radius):
		var s := nearest + t
		var y := from.y + s * direction.y
		if s >= 0.0 and y >= 0.0 and y <= top:
			return s
	return INF


## The nearest `t >= 0` at which the ray meets a cone's side or its base cap, or INF. The cone has radius k * (apex - y) at height y,
## with k = base radius / height, and spans base_y to apex_y. A ray starting inside it meets it at no hit.
static func _cone_hit(from: Vector3, direction: Vector3, base_y: float, apex_y: float, base_radius: float) -> float:
	if _inside_cone(from, base_y, apex_y, base_radius):
		return INF
	var k := base_radius / (apex_y - base_y)
	var best := INF
	if direction.y != 0.0:
		var t_base := (base_y - from.y) / direction.y
		var across := Vector2(from.x + t_base * direction.x, from.z + t_base * direction.z)
		if t_base >= 0.0 and across.length() <= base_radius:
			best = t_base
	# On the side, x^2 + z^2 = k^2 (apex - y)^2 with y = from.y + t * direction.y: a quadratic in t, solved from the ray's point nearest the
	# base centre (its terms stay small for a ray that starts far away); `nearest` is added back to each root.
	var nearest := -(from - Vector3(0.0, base_y, 0.0)).dot(direction) / direction.dot(direction)
	var p := from + nearest * direction
	var e := apex_y - p.y
	var f := -direction.y
	var a := direction.x * direction.x + direction.z * direction.z - k * k * f * f
	var b := 2.0 * (p.x * direction.x + p.z * direction.z) - 2.0 * k * k * e * f
	var c := p.x * p.x + p.z * p.z - k * k * e * e
	for root: float in _quadratic_roots(a, b, c):
		var t := nearest + root
		var y := from.y + t * direction.y
		if t >= 0.0 and t < best and y >= base_y and y <= apex_y:
			best = t
	return best


## The real roots of a t^2 + b t + c = 0, in order of the formula's sign (not sorted for a negative a). A linear equation gives one root.
static func _quadratic_roots(a: float, b: float, c: float) -> PackedFloat64Array:
	var roots := PackedFloat64Array()
	if absf(a) < 1e-12:
		if absf(b) > 1e-12:
			roots.append(-c / b)
		return roots
	var discriminant := b * b - 4.0 * a * c
	if discriminant < 0.0:
		return roots
	var root := sqrt(discriminant)
	roots.append((-b - root) / (2.0 * a))
	roots.append((-b + root) / (2.0 * a))
	return roots


static func _scaled(v: Vector3, radii: Vector3) -> Vector3:
	return Vector3(v.x / radii.x, v.y / radii.y, v.z / radii.z)

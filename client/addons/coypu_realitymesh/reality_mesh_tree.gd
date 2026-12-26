class_name RealityMeshTree
extends RefCounted
## The tree of one mesh's display tiles (T-319, `realitymesh.tiles`) and the choice of the tiles a view needs. A tile is drawn instead of those
## below it, so the tiles drawn cover the mesh once: a cut through the tree, coarse far away and fine near the eye.
##
## [method choose] and [method cover] are pure, so a test gives them a view and a set of loaded tiles of its own; the choice runs on a worker
## thread. It starts with the top tile of every tree and replaces the tile whose fault is largest on the screen by those below it, until every
## fault is under [constant FINEST_PX] or the budget is used.

## The largest fault that is left, in pixels: how far a vertex may be from its place, or how large a pixel of a tile's picture is.
const FINEST_PX := 1.5

var id := ""
var key := ""
var count := 0
var origins := PackedFloat64Array()
var boxes := PackedFloat32Array()
var steps := PackedFloat32Array()
var triangles := PackedInt32Array()
var pixels := PackedInt32Array()
var parents := PackedInt32Array()
## The tiles below tile i are `below[first_below[i]]` to `below[first_below[i + 1] - 1]`.
var first_below := PackedInt32Array()
var below := PackedInt32Array()
var depths := PackedInt32Array()


## The tree of a `realitymesh.tiles` reply, or null for a reply whose arrays do not agree.
static func of(result: Dictionary, blobs: Dictionary) -> RealityMeshTree:
	var tree := RealityMeshTree.new()
	tree.id = String(result.get("mesh_id", ""))
	tree.key = String(result.get("key", ""))
	tree.count = int(result.get("tiles", 0))
	tree.origins = blobs.get("origins", PackedFloat64Array())
	tree.boxes = blobs.get("boxes", PackedFloat32Array())
	tree.steps = blobs.get("steps", PackedFloat32Array())
	tree.triangles = blobs.get("triangles", PackedInt32Array())
	tree.pixels = blobs.get("pixels", PackedInt32Array())
	tree.parents = blobs.get("parents", PackedInt32Array())
	var n := tree.count
	if n <= 0 or tree.origins.size() != 3 * n or tree.boxes.size() != 6 * n or tree.steps.size() != n or tree.triangles.size() != n \
			or tree.pixels.size() != n or tree.parents.size() != n or tree.parents[0] != -1:
		return null
	for i in range(1, n):
		if tree.parents[i] < 0 or tree.parents[i] >= i:
			return null
	tree._link()
	return tree


func _link() -> void:
	first_below.resize(count + 1)
	first_below.fill(0)
	for i in range(1, count):
		first_below[parents[i] + 1] += 1
	for i in count:
		first_below[i + 1] += first_below[i]
	var next := first_below.duplicate()
	below.resize(first_below[count])
	depths.resize(count)
	depths[0] = 0
	for i in range(1, count):
		depths[i] = depths[parents[i]] + 1
		below[next[parents[i]]] = i
		next[parents[i]] += 1


## The origin of tile `index`, base-relative, float64.
func origin_of(index: int) -> PackedFloat64Array:
	return origins.slice(3 * index, 3 * index + 3)


## The base-relative bounds of tile `index` and of every tile below it.
func box(index: int) -> AABB:
	var i := 6 * index
	var low := Vector3(boxes[i], boxes[i + 1], boxes[i + 2])
	var at := Vector3(origins[3 * index], origins[3 * index + 1], origins[3 * index + 2])
	return AABB(at + low, Vector3(boxes[i + 3], boxes[i + 4], boxes[i + 5]) - low)


## How coarse tile `index` is, in metres: its vertices' largest move or the size of its picture's pixels; 0 for a tile of the mesh itself.
func fault(index: int) -> float:
	if steps[index] <= 0.0:
		return 0.0
	var size := box(index).size
	return maxf(steps[index], sqrt(size.x * size.z / maxf(1.0, pixels[index])))


## The cut of `trees` a view needs: `{tiles, triangles, pixels}`, the tiles `[tree index, tile]` in view.
##
## `view`: `eye` the viewpoint (base-relative), `planes` its frustum's (base-relative, facing out; empty: everything is in view), `scale` the
## pixels one metre takes at a distance of one metre, or at any distance when `parallel` is true. `budget`: the most `triangles` and `pixels`.
static func choose(trees: Array, view: Dictionary, budget: Dictionary) -> Dictionary:
	var open: Array[Array] = []  # [fault on the screen, tree index, tile], the largest last
	var tiles: Array[Vector2i] = []
	var used := Vector2i.ZERO
	for t in trees.size():
		var tree: RealityMeshTree = trees[t]
		if tree.in_view(0, view["planes"]):
			_put(open, [tree.fault_px(0, view), t, 0])
			used += Vector2i(tree.triangles[0], tree.pixels[0])
	while not open.is_empty():
		var next: Array = open.pop_back()
		var tree: RealityMeshTree = trees[next[1]]
		var tile: int = next[2]
		var seen := PackedInt32Array()
		var with := used - Vector2i(tree.triangles[tile], tree.pixels[tile])
		if next[0] > FINEST_PX:
			for k in range(tree.first_below[tile], tree.first_below[tile + 1]):
				var child := tree.below[k]
				if tree.in_view(child, view["planes"]):
					seen.append(child)
					with += Vector2i(tree.triangles[child], tree.pixels[child])
		if seen.is_empty() or with.x > int(budget["triangles"]) or with.y > int(budget["pixels"]):
			tiles.append(Vector2i(next[1], tile))
			continue
		used = with
		for child in seen:
			_put(open, [tree.fault_px(child, view), next[1], child])
	return {"tiles": tiles, "triangles": used.x, "pixels": used.y}


static func _put(open: Array[Array], item: Array) -> void:
	open.insert(open.bsearch_custom(item, func(a: Array, b: Array) -> bool: return a[0] < b[0]), item)


func in_view(index: int, planes: Array) -> bool:
	var bounds := box(index)
	for plane: Plane in planes:
		if plane.distance_to(bounds.get_support(-plane.normal)) > 0.0:
			return false
	return true


## [method fault] on the screen, in pixels.
func fault_px(index: int, view: Dictionary) -> float:
	var px := fault(index) * float(view["scale"])
	if bool(view.get("parallel", false)):
		return px
	var bounds := box(index)
	var eye: Vector3 = view["eye"]
	return px / maxf(eye.distance_to(eye.clamp(bounds.position, bounds.end)), 0.5)


## The loaded tiles to draw for the cut `chosen`, so that nothing is drawn twice and as little as can be is missing while tiles load: a tile of
## the cut; where one is not loaded yet, those below it when they cover all of it, or else the nearest one above that is loaded.
func cover(chosen: Dictionary, loaded: Dictionary) -> PackedInt32Array:
	var above := {}  # the tiles above the cut
	for tile: int in chosen:
		var up := parents[tile]
		while up >= 0 and not above.has(up):
			above[up] = true
			up = parents[up]
	var drawn := PackedInt32Array()
	_cover(0, chosen, above, loaded, false, drawn)
	return drawn


## Adds what stands for `tile` and returns whether that is all of it. A tile out of the view counts as covered.
func _cover(tile: int, chosen: Dictionary, above: Dictionary, loaded: Dictionary, under: bool, drawn: PackedInt32Array) -> bool:
	var refined := above.has(tile)
	if not refined and not under and not chosen.has(tile):
		return true
	if not refined and loaded.has(tile):
		drawn.append(tile)
		return true
	var first := first_below[tile]
	var last := first_below[tile + 1]
	if first == last:
		return false
	var mark := drawn.size()
	var whole := true
	for k in range(first, last):
		whole = _cover(below[k], chosen, above, loaded, under or not refined, drawn) and whole
	if not whole and loaded.has(tile):
		drawn.resize(mark)
		drawn.append(tile)
		return true
	return whole


## The tiles to load for a cut, the coarse ones first: those of the cut and those above them, which stand for it until it is there.
func wanted_for(chosen: Dictionary) -> PackedInt32Array:
	var found := {}
	for tile: int in chosen:
		var at := tile
		while at >= 0 and not found.has(at):
			found[at] = true
			at = parents[at]
	var by_depth := PackedInt64Array()
	for tile: int in found:
		by_depth.append(depths[tile] * count + tile)
	by_depth.sort()
	var tiles := PackedInt32Array()
	for entry in by_depth:
		tiles.append(entry % count)
	return tiles

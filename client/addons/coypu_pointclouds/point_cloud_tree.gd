class_name PointCloudTree
extends RefCounted
## The tree of one cloud's display tiles (T-314, `pointcloud.tiles`) and the choice of the tiles a view needs. Each point is in one tile, so a
## tile is drawn together with those above it: a coarse tile shows the whole cloud thinly, and those below it fill in what lies between.
##
## [method choose] is pure, so it runs on a worker thread and a test gives it a view of its own. It starts at the top of every tree, takes
## the tile whose points would lie farthest apart on the screen, then those below it, and so on. It stops when the next tile would pass the
## budget of points, or when no tile's points are farther apart than [constant FINEST_PX].

const FINEST_PX := 1.2

var id := ""
var key := ""
var count := 0
var points := 0
var origins := PackedFloat64Array()
var node_boxes := PackedFloat32Array()
var spacings := PackedFloat32Array()
var counts := PackedInt32Array()
var parents := PackedInt32Array()
## The tiles below tile i are `below[first_below[i]]` to `below[first_below[i + 1] - 1]`; the tiles at the top are `tops`.
var first_below := PackedInt32Array()
var below := PackedInt32Array()
var tops := PackedInt32Array()


## The tree of a `pointcloud.tiles` reply, or null for a reply whose arrays do not agree.
static func of(result: Dictionary, blobs: Dictionary) -> PointCloudTree:
	var tree := PointCloudTree.new()
	tree.id = String(result.get("cloud_id", ""))
	tree.key = String(result.get("key", ""))
	tree.count = int(result.get("tiles", 0))
	tree.points = int(result.get("points", 0))
	tree.origins = blobs.get("origins", PackedFloat64Array())
	tree.node_boxes = blobs.get("node_boxes", PackedFloat32Array())
	tree.spacings = blobs.get("spacings", PackedFloat32Array())
	tree.counts = blobs.get("counts", PackedInt32Array())
	tree.parents = blobs.get("parents", PackedInt32Array())
	var n := tree.count
	if n <= 0 or tree.origins.size() != 3 * n or tree.node_boxes.size() != 6 * n \
			or tree.spacings.size() != n or tree.counts.size() != n or tree.parents.size() != n:
		return null
	tree._link()
	return tree


func _link() -> void:
	first_below.resize(count + 1)
	first_below.fill(0)
	for parent in parents:
		if parent >= 0:
			first_below[parent + 1] += 1
	for i in count:
		first_below[i + 1] += first_below[i]
	var next := first_below.duplicate()
	below.resize(first_below[count])
	for i in count:
		var parent := parents[i]
		if parent < 0:
			tops.append(i)
		else:
			below[next[parent]] = i
			next[parent] += 1


## The origin of tile `index`, base-relative, float64.
func origin_of(index: int) -> PackedFloat64Array:
	return origins.slice(3 * index, 3 * index + 3)


## The base-relative bounds of tile `index` and of every tile below it.
func node_box(index: int) -> AABB:
	var i := 6 * index
	var low := Vector3(node_boxes[i], node_boxes[i + 1], node_boxes[i + 2])
	var at := Vector3(origins[3 * index], origins[3 * index + 1], origins[3 * index + 2])
	return AABB(at + low, Vector3(node_boxes[i + 3], node_boxes[i + 4], node_boxes[i + 5]) - low)


## The tiles of `trees` a view needs, `[tree index, tile]` each, the most wanted first: `{tiles, spacings, points}`, the spacings the
## distance between points where the tile is drawn, the tiles below it included.
##
## `view`: `eye` the viewpoint (base-relative), `planes` its frustum's (base-relative, facing out; empty: everything is in view), `scale`
## the pixels one metre takes at a distance of one metre, or at any distance when `parallel` is true; `finest_px` in place of
## [constant FINEST_PX].
static func choose(trees: Array, view: Dictionary, budget: int) -> Dictionary:
	var eye: Vector3 = view["eye"]
	var planes: Array = view["planes"]
	var scale := float(view["scale"])
	var parallel := bool(view.get("parallel", false))
	var finest_px := float(view.get("finest_px", FINEST_PX))
	var heap := _Heap.new()
	for t in trees.size():
		var tree: PointCloudTree = trees[t]
		for tile in tree.tops:
			_offer(heap, tree, t, tile, eye, planes, scale, parallel, -1)
	var tiles: Array[Vector2i] = []
	var spacings := PackedFloat32Array()
	var above := PackedInt32Array()
	var offered := PackedInt32Array()
	var taken := 0
	while not heap.is_empty():
		var next: Array = heap.pop()
		var tree: PointCloudTree = trees[next[1]]
		var tile: int = next[2]
		var size := tree.counts[tile]
		if taken + size > budget:
			break
		taken += size
		var at := tiles.size()
		tiles.append(Vector2i(next[1], tile))
		spacings.append(tree.spacings[tile])
		above.append(next[3])
		offered.append(0)
		if next[0] < finest_px:
			continue
		for k in range(tree.first_below[tile], tree.first_below[tile + 1]):
			if _offer(heap, tree, next[1], tree.below[k], eye, planes, scale, parallel, at):
				offered[at] += 1
	_spread(spacings, above, offered)
	return {"tiles": tiles, "spacings": spacings, "points": taken}


## Puts a tile with something in view on the heap, by how far apart its points are on the screen. Returns whether it did.
static func _offer(heap: _Heap, tree: PointCloudTree, t: int, tile: int, eye: Vector3, planes: Array, scale: float, parallel: bool,
		above: int) -> bool:
	var box := tree.node_box(tile)
	for plane: Plane in planes:
		if plane.distance_to(box.get_support(-plane.normal)) > 0.0:
			return false
	var px := tree.spacings[tile] * scale
	if not parallel:
		var nearest := eye.clamp(box.position, box.end)
		px /= maxf(eye.distance_to(nearest), 0.5)
	heap.push([px, t, tile, above])
	return true


## A tile whose tiles below are all drawn has their points between its own, so its points are drawn as small as theirs.
static func _spread(spacings: PackedFloat32Array, above: PackedInt32Array, offered: PackedInt32Array) -> void:
	var finest := PackedFloat32Array()
	var drawn := PackedInt32Array()
	finest.resize(spacings.size())
	drawn.resize(spacings.size())
	finest.fill(0.0)
	drawn.fill(0)
	for i in range(spacings.size() - 1, -1, -1):
		if offered[i] > 0 and drawn[i] == offered[i]:
			spacings[i] = minf(spacings[i], finest[i])
		if above[i] >= 0:
			drawn[above[i]] += 1
			finest[above[i]] = maxf(finest[above[i]], spacings[i])


## A binary heap of arrays whose first entry is the priority, the greatest on top.
class _Heap:
	var _items: Array[Array] = []

	func is_empty() -> bool:
		return _items.is_empty()

	func push(item: Array) -> void:
		var i := _items.size()
		_items.append(item)
		while i > 0:
			var up := (i - 1) >> 1
			if _items[up][0] >= item[0]:
				break
			_items[i] = _items[up]
			i = up
		_items[i] = item

	func pop() -> Array:
		var top := _items[0]
		var last: Array = _items.pop_back()
		var size := _items.size()
		if size == 0:
			return top
		var i := 0
		while true:
			var down := 2 * i + 1
			if down >= size:
				break
			if down + 1 < size and _items[down + 1][0] > _items[down][0]:
				down += 1
			if _items[down][0] <= last[0]:
				break
			_items[i] = _items[down]
			i = down
		_items[i] = last
		return top

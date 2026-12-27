class_name TerrainLod
extends RefCounted
## Level-of-detail selection for the terrain field (T-135, Part A). Pure static functions: no scene tree, no
## backend, no randomness, so the same camera and the same listing always select the same tiles.
##
## The quadtree starts from every level-4 tile listed and refines toward level 0. A tile is replaced by its
## children while the camera is closer to it than `split_factor * edge_m`, measured to its axis-aligned
## bounding box in the x-z plane. Only children that the listing actually contains are kept, and a parent
## with no listed child stays. Holes in the listing are holes in the output, never invented tiles: the
## backend owns which tiles exist (`docs/data-contracts/terrain-tiles.md`).
##
## Grid row 0 is south and Godot z points south, so a tile's bounding box runs from `tile_origin.x` to
## `tile_origin.x + edge_m` and from `tile_origin.z - edge_m` to `tile_origin.z`.

const MAX_LEVEL := 4
const DEFAULT_SPLIT_FACTOR := 1.5


## `lists` maps a level (int 0..4) to a Dictionary of `Vector2i(ix, iy)` -> `{edge_m: float,
## tile_origin: Vector3}`. Returns `Vector3i(level, ix, iy)` for every selected tile, nearest first, ties
## broken by (level, ix, iy). A tile farther than `reach_m` from `centre` is none of them (T-340); without a `centre` that is the camera.
static func select_tiles(
	camera: Vector3, lists: Dictionary, split_factor: float = DEFAULT_SPLIT_FACTOR, reach_m: float = INF, centre: Vector3 = Vector3.INF
) -> Array[Vector3i]:
	var found: Array = []
	var top: Dictionary = lists.get(MAX_LEVEL, {})
	for key: Vector2i in top.keys():
		_visit(camera, lists, split_factor, MAX_LEVEL, key, found, reach_m, centre if centre.is_finite() else camera)
	found.sort_custom(func(a: Array, b: Array) -> bool: return _before(a, b))
	var selected: Array[Vector3i] = []
	for entry: Array in found:
		selected.append(entry[1])
	return selected


## Distance from `camera` to the x-z bounding box of a tile with this edge and origin, in metres.
static func distance_to_tile(camera: Vector3, edge_m: float, tile_origin: Vector3) -> float:
	var dx := maxf(0.0, maxf(tile_origin.x - camera.x, camera.x - (tile_origin.x + edge_m)))
	var dz := maxf(0.0, maxf(tile_origin.z - edge_m - camera.z, camera.z - tile_origin.z))
	return sqrt(dx * dx + dz * dz)


## The attached tiles to show for `selected`, so that one place never shows two levels at once (F444). A selected tile that is attached
## shows. One still on its way is stood in for: by the tiles below it when they fill its area, else by its nearest attached ancestor, else
## by what is attached below it. What stands in hides everything below it, so finer tiles appear together, once all of them are there.
##
## `attached` holds the attached tiles as keys, each with whether it has its present drape. `gaps` holds the selected tiles that nothing
## will come for. `undraped` holds the attached ones whose drape is on its way: a draped ancestor keeps their place until it is there, so
## the ground does not change its colour twice. A tile over an area the selection does not have stays.
static func shown_tiles(selected: Array[Vector3i], attached: Dictionary, gaps: Dictionary, undraped: Dictionary, lists: Dictionary) -> Dictionary:
	var below := {}  # ancestor -> the attached tiles under it
	for key: Vector3i in attached:
		for ancestor in ancestors(key):
			if not below.has(ancestor):
				below[ancestor] = []
			below[ancestor].append(key)
	var shown := {}
	var wanted := {}
	var over := {}  # the ancestors of the selected tiles
	for key in selected:
		wanted[key] = true
		for ancestor in ancestors(key):
			over[ancestor] = true
		if attached.has(key) and not undraped.has(key):
			shown[key] = true
			continue
		if not attached.has(key) and (gaps.has(key) or _filled(key, attached, lists)):
			for under: Vector3i in below.get(key, []):
				if not gaps.has(key):
					shown[under] = true
			continue
		var stand_in := Vector3i(-1, 0, 0)
		for ancestor in ancestors(key):
			if attached.has(ancestor) and (bool(attached[ancestor]) or not attached.has(key)):
				stand_in = ancestor
				break
		if stand_in.x >= 0:
			shown[stand_in] = true
		elif attached.has(key):
			shown[key] = true
		else:
			for under: Vector3i in below.get(key, []):
				shown[under] = true
	for key: Vector3i in attached:
		if not wanted.has(key) and not over.has(key) and not ancestors(key).any(func(ancestor: Vector3i) -> bool: return wanted.has(ancestor)):
			shown[key] = true
	for key: Vector3i in shown.keys():
		if ancestors(key).any(func(ancestor: Vector3i) -> bool: return shown.has(ancestor)):
			shown.erase(key)
	return shown


## The tiles over `key`, the nearest first.
static func ancestors(key: Vector3i) -> Array[Vector3i]:
	var out: Array[Vector3i] = []
	for step in range(1, MAX_LEVEL - key.x + 1):
		out.append(Vector3i(key.x + step, key.y >> step, key.z >> step))
	return out


## Whether attached tiles fill the listed area of `key`.
static func _filled(key: Vector3i, attached: Dictionary, lists: Dictionary) -> bool:
	if attached.has(key):
		return true
	var children := 0
	for dy in 2:
		for dx in 2:
			var child := Vector2i(2 * key.y + dx, 2 * key.z + dy)
			if (lists.get(key.x - 1, {}) as Dictionary).has(child):
				children += 1
				if not _filled(Vector3i(key.x - 1, child.x, child.y), attached, lists):
					return false
	return children > 0


static func _visit(
	camera: Vector3, lists: Dictionary, split_factor: float, level: int, key: Vector2i, out: Array, reach_m: float, centre: Vector3
) -> void:
	var info: Dictionary = lists[level][key]
	var edge_m: float = info["edge_m"]
	var origin: Vector3 = info["tile_origin"]
	if distance_to_tile(centre, edge_m, origin) > reach_m:
		return
	var distance := distance_to_tile(camera, edge_m, origin)
	if level > 0 and distance < split_factor * edge_m:
		var child_lists: Dictionary = lists.get(level - 1, {})
		var children: Array[Vector2i] = []
		for dy in 2:
			for dx in 2:
				var child := Vector2i(2 * key.x + dx, 2 * key.y + dy)
				if child_lists.has(child):
					children.append(child)
		if not children.is_empty():
			for child in children:
				_visit(camera, lists, split_factor, level - 1, child, out, reach_m, centre)
			return
	out.append([distance, Vector3i(level, key.x, key.y)])


static func _before(a: Array, b: Array) -> bool:
	var da: float = a[0]
	var db: float = b[0]
	if da != db:
		return da < db
	var ka: Vector3i = a[1]
	var kb: Vector3i = b[1]
	if ka.x != kb.x:
		return ka.x < kb.x
	if ka.y != kb.y:
		return ka.y < kb.y
	return ka.z < kb.z

class_name MapImagery
extends Node
## The project's imagery under the map (T-328): the tiles the backend serves for the terrain, drawn flat. The levels, the tiles that hold imagery and the
## attributions are those [TerrainField] has listed, so the map asks for no list of its own. A map calls [method want] when what it
## shows changes; one tile is asked for at a time, and [constant KEPT] stay.

signal changed()

const TILE_M := 512.0
const LEVELS := 5
const KEPT := 48
## A map that would need more tiles than this shows none: the line is all there is to see from so far.
const MOST_SHOWN := 40
const RETRY_MS := 4000

var _terrain: TerrainField
var _tiles := {}  # Vector3i(level, ix, iy) -> {texture, seen}
var _refused := {}  # Vector3i -> when it may be asked for again
var _wanted: Array[Vector3i] = []
var _revision := -1
var _asking := false
var _job := {}
var _task := -1
var _serial := 0
var _retry: Timer
## Test seam: the Callable `(level, ix, iy, revision) -> IpcEnvelope` in the place of the session's.
var _fetch := Callable()


func setup(terrain: TerrainField) -> void:
	name = "MapImagery"
	_terrain = terrain
	_fetch = Session.fetch_imagery_tile
	set_process(false)
	_retry = Timer.new()
	_retry.one_shot = true
	_retry.wait_time = RETRY_MS / 1000.0 + 0.05
	_retry.timeout.connect(func() -> void:
		if not _asking:
			_ask())
	add_child(_retry)
	EventBus.terrain_listed.connect(func(_terrain_revision: int, _imagery_revision: int) -> void: changed.emit())


func set_fetch_override(fetch: Callable) -> void:
	_fetch = fetch


## The level whose pixels are nearest to `metres_per_px`.
static func level_for(metres_per_px: float) -> int:
	return clampi(roundi(log(maxf(metres_per_px, 1.0)) / log(2.0)), 0, LEVELS - 1)


## The tiles with imagery that meet the square of `half_m` about `centre` (the plan's axes, from the base point), nearest first. Empty when there is none, or too
## many.
func tiles_about(centre: Vector2, half_m: float, metres_per_px: float) -> Array[Vector3i]:
	var out: Array[Vector3i] = []
	if _terrain == null or not is_instance_valid(_terrain) or not Origin.has_base_point():
		return out
	var level := level_for(metres_per_px)
	var listed: Dictionary = _terrain.imagery_lists().get(level, {})
	var edge := TILE_M * (1 << level)
	if listed.is_empty() or pow(2.0 * half_m / edge + 1.0, 2.0) > MOST_SHOWN * 2:
		return out
	var middle := Origin.plan_of(centre.x, centre.y)
	for ix in range(floori((middle[0] - half_m) / edge), floori((middle[0] + half_m) / edge) + 1):
		for iy in range(floori((middle[1] - half_m) / edge), floori((middle[1] + half_m) / edge) + 1):
			if not (listed.get(Vector2i(ix, iy), PackedStringArray()) as PackedStringArray).is_empty():
				out.append(Vector3i(level, ix, iy))
	if out.size() > MOST_SHOWN:
		return [] as Array[Vector3i]
	var from := Vector2(middle[0], middle[1]) / edge - Vector2(0.5, 0.5)
	out.sort_custom(func(a: Vector3i, b: Vector3i) -> bool:
		return from.distance_squared_to(Vector2(a.y, a.z)) < from.distance_squared_to(Vector2(b.y, b.z)))
	return out


## The rectangle of the tile `key` in the plan's axes, from the base point.
static func rect_of(key: Vector3i) -> Rect2:
	var edge := TILE_M * (1 << key.x)
	var base := Origin.base_point()
	return Rect2(key.y * edge - base.x, -((key.z + 1) * edge - base.y), edge, edge)


func texture(key: Vector3i) -> Texture2D:
	var held: Dictionary = _tiles.get(key, {})
	return held.get("texture")


## Whose imagery the tiles `keys` show: the attributions, each once.
func attribution(keys: Array[Vector3i]) -> String:
	var texts := PackedStringArray()
	for key in keys:
		if not _tiles.has(key):
			continue
		for source: String in _terrain.imagery_lists().get(key.x, {}).get(Vector2i(key.y, key.z), PackedStringArray()):
			var text := String(_terrain.attributions().get(source, "")).strip_edges()
			if not text.is_empty() and not texts.has(text):
				texts.append(text)
	return " · ".join(texts)


## The tiles a map shows now, the most wanted first. Those that are not there are fetched, and [signal changed] says when one has come.
func want(keys: Array[Vector3i]) -> void:
	if _terrain == null:
		return
	if _revision != _terrain.imagery_revision():
		_revision = _terrain.imagery_revision()
		_tiles.clear()
		_refused.clear()
	_serial += 1
	for key in keys:
		if _tiles.has(key):
			_tiles[key]["seen"] = _serial
	_wanted = keys.duplicate()
	if not _asking:
		_ask()


## Coroutine. Asks for the next wanted tile and begins its decoding, which [method _process] ends.
func _ask() -> void:
	var key := _next()
	if key.x < 0:
		return
	_asking = true
	var revision := _revision
	var reply: IpcEnvelope = await _fetch.call(key.x, key.y, key.z, revision)
	if not is_instance_valid(self) or not is_inside_tree():
		return
	if reply == null or reply.type != "res":
		if revision == _revision:
			_refused[key] = Time.get_ticks_msec() + RETRY_MS
			_retry.start()
		_asking = false
		_ask()
		return
	_job = {"key": key, "revision": revision, "jpeg": reply.blobs.get("image", PackedByteArray()),
		"alpha": reply.blobs.get("alpha", PackedByteArray())}
	_task = WorkerThreadPool.add_task(decode.bind(_job), false, "map tile")
	set_process(true)


func _process(_delta: float) -> void:
	if _task < 0 or not WorkerThreadPool.is_task_completed(_task):
		return
	_end_task()
	var key: Vector3i = _job["key"]
	if not _job.has("image"):
		_refused[key] = INF
	elif int(_job["revision"]) == _revision:
		_keep(key, ImageTexture.create_from_image(_job["image"]))
	_job = {}
	_asking = false
	_ask()


func _exit_tree() -> void:
	if _task >= 0:
		_end_task()


func _end_task() -> void:
	WorkerThreadPool.wait_for_task_completion(_task)
	_task = -1
	set_process(false)


func _next() -> Vector3i:
	for key in _wanted:
		if not _tiles.has(key) and float(_refused.get(key, 0.0)) <= Time.get_ticks_msec():
			return key
	return Vector3i(-1, 0, 0)


func _keep(key: Vector3i, image: Texture2D) -> void:
	_tiles[key] = {"texture": image, "seen": _serial}
	while _tiles.size() > KEPT:
		var oldest: Vector3i = _tiles.keys()[0]
		for held: Vector3i in _tiles:
			if int(_tiles[held]["seen"]) < int(_tiles[oldest]["seen"]):
				oldest = held
		_tiles.erase(oldest)
	changed.emit()


## Worker entry point: `jpeg` and `alpha` in, `image` out, or nothing when the tile cannot be read.
static func decode(job: Dictionary) -> void:
	var jpeg: PackedByteArray = job["jpeg"]
	var alpha: PackedByteArray = job["alpha"]
	if jpeg.size() < 4 or jpeg[0] != 0xFF or jpeg[1] != 0xD8:
		return
	var image := Image.new()
	if image.load_jpg_from_buffer(jpeg) != OK:
		return
	if alpha.size() == image.get_width() * image.get_height():
		image.convert(Image.FORMAT_RGBA8)
		var pixels := image.get_data()
		for i in alpha.size():
			pixels[i * 4 + 3] = alpha[i]
		image = Image.create_from_data(image.get_width(), image.get_height(), false, Image.FORMAT_RGBA8, pixels)
	image.generate_mipmaps()
	job["image"] = image

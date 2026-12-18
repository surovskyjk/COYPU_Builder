class_name CorridorSurfaces
extends Node3D
## The built corridor's surfaces in the 3D view (T-180, contract 2): one group of chunks per link code that `corridor.build` lists, each
## chunk a [TrackChunk] built from `corridor.surface_mesh`'s blobs exactly as the track mesh's chunks are (ADR 0001, 0004: the arrays
## arrive tile-local and in Godot axes; the tile origin goes on the chunk's own position). Each code has its material; the `top` and
## `slope` surfaces are shown by default and the others, `formation` among them, are layers the user turns on. A code whose layer is
## hidden is fetched only once its layer is shown.
##
## Every chunk is its own `corridor.surface_mesh` request (`chunk_index`, the chunk's key: T-205 B), at most [constant MAX_IN_FLIGHT] at
## once. The build names its keys (`chunk_keys`), which need not be 0 to count - 1 once an edit has kept chunks. A build that names the
## chunks it changed (`changed_chunks`) refetches only those chunks of each code; a build without that list (the first, or one after a
## change of the request) fetches every chunk. The new chunks are built off the tree and swapped in only once
## every request of the build has answered, so a failed fetch leaves the corridor shown before it, never part of a build.
##
## A stale corridor (the document moved past it, ADR 0013 §8) is drawn with a subdued material until a build replaces it.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

## A build's surfaces were swapped in: `fetched` is how many chunks it fetched over every code.
signal surfaces_shown(design_id: String, fetched: int)

const LAYER_ID := "corridor"
const LAYER_PREFIX := "corridor."
## The codes shown when a corridor is first drawn; the others start hidden (T-180 contract 2).
const SHOWN_CODES: Array[String] = ["top", "slope"]
## The slope is drawn a little proud of the finished ground, which holds the same faces, so its colour shows without z-fighting.
const SLOPE_GROW_M := 0.04
const STALE_MIX := 0.55
const STALE_ALPHA := 0.6
## The surface requests a build keeps in flight at once: one chunk each, as the track mesh fetches them (a whole surface of a long
## corridor is over a frame's size).
const MAX_IN_FLIGHT := 8

const _COLOURS := {
	"top": Color(0.50, 0.56, 0.42),
	"slope": Color(0.58, 0.48, 0.32),
	"formation": Color(0.78, 0.66, 0.42),
	"ditch": Color(0.35, 0.45, 0.55),
	"berm": Color(0.62, 0.58, 0.40),
	"ballast": Color(0.45, 0.43, 0.39),
}
const _DEFAULT_COLOUR := Color(0.55, 0.55, 0.55)

static var _materials: Dictionary = {}

var _request := Callable()
var _design_id := ""
var _codes: Array[String] = []
var _chunk_count := 0
var _keys: Array = []  # the chunk keys shown, in station order
var _revision := -1
var _stale := false
## code -> {chunk_index -> TrackChunk}
var _chunks: Dictionary = {}
var _fetches := 0
var _last_fetched: Array = []
var _generation := 0
var _pending: Dictionary = {}  # code -> true: a code of the build shown whose chunks wait until its layer is shown
var _fetching := 0  # the fetch rounds running (T-235)


func _init() -> void:
	name = "CorridorSurfaces"


func _ready() -> void:
	Session.layers().layer_changed.connect(_on_layer_changed)


func set_request(request: Callable) -> void:
	_request = request


func design_id() -> String:
	return _design_id


func codes() -> Array[String]:
	return _codes


func revision() -> int:
	return _revision


func is_stale() -> bool:
	return _stale


func chunk_count() -> int:
	return _chunk_count


## The chunk indices shown for `code`, in order.
func chunk_indices(code: String) -> Array[int]:
	var found: Array[int] = []
	for index: int in (_chunks.get(code, {}) as Dictionary).keys():
		found.append(index)
	found.sort()
	return found


## The chunk `index` of `code`, or null.
func chunk(code: String, index: int) -> TrackChunk:
	return (_chunks.get(code, {}) as Dictionary).get(index)


## How many `corridor.surface_mesh` requests the surfaces have sent, and the `(code, chunk_index)` pairs the last build fetched: what the
## tests count.
func fetch_count() -> int:
	return _fetches


func last_fetched() -> Array:
	return _last_fetched


## The layer id of one code's surface.
static func layer_of(code: String) -> String:
	return LAYER_PREFIX + code


## Defines the Layers entries of `codes`: the Corridor group and one layer per code, shown by default only for [constant SHOWN_CODES].
## A layer defined already keeps the user's choice.
static func define_layers(codes_list: Array[String]) -> void:
	var layers := Session.layers()
	var known := {}
	for entry: Dictionary in layers.layers():
		known[String(entry.get("layer_id", ""))] = true
	if not known.has(LAYER_ID):
		layers.define(LAYER_ID, TranslationServer.translate("Corridor"))
	for code in codes_list:
		if not known.has(layer_of(code)):
			layers.define(layer_of(code), code, SHOWN_CODES.has(code))


## Coroutine. Shows the corridor of `build` (a `corridor.build` result) for `design`: the chunks it names, or every chunk when it names
## none or the corridor shown is another design's, has other codes or other chunk keys. Returns false, with the corridor shown before
## kept as it was, when a fetch fails or a newer build supersedes this one.
func show_build(design: String, build: Dictionary) -> bool:
	_generation += 1
	var generation := _generation
	var codes_list: Array[String] = []
	for code: Variant in build.get("codes", []):
		codes_list.append(String(code))
	var count := int(build.get("chunk_count", 0))
	var keys := _keys_of(build, count)
	var named: Variant = build.get("changed_chunks")
	# An edit gives the chunks it touched new keys and keeps the others (T-205 B), so only a key that is neither held nor named needs
	# the whole corridor fetched again.
	var whole := named == null or design != _design_id or codes_list != _codes or not _covers(keys, named as Array)
	define_layers(codes_list)
	var indices: Array = keys if whole else (named as Array)
	# A hidden code is fetched only once its layer is shown ([method _load_code]); one already held follows the build's chunks.
	var pending := {}
	var fetched: Array = []
	for code in codes_list:
		var held := not whole and _chunks.has(code) and not _pending.has(code)
		if not held and not is_code_shown(code):
			pending[code] = true
			continue
		for index: Variant in (indices if held or whole else keys):
			fetched.append([code, int(index)])
	var replies := await _fetch_all(design, fetched)
	var fresh := {}  # code -> {chunk_index -> TrackChunk}
	for code in codes_list:
		fresh[code] = {}
	for pair: Array in fetched:
		var envelope: IpcEnvelope = replies.get("%s/%d" % pair)
		if generation != _generation or envelope == null or envelope.type != "res":
			_free_all(fresh)
			return false
		for info: Dictionary in envelope.result.get("chunks", []):
			_add_built(fresh[pair[0]], String(pair[0]), info, envelope)
	if whole:
		clear()
	_design_id = design
	_codes = codes_list
	_chunk_count = count
	_keys = keys
	_revision = int(build.get("revision", -1))
	for code in codes_list:
		var group := _group(code)
		var kept: Dictionary = _chunks.get(code, {})
		for index: int in (fresh[code] as Dictionary).keys():
			if kept.has(index):
				var old: TrackChunk = kept[index]
				group.remove_child(old)
				old.free()
			var built: TrackChunk = fresh[code][index]
			group.add_child(built)
			kept[index] = built
		for index: int in kept.keys():
			if not keys.has(index):
				var gone: TrackChunk = kept[index]
				group.remove_child(gone)
				gone.free()
				kept.erase(index)
		_chunks[code] = kept
	for code: String in pending:
		if _chunks.has(code):
			for built: TrackChunk in (_chunks[code] as Dictionary).values():
				built.get_parent().remove_child(built)
				built.free()
			_chunks.erase(code)
	_pending = pending
	_last_fetched = fetched
	_stale = false
	_apply_materials()
	_apply_visibility()
	surfaces_shown.emit(design, fetched.size())
	return true


## Marks the corridor shown stale, or current again: a stale corridor is drawn subdued.
func set_stale(on: bool) -> void:
	if on == _stale:
		return
	_stale = on
	_apply_materials()


## Removes every surface.
func clear() -> void:
	for child: Node in get_children():
		remove_child(child)
		child.free()
	_chunks.clear()
	_pending.clear()
	_codes = []
	_chunk_count = 0
	_keys = []
	_design_id = ""
	_revision = -1
	_stale = false


## The material of `code`'s surface, current or stale. Cached, so every chunk of a code shares one.
static func material_for(code: String, stale: bool) -> StandardMaterial3D:
	var key := "%s/%s" % [code, "stale" if stale else "current"]
	if _materials.has(key):
		return _materials[key]
	var colour: Color = _COLOURS.get(code, _DEFAULT_COLOUR)
	var material := StandardMaterial3D.new()
	material.resource_name = "CorridorMaterial_%s_%s" % [code, "Stale" if stale else "Current"]
	material.roughness = 1.0
	material.cull_mode = BaseMaterial3D.CULL_DISABLED
	if code == "slope":
		material.grow = true
		material.grow_amount = SLOPE_GROW_M
	if stale:
		var grey := colour.get_luminance()
		colour = colour.lerp(Color(grey, grey, grey), STALE_MIX)
		colour.a = STALE_ALPHA
		material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	material.albedo_color = colour
	_materials[key] = material
	return material


## Coroutine. The replies of every `(code, chunk_index)` of `pairs`, by "code/index", with at most [constant MAX_IN_FLIGHT] requests in
## flight at once.
func _fetch_all(design: String, pairs: Array) -> Dictionary:
	_fetching += 1
	var replies := {}
	var state := {"running": 0}
	for pair: Array in pairs:
		while int(state["running"]) >= MAX_IN_FLIGHT and is_inside_tree():
			await get_tree().process_frame
		state["running"] = int(state["running"]) + 1
		_fetch_into(design, pair, replies, state)
	while int(state["running"]) > 0 and is_inside_tree():
		await get_tree().process_frame
	_fetching -= 1
	return replies


## True when no build or layer load is fetching (T-235, [ViewSettle]): a build's chunks are swapped in the moment its fetches end.
func settled() -> bool:
	return _fetching == 0


func settle_name() -> String:
	return "corridor"


func _fetch_into(design: String, pair: Array, replies: Dictionary, state: Dictionary) -> void:
	var envelope: IpcEnvelope = await _fetch(design, String(pair[0]), int(pair[1]))
	replies["%s/%d" % pair] = envelope
	state["running"] = int(state["running"]) - 1


func _fetch(design: String, code: String, index: int) -> IpcEnvelope:
	var params := {"design_id": design, "code": code}
	if index >= 0:
		params["chunk_index"] = index
	_fetches += 1
	var request := _request if _request.is_valid() else Callable(Backend, "request")
	return await request.call("corridor.surface_mesh", params)


func _add_built(into: Dictionary, code: String, info: Dictionary, envelope: IpcEnvelope) -> void:
	var index := int(info.get("chunk_index", 0))
	var vertices: PackedVector3Array = envelope.blobs.get("vertices_%d" % index, PackedVector3Array())
	var normals: PackedVector3Array = envelope.blobs.get("normals_%d" % index, PackedVector3Array())
	var uvs := _decode_uvs(envelope.blobs.get("uvs_%d" % index, PackedFloat32Array()))
	var indices: PackedInt32Array = envelope.blobs.get("indices_%d" % index, PackedInt32Array())
	var described := info.duplicate()
	described["surface"] = code
	if vertices.is_empty() or indices.is_empty():
		# A chunk with no triangle (a structure's range, a code that is absent there) is kept as an empty node, so its index is held.
		var empty := TrackChunk.new()
		empty.name = "Chunk%d_%s" % [index, code]
		Origin.place(empty, Origin.anchor_of(info.get("tile_origin", [0.0, 0.0, 0.0])))
		var holder := MeshInstance3D.new()
		holder.name = "Mesh"
		empty.add_child(holder)
		into[index] = empty
		return
	into[index] = TrackChunk.build(described, vertices, normals, uvs, indices, material_for(code, _stale))


func _group(code: String) -> Node3D:
	var node_name := "Code_%s" % code
	var group := get_node_or_null(node_name) as Node3D
	if group == null:
		group = Node3D.new()
		group.name = node_name
		add_child(group)
	return group


func _free_all(fresh: Dictionary) -> void:
	for code: String in fresh:
		for built: TrackChunk in (fresh[code] as Dictionary).values():
			built.free()


func _apply_materials() -> void:
	for code: String in _chunks:
		var material := material_for(code, _stale)
		for built: TrackChunk in (_chunks[code] as Dictionary).values():
			var mesh := built.get_node_or_null("Mesh") as MeshInstance3D
			if mesh != null and mesh.mesh != null:
				mesh.mesh.surface_set_material(0, material)


func _apply_visibility() -> void:
	var layers := Session.layers()
	var shown := layers.is_visible(LAYER_ID)
	for code in _codes:
		var group := get_node_or_null("Code_%s" % code) as Node3D
		if group != null:
			group.visible = shown and layers.is_visible(layer_of(code))


func _on_layer_changed(layer_id: String) -> void:
	if layer_id == LAYER_ID or layer_id.begins_with(LAYER_PREFIX):
		_apply_visibility()
	var code := layer_id.trim_prefix(LAYER_PREFIX)
	if layer_id.begins_with(LAYER_PREFIX) and _pending.has(code) and is_code_shown(code):
		_load_code(code)


## Whether the layer of `code` is shown (the Corridor group's own eye aside).
static func is_code_shown(code: String) -> bool:
	return Session.layers().is_visible(layer_of(code))


## The codes of the build shown whose chunks are not fetched yet: their layers are hidden.
func pending_codes() -> Array:
	return _pending.keys()


## Coroutine. Fetches every chunk of `code`, a code of the build shown whose layer was just shown.
func _load_code(code: String) -> bool:
	var generation := _generation
	var design := _design_id
	var fetched: Array = []
	for index in _keys:
		fetched.append([code, index])
	_pending.erase(code)
	var replies := await _fetch_all(design, fetched)
	var fresh := {}
	for pair: Array in fetched:
		var envelope: IpcEnvelope = replies.get("%s/%d" % pair)
		if generation != _generation or envelope == null or envelope.type != "res":
			for built: TrackChunk in fresh.values():
				built.free()
			if generation == _generation:
				_pending[code] = true
			return false
		for info: Dictionary in envelope.result.get("chunks", []):
			_add_built(fresh, code, info, envelope)
	var group := _group(code)
	for index: int in fresh:
		group.add_child(fresh[index])
	_chunks[code] = fresh
	_last_fetched = fetched
	_apply_materials()
	_apply_visibility()
	return true


## Whether every key of `keys` is a chunk held now or one the build names, so that fetching the named chunks completes the corridor.
func _covers(keys: Array, named: Array) -> bool:
	var named_ints := named.map(func(index: Variant) -> int: return int(index))
	for key: Variant in keys:
		if not _keys.has(int(key)) and not named_ints.has(int(key)):
			return false
	return true


## The chunk keys of `build` in station order: its `chunk_keys`, or 0 to `count` - 1 for a build that names none (a fresh one).
static func _keys_of(build: Dictionary, count: int) -> Array:
	var keys: Array = []
	var named: Variant = build.get("chunk_keys")
	if named == null:
		for index in count:
			keys.append(index)
		return keys
	for key: Variant in named:
		keys.append(int(key))
	return keys


static func _decode_uvs(flat: PackedFloat32Array) -> PackedVector2Array:
	var uvs := PackedVector2Array()
	uvs.resize(flat.size() / 2)
	for i in uvs.size():
		uvs[i] = Vector2(flat[i * 2], flat[i * 2 + 1])
	return uvs

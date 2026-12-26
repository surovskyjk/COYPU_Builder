class_name ReviewSession
extends Node
## The client's copy of the review topics (T-229, T-230): the list from `review.list`, the topic open in the panel from the newest
## `review.get`, the snapshots by SHA-256, and the requests that change them. Every topic, comment and viewpoint is the backend's;
## what this node adds is bookkeeping.
##
## - **The list** is read again after every `document.changed` (one read for a burst of them) and after a project switch. A reply older
##   than one asked for since is dropped, and its caller waits for the newer read, so a command's caller always sees its result.
## - **The open topic** is read again with the list, so an undo, a redo or an import shows at once; a topic that is gone closes.
## - **Snapshots** are cached by SHA-256: a PNG is the same for every topic that names it, and it never changes.
## - **The export** is the job `review.export_bcf`, with its progress; one at a time, and Cancel ends it.
##
## A test fakes the requests through [method set_request_override].

## The list, or its open-topic count, changed.
signal topics_changed()
## The open topic was read again, opened or closed.
signal topic_changed()
## The export started, moved on or ended.
signal export_changed()
## A read of the list ended (any generation): a superseded read waits for it.
signal _read_done()

const OPEN_STATUS := "Open"
const APP_ORIGIN := "app"
const EXPORT_TIMEOUT_SEC := 600.0
const IMPORT_TIMEOUT_SEC := 300.0

var _request := Callable()
var _topics: Array[Dictionary] = []
var _topic: Dictionary = {}
var _open_id := ""
var _snapshots := {}  # sha256 -> PackedByteArray
var _textures := {}  # sha256 -> ImageTexture
var _author := ""
var _list_generation := 0
var _list_read := false  # the last `review.list` was answered
var _done_generation := 0
var _topic_generation := 0
var _refresh_queued := false
var _export_job := ""
var _export_progress := Vector2i(0, -1)
var _reads := 0


func _init() -> void:
	name = "ReviewSession"


func _ready() -> void:
	Backend.document_changed.connect(_on_document_changed)
	Backend.job_progress.connect(_on_job_progress)
	EventBus.project_changed.connect(_on_project_changed)


## Test seam: the Callable `(method, params) -> IpcEnvelope` every request goes through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override


## The name sent as the author of what this client writes: the user setting `review.author`; empty sends none (the backend writes
## "unknown").
func set_author(author: String) -> void:
	_author = author.strip_edges()


func author() -> String:
	return _author


# --- what it holds --------------------------------------------------------------------------------------------------

## The topics' summaries, newest first.
func topics() -> Array[Dictionary]:
	return _topics


## The summary of `topic_id`, or an empty dictionary.
func summary(topic_id: String) -> Dictionary:
	for item: Dictionary in _topics:
		if String(item.get("id", "")) == topic_id:
			return item
	return {}


## How many topics are open (status `Open`): the Topics button's count.
func open_count() -> int:
	var count := 0
	for item: Dictionary in _topics:
		if String(item.get("status", "")) == OPEN_STATUS:
			count += 1
	return count


## The labels of every topic, sorted, each once: the panel's label filter.
func labels() -> PackedStringArray:
	var found := {}
	for item: Dictionary in _topics:
		for label: Variant in item.get("labels", []):
			found[String(label)] = true
	var sorted := PackedStringArray(found.keys())
	sorted.sort()
	return sorted


## The statuses of every topic, sorted, each once.
func statuses() -> PackedStringArray:
	var found := {}
	for item: Dictionary in _topics:
		found[String(item.get("status", ""))] = true
	var sorted := PackedStringArray(found.keys())
	sorted.sort()
	return sorted


## Whether [method topics] is what the project answered at the last read, not what an earlier one left or nothing yet.
func is_list_read() -> bool:
	return _list_read


## The open topic in full, as `review.get` answered it; empty when none is open.
func topic() -> Dictionary:
	return _topic


func open_id() -> String:
	return _open_id


## The viewpoint `guid` of the open topic, or an empty dictionary.
func viewpoint(guid: String) -> Dictionary:
	for item: Dictionary in _topic.get("viewpoints", []):
		if String(item.get("guid", "")) == guid:
			return item
	return {}


## How many reads of the list this node has sent: a test sees a burst of changes read once.
func reads() -> int:
	return _reads


static func filter_topics(list: Array[Dictionary], status: String, label: String, search: String) -> Array[Dictionary]:
	var needle := search.strip_edges().to_lower()
	var shown: Array[Dictionary] = []
	for item: Dictionary in list:
		if not status.is_empty() and String(item.get("status", "")) != status:
			continue
		if not label.is_empty() and not (item.get("labels", []) as Array).has(label):
			continue
		if not needle.is_empty() and String(item.get("title", "")).to_lower().find(needle) < 0:
			continue
		shown.append(item)
	return shown


# --- reads ----------------------------------------------------------------------------------------------------------

## Coroutine. `review.list`, then the open topic again. A read a newer one replaced ends when the newer one ends.
## Returns whether the list is what the project holds now: a refused or lost read leaves the one before.
func refresh() -> bool:
	_list_generation += 1
	var generation := _list_generation
	_reads += 1
	var envelope := await _call("review.list", {})
	if generation != _list_generation:
		while _done_generation < generation:
			await _read_done
		return _list_read
	_list_read = envelope != null and envelope.type == "res"
	if _list_read:
		_topics = _dictionaries(envelope.result.get("topics", []))
		topics_changed.emit()
		if not _open_id.is_empty():
			await open_topic(_open_id)
	_finish_read(generation)
	return _list_read


func _finish_read(generation: int) -> void:
	_done_generation = maxi(_done_generation, generation)
	_read_done.emit()


## Coroutine. `review.get` of `topic_id`: it becomes the open topic. A topic that is gone closes. Returns whether it is open.
func open_topic(topic_id: String) -> bool:
	_topic_generation += 1
	var generation := _topic_generation
	_open_id = topic_id
	if topic_id.is_empty():
		_topic = {}
		topic_changed.emit()
		return false
	var envelope := await _call("review.get", {"id": topic_id})
	if generation != _topic_generation:
		return not _topic.is_empty()
	if envelope == null or envelope.type != "res":
		_open_id = ""
		_topic = {}
		topic_changed.emit()
		return false
	_topic = envelope.result
	topic_changed.emit()
	return true


func close_topic() -> void:
	await open_topic("")


## Coroutine. The PNG of the snapshot `sha256`, from the cache or `review.snapshot`; empty when the backend has none.
func snapshot(sha256: String) -> PackedByteArray:
	if sha256.is_empty():
		return PackedByteArray()
	if _snapshots.has(sha256):
		return _snapshots[sha256]
	var envelope := await _call("review.snapshot", {"sha256": sha256})
	if envelope == null or envelope.type != "res":
		return PackedByteArray()
	var png: Variant = envelope.blobs.get("png", PackedByteArray())
	var bytes: PackedByteArray = png if png is PackedByteArray else PackedByteArray()
	if not bytes.is_empty():
		_snapshots[sha256] = bytes
	return bytes


## Coroutine. The snapshot `sha256` as a texture, made once per hash; null when it cannot be read.
func snapshot_texture(sha256: String) -> Texture2D:
	if _textures.has(sha256):
		return _textures[sha256]
	var png := await snapshot(sha256)
	if png.is_empty():
		return null
	var image := Image.new()
	if image.load_png_from_buffer(png) != OK:
		return null
	var texture := ImageTexture.create_from_image(image)
	_textures[sha256] = texture
	return texture


func is_snapshot_cached(sha256: String) -> bool:
	return _snapshots.has(sha256)


# --- commands -------------------------------------------------------------------------------------------------------

## Coroutine. `review.create` with `params` (the author and the origin are this client's), then the new topic opens. One history
## entry: one Ctrl+Z removes it.
func create(params: Dictionary) -> IpcEnvelope:
	var sent := params.duplicate(true)
	sent["origin"] = APP_ORIGIN
	if not _author.is_empty():
		sent["author"] = _author
	var envelope := await _call("review.create", sent)
	if envelope != null and envelope.type == "res":
		_open_id = String(envelope.result.get("id", ""))
		await refresh()
	return envelope


## Coroutine. `review.update` of the one field `field` of the open topic: one history entry per committed edit. `value` null clears
## an optional field.
func update_field(field: String, value: Variant) -> IpcEnvelope:
	if _open_id.is_empty():
		return null
	var params := {"id": _open_id, "fields": {field: value}}
	if not _author.is_empty():
		params["author"] = _author
	var envelope := await _call("review.update", params)
	if envelope != null and envelope.type == "res":
		await refresh()
	return envelope


## Coroutine. `review.comment` on the open topic, with `viewpoint` (a `ViewpointInDTO`) when it is not empty.
func comment(text: String, viewpoint_in: Dictionary = {}) -> IpcEnvelope:
	if _open_id.is_empty():
		return null
	var params := {"id": _open_id, "text": text}
	if not viewpoint_in.is_empty():
		params["viewpoint"] = viewpoint_in
	if not _author.is_empty():
		params["author"] = _author
	var envelope := await _call("review.comment", params)
	if envelope != null and envelope.type == "res":
		await refresh()
	return envelope


## Coroutine. `review.delete` of `ids`; an open topic among them closes.
func delete_topics(ids: PackedStringArray) -> IpcEnvelope:
	var envelope := await _call("review.delete", {"ids": Array(ids)})
	if envelope != null and envelope.type == "res":
		if ids.has(_open_id):
			_open_id = ""
			_topic = {}
			topic_changed.emit()
		await refresh()
	return envelope


## Coroutine. `review.import_bcf` of the archive at `path`: one history entry for the whole import. The reply carries the counts.
func import_bcf(path: String) -> IpcEnvelope:
	var envelope := await _call("review.import_bcf", {"path": path}, IMPORT_TIMEOUT_SEC)
	if envelope != null and envelope.type == "res":
		await refresh()
	return envelope


## Coroutine. The job `review.export_bcf` to `path`: `topics` null writes every topic; `include_open_issues` adds the newest check
## run's open issues; `overwrite` replaces a file there. One export at a time: a second while one runs answers null.
func export_bcf(path: String, topics: Variant, include_open_issues: bool, overwrite: bool) -> IpcEnvelope:
	if is_exporting():
		return null
	_export_job = Backend.new_job_id()
	_export_progress = Vector2i(0, -1)
	export_changed.emit()
	var params := {
		"path": path, "topics": topics, "include_open_issues": include_open_issues, "overwrite": overwrite, "job_id": _export_job,
	}
	var envelope := await _call("review.export_bcf", params, EXPORT_TIMEOUT_SEC)
	_export_job = ""
	export_changed.emit()
	return envelope


func is_exporting() -> bool:
	return not _export_job.is_empty()


## The export's progress, (done, total); total is -1 until the job reports it.
func export_progress() -> Vector2i:
	return _export_progress


## Coroutine. Cancels the export: it ends with `E_CANCELLED`, and the backend leaves no file.
func cancel_export() -> void:
	if not is_exporting():
		return
	if _request.is_valid():
		await _request.call("job.cancel", {"job_id": _export_job})
	else:
		await Backend.cancel_job(_export_job)


## Forgets the project's topics and snapshots (a project switch).
func reset() -> void:
	_list_generation += 1
	_finish_read(_list_generation)
	_topic_generation += 1
	_topics = []
	_list_read = false
	_topic = {}
	_open_id = ""
	_snapshots.clear()
	_textures.clear()
	topics_changed.emit()
	topic_changed.emit()


func _call(method: String, params: Dictionary, timeout_sec: float = Backend.REQUEST_TIMEOUT_SEC) -> IpcEnvelope:
	if _request.is_valid():
		var replaced: Variant = await _request.call(method, params)
		return replaced as IpcEnvelope if replaced is IpcEnvelope else null
	return await Backend.request(method, params, timeout_sec)


static func _dictionaries(values: Variant) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	if values is Array:
		for value: Variant in values:
			if value is Dictionary:
				out.append(value)
	return out


# --- events ---------------------------------------------------------------------------------------------------------

## A burst of changes (an import, an undo of several) is read once, at the end of the frame.
func _on_document_changed(_change: Dictionary) -> void:
	if _refresh_queued:
		return
	_refresh_queued = true
	_refresh_after_changes.call_deferred()


func _refresh_after_changes() -> void:
	_refresh_queued = false
	if Backend.state() == Backend.State.READY or _request.is_valid():
		await refresh()


func _on_job_progress(job_id: String, progress: Dictionary) -> void:
	if job_id.is_empty() or job_id != _export_job:
		return
	var total: Variant = progress.get("total")
	_export_progress = Vector2i(int(progress.get("done", 0)), int(total) if total != null else -1)
	export_changed.emit()


func _on_project_changed() -> void:
	reset()
	if Backend.state() == Backend.State.READY:
		await refresh()

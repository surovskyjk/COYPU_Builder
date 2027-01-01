class_name DxfFiles
extends Node
## The files of the project's DXF sources (T-283, contract 1): whether each is on disk as it was imported (`dxf.files`), and the refresh
## that imports a changed one again with the settings it has. The Layers panel owns one and shows the state in the source's row.
##
## The state is asked for when the source list changes and when the application's window takes the focus again, which is when a drawing
## has been saved in another program. A project without a DXF source asks nothing.
##
## A project file keeps a drawing's name and not its folder. Where the files were is therefore kept in the user's own settings (F416): a
## project opened again finds them there, and the state is told here, by the SHA-256 the import recorded.

## The state of a file is new.
signal changed

const FORMAT_ID := "dxf"
const SAME := "same"
const CHANGED := "changed"
const MISSING := "missing"
const UNKNOWN := "unknown"  # a project opened from its file, and no path of the drawing is kept on this computer
const IMPORT_TIMEOUT_SEC := 1800.0

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params, IMPORT_TIMEOUT_SEC)

var _settings := UserSettings.new()
var _references: ReferenceStore  # T-312: a linked file's state and refresh are the reference's; the settings serve the embedded ones
var _linked := {}  # source id -> state, of the linked sources of every kind
var _states := {}  # source id -> state
var _found_at := {}  # source id -> the paths the settings gave for a drawing whose project knows its name only
var _digests := {}  # path -> [its time, its size, its SHA-256]
var _asked := 0
var _refreshing := {}  # source id -> true


func _init() -> void:
	name = "DxfFiles"


func _ready() -> void:
	EventBus.source_list_changed.connect(check)
	EventBus.project_changed.connect(_on_project_changed)


func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_IN and is_inside_tree():
		check()


## The settings that keep where the drawings are.
func use_settings(settings: UserSettings) -> void:
	_settings = settings


## The references of the project (T-312): a linked source's state is theirs, for every kind of source.
func use_references(references: ReferenceStore) -> void:
	_references = references
	_references.changed.connect(_take_references)
	_take_references()


## Whether the References window has a row for the source.
func has_reference(source_id: String) -> bool:
	return _references != null and not _references.reference(source_id).is_empty()


func _take_references() -> void:
	var found := {}
	for entry in _references.references():
		if _references.is_linked(String(entry["source_id"])):
			var reference_state := String(entry.get("state", ""))
			found[entry["source_id"]] = MISSING if reference_state in ReferenceText.LOST else CHANGED if reference_state == CHANGED else SAME
	if found != _linked:
		_linked = found
		changed.emit()


## "same", "changed", "missing" or "unknown"; "same" while it is not known.
func state(source_id: String) -> String:
	if _linked.has(source_id):
		return String(_linked[source_id])
	return String(_states.get(source_id, SAME))


## Whether the source's files can be read again from where they were.
func can_refresh(source_id: String) -> bool:
	return state(source_id) in [SAME, CHANGED] and not _refreshing.has(source_id)


func is_refreshing(source_id: String) -> bool:
	return _refreshing.has(source_id)


## The words of a state in a row, or "" for a file that is as it was imported.
static func word(state_name: String) -> String:
	match state_name:
		CHANGED:
			return TranslationServer.translate("changed on disk")
		MISSING:
			return TranslationServer.translate("file missing")
	return ""


## What the row's tooltip adds for a source, or "".
func tooltip_of(source_id: String) -> String:
	if _linked.has(source_id) and state(source_id) != SAME:
		var shown := Session.sources().any(func(source: Dictionary) -> bool:
			return String(source.get("id", "")) == source_id and bool(source.get("available", true)))
		return ReferenceText.advice(_references.reference(source_id), shown)
	return tooltip(state(source_id))


## What the row's tooltip adds for a state, or "".
static func tooltip(state_name: String) -> String:
	match state_name:
		CHANGED:
			return TranslationServer.translate("The file changed on disk since it was imported. Right-click and choose Refresh from the file to read it again.")
		MISSING:
			return TranslationServer.translate("The file is no longer where it was imported from. The project keeps what it read. Re-import… takes the file from its new place.")
	return ""


static func has_dxf(sources: Array[Dictionary]) -> bool:
	return sources.any(func(source: Dictionary) -> bool: return String(source.get("format_id", "")) == FORMAT_ID)


## Coroutine: asks for the states. A failure leaves them as they are: the next focus or change asks again.
func check() -> void:
	if not has_dxf(Session.sources().filter(func(source: Dictionary) -> bool: return not _linked.has(String(source.get("id", ""))))):
		_take({})
		return
	_asked += 1
	var asked := _asked
	var reply: IpcEnvelope = await requester.call("dxf.files", {})
	if asked != _asked or reply == null or reply.type != "res":
		return
	var found := {}
	var paths := {}  # source id -> its files, in order
	for file: Dictionary in reply.result.get("files", []):
		var source_id := String(file.get("source_id", ""))
		if _linked.has(source_id):
			continue
		# A source of several files is as bad as the worst of them.
		var next := String(file.get("state", SAME))
		if next in [MISSING, UNKNOWN] or not found.has(source_id) or (next == CHANGED and found[source_id] == SAME):
			found[source_id] = next
		if not paths.has(source_id):
			paths[source_id] = PackedStringArray()
		paths[source_id].append(String(file.get("path", "")))
	_keep(found, paths)
	var located := {}
	for source_id: String in found:
		if found[source_id] == UNKNOWN:
			var kept := kept_paths(paths[source_id], _settings.drawing_paths(Session.project_id(), source_id))
			if not kept.is_empty():
				located[source_id] = kept
	for source_id: String in located:
		var detail: Dictionary = await Session.fetch_source_detail(source_id)
		var origin: Variant = detail.get("origin")
		var imported: Array = (origin as Dictionary).get("sha256", []) if origin is Dictionary else []
		var told := await _state_of(located[source_id], imported)
		if asked != _asked:
			return
		found[source_id] = told
	_found_at = located
	_take(found)


## Keeps the paths of the drawings that are where the project says, for the next time the project is opened.
func _keep(found: Dictionary, paths: Dictionary) -> void:
	var news := [false]
	var on_change := func() -> void: news[0] = true
	_settings.changed.connect(on_change)
	for source_id: String in found:
		if found[source_id] in [SAME, CHANGED]:
			_settings.set_drawing_paths(Session.project_id(), source_id, paths[source_id])
	_settings.changed.disconnect(on_change)
	if news[0]:
		_settings.save()


## The kept paths of a drawing whose project knows the `names` of its files; empty when they are of other files.
static func kept_paths(names: PackedStringArray, kept: PackedStringArray) -> PackedStringArray:
	if names.size() != kept.size():
		return PackedStringArray()
	for index in names.size():
		if names[index].get_file() != kept[index].get_file():
			return PackedStringArray()
	return kept


## Coroutine: the state of files against the SHA-256 their import recorded, read off the main thread: a drawing may be large.
func _state_of(paths: PackedStringArray, imported: Array) -> String:
	var state_now := SAME
	for index in paths.size():
		var path := paths[index]
		if not FileAccess.file_exists(path):
			return MISSING
		var stamp := [FileAccess.get_modified_time(path), FileAccess.get_size(path)]
		var held: Array = _digests.get(path, [])
		if held.slice(0, 2) != stamp:
			var out := [""]
			var task := WorkerThreadPool.add_task(func() -> void: out[0] = FileAccess.get_sha256(path))
			var root := get_tree().root
			var claim := func() -> void: WorkerThreadPool.wait_for_task_completion(task)
			root.tree_exiting.connect(claim)  # a quit in the meantime must claim the task, or the engine crashes as it frees it
			while not WorkerThreadPool.is_task_completed(task):
				await get_tree().process_frame
			root.tree_exiting.disconnect(claim)
			claim.call()
			held = stamp + out
			_digests[path] = held
		if index >= imported.size() or held[2] != String(imported[index]):
			state_now = CHANGED
	return state_now


## Coroutine: imports the source's files again with its own settings, keeping its name, its layers and its place. `changed_settings`
## replaces some of the settings (a drawing's move). Resolves to whether it did.
func refresh(source_id: String, changed_settings: Dictionary = {}) -> bool:
	if _refreshing.has(source_id):
		return false
	_refreshing[source_id] = true
	changed.emit()
	var ok: bool
	if _linked.has(source_id) and changed_settings.is_empty():
		var done := await _references.reload(source_id)
		ok = bool(done["ok"])
		if not ok and not String(done["note"]).is_empty():
			EventBus.status_message.emit(tr("“%s” was not refreshed: %s") % [String(_references.reference(source_id).get("name", "")), done["note"]])
	else:
		ok = await _refresh(source_id, changed_settings)
	_refreshing.erase(source_id)
	changed.emit()
	return ok


func _refresh(source_id: String, changed_settings: Dictionary) -> bool:
	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	var params := refresh_params(source_id, detail)
	if not params.is_empty() and _found_at.has(source_id):
		params["paths"] = Array(_found_at[source_id])
	if not params.is_empty() and _linked.has(source_id) and not _references.paths_of(source_id).is_empty():
		params["paths"] = Array(_references.paths_of(source_id))
	if params.is_empty():
		return false
	(params["settings"] as Dictionary).merge(changed_settings, true)
	EventBus.status_message.emit(tr("Reading “%s” again…") % String(detail.get("name", "")))
	var reply: IpcEnvelope = await requester.call("import.run", params)
	if reply == null or reply.type != "res":
		var sentence := Messages.of_error(reply.error) if reply != null else tr("No answer from the calculation service.")
		EventBus.status_message.emit(tr("“%s” was not refreshed: %s") % [String(detail.get("name", "")), sentence])
		return false
	_states[source_id] = SAME
	_found_at.erase(source_id)
	EventBus.sources_changed.emit(String(detail.get("kind", "")))
	EventBus.status_message.emit(ImportDialog.summary_of(reply.result, String(detail.get("kind", ""))))
	return true


## The `import.run` params that read a source's files again, from its `source.get` answer; empty for a source that has no files.
static func refresh_params(source_id: String, detail: Dictionary) -> Dictionary:
	var origin: Variant = detail.get("origin")
	if not origin is Dictionary or (origin as Dictionary).get("paths", []).is_empty():
		return {}
	return {
		"paths": Array((origin as Dictionary)["paths"]), "kind": String(detail.get("kind", "")), "format_id": String(detail.get("format_id", "")),
		"settings": (detail.get("settings", {}) as Dictionary).duplicate(true), "name": String(detail.get("name", "")), "reimport_of": source_id,
	}


func _on_project_changed() -> void:
	_asked += 1
	_take({})
	check()


func _take(found: Dictionary) -> void:
	if found == _states:
		return
	_states = found
	changed.emit()

class_name DxfFiles
extends Node
## The files of the project's DXF sources (T-283, contract 1): whether each is on disk as it was imported (`dxf.files`), and the refresh
## that imports a changed one again with the settings it has. The Layers panel owns one and shows the state in the source's row.
##
## The state is asked for when the source list changes and when the application's window takes the focus again, which is when a drawing
## has been saved in another program. A project without a DXF source asks nothing.

## The state of a file is new.
signal changed

const FORMAT_ID := "dxf"
const SAME := "same"
const CHANGED := "changed"
const MISSING := "missing"
const UNKNOWN := "unknown"  # a project opened from its file knows the drawing's name only
const IMPORT_TIMEOUT_SEC := 1800.0

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params, IMPORT_TIMEOUT_SEC)

var _states := {}  # source id -> state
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


## "same", "changed", "missing" or "unknown"; "same" while it is not known.
func state(source_id: String) -> String:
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
	if not has_dxf(Session.sources()):
		_take({})
		return
	_asked += 1
	var asked := _asked
	var reply: IpcEnvelope = await requester.call("dxf.files", {})
	if asked != _asked or reply == null or reply.type != "res":
		return
	var found := {}
	for file: Dictionary in reply.result.get("files", []):
		var source_id := String(file.get("source_id", ""))
		# A source of several files is as bad as the worst of them.
		var next := String(file.get("state", SAME))
		if next in [MISSING, UNKNOWN] or not found.has(source_id) or (next == CHANGED and found[source_id] == SAME):
			found[source_id] = next
	_take(found)


## Coroutine: imports the source's files again with its own settings, keeping its name, its layers and its place. `changed_settings`
## replaces some of the settings (a drawing's move). Resolves to whether it did.
func refresh(source_id: String, changed_settings: Dictionary = {}) -> bool:
	if _refreshing.has(source_id):
		return false
	_refreshing[source_id] = true
	changed.emit()
	var ok := await _refresh(source_id, changed_settings)
	_refreshing.erase(source_id)
	changed.emit()
	return ok


func _refresh(source_id: String, changed_settings: Dictionary) -> bool:
	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	var params := refresh_params(source_id, detail)
	if params.is_empty():
		return false
	(params["settings"] as Dictionary).merge(changed_settings, true)
	EventBus.status_message.emit(tr("Reading “%s” again…") % String(detail.get("name", "")))
	var reply: IpcEnvelope = await requester.call("import.run", params)
	if reply == null or reply.type != "res":
		var sentence := Messages.of_error(reply.error) if reply != null else tr("No answer from the backend.")
		EventBus.status_message.emit(tr("“%s” was not refreshed: %s") % [String(detail.get("name", "")), sentence])
		return false
	_states[source_id] = SAME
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

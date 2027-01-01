class_name ReferenceStore
extends Node
## The project's references as the client knows them (T-312): the answer of `reference.list`, asked for again when the source list or the
## project's file changes and when the backend says that a file changed (`reference.changed`), and the commands that change a reference.
## The backend looks at the files after an open; [method check] asks it again when the window takes the focus, which is when somebody has
## saved a drawing in another program.
##
## A named folder's place on this computer comes from `reference.roots`. It is needed for "Show in folder" and for the words of the
## import dialog, and is never shown in anything that leaves this computer.

## The references, the sizes or the named folders are new.
signal changed()
## A command began or ended; `source_id` is "" for a check of all.
signal busy_changed()
## A reload took the changed files; the shell lists what changed.
signal reloaded(source_id: String, result: Dictionary)

const QUICK_TIMEOUT_SEC := 60.0
const FILES_TIMEOUT_SEC := 1800.0
const CANCELLED_CODE := "E_CANCELLED"
const EVENT := "reference.changed"
## The commands that read or write whole files, and so may take minutes.
const SLOW: Array[String] = ["reference.check", "reference.set_storage", "reference.locate", "reference.reload", "project.pack"]

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a fake.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	if method == "job.cancel":
		return await Backend.cancel_job(String(params.get("job_id", "")))
	return await Backend.request(method, params, FILES_TIMEOUT_SEC if method in SLOW else QUICK_TIMEOUT_SEC)
## `func() -> bool`: whether a request can be sent now. Tests replace it with the requester.
var online: Callable = func() -> bool: return Backend.state() == Backend.State.READY
## `func() -> String`: a new job id.
var job_ids: Callable = func() -> String: return Backend.new_job_id()

var _references: Array[Dictionary] = []
var _roots: Array[Dictionary] = []  # {name, mapped}
var _folders := {}  # a named folder's name -> its absolute place on this computer
var _project_bytes := 0
var _embedded_bytes := 0
var _asked := 0
var _queued := false
var _busy := {}  # source id, or "" for a check of all -> the job's id, "" for a command that is no job
var _known := false


func _init() -> void:
	name = "ReferenceStore"


func _ready() -> void:
	EventBus.source_list_changed.connect(_queue_refresh)
	EventBus.project_state_changed.connect(_queue_refresh)
	EventBus.project_changed.connect(_on_project_changed)
	Backend.event_received.connect(_on_backend_event)


func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_IN and is_inside_tree() and has_linked():
		check()


# --- what is known --------------------------------------------------------------------------------------------

func references() -> Array[Dictionary]:
	return _references


## The reference of a source, or {} when the source has none here.
func reference(source_id: String) -> Dictionary:
	for entry in _references:
		if String(entry.get("source_id", "")) == source_id:
			return entry
	return {}


## Whether the backend has answered for this project: before that nothing is said about any file.
func is_known() -> bool:
	return _known


func is_linked(source_id: String) -> bool:
	return String(reference(source_id).get("storage", "")) == ReferenceText.LINKED


func has_linked() -> bool:
	return _references.any(func(entry: Dictionary) -> bool: return String(entry.get("storage", "")) == ReferenceText.LINKED)


## The named folders the project or this computer knows: `{name, mapped}` each.
func roots() -> Array[Dictionary]:
	return _roots


## name -> absolute folder, for the named folders that have a place on this computer.
func folders() -> Dictionary:
	return _folders


func project_bytes() -> int:
	return _project_bytes


func embedded_bytes() -> int:
	return _embedded_bytes


func linked_bytes() -> int:
	var sum := 0
	for entry in _references:
		if String(entry.get("storage", "")) == ReferenceText.LINKED:
			sum += int(entry.get("bytes", 0))
	return sum


## How many references are in one of `states`.
func count_in(states: Array[String]) -> int:
	return _references.filter(func(entry: Dictionary) -> bool:
		return String(entry.get("storage", "")) == ReferenceText.LINKED and String(entry.get("state", "")) in states).size()


## The project's file, or "" while it was never saved.
func project_path() -> String:
	var path: Variant = Session.project_state().get("path")
	return String(path) if path != null else ""


## The absolute paths of a linked source's files on this computer, in their order; empty when one of them is not known here.
func paths_of(source_id: String) -> PackedStringArray:
	var found := PackedStringArray()
	for file: Dictionary in reference(source_id).get("files", []):
		var path := ReferencePlaces.on_disk(file, project_path(), _folders)
		if path.is_empty():
			return PackedStringArray()
		found.append(path)
	return found


## Coroutine: the first file of a linked source on this computer, or "" when it is not there. A link that only this computer knows names no
## folder, so the place the import read it from is asked for.
func first_file(source_id: String) -> String:
	var known := paths_of(source_id)
	if known.is_empty():
		var detail: Dictionary = await Session.fetch_source_detail(source_id)
		var origin: Variant = detail.get("origin")
		known = PackedStringArray((origin as Dictionary).get("paths", [])) if origin is Dictionary else known
	return known[0] if not known.is_empty() and known[0].is_absolute_path() and FileAccess.file_exists(known[0]) else ""


## Whether a command runs for the source, or a check of all for "".
func is_busy(source_id: String) -> bool:
	return _busy.has(source_id)


# --- asking and changing --------------------------------------------------------------------------------------

## Coroutine: asks for the list again. A failure leaves what is known: the next change asks again.
func refresh() -> void:
	if Session.project_id().is_empty() or not online.call():
		return
	_asked += 1
	var asked := _asked
	var reply: IpcEnvelope = await requester.call("reference.list", {})
	if asked != _asked or reply == null or reply.type != "res":
		return
	_take(reply.result)
	await read_roots()


## Coroutine: has the files of `source_ids` looked at, of every linked source when it is empty. Resolves to an outcome (see [method _run]).
func check(source_ids: PackedStringArray = PackedStringArray()) -> Dictionary:
	if is_busy("") or not online.call():
		return _outcome(false, "")
	var params := {}
	if not source_ids.is_empty():
		params["source_ids"] = Array(source_ids)
	var done := await _run("", "reference.check", params, true)
	if bool(done["ok"]):
		_take(done["result"])
		await read_roots()
	return done


## Coroutine: embeds a linked source, or writes an embedded one's files to `folder` ("" is the folder beside the project) and links them.
func set_storage(source_id: String, storage: String, folder := "") -> Dictionary:
	var params := {"source_id": source_id, "storage": storage}
	if not folder.is_empty():
		params["folder"] = folder
	return _replaced(await _run(source_id, "reference.set_storage", params, false))


## Coroutine: tells where a source's files are, in `folder`, or `files` as name -> absolute path.
func locate(source_id: String, folder: String, files: Dictionary = {}) -> Dictionary:
	var params := {"source_id": source_id}
	if files.is_empty():
		params["folder"] = folder
	else:
		params["files"] = files
	return _replaced(await _run(source_id, "reference.locate", params, false))


## Coroutine: takes the changed files of a source as they are now.
func reload(source_id: String) -> Dictionary:
	var entry := reference(source_id)
	var done := await _run(source_id, "reference.reload", {"source_id": source_id}, true)
	if not bool(done["ok"]):
		return done
	var result: Dictionary = done["result"]
	_replace(result.get("reference", {}))
	EventBus.sources_changed.emit(String(entry.get("kind", "")))
	EventBus.status_message.emit(ReferenceText.reloaded(String(entry.get("name", "")), result))
	reloaded.emit(source_id, result)
	return done


## Coroutine: sets the container fields of a source, all of them at once.
func set_info(source_id: String, info: Dictionary) -> Dictionary:
	return _replaced(await _run(source_id, "reference.set_info", {"source_id": source_id, "info": info}, false))


## Coroutine: reads the named folders of this computer.
func read_roots() -> void:
	if online.call():
		_take_folders(await requester.call("reference.roots", {}))


## Coroutine: gives a named folder its place on this computer, or forgets it when `folder` is "". The links that name it are looked at
## again.
func set_root(root: String, folder: String) -> Dictionary:
	var done := await _run("root:" + root, "reference.set_root", {"name": root, "folder": folder if not folder.is_empty() else null}, false)
	if bool(done["ok"]):
		_take_roots(done["result"])
		if has_linked():
			await check()
		else:
			await refresh()
	return done


## Coroutine: writes the project with its linked files to `path`, in the form "zip", "folder" or "single".
func pack(path: String, form: String, overwrite := false) -> Dictionary:
	var params := {"path": path, "form": form}
	if overwrite:
		params["overwrite"] = true
	return await _run(PackDialog.JOB, "project.pack", params, true)


## The id of the job that runs for the source (or under another key of [method _run]), or "".
func job_of(key: String) -> String:
	return String(_busy.get(key, ""))


## Coroutine: stops the job that runs for the source, or the check of all for "".
func cancel(source_id: String) -> void:
	var job := job_of(source_id)
	if not job.is_empty():
		await requester.call("job.cancel", {"job_id": job})


## Sends one command. Resolves to `{ok, cancelled, key, note, result}`; `note` is the refusal in the user's language, `key` its key.
func _run(key: String, method: String, params: Dictionary, job: bool) -> Dictionary:
	if _busy.has(key):
		return _outcome(false, "")
	_busy[key] = String(job_ids.call()) if job else ""
	if job:
		params["job_id"] = _busy[key]
	busy_changed.emit()
	var reply: IpcEnvelope = await requester.call(method, params)
	_busy.erase(key)
	busy_changed.emit()
	if reply == null:
		return _outcome(false, tr("No answer from the calculation service."))
	if reply.type != "res":
		var cancelled := String(reply.error.get("code", "")) == CANCELLED_CODE
		var refused := _outcome(false, tr("Stopped; nothing was changed.") if cancelled else Messages.of_error(reply.error))
		refused["cancelled"] = cancelled
		refused["key"] = String(reply.error.get("key", ""))
		return refused
	var done := _outcome(true, "")
	done["result"] = reply.result
	return done


func _outcome(ok: bool, note: String) -> Dictionary:
	return {"ok": ok, "cancelled": false, "key": "", "note": note, "result": {}}


## A command's answer is the one reference as it is now; the list is asked for again, since the sizes moved too.
func _replaced(done: Dictionary) -> Dictionary:
	if bool(done["ok"]):
		_replace(done["result"])
		_queue_refresh()
	return done


func _replace(entry: Dictionary) -> void:
	for index in _references.size():
		if _references[index].get("source_id") == entry.get("source_id"):
			_references[index] = entry.duplicate(true)
			changed.emit()
			return


func _queue_refresh() -> void:
	if _queued:
		return
	_queued = true
	_run_refresh.call_deferred()


func _run_refresh() -> void:
	_queued = false
	refresh()


func _on_project_changed() -> void:
	_asked += 1
	_known = false
	_references = []
	_roots = []
	_project_bytes = 0
	_embedded_bytes = 0
	changed.emit()
	_queue_refresh()


func _on_backend_event(envelope: IpcEnvelope) -> void:
	if envelope.method == EVENT:
		_queue_refresh()


func _take(result: Dictionary) -> void:
	_known = true
	_references.assign((result.get("references", []) as Array).duplicate(true))
	_roots.assign((result.get("roots", []) as Array).duplicate(true))
	_project_bytes = int(result.get("project_bytes", 0))
	_embedded_bytes = int(result.get("embedded_bytes", 0))
	changed.emit()


func _take_folders(reply: IpcEnvelope) -> void:
	if reply != null and reply.type == "res":
		_take_roots(reply.result)


func _take_roots(result: Dictionary) -> void:
	_folders = {}
	var named := {}
	for entry: Dictionary in result.get("roots", []):
		named[String(entry.get("name", ""))] = true
	# A name that only a link of the project uses stays listed, so that it can be set.
	_roots = _roots.filter(func(entry: Dictionary) -> bool: return not named.has(String(entry["name"])))
	for entry in _roots:
		entry["mapped"] = false
	for entry: Dictionary in result.get("roots", []):
		var folder: Variant = entry.get("folder")
		var root := String(entry.get("name", ""))
		_roots.append({"name": root, "mapped": folder != null})
		if folder != null:
			_folders[root] = String(folder)
	_roots.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return String(a["name"]) < String(b["name"]))
	changed.emit()

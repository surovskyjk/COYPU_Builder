class_name TimetableStore
extends Node
## The project's timetables as the client holds them (T-311): their list, the one that is open, the edits on their way to the backend and the
## last check.
##
## An edit changes the open copy at once and joins a queue, one `timetable.edit` at a time in the order they were made, so a person types on
## while the backend stores. A refused edit takes the ones after it with it: the timetable is read again and the reason is told. A change
## that is not ours, an undo or another person's, reads it again too. Once the queue is empty the timetable is checked.
##
## Nothing is read before the first [method open] or [method refresh]: the owner calls them when its table is first shown.

## The list of timetables was read: [method entries].
signal listed()
## Another timetable is open, or none.
signal opened()
## The open timetable changed. `moved` when it was read again, so nothing may be taken to be where it was.
signal changed(moved: bool)
## The last check is another one: [method issues], [method summary].
signal checked()
## Something to tell the user, already translated.
signal said(text: String)

const CHECK_DELAY_S := 0.35

## `(method, params) -> IpcEnvelope`, a coroutine.
var requester := Callable()
var min_layover_s := 180.0

var data: TimetableData
var _entries: Array = []
var _queue: Array[Dictionary] = []
var _sending := false
var _stale := false
var _own_revision := -1
var _latest_revision := -1
var _reading := 0
var _check_wait := 0.0
var _checking := false
var _check_again := false
var _issues: Array = []
var _issue_count := 0
var _summary := {}  # day type code -> DayTypeSummaryDTO
var _requests := {}  # method -> how many were sent


func _init() -> void:
	name = "TimetableStore"
	set_process(false)


func entries() -> Array:
	return _entries


func issues() -> Array:
	return _issues


func issue_count() -> int:
	return _issue_count


func summary(day: String) -> Dictionary:
	return _summary.get(day, {})


func is_idle() -> bool:
	return _queue.is_empty() and not _sending and _reading == 0


func sent(method: String) -> int:
	return int(_requests.get(method, 0))


## Coroutine. One request; null when the node left the tree meanwhile.
func ask(method: String, params: Dictionary) -> IpcEnvelope:
	_requests[method] = sent(method) + 1
	var reply: IpcEnvelope = await requester.call(method, params)
	return reply if is_inside_tree() else null


## Coroutine. As [method ask], for a dialog: the result, or an empty Dictionary with the reason in `error` for a refusal.
func result_of(method: String, params: Dictionary) -> Dictionary:
	await drained()
	var reply := await ask(method, params)
	if reply == null:
		return {"error": ""}
	return reply.result if reply.type == "res" else {"error": Messages.of_error(reply.error)}


## Coroutine. Ends once every edit made so far is stored.
func drained() -> void:
	while is_inside_tree() and not (_queue.is_empty() and not _sending):
		await get_tree().process_frame


## Forgets everything: another project is open, or none.
func reset() -> void:
	_entries = []
	_queue.clear()
	_own_revision = -1
	_latest_revision = -1
	listed.emit()
	_show(null)


# --- reading ------------------------------------------------------------------------------------------------------------------------------

## Coroutine. Reads the list, and the open timetable again when it is still there; else opens the first one.
func refresh() -> void:
	_reading += 1
	var reply := await ask("timetable.list", {})
	_reading -= 1
	if reply == null or reply.type != "res":
		return
	_entries = reply.result.get("timetables", [])
	listed.emit()
	var ids := _entries.map(func(entry: Dictionary) -> String: return String(entry["id"]))
	var readable := _entries.find_custom(func(entry: Dictionary) -> bool: return entry.get("problem") == null)
	if data != null and ids.has(data.id):
		await reload()
	elif readable >= 0:
		await open(ids[readable])
	elif data != null:
		_show(null)


## Coroutine. Opens the timetable `timetable_id`.
func open(timetable_id: String) -> bool:
	await drained()
	var read := await _read(timetable_id)
	if read == null:
		return false
	_show(read)
	return true


## Coroutine. Reads the open timetable again.
func reload() -> void:
	if data == null:
		return
	var wanted := data.id
	var read := await _read(wanted)
	if data == null or data.id != wanted:
		return
	if read == null:
		_stale = false
		return
	if not _queue.is_empty() or _sending:
		_stale = true  # typed on meanwhile: read once more after those edits
		return
	_stale = false
	data = read
	changed.emit(true)
	_check_soon()


func _read(timetable_id: String) -> TimetableData:
	_reading += 1
	var reply := await ask("timetable.get", {"id": timetable_id})
	_reading -= 1
	if reply == null or reply.type != "res":
		return null
	return TimetableData.of(reply.result)


func _show(read: TimetableData) -> void:
	data = read
	_stale = false
	_issues = []
	_issue_count = 0
	_summary = {}
	opened.emit()
	checked.emit()
	_check_soon()


## A `document.changed`: the list is read again, and the open timetable when the change names it and no edit of ours made it.
func on_document_changed(change: Dictionary) -> void:
	var at := int(change.get("revision", 0))
	_latest_revision = maxi(_latest_revision, at)
	if at <= _own_revision:
		return  # an edit of ours, whose reply came first
	if _sending:
		return  # judged once the edit is stored, by its revision
	var named: Array = []
	for part: String in ["added", "changed", "removed"]:
		named.append_array(change.get(part, []))
	if bool(change.get("full", false)) or data == null or named.has(data.id) or _entries.any(func(entry: Dictionary) -> bool: return named.has(entry["id"])):
		refresh()


# --- changing -----------------------------------------------------------------------------------------------------------------------------

## Makes an edit: `timetable.edit`'s parameters without the id. `moved` as [signal changed] has it.
func edit(params: Dictionary, moved := false) -> void:
	if data == null or params.is_empty():
		return
	data.apply(params)
	changed.emit(moved)
	var sent_params := params.duplicate()
	sent_params["id"] = data.id
	_queue.append(sent_params)
	_pump()


func _pump() -> void:
	if _sending:
		return
	_sending = true
	var refused := ""
	while not _queue.is_empty():
		var params: Dictionary = _queue.pop_front()
		var reply := await ask("timetable.edit", params)
		if reply == null:
			_sending = false
			return
		if reply.type != "res":
			refused = Messages.of_error(reply.error)
			_queue.clear()
			_stale = true
			break
		_own_revision = int(reply.result.get("revision", _own_revision))
	_sending = false
	if not refused.is_empty():
		said.emit(tr("The change was not stored. %s") % refused)
	if _latest_revision > _own_revision and _own_revision >= 0:
		_stale = true
	_latest_revision = _own_revision
	if _stale:
		await refresh()
	else:
		_check_soon()


# --- checking -----------------------------------------------------------------------------------------------------------------------------

func _check_soon() -> void:
	if data != null:
		_check_wait = CHECK_DELAY_S
		set_process(true)


func _process(delta: float) -> void:
	_check_wait -= delta
	if _check_wait <= 0.0:
		set_process(false)
		check()


## Coroutine. Checks the open timetable. A check asked for while one runs follows it.
func check() -> void:
	if data == null:
		return
	if _checking or _sending:
		_check_again = true
		return
	_checking = true
	var wanted := data.id
	var reply := await ask("timetable.check", {"id": wanted, "min_layover_s": min_layover_s})
	_checking = false
	if reply == null or data == null:
		return
	if data.id == wanted and reply.type == "res" and _queue.is_empty() and not _sending:
		_issues = reply.result.get("issues", [])
		_issue_count = int(reply.result.get("issue_count", _issues.size()))
		_summary = {}
		for day: Dictionary in reply.result.get("summary", []):
			_summary[String(day["day_type"])] = day
		checked.emit()
	if _check_again:
		_check_again = false
		_check_soon()

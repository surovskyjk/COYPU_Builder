class_name IfcAlignmentImport
extends Node
## "Import IFC alignments…" (T-227): picks an IFC 4.3 file and sends `import.ifc_alignments`. When the file's alignments
## were imported before (`ifc.already_imported`), the user is asked whether to replace them; a yes sends the import again
## with `reimport`, and its `changes` open in the change report ([signal report_ready]). A refusal is said in the status
## line as its key's sentence. The alignments themselves reach the panes through the `document.changed` the import sends.

## A re-import changed segments: the shell opens the change report with `report` (the change report's dictionary).
signal report_ready(source_name: String, report: Dictionary)

const METHOD := "import.ifc_alignments"
const ALREADY_IMPORTED_KEY := "ifc.already_imported"
const IMPORT_TIMEOUT_SEC := 600.0
const TAB_OF_CHANGE := {"added": "added", "changed": "changed", "removed": "removed"}

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params, IMPORT_TIMEOUT_SEC)
## Optional `func() -> String` (a coroutine allowed) that picks the file instead of the file dialog; tests set it.
var path_picker: Callable
## Optional `func(names: PackedStringArray) -> bool` (a coroutine allowed) that answers "replace them?"; tests set it.
var reimport_decider: Callable

var _file_dialog: FileDialog
var _confirm: ConfirmationDialog
var _picked := ""
var _picking := false
var _answer := 0
var _busy := false


func _ready() -> void:
	name = "IfcAlignmentImport"
	_file_dialog = FileDialog.new()
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_file_dialog.use_native_dialog = true
	_file_dialog.title = tr("Import IFC alignments")
	_file_dialog.add_filter("*.ifc", "IFC")
	_file_dialog.file_selected.connect(func(path: String) -> void:
		_picked = path
		_picking = false)
	_file_dialog.canceled.connect(func() -> void: _picking = false)
	add_child(_file_dialog)
	_confirm = ConfirmationDialog.new()
	_confirm.title = tr("Replace the imported alignments?")
	_confirm.ok_button_text = tr("Replace and show the changes")
	_confirm.cancel_button_text = tr("Keep them")
	_confirm.confirmed.connect(func() -> void: _answer = 1)
	_confirm.canceled.connect(func() -> void: _answer = -1)
	add_child(_confirm)


# --- pure helpers (unit-tested) ------------------------------------------------------------------------------

## The change report of a re-import's result, in the shape [ChangeReportDialog] shows: one item per changed segment, keyed
## "<layout> <number>", with its alignment's name as its subclass, in the Added, Changed and Removed tabs. An alignment that
## was replaced with no changed segment counts as unchanged.
static func change_report(result: Dictionary) -> Dictionary:
	var names := {}
	var replaced := 0
	for entry: Variant in result.get("alignments", []):
		if entry is Dictionary:
			names[String(entry.get("alignment_id", ""))] = String(entry.get("name", ""))
			if bool(entry.get("replaced", false)):
				replaced += 1
	var report := {"added": [], "changed": [], "removed": [], "added_count": 0, "changed_count": 0, "removed_count": 0}
	var touched := 0
	for change: Variant in result.get("changes", []):
		if not change is Dictionary:
			continue
		var alignment_id := String(change.get("alignment_id", ""))
		var segments: Array = change.get("segments", [])
		if not segments.is_empty():
			touched += 1
		for segment: Variant in segments:
			if not segment is Dictionary:
				continue
			var mode := String(TAB_OF_CHANGE.get(String(segment.get("change", "")), "changed"))
			(report[mode] as Array).append({
				"id": alignment_id,
				"key": segment_key(segment),
				"subclass": String(names.get(alignment_id, "")),
				"detail": segment_detail(segment),
			})
			report["%s_count" % mode] = int(report["%s_count" % mode]) + 1
	report["unchanged_count"] = maxi(replaced - touched, 0)
	return report


## The key of one changed segment: its layout's name and its number from 1, as "horizontal 3".
static func segment_key(segment: Dictionary) -> String:
	var layouts := {
		"horizontal": TranslationServer.translate("horizontal"),
		"vertical": TranslationServer.translate("vertical"),
		"cant": TranslationServer.translate("cant"),
	}
	var layout := String(segment.get("layout", ""))
	return TranslationServer.translate("%s %s") % [String(layouts.get(layout, layout)), Fmt.count(int(segment.get("index", 0)) + 1)]


## The tooltip line of one changed segment: its type before and after, as "LINE → CIRCULARARC" ("–" for none).
static func segment_detail(segment: Dictionary) -> String:
	var before: Variant = segment.get("before")
	var after: Variant = segment.get("after")
	var was := String((before as Dictionary).get("type", "")) if before is Dictionary else "–"
	var now := String((after as Dictionary).get("type", "")) if after is Dictionary else "–"
	return TranslationServer.translate("%s → %s") % [was, now]


## Whether a re-import's result has any changed segment.
static func has_changes(result: Dictionary) -> bool:
	for change: Variant in result.get("changes", []):
		if change is Dictionary and not (change.get("segments", []) as Array).is_empty():
			return true
	return false


## The status line of a finished import.
static func status_line(file_name: String, result: Dictionary) -> String:
	var count := (result.get("alignments", []) as Array).size()
	if (result.get("changes", []) as Array).is_empty():
		return TranslationServer.translate_plural("'%s' imported: %s alignment.", "'%s' imported: %s alignments.", count) % [file_name, Fmt.count(count, true)]
	var largest := 0.0
	for change: Variant in result.get("changes", []):
		if change is Dictionary and change.get("max_position_m") != null:
			largest = maxf(largest, float(change["max_position_m"]))
	return TranslationServer.translate_plural("'%s' re-imported: %s alignment replaced, largest move %s.",
		"'%s' re-imported: %s alignments replaced, largest move %s.", count) % [
		file_name, Fmt.count(count, true), Fmt.length_m(largest, 3)]


# --- the flow ---------------------------------------------------------------------------------------------------

func is_busy() -> bool:
	return _busy


## Coroutine: picks a file, then imports it ([method import_path]). Nothing happens when the pick is cancelled.
func run() -> Dictionary:
	if _busy:
		return {}
	var path := await _pick()
	if path.is_empty():
		return {}
	return await import_path(path)


## Coroutine: imports `path`; on `ifc.already_imported` asks, and with a yes imports again with `reimport`. Resolves to
## `{"ok", "result", "message", "reimport"}`.
func import_path(path: String) -> Dictionary:
	_busy = true
	var name_shown := path.get_file()
	EventBus.status_message.emit(tr("Importing the alignments of '%s'…") % name_shown)
	var reply: IpcEnvelope = await requester.call(METHOD, {"path": path, "job_id": Backend.new_job_id()})
	var reimport := false
	if reply.type != "res" and String(reply.error.get("key", "")) == ALREADY_IMPORTED_KEY:
		if not await _ask_replace(PackedStringArray([String((reply.error.get("args", {}) as Dictionary).get("alignment", name_shown))])):
			_busy = false
			EventBus.status_message.emit(tr("The alignments of '%s' were kept as they are.") % name_shown)
			return {"ok": false, "result": {}, "message": "", "reimport": false}
		reimport = true
		reply = await requester.call(METHOD, {"path": path, "reimport": true, "job_id": Backend.new_job_id()})
	_busy = false
	if reply.type != "res":
		var sentence := tr("Could not import the IFC alignments: %s") % Messages.of_error(reply.error)
		EventBus.status_message.emit(sentence)
		return {"ok": false, "result": {}, "message": sentence, "reimport": reimport}
	var result: Dictionary = reply.result
	var line := status_line(name_shown, result)
	EventBus.status_message.emit(line)
	if reimport:
		report_ready.emit(name_shown, change_report(result))
	return {"ok": true, "result": result, "message": line, "reimport": reimport}


func _pick() -> String:
	if path_picker.is_valid():
		return String(await path_picker.call())
	_picked = ""
	_picking = true
	_file_dialog.popup_file_dialog()
	while _picking:
		await get_tree().process_frame
	return _picked


func _ask_replace(names: PackedStringArray) -> bool:
	if reimport_decider.is_valid():
		return bool(await reimport_decider.call(names))
	_confirm.dialog_text = tr("These alignments were imported from IFC before:\n\n%s\n\nReplace them with the file's and show what changed? Designs derived from them stay as they are.") % "\n".join(names)
	_answer = 0
	_confirm.popup_centered()
	while _answer == 0:
		await get_tree().process_frame
	return _answer > 0

class_name TemplateImport
extends Node
## "Import template…" (T-221 A, contract 7): a file dialog, then the file's text sent as it is with `drawing.import_definition`. The
## backend reads the definition (a sheet template, a drawing style or a drawing set) and holds it by its hash. A refusal is shown in a
## message box as its key's sentence, which names the line and the column the reader stopped at.

## The definition was imported: `result` is the answer (`hash`, `kind`, `name`, `builtin`), `summary` the status-bar line.
signal imported(result: Dictionary, summary: String)
## The import was refused: `sentence` is shown.
signal refused(sentence: String)

const PATTERNS := "*.yaml, *.yml"
## A definition file is small; the reader is quick.
const IMPORT_TIMEOUT_SEC := 60.0

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable

var _session: SheetsSession
var _file_dialog: FileDialog
var _message: AcceptDialog


func _init() -> void:
	name = "TemplateImport"
	_file_dialog = FileDialog.new()
	_file_dialog.name = "TemplateFileDialog"
	_file_dialog.title = tr("Import a drawing definition")
	_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.use_native_dialog = true
	_file_dialog.filters = PackedStringArray(["%s ; %s" % [PATTERNS, tr("Sheet templates, drawing styles and drawing sets")]])
	_file_dialog.file_selected.connect(func(path: String) -> void: import_file(path))
	_message = AcceptDialog.new()
	_message.name = "TemplateImportMessage"
	_message.title = tr("Import a drawing definition")
	_message.dialog_autowrap = true
	_message.min_size = Vector2i(480, 0)


func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE:
		for window: Variant in [_file_dialog, _message]:
			if is_instance_valid(window) and not (window as Window).is_inside_tree():
				(window as Window).free()


func setup(session: SheetsSession, host: Node) -> void:
	_session = session
	if not requester.is_valid():
		requester = func(method: String, params: Dictionary) -> IpcEnvelope:
			return await _session.send(method, params, IMPORT_TIMEOUT_SEC)
	host.add_child(_file_dialog)
	host.add_child(_message)


func file_dialog() -> FileDialog:
	return _file_dialog


func message_dialog() -> AcceptDialog:
	return _message


func windows() -> Array[Window]:
	return [_file_dialog, _message]


## Opens the file dialog.
func open() -> void:
	_file_dialog.popup_centered_ratio(0.6)


## Coroutine: reads the file at `path` and imports its text. Resolves to `{"ok", "message", "result"}`.
func import_file(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return _refuse(tr("The file %s could not be read.") % path)
	var text := FileAccess.get_file_as_string(path)
	if text.is_empty() and FileAccess.get_open_error() != OK:
		return _refuse(tr("The file %s could not be read.") % path)
	return await import_text(text)


## Coroutine: sends `text` with `drawing.import_definition`. A refusal is shown with the line and column the backend names.
func import_text(text: String) -> Dictionary:
	var reply: IpcEnvelope = await requester.call("drawing.import_definition", {"text": text})
	if reply == null or reply.type != "res":
		return _refuse(Messages.of_error(reply.error) if reply != null else tr("No answer from the calculation service."))
	var result: Dictionary = reply.result
	var summary := tr("Imported %s: %s") % [kind_title(String(result.get("kind", ""))), String(result.get("name", ""))]
	if _session != null:
		_session.refresh_templates()
	imported.emit(result, summary)
	return {"ok": true, "message": summary, "result": result}


## The title of a definition kind, as the user reads it.
static func kind_title(kind: String) -> String:
	match kind:
		"sheet":
			return TranslationServer.translate("sheet template")
		"drawing_style":
			return TranslationServer.translate("drawing style")
		"drawing_set":
			return TranslationServer.translate("drawing set")
	return kind


func _refuse(sentence: String) -> Dictionary:
	_message.dialog_text = sentence
	if _message.is_inside_tree():
		_message.popup_centered()
	refused.emit(sentence)
	return {"ok": false, "message": sentence, "result": {}}

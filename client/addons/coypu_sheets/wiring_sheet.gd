class_name WiringSheet
extends RefCounted
## The sheet of the wiring scheme (T-282, contract 8): the one the project has, or a new one made of `sheet.create` and one
## `viewport.add` of the kind `wiring_scheme`. The sheet's drawing area is not known before it is composed, so the viewport takes the
## area of the built-in template it is made with.

const KIND := "wiring_scheme"
const TEMPLATE := "a3_landscape"
const RECT: Array = [20.0, 145.0, 390.0, 142.0]
const STYLE := "neutral"
const STYLE_CS := "neutral_cs"

var _session: SheetsSession
var _set := ""


func _init(session: SheetsSession, set_id: String) -> void:
	_session = session
	_set = set_id


## Coroutine. Finds the sheet or makes it, and gives its id to `show`.
func open(show: Callable) -> void:
	await _session.refresh_list()  # the page may never have been shown, so its sheets not read
	var id := await _found()
	if id.is_empty():
		id = await _made()
	if not id.is_empty():
		show.call(id)


func _found() -> String:
	for entry: Dictionary in _session.sets():
		for summary: Dictionary in entry.get("sheets", []):
			var reply := await _session.send("sheet.get", {"sheet_id": String(summary.get("id", ""))})
			if reply == null or reply.type != "res":
				continue
			for viewport: Dictionary in reply.result.get("viewports", []):
				if String(viewport.get("kind", "")) == KIND:
					return String(summary.get("id", ""))
	return ""


func _made() -> String:
	if _set.is_empty():
		var made := await _send("sheet_set.create", {"name": TranslationServer.translate("Cables")})
		if made.is_empty():
			return ""
		_set = String(made.get("sheet_set_id", ""))
	var czech := TranslationServer.get_locale().begins_with("cs")
	var sheet := await _send("sheet.create", {
		"sheet_set_id": _set, "title": TranslationServer.translate("Wiring scheme"), "template": TEMPLATE,
		"style": STYLE_CS if czech else STYLE,
	})
	var id := String(sheet.get("sheet_id", ""))
	if id.is_empty():
		return ""
	await _send("viewport.add", {"sheet_id": id, "viewport": {"kind": KIND, "rect": RECT, "scale_n": 1, "target": {"kind": "none"}}})
	return id


## Coroutine. The result of a command, or an empty dictionary with the refusal in the status line.
func _send(method: String, params: Dictionary) -> Dictionary:
	var reply := await _session.send(method, params)
	if reply == null or reply.type != "res":
		EventBus.status_message.emit(Messages.of_error(reply.error) if reply != null else TranslationServer.translate("The sheet could not be made."))
		return {}
	return reply.result

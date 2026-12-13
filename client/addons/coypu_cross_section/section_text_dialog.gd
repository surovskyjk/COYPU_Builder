class_name SectionTextDialog
extends ConfirmationDialog
## "Edit as text" (T-180, contract 4): a section's whole file in an editor with line numbers. Save sends the text with
## `section.replace_text`; the backend loads it as `section.list` would and refuses a file it cannot load. A refusal lists its position as
## `line:column` with its sentence, and a click on it puts the caret there; nothing changes until a save is accepted. A built-in section
## opens read only.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

## The text was saved: the section is stored under `section_ref` now.
signal saved(previous_ref: String, section_ref: String)

const REFUSED_KEY := "section.refused"
const MIN_SIZE := Vector2i(640, 480)

var _request := Callable()
var _section_ref := ""
var _read_only := false
var _editor: CodeEdit
var _errors: ItemList
var _sending := false


func _init() -> void:
	name = "SectionTextDialog"
	title = tr("Section file")
	dialog_hide_on_ok = false
	ok_button_text = tr("Save")
	min_size = MIN_SIZE
	var box := VBoxContainer.new()
	box.name = "Body"
	_editor = CodeEdit.new()
	_editor.name = "Editor"
	_editor.gutters_draw_line_numbers = true
	_editor.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_editor.custom_minimum_size = Vector2(600.0, 340.0)
	_editor.indent_use_spaces = true
	_editor.indent_size = 2
	box.add_child(_editor)
	_errors = ItemList.new()
	_errors.name = "Errors"
	_errors.custom_minimum_size = Vector2(0.0, 64.0)
	_errors.auto_height = true
	_errors.item_clicked.connect(func(index: int, _at: Vector2, _button: int) -> void: jump_to_error(index))
	_errors.item_activated.connect(jump_to_error)
	_errors.visible = false
	box.add_child(_errors)
	add_child(box)
	confirmed.connect(func() -> void: save())


func set_request(request: Callable) -> void:
	_request = request


func editor() -> CodeEdit:
	return _editor


func errors() -> ItemList:
	return _errors


func section_ref() -> String:
	return _section_ref


## Opens the file `text` of `section_ref`, read only for a built-in section.
func open(section_ref: String, text: String, read_only: bool, section_name: String = "") -> void:
	_section_ref = section_ref
	_read_only = read_only
	_editor.text = text
	_editor.editable = not read_only
	_editor.clear_undo_history()
	get_ok_button().disabled = read_only
	title = tr("Section file: %s") % section_name if not section_name.is_empty() else tr("Section file")
	_show_errors([])
	if is_inside_tree():
		popup_centered(MIN_SIZE)


## Coroutine. Sends the editor's text (`section.replace_text`). On success the dialog closes; a refusal lists its position.
func save() -> IpcEnvelope:
	if _read_only or _sending or _section_ref.is_empty():
		return null
	_sending = true
	var request := _request if _request.is_valid() else Callable(Backend, "request")
	var sent_ref := _section_ref
	var envelope: IpcEnvelope = await request.call("section.replace_text", {"section_ref": sent_ref, "text": _editor.text})
	_sending = false
	if not is_instance_valid(self):
		return envelope
	if envelope != null and envelope.type == "res":
		_section_ref = String(envelope.result.get("section_ref", sent_ref))
		_show_errors([])
		hide()
		saved.emit(sent_ref, _section_ref)
		return envelope
	_show_errors([envelope.error if envelope != null else {}])
	return envelope


## Puts the caret at the position of the listed error `index`.
func jump_to_error(index: int) -> void:
	if index < 0 or index >= _errors.item_count:
		return
	var at: Vector2i = _errors.get_item_metadata(index)
	_editor.set_caret_line(maxi(at.x - 1, 0))
	_editor.set_caret_column(maxi(at.y - 1, 0))
	_editor.grab_focus()


func _show_errors(found: Array) -> void:
	_errors.clear()
	for error: Dictionary in found:
		var args: Dictionary = error.get("args", {}) if error.get("args") is Dictionary else {}
		var line := int(args.get("line", 1))
		var column := int(args.get("column", 1))
		var sentence := String(args.get("sentence", error.get("message", "")))
		if String(error.get("key", "")) != REFUSED_KEY:
			sentence = String(error.get("message", ""))
		_errors.add_item(tr("%d:%d: %s", "a section file's error: its line, its column and why") % [line, column, sentence])
		_errors.set_item_metadata(_errors.item_count - 1, Vector2i(line, column))
	_errors.visible = _errors.item_count > 0

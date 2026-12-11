class_name VariantTextPrompt
extends ConfirmationDialog
## A one-line text prompt for the variant and stage dialogs (T-182): a name or a note. Enter or OK confirms with the text, Escape
## or Cancel closes it with nothing sent. The caller checks nothing here: the backend's refusal is shown by the dialog that asked.

## Emitted with the text when the prompt is confirmed.
signal text_confirmed(text: String)

const WIDTH_PX := 420

var _caption: Label
var _edit: LineEdit


func _init() -> void:
	name = "VariantTextPrompt"
	visible = false
	exclusive = true
	dialog_close_on_escape = true
	dialog_hide_on_ok = true
	ok_button_text = tr("OK")
	cancel_button_text = tr("Cancel")


func _ready() -> void:
	var box := VBoxContainer.new()
	box.name = "Box"
	add_child(box)
	_caption = Label.new()
	_caption.name = "Caption"
	_caption.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	box.add_child(_caption)
	_edit = LineEdit.new()
	_edit.name = "Edit"
	_edit.custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	box.add_child(_edit)
	register_text_enter(_edit)
	confirmed.connect(_on_confirmed)


## Opens the prompt titled `heading` with `caption` above a field that holds `text`, all of it selected.
func ask(heading: String, caption: String, text: String, max_length: int = 0) -> void:
	title = heading
	_caption.text = caption
	_edit.max_length = max_length
	_edit.text = text
	popup_centered(Vector2i(WIDTH_PX, 0))
	_edit.grab_focus()
	_edit.select_all()


## The prompt's field, for the keyboard and the tests.
func edit() -> LineEdit:
	return _edit


func _on_confirmed() -> void:
	text_confirmed.emit(_edit.text)

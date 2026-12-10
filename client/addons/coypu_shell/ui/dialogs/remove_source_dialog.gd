class_name RemoveSourceDialog
extends ConfirmationDialog
## The confirmation before a source leaves the project (T-142). OK removes it: the shell then calls [method Session.remove_source].
## Cancel sends nothing. The file on disk is untouched until the next save, so reopening without saving brings the source back.

signal removal_confirmed(source_id: String)

const TITLE := "Remove source"
const OK_TEXT := "Remove"
const CANCEL_TEXT := "Cancel"
const BODY_FORMAT := (
	"Remove “%s” from the project?\n\nIts data leaves the project. To get it back, import it again, or reopen the project file without saving."
)

var _source_id := ""


func _init() -> void:
	title = TITLE
	ok_button_text = OK_TEXT
	cancel_button_text = CANCEL_TEXT
	dialog_autowrap = true
	min_size = Vector2i(440, 0)
	confirmed.connect(_on_confirmed)


## Names the source to remove and pops the dialog up in the middle of the window. Cancel has the focus, so Enter cancels: removal has
## no undo, and a key pressed by habit must not remove a source.
func ask(source_id: String, source_name: String) -> void:
	_source_id = source_id
	dialog_text = BODY_FORMAT % source_name
	popup_centered()
	get_cancel_button().grab_focus()


## The id of the source the dialog asks about, or "" before [method ask].
func source_id() -> String:
	return _source_id


func _on_confirmed() -> void:
	removal_confirmed.emit(_source_id)

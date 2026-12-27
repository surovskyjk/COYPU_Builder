class_name ReplacedFileDialog
extends ConfirmationDialog
## The project's file was replaced on disk by another program (T-342). Two questions share the dialog. After a save that the
## backend refused, it offers Save As…, Overwrite and Cancel. When the window gets the focus back, it offers to open the new
## file or to keep working. The button that loses nothing is the default in both, and Escape and the ✕ leave everything as it
## is. [ProjectFiles] fits the dialog to its text and waits for [signal chosen].

const CHOICE_SAVE_AS := &"save_as"
const CHOICE_OVERWRITE := &"overwrite"
const CHOICE_OPEN := &"open_new"
const CHOICE_KEEP := &"keep"

signal chosen(choice: StringName)

var _answered := true
var _confirms := CHOICE_KEEP
var _overwrite: Button
var _open: Button


func _init() -> void:
	name = "ReplacedFile"
	title = tr("COYPU Builder")
	_overwrite = add_button(tr("Overwrite"), true, String(CHOICE_OVERWRITE))
	_open = add_button(tr("Open the new file"), true, String(CHOICE_OPEN))
	confirmed.connect(func() -> void: _answer(_confirms))
	canceled.connect(_answer.bind(CHOICE_KEEP))
	custom_action.connect(_answer)


## The text of the question after a refused save.
func pose_save(file_name: String) -> String:
	_pose(true)
	return tr("%s was replaced on disk while you had it open, so nothing has been saved.") % file_name \
			+ "\n\n" + tr("Save As… keeps both versions. Overwrite puts your version in its place, and the new file is lost.")


## The text of the question before any save. `dirty` says that there are unsaved changes.
func pose_notice(file_name: String, dirty: bool) -> String:
	_pose(false)
	var text := tr("%s was replaced on disk while you had it open. You still see the earlier version here.") % file_name
	return text + ("\n\n" + tr("Your unsaved changes are not in the new file.") if dirty else "")


## Hides the dialog, and leaves everything as it is for anyone still waiting.
func dismiss() -> void:
	hide()
	_answer(CHOICE_KEEP)


func _pose(saving: bool) -> void:
	_answered = false
	_confirms = CHOICE_SAVE_AS if saving else CHOICE_KEEP
	ok_button_text = tr("Save As…") if saving else tr("Keep working")
	_overwrite.visible = saving
	_open.visible = not saving
	get_cancel_button().visible = saving


## Reports one choice and hides the dialog. The first answer counts.
func _answer(choice: StringName) -> void:
	if _answered:
		return
	_answered = true
	hide()
	chosen.emit(choice)

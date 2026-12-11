class_name UnsavedChangesDialog
extends ConfirmationDialog
## The unsaved-changes prompt of the File group (T-145 B): "Save changes to <name>?" with Save, Don't Save and Cancel.
## Cancel is also what the window's close button and Escape give. [method ask] is a coroutine that resolves to the
## user's choice, one of [constant CHOICE_SAVE], [constant CHOICE_DISCARD] and [constant CHOICE_CANCEL]. [UiShell]
## shows it through [ProjectFiles], and only when the project is dirty.

const CHOICE_SAVE := &"save"
const CHOICE_DISCARD := &"discard"
const CHOICE_CANCEL := &"cancel"
const DISCARD_LABEL := "Don't Save"
const SAVE_LABEL := "Save"
const TEXT_PREFIX := "Save changes to "
const TEXT_SUFFIX := "?"

signal chosen(choice: StringName)

var _answered := true
var _discard_button: Button


func _init() -> void:
	title = "COYPU Builder"
	ok_button_text = SAVE_LABEL
	_discard_button = add_button(DISCARD_LABEL, true, String(CHOICE_DISCARD))
	confirmed.connect(_answer.bind(CHOICE_SAVE))
	canceled.connect(_answer.bind(CHOICE_CANCEL))
	close_requested.connect(_answer.bind(CHOICE_CANCEL))
	custom_action.connect(_on_custom_action)


## The buttons read Save, Don't Save, Cancel, in that order.
func _ready() -> void:
	var row := get_ok_button().get_parent()
	row.move_child(_discard_button, get_ok_button().get_index() + 1)


## Shows the prompt for the project called `project_name` and waits for the user's choice.
func ask(project_name: String) -> StringName:
	show_prompt(project_name)
	var choice: StringName = await chosen
	return choice


## Shows the prompt without waiting (the capture driver poses it; [method ask] shows it and waits).
func show_prompt(project_name: String) -> void:
	_answered = false
	dialog_text = "%s%s%s" % [TEXT_PREFIX, project_name, TEXT_SUFFIX]
	popup_centered()


## Hides the prompt without a choice, and reports the choice as a cancel to anyone still waiting.
func dismiss() -> void:
	if visible:
		hide()
	_answer(CHOICE_CANCEL)


func _on_custom_action(action: StringName) -> void:
	if action == CHOICE_DISCARD:
		_answer(CHOICE_DISCARD)


## Reports one choice and hides the prompt. The first answer counts: a close that arrives with a button press must not
## answer twice.
func _answer(choice: StringName) -> void:
	if _answered:
		return
	_answered = true
	if visible:
		hide()
	chosen.emit(choice)

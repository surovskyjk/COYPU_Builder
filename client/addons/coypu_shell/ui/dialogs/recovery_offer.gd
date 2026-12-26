class_name RecoveryOffer
extends ConfirmationDialog
## The offer of unsaved work that outlived the app or its backend (T-326): Open it, Delete it, Later. [method ask] is a coroutine that
## resolves to [constant OPEN], [constant DELETE] or [constant LATER]. Deleting asks once more, since nothing brings the work back.
## [ProjectFiles] shows it, for the newest copy only.

const OPEN := &"open"
const DELETE := &"delete"
const LATER := &"later"
const WIDTH_PX := 560

signal chosen(choice: StringName)

var _answered := true
var _deleting := false
var _copy := {}
var _delete_button: Button


func _init() -> void:
	name = "RecoveryOffer"
	dialog_autowrap = true
	get_label().custom_minimum_size = Vector2(WIDTH_PX - 40, 0)
	_delete_button = add_button("", true, String(DELETE))
	confirmed.connect(_on_confirmed)
	canceled.connect(_on_cancelled)
	custom_action.connect(func(_action: StringName) -> void: _show(true))


## Offers `copy`, one entry of `recovery.list`.
func ask(copy: Dictionary) -> StringName:
	_answered = false
	_copy = copy
	_show(false)
	popup_centered(Vector2i(WIDTH_PX, 0))
	return await chosen


func delete_button() -> Button:
	return _delete_button


## What the offer says of `copy`: whose changes, from when, and what became of the project's file meanwhile.
static func text_of(copy: Dictionary) -> String:
	var kept := Fmt.local_time(Time.get_datetime_string_from_unix_time(int(copy.get("kept_at", 0.0))))
	var text := TranslationServer.translate("Builder ended before the changes in “%s” were saved. They were kept on this computer (%s).") % [
		String(copy.get("name", "")), kept]
	match String(copy.get("file_state", "")):
		"changed":
			text += "\n\n" + TranslationServer.translate("The project's file has been saved since. The kept version opens without a file, so saving it does not replace the newer one.")
		"missing":
			text += "\n\n" + TranslationServer.translate("The project's file is no longer where it was. The kept version opens without a file.")
	return text


func _show(deleting: bool) -> void:
	_deleting = deleting
	title = tr("Delete the kept changes?") if deleting else tr("Unsaved changes were kept")
	dialog_text = tr("The kept changes in “%s” are deleted for good.") % String(_copy.get("name", "")) if deleting else text_of(_copy)
	ok_button_text = tr("Delete") if deleting else tr("Open them")
	cancel_button_text = tr("Back") if deleting else tr("Later")
	_delete_button.text = tr("Delete them…")
	_delete_button.visible = not deleting
	if visible:
		reset_size()
		(get_cancel_button() if deleting else get_ok_button()).grab_focus()


func _on_confirmed() -> void:
	_answer(DELETE if _deleting else OPEN)


func _on_cancelled() -> void:
	if not _deleting:
		_answer(LATER)
		return
	_show(false)
	popup_centered.call_deferred(Vector2i(WIDTH_PX, 0))  # the dialog has hidden itself: Back returns to the offer


func _answer(choice: StringName) -> void:
	if _answered:
		return
	_answered = true
	hide()
	chosen.emit(choice)

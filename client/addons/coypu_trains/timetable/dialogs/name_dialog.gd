class_name TimetableNameDialog
extends TimetableDialog
## Asks for a timetable's name: a new one's, or another one for the open timetable (T-311).

## The name given.
signal named(text: String)

var _name := LineEdit.new()


func _init() -> void:
	super()
	name = "TimetableNameDialog"
	_name.max_length = 80
	add_field(tr("Name"), _name)


func ask(heading: String, button: String, text: String) -> void:
	title = heading
	ok_button_text = button
	_name.text = text
	popup_here()
	_name.grab_focus()
	_name.select_all()


func _submit() -> bool:
	if _name.text.strip_edges().is_empty():
		refuse(tr("Give a name."))
		return false
	named.emit(_name.text.strip_edges())
	return true

class_name ReferenceInfoDialog
extends ConfirmationDialog
## The container fields of one reference (T-312, ADR 0032 point 6): code, revision, status, suitability, discipline, author and note.
## All are optional; they travel with the project, its pack and its reports. The dialog sends all of them at once.

signal info_confirmed(source_id: String, info: Dictionary)

const WIDTH_PX := 560
const TEXT_MAX := 200
const NOTE_MAX := 2000
## The one-line fields, in the order of the form.
const LINES: Array[String] = ["code", "revision", "suitability", "discipline", "author"]

var _source_id := ""
var _lines := {}  # field -> LineEdit
var _status: OptionButton
var _note: TextEdit


func _init() -> void:
	name = "ReferenceInfoDialog"
	visible = false
	exclusive = true
	dialog_close_on_escape = true
	ok_button_text = tr("OK")
	cancel_button_text = tr("Cancel")
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(func() -> void: info_confirmed.emit(_source_id, info()))


## Opens the form with the fields of the reference `entry`.
func ask(entry: Dictionary) -> void:
	_source_id = String(entry.get("source_id", ""))
	title = tr("Details of “%s”") % String(entry.get("name", ""))
	var held: Dictionary = entry.get("info", {})
	for field in LINES:
		(_lines[field] as LineEdit).text = String(held.get(field, ""))
	_status.select(maxi(ReferenceText.STATUSES.find(String(held.get("status", ""))), 0))
	_note.text = String(held.get("note", ""))
	_style_note()
	popup_centered(Vector2i(WIDTH_PX, 0))
	(_lines["code"] as LineEdit).grab_focus()


## The fields as the form holds them.
func info() -> Dictionary:
	var found := {"status": ReferenceText.STATUSES[maxi(_status.selected, 0)], "note": _note.text.strip_edges().left(NOTE_MAX)}
	for field in LINES:
		found[field] = (_lines[field] as LineEdit).text.strip_edges()
	return found


func line(field: String) -> LineEdit:
	return _lines[field]


func status_choice() -> OptionButton:
	return _status


func note_field() -> TextEdit:
	return _note


## The themes have no look for a field of several lines: it takes that of the fields above it.
func _style_note() -> void:
	for style: StringName in [&"normal", &"focus"]:
		_note.add_theme_stylebox_override(style, get_theme_stylebox(style, &"LineEdit"))
	for colour: StringName in [&"font_color", &"caret_color", &"selection_color"]:
		_note.add_theme_color_override(colour, get_theme_color(colour, &"LineEdit"))


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 8)
	add_child(column)
	var hint := Label.new()
	hint.theme_type_variation = &"HintLabel"
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.custom_minimum_size = Vector2(WIDTH_PX - 32, 0)
	hint.text = tr("What the team needs to know about this file. All fields are optional, and they go with the project and its pack.")
	column.add_child(hint)
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 12)
	grid.add_theme_constant_override(&"v_separation", 6)
	column.add_child(grid)
	var rows := {
		"code": [tr("Document code"), tr("The code the file has in your document system")],
		"revision": [tr("Revision"), tr("such as P02")],
		"suitability": [tr("Suitability"), tr("What it may be used for, such as S2 or “for coordination”")],
		"discipline": [tr("Discipline"), tr("such as survey, structures or utilities")],
		"author": [tr("Author"), tr("Who made the file")],
	}
	for field in LINES:
		_add_caption(grid, rows[field][0])
		var edit := LineEdit.new()
		edit.name = field.capitalize()
		edit.max_length = TEXT_MAX
		edit.placeholder_text = rows[field][1]
		edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		register_text_enter(edit)
		grid.add_child(edit)
		_lines[field] = edit
		if field == "revision":
			_add_caption(grid, tr("Status", "document status"))
			_status = OptionButton.new()
			_status.name = "Status"
			for status_id in ReferenceText.STATUSES:
				_status.add_item(ReferenceText.status(status_id))
			grid.add_child(_status)
	_add_caption(grid, tr("Note"))
	_note = TextEdit.new()
	_note.name = "Note"
	_note.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	_note.custom_minimum_size = Vector2(0, 72)
	_note.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.add_child(_note)


func _add_caption(grid: GridContainer, text: String) -> void:
	var caption := Label.new()
	caption.text = text
	caption.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED  # it is translated already, with its context
	caption.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	grid.add_child(caption)

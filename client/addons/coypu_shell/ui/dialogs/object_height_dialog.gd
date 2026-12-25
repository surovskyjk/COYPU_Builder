class_name ObjectHeightDialog
extends AcceptDialog
## "Override height…" (T-156 B1): a building's height in metres, and its note, checked before the request goes out. The limits and the
## note's rules are the backend's: the constants below mirror MIN_HEIGHT_M and MAX_HEIGHT_M (`domain/buildings.py`) and NOTE_MAX and the refused
## characters (`domain/context.py`). A refusal the backend still gives is shown as it stands. The dialog stays open until the request succeeds.

## Emitted with a checked height and note. The shell sends them and reports the answer back with [method show_error] or a hide.
signal height_confirmed(object_id: String, height_m: float, note: String)

const MIN_HEIGHT_M := 2.0  # mirrors MIN_HEIGHT_M of domain/buildings.py
const MAX_HEIGHT_M := 400.0  # mirrors MAX_HEIGHT_M of domain/buildings.py
const NOTE_MAX := 200  # mirrors NOTE_MAX of domain/context.py
const MAX_EXPONENT := 308  # the largest decimal exponent of a double
## Short enough to show whole in the note field at the dialog's width. The NOTE_MAX limit is enforced by max_length.
## The error line wraps inside this width, so a long sentence cannot widen the window past the screen and push OK out of view (D5).
const ERROR_MIN_WIDTH_PX := 320.0
## Code points the note refuses: the control characters (Cc), the line and paragraph separators (Zl, Zp) and the bidi controls.
const CONTROL_MAX := 0x1F
const DELETE_CODE := 0x7F
const C1_MAX := 0x9F
const LINE_SEPARATOR := 0x2028
const PARAGRAPH_SEPARATOR := 0x2029
const BIDI_FIRST := 0x202A
const BIDI_LAST := 0x202E
const ISOLATE_FIRST := 0x2066
const ISOLATE_LAST := 0x2069

var _object_id := ""
var _height: LineEdit
var _note: LineEdit
var _error: Label


func _init() -> void:
	name = "ObjectHeightDialog"
	title = tr("Override height")
	dialog_hide_on_ok = false
	ok_button_text = tr("Set height")
	min_size = Vector2i(360, 0)
	confirmed.connect(_on_confirmed)


func _ready() -> void:
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 8)
	add_child(column)
	var height_row := HBoxContainer.new()
	height_row.name = "HeightRow"
	column.add_child(height_row)
	var height_caption := Label.new()
	height_caption.name = "HeightCaption"
	height_caption.text = tr("Height (m)")
	height_row.add_child(height_caption)
	_height = LineEdit.new()
	_height.name = "Height"
	_height.custom_minimum_size = Vector2(120.0, 0.0)
	_height.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	height_row.add_child(_height)
	register_text_enter(_height)
	var note_row := HBoxContainer.new()
	note_row.name = "NoteRow"
	column.add_child(note_row)
	var note_caption := Label.new()
	note_caption.name = "NoteCaption"
	note_caption.text = tr("Note")
	note_row.add_child(note_caption)
	_note = LineEdit.new()
	_note.name = "Note"
	_note.placeholder_text = tr("Why you changed it")
	_note.max_length = NOTE_MAX
	_note.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	note_row.add_child(_note)
	register_text_enter(_note)
	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size = Vector2(ERROR_MIN_WIDTH_PX, 0.0)
	_error.visible = false
	column.add_child(_error)


## Opens the dialog for `object_id`, with the height and the note it now has (T-156 B1).
func show_for(object_id: String, height_m: float, note: String) -> void:
	_object_id = object_id
	_height.text = Fmt.number(height_m, 1, true)
	_note.text = note
	show_error("")
	popup_centered()


## The object the dialog is open for.
func object_id() -> String:
	return _object_id


## The height field, for a test that types into it.
func height_field() -> LineEdit:
	return _height


## The note field, for a test that types into it.
func note_field() -> LineEdit:
	return _note


## The sentence the dialog shows; empty when it has none.
func error_text() -> String:
	return _error.text


## Shows `message` under the fields; an empty message hides the line.
func show_error(message: String) -> void:
	_error.text = message
	_error.visible = not message.is_empty()


## The first problem with a height typed in metres, or "" when it is a number in the backend's range.
static func height_error(text: String) -> String:
	var trimmed := NumberField.plain(text)
	if not trimmed.is_valid_float() or _exponent_beyond_double(trimmed):
		return TranslationServer.translate("Enter the height in metres, as a number.")
	var value := trimmed.to_float()
	# A value such as 1e999 or nan is not a height, whatever the range comparisons would say of it (T-156 B1, fix round 2).
	if not is_finite(value):
		return TranslationServer.translate("Enter the height in metres, as a number.")
	if value < MIN_HEIGHT_M or value > MAX_HEIGHT_M:
		return TranslationServer.translate("A height is from %s to %s m.") % [Fmt.number(MIN_HEIGHT_M, 1), Fmt.number(MAX_HEIGHT_M, 1)]
	return ""


## Whether a number's exponent is beyond the double range (|e| > 308), as in "1e999". Godot logs an error when it parses such a number, and
## no height is that large or that small, so it is refused before the parse (T-156 B1, fix round 2).
static func _exponent_beyond_double(text: String) -> bool:
	var at := text.findn("e")
	if at < 0:
		return false
	return absi(text.substr(at + 1).to_int()) > MAX_EXPONENT


## The first problem with a note, or "" when it is short enough and holds no refused character.
static func note_error(text: String) -> String:
	if text.length() > NOTE_MAX:
		return TranslationServer.translate("A note is at most %s characters.") % Fmt.count(NOTE_MAX)
	for index in text.length():
		if refused_character(text.unicode_at(index)):
			return TranslationServer.translate("A note must not hold a control, a line break or a bidirectional control character.")
	return ""


## Whether a code point is one no note may hold (the same set as the backend's refused_character).
static func refused_character(code: int) -> bool:
	if code <= CONTROL_MAX or (code >= DELETE_CODE and code <= C1_MAX):
		return true
	if code == LINE_SEPARATOR or code == PARAGRAPH_SEPARATOR:
		return true
	return (code >= BIDI_FIRST and code <= BIDI_LAST) or (code >= ISOLATE_FIRST and code <= ISOLATE_LAST)


func _on_confirmed() -> void:
	var height_problem := height_error(_height.text)
	if not height_problem.is_empty():
		show_error(height_problem)
		return
	var note_problem := note_error(_note.text)
	if not note_problem.is_empty():
		show_error(note_problem)
		return
	show_error("")
	height_confirmed.emit(_object_id, NumberField.plain(_height.text).to_float(), _note.text)

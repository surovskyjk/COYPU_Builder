class_name AssemblyTextView
extends VBoxContainer
## The Text tab of the assembly editor (T-194): the assembly's text, editable. The text is the assembly: every edit in the parts tree,
## the preview or the property grid shows here as the backend wrote it, and a change typed here is applied with Apply (or Ctrl+Enter),
## which the editor checks with `assembly.preview`. A refusal shows at its line: the line is marked, the caret goes there, and the
## sentence shows under the text. Until Apply, the editor keeps its last good text.

## Apply was pressed with `text`.
signal applied(text: String)

const REFUSED_LINE_COLOUR := Color(0.85, 0.25, 0.2, 0.28)

var _edit := CodeEdit.new()
var _apply := Button.new()
var _revert := Button.new()
var _message := Label.new()
var _shown := ""
var _marked := -1


func _init() -> void:
	name = "AssemblyText"
	_edit.name = "Text"
	_edit.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_edit.gutters_draw_line_numbers = true
	_edit.indent_use_spaces = true
	_edit.indent_size = 2
	_edit.wrap_mode = TextEdit.LINE_WRAPPING_NONE
	_edit.text_changed.connect(_on_text_changed)
	_edit.gui_input.connect(_on_edit_input)
	add_child(_edit)
	_message.name = "Message"
	_message.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_message.theme_type_variation = &"ErrorLabel"
	_message.visible = false
	add_child(_message)
	var buttons := HBoxContainer.new()
	buttons.name = "Buttons"
	buttons.alignment = BoxContainer.ALIGNMENT_END
	_revert.name = "Revert"
	_revert.text = tr("Revert")
	_revert.tooltip_text = tr("Show the assembly's text again, without the changes typed since the last Apply.")
	_revert.pressed.connect(func() -> void: show_text(_shown))
	buttons.add_child(_revert)
	_apply.name = "Apply"
	_apply.text = tr("Apply")
	_apply.tooltip_text = tr("Check the text and make it the assembly (Ctrl+Enter). A refusal is marked at its line.")
	_apply.pressed.connect(apply)
	buttons.add_child(_apply)
	add_child(buttons)
	_update_buttons()


## The text takes the look of the theme's fields (a theme styles LineEdit; neither app theme styles CodeEdit).
func _notification(what: int) -> void:
	if what != NOTIFICATION_THEME_CHANGED:
		return
	for style: StringName in [&"normal", &"focus", &"read_only"]:
		if has_theme_stylebox(style, &"LineEdit"):
			_edit.add_theme_stylebox_override(style, get_theme_stylebox(style, &"LineEdit"))
	for pair: Array in [[&"font_color", &"font_color"], [&"caret_color", &"caret_color"], [&"selection_color", &"selection_color"],
			[&"font_selected_color", &"font_selected_color"], [&"line_number_color", &"font_placeholder_color"]]:
		if has_theme_color(pair[1], &"LineEdit"):
			_edit.add_theme_color_override(pair[0], get_theme_color(pair[1], &"LineEdit"))


func editor() -> CodeEdit:
	return _edit


func apply_button() -> Button:
	return _apply


func message() -> String:
	return _message.text if _message.visible else ""


## The 0-based line marked by a refusal, or -1.
func marked_line() -> int:
	return _marked


## Whether the text differs from the assembly's.
func is_modified() -> bool:
	return _edit.text != _shown


## Shows the assembly's text; typed changes are replaced and a refusal is cleared.
func show_text(text: String) -> void:
	_shown = text
	if _edit.text != text:
		var caret_line := _edit.get_caret_line()
		_edit.text = text
		_edit.set_caret_line(mini(caret_line, maxi(_edit.get_line_count() - 1, 0)))
	clear_refusal()
	_update_buttons()


## Marks the refused line (1-based `line`; 0 marks none) and shows `sentence`.
func show_refusal(line: int, column: int, sentence: String) -> void:
	clear_refusal()
	_message.text = sentence
	_message.visible = not sentence.is_empty()
	if line > 0 and line <= _edit.get_line_count():
		_marked = line - 1
		_edit.set_line_background_color(_marked, REFUSED_LINE_COLOUR)
		_edit.set_caret_line(_marked)
		_edit.set_caret_column(maxi(column - 1, 0))
		_edit.center_viewport_to_caret()


func clear_refusal() -> void:
	if _marked >= 0 and _marked < _edit.get_line_count():
		_edit.set_line_background_color(_marked, Color(0, 0, 0, 0))
	_marked = -1
	_message.text = ""
	_message.visible = false


## Sends the typed text to the editor.
func apply() -> void:
	applied.emit(_edit.text)


func _on_text_changed() -> void:
	_update_buttons()


func _update_buttons() -> void:
	_apply.disabled = not is_modified()
	_revert.disabled = not is_modified()


func _on_edit_input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key != null and key.pressed and key.ctrl_pressed and (key.keycode == KEY_ENTER or key.keycode == KEY_KP_ENTER):
		apply()
		_edit.accept_event()

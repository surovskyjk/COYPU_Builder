class_name LabelCard
extends PanelContainer
## The card that asks for a new label's text in place (T-275): a line for the text and the category, over the point clicked. Enter adds
## the label, Escape leaves without one.

signal submitted(text: String, category: String)
signal cancelled()

const WIDTH_PX := 240.0
const EDGE_PX := 8.0
const GAP_PX := 14.0

var _text := LineEdit.new()
var _category := OptionButton.new()
var _message := Label.new()


func _init() -> void:
	name = "LabelCard"
	z_index = 10
	mouse_filter = Control.MOUSE_FILTER_STOP
	custom_minimum_size = Vector2(WIDTH_PX, 0.0)
	var box := StyleBoxFlat.new()
	box.bg_color = Color(0.09, 0.105, 0.13, 0.96)
	box.border_color = Color(1.0, 1.0, 1.0, 0.18)
	box.set_border_width_all(1)
	box.set_corner_radius_all(6)
	box.set_content_margin_all(10)
	add_theme_stylebox_override(&"panel", box)
	var column := VBoxContainer.new()
	add_child(column)
	_text.name = "Text"
	_text.max_length = LabelInspectorSection.MAX_CHARS
	_text.placeholder_text = tr("Name of the place")
	_text.text_submitted.connect(func(_typed: String) -> void: submit())
	column.add_child(_text)
	_category.name = "Category"
	_category.fit_to_longest_item = false
	_category.clip_text = true
	for which: String in LabelItem.STORED_CATEGORIES:
		_category.add_item(LabelItem.category_name(which))
	column.add_child(_category)
	_message.name = "Message"
	_message.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_message.add_theme_color_override(&"font_color", LabelInspectorSection.REFUSAL_COLOUR)
	_message.visible = false
	column.add_child(_message)
	visible = false


## Opens the card over the view pixel `at` of a view of `view_size`, with an empty text that has the focus.
func open(at: Vector2, view_size: Vector2) -> void:
	_text.text = ""
	show_message("")
	visible = true
	reset_size()
	var box := get_combined_minimum_size().max(size)
	var corner := at - Vector2(box.x * 0.5, box.y + GAP_PX)
	if corner.y < EDGE_PX:
		corner.y = at.y + GAP_PX
	position = corner.clamp(Vector2.ONE * EDGE_PX, (view_size - box - Vector2.ONE * EDGE_PX).max(Vector2.ONE * EDGE_PX)).round()
	if is_inside_tree():
		_text.grab_focus()


func close() -> void:
	visible = false
	if _text.has_focus():
		_text.release_focus()


func text_field() -> LineEdit:
	return _text


func category() -> String:
	return LabelItem.STORED_CATEGORIES[maxi(_category.selected, 0)]


func choose_category(which: String) -> void:
	_category.select(maxi(LabelItem.STORED_CATEGORIES.find(which), 0))


func show_message(text: String) -> void:
	_message.text = text
	_message.visible = not text.is_empty()


func submit() -> void:
	var typed := _text.text.strip_edges()
	if typed.is_empty():
		show_message(tr("Type the name of the place, or press Esc."))
		return
	submitted.emit(typed, category())


func _input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if visible and key != null and key.pressed and key.keycode == KEY_ESCAPE:
		get_viewport().set_input_as_handled()
		cancelled.emit()

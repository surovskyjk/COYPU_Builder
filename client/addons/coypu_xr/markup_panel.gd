class_name XrMarkupPanel
extends Control
## The wrist panel's markup page (T-239, contract 1.2; ADR 0026 §4), built in code over the whole of [XrPanelUi]. It shows from the
## trigger that pins a markup until Save or Cancel ends it. The user chooses a category (issue, comment or question) and one of the
## short texts ([constant XrMarkupTool.TEXTS]); Save is enabled once a text is chosen. A status line shows what Save is doing, and why
## it failed. It owns no behaviour: [XrMarkupTool] listens to its signals. Its texts go through `tr()`.

## Save was pressed with a category and a text chosen.
signal save_pressed()
## Cancel was pressed.
signal cancel_pressed()

const FONT_PX := XrPanelStyle.FONT_PX
const SMALL_FONT_PX := XrPanelStyle.NOTE_PX
const MARGIN_PX := 18
const CATEGORY_PX := Vector2(300, 76)
const TEXT_PX := Vector2(480, 76)
const ACTION_PX := Vector2(300, 76)
static var BACKGROUND := CoypuLook.dark(&"ground")
static var HIGHLIGHT := CoypuLook.dark(&"accent")
static var ERROR_COLOUR := CoypuLook.dark(&"error")

var _category := XrMarkupTool.ISSUE
var _text_key := ""
var _buttons := {}  # node name -> Button
var _heading: Label
var _status: Label


func _init() -> void:
	name = "MarkupPage"
	set_anchors_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_STOP
	visible = false
	var background := ColorRect.new()
	background.name = "Background"
	background.color = BACKGROUND
	background.set_anchors_preset(Control.PRESET_FULL_RECT)
	background.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(background)
	var margin := MarginContainer.new()
	margin.name = "Margin"
	margin.set_anchors_preset(Control.PRESET_FULL_RECT)
	for side: String in ["left", "right", "top", "bottom"]:
		margin.add_theme_constant_override("margin_" + side, MARGIN_PX)
	add_child(margin)
	var rows := VBoxContainer.new()
	rows.name = "Rows"
	rows.add_theme_constant_override(&"separation", 12)
	margin.add_child(rows)
	_heading = Label.new()
	_heading.name = "Heading"
	_heading.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_heading.custom_minimum_size = Vector2(XrPanelUi.SIZE_PX.x - 2 * MARGIN_PX, 0)
	rows.add_child(_heading)

	var categories := _strip(rows, "Categories")
	for category: String in XrMarkupTool.CATEGORIES:
		_button(categories, _node_name(category), XrMarkupTool.category_word(category), CATEGORY_PX, _choose_category.bind(category))

	var texts := GridContainer.new()
	texts.name = "Texts"
	texts.columns = 2
	texts.add_theme_constant_override(&"h_separation", 12)
	texts.add_theme_constant_override(&"v_separation", 10)
	rows.add_child(texts)
	for key: String in XrMarkupTool.TEXTS:
		var made := _button(texts, _node_name(key), XrMarkupTool.text_of(key), TEXT_PX, _choose_text.bind(key))
		made.add_theme_font_size_override(&"font_size", SMALL_FONT_PX)
		made.clip_text = true

	var actions := _strip(rows, "Actions")
	_button(actions, "Save", tr("Save"), ACTION_PX, _save)
	_button(actions, "Cancel", tr("Cancel"), ACTION_PX, cancel_pressed.emit)

	_status = Label.new()
	_status.name = "Status"
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.custom_minimum_size = Vector2(XrPanelUi.SIZE_PX.x - 2 * MARGIN_PX, 0)
	_status.add_theme_font_size_override(&"font_size", SMALL_FONT_PX)
	rows.add_child(_status)
	_mark()


## Shows the page for a new markup on `heading` (what the trigger hit), with the issue category and no text chosen.
func open_for(heading: String) -> void:
	_category = XrMarkupTool.ISSUE
	_text_key = ""
	_heading.text = heading
	set_status("", false)
	set_busy(false)
	(_buttons["Cancel"] as Button).text = tr("Cancel")
	visible = true


## Shows why the markup failed: its pin is gone, so only Close is left, which hides the page.
func show_failure(text: String) -> void:
	set_busy(true)
	var close_button: Button = _buttons["Cancel"]
	close_button.disabled = false
	close_button.text = tr("Close")
	set_status(text, true)
	visible = true


## Hides the page.
func close() -> void:
	visible = false


## The status line: `text`, coloured as an error when `failed`.
func set_status(text: String, failed: bool) -> void:
	_status.text = text
	_status.add_theme_color_override(&"font_color", ERROR_COLOUR if failed else Color.WHITE)


func status_text() -> String:
	return _status.text


func heading_text() -> String:
	return _heading.text


## Enables or disables Save and Cancel and the choices while Save is under way.
func set_busy(busy: bool) -> void:
	for button: Button in _buttons.values():
		button.disabled = busy
	if not busy:
		_mark()


## The chosen category: `issue`, `comment` or `question`.
func category() -> String:
	return _category


## The chosen text's key, or "" until one is chosen.
func text_key() -> String:
	return _text_key


## Chooses the category `value`, as its button does.
func choose_category(value: String) -> void:
	_choose_category(value)


## Chooses the text `key`, as its button does.
func choose_text(key: String) -> void:
	_choose_text(key)


## The button named `button_name` (`Issue`, `Comment`, `Question`, one per text key with its dots as underscores, `Save`, `Cancel`), or
## null.
func button(button_name: String) -> Button:
	return _buttons.get(button_name)


func buttons() -> Array:
	return _buttons.values()


## The button of the category or text `value`.
func button_of(value: String) -> Button:
	return _buttons.get(_node_name(value))


## The centre of the control `control_name`, in the panel's pixels.
func centre_of(control_name: String) -> Vector2:
	var control: Control = _buttons.get(control_name)
	if control == null:
		return Vector2(-1.0, -1.0)
	return control.get_global_rect().get_center()


static func _node_name(value: String) -> String:
	return value.capitalize().replace(" ", "") if not value.contains(".") else value.replace(".", "_")


func _choose_category(value: String) -> void:
	if XrMarkupTool.CATEGORIES.has(value):
		_category = value
		_mark()


func _choose_text(key: String) -> void:
	if XrMarkupTool.TEXTS.has(key):
		_text_key = key
		_mark()


func _save() -> void:
	if not _text_key.is_empty():
		save_pressed.emit()


## Marks the chosen category and text, and enables Save once a text is chosen.
func _mark() -> void:
	for category: String in XrMarkupTool.CATEGORIES:
		(_buttons[_node_name(category)] as Button).add_theme_color_override(&"font_color",
			HIGHLIGHT if category == _category else Color.WHITE)
	for key: String in XrMarkupTool.TEXTS:
		(_buttons[_node_name(key)] as Button).add_theme_color_override(&"font_color", HIGHLIGHT if key == _text_key else Color.WHITE)
	var save: Button = _buttons["Save"]
	save.disabled = _text_key.is_empty()
	save.tooltip_text = tr("Choose a text first.") if _text_key.is_empty() else ""


func _strip(parent: Control, row_name: String) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.name = row_name
	row.add_theme_constant_override(&"separation", 12)
	parent.add_child(row)
	return row


func _button(parent: Control, button_name: String, caption: String, minimum: Vector2, action: Callable) -> Button:
	var made := Button.new()
	made.name = button_name
	made.text = caption
	made.custom_minimum_size = minimum
	made.focus_mode = Control.FOCUS_NONE
	made.pressed.connect(action)
	parent.add_child(made)
	_buttons[button_name] = made
	return made

class_name DrainageGroup
extends HBoxContainer
## The Drainage group of the Model tab (T-330, contract 8): Draw…, From the sections and the table. In the compact (Sandbox) ribbon, and
## where the tab's row does not fit, the group is one "Drainage" menu button with the same three, as the Cables group is. The group owns
## no behaviour: a choice emits [signal chosen].

signal chosen(command: StringName)

const DRAW := &"draw"
const SECTIONS := &"sections"
const TABLE := &"table"
const COMMANDS: Array[StringName] = [DRAW, SECTIONS, TABLE]
const ICON_DIR := "res://addons/coypu_drainage/assets/icons/"
const ICON_PX := 18
const MENU_MARK := " ▾"

var _buttons := {}
var _menu := MenuButton.new()
var _compact := false


func _init() -> void:
	name = "Drainage"
	add_theme_constant_override(&"separation", 2)
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	for command in COMMANDS:
		var button := Button.new()
		button.name = "Drainage_" + command
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.icon = load_icon(command)
		button.add_theme_constant_override(&"icon_max_width", ICON_PX)
		button.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
		button.vertical_icon_alignment = VERTICAL_ALIGNMENT_TOP
		button.toggle_mode = command != SECTIONS
		button.pressed.connect(choose.bind(command))
		add_child(button)
		_buttons[command] = button
	_menu.name = "DrainageMenu"
	_menu.theme_type_variation = &"RibbonButton"
	_menu.focus_mode = Control.FOCUS_NONE
	_menu.icon = load_icon(DRAW)
	_menu.add_theme_constant_override(&"icon_max_width", ICON_PX)
	_menu.icon_alignment = HORIZONTAL_ALIGNMENT_LEFT
	_menu.get_popup().id_pressed.connect(func(id: int) -> void: choose(COMMANDS[id]))
	add_child(_menu)
	_apply()


static func load_icon(command: StringName) -> Texture2D:
	var path := ICON_DIR + "drainage_" + command + ".svg"
	return load(path) as Texture2D if ResourceLoader.exists(path) else null


static func title_of(command: StringName) -> String:
	match command:
		DRAW:
			return TranslationServer.translate("Draw…", "drainage")
		SECTIONS:
			return TranslationServer.translate("From the sections")
		TABLE:
			return TranslationServer.translate("Drainage table")
	return ""


static func tip_of(command: StringName) -> String:
	match command:
		DRAW:
			return TranslationServer.translate("Draw a pipe, a drain, a ditch or a channel in the direction of flow. The points snap to tracks, manholes and ditch ends. Enter finishes.")
		SECTIONS:
			return TranslationServer.translate("Take the ditches of the selected track's corridor into the drainage. Running it again adds only what is new.")
		TABLE:
			return TranslationServer.translate("List the pipes, ditches and manholes with their levels, falls and depths, and what the checks find.")
	return ""


func set_compact(compact: bool) -> void:
	_compact = compact
	_apply()


func is_compact() -> bool:
	return _compact


func button(command: StringName) -> Button:
	return _buttons.get(command)


func menu_button() -> MenuButton:
	return _menu


func choose(command: StringName) -> void:
	chosen.emit(command)


## Marks Draw… or the table as on: the tool runs, or the card is shown.
func set_on(command: StringName, on: bool) -> void:
	(_buttons[command] as Button).set_pressed_no_signal(on)


func _apply() -> void:
	var popup := _menu.get_popup()
	popup.clear()
	for index in COMMANDS.size():
		var command := COMMANDS[index]
		var button: Button = _buttons[command]
		button.visible = not _compact
		button.text = title_of(command)
		button.tooltip_text = "\n".join(PackedStringArray([title_of(command), tip_of(command)]))
		popup.add_icon_item(load_icon(command), title_of(command), index)
		popup.set_item_tooltip(index, tip_of(command))
		popup.set_item_icon_max_width(index, ICON_PX)
	_menu.visible = _compact
	_menu.text = tr("Drainage") + MENU_MARK
	_menu.tooltip_text = tr("Drainage\nDraw pipes, drains, ditches and manholes, or take the ditches of a corridor.")

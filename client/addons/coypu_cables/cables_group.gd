class_name CablesGroup
extends HBoxContainer
## The Cables group of the Model tab (T-282): Draw route, Connect…, Scheme and the table of the cables. In the compact (Sandbox) ribbon,
## and where the tab's row does not fit, the group is one "Cables" menu button with the same four, as the Systems group is. The group owns no behaviour: a choice emits
## [signal chosen].

signal chosen(command: StringName)

const ROUTE := &"route"
const CONNECT := &"connect"
const SCHEME := &"scheme"
const TABLE := &"table"
const COMMANDS: Array[StringName] = [ROUTE, CONNECT, SCHEME, TABLE]
const ICON_DIR := "res://addons/coypu_cables/assets/icons/"
const ICON_PX := 18
const MENU_MARK := " ▾"

var _buttons := {}
var _menu := MenuButton.new()
var _compact := false


func _init() -> void:
	name = "Cables"
	add_theme_constant_override(&"separation", 2)
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	for command in COMMANDS:
		var button := Button.new()
		button.name = "Cables_" + command
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.icon = load_icon(command)
		button.add_theme_constant_override(&"icon_max_width", ICON_PX)
		button.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
		button.vertical_icon_alignment = VERTICAL_ALIGNMENT_TOP
		button.toggle_mode = command in [ROUTE, TABLE]
		button.pressed.connect(choose.bind(command))
		add_child(button)
		_buttons[command] = button
	_menu.name = "CablesMenu"
	_menu.theme_type_variation = &"RibbonButton"
	_menu.focus_mode = Control.FOCUS_NONE
	_menu.icon = load_icon(ROUTE)
	_menu.add_theme_constant_override(&"icon_max_width", ICON_PX)
	_menu.icon_alignment = HORIZONTAL_ALIGNMENT_LEFT
	_menu.get_popup().id_pressed.connect(func(id: int) -> void: choose(COMMANDS[id]))
	add_child(_menu)
	_apply()


static func load_icon(command: StringName) -> Texture2D:
	var path := ICON_DIR + "cables_" + command + ".svg"
	return load(path) as Texture2D if ResourceLoader.exists(path) else null


static func title_of(command: StringName) -> String:
	match command:
		ROUTE:
			return TranslationServer.translate("Draw route")
		CONNECT:
			return TranslationServer.translate("Connect…")
		SCHEME:
			return TranslationServer.translate("Scheme")
		TABLE:
			return TranslationServer.translate("Cable table")
	return ""


static func tip_of(command: StringName) -> String:
	match command:
		ROUTE:
			return TranslationServer.translate("Draw a cable route: click beside a track, across it, or on open ground. Enter finishes.")
		CONNECT:
			return TranslationServer.translate("Connect a set of signals, lamps or other objects to a cabinet through a route, in one step.")
		SCHEME:
			return TranslationServer.translate("Show the wiring scheme on a sheet: the cabinets, the cables and what they feed.")
		TABLE:
			return TranslationServer.translate("List the cable routes and the cables, with their lengths and what the checks find.")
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


## Marks Draw route or the table as on: the tool runs, or the card is shown.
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
	_menu.text = tr("Cables") + MENU_MARK
	_menu.tooltip_text = tr("Cables\nDraw cable routes, connect objects to a cabinet, and show the wiring scheme.")

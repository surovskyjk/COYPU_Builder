class_name CablesGroup
extends HBoxContainer
## The commands of the ribbon's menu Cables ▾ (T-347 brought them into one menu). The ribbon takes the buttons with [method ribbon_controls]
## and shows them in the menu. The group owns no behaviour: a choice emits [signal chosen].

signal chosen(command: StringName)

const ROUTE := &"route"
const CONNECT := &"connect"
const SCHEME := &"scheme"
const TABLE := &"table"
const COMMANDS: Array[StringName] = [ROUTE, CONNECT, SCHEME, TABLE]
const ICON_DIR := "res://addons/coypu_cables/assets/icons/"

var _buttons := {}


func _init() -> void:
	name = "Cables"
	for command in COMMANDS:
		var button := Button.new()
		button.name = "Cables_" + command
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.icon = load_icon(command)
		button.text = title_of(command)
		button.tooltip_text = "
".join(PackedStringArray([title_of(command), tip_of(command)]))
		button.toggle_mode = command in [ROUTE, TABLE]
		button.pressed.connect(choose.bind(command))
		add_child(button)
		_buttons[command] = button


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


## The buttons by the ids of [RibbonRows].
func ribbon_controls() -> Dictionary:
	var out := {}
	for command in COMMANDS:
		out[StringName("cables." + command)] = _buttons[command]
	return out


func button(command: StringName) -> Button:
	return _buttons.get(command)


func choose(command: StringName) -> void:
	chosen.emit(command)


## Marks Draw route or the table as on: the tool runs, or the card is shown.
func set_on(command: StringName, on: bool) -> void:
	(_buttons[command] as Button).set_pressed_no_signal(on)

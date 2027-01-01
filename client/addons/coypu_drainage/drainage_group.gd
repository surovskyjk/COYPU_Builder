class_name DrainageGroup
extends HBoxContainer
## The commands of the ribbon's menu Drainage ▾ (T-347 brought them into one menu). The ribbon takes the buttons with [method ribbon_controls]
## and shows them in the menu. The group owns no behaviour: a choice emits [signal chosen].

signal chosen(command: StringName)

const DRAW := &"draw"
const SECTIONS := &"sections"
const TABLE := &"table"
const COMMANDS: Array[StringName] = [DRAW, SECTIONS, TABLE]
const ICON_DIR := "res://addons/coypu_drainage/assets/icons/"

var _buttons := {}


func _init() -> void:
	name = "Drainage"
	for command in COMMANDS:
		var button := Button.new()
		button.name = "Drainage_" + command
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.icon = load_icon(command)
		button.text = title_of(command)
		button.tooltip_text = "
".join(PackedStringArray([title_of(command), tip_of(command)]))
		button.toggle_mode = command != SECTIONS
		button.pressed.connect(choose.bind(command))
		add_child(button)
		_buttons[command] = button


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


## The buttons by the ids of [RibbonRows].
func ribbon_controls() -> Dictionary:
	var out := {}
	for command in COMMANDS:
		out[StringName("drainage." + command)] = _buttons[command]
	return out


func button(command: StringName) -> Button:
	return _buttons.get(command)


func choose(command: StringName) -> void:
	chosen.emit(command)


## Marks Draw… or the table as on: the tool runs, or the card is shown.
func set_on(command: StringName, on: bool) -> void:
	(_buttons[command] as Button).set_pressed_no_signal(on)

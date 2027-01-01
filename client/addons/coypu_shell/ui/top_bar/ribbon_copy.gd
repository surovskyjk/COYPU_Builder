class_name RibbonCopy
extends Button
## A command that stands on a second tab (T-347): it looks like the command's own button and passes the press on to it.

var _source: Button


func _init(source: Button) -> void:
	_source = source
	auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	theme_type_variation = &"RibbonButton"
	focus_mode = Control.FOCUS_NONE
	toggle_mode = source.toggle_mode
	pressed.connect(_pass_on)


func source() -> Button:
	return _source


func _process(_delta: float) -> void:
	if not is_instance_valid(_source) or not is_visible_in_tree():
		return
	text = _source.text
	icon = _source.icon
	tooltip_text = _source.tooltip_text
	disabled = _source.disabled
	if button_pressed != _source.button_pressed:
		set_pressed_no_signal(_source.button_pressed)


func _pass_on() -> void:
	RibbonMenu.press(_source)
	set_pressed_no_signal(_source.button_pressed)

class_name TimetableWindow
extends Window
## The timetable editor in a window of its own, over the app (T-311). It takes the panel from the dock and gives it back when it closes. Ctrl+Z and
## Ctrl+Y undo and redo here as in the app, whose own keys do not reach a window, and Ctrl+S saves the project.

## The window was closed: the panel goes back.
signal given_back()
## The project is to be saved.
signal save_wanted()

var _margin := MarginContainer.new()


func _init() -> void:
	name = "TimetableWindow"
	title = tr("Timetable")
	visible = false
	transient = true
	min_size = Vector2i(700, 360)
	var paper := PanelContainer.new()
	paper.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(paper)
	_margin.set_anchors_preset(Control.PRESET_FULL_RECT)
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		_margin.add_theme_constant_override(side, 8)
	add_child(_margin)
	close_requested.connect(close)


func take(panel: Control) -> void:
	panel.reparent(_margin, false)
	popup_centered_ratio(0.94)
	var bar := get_theme_constant(&"title_height")
	if is_embedded() and position.y < bar:  # the title lies above the window's own area
		size.y -= bar - position.y
		position.y = bar


func close() -> void:
	hide()
	given_back.emit()


func _input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not visible:
		return
	if SheetGrid.is_save_key(key):
		set_input_as_handled()
		save_wanted.emit()
		return
	if gui_get_focus_owner() is LineEdit:
		return
	var action := UiShell.history_action_for_key(key)
	if action.is_empty():
		return
	set_input_as_handled()
	if action == UiShell.HISTORY_UNDO:
		Session.undo()
	else:
		Session.redo()

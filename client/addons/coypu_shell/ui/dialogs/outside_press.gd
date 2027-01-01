class_name OutsidePress
extends Node
## Closes a window that is not exclusive when the user presses outside it, as a menu closes (T-363). While the window is open, a node of this
## class takes the input of the main window before anything else: nothing behind the window is pressed or typed into. The close button of
## the main window, which an exclusive window would block, works. The window lets go of its field as it hides, so what was typed is kept.

const _BUTTONS: Array[MouseButton] = [MOUSE_BUTTON_LEFT, MOUSE_BUTTON_RIGHT, MOUSE_BUTTON_MIDDLE]

var _window: Window


static func guard(window: Window) -> void:
	window.visibility_changed.connect(func() -> void:
		if window.visible:
			var node := OutsidePress.new()
			node.name = "OutsidePress"
			node._window = window
			# The last node of the tree is the first to get the input.
			window.get_tree().root.add_child.call_deferred(node))


func _ready() -> void:
	if not is_instance_valid(_window) or not _window.visible:
		queue_free()
		return
	_window.visibility_changed.connect(_on_visibility_changed)
	_window.focus_exited.connect(_on_focus_lost, CONNECT_DEFERRED)
	_window.tree_exiting.connect(queue_free)


func _on_visibility_changed() -> void:
	if not _window.visible:
		for picker in _open_windows():
			picker.hide()
		queue_free()


func _input(event: InputEvent) -> void:
	if is_queued_for_deletion():
		return
	get_viewport().set_input_as_handled()
	var button := event as InputEventMouseButton
	var outside := button != null and button.pressed and _BUTTONS.has(button.button_index)
	if (outside or event.is_action_pressed(&"ui_cancel")) and _open_windows().is_empty():
		_window.hide()


## The window's own pickers and lists, which are answered first.
func _open_windows() -> Array[Window]:
	var found: Array[Window] = []
	for child: Node in _window.find_children("*", "Window", true, false):
		if (child as Window).visible:
			found.append(child)
	return found


## Another window that blocks the main window, such as the question about unsaved work, would lie hidden behind this one.
func _on_focus_lost() -> void:
	if is_queued_for_deletion() or not _window.visible:
		return
	for other: Window in _window.get_tree().root.get_embedded_subwindows():
		if other != _window and other.visible and other.has_focus() and not _window.is_ancestor_of(other):
			if other.exclusive:
				_window.hide()
			else:
				_window.gui_release_focus()
			return

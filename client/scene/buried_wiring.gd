class_name BuriedWiring
extends Node
## The composition root's part of what lies in the ground (T-330): drainage and cables are drawn without a depth test, so inside the train
## they would lie over the desk, the walls and the screens. Once a frame, after the cab has decided what it shows ([CabRide]), the editors
## hear whether the view is inside; their layers keep their state.

var _is_inside := Callable()
var _editors: Array = []


## `is_inside` is `() -> bool`; each of `editors` has `set_inside_train(bool)`.
func setup(is_inside: Callable, editors: Array) -> void:
	name = "BuriedWiring"
	process_priority = 1002
	_is_inside = is_inside
	_editors = editors


func _process(_delta: float) -> void:
	var inside := bool(_is_inside.call())
	for editor: Node in _editors:
		editor.call("set_inside_train", inside)

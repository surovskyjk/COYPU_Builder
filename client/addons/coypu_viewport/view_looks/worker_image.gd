class_name WorkerImage
extends RefCounted
## An image made by code on a worker ahead of its use (T-318): [method start] at the program's start, [method take] when it is needed. A
## look switched to in the first second waits for the rest of the work; later ones for nothing.

var _make: Callable
var _task := -1
var _image: Image


## `make` returns the image; it runs on any thread and touches no node.
func _init(make: Callable) -> void:
	_make = make


## Begins the work on a worker, once.
func start() -> void:
	if _task >= 0 or _image != null:
		return
	_task = WorkerThreadPool.add_task(func() -> void: _image = _make.call())


## The image, waited for or made here when nothing began it. Main thread only.
func take() -> Image:
	if _task >= 0:
		WorkerThreadPool.wait_for_task_completion(_task)
		_task = -1
	if _image == null:
		_image = _make.call()
	return _image

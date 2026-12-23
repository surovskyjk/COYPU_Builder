class_name RadialInput
extends Node
## The right click that opens the radial menu (T-274). It sits under the 3D view's [SubViewport]: the press is read where nothing over the
## view took it, and the release and the motion wherever they end.
##
## A press and release within [constant CLICK_SLOP_PX] and [constant HOLD_MS] is a click: [signal clicked]. A button held longer without
## moving opens the ring too, and its release then chooses: [signal held]. A drag opens nothing. Every position is in the view's pixels.

signal clicked(at: Vector2)
signal held(at: Vector2)

const CLICK_SLOP_PX := 5.0
const HOLD_MS := 300

var _down := false
var _from := Vector2.ZERO
var _since_ms := 0


func _init() -> void:
	name = "RadialInput"
	set_process(false)


func _unhandled_input(event: InputEvent) -> void:
	var button := event as InputEventMouseButton
	if button != null and button.pressed and button.button_index == MOUSE_BUTTON_RIGHT:
		press(button.position)


func _input(event: InputEvent) -> void:
	var button := event as InputEventMouseButton
	if button != null:
		if button.button_index == MOUSE_BUTTON_RIGHT and not button.pressed:
			release(button.position)
		elif button.pressed and button.button_index != MOUSE_BUTTON_RIGHT:
			cancel()  # another button joined: a gesture of the view, not a click
	elif event is InputEventMouseMotion:
		move((event as InputEventMouseMotion).position)


func press(at: Vector2, now_ms: int = Time.get_ticks_msec()) -> void:
	_down = true
	_from = at
	_since_ms = now_ms
	set_process(true)


func move(at: Vector2) -> void:
	if _down and at.distance_to(_from) > CLICK_SLOP_PX:
		cancel()


func release(at: Vector2, now_ms: int = Time.get_ticks_msec()) -> void:
	if not _down:
		return
	move(at)
	var is_click := _down and now_ms - _since_ms <= HOLD_MS
	cancel()
	if is_click:
		clicked.emit(_from)


func cancel() -> void:
	_down = false
	set_process(false)


func is_down() -> bool:
	return _down


func _process(_delta: float) -> void:
	tick()


## Opens the ring under a button held still for longer than a click.
func tick(now_ms: int = Time.get_ticks_msec()) -> void:
	if _down and now_ms - _since_ms > HOLD_MS:
		cancel()
		held.emit(_from)

class_name DrawingMoveTool
extends Node3D
## Moves an attached drawing by picked points (T-283, contract 1): the user clicks a point of the drawing and the place it belongs to, then
## a second pair. Two pairs give a shift, a turn and a scale; Enter after the first pair gives a shift only. [DrawingMoveDialog]
## shows the move before it is made. Backspace takes the last click back, Esc cancels.
##
## A click lands where [method LineDesignTool.ground_point] says, in 64-bit floats. The backend takes the drawing's nearest vertex for the
## points on the drawing, and it computes the move.

## The user accepted the move: import `source_id` again with `placement` in its settings.
signal move_accepted(source_id: String, placement: Array)
signal ended

var _handles: PiHandles
var _terrain_t := Callable()
var _dialog: DrawingMoveDialog
var _active := false
var _source_id := ""
var _picks: Array[Dictionary] = []  # {e, n, radius_m}
var _lines: Array[GhostLine] = [GhostLine.new(), GhostLine.new()]


func _init() -> void:
	name = "DrawingMoveTool"
	for line in _lines:
		add_child(line)


func setup(handles: PiHandles, dialog: DrawingMoveDialog, terrain_t: Callable = Callable()) -> void:
	_handles = handles
	_terrain_t = terrain_t
	_dialog = dialog
	_dialog.accepted.connect(_on_accepted)
	_dialog.closed.connect(cancel)


func dialog() -> DrawingMoveDialog:
	return _dialog


func is_active() -> bool:
	return _active


func pick_count() -> int:
	return _picks.size()


func ghosts() -> Array[GhostLine]:
	return _lines


func begin(source_id: String) -> void:
	_source_id = source_id
	_active = true
	_picks.clear()
	_draw_pairs()
	_tell()


func cancel() -> void:
	if not _active:
		return
	_end()
	EventBus.status_message.emit("")
	ended.emit()


## The next words for `count` clicks made.
static func prompt(count: int) -> String:
	match count:
		0:
			return TranslationServer.translate("Click a point of the drawing.")
		1:
			return TranslationServer.translate("Click where that point belongs.")
		2:
			return TranslationServer.translate("Click a second point of the drawing, or press Enter to shift it only.")
		3:
			return TranslationServer.translate("Click where the second point belongs.")
	return ""


func place_at(screen: Vector2) -> bool:
	if not _active or _dialog.visible or _picks.size() >= 4:
		return false
	var at := LineDesignTool.ground_point(_handles, _terrain_t, screen)
	if at.is_empty():
		return false
	_picks.append(at)
	_draw_pairs()
	_tell()
	if _picks.size() == 4:
		finish()
	return true


## Opens the dialog for the complete pairs, each [E, N, E, N].
func finish() -> void:
	if _picks.size() < 2 or _dialog.visible:
		return
	var pairs: Array = []
	var snap := 0.0
	for index in _picks.size() / 2:
		var from := _picks[2 * index]
		var to := _picks[2 * index + 1]
		pairs.append([from["e"], from["n"], to["e"], to["n"]])
		snap = maxf(snap, float(from["radius_m"]))
	_dialog.open_for(_source_id, pairs, snap)


func handle_key(key: InputEventKey) -> bool:
	if not _active or key == null or not key.pressed or key.echo:
		return false
	match key.keycode:
		KEY_ESCAPE:
			cancel()
			return true
		KEY_ENTER, KEY_KP_ENTER:
			finish()
			return true
		KEY_BACKSPACE:
			_picks.pop_back()
			_draw_pairs()
			_tell()
			return true
	return false


func _input(event: InputEvent) -> void:
	if not _active or _dialog.visible or not (event is InputEventMouseButton):
		return
	var button := event as InputEventMouseButton
	if button.button_index != MOUSE_BUTTON_LEFT or not button.pressed:
		return
	get_viewport().set_input_as_handled()
	place_at(button.position)


func _tell() -> void:
	EventBus.status_message.emit(prompt(_picks.size()))


func _end() -> void:
	_active = false
	_picks.clear()
	_draw_pairs()
	if _dialog.visible:
		_dialog.hide()


func _on_accepted(placement: Array) -> void:
	var source_id := _source_id
	_end()
	move_accepted.emit(source_id, placement)
	ended.emit()


## A line from each point of the drawing to the place it goes, local to the first (T-233, Part B).
func _draw_pairs() -> void:
	for index in _lines.size():
		if _picks.size() < 2 * index + 2:
			_lines[index].hide_ghost()
			continue
		var from: PackedFloat64Array = _picks[2 * index]["base"]
		var to: PackedFloat64Array = _picks[2 * index + 1]["base"]
		_lines[index].show_polyline(PackedVector3Array([Vector3.ZERO, Origin.vector_of(Origin.diff64(to, from))]), true)
		Origin.place(_lines[index], from)

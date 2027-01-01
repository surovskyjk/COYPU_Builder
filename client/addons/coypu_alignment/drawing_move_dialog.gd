class_name DrawingMoveDialog
extends ConfirmationDialog
## The move of an attached drawing by picked points (T-283, contract 1), before it is made: the shift, the turn and the scale the backend
## found (`dxf.placement`), with a tick to keep the drawing's size. Move closes the dialog and gives the placement to import with.

signal accepted(placement: Array)
signal closed

const WIDTH_PX := 440

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params)

var _params := {}
var _placement: Array = []
var _generation := 0
var _text: Label
var _error: Label
var _keep_size: CheckBox


func _init() -> void:
	name = "DrawingMoveDialog"
	title = tr("Move the drawing")
	min_size = Vector2i(WIDTH_PX, 0)
	exclusive = true
	ok_button_text = tr("Move")
	cancel_button_text = tr("Cancel")
	var box := VBoxContainer.new()
	box.add_theme_constant_override(&"separation", 8)
	add_child(box)
	_text = _wrapped(&"")
	box.add_child(_text)
	_keep_size = CheckBox.new()
	_keep_size.name = "KeepSize"
	_keep_size.text = tr("Keep the drawing's size")
	_keep_size.toggled.connect(func(_on: bool) -> void: ask())
	box.add_child(_keep_size)
	_error = _wrapped(&"ErrorLabel")
	_error.visible = false
	box.add_child(_error)
	confirmed.connect(func() -> void: accepted.emit(_placement))
	canceled.connect(func() -> void: closed.emit())


## The move in words: `result` is a `dxf.placement` answer for `pairs` pairs.
static func move_text(result: Dictionary, pairs: int) -> String:
	var lines := PackedStringArray([TranslationServer.translate("Shift: %s m") % Fmt.number(float(result.get("shift_m", 0.0)), 3)])
	if pairs > 1:
		lines.append(TranslationServer.translate("Turn: %s°") % Fmt.number(float(result.get("turn_deg", 0.0)), 4))
		lines.append(TranslationServer.translate("Scale: %s") % Fmt.number(float(result.get("scale", 1.0)), 6))
		if float(result.get("error_m", 0.0)) > 0.0005:
			lines.append(TranslationServer.translate("Each point misses its place by %s m.") % Fmt.number(float(result["error_m"]), 3))
	return "\n".join(lines)


func keep_size_check() -> CheckBox:
	return _keep_size


func text() -> String:
	return _text.text


func error_text() -> String:
	return _error.text if _error.visible else ""


## Opens for the source `source_id` and its picked `pairs`, each [E, N, E, N].
func open_for(source_id: String, pairs: Array, snap_m: float) -> void:
	_params = {"source_id": source_id, "pairs": pairs, "snap_m": snap_m}
	_keep_size.set_pressed_no_signal(false)
	_keep_size.visible = pairs.size() > 1
	_text.text = ""
	if DisplayServer.get_name() != "headless":
		popup_centered(Vector2i(WIDTH_PX, 0))
	else:
		show()
	await ask()


## Coroutine: asks the backend for the move of the pairs.
func ask() -> void:
	_generation += 1
	var generation := _generation
	get_ok_button().disabled = true
	var params := _params.duplicate(true)
	params["keep_size"] = _keep_size.button_pressed
	var reply: IpcEnvelope = await requester.call("dxf.placement", params)
	if generation != _generation:
		return
	var ok := reply != null and reply.type == "res"
	_error.visible = not ok
	if ok:
		_placement = Array(reply.result.get("placement", []))
		_text.text = move_text(reply.result, (_params["pairs"] as Array).size())
	else:
		_error.text = Messages.of_error(reply.error) if reply != null else tr("No answer from the calculation service.")
	get_ok_button().disabled = not ok


func _wrapped(variation: StringName) -> Label:
	var label := Label.new()
	label.theme_type_variation = variation
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size.x = WIDTH_PX - 48
	return label

class_name LineDesignDialog
extends ConfirmationDialog
## The report of a drawn line read as a design (T-283, contract 4): its straights and arcs with their lengths and radii, how far the design
## lies from the line at most, and the design's name, tolerance and direction. Make design sends `design.from_line`; a change of the
## tolerance reads the line again. A refusal is shown and keeps the dialog open.

## `result` is the `dxf.line_at` answer the dialog shows now.
signal read_line(result: Dictionary)
signal made(design_id: String, result: Dictionary)
## The dialog was closed and no design was made.
signal closed

const WIDTH_PX := 460
const DEFAULT_TOLERANCE_MM := 20.0
const MIN_TOLERANCE_MM := 1.0
const MAX_TOLERANCE_MM := 1000.0
const SHOWN_ELEMENTS := 12
const RELOAD_DELAY_SEC := 0.4

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params)

var _result := {}
var _found: Label
var _elements: Label
var _name_field: LineEdit
var _tolerance: SpinBox
var _reverse: CheckBox
var _error: Label
var _timer: Timer
var _busy := false
var _generation := 0


func _init() -> void:
	name = "LineDesignDialog"
	title = tr("Make a design from this line")
	min_size = Vector2i(WIDTH_PX, 0)
	exclusive = true
	dialog_hide_on_ok = false
	ok_button_text = tr("Make design")
	cancel_button_text = tr("Cancel")
	_build()
	confirmed.connect(func() -> void: submit())
	canceled.connect(func() -> void: closed.emit())


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## The first sentences of the report: the line's layer and length, and the largest deviation.
static func found_text(result: Dictionary) -> String:
	var lines := PackedStringArray([TranslationServer.translate("Layer %s, %s m long.") % [String(result.get("layer", "")), Fmt.number(float(result.get("length_m", 0.0)), 2)]])
	if String(result.get("problem", "")).is_empty():
		lines.append(TranslationServer.translate("Largest deviation of the design from the line: %s.") % deviation_text(float(result.get("deviation_m", 0.0))))
	return "\n".join(lines)


static func deviation_text(metres: float) -> String:
	return "%s mm" % Fmt.number(metres * 1000.0, 1) if metres < 1.0 else "%s m" % Fmt.number(metres, 2)


## One line for each straight and arc, the first [constant SHOWN_ELEMENTS] of them.
static func elements_text(elements: Array) -> String:
	var lines := PackedStringArray()
	for element: Dictionary in elements.slice(0, SHOWN_ELEMENTS):
		var length := Fmt.number(float(element.get("length_m", 0.0)), 2)
		var radius: Variant = element.get("radius_m")
		if radius == null:
			lines.append(TranslationServer.translate("Straight, %s m") % length)
		elif float(radius) > 0.0:
			lines.append(TranslationServer.translate("Left curve, R %s m, %s m") % [Fmt.number(float(radius), 2), length])
		else:
			lines.append(TranslationServer.translate("Right curve, R %s m, %s m") % [Fmt.number(-float(radius), 2), length])
	if elements.size() > SHOWN_ELEMENTS:
		var more := elements.size() - SHOWN_ELEMENTS
		lines.append(TranslationServer.translate_plural("and %s more element", "and %s more elements", more) % Fmt.count(more))
	return "\n".join(lines)


# --- the dialog --------------------------------------------------------------------------------------------

func name_field() -> LineEdit:
	return _name_field


func tolerance_box() -> SpinBox:
	return _tolerance


func reverse_check() -> CheckBox:
	return _reverse


func error_text() -> String:
	return _error.text if _error.visible else ""


func tolerance_m() -> float:
	return _tolerance.value / 1000.0


## Shows the line `result` describes and opens the dialog.
func show_line(result: Dictionary) -> void:
	_generation += 1
	_name_field.text = String(result.get("layer", ""))
	_reverse.button_pressed = false
	_render(result)
	if is_inside_tree() and DisplayServer.get_name() != "headless":
		popup_centered(Vector2i(WIDTH_PX, 0))
	else:
		show()


## Coroutine: reads the same line at the tolerance the form holds.
func reread() -> void:
	if _result.is_empty():
		return
	_generation += 1
	var generation := _generation
	var reply: IpcEnvelope = await requester.call("dxf.line_at", {
		"source_id": String(_result["source_id"]), "key": String(_result["key"]), "tolerance_m": tolerance_m(),
	})
	if generation != _generation:
		return
	if reply == null or reply.type != "res":
		_show_error(Messages.of_error(reply.error) if reply != null else tr("No answer from the calculation service."))
		return
	_render(reply.result)


func request_params() -> Dictionary:
	return {
		"source_id": String(_result.get("source_id", "")), "key": String(_result.get("key", "")), "name": _name_field.text.strip_edges(),
		"tolerance_m": tolerance_m(), "reverse": _reverse.button_pressed,
	}


## Coroutine. Sends `design.from_line`. True when the backend made the design.
func submit() -> bool:
	if _busy or get_ok_button().disabled:
		return false
	_busy = true
	get_ok_button().disabled = true
	var reply: IpcEnvelope = await requester.call("design.from_line", request_params())
	_busy = false
	get_ok_button().disabled = false
	if reply == null or reply.type != "res":
		_show_error(Messages.of_error(reply.error) if reply != null else tr("No answer from the calculation service."))
		return false
	hide()
	made.emit(String(reply.result.get("design_id", "")), reply.result)
	return true


func _render(result: Dictionary) -> void:
	_result = result.duplicate(true)
	_found.text = found_text(result)
	_elements.text = elements_text(result.get("elements", []))
	var problem := String(result.get("problem", ""))
	_show_error("" if problem.is_empty() else Messages.text(problem, result.get("problem_args", {}), String(result.get("problem_text", ""))))
	get_ok_button().disabled = not problem.is_empty()
	reset_size()
	read_line.emit(result)


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func _build() -> void:
	var box := VBoxContainer.new()
	box.add_theme_constant_override(&"separation", 8)
	add_child(box)
	_found = _wrapped(&"")
	box.add_child(_found)
	_elements = _wrapped(&"HintLabel")
	box.add_child(_elements)
	_name_field = LineEdit.new()
	_name_field.name = "DesignName"
	box.add_child(_row(tr("Name"), _name_field))
	_tolerance = SpinBox.new()
	_tolerance.name = "Tolerance"
	_tolerance.min_value = MIN_TOLERANCE_MM
	_tolerance.max_value = MAX_TOLERANCE_MM
	_tolerance.value = DEFAULT_TOLERANCE_MM
	_tolerance.tooltip_text = tr("How far a straight or an arc may lie from the line's vertices. A line drawn by hand needs more.")
	_tolerance.value_changed.connect(func(_value: float) -> void: _timer.start())
	box.add_child(_row(tr("Tolerance [mm]"), _tolerance))
	_reverse = CheckBox.new()
	_reverse.name = "Reverse"
	_reverse.text = tr("Start the stations at the line's other end")
	box.add_child(_reverse)
	_error = _wrapped(&"ErrorLabel")
	_error.visible = false
	box.add_child(_error)
	_timer = Timer.new()
	_timer.one_shot = true
	_timer.wait_time = RELOAD_DELAY_SEC
	_timer.timeout.connect(func() -> void:
		if visible:
			reread())
	add_child(_timer)


func _row(caption: String, field: Control) -> HBoxContainer:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = caption
	label.custom_minimum_size.x = 160.0
	row.add_child(label)
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(field)
	return row


func _wrapped(variation: StringName) -> Label:
	var label := Label.new()
	label.theme_type_variation = variation
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size.x = WIDTH_PX - 48
	return label

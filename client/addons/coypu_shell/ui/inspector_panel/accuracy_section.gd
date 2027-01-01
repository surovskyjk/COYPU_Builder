class_name AccuracySection
extends VBoxContainer
## The Inspector's Map scale and Height system of the project (T-309). The map scale is `project.map_scale` in the middle of the longest
## track: how many millimetres a kilometre of ground differs on the map, from the projection, from the height and together. The height
## system is the project's setting `heights.system`; unset, the field shows the name the grid implies as its placeholder.
##
## The field commits on Enter or when the focus leaves it, and an empty one takes the grid's name again. A refusal is shown under it with
## the stored name put back.

## The focus left the field: the Inspector runs a rebuild that waited for it.
signal edit_finished()

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope: return await Backend.request(method, params)

const CAPTION_PX := 27.0

var _scale: Label
var _heights: LineEdit
var _error: Label
var _stored := ""
var _asked := 0


func _init() -> void:
	name = "Accuracy"
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 2)
	visible = false
	add_child(_caption(tr("Map scale")))
	_scale = Label.new()
	_scale.name = "Scale"
	_scale.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_scale.mouse_filter = Control.MOUSE_FILTER_STOP
	_scale.tooltip_text = tr("Coordinates, stations and design lengths are map lengths. In the middle of the longest track, a kilometre on the ground is this much longer or shorter on the map.")
	add_child(_scale)
	var heights_caption := _caption(tr("Height system"))
	heights_caption.custom_minimum_size.y = CAPTION_PX  # as far from the row above as the panel's own rows
	heights_caption.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
	add_child(heights_caption)
	_heights = LineEdit.new()
	_heights.name = "Heights"
	_heights.max_length = 64
	_heights.tooltip_text = tr("The system the project's heights are in. The name goes to LandXML, IFC, the sheets and the setting-out table; no height is changed. Empty: the name that goes with the coordinate system.")
	_heights.text_submitted.connect(func(_text: String) -> void: commit())
	_heights.focus_exited.connect(_on_focus_exited)
	add_child(_heights)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	add_child(_error)


func scale_label() -> Label:
	return _scale


func heights_field() -> LineEdit:
	return _heights


func error_label() -> Label:
	return _error


## A difference in millimetres per kilometre with its sign: "−118.0".
static func difference(value: float) -> String:
	var shown := Fmt.number(absf(value), 1)
	var sign_text := "" if absf(value) < 0.05 else ("+" if value > 0.0 else "−")
	return sign_text + shown


## The row's text for a `project.map_scale` reply.
static func scale_text(reply: Dictionary) -> String:
	return TranslationServer.translate("%s mm/km\nprojection %s, height %s") % [
		difference(float(reply.get("combined_mm_per_km", 0.0))), difference(float(reply.get("projection_mm_per_km", 0.0))),
		difference(float(reply.get("height_mm_per_km", 0.0)))]


## Coroutine. Reads both values of the project again; a project with no coordinates hides the section, and one off a map projection
## says so in the scale's place.
func refresh() -> void:
	_asked += 1
	var asked := _asked
	var reply: IpcEnvelope = await requester.call("project.map_scale", {})
	if asked != _asked or reply == null:
		return
	_error.visible = false
	if reply.type != "res":
		visible = String(reply.error.get("key", "")) == "map_scale.no_projection"
		_scale.text = Messages.of_error(reply.error)
		return
	visible = true
	_scale.text = scale_text(reply.result)
	var system := String(reply.result.get("height_system")) if reply.result.get("height_system") is String else ""
	var is_set := bool(reply.result.get("height_system_set", false))
	_stored = system if is_set else ""
	_heights.placeholder_text = tr("Not named") if system.is_empty() else system
	if not _heights.has_focus():
		_heights.text = _stored


## Coroutine. Sends the field's name when it is not the stored one; one undoable command.
func commit() -> void:
	var typed := _heights.text.strip_edges()
	if not visible or typed == _stored:
		return
	var before := _stored
	_stored = typed
	var value: Variant = null if typed.is_empty() else typed
	var reply: IpcEnvelope = await requester.call("project.set_setting", {"key": "heights.system", "value": value})
	if reply != null and reply.type == "res":
		_error.visible = false
		EventBus.status_message.emit(tr("Done. Ctrl+Z undoes it."))
		await refresh()
		return
	_stored = before
	_heights.text = before
	_error.text = tr("No answer from the calculation service.") if reply == null else Messages.of_error(reply.error)
	_error.visible = true


func _on_focus_exited() -> void:
	edit_finished.emit()
	commit()


func _caption(text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.theme_type_variation = &"MutedLabel"
	return label

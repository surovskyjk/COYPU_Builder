class_name DxfPreview
extends VBoxContainer
## A DXF drawing before its import (T-283, contract 1), on the Settings page of the [ImportDialog]: a small plan picture with the project's
## designs over the drawing, a sentence that says where the drawing lies, and its layers with their colours and entity counts, each with a
## tick to load it. The backend reads the file (`dxf.preview`) with the settings of the form, so a change of the coordinate system, the axis
## order or the drawing unit reads it again.

## The ticked layers changed. `names` is null while every layer is ticked, as `ImportSettings.layers` takes it.
signal layers_changed(names: Variant)
## The picture and the layers show a new answer, or an error.
signal shown

const PICTURE_HEIGHT_PX := 210.0
const LIST_HEIGHT_PX := 120.0
const SWATCH_PX := 12
const MARGIN_PX := 10.0
const RELOAD_DELAY_SEC := 0.4
const MAX_BUSY_RETRIES := 6
const BUSY_WAIT_SEC := 0.5
## The designs join the picture's extent while they lie within this many drawing sizes of the drawing.
const NEAR_FACTOR := 2.0
const DESIGN_WIDTH_PX := 2.5
const DESIGN_COLOUR := Color(1.0, 0.62, 0.2)
const BACKGROUND := Color(0.09, 0.1, 0.12)
const LINE_WIDTH_PX := 1.0


## The picture. North is up; the drawing's lines come in their layer's colour, the designs above them.
class Picture:
	extends Control

	var lines: Array[PackedVector2Array] = []
	var layer_of: PackedInt32Array = []
	var colours: Array[Color] = []
	var designs: Array[PackedVector2Array] = []
	var hidden_layers := {}  # layer index -> true
	var extent := Rect2()

	func _init() -> void:
		name = "Picture"
		clip_contents = true
		custom_minimum_size = Vector2(0, PICTURE_HEIGHT_PX)
		size_flags_horizontal = Control.SIZE_EXPAND_FILL

	## The transform from metres (E, N about the reply's origin) to the control's pixels.
	func to_pixels() -> Transform2D:
		var room := (size - Vector2.ONE * 2.0 * MARGIN_PX).max(Vector2.ONE)
		var span := extent.size.max(Vector2.ONE * 0.001)
		var factor := minf(room.x / span.x, room.y / span.y)
		var middle := extent.get_center()
		return Transform2D(Vector2(factor, 0), Vector2(0, -factor), size * 0.5 - Vector2(middle.x, -middle.y) * factor)

	func _draw() -> void:
		draw_rect(Rect2(Vector2.ZERO, size), BACKGROUND)
		if extent.size == Vector2.ZERO:
			return
		var to_px := to_pixels()
		for index in lines.size():
			if not hidden_layers.has(layer_of[index]):
				draw_polyline(to_px * lines[index], colours[layer_of[index]], LINE_WIDTH_PX, true)
		for line in designs:
			draw_polyline(to_px * line, DESIGN_COLOUR, DESIGN_WIDTH_PX, true)


## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). The import dialog shares its own.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope: return await Backend.request(method, params)

var _picture := Picture.new()
var _place: Label
var _error: Label
var _list_head: HBoxContainer
var _list_scroll: ScrollContainer
var _list: VBoxContainer
var _checks: Array[CheckBox] = []
var _generation := 0
var _path := ""
var _params := {}
var _wanted: Variant = null
var _timer: Timer


func _init() -> void:
	name = "DxfPreview"
	add_theme_constant_override(&"separation", 6)
	add_child(_picture)
	_place = _wrapped("Place", &"HintLabel")
	add_child(_place)
	_error = _wrapped("Error", &"ErrorLabel")
	_error.visible = false
	add_child(_error)
	_list_head = HBoxContainer.new()
	var caption := Label.new()
	caption.text = tr("Layers to load")
	caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_list_head.add_child(caption)
	for spec: Array in [["AllLayers", tr("All"), true], ["NoLayers", tr("None", "none of the list"), false]]:
		var button := Button.new()
		button.name = String(spec[0])
		button.text = String(spec[1])
		button.flat = true
		button.pressed.connect(tick_all.bind(bool(spec[2])))
		_list_head.add_child(button)
	add_child(_list_head)
	_list_scroll = ScrollContainer.new()
	_list_scroll.custom_minimum_size = Vector2(0, LIST_HEIGHT_PX)
	_list_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_list = VBoxContainer.new()
	_list.name = "Layers"
	_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_list_scroll.add_child(_list)
	add_child(_list_scroll)
	_timer = Timer.new()
	_timer.one_shot = true
	_timer.wait_time = RELOAD_DELAY_SEC
	_timer.timeout.connect(func() -> void: read())
	add_child(_timer)


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## The lines of a blob pair: `xy` holds the points of all of them, two floats each, and `counts` how many each has.
static func unpack_lines(xy: PackedFloat32Array, counts: PackedInt32Array) -> Array[PackedVector2Array]:
	var found: Array[PackedVector2Array] = []
	var at := 0
	for count in counts:
		var line := PackedVector2Array()
		line.resize(count)
		for index in count:
			line[index] = Vector2(xy[at], xy[at + 1])
			at += 2
		found.append(line)
	return found


## A layer's tooltip: its name and how many lines, points and texts it holds.
static func layer_text(layer_name: String, layer: Dictionary) -> String:
	var lines := int(layer.get("lines", 0))
	var points := int(layer.get("points", 0))
	var texts := int(layer.get("texts", 0))
	return TranslationServer.translate("%s: %s, %s, %s") % [layer_name,
		TranslationServer.translate_plural("%s line", "%s lines", lines) % Fmt.count(lines, true),
		TranslationServer.translate_plural("%s point", "%s points", points) % Fmt.count(points, true),
		TranslationServer.translate_plural("%s text", "%s texts", texts) % Fmt.count(texts, true)]


## The sentence under the picture: how much the drawing holds, its unit, and where it lies.
static func place_text(result: Dictionary) -> String:
	var entities := 0
	for layer: Dictionary in result.get("layers", []):
		entities += int(layer.get("entities", 0))
	var parts := PackedStringArray([TranslationServer.translate_plural("%s entity.", "%s entities.", entities) % Fmt.count(entities, true)])
	if int(result.get("lines_drawn", 0)) < int(result.get("lines", 0)):
		var drawn := int(result.get("lines_drawn", 0))
		parts.append(TranslationServer.translate_plural("The picture shows the %s longest line.", "The picture shows the %s longest lines.", drawn) % Fmt.count(drawn, true))
	var distance: Variant = result.get("distance_m")
	if distance == null:
		parts.append(TranslationServer.translate("The project has no alignment to compare its place with."))
	elif float(distance) <= 0.0:
		parts.append(TranslationServer.translate("The drawing lies over the project's alignments."))
	else:
		parts.append(TranslationServer.translate("The drawing lies %s from the project's alignments. Check the coordinate system, the axis order and the unit.") % distance_text(float(distance)))
	return " ".join(parts)


static func distance_text(metres: float) -> String:
	return "%s km" % Fmt.number(metres / 1000.0, 1) if metres >= 1000.0 else "%s m" % Fmt.number(metres, 0)


# --- the widget --------------------------------------------------------------------------------------------

func picture() -> Picture:
	return _picture


func place_label() -> Label:
	return _place


func error_text() -> String:
	return _error.text if _error.visible else ""


func layer_checks() -> Array[CheckBox]:
	return _checks


## The ticked layers, or null while every one is ticked.
func ticked() -> Variant:
	var names: Array = []
	for check in _checks:
		if check.button_pressed:
			names.append(String(check.get_meta(&"layer_name")))
	return null if names.size() == _checks.size() else names


func tick_all(on: bool) -> void:
	for check in _checks:
		check.set_pressed_no_signal(on)
	_on_ticked(on)


## Shows `path` read with `settings` (the import's own). `settings.layers` ticks its layers; null ticks them all.
func show_file(path: String, settings: Dictionary) -> void:
	_wanted = settings.get("layers")
	_path = path
	_take(settings)
	await read()


## The settings of the form changed: the file is read again a moment after the last change, when one the picture depends on is new.
func follow(settings: Dictionary) -> void:
	if _path.is_empty():
		return
	var before := _params
	_take(settings)
	if _params != before:
		_wanted = ticked() if not _checks.is_empty() else _wanted
		_timer.start()


func clear() -> void:
	_path = ""
	_generation += 1
	_timer.stop()


func _take(settings: Dictionary) -> void:
	_params = {
		"path": _path, "horizontal_crs": settings.get("horizontal_crs"), "coordinate_order": String(settings.get("coordinate_order", "auto")),
		"drawing_unit_m": settings.get("drawing_unit_m"),
		"placement": settings.get("placement"),
	}


## Coroutine: asks for the preview; an answer that a newer question overtook is dropped.
func read() -> void:
	_generation += 1
	var generation := _generation
	_place.text = tr("Reading the drawing…")
	_error.visible = false
	var reply: IpcEnvelope = null
	for attempt in MAX_BUSY_RETRIES:
		reply = await requester.call("dxf.preview", _params.duplicate())
		if generation != _generation:
			return
		if reply == null or reply.type == "res" or String(reply.error.get("code", "")) != "E_BUSY":
			break
		await get_tree().create_timer(BUSY_WAIT_SEC).timeout
		if generation != _generation:
			return
	if reply == null or reply.type != "res":
		_place.text = ""
		_error.text = Messages.of_error(reply.error) if reply != null else tr("No answer from the calculation service.")
		_error.visible = true
		_picture.extent = Rect2()
		_picture.queue_redraw()
		shown.emit()
		return
	_show(reply.result, reply.blobs)
	shown.emit()


func _show(result: Dictionary, blobs: Dictionary) -> void:
	_picture.lines = unpack_lines(blobs.get("xy", PackedFloat32Array()), blobs.get("counts", PackedInt32Array()))
	_picture.layer_of = blobs.get("layer", PackedInt32Array())
	_picture.designs = unpack_lines(blobs.get("design_xy", PackedFloat32Array()), blobs.get("design_counts", PackedInt32Array()))
	_picture.colours.clear()
	for layer: Dictionary in result.get("layers", []):
		_picture.colours.append(_colour_of(layer))
	var limits: Array = result.get("extent", [0.0, 0.0, 0.0, 0.0])
	var origin: Array = result.get("origin", [0.0, 0.0])
	# The extent is in float64 and the origin beside it, so the difference is small enough for a Vector2.
	var low := Vector2(float(limits[0]) - float(origin[0]), float(limits[1]) - float(origin[1]))
	var high := Vector2(float(limits[2]) - float(origin[0]), float(limits[3]) - float(origin[1]))
	_picture.extent = Rect2(low, high - low)
	var distance: Variant = result.get("distance_m")
	var reach := maxf(_picture.extent.size.x, _picture.extent.size.y) * NEAR_FACTOR
	if distance != null and float(distance) > 0.0 and float(distance) <= reach:
		for line in _picture.designs:
			for point in line:
				if _picture.extent.grow(reach).has_point(point):
					_picture.extent = _picture.extent.expand(point)
	_place.text = place_text(result)
	_fill_layers(result.get("layers", []))
	_picture.queue_redraw()


func _fill_layers(layers: Array) -> void:
	for child: Node in _list.get_children():
		_list.remove_child(child)
		child.queue_free()
	_checks.clear()
	for index in layers.size():
		var layer: Dictionary = layers[index]
		var layer_name := String(layer.get("name", ""))
		var check := CheckBox.new()
		check.text = tr("%s (%s)") % [layer_name, Fmt.count(int(layer.get("entities", 0)), true)]
		check.icon = _swatch(_colour_of(layer))
		# The theme tints a button's icon; a swatch keeps its colour.
		for state: StringName in [&"icon_normal_color", &"icon_pressed_color", &"icon_hover_color", &"icon_hover_pressed_color", &"icon_focus_color"]:
			check.add_theme_color_override(state, Color.WHITE)
		check.tooltip_text = layer_text(layer_name, layer)
		check.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		check.set_meta(&"layer_name", layer_name)
		check.button_pressed = not (_wanted is Array) or (_wanted as Array).has(layer_name)
		check.toggled.connect(_on_ticked)
		_list.add_child(check)
		_checks.append(check)
	_hide_unticked()


func _on_ticked(_on: bool) -> void:
	_hide_unticked()
	layers_changed.emit(ticked())


func _hide_unticked() -> void:
	_picture.hidden_layers.clear()
	for index in _checks.size():
		if not _checks[index].button_pressed:
			_picture.hidden_layers[index] = true
	_picture.queue_redraw()


static func _colour_of(layer: Dictionary) -> Color:
	var rgb: Array = layer.get("colour", [])
	if rgb.size() < 3:
		return Color.WHITE
	return Color8(int(rgb[0]), int(rgb[1]), int(rgb[2]))


static func _swatch(colour: Color) -> Texture2D:
	var image := Image.create(SWATCH_PX, SWATCH_PX, false, Image.FORMAT_RGBA8)
	image.fill(Color(0.5, 0.5, 0.5))
	image.fill_rect(Rect2i(1, 1, SWATCH_PX - 2, SWATCH_PX - 2), colour)
	return ImageTexture.create_from_image(image)


func _wrapped(node_name: String, variation: StringName) -> Label:
	var label := Label.new()
	label.name = node_name
	label.theme_type_variation = variation
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	label.custom_minimum_size = Vector2(320, 0)
	return label

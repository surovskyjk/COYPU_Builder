class_name SheetCanvas
extends Control
## One composed sheet on paper (T-221 A, contract 2). It draws exactly the composition `drawing.compose` sent (ADR 0023 §1): the paper
## as a white rectangle, each path with `draw_polyline` at its width in paper millimetres (at least one pixel), each filled path with
## `draw_colored_polygon`, each text with `draw_string` at its origin, em size and rotation, and each image in its quadrilateral. It maps
## no model coordinate and places, dashes or hatches nothing.
##
## - **Paper and screen.** Paper is in millimetres from the bottom-left corner, y up; the canvas is y down. The one flip is in
##   [method build_draw_list]: a point (x, y) is drawn at (x, H − y), H the paper's height.
## - **The draw list** ([method build_draw_list]) is a function of the composition alone, testable without rendering: one group for the
##   paper and one per viewport, each viewport's group under a child whose rectangle clip is the viewport's frame.
## - **Pan and zoom** move and scale the paper node only: no item is issued again. Only a zoom that crosses a width or a text size where
##   a line turns into a one-pixel line, or a text falls below [constant MIN_TEXT_PX], issues the items again.
## - **Commands:** the wheel zooms about the pointer; the middle button, or Space and the left button, pan; [method fit] frames the paper
##   in the fit area; [method actual_size] shows one paper millimetre as one millimetre of the screen.

## The zoom or the pan changed.
signal view_changed()

const MIN_TEXT_PX := 1.5
const MIN_LINE_PX := 1.0
const ZOOM_STEP := 1.25
const MIN_ZOOM := 0.02  # pixels per paper millimetre
const MAX_ZOOM := 400.0
const FIT_MARGIN_PX := 12.0
const MM_PER_INCH := 25.4
const PAPER_COLOUR := Color.WHITE
const PAPER_GROUP := ""
## The uv of the four corners of an image's quadrilateral, in the wire's order: bottom-left, bottom-right, top-right, top-left.
const IMAGE_UV: Array[Vector2] = [Vector2(0.0, 1.0), Vector2(1.0, 1.0), Vector2(1.0, 0.0), Vector2(0.0, 0.0)]


## The node that draws one group of the draw list in paper millimetres, y down.
class Layer:
	extends Control

	var canvas: SheetCanvas
	var group_id := ""

	func _init(owner_canvas: SheetCanvas, id: String) -> void:
		canvas = owner_canvas
		group_id = id
		name = "Layer_" + (id if not id.is_empty() else "paper")
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		canvas.draw_group(self, group_id)


## The paper: the white rectangle under the groups.
class Paper:
	extends Control

	func _init() -> void:
		name = "Paper"
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		draw_rect(Rect2(Vector2.ZERO, size), PAPER_COLOUR)


var _composition: Dictionary = {}
var _list: Dictionary = {}
var _fonts := {}  # face -> Font
var _textures: Array[Texture2D] = []
var _paper: Paper
var _layers := {}  # group id -> Layer
var _clips := {}  # viewport id -> the Control that clips its layer
var _zoom := 1.0
var _pan := Vector2.ZERO
var _issued_zoom := -1.0
var _thresholds := PackedFloat64Array()
var _fit_area := Callable()
var _panning := false
var _space_down := false
var _issues := 0
var _skipped_texts := 0
var _hairlines := 0
var _key_handler := Callable()


func _init() -> void:
	name = "SheetCanvas"
	clip_contents = true
	focus_mode = Control.FOCUS_ALL
	mouse_filter = Control.MOUSE_FILTER_STOP
	_paper = Paper.new()
	add_child(_paper)


# --- the draw list (pure) -------------------------------------------------------------------------------------------

## The draw list of `composition` (as [method SheetsSession.held_of] gives it): `paper` (its size in mm), `order` (the viewport ids in the
## wire's order), `clips` (viewport id -> its frame on the canvas, y down, in mm), and `groups` (`""` for the paper's items, else a
## viewport id -> `paths`, `texts` and `images`). Every coordinate is the received one with y flipped once: (x, H − y).
static func build_draw_list(composition: Dictionary) -> Dictionary:
	var result: Dictionary = composition.get("result", {})
	var raw_paper: Array = result.get("paper", [0.0, 0.0])
	var paper := Vector2(float(raw_paper[0]), float(raw_paper[1]))
	var height := paper.y
	var points: PackedFloat32Array = composition.get("points", PackedFloat32Array())
	var groups := {PAPER_GROUP: _empty_group()}
	var clips := {}
	var order: Array[String] = []
	for viewport: Variant in result.get("viewports", []):
		var info := viewport as Dictionary
		var id := String(info.get("id", ""))
		var rect: Array = info.get("rect", [0.0, 0.0, 0.0, 0.0])
		clips[id] = Rect2(float(rect[0]), height - float(rect[1]) - float(rect[3]), float(rect[2]), float(rect[3]))
		groups[id] = _empty_group()
		order.append(id)
	var offset := 0
	for raw: Variant in result.get("paths", []):
		var path := raw as Dictionary
		var count := int(path.get("count", 0))
		var outline := PackedVector2Array()
		outline.resize(count)
		var available := mini(count, points.size() / 2 - offset)
		for index in available:
			var at := 2 * (offset + index)
			outline[index] = Vector2(points[at], height - points[at + 1])
		offset += count
		var closed := bool(path.get("closed", false))
		var filled := bool(path.get("filled", false))
		var stroke := outline
		if closed and count >= 2:
			stroke = outline.duplicate()
			stroke.append(outline[0])
		var entry := {
			"points": outline,
			"stroke": stroke,
			"colour": _colour(String(path.get("colour", "#000000"))),
			"width_mm": float(path.get("width_mm", 0.0)),
			"closed": closed,
			"filled": filled,
			"fillable": filled and count >= 3 and not Geometry2D.triangulate_polygon(outline).is_empty(),
			"layer": String(path.get("layer", "")),
			"key": path.get("key"),
		}
		(groups[_group_of(path.get("viewport"), groups)]["paths"] as Array).append(entry)
	for raw: Variant in result.get("texts", []):
		var text := raw as Dictionary
		var origin: Array = text.get("origin", [0.0, 0.0])
		(groups[_group_of(text.get("viewport"), groups)]["texts"] as Array).append({
			"text": String(text.get("text", "")),
			"origin": Vector2(float(origin[0]), height - float(origin[1])),
			"em_mm": float(text.get("em_mm", 0.0)),
			"rotation": float(text.get("rotation", 0.0)),
			"face": String(text.get("face", "regular")),
			"colour": _colour(String(text.get("colour", "#000000"))),
			"key": text.get("key"),
		})
	var image_index := 0
	for raw: Variant in result.get("images", []):
		var image := raw as Dictionary
		var quad: Array = image.get("quad", [])
		var corners := PackedVector2Array()
		for corner in 4:
			corners.append(Vector2(float(quad[2 * corner]), height - float(quad[2 * corner + 1])) if quad.size() == 8 else Vector2.ZERO)
		(groups[_group_of(image.get("viewport"), groups)]["images"] as Array).append({"quad": corners, "index": image_index})
		image_index += 1
	return {"paper": paper, "order": order, "clips": clips, "groups": groups, "points": offset}


static func _empty_group() -> Dictionary:
	return {"paths": [], "texts": [], "images": []}


## The group an item of `viewport` (null on the paper) goes in: the paper's when the viewport is not one of the sheet's.
static func _group_of(viewport: Variant, groups: Dictionary) -> String:
	if viewport == null:
		return PAPER_GROUP
	var id := String(viewport)
	return id if groups.has(id) else PAPER_GROUP


static func _colour(html: String) -> Color:
	return Color.html(html) if Color.html_is_valid(html) else Color.BLACK


## The zooms (pixels per mm) at which an item changes how it is drawn: a width where its line becomes a one-pixel line, a text size where
## it falls below [constant MIN_TEXT_PX]. Sorted.
static func zoom_thresholds(draw_list: Dictionary) -> PackedFloat64Array:
	var found := {}
	for group: Dictionary in (draw_list.get("groups", {}) as Dictionary).values():
		for path: Dictionary in group["paths"]:
			if float(path["width_mm"]) > 0.0:
				found[MIN_LINE_PX / float(path["width_mm"])] = true
		for text: Dictionary in group["texts"]:
			if float(text["em_mm"]) > 0.0:
				found[MIN_TEXT_PX / float(text["em_mm"])] = true
	var sorted := PackedFloat64Array(found.keys())
	sorted.sort()
	return sorted


## Pixels per paper millimetre for one paper millimetre to measure one millimetre on a screen of `dpi`, with the window's content scaled by
## `content_scale`.
static func actual_size_zoom(dpi: float, content_scale: float) -> float:
	return dpi / MM_PER_INCH / maxf(content_scale, 0.001)


# --- the sheet --------------------------------------------------------------------------------------------------------

## Shows `composition` (an empty one clears the canvas). The view keeps its zoom and pan; [method fit] frames a new sheet.
func set_composition(composition: Dictionary) -> void:
	_composition = composition
	_list = build_draw_list(composition) if not composition.is_empty() else {}
	_thresholds = zoom_thresholds(_list)
	_load_textures()
	_rebuild_nodes()
	_issue()


## The faces the texts are drawn with (`regular`, `bold`). A text whose face is not given is not drawn.
func set_fonts(fonts: Dictionary) -> void:
	_fonts = fonts
	_issue()


## `func(key: InputEventKey) -> bool`: a key the canvas holds the focus for is offered to it first (T-221 B: Arrange mode's Escape and
## Delete), and taken when it answers true.
func set_key_handler(handler: Callable) -> void:
	_key_handler = handler


## The faces set by [method set_fonts].
func fonts() -> Dictionary:
	return _fonts


## Whether Space is held down over the canvas, so the left button pans.
func is_space_down() -> bool:
	return _space_down


## `func() -> Rect2`: the part of the canvas, in its own pixels, that [method fit] frames the paper in (the canvas minus what covers
## it). Empty uses the whole canvas.
func set_fit_area(area: Callable) -> void:
	_fit_area = area


func composition() -> Dictionary:
	return _composition


func draw_list() -> Dictionary:
	return _list


func has_sheet() -> bool:
	return not _list.is_empty()


func paper_size() -> Vector2:
	return _list.get("paper", Vector2.ZERO)


func paper_node() -> Control:
	return _paper


## The Control that clips the items of viewport `id`, or null.
func clip_node(id: String) -> Control:
	return _clips.get(id) as Control


## The node that draws group `id` (`""` for the paper's items), or null.
func layer_node(id: String) -> Control:
	return _layers.get(id) as Control


func zoom() -> float:
	return _zoom


func pan() -> Vector2:
	return _pan


## How many times the items were issued since the sheet was set (for the tests: pan and most zooms issue nothing).
func issue_count() -> int:
	return _issues


## The texts left out and the paths drawn as one-pixel lines at the last issue.
func skipped_texts() -> int:
	return _skipped_texts


func hairlines() -> int:
	return _hairlines


# --- view --------------------------------------------------------------------------------------------------------------

## The area [method fit] frames the paper in, in the canvas's pixels.
func fit_area() -> Rect2:
	var area := Rect2(Vector2.ZERO, size)
	if _fit_area.is_valid():
		var given: Variant = _fit_area.call()
		if given is Rect2 and (given as Rect2).has_area():
			area = (given as Rect2).intersection(area)
	return area


## Frames the whole paper in [method fit_area], centred, with a margin.
func fit() -> void:
	var view := _fitted_view()
	if view.x > 0.0:
		set_view(view.x, Vector2(view.y, view.z))


## Whether the view is the one [method fit] gives now: the user has neither zoomed nor panned since.
func is_fitted() -> bool:
	var view := _fitted_view()
	return view.x > 0.0 and is_equal_approx(view.x, _zoom) and Vector2(view.y, view.z).distance_to(_pan) < 0.5


## The zoom and the pan of [method fit], as (zoom, x, y); a zoom of 0 without a paper or an area.
func _fitted_view() -> Vector3:
	var paper := paper_size()
	var area := fit_area().grow(-FIT_MARGIN_PX)
	if paper.x <= 0.0 or paper.y <= 0.0 or area.size.x <= 0.0 or area.size.y <= 0.0:
		return Vector3.ZERO
	var zoom_to := clampf(minf(area.size.x / paper.x, area.size.y / paper.y), MIN_ZOOM, MAX_ZOOM)
	var at := area.position + (area.size - paper * zoom_to) * 0.5
	return Vector3(zoom_to, at.x, at.y)


## One paper millimetre is one millimetre of the screen, about the centre of the fit area.
func actual_size() -> void:
	var dpi := float(DisplayServer.screen_get_dpi())
	var content_scale := get_tree().root.content_scale_factor if is_inside_tree() else 1.0
	zoom_about(fit_area().get_center(), actual_size_zoom(dpi, content_scale) / _zoom)


## Zooms by `factor` about `point` (canvas pixels): the paper point under it stays under it.
func zoom_about(point: Vector2, factor: float) -> void:
	var zoom_to := clampf(_zoom * factor, MIN_ZOOM, MAX_ZOOM)
	var paper_point := (point - _pan) / _zoom
	set_view(zoom_to, point - paper_point * zoom_to)


func zoom_in() -> void:
	zoom_about(fit_area().get_center(), ZOOM_STEP)


func zoom_out() -> void:
	zoom_about(fit_area().get_center(), 1.0 / ZOOM_STEP)


func pan_by(delta: Vector2) -> void:
	set_view(_zoom, _pan + delta)


## Sets the zoom (pixels per mm) and the position of the paper's top-left corner. Only the paper node's transform changes; the items are
## issued again only when the zoom crosses one of [method zoom_thresholds].
func set_view(zoom_to: float, pan_to: Vector2) -> void:
	_zoom = zoom_to
	_pan = pan_to
	_paper.position = _pan
	_paper.scale = Vector2(_zoom, _zoom)
	if _crosses_threshold(_issued_zoom, _zoom):
		_issue()
	view_changed.emit()


func _crosses_threshold(from: float, to: float) -> bool:
	if from < 0.0:
		return true
	var low := minf(from, to)
	var high := maxf(from, to)
	for threshold: float in _thresholds:
		if threshold > low and threshold <= high:
			return true
	return false


# --- drawing ----------------------------------------------------------------------------------------------------------

## Draws group `group_id` into `item`, at the zoom of the last issue.
func draw_group(item: CanvasItem, group_id: String) -> void:
	var groups: Dictionary = _list.get("groups", {})
	if not groups.has(group_id):
		return
	var group: Dictionary = groups[group_id]
	for image: Dictionary in group["images"]:
		var index := int(image["index"])
		if index < _textures.size() and _textures[index] != null:
			item.draw_colored_polygon(image["quad"], Color.WHITE, PackedVector2Array(IMAGE_UV), _textures[index])
	for path: Dictionary in group["paths"]:
		if bool(path["filled"]):
			if bool(path["fillable"]):
				item.draw_colored_polygon(path["points"], path["colour"])
			continue
		var stroke: PackedVector2Array = path["stroke"]
		if stroke.size() < 2:
			continue
		var width_mm := float(path["width_mm"])
		if width_mm * _issued_zoom < MIN_LINE_PX:
			_hairlines += 1
			item.draw_polyline(stroke, path["colour"], -1.0)
		else:
			item.draw_polyline(stroke, path["colour"], width_mm)
	for text: Dictionary in group["texts"]:
		var font := _fonts.get(String(text["face"])) as Font
		var em := float(text["em_mm"])
		if font == null or em * _issued_zoom < MIN_TEXT_PX:
			_skipped_texts += 1
			continue
		var scale := em / SheetsSession.REFERENCE_FONT_SIZE
		item.draw_set_transform(text["origin"], -float(text["rotation"]), Vector2(scale, scale))
		item.draw_string(font, Vector2.ZERO, String(text["text"]), HORIZONTAL_ALIGNMENT_LEFT, -1.0, SheetsSession.REFERENCE_FONT_SIZE, text["colour"])
	item.draw_set_transform_matrix(Transform2D.IDENTITY)


## Issues every group again at the current zoom.
func _issue() -> void:
	_issued_zoom = _zoom
	_issues += 1
	_skipped_texts = 0
	_hairlines = 0
	for layer: Layer in _layers.values():
		layer.queue_redraw()


func _load_textures() -> void:
	_textures.clear()
	for data: PackedByteArray in _composition.get("images", []):
		var image := Image.new()
		if data.is_empty() or image.load_png_from_buffer(data) != OK:
			_textures.append(null)
			continue
		_textures.append(ImageTexture.create_from_image(image))


## The paper node holds one clipped child per viewport, in the wire's order, and the paper's own items over them.
func _rebuild_nodes() -> void:
	# Freed at once: a clip removed and queued would leave its layer an orphan until the frame ends (F370).
	for child: Node in _paper.get_children():
		child.free()
	_layers.clear()
	_clips.clear()
	if _list.is_empty():
		_paper.size = Vector2.ZERO
		_paper.visible = false
		return
	_paper.visible = true
	_paper.size = paper_size()
	var clips: Dictionary = _list["clips"]
	for id: String in _list["order"]:
		var frame: Rect2 = clips[id]
		var clip := Control.new()
		clip.name = "Clip_" + id
		clip.clip_contents = true
		clip.mouse_filter = Control.MOUSE_FILTER_IGNORE
		clip.position = frame.position
		clip.size = frame.size
		_paper.add_child(clip)
		var layer := Layer.new(self, id)
		layer.position = -frame.position
		layer.size = paper_size()
		clip.add_child(layer)
		_layers[id] = layer
		_clips[id] = clip
	var own := Layer.new(self, PAPER_GROUP)
	own.size = paper_size()
	_paper.add_child(own)
	_layers[PAPER_GROUP] = own


# --- input ------------------------------------------------------------------------------------------------------------

func _gui_input(event: InputEvent) -> void:
	var button := event as InputEventMouseButton
	if button != null:
		if button.pressed and button.button_index == MOUSE_BUTTON_WHEEL_UP:
			zoom_about(button.position, ZOOM_STEP)
			accept_event()
		elif button.pressed and button.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			zoom_about(button.position, 1.0 / ZOOM_STEP)
			accept_event()
		elif button.button_index == MOUSE_BUTTON_MIDDLE or (button.button_index == MOUSE_BUTTON_LEFT and (_space_down or not button.pressed)):
			if button.pressed:
				grab_focus()
			_panning = button.pressed
			accept_event()
		elif button.pressed and button.button_index == MOUSE_BUTTON_LEFT:
			grab_focus()
		return
	var motion := event as InputEventMouseMotion
	if motion != null and _panning:
		pan_by(motion.relative)
		accept_event()
		return
	var key := event as InputEventKey
	if key != null and _key_handler.is_valid() and bool(_key_handler.call(key)):
		accept_event()
		return
	if key != null and key.keycode == KEY_SPACE and not key.echo:
		_space_down = key.pressed
		accept_event()
		return
	if key != null and handle_action_key(key):
		accept_event()


## The canvas's three actions: `sheets_fit`, `sheets_zoom_in` and `sheets_zoom_out`. Returns true when `key` was one of them.
func handle_action_key(key: InputEventKey) -> bool:
	if not key.pressed or key.echo:
		return false
	if key.is_action_pressed(&"sheets_fit", false, true):
		fit()
	elif key.is_action_pressed(&"sheets_zoom_in", false, true):
		zoom_in()
	elif key.is_action_pressed(&"sheets_zoom_out", false, true):
		zoom_out()
	else:
		return false
	return true


func _notification(what: int) -> void:
	if what == NOTIFICATION_FOCUS_EXIT:
		_space_down = false
		_panning = false

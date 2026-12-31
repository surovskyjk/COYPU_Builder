class_name JunctionPlanMarks
extends Control
## The junctions in the plan view (T-188, contract item 6): a short symbol at each junction's node (a fork for a turnout, a crossover
## or a scissors, an X for a diamond or a slip), and a label with the family's name and the station. The labels follow T-175's
## no-overlap placement: one that would touch a label the plan overlay drew, the overlay's furniture, or one placed here already, is
## dropped. It draws only while the plan view is on.
##
## It computes no geometry: a node is its main track's frame-table position at the junction's station, and the symbol's direction is
## the projected line there, as the plan overlay draws its ticks.

const SYMBOL_PX := 12.0
const LABEL_GAP_PX := 4.0
const SYMBOL_COLOUR := Color(0.2, 0.86, 1.0)
const FLAGGED_COLOUR := Color(1.0, 0.62, 0.12)
static var TEXT_COLOUR := CoypuLook.dark(&"ink")
static var PLATE_COLOUR := CoypuLook.dark(&"surface", 0.85)

var _layer: JunctionLayer
var _camera := Callable()
var _plan_active := Callable()
var _taken := Callable()
var _drawn_rects: Array[Rect2] = []
var _drawn_texts := PackedStringArray()
var _symbols := {}  # junction id -> [kind of symbol, centre]
var _covered: Array[Rect2] = []  # the view's pixels the floating panels cover this frame (T-199 item 1)


func _init() -> void:
	name = "JunctionPlanMarks"
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)


## `camera` gives the active [Camera3D], `plan_active` whether the plan view is on, `taken` the label rectangles the plan overlay drew
## (each a Callable with no argument).
func setup(layer: JunctionLayer, camera: Callable, plan_active: Callable, taken: Callable) -> void:
	_layer = layer
	_camera = camera
	_plan_active = plan_active
	_taken = taken


func _process(_delta: float) -> void:
	if is_visible_in_tree():
		queue_redraw()


## The labels drawn last, as text, in order.
func drawn_label_texts() -> PackedStringArray:
	return _drawn_texts


func drawn_label_rects() -> Array[Rect2]:
	return _drawn_rects


## The symbol drawn last at each junction: `[&"fork" or &"x", centre]`.
func drawn_symbols() -> Dictionary:
	return _symbols


## The symbol of a junction kind: a fork for the kinds that branch, an X for the kinds that cross.
static func symbol_of(kind: String) -> StringName:
	return &"x" if JunctionTool.is_crossing(kind) else &"fork"


## The label of a junction: its kind and size, and its station.
static func label_of(junction: Dictionary) -> String:
	var placement: Dictionary = junction.get("placement", {})
	return TranslationServer.translate("%s · %s") % [JunctionMessages.family_title(junction), Fmt.station(float(placement.get("station", 0.0)))]


func _draw() -> void:
	_drawn_rects.clear()
	_drawn_texts = PackedStringArray()
	_symbols.clear()
	if _layer == null or not _plan_active.is_valid() or not bool(_plan_active.call()):
		return
	var cam: Camera3D = _camera.call() if _camera.is_valid() else null
	if cam == null:
		return
	var taken: Array[Rect2] = []
	if _taken.is_valid():
		for rect: Rect2 in _taken.call():
			taken.append(rect)
	# A junction under a floating panel draws nothing (T-199 item 1): the panel is translucent, and its text would show through.
	_covered = ViewClearance.blocked(self)
	var font := get_theme_default_font()
	var font_size := get_theme_default_font_size()
	for junction: Dictionary in _layer.junctions():
		var id := String(junction.get("id", ""))
		var anchor: Variant = _layer.anchor_of(id)
		if anchor == null:
			continue
		var render_at := Origin.local_of(anchor)
		var here: Variant = PlanAnnotations.project(cam, render_at)
		var ahead: Variant = PlanAnnotations.project(cam, render_at + _layer.heading_of(id))
		if here == null or ahead == null or not Rect2(Vector2.ZERO, size).has_point(here) or not ViewClearance.point_clear(here, _covered):
			continue
		var forward: Vector2 = (ahead as Vector2) - (here as Vector2)
		forward = forward.normalized() if forward.length() > 1e-6 else Vector2.RIGHT
		var side := Vector2(-forward.y, forward.x)
		if String((junction.get("placement", {}) as Dictionary).get("hand", "left")) == "left":
			side = -side
		var colour := FLAGGED_COLOUR if String(junction.get("status", "")) == "flagged" else SYMBOL_COLOUR
		var symbol := symbol_of(String(junction.get("kind", "")))
		var at: Vector2 = here
		if symbol == &"x":
			var u := (forward + side).normalized() * SYMBOL_PX
			var v := (forward - side).normalized() * SYMBOL_PX
			draw_line(at - u, at + u, colour, 2.5, true)
			draw_line(at - v, at + v, colour, 2.5, true)
		else:
			draw_line(at - forward * SYMBOL_PX * 0.6, at, colour, 2.5, true)
			draw_line(at, at + forward * SYMBOL_PX, colour, 2.5, true)
			draw_line(at, at + (forward + side * 0.6).normalized() * SYMBOL_PX, colour, 2.5, true)
		_symbols[id] = [symbol, at]
		var text := label_of(junction)
		var half := Vector2(font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x, font.get_height(font_size)) * 0.5
		var away := -side
		var reach := absf(away.x) * half.x + absf(away.y) * half.y
		_place_text(font, font_size, text, at + away * (SYMBOL_PX + LABEL_GAP_PX + reach), taken)


func _place_text(font: Font, font_size: int, text: String, centre: Vector2, taken: Array[Rect2]) -> void:
	var width := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	var height := font.get_height(font_size)
	var rect := Rect2(centre.x - width * 0.5, centre.y - height * 0.5, width, height)
	if not Rect2(Vector2.ZERO, size).encloses(rect) or not ViewClearance.rect_clear(rect, _covered):
		return
	for other: Rect2 in taken:
		if rect.grow(LABEL_GAP_PX * 0.5).intersects(other.grow(LABEL_GAP_PX * 0.5)):
			return
	taken.append(rect)
	draw_rect(rect.grow(2.0), PLATE_COLOUR)
	draw_string(font, Vector2(rect.position.x, rect.position.y + font.get_ascent(font_size)), text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size,
		TEXT_COLOUR)
	_drawn_rects.append(rect)
	_drawn_texts.append(text)

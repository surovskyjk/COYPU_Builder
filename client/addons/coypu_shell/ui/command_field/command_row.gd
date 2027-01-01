class_name CommandRow
extends Control
## One line of the command field's list (T-352): a heading, or a result with the found words marked and, at the right, where it lives.

signal pressed

const HEIGHT_PX := 30.0
const MARGIN_PX := 12.0
const GAP_PX := 16.0
const WHERE_SHARE := 0.5

var title := ""
var where := ""
var marks: Array[Vector2i] = []
var heading := false
var off := false
var current := false:
	set(on):
		current = on
		queue_redraw()


func _init() -> void:
	custom_minimum_size.y = HEIGHT_PX
	mouse_filter = Control.MOUSE_FILTER_STOP
	clip_contents = true


func _ready() -> void:
	accessibility_name = title if where.is_empty() else tr("%s, %s", "a place and its chainage") % [title, where]


func _gui_input(event: InputEvent) -> void:
	var press := event as InputEventMouseButton
	if press != null and press.button_index == MOUSE_BUTTON_LEFT and press.pressed and not heading:
		accept_event()
		pressed.emit()


func _draw() -> void:
	var ink := CoypuLook.of(self, &"ink")
	var soft := CoypuLook.of(self, &"ink_soft")
	var font := CoypuLook.font(heading)
	var font_size := CoypuTokens.SIZE_LABEL if heading else CoypuTokens.SIZE_TEXT
	var base := (size.y - font.get_height(font_size)) * 0.5 + font.get_ascent(font_size)
	if current:
		draw_rect(Rect2(Vector2.ZERO, size), CoypuLook.of(self, &"soft"))
		draw_rect(Rect2(0.0, 0.0, 3.0, size.y), CoypuLook.of(self, &"accent"))
	var right := size.x - MARGIN_PX
	if not where.is_empty():
		var room := size.x * WHERE_SHARE
		var line := TextLine.new()
		line.add_string(where, CoypuLook.font(), CoypuTokens.SIZE_LABEL)
		line.width = minf(room, line.get_line_width() + 1.0)
		line.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		right -= line.width
		line.draw(get_canvas_item(), Vector2(right, (size.y - line.get_size().y) * 0.5), soft)
		right -= GAP_PX
	for mark in marks:
		var from := font.get_string_size(title.left(mark.x), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		var wide := font.get_string_size(title.substr(mark.x, mark.y), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		if MARGIN_PX + from + wide < right:
			draw_rect(Rect2(MARGIN_PX + from, size.y - 7.0, wide, 2.0), CoypuLook.of(self, &"accent"))
	var name_line := TextLine.new()
	name_line.add_string(title, font, font_size)
	name_line.width = right - MARGIN_PX
	name_line.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	name_line.draw(get_canvas_item(), Vector2(MARGIN_PX, base - name_line.get_line_ascent()), soft if heading or off else ink)

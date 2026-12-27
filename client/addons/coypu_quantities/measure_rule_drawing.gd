class_name MeasureRuleDrawing
extends Control
## The small drawing beside a question of [MeasureRulesDialog] (T-322): the solid that is measured by the answer chosen is filled. A fill
## stands on the original ground, a line, or on the stripped one, a dashed line under it; a ballast bed is whole or has its sleeper cut
## out. A sketch, not to scale, with no number in it.

const PAD := 8.0
const LINE := Color(0.62, 0.66, 0.70)
const SOLID := Color(0.95, 0.62, 0.10, 0.55)
const EDGE := Color(0.95, 0.62, 0.10)
const EMPTY := Color(0.62, 0.66, 0.70, 0.18)

var _rule := ""
var _value := ""


func _init(rule := "") -> void:
	_rule = rule
	mouse_filter = Control.MOUSE_FILTER_IGNORE


func value() -> String:
	return _value


func show_value(new_value: String) -> void:
	_value = new_value
	queue_redraw()


func _draw() -> void:
	if _rule == MeasureRules.FILL_FROM:
		_draw_fill()
	else:
		_draw_bed()


## A point of the drawing's own square of 100 by 50.
func _at(x: float, y: float) -> Vector2:
	var scale := minf((size.x - 2.0 * PAD) / 100.0, (size.y - 2.0 * PAD) / 50.0)
	var origin := (size - Vector2(100.0, 50.0) * scale) / 2.0
	return origin + Vector2(x, y) * scale


func _shape(points: Array[Vector2], fill: Color, edge: Color) -> void:
	var placed := PackedVector2Array()
	for point: Vector2 in points:
		placed.append(_at(point.x, point.y))
	draw_colored_polygon(placed, fill)
	placed.append(placed[0])
	draw_polyline(placed, edge, 1.5, true)


func _draw_fill() -> void:
	var stripped := _value == MeasureRules.STRIPPED
	# The slope runs on down from the original ground, at 38, to the stripped one, at 45.
	var foot := 45.0 if stripped else 38.0
	var out := (foot - 8.0) * 0.9
	_shape([Vector2(36.0, 8.0), Vector2(64.0, 8.0), Vector2(64.0 + out, foot), Vector2(36.0 - out, foot)], SOLID, EDGE)
	draw_line(_at(0.0, 38.0), _at(100.0, 38.0), LINE, 1.5, true)
	draw_dashed_line(_at(0.0, 45.0), _at(100.0, 45.0), LINE, 1.0, 4.0)


func _draw_bed() -> void:
	var bed: Array[Vector2] = [Vector2(20.0, 18.0), Vector2(80.0, 18.0), Vector2(98.0, 46.0), Vector2(2.0, 46.0)]
	if _value == MeasureRules.DEDUCTED:
		# The bed's outline runs around the sleeper, so its space stays empty.
		bed = [Vector2(20.0, 18.0), Vector2(28.0, 18.0), Vector2(28.0, 31.0), Vector2(72.0, 31.0), Vector2(72.0, 18.0), Vector2(80.0, 18.0),
			Vector2(98.0, 46.0), Vector2(2.0, 46.0)]
	_shape(bed, SOLID, EDGE)
	_shape([Vector2(28.0, 17.0), Vector2(72.0, 17.0), Vector2(72.0, 31.0), Vector2(28.0, 31.0)],
		EMPTY if _value == MeasureRules.DEDUCTED else Color.TRANSPARENT, LINE)
	for x: float in [38.0, 62.0]:
		_shape([Vector2(x - 2.5, 6.0), Vector2(x + 2.5, 6.0), Vector2(x + 2.5, 17.0), Vector2(x - 2.5, 17.0)], LINE, LINE)

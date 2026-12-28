class_name TrackFinder
extends RefCounted
## The place of a frame table nearest to a point in plan (T-328). The rows are held in blocks with their boxes, so a query reads the rows
## of a few blocks only, and gives what a search of every row gives.

const BLOCK := 64

var _table: AlignmentTable
var _boxes: Array[Rect2] = []
var _last := 0  # the block of the last answer: a moving point is near it again


func _init(table: AlignmentTable) -> void:
	_table = table
	var points := table.positions()
	for first in range(0, points.size() - 1, BLOCK):
		var box := Rect2(points[first].x, points[first].z, 0.0, 0.0)
		for row in range(first + 1, mini(first + BLOCK, points.size() - 1) + 1):
			box = box.expand(Vector2(points[row].x, points[row].z))
		_boxes.append(box)


## `[station, distance]` of the nearest place to (`x`, `z`) (base-relative, Godot axes), both in metres; empty when the table has no
## stretch, or none nearer than `within_m`.
func nearest(x: float, z: float, within_m := INF) -> PackedFloat64Array:
	if _boxes.is_empty():
		return PackedFloat64Array()
	var points := _table.positions()
	var best := within_m * within_m
	var best_row := -1
	var best_along := 0.0
	for turn in range(-1, _boxes.size()):
		var block := _last if turn < 0 else turn
		if turn == _last or _distance_sq(_boxes[block], x, z) >= best:
			continue
		var last_row := mini((block + 1) * BLOCK, points.size() - 1)
		for row in range(block * BLOCK, last_row):
			var a := points[row]
			var b := points[row + 1]
			var along_x := b.x - a.x
			var along_z := b.z - a.z
			var length_sq := along_x * along_x + along_z * along_z
			var t := clampf(((x - a.x) * along_x + (z - a.z) * along_z) / length_sq, 0.0, 1.0) if length_sq > 0.0 else 0.0
			var off_x := x - a.x - along_x * t
			var off_z := z - a.z - along_z * t
			var off := off_x * off_x + off_z * off_z
			if off < best:
				best = off
				best_row = row
				best_along = t
	if best_row < 0:
		return PackedFloat64Array()
	_last = best_row / BLOCK
	var stations := _table.stations()
	return PackedFloat64Array([lerpf(stations[best_row], stations[best_row + 1], best_along), sqrt(best)])


static func _distance_sq(box: Rect2, x: float, z: float) -> float:
	var dx := maxf(0.0, maxf(box.position.x - x, x - box.end.x))
	var dz := maxf(0.0, maxf(box.position.y - z, z - box.end.y))
	return dx * dx + dz * dz

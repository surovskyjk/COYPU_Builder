class_name VehicleLettering
extends RefCounted
## Numbers and the few capital letters painted on a car (T-310), laid on its side as flat strips, a row of a 5 × 7 letter a strip at a time. They are part of
## the car's mesh, so they cost no draw call. The numbers are made up from the car's look and place, and follow no numbering scheme.

const _GLYPHS := {
	"0": [14, 17, 17, 17, 17, 17, 14], "1": [4, 12, 4, 4, 4, 4, 14], "2": [14, 17, 1, 6, 8, 16, 31], "3": [30, 1, 1, 14, 1, 1, 30],
	"4": [2, 6, 10, 18, 31, 2, 2], "5": [31, 16, 30, 1, 1, 17, 14], "6": [6, 8, 16, 30, 17, 17, 14], "7": [31, 1, 2, 4, 8, 8, 8],
	"8": [14, 17, 17, 14, 17, 17, 14], "9": [14, 17, 17, 15, 1, 2, 12], "-": [0, 0, 0, 14, 0, 0, 0], ".": [0, 0, 0, 0, 0, 12, 12],
	"T": [31, 4, 4, 4, 4, 4, 4], "M": [17, 27, 21, 21, 17, 17, 17], "A": [14, 17, 17, 31, 17, 17, 17], "B": [30, 17, 17, 30, 17, 17, 30],
	"C": [14, 17, 16, 16, 16, 17, 14], "G": [14, 17, 16, 23, 17, 17, 14], "K": [17, 18, 20, 24, 20, 18, 17], "N": [17, 25, 21, 19, 17, 17, 17],
	"V": [17, 17, 17, 17, 17, 10, 4], "E": [31, 16, 16, 30, 16, 16, 31], "X": [17, 17, 10, 4, 10, 17, 17],
}
const _ADVANCE := 6.0


## The width of `text` when its letters are `height` high.
static func width_of(text: String, height: float) -> float:
	return (text.length() * _ADVANCE - 1.0) * height / 7.0


## Writes `text` on a side of the car: `side` +1 is the right one, `x` how far from the middle the wall stands at the text's
## lower and upper edge (give a hair more, so that the paint lies on it), `middle` the text's place along the car and `y` its lower edge.
static func write(shape: VehicleShape, text: String, side: float, x: Vector2, y: float, middle: float, height: float, color: Color) -> void:
	var dot := height / 7.0
	# Read from outside, a text runs forward on the right side and backward on the left one.
	var start := middle - side * width_of(text, height) * 0.5
	var out := Vector3(side, 0, 0)
	for i in text.length():
		var rows: Array = _GLYPHS.get(text[i], [])
		for row in rows.size():
			var bits: int = rows[row]
			var from := -1
			for column in 6:
				var on := column < 5 and bits & (16 >> column) != 0
				if on and from < 0:
					from = column
				elif not on and from >= 0:
					var f0 := start + side * (i * _ADVANCE + from) * dot
					var f1 := start + side * (i * _ADVANCE + column) * dot
					var top := y + (7 - row) * dot
					var x0 := side * lerpf(x.x, x.y, (6 - row) / 7.0)
					var x1 := side * lerpf(x.x, x.y, (7 - row) / 7.0)
					shape.quad(VehicleShape.PAINT, Vector3(x0, top - dot, -f0), Vector3(x0, top - dot, -f1), Vector3(x1, top, -f1), Vector3(x1, top, -f0), out, color)
					from = -1


## A made-up number of three and three figures for a car, the same for equal cars.
static func number_of(look: StringName, place: int) -> String:
	var seed_value := absi(hash("%s %d" % [look, place]))
	return "%03d %03d" % [100 + seed_value % 800, 1 + int(seed_value / 1000.0) % 900]

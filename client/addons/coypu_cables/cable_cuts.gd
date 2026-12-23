class_name CableCuts
extends RefCounted
## The cable routes a cross-section cuts (T-282, contract 5): the trench with its bed, tiles and tape, the pipes or the trough, and
## the cables in it, from `corridor.section`'s `cables`. Each part has its colour, and a cable its system's. A cable or a
## pipe is smaller than a pixel in a whole cross-section, so it is drawn at least [constant LEAST_PX] wide.

const TINTS := {
	"trench": Color(0.62, 0.5, 0.36, 0.55), "sand": Color(0.95, 0.82, 0.45, 0.9), "tiles": Color(0.6, 0.6, 0.6),
	"tape": Color(0.86, 0.06, 0.06), "pipe": Color(0.35, 0.37, 0.4), "trough": Color(0.66, 0.65, 0.62), "lid": Color(0.5, 0.5, 0.48),
}
const OTHER := Color(0.5, 0.5, 0.5, 0.7)
const OUTLINE := Color(0.25, 0.2, 0.15)
const LEAST_PX := 3.0


static func tint(part: String, system: String) -> Color:
	return CableText.colour(system) if not system.is_empty() else TINTS.get(part, OTHER)


## Draws `parts` on `canvas`, back to front as they come; `place` is `(y, h) -> Vector2` in canvas pixels. Gives what was drawn:
## `{id, part, points}`, `points` empty for a part drawn as a dot.
static func draw(canvas: CanvasItem, parts: Array, place: Callable) -> Array[Dictionary]:
	var drawn: Array[Dictionary] = []
	for part: Dictionary in parts:
		var points := PackedVector2Array()
		for pair: Array in part.get("polygon", []):
			points.append(place.call(float(pair[0]), float(pair[1])))
		if points.size() < 3:
			continue
		var box := Rect2(points[0], Vector2.ZERO)
		for p in points:
			box = box.expand(p)
		var colour := tint(String(part.get("part", "")), String(part.get("system", "")))
		var entry := {"id": String(part.get("id", "")), "part": String(part.get("part", "")), "points": points}
		if maxf(box.size.x, box.size.y) < LEAST_PX:
			canvas.draw_circle(box.get_center(), LEAST_PX * 0.5, colour)
			entry["points"] = PackedVector2Array()
		else:
			if not Geometry2D.triangulate_polygon(points).is_empty():
				canvas.draw_colored_polygon(points, colour)
			if String(part.get("system", "")).is_empty() and minf(box.size.x, box.size.y) >= LEAST_PX:
				canvas.draw_polyline(points + PackedVector2Array([points[0]]), OUTLINE, 1.0, true)
		drawn.append(entry)
	return drawn

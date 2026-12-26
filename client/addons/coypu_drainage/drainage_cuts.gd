class_name DrainageCuts
extends RefCounted
## The drainage a cross-section cuts (T-330, contract 5): the ditches with their lining, the channels, the trenches with their fill, the
## pipes and their bores, and the shafts, from `corridor.section`'s `drainage`. A link that lies in the plane of the section is drawn
## lengthwise. The backend gives every outline; this class has only the colours. A pipe smaller than a pixel is drawn as a dot.

const TINTS := {
	"water": Color(0.35, 0.6, 0.85, 0.35), "lining": Color(0.62, 0.62, 0.6), "channel": Color(0.62, 0.62, 0.6), "cover": Color(0.45, 0.45, 0.44),
	"backfill": Color(0.62, 0.5, 0.36, 0.55), "gravel": Color(0.66, 0.67, 0.7, 0.9), "sand": Color(0.95, 0.82, 0.45, 0.9),
	"pipe": Color(0.75, 0.38, 0.2), "bore": Color(0.86, 0.93, 0.98), "concrete": Color(0.62, 0.62, 0.6),
}
const OTHER := Color(0.5, 0.5, 0.5, 0.7)
const OUTLINE := Color(0.25, 0.2, 0.15)
const LEAST_PX := 3.0


## The colour of a part: its own, else its material's.
static func tint(part: String, material: String) -> Color:
	return TINTS.get(part, TINTS.get(material, OTHER))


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
		var kind := String(part.get("part", ""))
		var colour := tint(kind, String(part.get("material", "")))
		var entry := {"id": String(part.get("id", "")), "part": kind, "points": points}
		if maxf(box.size.x, box.size.y) < LEAST_PX:
			canvas.draw_circle(box.get_center(), LEAST_PX * 0.5, colour)
			entry["points"] = PackedVector2Array()
		else:
			if not Geometry2D.triangulate_polygon(points).is_empty():
				canvas.draw_colored_polygon(points, colour)
			if kind != "ditch" and minf(box.size.x, box.size.y) >= LEAST_PX:
				canvas.draw_polyline(points + PackedVector2Array([points[0]]), OUTLINE, 1.0, true)
		drawn.append(entry)
	return drawn

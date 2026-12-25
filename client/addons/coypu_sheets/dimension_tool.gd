class_name DimensionTool
extends RefCounted
## Placing a dimension on a plan viewport (T-221 B, contract 11). The kind is chosen first (linear horizontal, linear vertical, aligned,
## radius, angle, offset, station). Each click sends `drawing.pick` for its paper point with the snap on (Alt off); the answer's `paper`
## point is marked and its `anchor` is kept exactly as the backend gave it: the client never maps the point to the model (ADR 0023 §1).
## After the last point, the pointer's distance on paper sets `offset_mm` (a station has none, and is added at its one click). A click
## then adds the dimension to the viewport's own, sent as one `viewport.set {dimensions}`.
##
## A dimension already on the sheet is selected by its `dim:<viewport>:<id>` items; Delete removes it and Text… overrides its value
## (`<>` stands for the value), each one `viewport.set {dimensions}`.

const KINDS: Array[String] = ["linear_horizontal", "linear_vertical", "linear_aligned", "radius", "angle", "offset", "station"]
const POINTS := {
	"linear_horizontal": 2, "linear_vertical": 2, "linear_aligned": 2, "radius": 1, "angle": 3, "offset": 2, "station": 1,
}
const PREFIX := "dim:"
const PICK_RADIUS_MM := 2.0
const MAX_TEXT_CHARS := 200

var _kind := ""
var _viewport := ""
var _anchors: Array[Dictionary] = []
var _papers: Array[Vector2] = []
var _offset := 0.0
var _picking := false


## The kind's name in the menu.
static func kind_label(kind: String) -> String:
	match kind:
		"linear_horizontal":
			return TranslationServer.translate("Horizontal", "dimension")
		"linear_vertical":
			return TranslationServer.translate("Vertical")
		"linear_aligned":
			return TranslationServer.translate("Aligned")
		"radius":
			return TranslationServer.translate("Radius")
		"angle":
			return TranslationServer.translate("Angle")
		"offset":
			return TranslationServer.translate("Offset from a track")
		"station":
			return TranslationServer.translate("Station")
	return kind


static func points_needed(kind: String) -> int:
	return int(POINTS.get(kind, 0))


## The offset on paper (mm) the pointer at `pointer` gives a dimension of `kind` whose points are at `papers` (paper mm, y up), as the
## composer reads it (T-216 B contract 14): for a linear or offset dimension the distance of the pointer from the first point across
## the measured direction, positive to its left; for an angle and a radius the pointer's distance from the vertex or the point; a
## station has none.
static func offset_of(kind: String, papers: Array[Vector2], pointer: Vector2) -> float:
	if papers.is_empty():
		return 0.0
	var first := papers[0]
	match kind:
		"linear_horizontal", "linear_vertical", "linear_aligned", "offset":
			if papers.size() < 2:
				return 0.0
			var axis := Vector2(1.0, 0.0)
			if kind == "linear_vertical":
				axis = Vector2(0.0, 1.0)
			elif kind != "linear_horizontal":
				axis = papers[1] - first
				if axis.length() <= 0.0:
					return 0.0
				axis = axis.normalized()
			var left := Vector2(-axis.y, axis.x)
			return (pointer - first).dot(left)
		"radius", "angle":
			return first.distance_to(pointer)
	return 0.0


## The paper points (mm, y up) of the dimension line at `offset` for points `papers` along `axis`, as the composer draws it:
## q = p + (offset − (p − p1)·n)·n, n the axis's left normal. Only the tool's preview draws it.
static func line_points(papers: Array[Vector2], axis: Vector2, offset: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	if papers.size() < 2 or axis.length() <= 0.0:
		return out
	var unit := axis.normalized()
	var normal := Vector2(-unit.y, unit.x)
	for point: Vector2 in [papers[0], papers[1]]:
		out.append(point + (offset - (point - papers[0]).dot(normal)) * normal)
	return out


## A dimension id the viewport's `dimensions` (a `sheet.get` viewport's) does not use: `d<n>`, n one more than the largest used.
static func next_id(dimensions: Array) -> String:
	var largest := 0
	for dimension: Variant in dimensions:
		var id := String((dimension as Dictionary).get("id", "")) if dimension is Dictionary else ""
		if id.begins_with("d") and id.substr(1).is_valid_int():
			largest = maxi(largest, id.substr(1).to_int())
	return "d%d" % (largest + 1)


## The viewport and the id a composed item's key names (`dim:<viewport>:<id>`), or an empty dictionary.
static func of_key(key: Variant) -> Dictionary:
	if key == null:
		return {}
	var text := String(key)
	if not text.begins_with(PREFIX):
		return {}
	var parts := text.substr(PREFIX.length()).split(":", true, 1)
	if parts.size() != 2 or parts[0].is_empty() or parts[1].is_empty():
		return {}
	return {"viewport": parts[0], "id": parts[1]}


## The `viewport.set` params adding `dimension` to `dimensions` (the viewport's own, as `sheet.get` gives them), with a new id.
static func add_params(sheet_id: String, viewport_id: String, dimensions: Array, dimension: Dictionary) -> Dictionary:
	var added := dimension.duplicate(true)
	added["id"] = next_id(dimensions)
	var all := dimensions.duplicate(true)
	all.append(added)
	return {"sheet_id": sheet_id, "viewport_id": viewport_id, "dimensions": all}


## The `viewport.set` params removing the dimension `id`.
static func removed_params(sheet_id: String, viewport_id: String, dimensions: Array, id: String) -> Dictionary:
	var kept := []
	for dimension: Variant in dimensions:
		if dimension is Dictionary and String((dimension as Dictionary).get("id", "")) != id:
			kept.append((dimension as Dictionary).duplicate(true))
	return {"sheet_id": sheet_id, "viewport_id": viewport_id, "dimensions": kept}


## The `viewport.set` params giving the dimension `id` the text `text` (empty: its value again).
static func text_params(sheet_id: String, viewport_id: String, dimensions: Array, id: String, text: String) -> Dictionary:
	var all := []
	var trimmed := text.strip_edges()
	for dimension: Variant in dimensions:
		if not dimension is Dictionary:
			continue
		var copy := (dimension as Dictionary).duplicate(true)
		if String(copy.get("id", "")) == id:
			copy["text"] = null if trimmed.is_empty() else trimmed.left(MAX_TEXT_CHARS)
		all.append(copy)
	return {"sheet_id": sheet_id, "viewport_id": viewport_id, "dimensions": all}


## The dimension `id` of `dimensions`, or an empty dictionary.
static func find(dimensions: Array, id: String) -> Dictionary:
	for dimension: Variant in dimensions:
		if dimension is Dictionary and String((dimension as Dictionary).get("id", "")) == id:
			return dimension
	return {}


# --- placing ----------------------------------------------------------------------------------------------------------

## Starts placing a dimension of `kind`, forgetting any points picked.
func start(kind: String) -> void:
	_kind = kind if kind in KINDS else ""
	restart()


## Forgets the points picked; the kind stays, for the next dimension.
func restart() -> void:
	_viewport = ""
	_anchors.clear()
	_papers.clear()
	_offset = 0.0


## Stops placing.
func cancel() -> void:
	_kind = ""
	restart()


func current_kind() -> String:
	return _kind


func is_placing() -> bool:
	return not _kind.is_empty()


func is_picking() -> bool:
	return _picking


## The viewport the picked points are on, or "".
func picked_viewport() -> String:
	return _viewport


## The anchors picked, as `drawing.pick` answered them.
func picked_anchors() -> Array[Dictionary]:
	return _anchors


## The paper points picked (mm, y up), as `drawing.pick` answered them.
func picked_papers() -> Array[Vector2]:
	return _papers


func picked_offset() -> float:
	return _offset


## Whether every point is picked and the pointer now sets the offset.
func needs_offset() -> bool:
	return is_placing() and _anchors.size() >= points_needed(_kind) and points_needed(_kind) > 0 and _kind != "station"


## Whether every point is picked and the offset given (or none is needed).
func is_complete() -> bool:
	return is_placing() and _anchors.size() >= points_needed(_kind)


## The pointer is at `pointer` (paper mm): after the last point it sets the offset.
func track_pointer(pointer: Vector2) -> void:
	if needs_offset():
		_offset = offset_of(_kind, _papers, pointer)


## Coroutine: picks the point at `paper` (mm, y up) of viewport `on_viewport` through `requester` (`(method, params) -> IpcEnvelope`).
## The answer's anchor is kept unchanged and its paper point marked. Returns the envelope, or null when nothing was sent.
func pick(requester: Callable, sheet_id: String, on_viewport: String, paper: Vector2, snap: bool) -> IpcEnvelope:
	if not is_placing() or _picking or is_complete():
		return null
	if not _viewport.is_empty() and on_viewport != _viewport:
		return null
	_picking = true
	var reply: IpcEnvelope = await requester.call("drawing.pick", {
		"sheet_id": sheet_id, "viewport_id": on_viewport, "x_mm": paper.x, "y_mm": paper.y, "snap": snap, "radius_mm": PICK_RADIUS_MM,
	})
	_picking = false
	if reply == null or reply.type != "res" or not is_placing():
		return reply
	var anchor: Variant = reply.result.get("anchor")
	var at: Variant = reply.result.get("paper")
	if not anchor is Dictionary or not at is Array or (at as Array).size() != 2:
		return reply
	_viewport = on_viewport
	_anchors.append((anchor as Dictionary).duplicate(true))
	_papers.append(Vector2(float((at as Array)[0]), float((at as Array)[1])))
	return reply


## The dimension placed: its kind, the anchors as picked, the offset and no text. Its id is given by [method add_params].
func placed() -> Dictionary:
	var points := []
	for anchor: Dictionary in _anchors:
		points.append(anchor.duplicate(true))
	return {"kind": _kind, "points": points, "offset_mm": _offset, "text": null}

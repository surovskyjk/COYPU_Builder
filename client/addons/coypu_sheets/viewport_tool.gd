class_name ViewportTool
extends Control
## Arrange mode on the Sheets page (T-221 B, contract 8 and the revised Part B, points 2 to 4): the frames, labels and dimensions of the
## shown sheet are selected and edited on the paper. The mode is off by default, so panning and zooming stay as they are; the page turns
## it off when it hides.
##
## - **Frames** come from the composition (`viewports`, the wire's order; the last is drawn on top and is hit first). A click selects the
##   frame under the pointer and shows its handles at the corners and the edges; a double click opens its options.
## - **Dragging** moves or resizes the frame's outline only: nothing is sent and nothing recomposed until the release, which sends one
##   `viewport.set {rect}`. A click without a drag sends nothing. Escape cancels a drag.
## - **Snapping** ([method dragged_rect]): an edge within [constant EDGE_SNAP_MM] of another frame's edge, or of the sheet frame's or the
##   title block's edge, snaps to it; otherwise the edge or the position snaps to a [constant GRID_MM] paper grid, [constant FINE_GRID_MM]
##   with Shift, and nothing snaps with Alt.
## - **Add viewport** ([method start_add]) drags a rectangle and sends `viewport.add`: a plan or a profile of the active alignment's whole
##   range, a cross-section or a detail at the middle station of the sheet's first plan (or of the alignment), a legend, or notes.
## - **Delete** asks the page to confirm ([signal delete_requested]), then sends `viewport.delete`.
## - **Marks** ([MarkTool], T-284): a revision cloud, a detail callout or a note is drawn by a drag, selected by its keyed items, dragged
##   whole or by its text alone, and removed with Delete, each one `sheet.set {marks}`. A double click asks for what it says.
## - **Labels** ([LabelTool]) are dragged the same way and sent at the release; **dimensions** ([DimensionTool]) are placed with
##   `drawing.pick` and selected by their keyed items.
##
## Every edit is one `viewport.*` command, so one step of the history: the page does nothing of its own for undo. The tool maps no model
## coordinate: paper millimetres are mapped to the canvas by its pan and zoom only, and a point on the model comes from `drawing.pick`.

## Arrange mode was turned on or off.
signal mode_changed(active: bool)
## The selection, the add or the dimension in progress changed: the page's hint follows it.
signal state_changed()
## A double click on the frame `viewport_id`: the page opens its options.
signal options_requested(viewport_id: String)
## Delete on the frame `viewport_id`: the page confirms, naming it, and calls [method delete_viewport].
signal delete_requested(viewport_id: String)
## A right click on `target` (the selection it made) at `screen_position`: the page shows its menu.
signal context_requested(target: Dictionary, screen_position: Vector2)
## `viewport.add` made `viewport_id` of `kind`.
signal viewport_added(viewport_id: String, kind: String)
## The page asks what `mark` says ([MarkDialog]) and gives it to [method put_mark]: a callout or a note just drawn (without an id), or any
## mark double-clicked.
signal mark_edit_requested(mark: Dictionary)
## A sentence for the page's strip: a refusal, or why a click did nothing.
signal message(text: String)

const GRID_MM := 5.0
const FINE_GRID_MM := 1.0
const EDGE_SNAP_MM := 3.0
const HANDLE_PX := 8.0
const DRAG_THRESHOLD_PX := 4.0
const MIN_SIZE_MM := 10.0
const PICK_TOLERANCE_PX := 5.0
const HANDLES: Array[StringName] = [&"bl", &"b", &"br", &"r", &"tr", &"t", &"tl", &"l"]
const MOVE := &"move"
const ADD_KINDS: Array[String] = ["plan", "profile", "cross_section", "detail", "legend", "notes", "table", "key_plan", "wiring_scheme"]
const DEFAULT_SCALES := {
	"plan": 1000, "profile": 1000, "cross_section": 100, "detail": 50, "legend": 1, "notes": 1, "table": 1, "key_plan": 1, "wiring_scheme": 1,
}
const PROFILE_VERTICAL_N := 100
const SNAP_LAYERS: Array[String] = ["frame", "title_block"]
const ACCENT := Color(0.12, 0.42, 0.92)
const FRAME_HINT := Color(0.12, 0.42, 0.92, 0.45)
const ADD_FILL := Color(0.12, 0.42, 0.92, 0.10)

## `func() -> Array[Dictionary]`: the project's alignments as `Session.alignments()` gives them (the default when empty).
var alignments := Callable()
## `func() -> String`: the selected alignment's id, or "" (none by default).
var active_alignment := Callable()

var _canvas: SheetCanvas
var _session: SheetsSession
var _sheet := Callable()
var _active := false
var _selected := {}
var _drag := {}
var _adding := ""
var _dimension := DimensionTool.new()
var _marking := ""  # the [constant MarkTool.KINDS] entry the next drag draws
var _marks_digest := "-"
var _mark_paths: Array[Dictionary] = []
var _pointer_mm := Vector2.ZERO
var _pending := {}  # viewport id -> the Rect2 sent, outlined until the next composition
var _cache_digest := "-"  # a digest is hex, so this is none
var _keyed: Array[Dictionary] = []
var _snap_paths: Array[Dictionary] = []


func _init() -> void:
	name = "ViewportTool"
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	focus_mode = Control.FOCUS_NONE


## Lays the tool over `canvas`; `sheet` is `func() -> String`, the shown sheet's id. The session comes with [method set_session].
func attach(canvas: SheetCanvas, sheet: Callable) -> void:
	_canvas = canvas
	_sheet = sheet
	canvas.add_child(self)
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	canvas.view_changed.connect(queue_redraw)
	canvas.set_key_handler(handle_key)


## The session every command is sent through ([method SheetsSession.send]).
func set_session(session: SheetsSession) -> void:
	_session = session


# --- pure helpers (unit-tested) ---------------------------------------------------------------------------------------

## The frames of `composition` in the wire's order: `id`, `kind`, `rect` (a [Rect2] in paper mm from the bottom-left corner, y up) and
## `scale_n`.
static func frames_of(composition: Dictionary) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var result: Dictionary = composition.get("result", {})
	for raw: Variant in result.get("viewports", []):
		if not raw is Dictionary:
			continue
		var info := raw as Dictionary
		var rect: Array = info.get("rect", [0.0, 0.0, 0.0, 0.0])
		found.append({
			"id": String(info.get("id", "")),
			"kind": String(info.get("kind", "")),
			"rect": Rect2(float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3])),
			"scale_n": int(info.get("scale_n", 0)),
		})
	return found


## The id of the topmost frame of `frames` that holds `point` (paper mm), or "". The last frame on the wire is drawn on top.
static func frame_at(frames: Array[Dictionary], point: Vector2) -> String:
	for index in range(frames.size() - 1, -1, -1):
		if holds(frames[index]["rect"], point):
			return String(frames[index]["id"])
	return ""


## Whether `rect` holds `point`, its edges included.
static func holds(rect: Rect2, point: Vector2) -> bool:
	return point.x >= rect.position.x and point.x <= rect.end.x and point.y >= rect.position.y and point.y <= rect.end.y


## The frame `id` of `frames`, or an empty dictionary.
static func frame_of(frames: Array[Dictionary], id: String) -> Dictionary:
	for frame: Dictionary in frames:
		if String(frame["id"]) == id:
			return frame
	return {}


## A paper point (mm, y up) on the canvas (pixels, y down), for a paper `paper_h` mm high shown at `zoom` pixels a millimetre with its
## top-left corner at `pan`: the canvas's own mapping, never a model one.
static func paper_to_canvas(point: Vector2, paper_h: float, zoom: float, pan: Vector2) -> Vector2:
	return pan + zoom * Vector2(point.x, paper_h - point.y)


static func canvas_to_paper(pixel: Vector2, paper_h: float, zoom: float, pan: Vector2) -> Vector2:
	var at := (pixel - pan) / zoom
	return Vector2(at.x, paper_h - at.y)


## The paper rectangle `rect` on the canvas.
static func canvas_rect(rect: Rect2, paper_h: float, zoom: float, pan: Vector2) -> Rect2:
	var top_left := paper_to_canvas(Vector2(rect.position.x, rect.end.y), paper_h, zoom, pan)
	return Rect2(top_left, rect.size * zoom)


## The paper point of each handle of `rect`: its corners and the middles of its edges.
static func handle_points(rect: Rect2) -> Dictionary:
	var x0 := rect.position.x
	var x1 := rect.end.x
	var xm := (x0 + x1) * 0.5
	var y0 := rect.position.y
	var y1 := rect.end.y
	var ym := (y0 + y1) * 0.5
	return {
		&"bl": Vector2(x0, y0), &"b": Vector2(xm, y0), &"br": Vector2(x1, y0), &"r": Vector2(x1, ym),
		&"tr": Vector2(x1, y1), &"t": Vector2(xm, y1), &"tl": Vector2(x0, y1), &"l": Vector2(x0, ym),
	}


## The handle of `rect` under `pixel` (canvas), or &"".
static func handle_at(rect: Rect2, pixel: Vector2, paper_h: float, zoom: float, pan: Vector2) -> StringName:
	var points := handle_points(rect)
	for handle: StringName in HANDLES:
		var at := paper_to_canvas(points[handle], paper_h, zoom, pan)
		if absf(at.x - pixel.x) <= HANDLE_PX * 0.5 + 1.0 and absf(at.y - pixel.y) <= HANDLE_PX * 0.5 + 1.0:
			return handle
	return &""


## The lines a dragged frame's edges snap to (paper mm): `x` and `y`, the edges of every frame but `exclude_id`, of the sheet's frame
## and of the title block's outline, from the composition alone.
static func snap_lines(composition: Dictionary, exclude_id: String) -> Dictionary:
	var xs := {}
	var ys := {}
	var excluded := Rect2()
	for frame: Dictionary in frames_of(composition):
		var rect: Rect2 = frame["rect"]
		if String(frame["id"]) == exclude_id:
			excluded = rect
			continue
		_add_edges(rect, xs, ys)
	var block := Rect2()
	var has_block := false
	for path: Dictionary in paper_paths(composition, SNAP_LAYERS, ""):
		var points: PackedVector2Array = path["points"]
		if not bool(path["closed"]) or points.size() < 4:
			continue
		var bounds := Rect2(points[0], Vector2.ZERO)
		for point: Vector2 in points:
			bounds = bounds.expand(point)
		if String(path["layer"]) == "title_block":
			block = bounds if not has_block else block.merge(bounds)
			has_block = true
		elif not _same_rect(bounds, excluded):
			_add_edges(bounds, xs, ys)
	if has_block:
		_add_edges(block, xs, ys)
	var x_lines := PackedFloat64Array(xs.keys())
	var y_lines := PackedFloat64Array(ys.keys())
	x_lines.sort()
	y_lines.sort()
	return {"x": x_lines, "y": y_lines}


static func _add_edges(rect: Rect2, xs: Dictionary, ys: Dictionary) -> void:
	xs[rect.position.x] = true
	xs[rect.end.x] = true
	ys[rect.position.y] = true
	ys[rect.end.y] = true


static func _same_rect(a: Rect2, b: Rect2) -> bool:
	return b.has_area() and a.position.distance_to(b.position) < 1e-6 and a.end.distance_to(b.end) < 1e-6


## The grid step of a drag: [constant GRID_MM], [constant FINE_GRID_MM] with Shift, 0 (no snapping at all) with Alt.
static func grid_step(shift: bool, alt: bool) -> float:
	if alt:
		return 0.0
	return FINE_GRID_MM if shift else GRID_MM


## `start` dragged by `delta` (paper mm) by `handle` ([constant MOVE] or one of [constant HANDLES]), snapped: an edge within
## [constant EDGE_SNAP_MM] of one of `lines` ([method snap_lines]) takes that line, else the position (a move) or the edge (a resize)
## takes the grid of `step`. A step of 0 snaps nothing. A resize keeps at least [constant MIN_SIZE_MM] a side.
static func dragged_rect(start: Rect2, handle: StringName, delta: Vector2, lines: Dictionary, step: float) -> Rect2:
	var snap := step > 0.0
	var xs: PackedFloat64Array = lines.get("x", PackedFloat64Array())
	var ys: PackedFloat64Array = lines.get("y", PackedFloat64Array())
	if handle == MOVE:
		var x := _snap_span(start.position.x + delta.x, start.size.x, xs, step, snap)
		var y := _snap_span(start.position.y + delta.y, start.size.y, ys, step, snap)
		return Rect2(x, y, start.size.x, start.size.y)
	var left := start.position.x
	var right := start.end.x
	var bottom := start.position.y
	var top := start.end.y
	var which := String(handle)
	if which.ends_with("l"):
		left = minf(_snap_edge(left + delta.x, xs, step, snap), right - MIN_SIZE_MM)
	if which.ends_with("r"):
		right = maxf(_snap_edge(right + delta.x, xs, step, snap), left + MIN_SIZE_MM)
	if which.begins_with("b"):
		bottom = minf(_snap_edge(bottom + delta.y, ys, step, snap), top - MIN_SIZE_MM)
	if which.begins_with("t"):
		top = maxf(_snap_edge(top + delta.y, ys, step, snap), bottom + MIN_SIZE_MM)
	return Rect2(left, bottom, right - left, top - bottom)


## The rectangle dragged from `from` to `to` (paper mm), each corner snapped as an edge is.
static func drawn_rect(from: Vector2, to: Vector2, lines: Dictionary, step: float) -> Rect2:
	var snap := step > 0.0
	var xs: PackedFloat64Array = lines.get("x", PackedFloat64Array())
	var ys: PackedFloat64Array = lines.get("y", PackedFloat64Array())
	var a := Vector2(_snap_edge(from.x, xs, step, snap), _snap_edge(from.y, ys, step, snap))
	var b := Vector2(_snap_edge(to.x, xs, step, snap), _snap_edge(to.y, ys, step, snap))
	return Rect2(Vector2(minf(a.x, b.x), minf(a.y, b.y)), (a - b).abs())


static func _snap_span(start: float, length: float, lines: PackedFloat64Array, step: float, snap: bool) -> float:
	if not snap:
		return start
	var best := INF
	for edge: float in [start, start + length]:
		var correction := _nearest(edge, lines)
		if absf(correction) < absf(best):
			best = correction
	if absf(best) <= EDGE_SNAP_MM:
		return start + best
	return roundf(start / step) * step


static func _snap_edge(value: float, lines: PackedFloat64Array, step: float, snap: bool) -> float:
	if not snap:
		return value
	var correction := _nearest(value, lines)
	if absf(correction) <= EDGE_SNAP_MM:
		return value + correction
	return roundf(value / step) * step


## The correction from `value` to the nearest of `lines`, INF when there are none.
static func _nearest(value: float, lines: PackedFloat64Array) -> float:
	var best := INF
	for line: float in lines:
		if absf(line - value) < absf(best):
			best = line - value
	return best


## `rect` as the wire's [x, y, w, h].
static func rect_array(rect: Rect2) -> Array:
	return [rect.position.x, rect.position.y, rect.size.x, rect.size.y]


## The paths of `composition` drawn on the paper (not in a viewport's clip) whose layer is one of `layers` (any when empty) and whose key
## starts with `key_prefix` (any when empty): `layer`, `key`, `closed` and `points` (paper mm, y up).
static func paper_paths(composition: Dictionary, layers: Array[String], key_prefix: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var result: Dictionary = composition.get("result", {})
	var points: PackedFloat32Array = composition.get("points", PackedFloat32Array())
	var offset := 0
	for raw: Variant in result.get("paths", []):
		var path := raw as Dictionary
		var count := int(path.get("count", 0))
		var start := offset
		offset += count
		if path.get("viewport") != null:
			continue
		var layer := String(path.get("layer", ""))
		var key: Variant = path.get("key")
		if not layers.is_empty() and layer not in layers:
			continue
		if not key_prefix.is_empty() and (key == null or not String(key).begins_with(key_prefix)):
			continue
		var outline := PackedVector2Array()
		for index in mini(count, points.size() / 2 - start):
			outline.append(Vector2(points[2 * (start + index)], points[2 * (start + index) + 1]))
		found.append({"layer": layer, "key": key, "closed": bool(path.get("closed", false)), "points": outline})
	return found


## The design a new plan, profile or section viewport draws: the selected one (`active_id`) when it is among `designs`, else the
## alignment of the sheet's first plan, else of any of its viewports, else the first design; empty when there is none.
static func chosen_alignment(sheet: Dictionary, designs: Array[Dictionary], active_id: String) -> Dictionary:
	var wanted: Array[String] = [active_id]
	var plans: Array[String] = []
	var others: Array[String] = []
	for viewport: Variant in sheet.get("viewports", []):
		if not viewport is Dictionary:
			continue
		var target: Dictionary = (viewport as Dictionary).get("target", {})
		var id := String(target.get("alignment_id", "")) if target.get("alignment_id") != null else ""
		if id.is_empty():
			continue
		if String((viewport as Dictionary).get("kind", "")) == "plan":
			plans.append(id)
		else:
			others.append(id)
	wanted.append_array(plans)
	wanted.append_array(others)
	for id: String in wanted:
		for design: Dictionary in designs:
			if not id.is_empty() and String(design.get("alignment_id", "")) == id:
				return design
	return designs[0] if not designs.is_empty() else {}


## The middle station of the range of `sheet`'s first plan as {alignment_id, station}, or an empty dictionary.
static func first_plan_middle(sheet: Dictionary) -> Dictionary:
	for viewport: Variant in sheet.get("viewports", []):
		if not viewport is Dictionary or String((viewport as Dictionary).get("kind", "")) != "plan":
			continue
		var target: Dictionary = (viewport as Dictionary).get("target", {})
		if String(target.get("kind", "")) == "alignment_range" and target.get("s_from") != null and target.get("s_to") != null:
			return {"alignment_id": String(target.get("alignment_id", "")), "station": (float(target["s_from"]) + float(target["s_to"])) * 0.5}
	return {}


## The `viewport.add` viewport of `kind` at `rect` on `sheet` (a `sheet.get` answer), drawing `design` (an `alignments()` entry): a plan
## or a profile over the design's whole range, a cross-section or a detail at the middle station of the sheet's first plan, else of the
## design. Empty when the kind needs a design and there is none.
static func new_viewport(kind: String, rect: Rect2, sheet: Dictionary, design: Dictionary) -> Dictionary:
	var viewport := {"kind": kind, "rect": rect_array(rect), "scale_n": int(DEFAULT_SCALES.get(kind, 1)), "options": {}, "target": {"kind": "none"}}
	match kind:
		"notes":
			viewport["options"] = {"text": ""}
		"table":
			# The elements of the design, or without one the sheets of the set, which every project has.
			viewport["options"] = {"source": "sheets" if design.is_empty() else "alignment_elements"}
			if not design.is_empty():
				viewport["target"] = {
					"kind": "alignment_range", "alignment_id": String(design.get("alignment_id", "")),
					"s_from": float(design.get("station_start", 0.0)), "s_to": float(design.get("station_end", 0.0)),
				}
		"plan", "profile":
			if design.is_empty():
				return {}
			viewport["target"] = {
				"kind": "alignment_range", "alignment_id": String(design.get("alignment_id", "")),
				"s_from": float(design.get("station_start", 0.0)), "s_to": float(design.get("station_end", 0.0)),
			}
			if kind == "profile":
				viewport["vertical_n"] = PROFILE_VERTICAL_N
		"cross_section", "detail":
			var middle := first_plan_middle(sheet)
			if middle.is_empty():
				if design.is_empty():
					return {}
				middle = {
					"alignment_id": String(design.get("alignment_id", "")),
					"station": (float(design.get("station_start", 0.0)) + float(design.get("station_end", 0.0))) * 0.5,
				}
			viewport["target"] = {"kind": "stations", "alignment_id": String(middle["alignment_id"]), "stations": [float(middle["station"])]}
	return viewport


## The kind's name, as the menus and the confirmation name it.
static func kind_label(kind: String) -> String:
	return ViewportOptionsDialog.kind_name(kind)


# --- the mode ---------------------------------------------------------------------------------------------------------

## Turns Arrange mode on or off. Off, every drag, add and dimension in progress is dropped and the selection cleared.
func set_active(on: bool) -> void:
	if on == _active:
		return
	_active = on
	mouse_filter = Control.MOUSE_FILTER_PASS if on else Control.MOUSE_FILTER_IGNORE
	if not on:
		_drag.clear()
		_adding = ""
		_marking = ""
		_dimension.cancel()
		_selected.clear()
		mouse_default_cursor_shape = Control.CURSOR_ARROW
	queue_redraw()
	mode_changed.emit(on)
	state_changed.emit()


func is_active() -> bool:
	return _active


## The selection: empty, or `kind` `frame` (`id`), `label` (`key`, `viewport`, `label`), `dimension` (`viewport`, `id`) or `mark` (`id` and
## the `part` hit).
func selection() -> Dictionary:
	return _selected


func adding_kind() -> String:
	return _adding


func marking_kind() -> String:
	return _marking


func dimension_tool() -> DimensionTool:
	return _dimension


func is_dragging() -> bool:
	return not _drag.is_empty() and bool(_drag.get("moved", false))


## The rectangle the dragged frame has now, or an empty one.
func dragged() -> Rect2:
	return _drag.get("rect", Rect2()) if not _drag.is_empty() else Rect2()


## Starts adding a viewport of `kind`: the next drag on the paper draws its rectangle.
func start_add(kind: String) -> void:
	if kind not in ADD_KINDS:
		return
	set_active(true)
	_dimension.cancel()
	_marking = ""
	_drag.clear()
	_adding = kind
	_set_cursor(Control.CURSOR_CROSS)
	queue_redraw()
	state_changed.emit()


## Starts drawing a mark of `kind` (one of [constant MarkTool.KINDS]): the next drag on the paper draws it.
func start_mark(kind: String) -> void:
	if kind not in MarkTool.KINDS:
		return
	set_active(true)
	_dimension.cancel()
	_adding = ""
	_drag.clear()
	_selected.clear()
	_marking = kind
	_set_cursor(Control.CURSOR_CROSS)
	queue_redraw()
	state_changed.emit()


## Starts placing a dimension of `kind`.
func start_dimension(kind: String) -> void:
	if kind not in DimensionTool.KINDS:
		return
	set_active(true)
	_adding = ""
	_marking = ""
	_drag.clear()
	_selected.clear()
	_dimension.start(kind)
	_set_cursor(Control.CURSOR_CROSS)
	queue_redraw()
	state_changed.emit()


## Escape: cancels a drag, else the dimension or the add in progress, else the selection. Returns whether anything was cancelled.
func cancel() -> bool:
	if not _drag.is_empty():
		_drag.clear()
	elif _dimension.is_placing():
		_dimension.cancel()
	elif not _adding.is_empty() or not _marking.is_empty():
		_adding = ""
		_marking = ""
	elif not _selected.is_empty():
		_selected.clear()
	else:
		return false
	_set_cursor(Control.CURSOR_ARROW)
	queue_redraw()
	state_changed.emit()
	return true


func clear_selection() -> void:
	_selected.clear()
	_drag.clear()
	_pending.clear()
	queue_redraw()
	state_changed.emit()


## The composition shown changed: the outlines sent are drawn from it again, and a selection it no longer holds is dropped.
func composition_changed() -> void:
	_pending.clear()
	var composition := _composition()
	if _selected.is_empty():
		queue_redraw()
		return
	var kind := String(_selected.get("kind", ""))
	var kept := false
	if kind == "frame":
		kept = not frame_of(frames_of(composition), String(_selected["id"])).is_empty()
	elif kind == "label":
		kept = LabelTool.labels_of(composition).any(func(label: Dictionary) -> bool: return label["key"] == _selected["key"])
	elif kind == "dimension":
		kept = not _dimension_items(String(_selected["viewport"]), String(_selected["id"])).is_empty()
	elif kind == "mark":
		kept = not _mark_items(String(_selected["id"])).is_empty()
	if not kept:
		_selected.clear()
		state_changed.emit()
	queue_redraw()


## The hint the page shows while the mode is on.
func hint() -> String:
	if not _active:
		return ""
	if not _adding.is_empty():
		return tr("Drag a rectangle on the paper for the new %s viewport. Esc cancels.") % kind_label(_adding)
	if not _marking.is_empty():
		return "%s: %s" % [MarkTool.kind_label(_marking), MarkTool.hint(_marking)]
	if _dimension.is_placing():
		var name_of := DimensionTool.kind_label(_dimension.current_kind())
		if _dimension.needs_offset():
			return tr("%s: move the pointer to place the dimension line, then click. Esc cancels.") % name_of
		var picked := _dimension.picked_anchors().size()
		if picked == 0:
			return tr("%s: click the first point on a plan viewport; it snaps to key points and lines (Alt: no snap). Esc cancels.") % name_of
		return tr("%s: click point %s of %s. Esc cancels.") % [name_of, Fmt.count(picked + 1), Fmt.count(DimensionTool.points_needed(_dimension.current_kind()))]
	return tr("Arrange: click to select, drag to move, drag a handle to resize. Snaps to 5 mm and to edges (Shift: 1 mm, Alt: none). Delete removes; Esc cancels.")


# --- input ------------------------------------------------------------------------------------------------------------

func _gui_input(event: InputEvent) -> void:
	if handle_event(event):
		accept_event()


## Handles a mouse event over the paper; returns whether it was taken. The wheel, the middle button and Space with the left button are
## left to the canvas, which pans and zooms as without the mode.
func handle_event(event: InputEvent) -> bool:
	if not _active or _canvas == null or not _canvas.has_sheet():
		return false
	var button := event as InputEventMouseButton
	if button != null:
		if button.button_index == MOUSE_BUTTON_LEFT:
			if _canvas.is_space_down():
				return false
			if button.pressed:
				_press(button)
			else:
				_release(button)
			return true
		if button.button_index == MOUSE_BUTTON_RIGHT and button.pressed:
			_context(button)
			return true
		return false
	var motion := event as InputEventMouseMotion
	if motion != null:
		return _motion(motion)
	return false


## Escape and Delete while the mode is on (the canvas forwards its keys). Returns whether the key was taken.
func handle_key(key: InputEventKey) -> bool:
	if not _active or not key.pressed or key.echo:
		return false
	if key.keycode == KEY_ESCAPE:
		return cancel()
	if key.keycode == KEY_DELETE and _drag.is_empty():
		var kind := String(_selected.get("kind", ""))
		if kind == "frame":
			delete_requested.emit(String(_selected["id"]))
			return true
		if kind == "dimension":
			delete_dimension(String(_selected["viewport"]), String(_selected["id"]))
			return true
		if kind == "mark":
			delete_mark(String(_selected["id"]))
			return true
	return false


func _press(button: InputEventMouseButton) -> void:
	_canvas.grab_focus()
	var point := _paper_of(button.position)
	_pointer_mm = point
	if not _adding.is_empty():
		_drag = {"mode": &"add", "from_px": button.position, "from": point, "rect": Rect2(point, Vector2.ZERO), "moved": false}
		return
	if not _marking.is_empty():
		_drag = {"mode": &"mark", "from_px": button.position, "from": point, "to": point, "moved": false}
		return
	if _dimension.is_placing():
		_dimension_click(point, not button.alt_pressed)
		return
	var frames := _frames()
	if button.double_click and not _mark_at(point).is_empty():
		_drag.clear()
		edit_mark(String(_mark_at(point)["id"]))
		return
	if button.double_click:
		var hit := frame_at(frames, point)
		if not hit.is_empty():
			_drag.clear()
			options_requested.emit(hit)
		return
	if String(_selected.get("kind", "")) == "frame":
		var frame := frame_of(frames, String(_selected["id"]))
		if not frame.is_empty():
			var handle := handle_at(_shown_rect(frame), button.position, _paper_h(), _canvas.zoom(), _canvas.pan())
			if handle != &"":
				_start_frame_drag(frame, handle, button.position, point)
				return
	if _select_at(point):
		var kind := String(_selected["kind"])
		if kind == "frame":
			_start_frame_drag(frame_of(frames, String(_selected["id"])), MOVE, button.position, point)
		elif kind == "label":
			_drag = {"mode": &"label", "from_px": button.position, "from": point, "delta": Vector2.ZERO, "moved": false}
		elif kind == "mark":
			_drag = {"mode": &"mark_move", "from_px": button.position, "from": point, "delta": Vector2.ZERO, "moved": false}
		return


func _start_frame_drag(frame: Dictionary, handle: StringName, pixel: Vector2, point: Vector2) -> void:
	var rect := _shown_rect(frame)
	_drag = {"mode": handle, "id": String(frame["id"]), "start": rect, "rect": rect, "from_px": pixel, "from": point, "moved": false,
		"lines": snap_lines(_composition(), String(frame["id"]))}


func _motion(motion: InputEventMouseMotion) -> bool:
	var point := _paper_of(motion.position)
	_pointer_mm = point
	if _dimension.needs_offset():
		_dimension.track_pointer(point)
		queue_redraw()
	if _drag.is_empty():
		_hover(motion.position, point)
		return false
	if not bool(_drag["moved"]) and motion.position.distance_to(_drag["from_px"]) < DRAG_THRESHOLD_PX:
		return true
	_drag["moved"] = true
	_update_drag(point, grid_step(motion.shift_pressed, motion.alt_pressed))
	queue_redraw()
	return true


func _release(button: InputEventMouseButton) -> void:
	if _drag.is_empty():
		return
	var drag := _drag
	if bool(drag["moved"]) or button.position.distance_to(drag["from_px"]) >= DRAG_THRESHOLD_PX:
		_update_drag(_paper_of(button.position), grid_step(button.shift_pressed, button.alt_pressed))
		drag["moved"] = true
	_drag = {}
	queue_redraw()
	if drag["mode"] == &"mark" and (bool(drag["moved"]) or _marking == "note"):
		finish_mark(drag["from"], drag["to"])
		return
	if not bool(drag["moved"]):
		return
	match drag["mode"]:
		&"add":
			var kind := _adding
			_adding = ""
			_set_cursor(Control.CURSOR_ARROW)
			state_changed.emit()
			var rect: Rect2 = drag["rect"]
			if rect.size.x < MIN_SIZE_MM or rect.size.y < MIN_SIZE_MM:
				message.emit(tr("Drag a rectangle at least %s mm a side for the new viewport.") % Fmt.number(MIN_SIZE_MM, 0))
				return
			add_viewport(kind, rect)
		&"label":
			drop_label(_selected.get("label", {}), drag["delta"])
		&"mark_move":
			move_mark(String(_selected.get("id", "")), String(_selected.get("part", "")), drag["delta"])
		_:
			var start: Rect2 = drag["start"]
			var rect: Rect2 = drag["rect"]
			if rect != start:
				commit_rect(String(drag["id"]), rect)


func _update_drag(point: Vector2, step: float) -> void:
	var delta := point - (_drag["from"] as Vector2)
	match _drag["mode"]:
		&"add":
			_drag["rect"] = drawn_rect(_drag["from"], point, snap_lines(_composition(), ""), step)
		&"label", &"mark_move":
			_drag["delta"] = delta
		&"mark":
			_drag["to"] = point
		_:
			_drag["rect"] = dragged_rect(_drag["start"], _drag["mode"], delta, _drag["lines"], step)


func _context(button: InputEventMouseButton) -> void:
	if not _drag.is_empty() or _dimension.is_placing() or not _adding.is_empty() or not _marking.is_empty():
		return
	if _select_at(_paper_of(button.position)):
		context_requested.emit(_selected.duplicate(), get_screen_position() + button.position)


## Selects what lies under `point` (paper mm): a mark, which lies on top, else a label, else a dimension, else the topmost frame. Returns
## whether anything was hit.
func _select_at(point: Vector2) -> bool:
	var composition := _composition()
	var mark := _mark_at(point)
	if not mark.is_empty():
		_selected = {"kind": "mark", "id": mark["id"], "part": mark["part"]}
		queue_redraw()
		state_changed.emit()
		return true
	var labels := LabelTool.labels_of(composition)
	var index := LabelTool.label_at(labels, _widths(labels), point)
	if index >= 0:
		_selected = {"kind": "label", "key": labels[index]["key"], "viewport": labels[index]["viewport"], "label": labels[index]}
	else:
		var dimension := _dimension_at(point)
		if not dimension.is_empty():
			_selected = {"kind": "dimension", "viewport": dimension["viewport"], "id": dimension["id"]}
		else:
			var hit := frame_at(frames_of(composition), point)
			_selected = {"kind": "frame", "id": hit} if not hit.is_empty() else {}
	queue_redraw()
	state_changed.emit()
	return not _selected.is_empty()


func _hover(pixel: Vector2, point: Vector2) -> void:
	if _dimension.is_placing() or not _adding.is_empty() or not _marking.is_empty():
		_set_cursor(Control.CURSOR_CROSS)
		return
	if String(_selected.get("kind", "")) == "frame":
		var frame := frame_of(_frames(), String(_selected["id"]))
		if not frame.is_empty():
			var handle := handle_at(_shown_rect(frame), pixel, _paper_h(), _canvas.zoom(), _canvas.pan())
			if handle != &"":
				_set_cursor(_resize_cursor(handle))
				return
	_set_cursor(Control.CURSOR_MOVE if not frame_at(_frames(), point).is_empty() else Control.CURSOR_ARROW)


static func _resize_cursor(handle: StringName) -> Control.CursorShape:
	match handle:
		&"l", &"r":
			return Control.CURSOR_HSIZE
		&"t", &"b":
			return Control.CURSOR_VSIZE
		&"tl", &"br":
			return Control.CURSOR_FDIAGSIZE
	return Control.CURSOR_BDIAGSIZE


func _set_cursor(shape: Control.CursorShape) -> void:
	mouse_default_cursor_shape = shape


# --- commands ---------------------------------------------------------------------------------------------------------

## Coroutine: sends `rect` as the frame of `viewport_id` (`viewport.set {rect}`), one step of the history. The outline stays there until
## the sheet is composed again.
func commit_rect(viewport_id: String, rect: Rect2) -> IpcEnvelope:
	_pending[viewport_id] = rect
	queue_redraw()
	var reply := await _send("viewport.set", {"sheet_id": _sheet_id(), "viewport_id": viewport_id, "rect": rect_array(rect)})
	if reply == null or reply.type != "res":
		_pending.erase(viewport_id)
		_refused(reply)
		queue_redraw()
	return reply


## Coroutine: adds a viewport of `kind` at `rect` (`viewport.add`) and selects it.
func add_viewport(kind: String, rect: Rect2) -> IpcEnvelope:
	var got := await _send("sheet.get", {"sheet_id": _sheet_id()})
	if got == null or got.type != "res":
		_refused(got)
		return got
	var listed: Array[Dictionary] = []
	if alignments.is_valid():
		var given: Variant = alignments.call()
		if given is Array:
			for entry: Variant in given:
				if entry is Dictionary:
					listed.append(entry)
	else:
		listed = Session.alignments()
	var active := String(active_alignment.call()) if active_alignment.is_valid() else ""
	var design := chosen_alignment(got.result, SetGenerationDialog.designs_of(listed), active)
	var viewport := new_viewport(kind, rect, got.result, design)
	if viewport.is_empty():
		message.emit(tr("A %s viewport draws a design: start one first (Starting a design).") % kind_label(kind))
		return null
	var reply := await _send("viewport.add", {"sheet_id": _sheet_id(), "viewport": viewport})
	if reply == null or reply.type != "res":
		_refused(reply)
		return reply
	var added := String(reply.result.get("viewport_id", ""))
	_selected = {"kind": "frame", "id": added}
	_pending[added] = rect
	queue_redraw()
	state_changed.emit()
	viewport_added.emit(added, kind)
	return reply


## Coroutine: deletes the frame `viewport_id` (after the page's confirmation).
func delete_viewport(viewport_id: String) -> IpcEnvelope:
	var reply := await _send("viewport.delete", {"sheet_id": _sheet_id(), "viewport_id": viewport_id})
	if reply == null or reply.type != "res":
		_refused(reply)
		return reply
	if String(_selected.get("id", "")) == viewport_id:
		_selected.clear()
		state_changed.emit()
	queue_redraw()
	return reply


## Coroutine: sends `label` (a [method LabelTool.labels_of] entry) dropped `delta` (paper mm) from where it is drawn.
func drop_label(label: Dictionary, delta: Vector2) -> IpcEnvelope:
	if label.is_empty():
		return null
	return await _set_overrides(String(label.get("viewport", "")), func(overrides: Dictionary) -> Dictionary:
		return LabelTool.dropped(overrides, label, delta))


## Coroutine: hides the label `key` of `viewport_id`.
func hide_label(viewport_id: String, key: String) -> IpcEnvelope:
	var reply := await _set_overrides(viewport_id, func(overrides: Dictionary) -> Dictionary: return LabelTool.hidden(overrides, key))
	if reply != null and reply.type == "res" and String(_selected.get("key", "")) == key:
		_selected.clear()
		state_changed.emit()
		queue_redraw()
	return reply


## Coroutine: puts the label `key` of `viewport_id` back where the composer places it.
func reset_label(viewport_id: String, key: String) -> IpcEnvelope:
	return await _set_overrides(viewport_id, func(overrides: Dictionary) -> Dictionary: return LabelTool.reset(overrides, key))


func _set_overrides(viewport_id: String, change: Callable) -> IpcEnvelope:
	if viewport_id.is_empty():
		message.emit(tr("This label belongs to no viewport, so it cannot be moved."))
		return null
	var viewport := await _viewport_record(viewport_id)
	if viewport.is_empty():
		return null
	var overrides: Dictionary = (viewport.get("label_overrides", {}) as Dictionary)
	var reply := await _send("viewport.set", LabelTool.params(_sheet_id(), viewport_id, change.call(overrides)))
	_refused(reply)
	return reply


func _dimension_click(point: Vector2, snap: bool) -> void:
	if _dimension.is_picking():
		return
	if _dimension.needs_offset():
		await commit_dimension()
		return
	var frames := _frames()
	var on := _dimension.picked_viewport()
	if on.is_empty():
		on = frame_at(frames, point)
	if on.is_empty() or String(frame_of(frames, on).get("kind", "")) != "plan":
		message.emit(tr("Dimensions are placed on a plan viewport: click inside one."))
		return
	if not holds(frame_of(frames, on)["rect"], point):
		message.emit(tr("Click the next point inside the same viewport."))
		return
	var requester := func(method: String, params: Dictionary) -> IpcEnvelope: return await _send(method, params)
	var reply := await _dimension.pick(requester, _sheet_id(), on, point, snap)
	_refused(reply)
	queue_redraw()
	state_changed.emit()
	if _dimension.is_complete() and not _dimension.needs_offset():
		await commit_dimension()


## Coroutine: adds the dimension placed to its viewport's (`viewport.set {dimensions}`), then is ready for the next one of its kind.
func commit_dimension() -> IpcEnvelope:
	if not _dimension.is_complete():
		return null
	var viewport_id := _dimension.picked_viewport()
	var viewport := await _viewport_record(viewport_id)
	if viewport.is_empty():
		return null
	var params := DimensionTool.add_params(_sheet_id(), viewport_id, viewport.get("dimensions", []), _dimension.placed())
	var reply := await _send("viewport.set", params)
	_refused(reply)
	if reply != null and reply.type == "res":
		_dimension.restart()
	queue_redraw()
	state_changed.emit()
	return reply


## Coroutine: removes the dimension `id` of `viewport_id`.
func delete_dimension(viewport_id: String, id: String) -> IpcEnvelope:
	var viewport := await _viewport_record(viewport_id)
	if viewport.is_empty():
		return null
	var reply := await _send("viewport.set", DimensionTool.removed_params(_sheet_id(), viewport_id, viewport.get("dimensions", []), id))
	_refused(reply)
	if reply != null and reply.type == "res" and String(_selected.get("id", "")) == id:
		_selected.clear()
		state_changed.emit()
		queue_redraw()
	return reply


## Coroutine: the text override of the dimension `id` of `viewport_id` ("" for none).
func dimension_text(viewport_id: String, id: String) -> String:
	var viewport := await _viewport_record(viewport_id)
	var text: Variant = DimensionTool.find(viewport.get("dimensions", []), id).get("text")
	return String(text) if text != null else ""


## Coroutine: gives the dimension `id` of `viewport_id` the text `text` (empty: its value).
func set_dimension_text(viewport_id: String, id: String, text: String) -> IpcEnvelope:
	var viewport := await _viewport_record(viewport_id)
	if viewport.is_empty():
		return null
	var reply := await _send("viewport.set", DimensionTool.text_params(_sheet_id(), viewport_id, viewport.get("dimensions", []), id, text))
	_refused(reply)
	return reply


## Coroutine: the mark a drag from `from` to `to` drew. A cloud is sent at once, for it names the latest revision by itself; a callout and
## a note are asked for what they say first.
func finish_mark(from: Vector2, to: Vector2) -> void:
	var kind := _marking
	_marking = ""
	_set_cursor(Control.CURSOR_ARROW)
	state_changed.emit()
	var mark := MarkTool.drawn(kind, from, to)
	if mark.is_empty():
		message.emit(tr("Drag a rectangle at least %s mm a side for the mark.") % Fmt.number(MarkTool.LEAST_RECT_MM, 0))
	elif kind == "cloud":
		await put_mark(mark)
	else:
		mark_edit_requested.emit(mark)


## Coroutine: puts `mark` on the sheet, in place of the one of its id or as a new one, and selects it.
func put_mark(mark: Dictionary) -> IpcEnvelope:
	var given := mark.duplicate(true)
	var reply := await _change_marks(func(marks: Array) -> Array:
		if String(given.get("id", "")).is_empty():
			given["id"] = MarkTool.next_id(marks)
		return MarkTool.with_mark(marks, given))
	if reply != null and reply.type == "res":
		_selected = {"kind": "mark", "id": String(given["id"]), "part": "outline"}
		state_changed.emit()
		queue_redraw()
	return reply


## Coroutine: moves the mark `id` by `delta` (paper mm), its text alone when `part` is its text.
func move_mark(id: String, part: String, delta: Vector2) -> IpcEnvelope:
	return await _change_marks(func(marks: Array) -> Array:
		var mark := MarkTool.find(marks, id)
		return marks if mark.is_empty() else MarkTool.with_mark(marks, MarkTool.moved(mark, part, delta)))


## Coroutine: removes the mark `id` from the sheet.
func delete_mark(id: String) -> IpcEnvelope:
	var reply := await _change_marks(func(marks: Array) -> Array: return MarkTool.without_mark(marks, id))
	if reply != null and reply.type == "res" and String(_selected.get("id", "")) == id:
		_selected.clear()
		state_changed.emit()
		queue_redraw()
	return reply


## Coroutine: asks the page what the mark `id` says, with its values as the sheet holds them.
func edit_mark(id: String) -> void:
	var got := await _send("sheet.get", {"sheet_id": _sheet_id()})
	_refused(got)
	if got == null or got.type != "res":
		return
	var mark := MarkTool.find(got.result.get("marks", []), id)
	if not mark.is_empty():
		mark_edit_requested.emit(mark)


## Coroutine: sends the sheet's marks as `change` (`func(marks: Array) -> Array`) makes them, read first; nothing when it changes none.
func _change_marks(change: Callable) -> IpcEnvelope:
	var sheet := _sheet_id()
	var got := await _send("sheet.get", {"sheet_id": sheet})
	if got == null or got.type != "res":
		_refused(got)
		return got
	var marks: Array = got.result.get("marks", [])
	var changed: Array = change.call(marks)
	if changed == marks:
		return got
	var reply := await _send("sheet.set", {"sheet_id": sheet, "marks": changed})
	_refused(reply)
	return reply


## Coroutine: the viewport `viewport_id` of the shown sheet as `sheet.get` gives it, or an empty dictionary (the refusal shown).
func _viewport_record(viewport_id: String) -> Dictionary:
	var got := await _send("sheet.get", {"sheet_id": _sheet_id()})
	if got == null or got.type != "res":
		_refused(got)
		return {}
	for viewport: Variant in got.result.get("viewports", []):
		if viewport is Dictionary and String((viewport as Dictionary).get("id", "")) == viewport_id:
			return viewport
	message.emit(tr("The sheet has no viewport %s any more.") % viewport_id)
	return {}


func _send(method: String, params: Dictionary) -> IpcEnvelope:
	if _session == null:
		return null
	return await _session.send(method, params)


func _refused(reply: IpcEnvelope) -> void:
	if reply != null and reply.type != "res":
		message.emit(Messages.of_error(reply.error))


# --- reading the composition ------------------------------------------------------------------------------------------

func _sheet_id() -> String:
	return String(_sheet.call()) if _sheet.is_valid() else ""


func _composition() -> Dictionary:
	return _canvas.composition() if _canvas != null else {}


func _frames() -> Array[Dictionary]:
	return frames_of(_composition())


func _paper_h() -> float:
	return _canvas.paper_size().y


func _paper_of(pixel: Vector2) -> Vector2:
	return canvas_to_paper(pixel, _paper_h(), _canvas.zoom(), _canvas.pan())


## A frame's rectangle as shown: the one sent while the sheet is composed again, else the composition's.
func _shown_rect(frame: Dictionary) -> Rect2:
	return _pending.get(String(frame["id"]), frame["rect"])


func _widths(labels: Array[Dictionary]) -> PackedFloat64Array:
	var widths := PackedFloat64Array()
	var fonts := _canvas.fonts() if _canvas != null else {}
	for label: Dictionary in labels:
		widths.append(LabelTool.width_mm(label, fonts.get(String(label["face"])) as Font))
	return widths


## The keyed dimension paths of the composition, read once per composition.
func _dimension_paths() -> Array[Dictionary]:
	var composition := _composition()
	var digest := String((composition.get("result", {}) as Dictionary).get("digest", ""))
	if digest != _cache_digest:
		_cache_digest = digest
		_keyed = paper_paths(composition, [], DimensionTool.PREFIX)
	return _keyed


func _dimension_items(viewport_id: String, id: String) -> Array[Dictionary]:
	var key := "%s%s:%s" % [DimensionTool.PREFIX, viewport_id, id]
	var found: Array[Dictionary] = []
	for path: Dictionary in _dimension_paths():
		if String(path["key"]) == key:
			found.append(path)
	return found


func _dimension_at(point: Vector2) -> Dictionary:
	return _keyed_at(point, _dimension_paths(), DimensionTool.of_key)


## The keyed paths of the sheet's marks, read once per composition.
func _all_mark_paths() -> Array[Dictionary]:
	var composition := _composition()
	var digest := String((composition.get("result", {}) as Dictionary).get("digest", ""))
	if digest != _marks_digest:
		_marks_digest = digest
		_mark_paths = paper_paths(composition, [], MarkTool.PREFIX)
	return _mark_paths


func _mark_items(id: String) -> Array[Dictionary]:
	return _all_mark_paths().filter(func(path: Dictionary) -> bool: return MarkTool.of_key(path["key"]).get("id") == id)


## The mark under `point`: {id, part}, or empty. A mark's text lies on its leader's landing, so a text is tried before the lines.
func _mark_at(point: Vector2) -> Dictionary:
	var none: Array[Dictionary] = []
	var text := _keyed_at(point, none, MarkTool.of_key)
	return text if not text.is_empty() else _keyed_at(point, _all_mark_paths(), MarkTool.of_key)


## The item whose drawn lines (`paths`) or text lie within [constant PICK_TOLERANCE_PX] of `point`, as `of_key` reads its key, or empty.
func _keyed_at(point: Vector2, paths: Array[Dictionary], of_key: Callable) -> Dictionary:
	var tolerance := PICK_TOLERANCE_PX / maxf(_canvas.zoom(), 1e-6)
	for path: Dictionary in paths:
		var points: PackedVector2Array = path["points"]
		if bool(path["closed"]) and points.size() > 2:
			points = points + PackedVector2Array([points[0]])
		for index in range(points.size() - 1):
			var nearest := Geometry2D.get_closest_point_to_segment(point, points[index], points[index + 1])
			if nearest.distance_to(point) <= tolerance:
				return of_key.call(path["key"])
		if points.size() == 1 and points[0].distance_to(point) <= tolerance:
			return of_key.call(path["key"])
	var result: Dictionary = _composition().get("result", {})
	var fonts := _canvas.fonts()
	for raw: Variant in result.get("texts", []):
		var text := raw as Dictionary
		var of: Dictionary = of_key.call(text.get("key"))
		if of.is_empty():
			continue
		var origin: Array = text.get("origin", [0.0, 0.0])
		var label := {"origin": Vector2(float(origin[0]), float(origin[1])), "rotation": float(text.get("rotation", 0.0)),
			"em_mm": float(text.get("em_mm", 0.0)), "text": String(text.get("text", ""))}
		var width := LabelTool.width_mm(label, fonts.get(String(text.get("face", "regular"))) as Font)
		if Geometry2D.is_point_in_polygon(point, LabelTool.box_of(label, width)):
			return of
	return {}


# --- drawing ----------------------------------------------------------------------------------------------------------

func _draw() -> void:
	if not _active or _canvas == null or not _canvas.has_sheet():
		return
	var height := _paper_h()
	var zoom := _canvas.zoom()
	var pan := _canvas.pan()
	var frames := _frames()
	var dragged_id := String(_drag.get("id", "")) if bool(_drag.get("moved", false)) else ""
	for frame: Dictionary in frames:
		draw_rect(canvas_rect(_shown_rect(frame), height, zoom, pan), FRAME_HINT, false, 1.0)
	var kind := String(_selected.get("kind", ""))
	if kind == "frame":
		var frame := frame_of(frames, String(_selected["id"]))
		var rect: Rect2 = _drag["rect"] if String(_selected["id"]) == dragged_id else (_shown_rect(frame) if not frame.is_empty() else Rect2())
		if rect.has_area():
			draw_rect(canvas_rect(rect, height, zoom, pan), ACCENT, false, 2.0)
			var points := handle_points(rect)
			for handle: StringName in HANDLES:
				var at := paper_to_canvas(points[handle], height, zoom, pan)
				var square := Rect2(at - Vector2.ONE * HANDLE_PX * 0.5, Vector2.ONE * HANDLE_PX)
				draw_rect(square, Color.WHITE, true)
				draw_rect(square, ACCENT, false, 1.5)
	elif kind == "label":
		var label: Dictionary = _selected["label"]
		var delta: Vector2 = _drag.get("delta", Vector2.ZERO) if String(_drag.get("mode", "")) == "label" else Vector2.ZERO
		var font := _canvas.fonts().get(String(label["face"])) as Font
		var box := LabelTool.box_of(label, LabelTool.width_mm(label, font), delta)
		var outline := PackedVector2Array()
		for point: Vector2 in box:
			outline.append(paper_to_canvas(point, height, zoom, pan))
		outline.append(outline[0])
		draw_polyline(outline, ACCENT, 1.5)
		var anchor := paper_to_canvas(label["anchor"], height, zoom, pan)
		draw_dashed_line(anchor, paper_to_canvas((label["origin"] as Vector2) + delta, height, zoom, pan), ACCENT, 1.0, 4.0)
		draw_circle(anchor, 3.0, ACCENT)
	elif kind == "dimension":
		for path: Dictionary in _dimension_items(String(_selected["viewport"]), String(_selected["id"])):
			var line := PackedVector2Array()
			for point: Vector2 in path["points"]:
				line.append(paper_to_canvas(point, height, zoom, pan))
			if line.size() >= 2:
				draw_polyline(line, ACCENT, 2.5)
	elif kind == "mark":
		var delta: Vector2 = _drag.get("delta", Vector2.ZERO) if String(_drag.get("mode", "")) == "mark_move" else Vector2.ZERO
		var text_alone := String(_selected["part"]) in MarkTool.TEXT_PARTS
		for path: Dictionary in _mark_items(String(_selected["id"])):
			var part := String(MarkTool.of_key(path["key"])["part"])
			var line := PackedVector2Array()
			for point: Vector2 in path["points"]:
				line.append(paper_to_canvas(point + (delta if not text_alone or part in MarkTool.TEXT_PARTS else Vector2.ZERO), height, zoom, pan))
			if bool(path["closed"]) and not line.is_empty():
				line.append(line[0])
			if line.size() >= 2:
				draw_polyline(line, ACCENT, 2.5)
		if delta != Vector2.ZERO:
			draw_circle(paper_to_canvas(_pointer_mm, height, zoom, pan), 4.0, ACCENT)
	if String(_drag.get("mode", "")) == "mark":
		var from := paper_to_canvas(_drag["from"], height, zoom, pan)
		var to := paper_to_canvas(_drag["to"], height, zoom, pan)
		if _marking == "note":
			draw_line(from, to, ACCENT, 1.5)
			draw_circle(from, 3.0, ACCENT)
		else:
			draw_rect(Rect2(from, Vector2.ZERO).expand(to), ACCENT, false, 1.5)
	if String(_drag.get("mode", "")) == "add" and bool(_drag.get("moved", false)):
		var rect := canvas_rect(_drag["rect"], height, zoom, pan)
		draw_rect(rect, ADD_FILL, true)
		draw_rect(rect, ACCENT, false, 1.5)
	if _dimension.is_placing():
		_draw_dimension(height, zoom, pan)


func _draw_dimension(height: float, zoom: float, pan: Vector2) -> void:
	var papers := _dimension.picked_papers()
	for point: Vector2 in papers:
		var at := paper_to_canvas(point, height, zoom, pan)
		draw_line(at - Vector2(6, 6), at + Vector2(6, 6), ACCENT, 2.0)
		draw_line(at - Vector2(6, -6), at + Vector2(6, -6), ACCENT, 2.0)
	if papers.is_empty():
		return
	var pointer := paper_to_canvas(_pointer_mm, height, zoom, pan)
	var kind := _dimension.current_kind()
	if not _dimension.needs_offset():
		draw_dashed_line(paper_to_canvas(papers.back(), height, zoom, pan), pointer, ACCENT, 1.0, 5.0)
		return
	match kind:
		"radius", "angle":
			draw_line(paper_to_canvas(papers[0], height, zoom, pan), pointer, ACCENT, 1.5)
		_:
			var axis := Vector2(1.0, 0.0) if kind == "linear_horizontal" else (Vector2(0.0, 1.0) if kind == "linear_vertical" else papers[1] - papers[0])
			var line := DimensionTool.line_points(papers, axis, _dimension.picked_offset())
			if line.size() == 2:
				var a := paper_to_canvas(line[0], height, zoom, pan)
				var b := paper_to_canvas(line[1], height, zoom, pan)
				draw_line(a, b, ACCENT, 2.0)
				draw_dashed_line(paper_to_canvas(papers[0], height, zoom, pan), a, ACCENT, 1.0, 4.0)
				draw_dashed_line(paper_to_canvas(papers[1], height, zoom, pan), b, ACCENT, 1.0, 4.0)

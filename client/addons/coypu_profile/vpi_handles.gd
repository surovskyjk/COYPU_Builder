class_name VpiHandles
extends Control
## The profile's edit layer (T-175): a VPI handle at each VPI, the tangent grades between them thin and dashed, the start and end ticks
## of each vertical curve, the ghost of a drag and its readout. It lies over the [ProfilePanel] it belongs to and reads the panel's
## window and vertical range, so a handle sits where the panel draws that station and height.
##
## It drives [VpiDragTool]: a press on a handle starts a drag (Shift keeps the station, Ctrl the height; Alt changes the vertical curve's
## radius instead), the motion is previewed, the release commits one `design.edit`, and Esc cancels. Ctrl+click on a grade line inserts a
## VPI there; Delete removes the selected inner VPI. It computes no geometry: the VPIs, the grades and the curve ends are the values of
## `alignment.bands`, the ghost is the preview's `profile` blob, and the readout is the preview's. Its own arithmetic is the pointer's: a
## pixel to a station or a height at the panel's scale, and the height on a straight tangent at the station clicked, as the 3D editor
## inserts a PI on its tangent.

signal vpi_selected(index: int)
signal edit_refused(sentence: String)

const PICK_RADIUS_PX := 10.0
const LINE_PICK_PX := 6.0
const HANDLE_RADIUS_PX := 5.0
const TANGENT_DASH_PX := 5.0
const CURVE_TICK_PX := 7.0
const GHOST_WIDTH_PX := 2.0
const READOUT_PAD_PX := 6.0
const READOUT_MAX_LINES := 2

const _COLOURS := {
	"handle": Color(0.95, 0.75, 0.15),
	"handle_locked": Color(0.55, 0.68, 0.85),
	"handle_selected": Color(0.98, 0.45, 0.1),
	"tangent": Color(0.2, 0.22, 0.28, 0.85),
	"ghost": Color(0.1, 0.55, 0.95),
	"refused": Color(0.85, 0.15, 0.15),
	"readout": Color(0.08, 0.09, 0.11),
	"readout_plate": Color(1.0, 1.0, 1.0, 0.85),
}

var _panel: ProfilePanel
var _request := Callable()
var _tool: VpiDragTool
var _design_id := ""
var _bands: Dictionary = {}
var _selected := -1
var _hover := -1
var _press := Vector2.ZERO
var _ghost := PackedVector2Array()
var _ghost_refused := false
var _readout := ""
var _refusal := ""
var _ghost_updates := 0
var _readout_rect := Rect2()
var _reference: Dictionary = {}
var _commit_started_usec := -1
var _last_commit_ms := -1.0
var _waiting_commit := false
var _lock_reason := ""  # a junction leg's VPIs are locked with this sentence (T-188)


func _init() -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	_request = Callable(Backend, "request")
	_tool = VpiDragTool.new(_request, Callable(self, "_on_preview_reply"))
	EventBus.tool_started.connect(_on_tool_started)


## Another tool started: a drag in progress ends, as Esc would, and sends nothing (T-199 item 18).
func _on_tool_started(owner: Object) -> void:
	if owner != self and _tool.is_active():
		cancel_drag()


func bind(panel: ProfilePanel) -> void:
	_panel = panel


## Test seam: the Callable `(method, params) -> IpcEnvelope` the layer sends through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")
	_tool = VpiDragTool.new(_request, Callable(self, "_on_preview_reply"))


func tool() -> VpiDragTool:
	return _tool


func design_id() -> String:
	return _design_id


## Shows the handles of `design_id` from its bands (the result of `alignment.bands`). The selection is kept when the VPI is still there.
func show_design(design_id: String, bands: Dictionary) -> void:
	_design_id = design_id
	_bands = bands
	if _selected >= vpi_count():
		_selected = -1
	queue_redraw()


func clear() -> void:
	if _tool.is_active():
		cancel_drag()
	_design_id = ""
	_bands = {}
	_selected = -1
	_hover = -1
	_ghost = PackedVector2Array()
	_readout = ""
	_refusal = ""
	queue_redraw()


func vpi_count() -> int:
	return (_bands.get("vpis", []) as Array).size()


func vpi_station(index: int) -> float:
	return float((_bands["vpis"][index] as Dictionary)["station"])


func vpi_height(index: int) -> float:
	return float((_bands["vpis"][index] as Dictionary)["height"])


func is_end_vpi(index: int) -> bool:
	return index == 0 or index == vpi_count() - 1


## The radius of the vertical curve at VPI `index`, from the band row that spans it; 0 when the VPI has no curve.
func vpi_radius(index: int) -> float:
	var station := vpi_station(index)
	for row: Dictionary in _bands.get("vertical", []):
		if String(row["kind"]) != "grade" and float(row["s0"]) < station and station < float(row["s1"]) and row.get("radius") != null:
			return float(row["radius"])
	return 0.0


## The start and end stations of every vertical curve: where the panel draws its ticks.
func curve_ends() -> PackedFloat64Array:
	var out := PackedFloat64Array()
	for row: Dictionary in _bands.get("vertical", []):
		if String(row["kind"]) != "grade":
			out.append(float(row["s0"]))
			out.append(float(row["s1"]))
	return out


func selected() -> int:
	return _selected


func select(index: int) -> void:
	_selected = index
	queue_redraw()
	vpi_selected.emit(index)


func ghost() -> PackedVector2Array:
	return _ghost


func ghost_refused() -> bool:
	return _ghost_refused


func ghost_updates() -> int:
	return _ghost_updates


## The plate the last draw put the readout or the refusal on, in the layer's coordinates; empty when it drew none.
func readout_rect() -> Rect2:
	return _readout_rect


func readout_text() -> String:
	return _readout


func refusal_text() -> String:
	return _refusal


## The time from the release to the change being shown: [method note_applied] closes it.
func last_commit_ms() -> float:
	return _last_commit_ms


func is_waiting_for_commit() -> bool:
	return _waiting_commit


## The panel calls this once the bands of a change are shown: a commit in flight is then complete.
func note_applied() -> void:
	if not _waiting_commit:
		return
	if _commit_started_usec >= 0:
		_last_commit_ms = float(Time.get_ticks_usec() - _commit_started_usec) / 1000.0
		_commit_started_usec = -1
	_waiting_commit = false
	_ghost = PackedVector2Array()
	_readout = ""
	queue_redraw()


# --- mapping ---------------------------------------------------------------------------------------------------

func _plot() -> Rect2:
	return _panel.plot_rect() if _panel != null else Rect2()


func _window() -> Vector2:
	return _panel.view_window() if _panel != null else Vector2.ZERO


func _vertical() -> Vector2:
	return _panel.view_vertical() if _panel != null else Vector2.ZERO


## The pixel of (`station`, `height`) in the panel's plot.
func to_pixel(station: float, height: float) -> Vector2:
	return Vector2(ProfilePanel._x_of(station, _plot(), _window()), ProfilePanel._y_of(height, _plot(), _vertical()))


## Metres of station per pixel across, and metres of height per pixel up, at the panel's scale.
func metres_per_pixel() -> Vector2:
	var plot := _plot()
	var window := _window()
	var vertical := _vertical()
	if plot.size.x <= 0.0 or plot.size.y <= 0.0:
		return Vector2.ZERO
	return Vector2((window.y - window.x) / plot.size.x, (vertical.y - vertical.x) / plot.size.y)


func handle_position(index: int) -> Vector2:
	return to_pixel(vpi_station(index), vpi_height(index))


## The VPI whose handle is within [constant PICK_RADIUS_PX] of `at`, the nearest; -1 when none is.
func pick(at: Vector2) -> int:
	var best := -1
	var best_d := PICK_RADIUS_PX
	for index in vpi_count():
		var d := handle_position(index).distance_to(at)
		if d <= best_d:
			best = index
			best_d = d
	return best


## The tangent (from VPI i to VPI i + 1) within [constant LINE_PICK_PX] of `at`; -1 when none is.
func pick_tangent(at: Vector2) -> int:
	for index in vpi_count() - 1:
		var a := handle_position(index)
		var b := handle_position(index + 1)
		if at.x < minf(a.x, b.x) or at.x > maxf(a.x, b.x):
			continue
		if Geometry2D.get_closest_point_to_segment(at, a, b).distance_to(at) <= LINE_PICK_PX:
			return index
	return -1


func _station_at(x: float) -> float:
	var plot := _plot()
	var window := _window()
	return window.x + (x - plot.position.x) / maxf(plot.size.x, 1e-9) * (window.y - window.x)


# --- input --------------------------------------------------------------------------------------------------------

## Takes a pointer event over the panel when it is an edit: returns true when it was used (the panel then does nothing else with it).
func handle_input(event: InputEvent) -> bool:
	if _design_id.is_empty() or _bands.is_empty():
		return false
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index != MOUSE_BUTTON_LEFT:
			return false
		if button.pressed:
			return press(button.position, button.alt_pressed, button.ctrl_pressed)
		if _tool.is_active():
			release_drag()
			return true
		return false
	if event is InputEventMouseMotion:
		var motion := event as InputEventMouseMotion
		if _tool.is_active():
			drag_to(motion.position, motion.shift_pressed, motion.ctrl_pressed)
			return true
		var over := pick(motion.position)
		if over != _hover:
			_hover = over
			queue_redraw()
	return false


## A press at `at`: on a handle it selects the VPI and starts a drag (with `alt`, of its curve's radius); with `ctrl` on a grade line it
## inserts a VPI there. Returns true when the press was used.
func press(at: Vector2, alt: bool, ctrl: bool) -> bool:
	if _tool.is_active():
		return true
	# A junction's leg (T-188): its VPIs are the junction's, so a press starts no edit and sends nothing; the status line says why.
	if is_locked() and (pick(at) >= 0 or (ctrl and pick_tangent(at) >= 0)):
		edit_refused.emit(_lock_reason)
		return true
	var index := pick(at)
	if index >= 0:
		select(index)
		_press = at
		_refusal = ""
		_reference = {}
		_ghost = PackedVector2Array()
		_ghost_refused = false
		if alt:
			if is_end_vpi(index):
				return true
			EventBus.tool_started.emit(self)
			_tool.begin_radius(_design_id, index, vpi_radius(index))
			_tool.pump()
		else:
			EventBus.tool_started.emit(self)
			_tool.begin(_design_id, index, vpi_station(index), vpi_height(index))
		return true
	if ctrl:
		var tangent := pick_tangent(at)
		if tangent >= 0:
			insert_on_tangent(tangent, _station_at(at.x))
			return true
	return false


## The pointer at `at` during a drag. `shift` keeps the station, `ctrl` the height; an Alt drag maps the pointer's distance across to a
## curve length, and that length to a radius through the first preview's grades.
func drag_to(at: Vector2, shift: bool, ctrl: bool) -> void:
	if not _tool.is_active():
		return
	var scale := metres_per_pixel()
	var d_station := float(at.x - _press.x) * scale.x
	var d_height := -float(at.y - _press.y) * scale.y
	if _tool.kind() == VpiDragTool.Kind.RADIUS:
		if _reference.is_empty():
			return
		var length := maxf(float(_reference["length"]) + 2.0 * d_station, 0.0)
		_tool.set_radius(VpiDragTool.radius_for_length(length, float(_reference["grade_in"]), float(_reference["grade_out"])))
	else:
		var lock := VpiDragTool.Lock.NONE
		if shift:
			lock = VpiDragTool.Lock.STATION
		elif ctrl:
			lock = VpiDragTool.Lock.HEIGHT
		_tool.set_pointer(d_station, d_height, lock)
	_tool.pump()
	queue_redraw()


## Coroutine. The release: one `design.edit` at the newest target. A refusal shows its sentence and changes nothing; a success is
## complete when the panel shows its bands ([method note_applied]).
func release_drag() -> void:
	_commit_started_usec = Time.get_ticks_usec()
	_waiting_commit = true
	var envelope := await _tool.release()
	if envelope == null:
		_commit_started_usec = -1
		_waiting_commit = false
		_ghost = PackedVector2Array()
		_readout = ""
		queue_redraw()
		return
	if envelope.type != "res":
		_commit_started_usec = -1
		_waiting_commit = false
		_ghost = PackedVector2Array()
		_readout = ""
		_refusal = String(envelope.error.get("message", ""))
		edit_refused.emit(_refusal)
		queue_redraw()


## Esc during a drag: nothing is sent and the ghost goes. Returns true when there was a drag to cancel.
func cancel_drag() -> bool:
	if not _tool.is_active():
		return false
	_tool.cancel()
	_ghost = PackedVector2Array()
	_readout = ""
	_refusal = ""
	queue_redraw()
	return true


## Coroutine. Inserts a VPI on the tangent from VPI `tangent` to the next, at `station`: its height is the tangent's there, so the
## profile keeps its shape until the new VPI is moved.
func insert_on_tangent(tangent: int, station: float) -> IpcEnvelope:
	var s0 := vpi_station(tangent)
	var s1 := vpi_station(tangent + 1)
	if station <= s0 or station >= s1:
		return null
	var height := lerpf(vpi_height(tangent), vpi_height(tangent + 1), (station - s0) / (s1 - s0))
	var edit := {"kind": "insert_vpi", "index": tangent + 1, "vpi": {"station": station, "height": height, "radius": null}}
	return await _send_edit(edit)


## Coroutine. Deletes the selected VPI when it is an inner one. Returns the reply, or null when nothing was sent.
func delete_selected() -> IpcEnvelope:
	if _selected < 0 or _selected >= vpi_count() or is_end_vpi(_selected) or _tool.is_active() or is_locked():
		return null
	var index := _selected
	_selected = -1
	vpi_selected.emit(-1)
	return await _send_edit({"kind": "delete_vpi", "index": index})


## Locks the VPI handles with `reason`, the sentence of their tooltip, or unlocks them with "" (T-188: a junction's generated leg).
func set_locked(reason: String) -> void:
	_lock_reason = reason
	tooltip_text = reason
	queue_redraw()


func is_locked() -> bool:
	return not _lock_reason.is_empty()


func lock_reason() -> String:
	return _lock_reason


func _send_edit(edit: Dictionary) -> IpcEnvelope:
	var envelope: IpcEnvelope = await _request.call("design.edit", {"design_id": _design_id, "edit": edit})
	if envelope != null and envelope.type != "res":
		_refusal = String(envelope.error.get("message", ""))
		edit_refused.emit(_refusal)
		queue_redraw()
	return envelope


func _input(event: InputEvent) -> void:
	if _design_id.is_empty() or not is_visible_in_tree() or not (event is InputEventKey):
		return
	var key := event as InputEventKey
	if not key.pressed or key.echo:
		return
	if key.keycode == KEY_ESCAPE and _tool.is_active():
		cancel_drag()
		get_viewport().set_input_as_handled()


func _unhandled_key_input(event: InputEvent) -> void:
	if _design_id.is_empty() or not is_visible_in_tree() or not (event is InputEventKey):
		return
	var key := event as InputEventKey
	if key.pressed and not key.echo and key.keycode == KEY_DELETE and _selected > 0 and not is_end_vpi(_selected):
		get_viewport().set_input_as_handled()
		delete_selected()


func _process(_delta: float) -> void:
	if _tool.is_active():
		_tool.pump()


# --- previews -----------------------------------------------------------------------------------------------------

func _on_preview_reply(_seq: int, envelope: IpcEnvelope) -> void:
	var reply: Dictionary = envelope.result
	if _tool.kind() == VpiDragTool.Kind.RADIUS and _reference.is_empty():
		if reply.get("grade_in") != null and reply.get("grade_out") != null:
			_reference = {
				"grade_in": float(reply["grade_in"]),
				"grade_out": float(reply["grade_out"]),
				"length": float(reply["vertical_curve_m"]) if reply.get("vertical_curve_m") != null else 0.0,
			}
	if not bool(reply.get("feasible", true)):
		_ghost_refused = true
		_refusal = _first_sentence(reply.get("issues", []))
		queue_redraw()
		return
	var flat: Variant = envelope.blobs.get("profile", PackedFloat32Array())
	var points := PackedVector2Array()
	if flat is PackedFloat32Array:
		var values := flat as PackedFloat32Array
		for i in range(0, values.size() - 1, 2):
			points.append(Vector2(values[i], values[i + 1]))
	_ghost = points
	_ghost_refused = false
	_refusal = ""
	_ghost_updates += 1
	_readout = readout_for(reply, _tool.sent_edit(), _tool.start_height())
	queue_redraw()


## The readout of a preview: the grades either side of the VPI and the curve's length, as the preview gives them, and the change the
## drag asks for: Δ, the VPI's height change, for a move, and the radius for an Alt drag. Those two are the edit the preview carried
## (`edit`), against the VPI's height when the drag began (`start_height`).
static func readout_for(reply: Dictionary, edit: Dictionary = {}, start_height: float = NAN) -> String:
	var parts := PackedStringArray()
	if reply.get("grade_in") != null:
		parts.append(TranslationServer.translate("in %s") % BandsStrip.grade_text(float(reply["grade_in"]) * 1000.0))
	if reply.get("grade_out") != null:
		parts.append(TranslationServer.translate("out %s") % BandsStrip.grade_text(float(reply["grade_out"]) * 1000.0))
	if reply.get("vertical_curve_m") != null:
		parts.append(TranslationServer.translate("curve %s") % Fmt.length_m(float(reply["vertical_curve_m"])))
	var kind := String(edit.get("kind", ""))
	if kind == "move_vpi" and is_finite(start_height):
		parts.append(TranslationServer.translate("Δ %s") % ProfilePanel.signed_length_text(float(edit["height"]) - start_height))
	elif kind == "set_vertical_radius" and edit.get("radius") != null:
		parts.append(TranslationServer.translate("R %s") % Fmt.length_m(float(edit["radius"]), 0))
	return " · ".join(parts)


static func _first_sentence(issues: Array) -> String:
	for issue: Dictionary in issues:
		return String(issue.get("sentence", ""))
	return TranslationServer.translate("The edit is not possible.")


# --- drawing ------------------------------------------------------------------------------------------------------

func _colour(item: String) -> Color:
	var colour_name := StringName(item)
	if has_theme_color(colour_name, &"ProfilePanel"):
		return get_theme_color(colour_name, &"ProfilePanel")
	return _COLOURS[item]


func _draw() -> void:
	_readout_rect = Rect2()
	if _design_id.is_empty() or _bands.is_empty() or _panel == null:
		return
	var plot := _plot()
	if plot.size.x <= 0.0 or plot.size.y <= 0.0 or _vertical() == Vector2.ZERO:
		return
	var count := vpi_count()
	var tangent := _colour("tangent")
	var window := _window()
	var vertical := _vertical()
	for index in count - 1:
		var a := _clip(handle_position(index), handle_position(index + 1), plot)
		if a.size() == 2:
			draw_dashed_line(a[0], a[1], tangent, 1.0, TANGENT_DASH_PX, true)
	for station: float in curve_ends():
		if station < window.x or station > window.y:
			continue
		var height := _height_at_tick(station)
		if is_nan(height):
			continue
		var x := ProfilePanel._x_of(station, plot, window)
		var y := ProfilePanel._y_of(height, plot, vertical)
		draw_line(Vector2(x, y - CURVE_TICK_PX), Vector2(x, y + CURVE_TICK_PX), tangent, 1.5, true)
	if _ghost.size() >= 2:
		var clipped := ProfilePanel.clip_polyline_x(ghost_pixels(_ghost, plot, _window(), _vertical()), plot.position.x, plot.end.x)
		if clipped.size() >= 2:
			draw_polyline(clipped, _colour("refused") if _ghost_refused else _colour("ghost"), GHOST_WIDTH_PX, true)
	for index in count:
		var at := handle_position(index)
		if not plot.grow(HANDLE_RADIUS_PX).has_point(at):
			continue
		var colour := _colour("handle_selected") if index == _selected else _colour("handle")
		if is_locked():
			colour = _colour("handle_locked")
		var r := HANDLE_RADIUS_PX + (1.5 if index == _hover else 0.0)
		draw_circle(at, r, colour, true, -1.0, true)
		draw_circle(at, r, _colour("readout"), false, 1.0, true)
	var text := _refusal if not _refusal.is_empty() else _readout
	if not text.is_empty():
		# The text sits at the plot's bottom right, clear of the panel's own notes at its top, and stays inside the plot: a sentence
		# wider than the plot wraps, to READOUT_MAX_LINES lines.
		var font := get_theme_default_font()
		var font_size := get_theme_default_font_size()
		var room := maxf(plot.size.x - 2.0 * READOUT_PAD_PX, 1.0)
		var one_line := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		var width := minf(one_line, room)
		var block := font.get_multiline_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, width + 1.0, font_size, READOUT_MAX_LINES)
		var origin := Vector2(plot.end.x - width - READOUT_PAD_PX, plot.end.y - READOUT_PAD_PX - block.y)
		var box := Rect2(origin, Vector2(width, block.y)).grow(3.0)
		draw_rect(box, _colour("readout_plate"))
		var ink := _colour("refused") if not _refusal.is_empty() else _colour("readout")
		draw_multiline_string(font, origin + Vector2(0.0, font.get_ascent(font_size)), text, HORIZONTAL_ALIGNMENT_LEFT, width + 1.0, font_size,
			READOUT_MAX_LINES, ink)
		_readout_rect = box


## The pixels of the ghost's (station, height) points inside `window`, with the one point either side of it kept so the clip has an
## edge to cut. The plot, window and vertical range are read once by the caller: a preview of a long span has thousands of points.
static func ghost_pixels(ghost: PackedVector2Array, plot: Rect2, window: Vector2, vertical: Vector2) -> PackedVector2Array:
	var pixels := PackedVector2Array()
	var count := ghost.size()
	for i in count:
		var point := ghost[i]
		if point.x < window.x and i + 1 < count and ghost[i + 1].x < window.x:
			continue
		if point.x > window.y and i > 0 and ghost[i - 1].x > window.y:
			break
		pixels.append(Vector2(ProfilePanel._x_of(point.x, plot, window), ProfilePanel._y_of(point.y, plot, vertical)))
	return pixels


## The design height at `station` as the bands give it: every curve end is a tick of `alignment.bands`.
func _height_at_tick(station: float) -> float:
	for tick: Dictionary in _bands.get("ticks", []):
		if float(tick["station"]) == station:
			return float(tick["design_height"])
	return NAN


static func _clip(a: Vector2, b: Vector2, plot: Rect2) -> PackedVector2Array:
	return ProfilePanel.clip_polyline_x(PackedVector2Array([a, b]), plot.position.x, plot.end.x)

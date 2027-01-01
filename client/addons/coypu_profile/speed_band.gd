class_name SpeedBand
extends Node
## The Speeds row of the bands under the profile (T-170 B2b): the permissible speed of each cant design tier of the design the panel
## edits, from `speeds.get`, with a tier selector, the design's line speed (T-190) beside it, and a "Compute speeds" action when none
## have been computed. It adds its row to the panel's [BandsStrip] ([method BandsStrip.add_row]), so the row is hidden and kept like
## the strip's own bands, and puts its selector in the panel's controls row.
##
## Every value drawn is the backend's: the stations and speeds of `speeds.get` (m/s, shown in km/h) and the line speed of `design.get`.
## The row maps them to pixels with the strip's own scale, and reads a speed between two of the engine's stations by linear
## interpolation, for the hover readout; it computes no speed. The speeds are read again after each change of the document and each
## compute; while the document is at another history position than the compute read (`stale`), the lines are drawn faint and the row
## says so, until a compute finishes.
##
## The row follows the shared station cursor ([signal EventBus.station_hovered]): it marks each shown tier at that station and reads
## their speeds. A pointer over the row moves the shared cursor and reads the station, speed and tier of the line nearest to it.

## A `speeds.get` reply was applied (or failed): what a test or the capture waits for.
signal speeds_applied()

const ROW_KEY := &"speeds"
## A line of text and a plot of one and a half lines, as tall as the strip's own curvature diagram with its text.
const ROW_LINES := 2.5
## Without computed speeds the row is one line high, with its note and the Compute button on that line (T-199).
const NO_RUN_LINES := 1.0
const TIERS: Array[String] = ["I100", "I130", "I150", "K"]
## The selector's first item: every tier.
const ALL_TIERS := ""
const KEY_NOT_COMPUTED := "speeds.not_computed"
const KEY_NO_VEHICLES := "kinematics.no_vehicles"
const NOT_FOUND_CODE := "E_NOT_FOUND"
const EMPTY_CODE := "E_EMPTY"
## The speed axis runs from 0 to the multiple of this above the fastest value shown, so no line runs along the row's top.
const AXIS_STEP_KMH := 20.0
const KMH_PER_MS := 3.6
const STALE_ALPHA := 0.35
const LINE_WIDTH_PX := 1.5
const PAD_PX := 4.0
const TEXT_GAP_PX := 12.0
const MARK_RADIUS_PX := 3.0
const DASH_PX := 6.0
const HOVER_SOURCE := &"speeds"
## The row's ink, by the profile's theme names, as the strip reads them; these when the theme has none.
static var _FALLBACK_COLOURS := CoypuLook.profile()

enum Status { NONE, LOADING, NOT_COMPUTED, READY, FAILED, COMPUTING }

var _panel: ProfilePanel
var _strip: BandsStrip
var _selector: OptionButton
var _overlay: Control
var _compute_button: Button
var _request := Callable()
var _compute_request := Callable()
var _alignment_id := ""
var _tiers: Array[Dictionary] = []
var _stale := false
var _revision := -1
var _line_speed_kmh: Variant = null
var _status := Status.NONE
var _message := ""
var _generation := 0
var _applied := 0
var _selected := ALL_TIERS
var _hover_station := NAN
var _pointer_x := NAN
var _pointer_y := NAN
var _drawn: Array[Dictionary] = []
var _readout := ""


func _init() -> void:
	_request = Callable(Backend, "request")


## Adds the row to the strip of `panel` and the tier selector to its controls row. The row reads the design the panel edits.
func setup(panel: ProfilePanel) -> void:
	name = "SpeedBand"
	_panel = panel
	_strip = panel.strip()
	_build_selector(panel.tab_head())
	_overlay = _Overlay.new()
	_overlay.name = "SpeedBandOverlay"
	(_overlay as _Overlay).band = self
	_strip.add_child(_overlay)
	_compute_button = Button.new()
	_compute_button.name = "ComputeSpeeds"
	_compute_button.text = tr("Compute speeds")
	_compute_button.tooltip_text = tr("Run the shared COYPU engines on this design with the project's vehicles.")
	_compute_button.focus_mode = Control.FOCUS_ALL
	_compute_button.visible = false
	_compute_button.pressed.connect(_on_compute_pressed)
	_overlay.add_child(_compute_button)
	_strip.add_row(ROW_KEY, tr("Speeds"), tr("km/h"), ROW_LINES, _draw_row)
	_sync_height()
	_strip.draw.connect(_sync_overlay, CONNECT_DEFERRED)
	_strip.visibility_changed.connect(_sync_overlay)
	panel.edit_mode_changed.connect(_on_edit_mode_changed)
	Backend.document_changed.connect(_on_document_changed)
	EventBus.runs_changed.connect(refresh)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.station_hovered.connect(_on_station_hovered)
	_selector.visible = panel.is_editing()


## Test seams: the Callable `(method, params) -> IpcEnvelope` the reads go through, and the one `(alignment_id, job_id) -> IpcEnvelope`
## the compute goes through. An invalid Callable restores the backend.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")


func set_compute_override(override: Callable) -> void:
	_compute_request = override


func status() -> Status:
	return _status


func message() -> String:
	return _message


func is_stale() -> bool:
	return _stale


func revision() -> int:
	return _revision


func line_speed_kmh() -> Variant:
	return _line_speed_kmh


## The tiers of the last reply, each `{tier, converged, station: PackedFloat64Array, speed_ms: PackedFloat64Array}`.
func tiers() -> Array[Dictionary]:
	return _tiers


## How many replies were applied: a test waits for it to move.
func applied_serial() -> int:
	return _applied


func selector() -> OptionButton:
	return _selector


func compute_button() -> Button:
	return _compute_button


## The tier shown, or [constant ALL_TIERS].
func selected_tier() -> String:
	return _selected


## Shows one tier, or every tier with [constant ALL_TIERS]. A tier the reply does not hold shows nothing.
func select_tier(tier: String) -> void:
	_selected = tier
	_sync_selector()
	_redraw()


## The tiers drawn: the selected one, or all of them.
func shown_tiers() -> Array[Dictionary]:
	var shown: Array[Dictionary] = []
	for entry: Dictionary in _tiers:
		if _selected == ALL_TIERS or String(entry["tier"]) == _selected:
			shown.append(entry)
	return shown


## What the last draw drew, one entry per tier: `{tier, stale, colour, points: PackedVector2Array, stations: PackedFloat64Array}`,
## `points[i]` drawn for `stations[i]`.
func drawn_lines() -> Array[Dictionary]:
	return _drawn


## The readout the last draw wrote: the shared cursor's speeds, or the station, speed and tier under the pointer; "" for none.
func readout() -> String:
	return _readout


## The station of the shared cursor the row follows, or NaN.
func hover_station() -> float:
	return _hover_station


# --- data ---------------------------------------------------------------------------------------------------------------

## Coroutine. Reads the speeds of the design the panel edits (`speeds.get`) and its line speed (`design.get`) again. A reply for a
## design no longer edited, or older than one asked for since, is dropped.
func refresh() -> void:
	if _panel == null:
		return
	var id := _panel.design_id()
	_generation += 1
	var generation := _generation
	if id.is_empty():
		_clear()
		return
	if id != _alignment_id:
		_alignment_id = id
		_tiers = []
		_stale = false
		_line_speed_kmh = null
		if _status != Status.COMPUTING:
			_status = Status.LOADING
		_redraw()
	var envelope: IpcEnvelope = await _request.call("speeds.get", {"alignment_id": id})
	if not is_instance_valid(self) or generation != _generation or id != _alignment_id:
		return
	apply_speeds(envelope)
	var design: IpcEnvelope = await _request.call("design.get", {"design_id": id})
	if not is_instance_valid(self) or generation != _generation or id != _alignment_id:
		return
	if design != null and design.type == "res":
		var value: Variant = design.result.get("line_speed_kmh")
		_line_speed_kmh = float(value) if value != null else null
		_redraw()


## Takes a `speeds.get` reply: the tiers and their arrays, or why there are none.
func apply_speeds(envelope: IpcEnvelope) -> void:
	if envelope == null:
		_status = Status.FAILED
		_message = tr("The speeds could not be read.")
	elif envelope.type == "res":
		_tiers = tier_arrays(envelope.result, envelope.blobs)
		_stale = bool(envelope.result.get("stale", false))
		_revision = int(envelope.result.get("revision", -1))
		_status = Status.READY
		_message = ""
	else:
		_tiers = []
		_stale = false
		var error: Dictionary = envelope.error
		if String(error.get("code", "")) == NOT_FOUND_CODE and String(error.get("key", "")) == KEY_NOT_COMPUTED:
			if _status != Status.COMPUTING:
				_status = Status.NOT_COMPUTED
			_message = ""
		else:
			_status = Status.FAILED
			_message = tr("The speeds could not be read: %s") % Messages.of_error(error)
	_applied += 1
	_sync_selector()
	_redraw()
	speeds_applied.emit()


## The tiers of a `speeds.get` result: each tier's `count` values from its `offset` in the `station` and `speed` blobs.
static func tier_arrays(result: Dictionary, blobs: Dictionary) -> Array[Dictionary]:
	var stations: Variant = blobs.get("station", PackedFloat32Array())
	var speeds: Variant = blobs.get("speed", PackedFloat32Array())
	var out: Array[Dictionary] = []
	for summary: Variant in result.get("tiers", []):
		if not summary is Dictionary:
			continue
		var offset := int(summary.get("offset", 0))
		var count := int(summary.get("count", 0))
		if offset < 0 or count < 0 or offset + count > mini((stations as PackedFloat32Array).size(), (speeds as PackedFloat32Array).size()):
			continue
		out.append({
			"tier": String(summary.get("tier", "")),
			"converged": bool(summary.get("converged", true)),
			"station": PackedFloat64Array(Array((stations as PackedFloat32Array).slice(offset, offset + count))),
			"speed_ms": PackedFloat64Array(Array((speeds as PackedFloat32Array).slice(offset, offset + count))),
		})
	return out


## The speed at `station` on a tier's line: linear between the two stations around it, the first where two share a station (a step).
## NaN outside the line.
static func speed_at(stations: PackedFloat64Array, speeds: PackedFloat64Array, station: float) -> float:
	var n := mini(stations.size(), speeds.size())
	if n == 0 or is_nan(station) or station < stations[0] or station > stations[n - 1]:
		return NAN
	for i in range(1, n):
		if station <= stations[i]:
			var span := stations[i] - stations[i - 1]
			if span <= 0.0:
				return speeds[i - 1]
			return lerpf(speeds[i - 1], speeds[i], (station - stations[i - 1]) / span)
	return speeds[n - 1]


## The top of the speed axis in km/h: the first multiple of [constant AXIS_STEP_KMH] above the fastest of `values_kmh`.
static func axis_top_kmh(values_kmh: Array[float]) -> float:
	var most := 0.0
	for value: float in values_kmh:
		if not is_nan(value):
			most = maxf(most, value)
	return (floorf(most / AXIS_STEP_KMH + 1e-9) + 1.0) * AXIS_STEP_KMH


static func tier_colour(strip: BandsStrip, tier: String) -> Color:
	var tone := StringName("tier_" + tier)
	return _colour(strip, tone if _FALLBACK_COLOURS.has(tone) else &"ink")


func _clear() -> void:
	_alignment_id = ""
	_tiers = []
	_stale = false
	_line_speed_kmh = null
	_status = Status.NONE
	_message = ""
	_hover_station = NAN
	_redraw()


func _redraw() -> void:
	_sync_height()
	if _strip != null:
		_strip.queue_redraw()


## The row is one line high while it has no speeds to draw, and its full height when it has them.
func _sync_height() -> void:
	if _strip != null:
		_strip.set_row_lines(ROW_KEY, ROW_LINES if _status == Status.READY else NO_RUN_LINES)


# --- the selector ---------------------------------------------------------------------------------------------------------

func _build_selector(row: Control) -> void:
	_selector = OptionButton.new()
	_selector.name = "SpeedTiers"
	_selector.focus_mode = Control.FOCUS_ALL
	_selector.tooltip_text = tr("The speed tiers the Speeds band shows")
	_selector.visible = false
	_selector.item_selected.connect(_on_tier_selected)
	row.add_child(_selector)
	_sync_selector()


## The selector names every tier of the reply (all four before the first reply) and shows the one selected.
func _sync_selector() -> void:
	if _selector == null:
		return
	var names: Array[String] = []
	for entry: Dictionary in _tiers:
		names.append(String(entry["tier"]))
	if names.is_empty():
		names = TIERS.duplicate()
	if _selected != ALL_TIERS and not names.has(_selected):
		names.append(_selected)
	_selector.clear()
	_selector.add_item(tr("All tiers"), 0)
	_selector.set_item_metadata(0, ALL_TIERS)
	for i in names.size():
		_selector.add_item(tr("Tier %s") % names[i], i + 1)
		_selector.set_item_metadata(i + 1, names[i])
	_selector.select(0 if _selected == ALL_TIERS else names.find(_selected) + 1)


func _on_tier_selected(index: int) -> void:
	select_tier(String(_selector.get_item_metadata(index)))


# --- events -------------------------------------------------------------------------------------------------------------

func _on_edit_mode_changed(on: bool) -> void:
	_selector.visible = on
	if on:
		await refresh()
	else:
		_generation += 1
		_clear()


func _on_document_changed(_change: Dictionary) -> void:
	# Every commit, undo and redo moves the history position, so the speeds may have become stale (or current again after an undo).
	if not _alignment_id.is_empty():
		await refresh()


func _on_project_changed() -> void:
	_generation += 1
	_clear()


func _on_station_hovered(alignment_id: String, station: float, _source: StringName) -> void:
	if alignment_id != _alignment_id and not (alignment_id.is_empty() and is_nan(station)):
		return
	_hover_station = station
	_redraw()


## Coroutine. "Compute speeds": `kinematics.compute` of the design as a job ([method Session.compute_runs]), then the speeds are read
## again. A refusal (no vehicle to run) is said in the row.
func compute() -> void:
	if _alignment_id.is_empty() or _status == Status.COMPUTING:
		return
	var id := _alignment_id
	var previous := _status
	_status = Status.COMPUTING
	_message = ""
	_redraw()
	var envelope: IpcEnvelope
	if _compute_request.is_valid():
		envelope = await _compute_request.call(id, Session.new_job_id())
	else:
		envelope = await Session.compute_runs(id, Session.new_job_id())
	if not is_instance_valid(self) or id != _alignment_id:
		return
	if envelope == null or envelope.type != "res":
		_status = previous if previous != Status.COMPUTING else Status.NOT_COMPUTED
		_message = _compute_failure(envelope)
		_redraw()
		speeds_applied.emit()
		return
	# The runs' refresh after the compute may have read the new speeds already.
	if _status == Status.COMPUTING:
		_status = Status.LOADING
	await refresh()


func _compute_failure(envelope: IpcEnvelope) -> String:
	if envelope == null:
		return tr("Compute speeds failed.")
	if Backend.is_cancelled(envelope):
		return tr("The compute was stopped.")
	var error: Dictionary = envelope.error
	if String(error.get("code", "")) == EMPTY_CODE and String(error.get("key", "")) == KEY_NO_VEHICLES:
		return tr("No vehicle of the project can be run by the engines. Add one in Compute runs, or open a COYPU run to bring its vehicles.")
	return tr("Compute speeds failed: %s") % Messages.of_error(error)


func _on_compute_pressed() -> void:
	await compute()


## The pointer over the row at `at` (the strip's coordinates): the shared cursor moves to its station, and the readout names the line
## nearest to it. A NaN position ends it.
func pointer_at(at: Vector2) -> void:
	_pointer_x = at.x
	_pointer_y = at.y
	if is_nan(at.x) or _strip == null:
		if not _alignment_id.is_empty():
			EventBus.station_hovered.emit(_alignment_id, NAN, HOVER_SOURCE)
		_hover_station = NAN
		_redraw()
		return
	var station := station_of_x(at.x)
	_hover_station = station
	if not _alignment_id.is_empty():
		EventBus.station_hovered.emit(_alignment_id, station, HOVER_SOURCE)
	_redraw()


## The station under the strip's x, by the strip's own scale.
func station_of_x(x: float) -> float:
	var window := _strip.window()
	var x0 := _strip.x_of(window.x)
	var x1 := _strip.x_of(window.y)
	if x1 <= x0:
		return window.x
	return window.x + clampf((x - x0) / (x1 - x0), 0.0, 1.0) * (window.y - window.x)


# --- drawing --------------------------------------------------------------------------------------------------------------

## The row's drawer, called by the strip inside its own draw with the row's rectangle.
func _draw_row(strip: BandsStrip, band: Rect2) -> void:
	_drawn.clear()
	_readout = ""
	var window := strip.window()
	var left := strip.x_of(window.x)
	var right := strip.x_of(window.y)
	var font := strip.get_theme_default_font()
	var font_size := strip.get_theme_default_font_size()
	var ascent := font.get_ascent(font_size)
	var text_top := band.position.y + PAD_PX
	if _status != Status.READY:
		var note := _status_text()
		if not note.is_empty():
			var x := left + PAD_PX
			strip.draw_string(font, Vector2(x, text_top + ascent), elide(font, font_size, note, right - PAD_PX - x - (_button_rect(band.size).size.x if _wants_button() else 0.0)), HORIZONTAL_ALIGNMENT_LEFT,
				-1, font_size, _colour(strip, "no_ground"))
		return
	var shown := shown_tiers()
	var plot_top := text_top + font.get_height(font_size) + PAD_PX
	var plot_bottom := band.end.y - PAD_PX
	var values: Array[float] = []
	for entry: Dictionary in shown:
		for v: float in entry["speed_ms"]:
			values.append(v * KMH_PER_MS)
	if _line_speed_kmh != null:
		values.append(float(_line_speed_kmh))
	var top_kmh := axis_top_kmh(values)
	var y_of := func(kmh: float) -> float: return plot_bottom - clampf(kmh / top_kmh, 0.0, 1.0) * (plot_bottom - plot_top)
	var ink := _colour(strip, "ink")
	var muted := _colour(strip, "no_ground")
	var grid := _colour(strip, "grid")
	strip.draw_line(Vector2(left, plot_bottom), Vector2(right, plot_bottom), grid, 1.0)
	strip.draw_dashed_line(Vector2(left, plot_top), Vector2(right, plot_top), grid, 1.0, DASH_PX)
	# The first text line, most important first: the stale note, a failed compute, the axis top and the legend of the tiers shown. An
	# item that does not fit before the plot's right edge is left out.
	var items: Array[Array] = []
	if _stale:
		items.append([tr("Stale: compute again"), ink])
	if not _message.is_empty():
		items.append([_message, muted])
	items.append([Fmt.number(top_kmh, 0) + " km/h", muted])
	for entry: Dictionary in shown:
		var tier := String(entry["tier"])
		items.append([_sample(strip, tier) + tier if bool(entry["converged"]) else _sample(strip, tier) + tr("%s (provisional)") % tier, _faded(tier_colour(strip, tier).lerp(ink, 0.35))])
	if shown.is_empty():
		items.append([tr("No speeds for this tier."), muted])
	var x := left + PAD_PX
	for item: Array in items:
		var width := font.get_string_size(String(item[0]), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		if x + width > right - PAD_PX:
			continue
		strip.draw_string(font, Vector2(x, text_top + ascent), String(item[0]), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, item[1])
		x += width + TEXT_GAP_PX
	if _line_speed_kmh != null:
		var y := float(y_of.call(float(_line_speed_kmh)))
		strip.draw_dashed_line(Vector2(left, y), Vector2(right, y), ink, 1.0, DASH_PX)
		var line_text := tr("Line speed %s") % (Fmt.number(float(_line_speed_kmh), 0) + " km/h")
		var w := font.get_string_size(line_text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		var baseline := clampf(y - 2.0, plot_top + ascent, plot_bottom)
		_plate(strip, Rect2(right - w - PAD_PX - 2.0, baseline - ascent - 1.0, w + 4.0, font.get_height(font_size) + 2.0))
		strip.draw_string(font, Vector2(right - w - PAD_PX, baseline), line_text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, ink)
	for entry: Dictionary in shown:
		var tier := String(entry["tier"])
		var stations: PackedFloat64Array = entry["station"]
		var speeds: PackedFloat64Array = entry["speed_ms"]
		var points := PackedVector2Array()
		var kept := PackedFloat64Array()
		var n := mini(stations.size(), speeds.size())
		for i in n:
			# The point just outside each end of the window is kept, so the line reaches the plot's edge; the clip trims it.
			var inside := stations[i] >= window.x and stations[i] <= window.y
			var next_in := i + 1 < n and stations[i + 1] >= window.x and stations[i] < window.x
			var prev_in := i > 0 and stations[i - 1] <= window.y and stations[i] > window.y
			if not (inside or next_in or prev_in):
				continue
			points.append(Vector2(strip.x_of(stations[i]), float(y_of.call(speeds[i] * KMH_PER_MS))))
			kept.append(stations[i])
		var colour := _faded(tier_colour(strip, tier))
		var clipped := ProfilePanel.clip_polyline_x(points, left, right)
		if clipped.size() >= 2:
			if is_mono(strip) and not (CoypuTokens.DASH[tier_index(tier)] as Array).is_empty():
				var dash: Array = CoypuTokens.DASH[tier_index(tier)]
				strip.draw_multiline(CoypuLook.dashes(clipped, dash[0], dash[1]), colour, LINE_WIDTH_PX, true)
			else:
				strip.draw_polyline(clipped, colour, LINE_WIDTH_PX, true)
		_drawn.append({"tier": tier, "stale": _stale, "colour": colour, "points": points, "stations": kept})
	_draw_hover(strip, font, font_size, shown, y_of, Vector2(left, right), text_top + ascent)


## In black and white the tiers differ by their dashes (T-362), as the manual's [constant CoypuTokens.DASH] has them.
static func is_mono(strip: BandsStrip) -> bool:
	return tier_colour(strip, "I100").s < 0.01


static func tier_index(tier: String) -> int:
	return maxi(["I100", "I130", "I150", "K"].find(tier), 0)


## The dashes of a tier before its name in the legend, only in black and white.
static func _sample(strip: BandsStrip, tier: String) -> String:
	return ["— ", "– – ", "· · ", "– · "][tier_index(tier)] if is_mono(strip) else ""


## The shared cursor's marks and the readout: the speed of each tier shown at the cursor's station, or, with the pointer over the row,
## the station, speed and tier of the line nearest to it.
func _draw_hover(strip: BandsStrip, font: Font, font_size: int, shown: Array[Dictionary], y_of: Callable, span: Vector2, baseline: float) -> void:
	var window := strip.window()
	if is_nan(_hover_station) or _hover_station < window.x or _hover_station > window.y:
		return
	var x := strip.x_of(_hover_station)
	var parts := PackedStringArray()
	var nearest := ""
	var nearest_gap := INF
	var nearest_speed := NAN
	for entry: Dictionary in shown:
		var tier := String(entry["tier"])
		var v := speed_at(entry["station"], entry["speed_ms"], _hover_station)
		if is_nan(v):
			continue
		var y := float(y_of.call(v * KMH_PER_MS))
		strip.draw_circle(Vector2(x, y), MARK_RADIUS_PX, _faded(tier_colour(strip, tier)))
		parts.append("%s %s" % [tier, Fmt.number(maxf(v, 0.0) * KMH_PER_MS, 1)])
		if not is_nan(_pointer_y) and absf(y - _pointer_y) < nearest_gap:
			nearest_gap = absf(y - _pointer_y)
			nearest = tier
			nearest_speed = v
	if parts.is_empty():
		return
	if not nearest.is_empty():
		_readout = "%s · %s · %s" % [nearest, Fmt.station(_hover_station), Fmt.speed_kmh(nearest_speed)]
	else:
		_readout = "%s · %s km/h" % [Fmt.station(_hover_station), " · ".join(parts)]
	# The readout covers the row's first line, so it keeps the stale mark; it stays over the plot, cut short where the row is narrower.
	var shown_text := elide(font, font_size, (tr("Stale") + " · " if _stale else "") + _readout, span.y - span.x - 2.0 * PAD_PX)
	var w := font.get_string_size(shown_text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	var at := clampf(x + PAD_PX, span.x, maxf(span.y - w - PAD_PX, span.x))
	var ascent := font.get_ascent(font_size)
	_plate(strip, Rect2(at - 2.0, baseline - ascent - 1.0, w + 4.0, font.get_height(font_size) + 2.0))
	strip.draw_string(font, Vector2(at, baseline), shown_text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, _colour(strip, "ink"))


func _status_text() -> String:
	if not _message.is_empty():
		return _message
	match _status:
		Status.LOADING:
			return tr("Reading the speeds…")
		Status.NOT_COMPUTED:
			return tr("No speeds computed for this design.")
		Status.COMPUTING:
			return tr("Computing speeds: the engines are running…")
	return ""


func _wants_button() -> bool:
	if _alignment_id.is_empty():
		return false
	return _status == Status.NOT_COMPUTED or _status == Status.COMPUTING or _status == Status.FAILED or (_status == Status.READY and _stale)


## Where the compute button sits, in the row's own coordinates: in the left column under the band's name, or, in a row of one line, at
## the right end of the plot.
func _button_rect(row_size: Vector2) -> Rect2:
	var minimum := _compute_button.get_combined_minimum_size()
	var under := _strip.line_height() + PAD_PX
	if row_size.y >= under + minimum.y:
		return Rect2(Vector2(ProfilePanel.COLUMN_X_PX, under), minimum)
	return Rect2(Vector2(row_size.x - minimum.x, maxf(0.0, (row_size.y - minimum.y) * 0.5)), minimum)


## After each draw of the strip: the layer covers the row while it is shown, and the compute button shows while there are no speeds
## to draw (or while they are being computed).
func _sync_overlay() -> void:
	if _strip == null or _overlay == null:
		return
	var shown := _strip.is_visible_in_tree() and not _strip.bands().is_empty() and _strip.is_band_visible(ROW_KEY)
	var rect := _strip.band_rect(ROW_KEY) if shown else Rect2()
	_overlay.visible = rect.size.y > 0.0
	_overlay.position = rect.position
	_overlay.size = rect.size
	var button := _button_rect(rect.size)
	_compute_button.visible = _overlay.visible and _wants_button()
	_compute_button.disabled = _status == Status.COMPUTING
	_compute_button.position = button.position
	_compute_button.size = button.size


func _faded(colour: Color) -> Color:
	return Color(colour, colour.a * STALE_ALPHA) if _stale else colour


## `text`, shortened with an ellipsis to fit `width` pixels.
static func elide(font: Font, font_size: int, text: String, width: float) -> String:
	if font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x <= width:
		return text
	var keep := text.length()
	while keep > 0 and font.get_string_size(text.left(keep) + "…", HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x > width:
		keep -= 1
	return text.left(keep) + "…" if keep > 0 else ""


func _plate(strip: BandsStrip, rect: Rect2) -> void:
	strip.draw_rect(rect, Color(_colour(strip, "background"), 0.85))


## A colour of the profile's theme ([code]ProfilePanel/colors/<name>[/code]), as the strip reads its own.
static func _colour(strip: BandsStrip, name: String) -> Color:
	if strip.has_theme_color(StringName(name), &"ProfilePanel"):
		return strip.get_theme_color(StringName(name), &"ProfilePanel")
	return _FALLBACK_COLOURS[name]


## The layer over the row: it carries the compute button and reads the pointer, so a hover over the row moves the shared cursor.
class _Overlay extends Control:
	var band: SpeedBand

	func _init() -> void:
		mouse_filter = Control.MOUSE_FILTER_PASS
		visible = false

	## A motion over the row is the row's: the panel under it would end the hover line it has just moved.
	func _gui_input(event: InputEvent) -> void:
		if band != null and event is InputEventMouseMotion:
			band.pointer_at(position + (event as InputEventMouseMotion).position)
			accept_event()

	func _notification(what: int) -> void:
		if what == NOTIFICATION_MOUSE_EXIT and band != null:
			band.pointer_at(Vector2(NAN, NAN))

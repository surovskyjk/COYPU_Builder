class_name ProfilePanel
extends Control
## The Profile tab (T-137 B): the ground line under an alignment beside its rail profile, the cut and fill of
## each station, and a cursor that follows playback with a readout. It draws the result of
## [method Session.fetch_ground_profile] (the backend's `alignment.ground_profile`) and computes no geometry of its
## own; the drawing maths are static helpers, so the unit tests need no rendering.
##
## The panel fetches the whole alignment at 10 m only while it is visible, and again when the terrain, the alignments
## or the project change. It shows a window of the line centred on the cursor, at a vertical exaggeration. Cut and fill
## are shaded where their areas are positive, and the no-ground spans are hatched. A profile with no ground anywhere
## draws the rail and says so. The cursor moves when the bound [PlaybackController] does; nothing is redrawn while it
## stands still.
##
## In design edit mode (T-175, [method enter_design]) the panel shows the design being edited, its VPIs as handles ([VpiHandles]) and
## the bands under the plot ([BandsStrip]), both from `alignment.bands`; it fetches them again after each change of the design.
## Outside edit mode it behaves as before. Hovering the plot tells [signal EventBus.station_hovered] the station under the pointer, and
## a station hovered elsewhere (the track in the 3D or plan view) moves the hover line here.

signal edit_mode_changed(on: bool)

enum State { NO_ALIGNMENT, LOADING, FAILED, READY }

const SPACING_M := 10.0
## The window's width in metres for each choice of the width selector; 0 is the whole line.
const WINDOW_WIDTHS_M := [1000.0, 5000.0, 0.0]
const DEFAULT_WINDOW_INDEX := 1
## The vertical exaggerations of the selector; 0 is "Fit", which fits the data. "Fit" is the last item, so the three ratios
## keep their indices.
const EXAGGERATIONS := [1.0, 5.0, 10.0, 0.0]
const DEFAULT_EXAGGERATION_INDEX := FIT_INDEX  # the shape of the line is read first; its factor stands beside the choice (T-359)
const FIT_INDEX := 3
## The range shown is the data's range plus this share of its span on each side.
const MARGIN_FRACTION := 0.1
## A fitted range this much larger than a chosen ratio's range shows as the factor it gives, in the selector.
const OVERRIDE_SHARE := 0.05
const MIN_VERTICAL_SPAN_M := 1.0
const FIT_MIN_SPAN_M := 2.0
## The left column: the name of each row and its values. The height labels stand between it and the plot.
const COLUMN_WIDTH_PX := 172.0
const COLUMN_X_PX := 4.0
const RIGHT_MARGIN_PX := 4.0
const GAP_PX := 8.0
## The plot keeps this height above its axis; the band strip scrolls in what is left (T-199 item 14).
const PLOT_MIN_H_PX := 120.0
const STRIP_MIN_H_PX := 40.0
const AXIS_LEFT_PX := 216.0
## The row of the stations under the plot: two lines of the left column.
const AXIS_BOTTOM_PX := 40.0
const AXIS_TEXT_PX := 16.0
const ROW_GAP_PX := 6.0
const LINE_PX := 18.0
const HANDLE_PX := 8.0
const GROUND_DASH_PX := 5.0
## The formation line is drawn where it stands at least this far under the rail: nearer, the two read as one thick line.
const FORMATION_CLEAR_PX := 5.0
const UNIT_GAP_PX := 6.0
const HATCH_SPACING_PX := 8.0
const GROUND_WIDTH_PX := 2.0
const RAIL_WIDTH_PX := 3.0
const CURSOR_WIDTH_PX := 2.0
const FORMATION_DEPTH_M := 0.8
const FLAG_NO_GROUND := 1
## Flag 8 comes only with flag 1: the row has no bare ground, but a surface model covers it (T-137 Part C).
const FLAG_SURFACE_MODEL := 8
## Flag 32 (T-195): a bridge or a tunnel clears the earthworks there. The ground line stays; the row has no cut or fill.
const FLAG_STRUCTURE := 32
const SOURCE_NONE := 255
## The line widths of the structures (T-195): the deck soffit and the tunnel crown, and a pier.
const STRUCTURE_WIDTH_PX := 2.0
const PIER_WIDTH_PX := 3.0
## Row states: what [method row_states] packs into one byte per row, and the run ends [method sample_rows] keeps.
const STATE_GROUND := 1
const STATE_CUT := 2
const STATE_FILL := 4
## A polygon with less area than this, or a vertex this close to the one before it, is dropped (metres for the data, pixels for
## the drawing). At stations of about 13 000 m the drawing's float32 vertices lose slivers thinner than about 1e-4 px, and the engine
## refuses a polygon it cannot triangulate, so the pixel floor is 1e-2 px².
const AREA_MIN_DATA := 1e-6
const AREA_MIN_PIXELS := 1e-2
## A drawn polygon whose area divided by its x-extent (its mean thickness) is under this is a sliver a few millimetres thick at the
## drawing's scale, and is dropped (see [method shading_pixels]).
const THICKNESS_MIN_PIXELS := 1e-3
const EPS_DATA := 1e-9
const EPS_PIXELS := 1e-4
## The no-ground label: its padding inside a span, its gap beside one, its plate's padding and alpha, and the clearance of two labels.
const LABEL_PAD_PX := 6.0
const LABEL_GAP_PX := 6.0
const KM_LABEL_GAP_PX := 30.0
const LABEL_PLATE_PAD_PX := 3.0
const LABEL_PLATE_ALPHA := 0.85
const LABEL_CLEAR_PX := 2.0
## The metre labels are at least this many label heights apart (the step of [method _metre_step]).
const METRE_LABEL_SPACING := 1.2

const HOVER_DASH_PX := 4.0
## Where the band choice is kept (T-175): the panel's own settings file, beside the user's settings.
const BANDS_SETTINGS_PATH := "user://profile_panel.cfg"
const HOVER_SOURCE := &"profile"
const MINUS := "−"

## Theme colours of the ProfilePanel type; the light look is used when a theme lacks one.
static var _COLOURS := CoypuLook.profile()

var _controller: PlaybackController
var _has_cursor := false
var _alignment_id := ""
var _profile: Dictionary = {}
var _states := PackedByteArray()
var _error := ""
var _state := State.NO_ALIGNMENT
var _cursor := 0.0
var _drawn_cursor := INF
var _generation := 0
var _dirty := true
var _window_index := DEFAULT_WINDOW_INDEX
var _exaggeration_index := DEFAULT_EXAGGERATION_INDEX
var _alignment_start := 0.0
var _alignment_end := 0.0
var _draw_calls := 0
var _structure_lines := 0
var _drawn_texts: Array[Rect2] = []
var _drawn_strings := PackedStringArray()
var _drawn_plates: Array[Rect2] = []
var _drawn_hatches: Array[Rect2] = []  # T-264: each no-ground span's hatched rectangle, in the panel's pixels
## Bumped with each stored profile; the vertical range is memoised on it (see [method _view_vertical]).
var _profile_serial := 0
var _vertical_key: Array = []
var _vertical_memo := Vector2.ZERO
var _vertical_computes := 0
## The vertices the last drawing handed to the engine as shading (see [method shading_vertex_count]).
var _shading_vertices := 0

var _controls: HBoxContainer  # the tab's controls: in the row of the tabs, or over the plot while no shell has taken them
var _window_choice: OptionButton
var _exaggeration_choice: OptionButton
var _factor_shown := ""
var _plan_row: PlanRow
var _plan_cell: VBoxContainer
var _readout: VBoxContainer
var _station_cell: VBoxContainer
var _readout_labels := {}
var _readout_full := {}  # key -> the whole sentence of a value, its tooltip
var _plan_value: HBoxContainer  # the radius of a curve or the parameter of a transition
var _plan_word: Label  # the kind of the element, and its side
var _idealised_note: Label
var _status: Label
var _retry: Button
## The pointer over the plot (T-141): the station it is at, and the layer that draws its hover line (a child, so a hover repaints only that).
var _hovering := false
var _hover_station := 0.0
var _hover_layer: Control
var _hover_remote := false

var _backend_request := Callable()
var _design_id := ""
var _bands: Dictionary = {}
var _bands_generation := 0
var _bands_applied := 0
var _editor: VpiHandles
var _strip: BandsStrip
var _strip_scroll: ScrollContainer
var _speed_band: SpeedBand
var _bands_menu: MenuButton
var _settings_path := BANDS_SETTINGS_PATH


func _init() -> void:
	_backend_request = Callable(Backend, "request")


func _ready() -> void:
	theme_type_variation = &"ProfilePanel"
	mouse_filter = Control.MOUSE_FILTER_PASS
	clip_contents = true
	_build()
	resized.connect(_on_resized)
	visibility_changed.connect(_maybe_request)
	_refresh_alignment()
	_layout()
	_maybe_request()


## The EventBus connections live while the panel is in the tree. The shell moves the panel with reparent on a preset switch, which
## runs these two and not _ready again, so connecting in _ready would lose the events after the first switch.
func _enter_tree() -> void:
	if not EventBus.project_changed.is_connected(_on_inputs_changed):
		EventBus.project_changed.connect(_on_inputs_changed)
	if not EventBus.alignments_changed.is_connected(_on_inputs_changed):
		EventBus.alignments_changed.connect(_on_inputs_changed)
	if not EventBus.sources_changed.is_connected(_on_sources_changed):
		EventBus.sources_changed.connect(_on_sources_changed)
	if not EventBus.playback_time_changed.is_connected(_on_playback_time_changed):
		EventBus.playback_time_changed.connect(_on_playback_time_changed)
	if not EventBus.station_hovered.is_connected(_on_station_hovered):
		EventBus.station_hovered.connect(_on_station_hovered)
	if not EventBus.alignment_table_ready.is_connected(_on_table_ready):
		EventBus.alignment_table_ready.connect(_on_table_ready)
	if not Backend.document_changed.is_connected(_on_document_changed):
		Backend.document_changed.connect(_on_document_changed)


func _exit_tree() -> void:
	if EventBus.project_changed.is_connected(_on_inputs_changed):
		EventBus.project_changed.disconnect(_on_inputs_changed)
	if EventBus.alignments_changed.is_connected(_on_inputs_changed):
		EventBus.alignments_changed.disconnect(_on_inputs_changed)
	if EventBus.sources_changed.is_connected(_on_sources_changed):
		EventBus.sources_changed.disconnect(_on_sources_changed)
	if EventBus.playback_time_changed.is_connected(_on_playback_time_changed):
		EventBus.playback_time_changed.disconnect(_on_playback_time_changed)
	if EventBus.station_hovered.is_connected(_on_station_hovered):
		EventBus.station_hovered.disconnect(_on_station_hovered)
	if EventBus.alignment_table_ready.is_connected(_on_table_ready):
		EventBus.alignment_table_ready.disconnect(_on_table_ready)
	if Backend.document_changed.is_connected(_on_document_changed):
		Backend.document_changed.disconnect(_on_document_changed)


# --- binding and data -------------------------------------------------------------------------------------------

## Follows `controller`: its alignment is the one shown, and its lead station is the cursor. Null unbinds it; the panel
## then shows the first alignment of the project with the cursor at that alignment's start, and no cursor line.
func bind_playback(controller: PlaybackController) -> void:
	_controller = controller
	_has_cursor = controller != null
	_refresh_alignment()
	_maybe_request()


func alignment_id() -> String:
	return _alignment_id


func state() -> State:
	return _state


func error_text() -> String:
	return _error


## True once the profile is shown, or the fetch has failed: nothing is loading any more.
func settled() -> bool:
	return _state == State.READY or _state == State.FAILED or _state == State.NO_ALIGNMENT


## The fetched profile (as [method Session.fetch_ground_profile] returns it), or an empty dictionary.
func profile() -> Dictionary:
	return _profile


## Shows `profile` for `alignment_id` without fetching it (the fetch itself is [method _request]). Used by the tests and
## by the capture, which read the same data the panel holds.
func show_profile(data: Dictionary, alignment_id: String) -> void:
	_generation += 1
	if alignment_id != _alignment_id:
		_clear_bands()
	_alignment_id = alignment_id
	_store_profile(data)
	_error = ""
	_dirty = false
	_state = State.READY if not data.is_empty() else State.NO_ALIGNMENT
	_refresh_bounds()
	_refresh_note()
	_update_status()
	_refresh_readout()
	queue_redraw()
	if _design_id.is_empty():
		refresh_bands()


func _store_profile(data: Dictionary) -> void:
	_profile = data
	_profile_serial += 1
	_states = PackedByteArray()
	if not data.is_empty():
		_states = row_states(data["flags"], data["ground_h"], data["cut_area"], data["fill_area"])


## Sets the cursor station (the bound controller does this every frame; without one, a test or the capture does).
func set_cursor(station: float) -> void:
	_has_cursor = true
	_cursor = station
	_refresh_readout()
	queue_redraw()


func cursor_station() -> float:
	return _cursor


func has_cursor_line() -> bool:
	return _has_cursor


func set_window_index(index: int) -> void:
	_window_index = clampi(index, 0, WINDOW_WIDTHS_M.size() - 1)
	_window_choice.select(_window_index)
	_request_draw()


func window_index() -> int:
	return _window_index


func set_exaggeration_index(index: int) -> void:
	_exaggeration_index = clampi(index, 0, EXAGGERATIONS.size() - 1)
	_exaggeration_choice.select(_exaggeration_index)
	_request_draw()


func exaggeration_index() -> int:
	return _exaggeration_index


func exaggeration() -> float:
	return EXAGGERATIONS[_exaggeration_index]


func window_width_m() -> float:
	return WINDOW_WIDTHS_M[_window_index]


func window_choice() -> OptionButton:
	return _window_choice


func exaggeration_choice() -> OptionButton:
	return _exaggeration_choice


func retry_button() -> Button:
	return _retry


func status_label() -> Label:
	return _status


func idealised_note() -> Label:
	return _idealised_note


func readout_label(key: String) -> Label:
	return _readout_labels.get(key)


## A value of the left column as a sentence, "Rail 179.83 m": what its tooltip says. Also `difference` and `source`, which only the
## ground's tooltip has.
func readout_text(key: String) -> String:
	return _readout_full.get(key, "")


func plan_row() -> PlanRow:
	return _plan_row


func readout_column() -> Control:
	return _readout


## The factor the closed vertical selector shows in place of its choice: see [method factor_text]. Empty while the choice is the factor.
func factor_shown() -> String:
	return _factor_shown


## The tab's own controls, which the shell places in the row of the tabs (T-359).
func tab_head() -> Control:
	return _controls


## Leaves the list of the speed tiers out while the row has less than `room` for the controls: beside a wide card of the left column.
func fit_tab_head(room: float) -> void:
	var tiers := _speed_band.selector()
	var wanted := _controls.get_combined_minimum_size().x
	if not tiers.visible:
		wanted += tiers.get_combined_minimum_size().x + _controls.get_theme_constant(&"separation")
	var shown := is_editing() and wanted <= room
	if tiers.visible != shown:
		tiers.visible = shown


## How many times the vertical range was computed: a cursor move and the redraw after it compute it once.
func vertical_computes() -> int:
	return _vertical_computes


## The vertices of the shading the last drawing passed to the engine: the drawn rows, not the window's, bound it.
func shading_vertex_count() -> int:
	return _shading_vertices


## The vertical factor the drawing shows now: the chosen one, or the one the fitted range gives (0 when nothing is shown).
func effective_factor() -> float:
	var plot := plot_rect()
	var extent := _view_vertical()
	var window := _window_bounds()
	return factor_for_span(extent.y - extent.x, window.y - window.x, plot.size.x, plot.size.y)


## How many times [method _draw] has run: the redraws the tests and the capture count.
func draw_count() -> int:
	return _draw_calls


## The rectangles (in the panel's own coordinates) of the text the last drawing put down: the axis labels, the units and the
## no-ground labels. The tests check them against the readout column.
func drawn_texts() -> Array[Rect2]:
	return _drawn_texts


## The plates the no-ground labels sit on in the last drawing (the label's rectangle grown by the plate's padding).
func drawn_plates() -> Array[Rect2]:
	return _drawn_plates


## The hatched rectangle of each no-ground span the last draw drew (T-264), in the panel's pixels.
func drawn_hatches() -> Array[Rect2]:
	return _drawn_hatches


## The strings of [method drawn_texts], in the same order.
func drawn_strings() -> PackedStringArray:
	return _drawn_strings


## The span of the vertical range the drawing shows now, in metres.
func vertical_span_m() -> float:
	var extent := _view_vertical()
	return extent.y - extent.x


## The top of the row Plan: 0, or under the controls while they are in the panel.
func _rows_top() -> float:
	return _controls.size.y + GAP_PX if _controls.get_parent() == self else 0.0


## The drawing area in the panel's own coordinates: right of the left column and the height labels, under the row Plan, and above the
## row of the stations.
func plot_rect() -> Rect2:
	if _controls == null:
		return Rect2()
	var top := _plot_top()
	var left := AXIS_LEFT_PX
	var right := size.x - RIGHT_MARGIN_PX
	var bottom := size.y - AXIS_BOTTOM_PX - strip_height()
	return Rect2(left, top, maxf(right - left, 0.0), maxf(bottom - top, 0.0))


func _plot_top() -> float:
	return _rows_top() + (PlanRow.HEIGHT_PX if _plan_row.visible else 0.0) + ROW_GAP_PX


## Where the pointer reads a station: the plot and the row Plan over it.
func _pointer_rect() -> Rect2:
	var plot := plot_rect()
	return Rect2(plot.position.x, _rows_top(), plot.size.x, plot.end.y - _rows_top())


## The part of the drawing area over the stations `from` to `to`, in the panel's own coordinates; empty where the window shows none of them.
func stretch_rect(from: float, to: float) -> Rect2:
	var plot := plot_rect()
	if _state != State.READY or not plot.has_area():
		return Rect2()
	var left := _x_of(from, plot, _window_bounds())
	return Rect2(left, plot.position.y, _x_of(to, plot, _window_bounds()) - left, plot.size.y).intersection(plot)


## The height the bands take under the station axis: none outside edit mode.
func strip_height() -> float:
	if _strip == null or not _strip.visible or _strip.strip_height() <= 0.0:
		return 0.0
	return maxf(STRIP_MIN_H_PX, minf(_strip.strip_height(), size.y - AXIS_BOTTOM_PX - _plot_top() - PLOT_MIN_H_PX))


## What the capture records for a shot: the state, the window, the cursor and the readout at the cursor.
func summary() -> Dictionary:
	var readout := readout_at(_profile, _cursor) if _state == State.READY else {}
	var clean := {}
	for key: Variant in readout:
		var value: Variant = readout[key]
		clean[key] = null if value is float and is_nan(value) else value
	return {
		"alignment_id": _alignment_id,
		"state": int(_state),
		"cursor_station_m": _cursor,
		"window_m": window_width_m(),
		"exaggeration": exaggeration(),
		"effective_factor": effective_factor(),
		"factor_text": _factor_shown,
		"idealised_note": _idealised_note.visible,
		"readout": clean,
		"difference_text": readout_text("difference"),
		"terrain_revision": int(_profile.get("terrain_revision", -1)),
		"cut_volume_m3": _profile.get("cut_volume_m3", null),
		"fill_volume_m3": _profile.get("fill_volume_m3", null),
	}


# --- static drawing maths -----------------------------------------------------------------------------------------

## The window of `width_m` centred on `cursor`, clamped inside [start, end]. A width of 0 (or one at least as wide as the
## line) is the whole line.
## A signed length with the true minus sign: "+17.36 m", "−0.40 m".
static func signed_length_text(value: float) -> String:
	if value < 0.0:
		return "−" + Fmt.length_m(-value)
	return "+" + Fmt.length_m(value)


## A gradient in per mille to one decimal, with the true minus sign, and a dash where there is none.
static func gradient_text(permille: float) -> String:
	if is_nan(permille):
		return "—"
	return (MINUS if permille <= -0.05 else "") + Fmt.number(absf(permille), 1)


static func window_labels() -> Array[String]:
	return [TranslationServer.translate("1 km"), TranslationServer.translate("5 km"), TranslationServer.translate("Whole line")]


static func exaggeration_labels() -> Array[String]:
	return ["1×", "5×", "10×", TranslationServer.translate("Fit")]


static func window_for(cursor: float, start: float, end: float, width_m: float) -> Vector2:
	if width_m <= 0.0 or width_m >= end - start:
		return Vector2(start, end)
	var lo := clampf(cursor - width_m * 0.5, start, end - width_m)
	return Vector2(lo, lo + width_m)


## The rows that a window [lo, hi] draws: the rows inside it, plus exactly one either side, as (first, last) indices.
static func row_range(stations: PackedFloat64Array, lo: float, hi: float) -> Vector2i:
	var count := stations.size()
	if count == 0:
		return Vector2i(0, -1)
	var first := maxi(_first_at_or_after(stations, lo) - 1, 0)
	var last := mini(_first_after(stations, hi), count - 1)
	return Vector2i(first, last)


## The vertical range to show: the data's range plus [constant MARGIN_FRACTION] of its span on each side. The visible span
## of a window `window_m` wide, with the panel `plot_w` x `plot_h` pixels and a vertical exaggeration, is
## `plot_h * window_m / (exaggeration * plot_w)`. The range is that span, or the fitted span when that is larger, centred
## on the data. An exaggeration of 0 is "Fit": the fitted span alone, and at least [constant FIT_MIN_SPAN_M].
static func vertical_range(data_lo: float, data_hi: float, window_m: float, plot_w: float, plot_h: float,
		exaggeration_factor: float) -> Vector2:
	var data_span := maxf(data_hi - data_lo, 0.0)
	var fitted := data_span * (1.0 + 2.0 * MARGIN_FRACTION)
	var fixed := exaggeration_factor > 0.0
	var visible := 0.0
	if fixed and plot_w > 0.0 and window_m > 0.0:
		visible = plot_h * window_m / (exaggeration_factor * plot_w)
	var floor_m := MIN_VERTICAL_SPAN_M if fixed else FIT_MIN_SPAN_M
	var span := maxf(maxf(fitted, visible), floor_m)
	var centre := (data_lo + data_hi) * 0.5
	return Vector2(centre - span * 0.5, centre + span * 0.5)


## The exaggeration a vertical span gives the window `window_m` wide in a plot `plot_w` x `plot_h` pixels (the inverse of the
## visible span in [method vertical_range]); 0 when there is nothing to show.
static func factor_for_span(span: float, window_m: float, plot_w: float, plot_h: float) -> float:
	if span <= 0.0 or window_m <= 0.0 or plot_w <= 0.0:
		return 0.0
	return plot_h * window_m / (span * plot_w)


## The text of the vertical selector: the effective factor ("≈ 38×") when Fit is chosen (`chosen` 0), or when the range the
## data needs is more than [constant OVERRIDE_SHARE] larger than the chosen ratio gives. Empty otherwise.
static func factor_text(chosen: float, span: float, window_m: float, plot_w: float, plot_h: float) -> String:
	var factor := factor_for_span(span, window_m, plot_w, plot_h)
	if factor <= 0.0:
		return ""
	if chosen > 0.0 and factor >= chosen / (1.0 + OVERRIDE_SHARE):
		return ""
	var number := Fmt.count(roundi(factor)) if factor >= 10.0 else Fmt.number(factor, 1)
	return TranslationServer.translate("≈ %s×") % number


## The readout at `station`: the rows either side of it, interpolated linearly. The ground and the difference are NaN, and
## `has_ground` false, unless both rows have ground. The source is that of the nearer row, and `surface_model` says whether that
## row is covered by a surface model only (flag 8), which is what the ground line then reads.
static func readout_at(profile: Dictionary, station: float) -> Dictionary:
	var out := {
		"station": station, "rail_h": NAN, "ground_h": NAN, "difference": NAN, "has_ground": false,
		"cut_area": 0.0, "fill_area": 0.0, "source_name": "", "row": -1, "surface_model": false,
	}
	var stations: PackedFloat64Array = profile.get("station", PackedFloat64Array())
	var count := stations.size()
	if count == 0:
		return out
	var rail: PackedFloat64Array = profile.get("rail_h", PackedFloat64Array())
	var ground: PackedFloat64Array = profile.get("ground_h", PackedFloat64Array())
	var flags: PackedByteArray = profile.get("flags", PackedByteArray())
	var sources: PackedByteArray = profile.get("source", PackedByteArray())
	var cut: PackedFloat64Array = profile.get("cut_area", PackedFloat64Array())
	var fill: PackedFloat64Array = profile.get("fill_area", PackedFloat64Array())
	var names: Array = profile.get("source_names", [])

	var i := clampi(_row_before(stations, station), 0, count - 1)
	var j := mini(i + 1, count - 1)
	var t := 0.0
	if j > i and stations[j] > stations[i]:
		t = clampf((station - stations[i]) / (stations[j] - stations[i]), 0.0, 1.0)
	out["rail_h"] = lerpf(rail[i], rail[j], t)
	out["cut_area"] = lerpf(cut[i], cut[j], t)
	out["fill_area"] = lerpf(fill[i], fill[j], t)
	var ground_ok := not is_nan(ground[i]) and not is_nan(ground[j]) and not _flagged(flags, i) and not _flagged(flags, j)
	if ground_ok:
		out["ground_h"] = lerpf(ground[i], ground[j], t)
		out["difference"] = float(out["ground_h"]) - float(out["rail_h"])
		out["has_ground"] = true
	var nearer := i if t < 0.5 else j
	out["row"] = nearer
	out["surface_model"] = not ground_ok and _surface_flagged(flags, nearer)
	if nearer < sources.size() and sources[nearer] != SOURCE_NONE and sources[nearer] < names.size():
		out["source_name"] = String(names[sources[nearer]])
	return out


## The maximal runs of usable values (a value and no no-ground flag) among the rows `indices`, ascending, as (station, value)
## points. Rows that [method sample_rows] skipped lie inside one state, so a run continues across a skipped stretch.
static func sampled_runs(stations: PackedFloat64Array, values: PackedFloat64Array, flags: PackedByteArray,
		indices: PackedInt32Array) -> Array:
	var runs: Array = []
	var run := PackedVector2Array()
	for i in indices:
		if not is_nan(values[i]) and not _flagged(flags, i):
			run.append(Vector2(stations[i], values[i]))
		elif not run.is_empty():
			runs.append(run)
			run = PackedVector2Array()
	if not run.is_empty():
		runs.append(run)
	return runs


## The state of every row: whether its ground is usable, and whether it has cut or fill.
static func row_states(flags: PackedByteArray, ground: PackedFloat64Array, cut: PackedFloat64Array,
		fill: PackedFloat64Array) -> PackedByteArray:
	var out := PackedByteArray()
	out.resize(ground.size())
	for i in ground.size():
		var state := 0
		if not is_nan(ground[i]) and not _flagged(flags, i):
			state |= STATE_GROUND
		if i < cut.size() and cut[i] > 0.0:
			state |= STATE_CUT
		if i < fill.size() and fill[i] > 0.0:
			state |= STATE_FILL
		out[i] = state
	return out


## The rows of [first, last] where the state changes against a neighbour: the start and the end of each run.
static func run_end_rows(states: PackedByteArray, first: int, last: int) -> PackedInt32Array:
	var out := PackedInt32Array()
	var end := mini(last, states.size() - 1)
	for i in range(maxi(first, 0), end + 1):
		var starts := i > first and states[i] != states[i - 1]
		var ends := i < end and states[i] != states[i + 1]
		if starts or ends:
			out.append(i)
	return out


## The rows the lines draw between `first` and `last`, ascending: every k-th row, with k chosen so that there is about one row
## per pixel column of a plot `plot_w` wide, plus the two ends and the run ends of [method run_end_rows]. The count is at most
## `plot_w + 1` plus the run ends.
static func sample_rows(states: PackedByteArray, first: int, last: int, plot_w: float) -> PackedInt32Array:
	var out := PackedInt32Array()
	if last < first:
		return out
	var count := last - first + 1
	var stride := maxi(ceili(float(count) / maxf(plot_w, 1.0)), 1)
	var mark := PackedByteArray()
	mark.resize(count)
	for k in range(0, count, stride):
		mark[k] = 1
	mark[count - 1] = 1
	for row: int in run_end_rows(states, first, last):
		mark[row - first] = 1
	for k in count:
		if mark[k] != 0:
			out.append(first + k)
	return out


## Drops the repeated vertices of a polygon and returns it, or an empty polygon when fewer than three vertices, or an area below
## `min_area`, are left. The engine refuses a polygon with a repeated vertex or a zero area; nothing degenerate is returned here.
static func clean_polygon(points: PackedVector2Array, min_area: float, eps: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	for point: Vector2 in points:
		if out.is_empty() or point.distance_to(out[out.size() - 1]) > eps:
			out.append(point)
	while out.size() > 1 and out[out.size() - 1].distance_to(out[0]) <= eps:
		out.resize(out.size() - 1)
	if out.size() < 3:
		return PackedVector2Array()
	var twice := 0.0
	for i in out.size():
		var a := out[i]
		var b := out[(i + 1) % out.size()]
		twice += a.x * b.y - b.x * a.y
	if absf(twice) * 0.5 < min_area:
		return PackedVector2Array()
	return out


## The part of a polyline with ascending stations inside [lo, hi], clipped at the two edges (its points keep their order).
static func clip_polyline_x(points: PackedVector2Array, lo: float, hi: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	for i in range(points.size() - 1):
		var p := points[i]
		var q := points[i + 1]
		var t0 := 0.0
		var t1 := 1.0
		var dx := q.x - p.x
		if absf(dx) < 1e-12:
			if p.x < lo or p.x > hi:
				continue
		else:
			var ta := (lo - p.x) / dx
			var tb := (hi - p.x) / dx
			t0 = maxf(0.0, minf(ta, tb))
			t1 = minf(1.0, maxf(ta, tb))
			if t0 > t1:
				continue
		var a := p.lerp(q, t0)
		var b := p.lerp(q, t1)
		if out.is_empty() or out[out.size() - 1].distance_to(a) > EPS_DATA:
			out.append(a)
		out.append(b)
	return out


## A polygon clipped to the stations [lo, hi] (Sutherland-Hodgman on the two vertical edges).
static func clip_polygon_x(polygon: PackedVector2Array, lo: float, hi: float) -> PackedVector2Array:
	return _clip_half_plane(_clip_half_plane(polygon, lo, true), hi, false)


static func _clip_half_plane(polygon: PackedVector2Array, edge: float, keep_above: bool) -> PackedVector2Array:
	var out := PackedVector2Array()
	var count := polygon.size()
	for i in count:
		var p := polygon[i]
		var q := polygon[(i + 1) % count]
		var p_in := (p.x >= edge) if keep_above else (p.x <= edge)
		var q_in := (q.x >= edge) if keep_above else (q.x <= edge)
		if p_in:
			out.append(p)
		if p_in != q_in:
			var t := (edge - p.x) / (q.x - p.x)
			out.append(Vector2(edge, lerpf(p.y, q.y, t)))
	return out


## One polygon per maximal run of the rows `indices` (ascending) where the ground is on the cut side of the formation (`cut`) or
## the fill side, between the ground and the formation `rail - depth`. Consecutive indices are joined by a straight segment, so
## the rows may be a sample of the window (see [method sample_rows]). A run is cut where the ground crosses the formation, so the
## polygon's edges are the ground and the formation between the crossings. Degenerate runs are dropped. A row without bare ground,
## or one a bridge or a tunnel clears (flag 32, T-195), ends a run: it has no earthworks to shade.
static func band_runs(stations: PackedFloat64Array, ground: PackedFloat64Array, flags: PackedByteArray,
		rail: PackedFloat64Array, depth: float, indices: PackedInt32Array, cut: bool) -> Array:
	var polygons: Array = []
	for span: Array in _band_spans(stations, ground, flags, rail, depth, indices, cut):
		var top: PackedVector2Array = span[0]
		var bottom: PackedVector2Array = span[1]
		var ring := top.duplicate()
		for k in range(bottom.size() - 1, -1, -1):
			ring.append(bottom[k])
		var clean := clean_polygon(ring, AREA_MIN_DATA, EPS_DATA)
		if not clean.is_empty():
			polygons.append(clean)
	return polygons


## The [top, bottom] point lists of each run of [band_runs]: the ground (or the formation, on the fill side) and the formation,
## at the crossings and the rows of the run.
static func _band_spans(stations: PackedFloat64Array, ground: PackedFloat64Array, flags: PackedByteArray,
		rail: PackedFloat64Array, depth: float, indices: PackedInt32Array, cut: bool) -> Array:
	var spans: Array = []
	var top := PackedVector2Array()
	var bottom := PackedVector2Array()
	var side := 1.0 if cut else -1.0
	for k in maxi(indices.size() - 1, 0):
		var i := indices[k]
		var i1 := indices[k + 1]
		var s0 := stations[i]
		var s1 := stations[i1]
		var g0 := ground[i]
		var g1 := ground[i1]
		var f0 := rail[i] - depth
		var f1 := rail[i1] - depth
		var cleared := structure_flagged(flags, i) or structure_flagged(flags, i1)
		if is_nan(g0) or is_nan(g1) or _flagged(flags, i) or _flagged(flags, i1) or cleared:
			if top.size() >= 2:
				spans.append([top, bottom])
			top = PackedVector2Array()
			bottom = PackedVector2Array()
			continue
		var e0 := (g0 - f0) * side
		var e1 := (g1 - f1) * side
		if e0 > 0.0 and e1 > 0.0:
			if top.is_empty():
				top.append(Vector2(s0, g0))
				bottom.append(Vector2(s0, f0))
			top.append(Vector2(s1, g1))
			bottom.append(Vector2(s1, f1))
		elif e0 > 0.0 or e1 > 0.0:
			var t := e0 / (e0 - e1)
			var sc := lerpf(s0, s1, t)
			var hc := lerpf(f0, f1, t)
			if e0 > 0.0:
				if top.is_empty():
					top.append(Vector2(s0, g0))
					bottom.append(Vector2(s0, f0))
				top.append(Vector2(sc, hc))
				bottom.append(Vector2(sc, hc))
				spans.append([top, bottom])
				top = PackedVector2Array()
				bottom = PackedVector2Array()
			else:
				top = PackedVector2Array([Vector2(sc, hc), Vector2(s1, g1)])
				bottom = PackedVector2Array([Vector2(sc, hc), Vector2(s1, f1)])
		else:
			if top.size() >= 2:
				spans.append([top, bottom])
			top = PackedVector2Array()
			bottom = PackedVector2Array()
	if top.size() >= 2:
		spans.append([top, bottom])
	return spans


## Hatching lines for a rectangle, at 45 degrees, `spacing` pixels apart: pairs of points, each pair one line, clipped
## to the rectangle.
static func hatch_segments(rect: Rect2, spacing: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	if rect.size.x <= 0.0 or rect.size.y <= 0.0 or spacing <= 0.0:
		return out
	var x0 := rect.position.x
	var x1 := rect.end.x
	var y0 := rect.position.y
	var y1 := rect.end.y
	var c := x0 - y1
	while c <= x1 - y0:
		var ya := maxf(y0, x0 - c)
		var yb := minf(y1, x1 - c)
		if yb >= ya:
			out.append(Vector2(ya + c, ya))
			out.append(Vector2(yb + c, yb))
		c += spacing
	return out


## The stations a no-ground span hatches between: the valid station before its first flagged row and the one after its last.
static func hatch_bounds(stations: PackedFloat64Array, span_from: float, span_to: float) -> Vector2:
	var count := stations.size()
	if count == 0:
		return Vector2(span_from, span_to)
	var first := _row_before(stations, span_from)
	var last := _row_before(stations, span_to)
	var before := maxi(first - 1, 0)
	var after := mini(last + 1, count - 1)
	return Vector2(stations[before], stations[after])


## The multiples of `step` between `lo` and `hi`, ascending; empty for a step of zero.
static func ticks_at(lo: float, hi: float, step: float) -> PackedFloat64Array:
	var ticks := PackedFloat64Array()
	if not (step > 0.0) or not (hi > lo) or is_inf(hi - lo):
		return ticks
	var first: float = ceilf(lo / step - 1e-9)
	var k := 0
	while (first + k) * step <= hi + step * 1e-9:
		ticks.append((first + k) * step)
		k += 1
	return ticks


## The finest round step (one of `factors` times a power of ten) whose ticks are at least `min_px` apart, when `lo` to `hi` spans
## `px` pixels. Zero when the range or the pixels are empty.
static func spaced_step(lo: float, hi: float, px: float, min_px: float, factors: Array) -> float:
	var span := hi - lo
	if not (span > 0.0) or is_inf(span) or not (px > 0.0) or not (min_px > 0.0):
		return 0.0
	var magnitude: float = pow(10.0, floorf(log(span * min_px / px) / log(10.0)) - 1.0)
	for _order in 12:
		for factor: float in factors:
			var step: float = factor * magnitude
			if step / span * px >= min_px:
				return step
		magnitude *= 10.0
	return 0.0


## The decimals a tick label needs at a tick step: none for 20 or 25, one for 0.5 or 2.5, two for 0.05. Up to six.
static func tick_decimals(step: float) -> int:
	if not (step > 0.0):
		return 0
	var decimals := 0
	while decimals < 6 and absf(step * pow(10.0, decimals) - roundf(step * pow(10.0, decimals))) > 1e-9:
		decimals += 1
	return decimals


## Decimals of the km labels: 3 at a 1 km window, 2 at about 5 km, 1 for a wider one.
static func km_decimals(window_m: float) -> int:
	if window_m <= 0.0 or window_m > 7000.0:
		return 1
	if window_m <= 1500.0:
		return 3
	return 2


## Whether the alignment `alignment_id` is marked idealised in `entries` (the `AlignmentSummary` dictionaries).
static func is_idealised(entries: Array, alignment_id: String) -> bool:
	for entry: Variant in entries:
		if entry is Dictionary and String((entry as Dictionary).get("alignment_id", "")) == alignment_id:
			return bool((entry as Dictionary).get("profile_idealised", false))
	return false


static func _row_before(stations: PackedFloat64Array, station: float) -> int:
	var lo := 0
	var hi := stations.size() - 1
	while lo < hi:
		var mid := (lo + hi + 1) >> 1
		if stations[mid] <= station:
			lo = mid
		else:
			hi = mid - 1
	return lo


## The first row whose station is at least `station` (the row count when there is none).
static func _first_at_or_after(stations: PackedFloat64Array, station: float) -> int:
	var lo := 0
	var hi := stations.size()
	while lo < hi:
		var mid := (lo + hi) >> 1
		if stations[mid] < station:
			lo = mid + 1
		else:
			hi = mid
	return lo


## The first row whose station is above `station` (the row count when there is none).
static func _first_after(stations: PackedFloat64Array, station: float) -> int:
	var lo := 0
	var hi := stations.size()
	while lo < hi:
		var mid := (lo + hi) >> 1
		if stations[mid] <= station:
			lo = mid + 1
		else:
			hi = mid
	return lo


static func _flagged(flags: PackedByteArray, index: int) -> bool:
	return index < flags.size() and (flags[index] & FLAG_NO_GROUND) != 0


## Whether a bridge or a tunnel clears the earthworks at row `index` (flag 32, T-195).
static func structure_flagged(flags: PackedByteArray, index: int) -> bool:
	return index < flags.size() and (flags[index] & FLAG_STRUCTURE) != 0


static func _surface_flagged(flags: PackedByteArray, index: int) -> bool:
	return index < flags.size() and (flags[index] & FLAG_SURFACE_MODEL) != 0


# --- building -----------------------------------------------------------------------------------------------------

func _build() -> void:
	_controls = HBoxContainer.new()
	_controls.name = "ProfileControls"
	_controls.add_theme_constant_override(&"separation", 6)
	add_child(_controls)

	_window_choice = OptionButton.new()
	_window_choice.name = "Window"
	_window_choice.fit_to_longest_item = false
	_window_choice.focus_mode = Control.FOCUS_ALL
	_window_choice.tooltip_text = tr("Window width")
	for i in window_labels().size():
		_window_choice.add_item(window_labels()[i], i)
	_window_choice.select(_window_index)
	_window_choice.item_selected.connect(_on_window_selected)
	_controls.add_child(_window_choice)

	_exaggeration_choice = OptionButton.new()
	_exaggeration_choice.name = "Exaggeration"
	_exaggeration_choice.fit_to_longest_item = false
	_exaggeration_choice.focus_mode = Control.FOCUS_ALL
	_exaggeration_choice.tooltip_text = tr("Vertical exaggeration")
	for i in exaggeration_labels().size():
		_exaggeration_choice.add_item(exaggeration_labels()[i], i)
	_exaggeration_choice.select(_exaggeration_index)
	_exaggeration_choice.item_selected.connect(_on_exaggeration_selected)
	_controls.add_child(_exaggeration_choice)

	_controls.minimum_size_changed.connect(_on_controls_minimum_changed)

	_plan_row = PlanRow.new()
	_plan_row.name = "PlanRow"
	_plan_row.visible = false
	add_child(_plan_row)
	_build_column()

	_status = Label.new()
	_status.name = "Status"
	_status.mouse_filter = Control.MOUSE_FILTER_PASS
	_status.theme_type_variation = &"MutedLabel"
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	add_child(_status)
	_retry = Button.new()
	_retry.name = "Retry"
	_retry.focus_mode = Control.FOCUS_ALL
	_retry.text = tr("Retry")
	_retry.visible = false
	_retry.pressed.connect(_on_retry_pressed)
	add_child(_retry)
	# The hover line is drawn by its own layer, above the profile, so a pointer move repaints the line and not the ground.
	_hover_layer = _HoverLayer.new()
	_hover_layer.name = "Hover"
	_hover_layer.panel = self
	add_child(_hover_layer)
	_build_edit()


## The left column: a cell beside each row of the drawing, with its name and its values.
func _build_column() -> void:
	_plan_cell = _add_cell("PlanCell", tr("Plan", "row of the profile"))
	var plan := _add_value(_plan_cell, "plan", "R", null, "m")
	_plan_value = plan
	_plan_word = Label.new()
	_plan_word.theme_type_variation = &"RowName"
	_plan_word.clip_text = true
	_plan_word.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_plan_cell.add_child(_plan_word)
	_plan_cell.visible = false
	_readout = _add_cell("Readout", tr("Rail and ground [m a.s.l.]"))
	_add_value(_readout, "rail", tr("Rail"), _Mark.new(&"rail", _Mark.Kind.LINE), "")
	_add_value(_readout, "ground", tr("Ground"), _Mark.new(&"ground", _Mark.Kind.DASHED), "")
	_add_value(_readout, "gradient", "s", null, "‰")
	_add_value(_readout, "cut", tr("Cut", "area of a section"), _Mark.new(&"cut", _Mark.Kind.AREA), "m²")
	_add_value(_readout, "fill", tr("Fill"), _Mark.new(&"fill", _Mark.Kind.AREA), "m²")
	_station_cell = _add_cell("StationCell", tr("Stationing [km]"))
	_add_value(_station_cell, "station", "km", null, tr("pointer"))
	_idealised_note = Label.new()
	_idealised_note.name = "IdealisedNote"
	_idealised_note.theme_type_variation = &"HintLabel"
	_idealised_note.clip_text = true
	_idealised_note.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_idealised_note.mouse_filter = Control.MOUSE_FILTER_PASS
	_idealised_note.text = tr("Vertical profile is idealised in this dataset")
	_idealised_note.tooltip_text = _idealised_note.text
	_idealised_note.visible = false
	add_child(_idealised_note)


func _add_cell(node_name: String, title: String) -> VBoxContainer:
	var cell := VBoxContainer.new()
	cell.name = node_name
	cell.add_theme_constant_override(&"separation", 0)
	cell.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(cell)
	var heading := Label.new()
	heading.theme_type_variation = &"RowHeading"
	heading.custom_minimum_size.y = LINE_PX
	# A name too long for the column ends in an ellipsis, and its tooltip has all of it.
	heading.clip_text = true
	heading.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	heading.mouse_filter = Control.MOUSE_FILTER_PASS
	heading.text = title
	heading.tooltip_text = title
	cell.add_child(heading)
	return cell


## A line of a cell: how it is drawn, its name, its value in strong type and its unit. A name without a mark is a symbol, in italics.
func _add_value(cell: VBoxContainer, key: String, title: String, mark: Control, unit: String) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.name = key.capitalize()
	row.custom_minimum_size.y = LINE_PX
	row.add_theme_constant_override(&"separation", 5)
	row.mouse_filter = Control.MOUSE_FILTER_PASS
	cell.add_child(row)
	if mark != null:
		row.add_child(mark)
	var parts: Array[Label] = []
	for text: String in [title, "—", unit]:
		var label := Label.new()
		label.text = text
		label.mouse_filter = Control.MOUSE_FILTER_IGNORE
		row.add_child(label)
		parts.append(label)
	parts[0].theme_type_variation = &"RowName" if mark != null else &"RowSymbol"
	parts[1].theme_type_variation = &"RowValue"
	parts[2].theme_type_variation = &"RowUnit"
	_readout_labels[key] = parts[1]
	return row


func _notification(what: int) -> void:
	if what == NOTIFICATION_MOUSE_EXIT:
		pointer_leave()


func _on_controls_minimum_changed() -> void:
	call_deferred(&"_layout")


func _colour(item: String) -> Color:
	var name := StringName(item)
	if has_theme_color(name, &"ProfilePanel"):
		return get_theme_color(name, &"ProfilePanel")
	return _COLOURS[item]


func _layout() -> void:
	if not is_node_ready():
		return
	_hover_layer.size = size
	# In the panel itself the controls stand over the plot; the shell takes them into the row of the tabs.
	if _controls.get_parent() == self:
		_controls.size = _controls.get_combined_minimum_size()
		_controls.position = Vector2(maxf(size.x - RIGHT_MARGIN_PX - _controls.size.x, 0.0), 0.0)
	_plan_row.visible = _strip.is_band_visible(BandsStrip.PLAN_ROW) and not _bands.is_empty() and _state == State.READY
	_plan_cell.visible = _plan_row.visible
	_plan_row.position = Vector2(0.0, _rows_top())
	_plan_row.size = Vector2(size.x, PlanRow.HEIGHT_PX)
	_plan_cell.position = Vector2(COLUMN_X_PX, _rows_top())
	_readout.position = Vector2(COLUMN_X_PX, _plot_top() - ROW_GAP_PX + 1.0)
	_station_cell.position = Vector2(COLUMN_X_PX, plot_rect().end.y + 1.0)
	for cell: Control in [_plan_cell, _readout, _station_cell]:
		cell.size = Vector2(COLUMN_WIDTH_PX, 0.0)
	_idealised_note.position = Vector2(AXIS_LEFT_PX, plot_rect().end.y + AXIS_BOTTOM_PX * 0.5)
	_idealised_note.size = Vector2(plot_rect().size.x, AXIS_BOTTOM_PX * 0.5)
	var plot := plot_rect()
	var status_min := _status.get_combined_minimum_size()
	if _state == State.READY:
		# What the drawing cannot show stands under it, so it covers no line; the note of an idealised profile shares the line.
		var share := 0.5 if _idealised_note.visible and _status.visible else 1.0
		_idealised_note.size.x = plot.size.x * share - (GAP_PX if share < 1.0 else 0.0)
		_status.position = Vector2(plot.position.x + plot.size.x * (1.0 - share), _idealised_note.position.y)
		_status.size = Vector2(plot.size.x * share, _idealised_note.size.y)
	else:
		_status.position = plot.position + Vector2(0.0, plot.size.y * 0.5 - status_min.y)
		_status.size = Vector2(plot.size.x, status_min.y)
	_retry.position = _status.position + Vector2((_status.size.x - _retry.get_combined_minimum_size().x) * 0.5, _status.size.y + 6.0)
	_retry.size = _retry.get_combined_minimum_size()
	_layout_edit()
	_refresh_factor()
	queue_redraw()


func _on_resized() -> void:
	_layout()


# --- fetching -----------------------------------------------------------------------------------------------------

## A project, alignment or terrain change: whatever was fetched before may be for an input that no longer holds, so a fetch in
## flight is discarded when it returns (the generation changes), and the next one starts from the new inputs.
func _on_inputs_changed() -> void:
	_generation += 1
	_dirty = true
	_refresh_alignment()
	_refresh_note()
	_maybe_request()


func _on_sources_changed(kind: String) -> void:
	if kind == "terrain":
		_on_inputs_changed()


## The gradient in the left column is the table's.
func _on_table_ready(alignment_id: String) -> void:
	if alignment_id == _alignment_id:
		_refresh_readout()


func _on_window_selected(index: int) -> void:
	set_window_index(index)


func _on_exaggeration_selected(index: int) -> void:
	set_exaggeration_index(index)


func _on_retry_pressed() -> void:
	_dirty = true
	_maybe_request()


## The alignment the panel shows: the bound playback's, else the project's first.
func _refresh_alignment() -> void:
	var id := _design_id
	if id.is_empty() and _controller != null and is_instance_valid(_controller):
		id = _controller.alignment_id()
	if id.is_empty():
		var alignments := Session.alignments()
		if not alignments.is_empty():
			id = String(alignments[0].get("alignment_id", ""))
	if id == _alignment_id:
		return
	_generation += 1
	_alignment_id = id
	_clear_bands()
	_hovering = false
	_store_profile({})
	_dirty = true
	_state = State.NO_ALIGNMENT if id.is_empty() else State.LOADING
	_refresh_bounds()
	_refresh_note()
	_update_status()
	_refresh_readout()
	queue_redraw()


## Starts a fetch when the panel is visible and something it shows is out of date (or it has nothing to show yet).
func _maybe_request() -> void:
	if not is_inside_tree() or not is_visible_in_tree():
		return
	if _alignment_id.is_empty():
		_state = State.NO_ALIGNMENT
		_update_status()
		return
	if _dirty or (_profile.is_empty() and _state != State.LOADING):
		_request()


func _request() -> void:
	_generation += 1
	var generation := _generation
	_dirty = false
	_state = State.LOADING
	_update_status()
	var alignment := _alignment_id
	var fetched: Dictionary = await Session.fetch_ground_profile(alignment, SPACING_M)
	# A result is kept only while its inputs are the panel's: the project closed, or the alignment changed, while it ran.
	if not is_instance_valid(self) or generation != _generation or alignment != _alignment_id:
		return
	if fetched.is_empty():
		_store_profile({})
		_error = Session.ground_profile_error()
		_state = State.FAILED
	else:
		_store_profile(fetched)
		_error = ""
		_state = State.READY
		if _design_id.is_empty():
			refresh_bands()
	_refresh_bounds()
	_refresh_note()
	_update_status()
	_refresh_readout()
	queue_redraw()


# --- state, readout and cursor ----------------------------------------------------------------------------------

func _refresh_bounds() -> void:
	_alignment_start = 0.0
	_alignment_end = 0.0
	for entry: Variant in Session.alignments():
		if entry is Dictionary and String((entry as Dictionary).get("alignment_id", "")) == _alignment_id:
			_alignment_start = float((entry as Dictionary).get("station_start", 0.0))
			_alignment_end = float((entry as Dictionary).get("station_end", 0.0))
	if _state == State.READY and not _profile.is_empty():
		_alignment_start = float(_profile.get("station_start", _alignment_start))
		_alignment_end = float(_profile.get("station_end", _alignment_end))
	if not _has_cursor:
		_cursor = _alignment_start


func _refresh_note() -> void:
	if _idealised_note != null:
		_idealised_note.visible = is_idealised(Session.alignments(), _alignment_id)


func _update_status() -> void:
	if _status == null:
		return
	var text := ""
	match _state:
		State.NO_ALIGNMENT:
			text = tr("Import an alignment to see its ground profile")
		State.LOADING:
			text = tr("Loading the ground profile…")
		State.FAILED:
			text = tr("The ground profile could not be computed") if _error.is_empty() else tr("%s\n%s") % [tr("The ground profile could not be computed"), _error]
		State.READY:
			text = _no_bare_ground_text()
	_status.text = text
	_status.tooltip_text = text
	# Under the drawing it is one line, which ends in an ellipsis where it is too long; in an empty panel it is a paragraph.
	var under := _state == State.READY
	_status.theme_type_variation = &"HintLabel" if under else &"MutedLabel"
	_status.autowrap_mode = TextServer.AUTOWRAP_OFF if under else TextServer.AUTOWRAP_WORD_SMART
	_status.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS if under else TextServer.OVERRUN_NO_TRIMMING
	_status.clip_text = under
	_status.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT if under else HORIZONTAL_ALIGNMENT_CENTER
	_status.visible = not text.is_empty()
	_retry.visible = _state == State.FAILED
	_layout()


## The status of a line with no bare ground in any row: the surface model's name when a surface model covers a row, else the
## "no terrain" message. Empty when some row has bare ground.
func _no_bare_ground_text() -> String:
	var flags: PackedByteArray = _profile.get("flags", PackedByteArray())
	if flags.is_empty():
		return ""
	var surface_row := -1
	for i in flags.size():
		if (flags[i] & FLAG_NO_GROUND) == 0:
			return ""
		if surface_row < 0 and (flags[i] & FLAG_SURFACE_MODEL) != 0:
			surface_row = i
	if surface_row < 0:
		return tr("No terrain covers this alignment — import terrain to see the ground")
	return tr("Only a surface model covers this alignment (%s) — import bare-ground terrain for cut and fill") % _source_name_at(surface_row)


## The name of the source of one row, or the fallback when the row names none.
func _source_name_at(row: int) -> String:
	var sources: PackedByteArray = _profile.get("source", PackedByteArray())
	var names: Array = _profile.get("source_names", [])
	if row < sources.size() and sources[row] != SOURCE_NONE and sources[row] < names.size():
		return String(names[sources[row]])
	return tr("surface model")


## True when every row is flagged as having no ground, whatever else it carries: the hatching then covers the whole line, so
## it is not drawn (the line is one span).
func _every_row_flagged() -> bool:
	var flags: PackedByteArray = _profile.get("flags", PackedByteArray())
	if flags.is_empty():
		return false
	for flag: int in flags:
		if (flag & FLAG_NO_GROUND) == 0:
			return false
	return true


## The station the readout shows: the pointer's while it hovers the plot, else the cursor's.
func _shown_station() -> float:
	return _hover_station if _hovering else _cursor


func _refresh_readout() -> void:
	if _readout_labels.is_empty():
		return
	var shown := _shown_station()
	_set_readout("station", Fmt.number(shown / 1000.0, 3), Fmt.station(shown) + (tr(" (pointer)") if _hovering else ""))
	(_readout_labels["station"].get_parent().get_child(2) as Label).visible = _hovering
	_refresh_plan(shown)
	if _alignment_id.is_empty():
		_set_readout("station", "—", "—")
	if _state != State.READY:
		(_readout_labels["ground"].get_parent().get_child(3) as Label).text = ""
		for key: String in ["rail", "ground", "difference", "gradient", "cut", "fill", "source"]:
			_set_readout(key, "—", "—")
		_refresh_factor()
		return
	var readout := readout_at(_profile, shown)
	var rail := Fmt.number(float(readout["rail_h"]), 2)
	_set_readout("rail", rail, tr("Rail %s m") % rail)
	var no_ground := ""
	var no_difference := tr("Ground − rail —")
	if bool(readout["has_ground"]):
		var ground := Fmt.number(float(readout["ground_h"]), 2)
		_set_readout("ground", ground, tr("Ground %s m") % ground)
		_set_readout("difference", "", tr("Ground − rail %s") % ProfilePanel.signed_length_text(float(readout["difference"])))
	elif bool(readout["surface_model"]):
		# The source line names the surface model, as it names every row's source.
		_set_readout("ground", "—", tr("Ground surface model only"))
		no_ground = tr("surface only", "ground")
		_set_readout("difference", "", no_difference)
	else:
		_set_readout("ground", "—", tr("Ground no ground data"))
		no_ground = tr("no data", "ground")
		_set_readout("difference", "", no_difference)
	(_readout_labels["ground"].get_parent().get_child(3) as Label).text = no_ground
	var gradient := _gradient_at(shown)
	var gradient_text := ProfilePanel.gradient_text(gradient)
	_set_readout("gradient", gradient_text, tr("Gradient %s ‰") % gradient_text)
	# A row with no bare ground has no cut or fill to report, so its areas read "—", not 0.0 m², and neither has a row a bridge or a
	# tunnel clears (T-195).
	if _flagged(_profile["flags"], int(readout["row"])) or structure_flagged(_profile["flags"], int(readout["row"])):
		_set_readout("cut", "—", tr("Cut —"))
		_set_readout("fill", "—", tr("Fill —"))
	else:
		var cut := Fmt.number(float(readout["cut_area"]), 1)
		var fill := Fmt.number(float(readout["fill_area"]), 1)
		_set_readout("cut", cut, tr("Cut %s m²") % cut)
		_set_readout("fill", fill, tr("Fill %s m²") % fill)
	var source := String(readout["source_name"])
	_set_readout("source", "", tr("Source %s") % (source if not source.is_empty() else tr("none", "status value")))
	(_readout_labels["ground"].get_parent() as Control).tooltip_text = "\n".join([readout_text("ground"), readout_text("difference"), readout_text("source")])
	tooltip_text = tr("Terrain revision %s") % Fmt.count(int(_profile.get("terrain_revision", -1)))
	_refresh_factor()


## The element of the plan at `station`: R and the side of a curve, A and the side of a transition, or the word for a straight.
func _refresh_plan(station: float) -> void:
	var row := PlanRow.element_at(_bands.get("horizontal", []), station)
	var kind := String(row.get("kind", ""))
	var right := String(row.get("direction", "")) == "right"
	var value: Variant = row.get("radius") if kind == "arc" else row.get("a")
	var word := "—"
	match kind:
		"line":
			word = tr("Straight", "element of the plan")
		"arc":
			word = tr("Curve to the right") if right else tr("Curve to the left")
		"":
			pass
		_:  # a clothoid, a Bloss curve or a cubic parabola
			word = tr("Transition to the right") if right else tr("Transition to the left")
	_plan_word.text = word
	_plan_value.visible = value != null
	var number := "" if value == null else Fmt.number(float(value), 0)
	var sentence := word
	if value != null and kind == "arc":
		(_plan_value.get_child(0) as Label).text = tr("R", "symbol of a radius")
		sentence = tr("%s, R %s m") % [word, number]
	elif value != null:
		(_plan_value.get_child(0) as Label).text = tr("A", "symbol of a transition")
		sentence = tr("%s, A %s m") % [word, number]
	_set_readout("plan", number, sentence)


## The gradient at `station` in per mille: of the alignment's frame table, else of the grade of the bands it lies in, else NAN. While a
## design is edited its bands are newer than the table, so a grade of theirs goes first.
func _gradient_at(station: float) -> float:
	var grade := NAN
	for row: Dictionary in _bands.get("vertical", []):
		if String(row["kind"]) == "grade" and station >= float(row["s0"]) and station <= float(row["s1"]):
			grade = float(row["grade_permille"])
	if is_editing() and not is_nan(grade):
		return grade
	var table := Session.alignment_table(_alignment_id)
	return table.sample(station).gradient * 1000.0 if table != null and table.row_count() > 0 else grade


## Sets one value of the left column and the sentence its tooltip says.
func _set_readout(key: String, text: String, sentence: String) -> void:
	_readout_full[key] = sentence
	if not _readout_labels.has(key):
		return
	var label: Label = _readout_labels[key]
	label.text = text
	(label.get_parent() as Control).tooltip_text = sentence


## The closed vertical selector reads the factor the drawing shows when that is not the choice: with Fit, or when the data's range
## overrides a ratio.
func _refresh_factor() -> void:
	if _exaggeration_choice == null:
		return
	_factor_shown = ""
	if _state == State.READY and not _profile.is_empty():
		var plot := plot_rect()
		var extent := _view_vertical()
		var window := _window_bounds()
		_factor_shown = factor_text(exaggeration(), extent.y - extent.x, window.y - window.x, plot.size.x, plot.size.y)
	var text := _exaggeration_choice.get_item_text(_exaggeration_index) if _factor_shown.is_empty() else _factor_shown
	if _exaggeration_choice.text != text:
		_exaggeration_choice.text = text
		_exaggeration_choice.custom_minimum_size.x = maxf(_exaggeration_choice.custom_minimum_size.x, _exaggeration_choice.get_combined_minimum_size().x)


## The vertical range the drawing uses now: the rows of the window, at the plot's size. It is memoised on the window, the plot, the
## exaggeration and the stored profile, so the readout's label and the redraw that follows share one computation.
func _view_vertical() -> Vector2:
	var plot := plot_rect()
	if _state != State.READY or plot.size.x <= 0.0 or plot.size.y <= 0.0:
		return Vector2.ZERO
	var window := _window_bounds()
	var key := [window, plot.size, exaggeration(), _profile_serial]
	if key != _vertical_key:
		_vertical_key = key
		_vertical_memo = _vertical_extent(window, row_range(_profile["station"], window.x, window.y), plot)
	return _vertical_memo


func _process(_delta: float) -> void:
	_follow_playback(false)


## The clock moved (T-141). While it plays, [method _process] follows it once a frame, so nothing is done here. While it stands still,
## a seek is followed at once: the readout and the cursor are current in the same call, never a frame behind.
func _on_playback_time_changed(_seconds: float) -> void:
	if _controller != null and is_instance_valid(_controller) and not _controller.is_playing():
		_follow_playback(true)


## Takes the cursor from the bound controller. The readout and the redraw follow when the cursor has moved by a pixel of the plot, or,
## with `force`, whenever it has moved at all.
func _follow_playback(force: bool) -> void:
	if not is_visible_in_tree():
		return
	if _controller != null and is_instance_valid(_controller):
		_cursor = _controller.lead_station()
	if _state != State.READY:
		return
	var moved := _cursor != _drawn_cursor if force else absf(_cursor - _drawn_cursor) >= _metres_per_pixel()
	if moved:
		_drawn_cursor = _cursor
		_refresh_readout()
		queue_redraw()


func _request_draw() -> void:
	_drawn_cursor = INF
	_refresh_readout()
	queue_redraw()


# --- the pointer (T-141) --------------------------------------------------------------------------------------------------

## Whether the pointer is over the plot, and the station under it (the readout then shows that station, with the pointer label).
func is_hovering() -> bool:
	return _hovering


func hover_station() -> float:
	return _hover_station


## A pointer at `at` (the panel's own coordinates) over the plot: the hover line and the readout follow the station under it. Outside
## the plot, or with no profile to read, the readout returns to the cursor. Nothing is fetched and the ground is not redrawn.
func pointer_hover(at: Vector2) -> void:
	if _state != State.READY or not _pointer_rect().has_point(at):
		pointer_leave()
		return
	_hovering = true
	_hover_remote = false
	_hover_station = _station_at_pixel(at)
	_refresh_readout()
	_hover_layer.queue_redraw()
	EventBus.station_hovered.emit(_alignment_id, _hover_station, HOVER_SOURCE)


func pointer_leave() -> void:
	if not _hovering:
		return
	_hovering = false
	_refresh_readout()
	_hover_layer.queue_redraw()
	if not _hover_remote:
		EventBus.station_hovered.emit(_alignment_id, NAN, HOVER_SOURCE)
	_hover_remote = false


## A station hovered somewhere else (T-175: the track in the 3D or plan view): the hover line and the readout follow it here, when it
## is on the alignment shown. A NaN station ends it.
func _on_station_hovered(alignment_id: String, station: float, source: StringName) -> void:
	if source == HOVER_SOURCE or alignment_id != _alignment_id:
		return
	if is_nan(station):
		if _hovering and _hover_remote:
			_hovering = false
			_hover_remote = false
			_refresh_readout()
			_hover_layer.queue_redraw()
		return
	if _state != State.READY:
		return
	_hovering = true
	_hover_remote = true
	_hover_station = station
	_refresh_readout()
	_hover_layer.queue_redraw()


## Whether the hover line shows a station hovered outside the panel.
func is_hover_remote() -> bool:
	return _hovering and _hover_remote


## A click on the plot (T-141): with a bound playback, the playback seeks to the station clicked, and the cursor follows the lead. With
## none, the cursor is set there, so the profile can be browsed without a run.
func pointer_click(at: Vector2) -> void:
	if _state != State.READY or not _pointer_rect().has_point(at):
		return
	var station := _station_at_pixel(at)
	if _controller != null and is_instance_valid(_controller) and _controller.is_bound():
		_controller.seek_station(station)
		_follow_playback(true)
	else:
		set_cursor(station)


func _station_at_pixel(at: Vector2) -> float:
	var plot := plot_rect()
	var window := _window_bounds()
	var share := clampf((at.x - plot.position.x) / maxf(plot.size.x, 1e-9), 0.0, 1.0)
	return window.x + share * (window.y - window.x)


func _gui_input(event: InputEvent) -> void:
	if _editor != null and _state == State.READY and _editor.handle_input(event):
		accept_event()
		if event is InputEventMouseMotion:
			pointer_hover((event as InputEventMouseMotion).position)
		return
	if event is InputEventMouseMotion:
		pointer_hover((event as InputEventMouseMotion).position)
	elif event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index == MOUSE_BUTTON_LEFT and button.pressed:
			pointer_click(button.position)
			accept_event()


## The hover line: a dashed line at the pointer's station, in the layer above the profile (see [member _hover_layer]).
func _paint_hover(canvas: CanvasItem) -> void:
	if not _hovering or _state != State.READY:
		return
	var plot := plot_rect()
	if plot.size.x <= 0.0 or plot.size.y <= 0.0:
		return
	var window := _window_bounds()
	var x := _x_of(_hover_station, plot, window)
	var bottom := plot.end.y if strip_height() <= 0.0 else size.y
	canvas.draw_dashed_line(Vector2(x, _rows_top()), Vector2(x, bottom), _colour("hover"), 1.0, HOVER_DASH_PX, true)


## The cursor: one line through the row Plan and the plot, with a handle at its top.
func _paint_cursor(canvas: CanvasItem) -> void:
	var plot := plot_rect()
	if not _has_cursor or _state != State.READY or not plot.has_area():
		return
	var x := _x_of(_cursor, plot, _window_bounds())
	if x < plot.position.x - 0.5 or x > plot.end.x + 0.5:
		return
	var top := _rows_top()
	canvas.draw_line(Vector2(x, top), Vector2(x, plot.end.y), _colour("cursor"), CURSOR_WIDTH_PX, true)
	canvas.draw_rect(Rect2(x - HANDLE_PX * 0.5, top, HANDLE_PX, HANDLE_PX), _colour("cursor"))


## How a value is drawn, before its name: a line, a dashed line or a filled area.
class _Mark extends Control:
	enum Kind { LINE, DASHED, AREA }
	var _item: StringName
	var _kind: Kind

	func _init(item: StringName, kind: Kind) -> void:
		_item = item
		_kind = kind
		custom_minimum_size = Vector2(16.0, 10.0)
		size_flags_vertical = Control.SIZE_SHRINK_CENTER
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _colour(item: StringName) -> Color:
		return get_theme_color(item, &"ProfilePanel") if has_theme_color(item, &"ProfilePanel") else ProfilePanel._COLOURS[item]

	func _draw() -> void:
		var middle := size.y * 0.5
		match _kind:
			Kind.LINE:
				draw_line(Vector2(0.0, middle), Vector2(size.x, middle), _colour(_item), ProfilePanel.RAIL_WIDTH_PX)
			Kind.DASHED:
				draw_dashed_line(Vector2(0.0, middle), Vector2(size.x, middle), _colour(_item), ProfilePanel.GROUND_WIDTH_PX, 4.0)
			Kind.AREA:
				var box := Rect2(Vector2(0.5, 0.5), size - Vector2.ONE)
				draw_rect(box, _colour(_item))
				draw_rect(box, _colour(&"axis"), false, 1.0)


## The layer that paints the hover line. It draws what [method _paint_hover] gives it, so only it is redrawn on a hover.
class _HoverLayer extends Control:
	var panel: ProfilePanel

	func _init() -> void:
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		if panel != null:
			panel._paint_cursor(self)
			panel._paint_hover(self)


## Metres of the line per pixel of the drawing: a cursor that moves less than this does not need a redraw.
func _metres_per_pixel() -> float:
	var plot := plot_rect()
	if plot.size.x <= 0.0:
		return INF
	var window := _window_bounds()
	return maxf(window.y - window.x, 1.0) / plot.size.x


func _window_bounds() -> Vector2:
	var start := _alignment_start
	var end := _alignment_end
	if _state == State.READY:
		start = float(_profile.get("station_start", start))
		end = float(_profile.get("station_end", end))
	return window_for(_cursor, start, end, window_width_m())


# --- drawing --------------------------------------------------------------------------------------------------------

func _draw() -> void:
	_draw_calls += 1
	_drawn_texts.clear()
	_drawn_strings = PackedStringArray()
	_drawn_plates.clear()
	_drawn_hatches.clear()
	_shading_vertices = 0
	_hover_layer.queue_redraw()
	if _state != State.READY or _profile.is_empty():
		return
	var plot := plot_rect()
	if plot.size.x <= 0.0 or plot.size.y <= 0.0:
		return
	var stations: PackedFloat64Array = _profile["station"]
	var rail: PackedFloat64Array = _profile["rail_h"]
	var ground: PackedFloat64Array = _profile["ground_h"]
	var flags: PackedByteArray = _profile["flags"]
	var window := _window_bounds()
	var rows := row_range(stations, window.x, window.y)
	if rows.y < rows.x:
		return
	var vertical := _view_vertical()
	var depth := float(_formation_template().get("formation_depth_m", FORMATION_DEPTH_M))
	var drawn := sample_rows(_states, rows.x, rows.y, plot.size.x)

	_draw_grid(plot, window, vertical)
	_draw_spans(plot, window, vertical, stations)
	_draw_shading(plot, window, vertical, drawn, rail, depth)
	for run: PackedVector2Array in sampled_runs(stations, ground, flags, drawn):
		_draw_dashes(run, plot, window, vertical, _colour("ground"), GROUND_WIDTH_PX)
	_draw_line(_line_points(stations, rail, 0.0, drawn), plot, window, vertical, _colour("rail"), RAIL_WIDTH_PX)
	if depth / maxf(vertical.y - vertical.x, 1e-9) * plot.size.y >= FORMATION_CLEAR_PX:
		_draw_line(_line_points(stations, rail, -depth, drawn), plot, window, vertical, _colour("formation"), 1.0)
	_draw_structures(plot, window, vertical)
	_draw_axes(plot, window, vertical)
	for y: float in [_plot_top() - ROW_GAP_PX if _plan_row.visible else -1.0, plot.end.y]:
		if y > 0.0:
			draw_line(Vector2(0.0, y), Vector2(size.x, y), _colour("grid"), 1.0)
	_sync_edit_view()


func _formation_template() -> Dictionary:
	var template: Variant = _profile.get("template", {})
	return template if template is Dictionary else {}


## The range the window's rows need: the rail, the formation and the usable ground of every row drawn, the one either side included,
## so that a line running out of the window stays inside the range too.
func _vertical_extent(window: Vector2, rows: Vector2i, plot: Rect2) -> Vector2:
	_vertical_computes += 1
	var rail: PackedFloat64Array = _profile["rail_h"]
	var ground: PackedFloat64Array = _profile["ground_h"]
	var flags: PackedByteArray = _profile["flags"]
	var depth := float(_formation_template().get("formation_depth_m", FORMATION_DEPTH_M))
	var lo := INF
	var hi := -INF
	for i in range(rows.x, rows.y + 1):
		lo = minf(lo, minf(rail[i], rail[i] - depth))
		hi = maxf(hi, maxf(rail[i], rail[i] - depth))
		if not is_nan(ground[i]) and not _flagged(flags, i):
			lo = minf(lo, ground[i])
			hi = maxf(hi, ground[i])
	if lo > hi:
		lo = 0.0
		hi = 0.0
	return vertical_range(lo, hi, window.y - window.x, plot.size.x, plot.size.y, exaggeration())


static func _x_of(station: float, plot: Rect2, window: Vector2) -> float:
	var span := maxf(window.y - window.x, 1e-9)
	return plot.position.x + (station - window.x) / span * plot.size.x


static func _y_of(height: float, plot: Rect2, vertical: Vector2) -> float:
	var span := maxf(vertical.y - vertical.x, 1e-9)
	return plot.position.y + plot.size.y * (1.0 - (height - vertical.x) / span)


static func _to_pixels(data: PackedVector2Array, plot: Rect2, window: Vector2, vertical: Vector2) -> PackedVector2Array:
	var out := PackedVector2Array()
	out.resize(data.size())
	for i in data.size():
		out[i] = Vector2(_x_of(data[i].x, plot, window), _y_of(data[i].y, plot, vertical))
	return out


## A band polygon of data as the drawing draws it: clipped to the window, in the plot's pixels, and empty when it is degenerate
## there: too little area (see [constant AREA_MIN_PIXELS]) or too thin for its length (see [constant THICKNESS_MIN_PIXELS]).
## What [method _draw_shading] hands to the engine.
static func shading_pixels(polygon: PackedVector2Array, window: Vector2, plot: Rect2, vertical: Vector2) -> PackedVector2Array:
	var clipped := clip_polygon_x(polygon, window.x, window.y)
	var pixels := clean_polygon(_to_pixels(clipped, plot, window, vertical), AREA_MIN_PIXELS, EPS_PIXELS)
	if pixels.is_empty():
		return pixels
	var lo := pixels[0].x
	var hi := pixels[0].x
	for point: Vector2 in pixels:
		lo = minf(lo, point.x)
		hi = maxf(hi, point.x)
	if polygon_area(pixels) < THICKNESS_MIN_PIXELS * (hi - lo):
		return PackedVector2Array()
	return pixels


## The area of a polygon by the shoelace formula, in its own units.
static func polygon_area(points: PackedVector2Array) -> float:
	var twice := 0.0
	for i in points.size():
		var a := points[i]
		var b := points[(i + 1) % points.size()]
		twice += a.x * b.y - b.x * a.y
	return absf(twice) * 0.5


## One polygon per run of cut and per run of fill (see [method band_runs]) over the drawn rows, clipped to the window. The cut is
## drawn first, so a fill never covers it.
func _draw_shading(plot: Rect2, window: Vector2, vertical: Vector2, drawn: PackedInt32Array, rail: PackedFloat64Array,
		depth: float) -> void:
	var stations: PackedFloat64Array = _profile["station"]
	var ground: PackedFloat64Array = _profile["ground_h"]
	var flags: PackedByteArray = _profile["flags"]
	for cut_side: bool in [true, false]:
		var colour := _colour("cut") if cut_side else _colour("fill")
		for polygon: PackedVector2Array in band_runs(stations, ground, flags, rail, depth, drawn, cut_side):
			var pixels := shading_pixels(polygon, window, plot, vertical)
			if not pixels.is_empty():
				_shading_vertices += pixels.size()
				draw_colored_polygon(pixels, colour)


## The points (station, rail height + `offset`) of the rows `indices`, ascending.
static func _line_points(stations: PackedFloat64Array, heights: PackedFloat64Array, offset: float,
		indices: PackedInt32Array) -> PackedVector2Array:
	var out := PackedVector2Array()
	out.resize(indices.size())
	for k in indices.size():
		var i := indices[k]
		out[k] = Vector2(stations[i], heights[i] + offset)
	return out


## The lines the profile draws for the structures of a ground profile (T-195, contract 5), in data units: every position is the
## backend's layout. Each is a dictionary with `item` ("soffit", "pier", "crown" or "wall"), `id` and `points` ((station, height)
## pairs): the deck soffit and the tunnel crown as polylines, each pier as the vertical from the soffit to its foundation's foot (to
## the ground when it has none), and a wall's top. A structure whose range left its track is not in the reply, so it is not drawn.
static func structure_marks(structures: Array) -> Array:
	var marks: Array = []
	for structure: Dictionary in structures:
		var id := String(structure.get("id", ""))
		for item: String in ["soffit", "crown", "wall_top"]:
			var line := PackedVector2Array()
			for point: Array in structure.get(item, []):
				line.append(Vector2(float(point[0]), float(point[1])))
			if line.size() >= 2:
				marks.append({"item": "wall" if item == "wall_top" else item, "id": id, "points": line})
		for pier: Dictionary in structure.get("piers", []):
			var station := float(pier["station"])
			var foot: Variant = pier.get("bottom_h")
			if foot == null:
				foot = pier.get("ground_h")
			if foot == null:
				continue
			marks.append({
				"item": "pier", "id": id,
				"points": PackedVector2Array([Vector2(station, float(pier["top_h"])), Vector2(station, float(foot))]),
			})
	return marks


## How many structure lines the last draw drew (T-195): what the tests check.
func drawn_structure_lines() -> int:
	return _structure_lines


## Reads again the ground profile and the bands of `alignment_id` when the panel shows it (T-195): its structures changed, and the
## backend's ground profile carries their layout.
func refresh_structures(alignment_id: String) -> void:
	Session.forget_ground_profile(alignment_id)
	if alignment_id != _alignment_id:
		return
	await _refetch_profile_quiet()
	if alignment_id == _design_id:
		await refresh_bands()


func _draw_structures(plot: Rect2, window: Vector2, vertical: Vector2) -> void:
	_structure_lines = 0
	var colour := _colour("structure")
	for mark: Dictionary in structure_marks(_profile.get("structures", [])):
		var points: PackedVector2Array = mark["points"]
		var item := String(mark["item"])
		if item == "pier":
			var station := points[0].x
			if station < window.x or station > window.y:
				continue
			var top := Vector2(_x_of(station, plot, window), _y_of(points[0].y, plot, vertical))
			var foot := Vector2(top.x, _y_of(points[1].y, plot, vertical))
			draw_line(top, foot, colour, PIER_WIDTH_PX, true)
			_structure_lines += 1
			continue
		var clipped := clip_polyline_x(points, window.x, window.y)
		if clipped.size() >= 2:
			draw_polyline(_to_pixels(clipped, plot, window, vertical), colour, STRUCTURE_WIDTH_PX, true)
			_structure_lines += 1


## Draws a polyline of (station, height) points, clipped to the window's stations, in the drawing's pixels.
func _draw_line(points: PackedVector2Array, plot: Rect2, window: Vector2, vertical: Vector2, colour: Color, width: float) -> void:
	var clipped := clip_polyline_x(points, window.x, window.y)
	if clipped.size() >= 2:
		draw_polyline(_to_pixels(clipped, plot, window, vertical), colour, width, true)


## Draws a polyline of (station, height) points as dashes that run on over its corners.
func _draw_dashes(points: PackedVector2Array, plot: Rect2, window: Vector2, vertical: Vector2, colour: Color, width: float) -> void:
	var clipped := clip_polyline_x(points, window.x, window.y)
	if clipped.size() < 2:
		return
	var dashes := dash_segments(_to_pixels(clipped, plot, window, vertical), GROUND_DASH_PX, GROUND_DASH_PX * 0.6)
	if dashes.size() >= 2:
		draw_multiline(dashes, colour, width, true)


## The dashes of a polyline, as pairs of points: `dash` long with `gap` between them, measured along the line.
static func dash_segments(points: PackedVector2Array, dash: float, gap: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	var left := dash
	var on := true
	for i in range(1, points.size()):
		var at := points[i - 1]
		var length := at.distance_to(points[i])
		while length > left:
			var next := at.move_toward(points[i], left)
			if on:
				out.append_array([at, next])
			length -= left
			at = next
			on = not on
			left = dash if on else gap
		if on and length > 0.0:
			out.append_array([at, points[i]])
		left -= length
	return out


## Spans of no ground in the window, hatched from the valid station before each to the one after it. Nothing is hatched when
## no ground exists anywhere, as then the whole line is one span.
func _draw_spans(plot: Rect2, window: Vector2, vertical: Vector2, stations: PackedFloat64Array) -> void:
	if _every_row_flagged():
		return
	var font := get_theme_default_font()
	var font_size := get_theme_default_font_size()
	var colour := _colour("no_ground")
	var placed: Array[Rect2] = []
	for span: Variant in _profile.get("no_ground_spans", []):
		var pair: Array = span
		var bounds := hatch_bounds(stations, float(pair[0]), float(pair[1]))
		if bounds.y < window.x or bounds.x > window.y:
			continue
		var left := maxf(_x_of(bounds.x, plot, window), plot.position.x)
		var right := minf(_x_of(bounds.y, plot, window), plot.end.x)
		if right <= left:
			continue
		var rect := Rect2(left, plot.position.y, right - left, plot.size.y)
		_drawn_hatches.append(rect)
		var lines := hatch_segments(rect, HATCH_SPACING_PX)
		for k in range(0, lines.size(), 2):
			draw_line(lines[k], lines[k + 1], _colour("axis"), 1.0)
		_draw_span_label(plot, rect, font, font_size, colour, placed)


## The no-ground label of a span, only over the range it hatches (T-264): the whole label when the span is wide enough for it, else the
## short one, else none (the left column says there is no data). A label that would overlap one already placed is skipped. The label sits
## on a plate of the panel's background, so the hatching does not run through it.
func _draw_span_label(_plot: Rect2, rect: Rect2, font: Font, font_size: int, colour: Color, placed: Array[Rect2]) -> void:
	var text := span_label_text(rect.size.x, func(candidate: String) -> float:
		return font.get_string_size(candidate, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x)
	if text.is_empty():
		return
	var text_width := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	var x := rect.position.x + LABEL_PAD_PX
	var baseline := rect.position.y + font_size + 4.0
	var ascent := font.get_ascent(font_size)
	var box := Rect2(x, baseline - ascent, text_width, font.get_height(font_size))
	for other: Rect2 in placed:
		if other.grow(LABEL_CLEAR_PX).intersects(box):
			return
	placed.append(box)
	var plate := _colour("background")
	draw_rect(box.grow(LABEL_PLATE_PAD_PX), Color(plate.r, plate.g, plate.b, LABEL_PLATE_ALPHA))
	_drawn_plates.append(box.grow(LABEL_PLATE_PAD_PX))
	_draw_text(font, Vector2(x, baseline), text, font_size, colour)


## The no-ground label that fits a span `span_px` wide with its padding on both sides: the whole one, else the short one, else "".
## `width_of` measures a text in pixels.
static func span_label_text(span_px: float, width_of: Callable) -> String:
	for candidate: String in [TranslationServer.translate("no ground data (e.g. water)"), TranslationServer.translate("no ground data")]:
		if span_px >= float(width_of.call(candidate)) + 2.0 * LABEL_PAD_PX:
			return candidate
	return ""


## Draws a text at its baseline and records the rectangle it covers, so the tests can check the text against the readout.
func _draw_text(font: Font, baseline: Vector2, text: String, font_size: int, colour: Color) -> void:
	var width := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	_drawn_texts.append(Rect2(baseline.x, baseline.y - font.get_ascent(font_size), width, font.get_height(font_size)))
	_drawn_strings.append(text)
	draw_string(font, baseline, text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, colour)


## The step of the km ticks of the window, in km: the finest round step whose labels keep [constant KM_LABEL_GAP_PX] between them,
## measured with the widest label the window's decimals give.
func _km_step(window: Vector2, plot: Rect2) -> float:
	var sample := "13." + "0".repeat(km_decimals(window.y - window.x))
	var width := get_theme_default_font().get_string_size(sample, HORIZONTAL_ALIGNMENT_LEFT, -1, CoypuTokens.SIZE_NOTE).x
	return spaced_step(window.x / 1000.0, window.y / 1000.0, plot.size.x, width + KM_LABEL_GAP_PX, [1.0, 2.0, 5.0])


## The step of the metre ticks, in metres: the finest of 1, 2, 2.5 or 5 times a power of ten whose labels are at least 1.2 label
## heights apart. At the 5 km window and 10x in a 150 px plot this gives 20 m or 25 m.
func _metre_step(vertical: Vector2, plot: Rect2) -> float:
	var line := get_theme_default_font().get_height(CoypuTokens.SIZE_NOTE)
	return spaced_step(vertical.x, vertical.y, plot.size.y, line * METRE_LABEL_SPACING, [1.0, 2.0, 2.5, 5.0])


func _draw_grid(plot: Rect2, window: Vector2, vertical: Vector2) -> void:
	var colour := _colour("grid")
	for km: float in ticks_at(window.x / 1000.0, window.y / 1000.0, _km_step(window, plot)):
		var x := _x_of(km * 1000.0, plot, window)
		draw_line(Vector2(x, plot.position.y), Vector2(x, plot.end.y), colour, 1.0)
	for value: float in ticks_at(vertical.x, vertical.y, _metre_step(vertical, plot)):
		var y := _y_of(value, plot, vertical)
		draw_line(Vector2(plot.position.x, y), Vector2(plot.end.x, y), colour, 1.0)


func _draw_axes(plot: Rect2, window: Vector2, vertical: Vector2) -> void:
	var font := get_theme_default_font()
	var font_size := CoypuTokens.SIZE_NOTE
	var text_colour := _colour("label")
	# Each axis has the decimals its tick step needs.
	var km_step := _km_step(window, plot)
	var km_digits := tick_decimals(km_step)
	# A km label is centred on its tick, so the spacing of the step keeps the labels apart. One that would leave the plot is left out
	# (its grid line stays); none is moved, since a moved label could land on its neighbour. The left column names both axes' units.
	for km: float in ticks_at(window.x / 1000.0, window.y / 1000.0, km_step):
		var x := _x_of(km * 1000.0, plot, window)
		var label := Fmt.number(km, km_digits)
		var width := font.get_string_size(label, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		var left := x - width * 0.5
		if left < plot.position.x or left + width > size.x:
			continue
		_draw_text(font, Vector2(left, plot.end.y + AXIS_TEXT_PX), label, font_size, text_colour)
	var metre_step := _metre_step(vertical, plot)
	var metre_digits := tick_decimals(metre_step)
	for value: float in ticks_at(vertical.x, vertical.y, metre_step):
		var y := _y_of(value, plot, vertical)
		var label := Fmt.number(value, metre_digits)
		var width := font.get_string_size(label, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
		var baseline := Vector2(plot.position.x - width - UNIT_GAP_PX, y + font_size * 0.35)
		if baseline.y - font.get_ascent(font_size) >= _plot_top() - ROW_GAP_PX and baseline.y <= plot.end.y:
			_draw_text(font, baseline, label, font_size, text_colour)



# --- design edit mode (T-175) ------------------------------------------------------------------------------------------

## Enters edit mode on the design `design_id`: the panel shows that design, its VPI handles and the bands under the plot. Coroutine:
## it returns once the bands are shown (or could not be read).
func enter_design(design_id: String) -> void:
	if design_id.is_empty():
		return
	_design_id = design_id
	_bands = {}
	_load_band_choice()
	_editor.show_design("", {})
	_editor.visible = true
	_strip.visible = true
	_bands_menu.visible = true
	_refresh_alignment()
	_layout()
	_maybe_request()
	edit_mode_changed.emit(true)
	await refresh_bands()


## Leaves edit mode: a drag in progress is cancelled, the handles and the bands go, and the panel shows what it showed before.
func leave_design() -> void:
	if _design_id.is_empty():
		return
	_design_id = ""
	_bands = {}
	_load_band_choice()
	_bands_generation += 1
	_editor.clear()
	_editor.visible = false
	_strip.set_bands({})
	_strip.visible = false
	_bands_menu.visible = false
	_refresh_alignment()
	refresh_bands()
	_layout()
	_maybe_request()
	edit_mode_changed.emit(false)


func is_editing() -> bool:
	return not _design_id.is_empty()


func design_id() -> String:
	return _design_id


func editor() -> VpiHandles:
	return _editor


func strip() -> BandsStrip:
	return _strip


## The Speeds row of the strip (T-170 B2b).
func speed_band() -> SpeedBand:
	return _speed_band


func bands_menu() -> MenuButton:
	return _bands_menu


## The bands shown (the result of `alignment.bands`), or an empty dictionary.
func design_bands() -> Dictionary:
	return _bands


## How many times bands were shown: a test or the capture waits for it to move after a change.
func bands_serial() -> int:
	return _bands_applied


## The station window and the vertical range the plot shows now: what the edit layer and the bands map through.
func view_window() -> Vector2:
	return _window_bounds()


func view_vertical() -> Vector2:
	return _view_vertical()


## Test seam: the Callable `(method, params) -> IpcEnvelope` the panel and its edit layer send through. Empty restores
## `Backend.request`.
func set_request_override(override: Callable) -> void:
	_backend_request = override if override.is_valid() else Callable(Backend, "request")
	if _editor != null:
		_editor.set_request_override(override)
	if _speed_band != null:
		_speed_band.set_request_override(override)


## Test seam: the file the band choice is kept in. The choice is read from it again.
func set_settings_path(path: String) -> void:
	_settings_path = path
	_load_band_choice()


## Esc in edit mode: cancels a VPI drag. Returns true when there was one (the 3D editor then stays in edit mode).
func cancel_design_drag() -> bool:
	return _editor != null and _editor.cancel_drag()


## Coroutine. Reads the bands of the alignment shown (`alignment.bands`) and shows them under the profile: read-only for any alignment,
## editable in design edit mode (T-199 item 14). A reply for an alignment no longer shown, or older than one asked for since, is dropped.
func refresh_bands() -> void:
	var subject := _bands_subject()
	if subject.is_empty():
		return
	_bands_generation += 1
	var generation := _bands_generation
	var envelope: IpcEnvelope = await _backend_request.call("alignment.bands", {"alignment_id": subject})
	if not is_instance_valid(self) or generation != _bands_generation or subject != _bands_subject():
		return
	if envelope == null or envelope.type != "res":
		return
	_bands = envelope.result
	_bands_applied += 1
	_strip.set_bands(_bands)
	_plan_row.set_rows(_bands.get("horizontal", []))
	_strip.visible = true
	_bands_menu.visible = true
	_refresh_readout()
	if not _design_id.is_empty():
		_editor.show_design(subject, _bands)
		_editor.note_applied()
	_layout()
	queue_redraw()


## Forgets the bands of the alignment shown before, and a reply for them still on its way.
func _clear_bands() -> void:
	_bands_generation += 1
	_bands = {}
	_strip.set_bands({})
	_strip.visible = false
	_plan_row.set_rows([])


## The alignment whose bands are shown: the design edited, else the alignment shown.
func _bands_subject() -> String:
	return _design_id if not _design_id.is_empty() else _alignment_id


func set_band_visible(key: StringName, on: bool) -> void:
	_strip.set_band_visible(key, on)
	_sync_band_menu()
	_save_band_choice(key)
	_layout()


func _build_edit() -> void:
	_bands_menu = MenuButton.new()
	_bands_menu.name = "Bands"
	_bands_menu.text = tr("Bands ▾")
	_bands_menu.flat = false
	_bands_menu.focus_mode = Control.FOCUS_ALL
	_bands_menu.tooltip_text = tr("The bands shown under the profile")
	_bands_menu.visible = false
	var popup := _bands_menu.get_popup()
	popup.hide_on_checkable_item_selection = false
	popup.id_pressed.connect(_on_band_toggled)
	_controls.add_child(_bands_menu)
	_strip_scroll = ScrollContainer.new()
	_strip_scroll.name = "BandsScroll"
	_strip_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_strip_scroll.visible = false
	add_child(_strip_scroll)
	_strip = BandsStrip.new()
	_strip.name = "BandsStrip"
	_strip.visible = false
	_strip.rows_changed.connect(_on_strip_rows_changed)
	_strip.heights_changed.connect(_layout)
	_strip_scroll.add_child(_strip)
	_fill_band_menu()
	_editor = VpiHandles.new()
	_editor.name = "VpiHandles"
	_editor.bind(self)
	_editor.visible = false
	_editor.set_request_override(_backend_request)
	add_child(_editor)
	_load_band_choice()
	_speed_band = SpeedBand.new()  # its own row of the strip (T-170 B2b)
	add_child(_speed_band)
	_speed_band.setup(self)
	_speed_band.set_request_override(_backend_request)


func _on_band_toggled(id: int) -> void:
	var key := _strip.row_keys()[id]
	set_band_visible(key, not _strip.is_band_visible(key))


## The Bands menu names every row of the strip, its own and the added ones (T-190).
func _fill_band_menu() -> void:
	var popup := _bands_menu.get_popup()
	popup.clear()
	var keys := _strip.row_keys()
	for i in keys.size():
		popup.add_check_item(_strip.row_title(keys[i]), i)


## A row was added to the strip: the menu names it, its saved choice applies, and the panel makes room for it.
func _on_strip_rows_changed() -> void:
	_fill_band_menu()
	_load_band_choice()
	_layout()


func _sync_band_menu() -> void:
	var popup := _bands_menu.get_popup()
	var keys := _strip.row_keys()
	for i in keys.size():
		popup.set_item_checked(popup.get_item_index(i), _strip.is_band_visible(keys[i]))


## The saved choice of every band; one nobody has switched is shown while a design is edited, and the row
## Plan always. The stations are not: the axis has them.
func _load_band_choice() -> void:
	var config := ConfigFile.new()
	config.load(_settings_path)
	var choice := {}
	for key: StringName in _strip.row_keys():
		choice[key] = bool(config.get_value("bands", String(key), (is_editing() and key != &"stations") or key == BandsStrip.PLAN_ROW))
	_strip.set_visibility(choice)
	_sync_band_menu()


func _save_band_choice(key: StringName) -> void:
	var config := ConfigFile.new()
	config.load(_settings_path)
	config.set_value("bands", String(key), _strip.is_band_visible(key))
	config.save(_settings_path)


func _layout_edit() -> void:
	if _strip == null:
		return
	_editor.position = Vector2.ZERO
	_editor.size = size
	var plot := plot_rect()
	var h := strip_height()
	_strip_scroll.visible = h > 0.0
	_strip_scroll.position = Vector2(0.0, size.y - h)
	_strip_scroll.size = Vector2(plot.end.x, h)
	_strip.position = Vector2.ZERO
	_strip.custom_minimum_size = Vector2(plot.end.x, _strip.strip_height())
	_strip.size = _strip.custom_minimum_size
	_sync_edit_view()


func _sync_edit_view() -> void:
	if _strip == null or not _strip.visible:
		return
	var plot := plot_rect()
	_plan_row.set_view(_window_bounds(), plot.position.x, plot.size.x)
	_strip.set_view(_window_bounds(), plot.position.x, plot.size.x)
	_editor.queue_redraw()


## A change of the document: when it touches the design edited, the profile and the bands are read again. The profile is swapped in
## when it arrives, so the plot does not blank while it loads.
func _on_document_changed(change: Dictionary) -> void:
	if _design_id.is_empty():
		return
	var touched := bool(change.get("full", false))
	for key in ["added", "changed", "removed"]:
		if (change.get(key, []) as Array).has(_design_id):
			touched = true
	if not touched:
		return
	if (change.get("removed", []) as Array).has(_design_id):
		leave_design()
		return
	await _refetch_profile_quiet()
	await refresh_bands()


func _refetch_profile_quiet() -> void:
	_generation += 1
	var generation := _generation
	var alignment := _alignment_id
	var fetched: Dictionary = await Session.fetch_ground_profile(alignment, SPACING_M)
	if not is_instance_valid(self) or generation != _generation or alignment != _alignment_id or fetched.is_empty():
		return
	_store_profile(fetched)
	_error = ""
	_dirty = false
	_state = State.READY
	_refresh_bounds()
	_refresh_note()
	_update_status()
	_refresh_readout()
	queue_redraw()

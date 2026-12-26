class_name TimelineBar
extends VBoxContainer
## The Timeline tab's content (T-141): the transport row (to start, previous stop, play or pause, next stop, to end; the rate menu; the
## loop toggle; the readout of time, station and speed) above the scrub row ([TimelineScrub]), which the run picker heads.
##
## The bar is one client of [PlaybackController] (ADR 0011): every change goes through the controller's transport, and the bar holds
## no clock of its own. It follows the controller's time and state through the EventBus, and writes a readout only when its displayed
## value changes, so a frame of play rewrites at most one text per value and repaints nothing but the playhead. Without a bound run it
## shows one hint and disables its controls; it enables itself when a playback is bound.
##
## The run picker (T-146 D) heads the scrub row: it sits at the row's left, as wide as the five transport buttons above it and never
## narrower than its own minimum. It lists the project's runs and says [signal run_chosen] when one is picked; the scene rebinds the
## playback to that run, and the bar follows the bound run when it is bound. With one run it is flat, shows the name, and is disabled.
## With none the scrub row, and the picker with it, is hidden.

## The user picked a run on the picker (T-146 D). The scene binds the playback to it; the bar does not change the clock itself.
signal run_chosen(run_id: String)
## The switch of the level crossings changed (T-280): on, they close for the train while a run plays.
signal crossings_toggled(on: bool)
## The user picked a service plan on the picker (T-295), listed under the runs.
signal plan_chosen(plan_id: String)

## The `origin` of a run the shared engines computed (T-170 B2), as `run.list` reports it.
const COMPUTED_ORIGIN := "computed"
## The picker of a stale bound run is drawn at this tint, subdued, until a new compute finishes (T-170 B2).
const STALE_MODULATE := Color(1.0, 1.0, 1.0, 0.55)
## The picker's least width is its frame and its arrow, and this many digits of its font (T-146 D).
const PICKER_SAMPLE := "888888"
## With more runs than this the picker offers its filter by vehicle, tier and direction (T-255, contract 7).
const FILTER_AFTER_RUNS := 12
const _PICKER_STATES: Array[StringName] = [&"normal", &"hover", &"pressed", &"hover_pressed", &"disabled", &"focus"]
const _PICKER_TEXT_COLOURS: Array[StringName] = [
	&"font_color", &"font_hover_color", &"font_pressed_color", &"font_hover_pressed_color", &"font_focus_color", &"font_disabled_color",
]
const EMPTY_READOUT := "—"
const HOVER_SEPARATOR := " · "
const RATE_SUFFIX := "×"
const BUTTON_PX := 28.0
const ROW_GAP_PX := 6
const GROUP_GAP_PX := 4
## The gap between two readout values (T-141): at least 12 px between them, even when a value fills its cell.
const READOUT_GAP_PX := 12
## The widest readout of each value, measured for the fixed widths: tabular figures are not in the font, so a width keeps the row from
## moving while the digits change. The time cell is sized from the bound run's duration, as the readout writes it (see [method _time_sample]).
const STATION_SAMPLE := "km 888.888"
const SPEED_SAMPLE := "888.8 km/h"


var _controller: PlaybackController
var _has_run := false
var _transport_buttons: Array[Button] = []
var _to_start: Button
var _previous: Button
var _play: Button
var _next: Button
var _to_end: Button
var _rate: OptionButton
var _loop: Button
var _crossings: Button
var _picker: OptionButton
var _picker_run_ids := PackedStringArray()  # the run of each picker item, in item order; "" for a vehicle's heading (T-255)
var _picker_plan_ids := PackedStringArray()  # the plan of each picker item, "" for a run or a heading (T-295)
var _plans: Array[Dictionary] = []  # the project's service plans, each {id, name} (T-295)
var _shown_plan := ""  # the plan that plays, or ""
var _listed_runs := 0  # the runs and plans the picker lists, headings left out (T-255, T-295)
var _filter: Dictionary = {}  # the picker's filter (T-255): trainset_id, tier, direction
var _filter_button: MenuButton
var _filter_items: Array[Dictionary] = []  # per filter menu item: its field and value; {} for a heading
var _blank_arrow: Texture2D  # a picker with one run has no arrow: this transparent texture stands in for it
var _time_label: Label
var _station_label: Label
var _speed_label: Label
var _hint: Label
var _scrub_row: HBoxContainer
var _scrub: TimelineScrub

var _writes := 0
var _formats := 0
var _icon_px := 18
var _resume_after_drag := false
var _time_key := -1
var _station_key := -1
var _speed_key := -1
var _playing_shown := false


## Built at construction, so a playback can be bound before the bar is in the tree.
func _init() -> void:
	add_theme_constant_override(&"separation", ROW_GAP_PX)
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	_build()
	_set_enabled(false)
	visibility_changed.connect(_on_visibility_changed)


## The EventBus connections live while the bar is in the tree. The widths are measured at bind and when the theme changes, not here:
## the theme is applied after the tree is entered.
func _enter_tree() -> void:
	if not EventBus.playback_time_changed.is_connected(_on_playback_moved):
		EventBus.playback_time_changed.connect(_on_playback_moved)
	if not EventBus.playback_state_changed.is_connected(_on_playback_state_changed):
		EventBus.playback_state_changed.connect(_on_playback_state_changed)
	if not EventBus.runs_changed.is_connected(refresh_picker):
		EventBus.runs_changed.connect(refresh_picker)
	if not EventBus.trainset_ready.is_connected(_on_trainset_ready):
		EventBus.trainset_ready.connect(_on_trainset_ready)
	refresh_picker()


func _exit_tree() -> void:
	if EventBus.playback_time_changed.is_connected(_on_playback_moved):
		EventBus.playback_time_changed.disconnect(_on_playback_moved)
	if EventBus.playback_state_changed.is_connected(_on_playback_state_changed):
		EventBus.playback_state_changed.disconnect(_on_playback_state_changed)
	if EventBus.runs_changed.is_connected(refresh_picker):
		EventBus.runs_changed.disconnect(refresh_picker)
	if EventBus.trainset_ready.is_connected(_on_trainset_ready):
		EventBus.trainset_ready.disconnect(_on_trainset_ready)


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED:
		_apply_widths()


# --- binding ----------------------------------------------------------------------------------------------------------

## Follows `controller`: the run it is bound to is shown, and its controls are enabled. Null, or a controller with no run, shows the
## hint and disables the controls.
func bind_playback(controller: PlaybackController) -> void:
	if _controller != null and _controller.rate_or_loop_changed.is_connected(_on_rate_or_loop_changed):
		_controller.rate_or_loop_changed.disconnect(_on_rate_or_loop_changed)
	_controller = controller
	if _controller != null:
		_controller.rate_or_loop_changed.connect(_on_rate_or_loop_changed)
	var run: RunTable = null
	if controller != null and controller.is_bound():
		run = controller.run_table()
	_has_run = run != null
	_hint.visible = not _has_run
	_scrub_row.visible = _has_run
	_set_enabled(_has_run)
	_time_key = -1
	_station_key = -1
	_speed_key = -1
	_apply_widths()
	if _has_run:
		_scrub.bind_run(run, controller.stop_times())
		_read_rate_and_loop()
		_sync()
	else:
		_scrub.unbind_run()
		for label: Label in [_time_label, _station_label, _speed_label]:
			_set_text(label, EMPTY_READOUT)
		_playing_shown = false
		_show_play_state()
		# With no run the menu shows the normal rate, and the loop is off.
		_rate.select(_nearest_rate_index(1.0))
		_loop.set_pressed_no_signal(false)
	refresh_picker()


func has_run() -> bool:
	return _has_run


func bound_controller() -> PlaybackController:
	return _controller


func _on_playback_moved(_seconds: float) -> void:
	_sync()


func _on_playback_state_changed() -> void:
	_sync()


## The rate or the loop changed on the controller (a menu, a key, a button): the bar reads them again, and only then.
func _on_rate_or_loop_changed() -> void:
	_read_rate_and_loop()


## A bar that is hidden (its tab is not selected) does not follow the clock. It catches up when it shows again.
func _on_visibility_changed() -> void:
	if is_visible_in_tree():
		_read_rate_and_loop()
		_sync()


## Brings the rate menu and the loop toggle up to the controller.
func _read_rate_and_loop() -> void:
	if _controller == null or not _has_run:
		return
	var index := _nearest_rate_index(_controller.rate())
	if _rate.selected != index:
		_rate.select(index)
	if _loop.button_pressed != _controller.loops():
		_loop.set_pressed_no_signal(_controller.loops())


## Brings the readout, the play icon and the playhead up to the controller. A text is formatted only when its displayed value changes:
## the keys are integers, so a frame of play formats nothing unless a value moved (the tests count [method formats]).
func _sync() -> void:
	if _controller == null or not _has_run or not is_visible_in_tree():
		return
	var t := _controller.time()
	var time_key := roundi(t * 10.0)
	if time_key != _time_key:
		_time_key = time_key
		_formats += 1
		_set_text(_time_label, "%s / %s" % [Fmt.duration(t), Fmt.duration(_controller.duration())])

	var station := _controller.lead_station()
	var station_key := roundi(station)
	if station_key != _station_key:
		_station_key = station_key
		_formats += 1
		_set_text(_station_label, Fmt.station(station))

	var speed := _controller.current_speed()
	var speed_key := roundi(maxf(speed, 0.0) * 36.0)
	if speed_key != _speed_key:
		_speed_key = speed_key
		_formats += 1
		_set_text(_speed_label, Fmt.speed_kmh(speed))

	var playing := _controller.is_playing()
	if playing != _playing_shown:
		_playing_shown = playing
		_show_play_state()

	_scrub.set_time(t)


## Sets `label`'s text when it differs, and counts the write (the tests read [method writes]).
func _set_text(label: Label, text: String) -> void:
	if label.text == text:
		return
	label.text = text
	_writes += 1


## How many readout texts the bar has written. Its value is the number of changes, not the number of frames.
func writes() -> int:
	return _writes


## How many readout texts the bar has formatted: one per value that changed, so a paused run formats none (the tests count it).
func formats() -> int:
	return _formats


## The play button shows pause while the run plays, and play otherwise.
func _show_play_state() -> void:
	_play.icon = Ribbon.load_icon("pause" if _playing_shown else "play")
	_play.tooltip_text = tr("Pause (Space)") if _playing_shown else tr("Play (Space)")


func _set_enabled(on: bool) -> void:
	for button: Button in _transport_buttons:
		button.disabled = not on
	_rate.disabled = not on
	_loop.disabled = not on
	_crossings.disabled = not on


## Rebuilds the picker from the project's runs, while a run is bound (T-146 D): each item is a run's name, else its trainset's name, else
## "Run n", and its tooltip is the trainset's name. A computed run, and a stale one, carry their mark after the name and a sentence in the
## tooltip (T-170 B2, [method run_mark]); the picker is subdued while its bound run is stale. A run that names no alignment or trainset is
## listed disabled, with the reason as its tooltip (T-146 D review F1). The bound run is the selected item. Without a bound run the picker is
## empty. It is disabled unless two or more runs are listed, and it has its frame and arrow only then. Rebuilding does not emit
## [signal run_chosen].
##
## T-255: a run with a tier reads its tier, pattern and direction ([method identity_text]). When a vehicle has two or more runs with a
## tier ([method is_grouped]), the runs are grouped by vehicle under a heading with its name, each item its identity, and the closed picker reads the vehicle and the identity
## of the bound run. With more than [constant FILTER_AFTER_RUNS] runs the filter beside the picker narrows them by vehicle, tier and
## direction; the bound run is always listed. A run with a matching scenario cell gives COYPU's time beside Builder's in its tooltip.
func refresh_picker() -> void:
	if _picker == null:
		return
	_picker.clear()
	_picker_run_ids = PackedStringArray()
	_picker_plan_ids = PackedStringArray()
	_listed_runs = 0
	var bound := _controller.run_table().run_id() if _has_run else ""
	var selected := -1
	var selected_text := ""
	var bound_stale := false
	var runs: Array[Dictionary] = Session.runs() if _has_run else ([] as Array[Dictionary])
	var filtering := runs.size() > FILTER_AFTER_RUNS
	if not filtering:
		_filter = {}
	_fill_filter_menu(runs, filtering)
	var groups := run_groups(runs)
	var grouped := is_grouped(runs, groups)
	if not grouped and not runs.is_empty():
		# a flat list keeps the project's order of runs
		var every: Array[int] = []
		for i in runs.size():
			every.append(i)
		groups = [{"trainset_id": "", "runs": every}]
	for group: Dictionary in groups:
		var heading_added := false
		var heading := _group_heading(group, runs) if grouped else ""
		for i: int in group["runs"]:
			var summary: Dictionary = runs[i]
			var run_id := _text_of(summary, "run_id")
			if run_id != bound and not passes_filter(summary, _filter):
				continue
			if grouped and not heading_added:
				_picker.add_separator(heading)
				_picker_run_ids.append("")
				heading_added = true
			var label := _item_label(summary, i, grouped)
			var refusal := _unplayable_reason(summary)
			var trainset_name := _trainset_name(_text_of(summary, "trainset_id"))
			var tip := refusal if not refusal.is_empty() else trainset_name
			var note := run_mark_tip(summary)
			if not note.is_empty():
				tip = note if tip.is_empty() else tr("%s\n%s") % [tip, note]
			var times := scenario_tip(Session.scenario_cell(run_id))
			if not times.is_empty():
				tip = times if tip.is_empty() else tr("%s\n%s") % [tip, times]
			var item := _picker.item_count
			_picker.add_item(label)
			_picker.get_popup().set_item_disabled(item, not refusal.is_empty())
			_picker.get_popup().set_item_tooltip(item, tip)
			_picker_run_ids.append(run_id)
			_listed_runs += 1
			if not bound.is_empty() and run_id == bound:
				selected = item
				selected_text = tr("%s · %s") % [heading, label] if grouped else label
				bound_stale = bool(summary.get("stale", false))
	_picker_plan_ids.resize(_picker_run_ids.size())
	if _has_run and not _plans.is_empty():
		_picker.add_separator(tr("Several trains"))
		_picker_run_ids.append("")
		_picker_plan_ids.append("")
		for plan: Dictionary in _plans:
			if String(plan["id"]) == _shown_plan:
				selected = _picker.item_count
				selected_text = String(plan["name"])
				bound_stale = false
			DataText.add_item(_picker, String(plan["name"]))
			_picker_run_ids.append("")
			_picker_plan_ids.append(String(plan["id"]))
			_listed_runs += 1
	_picker.select(selected)
	if selected >= 0:
		_picker.text = selected_text
	_picker.disabled = _listed_runs < 2
	# A stale bound run is shown subdued until a new compute finishes (T-170 B2, contract 6).
	_picker.self_modulate = STALE_MODULATE if bound_stale else Color.WHITE
	_style_picker()


## Lists the service plans under the runs (T-295): each `{id, name}`, and the one that plays, or "" while a run does.
func set_plans(plans: Array[Dictionary], shown: String) -> void:
	_plans = plans
	_shown_plan = shown
	refresh_picker()


## The picker item of the plan `plan_id`, or -1.
func picker_item_of_plan(plan_id: String) -> int:
	return _picker_plan_ids.find(plan_id) if not plan_id.is_empty() else -1


## The picker's item for the run at `index`: its name, else its trainset's name, else "Run n", then its identity, or its identity alone
## in a vehicle's group, then its mark.
func _item_label(summary: Dictionary, index: int, grouped: bool) -> String:
	var identity := identity_text(summary)
	var label := _text_of(summary, "name").strip_edges()
	if label.is_empty():
		var trainset_name := _trainset_name(_text_of(summary, "trainset_id"))
		label = trainset_name if not trainset_name.is_empty() else tr("Run %s") % Fmt.count(index + 1)
	if grouped and not identity.is_empty():
		label = identity
	elif not identity.is_empty():
		label = tr("%s · %s") % [label, identity]
	var mark := run_mark(summary)
	if not mark.is_empty():
		label = tr("%s · %s") % [label, mark]
	return label


## A vehicle group's heading: its trainset's name, else its first run's name, else "Run n".
func _group_heading(group: Dictionary, runs: Array[Dictionary]) -> String:
	var name := _trainset_name(String(group["trainset_id"]))
	if not name.is_empty():
		return name
	var first: int = (group["runs"] as Array)[0]
	name = _text_of(runs[first], "name").strip_edges()
	return name if not name.is_empty() else tr("Run %s") % Fmt.count(first + 1)


## The runs by vehicle (T-255): one group per trainset, in the order its first run is listed, each `{"trainset_id", "runs"}` with the
## runs' indices in list order. A run without a trainset is a group of its own.
static func run_groups(runs: Array[Dictionary]) -> Array[Dictionary]:
	var groups: Array[Dictionary] = []
	var by_trainset := {}
	for i in runs.size():
		var trainset_id := _text_of(runs[i], "trainset_id")
		if trainset_id.is_empty() or not by_trainset.has(trainset_id):
			var group := {"trainset_id": trainset_id, "runs": [i]}
			groups.append(group)
			if not trainset_id.is_empty():
				by_trainset[trainset_id] = group
		else:
			((by_trainset[trainset_id] as Dictionary)["runs"] as Array).append(i)
	return groups


## Whether the picker groups `runs` by vehicle (T-255): when a vehicle has two or more runs with a tier, so that the runs of one vehicle
## differ by their tier, pattern and direction. Runs without a tier (a CSV import, or a run read before T-255) stay one flat list.
static func is_grouped(runs: Array[Dictionary], groups: Array[Dictionary]) -> bool:
	for group: Dictionary in groups:
		var with_tier := 0
		for i: int in group["runs"]:
			if not _text_of(runs[i], "tier").is_empty():
				with_tier += 1
		if with_tier >= 2:
			return true
	return false


## A run's identity on the picker (T-255): "I130 · Os · forward", read from its `tier`, `pattern` and `direction`; "" for a run with no
## tier (a CSV import). A run with no pattern reads its tier and direction.
static func identity_text(summary: Dictionary) -> String:
	var tier := _text_of(summary, "tier")
	if tier.is_empty():
		return ""
	var parts := PackedStringArray([tier])
	var pattern := _text_of(summary, "pattern")
	if not pattern.is_empty():
		parts.append(pattern)
	parts.append(direction_text(int(summary.get("direction", 1))))
	return HOVER_SEPARATOR.join(parts)


## "forward" or "reverse".
static func direction_text(direction: int) -> String:
	if direction < 0:
		return TranslationServer.translate("reverse")
	return TranslationServer.translate("forward")


## Whether a run passes the picker's filter (T-255): `filter` may hold a `trainset_id`, a `tier` and a `direction`, each "" or 0 for any.
static func passes_filter(summary: Dictionary, filter: Dictionary) -> bool:
	var trainset_id := String(filter.get("trainset_id", ""))
	if not trainset_id.is_empty() and _text_of(summary, "trainset_id") != trainset_id:
		return false
	var tier := String(filter.get("tier", ""))
	if not tier.is_empty() and _text_of(summary, "tier") != tier:
		return false
	var direction := int(filter.get("direction", 0))
	return direction == 0 or int(summary.get("direction", 1)) == direction


## The tooltip line of a run's scenario cell (T-255): COYPU's origin-to-destination time beside Builder's, or "" when the cell has not
## both. The total times stand in when the cell has no origin and destination.
static func scenario_tip(cell: Dictionary) -> String:
	if cell.is_empty():
		return ""
	var coypu: Variant = cell.get("raw_origin_dest_s")
	var builder: Variant = cell.get("origin_dest_s")
	if (coypu is float or coypu is int) and (builder is float or builder is int):
		return TranslationServer.translate("Origin to destination: COYPU %s, Builder %s") % [Fmt.duration(float(coypu)), Fmt.duration(float(builder))]
	coypu = cell.get("raw_total_run_s")
	builder = cell.get("total_run_s")
	if (coypu is float or coypu is int) and (builder is float or builder is int):
		return TranslationServer.translate("Whole run: COYPU %s, Builder %s") % [Fmt.duration(float(coypu)), Fmt.duration(float(builder))]
	return ""


## The filter menu beside the picker (T-255), shown with more than [constant FILTER_AFTER_RUNS] runs: a radio group per vehicle, tier and
## direction, each with "All".
func _fill_filter_menu(runs: Array[Dictionary], shown: bool) -> void:
	if _filter_button == null:
		return
	_filter_button.visible = shown
	var popup := _filter_button.get_popup()
	popup.clear()
	_filter_items.clear()
	if not shown:
		return
	popup.add_separator(tr("Vehicle"))
	_filter_items.append({})
	_add_filter_item(popup, tr("All vehicles"), "trainset_id", "")
	for group: Dictionary in run_groups(runs):
		var trainset_id := String(group["trainset_id"])
		if not trainset_id.is_empty():
			_add_filter_item(popup, _group_heading(group, runs), "trainset_id", trainset_id)
	popup.add_separator(tr("Tier"))
	_filter_items.append({})
	_add_filter_item(popup, tr("All tiers"), "tier", "")
	var tiers := PackedStringArray()
	for summary: Dictionary in runs:
		var tier := _text_of(summary, "tier")
		if not tier.is_empty() and not tiers.has(tier):
			tiers.append(tier)
	for tier: String in tiers:
		_add_filter_item(popup, tier, "tier", tier)
	popup.add_separator(tr("Direction"))
	_filter_items.append({})
	_add_filter_item(popup, tr("Both directions"), "direction", 0)
	_add_filter_item(popup, direction_text(1), "direction", 1)
	_add_filter_item(popup, direction_text(-1), "direction", -1)
	var narrowed := not _filter.is_empty() and (
		not String(_filter.get("trainset_id", "")).is_empty() or not String(_filter.get("tier", "")).is_empty() or int(_filter.get("direction", 0)) != 0)
	_filter_button.text = tr("Filtered") if narrowed else tr("Filter")


func _add_filter_item(popup: PopupMenu, text: String, field: String, value: Variant) -> void:
	var item := popup.item_count
	popup.add_radio_check_item(text)
	var current: Variant = _filter.get(field, "" if field != "direction" else 0)
	popup.set_item_checked(item, current == value)
	_filter_items.append({"field": field, "value": value})


func _on_filter_chosen(index: int) -> void:
	if index < 0 or index >= _filter_items.size() or _filter_items[index].is_empty():
		return
	var chosen: Dictionary = _filter_items[index]
	_filter[String(chosen["field"])] = chosen["value"]
	refresh_picker()


## Narrows the picker as the filter menu does (T-255): `filter` holds a `trainset_id`, a `tier` and a `direction`, each optional.
func set_run_filter(filter: Dictionary) -> void:
	_filter = filter.duplicate()
	refresh_picker()


## The filter the picker applies now (T-255).
func run_filter() -> Dictionary:
	return _filter.duplicate()


## The filter menu beside the picker (T-255); hidden unless more than [constant FILTER_AFTER_RUNS] runs are listed.
func run_filter_button() -> MenuButton:
	return _filter_button


## The run of each picker item, in item order; "" for a vehicle's heading (T-255).
func picker_run_ids() -> PackedStringArray:
	return PackedStringArray(_picker_run_ids)


## The picker item of `run_id`, or -1 when it is not listed (T-255).
func picker_item_of(run_id: String) -> int:
	return _picker_run_ids.find(run_id) if not run_id.is_empty() else -1


## The picker's look (T-146 D). With fewer than two items it is flat: empty frames that start under the first transport icon, no arrow, and the
## readout's text colour in every state, so disabling it does not grey it. With two or more it is the theme's OptionButton, frame and arrow,
## with no override.
func _style_picker() -> void:
	if _picker == null:
		return
	var flat := _listed_runs < 2
	# The readout's colour is the theme's Label colour, which the readout labels take with no override. It is read from the bar's own theme,
	# not from a label, since a theme change reaches this bar before its labels have taken the new theme.
	var readout_colour := get_theme_color(&"font_color", &"Label")
	for state: StringName in _PICKER_STATES:
		_picker.remove_theme_stylebox_override(state)
		if flat:
			_picker.add_theme_stylebox_override(state, _flat_frame())
	for colour: StringName in _PICKER_TEXT_COLOURS:
		if flat:
			_picker.add_theme_color_override(colour, readout_colour)
		else:
			_picker.remove_theme_color_override(colour)
	if flat:
		_picker.add_theme_icon_override(&"arrow", _blank_arrow)
		_picker.add_theme_constant_override(&"arrow_margin", 0)
	else:
		_picker.remove_theme_icon_override(&"arrow")
		_picker.remove_theme_constant_override(&"arrow_margin")
	_size_picker()


## An empty frame whose left margin is the first transport icon's inset (T-146 D review): the flat name's first glyph starts where the icon does.
func _flat_frame() -> StyleBoxEmpty:
	var frame := StyleBoxEmpty.new()
	frame.content_margin_left = _icon_inset()
	frame.content_margin_right = 0.0
	frame.content_margin_top = 0.0
	frame.content_margin_bottom = 0.0
	return frame


## The x of the first transport button's icon from the button's left edge (T-146 D review). The transport icons are left-aligned (the
## Button's `icon_alignment` default, which [method _transport_button] keeps), so the icon sits at the left edge of the button's content box:
## the left margin of the button's own normal frame.
func _icon_inset() -> float:
	return _to_start.get_theme_stylebox(&"normal").get_content_margin(SIDE_LEFT)


## The picker's width (T-146 D): the width of the five transport buttons above it, gaps included, or its least width if that is wider. The
## least width is the widest of its frames, its arrow with the arrow's margin, and [constant PICKER_SAMPLE] in its font: its text clips
## below the column, but the picker stays visible and usable. The frames and the arrow are read from the theme, not from the control's
## minimum size, which Godot caches until its next update.
func _size_picker() -> void:
	if _picker == null:
		return
	var frame := 0.0
	for state: StringName in _PICKER_STATES:
		frame = maxf(frame, _picker.get_theme_stylebox(state).get_minimum_size().x)
	var arrow := _picker.get_theme_icon(&"arrow").get_width() + _picker.get_theme_constant(&"arrow_margin")
	var least := frame + arrow + _text_width(PICKER_SAMPLE, _picker)
	_picker.custom_minimum_size.x = maxf(least, _transport_column_width())


## The width of the five transport buttons above the picker, with the gaps between them (T-146 D). The rate menu and the loop toggle are not
## in it: the picker sits under the transport buttons only.
func _transport_column_width() -> float:
	var buttons := _transport_column()
	var width := float(GROUP_GAP_PX * (buttons.size() - 1))
	for button: Button in buttons:
		width += button.get_combined_minimum_size().x
	return width


## The five transport buttons in their order, from to-start to to-end (T-146 D). The loop toggle is not one of them.
func _transport_column() -> Array[Button]:
	return [_to_start, _previous, _play, _next, _to_end]


## The name of a cached trainset, or "" when it is not cached yet (the scene fetches it, and [signal EventBus.trainset_ready] refreshes).
func _trainset_name(trainset_id: String) -> String:
	if trainset_id.is_empty():
		return ""
	var dto: Variant = Session.trainset(trainset_id)
	if dto is Dictionary:
		return _text_of(dto as Dictionary, "name").strip_edges()
	return ""


## Why a run cannot be played, or "" when it can (T-146 D review F1): it names no alignment, or no trainset. The picker lists such a run disabled,
## with this as its tooltip.
## The dwell of a stop: "30 s", or "2.5 s" for a fraction.
static func dwell_text(seconds: float) -> String:
	if is_equal_approx(seconds, roundf(seconds)):
		return Fmt.number(seconds, 0) + " s"
	return Fmt.number(seconds, 1) + " s"


## A playback rate: "0.25×", "0.5×", "1×" up to "16×".
static func rate_text(value: float) -> String:
	if is_equal_approx(value, roundf(value)):
		return Fmt.number(value, 0) + RATE_SUFFIX
	return Fmt.number(value, 2).rstrip("0") + RATE_SUFFIX


## The mark a run carries on the picker (T-170 B2): "computed" for a run the shared engines computed, "stale" for a run the project has
## changed under, both for a computed run that is stale, and "" for an imported run that is current. Read from the summary's `origin`
## and `stale` fields, never from its text.
static func run_mark(summary: Dictionary) -> String:
	var computed := _text_of(summary, "origin") == COMPUTED_ORIGIN
	var stale := bool(summary.get("stale", false))
	if computed and stale:
		return TranslationServer.translate("computed, stale", "run mark")
	if computed:
		return TranslationServer.translate("computed", "run mark")
	if stale:
		return TranslationServer.translate("stale", "run mark")
	return ""


## The sentence the picker's tooltip adds for [method run_mark]: what a computed run is, and why a stale one should be computed again.
static func run_mark_tip(summary: Dictionary) -> String:
	var computed := _text_of(summary, "origin") == COMPUTED_ORIGIN
	if bool(summary.get("stale", false)):
		if computed:
			return TranslationServer.translate("The project changed after this run was computed. Compute runs again to bring it up to date.")
		return TranslationServer.translate("The design this run is attached to has changed since, or is gone.")
	if computed:
		return TranslationServer.translate("Computed by the shared COYPU engines from the project as it is now.")
	return ""


static func _unplayable_reason(summary: Dictionary) -> String:
	if _text_of(summary, "alignment_id").is_empty():
		return TranslationServer.translate("This run has no alignment.")
	if _text_of(summary, "trainset_id").is_empty():
		return TranslationServer.translate("This run has no trainset.")
	return ""


## A text field of a wire dictionary, or "" when it is absent or null (a `RunSummary`'s `trainset_id` may be null).
static func _text_of(dict: Dictionary, key: String) -> String:
	var value: Variant = dict.get(key)
	return String(value) if value is String else ""


func _on_trainset_ready(_trainset_id: String) -> void:
	refresh_picker()


func _on_picker_selected(index: int) -> void:
	if index >= 0 and index < _picker_plan_ids.size() and not _picker_plan_ids[index].is_empty():
		plan_chosen.emit(_picker_plan_ids[index])
		return
	if index >= 0 and index < _picker_run_ids.size() and not _picker_run_ids[index].is_empty():
		run_chosen.emit(_picker_run_ids[index])


# --- the transport calls ----------------------------------------------------------------------------------------------

func _on_to_start() -> void:
	if _controller != null:
		_controller.seek(0.0)


func _on_to_end() -> void:
	if _controller != null:
		_controller.seek(_controller.duration())


func _on_previous() -> void:
	if _controller != null:
		_controller.previous_stop()


func _on_next() -> void:
	if _controller != null:
		_controller.next_stop()


func _on_play() -> void:
	if _controller != null:
		_controller.toggle()


func _on_rate_selected(index: int) -> void:
	if _controller != null:
		_controller.set_rate(float(PlaybackController.RATES[index]))


func _on_loop_toggled(on: bool) -> void:
	if _controller != null:
		_controller.set_loop(on)


## The step of Left and Right on the focused scrub row, in seconds: the transport's plain-arrow step (UiShell.STEP_S).
const KEY_STEP_S := 1.0


## Left or Right on the focused scrub row makes the plain-arrow step, as the transport does (T-162).
func _on_scrub_key_stepped(direction: int) -> void:
	if _controller != null:
		_controller.step(direction * KEY_STEP_S)


## A press on the scrub row pauses a run that plays, and the release resumes it (T-141): a scrub does not end the playback.
func _on_drag_started() -> void:
	if _controller == null or not _has_run:
		return
	_resume_after_drag = _controller.is_playing()
	_controller.pause()


func _on_scrubbed(seconds: float) -> void:
	if _controller != null:
		_controller.seek(seconds)


## A release resumes the run. At the end it resumes only when the run loops: a play there starts the run again from 0 (ADR 0011), which
## is what a loop does anyway; without a loop the run stays where the drag left it.
func _on_drag_ended() -> void:
	if _resume_after_drag and _controller != null and (_controller.time() < _controller.duration() or _controller.loops()):
		_controller.play()
	_resume_after_drag = false


# --- building ---------------------------------------------------------------------------------------------------------

func _build() -> void:
	var transport := HBoxContainer.new()
	transport.name = "Transport"
	transport.add_theme_constant_override(&"separation", GROUP_GAP_PX)
	add_child(transport)

	_to_start = _transport_button("to_start", tr("To start (Home)"), _on_to_start)
	_previous = _transport_button("previous_stop", tr("Previous stop (Ctrl+Left)"), _on_previous)
	_play = _transport_button("play", tr("Play (Space)"), _on_play)
	_next = _transport_button("next_stop", tr("Next stop (Ctrl+Right)"), _on_next)
	_to_end = _transport_button("to_end", tr("To end (End)"), _on_to_end)
	for button: Button in [_to_start, _previous, _play, _next, _to_end]:
		transport.add_child(button)

	_rate = OptionButton.new()
	_rate.name = "Rate"
	_rate.focus_mode = Control.FOCUS_ALL
	# A click on the rate or the picker keeps the view's focus when the view had it, as a transport button's click does (T-162).
	_rate.set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)
	_rate.tooltip_text = tr("Playback rate ([ and ] step through them)")
	for i in PlaybackController.RATES.size():
		_rate.add_item(TimelineBar.rate_text(float(PlaybackController.RATES[i])), i)
	_rate.select(_nearest_rate_index(1.0))
	_rate.item_selected.connect(_on_rate_selected)
	transport.add_child(_rate)

	_loop = _transport_button("loop", tr("Loop the run"), Callable())
	_loop.toggle_mode = true
	_loop.toggled.connect(_on_loop_toggled)
	transport.add_child(_loop)
	_crossings = _transport_button("level_crossing", tr("Level crossings close for the train"), Callable())
	_crossings.toggle_mode = true
	_crossings.set_pressed_no_signal(true)
	_crossings.toggled.connect(func(on: bool) -> void: crossings_toggled.emit(on))

	# The readout: its values sit READOUT_GAP_PX apart.
	var readout := HBoxContainer.new()
	readout.name = "Readout"
	readout.add_theme_constant_override(&"separation", READOUT_GAP_PX)
	readout.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	transport.add_child(readout)
	_time_label = _readout_label("Time")
	_station_label = _readout_label("Station")
	_speed_label = _readout_label("Speed")
	_station_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_speed_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	for label: Label in [_time_label, _station_label, _speed_label]:
		label.text = EMPTY_READOUT
		readout.add_child(label)

	# The scrub row: the run picker heads it, and the scrub takes the rest of its width.
	_scrub_row = HBoxContainer.new()
	_scrub_row.name = "ScrubRow"
	_scrub_row.add_theme_constant_override(&"separation", ROW_GAP_PX)
	add_child(_scrub_row)

	_picker = OptionButton.new()
	_picker.name = "RunPicker"
	_picker.focus_mode = Control.FOCUS_ALL
	_picker.set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)
	_picker.tooltip_text = tr("Run to play")
	_picker.fit_to_longest_item = false
	_picker.clip_text = true
	_picker.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_picker.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_picker.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	_picker.item_selected.connect(_on_picker_selected)
	_blank_arrow = ImageTexture.create_from_image(Image.create_empty(1, 1, false, Image.FORMAT_RGBA8))
	_scrub_row.add_child(_picker)
	# T-255: the filter beside the picker, shown with more than FILTER_AFTER_RUNS runs
	_filter_button = MenuButton.new()
	_filter_button.name = "RunFilter"
	_filter_button.text = tr("Filter")
	_filter_button.tooltip_text = tr("Show only the runs of one vehicle, tier or direction")
	_filter_button.flat = false
	_filter_button.visible = false
	_filter_button.focus_mode = Control.FOCUS_ALL
	_filter_button.set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)
	_filter_button.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	_filter_button.get_popup().id_pressed.connect(_on_filter_chosen)
	_scrub_row.add_child(_filter_button)
	_crossings.visible = false
	_crossings.size_flags_vertical = Control.SIZE_SHRINK_BEGIN  # beside the picker: the row above is full at 1280
	_scrub_row.add_child(_crossings)
	_show_play_state()

	_scrub = TimelineScrub.new()
	_scrub.name = "Scrub"
	_scrub.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scrub.drag_started.connect(_on_drag_started)
	_scrub.scrubbed.connect(_on_scrubbed)
	_scrub.drag_ended.connect(_on_drag_ended)
	_scrub.key_stepped.connect(_on_scrub_key_stepped)
	_scrub_row.add_child(_scrub)

	_hint = Label.new()
	_hint.name = "Hint"
	_hint.theme_type_variation = &"MutedLabel"
	_hint.text = tr("Compute runs on the Animate tab, or open a COYPU run, to play a train here")
	_hint.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_hint.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_hint.visible = true
	add_child(_hint)
	_scrub_row.visible = false


## A transport button: an icon with a tooltip, reachable by Tab (T-162), and the ribbon's look. A click on it keeps the view's focus when the
## view had it (see [UiShell]), so the arrows still step the run.
func _transport_button(icon_name: String, tip: String, handler: Callable) -> Button:
	var button := Button.new()
	button.name = icon_name.capitalize().replace(" ", "")
	button.theme_type_variation = &"RibbonButton"
	button.icon = Ribbon.load_icon(icon_name)
	button.focus_mode = Control.FOCUS_ALL
	button.set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)
	button.custom_minimum_size = Vector2(BUTTON_PX, BUTTON_PX)
	button.add_theme_constant_override(&"icon_max_width", _icon_px)
	button.tooltip_text = tip
	if handler.is_valid():
		button.pressed.connect(handler)
	_transport_buttons.append(button)
	return button


func _readout_label(label_name: String) -> Label:
	var label := Label.new()
	label.name = label_name
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	return label


## The readout's fixed widths, measured in the theme's font, so the row does not move while the values change. Measured at bind and
## when the theme changes (T-141): before the theme is applied the fonts are not the ones the bar shows.
func _apply_widths() -> void:
	if _time_label == null:
		return
	_time_label.custom_minimum_size.x = _text_width(_time_sample(), _time_label)
	_station_label.custom_minimum_size.x = _text_width(STATION_SAMPLE, _station_label)
	_speed_label.custom_minimum_size.x = _text_width(SPEED_SAMPLE, _speed_label)
	_style_picker()


## The widest time readout the bound run can show: its duration, written as the readout writes it, twice. The no-run dash without a run.
func _time_sample() -> String:
	if not _has_run:
		return EMPTY_READOUT
	var end := Fmt.duration(_controller.duration())
	return tr("%s / %s") % [end, end]


## Sets the transport buttons' icon size (T-141): the preset's `icon_size_px`, as the ribbon's icons take it.
func set_icon_size(px: int) -> void:
	_icon_px = px
	for button: Button in _transport_buttons:
		button.add_theme_constant_override(&"icon_max_width", px)
	_style_picker()


func _text_width(sample: String, control: Control) -> float:
	var font := control.get_theme_font(&"font")
	var font_size := control.get_theme_font_size(&"font_size")
	return ceilf(font.get_string_size(sample, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x)


func _nearest_rate_index(x: float) -> int:
	var best := 0
	for i in PlaybackController.RATES.size():
		if absf(float(PlaybackController.RATES[i]) - x) < absf(float(PlaybackController.RATES[best]) - x):
			best = i
	return best


# --- test and capture seams ---------------------------------------------------------------------------------------------

func scrub() -> TimelineScrub:
	return _scrub


## The scrub row: the run picker, then the scrub (T-146 D). Hidden with the run.
func scrub_row() -> HBoxContainer:
	return _scrub_row


func hint_label() -> Label:
	return _hint


func to_start_button() -> Button:
	return _to_start


func previous_button() -> Button:
	return _previous


func play_button() -> Button:
	return _play


func next_button() -> Button:
	return _next


func to_end_button() -> Button:
	return _to_end


func crossings_button() -> Button:
	return _crossings


## Shows the level crossings' switch: only while the bound run meets one, so the scrub keeps its width otherwise.
func set_crossings_shown(shown: bool) -> void:
	_crossings.visible = shown


func rate_menu() -> OptionButton:
	return _rate


## The run picker (T-146 D).
func run_picker() -> OptionButton:
	return _picker


func loop_button() -> Button:
	return _loop


func time_label() -> Label:
	return _time_label


func station_label() -> Label:
	return _station_label


func speed_label() -> Label:
	return _speed_label


## Whether the transport controls take input: false without a run.
func controls_enabled() -> bool:
	return not _play.disabled


func transport_buttons() -> Array[Button]:
	return _transport_buttons


# --- text ---------------------------------------------------------------------------------------------------------------

## The tooltip of a stop marker: "Kralupy nad Vltavou — km 13.000, dwell 30 s". An unnamed stop reads "Stop — km …".
static func stop_text(stop: Dictionary) -> String:
	var name := String(stop.get("name", "")).strip_edges()
	var head := name if not name.is_empty() else TranslationServer.translate("Stop")
	return TranslationServer.translate("%s — %s, dwell %s") % [
		head,
		Fmt.station(float(stop.get("station_m", 0.0))),
		TimelineBar.dwell_text(float(stop.get("dwell_s", 0.0))),
	]


## The scrub row's hover tooltip: the time and the station under the pointer.
static func hover_text(seconds: float, station: float) -> String:
	return Fmt.duration(seconds) + HOVER_SEPARATOR + Fmt.station(station)

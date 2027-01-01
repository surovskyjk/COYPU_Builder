class_name TimelineBar
extends VBoxContainer
## The Ride tab's content (T-141, T-351): the transport row (to start, previous stop, play or pause, next stop, to end; the readout of
## chainage, speed and time; the rate; the button of the run's choices) above the strip along the line ([TimelineScrub]). The shell puts the
## transport row beside the tabs ([method place_head]).
##
## The bar is one client of [PlaybackController] (ADR 0011): every change goes through the controller's transport, and the bar holds
## no clock of its own. It follows the controller's time and state through the EventBus, and writes a readout only when its displayed
## value changes, so a frame of play rewrites at most one text per value and repaints nothing but the cursor. Without a bound run it
## shows one hint and disables its controls; it enables itself when a playback is bound.
##
## The run's choices open from the last button of the row: the run picker (T-146 D) with its filter, the loop and the level crossings. The
## picker lists the project's runs and says [signal run_chosen] when one is picked; the scene rebinds the playback to that run, and the
## bar follows the bound run when it is bound. With one run it is disabled. [method run_text] is the bound run's text for the status bar.

## The text of the bound run changed (T-351), "" without one.
signal run_text_changed(text: String)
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
## The picker's width in the run's choices.
const PICKER_PX := 260.0
## With more runs than this the picker offers its filter by vehicle, tier and direction (T-255, contract 7).
const FILTER_AFTER_RUNS := 12
const EMPTY_READOUT := "—"
const HOVER_SEPARATOR := " · "
const RATE_SUFFIX := "×"
const BUTTON_PX := 28.0
const RATE_PX := 68.0
const ROW_GAP_PX := 6
const GROUP_GAP_PX := 4
## The gap between two readout values (T-141): at least 12 px between them, even when a value fills its cell.
const READOUT_GAP_PX := 12
## The gap between a value's symbol, the value and its unit.
const VALUE_GAP_PX := 4
## The widest readout of each value, measured for the fixed widths: tabular figures are not in the font, so a width keeps the row from
## moving while the digits change. The time cell is sized from the bound run's duration, as the readout writes it (see [method _time_sample]).
const SPEED_SAMPLE := "888"
## A press on the button closes the open choices before the button hears of it, so a press this soon after does not open them again.
const REOPEN_GUARD_MSEC := 200


var _controller: PlaybackController
var _has_run := false
var _options_hidden_msec := -REOPEN_GUARD_MSEC  # Time.get_ticks_msec() when the run's choices last hid
var _transport_buttons: Array[Button] = []
var _to_start: Button
var _previous: Button
var _play: Button
var _next: Button
var _to_end: Button
var _rate: OptionButton
var _loop: CheckBox
var _crossings: CheckBox
var _picker: OptionButton
var _picker_run_ids := PackedStringArray()  # the run of each picker item, in item order; "" for a vehicle's heading (T-255)
var _picker_plan_ids := PackedStringArray()  # the plan of each picker item, "" for a run or a heading (T-295)
var _plans: Array[Dictionary] = []  # the project's service plans, each {id, name} (T-295)
var _shown_plan := ""  # the plan that plays, or ""
var _listed_runs := 0  # the runs and plans the picker lists, headings left out (T-255, T-295)
var _filter: Dictionary = {}  # the picker's filter (T-255): trainset_id, tier, direction
var _filter_button: MenuButton
var _filter_items: Array[Dictionary] = []  # per filter menu item: its field and value; {} for a heading
var _time_label: Label
var _station_label: Label
var _speed_label: Label
var _length_label: Label  # the run's whole time, beside the time
var _head: HBoxContainer  # the transport row
var _head_holder: Control  # holds it over the bar, or null while it is the bar's first row
var _head_above := 0.0
var _options: Button
var _options_popup: PopupPanel
var _hint: Label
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
	_scrub.visible = _has_run
	_set_enabled(_has_run)
	_time_key = -1
	_station_key = -1
	_speed_key = -1
	_apply_widths()
	if _has_run:
		_scrub.bind_run(run, controller.stop_times(), controller.alignment_table())
		_length_label.text = tr("/ %s", "of the whole time") % Fmt.duration(controller.duration(), true)
		_reserve(_time_label, _time_sample())
		_read_rate_and_loop()
		_sync()
	else:
		_picker.get_popup().hide()
		_options_popup.hide()
		_scrub.unbind_run()
		for label: Label in [_time_label, _station_label, _speed_label]:
			_set_text(label, EMPTY_READOUT)
		_length_label.text = ""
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
	var time_key := floori(t)
	if time_key != _time_key:
		_time_key = time_key
		_formats += 1
		_set_text(_time_label, Fmt.duration(t, true))

	var station := _controller.lead_station()
	var station_key := roundi(station)
	if station_key != _station_key:
		_station_key = station_key
		_formats += 1
		_set_text(_station_label, Fmt.number(station / 1000.0, 3))

	var speed := _controller.current_speed()
	var speed_key := roundi(maxf(speed, 0.0) * 3.6)
	if speed_key != _speed_key:
		_speed_key = speed_key
		_formats += 1
		_set_text(_speed_label, Fmt.count(speed_key))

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
## empty. It is disabled unless two or more runs are listed. Rebuilding does not emit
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
	run_text_changed.emit(run_text())


## The bound run as the picker names it, or "".
func run_text() -> String:
	return _picker.text if _has_run and _picker.selected >= 0 else ""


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
	_head = transport

	_to_start = _transport_button("to_start", tr("To start (Home)"), _on_to_start)
	_previous = _transport_button("previous_stop", tr("Previous stop (Ctrl+Left)"), _on_previous)
	_play = _transport_button("play", tr("Play (Space)"), _on_play)
	_next = _transport_button("next_stop", tr("Next stop (Ctrl+Right)"), _on_next)
	_to_end = _transport_button("to_end", tr("To end (End)"), _on_to_end)
	for button: Button in [_to_start, _previous, _play, _next, _to_end]:
		transport.add_child(button)

	# The readout: each value with its symbol and unit, READOUT_GAP_PX apart.
	var readout := HBoxContainer.new()
	readout.name = "Readout"
	readout.add_theme_constant_override(&"separation", READOUT_GAP_PX)
	transport.add_child(_gap())
	transport.add_child(readout)
	_station_label = _value_label("Station")
	_speed_label = _value_label("Speed")
	_time_label = _value_label("Time")
	_length_label = _unit_label("")
	_length_label.name = "Length"
	readout.add_child(_value_group(tr("Chainage of the front of the train"), "km", _station_label, null))
	readout.add_child(_value_group(tr("Speed of the train"), "v", _speed_label, _unit_label("km/h")))
	readout.add_child(_value_group(tr("Time since the start, and of the whole run"), "t", _time_label, _length_label))
	for label: Label in [_time_label, _station_label, _speed_label]:
		label.text = EMPTY_READOUT
	transport.add_child(_gap())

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
	_rate.fit_to_longest_item = false
	_rate.custom_minimum_size.x = RATE_PX
	transport.add_child(_rate)

	_options = _transport_button("radial_more", tr("Train, loop and level crossings"), toggle_options)
	_options.name = "RunOptions"
	transport.add_child(_options)
	_build_options()

	_scrub = TimelineScrub.new()
	_scrub.name = "Scrub"
	_scrub.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scrub.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_scrub.visible = false
	_scrub.drag_started.connect(_on_drag_started)
	_scrub.scrubbed.connect(_on_scrubbed)
	_scrub.drag_ended.connect(_on_drag_ended)
	_scrub.key_stepped.connect(_on_scrub_key_stepped)
	add_child(_scrub)

	_hint = Label.new()
	_hint.name = "Hint"
	_hint.theme_type_variation = &"MutedLabel"
	_hint.text = tr("Compute runs on the Run tab, or open a COYPU run, to play a train here")
	_hint.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_hint.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_hint.visible = true
	add_child(_hint)
	_show_play_state()


## The run's choices: a small window that closes when something else is clicked.
func _build_options() -> void:
	_options_popup = PopupPanel.new()
	_options_popup.name = "RunOptionsPopup"
	_options_popup.popup_hide.connect(func() -> void: _options_hidden_msec = Time.get_ticks_msec())
	add_child(_options_popup)
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 8)
	_options_popup.add_child(column)
	var caption := Label.new()
	caption.name = "Caption"
	caption.text = tr("Train", "the train that runs")
	column.add_child(caption)
	_picker = OptionButton.new()
	_picker.name = "RunPicker"
	_picker.focus_mode = Control.FOCUS_ALL
	_picker.tooltip_text = tr("Run to play")
	_picker.accessibility_name = tr("Run to play")
	_picker.fit_to_longest_item = false
	_picker.clip_text = true
	_picker.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_picker.custom_minimum_size.x = PICKER_PX
	_picker.item_selected.connect(_on_picker_selected)
	column.add_child(_picker)
	# T-255: the filter under the picker, shown with more than FILTER_AFTER_RUNS runs
	_filter_button = MenuButton.new()
	_filter_button.name = "RunFilter"
	_filter_button.text = tr("Filter")
	_filter_button.tooltip_text = tr("Show only the runs of one vehicle, tier or direction")
	_filter_button.flat = false
	_filter_button.visible = false
	_filter_button.focus_mode = Control.FOCUS_ALL
	_filter_button.get_popup().id_pressed.connect(_on_filter_chosen)
	column.add_child(_filter_button)
	_loop = CheckBox.new()
	_loop.name = "Loop"
	_loop.text = tr("Loop the run")
	_loop.toggled.connect(_on_loop_toggled)
	column.add_child(_loop)
	_crossings = CheckBox.new()
	_crossings.name = "LevelCrossing"
	_crossings.text = tr("Level crossings close for the train")
	_crossings.set_pressed_no_signal(true)
	_crossings.toggled.connect(func(on: bool) -> void: crossings_toggled.emit(on))
	_crossings.visible = false
	column.add_child(_crossings)
	for control: Control in [_picker, _filter_button, _loop, _crossings]:
		control.set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)


## Opens the run's choices over the button, at the right edge of `by` (the button itself by default), or closes them.
func toggle_options(by: Control = null) -> void:
	if _options_popup.visible:
		_options_popup.hide()
		_options_hidden_msec = -REOPEN_GUARD_MSEC
		return
	if not _has_run or Time.get_ticks_msec() - _options_hidden_msec < REOPEN_GUARD_MSEC:
		return
	var anchor := by if by != null else _options as Control
	_options_popup.reset_size()
	var rect := anchor.get_global_rect()
	var wanted := Vector2(_options_popup.get_contents_minimum_size())
	var room := Vector2(anchor.get_viewport_rect().size)
	var at := Vector2(clampf(rect.end.x - wanted.x, 0.0, maxf(room.x - wanted.x, 0.0)), maxf(rect.position.y - wanted.y - 4.0, 0.0))
	_options_popup.popup(Rect2i(Vector2i(at) + _screen_offset(anchor), Vector2i(wanted)))
	if not _picker.disabled:
		_picker.grab_focus()
	else:
		_loop.grab_focus()


## A popup that is a window of its own is placed on the screen, an embedded one in its window.
static func _screen_offset(control: Control) -> Vector2i:
	var window := control.get_window()
	return Vector2i.ZERO if window.gui_embed_subwindows else window.position


func options_popup() -> PopupPanel:
	return _options_popup


func options_button() -> Button:
	return _options


## The transport row: in this bar, or where [method place_head] put it.
func head() -> HBoxContainer:
	return _head


## Shows the transport row over this bar, in the row `above` pixels high that holds the shell's tabs, at its right end.
func place_head(above: float) -> void:
	_head_above = above
	if _head_holder == null:
		_head_holder = Control.new()
		_head_holder.name = "Head"
		_head_holder.mouse_filter = Control.MOUSE_FILTER_IGNORE
		add_child(_head_holder)
		move_child(_head_holder, 0)
		_head.reparent(_head_holder, false)
		_head_holder.resized.connect(_place_head)
	_place_head()


## Leaves values out of the row until it fits `room`: the whole time first, then the time, the speed and the chainage. The buttons stay.
## Returns the row's width.
func fit_head(room: float) -> float:
	var clock := _time_label.get_parent() as Control
	var speed := _speed_label.get_parent() as Control
	var station := _station_label.get_parent() as Control
	for part: Control in [_length_label, clock, speed, station]:
		part.visible = true
	_apply_widths()
	for part: Control in [_length_label, clock, speed, station]:
		if _head.get_combined_minimum_size().x <= room:
			break
		part.visible = false
		if part == _length_label:
			_reserve(_time_label, _time_sample())
	return _head.get_combined_minimum_size().x


func _place_head() -> void:
	var wanted := _head.get_combined_minimum_size()
	_head.size = wanted
	_head.position = Vector2(_head_holder.size.x - wanted.x, (_head_above - wanted.y) * 0.5 - _head_above).round()


static func _gap() -> Control:
	var gap := Control.new()
	gap.custom_minimum_size.x = READOUT_GAP_PX - GROUP_GAP_PX
	gap.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return gap


## "km 15.758", "v 0 km/h": the symbol in italics, the value, and what stands after it.
func _value_group(tip: String, symbol: String, value: Label, unit: Label) -> HBoxContainer:
	var group := HBoxContainer.new()
	group.name = String(value.name) + "Group"
	group.add_theme_constant_override(&"separation", VALUE_GAP_PX)
	group.alignment = BoxContainer.ALIGNMENT_END
	group.mouse_filter = Control.MOUSE_FILTER_PASS
	group.tooltip_text = tip
	var mark := Label.new()
	mark.name = "Symbol"
	mark.theme_type_variation = &"SymbolLabel"
	mark.text = symbol
	group.add_child(mark)
	group.add_child(value)
	if unit != null:
		group.add_child(unit)
	return group


func _value_label(label_name: String) -> Label:
	var label := Label.new()
	label.name = label_name
	label.theme_type_variation = &"ReadoutValue"
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	return label


static func _unit_label(text: String) -> Label:
	var label := Label.new()
	label.theme_type_variation = &"UnitLabel"
	label.text = text
	return label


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


## The readout's fixed widths, measured in the theme's font, so the row does not move while the values change. Measured at bind and
## when the theme changes (T-141): before the theme is applied the fonts are not the ones the bar shows.
func _apply_widths() -> void:
	if _time_label == null:
		return
	_reserve(_time_label, _time_sample())
	_reserve(_station_label, _station_sample())
	_reserve(_speed_label, SPEED_SAMPLE)


## Keeps room for `sample` before the group's symbol, so the value stands close to its symbol and its unit does not move.
func _reserve(value: Label, sample: String) -> void:
	var group := value.get_parent() as HBoxContainer
	var width := 0.0
	var parts := 0
	for part: Label in group.get_children():
		if not part.visible:
			continue
		width += _text_width(sample if part == value else part.text, part)
		parts += 1
	group.custom_minimum_size.x = width + VALUE_GAP_PX * (parts - 1)


## The widest time the bound run can show: its duration, written as the readout writes it. The no-run dash without a run.
func _time_sample() -> String:
	if not _has_run:
		return EMPTY_READOUT
	return Fmt.duration(_controller.duration(), true)


## The widest station the bound run can show, in the same way.
func _station_sample() -> String:
	if not _has_run:
		return EMPTY_READOUT
	var run := _controller.run_table()
	return Fmt.number(maxf(absf(run.station_at(0.0)), absf(run.station_at(run.duration()))) / 1000.0, 3)


## Sets the transport buttons' icon size (T-141): the preset's `icon_size_px`, as the ribbon's icons take it.
func set_icon_size(px: int) -> void:
	_icon_px = px
	for button: Button in _transport_buttons:
		button.add_theme_constant_override(&"icon_max_width", px)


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


func crossings_button() -> CheckBox:
	return _crossings


## Shows the level crossings' switch: only while the bound run meets one.
func set_crossings_shown(shown: bool) -> void:
	_crossings.visible = shown


func rate_menu() -> OptionButton:
	return _rate


## The run picker (T-146 D).
func run_picker() -> OptionButton:
	return _picker


func loop_button() -> CheckBox:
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

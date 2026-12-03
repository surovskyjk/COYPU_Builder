class_name TimelineBar
extends VBoxContainer
## The Timeline tab's content (T-141): the transport row (to start, previous stop, play or pause, next stop, to end; the rate menu; the
## loop toggle; the readout of time, station, speed and the run's name) above the scrub row ([TimelineScrub]).
##
## The bar is one client of [PlaybackController] (ADR 0011): every change goes through the controller's transport, and the bar holds
## no clock of its own. It follows the controller's time and state through the EventBus, and writes a readout only when its displayed
## value changes, so a frame of play rewrites at most one text per value and repaints nothing but the playhead. Without a bound run it
## shows one hint and disables its controls; it enables itself when a playback is bound.

const HINT_TEXT := "Open a COYPU run to play it here"
const UNNAMED_STOP := "Stop"
const EMPTY_READOUT := "—"
const HOVER_SEPARATOR := " · "
const RATE_SUFFIX := "×"
const BUTTON_PX := 28.0
const ROW_GAP_PX := 6
const GROUP_GAP_PX := 4
## The gap between two readout values (T-141): at least 12 px between them, even when a value fills its cell.
const READOUT_GAP_PX := 12
## The least room the run's name gets in the readout; less, and it is hidden (see [method _fit_name]).
const NAME_MIN_PX := 60.0
## The widest readout of each value, measured for the fixed widths: tabular figures are not in the font, so a width keeps the row from
## moving while the digits change. The time cell is sized from the bound run's duration, as the readout writes it (see [method _time_sample]).
const STATION_SAMPLE := "km 888.888"
const SPEED_SAMPLE := "888.8 km/h"

const _TIP_TO_START := "To start (Home)"
const _TIP_TO_END := "To end (End)"
const _TIP_PREVIOUS := "Previous stop (Ctrl+Left)"
const _TIP_NEXT := "Next stop (Ctrl+Right)"
const _TIP_PLAY := "Play (Space)"
const _TIP_PAUSE := "Pause (Space)"
const _TIP_RATE := "Playback rate ([ and ] step through them)"
const _TIP_LOOP := "Loop the run"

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
var _readout: HBoxContainer
var _time_label: Label
var _station_label: Label
var _speed_label: Label
var _name_label: Label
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


func _exit_tree() -> void:
	if EventBus.playback_time_changed.is_connected(_on_playback_moved):
		EventBus.playback_time_changed.disconnect(_on_playback_moved)
	if EventBus.playback_state_changed.is_connected(_on_playback_state_changed):
		EventBus.playback_state_changed.disconnect(_on_playback_state_changed)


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
		_scrub.bind_run(run, controller.stop_times())
		_show_name(_display_name(run.run_id()))
		_read_rate_and_loop()
		_sync()
	else:
		_scrub.unbind_run()
		_show_name("")
		for label: Label in [_time_label, _station_label, _speed_label]:
			_set_text(label, EMPTY_READOUT)
		_playing_shown = false
		_show_play_state()
		# With no run the menu shows the normal rate, and the loop is off.
		_rate.select(_nearest_rate_index(1.0))
		_loop.set_pressed_no_signal(false)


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
		_set_text(_time_label, "%s / %s" % [format_time(t), format_time(_controller.duration())])

	var station := _controller.lead_station()
	var station_key := roundi(station)
	if station_key != _station_key:
		_station_key = station_key
		_formats += 1
		_set_text(_station_label, ProfilePanel.format_km(station))

	var speed := _controller.current_speed()
	var speed_key := roundi(maxf(speed, 0.0) * 36.0)
	if speed_key != _speed_key:
		_speed_key = speed_key
		_formats += 1
		_set_text(_speed_label, format_speed(speed))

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


## The run's name in the readout: the name of the run, else the name of its trainset, and nothing when both are empty (T-141).
func _display_name(run_id: String) -> String:
	var name := _run_name(run_id)
	if name.is_empty() and _controller != null:
		name = _controller.trainset_name()
	return name


## Shows the run's name, with the full name as its tooltip, since a long name is clipped.
func _show_name(name: String) -> void:
	_set_text(_name_label, name)
	_name_label.tooltip_text = name


## The play button shows pause while the run plays, and play otherwise.
func _show_play_state() -> void:
	_play.icon = Ribbon.load_icon("pause" if _playing_shown else "play")
	_play.tooltip_text = _TIP_PAUSE if _playing_shown else _TIP_PLAY


func _set_enabled(on: bool) -> void:
	for button: Button in _transport_buttons:
		button.disabled = not on
	_rate.disabled = not on
	_loop.disabled = not on


func _run_name(run_id: String) -> String:
	for summary: Variant in Session.runs():
		if summary is Dictionary and String((summary as Dictionary).get("run_id", "")) == run_id:
			return String((summary as Dictionary).get("name", "")).strip_edges()
	return ""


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

	_to_start = _transport_button("to_start", _TIP_TO_START, _on_to_start)
	_previous = _transport_button("previous_stop", _TIP_PREVIOUS, _on_previous)
	_play = _transport_button("play", _TIP_PLAY, _on_play)
	_next = _transport_button("next_stop", _TIP_NEXT, _on_next)
	_to_end = _transport_button("to_end", _TIP_TO_END, _on_to_end)
	for button: Button in [_to_start, _previous, _play, _next, _to_end]:
		transport.add_child(button)

	_rate = OptionButton.new()
	_rate.name = "Rate"
	_rate.focus_mode = Control.FOCUS_NONE
	_rate.tooltip_text = _TIP_RATE
	for i in PlaybackController.RATES.size():
		_rate.add_item(format_rate(float(PlaybackController.RATES[i])), i)
	_rate.select(_nearest_rate_index(1.0))
	_rate.item_selected.connect(_on_rate_selected)
	transport.add_child(_rate)

	_loop = _transport_button("loop", _TIP_LOOP, Callable())
	_loop.toggle_mode = true
	_loop.toggled.connect(_on_loop_toggled)
	transport.add_child(_loop)

	# The readout: its values sit READOUT_GAP_PX apart, and the run's name takes what the row has left.
	var readout := HBoxContainer.new()
	readout.name = "Readout"
	readout.add_theme_constant_override(&"separation", READOUT_GAP_PX)
	readout.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	readout.resized.connect(_fit_name)
	transport.add_child(readout)
	_readout = readout
	_time_label = _readout_label("Time")
	_station_label = _readout_label("Station")
	_speed_label = _readout_label("Speed")
	_station_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_speed_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_name_label = _readout_label("RunName")
	_name_label.clip_text = true
	_name_label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_name_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_name_label.custom_minimum_size.x = 0.0
	for label: Label in [_time_label, _station_label, _speed_label]:
		label.text = EMPTY_READOUT
	for label: Label in [_time_label, _station_label, _speed_label, _name_label]:
		readout.add_child(label)
	_show_play_state()

	_scrub = TimelineScrub.new()
	_scrub.name = "Scrub"
	_scrub.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scrub.drag_started.connect(_on_drag_started)
	_scrub.scrubbed.connect(_on_scrubbed)
	_scrub.drag_ended.connect(_on_drag_ended)
	add_child(_scrub)

	_hint = Label.new()
	_hint.name = "Hint"
	_hint.theme_type_variation = &"MutedLabel"
	_hint.text = HINT_TEXT
	_hint.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_hint.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_hint.visible = true
	add_child(_hint)
	_scrub.visible = false


## A transport button: an icon with a tooltip, no keyboard focus (so Space is never taken by a focused button), and the ribbon's look.
func _transport_button(icon_name: String, tip: String, handler: Callable) -> Button:
	var button := Button.new()
	button.name = icon_name.capitalize().replace(" ", "")
	button.theme_type_variation = &"RibbonButton"
	button.icon = Ribbon.load_icon(icon_name)
	button.focus_mode = Control.FOCUS_NONE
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
	_fit_name()


## The run's name shows in what the readout has left after the three values, and is hidden when that is less than [constant NAME_MIN_PX]:
## a name cut to one letter reads as an error. The text is kept, so the name is back when the window is wide enough (T-141).
func _fit_name() -> void:
	if _readout == null or _name_label == null:
		return
	var values := 0.0
	for label: Label in [_time_label, _station_label, _speed_label]:
		values += label.get_combined_minimum_size().x
	var free := _readout.size.x - values - READOUT_GAP_PX * 3.0
	_name_label.visible = free >= NAME_MIN_PX


## The widest time readout the bound run can show: its duration, written as the readout writes it, twice. The no-run dash without a run.
func _time_sample() -> String:
	if not _has_run:
		return EMPTY_READOUT
	var end := format_time(_controller.duration())
	return "%s / %s" % [end, end]


## Sets the transport buttons' icon size (T-141): the preset's `icon_size_px`, as the ribbon's icons take it.
func set_icon_size(px: int) -> void:
	_icon_px = px
	for button: Button in _transport_buttons:
		button.add_theme_constant_override(&"icon_max_width", px)


func _text_width(sample: String, label: Label) -> float:
	var font := label.get_theme_font(&"font")
	var font_size := label.get_theme_font_size(&"font_size")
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


func rate_menu() -> OptionButton:
	return _rate


func loop_button() -> Button:
	return _loop


func time_label() -> Label:
	return _time_label


func station_label() -> Label:
	return _station_label


func speed_label() -> Label:
	return _speed_label


func name_label() -> Label:
	return _name_label


## Whether the transport controls take input: false without a run.
func controls_enabled() -> bool:
	return not _play.disabled


func transport_buttons() -> Array[Button]:
	return _transport_buttons


# --- text ---------------------------------------------------------------------------------------------------------------

## "m:ss.s" below an hour, "h:mm:ss" from one hour up. Non-negative; the tenth is rounded.
static func format_time(seconds: float) -> String:
	var tenths := maxi(roundi(maxf(seconds, 0.0) * 10.0), 0)
	if tenths >= 36000:
		var whole := tenths / 10
		return "%d:%02d:%02d" % [whole / 3600, (whole / 60) % 60, whole % 60]
	var minutes := tenths / 600
	var rest := tenths % 600
	return "%d:%02d.%d" % [minutes, rest / 10, rest % 10]


## The axis label of a tick: "m:ss", or "h:mm:ss" from one hour up. Whole seconds, rounded down.
static func format_tick(seconds: float) -> String:
	var whole := maxi(int(floorf(maxf(seconds, 0.0))), 0)
	if whole >= 3600:
		return "%d:%02d:%02d" % [whole / 3600, (whole / 60) % 60, whole % 60]
	return "%d:%02d" % [whole / 60, whole % 60]


## "0.25×", "0.5×", "1×" up to "16×".
static func format_rate(rate: float) -> String:
	if is_equal_approx(rate, roundf(rate)):
		return "%d%s" % [roundi(rate), RATE_SUFFIX]
	var text := "%.2f" % rate
	while text.ends_with("0"):
		text = text.left(text.length() - 1)
	return text + RATE_SUFFIX


## The speed of `metres_per_second` in km/h, one decimal: "72.4 km/h".
static func format_speed(metres_per_second: float) -> String:
	return "%.1f km/h" % (maxf(metres_per_second, 0.0) * 3.6)


## The dwell of a stop: "30 s", or "2.5 s" for a fraction.
static func format_dwell(seconds: float) -> String:
	if is_equal_approx(seconds, roundf(seconds)):
		return "%d s" % roundi(seconds)
	return "%.1f s" % seconds


## The tooltip of a stop marker: "Kralupy nad Vltavou — km 13.000, dwell 30 s". An unnamed stop reads "Stop — km …".
static func stop_text(stop: Dictionary) -> String:
	var name := String(stop.get("name", "")).strip_edges()
	var head := name if not name.is_empty() else UNNAMED_STOP
	return "%s — %s, dwell %s" % [
		head,
		ProfilePanel.format_km(float(stop.get("station_m", 0.0))),
		format_dwell(float(stop.get("dwell_s", 0.0))),
	]


## The scrub row's hover tooltip: the time and the station under the pointer.
static func hover_text(seconds: float, station: float) -> String:
	return format_time(seconds) + HOVER_SEPARATOR + ProfilePanel.format_km(station)

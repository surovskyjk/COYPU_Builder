class_name XrPanelUi
extends Control
## The controls of the wrist panel (T-238, contract 1; ADR 0026 §4), built in code for the panel's [SubViewport] of 1024 × 768 px. It owns
## no behaviour: each control emits a signal, and the rig calls the same APIs the desktop does. Its texts go through `tr()` and its numbers
## through [Fmt].
##
## - the playback: Play or Pause, slower and faster, with the current rate;
## - the station jump: a number pad that types a chainage in km, and Go;
## - the viewpoint: Cab, Walk and Table;
## - the tools: Measure and Markup (T-239), whose page ([XrMarkupPanel]) covers the panel while a markup is made;
## - the table's scale: the presets 1:200 to 1:5 000 and the scale in use, enabled in the table-top (T-238 B);
## - the measurement: Clear and the distance with its horizontal part and its height difference (T-238 B);
## - Recentre and Leave VR;
## - a line with the last second's p99 of the GPU and CPU frame times.

signal play_pressed()
signal slower_pressed()
signal faster_pressed()
## Go was pressed with the chainage `station_m` typed, in metres.
signal station_entered(station_m: float)
## A viewpoint button: `cab`, `walk` or `table`.
signal viewpoint_pressed(viewpoint: StringName)
signal recentre_pressed()
signal leave_pressed()
## Measure was pressed: it switches measuring on or off.
signal measure_pressed()
## Clear was pressed: the measurement goes.
signal clear_pressed()
## A scale preset was pressed: 1 : `denominator`.
signal scale_chosen(denominator: int)
## Markup was pressed: it switches markups on or off (T-239).
signal markup_pressed()

const SIZE_PX := Vector2i(1024, 768)
const FONT_PX := 30
const BUTTON_PX := Vector2(132, 66)
const MARGIN_PX := 18
## The longest chainage the pad takes, in characters.
const ENTRY_MAX := 8
const CAB := &"cab"
const WALK := &"walk"
const TABLE := &"table"
const READOUT_FONT_PX := 24
const BACKGROUND := Color(0.08, 0.09, 0.11, 0.92)
const HIGHLIGHT := Color(0.25, 0.85, 1.0)

var _entry := ""
var _buttons := {}  # node name -> Button
var _rate: Label
var _station: Label
var _timing: Label
var _scale: Label
var _readout: Label
var _viewpoint := &""
var _marked := false
var _scale_shown := -1.0
var _scale_enabled := true
var _measuring := false
var _measure_marked := false
var _markup := false
var _markup_page := XrMarkupPanel.new()


func _init() -> void:
	name = "XrPanelUi"
	size = Vector2(SIZE_PX)
	mouse_filter = Control.MOUSE_FILTER_STOP
	var theme_here := Theme.new()
	theme_here.default_font_size = FONT_PX
	theme = theme_here
	var background := ColorRect.new()
	background.name = "Background"
	background.color = BACKGROUND
	background.set_anchors_preset(Control.PRESET_FULL_RECT)
	background.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(background)
	var margin := MarginContainer.new()
	margin.name = "Margin"
	margin.set_anchors_preset(Control.PRESET_FULL_RECT)
	for side: String in ["left", "right", "top", "bottom"]:
		margin.add_theme_constant_override("margin_" + side, MARGIN_PX)
	add_child(margin)
	var rows := VBoxContainer.new()
	rows.name = "Rows"
	rows.add_theme_constant_override(&"separation", 10)
	margin.add_child(rows)

	var transport := _strip(rows, "Transport")
	_button(transport, "Play", tr("Play"), play_pressed.emit)
	_button(transport, "Slower", "−", slower_pressed.emit)
	_rate = _label(transport, "Rate")
	_rate.custom_minimum_size = Vector2(110, 0)
	_rate.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_button(transport, "Faster", "+", faster_pressed.emit)

	var station := _strip(rows, "StationRow")
	var pad := GridContainer.new()
	pad.name = "Pad"
	pad.columns = 3
	station.add_child(pad)
	for key: String in ["7", "8", "9", "4", "5", "6", "1", "2", "3", ".", "0"]:
		_button(pad, "Key" + ("Point" if key == "." else key), Fmt.number(0.5, 1).substr(1, 1) if key == "." else key, _type.bind(key))
	_button(pad, "Back", "⌫", _back)
	var entry := VBoxContainer.new()
	entry.name = "Entry"
	station.add_child(entry)
	_label(entry, "StationCaption").text = tr("Station")
	_station = _label(entry, "StationEntry")
	_station.custom_minimum_size = Vector2(300, 0)
	_button(entry, "Go", tr("Go"), _go)

	var views := _strip(rows, "Viewpoints")
	_button(views, "Cab", tr("Cab"), viewpoint_pressed.emit.bind(CAB))
	_button(views, "Walk", tr("Walk"), viewpoint_pressed.emit.bind(WALK))
	_button(views, "Table", tr("Table", "table-top"), viewpoint_pressed.emit.bind(TABLE))
	_button(views, "Measure", tr("Measure"), measure_pressed.emit)
	_button(views, "Markup", tr("Markup"), markup_pressed.emit)

	var scales := _strip(rows, "Scales")
	for preset: int in TableGesture.PRESETS:
		_button(scales, "Scale%d" % preset, scale_text(preset), scale_chosen.emit.bind(preset))
	_scale = _label(scales, "Scale")
	_scale.custom_minimum_size = Vector2(150, 0)
	_scale.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER

	var measuring := _strip(rows, "Measurement")
	_button(measuring, "Clear", tr("Clear"), clear_pressed.emit)
	_readout = _label(measuring, "Readout")
	_readout.add_theme_font_size_override(&"font_size", READOUT_FONT_PX)

	var session := _strip(rows, "Session")
	_button(session, "Recentre", tr("Recentre"), recentre_pressed.emit)
	_button(session, "LeaveVr", tr("Leave VR"), leave_pressed.emit)

	_timing = _label(rows, "Timing")
	# The markup page covers the controls while a markup is made (T-239).
	add_child(_markup_page)
	set_rate(1.0)
	set_timing({})
	set_table_scale(TableGesture.DEFAULT_DENOMINATOR, false)
	set_measuring(false, "")
	_show_entry()


## The button named `button_name` (`Play`, `Slower`, `Faster`, `Key0` … `Key9`, `KeyPoint`, `Back`, `Go`, `Cab`, `Walk`, `Table`,
## `Measure`, `Markup`, `Scale200` … `Scale5000`, `Clear`, `Recentre`, `LeaveVr`), or null.
func button(button_name: String) -> Button:
	return _buttons.get(button_name)


## The centre of the control `control_name`, in the panel's pixels.
func centre_of(control_name: String) -> Vector2:
	var control: Control = _buttons.get(control_name)
	if control == null:
		return Vector2(-1.0, -1.0)
	return control.get_global_rect().get_center()


func set_playing(playing: bool) -> void:
	var caption := tr("Pause") if playing else tr("Play")
	var play: Button = _buttons["Play"]
	if play.text != caption:
		play.text = caption


## The rate, as the transport shows it: "2×".
func set_rate(rate: float) -> void:
	var shown := Fmt.number(rate, -1) + "×"
	if _rate.text != shown:
		_rate.text = shown


func rate_text() -> String:
	return _rate.text


## Enables the Cab button, or disables it with the sentence `reason` as its tooltip.
func set_cab_enabled(enabled: bool, reason: String = "") -> void:
	var cab: Button = _buttons["Cab"]
	var tip := "" if enabled else reason
	if cab.disabled == enabled or cab.tooltip_text != tip:
		cab.disabled = not enabled
		cab.tooltip_text = tip


## Marks the viewpoint in use: `cab`, `walk`, or empty for none.
func set_viewpoint(viewpoint: StringName) -> void:
	if viewpoint == _viewpoint and _marked:
		return
	_viewpoint = viewpoint
	_marked = true
	for key: String in ["Cab", "Walk", "Table"]:
		var chosen := StringName(key.to_lower()) == viewpoint
		(_buttons[key] as Button).add_theme_color_override(&"font_color", HIGHLIGHT if chosen else Color.WHITE)


func viewpoint() -> StringName:
	return _viewpoint


## A scale as the panel writes it: "1:5 000".
static func scale_text(denominator: float) -> String:
	return TranslationServer.translate("1:%s") % Fmt.count(roundi(denominator), true)


## Shows the table's scale, 1 : `denominator`, and enables the presets while the table-top is in use.
func set_table_scale(denominator: float, enabled: bool) -> void:
	if denominator != _scale_shown:
		_scale_shown = denominator
		_scale.text = scale_text(denominator)
	if enabled != _scale_enabled:
		_scale_enabled = enabled
		for preset: int in TableGesture.PRESETS:
			var button: Button = _buttons["Scale%d" % preset]
			button.disabled = not enabled
			button.tooltip_text = "" if enabled else tr("The scale is for the table-top. Press Table first.")


func scale_shown() -> String:
	return _scale.text


## Marks Measure while measuring is on, and shows `readout`: the measurement, or what to do next.
func set_measuring(on: bool, readout: String) -> void:
	if on != _measuring or not _measure_marked:
		_measuring = on
		_measure_marked = true
		(_buttons["Measure"] as Button).add_theme_color_override(&"font_color", HIGHLIGHT if on else Color.WHITE)
	if _readout.text != readout:
		_readout.text = readout


func is_measuring() -> bool:
	return _measuring


## Marks Markup while markups are on (T-239).
func set_markup(on: bool) -> void:
	_markup = on
	(_buttons["Markup"] as Button).add_theme_color_override(&"font_color", HIGHLIGHT if on else Color.WHITE)


func is_markup_on() -> bool:
	return _markup


## The markup page (T-239), hidden until a markup is pinned.
func markup_page() -> XrMarkupPanel:
	return _markup_page


func readout_text() -> String:
	return _readout.text


## The timing line from [method FrameTimingMonitor.live]: the GPU's p99 and the larger of the two CPU p99s, in ms.
func set_timing(live: Dictionary) -> void:
	var gpu := float(live.get("gpu_ms", 0.0))
	var cpu := maxf(float(live.get("cpu_main_ms", 0.0)), float(live.get("cpu_render_ms", 0.0)))
	_timing.text = tr("Last second, p99: GPU %s ms, CPU %s ms") % [Fmt.number(gpu, 1), Fmt.number(cpu, 1)]


func timing_text() -> String:
	return _timing.text


## The chainage typed so far, as typed ("13.45"), "" for none.
func entry() -> String:
	return _entry


func _type(key: String) -> void:
	if _entry.length() >= ENTRY_MAX or (key == "." and _entry.contains(".")):
		return
	_entry += key
	_show_entry()


func _back() -> void:
	_entry = _entry.left(-1)
	_show_entry()


func _go() -> void:
	if _entry.is_empty() or _entry == ".":
		return
	var station_m := _entry.to_float() * 1000.0
	_entry = ""
	_show_entry()
	station_entered.emit(station_m)


func _show_entry() -> void:
	var separator := Fmt.number(0.5, 1).substr(1, 1)
	_station.text = tr("km %s") % (_entry.replace(".", separator) if not _entry.is_empty() else "–")


func _strip(parent: Control, row_name: String) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.name = row_name
	row.add_theme_constant_override(&"separation", 10)
	parent.add_child(row)
	return row


func _label(parent: Control, label_name: String) -> Label:
	var label := Label.new()
	label.name = label_name
	label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	parent.add_child(label)
	return label


func _button(parent: Control, button_name: String, caption: String, action: Callable) -> Button:
	var made := Button.new()
	made.name = button_name
	made.text = caption
	made.custom_minimum_size = BUTTON_PX
	made.focus_mode = Control.FOCUS_NONE
	if action.is_valid():
		made.pressed.connect(action)
	parent.add_child(made)
	_buttons[button_name] = made
	return made

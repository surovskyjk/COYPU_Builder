class_name XrPanelUi
extends Control
## The controls of the panel in VR (T-238, contract 1; T-313, contract 4), built in code for the panel's [SubViewport] of 1024 × 768 px. It
## owns no behaviour: each control emits a signal, and the rig calls the same APIs the desktop does. Its texts go through `tr()` and its
## numbers through [Fmt].
##
## Pages, one at a time, under a row of tabs:
## - **Place** (T-355): the strip along the line ([XrLineStrip]) that the ray chooses a place on, Go here, the ways to see it, and the
##   playback. Two more pages are reached from it: the list of the places ([XrPlaces]), five at a time, and the number pad;
## - **Map** (T-328): the map and the live figures ([XrMapPage]), with a page for which figures show;
## - **Tools**: Measure and its result, Markup (T-239), and the scale of the model on the table;
## - **Look**: the comfort and the reading choices ([constant CHOICES]), and the last second's frame times;
## - **Help**: every button of both controllers in the present mode, from [XrActions], Show me how and Take the tour.
## The welcome, the steps of Show me how and the chapters of the tour ([XrGuidePages]) and a markup's page ([XrMarkupPanel]) cover the whole panel.
##
## Under every page are Recentre and Leave VR, with a line of status: why a button is disabled while the ray is on it, or what is wrong.

signal play_pressed()
signal slower_pressed()
signal faster_pressed()
## Go was pressed with the chainage `station_m` typed, or a place was pressed, in metres.
signal station_entered(station_m: float)
## A viewpoint button: `cab`, `front`, `walk` or `table`.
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
## A comfort or reading choice was pressed, one of [constant CHOICES]: it goes to its next value.
signal choice_pressed(choice: StringName)
## The panel is to stand in the room, or to go back to the wrist.
signal place_pressed()
signal show_me_pressed()
## Take the tour was pressed on Help (T-325).
signal tour_pressed()
## The ray came onto a button that can be pressed, and a button was pressed: the hand feels both.
signal hovered()
signal pressed_any()

const SIZE_PX := XrPanelStyle.SIZE_PX
const CAB := &"cab"
const FRONT := &"front"
const WALK := &"walk"
const TABLE := &"table"
const GO := &"go"
const PLACES := &"places"
const KEYPAD := &"keypad"
const TOOLS := &"tools"
const LOOK := &"look"
const HELP := &"help"
const MAP := &"map"
const FIGURES := &"figures"  # the choice of the map's figures, reached from the map
## A page without a tab: the page that opens it, and the button that does.
const OPENED_BY := {PLACES: [GO, "PlacesList"], KEYPAD: [GO, "Chainage"], FIGURES: [MAP, "MapChoose"]}
const TABS: Array[StringName] = [GO, MAP, TOOLS, LOOK, HELP]
## The longest chainage the pad takes, in characters.
const ENTRY_MAX := 8
const PLACES_SHOWN := 5
## The choices of Look and of the welcome: each button shows its value and goes to the next one.
const TURN := &"turn"
const VIGNETTE := &"vignette"
const HAND := &"hand"
const POSTURE := &"posture"
const TEXT_SIZE := &"text_size"
const LABELS := &"labels"
## T-340: how far the present mode draws, the closest scale of the table, and its edge. On Look alone.
const DISTANCE := &"distance"
const CLOSEST := &"closest"
const EDGE := &"edge"
const CHOICES: Array[StringName] = [TURN, VIGNETTE, HAND, POSTURE, TEXT_SIZE, LABELS]
const VIEW_CHOICES: Array[StringName] = [DISTANCE, CLOSEST, EDGE]
const SCALES_IN_ROW := 5
## A place this near to a stop is at the stop.
const AT_STOP_M := 50.0

var _entry := ""
var _buttons := {}  # node name -> Button
var _pages := {}  # page -> its Control
var _page := GO
var _strip := XrLineStrip.new()
var _stops: Array[Dictionary] = []
var _chosen := NAN  # the place the user pointed at, until the ride takes them there
var _train := NAN
var _place_text: Label
var _place_name: Label
var _train_text: Label
var _status_sign: TextureRect
var _header: HBoxContainer
var _footer: HBoxContainer
var _rate: Label
var _station: Label
var _timing: Label
var _scale: Label
var _readout: Label
var _status: Label
var _status_kept := ""
var _reason := ""
var _places: Array[Dictionary] = []
var _places_from := 0
var _places_count: Label
var _help_title: Label
var _help_columns := {}  # side -> its VBoxContainer
var _help_key := ""
var _choice_buttons := {}  # choice -> the buttons that show it
var _viewpoint := &""
var _scale_shown := -1.0
var _scale_enabled := true
var _closest := int(TableGesture.MIN_DENOMINATOR)
var _measuring := false
var _markup := false
var _markup_page := XrMarkupPanel.new()
var _guide_pages: XrGuidePages
var _hint := Panel.new()
var _map_page := XrMapPage.new()  # T-328


func _init() -> void:
	name = "XrPanelUi"
	size = Vector2(SIZE_PX)
	mouse_filter = Control.MOUSE_FILTER_STOP
	theme = XrPanelStyle.theme()
	var background := ColorRect.new()
	background.name = "Background"
	background.color = XrPanelStyle.BACKGROUND
	background.set_anchors_preset(Control.PRESET_FULL_RECT)
	background.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(background)
	_build_header()
	_build_footer()
	_build_go()
	_build_places()
	_build_keypad()
	_map_page.build(self)
	_add_page(MAP, "MapPage").add_child(_map_page)
	_map_page.build_choice(self, _add_page(FIGURES, "FiguresPage"))
	_build_tools()
	_build_look()
	_build_help()
	_guide_pages = XrGuidePages.new(self)
	add_child(_guide_pages)
	# The markup page covers the controls while a markup is made (T-239).
	add_child(_markup_page)
	for control: Button in _markup_page.buttons():
		_feel(control)
	_hint.name = "TourHint"
	_hint.add_theme_stylebox_override(&"panel", XrPanelStyle.block(Color.TRANSPARENT, XrTourMarks.COLOUR, 7))
	_hint.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hint.visible = false
	add_child(_hint)
	show_page(GO)
	set_rate(1.0)
	set_timing({})
	set_table_scale(TableGesture.DEFAULT_DENOMINATOR, false)
	set_measuring(false, "")
	set_places([])
	_show_entry()


## The button named `button_name`, or null. Every button of every page has a name: `Play`, `Cab`, `Key0` … `Key9`, `Measure`, `Scale200`,
## `Recentre`, `TabHelp`, `Place0` … `Place5`, `WelcomeWalk` and so on.
func button(button_name: String) -> Button:
	return _buttons.get(button_name)


func button_names() -> Array:
	return _buttons.keys()


## The centre of the control `control_name`, in the panel's pixels.
func centre_of(control_name: String) -> Vector2:
	var control: Control = _buttons.get(control_name)
	if control == null:
		return Vector2(-1.0, -1.0)
	return control.get_global_rect().get_center()


## The pages: which one shows, and showing one. An open guide's page stays above it.
func page() -> StringName:
	return _page


func show_page(wanted: StringName) -> void:
	if not _pages.has(wanted):
		return
	_page = wanted
	for key: StringName in _pages:
		(_pages[key] as Control).visible = key == wanted
	for tab in TABS:
		XrPanelStyle.mark(_buttons["Tab" + String(tab).capitalize()], tab == wanted or OPENED_BY.has(wanted) and OPENED_BY[wanted][0] == tab)


## Shows the page that holds the button `button_name`, as a user who looks for it would.
func reveal(button_name: String) -> void:
	for key: StringName in _pages:
		if (_pages[key] as Control).is_ancestor_of(_buttons.get(button_name)):
			show_page(key)


## Rings the way to the button `button_name` (T-325): the button itself where its page shows, else what
## opens its page; "" for none.
func set_hint(button_name: String) -> void:
	var target: Button = _buttons.get(button_name)
	if target != null and not target.is_visible_in_tree():
		for key: StringName in _pages:
			if (_pages[key] as Control).is_ancestor_of(target):
				var from: StringName = OPENED_BY[key][0] if OPENED_BY.has(key) else key
				target = _buttons[OPENED_BY[key][1]] if OPENED_BY.has(key) and _page == from else _buttons["Tab" + String(from).capitalize()]
				break
	_hint.visible = target != null
	var parent: Control = target if target != null else self
	if _hint.get_parent() == parent:
		return
	_hint.reparent(parent, false)
	_hint.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)


## The button [method set_hint] rings, or "".
func hinted() -> String:
	return String(_hint.get_parent().name) if _hint.visible else ""


## The button that goes to the place at `station_m`, or the one that turns the list towards it; "" when no place is there.
func place_button(station_m: float) -> String:
	for index in _places.size():
		if absf(float(_places[index]["station_m"]) - station_m) < 0.5:
			if index < _places_from:
				return "PlacesBack"
			return "PlacesNext" if index >= _places_from + PLACES_SHOWN else "Place%d" % (index - _places_from)
	return ""


## The map and the figures (T-328).
func map_page() -> XrMapPage:
	return _map_page


## The pages of the welcome, of Show me how and of the tour's chapters.
func guide_pages() -> XrGuidePages:
	return _guide_pages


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


## Enables the playback's buttons while a run is bound.
func set_playback_enabled(enabled: bool) -> void:
	for key: String in ["Play", "Slower", "Faster"]:
		_enable(_buttons[key], enabled, tr("There is no run to play. Load a run on the desktop first."))


## Enables the Cab and In front buttons, or disables them with the sentence `reason`.
func set_cab_enabled(enabled: bool, reason: String = "") -> void:
	_enable(_buttons["Cab"], enabled, reason)
	_enable(_buttons["Front"], enabled, reason)
	_guide_pages.set_cab_enabled(enabled, reason)


## Marks the viewpoint in use: `cab`, `front`, `walk`, `table`, or empty for none.
func set_viewpoint(viewpoint: StringName) -> void:
	_viewpoint = viewpoint
	for key: String in ["Cab", "Front", "Walk", "Table"]:
		XrPanelStyle.mark(_buttons[key], StringName(key.to_lower()) == viewpoint)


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
		_enable_scales()


## The closest scale the user allows, 1 : `denominator` (T-340): the presets that are closer say so.
func set_closest_scale(denominator: int) -> void:
	_closest = denominator
	_enable_scales()


func _enable_scales() -> void:
	for preset: int in TableGesture.PRESETS:
		var reason := tr("The scale is for the table-top. Press Table first.") if not _scale_enabled \
				else tr("Closer than the closest scale chosen in Settings, %s.") % scale_text(_closest)
		_enable(_buttons["Scale%d" % preset], _scale_enabled and preset >= _closest, reason)


func scale_shown() -> String:
	return _scale.text


## Marks Measure while measuring is on, and shows `readout`: the measurement, or what to do next.
func set_measuring(on: bool, readout: String) -> void:
	_measuring = on
	XrPanelStyle.mark(_buttons["Measure"], on)
	if _readout.text != readout:
		_readout.text = readout


func is_measuring() -> bool:
	return _measuring


## Marks Markup while markups are on (T-239).
func set_markup(on: bool) -> void:
	_markup = on
	XrPanelStyle.mark(_buttons["Markup"], on)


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


## The places of the list, each as [method XrPlaces.gather] gives it. The list starts at its first page when it changes.
func set_places(places: Array[Dictionary]) -> void:
	if places == _places and not places.is_empty():
		return
	_places = places.duplicate()
	_places_from = 0
	_show_places()


## The texts of the places shown now.
func shown_places() -> PackedStringArray:
	var out := PackedStringArray()
	for index in PLACES_SHOWN:
		var button_here: Button = _buttons["Place%d" % index]
		if button_here.visible:
			out.append(button_here.text)
	return out


## Shows the value of each choice, `{choice: text}`, on every button that has it.
func set_choices(values: Dictionary) -> void:
	for choice: StringName in values:
		for shown: Button in _choice_buttons.get(choice, []):
			if shown.text != String(values[choice]):
				shown.text = String(values[choice])


## Whether the panel stands in the room, for the caption of its button.
func set_placed(placed: bool) -> void:
	(_buttons["Place"] as Button).text = tr("To the wrist") if placed else tr("Put it here")


## The line at the panel's foot while no reason of a button is shown: a controller that is not seen, for instance. Empty for none.
func set_status(text: String) -> void:
	_status_kept = text
	_show_status()


func status_text() -> String:
	return _status.text


## Fills Help for the present mode: what each button of each controller does.
func set_help(mode: XrRig.Mode, pointing: StringName, tool: StringName) -> void:
	var key := "%d %s %s" % [mode, pointing, tool]
	if key == _help_key:
		return
	_help_key = key
	_help_title.text = mode_title(mode)
	for side: StringName in _help_columns:
		var column: VBoxContainer = _help_columns[side]
		for child in column.get_children():
			column.remove_child(child)
			child.free()
		var head := label_in(column, "Head")
		head.text = XrActions.side_name(side)
		head.add_theme_color_override(&"font_color", XrPanelStyle.HIGHLIGHT)
		for row in XrActions.rows(mode, side, pointing, tool):
			var line := note_in(column, String(row["id"]))
			line.text = tr("%s: %s") % [XrActions.control_name(row["control"], side), XrActions.sentence(row["id"])]


func help_text(side: StringName) -> String:
	var out := PackedStringArray()
	for child: Label in (_help_columns[side] as VBoxContainer).get_children():
		out.append(child.text)
	return "\n".join(out)


static func mode_title(mode: XrRig.Mode) -> String:
	match mode:
		XrRig.Mode.CAB:
			return TranslationServer.translate("In the cab")
		XrRig.Mode.FRONT:
			return TranslationServer.translate("In front of the train")
		XrRig.Mode.WALK:
			return TranslationServer.translate("Walking")
		XrRig.Mode.TABLE:
			return TranslationServer.translate("The model on the table")
	return TranslationServer.translate("Before you choose where to go")


## Shows the line from `start_m` to `end_m` on the strip, with its `curves` and the stops among the places; nothing where they are equal.
func set_line(start_m: float, end_m: float, curves: PackedVector2Array, places: Array[Dictionary]) -> void:
	_stops = places.filter(func(place: Dictionary) -> bool: return bool(place.get("stop", false)))
	if is_nan(_chosen) or _chosen < start_m or _chosen > end_m:
		_chosen = NAN
	_strip.set_line(start_m, end_m, curves, _stops)
	_strip.visible = _strip.has_line()
	_show_place()


## Where the run's train is and how fast it goes: NAN without one.
func set_train(station_m: float, speed_ms: float) -> void:
	_train = station_m
	var text := "" if is_nan(station_m) else tr("Train: %s km/h, %s") % [Fmt.count(roundi(maxf(speed_ms, 0.0) * 3.6)), Fmt.station(station_m)]
	if _train_text.text != text:
		_train_text.text = text
	_show_place()


## The place shown: the one the user chose, else the train's; NAN for none.
func place_shown() -> float:
	return _train if is_nan(_chosen) else _chosen


func strip() -> XrLineStrip:
	return _strip


## What the page says of the place shown: its chainage, and the stop there or the two it is between.
func place_texts() -> PackedStringArray:
	return PackedStringArray([_place_text.text, _place_name.text])


func _show_place() -> void:
	var at := place_shown()
	_strip.set_marks(at, _train)
	var text := tr("km %s") % "–" if is_nan(at) else Fmt.station(at)
	if _place_text.text != text:
		_place_text.text = text
	var about := tr("Point at the line to choose a place.") if is_nan(at) and _strip.has_line() else _about(at)
	if _place_name.text != about:
		_place_name.text = about
	_enable(_buttons["GoHere"], not is_nan(at), tr("Choose a place on the line first."))


## The stop at `station_m`, or the two stops it is between; "" past the last one.
func _about(station_m: float) -> String:
	var before := ""
	for stop: Dictionary in _stops:
		var away := float(stop["station_m"]) - station_m
		if absf(away) <= AT_STOP_M:
			return String(stop["name"])
		if away > 0.0:
			return tr("%s – %s") % [before, stop["name"]] if not before.is_empty() else ""
		before = String(stop["name"])
	return ""


func _choose(station_m: float) -> void:
	_chosen = station_m
	_show_place()


func _go_here() -> void:
	var at := place_shown()
	if is_nan(at):
		return
	if _viewpoint in [CAB, FRONT]:
		_chosen = NAN  # the train goes there with the user, and the handle stays with it
	station_entered.emit(at)


# --- building -----------------------------------------------------------------------------------------------------------------------

## A row of controls. The pages of the guide build with these four too.
func strip_in(parent: Control, row_name: String) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.name = row_name
	row.add_theme_constant_override(&"separation", XrPanelStyle.GAP_PX)
	parent.add_child(row)
	return row


func label_in(parent: Control, label_name: String) -> Label:
	var label := Label.new()
	label.name = label_name
	label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	parent.add_child(label)
	return label


## A line of smaller text that wraps.
func note_in(parent: Control, label_name: String) -> Label:
	var note := label_in(parent, label_name)
	note.add_theme_font_size_override(&"font_size", XrPanelStyle.NOTE_PX)
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	note.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	return note


## A button that fills its row, at least [constant XrPanelStyle.BUTTON_PX].
func button_in(parent: Control, button_name: String, caption: String, action: Callable, least := XrPanelStyle.BUTTON_PX) -> Button:
	var made := XrPanelStyle.PanelButton.new()
	made.name = button_name
	made.text = caption
	made.custom_minimum_size = least
	made.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	made.focus_mode = Control.FOCUS_NONE
	made.clip_text = true
	made.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	made.pressed.connect(action)
	parent.add_child(made)
	_buttons[button_name] = made
	_feel(made)
	return made


## A button that shows and changes `choice`.
func choice_in(parent: Control, prefix: String, choice: StringName) -> Button:
	var made := button_in(parent, prefix + String(choice).to_pascal_case(), "", choice_pressed.emit.bind(choice))
	if not _choice_buttons.has(choice):
		_choice_buttons[choice] = []
	(_choice_buttons[choice] as Array).append(made)
	return made


## A page over the whole panel or between the tabs and the foot, as a column.
static func column_of(page: Control, page_name: String, top_px: float, bottom_px: float) -> VBoxContainer:
	page.name = page_name
	page.set_anchors_preset(Control.PRESET_FULL_RECT)
	var column := VBoxContainer.new()
	column.name = "Rows"
	column.set_anchors_preset(Control.PRESET_FULL_RECT)
	column.offset_left = XrPanelStyle.MARGIN_PX
	column.offset_right = -XrPanelStyle.MARGIN_PX
	column.offset_top = top_px
	column.offset_bottom = -bottom_px
	column.add_theme_constant_override(&"separation", XrPanelStyle.GAP_PX)
	page.add_child(column)
	return column


func _build_header() -> void:
	_header = _bar("Header", Control.PRESET_TOP_WIDE)
	var captions := {GO: tr("Place", "the panel's page of a place on the line"), MAP: tr("Map"), TOOLS: tr("Tools"), LOOK: tr("Settings"), HELP: tr("Help")}
	for tab in TABS:
		_narrow(button_in(_header, "Tab" + String(tab).capitalize(), captions[tab], show_page.bind(tab)))
	_narrow(button_in(_header, "Place", tr("Put it here"), place_pressed.emit), [tr("To the wrist")])


## A button of the full header: room by the length of its caption (T-328).
static func _narrow(button: Button, captions: Array = []) -> void:
	var wide := 0.0
	for caption: String in captions + [button.text]:
		wide = maxf(wide, CoypuLook.font().get_string_size(caption, HORIZONTAL_ALIGNMENT_LEFT, -1, XrPanelStyle.FONT_PX).x)
	button.custom_minimum_size.x = maxf(ceilf(wide) + 18.0, 104.0)
	button.size_flags_stretch_ratio = button.text.length() + 3.0


func _build_footer() -> void:
	_footer = _bar("Footer", Control.PRESET_BOTTOM_WIDE)
	button_in(_footer, "Recentre", tr("Recentre"), recentre_pressed.emit, Vector2(210, XrPanelStyle.BUTTON_PX.y)).size_flags_horizontal = 0
	button_in(_footer, "LeaveVr", tr("Leave VR"), leave_pressed.emit, Vector2(210, XrPanelStyle.BUTTON_PX.y)).size_flags_horizontal = 0
	_status_sign = TextureRect.new()
	_status_sign.name = "StatusSign"
	_status_sign.texture = CoypuLook.sign_of(&"warning")
	_status_sign.modulate = XrPanelStyle.WARNING
	_status_sign.custom_minimum_size = Vector2.ONE * XrPanelStyle.FONT_PX
	_status_sign.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_status_sign.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_status_sign.visible = false
	_footer.add_child(_status_sign)
	_status = note_in(_footer, "Status")
	_status.max_lines_visible = 2
	_status.custom_minimum_size = Vector2(0, XrPanelStyle.BUTTON_PX.y)
	_status.add_theme_constant_override(&"line_spacing", -4)
	_status.add_theme_color_override(&"font_color", XrPanelStyle.WARNING)


func _bar(bar_name: String, preset: Control.LayoutPreset) -> HBoxContainer:
	var bar := strip_in(self, bar_name)
	bar.set_anchors_preset(preset)
	var top := preset == Control.PRESET_TOP_WIDE
	bar.offset_left = XrPanelStyle.MARGIN_PX
	bar.offset_right = -XrPanelStyle.MARGIN_PX
	bar.offset_top = XrPanelStyle.MARGIN_PX if top else -XrPanelStyle.MARGIN_PX - XrPanelStyle.BUTTON_PX.y
	bar.offset_bottom = bar.offset_top + XrPanelStyle.BUTTON_PX.y
	return bar


func _add_page(key: StringName, page_name: String) -> VBoxContainer:
	var page := Control.new()
	page.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(page)
	_pages[key] = page
	var edge := XrPanelStyle.MARGIN_PX + XrPanelStyle.BUTTON_PX.y + 16.0
	return column_of(page, page_name, edge, edge)


func _build_go() -> void:
	var rows := _add_page(GO, "GoPage")
	var place := strip_in(rows, "PlaceRow")
	place.add_theme_constant_override(&"separation", 2 * XrPanelStyle.GAP_PX)
	_place_text = label_in(place, "PlaceText")
	_place_text.add_theme_font_size_override(&"font_size", XrPanelStyle.TITLE_PX)
	_place_text.add_theme_font_override(&"font", CoypuLook.font(true))
	for note_name: String in ["PlaceName", "TrainText"]:
		var note := label_in(place, note_name)
		note.add_theme_font_size_override(&"font_size", XrPanelStyle.NOTE_PX)
		note.add_theme_color_override(&"font_color", XrPanelStyle.DIM)
	_place_name = place.get_node(^"PlaceName")
	_place_name.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_place_name.clip_text = true
	_place_name.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_train_text = place.get_node(^"TrainText")
	_strip.name = "Strip"
	_strip.visible = false
	_strip.chosen.connect(_choose)
	rows.add_child(_strip)
	var going := strip_in(rows, "Going")
	XrPanelStyle.main(button_in(going, "GoHere", tr("Go here"), _go_here))
	button_in(going, "PlacesList", tr("List of places"), show_page.bind(PLACES))
	button_in(going, "Chainage", tr("Chainage…"), show_page.bind(KEYPAD))
	var views := strip_in(rows, "Viewpoints")
	button_in(views, "Cab", tr("Cab"), viewpoint_pressed.emit.bind(CAB))
	button_in(views, "Front", tr("In front"), viewpoint_pressed.emit.bind(FRONT))
	button_in(views, "Walk", tr("Walk"), viewpoint_pressed.emit.bind(WALK))
	button_in(views, "Table", tr("Table", "table-top"), viewpoint_pressed.emit.bind(TABLE))
	var transport := strip_in(rows, "Transport")
	button_in(transport, "Play", tr("Play"), play_pressed.emit)
	button_in(transport, "Slower", "−", slower_pressed.emit)
	_rate = label_in(transport, "Rate")
	_rate.custom_minimum_size = Vector2(110, 0)
	_rate.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	button_in(transport, "Faster", "+", faster_pressed.emit)


func _build_places() -> void:
	var rows := _add_page(PLACES, "PlacesPage")
	var heading := strip_in(rows, "PlacesHeading")
	_places_count = label_in(heading, "PlacesCount")
	_places_count.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for turn: Array in [["PlacesBack", "‹", -1], ["PlacesNext", "›", 1]]:
		button_in(heading, turn[0], turn[1], _turn_places.bind(turn[2])).size_flags_horizontal = 0
	var grid := GridContainer.new()
	grid.name = "Places"
	grid.add_theme_constant_override(&"v_separation", XrPanelStyle.GAP_PX)
	rows.add_child(grid)
	for index in PLACES_SHOWN:
		var place := button_in(grid, "Place%d" % index, "", _go_to_place.bind(index))
		place.alignment = HORIZONTAL_ALIGNMENT_LEFT


func _build_keypad() -> void:
	var rows := _add_page(KEYPAD, "KeypadPage")
	var station := strip_in(rows, "StationRow")
	var pad := GridContainer.new()
	pad.name = "Pad"
	pad.columns = 3
	pad.add_theme_constant_override(&"h_separation", XrPanelStyle.GAP_PX)
	pad.add_theme_constant_override(&"v_separation", XrPanelStyle.GAP_PX)
	station.add_child(pad)
	for key: String in ["7", "8", "9", "4", "5", "6", "1", "2", "3", ".", "0"]:
		button_in(pad, "Key" + ("Point" if key == "." else key), Fmt.number(0.5, 1).substr(1, 1) if key == "." else key, _type.bind(key))
	button_in(pad, "Back", "⌫", _back)
	var typed := VBoxContainer.new()
	typed.name = "Entry"
	typed.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	typed.add_theme_constant_override(&"separation", 14)
	station.add_child(typed)
	label_in(typed, "StationCaption").text = tr("Chainage in kilometres")
	_station = label_in(typed, "StationEntry")
	_station.add_theme_font_size_override(&"font_size", XrPanelStyle.TITLE_PX)
	button_in(typed, "Go", tr("Go"), _go)
	button_in(typed, "Places", tr("Places"), show_page.bind(GO))


func _build_tools() -> void:
	var rows := _add_page(TOOLS, "ToolsPage")
	var measuring := strip_in(rows, "Measuring")
	button_in(measuring, "Measure", tr("Measure"), measure_pressed.emit)
	button_in(measuring, "Clear", tr("Clear"), clear_pressed.emit)
	_readout = note_in(rows, "Readout")
	_readout.custom_minimum_size = Vector2(0, 90)
	var markups := strip_in(rows, "Markups")
	button_in(markups, "Markup", tr("Markup"), markup_pressed.emit, Vector2(320, XrPanelStyle.BUTTON_PX.y)).size_flags_horizontal = 0
	note_in(markups, "MarkupNote").text = tr("Marks a place or an object as a review topic.")
	var heading := strip_in(rows, "ScaleHeading")
	label_in(heading, "ScaleCaption").text = tr("Scale of the model on the table")
	_scale = label_in(heading, "Scale")
	_scale.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scale.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_scale.add_theme_color_override(&"font_color", XrPanelStyle.HIGHLIGHT)
	var scales: HBoxContainer
	for index in TableGesture.PRESETS.size():
		var preset := TableGesture.PRESETS[index]
		if index % SCALES_IN_ROW == 0:
			scales = strip_in(rows, "Scales%d" % (index / SCALES_IN_ROW))
		button_in(scales, "Scale%d" % preset, scale_text(preset), scale_chosen.emit.bind(preset))


func _build_look() -> void:
	var rows := _add_page(LOOK, "LookPage")
	var grid := GridContainer.new()
	grid.name = "Choices"
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", XrPanelStyle.GAP_PX)
	grid.add_theme_constant_override(&"v_separation", XrPanelStyle.GAP_PX)
	rows.add_child(grid)
	for choice in CHOICES + VIEW_CHOICES:
		choice_in(grid, "Look", choice)
	note_in(rows, "SeatedNote").text = tr("Sitting raises your eyes to the height of a standing person.")
	_timing = note_in(rows, "Timing")
	_timing.add_theme_color_override(&"font_color", XrPanelStyle.DIM)


func _build_help() -> void:
	var rows := _add_page(HELP, "HelpPage")
	var heading := strip_in(rows, "HelpHeading")
	_help_title = label_in(heading, "HelpTitle")
	_help_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_help_title.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_help_title.max_lines_visible = 2
	_help_title.add_theme_constant_override(&"line_spacing", -8)
	button_in(heading, "ShowMe", tr("Show me how"), show_me_pressed.emit, Vector2(350, XrPanelStyle.BUTTON_PX.y)).size_flags_horizontal = 0
	button_in(heading, "TakeTour", tr("Take the tour"), tour_pressed.emit, Vector2(290, XrPanelStyle.BUTTON_PX.y)).size_flags_horizontal = 0
	var columns := strip_in(rows, "Columns")
	for side in XrInput.SIDES:
		var column := VBoxContainer.new()
		column.name = "Left" if side == XrInput.LEFT else "Right"
		column.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		column.size_flags_stretch_ratio = 1.0
		column.add_theme_constant_override(&"separation", 6)
		columns.add_child(column)
		_help_columns[side] = column


# --- behaviour of the controls themselves -------------------------------------------------------------------------------------------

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


func _turn_places(by: int) -> void:
	_places_from = clampi(_places_from + by * PLACES_SHOWN, 0, maxi(0, (_places.size() - 1) / PLACES_SHOWN * PLACES_SHOWN))
	_show_places()


func _go_to_place(index: int) -> void:
	if _places_from + index < _places.size():
		station_entered.emit(float(_places[_places_from + index]["station_m"]))


func _show_places() -> void:
	for index in PLACES_SHOWN:
		var shown: Button = _buttons["Place%d" % index]
		var there := _places_from + index < _places.size()
		shown.visible = there
		if there:
			var place := _places[_places_from + index]
			shown.text = tr("%s, %s") % [String(place["name"]), Fmt.station(float(place["station_m"]))]
	_places_count.text = tr("No places: load an alignment on the desktop first.") if _places.is_empty() else tr("Places %s to %s of %s") % [
		Fmt.count(_places_from + 1), Fmt.count(mini(_places_from + PLACES_SHOWN, _places.size())), Fmt.count(_places.size())]
	for turn: String in ["PlacesBack", "PlacesNext"]:
		(_buttons[turn] as Button).visible = _places.size() > PLACES_SHOWN
	(_buttons["PlacesBack"] as Button).disabled = _places_from == 0
	(_buttons["PlacesNext"] as Button).disabled = _places_from + PLACES_SHOWN >= _places.size()


static func _enable(control: Button, enabled: bool, reason: String) -> void:
	var tip := "" if enabled else reason
	if control.disabled == enabled or control.tooltip_text != tip:
		control.disabled = not enabled
		control.tooltip_text = tip


## The ray on a button is felt in the hand when it can be pressed, and shows why it cannot when it cannot.
func _feel(control: Button) -> void:
	control.mouse_entered.connect(func() -> void:
		_reason = control.tooltip_text if control.disabled else ""
		_show_status()
		if not control.disabled:
			hovered.emit())
	control.mouse_exited.connect(func() -> void:
		_reason = ""
		_show_status())
	control.pressed.connect(pressed_any.emit)


func _show_status() -> void:
	var text := _reason if not _reason.is_empty() else _status_kept
	if _status.text != text:
		_status.text = text
	_status_sign.visible = not text.is_empty()
	_guide_pages.set_status(text)

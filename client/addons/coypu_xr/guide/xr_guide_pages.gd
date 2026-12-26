class_name XrGuidePages
extends Control
## The welcome and the steps of Show me how, over the whole panel (T-313, contract 3). It owns no behaviour: [XrGuide] shows its pages
## and listens to its signals.

## A place to go: `cab`, `walk`, `table`, or empty to stay here.
signal go_chosen(viewpoint: StringName)
signal show_me_chosen()
## The step's own button was pressed: the first step asks for it.
signal tried()
signal skip_pressed()
signal end_pressed()

## The welcome's comfort choices ([constant XrPanelUi.CHOICES]).
const WELCOME_CHOICES: Array[StringName] = [XrPanelUi.POSTURE, XrPanelUi.HAND, XrPanelUi.TURN, XrPanelUi.VIGNETTE]
const PLACE_PX := Vector2(484, 92)

var _ui: XrPanelUi
var _welcome := Control.new()
var _step := Control.new()
var _cab_note: Label
var _welcome_note: Label
var _count: Label
var _title: Label
var _text: Label
var _try: Button


func _init(ui: XrPanelUi) -> void:
	_ui = ui
	name = "GuidePages"
	set_anchors_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_STOP
	visible = false
	var background := ColorRect.new()
	background.name = "Background"
	background.color = XrPanelStyle.BACKGROUND
	background.set_anchors_preset(Control.PRESET_FULL_RECT)
	background.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(background)
	_build_welcome()
	_build_step()


func _build_welcome() -> void:
	add_child(_welcome)
	var rows := XrPanelUi.column_of(_welcome, "Welcome", XrPanelStyle.MARGIN_PX, XrPanelStyle.MARGIN_PX)
	var title := _ui.label_in(rows, "Title")
	title.text = tr("Where do you want to go?")
	title.add_theme_font_size_override(&"font_size", XrPanelStyle.TITLE_PX)
	var grid := _grid(rows, "Ways")
	_ui.button_in(grid, "WelcomeCab", tr("Ride in the cab"), go_chosen.emit.bind(XrPanelUi.CAB), PLACE_PX)
	_ui.button_in(grid, "WelcomeWalk", tr("Walk"), go_chosen.emit.bind(XrPanelUi.WALK), PLACE_PX)
	_ui.button_in(grid, "WelcomeTable", tr("Model on a table"), go_chosen.emit.bind(XrPanelUi.TABLE), PLACE_PX)
	_ui.button_in(grid, "WelcomeShow", tr("Show me how"), show_me_chosen.emit, PLACE_PX)
	_cab_note = _ui.note_in(rows, "CabNote")
	_cab_note.add_theme_color_override(&"font_color", XrPanelStyle.WARNING)
	_ui.label_in(rows, "ComfortTitle").text = tr("Your comfort")
	var choices := _grid(rows, "Comfort")
	for choice in WELCOME_CHOICES:
		_ui.choice_in(choices, "Welcome", choice)
	_welcome_note = _ui.note_in(rows, "WelcomeNote")
	_welcome_note.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_ui.button_in(rows, "WelcomeClose", tr("Stay here and look around"), go_chosen.emit.bind(&""))


func _build_step() -> void:
	add_child(_step)
	var rows := XrPanelUi.column_of(_step, "Step", XrPanelStyle.MARGIN_PX, XrPanelStyle.MARGIN_PX)
	rows.add_theme_constant_override(&"separation", 26)
	_count = _ui.label_in(rows, "Count")
	_count.add_theme_color_override(&"font_color", XrPanelStyle.HIGHLIGHT)
	_title = _ui.label_in(rows, "StepTitle")
	_title.add_theme_font_size_override(&"font_size", XrPanelStyle.TITLE_PX)
	_text = _ui.label_in(rows, "StepText")
	_text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_text.add_theme_font_size_override(&"font_size", 38)
	_text.vertical_alignment = VERTICAL_ALIGNMENT_TOP
	_text.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_try = _ui.button_in(rows, "TryMe", tr("Press me"), tried.emit, Vector2(484, 150))
	var foot := _ui.strip_in(rows, "Foot")
	_ui.button_in(foot, "StepSkip", tr("Skip this step"), skip_pressed.emit, PLACE_PX)
	_ui.button_in(foot, "StepEnd", tr("End"), end_pressed.emit, PLACE_PX)


func _grid(rows: Control, grid_name: String) -> GridContainer:
	var grid := GridContainer.new()
	grid.name = grid_name
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", XrPanelStyle.GAP_PX)
	grid.add_theme_constant_override(&"v_separation", XrPanelStyle.GAP_PX)
	rows.add_child(grid)
	return grid


## Shows the welcome. `offer` marks Show me how, the first time VR is entered; `holding` is the hand with the panel.
func show_welcome(offer: bool, holding: StringName) -> void:
	XrPanelStyle.mark(_ui.button("WelcomeShow"), offer)
	_welcome_note.text = tr("The button %s, or the menu button, opens and closes this panel. Held, it brings you back to a good position.") \
			% XrActions.control_name(XrActions.UPPER, holding)
	_welcome.visible = true
	_step.visible = false
	visible = true


## Shows step `index` of `count`: its title, what to do, and with `try` the button the first step asks to press.
func show_step(index: int, count: int, title: String, text: String, with_button: bool) -> void:
	_count.text = tr("Step %s of %s") % [Fmt.count(index + 1), Fmt.count(count)]
	_title.text = title
	_text.text = text
	_try.visible = with_button
	_welcome.visible = false
	_step.visible = true
	visible = true


func close() -> void:
	visible = false


func is_welcome() -> bool:
	return visible and _welcome.visible


func is_step() -> bool:
	return visible and _step.visible


func step_text() -> String:
	return _text.text


func set_cab_enabled(enabled: bool, reason: String) -> void:
	_ui.button("WelcomeCab").disabled = not enabled
	_ui.button("WelcomeCab").tooltip_text = "" if enabled else reason
	if _cab_note.text != ("" if enabled else reason):
		_cab_note.text = "" if enabled else reason
	_cab_note.visible = not enabled


## The panel's status line has no place on these pages; the welcome says it in its note's colour instead.
func set_status(_text_shown: String) -> void:
	pass

class_name XrGuidePages
extends Control
## The welcome, the steps of Show me how, and the chapters of the tour (T-325), over the whole panel (T-313, contract 3). It owns no behaviour: [XrGuide] shows its pages
## and listens to its signals.

## A place to go: `cab`, `walk`, `table`, or empty to stay here.
signal go_chosen(viewpoint: StringName)
signal show_me_chosen()
## The step's own button was pressed: the first step asks for it.
signal tried()
signal skip_pressed()
signal end_pressed()
## Take the tour was pressed on the welcome, and on the list of its chapters one of them (T-325).
signal tour_chosen()
signal chapter_chosen(chapter: XrTourChapters.Chapter)
signal chapters_left()
signal forget_pressed()
signal leave_pressed()

## The welcome's comfort choices ([constant XrPanelUi.CHOICES]).
const WELCOME_CHOICES: Array[StringName] = [XrPanelUi.POSTURE, XrPanelUi.HAND, XrPanelUi.TURN, XrPanelUi.VIGNETTE]
const PLACE_PX := Vector2(484, 92)
const WAY_PX := Vector2(484, 86)

var _ui: XrPanelUi
var _welcome := Control.new()
var _step := Control.new()
var _chapters := Control.new()
var _chapters_note: Label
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
	_build_chapters()


func _build_welcome() -> void:
	add_child(_welcome)
	var rows := XrPanelUi.column_of(_welcome, "Welcome", XrPanelStyle.MARGIN_PX, XrPanelStyle.MARGIN_PX)
	var title := _ui.label_in(rows, "Title")
	title.text = tr("Where do you want to go?")
	title.add_theme_font_size_override(&"font_size", XrPanelStyle.TITLE_PX)
	var grid := _grid(rows, "Ways")
	_ui.button_in(grid, "WelcomeCab", tr("Ride in the cab"), go_chosen.emit.bind(XrPanelUi.CAB), WAY_PX)
	_ui.button_in(grid, "WelcomeWalk", tr("Walk"), go_chosen.emit.bind(XrPanelUi.WALK), WAY_PX)
	_ui.button_in(grid, "WelcomeTable", tr("Model on a table"), go_chosen.emit.bind(XrPanelUi.TABLE), WAY_PX)
	_ui.button_in(grid, "WelcomeShow", tr("Show me how"), show_me_chosen.emit, WAY_PX)
	_ui.button_in(grid, "WelcomeTour", tr("Take the tour"), tour_chosen.emit, WAY_PX)
	_ui.button_in(grid, "WelcomeClose", tr("Stay here and look around"), go_chosen.emit.bind(&""), WAY_PX)
	_cab_note = _ui.note_in(rows, "CabNote")
	_cab_note.add_theme_color_override(&"font_color", XrPanelStyle.WARNING)
	_ui.label_in(rows, "ComfortTitle").text = tr("Your comfort")
	var choices := _grid(rows, "Comfort")
	for choice in WELCOME_CHOICES:
		_ui.choice_in(choices, "Welcome", choice)
	_welcome_note = _ui.note_in(rows, "WelcomeNote")
	_welcome_note.size_flags_vertical = Control.SIZE_EXPAND_FILL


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


func _build_chapters() -> void:
	add_child(_chapters)
	var rows := XrPanelUi.column_of(_chapters, "Chapters", XrPanelStyle.MARGIN_PX, XrPanelStyle.MARGIN_PX)
	var title := _ui.label_in(rows, "Title")
	title.text = tr("Take the tour")
	title.add_theme_font_size_override(&"font_size", XrPanelStyle.TITLE_PX)
	_ui.note_in(rows, "About").text = tr("You try each thing yourself, on this project. Begin with any chapter, and end whenever you like.")
	var grid := _grid(rows, "List")
	for chapter in XrTourChapters.COUNT:
		_ui.button_in(grid, "Chapter%d" % chapter, "", chapter_chosen.emit.bind(chapter), WAY_PX)
	_chapters_note = _ui.note_in(rows, "ChaptersNote")
	_chapters_note.add_theme_color_override(&"font_color", XrPanelStyle.WARNING)
	_chapters_note.vertical_alignment = VERTICAL_ALIGNMENT_TOP
	_chapters_note.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_ui.button_in(rows, "ChaptersForget", tr("Delete the markup the tour made"), forget_pressed.emit)
	var foot := _ui.strip_in(rows, "Foot")
	_ui.button_in(foot, "ChaptersBack", tr("Back"), chapters_left.emit, PLACE_PX)
	_ui.button_in(foot, "ChaptersLeave", tr("Leave VR"), leave_pressed.emit, PLACE_PX)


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
	_show(_welcome)


## Shows step `index` of `count`: its title, what to do, and with `try` the button the first step asks to press.
func show_step(index: int, count: int, title: String, text: String, with_button: bool) -> void:
	_count.text = tr("Step %s of %s") % [Fmt.count(index + 1), Fmt.count(count)]
	_title.text = title
	_text.text = text
	_try.visible = with_button
	_show(_step)


## Shows the tour's chapters, each `{title, missing, taken}` in their order: one that cannot be taken says why under the list. `made` is
## how many markups of the tour the project still has, and `trouble` why they could not be deleted.
func show_chapters(chapters: Array[Dictionary], made_markups: int, trouble := "") -> void:
	var said := PackedStringArray()
	for index in chapters.size():
		var chapter := chapters[index]
		var made := _ui.button("Chapter%d" % index)
		made.text = tr("%s. %s") % [Fmt.count(index + 1), chapter["title"]]
		made.disabled = not String(chapter["missing"]).is_empty()
		made.tooltip_text = chapter["missing"]
		XrPanelStyle.mark(made, bool(chapter["taken"]))
		if made.disabled and not said.has(chapter["missing"]):
			said.append(chapter["missing"])
	_chapters_note.text = " ".join(said) if trouble.is_empty() else trouble
	var forget := _ui.button("ChaptersForget")
	forget.visible = made_markups > 0
	forget.text = tr("Delete the markup the tour made") if made_markups < 2 else tr("Delete the markups the tour made (%s)") % Fmt.count(made_markups)
	_show(_chapters)


func is_chapters() -> bool:
	return visible and _chapters.visible


func _show(page: Control) -> void:
	for one: Control in [_welcome, _step, _chapters]:
		one.visible = one == page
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


## The panel's status line has no place on these pages: the welcome says it in its note's colour, and the chapters under their list.
func set_status(_text_shown: String) -> void:
	pass

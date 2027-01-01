class_name XrMapPage
extends HBoxContainer
## The Map page of the panel in VR (T-328): the map with its buttons on the left and the live figures on the right. A page of its own holds the
## choice of whose figures show and which ([method build_choice]). It is a view of [Navigation], as the desktop's card is, so both keep one choice.
##
## A point on the map is [signal place_chosen]; the rig takes the user there ([XrMapJump]).

signal place_chosen(at: Vector2, reach_m: float)

## The map is read by eye: this often is enough, and it leaves the frame's time to the scene.
const UPDATE_S := 1.0 / 30.0
## A held ray is never still: a press that moves less than this, in pixels, is a point and not a drag.
const DRAG_PX := 44.0
## With more lines than this the figures stand closer.
const MOST_LINES := 11
const ROW_PX := Vector2(152, 76)

var _navigation: Navigation
var _map: NavMap
var _frame := Control.new()
var _figures := FiguresView.new()
var _side := VBoxContainer.new()
var _title: Label
var _source: Label
var _whose := {}  # LiveFigures.Whose -> Button
var _ticks := {}  # figure id -> Button
var _turn: Button
var _follow: Button
var _since := INF
var _shown_figures: FigureSet


## Builds the page with the makers of `ui`, so its buttons are the panel's.
func build(ui: XrPanelUi) -> void:
	name = "MapRows"
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 16)
	var ground := VBoxContainer.new()
	ground.name = "MapGround"
	ground.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	ground.size_flags_stretch_ratio = 1.12
	ground.add_theme_constant_override(&"separation", 4)
	add_child(ground)
	_frame.name = "MapFrame"
	_frame.size_flags_vertical = Control.SIZE_EXPAND_FILL
	ground.add_child(_frame)
	# Under the map, as wide as it: the map gives way, so the whole credit can be read.
	_source = _line(ui, ground, "MapSource", XrPanelStyle.DIM)
	_source.clip_text = false
	_source.text_overrun_behavior = TextServer.OVERRUN_NO_TRIMMING
	_source.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_source.visible = false
	var tools := VBoxContainer.new()
	tools.name = "MapTools"
	tools.set_anchors_and_offsets_preset(Control.PRESET_TOP_RIGHT, Control.PRESET_MODE_MINSIZE, 8)
	tools.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	tools.add_theme_constant_override(&"separation", 8)
	_frame.add_child(tools)
	_tool(ui, tools, "MapZoomIn", MapButton.PLUS, func() -> void: _map.zoom(1.0))
	_tool(ui, tools, "MapZoomOut", MapButton.MINUS, func() -> void: _map.zoom(-1.0))
	_turn = _tool(ui, tools, "MapTurning", MapButton.NORTH, func() -> void: _navigation.set_turning(not _navigation.is_turning()))
	_follow = _tool(ui, tools, "MapFollow", MapButton.FOLLOW, func() -> void: _map.follow())
	_follow.visible = false
	_tool(ui, tools, "MapChoose", MapButton.CHOOSE, ui.show_page.bind(XrPanelUi.FIGURES))
	_side.name = "MapFigures"
	_side.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_side.add_theme_constant_override(&"separation", 2)
	add_child(_side)
	_title = _line(ui, _side, "MapTitle", XrPanelStyle.HIGHLIGHT)
	_figures.setup(true, XrPanelStyle.NOTE_PX, XrPanelStyle.NOTE_PX)
	_figures.set_colours(XrPanelStyle.DIM, XrPanelStyle.TEXT)
	_side.add_child(_figures)


## The page of the choice, in `rows`: whose figures, and which, one press each, marked while it is chosen.
func build_choice(ui: XrPanelUi, rows: VBoxContainer) -> void:
	var whose := ui.strip_in(rows, "Whose")
	ui.label_in(whose, "WhoseCaption").text = tr("Figures of")
	for one: LiveFigures.Whose in LiveFigures.Whose.values():
		_whose[one] = _small(ui.button_in(whose, "MapWhose%d" % one, Navigation.whose_name(one), func() -> void: _navigation.set_whose(one), ROW_PX))
	var grid := GridContainer.new()
	grid.name = "Shown"
	grid.columns = 3
	grid.add_theme_constant_override(&"h_separation", XrPanelStyle.GAP_PX)
	grid.add_theme_constant_override(&"v_separation", XrPanelStyle.GAP_PX)
	rows.add_child(grid)
	for id in FigureText.ALL:
		_ticks[id] = _small(ui.button_in(grid, "Map" + String(id).to_pascal_case(), FigureText.name_of(id),
				func() -> void: _navigation.set_chosen(id, not _navigation.chosen().has(id)), ROW_PX))
	ui.button_in(rows, "MapDone", tr("Back to the map"), ui.show_page.bind(XrPanelUi.MAP))


## Shows `navigation` on the page.
func set_navigation(navigation: Navigation) -> void:
	_navigation = navigation
	_map = navigation.new_map(XrPanelStyle.NOTE_PX)
	_map.dark = true
	_map.tips = false
	_map.drag_px = DRAG_PX
	_map.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_map.focus_mode = Control.FOCUS_NONE
	_map.place_chosen.connect(place_chosen.emit)
	_map.follow_changed.connect(func(on: bool) -> void: _follow.visible = not on)
	_frame.add_child(_map)
	_frame.move_child(_map, 0)
	_map.buttons = _frame.get_node(^"MapTools")
	navigation.choices_changed.connect(_show_choices)
	_show_choices()


func map() -> NavMap:
	return _map


func figures_view() -> FiguresView:
	return _figures


func title_text() -> String:
	return _title.text


func _tool(ui: XrPanelUi, parent: Control, button_name: String, glyph: StringName, action: Callable) -> Button:
	var made := ui.button_in(parent, button_name, "", action, Vector2.ONE * XrPanelStyle.BUTTON_PX.y)
	var drawn := MapGlyph.new()
	drawn.glyph = glyph
	drawn.set_anchors_preset(Control.PRESET_FULL_RECT)
	made.add_child(drawn)
	return made


func _small(made: Button) -> Button:
	made.add_theme_font_size_override(&"font_size", XrPanelStyle.NOTE_PX)
	made.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	made.add_theme_constant_override(&"line_spacing", -8)
	return made


func _line(ui: XrPanelUi, parent: Control, line_name: String, colour: Color) -> Label:
	var line := ui.label_in(parent, line_name)
	line.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	line.add_theme_font_size_override(&"font_size", XrPanelStyle.NOTE_PX)
	line.add_theme_color_override(&"font_color", colour)
	line.clip_text = true
	line.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	return line


func _notification(what: int) -> void:
	if what == NOTIFICATION_TRANSLATION_CHANGED:
		_shown_figures = null


func _show_choices() -> void:
	var chosen := _navigation.chosen()
	_figures.set_ids(chosen)
	_shown_figures = null
	var lines := chosen.size()
	for id in FigureText.WIDE:
		lines += int(chosen.has(id))
	_figures.add_theme_constant_override(&"separation", clampi((MOST_LINES - lines) * 4, -4, 12))
	(_turn.get_child(0) as MapGlyph).glyph = MapButton.TURNING if _navigation.is_turning() else MapButton.NORTH
	for one: LiveFigures.Whose in _whose:
		XrPanelStyle.mark(_whose[one], one == _navigation.whose())
	for id: StringName in _ticks:
		XrPanelStyle.mark(_ticks[id], chosen.has(id))


## Nothing is done while the page or the panel is not seen.
func _process(delta: float) -> void:
	_since += delta
	if _navigation == null or _since < UPDATE_S or not is_visible_in_tree() \
			or (get_viewport() is SubViewport and (get_viewport() as SubViewport).render_target_update_mode == SubViewport.UPDATE_DISABLED):
		return
	_since = 0.0
	refresh()


func refresh() -> void:
	var figures := _navigation.figures.now()
	_map.show_place(_navigation.place())
	if figures != _shown_figures:
		_shown_figures = figures
		_figures.show_figures(figures)
		_title.text = FigureText.title(figures)
	var source := _map.attribution()
	if source != _source.text:
		_source.text = source
		_source.visible = not source.is_empty()

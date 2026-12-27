class_name NavigationCard
extends PanelContainer
## The map and the figures in the lower right corner of the 3D view (T-328). [UiShell] places it ([method UiShell.set_corner_card]) in the part of
## the view its panels leave free; the card chooses its size and its form for that room ([method fit_in]): the figures under the map, beside it
## where the view is low, and a button alone where there is no room or the user has hidden it. Without room the button opens the choice of the
## figures, since fewer of them need less.
##
## A click on the map is [signal place_chosen]. The card keeps the view's keys, as the timeline does; F6 reaches it.

signal place_chosen(at: Vector2, reach_m: float)

## The map's width over the figures, and its height for its width; it is lower where the room is.
const MAP_W_MIN := 236.0
const MAP_W_MAX := 300.0
const MAP_SHARE := 0.36
const MAP_FORM := 0.74
const MAP_H_MIN := 140.0
const MOST_SHARE := 0.7  # of the free width
## The map beside the figures.
const MAP_LOW_PX := Vector2(200.0, 170.0)
const FIGURES_LOW_PX := 232.0
const BUTTON_PX := 28.0
const CAPTION_PX := 12
const VALUE_PX := 15
const GAP_PX := 8

var _navigation: Navigation
var _shell: UiShell
var _map: NavMap
var _figures := FiguresView.new()
var _whole := BoxContainer.new()
var _below := VBoxContainer.new()
var _title := Label.new()
var _source := Label.new()
var _menu := PopupMenu.new()
var _choose: MapButton
var _turn: MapButton
var _follow: MapButton
var _open: MapButton
var _padding := MarginContainer.new()
var _above := func() -> float: return 0.0
var _key := []
var _fits := true
var _aside := false
var _kept := false  # opened again by the user while it was to be aside
var _shown_figures: FigureSet


## `above` gives the pixels at the top of the view that the card leaves to others: the compass of the plan.
func setup(navigation: Navigation, shell: UiShell, above: Callable) -> void:
	name = "NavigationCard"
	_navigation = navigation
	_shell = shell
	_above = above
	theme_type_variation = &"DockPanel"
	mouse_filter = Control.MOUSE_FILTER_STOP
	_build()
	_menu.popup_hide.connect(func() -> void: shell.place_corner_card())
	navigation.choices_changed.connect(_on_choices)
	navigation.model.changed.connect(_on_choices)
	shell.preset_changed.connect(func(_id: StringName) -> void: _restyle())


func _ready() -> void:
	_restyle()
	_on_choices()


func map() -> NavMap:
	return _map


func figures_view() -> FiguresView:
	return _figures


func menu() -> PopupMenu:
	return _menu


func title_text() -> String:
	return _title.text


## Whether the map and the figures show, not the button alone.
func is_open() -> bool:
	return visible and _whole.visible


## Folds the card to its button while a tool needs the view under it, and brings it back after.
func set_aside(on: bool) -> void:
	if _aside == on:
		return
	_aside = on
	_kept = false
	_shell.place_corner_card()


## Whether the card is folded for a tool.
func is_aside() -> bool:
	return _aside and not _kept and _navigation.is_shown()


## Whether the map is wanted and the view is too small for it.
func lacks_room() -> bool:
	return visible and _navigation.is_shown() and not is_aside() and not _fits


## The card's size for the free rectangle of `room`: the shell puts it into the lower right corner. An empty size hides it: a project without a track
## has no map.
func fit_in(room: Vector2) -> Vector2:
	if _navigation.model.tracks.is_empty():
		return Vector2.ZERO
	room.y -= _above.call()
	var edge := get_theme_stylebox(&"panel").get_minimum_size() + Vector2.ONE * GAP_PX * 2.0
	var least := _below.get_combined_minimum_size()  # its texts do not wrap, so its height is the same in both forms
	var wide := clampf(roundf(room.x * MAP_SHARE), MAP_W_MIN, MAP_W_MAX)
	var high := minf(roundf(wide * MAP_FORM), room.y - edge.y - GAP_PX - least.y)
	var low := high < MAP_H_MIN or wide + edge.x > room.x * MOST_SHARE
	if low:
		wide = MAP_LOW_PX.x
		high = MAP_LOW_PX.y
	_fits = not low or (maxf(high, least.y) + edge.y <= room.y and wide + GAP_PX + FIGURES_LOW_PX + edge.x <= room.x * MOST_SHARE)
	_whole.visible = _navigation.is_shown() and _fits and not is_aside()
	_open.visible = not _whole.visible
	_open.tooltip_text = no_room_text() if _navigation.is_shown() and not _fits and not is_aside() else tr("Show the map and the figures (N)")
	_open.accessibility_name = _open.tooltip_text
	_pad(GAP_PX if _whole.visible else 3)
	if _whole.visible:
		_whole.vertical = not low
		_below.custom_minimum_size.x = FIGURES_LOW_PX if low else 0.0
		(_map.get_parent() as Control).custom_minimum_size = Vector2(wide, high)
	elif room.x < 60.0 or room.y < 60.0:
		return Vector2.ZERO
	return get_combined_minimum_size()


static func no_room_text() -> String:
	return TranslationServer.translate("The 3D view is too small for the map. Make it larger, or press to show fewer figures.")


func _pad(px: int) -> void:
	for side: String in ["left", "right", "top", "bottom"]:
		_padding.add_theme_constant_override("margin_" + side, px)


func _build() -> void:
	add_child(_padding)
	_padding.add_child(_whole)
	_whole.add_theme_constant_override(&"separation", GAP_PX)
	var frame := Control.new()
	frame.name = "MapFrame"
	frame.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_whole.add_child(frame)
	_map = _navigation.new_map(NavMap.FONT_PX)
	_map.set_anchors_preset(Control.PRESET_FULL_RECT)
	_map.focus_mode = Control.FOCUS_ALL
	_map.set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)
	_map.accessibility_name = tr("Map")
	_map.place_chosen.connect(place_chosen.emit)
	_map.follow_changed.connect(func(on: bool) -> void: _follow.visible = not on)
	frame.add_child(_map)
	var tools := VBoxContainer.new()
	tools.name = "Tools"
	tools.set_anchors_and_offsets_preset(Control.PRESET_TOP_RIGHT, Control.PRESET_MODE_MINSIZE, 6)
	tools.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	tools.add_theme_constant_override(&"separation", 4)
	frame.add_child(tools)
	_map.buttons = tools
	_button(tools, "ZoomIn", MapButton.PLUS, tr("Zoom in"), func() -> void: _map.zoom(1.0))
	_button(tools, "ZoomOut", MapButton.MINUS, tr("Zoom out"), func() -> void: _map.zoom(-1.0))
	_turn = _button(tools, "Turning", MapButton.NORTH, "", func() -> void: _navigation.set_turning(not _navigation.is_turning()))
	_follow = _button(tools, "Follow", MapButton.FOLLOW, tr("Back to where you are"), func() -> void: _map.follow())
	_follow.visible = false
	_whole.add_child(_below)
	_below.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_below.add_theme_constant_override(&"separation", 4)
	var header := HBoxContainer.new()
	_below.add_child(header)
	header.add_child(_title)
	_title.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	_title.theme_type_variation = &"PanelTitle"
	_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_title.clip_text = true
	_title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_title.mouse_filter = Control.MOUSE_FILTER_PASS
	_choose = _button(header, "Choose", MapButton.CHOOSE, tr("Choose the figures"), func() -> void: _open_menu(_choose))
	_button(header, "Hide", MapButton.HIDE, tr("Hide the map (N)"), func() -> void: _navigation.set_shown(false))
	_below.add_child(_figures)
	_figures.setup(false, CAPTION_PX, VALUE_PX)
	_below.add_child(_source)
	_source.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	_source.theme_type_variation = &"HintLabel"
	_source.add_theme_font_size_override(&"font_size", 11)
	_source.clip_text = true
	_source.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_source.mouse_filter = Control.MOUSE_FILTER_PASS
	_source.visible = false
	_open = _button(_padding, "Open", MapButton.MAP, tr("Show the map and the figures (N)"), open)
	_open.custom_minimum_size = Vector2.ONE * 38.0
	_menu.name = "FiguresMenu"
	_menu.hide_on_checkable_item_selection = false
	_menu.index_pressed.connect(_on_menu)
	add_child(_menu)


func _button(parent: Control, button_name: String, drawn: StringName, tip: String, action: Callable) -> MapButton:
	var made := MapButton.create(button_name, drawn, tip, action)
	made.custom_minimum_size = Vector2.ONE * BUTTON_PX
	made.focus_mode = Control.FOCUS_ALL
	made.set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)
	parent.add_child(made)
	return made


func _restyle() -> void:
	var sandbox := _shell.active_preset_id() == UiPreset.SANDBOX
	DockPanel.fit_panel_style(self, true, 0.96, 12 if sandbox else 6)
	_map.dark = sandbox
	for button: MapButton in _map.get_parent().get_node(^"Tools").get_children():
		button.set_plate(_map.colours(), 6)
	_figures.set_colours(get_theme_color(&"caption", &"DiagnosticsLegend"), get_theme_color(&"ink", &"DiagnosticsLegend"))


func _notification(what: int) -> void:
	if what == NOTIFICATION_TRANSLATION_CHANGED:
		_shown_figures = null


func _on_choices() -> void:
	_figures.set_ids(_navigation.chosen())
	_shown_figures = null
	_turn.glyph = MapButton.TURNING if _navigation.is_turning() else MapButton.NORTH
	_turn.tooltip_text = tr("The map turns with the view. Press to keep north up.") if _navigation.is_turning() \
		else tr("North is up. Press to turn the map with the view.")
	_turn.accessibility_name = _turn.tooltip_text
	var key := [_navigation.is_shown(), _navigation.chosen(), _navigation.model.tracks.is_empty()]
	if key != _key:
		_key = key
		if _menu.visible and lacks_room():
			return  # the card opens when the menu closes, not under it
		_shell.place_corner_card()


func open() -> void:
	if is_aside():
		_kept = true
		_shell.place_corner_card()
	elif _navigation.is_shown():
		_open_menu(_open)
	else:
		_navigation.set_shown(true)


## The menu: whose figures show, and which. It opens over the button `by`.
func _open_menu(by: Control) -> void:
	_menu.clear()
	_menu.add_separator(tr("Figures of"))
	for one: LiveFigures.Whose in LiveFigures.Whose.values():
		_menu.add_radio_check_item(Navigation.whose_name(one))
		_menu.set_item_metadata(-1, one)
		_menu.set_item_checked(-1, one == _navigation.whose())
	_menu.add_separator(tr("Shown figures"))
	for id in FigureText.ALL:
		_menu.add_check_item(FigureText.name_of(id))
		_menu.set_item_metadata(-1, id)
		_menu.set_item_checked(-1, _navigation.chosen().has(id))
	_menu.reset_size()
	var at := by.get_screen_position()
	_menu.popup(Rect2i(Vector2i(at) - Vector2i(_menu.size.x, _menu.size.y) + Vector2i(by.size), Vector2i.ZERO))


func _on_menu(index: int) -> void:
	var picked: Variant = _menu.get_item_metadata(index)
	if picked is StringName:
		var on := not _menu.is_item_checked(index)
		_menu.set_item_checked(index, on)
		_navigation.set_chosen(picked, on)
	elif picked is int:
		_navigation.set_whose(picked)
		for item in _menu.item_count:
			if _menu.get_item_metadata(item) is int:
				_menu.set_item_checked(item, item == index)


func _process(_delta: float) -> void:
	if _navigation == null:
		return
	if not is_open() or not is_visible_in_tree():
		_navigation.model.refresh()  # so that the card comes with the project's first track
		return
	var figures := _navigation.figures.now()
	_map.show_place(_navigation.place())
	if figures != _shown_figures:  # LiveFigures makes a new set each time it reads them
		_shown_figures = figures
		_figures.show_figures(figures)
		_say(_title, FigureText.title(figures), FigureText.title_tip(figures))
	var source := _map.attribution()
	if source != _source.text:
		_say(_source, source, source)
		_source.visible = not source.is_empty()
		_shell.place_corner_card()


static func _say(label: Label, text: String, tip: String) -> void:
	if label.text != text:
		label.text = text
	if label.tooltip_text != tip:
		label.tooltip_text = tip

class_name NavigationCard
extends PanelContainer
## The map and the figures in the lower right corner of the 3D view (T-328, T-348). [UiShell] places it ([method UiShell.set_corner_card]) in
## the part of the view its panels leave free; the card chooses its form and its size for that room ([method fit_in]):
##
## - **closed**, a small map with the chainage under it;
## - **open**, the map with its figures under it, or beside it where the view is low: while the pointer or the keyboard is on it, or always when
##   the user keeps it open ([enum Pin]);
## - a **button** alone where there is no room, while a tool needs the view, or when the user has hidden the map. Without room the button opens
##   the choice of the figures, since fewer of them need less.
##
## Pinned to a panel, the content moves into a side card of the shell ([SideCards]) and the corner stays free.
##
## In the driver's cab ([method set_in_cab]) the card stands in the upper right corner. One that is kept open is the small map there where it would come
## down to the desk or into the middle half of the view.
##
## A click on the map is [signal place_chosen]. The card keeps the view's keys, as the timeline does; F6 reaches it.

signal place_chosen(at: Vector2, reach_m: float)

## Where the map stays open.
enum Pin { NO, HERE, RIGHT, LEFT }

const SIDE_CARD := &"map"
## The open card's width, and its map's height for that; the map is lower where the room is.
const WIDTH_MIN := 300.0
const WIDTH_MAX := 328.0
const WIDTH_SHARE := 0.36
const MAP_FORM := 0.62
const MAP_H_MIN := 130.0
const MOST_SHARE := 0.75  # of the free width
## The map beside the figures.
const MAP_LOW_PX := Vector2(170.0, 150.0)
const FIGURES_LOW_PX := 276.0
const CLOSED_PX := Vector2(148.0, 84.0)
const PANEL_MAP_H_MIN := 84.0
const PANEL_SIZE := Vector2(320.0, 420.0)
const PANEL_MIN := Vector2(280.0, 300.0)
const PANEL_KEEP := 0.5
const BUTTON_PX := 28.0
const FIGURE_PX := 13
const PAD_PX := 8
## How long the pointer rests on the closed map before it opens, and how long it may be away before it closes.
const HELD_BUTTONS := MOUSE_BUTTON_MASK_LEFT | MOUSE_BUTTON_MASK_RIGHT | MOUSE_BUTTON_MASK_MIDDLE
const OPEN_AFTER_S := 0.15
const CLOSE_AFTER_S := 0.4

var _navigation: Navigation
var _shell: UiShell
var _map: NavMap
var _figures := FiguresView.new()
var _whole := VBoxContainer.new()  # the open card's content, here or in the panel
var _parts := BoxContainer.new()
var _below := MarginContainer.new()
var _title := Label.new()  # whose figures they are
var _chainage := Label.new()
var _source := Label.new()
var _closed := Button.new()
var _small: NavMap
var _small_text := Label.new()
var _menu := PopupMenu.new()
var _pin_menu := PopupMenu.new()
var _choose: MapButton
var _pin: MapButton
var _follow: MapButton
var _open: MapButton
var _padding := MarginContainer.new()
var _dock: DockPanel
var _docked := Pin.NO  # the panel the content is in
var _above := func() -> float: return 0.0
var _key := []
var _fits := true
var _aside := false
var _kept := false  # opened again by the user while it was to be aside
var _expanded := false  # opened by the pointer or the keyboard
var _waited := 0.0
var _had_focus := false
var _by_keys := false
var _clicked := false  # the last press was the mouse's, not a key's
var _shown_figures: FigureSet
var _riding := false
var _cab_room := Vector2.INF
var _rest_size := Vector2.ZERO  # of the card while neither the pointer nor the keyboard has opened it
var _in_the_way := false  # kept open in the cab, it would cover the desk or the middle of the view


## `above` gives the pixels at the top of the view that the card leaves to others: the compass of the plan, the tutorial's small button in the cab.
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


func pin_menu() -> PopupMenu:
	return _pin_menu


func title_text() -> String:
	return _title.text


## Whether the map and the figures show, in the corner or in a panel.
func is_open() -> bool:
	return _whole.visible and (_dock.visible if is_in_panel() else visible)


## Whether the small map shows.
func is_closed() -> bool:
	return visible and _closed.visible


func is_in_panel() -> bool:
	return _docked != Pin.NO


## Folds the card to its button while a tool or the tutorial's card needs the view under it, and brings it back after.
func set_aside(on: bool) -> void:
	if _aside == on:
		return
	_aside = on
	_kept = false
	_expanded = false
	_shell.place_corner_card()


## Whether the card is folded for a tool.
func is_aside() -> bool:
	return _aside and not _kept and _navigation.is_shown() and not is_in_panel()


## Whether the camera is in the driver's cab, and the room there is beside the middle half of the view and over the desk, in pixels.
func set_in_cab(on: bool, room := Vector2.INF) -> void:
	if _riding == on and _cab_room == room:
		return
	_riding = on
	_cab_room = room
	_shell.place_corner_card()


## How far under the top of its room the card stands in the cab; negative elsewhere, where it stands at the bottom.
func from_top() -> float:
	return _above.call() if _riding else -1.0


## The window's pixels the card stands on, or would stand on if it were not aside; empty while it is hidden.
func claimed_rect() -> Rect2:
	if not is_visible_in_tree():
		return Rect2()
	return _shell.corner_rect(_rest_size) if _navigation.is_shown() and _rest_size != Vector2.ZERO else get_global_rect()


## Whether the map is wanted and the view is too small for it.
func lacks_room() -> bool:
	return visible and _navigation.is_shown() and not is_aside() and not _fits


## The card's size for the free rectangle of `room`: the shell puts it into its corner. An empty size hides it: a project without a track
## has no map, and one in a panel is not here.
func fit_in(room: Vector2) -> Vector2:
	if _navigation.model.tracks.is_empty() or is_in_panel() and _navigation.is_shown():
		return Vector2.ZERO
	var above: float = _above.call()
	room.y -= above
	var form := Vector2.ZERO
	if not is_in_panel():
		form = _open_form(room, room.min(_cab_room - Vector2(0.0, above)) if _riding and not (_expanded or _kept) else room)
	_open.tooltip_text = no_room_text() if _navigation.is_shown() and not _fits and not is_aside() else tr("Show the map and the figures (N)")
	_open.accessibility_name = _open.tooltip_text
	if _navigation.is_shown() and _fits:
		_lay(_expanded or _kept or _navigation.pin() == Pin.HERE and not _in_the_way, form)
		var size_now := get_combined_minimum_size()
		if not (_expanded or _kept):
			_rest_size = size_now
		if not is_aside():
			_open.visible = false
			return size_now
	else:
		_rest_size = Vector2.ZERO
	_whole.visible = _whole.visible and is_in_panel()
	_closed.visible = false
	_open.visible = true
	_pad(3)
	return get_combined_minimum_size() if room.x >= 60.0 and room.y >= 60.0 else Vector2.ZERO


## The card open with a map of `form` pixels, or the small map. The button stays as it is, because one that is hidden loses the keyboard's focus; it is
## smaller than both and does not change the size.
func _lay(opens: bool, form: Vector2) -> void:
	if not is_in_panel():
		_whole.visible = opens
	_closed.visible = not opens
	_pad(1)  # the card's border stays free
	if opens:
		(_map.get_parent() as Control).custom_minimum_size = form


## Lays the open card out for `room` and gives its map's size; [member _fits] says whether there is room at all, and [member _in_the_way] whether it
## would take more than the part `most` of the room, which the cab leaves.
func _open_form(room: Vector2, most: Vector2) -> Vector2:
	var edge := get_theme_stylebox(&"panel").get_minimum_size() + Vector2.ONE * 2.0
	var header := (_whole.get_child(0) as Control).get_combined_minimum_size().y
	_below.custom_minimum_size.x = 0.0
	var least := _below.get_combined_minimum_size()  # its texts do not wrap, so its height is the same in both forms
	var wide := clampf(minf(roundf(room.x * WIDTH_SHARE), most.x - edge.x), WIDTH_MIN, WIDTH_MAX)
	var high := minf(roundf(wide * MAP_FORM), most.y - edge.y - header - least.y)
	_in_the_way = most != room and (high < MAP_H_MIN or maxf(wide, least.x) + edge.x > most.x)
	if _in_the_way:
		high = minf(roundf(wide * MAP_FORM), room.y - edge.y - header - least.y)
	var low := high < MAP_H_MIN or wide + edge.x > room.x * MOST_SHARE
	if low:
		wide = MAP_LOW_PX.x
		high = MAP_LOW_PX.y
		_below.custom_minimum_size.x = FIGURES_LOW_PX
	_parts.vertical = not low
	_fits = not low or (maxf(high, least.y) + header + edge.y <= room.y and wide + FIGURES_LOW_PX + edge.x <= room.x * MOST_SHARE)
	return Vector2(wide, high)


static func no_room_text() -> String:
	return TranslationServer.translate("The 3D view is too small for the map. Make it larger, or press to show fewer figures.")


func _pad(px: int) -> void:
	for side: String in ["left", "right", "top", "bottom"]:
		_padding.add_theme_constant_override("margin_" + side, px)


# --- opening and closing ------------------------------------------------------------------------------------------------------------

## Opens the small map when the pointer has rested on it or the keyboard has reached it, and closes it when both have left. `over` says whether
## the pointer is on the card.
func watch(over: bool, delta: float) -> void:
	var owner_now := get_viewport().gui_get_focus_owner()
	var focused := owner_now != null and is_ancestor_of(owner_now)
	if focused != _had_focus:
		_had_focus = focused
		_by_keys = focused and not _clicked
	if is_in_panel() or not visible:
		_expanded = false
		return
	var held := Input.get_mouse_button_mask() & HELD_BUTTONS != 0  # not the wheel, which some devices report as held
	if not _expanded:
		if not _closed.visible:
			return
		_waited = _waited + delta if over and not held else 0.0
		if _by_keys or _waited >= OPEN_AFTER_S:
			_expand(true)
		return
	var busy := over or _by_keys or _menu.visible or _pin_menu.visible or held
	_waited = 0.0 if busy else _waited + delta
	if _waited >= CLOSE_AFTER_S:
		_kept = false
		_expand(false)


func _input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed:
		_clicked = true
	elif event is InputEventKey:
		_clicked = false


func _expand(on: bool) -> void:
	_expanded = on
	_waited = 0.0
	var focused := _closed.has_focus() or _open.has_focus()
	_shell.place_corner_card()
	if on and focused and _map.is_visible_in_tree():
		_map.grab_focus()
	elif not on and _had_focus and not is_open():
		_had_focus = false
		_shell.focus_regions().focus(UiShell.REGION_VIEW)


func _is_pointer_over() -> bool:
	var under := get_viewport().gui_get_hovered_control()
	return under != null and (under == self or is_ancestor_of(under))


# --- the parts ----------------------------------------------------------------------------------------------------------------------

func _build() -> void:
	add_child(_padding)
	_padding.add_child(_whole)
	_whole.name = "Whole"
	_whole.add_theme_constant_override(&"separation", 0)
	_whole.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_build_header()
	_parts.name = "Parts"
	_parts.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_parts.add_theme_constant_override(&"separation", 0)
	_whole.add_child(_parts)
	var frame := Control.new()
	frame.name = "MapFrame"
	frame.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_parts.add_child(frame)
	_map = _navigation.new_map(NavMap.FONT_PX)
	_map.bar_on_top = true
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
	frame.add_child(tools)
	_map.buttons = tools
	_follow = _button(tools, "Follow", MapButton.FOLLOW, tr("Back to where you are"), func() -> void: _map.follow())
	_follow.visible = false
	_build_figures()
	_build_closed()
	_open = _button(_padding, "Open", MapButton.MAP, tr("Show the map and the figures (N)"), open)
	_open.custom_minimum_size = Vector2.ONE * 38.0
	_menu.name = "FiguresMenu"
	_menu.hide_on_checkable_item_selection = false
	_menu.index_pressed.connect(_on_menu)
	add_child(_menu)
	_pin_menu.name = "PinMenu"
	_pin_menu.id_pressed.connect(_on_pin)
	add_child(_pin_menu)


func _build_header() -> void:
	var margin := _margin(PAD_PX, 4, 4, 4)
	_whole.add_child(margin)
	var header := HBoxContainer.new()
	header.name = "Header"
	header.add_theme_constant_override(&"separation", 2)
	margin.add_child(header)
	var name_label := _label(header, tr("Map and ride"))
	name_label.theme_type_variation = &"PanelTitle"
	name_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_button(header, "ZoomIn", MapButton.PLUS, tr("Zoom in"), func() -> void: _map.zoom(1.0))
	_button(header, "ZoomOut", MapButton.MINUS, tr("Zoom out"), func() -> void: _map.zoom(-1.0))
	_choose = _button(header, "Choose", MapButton.MORE, tr("More: the figures, the direction of the map, hiding it"), func() -> void: _open_menu(_choose))
	_pin = _button(header, "Pin", MapButton.PIN, tr("Pin the map: keep it open here or in a panel"), _open_pin_menu)
	_pin.toggle_mode = true
	for button: MapButton in [header.get_node(^"ZoomIn"), header.get_node(^"ZoomOut"), _choose, _pin]:
		button.flat = false
		button.theme_type_variation = &"RibbonButton"


func _build_figures() -> void:
	for side: String in ["left", "right", "bottom"]:
		_below.add_theme_constant_override("margin_" + side, PAD_PX)
	_below.add_theme_constant_override(&"margin_top", 6)
	_below.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_parts.add_child(_below)
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 4)
	_below.add_child(column)
	var line := HBoxContainer.new()
	column.add_child(line)
	line.add_child(_title)
	_title.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	_title.add_theme_font_size_override(&"font_size", FIGURE_PX)
	_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_title.clip_text = true
	_title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_title.mouse_filter = Control.MOUSE_FILTER_PASS
	_strong(_label(line, "", _chainage))
	column.add_child(_figures)
	_figures.setup(false, FIGURE_PX, FIGURE_PX)
	_figures.laid_out.connect(func() -> void: _shell.place_corner_card())
	column.add_child(_source)
	_source.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	_source.theme_type_variation = &"HintLabel"
	_source.add_theme_font_size_override(&"font_size", 11)
	_source.clip_text = true
	_source.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_source.mouse_filter = Control.MOUSE_FILTER_PASS
	_source.visible = false


func _build_closed() -> void:
	_padding.add_child(_closed)
	_closed.name = "Closed"
	_closed.flat = true
	_closed.focus_mode = Control.FOCUS_ALL
	_closed.set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)
	_closed.accessibility_name = tr("Map and ride")
	_closed.pressed.connect(_expand.bind(true))
	_closed.custom_minimum_size = CLOSED_PX + Vector2(0.0, 24.0)
	var column := VBoxContainer.new()
	column.set_anchors_preset(Control.PRESET_FULL_RECT)
	column.mouse_filter = Control.MOUSE_FILTER_IGNORE
	column.add_theme_constant_override(&"separation", 0)
	_closed.add_child(column)
	_small = _navigation.new_map(NavMap.FONT_PX)
	_small.plain = true
	_small.tips = false
	_small.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_small.custom_minimum_size = CLOSED_PX
	column.add_child(_small)
	var margin := _margin(PAD_PX, 2, PAD_PX, 2)
	margin.mouse_filter = Control.MOUSE_FILTER_IGNORE
	column.add_child(margin)
	_strong(_label(margin, "", _small_text))


static func _margin(left: int, top: int, right: int, bottom: int) -> MarginContainer:
	var margin := MarginContainer.new()
	margin.add_theme_constant_override(&"margin_left", left)
	margin.add_theme_constant_override(&"margin_top", top)
	margin.add_theme_constant_override(&"margin_right", right)
	margin.add_theme_constant_override(&"margin_bottom", bottom)
	return margin


static func _label(parent: Control, text: String, label := Label.new()) -> Label:
	label.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	label.text = text
	parent.add_child(label)
	return label


static func _strong(label: Label) -> void:
	label.add_theme_font_override(&"font", CoypuLook.font(true))
	label.add_theme_font_size_override(&"font_size", FIGURE_PX)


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
	var paint := NavMap.painted(func(name: StringName, alpha: float) -> Color: return CoypuLook.of(self, name, alpha))
	_map.paint_of_theme = paint
	_small.paint_of_theme = paint
	_follow.set_plate(_map.colours(), 6)
	var ink := get_theme_color(&"ink", &"DiagnosticsLegend")
	_figures.set_colours(get_theme_color(&"caption", &"DiagnosticsLegend"), ink)
	for label: Label in [_chainage, _small_text]:
		label.add_theme_color_override(&"font_color", ink)


func _on_choices() -> void:
	var ids := _navigation.chosen()
	_chainage.visible = ids.has(FigureText.CHAINAGE)
	ids.erase(FigureText.CHAINAGE)
	_figures.set_ids(ids)
	_shown_figures = null
	_pin.set_pressed_no_signal(_navigation.pin() != Pin.NO)
	var key := [_navigation.is_shown(), _navigation.chosen(), _navigation.model.tracks.is_empty(), _navigation.pin()]
	if key != _key:
		_key = key
		if _menu.visible and lacks_room():
			return  # the card opens when the menu closes, not under it
		_put_content()
		_shell.place_corner_card()


# --- the panels ---------------------------------------------------------------------------------------------------------------------

## The content goes where the user has pinned the map: the corner, or a side card under the Inspector or under the Layers.
func _put_content() -> void:
	var wanted := _navigation.pin()
	var panel := wanted if wanted == Pin.RIGHT or wanted == Pin.LEFT else Pin.NO
	var cards := _shell.side_cards()
	var focused := get_viewport().gui_get_focus_owner()
	if focused != null and not _whole.is_ancestor_of(focused):
		focused = null
	if panel != _docked:
		_expanded = false
		if is_in_panel():
			cards.set_shown(SIDE_CARD, false)
		_docked = panel as Pin
		if panel == Pin.NO:
			_whole.reparent(_padding, false)
		else:
			if _dock == null:
				_dock = DockPanel.create(SIDE_CARD, tr("Map and ride"), "")
				_dock.placeholder_label().visible = false
				_dock.set_header_visible(false)
				_dock.set_body_margins_px(0, 0, 0)
				_dock.visible = false
			cards.add(SIDE_CARD, _dock, SideCards.Column.RIGHT if panel == Pin.RIGHT else SideCards.Column.LEFT,
				{"order": 100, "keep": PANEL_KEEP, "size": PANEL_SIZE, "min_size": PANEL_MIN})
			_whole.reparent(_dock.body(), false)
			_whole.visible = true
			_parts.vertical = true
			_below.custom_minimum_size.x = 0.0
			(_map.get_parent() as Control).custom_minimum_size = Vector2(0.0, PANEL_MAP_H_MIN)
	var in_panel := is_in_panel() and _navigation.is_shown() and not _navigation.model.tracks.is_empty()
	if is_in_panel():
		cards.set_shown(SIDE_CARD, in_panel)
	_shell.focus_regions().register(UiShell.REGION_CORNER, _dock if in_panel else self as Control, UiShell.REGION_CORNER_ORDER)
	if focused != null and in_panel and not focused.has_focus():
		focused.grab_focus()


func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE and is_instance_valid(_dock) and _dock.get_parent() == null:
		_dock.free()
	elif what == NOTIFICATION_TRANSLATION_CHANGED:
		_shown_figures = null


func open() -> void:
	if is_aside():
		_kept = true
		_expand(_navigation.pin() != Pin.HERE or _in_the_way)  # one that stays open in the corner stays so over the tool as well
	elif _navigation.is_shown():
		_open_menu(_open)
	else:
		_navigation.set_shown(true)


## A card that was kept open closes only when the pointer leaves it, as the choice says.
func _on_pin(id: int) -> void:
	var was_open := is_open() and not is_in_panel()
	_navigation.set_pin(id)
	if id == Pin.NO and was_open:
		_expand(true)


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
	if by == _choose:
		_menu.add_separator()
		_menu.add_check_item(tr("The map turns with the view"))
		_menu.set_item_metadata(-1, "turn")
		_menu.set_item_checked(-1, _navigation.is_turning())
		_menu.add_item(tr("Hide the map (N)"))
		_menu.set_item_metadata(-1, "hide")
	_popup_at(_menu, by)


func _open_pin_menu() -> void:
	_pin.set_pressed_no_signal(_navigation.pin() != Pin.NO)
	_pin_menu.clear()
	for one: Array in [[tr("Keep open here"), Pin.HERE], [tr("Pin to the right panel"), Pin.RIGHT], [tr("Pin under the layers"), Pin.LEFT], [],
			[tr("Close when the pointer leaves"), Pin.NO]]:
		if one.is_empty():
			_pin_menu.add_separator()
			continue
		_pin_menu.add_radio_check_item(one[0], one[1])
		_pin_menu.set_item_checked(-1, one[1] == _navigation.pin())
	_popup_at(_pin_menu, _pin)


## Opens `popup` with its right edge under the button's: below the button where the window has room, else above it.
func _popup_at(popup: PopupMenu, by: Control) -> void:
	popup.reset_size()
	var at := Vector2i(by.get_screen_position())
	var window := get_window()
	var bottom := (0 if window.is_embedding_subwindows() else window.position.y) + window.size.y
	var y := at.y + int(by.size.y)
	if y + popup.size.y > bottom:
		y = maxi(bottom - popup.size.y, 0) if by != _open else at.y + int(by.size.y) - popup.size.y
	popup.popup(Rect2i(Vector2i(at.x + int(by.size.x) - popup.size.x, y), Vector2i.ZERO))


func _on_menu(index: int) -> void:
	var picked: Variant = _menu.get_item_metadata(index)
	if picked is String and picked == "turn":
		_navigation.set_turning(not _navigation.is_turning())
		_menu.set_item_checked(index, _navigation.is_turning())
	elif picked is String and picked == "hide":
		_navigation.set_shown(false)
	elif picked is StringName:
		var on := not _menu.is_item_checked(index)
		_menu.set_item_checked(index, on)
		_navigation.set_chosen(picked, on)
	elif picked is int:
		_navigation.set_whose(picked)
		for item in _menu.item_count:
			if _menu.get_item_metadata(item) is int:
				_menu.set_item_checked(item, item == index)


func _process(delta: float) -> void:
	if _navigation == null:
		return
	watch(_is_pointer_over(), delta)
	var opened := is_open()
	if not opened and not is_closed() or not (_whole if opened else _closed as Control).is_visible_in_tree():
		_navigation.model.refresh()  # so that the card comes with the project's first track
		return
	var figures := _navigation.figures.now()
	var station := FigureText.value(FigureText.CHAINAGE, figures)
	if not opened:
		_small.show_place(_navigation.place())
		_say(_small_text, station, "")
		return
	_map.show_place(_navigation.place())
	_say(_chainage, station, "")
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

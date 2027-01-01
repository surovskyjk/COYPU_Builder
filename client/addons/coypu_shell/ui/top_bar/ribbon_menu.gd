class_name RibbonMenu
extends MenuButton
## A menu of ribbon commands (T-347). It holds no command itself: each entry stands for a control that is parked out of sight and stays the
## one holder of its name, its state and what it does. The menu reads the controls as it opens, and a choice does what a press of the
## control would.
##
## An entry is `{"source": Control}`, with `"keep": Callable(index) -> bool` to list only some of an [OptionButton]'s choices, or
## `{"heading": String}` for a line with a heading.

const MARK := " ▾"
const ICON_PX := 18

## The commands behind the menu, in its order.
var entries: Array[Dictionary] = []
## Whether a source may be chosen now; set by the ribbon, which knows whether a project is open.
var allowed := Callable()
## Whether the menu is shown as on while a command in it is. Settings that stay on for long do not show.
var follows := true

var _choices: Array[Callable] = []  # one per item
var _marker := _Marker.new()


func _init() -> void:
	auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	theme_type_variation = &"RibbonButton"
	focus_mode = Control.FOCUS_NONE
	flat = false
	toggle_mode = true
	get_popup().auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	get_popup().index_pressed.connect(choose)
	about_to_popup.connect(fill)
	_marker.visible = false
	add_child(_marker)


func sources() -> Array[Control]:
	var out: Array[Control] = []
	for entry in entries:
		if entry.has("source"):
			out.append(entry["source"])
	return out


## Whether `control` can be reached through this menu, also through a menu inside it.
func holds(control: Control) -> bool:
	return sources().any(func(source: Control) -> bool:
		return source == control or source is RibbonMenu and (source as RibbonMenu).holds(control))


## Reads the controls again.
func fill() -> void:
	var popup := get_popup()
	popup.clear()
	_choices.clear()
	for entry in entries:
		if entry.has("heading"):
			_divide(String(entry["heading"]))
			continue
		var source: Control = entry["source"]
		if not is_instance_valid(source) or not source.visible:
			continue
		if source is OptionButton:
			_list_options(source as OptionButton, entry.get("keep", Callable()))
		elif source is MenuButton:
			_list_menu(source as MenuButton)
		else:
			_list_command(source as BaseButton)


## The commands of the filled menu: `{name, also, run}` each, and `reason` where one cannot be chosen now.
func listed() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var popup := get_popup()
	for index in _choices.size():
		if not _choices[index].is_valid():
			continue
		var tip := popup.get_item_tooltip(index)
		var found := {"name": popup.get_item_text(index), "also": tip.get_slice("\n", 0).get_slice("  (", 0), "run": _choices[index]}
		if popup.is_item_disabled(index):
			found["reason"] = _reason(tip)
		out.append(found)
	return out


## Why a command is off: the last line of its tooltip, where that is more than its name and what it does; else the menu's, or that it is.
func _reason(tip: String) -> String:
	var source := sources()[0]
	var said := tip if tip.get_slice_count("\n") > 2 else ""
	if said.is_empty() and source is MenuButton and source.get("disabled") and source.tooltip_text.contains("\n"):
		said = source.tooltip_text
	if not _allowed(source):
		return Ribbon.no_project_text()
	return said.get_slice("\n", said.get_slice_count("\n") - 1) if not said.is_empty() else TranslationServer.translate("This cannot be done just now.")


## Does what the item `index` stands for.
func choose(index: int) -> void:
	if index >= 0 and index < _choices.size() and _choices[index].is_valid():
		_choices[index].call()


## What a press of the mouse on `button` does.
static func press(button: BaseButton) -> void:
	if button == null or button.disabled:
		return
	if button.toggle_mode:
		button.button_pressed = true if button.button_group != null else not button.button_pressed
	button.pressed.emit()


## The menu shows whether something in it is on, or needs a look ([member Node.metadata/warn]).
func _process(_delta: float) -> void:
	if not is_visible_in_tree():
		return
	var on := false
	var warn := false
	for source in sources():
		if not is_instance_valid(source):
			continue
		if source is BaseButton and not source is MenuButton and not source is OptionButton:
			on = on or follows and (source as BaseButton).toggle_mode and (source as BaseButton).button_pressed
		warn = warn or bool(source.get_meta(&"warn", false))
	if not get_popup().visible and button_pressed != on:
		set_pressed_no_signal(on)
	_marker.visible = warn


func _divide(heading: String) -> void:
	var popup := get_popup()
	if popup.item_count == 0 and heading.is_empty():
		return
	popup.add_separator(heading)
	_choices.append(Callable())


func _list_command(source: BaseButton) -> void:
	var popup := get_popup()
	var title := String(source.get_meta(&"title", source.get("text"))).trim_suffix(MARK)
	var picture := source.get("icon") as Texture2D
	if source.toggle_mode:
		popup.add_icon_check_item(picture, title)
		popup.set_item_checked(popup.item_count - 1, source.button_pressed)
	else:
		popup.add_icon_item(picture, title)
	var last := popup.item_count - 1
	popup.set_item_icon_max_width(last, ICON_PX)
	var reason := Ribbon.no_project_text()
	var tip := source.tooltip_text
	popup.set_item_tooltip(last, tip if _allowed(source) or tip.contains(reason) else tr("%s\n%s") % [tip, reason])
	popup.set_item_disabled(last, source.disabled or not _allowed(source))
	_choices.append(press.bind(source))


func _list_options(source: OptionButton, keep: Callable) -> void:
	var popup := get_popup()
	var heading := -1  # of the choices that follow, shown only when one of them is
	for index in source.item_count:
		if source.is_item_separator(index):
			heading = index
			continue
		if keep.is_valid() and not keep.call(index):
			continue
		if heading >= 0:
			_divide(source.get_item_text(heading))
			heading = -1
		popup.add_radio_check_item(source.get_item_text(index))
		var last := popup.item_count - 1
		popup.set_item_checked(last, index == source.selected)
		popup.set_item_tooltip(last, source.get_item_tooltip(index))
		popup.set_item_disabled(last, source.disabled or source.is_item_disabled(index) or not _allowed(source))
		_choices.append(_select.bind(source, index))


## The items of another menu, in the order they stand there.
func _list_menu(source: MenuButton) -> void:
	source.about_to_popup.emit()
	var popup := get_popup()
	var other := source.get_popup()
	_divide(source.text.trim_suffix(MARK))
	for index in other.item_count:
		if other.is_item_separator(index):
			_divide(other.get_item_text(index))
			continue
		var picture := other.get_item_icon(index)
		if other.is_item_radio_checkable(index):
			popup.add_radio_check_item(other.get_item_text(index))
		elif other.is_item_checkable(index):
			popup.add_check_item(other.get_item_text(index))
		else:
			popup.add_item(other.get_item_text(index))
		var last := popup.item_count - 1
		if picture != null:
			popup.set_item_icon(last, picture)
			popup.set_item_icon_max_width(last, ICON_PX)
		popup.set_item_checked(last, other.is_item_checked(index))
		popup.set_item_tooltip(last, other.get_item_tooltip(index))
		popup.set_item_disabled(last, source.disabled or other.is_item_disabled(index) or not _allowed(source))
		_choices.append(_pass_on.bind(other, index))


func _allowed(source: Control) -> bool:
	return not allowed.is_valid() or bool(allowed.call(source))


static func _select(source: OptionButton, index: int) -> void:
	source.select(index)
	source.item_selected.emit(index)


static func _pass_on(popup: PopupMenu, index: int) -> void:
	popup.id_pressed.emit(popup.get_item_id(index))
	popup.index_pressed.emit(index)


## A dot at the upper right corner: something behind this menu is out of date.
class _Marker extends Control:
	const PX := 8.0

	func _init() -> void:
		name = "Marker"
		mouse_filter = Control.MOUSE_FILTER_IGNORE
		set_anchors_preset(Control.PRESET_TOP_RIGHT)
		offset_left = -PX - 6.0
		offset_top = 6.0
		offset_right = -6.0
		offset_bottom = 6.0 + PX

	func _draw() -> void:
		draw_circle(size * 0.5, PX * 0.5, CoypuLook.of(self, &"warning"))

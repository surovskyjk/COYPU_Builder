class_name HelpMenu
extends MenuButton
## The ribbon's Help menu (T-323): at the right end of the tab headers, a question mark in the compact ribbon. It is filled as it opens:
## each part of the app that has help to offer adds its own entries ([method add_source]), and an entry's metadata is what it calls.

const COMPACT_TEXT := "?"
## The space left and right of the question mark: the compact ribbon has no pixel to spare on its fullest tab.
const COMPACT_MARGIN_PX := 5.0

var _sources: Array[Callable] = []
var _compact := false
var _styling := false


func _init() -> void:
	name = "HelpMenu"
	auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	theme_type_variation = &"RibbonButton"
	focus_mode = Control.FOCUS_NONE
	flat = false
	size_flags_horizontal = Control.SIZE_EXPAND | Control.SIZE_SHRINK_END
	get_popup().auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	get_popup().index_pressed.connect(_on_pressed)
	about_to_popup.connect(fill)
	set_compact(false)


## `source` is `func(menu: HelpMenu) -> void` and adds entries with [method entry]; `first` puts it before the others.
func add_source(source: Callable, first := false) -> void:
	if first:
		_sources.push_front(source)
	else:
		_sources.append(source)


## Adds the entry `text`, which calls `run`. `done` puts a tick before it.
func entry(text: String, tip: String, run: Callable, done := false) -> void:
	var popup := get_popup()
	if done:
		popup.add_check_item(text)
		popup.set_item_checked(popup.item_count - 1, true)
	else:
		popup.add_item(text)
	popup.set_item_metadata(popup.item_count - 1, run)
	popup.set_item_tooltip(popup.item_count - 1, tip)


func divide(heading := "") -> void:
	get_popup().add_separator(heading)


func fill() -> void:
	get_popup().clear()
	for source in _sources:
		if source.is_valid():
			source.call(self)


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED and is_inside_tree():
		_style()


func set_compact(compact: bool) -> void:
	_compact = compact
	text = COMPACT_TEXT if compact else tr("Help") + Ribbon.MENU_MARK
	tooltip_text = tr("Help: the tutorial and the manual")
	size_flags_horizontal = Control.SIZE_FILL if compact else Control.SIZE_EXPAND | Control.SIZE_SHRINK_END
	_style()


func _style() -> void:
	if _styling:  # an override changes the theme again
		return
	_styling = true
	for style: StringName in [&"normal", &"hover", &"pressed", &"hover_pressed", &"disabled", &"focus"]:
		remove_theme_stylebox_override(style)
		if _compact:
			var box: StyleBox = get_theme_stylebox(style).duplicate()
			box.content_margin_left = COMPACT_MARGIN_PX
			box.content_margin_right = COMPACT_MARGIN_PX
			add_theme_stylebox_override(style, box)
	_styling = false


func _on_pressed(index: int) -> void:
	var run: Variant = get_popup().get_item_metadata(index)
	if run is Callable and (run as Callable).is_valid():
		(run as Callable).call()

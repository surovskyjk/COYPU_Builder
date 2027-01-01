class_name HelpMenu
extends MenuButton
## The ribbon's Help menu (T-323), the last command of the tab Project (T-347). It is filled as it opens:
## each part of the app that has help to offer adds its own entries ([method add_source]), and an entry's metadata is what it calls.

var _sources: Array[Callable] = []


func _init() -> void:
	name = "HelpMenu"
	auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	theme_type_variation = &"RibbonButton"
	focus_mode = Control.FOCUS_NONE
	flat = false
	text = tr("Help") + RibbonMenu.MARK
	icon = Ribbon.load_icon("help")
	tooltip_text = tr("Help: the tutorial and the manual")
	get_popup().auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	get_popup().index_pressed.connect(_on_pressed)
	about_to_popup.connect(fill)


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


func _on_pressed(index: int) -> void:
	var run: Variant = get_popup().get_item_metadata(index)
	if run is Callable and (run as Callable).is_valid():
		(run as Callable).call()

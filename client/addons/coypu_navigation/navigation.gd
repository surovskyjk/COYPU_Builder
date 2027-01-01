class_name Navigation
extends Node
## The map's and the figures' common part (T-328): the project's lines, stops and structures ([member model]), its imagery ([member imagery]),
## the figures ([member figures]) and the user's choices, which [UserSettings] keeps. The desktop's card and the panel in VR are two views of
## one of these, so what is chosen in one holds in the other.

signal choices_changed()

const NO_FIGURES := "none"
## A zoom is kept once it has rested so long: a wheel's every notch would write the settings.
const KEEP_AFTER_S := 0.6

var model := NavModel.new()
var imagery := MapImagery.new()
var figures := LiveFigures.new()

var _settings: UserSettings
var _view := Callable()
var _width_m := NavMap.WIDTH_DEFAULT_M
var _keep := Timer.new()


## `sources` are the composition root's Callables: `lines`, `structures` and `playback` as [method NavModel.setup] takes them, and `view`, which gives the
## user's [NavPlace].
func setup(settings: UserSettings, terrain: TerrainField, sources: Dictionary) -> void:
	name = "Navigation"
	_settings = settings
	_view = sources["view"]
	model.setup(sources["lines"], sources["structures"], sources["playback"])
	imagery.setup(terrain)
	figures.setup(model, _view)
	for part: Node in [model, imagery, figures, _keep]:
		add_child(part)
	_keep.one_shot = true
	_keep.wait_time = KEEP_AFTER_S
	_keep.timeout.connect(func() -> void: _settings.set_navigation(&"width_m", _width_m))
	_width_m = clampf(_settings.navigation(&"width_m"), NavMap.WIDTH_MIN_M, NavMap.WIDTH_MAX_M)
	figures.set_whose(clampi(_settings.navigation(&"whose"), 0, LiveFigures.Whose.size() - 1))


## The user's place now.
func place() -> NavPlace:
	return _view.call()


## A map that shows this project and keeps the user's zoom and orientation.
func new_map(font_px: float) -> NavMap:
	var map := NavMap.new()
	map.font_px = font_px
	map.take_choices(self)
	map.setup(model, imagery)
	map.zoomed.connect(func(width_m: float) -> void:
		_width_m = width_m
		if _keep.is_inside_tree():
			_keep.start()
		choices_changed.emit())
	choices_changed.connect(map.take_choices.bind(self))
	return map


## The metres across a map's shorter side.
func width_m() -> float:
	return _width_m


func is_shown() -> bool:
	return _settings.navigation(&"shown")


func set_shown(on: bool) -> void:
	_choose(&"shown", on)


func is_turning() -> bool:
	return _settings.navigation(&"turning")


func set_turning(on: bool) -> void:
	_choose(&"turning", on)


## Where the map stays open, a [enum NavigationCard.Pin].
func pin() -> int:
	return _settings.navigation(&"pin")


func set_pin(place_of_map: int) -> void:
	_choose(&"pin", place_of_map)


func whose() -> LiveFigures.Whose:
	return figures.whose


func set_whose(wanted: LiveFigures.Whose) -> void:
	figures.set_whose(wanted)
	_choose(&"whose", int(wanted))


static func whose_name(one: LiveFigures.Whose) -> String:
	match one:
		LiveFigures.Whose.TRAIN:
			return TranslationServer.translate("The train")
		LiveFigures.Whose.PLACE:
			return TranslationServer.translate("My place")
	return TranslationServer.translate("Automatic", "whose figures")


## The figures the user has chosen, in the order of [constant FigureText.ALL].
func chosen() -> Array[StringName]:
	var kept: String = _settings.navigation(&"figures")
	if kept.is_empty():
		return FigureText.DEFAULT.duplicate()
	var ids := kept.split(",")
	var out: Array[StringName] = []
	for id in FigureText.ALL:
		if ids.has(String(id)):
			out.append(id)
	return out


func set_chosen(id: StringName, on: bool) -> void:
	var ids := PackedStringArray()
	var now := chosen()
	for one in FigureText.ALL:
		if on if one == id else now.has(one):
			ids.append(String(one))
	_choose(&"figures", ",".join(ids) if not ids.is_empty() else NO_FIGURES)


func _choose(choice: StringName, value: Variant) -> void:
	_settings.set_navigation(choice, value)
	choices_changed.emit()

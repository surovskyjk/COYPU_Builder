class_name LiveryMenu
extends MenuButton
## **Livery** on the ribbon's Animate tab (T-310): the pattern the bound train is painted in, one of the six of [VehicleLivery] or the usual
## one of each car's look. The choice is kept with the vehicle in the project (`trainset.set_livery`), and undo takes it back.

const ICON := preload("res://addons/coypu_shell/assets/icons/livery.svg")
const _ICON_PX := 18

## `func() -> String`: the trainset the menu paints, "" when no train is shown.
var _train := Callable()
## Coroutine `func(trainset_id: String, livery: String) -> bool`. Tests replace it.
var painter: Callable = func(trainset_id: String, livery: String) -> bool: return await Session.set_livery(trainset_id, livery)


func _init() -> void:
	name = "LiveryMenu"
	theme_type_variation = &"RibbonButton"
	flat = false
	focus_mode = Control.FOCUS_NONE
	icon = ICON
	add_theme_constant_override(&"icon_max_width", _ICON_PX)
	icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
	vertical_icon_alignment = VERTICAL_ALIGNMENT_TOP
	get_popup().index_pressed.connect(choose)
	about_to_popup.connect(refresh)


func setup(train: Callable) -> void:
	_train = train
	refresh()


func _ready() -> void:
	EventBus.trainset_ready.connect(func(_id: String) -> void: refresh())
	EventBus.runs_changed.connect(refresh)
	refresh()


## The compact ribbon shows the icon beside the text.
func set_compact(compact: bool) -> void:
	icon_alignment = HORIZONTAL_ALIGNMENT_LEFT if compact else HORIZONTAL_ALIGNMENT_CENTER
	vertical_icon_alignment = VERTICAL_ALIGNMENT_CENTER if compact else VERTICAL_ALIGNMENT_TOP


## The names of the menu's items: the usual livery first, then the six in the order of [constant VehicleLivery.KEYS].
static func item_names() -> PackedStringArray:
	return PackedStringArray([
		TranslationServer.translate("Usual for the vehicle"), TranslationServer.translate("Band", "livery"), TranslationServer.translate("Sweep", "livery"),
		TranslationServer.translate("Halves", "livery"), TranslationServer.translate("Ribbon", "livery"), TranslationServer.translate("Lined", "livery"),
		TranslationServer.translate("Slats", "livery")])


func train_id() -> String:
	return String(_train.call()) if _train.is_valid() else ""


## The livery the bound train states, "" for the usual one.
func worn() -> String:
	var dto: Variant = Session.trainset(train_id())
	var cars: Array = (dto as Dictionary).get("cars", []) if dto is Dictionary else []
	return "" if cars.is_empty() else String((cars[0] as Dictionary).get("livery", ""))


## Reads the bound train again; the composition root calls it when another train is bound.
func refresh() -> void:
	text = tr("Livery")
	var shown := Session.trainset(train_id()) is Dictionary
	disabled = not shown
	tooltip_text = tr("Livery\nThe pattern the train is painted in, in its own colour. It is kept with the vehicle.") if shown else tr("Livery\nOpen or compute a run first.")
	var popup := get_popup()
	popup.clear()
	var current := VehicleLivery.KEYS.find(worn()) + 1
	for title in item_names():
		popup.add_radio_check_item(title)
	popup.set_item_checked(current, true)


## Coroutine. Paints the bound train in the livery of item `index`; the one it wears already is no change.
func choose(index: int) -> void:
	var key := "" if index <= 0 else VehicleLivery.KEYS[index - 1]
	var id := train_id()
	if id.is_empty() or key == worn():
		return
	await painter.call(id, key)
	refresh()

class_name VariantPicker
extends HBoxContainer
## The variant switcher (T-182, D17): a dropdown of the project's variants, the preferred one marked, and a "Variants…" button. It is
## self-contained, so the ribbon can hold it: choosing a variant calls [method Session.activate_variant], which activates it and reads the
## document views again as an open does, keeping the camera. The list follows [signal EventBus.variants_changed]. The dropdown keeps a
## fixed width and clips a long name, whose whole text is its tooltip, so the control's width never depends on the names.

## Emitted when "Variants…" is pressed: the shell opens the Variants dialog.
signal manage_requested()

const SCENE_PATH := "res://addons/coypu_shell/ui/variants/variant_picker.tscn"
## The dropdown's fixed width, in pixels.
const DROPDOWN_W := 150.0

var _dropdown: OptionButton
var _manage: Button
var _ids: PackedStringArray = []
var _switching := false


## A picker from its scene.
static func create() -> VariantPicker:
	return (load(SCENE_PATH) as PackedScene).instantiate() as VariantPicker


func _ready() -> void:
	add_theme_constant_override(&"separation", 4)
	_dropdown = OptionButton.new()
	_dropdown.name = "Dropdown"
	_dropdown.fit_to_longest_item = false
	_dropdown.clip_text = true
	_dropdown.custom_minimum_size = Vector2(DROPDOWN_W, 0.0)
	_dropdown.focus_mode = Control.FOCUS_ALL
	_dropdown.item_selected.connect(_on_item_selected)
	add_child(_dropdown)
	_manage = Button.new()
	_manage.name = "Manage"
	_manage.text = tr("Variants…")
	_manage.tooltip_text = tr("Create, rename, compare and delete the project's variants.")
	_manage.focus_mode = Control.FOCUS_ALL
	_manage.pressed.connect(manage_requested.emit)
	add_child(_manage)
	EventBus.variants_changed.connect(_rebuild)
	_rebuild()


func dropdown() -> OptionButton:
	return _dropdown


func manage_button() -> Button:
	return _manage


## Shows or hides the "Variants…" button, for a place with room for the dropdown alone.
func set_manage_visible(shown: bool) -> void:
	_manage.visible = shown


## The variant ids in the dropdown's order.
func ids() -> PackedStringArray:
	return _ids


## Whether a switch is in flight.
func is_switching() -> bool:
	return _switching


## The text a variant shows in the dropdown: its name, marked when it is the preferred one.
static func item_text(variant: Dictionary) -> String:
	var variant_name := String(variant.get("name", ""))
	if bool(variant.get("preferred", false)):
		return TranslationServer.translate("%s (preferred)", "narrow picker") % variant_name
	return variant_name


func _rebuild() -> void:
	_dropdown.clear()
	_ids = PackedStringArray()
	var active := Session.active_variant_id()
	for variant: Dictionary in Session.variants():
		DataText.add_item(_dropdown, item_text(variant))
		_ids.append(String(variant.get("id", "")))
	var index := _ids.find(active)
	_dropdown.select(index)
	_dropdown.disabled = _ids.is_empty() or _switching
	# The dropdown clips a long text, so its tooltip is the whole text as the list shows it, the preferred mark included (T-207 A, F114).
	var active_text := item_text(Session.variant_by_id(active)) if index >= 0 else ""
	_dropdown.tooltip_text = tr("The variant you edit in: %s") % active_text if index >= 0 else tr("No project variants are listed yet.")


func _on_item_selected(index: int) -> void:
	if index < 0 or index >= _ids.size() or _ids[index] == Session.active_variant_id():
		return
	_switch(_ids[index])


## Coroutine. Activates `variant_id`; a refusal restores the dropdown and goes to the status bar.
func _switch(variant_id: String) -> void:
	_switching = true
	_dropdown.disabled = true
	var envelope := await Session.activate_variant(variant_id)
	_switching = false
	if envelope.type != "res":
		EventBus.status_message.emit(Messages.of_error(envelope.error))
	else:
		EventBus.status_message.emit(tr("Switched to the variant “%s”.") % Session.active_variant_name())
	_rebuild()

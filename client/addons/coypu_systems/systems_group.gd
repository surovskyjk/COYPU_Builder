class_name SystemsGroup
extends HBoxContainer
## The Systems group of the Model tab (T-198): one button per rule kind of `rule.list` (catenary, platform, trolleybus wires, signals, level
## crossing, and T-264's kilometre and hectometre posts). A kind whose rules all say `available: false`, or that has no rule, is disabled, with the reason in its tooltip. In the compact
## (Sandbox) ribbon the group is one "Systems" menu button listing the same kinds, because the Model tab has no room for five. The group
## owns no behaviour: choosing a kind emits [signal kind_chosen].

signal kind_chosen(kind: String)

const ICON_DIR := "res://addons/coypu_systems/assets/icons/"
const ICON_PX := 18
const MENU_MARK := " ▾"

var _buttons := {}  # kind -> Button
var _menu := MenuButton.new()
var _enabled := {}  # kind -> bool
var _reasons := {}  # kind -> String, "" when enabled
var _compact := false


func _init() -> void:
	name = "Systems"
	add_theme_constant_override(&"separation", 2)
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	for kind in SystemsText.KINDS:
		var button := Button.new()
		button.name = "System_" + kind
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.icon = load_icon(kind)
		button.add_theme_constant_override(&"icon_max_width", ICON_PX)
		button.pressed.connect(_on_kind_pressed.bind(kind))
		add_child(button)
		_buttons[kind] = button
		_enabled[kind] = false
		_reasons[kind] = SystemsText.unavailable_reason(kind, false)
	_menu.name = "SystemsMenu"
	_menu.theme_type_variation = &"RibbonButton"
	_menu.focus_mode = Control.FOCUS_NONE
	_menu.icon = load_icon(SystemsText.CATENARY)
	_menu.add_theme_constant_override(&"icon_max_width", ICON_PX)
	_menu.icon_alignment = HORIZONTAL_ALIGNMENT_LEFT
	_menu.get_popup().id_pressed.connect(_on_menu_pressed)
	add_child(_menu)
	_apply()


static func load_icon(kind: String) -> Texture2D:
	var path := ICON_DIR + "system_" + kind + ".svg"
	return load(path) as Texture2D if ResourceLoader.exists(path) else null


## Takes the entries of `rule.list`: a kind is enabled when one of its rules is available.
func set_rules(rules: Array) -> void:
	for kind in SystemsText.KINDS:
		var has_rules := false
		var available := false
		for rule: Dictionary in rules:
			if String(rule.get("kind", "")) != kind:
				continue
			has_rules = true
			available = available or bool(rule.get("available", false))
		_enabled[kind] = available
		_reasons[kind] = "" if available else SystemsText.unavailable_reason(kind, has_rules)
	_apply()


## Compact: the one Systems menu button; otherwise a labelled button per kind.
func set_compact(compact: bool) -> void:
	_compact = compact
	_apply()


func is_compact() -> bool:
	return _compact


func is_kind_enabled(kind: String) -> bool:
	return bool(_enabled.get(kind, false))


## Why `kind` is disabled, or "".
func reason(kind: String) -> String:
	return String(_reasons.get(kind, ""))


func button(kind: String) -> Button:
	return _buttons.get(kind)


func menu_button() -> MenuButton:
	return _menu


## The menu's item of `kind`, or -1.
func menu_index(kind: String) -> int:
	return SystemsText.KINDS.find(kind)


## Chooses `kind` as its button or menu item does: nothing when it is disabled.
func choose(kind: String) -> void:
	if is_kind_enabled(kind):
		kind_chosen.emit(kind)


func _apply() -> void:
	for kind in SystemsText.KINDS:
		var button: Button = _buttons[kind]
		button.visible = not _compact
		button.text = SystemsText.button_title(kind)  # T-264: two shorter labels make room for Posts
		button.disabled = not is_kind_enabled(kind)
		button.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
		button.vertical_icon_alignment = VERTICAL_ALIGNMENT_TOP
		button.tooltip_text = _tooltip(kind)
	_menu.visible = _compact
	_menu.text = tr("Systems") + MENU_MARK
	_menu.tooltip_text = tr("Systems\nPlace catenary, platforms, trolleybus wires, signals, level crossings and posts by rule along a track.")
	var popup := _menu.get_popup()
	popup.clear()
	for kind in SystemsText.KINDS:
		var index := popup.item_count
		popup.add_icon_item(load_icon(kind), SystemsText.kind_title(kind), index)
		popup.set_item_disabled(index, not is_kind_enabled(kind))
		popup.set_item_tooltip(index, _tooltip(kind))
		popup.set_item_icon_max_width(index, ICON_PX)


func _tooltip(kind: String) -> String:
	var lines := PackedStringArray([SystemsText.kind_title(kind), SystemsText.kind_tip(kind)])
	if not is_kind_enabled(kind):
		lines.append(reason(kind))
	return "\n".join(lines)


func _on_kind_pressed(kind: String) -> void:
	choose(kind)


func _on_menu_pressed(id: int) -> void:
	if id >= 0 and id < SystemsText.KINDS.size():
		choose(SystemsText.KINDS[id])

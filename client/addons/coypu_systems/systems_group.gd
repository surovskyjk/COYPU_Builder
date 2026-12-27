class_name SystemsGroup
extends HBoxContainer
## The Systems group of the Equip tab (T-198): one button per rule kind of `rule.list` (catenary, platform, trolleybus wires, signals, level
## crossing, T-264's kilometre and hectometre posts, and T-287's signs). A kind whose rules all say `available: false`, or that has no
## rule, is disabled, with the reason in its tooltip. In the compact (Sandbox) ribbon the group is one "Systems" menu button listing the
## same kinds, because the compact tab has no room for them. In the full ribbon, for the same reason, the platform's furniture shares the
## platform's button, Platform ▾, a menu of the two (T-286), and signals and crossings, and posts and signs, stand one above the other (T-287). The group owns no
## behaviour: choosing a kind emits [signal kind_chosen].

signal kind_chosen(kind: String)
## "Rerun" was pressed (T-317): the editor sends one `generator.rerun_outdated`.
signal rerun_requested()

const ICON_DIR := "res://addons/coypu_systems/assets/icons/"
const ICON_PX := 18
const MENU_MARK := " ▾"
## The kinds in the menu of Platform ▾ (T-286).
const PLATFORM_KINDS: Array[String] = [SystemsText.PLATFORM, SystemsText.PLATFORM_FURNITURE]
## The kinds that share a column of the full ribbon, a small button each with its icon beside the label.
const STACKS: Array[Array] = [[SystemsText.SIGNALS, SystemsText.CROSSING], [SystemsText.POSTS, SystemsText.SIGNS]]
const STACKED_ICON_PX := 14

var _buttons := {}  # kind -> Button
var _stacks: Array[VBoxContainer] = []  # one per entry of STACKS
var _menu := MenuButton.new()
var _enabled := {}  # kind -> bool
var _reasons := {}  # kind -> String, "" when enabled
var _compact := false
var _rerun := Button.new()  # shown only while a rule is out of date (T-317)


func _init() -> void:
	name = "Systems"
	add_theme_constant_override(&"separation", 2)
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	for index in STACKS.size():
		var stack := VBoxContainer.new()
		stack.name = "Stack%d" % index
		stack.add_theme_constant_override(&"separation", 0)
		stack.alignment = BoxContainer.ALIGNMENT_CENTER
		_stacks.append(stack)
	for kind in SystemsText.KINDS:
		if kind == SystemsText.PLATFORM_FURNITURE:
			_buttons[kind] = _buttons[SystemsText.PLATFORM]
			_enabled[kind] = false
			_reasons[kind] = SystemsText.unavailable_reason(kind, false)
			continue
		var button: Button = MenuButton.new() if kind == SystemsText.PLATFORM else Button.new()
		button.name = "System_" + kind
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.icon = load_icon(kind)
		button.add_theme_constant_override(&"icon_max_width", STACKED_ICON_PX if stack_of(kind) >= 0 else ICON_PX)
		if kind == SystemsText.PLATFORM:
			(button as MenuButton).flat = false
			(button as MenuButton).get_popup().id_pressed.connect(_on_menu_pressed)
		else:
			button.pressed.connect(_on_kind_pressed.bind(kind))
		(_stacks[stack_of(kind)] if stack_of(kind) >= 0 else self as Node).add_child(button)
		_buttons[kind] = button
		_enabled[kind] = false
		_reasons[kind] = SystemsText.unavailable_reason(kind, false)
	for stack in _stacks:
		add_child(stack)
	_menu.name = "SystemsMenu"
	_menu.theme_type_variation = &"RibbonButton"
	_menu.focus_mode = Control.FOCUS_NONE
	_menu.icon = load_icon(SystemsText.CATENARY)
	_menu.add_theme_constant_override(&"icon_max_width", ICON_PX)
	_menu.icon_alignment = HORIZONTAL_ALIGNMENT_LEFT
	_menu.get_popup().id_pressed.connect(_on_menu_pressed)
	add_child(_menu)
	_rerun.name = "RerunOutdated"
	_rerun.theme_type_variation = &"RibbonButton"
	_rerun.focus_mode = Control.FOCUS_NONE
	_rerun.visible = false
	_rerun.pressed.connect(func() -> void: rerun_requested.emit())
	add_child(_rerun)
	_apply()


## The place in [constant STACKS] of the column `kind` stands in, or -1.
static func stack_of(kind: String) -> int:
	return STACKS.find_custom(func(kinds: Array) -> bool: return kinds.has(kind))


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


## Shows how many of `generators` (`object.list`) are out of date, with each one's reason in the tooltip; none hides the button.
func set_outdated(generators: Array) -> void:
	var lines := PackedStringArray()
	for generator: Dictionary in generators:
		var reasons: Array = generator.get("outdated", [])
		if not reasons.is_empty():
			lines.append("%s: %s" % [String(generator.get("name", "")), SystemsText.outdated_sentence(reasons)])
	_rerun.visible = not lines.is_empty()
	_rerun.text = tr("Rerun (%d)") % lines.size()
	_rerun.tooltip_text = tr("Run the outdated rules again, in one undo step.") + "\n" + "\n".join(lines)


func rerun_button() -> Button:
	return _rerun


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


## The button of `kind`; the platform's furniture has the platform's.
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
		if kind == SystemsText.PLATFORM_FURNITURE:
			continue
		var button: Button = _buttons[kind]
		button.visible = not _compact
		button.text = SystemsText.button_title(kind)  # T-264: two shorter labels make room for Posts
		button.disabled = not is_kind_enabled(kind)
		var stacked := stack_of(kind) >= 0
		button.icon_alignment = HORIZONTAL_ALIGNMENT_LEFT if stacked else HORIZONTAL_ALIGNMENT_CENTER
		button.vertical_icon_alignment = VERTICAL_ALIGNMENT_CENTER if stacked else VERTICAL_ALIGNMENT_TOP
		button.alignment = HORIZONTAL_ALIGNMENT_LEFT if stacked else HORIZONTAL_ALIGNMENT_CENTER
		button.tooltip_text = _tooltip(kind)
	var platforms: MenuButton = _buttons[SystemsText.PLATFORM]
	platforms.text += MENU_MARK
	platforms.disabled = not PLATFORM_KINDS.any(is_kind_enabled)
	platforms.tooltip_text = "\n\n".join(PLATFORM_KINDS.map(_tooltip))
	_fill(platforms.get_popup(), PLATFORM_KINDS)
	for stack in _stacks:
		stack.visible = not _compact
	_menu.visible = _compact
	_menu.text = tr("Systems") + MENU_MARK
	_menu.tooltip_text = tr("Systems\nPlace catenary, platforms and their furniture, trolleybus wires, signals, level crossings, posts and signs by rule along a track.")
	_fill(_menu.get_popup(), SystemsText.KINDS)


## Lists `kinds` in `popup`, each item's id its place in [constant SystemsText.KINDS].
func _fill(popup: PopupMenu, kinds: Array[String]) -> void:
	popup.clear()
	for kind in kinds:
		var index := popup.item_count
		popup.add_icon_item(load_icon(kind), SystemsText.kind_title(kind), menu_index(kind))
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

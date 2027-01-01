class_name SystemsGroup
extends HBoxContainer
## The ribbon's commands that place systems by rule (T-198): one button per rule kind of `rule.list` (catenary, platforms and their furniture,
## trolleybus wires, signals, level crossings, posts and signs). [RibbonRows] says where each stands (T-347). A kind whose rules all say
## `available: false`, or that has no rule, is disabled, with the reason in its tooltip. The group owns no behaviour: choosing a kind emits
## [signal kind_chosen].

signal kind_chosen(kind: String)
## "Rerun" was pressed (T-317): the editor sends one `generator.rerun_outdated`.
signal rerun_requested()

const ICON_DIR := "res://addons/coypu_systems/assets/icons/"

var _buttons := {}  # kind -> Button
var _enabled := {}  # kind -> bool
var _reasons := {}  # kind -> String, "" when enabled
var _rerun := Button.new()  # shown only while a rule is out of date (T-317)


func _init() -> void:
	name = "Systems"
	for kind in SystemsText.KINDS:
		var button := Button.new()
		button.name = "System_" + kind
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.icon = load_icon(kind)
		button.pressed.connect(choose.bind(kind))
		add_child(button)
		_buttons[kind] = button
		_enabled[kind] = false
		_reasons[kind] = SystemsText.unavailable_reason(kind, false)
	_rerun.name = "RerunOutdated"
	_rerun.theme_type_variation = &"RibbonButton"
	_rerun.focus_mode = Control.FOCUS_NONE
	_rerun.icon = Ribbon.load_icon("rerun")
	_rerun.visible = false
	_rerun.pressed.connect(func() -> void: rerun_requested.emit())
	add_child(_rerun)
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


## The buttons by the ids of [RibbonRows].
func ribbon_controls() -> Dictionary:
	var out := {&"system.rerun": _rerun}
	for kind in SystemsText.KINDS:
		out[StringName("system." + kind)] = _buttons[kind]
	return out


func is_kind_enabled(kind: String) -> bool:
	return bool(_enabled.get(kind, false))


## Why `kind` is disabled, or "".
func reason(kind: String) -> String:
	return String(_reasons.get(kind, ""))


func button(kind: String) -> Button:
	return _buttons.get(kind)


## Chooses `kind` as its button or menu item does: nothing when it is disabled.
func choose(kind: String) -> void:
	if is_kind_enabled(kind):
		kind_chosen.emit(kind)


func _apply() -> void:
	for kind in SystemsText.KINDS:
		var button: Button = _buttons[kind]
		button.text = SystemsText.button_title(kind)
		button.disabled = not is_kind_enabled(kind)
		button.tooltip_text = _tooltip(kind)


func _tooltip(kind: String) -> String:
	var lines := PackedStringArray([SystemsText.kind_title(kind), SystemsText.kind_tip(kind)])
	if not is_kind_enabled(kind):
		lines.append(reason(kind))
	return "\n".join(lines)

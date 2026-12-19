class_name WbsInspectorSection
extends VBoxContainer
## The Inspector's WBS row (T-214 B): the work breakdown node a design object falls under, and why, as `wbs.effective` says: assigned
## to it ("explicit"), placed by a rule of the template ("rule <n>"), or unassigned. The picker asks for a node, or for **By the
## template's rules**, which clears the object's own node.
##
## The section is a view: the Quantities editor, which outlives it, sends `wbs.effective` and `entity.set_wbs` and shows the answers
## here, so a rebuilt Inspector never resumes a request of a freed section. A subject the backend does not know as a design object
## shows no row.

## The user picked a node for the object: its id, or "" for the template's rules.
signal assign_requested(entity_id: String, node_id: String)

const WHY_EXPLICIT := "explicit"
const WHY_UNASSIGNED := "unassigned"
const WHY_RULE_PREFIX := "rule "
const RULES_ITEM := 0
const REFUSAL_COLOUR := Color(1.0, 0.45, 0.42)

var _nodes: Array[Dictionary] = []
var _id := ""
var _effective := {}
var _caption := Label.new()
var _code := Label.new()
var _why := Label.new()
var _picker := OptionButton.new()
var _message := Label.new()
var _filling := false


func _init() -> void:
	name = "WbsSection"
	visible = false
	add_theme_constant_override(&"separation", 2)
	_caption.name = "Caption"
	_caption.text = tr("WBS")
	_caption.theme_type_variation = &"MutedLabel"
	add_child(_caption)
	var row := HBoxContainer.new()
	row.name = "Row"
	row.add_theme_constant_override(&"separation", 6)
	add_child(row)
	_code.name = "Code"
	row.add_child(_code)
	_why.name = "Why"
	_why.theme_type_variation = &"MutedLabel"
	_why.clip_text = true
	_why.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(_why)
	_picker.name = "Picker"
	_picker.clip_text = true
	_picker.fit_to_longest_item = false
	_picker.tooltip_text = tr("Assign the object to a WBS node, or leave it to the template's rules")
	_picker.item_selected.connect(_on_picked)
	add_child(_picker)
	_message.name = "Message"
	_message.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_message.add_theme_color_override(&"font_color", REFUSAL_COLOUR)
	_message.visible = false
	add_child(_message)


func entity_id() -> String:
	return _id


## The backend's `WbsEffectiveDTO` of the object: `{id, code, why}`, or an empty dictionary.
func effective() -> Dictionary:
	return _effective


## The backend's reason: "explicit", "rule <n>" or "unassigned".
func why() -> String:
	return String(_effective.get("why", ""))


func code_label() -> Label:
	return _code


func why_label() -> Label:
	return _why


func picker() -> OptionButton:
	return _picker


func message_text() -> String:
	return _message.text


## The reason as the row shows it.
static func why_text(reason: String) -> String:
	if reason == WHY_EXPLICIT:
		return TranslationServer.translate("assigned here")
	if reason.begins_with(WHY_RULE_PREFIX):
		return TranslationServer.translate("by the template's rule %s") % reason.trim_prefix(WHY_RULE_PREFIX)
	return TranslationServer.translate("no node")


## Shows the object `id` with `effective`, its `WbsEffectiveDTO` (empty hides the row), and the WBS `nodes` the picker offers.
func show_effective(id: String, effective: Dictionary, nodes: Array[Dictionary]) -> void:
	_id = id
	_effective = effective.duplicate()
	_nodes = nodes
	_fill()


## Shows the sentence of a refused assignment, or nothing.
func show_message(text: String) -> void:
	_message.text = text
	_message.visible = not text.is_empty()


## Picks the node `node_id` ("" for the template's rules), as the picker does.
func pick(node_id: String) -> void:
	assign_requested.emit(_id, node_id)


func _fill() -> void:
	visible = not _effective.is_empty()
	var code: Variant = _effective.get("code")
	_code.text = String(code) if code != null else tr("Unassigned")
	var name_of := _name_of(String(code)) if code != null else ""
	_code.tooltip_text = tr("%s %s") % [String(code), name_of] if code != null else tr("No WBS node holds the object")
	_why.text = why_text(why())
	_why.tooltip_text = why()
	_filling = true
	_picker.clear()
	_picker.add_item(tr("By the template's rules"))
	_picker.set_item_metadata(RULES_ITEM, "")
	_picker.select(RULES_ITEM)
	var own := _own_node()
	for node: Dictionary in _nodes:
		_picker.add_item(tr("%s %s") % [String(node.get("code", "")), String(node.get("name", ""))])
		_picker.set_item_metadata(_picker.item_count - 1, String(node.get("id", "")))
		if String(node.get("id", "")) == own:
			_picker.select(_picker.item_count - 1)
	_filling = false


## The id of the node the object is assigned to itself, or "" when the rules place it.
func _own_node() -> String:
	if why() != WHY_EXPLICIT:
		return ""
	for node: Dictionary in _nodes:
		if String(node.get("code", "")) == String(_effective.get("code", "")):
			return String(node.get("id", ""))
	return ""


func _name_of(code: String) -> String:
	for node: Dictionary in _nodes:
		if String(node.get("code", "")) == code:
			return String(node.get("name", ""))
	return ""


func _on_picked(index: int) -> void:
	if not _filling:
		pick(String(_picker.get_item_metadata(index)))

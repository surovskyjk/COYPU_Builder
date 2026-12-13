class_name FamilyPicker
extends OptionButton
## The junction family picker of the Junctions tab (T-188, contract item 1): the families of `junction.families` for one mode, or of
## every mode, grouped by kind under a separator naming the kind, each item its name, R and 1:n. The choice is kept by its SHA-256 in
## the user settings by the owner ([signal family_chosen]); [method set_families] chooses it again when the list holds it.
##
## The picker fits the ribbon's family slot: its text is clipped, and its tooltip gives the chosen family in full.

## A family was chosen, by the user or by [method choose]: its `JunctionFamilyDTO` as a dictionary.
signal family_chosen(family: Dictionary)

const KIND_ORDER: Array[String] = ["turnout", "symmetrical_turnout", "crossover", "scissors", "diamond", "single_slip", "double_slip"]

var _families: Array[Dictionary] = []
var _shown: Array[Dictionary] = []  # the families listed, by item index (null for a separator)
var _by_item := {}  # item index -> family
var _chosen := ""


func _init() -> void:
	name = "FamilyPicker"
	clip_text = true
	fit_to_longest_item = false
	focus_mode = Control.FOCUS_NONE
	tooltip_text = tr("The junction family the tools place.")
	item_selected.connect(_on_item_selected)


## Lists `families` (the `junction.families` reply's) of `mode`, or of every mode when `mode` is empty. The family chosen before, or
## `keep` (a SHA-256) when the list holds it, stays chosen; otherwise the first family is.
func set_families(families: Array, mode: String = "", keep: String = "") -> void:
	_families = []
	for family: Variant in families:
		if family is Dictionary:
			_families.append(family)
	clear()
	_by_item.clear()
	_shown = []
	var wanted := keep if not keep.is_empty() else _chosen
	var grouped := {}
	for family in _families:
		if not mode.is_empty() and String(family.get("mode", "")) != mode:
			continue
		var kind := String(family.get("kind", ""))
		if not grouped.has(kind):
			grouped[kind] = []
		(grouped[kind] as Array).append(family)
	var kinds: Array = []
	for kind: String in KIND_ORDER:
		if grouped.has(kind):
			kinds.append(kind)
	for kind: String in grouped:
		if not kinds.has(kind):
			kinds.append(kind)
	for kind: String in kinds:
		add_separator(JunctionMessages.kind_title(kind))
		var members: Array = grouped[kind]
		members.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return String(a.get("name", "")) < String(b.get("name", "")))
		for family: Dictionary in members:
			add_item(item_text(family))
			var index := item_count - 1
			set_item_tooltip(index, family_tooltip(family))
			_by_item[index] = family
			_shown.append(family)
	var target := -1
	for index: int in _by_item:
		if String((_by_item[index] as Dictionary).get("sha256", "")) == wanted:
			target = index
			break
	if target < 0 and not _by_item.is_empty():
		var keys: Array = _by_item.keys()
		keys.sort()
		target = int(keys[0])
	if target >= 0:
		select(target)
		_set_chosen(_by_item[target] as Dictionary)
	else:
		_chosen = ""
		text = tr("No family")
		tooltip_text = tr("No junction family is known for this mode.")


## The text of a family's item: its name, R and 1:n, where the kind has them.
static func item_text(family: Dictionary) -> String:
	var parts := PackedStringArray([String(family.get("name", ""))])
	if family.get("radius_m") != null:
		parts.append(TranslationServer.translate("R %s") % Fmt.length_m(float(family["radius_m"]), 0))
	if family.get("crossing_ratio") != null:
		parts.append(TranslationServer.translate("1:%s") % Fmt.number(float(family["crossing_ratio"]), -1))
	return "  ".join(parts)


## The tooltip of a family: its kind, its name, R, 1:n, a and b, and where it comes from.
static func family_tooltip(family: Dictionary) -> String:
	var lines := PackedStringArray([JunctionMessages.kind_title(String(family.get("kind", ""))) + ": " + String(family.get("name", ""))])
	if family.get("radius_m") != null:
		lines.append(TranslationServer.translate("Radius %s") % Fmt.length_m(float(family["radius_m"]), 0))
	if family.get("crossing_ratio") != null:
		lines.append(TranslationServer.translate("Crossing 1:%s") % Fmt.number(float(family["crossing_ratio"]), -1))
	if family.get("a_m") != null and family.get("b_m") != null:
		lines.append(TranslationServer.translate("a %s, b %s") % [Fmt.length_m(float(family["a_m"])), Fmt.length_m(float(family["b_m"]))])
	if String(family.get("source", "")) == "project":
		lines.append(TranslationServer.translate("Imported into the project"))
	var description := String(family.get("description", ""))
	if not description.is_empty():
		lines.append(description)
	return "\n".join(lines)


## Chooses the family of `sha256` when it is listed. True when it is.
func choose(sha256: String) -> bool:
	for index: int in _by_item:
		if String((_by_item[index] as Dictionary).get("sha256", "")) == sha256:
			select(index)
			_set_chosen(_by_item[index] as Dictionary)
			return true
	return false


## The family chosen, or empty.
func chosen() -> Dictionary:
	for family in _families:
		if String(family.get("sha256", "")) == _chosen and not _chosen.is_empty():
			return family
	return {}


## The families listed, in the order shown.
func shown() -> Array[Dictionary]:
	return _shown


## The kinds listed, in the order shown (each under its separator).
func shown_kinds() -> PackedStringArray:
	var out := PackedStringArray()
	for family in _shown:
		var kind := String(family.get("kind", ""))
		if out.is_empty() or out[out.size() - 1] != kind:
			out.append(kind)
	return out


func _set_chosen(family: Dictionary) -> void:
	_chosen = String(family.get("sha256", ""))
	tooltip_text = family_tooltip(family)
	family_chosen.emit(family)


func _on_item_selected(index: int) -> void:
	if _by_item.has(index):
		_set_chosen(_by_item[index] as Dictionary)

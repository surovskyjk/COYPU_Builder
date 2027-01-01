class_name FamilyPicker
extends OptionButton
## The junction family picker of the Track and junctions tab (T-188, contract item 1): the families of `junction.families`, grouped by kind under a
## separator naming the kind, each item its name, R and 1:n. The choice is kept by its SHA-256 in the user settings by the owner
## ([signal family_chosen]); [method set_families] chooses it again when the list holds it.
##
## The edited design's mode comes first (T-268, contract 8): its families, by kind, then every other mode's under a separator naming
## that mode, by kind and name within it. A tram design lists the tram families first, and chooses one of them.
##
## The ribbon keeps the picker out of sight and lists its families in the menus of the junction commands, each menu those of its kinds
## ([method is_of_kinds], T-347).

## A family was chosen, by the user or by [method choose]: its `JunctionFamilyDTO` as a dictionary.
signal family_chosen(family: Dictionary)

const KIND_ORDER: Array[String] = ["turnout", "symmetrical_turnout", "crossover", "scissors", "diamond", "single_slip", "double_slip"]

var _families: Array[Dictionary] = []
var _shown: Array[Dictionary] = []  # the families listed, by item index (null for a separator)
var _by_item := {}  # item index -> family
var _chosen := ""
var _mode := ""  # of the edited design, whose families come first
var _used: Array[String] = []  # the families chosen for this mode, the last one first


func _init() -> void:
	name = "FamilyPicker"
	clip_text = true
	fit_to_longest_item = false
	focus_mode = Control.FOCUS_NONE
	tooltip_text = tr("The junction family the tools place.")
	item_selected.connect(_on_item_selected)


## Lists `families` (the `junction.families` reply's), those of `mode` first, and the other modes' after them under a separator each;
## with `mode` empty, every family by kind. The family chosen before, or `keep` (a SHA-256), stays chosen when it is listed and of
## `mode` (or `mode` has none); otherwise the first family listed is.
func set_families(families: Array, mode: String = "", keep: String = "") -> void:
	_families = []
	for family: Variant in families:
		if family is Dictionary:
			_families.append(family)
	if mode != _mode:
		_used.clear()
	_mode = mode
	clear()
	_by_item.clear()
	_shown = []
	var wanted := keep if not keep.is_empty() else _chosen
	var first: Array[Dictionary] = []
	var others := {}  # mode -> its families
	for family in _families:
		var of_mode := String(family.get("mode", ""))
		if mode.is_empty() or of_mode == mode:
			first.append(family)
		else:
			if not others.has(of_mode):
				others[of_mode] = []
			(others[of_mode] as Array).append(family)
	for kind: String in _kinds_of(first):
		add_separator(JunctionMessages.kind_title(kind))
		for family: Dictionary in _of_kind(first, kind):
			_add_family(family)
	var modes: Array = others.keys()
	modes.sort()
	for other: String in modes:
		add_separator(tr("Other mode: %s") % JunctionMessages.mode_title(other))
		var members: Array[Dictionary] = []
		members.assign(others[other])
		for kind: String in _kinds_of(members):
			for family: Dictionary in _of_kind(members, kind):
				_add_family(family)
	var target := -1
	for index: int in _by_item:
		var listed := _by_item[index] as Dictionary
		if String(listed.get("sha256", "")) == wanted and (first.is_empty() or mode.is_empty() or String(listed.get("mode", "")) == mode):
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


## The kinds of `families`, in [constant KIND_ORDER], then any other in the order met.
static func _kinds_of(families: Array[Dictionary]) -> Array[String]:
	var met: Array[String] = []
	for family in families:
		var kind := String(family.get("kind", ""))
		if not met.has(kind):
			met.append(kind)
	var kinds: Array[String] = []
	for kind: String in KIND_ORDER:
		if met.has(kind):
			kinds.append(kind)
	for kind: String in met:
		if not kinds.has(kind):
			kinds.append(kind)
	return kinds


## The families of `families` of `kind`, by name.
static func _of_kind(families: Array[Dictionary], kind: String) -> Array[Dictionary]:
	var members: Array[Dictionary] = []
	for family in families:
		if String(family.get("kind", "")) == kind:
			members.append(family)
	members.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return String(a.get("name", "")) < String(b.get("name", "")))
	return members


func _add_family(family: Dictionary) -> void:
	add_item(item_text(family))
	var index := item_count - 1
	set_item_tooltip(index, family_tooltip(family))
	_by_item[index] = family
	_shown.append(family)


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


func ribbon_controls() -> Dictionary:
	return {&"junction.family": self}


## Whether the item `index` is a family of one of `kinds`.
func is_of_kinds(index: int, kinds: Array) -> bool:
	return kinds.has(String((_by_item.get(index, {}) as Dictionary).get("kind", "")))


## Whether there is a family whose kind passes `fits` for the edited design: one of its mode, any without a design, or one the user chose
## for it from another mode.
func has_family_for(fits: Callable) -> bool:
	return _first_for(fits) >= 0


## Chooses the family used last whose kind passes `fits`, else the first listed one of the design's mode.
func choose_for(fits: Callable) -> void:
	var index := _first_for(fits)
	if index >= 0:
		select(index)
		_set_chosen(_by_item[index])


func _first_for(fits: Callable) -> int:
	for sha256 in _used:
		for index: int in _by_item:
			var used: Dictionary = _by_item[index]
			if String(used.get("sha256", "")) == sha256 and fits.call(String(used.get("kind", ""))):
				return index
	for index in item_count:
		var family: Dictionary = _by_item.get(index, {})
		if not family.is_empty() and fits.call(String(family.get("kind", ""))) and (_mode.is_empty() or family.get("mode", "") == _mode):
			return index
	return -1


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
	_used.erase(_chosen)
	_used.push_front(_chosen)
	tooltip_text = family_tooltip(family)
	family_chosen.emit(family)


func _on_item_selected(index: int) -> void:
	if _by_item.has(index):
		_set_chosen(_by_item[index] as Dictionary)

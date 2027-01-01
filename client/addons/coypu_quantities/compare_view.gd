class_name QuantitiesCompareView
extends VBoxContainer
## The comparison of two variants' quantities (T-214 B, contract 8): what `quantities.compare` answers for the shown variant (A) and
## the one chosen in **Compare with…** (B), grouped as the panel groups. The columns are Code, A, B, Difference (B − A, the backend's),
## Change and, with a price list active, ΔAmount. Each group's codes are listed under its levels with the pairs of each code under it
## (an object and its copy in the other variant, matched by lineage), then the priced lines of the group; the Total row ends the tree.
##
## A row is marked as the Compare dialog marks an object ([CompareDialog]): **Added** when it is in B only, **Removed** when it is in A
## only, **Changed** or **The same**. Every number is the backend's: a quantity through [Fmt] with its unit's decimals, money as its text,
## unchanged. Nothing is added or subtracted here; the marks compare the backend's values with zero.

const COL_CODE := 0
const COL_A := 1
const COL_B := 2
const COL_DIFFERENCE := 3
const COL_CHANGE := 4
const COL_AMOUNT := 5
const PRICED_COLUMNS := 6
const PLAIN_COLUMNS := 5
const COLUMN_MIN_PX: Array[float] = [96.0, 80.0, 80.0, 80.0, 72.0, 88.0]
## The theme's colour of the change in a row, by its state; a changed row keeps the table's own.
const CHANGE_TEXT := {
	CompareDialog.STATE_ADDED: ThemeText.SUCCESS,
	CompareDialog.STATE_REMOVED: ThemeText.ERROR,
	CompareDialog.STATE_SAME: ThemeText.MUTED,
}

var _session: QuantitiesSession
var _caption := Label.new()
var _stale := StateNote.new(StateNote.OUTDATED)
var _tree := Tree.new()
var _empty := StateNote.new()


func _init() -> void:
	name = "Compare"
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 4)
	_build()


func setup(session: QuantitiesSession) -> void:
	_session = session
	session.compare_changed.connect(refresh)
	refresh()


func tree() -> Tree:
	return _tree


func empty_note() -> StateNote:
	return _empty


func caption_label() -> Label:
	return _caption


## How a row with `a` and `b` compares: in B only, in A only, changed or the same, by the backend's values and its difference.
static func state_of(a: float, b: float, difference: float) -> String:
	if a == 0.0 and b != 0.0:
		return CompareDialog.STATE_ADDED
	if b == 0.0 and a != 0.0:
		return CompareDialog.STATE_REMOVED
	return CompareDialog.STATE_SAME if difference == 0.0 else CompareDialog.STATE_CHANGED


## A difference as the view shows it: the backend's value through [Fmt], with a plus sign when it is above zero.
static func difference_text(difference: float, dimension: String) -> String:
	var text := QuantitiesSession.quantity_text(difference, dimension)
	return "+" + text if difference > 0.0 else text


func refresh() -> void:
	if _session == null:
		return
	_tree.clear()
	var found := _session.comparison()
	var empty := _empty_text()
	_empty.say(_empty_kind(), empty)
	_tree.visible = empty.is_empty()
	_stale.visible = empty.is_empty() and bool(found.get("stale", false))
	StateNote.fade(_tree, _stale.visible)
	var a_name := _variant_name(String(found.get("variant_a", _session.variant_id())))
	var b_name := _variant_name(String(found.get("variant_b", _session.compare_with())))
	_caption.text = tr("A: %s · B: %s") % [a_name, b_name] if not _session.compare_with().is_empty() else ""
	_caption.visible = not _caption.text.is_empty()
	var priced := not (found.get("amounts", []) as Array).is_empty() or found.get("amount_total_difference") != null
	_tree.columns = PRICED_COLUMNS if priced else PLAIN_COLUMNS
	var titles := [tr("Code"), tr("A"), tr("B"), tr("Difference"), tr("Change"),
		tr("ΔAmount (%s)") % String(found.get("currency", "")) if found.get("currency") != null else tr("ΔAmount")]
	var tips := [tr("The quantity code, or the price item"), tr("Variant A: %s") % a_name, tr("Variant B: %s") % b_name,
		tr("B − A, as the program computes it"), tr("How B differs from A"), tr("The amount of B less the amount of A, exact")]
	for column in _tree.columns:
		_tree.set_column_title(column, titles[column])
		_tree.set_column_title_tooltip_text(column, tips[column])
		_tree.set_column_expand(column, column == COL_CODE)
		_tree.set_column_clip_content(column, true)
		_tree.set_column_custom_minimum_width(column, int(COLUMN_MIN_PX[column]))
	if not empty.is_empty():
		return
	var root := _tree.create_item()
	var keys := PackedStringArray(found.get("keys", []))
	var levels := {}
	for group: Variant in found.get("groups", []):
		if not group is Dictionary or keys.is_empty():
			continue
		var labels := PackedStringArray((group as Dictionary).get("labels", []))
		var parent := root
		for depth in labels.size():
			var prefix := labels.slice(0, depth + 1)
			var id := "\u001f".join(prefix)
			if not levels.has(id):
				var item := _tree.create_item(parent)
				var shown := _session.label_text(keys[depth], labels[depth])
				DataText.set_cell(item, COL_CODE, shown)
				item.set_tooltip_text(COL_CODE, tr("%s: %s") % [QuantitiesSession.key_title(keys[depth]), shown])
				item.set_metadata(COL_CODE, {"kind": "group", "labels": prefix})
				levels[id] = item
			parent = levels[id]
		_code_rows(parent, labels, (group as Dictionary).get("sums", []), (group as Dictionary).get("rows", []))
		for amount: Variant in found.get("amounts", []):
			if amount is Dictionary and PackedStringArray((amount as Dictionary).get("labels", [])) == labels:
				_amount_row(parent, amount as Dictionary, String(found.get("currency", "")))
	var total := _tree.create_item(root)
	total.set_text(COL_CODE, tr("Total"))
	total.set_tooltip_text(COL_CODE, tr("Every record of each variant, as the program sums them"))
	total.set_metadata(COL_CODE, {"kind": "total", "labels": PackedStringArray()})
	if priced:
		var difference: Variant = found.get("amount_total_difference")
		total.set_text(COL_AMOUNT, String(difference) if difference != null else "")
		total.set_text_alignment(COL_AMOUNT, HORIZONTAL_ALIGNMENT_RIGHT)
		total.set_tooltip_text(COL_AMOUNT, tr("A: %s · B: %s") % [QuantitiesSession.money_text(_text_or_empty(found.get("amount_total_a")),
			_text_or_empty(found.get("currency"))), QuantitiesSession.money_text(_text_or_empty(found.get("amount_total_b")), _text_or_empty(found.get("currency")))])
	# With no grouping the one group holds every pair: they go under the Total's codes.
	var pairs: Array = []
	if keys.is_empty():
		for group: Variant in found.get("groups", []):
			if group is Dictionary:
				pairs.append_array((group as Dictionary).get("rows", []))
	_code_rows(total, PackedStringArray(), found.get("total", []), pairs)
	if keys.is_empty():
		for amount: Variant in found.get("amounts", []):
			if amount is Dictionary:
				_amount_row(total, amount as Dictionary, String(found.get("currency", "")))


func _empty_text() -> String:
	if _session.compare_with().is_empty():
		return tr("Choose a variant in Compare with to set its quantities beside these")
	if not _session.has_result():
		return tr("Compute quantities to see them")
	if not _session.compare_error().is_empty():
		return Messages.of_error(_session.compare_error())
	if _session.comparison().is_empty():
		return tr("Reading the comparison…")
	return ""


func _empty_kind() -> StringName:
	if _session.compare_with().is_empty() or not _session.has_result():
		return StateNote.EMPTY
	return StateNote.WORKING if _session.compare_error().is_empty() else StateNote.FAILED


func _code_rows(parent: TreeItem, labels: PackedStringArray, sums: Variant, pairs: Variant) -> void:
	if not sums is Array:
		return
	for item_sum: Variant in sums:
		if not item_sum is Dictionary:
			continue
		var code := String(item_sum.get("code", ""))
		var dimension := String(item_sum.get("dimension", ""))
		var row := _tree.create_item(parent)
		row.set_text(COL_CODE, code)
		row.set_tooltip_text(COL_CODE, tr("%s\n%s") % [code, QuantitiesSession.code_title(code)])
		row.set_metadata(COL_CODE, {"kind": "code", "labels": labels, "code": code})
		_numbers(row, float(item_sum.get("a", 0.0)), float(item_sum.get("b", 0.0)), float(item_sum.get("difference", 0.0)), dimension)
		if not pairs is Array:
			continue
		for pair: Variant in pairs:
			if not pair is Dictionary or String((pair as Dictionary).get("code", "")) != code:
				continue
			var lineage := String((pair as Dictionary).get("lineage", ""))
			var child := _tree.create_item(row)
			child.set_text(COL_CODE, lineage.left(8))
			child.set_tooltip_text(COL_CODE, tr("The object of lineage %s") % lineage)
			child.set_metadata(COL_CODE, {"kind": "pair", "labels": labels, "code": code, "lineage": lineage})
			_numbers(child, float(pair.get("a", 0.0)), float(pair.get("b", 0.0)), float(pair.get("difference", 0.0)), dimension)
		row.collapsed = row.get_child_count() > 8


func _numbers(row: TreeItem, a: float, b: float, difference: float, dimension: String) -> void:
	var unit := QuantitiesSession.unit_text(dimension)
	row.set_text(COL_A, QuantitiesSession.quantity_text(a, dimension))
	row.set_text(COL_B, QuantitiesSession.quantity_text(b, dimension))
	row.set_text(COL_DIFFERENCE, difference_text(difference, dimension))
	for column: int in [COL_A, COL_B, COL_DIFFERENCE]:
		row.set_text_alignment(column, HORIZONTAL_ALIGNMENT_RIGHT)
		row.set_tooltip_text(column, tr("%s %s") % [row.get_text(column), unit])
	var state := state_of(a, b, difference)
	row.set_text(COL_CHANGE, CompareDialog.filter_text(state))
	row.set_metadata(COL_CHANGE, state)
	_colour_change(row, state)


func _colour_change(row: TreeItem, state: String) -> void:
	if CHANGE_TEXT.has(state):
		row.set_custom_color(COL_CHANGE, ThemeText.colour(self, CHANGE_TEXT[state]))


func _notification(what: int) -> void:
	if what != NOTIFICATION_THEME_CHANGED or _tree == null or _tree.get_root() == null:
		return
	var row := _tree.get_root().get_next_in_tree()
	while row != null:
		if row.get_metadata(COL_CHANGE) is String:
			_colour_change(row, row.get_metadata(COL_CHANGE))
		row = row.get_next_in_tree()


func _amount_row(parent: TreeItem, line: Dictionary, currency: String) -> void:
	var unit := String(line.get("unit", ""))
	var row := _tree.create_item(parent)
	row.set_text(COL_CODE, String(line.get("code", "")))
	row.set_tooltip_text(COL_CODE, String(line.get("name", "")))
	row.set_metadata(COL_CODE, {"kind": "amount", "labels": PackedStringArray(line.get("labels", [])), "code": String(line.get("code", ""))})
	row.set_text(COL_A, QuantitiesSession.item_quantity_text(String(line.get("quantity_a", "")), unit))
	row.set_text(COL_B, QuantitiesSession.item_quantity_text(String(line.get("quantity_b", "")), unit))
	for column: int in [COL_A, COL_B]:
		row.set_text_alignment(column, HORIZONTAL_ALIGNMENT_RIGHT)
	row.set_tooltip_text(COL_A, tr("%s %s") % [String(line.get("quantity_a", "")), QuantitiesSession.item_unit_text(unit)])
	row.set_tooltip_text(COL_B, tr("%s %s") % [String(line.get("quantity_b", "")), QuantitiesSession.item_unit_text(unit)])
	if _tree.columns > COL_AMOUNT:
		row.set_text(COL_AMOUNT, String(line.get("difference", "")))
		row.set_text_alignment(COL_AMOUNT, HORIZONTAL_ALIGNMENT_RIGHT)
		row.set_tooltip_text(COL_AMOUNT, tr("A: %s · B: %s") % [QuantitiesSession.money_text(String(line.get("amount_a", "")), currency),
			QuantitiesSession.money_text(String(line.get("amount_b", "")), currency)])


## The row of `kind` (group, code, pair, amount, total) for `code` under the group `labels`, and for `lineage` when it is a pair; null
## when there is none.
func find_row(kind: String, labels: PackedStringArray, code := "", lineage := "") -> TreeItem:
	var root := _tree.get_root()
	return _find(root, kind, labels, code, lineage) if root != null else null


func _find(item: TreeItem, kind: String, labels: PackedStringArray, code: String, lineage: String) -> TreeItem:
	for child: TreeItem in item.get_children():
		var meta: Variant = child.get_metadata(COL_CODE)
		if meta is Dictionary and String(meta.get("kind", "")) == kind and PackedStringArray(meta.get("labels", [])) == labels \
				and String(meta.get("code", "")) == code and String(meta.get("lineage", "")) == lineage:
			return child
		var deeper := _find(child, kind, labels, code, lineage)
		if deeper != null:
			return deeper
	return null


## Every row marked `state` (one of [CompareDialog]'s states).
func rows_marked(state: String) -> Array[TreeItem]:
	var found: Array[TreeItem] = []
	var root := _tree.get_root()
	if root != null:
		_collect(root, state, found)
	return found


func _collect(item: TreeItem, state: String, found: Array[TreeItem]) -> void:
	for child: TreeItem in item.get_children():
		var mark: Variant = child.get_metadata(COL_CHANGE)
		if mark is String and mark == state:
			found.append(child)
		_collect(child, state, found)


func _variant_name(variant: String) -> String:
	if variant.is_empty():
		return ""
	return String(Session.variant_by_id(variant).get("name", variant.left(8)))


static func _text_or_empty(value: Variant) -> String:
	return String(value) if value != null else ""


func _build() -> void:
	_caption.name = "Caption"
	_caption.theme_type_variation = &"MutedLabel"
	_caption.clip_text = true
	add_child(_caption)
	_stale.name = "Stale"
	_stale.text = tr("A side is out of date: compute that variant again")
	_stale.visible = false
	add_child(_stale)
	_tree.name = "CompareTable"
	_tree.hide_root = true
	_tree.column_titles_visible = true
	_tree.select_mode = Tree.SELECT_ROW
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.columns = PLAIN_COLUMNS
	add_child(_tree)
	_empty.name = "Empty"
	_empty.size_flags_vertical = Control.SIZE_EXPAND
	add_child(_empty)

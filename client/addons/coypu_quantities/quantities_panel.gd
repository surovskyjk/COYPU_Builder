class_name QuantitiesPanel
extends VBoxContainer
## The Quantities panel (T-214 A, contract 3 to 5): the grouping bar, the filter bar, and two tabs, the table of quantities and the
## estimate. It shows what [QuantitiesSession] holds and computes nothing: every quantity is the backend's float through [Fmt] with its
## unit's decimals, every amount the backend's decimal text unchanged, and every total row the backend's own.
##
## - **Group by**: up to three keys, each a dropdown (WBS at a depth of 1 to 3 or whole, track, station range, status, stage, mode, code),
##   applied in order. **Filters**: the statuses, the stages and the modes as toggle chips, and a track.
## - **The table** has one level per key and the codes under the last level: Code, Description, Quantity, Unit, and with a price list
##   active Unit price and Amount. A code priced by more than one item lists the items under it. The last level's group shows its
##   subtotal, and the Total row ends the table with the result's total per code.
## - **The estimate** lists the lines by group with each group's subtotal, the priced total, the adjustments and the total, then the
##   unpriced codes; their count is in the tab's title.
## - **Station ranges** (T-214 B): while "station range" is a key, the breakpoints bar ([BreakpointsBar]) sits above the tabs.
## - **Compare with…** (T-214 B) chooses another variant; the **Compare** tab ([QuantitiesCompareView]) shows the comparison.
## - **Export report…** (T-214 B) asks the editor for the export dialog.
##
## Selecting a row emits [signal row_selected]; Enter on it, or Select in view, emits [signal select_in_view_requested]. The editor
## resolves the row's entities. Rows the view's selection falls in are highlighted ([method highlight_rows]) without changing the
## grouping.

signal row_selected(labels: PackedStringArray, code: String)
signal select_in_view_requested()
## **Export report…** was pressed (T-214 B).
## Compute again, in the note of an old result.
signal compute_requested()
signal export_requested()

const COL_CODE := 0
const COL_DESCRIPTION := 1
const COL_QUANTITY := 2
const COL_UNIT := 3
const COL_UNIT_PRICE := 4
const COL_AMOUNT := 5
const PRICED_COLUMNS := 6
const PLAIN_COLUMNS := 4
const COLUMN_MIN_PX: Array[float] = [88.0, 88.0, 84.0, 40.0, 72.0, 96.0]
## The share of the spare width each column takes: the code and the description grow, the numbers keep their width.
const COLUMN_EXPAND: Array[float] = [3.0, 2.0, 0.0, 0.0, 0.0, 0.0]
const KEY_W := 60.0
const TRACK_W := 96.0
const TABLE_MIN_H := 160.0
const TREE_MIN_H := 180.0  # five rows at least: a long footer never squeezes them out of sight (T-317, T-322)
const TAB_QUANTITIES := 0
const TAB_ESTIMATE := 1
const TAB_COMPARE := 2
## The reason of a corridor's length whose layers a structure takes the place of.
const STRUCTURE := "structure"
const COMPARE_W := 120.0
static var HIGHLIGHT_COLOUR := CoypuLook.anywhere(0.25)
## The keys of the grouping bar's dropdowns, in their order: WBS whole and at each depth, then the other keys.
## The reasons of a design with a section whose layers and earthworks are not measured (T-302, T-317): a terrain of the project is not
## available, its corridor is not built, or it is out of date.
const CORRIDOR_REASONS: Array[String] = ["no_terrain", "corridor_not_built", "corridor_stale"]
const KEY_CHOICES: Array[String] = ["wbs", "wbs:1", "wbs:2", "wbs:3", "track", "range", "status", "stage", "mode", "code"]

var _session: QuantitiesSession
var _grouping := HBoxContainer.new()
var _keys: Array[OptionButton] = []
var _chips := HFlowContainer.new()
var _chip_buttons := {}  # "key=value" -> Button
var _track := OptionButton.new()
var _stale := StateNote.new(StateNote.OUTDATED)
var _compute_again := Button.new()
var _rules := Label.new()
var _tabs := TabContainer.new()
var _table := Tree.new()
var _table_empty := StateNote.new()
var _footer := Label.new()
var _select := Button.new()
var _estimate := Tree.new()
var _estimate_empty := StateNote.new()
var _highlighted: Array[Dictionary] = []
var _rebuilds := 0
var _filling := false
var _restoring := false
var _filter_signature := ""
var _breakpoints := BreakpointsBar.new()
var _compare_row := HBoxContainer.new()
var _compare_choice := OptionButton.new()
var _compare_view := QuantitiesCompareView.new()
var _export := Button.new()


func _init() -> void:
	name = "QuantitiesPanel"
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 4)
	_build()


## Binds the panel to `session` and shows what it holds.
func setup(session: QuantitiesSession) -> void:
	_session = session
	session.result_changed.connect(func(_variant: String) -> void: refresh())
	session.estimate_changed.connect(refresh)
	session.pricelists_changed.connect(refresh)
	session.stale_changed.connect(func(_variant: String, _stale_now: bool) -> void: _refresh_stale())
	session.compute_changed.connect(func() -> void:
		_refresh_stale()
		if not session.has_result():
			_fill_table()
			_fill_estimate())
	session.compare_changed.connect(_fill_compare_choice)
	session.compare_changed.connect(_refresh_rules)
	EventBus.alignments_changed.connect(_fill_filters)
	EventBus.variants_changed.connect(_fill_compare_choice)
	_breakpoints.setup(session)
	_compare_view.setup(session)
	refresh()


func session() -> QuantitiesSession:
	return _session


func table() -> Tree:
	return _table


func estimate_tree() -> Tree:
	return _estimate


func tabs() -> TabContainer:
	return _tabs


func key_choices() -> Array[OptionButton]:
	return _keys


func track_choice() -> OptionButton:
	return _track


func select_button() -> Button:
	return _select


func stale_note() -> StateNote:
	return _stale


## The line that names the measuring rules the values follow (T-322).
func rules_label() -> Label:
	return _rules


func table_empty_note() -> StateNote:
	return _table_empty


func estimate_empty_note() -> StateNote:
	return _estimate_empty


func footer_label() -> Label:
	return _footer


func breakpoints_bar() -> BreakpointsBar:
	return _breakpoints


func compare_choice() -> OptionButton:
	return _compare_choice


func compare_view() -> QuantitiesCompareView:
	return _compare_view


func export_button() -> Button:
	return _export


## The chip of the filter `key` (status, stage or mode) for `value`, or null.
func chip(key: String, value: String) -> Button:
	return _chip_buttons.get("%s=%s" % [key, value])


## The windows the panel opens: the dropdowns' popups.
func windows() -> Array[Window]:
	var found: Array[Window] = [_track.get_popup(), _compare_choice.get_popup(), _breakpoints.track_choice().get_popup()]
	for button: OptionButton in _keys:
		found.append(button.get_popup())
	return found


## How many times the table was rebuilt.
func rebuilds() -> int:
	return _rebuilds


# --- the grouping and the filters -----------------------------------------------------------------------------------

## Chooses `key` ("" for none) in the grouping slot `slot`, as the dropdown does.
func choose_key(slot: int, key: String) -> void:
	var button := _keys[slot]
	for index in button.item_count:
		if String(button.get_item_metadata(index)) == key:
			button.select(index)
			break
	_apply_grouping()


## The keys the dropdowns show, in order, empty slots left out.
func chosen_keys() -> PackedStringArray:
	var out := PackedStringArray()
	for button: OptionButton in _keys:
		var key := String(button.get_item_metadata(button.selected)) if button.selected >= 0 else ""
		if not key.is_empty() and not out.has(key):
			out.append(key)
	return out


func _apply_grouping() -> void:
	if _filling or _session == null:
		return
	await _session.set_grouping(chosen_keys())


## The filters the chips and the track choice give, as `QuantityFilterDTO`s: one per key that has a value on.
func chosen_filters() -> Array[Dictionary]:
	var by_key := {}
	for id: String in _chip_buttons.keys():
		var button: Button = _chip_buttons[id]
		if not button.button_pressed:
			continue
		var key := id.get_slice("=", 0)
		if not by_key.has(key):
			by_key[key] = []
		(by_key[key] as Array).append(id.get_slice("=", 1))
	var out: Array[Dictionary] = []
	for key: String in ["status", "stage", "mode"]:
		if by_key.has(key):
			out.append({"key": key, "values": by_key[key]})
	if _track.selected > 0:
		out.append({"key": "track", "values": [String(_track.get_item_metadata(_track.selected))]})
	return out


## Toggles the chip of `key` and `value`, as a click does.
func toggle_chip(key: String, value: String, on: bool) -> void:
	var button := chip(key, value)
	if button != null:
		button.button_pressed = on


func _apply_filters() -> void:
	if _filling or _session == null:
		return
	await _session.set_filters(chosen_filters())


func _fill_filters() -> void:
	if _session == null:
		return
	var signature := JSON.stringify([_filter_entries(), _track_entries()])
	if signature == _filter_signature:
		return
	_filter_signature = signature
	_filling = true
	var pressed := {}
	for id: String in _chip_buttons.keys():
		pressed[id] = (_chip_buttons[id] as Button).button_pressed
	for child: Node in _chips.get_children():
		if child != _track:
			_chips.remove_child(child)
			child.queue_free()
	_chip_buttons.clear()
	for entry: Array in _filter_entries():
		var id := "%s=%s" % [entry[0], entry[1]]
		var button := Button.new()
		button.name = "Chip_%s_%s" % [entry[0], String(entry[1]).left(12)]
		button.toggle_mode = true
		DataText.show(button, String(entry[2]))  # a stage's name, or a title through tr()
		button.tooltip_text = tr("Only the records with this %s; with no chip of a kind on, all of them") % QuantitiesSession.key_title(entry[0]).to_lower()
		button.button_pressed = bool(pressed.get(id, false))
		button.toggled.connect(func(_on: bool) -> void: _apply_filters())
		_chips.add_child(button)
		_chip_buttons[id] = button
	_chips.move_child(_track, _chips.get_child_count() - 1)
	var track := String(_track.get_item_metadata(_track.selected)) if _track.selected > 0 else ""
	_track.clear()
	_track.add_item(tr("All tracks"))
	_track.set_item_metadata(0, "")
	for entry: Array in _track_entries():
		DataText.add_item(_track, String(entry[1]))
		_track.set_item_metadata(_track.item_count - 1, String(entry[0]))
		if String(entry[0]) == track:
			_track.select(_track.item_count - 1)
	_filling = false


## The chips, each `[key, value, title]`: the four statuses, the project's stages, and the modes of its designs.
func _filter_entries() -> Array:
	var modes := PackedStringArray()
	for entry: Dictionary in Session.alignments():
		var mode := String(entry.get("mode", ""))
		if not mode.is_empty() and not modes.has(mode):
			modes.append(mode)
	var entries: Array = []
	for status: String in QuantitiesSession.STATUSES:
		entries.append(["status", status, QuantitiesSession.status_title(status)])
	for stage: Dictionary in _session.stages():
		entries.append(["stage", String(stage.get("id", "")), String(stage.get("name", ""))])
	for mode: String in QuantitiesSession.MODES:
		if modes.has(mode):
			entries.append(["mode", mode, QuantitiesSession.mode_title(mode)])
	return entries


## The track filter's designs, each `[id, name]`.
func _track_entries() -> Array:
	var entries: Array = []
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)):
			entries.append([String(entry.get("alignment_id", "")), String(entry.get("name", ""))])
	return entries


# --- the comparison (T-214 B, contract 8) ---------------------------------------------------------------------------

## Chooses the variant `variant` to compare with ("" for none), as the dropdown does; the Compare tab comes to the front.
func choose_compare(variant: String) -> void:
	if _session == null:
		return
	if not variant.is_empty():
		_tabs.current_tab = TAB_COMPARE
	await _session.set_compare_with(variant)


func _fill_compare_choice() -> void:
	if _session == null:
		return
	_filling = true
	var chosen := _session.compare_with()
	_compare_choice.clear()
	_compare_choice.add_item(tr("None", "variant"))
	_compare_choice.set_item_metadata(0, "")
	_compare_choice.select(0)
	for variant: Dictionary in Session.variants():
		var other := String(variant.get("id", ""))
		if other.is_empty() or other == _session.variant_id():
			continue
		DataText.add_item(_compare_choice, String(variant.get("name", other.left(8))))
		_compare_choice.set_item_metadata(_compare_choice.item_count - 1, other)
		if other == chosen:
			_compare_choice.select(_compare_choice.item_count - 1)
	_compare_choice.disabled = _compare_choice.item_count < 2
	_compare_choice.tooltip_text = tr("Compare with\nSet another variant's quantities beside these, on the Compare tab.") if _compare_choice.item_count > 1 \
		else tr("Compare with\nThe project has one variant: create another to compare with.")
	_filling = false


# --- the table ------------------------------------------------------------------------------------------------------

## Rebuilds both tabs from the session, keeping the selected row and the highlight.
func refresh() -> void:
	if _session == null:
		return
	_rebuilds += 1
	_sync_keys()
	_fill_filters()
	var selected := selected_row()
	_fill_table()
	_fill_estimate()
	_fill_compare_choice()
	_breakpoints.refresh()
	_refresh_stale()
	_refresh_rules()
	if not selected.is_empty():
		var item := find_row(PackedStringArray(selected.get("labels", [])), String(selected.get("code", "")), bool(selected.get("total", false)))
		if item != null:
			_restoring = true
			item.select(COL_CODE)
			_restoring = false
	highlight_rows(_highlighted)


func _sync_keys() -> void:
	_filling = true
	var keys := _session.group_by()
	for slot in _keys.size():
		var wanted := keys[slot] if slot < keys.size() else ""
		var button := _keys[slot]
		for index in button.item_count:
			if String(button.get_item_metadata(index)) == wanted:
				button.select(index)
				break
		button.tooltip_text = tr("Group by: level %s") % Fmt.count(slot + 1) + "\n" + (
			QuantitiesSession.key_title(wanted) if not wanted.is_empty() else tr("None"))
	_filling = false


func _refresh_stale() -> void:
	var computing := _session != null and _session.is_computing()
	var old := _session != null and _session.has_result() and _session.is_stale()
	if computing and _session.has_result():
		_stale.say(StateNote.WORKING, _computing_text())
	else:
		_stale.say(StateNote.OUTDATED, tr("Out of date: the project changed after these quantities were computed.") if old else "")
	_compute_again.visible = not computing
	for tree: Tree in [_table, _estimate]:
		StateNote.fade(tree, old)


## The rules the values of the shown tab were computed with, in one line at the top; hidden while nothing shown depends on one.
func _refresh_rules() -> void:
	if _session == null:
		return
	var answer := _session.result()
	if _tabs.current_tab == TAB_COMPARE and not _session.comparison().is_empty():
		answer = _session.comparison()
	elif _tabs.current_tab == TAB_ESTIMATE and _session.estimate().has("rules"):
		answer = answer.merged({"rules": _session.estimate()["rules"]}, true)
	_rules.text = MeasureRules.line(answer)
	_rules.tooltip_text = MeasureRules.sentences(answer) + "\n" + tr("Change it under Review › Quantities › ▾ › Measuring rules…")
	_rules.visible = not _rules.text.is_empty()


func _priced() -> bool:
	return not _session.active_pricelist().is_empty() and not _session.estimate().is_empty()


func _currency() -> String:
	return String(_session.estimate().get("currency", ""))


## The footer's sentence for `count` objects or parts without a quantity.
static func not_measured_text(count: int) -> String:
	return TranslationServer.translate_plural(
		"%s object or part was not measured: its kind declares no measure, or a pier has no ground under it",
		"%s objects or parts were not measured: their kind declares no measure, or a pier has no ground under it", count
	) % Fmt.count(count)


## The footer of the rows not measured: the designs whose corridor is missing, by reason (T-302, T-317), then the others.
static func footer_text(not_measured: Array) -> String:
	var lines := PackedStringArray()
	var others := not_measured.size()
	for reason in CORRIDOR_REASONS:
		var count := not_measured.filter(func(row: Variant) -> bool: return row is Dictionary and String(row.get("reason", "")) == reason).size()
		if count > 0:
			others -= count
			lines.append(corridor_missing_text(reason, count))
	for row: Variant in not_measured:
		if row is Dictionary and String(row.get("reason", "")) == STRUCTURE:
			others -= 1
			lines.append(structure_text(String(row.get("entity_id", "")), float(row.get("length_m", 0.0))))
	if others > 0:
		lines.append(not_measured_text(others))
	return "\n".join(lines)


## The footer's sentence for the length of a design's corridor whose layers are not measured because a structure carries it (T-322).
static func structure_text(design: String, length: float) -> String:
	var name := design
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == design:
			name = String(entry.get("name", design))
	return TranslationServer.translate("%s: the layers are not measured over %s m in structures.") % [name, Fmt.number(length, 1)]


## What to know of the corridors measured (T-317), a line each after its design's name: where a second track is missing or lies elsewhere
## than its section declares.
static func notes_text(notes: Array) -> String:
	var names := {}
	for entry: Dictionary in Session.alignments():
		names[String(entry.get("alignment_id", ""))] = String(entry.get("name", ""))
	var lines := PackedStringArray()
	for note: Variant in notes:
		if note is Dictionary:
			var design := String((note as Dictionary).get("entity_id", ""))
			lines.append(TranslationServer.translate("%s: %s") % [String(names.get(design, design)), Messages.ref_text(note as Dictionary)])
	return "\n".join(lines)


## The footer's sentence for `count` designs whose layers and earthworks are not measured for `reason`, with what to do.
static func corridor_missing_text(reason: String, count: int) -> String:
	var text := ""
	match reason:
		"no_terrain":
			text = TranslationServer.translate_plural(
				"The layers and earthworks of %s design are not measured: a terrain of the project is not available. See Data sources.",
				"The layers and earthworks of %s designs are not measured: a terrain of the project is not available. See Data sources.", count)
		"corridor_stale":
			text = TranslationServer.translate_plural(
				"The layers and earthworks of %s design are not measured: its corridor is out of date. Build it and compute again.",
				"The layers and earthworks of %s designs are not measured: their corridors are out of date. Build them and compute again.", count)
		_:
			text = TranslationServer.translate_plural(
				"The layers and earthworks of %s design are not measured: its corridor is not built. Build it and compute again.",
				"The layers and earthworks of %s designs are not measured: their corridors are not built. Build them and compute again.", count)
	return text % Fmt.count(count)


## Why a design's row holds no quantity, as its row says it.
static func corridor_reason_text(reason: String) -> String:
	match reason:
		"no_terrain":
			return TranslationServer.translate("Not measured: a terrain is not available")
		"corridor_stale":
			return TranslationServer.translate("Not measured: the corridor is out of date")
	return TranslationServer.translate("Not measured: the corridor is not built")


## One row per design with a section whose layers and earthworks are not in the table (T-317), above the groups.
func _unmeasured_rows(root: TreeItem, not_measured: Array) -> void:
	var names := {}
	for entry: Dictionary in Session.alignments():
		names[String(entry.get("alignment_id", ""))] = String(entry.get("name", ""))
	for item: Variant in not_measured:
		if not item is Dictionary or not CORRIDOR_REASONS.has(String(item.get("reason", ""))):
			continue
		var design := String(item.get("entity_id", ""))
		var reason := String(item["reason"])
		var row := _table.create_item(root)
		DataText.set_cell(row, COL_CODE, String(names.get(design, design)))
		row.set_text(COL_DESCRIPTION, corridor_reason_text(reason))
		row.set_text(COL_QUANTITY, "–")
		row.set_text_alignment(COL_QUANTITY, HORIZONTAL_ALIGNMENT_RIGHT)
		for column in [COL_CODE, COL_DESCRIPTION]:
			row.set_tooltip_text(column, tr("%s: %s") % [String(names.get(design, design)), corridor_missing_text(reason, 1)])
			row.set_custom_color(column, ThemeText.colour(self, ThemeText.WARNING))
		row.set_metadata(COL_CODE, {"labels": PackedStringArray(["not_measured", design]), "code": "", "total": false})


## The heading of the estimate's codes without a price.
static func unpriced_text(count: int) -> String:
	return TranslationServer.translate_plural("%s code no price item prices", "%s codes no price item prices", count) % Fmt.count(count)


func _fill_table() -> void:
	_table.clear()
	var empty := _empty_text()
	_table_empty.say(_empty_kind(), empty)
	_table.visible = empty.is_empty()
	_select.disabled = not empty.is_empty()
	var priced := _priced()
	_table.columns = PRICED_COLUMNS if priced else PLAIN_COLUMNS
	var titles := [tr("Code"), tr("Description"), tr("Quantity"), tr("Unit"), tr("Unit price"),
		tr("Amount (%s)") % _currency() if not _currency().is_empty() else tr("Amount")]
	for column in _table.columns:
		_table.set_column_title(column, titles[column])
		_shape_column(_table, column)
	var not_measured: Array = _session.result().get("not_measured", [])
	_footer.text = "\n".join(PackedStringArray([footer_text(not_measured), notes_text(_session.result().get("notes", []))])).strip_edges()
	_footer.visible = not _footer.text.is_empty() and empty.is_empty()
	if not empty.is_empty():
		return
	var root := _table.create_item()
	_unmeasured_rows(root, not_measured)
	var keys := _session.group_by()
	if not keys.is_empty():
		var levels := {}
		for group: Variant in _session.result().get("groups", []):
			if not group is Dictionary:
				continue
			var labels := PackedStringArray((group as Dictionary).get("labels", []))
			var parent := root
			for depth in labels.size():
				var prefix := labels.slice(0, depth + 1)
				var id := "\u001f".join(prefix)
				if not levels.has(id):
					var item := _table.create_item(parent)
					DataText.set_cell(item, COL_CODE, _session.label_text(keys[depth], labels[depth]))
					item.set_tooltip_text(COL_CODE, tr("%s: %s") % [QuantitiesSession.key_title(keys[depth]), _session.label_text(keys[depth], labels[depth])])
					item.set_metadata(COL_CODE, {"labels": prefix, "code": "", "total": false})
					levels[id] = item
				parent = levels[id]
			if priced:
				_money(parent, COL_AMOUNT, _session.subtotal(labels))
			for item_sum: Variant in (group as Dictionary).get("sums", []):
				if item_sum is Dictionary:
					_code_row(parent, labels, item_sum as Dictionary, false, priced)
	var total := _table.create_item(root)
	total.set_text(COL_CODE, tr("Total"))
	total.set_tooltip_text(COL_CODE, tr("The total of every record shown, as the program sums them"))
	total.set_metadata(COL_CODE, {"labels": PackedStringArray(), "code": "", "total": true})
	if priced:
		_money(total, COL_AMOUNT, String(_session.estimate().get("priced_total", "")))
	for item_sum: Variant in _session.result().get("total", []):
		if item_sum is Dictionary:
			_code_row(total, PackedStringArray(), item_sum as Dictionary, true, priced)


## The empty state of the table: no project, a refused read, or nothing computed; "" when there is a table to show.
func _empty_text() -> String:
	if not _session.has_project():
		return tr("Open a project to see its quantities")
	if not _session.read_error().is_empty():
		return Messages.of_error(_session.read_error())
	if not _session.has_result():
		return _computing_text() if _session.is_computing() else tr("Compute quantities to see them")
	return ""


func _empty_kind() -> StringName:
	if _session.has_project() and not _session.read_error().is_empty():
		return StateNote.FAILED
	return StateNote.WORKING if _session.is_computing() and not _session.has_result() else StateNote.EMPTY


func _computing_text() -> String:
	var progress := _session.progress()
	if progress.y < 0:
		return tr("Computing the quantities…")
	return tr("Computing the quantities… %s of %s") % [Fmt.count(progress.x), Fmt.count(progress.y)]


func _code_row(parent: TreeItem, labels: PackedStringArray, item_sum: Dictionary, total: bool, priced: bool) -> void:
	var code := String(item_sum.get("code", ""))
	var dimension := String(item_sum.get("dimension", ""))
	var row := _table.create_item(parent)
	row.set_text(COL_CODE, code)
	row.set_tooltip_text(COL_CODE, code)
	row.set_text(COL_DESCRIPTION, QuantitiesSession.code_title(code))
	var described := tr("%s, from %s") % [QuantitiesSession.code_title(code), QuantitiesSession.records_text(int(item_sum.get("count", 0)))]
	var scope := QuantitiesSession.code_scope(code)
	row.set_tooltip_text(COL_DESCRIPTION, described if scope.is_empty() else tr("%s\n%s") % [described, scope])
	row.set_text(COL_QUANTITY, QuantitiesSession.quantity_text(float(item_sum.get("value", 0.0)), dimension))
	row.set_text_alignment(COL_QUANTITY, HORIZONTAL_ALIGNMENT_RIGHT)
	row.set_tooltip_text(COL_QUANTITY, MeasureRules.values_text(item_sum))
	row.set_text(COL_UNIT, QuantitiesSession.unit_text(dimension))
	row.set_metadata(COL_CODE, {"labels": labels, "code": code, "total": total})
	if not priced:
		return
	var lines := _session.total_lines(code) if total else _session.code_lines(labels, code)
	if lines.size() == 1:
		_line_columns(row, lines[0])
		return
	if lines.is_empty():
		row.set_tooltip_text(COL_AMOUNT, tr("No price item prices this code here, or its status is not priced"))
		return
	for line: Dictionary in lines:
		var child := _table.create_item(row)
		child.set_text(COL_CODE, String(line.get("code", "")))
		DataText.set_cell(child, COL_DESCRIPTION, String(line.get("name", "")))
		child.set_text(COL_QUANTITY, String(line.get("quantity", "")))
		child.set_text_alignment(COL_QUANTITY, HORIZONTAL_ALIGNMENT_RIGHT)
		child.set_text(COL_UNIT, QuantitiesSession.item_unit_text(String(line.get("unit", ""))))
		child.set_metadata(COL_CODE, {"labels": labels, "code": code, "total": total})
		_line_columns(child, line)


## A line's unit price and amount, the backend's texts unchanged, with the item in the tooltip.
func _line_columns(row: TreeItem, line: Dictionary) -> void:
	_money(row, COL_UNIT_PRICE, String(line.get("unit_price", "")))
	_money(row, COL_AMOUNT, String(line.get("amount", "")))
	var tip := tr("%s %s: %s %s at %s per %s") % [String(line.get("code", "")), String(line.get("name", "")), String(line.get("quantity", "")),
		QuantitiesSession.item_unit_text(String(line.get("unit", ""))), QuantitiesSession.money_text(String(line.get("unit_price", "")), _currency()),
		QuantitiesSession.item_unit_text(String(line.get("unit", "")))]
	row.set_tooltip_text(COL_UNIT_PRICE, tip)
	row.set_tooltip_text(COL_AMOUNT, tip)


func _money(row: TreeItem, column: int, amount: String) -> void:
	if column >= _table.columns:
		return
	row.set_text(column, amount)
	row.set_text_alignment(column, HORIZONTAL_ALIGNMENT_RIGHT)


## The table's row of the group `labels` and `code` (a total row's when `total`), or null.
func find_row(labels: PackedStringArray, code: String, total := false) -> TreeItem:
	var root := _table.get_root()
	return _find(root, labels, code, total) if root != null else null


func _find(item: TreeItem, labels: PackedStringArray, code: String, total: bool) -> TreeItem:
	for child: TreeItem in item.get_children():
		var meta: Variant = child.get_metadata(COL_CODE)
		if meta is Dictionary and bool(meta.get("total", false)) == total and PackedStringArray(meta.get("labels", [])) == labels \
				and String(meta.get("code", "")) == code and child.get_parent() == item:
			return child
		var deeper := _find(child, labels, code, total)
		if deeper != null:
			return deeper
	return null


## The Total row.
func total_row() -> TreeItem:
	return find_row(PackedStringArray(), "", true)


## The selected row as `{labels, code, total}`, or an empty dictionary.
func selected_row() -> Dictionary:
	var item := _table.get_selected()
	if item == null:
		return {}
	var meta: Variant = item.get_metadata(COL_CODE)
	return meta if meta is Dictionary else {}


## Selects the row of `labels` and `code`, as a click does. False when the table has no such row.
func select_row(labels: PackedStringArray, code: String, total := false) -> bool:
	var item := find_row(labels, code, total)
	if item == null:
		return false
	_table.set_selected(item, COL_CODE)
	return true


## Highlights the code rows of `rows` (each `{labels, code}`), and clears the highlight of the others.
func highlight_rows(rows: Array[Dictionary]) -> void:
	_highlighted = rows.duplicate()
	var root := _table.get_root()
	if root != null:
		_paint(root)


func _paint(item: TreeItem) -> void:
	for child: TreeItem in item.get_children():
		var meta: Variant = child.get_metadata(COL_CODE)
		var on := false
		if meta is Dictionary and not String(meta.get("code", "")).is_empty():
			for row: Dictionary in _highlighted:
				if String(row.get("code", "")) == String(meta["code"]) and PackedStringArray(row.get("labels", [])) == PackedStringArray(meta.get("labels", [])):
					on = true
					break
		for column in _table.columns:
			if on:
				child.set_custom_bg_color(column, HIGHLIGHT_COLOUR)
			else:
				child.clear_custom_bg_color(column)
		_paint(child)


## The rows highlighted now: their `{labels, code, total}`.
func highlighted_items() -> Array[TreeItem]:
	var found: Array[TreeItem] = []
	var root := _table.get_root()
	if root != null:
		_collect_highlighted(root, found)
	return found


func _collect_highlighted(item: TreeItem, found: Array[TreeItem]) -> void:
	for child: TreeItem in item.get_children():
		if _table.columns > 0 and child.get_custom_bg_color(COL_CODE) == HIGHLIGHT_COLOUR:
			found.append(child)
		_collect_highlighted(child, found)


# --- the estimate ---------------------------------------------------------------------------------------------------

func _estimate_empty_text() -> String:
	var empty := _empty_text()
	if not empty.is_empty():
		return empty
	if _session.active_pricelist().is_empty():
		return tr("Choose a price list to see costs")
	if not _session.estimate_error().is_empty():
		return Messages.of_error(_session.estimate_error())
	if _session.estimate().is_empty():
		return tr("Choose a price list to see costs")
	return ""


func _fill_estimate() -> void:
	_estimate.clear()
	var empty := _estimate_empty_text()
	var failed := _session.has_result() and not _session.active_pricelist().is_empty() and not _session.estimate_error().is_empty()
	_estimate_empty.say(StateNote.FAILED if failed else _empty_kind(), empty)
	_estimate.visible = empty.is_empty()
	var found := _session.estimate()
	var unpriced: Array = found.get("unpriced", []) if empty.is_empty() else []
	_tabs.set_tab_title(TAB_ESTIMATE, tr("Estimate") if unpriced.is_empty() else tr("Estimate · %s unpriced") % Fmt.count(unpriced.size()))
	var titles := [tr("Item"), tr("Name"), tr("Quantity"), tr("Unit"), tr("Unit price"),
		tr("Amount (%s)") % String(found.get("currency", "")) if found.has("currency") else tr("Amount")]
	for column in PRICED_COLUMNS:
		_estimate.set_column_title(column, titles[column])
		_shape_column(_estimate, column)
	if not empty.is_empty():
		return
	var root := _estimate.create_item()
	var keys := PackedStringArray(found.get("keys", []))
	var groups := {}
	for subtotal: Variant in found.get("subtotals", []):
		if not subtotal is Dictionary or keys.is_empty():
			continue
		var labels := PackedStringArray((subtotal as Dictionary).get("labels", []))
		var parts := PackedStringArray()
		for index in labels.size():
			parts.append(_session.label_text(keys[index] if index < keys.size() else "", labels[index]))
		var row := _estimate.create_item(root)
		DataText.set_cell(row, COL_CODE, " / ".join(parts))
		row.set_tooltip_text(COL_CODE, " / ".join(parts))
		row.set_metadata(COL_CODE, {"kind": "subtotal", "labels": labels})
		_estimate_money(row, COL_AMOUNT, String((subtotal as Dictionary).get("amount", "")))
		groups["\u001f".join(labels)] = row
	for line: Variant in found.get("lines", []):
		if not line is Dictionary:
			continue
		var labels := PackedStringArray((line as Dictionary).get("labels", []))
		var parent: TreeItem = groups.get("\u001f".join(labels), root)
		var row := _estimate.create_item(parent)
		row.set_text(COL_CODE, String(line.get("code", "")))
		var zones: Array = line.get("as_fill", [])
		DataText.set_cell(row, COL_DESCRIPTION, String(line.get("name", "")) if zones.is_empty() else tr("%s (zones priced as fill)") % String(line.get("name", "")))
		row.set_tooltip_text(COL_DESCRIPTION, QuantitiesSession.records_text(int(line.get("count", 0))) + as_fill_text(zones))
		row.set_text(COL_QUANTITY, QuantitiesSession.item_quantity_text(String(line.get("quantity", "")), String(line.get("unit", ""))))
		row.set_tooltip_text(COL_QUANTITY, String(line.get("quantity", "")))
		row.set_text_alignment(COL_QUANTITY, HORIZONTAL_ALIGNMENT_RIGHT)
		row.set_text(COL_UNIT, QuantitiesSession.item_unit_text(String(line.get("unit", ""))))
		_estimate_money(row, COL_UNIT_PRICE, String(line.get("unit_price", "")))
		_estimate_money(row, COL_AMOUNT, String(line.get("amount", "")))
		row.set_metadata(COL_CODE, {"kind": "line", "labels": labels, "code": String(line.get("code", ""))})
	var priced := _estimate.create_item(root)
	priced.set_text(COL_CODE, tr("Priced total"))
	priced.set_metadata(COL_CODE, {"kind": "priced_total"})
	_estimate_money(priced, COL_AMOUNT, String(found.get("priced_total", "")))
	for adjustment: Variant in found.get("adjustments", []):
		if not adjustment is Dictionary:
			continue
		var row := _estimate.create_item(root)
		row.set_text(COL_CODE, String(adjustment.get("code", "")))
		DataText.set_cell(row, COL_DESCRIPTION, String(adjustment.get("name", "")))
		row.set_text(COL_QUANTITY, tr("%s %%") % String(adjustment.get("percent", "")))
		row.set_text_alignment(COL_QUANTITY, HORIZONTAL_ALIGNMENT_RIGHT)
		row.set_tooltip_text(COL_QUANTITY, tr("%s %% of %s") % [String(adjustment.get("percent", "")), String(adjustment.get("base", ""))])
		_estimate_money(row, COL_AMOUNT, String(adjustment.get("amount", "")))
		row.set_metadata(COL_CODE, {"kind": "adjustment", "code": String(adjustment.get("code", ""))})
	var total := _estimate.create_item(root)
	total.set_text(COL_CODE, tr("Total"))
	total.set_tooltip_text(COL_CODE, tr("The priced total and the adjustments, as the program sums them"))
	total.set_metadata(COL_CODE, {"kind": "total"})
	_estimate_money(total, COL_AMOUNT, String(found.get("total", "")))
	if unpriced.is_empty():
		return
	var heading := _estimate.create_item(root)
	heading.set_text(COL_CODE, tr("Unpriced"))
	heading.set_text(COL_DESCRIPTION, unpriced_text(unpriced.size()))
	heading.set_metadata(COL_CODE, {"kind": "unpriced"})
	for item: Variant in unpriced:
		if not item is Dictionary:
			continue
		var row := _estimate.create_item(heading)
		row.set_text(COL_CODE, String(item.get("code", "")))
		row.set_text(COL_DESCRIPTION, QuantitiesSession.code_title(String(item.get("code", ""))))
		row.set_tooltip_text(COL_DESCRIPTION, QuantitiesSession.records_text(int(item.get("count", 0))))
		var dimension := String(item.get("dimension", ""))
		row.set_text(COL_QUANTITY, QuantitiesSession.quantity_text(String(item.get("value", "")).to_float(), dimension))
		row.set_tooltip_text(COL_QUANTITY, String(item.get("value", "")))
		row.set_text_alignment(COL_QUANTITY, HORIZONTAL_ALIGNMENT_RIGHT)
		row.set_text(COL_UNIT, QuantitiesSession.unit_text(String(item.get("dimension", ""))))
		row.set_metadata(COL_CODE, {"kind": "unpriced_code", "code": String(item.get("code", ""))})


## The tooltip's line for the fill's zones that have no price of their own; "" for none.
static func as_fill_text(zones: Array) -> String:
	if zones.is_empty():
		return ""
	var names := PackedStringArray()
	for code: Variant in zones:
		names.append(String(code).trim_prefix("earthworks.fill."))
	return "\n" + TranslationServer.translate("Priced as fill, for they have no price of their own: %s") % ", ".join(names)


func _shape_column(tree: Tree, column: int) -> void:
	tree.set_column_expand(column, COLUMN_EXPAND[column] > 0.0)
	if COLUMN_EXPAND[column] > 0.0:
		tree.set_column_expand_ratio(column, int(COLUMN_EXPAND[column]))
	tree.set_column_clip_content(column, true)
	tree.set_column_custom_minimum_width(column, int(COLUMN_MIN_PX[column]))


func _estimate_money(row: TreeItem, column: int, amount: String) -> void:
	row.set_text(column, amount)
	row.set_text_alignment(column, HORIZONTAL_ALIGNMENT_RIGHT)


## The estimate's row of `kind` (subtotal, line, priced_total, adjustment, total, unpriced, unpriced_code), the first that matches
## `code` when one is given, or null.
func estimate_row(kind: String, code := "") -> TreeItem:
	var root := _estimate.get_root()
	return _find_estimate(root, kind, code) if root != null else null


func _find_estimate(item: TreeItem, kind: String, code: String) -> TreeItem:
	for child: TreeItem in item.get_children():
		var meta: Variant = child.get_metadata(COL_CODE)
		if meta is Dictionary and String(meta.get("kind", "")) == kind and (code.is_empty() or String(meta.get("code", "")) == code):
			return child
		var deeper := _find_estimate(child, kind, code)
		if deeper != null:
			return deeper
	return null


# --- building -------------------------------------------------------------------------------------------------------

func _build() -> void:
	# The caption has a row of its own, so that the three dropdowns share the whole width of the docked column.
	var caption := Label.new()
	caption.name = "GroupByCaption"
	caption.text = tr("Group by")
	caption.theme_type_variation = &"MutedLabel"
	add_child(caption)
	_grouping.name = "Grouping"
	_grouping.add_theme_constant_override(&"separation", 2)
	add_child(_grouping)
	for slot in QuantitiesSession.MAX_KEYS:
		var button := OptionButton.new()
		button.name = "Key%d" % (slot + 1)
		button.clip_text = true
		button.fit_to_longest_item = false
		button.custom_minimum_size.x = KEY_W
		button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		# Tighter than the theme's, so that a choice shows whole in the docked column.
		button.add_theme_constant_override(&"arrow_margin", 2)
		button.add_theme_constant_override(&"h_separation", 2)
		button.add_item(tr("None"))
		button.set_item_metadata(0, "")
		for key: String in KEY_CHOICES:
			button.add_item(QuantitiesSession.key_short_title(key))
			button.set_item_metadata(button.item_count - 1, key)
			button.set_item_tooltip(button.item_count - 1, QuantitiesSession.key_title(key))
		button.item_selected.connect(func(_index: int) -> void: _apply_grouping())
		_grouping.add_child(button)
		_keys.append(button)

	_chips.name = "Filters"
	_chips.add_theme_constant_override(&"h_separation", 2)
	_chips.add_theme_constant_override(&"v_separation", 2)
	add_child(_chips)
	_track.name = "TrackFilter"
	_track.clip_text = true
	_track.fit_to_longest_item = false
	_track.custom_minimum_size.x = TRACK_W
	_track.tooltip_text = tr("Only the records along this track")
	_track.add_item(tr("All tracks"))
	_track.set_item_metadata(0, "")
	_track.item_selected.connect(func(_index: int) -> void: _apply_filters())
	_chips.add_child(_track)

	_stale.name = "Stale"
	_stale.visible = false
	_compute_again.name = "ComputeAgain"
	_compute_again.text = tr("Compute again")
	_compute_again.pressed.connect(compute_requested.emit)
	_stale.add_action(_compute_again)
	add_child(_stale)

	_rules.name = "Rules"
	_rules.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_rules.clip_text = true
	_rules.theme_type_variation = &"MutedLabel"
	_rules.mouse_filter = Control.MOUSE_FILTER_PASS
	_rules.visible = false
	add_child(_rules)

	_compare_row.name = "CompareRow"
	_compare_row.add_theme_constant_override(&"separation", 4)
	var compare_caption := Label.new()
	compare_caption.name = "Caption"
	compare_caption.text = tr("Compare with")
	compare_caption.theme_type_variation = &"MutedLabel"
	_compare_row.add_child(compare_caption)
	_compare_choice.name = "CompareWith"
	_compare_choice.clip_text = true
	_compare_choice.fit_to_longest_item = false
	_compare_choice.custom_minimum_size.x = COMPARE_W
	_compare_choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_compare_choice.add_item(tr("None", "variant"))
	_compare_choice.set_item_metadata(0, "")
	_compare_choice.item_selected.connect(func(index: int) -> void:
		if not _filling:
			choose_compare(String(_compare_choice.get_item_metadata(index))))
	_compare_row.add_child(_compare_choice)

	add_child(_breakpoints)
	_breakpoints.visible = false

	_tabs.name = "Tabs"
	_tabs.tab_changed.connect(func(_tab: int) -> void: _refresh_rules())
	_tabs.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tabs.custom_minimum_size.y = TABLE_MIN_H
	add_child(_tabs)
	var quantities := VBoxContainer.new()
	quantities.name = "Quantities"
	_tabs.add_child(quantities)
	_tabs.set_tab_title(TAB_QUANTITIES, tr("Quantities"))
	_table.name = "Table"
	_table.hide_root = true
	_table.column_titles_visible = true
	_table.select_mode = Tree.SELECT_ROW
	_table.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_table.custom_minimum_size.y = TREE_MIN_H
	_table.item_selected.connect(_on_row_selected)
	_table.item_activated.connect(select_in_view_requested.emit)
	quantities.add_child(_table)
	for note: StateNote in [_table_empty, _estimate_empty]:
		note.size_flags_vertical = Control.SIZE_EXPAND
	_table_empty.name = "Empty"
	quantities.add_child(_table_empty)
	_footer.name = "NotMeasured"
	_footer.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_footer.theme_type_variation = &"MutedLabel"
	_footer.visible = false
	quantities.add_child(_footer)
	var actions := HFlowContainer.new()  # wider together than the docked column, the buttons take a row each (T-315)
	actions.name = "Actions"
	actions.alignment = FlowContainer.ALIGNMENT_END
	quantities.add_child(actions)
	_export.name = "ExportReport"
	_export.text = tr("Export report…", "quantities")
	_export.tooltip_text = tr("Export report…\nWrite the quantities and the estimate to a CSV file or an Excel workbook.")
	_export.pressed.connect(export_requested.emit)
	actions.add_child(_export)
	_select.name = "SelectInView"
	_select.text = tr("Select in view")
	_select.tooltip_text = tr("Select in view (Enter)\nSelect the row's objects and frame them in the view.")
	_select.pressed.connect(select_in_view_requested.emit)
	actions.add_child(_select)

	var estimate := VBoxContainer.new()
	estimate.name = "Estimate"
	_tabs.add_child(estimate)
	_tabs.set_tab_title(TAB_ESTIMATE, tr("Estimate"))
	_estimate.name = "EstimateTable"
	_estimate.hide_root = true
	_estimate.columns = PRICED_COLUMNS
	_estimate.column_titles_visible = true
	_estimate.select_mode = Tree.SELECT_ROW
	_estimate.size_flags_vertical = Control.SIZE_EXPAND_FILL
	estimate.add_child(_estimate)
	_estimate_empty.name = "Empty"
	estimate.add_child(_estimate_empty)

	# The choice sits on the Compare tab, so the Quantities tab keeps the height it had beside the review card (T-214 A's capture).
	var compare := VBoxContainer.new()
	compare.name = "Compare"
	_tabs.add_child(compare)
	_tabs.set_tab_title(TAB_COMPARE, tr("Compare"))
	compare.add_child(_compare_row)
	compare.add_child(_compare_view)


func _on_row_selected() -> void:
	var row := selected_row()
	if row.is_empty() or _restoring:
		return
	row_selected.emit(PackedStringArray(row.get("labels", [])), String(row.get("code", "")))

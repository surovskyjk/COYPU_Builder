class_name QuantitiesGroup
extends HBoxContainer
## The commands of the ribbon's menus Quantities ▾ and Price list ▾ (T-214 A, contract 2; two menus since T-347): the price list (the
## project's lists, the examples, "Import price list…" and "None"), **Compute quantities** (Cancel with the run's progress while it goes),
## **Table**, which shows the panel, **Measuring rules…** (T-322), **Work breakdown…** and **Export report…** (T-214 B). While the held result
## is out of date the menu carries a dot. The group owns no behaviour: each control emits its signal, and the editor acts.

signal compute_requested()
signal panel_requested()
## A list was chosen: its hash, or "" for None.
signal pricelist_chosen(digest: String)
signal import_requested()
## **Work breakdown…** (T-214 B).
signal wbs_requested()
## **Export report…** (T-214 B).
signal export_requested()
## **Measuring rules…** (T-322).
signal rules_requested()

const LIST_W := 150.0
const NONE_ID := 0
const IMPORT_ID := 1
const FIRST_LIST_ID := 10

var _session: QuantitiesSession
var _list := OptionButton.new()
var _compute := Button.new()
var _table := Button.new()
var _rules := Button.new()
var _wbs := Button.new()
var _export := Button.new()
var _list_ids := {}


func _init() -> void:
	name = "QuantitiesGroup"
	_build()


## Binds the group to `session`.
func setup(session: QuantitiesSession) -> void:
	_session = session
	session.pricelists_changed.connect(refresh)
	session.compute_changed.connect(_refresh_compute)
	session.stale_changed.connect(func(_variant: String, _stale: bool) -> void: _refresh_stale())
	session.result_changed.connect(func(_variant: String) -> void: _refresh_stale())
	refresh()


## The controls by the ids of [RibbonRows].
func ribbon_controls() -> Dictionary:
	return {&"quantities.prices": _list, &"quantities.compute": _compute, &"quantities.table": _table, &"quantities.rules": _rules,
		&"quantities.wbs": _wbs, &"quantities.export": _export}


func pricelist_choice() -> OptionButton:
	return _list


func compute_button() -> Button:
	return _compute


func table_button() -> Button:
	return _table


## Whether the held result is out of date, which the menu shows as a dot.
func is_marked_stale() -> bool:
	return bool(_compute.get_meta(&"warn", false))


func rules_button() -> Button:
	return _rules


func wbs_button() -> Button:
	return _wbs


func export_button() -> Button:
	return _export


## The windows the group opens: the shell counts them as open dialogs.
func windows() -> Array[Window]:
	return [_list.get_popup()]


## Whether the panel is shown: Table is pressed while it is.
func set_panel_shown(shown: bool) -> void:
	_table.set_pressed_no_signal(shown)


## The hash of the dropdown's item `index`: "" for None, null for Import and the separators.
func hash_at(index: int) -> Variant:
	var id := _list.get_item_id(index)
	if id == NONE_ID:
		return ""
	return _list_ids.get(id)


func refresh() -> void:
	_list.clear()
	_list_ids.clear()
	_list.add_item(tr("No price list"), NONE_ID)
	var selected := 0
	var active := _session.active_pricelist() if _session != null else ""
	var lists: Dictionary = _session.pricelists() if _session != null else {}
	var next_id := FIRST_LIST_ID
	for entry: Array in [[lists.get("lists", []), tr("The project's lists")], [lists.get("builtin", []), tr("Examples (made-up prices)")]]:
		var items: Array = entry[0]
		if items.is_empty():
			continue
		_list.add_separator(entry[1])
		for item: Variant in items:
			if not item is Dictionary:
				continue
			var digest := String((item as Dictionary).get("hash", ""))
			DataText.add_item(_list, String((item as Dictionary).get("name", "")), next_id)
			_list_ids[next_id] = digest
			if digest == active and not active.is_empty():
				selected = _list.item_count - 1
			next_id = next_id + 1
	_list.add_separator()
	_list.add_item(tr("Import price list…"), IMPORT_ID)
	_list.select(selected)
	_list.tooltip_text = tr("The price list the estimate is priced with") + "\n" + (
		tr("No price list is active: the estimate shows no costs. The examples carry made-up prices; your own list governs.")
		if active.is_empty() else _session.active_pricelist_name())
	_refresh_compute()
	_refresh_stale()


func _refresh_compute() -> void:
	if _session != null and _session.is_computing():
		var progress := _session.progress()
		_compute.text = tr("Cancel %s/%s") % [Fmt.count(progress.x), Fmt.count(progress.y)] if progress.y >= 0 else tr("Cancel")
		_compute.tooltip_text = tr("The quantities are being computed; cancel keeps the previous result")
	else:
		_compute.text = tr("Compute quantities")
		_compute.tooltip_text = tr("Compute quantities\nMeasure every track, corridor, junction, structure and item of the active variant.")
		if is_marked_stale():
			_compute.tooltip_text = "\n".join([_compute.tooltip_text, tr("Quantities are out of date: compute again")])
	_table.text = tr("Table")
	_table.tooltip_text = tr("Table\nShow the quantities and the estimate, by the grouping you choose.")


func _refresh_stale() -> void:
	var stale := _session != null and _session.has_result() and _session.is_stale()
	_compute.set_meta(&"warn", stale)
	_refresh_compute()


func _build() -> void:
	_list.name = "PriceList"
	_list.focus_mode = Control.FOCUS_NONE
	_list.clip_text = true
	_list.fit_to_longest_item = false
	_list.custom_minimum_size.x = LIST_W
	_list.item_selected.connect(_on_list_selected)
	add_child(_list)
	_table.toggle_mode = true
	_rules.text = tr("Measuring rules…")
	_rules.tooltip_text = tr("Measuring rules…\nHow the volumes are measured.")
	_wbs.text = tr("Work breakdown…")
	_wbs.tooltip_text = tr("Work breakdown…\nThe items the quantities are sorted into.")
	_export.text = tr("Export report…", "quantities")
	_export.tooltip_text = tr("Export report…\nWrite the quantities and the estimate to a file.")
	for entry: Array in [[_compute, "Compute", compute_requested, "quantities"], [_table, "Table", panel_requested, "table"],
			[_rules, "Rules", rules_requested, ""], [_wbs, "Wbs", wbs_requested, ""], [_export, "Export", export_requested, "csv_export"]]:
		var button: Button = entry[0]
		button.name = entry[1]
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.icon = Ribbon.load_icon(entry[3]) if not String(entry[3]).is_empty() else null
		button.pressed.connect((entry[2] as Signal).emit)
		add_child(button)
	_refresh_compute()


func _on_list_selected(index: int) -> void:
	var id := _list.get_item_id(index)
	if id == IMPORT_ID:
		refresh()
		import_requested.emit()
		return
	var digest: Variant = hash_at(index)
	if digest == null or (_session != null and String(digest) == _session.active_pricelist()):
		return
	pricelist_chosen.emit(String(digest))

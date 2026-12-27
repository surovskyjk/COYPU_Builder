class_name QuantitiesGroup
extends BoxContainer
## The Quantities group of the ribbon's Review tab (T-214 A, contract 2), added through [method Ribbon.add_group] after the Topics group:
## the **Price list** dropdown (the project's lists, the examples, "Import price list…" and "None"), **Compute quantities** (Cancel with
## the run's progress while it goes), the stale marker (a dot, shown while the held result is out of date), **Table**, which shows
## the panel, and the menu **▾** with **Work breakdown…** and **Export report…** (T-214 B) and **Measuring rules…** (T-322). In the docked ribbon the dropdown sits above the buttons; in the compact one all sit in one row. None of its controls takes
## the keyboard focus, as the ribbon's do not (T-162). The group owns no behaviour: each control emits its signal, and the editor acts.

signal compute_requested()
signal panel_requested()
## A list was chosen: its hash, or "" for None.
signal pricelist_chosen(digest: String)
signal import_requested()
## The menu's **Work breakdown…** (T-214 B).
signal wbs_requested()
## The menu's **Export report…** (T-214 B).
signal export_requested()
## The menu's **Measuring rules…** (T-322).
signal rules_requested()

const LIST_W := 150.0
const DOT_PX := 9.0
const DOT_COLOUR := Color(0.95, 0.62, 0.1)
const NONE_ID := 0
const IMPORT_ID := 1
const FIRST_LIST_ID := 10
const MENU_WBS := 0
const MENU_EXPORT := 1
const MENU_RULES := 2

var _session: QuantitiesSession
var _list := OptionButton.new()
var _compute := Button.new()
var _table := Button.new()
var _menu := MenuButton.new()
var _dot := _Dot.new()
var _buttons := HBoxContainer.new()
var _list_ids := {}
var _compact := false


func _init() -> void:
	name = "QuantitiesGroup"
	vertical = true
	add_theme_constant_override(&"separation", 2)
	size_flags_vertical = Control.SIZE_SHRINK_CENTER | Control.SIZE_EXPAND
	_build()


## Binds the group to `session`.
func setup(session: QuantitiesSession) -> void:
	_session = session
	session.pricelists_changed.connect(refresh)
	session.compute_changed.connect(_refresh_compute)
	session.stale_changed.connect(func(_variant: String, _stale: bool) -> void: _refresh_stale())
	session.result_changed.connect(func(_variant: String) -> void: _refresh_stale())
	refresh()


## One row (the compact ribbon) or two (the docked one).
func set_compact(compact: bool) -> void:
	_compact = compact
	vertical = not compact
	_refresh_compute()


func is_compact() -> bool:
	return _compact


func pricelist_choice() -> OptionButton:
	return _list


func compute_button() -> Button:
	return _compute


func table_button() -> Button:
	return _table


func stale_marker() -> Control:
	return _dot


## The menu **▾**: Measuring rules…, Work breakdown… and Export report….
func menu_button() -> MenuButton:
	return _menu


## The windows the group opens: the shell counts them as open dialogs.
func windows() -> Array[Window]:
	return [_list.get_popup(), _menu.get_popup()]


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
		_compute.text = tr("Compute") if _compact else tr("Compute quantities")
		_compute.tooltip_text = tr("Compute quantities\nMeasure every track, corridor, junction, structure and item of the active variant.")
	_table.text = tr("Table")
	_table.tooltip_text = tr("Table\nShow the quantities and the estimate, by the grouping you choose.")


func _refresh_stale() -> void:
	_dot.visible = _session != null and _session.has_result() and _session.is_stale()


func _build() -> void:
	_list.name = "PriceList"
	_list.focus_mode = Control.FOCUS_NONE
	_list.clip_text = true
	_list.fit_to_longest_item = false
	_list.custom_minimum_size.x = LIST_W
	_list.item_selected.connect(_on_list_selected)
	add_child(_list)
	_buttons.name = "Buttons"
	_buttons.add_theme_constant_override(&"separation", 2)
	add_child(_buttons)
	_compute.name = "Compute"
	_table.name = "Table"
	_table.toggle_mode = true
	for button: Button in [_compute, _table]:
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		_buttons.add_child(button)
	_compute.pressed.connect(compute_requested.emit)
	_table.pressed.connect(panel_requested.emit)
	_dot.name = "Stale"
	_dot.custom_minimum_size = Vector2(DOT_PX, DOT_PX)
	_dot.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_dot.tooltip_text = tr("Quantities are out of date: compute again")
	_dot.mouse_filter = Control.MOUSE_FILTER_PASS
	_dot.visible = false
	_buttons.add_child(_dot)
	_buttons.move_child(_dot, 1)
	_menu.name = "Menu"
	_menu.text = "▾"
	_menu.flat = false
	_menu.theme_type_variation = &"RibbonButton"
	_menu.focus_mode = Control.FOCUS_NONE
	_menu.tooltip_text = tr("More\nHow volumes are measured, the work breakdown structure and the report export.")
	_menu.get_popup().add_item(tr("Measuring rules…"), MENU_RULES)
	_menu.get_popup().add_item(tr("Work breakdown…"), MENU_WBS)
	_menu.get_popup().add_item(tr("Export report…", "quantities"), MENU_EXPORT)
	_menu.get_popup().id_pressed.connect(func(id: int) -> void:
		if id == MENU_RULES:
			rules_requested.emit()
		elif id == MENU_WBS:
			wbs_requested.emit()
		elif id == MENU_EXPORT:
			export_requested.emit())
	_buttons.add_child(_menu)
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


## The stale marker: a filled dot.
class _Dot extends Control:
	func _draw() -> void:
		draw_circle(size * 0.5, minf(size.x, size.y) * 0.5, QuantitiesGroup.DOT_COLOUR)

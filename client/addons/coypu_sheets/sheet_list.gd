class_name SheetList
extends Tree
## The sheet list of the Sheets page (T-221 A, contract 3): the sets of the active variant and their sheets, each sheet with its number,
## its title and one state icon (T-284, F359): a warning when labels of its newest held composition could not be placed, or a clock when
## that composition is older than the project (or there is none). The icon's tooltip says how many labels, and whether it is stale.
##
## Double-click (or Enter) shows a sheet. The context menu, and the page's menu button, offer New set…, New sheet…, Rename…, Delete…, Move
## up, Move down and the set's Title block… (T-263); dragging a sheet onto another of its set reorders the set. The list sends nothing itself: it asks the page through
## [signal action_requested] and [signal reorder_requested]. A set's menu also offers Regenerate… (T-268): the page asks for the set to be
## generated again in place.
##
## A name that does not fit the list is cut with an ellipsis, and its row's tooltip holds it whole (T-268, F359). A sheet's number leads
## its row, so the cut never reaches it.

## A sheet row was activated: show it.
signal sheet_activated(sheet_id: String)
## A menu entry was chosen for the selected row: `action` is one of the ACTION_ constants; `target` is the row's `kind` ("set" or
## "sheet"), `id` and `set`.
signal action_requested(action: StringName, target: Dictionary)
## A drag, or Move up or down, asks for `sheet_ids` as the new order of `set_id`.
signal reorder_requested(set_id: String, sheet_ids: PackedStringArray)

const ACTION_NEW_SET := &"new_set"
const ACTION_NEW_SHEET := &"new_sheet"
const ACTION_RENAME := &"rename"
const ACTION_DELETE := &"delete"
const ACTION_MOVE_UP := &"move_up"
const ACTION_MOVE_DOWN := &"move_down"
## The set's title block (T-263): the set of the selection, or of the shown sheet.
const ACTION_TITLE_BLOCK := &"title_block"
## The set generated again in place (T-268): `drawing.generate_set` with `replace`, its codes and title block kept.
const ACTION_REGENERATE := &"regenerate"
const ACTIONS: Array[StringName] = [ACTION_NEW_SET, ACTION_NEW_SHEET, ACTION_RENAME, ACTION_DELETE, ACTION_MOVE_UP, ACTION_MOVE_DOWN,
	ACTION_TITLE_BLOCK, ACTION_REGENERATE]
const COLUMN_TITLE := 0
const COLUMN_STATE := 1
const STATE_W_PX := 20
const STATE_ICON_PX := 14
## The rows' indent: narrower than the theme's, so a name has more room.
const ITEM_MARGIN_PX := 12
const UNPLACED_ICON := preload("res://addons/coypu_shell/assets/icons/junction_warning.svg")
const STALE_ICON := preload("res://addons/coypu_sheets/assets/icons/sheet_stale.svg")

var _session: SheetsSession
var _menu: PopupMenu
var _shown := ""


func _init() -> void:
	name = "SheetList"
	columns = 2
	hide_root = true
	# Several sheets may be selected (Ctrl and Shift with a click) for an export of the selection.
	select_mode = Tree.SELECT_MULTI
	allow_rmb_select = true
	set_column_expand(COLUMN_TITLE, true)
	set_column_expand(COLUMN_STATE, false)
	set_column_custom_minimum_width(COLUMN_STATE, STATE_W_PX)
	add_theme_constant_override(&"item_margin", ITEM_MARGIN_PX)
	item_activated.connect(_on_item_activated)
	multi_selected.connect(_on_multi_selected)
	item_mouse_selected.connect(_on_item_mouse_selected)
	_menu = PopupMenu.new()
	_menu.name = "SheetMenu"
	_menu.id_pressed.connect(_on_menu_id)
	add_child(_menu)


func setup(session: SheetsSession) -> void:
	_session = session
	_session.sets_changed.connect(refresh)
	_session.composition_changed.connect(func(_sheet_id: String) -> void: refresh())
	refresh()


func menu() -> PopupMenu:
	return _menu


## Marks `sheet_id` as the shown sheet (selected and in view).
func set_shown(sheet_id: String) -> void:
	_shown = sheet_id
	var row := row_of(sheet_id)
	if row != null:
		deselect_all()
		_select_row(row)
		scroll_to_item(row)


## Rebuilds the rows from the session, keeping the selection.
func refresh() -> void:
	if _session == null:
		return
	var selected: Array[Dictionary] = []
	var row_selected := get_next_selected(null)
	while row_selected != null:
		selected.append(row_selected.get_metadata(COLUMN_TITLE))
		row_selected = get_next_selected(row_selected)
	clear()
	var root := create_item()
	for entry: Dictionary in _session.sets():
		var set_id := String(entry.get("id", ""))
		var set_row := create_item(root)
		DataText.set_cell(set_row, COLUMN_TITLE, String(entry.get("name", "")))
		set_row.set_text_overrun_behavior(COLUMN_TITLE, TextServer.OVERRUN_TRIM_ELLIPSIS)
		set_row.set_tooltip_text(COLUMN_TITLE, set_tooltip(entry))
		set_row.set_metadata(COLUMN_TITLE, {"kind": "set", "id": set_id, "set": set_id})
		for raw: Variant in entry.get("sheets", []):
			var summary := raw as Dictionary
			var sheet_id := String(summary.get("id", ""))
			var row := create_item(set_row)
			row.set_text(COLUMN_TITLE, sheet_label(summary))
			row.set_text_overrun_behavior(COLUMN_TITLE, TextServer.OVERRUN_TRIM_ELLIPSIS)
			row.set_tooltip_text(COLUMN_TITLE, tr("%s (%s)") % [sheet_label(summary), String(summary.get("template_name", ""))])
			row.set_metadata(COLUMN_TITLE, {"kind": "sheet", "id": sheet_id, "set": set_id})
			# The sheets have nothing to fold, so their names start where the set's does.
			row.disable_folding = true
			_show_state(row, _session.unplaced_count(sheet_id), _session.is_stale(sheet_id))
	var kept := 0
	for target: Dictionary in selected:
		var keep := _row_of_target(target)
		if keep != null:
			_select_row(keep)
			kept += 1
	var shown := row_of(_shown) if not _shown.is_empty() else null
	if kept == 0 and shown != null:
		_select_row(shown)


## The state icon of a sheet's row (see the class notes). A stale sheet is a note, not a fault, so its icon takes the muted colour: a
## set just generated has every sheet but the shown one waiting to be composed.
func _show_state(row: TreeItem, unplaced: int, stale: bool) -> void:
	row.set_tooltip_text(COLUMN_STATE, state_tooltip(unplaced, stale))
	if unplaced <= 0 and not stale:
		return
	row.set_icon(COLUMN_STATE, UNPLACED_ICON if unplaced > 0 else STALE_ICON)
	row.set_icon_max_width(COLUMN_STATE, STATE_ICON_PX)
	var colour := get_theme_color(&"font_color", &"Tree")
	if stale:
		colour = get_theme_color(&"font_color", &"MutedLabel") if has_theme_color(&"font_color", &"MutedLabel") else Color(0.55, 0.55, 0.55)
	row.set_icon_modulate(COLUMN_STATE, colour)


## The state icon's tooltip: the labels left out and whether the sheet waits to be composed, a line each, or "" with neither.
static func state_tooltip(unplaced: int, stale: bool) -> String:
	var lines := PackedStringArray()
	if unplaced > 0:
		lines.append(TranslationServer.translate_plural("%s label could not be placed", "%s labels could not be placed", unplaced) % Fmt.count(unplaced, true))
	if stale:
		lines.append(TranslationServer.translate("Not composed for the project as it is now: composed when you open the sheet."))
	return "\n".join(lines)


## The width in pixels a sheet's label has before it is cut: the title column less the row's indent, its gap and its margins.
func label_room() -> float:
	var margins := get_theme_constant(&"inner_item_margin_left") + get_theme_constant(&"inner_item_margin_right")
	return float(get_column_width(COLUMN_TITLE) - get_theme_constant(&"item_margin") - get_theme_constant(&"h_separation") - margins)


## A set row's tooltip: its whole name and its count of sheets.
static func set_tooltip(entry: Dictionary) -> String:
	var count := (entry.get("sheets", []) as Array).size()
	return TranslationServer.translate("Sheet set %s: %s") % [String(entry.get("name", "")),
		TranslationServer.translate_plural("%s sheet", "%s sheets", count) % Fmt.count(count, true)]


## A sheet's label in the list: its number and its title.
static func sheet_label(summary: Dictionary) -> String:
	return TranslationServer.translate("%s · %s") % [Fmt.count(int(summary.get("number", 0)), true), String(summary.get("title", ""))]


## The row of `sheet_id`, or null.
func row_of(sheet_id: String) -> TreeItem:
	var root := get_root()
	if root == null:
		return null
	for set_row: TreeItem in root.get_children():
		for row: TreeItem in set_row.get_children():
			if String((row.get_metadata(COLUMN_TITLE) as Dictionary).get("id", "")) == sheet_id:
				return row
	return null


## The first selected row's `kind`, `id` and `set`, or an empty dictionary.
func selected_target() -> Dictionary:
	var row := get_next_selected(null)
	if row == null:
		return {}
	var meta: Variant = row.get_metadata(COLUMN_TITLE)
	return meta if meta is Dictionary else {}


## The sheet ids of the selected sheet rows, in the list's order (a selected set row adds none).
func selected_sheet_ids() -> PackedStringArray:
	var ids := PackedStringArray()
	var row := get_next_selected(null)
	while row != null:
		var meta: Dictionary = row.get_metadata(COLUMN_TITLE)
		if String(meta.get("kind", "")) == "sheet":
			ids.append(String(meta.get("id", "")))
		row = get_next_selected(row)
	return ids


## The set the selection belongs to: the selected set, or the set of the selected sheet; else the set of the shown sheet; else the first.
func current_set() -> String:
	var target := selected_target()
	if not target.is_empty():
		return String(target.get("set", ""))
	if not _shown.is_empty() and _session != null:
		var of_shown := _session.set_of_sheet(_shown)
		if not of_shown.is_empty():
			return of_shown
	if _session != null and not _session.sets().is_empty():
		return String(_session.sets()[0].get("id", ""))
	return ""


## Which menu entries apply to `target` (the selection), as the menu shows them.
static func enabled_actions(target: Dictionary, has_sets: bool, index: int, count: int) -> Array[StringName]:
	var enabled: Array[StringName] = [ACTION_NEW_SET]
	if has_sets:
		enabled.append(ACTION_NEW_SHEET)
		enabled.append(ACTION_TITLE_BLOCK)
	if not target.is_empty():
		enabled.append(ACTION_RENAME)
		enabled.append(ACTION_DELETE)
	if String(target.get("kind", "")) == "set":
		enabled.append(ACTION_REGENERATE)
	if String(target.get("kind", "")) == "sheet":
		if index > 0:
			enabled.append(ACTION_MOVE_UP)
		if index >= 0 and index < count - 1:
			enabled.append(ACTION_MOVE_DOWN)
	return enabled


## The labels of the menu's entries, in order.
static func action_labels() -> Dictionary:
	return {
		ACTION_NEW_SET: TranslationServer.translate("New set…"),
		ACTION_NEW_SHEET: TranslationServer.translate("New sheet…"),
		ACTION_RENAME: TranslationServer.translate("Rename…"),
		ACTION_DELETE: TranslationServer.translate("Delete…"),
		ACTION_MOVE_UP: TranslationServer.translate("Move up"),
		ACTION_MOVE_DOWN: TranslationServer.translate("Move down"),
		ACTION_TITLE_BLOCK: TranslationServer.translate("Title block…"),
		ACTION_REGENERATE: TranslationServer.translate("Regenerate…"),
	}


## `sheet_ids` with `sheet_id` moved by `step` places (−1 up, +1 down), or empty when it cannot move.
static func moved(sheet_ids: PackedStringArray, sheet_id: String, step: int) -> PackedStringArray:
	var index := sheet_ids.find(sheet_id)
	var to := index + step
	if index < 0 or to < 0 or to >= sheet_ids.size():
		return PackedStringArray()
	var order := sheet_ids.duplicate()
	order.remove_at(index)
	order.insert(to, sheet_id)
	return order


## `sheet_ids` with `sheet_id` dropped before (`before`) or after `onto`, or empty when nothing moves.
static func dropped(sheet_ids: PackedStringArray, sheet_id: String, onto: String, before: bool) -> PackedStringArray:
	if sheet_id == onto or not sheet_ids.has(sheet_id) or not sheet_ids.has(onto):
		return PackedStringArray()
	var order := sheet_ids.duplicate()
	order.remove_at(order.find(sheet_id))
	var at := order.find(onto) + (0 if before else 1)
	order.insert(at, sheet_id)
	return PackedStringArray() if order == sheet_ids else order


## Opens the menu for the selection at `at` (screen position).
func open_menu(at: Vector2i) -> void:
	_fill_menu()
	_menu.position = at
	_menu.reset_size()
	_menu.popup()


## Runs the menu entry `action` for the selection, as a click on it does.
func run_action(action: StringName) -> void:
	var target := selected_target()
	if action == ACTION_MOVE_UP or action == ACTION_MOVE_DOWN:
		if String(target.get("kind", "")) != "sheet":
			return
		var set_id := String(target.get("set", ""))
		var order := moved(_session.sheet_ids(set_id), String(target.get("id", "")), -1 if action == ACTION_MOVE_UP else 1)
		if not order.is_empty():
			reorder_requested.emit(set_id, order)
		return
	if (action == ACTION_NEW_SHEET or action == ACTION_TITLE_BLOCK) and target.is_empty():
		target = {"kind": "set", "id": current_set(), "set": current_set()}
	action_requested.emit(action, target)


func _fill_menu() -> void:
	_menu.clear()
	var target := selected_target()
	var index := -1
	var count := 0
	if String(target.get("kind", "")) == "sheet" and _session != null:
		var ids := _session.sheet_ids(String(target.get("set", "")))
		index = ids.find(String(target.get("id", "")))
		count = ids.size()
	var enabled := enabled_actions(target, _session != null and not _session.sets().is_empty(), index, count)
	var labels := action_labels()
	for position in ACTIONS.size():
		var action := ACTIONS[position]
		if action == ACTION_RENAME or action == ACTION_MOVE_UP or action == ACTION_TITLE_BLOCK:
			_menu.add_separator()
		_menu.add_item(String(labels[action]), position)
		_menu.set_item_disabled(_menu.get_item_index(position), not enabled.has(action))


func _on_menu_id(id: int) -> void:
	if id >= 0 and id < ACTIONS.size():
		run_action(ACTIONS[id])


func _on_item_activated() -> void:
	var row := get_selected()
	var target: Variant = row.get_metadata(COLUMN_TITLE) if row != null else null
	if target is Dictionary and String((target as Dictionary).get("kind", "")) == "sheet":
		sheet_activated.emit(String((target as Dictionary).get("id", "")))


## Selects every cell of `row`, the title last, so the focus cursor rests on the title.
func _select_row(row: TreeItem) -> void:
	for column in range(columns - 1, -1, -1):
		row.select(column)


## In multi-select a click selects one cell; the whole row follows it, as in a list of rows.
func _on_multi_selected(item: TreeItem, column: int, selected: bool) -> void:
	if selected:
		_select_row(item)
		return
	for other in columns:
		if other != column:
			item.deselect(other)


func _on_item_mouse_selected(at: Vector2, mouse_button_index: int) -> void:
	if mouse_button_index == MOUSE_BUTTON_RIGHT:
		open_menu(Vector2i(get_screen_position() + at))


func _row_of_target(target: Dictionary) -> TreeItem:
	if target.is_empty():
		return null
	var root := get_root()
	if root == null:
		return null
	for set_row: TreeItem in root.get_children():
		if String(target.get("kind", "")) == "set" and String((set_row.get_metadata(COLUMN_TITLE) as Dictionary).get("id", "")) == String(target.get("id", "")):
			return set_row
	return row_of(String(target.get("id", ""))) if String(target.get("kind", "")) == "sheet" else null


# --- drag to reorder ----------------------------------------------------------------------------------------------------

func _get_drag_data(_at_position: Vector2) -> Variant:
	var target := selected_target()
	if String(target.get("kind", "")) != "sheet":
		return null
	var preview := Label.new()
	preview.text = get_next_selected(null).get_text(COLUMN_TITLE)
	set_drag_preview(preview)
	drop_mode_flags = Tree.DROP_MODE_INBETWEEN
	return {"sheet": String(target.get("id", "")), "set": String(target.get("set", ""))}


func _can_drop_data(at_position: Vector2, data: Variant) -> bool:
	if not data is Dictionary or not (data as Dictionary).has("sheet"):
		return false
	var row := get_item_at_position(at_position)
	if row == null:
		return false
	var meta: Dictionary = row.get_metadata(COLUMN_TITLE)
	return String(meta.get("kind", "")) == "sheet" and String(meta.get("set", "")) == String((data as Dictionary).get("set", ""))


func _drop_data(at_position: Vector2, data: Variant) -> void:
	drop_mode_flags = Tree.DROP_MODE_DISABLED
	if not _can_drop_data(at_position, data):
		return
	var row := get_item_at_position(at_position)
	var meta: Dictionary = row.get_metadata(COLUMN_TITLE)
	var set_id := String(meta.get("set", ""))
	var order := dropped(_session.sheet_ids(set_id), String((data as Dictionary).get("sheet", "")), String(meta.get("id", "")), get_drop_section_at_position(at_position) < 0)
	if not order.is_empty():
		reorder_requested.emit(set_id, order)


func _notification(what: int) -> void:
	if what == NOTIFICATION_DRAG_END:
		drop_mode_flags = Tree.DROP_MODE_DISABLED

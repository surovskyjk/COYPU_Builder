class_name ChangeReportDialog
extends AcceptDialog
## The change report of a re-import (T-156 B1): the summary of added, changed, removed and unchanged objects, one tab per changed list, the
## user's overrides that the re-import dropped, and the fly-to of a double-click or Enter on an item. The window does not block the rest of
## the application, so it stays open while the user flies from item to item. It holds no project state: [method show_report] takes the
## wire's change report as a Dictionary, and the caller reads the overrides it needs. The text rules are static, for the tests.

## Emitted when an item with an anchor is activated. `target` holds `id`, `anchor` (a Vector3, Godot axes relative to the base point),
## `mode` ("added", "changed" or "removed") and `key`. The shell flies to it: a removed object is marked, not selected.
signal fly_to_requested(target: Dictionary)

## Emitted with the F key event (`camera_follow_train`) pressed while this window has focus. The window is a separate window, so the key
## does not reach the 3D view by itself; the shell sends the event to the camera manager, the view's own path.
signal follow_requested(event: InputEvent)

const OK_ROW_RESERVE_PX := 52.0
const TITLE_BAR_PX := 36.0
const WIDTH_PX := 420
const INSET_PX := 16
const HEIGHT_SHARE := 0.6
const FOLLOW_ACTION := &"camera_follow_train"
const KEY_MAX_CHARS := 40
const ELLIPSIS := "…"
const TAB_MODES: Array[String] = ["added", "changed", "removed"]
const MIN_SIZE := Vector2i(420, 160)
## The content's margins inside the AcceptDialog's child, on each side.
const MARGIN_PX := 12
## A list asks for a height of one row per item, between these two: an empty or short list stays small, a long one scrolls inside the
## window at LIST_MAX_HEIGHT_PX (T-156 B1, fix round 2).
const LIST_MIN_HEIGHT_PX := 60.0
const LIST_MAX_HEIGHT_PX := 240.0
const ITEM_ROW_PX := 24.0
## The orphaned block scrolls once it is taller than this, so a long list of dropped overrides cannot push Close out of view. Under a
## small window it shrinks to ORPHAN_MIN_LINES, never less (T-156 B1, fix round 3).
const ORPHAN_MAX_HEIGHT_PX := 96.0
const ORPHAN_MIN_LINES := 2
## The share of the view's height the window takes when its content does not fit in HEIGHT_SHARE (T-156 B1, fix round 3).
const TALL_SHARE := 0.85
const ID_PREFIX_LENGTH := 8

var _summary: Label
var _tabs: TabContainer
var _lists: Array[ItemList] = []
var _truncation_row: Control
var _truncated: Label
## Per tab (Added, Changed, Removed): whether its count is larger than the rows it lists, so the list was cut at the backend's cap.
var _cut_tabs: Array[bool] = [false, false, false]
var _orphan_scroll: ScrollContainer
var _orphaned: VBoxContainer
var _orphan_lines: PackedStringArray = PackedStringArray()
## The orphaned block's height before any shrink to fit the window: at most ORPHAN_MAX_HEIGHT_PX.
var _orphan_height := 0.0
var _report_title := ""
var _view := Rect2()
var _obstacles: Array[Rect2] = []


func _init() -> void:
	name = "ChangeReportDialog"
	title = tr("Changes")
	visible = false
	exclusive = false
	dialog_hide_on_ok = true
	dialog_close_on_escape = true
	ok_button_text = tr("Close")
	# The window keeps the size the placement gives it; AcceptDialog would otherwise grow it to fit its own children.
	wrap_controls = false


func _ready() -> void:
	var margin := MarginContainer.new()
	margin.name = "Margin"
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, MARGIN_PX)
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(margin)
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 8)
	column.size_flags_vertical = Control.SIZE_EXPAND_FILL
	margin.add_child(column)

	_summary = Label.new()
	_summary.name = "Summary"
	_summary.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_summary)

	_tabs = TabContainer.new()
	_tabs.name = "Tabs"
	_tabs.size_flags_vertical = Control.SIZE_EXPAND_FILL
	# The window fits the tallest page, not the page in front, so a tab switch never moves Close (T-156 B1, fix round 7).
	_tabs.use_hidden_tabs_for_min_size = true
	column.add_child(_tabs)
	var titles := [tr("Added"), tr("Changed"), tr("Removed")]
	for index in titles.size():
		var list := ItemList.new()
		list.custom_minimum_size = Vector2(0.0, LIST_MIN_HEIGHT_PX)
		list.size_flags_vertical = Control.SIZE_EXPAND_FILL
		list.item_activated.connect(_on_item_activated.bind(index))
		_tabs.add_child(list)
		_tabs.set_tab_title(index, titles[index])
		_lists.append(list)
	_tabs.tab_changed.connect(_on_tab_changed)

	_truncation_row = Control.new()
	_truncation_row.name = "TruncationRow"
	_truncation_row.visible = false
	column.add_child(_truncation_row)
	_truncated = Label.new()
	_truncated.name = "Truncated"
	_truncated.text = tr("List truncated at %s") % Fmt.count(2000, true)
	_truncated.visible = false
	_truncated.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_truncation_row.add_child(_truncated)

	_orphan_scroll = ScrollContainer.new()
	_orphan_scroll.name = "OrphanScroll"
	_orphan_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_orphan_scroll.visible = false
	column.add_child(_orphan_scroll)
	_orphaned = VBoxContainer.new()
	_orphaned.name = "Orphaned"
	_orphaned.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_orphan_scroll.add_child(_orphaned)
	var caption := Label.new()
	caption.name = "Caption"
	caption.text = tr("Your changes to removed objects")
	_orphaned.add_child(caption)
	_fill_title("")


## The 3D view's rectangle in the root window, and the docked chrome the report must not cover (the panels, the ribbon, the status bar and the
## floating panels, not other windows): the report opens at the right edge of the view, in the free area the chrome leaves (T-156 B1, fix
## round 2; windows are not obstacles, fix round 3). Without a view, the root window is used.
func set_view(view: Rect2, obstacles: Array[Rect2] = []) -> void:
	_view = view
	_obstacles = obstacles


## Shows the report of `source_name` (T-156 B1). `report` is the wire's `ChangeReportWire` as a Dictionary. `overrides` are the user's
## overrides of the source as they stood before the run, so each dropped one is listed with what it was. With `overrides_known` false (a
## report read later), the dropped ones are only counted. The window opens in the free area at the right edge of the view, as tall as its
## content up to HEIGHT_SHARE of the view, and its list takes the focus, so a stray Enter does not close it.
func show_report(source_name: String, report: Dictionary, overrides: Array[Dictionary], overrides_known: bool) -> void:
	_fill_title(source_name)
	_update_widths()
	_summary.text = summary_line(report)
	var overridden := _overridden_ids(overrides)
	for index in TAB_MODES.size():
		var items := _items_of(report, TAB_MODES[index])
		_fill_list(_lists[index], index, items, overridden)
		_cut_tabs[index] = int(report.get("%s_count" % TAB_MODES[index], 0)) > items.size()
	_tabs.set_tab_title(0, _tab_title(0, int(report.get("added_count", 0))))
	_tabs.set_tab_title(1, _tab_title(1, int(report.get("changed_count", 0))))
	_tabs.set_tab_title(2, _tab_title(2, int(report.get("removed_count", 0))))
	_show_truncation()
	_show_orphans(report, overrides, overrides_known)
	_place()
	_focus_list.call_deferred()


## Gives the focus to the list of the current tab, not to Close.
func _focus_list() -> void:
	if visible:
		_lists[_tabs.current_tab].grab_focus()


## The Window's title for `source_name`, with its name quoted.
func window_title() -> String:
	return _report_title


## The count of items of tab `tab` (0 added, 1 changed, 2 removed), as drawn.
func item_count(tab: int) -> int:
	return _lists[tab].item_count


## The text of item `index` of tab `tab`, as drawn.
func item_text(tab: int, index: int) -> String:
	return _lists[tab].get_item_text(index)


## The tooltip of item `index` of tab `tab`: the full key, and the sentence for an object whose position is not known.
func item_tooltip(tab: int, index: int) -> String:
	return _lists[tab].get_item_tooltip(index)


## The title of tab `tab`, with its count.
func tab_title(tab: int) -> String:
	return _tabs.get_tab_title(tab)


## The summary line, as drawn.
func summary_text() -> String:
	return _summary.text


## Whether the "List truncated at 2 000" line is drawn: its label is shown and its row is in the layout.
func truncated_shown() -> bool:
	return _truncated.visible and _truncation_row.visible


## The lines under "Your changes to removed objects", as drawn; empty when the section is not shown.
func orphan_lines() -> PackedStringArray:
	return _orphan_lines


## The list of tab `tab`, for a test that clicks or focuses an item.
func list_of(tab: int) -> ItemList:
	return _lists[tab]


## Activates item `index` of tab `tab` as a double-click or Enter does: the fly-to target is emitted when it has an anchor.
func activate_item(tab: int, index: int) -> void:
	_on_item_activated(index, tab)


## The sentence for `count` changes dropped with their objects; `more` when others are listed by name above it.
static func dropped_text(count: int, more: bool) -> String:
	if more:
		return TranslationServer.translate_plural("%s more of your changes was on a removed object and was dropped with it.",
			"%s more of your changes were on removed objects and were dropped with them.", count) % Fmt.count(count, true)
	return TranslationServer.translate_plural("%s of your changes was on a removed object and was dropped with it.",
		"%s of your changes were on removed objects and were dropped with them.", count) % Fmt.count(count, true)


## The summary line of a report: "12 added, 3 changed, 1 removed, 2 140 unchanged", with the counts grouped by thousands.
static func summary_line(report: Dictionary) -> String:
	return TranslationServer.translate("%s added, %s changed, %s removed, %s unchanged") % [
		Fmt.count(int(report.get("added_count", 0)), true),
		Fmt.count(int(report.get("changed_count", 0)), true),
		Fmt.count(int(report.get("removed_count", 0)), true),
		Fmt.count(int(report.get("unchanged_count", 0)), true),
	]


## A key, cut to 40 characters and an ellipsis when it is longer.
static func cut_key(key: String) -> String:
	if key.length() <= KEY_MAX_CHARS:
		return key
	return key.substr(0, KEY_MAX_CHARS) + ELLIPSIS


## The text of one item: "<subclass> · <key>" (the key alone when there is no subclass), the cut key, and "· your change" for a
## changed object the user had overridden.
static func item_label(item: Dictionary, overridden: bool) -> String:
	var key := cut_key(String(item.get("key", "")))
	var subclass: Variant = item.get("subclass")
	var text := key if subclass == null or String(subclass).is_empty() else TranslationServer.translate("%s · %s") % [String(subclass), key]
	if overridden:
		text = TranslationServer.translate("%s · your change") % text
	return text


## The tooltip of one item: its full key, then its `detail` when it has one (a re-imported IFC segment, T-227), else the sentence
## for an object whose position is not known.
static func item_tooltip_text(item: Dictionary) -> String:
	var key := String(item.get("key", ""))
	var detail: Variant = item.get("detail")
	if detail is String and not String(detail).is_empty():
		return "%s\n%s" % [key, String(detail)]
	if anchor_of(item) == null:
		return "%s\n%s" % [key, TranslationServer.translate("Its position is not known: it was found removed when the project was opened.")]
	return key


## The item's anchor as a base-relative float64 point (T-233, Part B), or null when it has none.
static func anchor_of(item: Dictionary) -> Variant:
	var anchor: Variant = item.get("anchor")
	if not anchor is Array or (anchor as Array).size() != 3:
		return null
	return Origin.anchor_of(anchor as Array)


## What a dropped override was, for its line: "hidden", "height 15.0 m", both joined by a comma, or "a note" when only a note was set,
## then its note, or "Object <first 8 characters of its id>" when there is none.
static func orphan_text(override: Dictionary) -> String:
	var parts := PackedStringArray()
	if bool(override.get("hidden", false)):
		parts.append(TranslationServer.translate("hidden"))
	var height: Variant = override.get("height_m")
	if height != null:
		parts.append(TranslationServer.translate("height %s") % Fmt.length_m(float(height), 1))
	var what := ", ".join(parts) if not parts.is_empty() else "a note"
	var note := String(override.get("note", "")).strip_edges()
	var label := note if not note.is_empty() else TranslationServer.translate("Object %s") % String(override.get("object_id", "")).substr(0, ID_PREFIX_LENGTH)
	return TranslationServer.translate("%s · %s") % [what, label]


func _fill_title(source_name: String) -> void:
	_report_title = tr("Changes in “%s”") % source_name if not source_name.is_empty() else tr("Changes")
	title = _report_title


func _tab_title(tab: int, count: int) -> String:
	return tr("%s (%s)") % [_tab_name(tab), Fmt.count(count, true)]


static func _tab_name(tab: int) -> String:
	match tab:
		0:
			return TranslationServer.translate("Added")
		1:
			return TranslationServer.translate("Changed")
	return TranslationServer.translate("Removed")


func _items_of(report: Dictionary, mode: String) -> Array:
	var items: Variant = report.get(mode, [])
	return items if items is Array else []


func _overridden_ids(overrides: Array[Dictionary]) -> Dictionary:
	var ids := {}
	for override: Dictionary in overrides:
		ids[String(override.get("object_id", ""))] = true
	return ids


func _fill_list(list: ItemList, tab: int, items: Array, overridden: Dictionary) -> void:
	list.clear()
	for entry: Variant in items:
		if not entry is Dictionary:
			continue
		var item: Dictionary = entry
		var object_id := String(item.get("id", ""))
		var is_changed := TAB_MODES[tab] == "changed"
		var index := list.add_item(item_label(item, is_changed and overridden.has(object_id)))
		list.set_item_tooltip(index, item_tooltip_text(item))
		list.set_item_metadata(index, {
			"id": object_id,
			"anchor": anchor_of(item),
			"mode": TAB_MODES[tab],
			"key": String(item.get("key", "")),
		})


func _show_orphans(report: Dictionary, overrides: Array[Dictionary], overrides_known: bool) -> void:
	for child: Node in _orphaned.get_children():
		if child.name != &"Caption":
			_orphaned.remove_child(child)
			child.queue_free()
	_orphan_lines = PackedStringArray()
	var count := int(report.get("orphaned_count", 0))
	_orphan_scroll.visible = count > 0
	_orphan_height = 0.0
	_orphan_scroll.custom_minimum_size.y = 0.0
	if count <= 0:
		return
	var shown := 0
	if overrides_known:
		var by_id := {}
		for override: Dictionary in overrides:
			by_id[String(override.get("object_id", ""))] = override
		for object_id: Variant in report.get("orphaned_overrides", []):
			if by_id.has(String(object_id)):
				_orphan_lines.append(orphan_text(by_id[String(object_id)]))
				shown += 1
	if shown == 0:
		_orphan_lines.append(dropped_text(count, false))
	elif count > shown:
		_orphan_lines.append(dropped_text(count - shown, true))
	for line: String in _orphan_lines:
		var label := Label.new()
		label.name = "Orphan"
		label.text = line
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		# The lines sit beside the scroll bar, which takes its width from the block when the lines overflow it.
		var width := _text_width() - _orphan_bar_width()
		label.custom_minimum_size = Vector2(width, 0.0)
		_orphaned.add_child(label)
	_orphan_height = minf(_orphaned.get_combined_minimum_size().y, ORPHAN_MAX_HEIGHT_PX)
	_orphan_scroll.custom_minimum_size.y = _orphan_height


## The rectangle the window opens at (T-156 B1, D7), in the root's coordinates: WIDTH_PX wide, INSET_PX in from the right and top of
## `view`, as tall as its content wants, at least MIN_SIZE.y and at most `share` of the view's height. An `obstacle` is a docked chrome
## rectangle (its title bar included, as the shell gives it) that the window would cover, and the window moves clear of it: left of it when
## it lies on the right, below it when it lies above, or shorter above it when it lies below (T-156 B1, fix round 2). A shortening never
## takes the window under MIN_SIZE.y plus the title bar: a window that cannot fit beside the chrome overlaps it instead (fix round 3). The
## position is the content's origin.
static func placement_for(view: Rect2, content_height: float, obstacles: Array[Rect2] = [], share := HEIGHT_SHARE) -> Rect2i:
	var height := mini(maxi(roundi(content_height), MIN_SIZE.y), roundi(view.size.y * share))
	# The frame (title bar included) sits INSET_PX below the view's top and INSET_PX in from its right edge.
	var frame := Rect2(
		Vector2(view.end.x - WIDTH_PX - INSET_PX, view.position.y + INSET_PX),
		Vector2(WIDTH_PX, height + TITLE_BAR_PX),
	)
	var shortest := float(MIN_SIZE.y) + TITLE_BAR_PX
	for _round in obstacles.size() * 3:
		var moved := false
		for obstacle: Rect2 in obstacles:
			if not frame.intersects(obstacle):
				continue
			if obstacle.get_center().x >= frame.get_center().x:
				frame.position.x = obstacle.position.x - INSET_PX - WIDTH_PX
				moved = true
			elif obstacle.get_center().y <= frame.get_center().y:
				frame.position.y = obstacle.end.y + INSET_PX
				moved = true
			else:
				var above := obstacle.position.y - INSET_PX - frame.position.y
				if above >= shortest and above < frame.size.y:
					frame.size.y = above
					moved = true
		if not moved:
			break
	# The title bar (TITLE_BAR_PX, as the preset's Window style draws it) sits above the content's origin.
	var origin := Vector2i(maxi(roundi(frame.position.x), 0), maxi(roundi(frame.position.y) + roundi(TITLE_BAR_PX), 0))
	return Rect2i(origin, Vector2i(WIDTH_PX, roundi(frame.size.y - TITLE_BAR_PX)))


func _place() -> void:
	var content := _fit_content()
	var share := HEIGHT_SHARE if content <= _view_area().size.y * HEIGHT_SHARE else TALL_SHARE
	var others: Array[Rect2] = []
	for obstacle: Rect2 in _obstacles:
		# The window's own frame is not an obstacle when it is open again.
		if not (visible and obstacle.is_equal_approx(_frame_rect())):
			others.append(obstacle)
	var rect := placement_for(_view_area(), content, others, share)
	popup(rect)
	# The popup may keep a size the window had before (the first open of a window that was never shown): the rectangle is applied in full.
	position = rect.position
	size = rect.size


## Makes the content fit the window's cap and returns the height it needs with the Close row (T-156 B1, fix round 3). Each list asks for one
## row per item, between LIST_MIN_HEIGHT_PX and LIST_MAX_HEIGHT_PX; then the lists give up their rows down to LIST_MIN_HEIGHT_PX, then the
## orphaned block shrinks to ORPHAN_MIN_LINES. The content does not fit HEIGHT_SHARE of the view only when all of that is not enough: the
## window then takes TALL_SHARE, so Close stays clear of the content.
func _fit_content() -> float:
	var wanted: Array[float] = []
	var floors: Array[float] = []
	for list: ItemList in _lists:
		var padding := _list_padding_y(list)
		wanted.append(clampf(list.item_count * ITEM_ROW_PX, LIST_MIN_HEIGHT_PX, LIST_MAX_HEIGHT_PX) + padding)
		floors.append(LIST_MIN_HEIGHT_PX + padding)
	for index in _lists.size():
		_lists[index].custom_minimum_size.y = wanted[index]
	_orphan_scroll.custom_minimum_size.y = _orphan_height
	var cap := _view_area().size.y * HEIGHT_SHARE
	var excess := _content_minimum().y + OK_ROW_RESERVE_PX - cap
	if excess > 0.0:
		for index in _lists.size():
			_lists[index].custom_minimum_size.y = maxf(floors[index], wanted[index] - excess)
	excess = _content_minimum().y + OK_ROW_RESERVE_PX - cap
	if excess > 0.0 and _orphan_scroll.visible:
		var floor_height := minf(_orphan_height, ORPHAN_MIN_LINES * _line_height())
		_orphan_scroll.custom_minimum_size.y = maxf(floor_height, _orphan_height - excess)
	return _content_minimum().y + OK_ROW_RESERVE_PX


## The vertical margins of a list's panel: its rows sit inside them, so the list asks for them on top of its rows (T-156 B1, fix round 4).
func _list_padding_y(list: ItemList) -> float:
	return list.get_theme_stylebox(&"panel").get_minimum_size().y


## The width of the text inside the window: the window's width less the dialog panel's content margins (AcceptDialog insets its child by
## them) and the content's own margins on both sides. Read from the theme, so the minimum widths match the layout in each preset.
func _text_width() -> float:
	var panel := get_theme_stylebox(&"panel", &"AcceptDialog")
	var inset := panel.get_content_margin(SIDE_LEFT) + panel.get_content_margin(SIDE_RIGHT)
	return WIDTH_PX - inset - 2.0 * MARGIN_PX


## The width the orphaned block's scroll bar takes when the lines overflow it.
func _orphan_bar_width() -> float:
	return _orphan_scroll.get_v_scroll_bar().get_combined_minimum_size().x


func _line_height() -> float:
	return _summary.get_theme_font(&"font").get_height(_summary.get_theme_font_size(&"font_size"))


## Sets the summary's width from the theme. An autowrap label measures its height at its own width, which is still 0 on the first pass, so
## the width is set as well as the minimum: the first pass is then the real one (T-156 B1, fix round 3).
func _update_widths() -> void:
	var width := _text_width()
	_summary.custom_minimum_size = Vector2(width, 0.0)
	_summary.size = Vector2(width, _summary.size.y)


## The frame the window draws, in the same convention as the shell's chrome rectangles: its title bar above and its border around.
func _frame_rect() -> Rect2:
	return Rect2(Vector2(position) - Vector2(1.0, TITLE_BAR_PX), Vector2(size) + Vector2(2.0, TITLE_BAR_PX + 1.0))


## The rectangle the open window covers, in the root's coordinates and its title bar included (T-156 B2): the part of the view it leaves
## free is what a fly-to frames its target in. Empty while the window is hidden.
func covered_rect() -> Rect2:
	return _frame_rect() if visible else Rect2()


func _view_area() -> Rect2:
	if _view.size != Vector2.ZERO:
		return _view
	var root_size := Vector2(get_tree().root.size) if is_inside_tree() else Vector2(1280.0, 720.0)
	return Rect2(Vector2.ZERO, root_size)


func _content_minimum() -> Vector2:
	var column := find_child("Column", true, false) as Control
	if column == null:
		return Vector2(MIN_SIZE)
	return column.get_combined_minimum_size() + Vector2(2.0 * MARGIN_PX, 2.0 * MARGIN_PX)


func _unhandled_key_input(event: InputEvent) -> void:
	if visible and event.is_action_pressed(FOLLOW_ACTION):
		follow_requested.emit(event)
		get_viewport().set_input_as_handled()


## The truncation line is drawn for the tab in front only when that tab's list was cut (T-156 B1, fix round 6). While any tab was cut, its
## line is reserved on every tab, blank where the tab is whole, so the window is fitted once for the tallest page (fix round 7).
func _show_truncation() -> void:
	_truncation_row.custom_minimum_size.y = _line_height()
	_truncation_row.visible = _cut_tabs.has(true)
	_truncated.visible = _cut_tabs[_tabs.current_tab]


func _on_tab_changed(_tab: int) -> void:
	_show_truncation()


func _on_item_activated(index: int, tab: int) -> void:
	var meta: Variant = _lists[tab].get_item_metadata(index)
	if not meta is Dictionary:
		return
	var item: Dictionary = meta
	if item["anchor"] == null:
		return
	fly_to_requested.emit({"id": item["id"], "anchor": item["anchor"], "mode": item["mode"], "key": item["key"]})

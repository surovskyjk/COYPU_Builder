class_name HistoryPanel
extends VBoxContainer
## The History tab of the bottom dock (T-182): the project's history journal, oldest at the top, as `history.list` gives it. A
## "start" row stands for the state before every entry; the applied entries are drawn normally and the entries after the cursor
## (the redo entries) dimmed; the cursor's row is marked. An untracked entry carries a marker and says why it stops the history.
## Enter or a double-click on a row goes there through one `history.goto`; a refusal goes to the status bar and the list stays.
##
## The By column is as wide as its longest name ("Command line") in the Tree's font, and its cell's tooltip names the origin whole
## (T-263), before what the row's state says.
##
## The tab loads the latest page and a "Show earlier changes" row the page before it. It reads the journal again on
## `document.changed` only while it is visible: a change while it is hidden marks it stale, and it reads once when it is shown. It
## keeps no document state of its own; the backend owns the journal (ADR 0013).

## The `seq` of the start row: before every entry.
const START_SEQ := 0
const ROLE_START := &"start"
const ROLE_EARLIER := &"earlier"
const ROLE_ENTRY := &"entry"
const COLUMN_CHANGE := 0
const COLUMN_TIME := 1
const COLUMN_ORIGIN := 2
## How much of the font colour a redo entry keeps.
const DIMMED_ALPHA := 0.45
static var CURSOR_TINT := CoypuLook.anywhere(0.25)
## The By column's least width, and the room beside its text (the cell's margins and the column's separation).
const ORIGIN_MIN_PX := 90
const ORIGIN_PAD_PX := 24

var _tree: Tree
var _empty: Label
## The loaded entries, oldest first: `HistoryEntryDTO` dictionaries.
var _entries: Array[Dictionary] = []
var _cursor := 0
var _total := 0
var _stale := true
var _loading := false
var _going := false
## Raised by each project change, so a reply for another project is dropped.
var _generation := 0


func _ready() -> void:
	name = "History"
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree = Tree.new()
	_tree.name = "Entries"
	_tree.columns = 3
	_tree.hide_root = true
	_tree.select_mode = Tree.SELECT_ROW
	_tree.focus_mode = Control.FOCUS_ALL
	_tree.column_titles_visible = true
	_tree.set_column_title(COLUMN_CHANGE, tr("Change"))
	_tree.set_column_title(COLUMN_TIME, tr("Time"))
	_tree.set_column_title(COLUMN_ORIGIN, tr("By"))
	_tree.set_column_expand(COLUMN_CHANGE, true)
	_tree.set_column_expand(COLUMN_TIME, false)
	_tree.set_column_expand(COLUMN_ORIGIN, false)
	_tree.set_column_custom_minimum_width(COLUMN_TIME, 130)
	_tree.set_column_custom_minimum_width(COLUMN_ORIGIN, ORIGIN_MIN_PX)
	_tree.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.tooltip_text = tr("Enter or a double-click goes to the chosen change: the later changes are undone, or the earlier ones redone.")
	_tree.item_activated.connect(_on_item_activated)
	add_child(_tree)
	_fit_origin_column()
	_empty = Label.new()
	_empty.name = "Empty"
	_empty.text = tr("No changes yet. Each change to the project lists here and can be undone.")
	_empty.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_empty.visible = false
	add_child(_empty)
	Backend.document_changed.connect(_on_document_changed)
	EventBus.project_changed.connect(_on_project_changed)
	visibility_changed.connect(_on_visibility_changed)
	_draw_rows()


## The list's Tree, for the keyboard and the tests.
func tree() -> Tree:
	return _tree


## The cursor the last listing gave: the `seq` of the last applied entry, 0 when none is.
func cursor() -> int:
	return _cursor


## The journal's length the last listing gave.
func total() -> int:
	return _total


## Whether the tab must read the journal again before it shows it.
func is_stale() -> bool:
	return _stale


## Whether a listing is in flight.
func is_loading() -> bool:
	return _loading


## Whether a `history.goto` is in flight.
func is_going() -> bool:
	return _going


## The loaded entries, oldest first, as `history.list` gave them.
func entries() -> Array[Dictionary]:
	return _entries


## Each row as the user sees it, top to bottom: `{"role", "seq", "text", "time", "origin", "dimmed", "untracked", "current",
## "tooltip"}`. The tests compare it with `history.list`.
func rows() -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var root := _tree.get_root()
	if root == null:
		return found
	for item: TreeItem in root.get_children():
		found.append(_row_of(item))
	return found


## The row of `seq` (0: the start row), or null when it is not loaded.
func item_for(seq: int) -> TreeItem:
	var root := _tree.get_root()
	if root == null:
		return null
	for item: TreeItem in root.get_children():
		if StringName(item.get_metadata(COLUMN_CHANGE).get("role", "")) != ROLE_EARLIER and int(item.get_metadata(COLUMN_CHANGE).get("seq", -1)) == seq:
			return item
	return null


## The "Show earlier changes" row, or null when the first entry is loaded.
func earlier_item() -> TreeItem:
	var root := _tree.get_root()
	if root == null:
		return null
	for item: TreeItem in root.get_children():
		if StringName(item.get_metadata(COLUMN_CHANGE).get("role", "")) == ROLE_EARLIER:
			return item
	return null


## Coroutine. Reads the latest page of the journal (as many entries as are loaded, at least one page) and draws it.
func refresh() -> void:
	_stale = false
	_loading = true
	var generation := _generation
	var limit := clampi(_entries.size(), Session.HISTORY_PAGE, HISTORY_LIMIT_MAX)
	var envelope := await Session.history_list(-1, limit)
	_loading = false
	if generation != _generation:
		return
	if envelope.type != "res":
		return
	_take(envelope.result, false)


## Coroutine. Reads the page before the first loaded entry and puts it above.
func load_earlier() -> void:
	if _entries.is_empty() or int(_entries[0].get("seq", 1)) <= 1 or _loading:
		return
	_loading = true
	var generation := _generation
	var envelope := await Session.history_list(int(_entries[0].get("seq", 1)), Session.HISTORY_PAGE)
	_loading = false
	if generation != _generation or envelope.type != "res":
		return
	_take(envelope.result, true)


## Coroutine. Goes to `seq` through `history.goto`. A refusal shows its sentence in the status bar and leaves the list as it was.
func go_to(seq: int) -> void:
	if _going or seq == _cursor:
		return
	_going = true
	var envelope := await Session.history_goto(seq)
	_going = false
	if envelope.type == "res":
		EventBus.status_message.emit(tr("Went to the chosen change.") if seq > 0 else tr("Went to the start of the history."))
		return
	EventBus.status_message.emit(refusal_text(envelope.error))


## The sentence a refused `history.goto` shows: a jump across an untracked entry names that entry; any other refusal keeps the
## backend's sentence. Recognised by its code, never by its English.
static func refusal_text(error: Dictionary) -> String:
	if String(error.get("code", "")) == "E_HISTORY_BLOCKED":
		var args: Dictionary = error.get("args", {})
		var label := Messages.text(String(args.get("keyed", "")), args, String(args.get("label", "")))
		if not label.is_empty():
			return TranslationServer.translate("Cannot go there: “%s” cannot be undone, so the history stops at it.") % label
	return Messages.of_error(error)


static func earlier_text(count: int) -> String:
	return TranslationServer.translate_plural("%s earlier change is not listed yet.", "%s earlier changes are not listed yet.", count) % Fmt.count(count)


## The name the Origin column gives `origin`: empty for the app, which is not shown.
static func origin_text(origin: String) -> String:
	match origin:
		"app", "":
			return ""
		"mcp":
			return TranslationServer.translate("Assistant")
		"cli":
			return TranslationServer.translate("Command line")
	return origin


const HISTORY_LIMIT_MAX := 1000


func _take(result: Dictionary, earlier: bool) -> void:
	var page: Array[Dictionary] = []
	for entry: Variant in result.get("entries", []):
		if entry is Dictionary:
			page.append(entry)
	if earlier:
		page.append_array(_entries)
	_entries = page
	_cursor = int(result.get("cursor", 0))
	_total = int(result.get("total", _entries.size()))
	_draw_rows()


func _draw_rows() -> void:
	var selected_seq := -1
	var selected := _tree.get_selected()
	if selected != null:
		selected_seq = int(selected.get_metadata(COLUMN_CHANGE).get("seq", -1))
	_tree.clear()
	var root := _tree.create_item()
	_add_entry_row(root, {"role": ROLE_START, "seq": START_SEQ}, tr("Start of the history"), "", "", false, false)
	if not _entries.is_empty() and int(_entries[0].get("seq", 1)) > 1:
		var more := _add_entry_row(root, {"role": ROLE_EARLIER, "seq": -1}, tr("Show earlier changes…"), "", "", false, false)
		more.set_tooltip_text(COLUMN_CHANGE, earlier_text(int(_entries[0].get("seq", 1)) - 1))
	for entry: Dictionary in _entries:
		var seq := int(entry.get("seq", 0))
		var tracked := bool(entry.get("tracked", true))
		var text := Messages.step_text(entry)
		if not tracked:
			text = tr("%s (cannot be undone)") % text
		_add_entry_row(root, {"role": ROLE_ENTRY, "seq": seq}, text, Fmt.local_time(String(entry.get("time", ""))),
			origin_text(String(entry.get("origin", ""))), seq > _cursor, not tracked)
	_empty.visible = _entries.is_empty() and not _stale
	if selected_seq >= 0:
		var again := item_for(selected_seq)
		if again != null:
			again.select(COLUMN_CHANGE)
	# The cursor's row is where the project is: it is scrolled into view, so the latest changes show and not the oldest.
	var current := item_for(_cursor)
	if current != null:
		_tree.scroll_to_item(current, true)


func _add_entry_row(root: TreeItem, meta: Dictionary, text: String, time_text: String, origin: String, dimmed: bool,
		untracked: bool) -> TreeItem:
	var item := _tree.create_item(root)
	item.set_text(COLUMN_CHANGE, text)
	item.set_text(COLUMN_TIME, time_text)
	item.set_text(COLUMN_ORIGIN, origin)
	var current := StringName(meta["role"]) != ROLE_EARLIER and int(meta["seq"]) == _cursor
	meta["dimmed"] = dimmed
	meta["untracked"] = untracked
	meta["current"] = current
	item.set_metadata(COLUMN_CHANGE, meta)
	# The Tree's own font colour, read by the panel: at a theme change its children still give the last theme's (T-301).
	var colour := get_theme_color(&"font_color", &"Tree")
	if dimmed:
		colour.a *= DIMMED_ALPHA
	for column in _tree.columns:
		item.set_custom_color(column, ThemeText.colour(self, ThemeText.WARNING) if untracked and not dimmed else colour)
		if current:
			item.set_custom_bg_color(column, CURSOR_TINT)
	var tooltip := ""
	if untracked:
		tooltip = tr("This change cannot be undone; earlier changes are kept as they are.")
	elif current:
		tooltip = tr("The project is at this change.")
	elif dimmed:
		tooltip = tr("Undone: Enter redoes the changes up to here.")
	if not tooltip.is_empty():
		for column in _tree.columns:
			item.set_tooltip_text(column, tooltip)
	if not origin.is_empty():
		item.set_tooltip_text(COLUMN_ORIGIN, origin if tooltip.is_empty() else "\n".join(PackedStringArray([origin, tooltip])))
	return item


## The By column's width: its least width, or the widest origin name in the Tree's font with its padding.
func _fit_origin_column() -> void:
	var font := _tree.get_theme_font(&"font")
	var font_size := _tree.get_theme_font_size(&"font_size")
	var widest := float(ORIGIN_MIN_PX)
	if font != null:
		for origin: String in ["mcp", "cli"]:
			widest = maxf(widest, font.get_string_size(origin_text(origin), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x + ORIGIN_PAD_PX)
	_tree.set_column_custom_minimum_width(COLUMN_ORIGIN, ceili(widest))


## The By column's width now, for the tests.
func origin_column_width() -> int:
	return _tree.get_column_width(COLUMN_ORIGIN)


func _row_of(item: TreeItem) -> Dictionary:
	var meta: Dictionary = item.get_metadata(COLUMN_CHANGE)
	return {
		"role": StringName(meta.get("role", "")),
		"seq": int(meta.get("seq", -1)),
		"text": item.get_text(COLUMN_CHANGE),
		"time": item.get_text(COLUMN_TIME),
		"origin": item.get_text(COLUMN_ORIGIN),
		"dimmed": bool(meta.get("dimmed", false)),
		"untracked": bool(meta.get("untracked", false)),
		"current": bool(meta.get("current", false)),
		"tooltip": item.get_tooltip_text(COLUMN_CHANGE),
	}


func _on_item_activated() -> void:
	var item := _tree.get_selected()
	if item == null:
		return
	var meta: Dictionary = item.get_metadata(COLUMN_CHANGE)
	if StringName(meta.get("role", "")) == ROLE_EARLIER:
		load_earlier()
		return
	go_to(int(meta.get("seq", 0)))


func _on_document_changed(_change: Dictionary) -> void:
	if is_visible_in_tree():
		refresh()
	else:
		_stale = true


func _on_project_changed() -> void:
	_generation += 1
	_entries.clear()
	_cursor = 0
	_total = 0
	_stale = true
	_draw_rows()
	if is_visible_in_tree():
		refresh()


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED and _tree != null:
		_fit_origin_column()
		_draw_rows()


func _on_visibility_changed() -> void:
	if is_visible_in_tree() and _stale and not _loading:
		refresh()

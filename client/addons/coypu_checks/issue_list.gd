class_name IssueList
extends VBoxContainer
## The issue list (T-190, contract item 1): the body of the Issues panel, docked in Engineering and a pop-over in Sandbox. One line per
## issue (T-289): its severity's icon, the sentence from its key and arguments, and where it starts in km. The details under the rows, or
## beside them when the panel is wide, give the selected issue whole: the sentence, the object's name, the station range and the value
## against the limit with units, the rule and its source, then the user's note. The divider between the two can be moved. Rows sort by
## severity, object and station; an accepted issue is grey and last.
## The list filters by mode, family, severity and object. The header names the pack (with the first 8 hex digits of its hash), the
## revision checked, and "stale" until a run of the current revision finishes. The footer "Not checked" lists each check that did
## not run because the pack lacks its limit: never a pass.
##
## With no pack active the list says so, and offers the four example packs, saying that they carry made-up values and that the
## project's own pack governs.
##
## Keys (T-162): the list's tree is the region's first control, so F6 lands on it; the arrows move between rows, Enter goes to the
## issue, and Esc returns the keys to the view (the shell's own Esc). The list evaluates no rule.

## The close button was pressed.
signal close_requested()
## The user moved the divider: the details' width beside the rows and height under them, 0 for one not moved. The shell keeps it.
signal details_resized(sizes: Vector2)

const ICON_PX := 16
const NOTE_MAX_CHARS := 500
## The longest source line a row shows (T-266): a longer one ends in an ellipsis, and the tooltip holds it whole.
const SOURCE_LINE_CHARS := 72
const ELLIPSIS := "…"
## From this width the details stand beside the rows (T-289).
const WIDE_PX := 560.0
## The details' size beside the rows (x) and under them (y): the default and the least.
const DETAILS_PX := Vector2(260.0, 72.0)
const DETAILS_LEAST_PX := Vector2(160.0, 40.0)
const COLUMN_SENTENCE := 0
const COLUMN_PLACE := 1
## The gap beside a place, with room for the scroll bar.
const PLACE_MARGIN_PX := 12
const ROWS_LEAST_PX := 60.0
const ANY := ""

var _checks: ChecksSession
var _header: Label
var _state: StateNote
var _again := Button.new()
var _close: Button
var _no_pack: VBoxContainer
var _unserved: VBoxContainer
var _examples: VBoxContainer
var _filter_toggle: Button
var _filter_row: GridContainer
var _filters_open := false
var _mode_filter: OptionButton
var _family_filter: OptionButton
var _severity_filter: OptionButton
var _object_filter: OptionButton
var _split: SplitContainer
var _tree: Tree
var _details_scroll: ScrollContainer
var _details: Label
var _details_px := Vector2.ZERO  # what the user dragged the divider to, 0 for the default
var _empty: StateNote
var _actions: HBoxContainer
var _go: Button
var _accept: Button
var _footer_toggle: Button
var _footer: Label
var _note_dialog: ConfirmationDialog
var _note_field: LineEdit
var _note_issue := ""
var _filters := {"mode": ANY, "family": ANY, "severity": ANY, "object": ANY}
var _shown: Array[Dictionary] = []
var _footer_open := false
var _rebuilds := 0
static var _icons := {}


func _init() -> void:
	name = "IssueList"
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 4)
	_build()


## Binds the list to `checks` and shows what it holds.
func setup(checks: ChecksSession) -> void:
	_checks = checks
	checks.changed.connect(refresh)
	checks.packs_changed.connect(refresh)
	checks.run_changed.connect(_refresh_header)
	EventBus.alignments_changed.connect(refresh)
	refresh()


func checks() -> ChecksSession:
	return _checks


func tree() -> Tree:
	return _tree


func header_text() -> String:
	return _header.text


func state_text() -> String:
	return _state.text


func no_pack_box() -> VBoxContainer:
	return _no_pack


## The buttons that make an example pack active, in the order of `rules.list`.
func example_buttons() -> Array[Button]:
	var found: Array[Button] = []
	for child: Node in _examples.get_children():
		if child is Button:
			found.append(child)
	return found


## The buttons that make a bundled pack active for a mode no pack serves (T-301).
func bundled_buttons() -> Array[Button]:
	var found: Array[Button] = []
	for child: Node in _unserved.get_children():
		if child is Button:
			found.append(child)
	return found


## What the list says is not checked for want of a pack (T-301), a line per mode, or "" when every design's mode has one.
func unserved_text() -> String:
	var lines := PackedStringArray()
	for child: Node in _unserved.get_children():
		if child is Label:
			lines.append((child as Label).text)
	return "\n".join(lines)


func filter_controls() -> Array[OptionButton]:
	return [_mode_filter, _family_filter, _severity_filter, _object_filter]


## The button that shows and hides the filters (T-289): it says how many are set, so a hidden one is never forgotten.
func filter_toggle() -> Button:
	return _filter_toggle


func go_button() -> Button:
	return _go


func accept_button() -> Button:
	return _accept


func footer_toggle() -> Button:
	return _footer_toggle


func footer_text() -> String:
	return _footer.text if _footer.visible else ""


func note_dialog() -> ConfirmationDialog:
	return _note_dialog


func note_field() -> LineEdit:
	return _note_field


## The windows the list opens: the shell counts them as open dialogs.
func windows() -> Array[Window]:
	return [_note_dialog, _mode_filter.get_popup(), _family_filter.get_popup(), _severity_filter.get_popup(), _object_filter.get_popup()]


## The issues the rows show, in their order.
func shown() -> Array[Dictionary]:
	return _shown


## What the list says when it shows no row (T-264), or "" while it shows rows or no pack is active.
func empty_text() -> String:
	return _empty.text if _empty.visible else ""


## The sentence of an empty list (T-264): the checks found nothing, no issue matches the filters, or the checks have not run yet.
static func empty_sentence(has_result: bool, issue_count: int, running: bool) -> String:
	if issue_count > 0:
		return TranslationServer.translate("No issue matches the filters.")
	if has_result:
		return TranslationServer.translate("The checks found nothing.")
	if running:
		return ""
	return TranslationServer.translate("The checks have not run yet.")


## How many times the rows were rebuilt.
func rebuilds() -> int:
	return _rebuilds


## The text of row `index`: what a test reads.
func row_text(index: int, column := COLUMN_SENTENCE) -> String:
	var root := _tree.get_root()
	if root == null or index < 0 or index >= root.get_child_count():
		return ""
	return root.get_child(index).get_text(column)


## The details of the selected issue as shown, or the sentence that asks for a selection.
func details_text() -> String:
	return _details.text


func details_pane() -> ScrollContainer:
	return _details_scroll


## The container of the rows and the details, whose divider the user moves.
func split() -> SplitContainer:
	return _split


## The details' size the user chose: the width beside the rows (x) and the height under them (y), 0 for the default.
func set_details_size(sizes: Vector2) -> void:
	_details_px = sizes
	_place_divider()


func row_colour(index: int) -> Color:
	return _tree.get_root().get_child(index).get_custom_color(0)


## The filters: `mode`, `family`, `severity` and `object`, each "" for any.
func set_filter(kind: String, value: String) -> void:
	_filters[kind] = value
	refresh()


func filters() -> Dictionary:
	return _filters.duplicate()


## The issue of the selected row, or an empty dictionary.
func selected_issue() -> Dictionary:
	var item := _tree.get_selected()
	if item == null or _checks == null:
		return {}
	return _checks.issue(String(item.get_metadata(0)))


## Selects row `index` (the keys do it with the arrows).
func select_row(index: int) -> void:
	var root := _tree.get_root()
	if root == null or index < 0 or index >= root.get_child_count():
		return
	var item := root.get_child(index)
	item.select(0)
	_show_selected()
	_sync_actions()


## Goes to the selected row's issue (Enter, a double-click, "Go to").
func go_to_selected() -> void:
	var item := selected_issue()
	if not item.is_empty():
		_checks.request_go(item)


## Opens the note of the selected row's issue: "Accept…" asks for a note; on an accepted issue the button reopens it.
func open_note() -> void:
	var item := selected_issue()
	if item.is_empty():
		return
	_note_issue = String(item.get("id", ""))
	_note_field.text = String(item.get("note", ""))
	var accepted := bool(item.get("accepted", false))
	_note_dialog.title = tr("Reopen the issue") if accepted else tr("Accept the issue")
	_note_dialog.ok_button_text = tr("Reopen") if accepted else tr("Accept")
	_note_dialog.set_meta(&"accept", not accepted)
	_note_dialog.popup_centered(Vector2i(420, 0))
	_note_field.grab_focus()


## Coroutine. Sends the note dialog's note: the issue's row updates from the reply.
func confirm_note() -> void:
	if _note_issue.is_empty():
		return
	var accept := bool(_note_dialog.get_meta(&"accept", true))
	var envelope := await _checks.note(_note_issue, _note_field.text.strip_edges(), accept)
	if envelope != null and envelope.type != "res":
		var error := envelope.error
		EventBus.status_message.emit(Messages.of_error(error))


# --- the rows -----------------------------------------------------------------------------------------------------------

func refresh() -> void:
	if _checks == null:
		return
	_refresh_header()
	var has_pack := _checks.has_active_pack()
	_no_pack.visible = not has_pack
	_fill_examples()
	var unserved := _checks.unserved_modes()
	_fill_unserved(unserved)
	_fill_filters()
	var selected := ""
	var was := _tree.get_selected()
	if was != null:
		selected = String(was.get_metadata(0))
	_shown = ChecksSession.filter_issues(_checks.issues(), _filters)
	_tree.clear()
	var root := _tree.create_item()
	var names := ChecksSession.object_names()
	for item: Dictionary in _shown:
		var row := _tree.create_item(root)
		var accepted := bool(item.get("accepted", false))
		var severity := String(item.get("severity", ChecksSession.ERROR))
		row.set_icon(0, severity_icon(severity, self, accepted))
		row.set_text(0, ChecksSession.sentence(item))
		row.set_text(COLUMN_PLACE, place_text(item))
		row.set_text_alignment(COLUMN_PLACE, HORIZONTAL_ALIGNMENT_RIGHT)
		row.set_metadata(0, String(item.get("id", "")))
		var tip := row_tooltip(item, names)
		row.set_tooltip_text(0, tip)
		row.set_tooltip_text(COLUMN_PLACE, tip)
		if accepted:
			for column in [0, COLUMN_PLACE]:
				row.set_custom_color(column, ThemeText.colour(self, ThemeText.MUTED))
		if String(item.get("id", "")) == selected:
			row.select(0)
	_fit_place_column()
	_split.visible = has_pack or not _shown.is_empty()
	_details_scroll.visible = not _shown.is_empty()
	_empty.text = empty_sentence(_checks.has_result(), _checks.issues().size(), _checks.is_running()) if has_pack and _shown.is_empty() else ""
	if _checks.issues().is_empty() and not unserved.is_empty() and unserved.size() == _design_mode_count():
		_empty.text = ""  # no design was checked, so "found nothing" would read as a pass
	_empty.visible = not _empty.text.is_empty()
	_filter_toggle.visible = _split.visible
	_show_filters()
	_go.visible = _split.visible
	_accept.visible = _split.visible
	_refresh_footer()
	_sync_actions()
	_show_selected.call_deferred()
	_rebuilds += 1


func _show_filters() -> void:
	var active := _filters.values().filter(func(value: String) -> bool: return value != ANY).size()
	_filter_toggle.text = tr("Filter") if active == 0 else tr("Filter (%s)") % Fmt.count(active)
	_filter_toggle.set_pressed_no_signal(_filters_open)
	_filter_row.visible = _split.visible and _filters_open


## Where an issue starts, as its row says it, or "" for one without a station.
static func place_text(item: Dictionary) -> String:
	return "" if item.get("s_from") == null else Fmt.station(float(item["s_from"]))


## Gives the column of the places the width of its widest text.
func _fit_place_column() -> void:
	var font := _tree.get_theme_font(&"font")
	var font_size := _tree.get_theme_font_size(&"font_size")
	var widest := 0.0
	for item: Dictionary in _shown:
		widest = maxf(widest, font.get_string_size(place_text(item), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x)
	_tree.set_column_custom_minimum_width(COLUMN_PLACE, ceili(widest) + PLACE_MARGIN_PX if widest > 0.0 else 0)


## Scrolls the selected row fully into view: a new row, a moved divider and a smaller panel may each have hidden it.
func _show_selected() -> void:
	var item := _tree.get_selected()
	if item != null:
		_tree.scroll_to_item(item)


## Puts the details under the rows, or beside them in a wide panel, at the size the user chose or the default.
func _place_divider() -> void:
	if _split == null:
		return
	_split.vertical = size.x < WIDE_PX
	var axis := Vector2.AXIS_Y if _split.vertical else Vector2.AXIS_X
	var least := Vector2.ZERO
	least[axis] = DETAILS_LEAST_PX[axis]
	_details_scroll.custom_minimum_size = least
	var wanted := _details_px[axis] if _details_px[axis] > 0.0 else DETAILS_PX[axis]
	_split.split_offset = -roundi(maxf(wanted, DETAILS_LEAST_PX[axis]))  # from the far edge, since only the rows expand


## Keeps where the user let the divider go.
func _on_divider_released() -> void:
	var axis := Vector2.AXIS_Y if _split.vertical else Vector2.AXIS_X
	_details_px[axis] = _details_scroll.size[axis]
	_show_selected()
	details_resized.emit(_details_px)


## The whole text of an issue: the sentence, then the element of the drainage or the cable, the object, the stations and the
## value against the limit, then the note.
static func row_line(item: Dictionary, names: Dictionary) -> String:
	var design := ChecksSession.issue_design(item)
	var parts := PackedStringArray()
	var object_name := String(names.get(design, ""))
	for part: String in [ChecksSession.element_name(item), object_name if not object_name.is_empty() else design.left(ChecksSession.HASH_DIGITS)]:
		if not part.is_empty():
			parts.append(part)
	var stations := ChecksSession.range_text(item)
	if not stations.is_empty():
		parts.append(stations)
	var value := ChecksSession.value_text(item)
	if not value.is_empty():
		parts.append(value)
	var line := ChecksSession.sentence(item)
	if not parts.is_empty():
		line += "\n" + " · ".join(parts)
	var source := source_line(item)
	if not source.is_empty():
		line += "\n" + source
	var note := String(item.get("note", ""))
	if bool(item.get("accepted", false)):
		line += "\n" + (TranslationServer.translate("Accepted: %s") % note if not note.is_empty() else TranslationServer.translate("Accepted"))
	elif not note.is_empty():
		line += "\n" + TranslationServer.translate("Note: %s") % note
	return line


## The source line of an issue (T-266): the pack entry it compares against and that entry's source, or "typical value" for a
## value no cited source gives; one line, cut with an ellipsis past `SOURCE_LINE_CHARS`. Empty for an issue of no pack limit.
static func source_line(item: Dictionary) -> String:
	var rule := String(item.get("rule", ""))
	if rule.is_empty():
		return ""
	var parts := PackedStringArray([rule])
	var source := _source_of(item)
	if not source.is_empty():
		parts.append(source)
	return elided(" · ".join(parts), SOURCE_LINE_CHARS)


## The whole source of an issue for its tooltip: the rule, the reference (or "typical value") and the entry's note.
static func source_tooltip(item: Dictionary) -> String:
	var rule := String(item.get("rule", ""))
	if rule.is_empty():
		return ""
	var lines := PackedStringArray([TranslationServer.translate("Rule: %s") % rule])
	var source := _source_of(item)
	if not source.is_empty():
		lines.append(TranslationServer.translate("Source: %s") % source)
	var note := String(item.get("source_note", ""))
	if not note.is_empty():
		lines.append(note)
	return "\n".join(lines)


## A row's tooltip and the details of a selected issue: the severity and the issue's text, with the whole source in place of the cut line.
static func row_tooltip(item: Dictionary, names: Dictionary) -> String:
	var severity := String(item.get("severity", ChecksSession.ERROR))
	var shown := row_line(item, names)
	var cut := source_line(item)
	if not cut.is_empty():
		shown = shown.replace("\n" + cut, "\n" + source_tooltip(item))
	return TranslationServer.translate("%s: %s") % [ChecksSession.severity_title(severity), shown]


## `text` cut to `limit` characters, its end an ellipsis.
static func elided(text: String, limit: int) -> String:
	if text.length() <= limit:
		return text
	return text.left(limit - ELLIPSIS.length()).strip_edges() + ELLIPSIS


static func _source_of(item: Dictionary) -> String:
	if bool(item.get("typical", false)):
		return TranslationServer.translate("typical value")
	return String(item.get("source", ""))


## The manual's sign of a severity in its colour on `on`: an octagon for an error, a triangle for a warning, which keeps its outline once it is
## accepted. News has no sign of its own, so it is a disc.
static func severity_icon(severity: String, on: Control = null, accepted := false) -> Texture2D:
	if accepted:
		return CoypuLook.painted_sign(&"accepted", CoypuLook.of(on, &"ink_soft"))
	if severity != ChecksSession.INFO:
		var state := &"warning" if severity == ChecksSession.WARNING else &"error"
		return CoypuLook.painted_sign(state, CoypuLook.of(on, state))
	var colour := CoypuLook.of(on, &"accent")
	var key := colour.to_html()
	if not _icons.has(key):
		var image := Image.create(ICON_PX, ICON_PX, false, Image.FORMAT_RGBA8)
		var centre := Vector2(ICON_PX, ICON_PX) * 0.5
		for y in ICON_PX:
			for x in ICON_PX:
				var inside := Vector2(x + 0.5, y + 0.5).distance_to(centre) <= ICON_PX * 0.5 - 2.0
				image.set_pixel(x, y, colour if inside else Color(0.0, 0.0, 0.0, 0.0))
		_icons[key] = ImageTexture.create_from_image(image)
	return _icons[key]


func _notification(what: int) -> void:
	if what != NOTIFICATION_THEME_CHANGED or _checks == null or _tree == null or _tree.get_root() == null:
		return
	for row in _tree.get_root().get_children():
		var item := _checks.issue(String(row.get_metadata(0)))
		var accepted := bool(item.get("accepted", false))
		row.set_icon(0, severity_icon(String(item.get("severity", ChecksSession.ERROR)), self, accepted))
		if accepted:
			for column in [0, COLUMN_PLACE]:
				row.set_custom_color(column, ThemeText.colour(self, ThemeText.MUTED))


func _refresh_header() -> void:
	if _checks == null:
		return
	var packs := PackedStringArray()
	for pack: Dictionary in _checks.pack_summary():
		packs.append(tr("%s (%s)") % [String(pack.get("name", "")), ChecksSession.short_hash(String(pack.get("hash", "")))])
	var parts := PackedStringArray()
	if not packs.is_empty():
		parts.append(", ".join(packs))
	if _checks.has_result():
		parts.append(tr("revision %s") % Fmt.count(_checks.revision()))
	# With no pack and no result the no-pack box says it all; the header does not repeat it.
	_header.text = " · ".join(parts)
	var state := ""
	var kind := StateNote.EMPTY
	if _checks.is_running():
		kind = StateNote.WORKING
		var progress := _checks.progress()
		state = tr("Checking… %s of %s") % [Fmt.count(progress.x), Fmt.count(progress.y)] if progress.y >= 0 else tr("Checking…")
	elif _checks.last_error() == Backend.CANCELLED_CODE:
		state = tr("The run was cancelled; the previous result stays.")
	if not _checks.is_running() and _checks.has_result() and _checks.is_stale():
		kind = StateNote.OUTDATED
		state = (state + " " if not state.is_empty() else "") + tr("Out of date. The project has changed.")
	_state.say(kind, state)
	_again.visible = kind == StateNote.OUTDATED and _checks.has_active_pack()
	StateNote.fade(_tree, kind == StateNote.OUTDATED)
	var counts := _checks.open_counts()
	_header.tooltip_text = "\n".join(PackedStringArray([_header.text, tr("Open issues: %s") % ChecksSession.counts_text(counts)])).strip_edges()


func _refresh_footer() -> void:
	var missing := _checks.not_checked()
	_footer_toggle.visible = not missing.is_empty() and _checks.has_active_pack()
	_fit_footer_toggle()
	_footer_toggle.tooltip_text = tr("The checks the pack sets no limit for: they did not run, so they did not pass") + "\n" \
			+ tr("Not checked: %s") % Fmt.count(missing.size())
	var lines := PackedStringArray()
	var no_pack := {}  # T-297: a mode without a pack is one line, not one for each of its checks
	for entry: Dictionary in missing:
		if String(entry.get("reason", "")) == "no_pack":
			var mode := String(entry.get("mode", ""))
			no_pack[mode] = int(no_pack.get(mode, 0)) + 1
		else:
			lines.append(_footer_entry(entry))
	for mode: String in no_pack:
		lines.append(tr("%s: no rule pack is active for this mode (checks not run: %s)") % [ChecksSession.mode_title(mode), Fmt.count(int(no_pack[mode]))])
	_footer.text = "\n".join(lines)
	_footer.visible = _footer_open and _footer_toggle.visible


## The toggle's words where they fit beside "Go to" and "Accept…", else its arrow and the number of checks (T-315): the tooltip says both.
func _fit_footer_toggle() -> void:
	var words := tr("▾ Not checked") if _footer_open else tr("▸ Not checked")
	var margins := _footer_toggle.get_theme_stylebox(&"normal").get_minimum_size().x
	var needed := _footer_toggle.get_theme_font(&"font").get_string_size(words, HORIZONTAL_ALIGNMENT_LEFT, -1.0,
			_footer_toggle.get_theme_font_size(&"font_size")).x + margins
	var room := size.x - 2.0 * _actions.get_theme_constant(&"separation")
	for button: Button in [_go, _accept]:
		room -= button.get_combined_minimum_size().x
	var fits := not _go.visible or needed <= room
	_footer_toggle.text = words if fits else words.left(2) + Fmt.count(_checks.not_checked().size())


## One not-checked entry as the footer says it. T-261: a check without a corridor build names the designs the entry names.
func _footer_entry(entry: Dictionary) -> String:
	var title := ChecksSession.check_title(String(entry.get("check", "")))
	var reason := String(entry.get("reason", ""))
	var objects: Array = entry.get("objects", []) if entry.get("objects") is Array else []
	if not objects.is_empty() and ["corridor_not_built", "corridor_stale"].has(reason):
		var names := PackedStringArray()
		for object_id: Variant in objects:
			names.append(ChecksSession.object_name(String(object_id)))
		var text := tr("%s: the corridor of %s is out of date") if reason == "corridor_stale" else tr("%s: no corridor of %s is built yet")
		return text % [title, ", ".join(names)]
	return _footer_line(reason) % title


## One reason a check did not run, as the footer says it, with `%s` for the check's title.
func _footer_line(reason: String) -> String:
	match reason:
		"junction_geometry":
			return tr("%s: a junction's legs, whose geometry is the family's")
		"corridor_not_built":
			return tr("%s: no corridor of the design is built yet")
		"corridor_stale":
			return tr("%s: the corridor is out of date; build it again")
		"no_terrain":
			return tr("%s: a terrain of the project is not available; see Data sources")
		"no_parameters":
			return tr("%s: a section has no parameters for this check")
	return tr("%s: the pack sets no limit")


func _design_mode_count() -> int:
	var modes := {}
	for mode: Variant in ChecksSession.design_modes().values():
		modes[mode] = true
	return modes.size()


## T-301: each mode of the project's designs that no active pack serves, first in the list, with the bundled packs that would serve it.
func _fill_unserved(modes: Array[String]) -> void:
	for child: Node in _unserved.get_children():
		child.queue_free()
		_unserved.remove_child(child)
	for mode in modes:
		var line := Label.new()
		line.text = tr("Not checked: no active rule pack for %s") % ChecksSession.mode_title(mode)
		line.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		line.custom_minimum_size.x = 200.0
		line.theme_type_variation = ThemeText.WARNING
		_unserved.add_child(line)
		for pack: Dictionary in _checks.bundled_packs(mode):
			var button := Button.new()
			button.text = tr("Use %s") % String(pack.get("name", ""))
			button.tooltip_text = button.text + "\n" + String(pack.get("description", ""))
			button.alignment = HORIZONTAL_ALIGNMENT_LEFT
			button.clip_text = true
			button.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
			button.pressed.connect(func() -> void: _use_pack(mode, String(pack.get("hash", ""))))
			_unserved.add_child(button)
	_unserved.visible = not modes.is_empty()


func _fill_examples() -> void:
	for child: Node in _examples.get_children():
		child.queue_free()
		_examples.remove_child(child)
	for pack: Dictionary in _checks.example_packs():
		var button := Button.new()
		button.text = tr("Use %s") % String(pack.get("name", ""))
		button.tooltip_text = String(pack.get("description", ""))
		button.alignment = HORIZONTAL_ALIGNMENT_LEFT
		button.pressed.connect(_on_example_pressed.bind(pack))
		_examples.add_child(button)


func _fill_filters() -> void:
	var modes: Array[String] = []
	var objects := {}
	for item: Dictionary in _checks.issues():
		if not ChecksSession.issue_design(item).is_empty():
			objects[ChecksSession.issue_design(item)] = true
	var design_modes := ChecksSession.design_modes()
	for id: Variant in objects.keys():
		var mode := String(design_modes.get(id, ""))
		if not mode.is_empty() and not modes.has(mode):
			modes.append(mode)
	_fill_choice(_mode_filter, tr("All modes"), modes.map(func(mode: String) -> Array: return [mode, ChecksSession.mode_title(mode)]), "mode")
	_fill_choice(_family_filter, tr("All families"), ChecksSession.FAMILIES.map(
		func(family: String) -> Array: return [family, ChecksSession.family_title(family)]), "family")
	_fill_choice(_severity_filter, tr("All severities"), ChecksSession.SEVERITIES.map(
		func(severity: String) -> Array: return [severity, ChecksSession.severity_title(severity)]), "severity")
	var object_entries: Array = []
	var chosen := String(_filters["object"])
	if not chosen.is_empty():
		objects[chosen] = true  # an object of an issue, not its design: the Layers panel asks for one (T-349)
	for id: Variant in objects.keys():
		object_entries.append([String(id), ChecksSession.object_name(String(id))])
	object_entries.sort_custom(func(a: Array, b: Array) -> bool: return String(a[1]).naturalnocasecmp_to(String(b[1])) < 0)
	_fill_choice(_object_filter, tr("All objects"), object_entries, "object")


func _fill_choice(choice: OptionButton, any_text: String, entries: Array, kind: String) -> void:
	choice.clear()
	choice.add_item(any_text)
	choice.set_item_metadata(0, ANY)
	var wanted := String(_filters[kind])
	var selected := 0
	for entry: Array in entries:
		choice.add_item(String(entry[1]))
		choice.set_item_metadata(choice.item_count - 1, String(entry[0]))
		if String(entry[0]) == wanted:
			selected = choice.item_count - 1
	choice.select(selected)


func _sync_actions() -> void:
	var item := selected_issue()
	_go.disabled = item.is_empty()
	_accept.disabled = item.is_empty()
	_details.text = tr("Select an issue to see its details.") if item.is_empty() else row_tooltip(item, ChecksSession.object_names())
	_accept.text = tr("Reopen…") if bool(item.get("accepted", false)) else tr("Accept…")


# --- building ----------------------------------------------------------------------------------------------------------

func _build() -> void:
	var top := HBoxContainer.new()
	top.name = "Top"
	add_child(top)
	_header = Label.new()
	_header.name = "Header"
	_header.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_header.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_header.clip_text = true
	_header.mouse_filter = Control.MOUSE_FILTER_PASS
	top.add_child(_header)
	_filter_toggle = Button.new()
	_filter_toggle.name = "FilterToggle"
	_filter_toggle.toggle_mode = true
	_filter_toggle.focus_mode = Control.FOCUS_NONE
	_filter_toggle.tooltip_text = tr("Show the filters: mode, family of checks, severity and object")
	_filter_toggle.toggled.connect(func(on: bool) -> void:
		_filters_open = on
		_show_filters())
	top.add_child(_filter_toggle)
	_close = Button.new()
	_close.name = "Close"
	_close.text = "×"
	_close.flat = true
	_close.focus_mode = Control.FOCUS_NONE
	_close.tooltip_text = tr("Close the issue list")
	_close.pressed.connect(close_requested.emit)
	top.add_child(_close)
	_state = StateNote.new()
	_state.name = "State"
	_again.name = "Again"
	_again.text = tr("Run checks")
	_again.pressed.connect(func() -> void: _checks.run_and_tell())
	_state.add_action(_again)
	_state.visible = false
	add_child(_state)

	_unserved = VBoxContainer.new()
	_unserved.name = "Unserved"
	add_child(_unserved)
	_no_pack = VBoxContainer.new()
	_no_pack.name = "NoPack"
	add_child(_no_pack)
	var title := Label.new()
	title.text = tr("No rule pack is active")
	_no_pack.add_child(title)
	var explain := Label.new()
	explain.text = tr("Nothing is checked until a rule pack is active. The packs below are examples with made-up values, for trying the checks; the project's own rule pack governs. Import it with \"Import rule pack…\" in the menu Rules on the Review tab.")
	explain.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	explain.custom_minimum_size.x = 200.0
	_no_pack.add_child(explain)
	_examples = VBoxContainer.new()
	_examples.name = "Examples"
	_no_pack.add_child(_examples)

	# Two columns that share the list's width, so a narrow list still shows each filter's choice.
	_filter_row = GridContainer.new()
	_filter_row.name = "Filters"
	_filter_row.columns = 2
	add_child(_filter_row)
	_mode_filter = _filter_choice("ModeFilter", "mode", tr("Show the issues of one mode"))
	_family_filter = _filter_choice("FamilyFilter", "family", tr("Show the issues of one family of checks"))
	_severity_filter = _filter_choice("SeverityFilter", "severity", tr("Show the issues of one severity"))
	_object_filter = _filter_choice("ObjectFilter", "object", tr("Show the issues of one object"))

	_empty = StateNote.new()
	_empty.name = "Empty"
	_empty.custom_minimum_size.x = 200.0
	_empty.visible = false
	add_child(_empty)

	_split = SplitContainer.new()
	_split.name = "Split"
	_split.vertical = true
	_split.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_split.drag_ended.connect(_on_divider_released)
	add_child(_split)
	_tree = Tree.new()
	_tree.name = "Issues"
	_tree.hide_root = true
	_tree.columns = 2
	_tree.set_column_expand(COLUMN_PLACE, false)
	_tree.set_column_clip_content(COLUMN_SENTENCE, true)
	_tree.select_mode = Tree.SELECT_ROW
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_tree.custom_minimum_size.y = ROWS_LEAST_PX
	_tree.focus_mode = Control.FOCUS_ALL
	# The arrows move between rows and never take the keys out of the list: its neighbours are itself, as the view's are (T-162).
	for side: String in ["left", "right", "top", "bottom"]:
		_tree.set("focus_neighbor_" + side, NodePath("."))
	_tree.item_activated.connect(go_to_selected)
	_tree.resized.connect(_show_selected)
	_tree.item_selected.connect(_on_row_selected)
	_split.add_child(_tree)
	_details_scroll = ScrollContainer.new()
	_details_scroll.name = "Details"
	_details_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_split.add_child(_details_scroll)
	_details = Label.new()
	_details.name = "Text"
	_details.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_details.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_details_scroll.add_child(_details)
	resized.connect(_place_divider)
	_place_divider()

	_actions = HBoxContainer.new()
	_actions.name = "Actions"
	add_child(_actions)
	resized.connect(func() -> void: if _checks != null: _fit_footer_toggle())
	_go = Button.new()
	_go.name = "Go"
	_go.text = tr("Go to")
	_go.tooltip_text = tr("Select the issue's object and show its stations (Enter)")
	_go.pressed.connect(go_to_selected)
	_actions.add_child(_go)
	_accept = Button.new()
	_accept.name = "Accept"
	_accept.text = tr("Accept…")
	_accept.tooltip_text = tr("Accept the issue with a note, or reopen it; the note is kept with the project and can be undone")
	_accept.pressed.connect(open_note)
	_actions.add_child(_accept)

	_footer_toggle = Button.new()
	_footer_toggle.name = "NotCheckedToggle"
	_footer_toggle.flat = true
	_footer_toggle.alignment = HORIZONTAL_ALIGNMENT_LEFT
	_footer_toggle.pressed.connect(_on_footer_toggled)
	_footer_toggle.visible = false
	_footer_toggle.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_footer_toggle.clip_text = true
	_actions.add_child(_footer_toggle)
	_footer = Label.new()
	_footer.name = "NotChecked"
	_footer.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_footer.visible = false
	add_child(_footer)

	_note_dialog = ConfirmationDialog.new()
	_note_dialog.name = "NoteDialog"
	_note_dialog.title = tr("Accept the issue")
	var box := VBoxContainer.new()
	var prompt := Label.new()
	prompt.text = tr("Note (why the issue is accepted):")
	box.add_child(prompt)
	_note_field = LineEdit.new()
	_note_field.name = "Note"
	_note_field.max_length = NOTE_MAX_CHARS
	box.add_child(_note_field)
	_note_dialog.add_child(box)
	_note_dialog.register_text_enter(_note_field)
	_note_dialog.confirmed.connect(confirm_note)
	add_child(_note_dialog)


func _filter_choice(node_name: String, kind: String, tip: String) -> OptionButton:
	var choice := OptionButton.new()
	choice.name = node_name
	choice.focus_mode = Control.FOCUS_NONE
	choice.tooltip_text = tip
	choice.fit_to_longest_item = false
	choice.clip_text = true
	choice.custom_minimum_size.x = 96.0
	choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	choice.item_selected.connect(func(index: int) -> void: set_filter(kind, String(choice.get_item_metadata(index))))
	_filter_row.add_child(choice)
	return choice


func _on_row_selected() -> void:
	_sync_actions()
	_show_selected()


func _on_footer_toggled() -> void:
	_footer_open = not _footer_open
	_refresh_footer()


func _on_example_pressed(pack: Dictionary) -> void:
	var modes: Array = pack.get("modes", [])
	var mode := ChecksSession.selected_mode()
	if not modes.has(mode) and not modes.is_empty():
		mode = String(modes[0])
	await _use_pack(mode, String(pack.get("hash", "")))


## Coroutine. Makes the pack `digest` the active one of `mode`.
func _use_pack(mode: String, digest: String) -> void:
	var envelope := await _checks.set_active_pack(mode, digest)
	if envelope != null and envelope.type != "res":
		var error := envelope.error
		EventBus.status_message.emit(Messages.of_error(error))

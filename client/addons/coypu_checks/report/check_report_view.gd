class_name CheckReportView
extends VBoxContainer
## The check report in the checks dock (T-293, ADR 0030 §6): the second view beside the issue list. One line per rule of the active
## packs, whether it passed, gave issues or could not be checked, from `checks.report`: its limit, the worst value measured and the
## number of issues. A check with several rules is a heading over them; a check with one is that rule's line. The totals stand on top,
## the filters choose a result and a pack, a column's title sorts by it, and the text under the table gives the selected rule's place,
## result and source in full.
##
## A click on a rule (or Enter) goes to where its worst value is, as "Go to" does in the issue list. When the run is older than the
## design the view says so and offers to run the checks. Nothing here compares a value with a limit: every row is the backend's.

## The report or the issue list was shown: the panel's height follows it.
signal shown_changed()

const COLUMN_RULE := 0
const COLUMN_LIMIT := 1
const COLUMN_VALUE := 2
const COLUMN_ISSUES := 3
const COLUMNS := 4
const PASSED := "passed"
const ISSUE := "issue"
const NOT_CHECKED := "not_checked"
const RESULTS: Array[String] = [ISSUE, PASSED, NOT_CHECKED]
const SLOPES: Array[String] = ["cut_slope.max", "fill_slope.max"]
const GAUGES_PREFIX := "gauges."
const LIMIT_WIDTH := 58
const ISSUES_WIDTH := 46
const ITEM_MARGIN_PX := 6
const SCROLL_PASSES := 4
const DETAIL_HEIGHT := 66.0
const ICON_PX := 12
const ANY := ""

var _checks: ChecksSession
var _request := Callable()
var _report := {}
var _generation := 0
var _filters := {"result": ANY, "pack": ANY}
var _sort_column := -1
var _descending := false
var _totals := Label.new()
var _stale_row := HBoxContainer.new()
var _stale := Label.new()
var _run := Button.new()
var _filter_row := HBoxContainer.new()
var _result_filter := OptionButton.new()
var _pack_filter := OptionButton.new()
var _tree := Tree.new()
var _empty := Label.new()
var _detail := Label.new()
var _export := Button.new()
var _dialog := CheckReportExportDialog.new()
var _tabs := HBoxContainer.new()
var _list_tab := Button.new()
var _report_tab := Button.new()
var _close := Button.new()
var _list: IssueList
static var _icons := {}


func _init() -> void:
	name = "CheckReport"
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 4)
	_build()


## Adds the report beside `list` in the body of the checks panel: two tabs over them, with the issue list shown first. Returns it.
static func beside(list: IssueList, checks: ChecksSession) -> CheckReportView:
	var view := CheckReportView.new()
	var body := list.get_parent()
	view._list = list
	body.add_child(view._tabs)
	body.move_child(view._tabs, list.get_index())
	body.add_child(view)
	view.visible = false
	view.setup(checks)
	return view


## Binds the view to `checks`: the report is read again when a run finishes and when the view is shown.
func setup(checks: ChecksSession) -> void:
	_checks = checks
	_dialog.setup(self)
	checks.changed.connect(_on_checks_changed)
	checks.run_changed.connect(_refresh_state)
	refresh()


## Test seam: the Callable `(method, params) -> IpcEnvelope` the view's requests go through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override


## Coroutine. Sends one of the report's requests.
func send(method: String, params: Dictionary, timeout_sec: float = Backend.REQUEST_TIMEOUT_SEC) -> IpcEnvelope:
	if _request.is_valid():
		return await _request.call(method, params)
	return await Backend.request(method, params, timeout_sec)


# --- what it shows ------------------------------------------------------------------------------------------------------

func tree() -> Tree:
	return _tree


func totals_text() -> String:
	return _totals.text


## What the view says of an old result, or "" while the result is the design's.
func stale_text() -> String:
	return _stale.text if _stale_row.visible else ""


func run_button() -> Button:
	return _run


func export_button() -> Button:
	return _export


func export_dialog() -> CheckReportExportDialog:
	return _dialog


func detail_text() -> String:
	return _detail.text


func empty_text() -> String:
	return _empty.text if _empty.visible else ""


func result_filter() -> OptionButton:
	return _result_filter


func pack_filter() -> OptionButton:
	return _pack_filter


func report_tab() -> Button:
	return _report_tab


func list_tab() -> Button:
	return _list_tab


func close_button() -> Button:
	return _close


## The windows the view opens: the shell counts them as open dialogs.
func windows() -> Array[Window]:
	var found: Array[Window] = [_result_filter.get_popup(), _pack_filter.get_popup()]
	found.append_array(_dialog.windows())
	return found


## Shows the report (or the issue list) in the panel.
func show_report(on: bool) -> void:
	visible = on
	if _list != null:
		_list.visible = not on
	_report_tab.set_pressed_no_signal(on)
	_list_tab.set_pressed_no_signal(not on)
	_close.visible = on  # the issue list has its own
	shown_changed.emit()
	if on:
		fetch()


## The rows the filters keep, in the report's order.
func shown_rows() -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var names := _pack_names()
	for row: Variant in _report.get("rows", []):
		if not row is Dictionary:
			continue
		if _filters["result"] != ANY and String(row.get("result", "")) != _filters["result"]:
			continue
		if _filters["pack"] != ANY and String(names.get(row.get("mode", ""), "")) != _filters["pack"]:
			continue
		found.append(row)
	return found


## Coroutine. Reads the newest report. A reply older than one asked for since is dropped.
func fetch() -> void:
	_generation += 1
	var generation := _generation
	var envelope := await send("checks.report", {})
	if generation != _generation or envelope == null or envelope.type != "res":
		return
	_report = envelope.result
	refresh()


## The filters: `result` and `pack` (a pack's name), each "" for any.
func set_filter(kind: String, value: String) -> void:
	_filters[kind] = value
	refresh()


## Sorts by `column`; the same column again turns the order round, and a third time gives the report's own order back.
func sort_by(column: int) -> void:
	if _sort_column != column:
		_sort_column = column
		_descending = column != COLUMN_RULE
	elif _descending == (column != COLUMN_RULE):
		_descending = not _descending
	else:
		_sort_column = -1
	refresh()


## Goes to the place of the selected rule's worst value. A rule with no place goes nowhere.
func go_to_selected() -> void:
	var row := selected_row()
	if row.is_empty() or _checks == null:
		return
	var target := place_of(row)
	if not target.is_empty():
		_checks.request_go(target)


func selected_row() -> Dictionary:
	var item := _tree.get_selected()
	if item == null or not item.get_metadata(COLUMN_RULE) is Dictionary:
		return {}
	return item.get_metadata(COLUMN_RULE)


## What the composition root goes to for `row`: its issue when the issue list has it, else its stations on its design. Empty for a rule
## with no place.
func place_of(row: Dictionary) -> Dictionary:
	var held := _checks.issue(String(row.get("issue_id", ""))) if _checks != null and not String(row.get("issue_id", "")).is_empty() else {}
	if not held.is_empty():
		return held
	var design := String(row.get("design_id", ""))
	if design.is_empty() or row.get("s_from") == null:
		return {}
	return {"check": String(row.get("check", "")), "objects": [design], "args": {"design": design}, "s_from": row["s_from"],
		"s_to": row.get("s_to") if row.get("s_to") != null else row["s_from"]}


# --- the words of a row -------------------------------------------------------------------------------------------------

static func result_title(result: String) -> String:
	match result:
		ISSUE:
			return TranslationServer.translate("With issues")
		PASSED:
			return TranslationServer.translate("Passed")
	return TranslationServer.translate("Not checked")


## Why a rule was not checked.
static func reason_text(reason: String, missing := "") -> String:
	match reason:
		"no_limit":
			return TranslationServer.translate("the pack has no limit %s") % missing if not missing.is_empty() else TranslationServer.translate("the pack sets no limit")
		"corridor_not_built":
			return TranslationServer.translate("the corridor is not built")
		"corridor_stale":
			return TranslationServer.translate("the corridor is out of date")
		"no_terrain":
			return TranslationServer.translate("a terrain of the project is not available")
		"no_parameters":
			return TranslationServer.translate("a section has no parameters for this check")
		"junction_geometry":
			return TranslationServer.translate("set by the junction's own geometry")
		"other_speed":
			return TranslationServer.translate("no alignment has this speed or category")
		"nothing":
			return TranslationServer.translate("nothing in the project to check")
	return reason


## The limit or the value of a row with its unit; a slope as 1:n.
static func quantity_text(row: Dictionary, value: Variant) -> String:
	if value == null:
		return "–"
	var number := float(value)
	if SLOPES.has(String(row.get("limit_name", ""))) and number > 0.0:
		return "1:%s" % Fmt.number(1.0 / number, 2)
	var unit := String(row.get("unit", ""))
	var shown := Fmt.number(number, -1 if value == row.get("limit") else ChecksSession.value_decimals(String(row.get("check", "")), unit))
	return shown + unit if unit.is_empty() or unit == BuildingChecks.ANGLE_UNIT else "%s %s" % [shown, unit]


## What a pack entry applies to: a speed band, a track category, or the day it is in force from. "" for a common entry.
static func applies_text(row: Dictionary) -> String:
	var parts := PackedStringArray()
	if row.get("v_max_kmh") != null:
		parts.append(TranslationServer.translate("up to %s km/h") % Fmt.number(float(row["v_max_kmh"]), 0))
	match String(row.get("category", "")):
		"":
			pass
		"main":
			parts.append(TranslationServer.translate("main line"))
		"regional":
			parts.append(TranslationServer.translate("regional line"))
		"siding":
			parts.append(TranslationServer.translate("siding"))
		"tram":
			parts.append(TranslationServer.translate("tram track"))
		var other:
			parts.append(other)
	if not String(row.get("valid_from", "")).is_empty():
		parts.append(TranslationServer.translate("from %s") % String(row["valid_from"]))
	return ", ".join(parts)


## The parameter of the pack: the limit's name, or the outline of the gauge check.
static func parameter_text(row: Dictionary) -> String:
	var rule := String(row.get("rule", ""))
	return rule if rule.begins_with(GAUGES_PREFIX) else LimitNames.title(String(row.get("limit_name", "")))


static func source_text(row: Dictionary) -> String:
	var parts := PackedStringArray()
	if not String(row.get("source", "")).is_empty():
		parts.append(String(row["source"]))
	if bool(row.get("typical", false)):
		parts.append(TranslationServer.translate("typical value"))
	return " · ".join(parts)


## The text under the table for `row`: its result or why it was not checked, its place, its pack's entry and the source.
static func detail_of(row: Dictionary, pack: String) -> String:
	var lines := PackedStringArray()
	var first := PackedStringArray([result_title(String(row.get("result", "")))])
	if not String(row.get("reason", "")).is_empty():
		first.append(reason_text(String(row["reason"]), String(row.get("missing", ""))))
	if row.get("s_from") != null:
		first.append(String(row.get("design_name", "")))
		first.append(ChecksSession.range_text(row))
	lines.append(" · ".join(first))
	var left: Array = row.get("left_out", []) if row.get("left_out") is Array else []
	if not left.is_empty() and String(row.get("result", "")) != NOT_CHECKED:
		var names := left.map(func(id: Variant) -> String: return ChecksSession.object_name(String(id)))
		lines.append(TranslationServer.translate("Not checked for %s: %s") % [", ".join(PackedStringArray(names)), reason_text(String(row.get("left_out_reason", "")))])
	var entry := PackedStringArray()
	for part: String in [pack, parameter_text(row), applies_text(row)]:
		if not part.is_empty():
			entry.append(part)
	if not entry.is_empty():
		lines.append(" · ".join(entry))
	var source := source_text(row)
	if not source.is_empty():
		lines.append(TranslationServer.translate("Source: %s") % source)
	if not String(row.get("source_note", "")).is_empty():
		lines.append(String(row["source_note"]))
	return "\n".join(lines)


## The icon of a row's result, told apart by its shape as well as its colour: a tick, the severity's disc, or a dash.
static func result_icon(row: Dictionary, on: Control = null) -> Texture2D:
	var result := String(row.get("result", ""))
	if result == ISSUE:
		return IssueList.severity_icon(String(row.get("severity", ChecksSession.ERROR)))
	var colour := CoypuLook.of(on, &"ok" if result == PASSED else &"ink_soft")
	var key := result + colour.to_html()
	if _icons.has(key):
		return _icons[key]
	var image := Image.create(ICON_PX, ICON_PX, false, Image.FORMAT_RGBA8)
	var strokes: Array[Vector2] = [Vector2(1.5, 6.5), Vector2(4.5, 9.5), Vector2(4.5, 9.5), Vector2(10.5, 2.5)]
	if result != PASSED:
		strokes = [Vector2(2.0, 6.0), Vector2(10.0, 6.0)]
	for y in ICON_PX:
		for x in ICON_PX:
			var at := Vector2(x + 0.5, y + 0.5)
			var distance := INF
			for index in range(0, strokes.size(), 2):
				distance = minf(distance, at.distance_to(Geometry2D.get_closest_point_to_segment(at, strokes[index], strokes[index + 1])))
			image.set_pixel(x, y, Color(colour, clampf(1.6 - distance, 0.0, 1.0)))
	_icons[key] = ImageTexture.create_from_image(image)
	return _icons[key]


# --- the table ----------------------------------------------------------------------------------------------------------

func refresh() -> void:
	if _checks == null:
		return
	_refresh_state()
	_fill_filters()
	var selected := _key_of(selected_row())
	_tree.clear()
	var root := _tree.create_item()
	for column in COLUMNS:
		_tree.set_column_title(column, _column_title(column))
	for group: Array in _groups():
		var parent := root
		if group.size() > 1:
			parent = _tree.create_item(root)
			parent.set_text(COLUMN_RULE, ChecksSession.check_title(String(group[0].get("check", ""))))
			parent.set_icon(COLUMN_RULE, result_icon(_worst_of(group), self))
			parent.set_metadata(COLUMN_RULE, null)
			var issues := 0
			for row: Dictionary in group:
				issues += int(row.get("issues", 0))
			parent.set_text(COLUMN_ISSUES, Fmt.count(issues) if issues > 0 else "")
			parent.set_text_alignment(COLUMN_ISSUES, HORIZONTAL_ALIGNMENT_RIGHT)
		for row: Dictionary in group:
			_fill_row(_tree.create_item(parent), row, group.size() > 1, selected)
	_tree.visible = root.get_child_count() > 0
	_filter_row.visible = _has_run()
	_empty.text = _empty_sentence() if not _tree.visible else ""
	_empty.visible = not _empty.text.is_empty()
	_refresh_detail()
	_show_selected.call_deferred()


## A row's colour is copied into the item, so it is read again when the style changes.
func _notification(what: int) -> void:
	if what != NOTIFICATION_THEME_CHANGED or _tree == null or _tree.get_root() == null:
		return
	for parent in _tree.get_root().get_children():
		var rows: Array[TreeItem] = [parent]
		rows.append_array(parent.get_children())
		for item in rows:
			var row: Variant = item.get_metadata(COLUMN_RULE)
			if row is Dictionary:
				item.set_icon(COLUMN_RULE, result_icon(row, self))
			elif item == parent and parent.get_child_count() > 0:
				item.set_icon(COLUMN_RULE, result_icon(_worst_of(parent.get_children().map(
						func(inner: TreeItem) -> Dictionary: return inner.get_metadata(COLUMN_RULE))), self))
			if row is Dictionary and String((row as Dictionary).get("result", "")) == NOT_CHECKED:
				for column in COLUMNS:
					item.set_custom_color(column, ThemeText.colour(self, ThemeText.MUTED))


## Coroutine. Brings the selected rule into sight. A wrapped row has its height only once it was drawn, so the scroll is
## made again until the rows above have theirs.
func _show_selected() -> void:
	for _pass in SCROLL_PASSES:
		if not is_inside_tree():
			return
		await get_tree().process_frame
		var item := _tree.get_selected() if is_instance_valid(_tree) else null
		if item == null:
			return
		_tree.scroll_to_item(item, true)


func _fill_row(item: TreeItem, row: Dictionary, inside: bool, selected: String) -> void:
	var title := ChecksSession.check_title(String(row.get("check", "")))
	if inside:
		var applies := applies_text(row)
		title = parameter_text(row) + ("" if applies.is_empty() else " (%s)" % applies)
		if title.is_empty():
			title = ChecksSession.mode_title(String(row.get("mode", "")))
	item.set_text(COLUMN_RULE, title)
	item.set_autowrap_mode(COLUMN_RULE, TextServer.AUTOWRAP_WORD_SMART)
	item.set_icon(COLUMN_RULE, result_icon(row, self))
	item.set_metadata(COLUMN_RULE, row)
	item.set_text(COLUMN_LIMIT, quantity_text(row, row.get("limit")))
	item.set_text(COLUMN_VALUE, quantity_text(row, row.get("value")))
	item.set_text(COLUMN_ISSUES, Fmt.count(int(row.get("issues", 0))) if int(row.get("issues", 0)) > 0 else "")
	var tip := "\n".join([ChecksSession.check_title(String(row.get("check", ""))), detail_of(row, _pack_of(row))])
	for column in COLUMNS:
		item.set_tooltip_text(column, tip)
		if column != COLUMN_RULE:
			item.set_text_alignment(column, HORIZONTAL_ALIGNMENT_RIGHT)
		if String(row.get("result", "")) == NOT_CHECKED:
			item.set_custom_color(column, ThemeText.colour(self, ThemeText.MUTED))
	if not selected.is_empty() and _key_of(row) == selected:
		item.select(COLUMN_RULE)


## The rows by check, in the report's order or sorted: the rows of a check by the column, and the checks by their first row then.
func _groups() -> Array[Array]:
	var by_check := {}
	for row: Dictionary in shown_rows():
		var check := String(row.get("check", ""))
		if not by_check.has(check):
			by_check[check] = []
		(by_check[check] as Array).append(row)
	var found: Array[Array] = []
	for check: String in by_check:
		found.append(by_check[check])
	if _sort_column < 0:
		return found
	for group: Array in found:
		_sort(group, func(row: Dictionary) -> Variant: return row)
	_sort(found, func(group: Array) -> Variant: return group[0])
	return found


## A stable sort by the chosen column; a row with no number there goes last in either order.
func _sort(list: Array, row_of: Callable) -> void:
	var keyed: Array[Array] = []
	for index in list.size():
		keyed.append([_sort_key(row_of.call(list[index])), index, list[index]])
	keyed.sort_custom(func(a: Array, b: Array) -> bool:
		if a[0] == null or b[0] == null:
			return a[1] < b[1] if a[0] == null and b[0] == null else b[0] == null
		var order := String(a[0]).naturalnocasecmp_to(String(b[0])) if a[0] is String else int(signf(float(a[0]) - float(b[0])))
		if order == 0:
			return a[1] < b[1]
		return order > 0 if _descending else order < 0)
	for index in list.size():
		list[index] = keyed[index][2]


func _sort_key(row: Dictionary) -> Variant:
	match _sort_column:
		COLUMN_RULE:
			return ChecksSession.check_title(String(row.get("check", "")))
		COLUMN_LIMIT:
			return row.get("limit")
		COLUMN_VALUE:
			return row.get("value")
	return float(row.get("issues", 0))


static func _key_of(row: Dictionary) -> String:
	if row.is_empty():
		return ""
	return "%s|%s|%s|%s" % [row.get("check", ""), row.get("mode", ""), row.get("rule", ""), row.get("limit_name", "")]


## The row whose result stands for a group: an issue, then a pass, then what was not checked.
static func _worst_of(group: Array) -> Dictionary:
	var worst: Dictionary = group[0]
	for row: Dictionary in group:
		var better: bool = RESULTS.find(String(row.get("result", ""))) < RESULTS.find(String(worst.get("result", "")))
		var graver: bool = row.get("result") == ISSUE and worst.get("result") == ISSUE \
			and ChecksSession.severity_rank(String(row.get("severity", ""))) < ChecksSession.severity_rank(String(worst.get("severity", "")))
		if better or graver:
			worst = row
	return worst


func _has_run() -> bool:
	return _report.get("revision") != null


func _empty_sentence() -> String:
	if not _has_run():
		return tr("The checks have not run yet.")
	return tr("No rule matches the filters.") if not (_report.get("rows", []) as Array).is_empty() else tr("No rule pack is active")


func _column_title(column: int) -> String:
	var title: String = [tr("Check"), tr("Limit"), tr("Worst"), tr("Issues")][column]
	if column == _sort_column:
		title += " ▾" if _descending else " ▴"
	return title


## Each mode's active pack in the run, by mode.
func _pack_names() -> Dictionary:
	var names := {}
	for pack: Variant in _report.get("packs", []):
		if pack is Dictionary:
			names[String(pack.get("mode", ""))] = String(pack.get("name", ""))
	return names


func _pack_of(row: Dictionary) -> String:
	return String(_pack_names().get(String(row.get("mode", "")), ""))


func _fill_filters() -> void:
	var results: Array = RESULTS.map(func(result: String) -> Array: return [result, result_title(result)])
	_fill_choice(_result_filter, tr("All results"), results, "result")
	var packs: Array = []
	for pack: String in _pack_names().values():
		if not packs.has([pack, pack]):
			packs.append([pack, pack])
	if _filters["pack"] != ANY and not packs.has([_filters["pack"], _filters["pack"]]):
		_filters["pack"] = ANY
	_fill_choice(_pack_filter, tr("All rule packs"), packs, "pack")


func _fill_choice(choice: OptionButton, any_text: String, entries: Array, kind: String) -> void:
	choice.clear()
	choice.add_item(any_text)
	choice.set_item_metadata(0, ANY)
	for entry: Array in entries:
		choice.add_item(String(entry[1]))
		choice.set_item_metadata(choice.item_count - 1, String(entry[0]))
		if String(entry[0]) == _filters[kind]:
			choice.select(choice.item_count - 1)


func _refresh_state() -> void:
	if _checks == null:
		return
	_totals.text = " · ".join(PackedStringArray([
		tr("Passed: %s") % Fmt.count(int(_report.get("passed", 0))), tr("With issues: %s") % Fmt.count(int(_report.get("with_issues", 0))),
		tr("Not checked: %s") % Fmt.count(int(_report.get("not_checked", 0)))]))
	_totals.visible = _has_run()
	var old := not _has_run() or bool(_report.get("stale", true)) or _checks.is_stale()
	_stale_row.visible = old or _checks.is_running()
	if _checks.is_running():
		var progress := _checks.progress()
		_stale.text = tr("Checking… %s of %s") % [Fmt.count(progress.x), Fmt.count(progress.y)] if progress.y >= 0 else tr("Checking…")
	else:
		_stale.text = tr("Older than the design") if _has_run() else tr("No results yet")
	_run.disabled = _checks.is_running()
	_export.disabled = not _has_run()


func _refresh_detail() -> void:
	var row := selected_row()
	_detail.text = detail_of(row, _pack_of(row)) if not row.is_empty() else ""
	_detail.get_parent().visible = _tree.visible


func _on_checks_changed() -> void:
	if visible:
		fetch()


func _on_title_clicked(column: int, button: int) -> void:
	if button == MOUSE_BUTTON_LEFT:
		sort_by(column)


func _on_row_pressed(_at: Vector2, button: int) -> void:
	if button == MOUSE_BUTTON_LEFT:
		go_to_selected()


func _build() -> void:
	_tabs.name = "CheckViews"
	var tabs := ButtonGroup.new()
	for entry: Array in [[_list_tab, "IssuesTab", tr("Issues"), tr("Every place where the design breaks a rule"), false],
			[_report_tab, "ReportTab", tr("Report"), tr("Every rule with its limit, its source and its result, passed ones too"), true]]:
		var tab: Button = entry[0]
		tab.name = entry[1]
		tab.text = entry[2]
		tab.tooltip_text = entry[3]
		tab.toggle_mode = true
		tab.button_group = tabs
		tab.focus_mode = Control.FOCUS_NONE
		tab.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		tab.pressed.connect(show_report.bind(entry[4]))
		_tabs.add_child(tab)
	_list_tab.set_pressed_no_signal(true)
	_close.name = "Close"
	_close.text = "×"
	_close.flat = true
	_close.focus_mode = Control.FOCUS_NONE
	_close.tooltip_text = tr("Close the check report")
	_close.visible = false
	_close.pressed.connect(func() -> void: _list.close_requested.emit())
	_tabs.add_child(_close)

	_totals.name = "Totals"
	_totals.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_totals)
	_stale_row.name = "Stale"
	add_child(_stale_row)
	_stale.name = "StaleText"
	_stale.theme_type_variation = ThemeText.WARNING
	_stale.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_stale.clip_text = true
	_stale_row.add_child(_stale)
	_run.name = "Run"
	_run.text = tr("Run checks")
	_run.focus_mode = Control.FOCUS_NONE
	_run.pressed.connect(func() -> void: _checks.run_checks())
	_stale_row.add_child(_run)

	_filter_row.name = "Filters"
	add_child(_filter_row)
	for entry: Array in [[_result_filter, "ResultFilter", "result", tr("Show the rules with one result")],
			[_pack_filter, "PackFilter", "pack", tr("Show the rules of one pack")]]:
		var choice: OptionButton = entry[0]
		choice.name = entry[1]
		choice.tooltip_text = entry[3]
		choice.focus_mode = Control.FOCUS_NONE
		choice.fit_to_longest_item = false
		choice.clip_text = true
		choice.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		choice.custom_minimum_size.x = 96.0
		choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		choice.item_selected.connect(func(index: int) -> void: set_filter(entry[2], String(choice.get_item_metadata(index))))
		_filter_row.add_child(choice)

	_empty.name = "Empty"
	_empty.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_empty.custom_minimum_size.x = 200.0
	add_child(_empty)

	_tree.name = "Rules"
	_tree.hide_root = true
	_tree.columns = COLUMNS
	_tree.add_theme_constant_override(&"item_margin", ITEM_MARGIN_PX)
	_tree.column_titles_visible = true
	_tree.select_mode = Tree.SELECT_ROW
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.custom_minimum_size.y = 90.0
	_tree.focus_mode = Control.FOCUS_ALL
	_tree.set_column_expand(COLUMN_RULE, true)
	_tree.set_column_clip_content(COLUMN_RULE, true)
	_tree.set_column_title_alignment(COLUMN_RULE, HORIZONTAL_ALIGNMENT_LEFT)
	for column: int in [COLUMN_LIMIT, COLUMN_VALUE, COLUMN_ISSUES]:
		_tree.set_column_expand(column, false)
		_tree.set_column_custom_minimum_width(column, ISSUES_WIDTH if column == COLUMN_ISSUES else LIMIT_WIDTH)
		_tree.set_column_title_alignment(column, HORIZONTAL_ALIGNMENT_RIGHT)
	for side: String in ["left", "right", "top", "bottom"]:
		_tree.set("focus_neighbor_" + side, NodePath("."))
	_tree.item_activated.connect(go_to_selected)
	_tree.item_mouse_selected.connect(_on_row_pressed)
	_tree.item_selected.connect(_refresh_detail)
	_tree.column_title_clicked.connect(_on_title_clicked)
	add_child(_tree)

	var scroll := ScrollContainer.new()
	scroll.name = "DetailScroll"
	scroll.custom_minimum_size.y = DETAIL_HEIGHT
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	add_child(scroll)
	_detail.name = "Detail"
	_detail.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_detail.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(_detail)

	_export.name = "Export"
	_export.text = tr("Export report…")
	_export.tooltip_text = tr("Write the check report as an Excel workbook or a PDF")
	_export.focus_mode = Control.FOCUS_NONE
	_export.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_export.pressed.connect(func() -> void: _dialog.open())
	add_child(_export)
	add_child(_dialog)

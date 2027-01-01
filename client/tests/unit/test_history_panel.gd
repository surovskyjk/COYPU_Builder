extends GdUnitTestSuite
## The History tab (T-182): its rows against `history.list` (the start row, the applied and the dimmed redo entries, the cursor, the
## untracked marker and its tooltip, the origin), Enter and a double-click going to a row through one `history.goto`, a refusal that
## leaves the list as it was, the "Show earlier changes" page, the refresh only while visible, the tab in the bottom dock with F6 and
## Tab, and the first page's time. The panel runs against a scripted seam ([method Session.set_design_request_override]).

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
## The History tab's first page must be drawn within this time (T-182 acceptance).
const _FIRST_PAGE_BUDGET_MS := 200.0
const _FIRST_PAGES := 10

var _replies: Dictionary = {}
var _requests: Array[Dictionary] = []
var _statuses := PackedStringArray()
var _window_size := Vector2i.ZERO


func before_test() -> void:
	_replies = {}
	_requests = []
	_statuses = PackedStringArray()
	_window_size = get_window().size
	Session.set_design_request_override(_seam)
	EventBus.status_message.connect(_record_status)


func after_test() -> void:
	EventBus.status_message.disconnect(_record_status)
	Session.set_design_request_override(Callable())
	get_window().size = _window_size


func _record_status(text: String) -> void:
	_statuses.append(text)


func _seam(method: String, params: Dictionary) -> Variant:
	_requests.append({"method": method, "params": params})
	var reply: Variant = _replies.get(method, _err("E_TEST", "no reply scripted for %s" % method, {}))
	if reply is Callable:
		return (reply as Callable).call(params)
	return reply


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _err(code: String, message: String, args: Dictionary, key: String = "") -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": code, "message": message, "key": key, "args": args}
	envelope.blobs = {}
	return envelope


func _asked(method: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for request: Dictionary in _requests:
		if String(request["method"]) == method:
			found.append(request["params"])
	return found


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _entry(seq: int, tracked: bool = true, origin: String = "app") -> Dictionary:
	return {"seq": seq, "label": "Change %d" % seq, "time": "2026-12-10T08:%02d:00+00:00" % (seq % 60), "origin": origin,
		"tracked": tracked}


## A `history.list` reply for the journal of `total` entries with the cursor at `cursor`: the entries before `before_seq` (or the
## latest), at most `limit`, oldest first. Entry 2 is untracked and entry 4 was made by the assistant.
func _journal(total: int, cursor: int) -> Callable:
	return func(params: Dictionary) -> IpcEnvelope:
		var before := int(params.get("before_seq", total + 1))
		var limit := int(params.get("limit", 200))
		var entries: Array = []
		for seq in range(maxi(1, before - limit), before):
			entries.append(_entry(seq, seq != 2, "mcp" if seq == 4 else "app"))
		return _res({"entries": entries, "cursor": cursor, "applied": cursor, "revision": 7, "total": total})


func _make_panel() -> HistoryPanel:
	get_window().size = Vector2i(900, 500)
	var host := Control.new()
	host.theme = load(_THEME) as Theme
	host.size = Vector2(900, 500)
	add_child(host)
	auto_free(host)
	var panel := HistoryPanel.new()
	panel.size = Vector2(900, 400)
	host.add_child(panel)
	await _settle()
	return panel


func _make_shell() -> UiShell:
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600, 900)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	return shell


func _key(keycode: Key, shift: bool = false) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = true
	event.shift_pressed = shift
	return event


func _press(keycode: Key, shift: bool = false) -> void:
	get_viewport().push_input(_key(keycode, shift))
	var release := _key(keycode, shift)
	release.pressed = false
	get_viewport().push_input(release)


func _double_click(item_rect: Rect2, tree: Tree) -> void:
	var at := tree.get_global_rect().position + item_rect.get_center()
	for double: bool in [false, true]:
		var press := InputEventMouseButton.new()
		press.button_index = MOUSE_BUTTON_LEFT
		press.pressed = true
		press.double_click = double
		press.position = at
		press.global_position = at
		get_viewport().push_input(press)
		var release := press.duplicate() as InputEventMouseButton
		release.pressed = false
		release.double_click = false
		get_viewport().push_input(release)
		await get_tree().process_frame


# --- the rows -------------------------------------------------------------------------------------------------------

## Acceptance 3: the rows are those `history.list` gives, oldest at the top under the start row; the entries after the cursor are
## dimmed, the cursor's row is marked, the untracked entry has its marker and tooltip, and the origin shows only when it is not the app.
func test_the_rows_match_the_listing_with_redo_dimmed_the_cursor_marked_and_the_untracked_marker() -> void:
	_replies["history.list"] = _journal(6, 3)
	var panel := await _make_panel()
	await panel.refresh()
	var rows := panel.rows()
	var listed: Dictionary = (_journal(6, 3).call({}) as IpcEnvelope).result
	assert_int(rows.size()).is_equal(1 + listed["entries"].size())
	assert_str(String(rows[0]["role"])).is_equal("start")
	assert_int(int(rows[0]["seq"])).is_equal(0)
	for index in listed["entries"].size():
		var entry: Dictionary = listed["entries"][index]
		var row: Dictionary = rows[index + 1]
		var seq := int(entry["seq"])
		assert_int(int(row["seq"])).is_equal(seq)
		assert_str(String(row["text"])).contains(String(entry["label"]))
		assert_str(String(row["time"])).is_equal(Fmt.local_time(String(entry["time"])))
		assert_bool(bool(row["dimmed"])).append_failure_message("seq %d dimmed" % seq).is_equal(seq > int(listed["cursor"]))
		assert_bool(bool(row["current"])).append_failure_message("seq %d current" % seq).is_equal(seq == int(listed["cursor"]))
		assert_bool(bool(row["untracked"])).is_equal(not bool(entry["tracked"]))
		assert_str(String(row["origin"])).is_equal(HistoryPanel.origin_text(String(entry["origin"])))
	var untracked: Dictionary = rows[2]
	assert_str(String(untracked["tooltip"])).is_equal(tr("This change cannot be undone; earlier changes are kept as they are."))
	assert_str(String(untracked["text"])).is_not_equal(String(listed["entries"][1]["label"]))
	assert_str(String(rows[1]["origin"])).is_empty()
	assert_str(String(rows[4]["origin"])).is_not_empty()
	# A dimmed row's colour keeps less of the font colour than an applied one.
	var tree := panel.tree()
	var applied_colour := tree.get_root().get_child(1).get_custom_color(HistoryPanel.COLUMN_CHANGE)
	var redo_colour := tree.get_root().get_child(5).get_custom_color(HistoryPanel.COLUMN_CHANGE)
	assert_float(redo_colour.a).is_less(applied_colour.a)
	assert_int(panel.cursor()).is_equal(3)
	assert_int(panel.total()).is_equal(6)


## T-263, contract 5: the By column is wide enough for its longest name in the Tree's font, and its cell's tooltip names the origin
## whole; an app entry has no origin and no origin tooltip.
func test_the_by_column_shows_the_whole_origin_name_and_its_tooltip_names_it() -> void:
	_replies["history.list"] = func(_params: Dictionary) -> IpcEnvelope:
		return _res({"entries": [_entry(1), _entry(2, true, "cli"), _entry(3, true, "mcp")], "cursor": 3, "applied": 3,
			"revision": 7, "total": 3})
	var panel := await _make_panel()
	await panel.refresh()
	await _settle()
	var tree := panel.tree()
	var font := tree.get_theme_font(&"font")
	var font_size := tree.get_theme_font_size(&"font_size")
	var widest := 0.0
	for origin: String in ["cli", "mcp"]:
		widest = maxf(widest, font.get_string_size(HistoryPanel.origin_text(origin), HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x)
	assert_float(float(panel.origin_column_width())).is_greater(widest)
	var root := tree.get_root()
	assert_str(root.get_child(1).get_tooltip_text(HistoryPanel.COLUMN_ORIGIN)).is_empty()
	assert_str(root.get_child(2).get_tooltip_text(HistoryPanel.COLUMN_ORIGIN)).is_equal(HistoryPanel.origin_text("cli"))
	assert_str(root.get_child(3).get_tooltip_text(HistoryPanel.COLUMN_ORIGIN)).starts_with(HistoryPanel.origin_text("mcp"))
	assert_str(root.get_child(2).get_text(HistoryPanel.COLUMN_ORIGIN)).is_equal(HistoryPanel.origin_text("cli"))


## The start row is the only row for an empty journal, and the empty-state sentence shows.
func test_an_empty_journal_shows_the_start_row_and_the_empty_sentence() -> void:
	_replies["history.list"] = _res({"entries": [], "cursor": 0, "applied": 0, "revision": 0, "total": 0})
	var panel := await _make_panel()
	await panel.refresh()
	assert_int(panel.rows().size()).is_equal(1)
	assert_bool(panel.rows()[0]["current"]).is_true()
	assert_bool((panel.get_node("Empty") as StateNote).visible).is_true()


## The time column is the entry's UTC time in the local zone, by [method Fmt.local_time].
func test_local_time_moves_a_utc_time_by_the_zone_and_keeps_an_unreadable_text() -> void:
	assert_str(Fmt.local_time("2026-12-10T08:05:09+00:00", 60)).is_equal("2026-12-10 09:05")
	assert_str(Fmt.local_time("2026-12-31T23:30:00+00:00", 60)).is_equal("2027-01-01 00:30")
	assert_str(Fmt.local_time("2026-12-10T08:05:09+00:00", 0)).is_equal("2026-12-10 08:05")
	assert_str(Fmt.local_time("not a time")).is_equal("not a time")


# --- go to -----------------------------------------------------------------------------------------------------------

## Acceptance 3: Enter on a row sends one `history.goto` with the row's seq; the start row goes to seq 0.
func test_enter_on_a_row_goes_there_in_one_request_and_the_start_row_goes_to_zero() -> void:
	_replies["history.list"] = _journal(6, 3)
	_replies["history.goto"] = func(params: Dictionary) -> IpcEnvelope:
		return _res({"revision": 8, "cursor": int(params["seq"]), "label": ""})
	var panel := await _make_panel()
	await panel.refresh()
	var tree := panel.tree()
	tree.grab_focus()
	panel.item_for(5).select(0)
	await _settle()
	_press(KEY_ENTER)
	await _settle()
	assert_array(_asked("history.goto")).is_equal([{"seq": 5}])
	panel.item_for(0).select(0)
	await _settle()
	_press(KEY_ENTER)
	await _settle()
	assert_array(_asked("history.goto")).is_equal([{"seq": 5}, {"seq": 0}])


## Acceptance 3: a double-click on a row goes there too.
func test_a_double_click_on_a_row_goes_there() -> void:
	_replies["history.list"] = _journal(6, 3)
	_replies["history.goto"] = _res({"revision": 8, "cursor": 1, "label": ""})
	var panel := await _make_panel()
	await panel.refresh()
	var tree := panel.tree()
	await _double_click(tree.get_item_area_rect(panel.item_for(1)), tree)
	await _settle()
	assert_array(_asked("history.goto")).is_equal([{"seq": 1}])


## Enter on the cursor's own row sends nothing: the project is already there.
func test_enter_on_the_cursor_row_sends_nothing() -> void:
	_replies["history.list"] = _journal(6, 3)
	var panel := await _make_panel()
	await panel.refresh()
	panel.tree().grab_focus()
	panel.item_for(3).select(0)
	_press(KEY_ENTER)
	await _settle()
	assert_array(_asked("history.goto")).is_empty()


## Acceptance 3: a refused go-to shows its sentence, naming the blocking entry by the error's args, in the status bar, and the list
## does not move: the rows and the cursor are as they were and the journal is not read again.
func test_a_refused_go_to_shows_the_reason_and_leaves_the_list_as_it_was() -> void:
	_replies["history.list"] = _journal(6, 5)
	_replies["history.goto"] = _err("E_HISTORY_BLOCKED", "blocked", {"label": "Synthetic import", "seq": 2}, "history.blocked")
	var panel := await _make_panel()
	await panel.refresh()
	var before := panel.rows()
	var listings := _asked("history.list").size()
	panel.tree().grab_focus()
	panel.item_for(1).select(0)
	_press(KEY_ENTER)
	await _settle()
	assert_array(_asked("history.goto")).is_equal([{"seq": 1}])
	assert_str(_statuses[_statuses.size() - 1]).is_equal(HistoryPanel.refusal_text(
		{"code": "E_HISTORY_BLOCKED", "message": "blocked", "args": {"label": "Synthetic import", "seq": 2}}))
	assert_str(_statuses[_statuses.size() - 1]).contains("Synthetic import")
	assert_array(panel.rows()).is_equal(before)
	assert_int(panel.cursor()).is_equal(5)
	assert_int(_asked("history.list").size()).is_equal(listings)


## A refusal is recognised by its code: another code keeps the backend's sentence, whatever its English says.
func test_the_refusal_text_follows_the_code_not_the_english() -> void:
	var blocked := {"code": "E_HISTORY_BLOCKED", "message": "x", "args": {"label": "Synthetic import"}}
	assert_str(HistoryPanel.refusal_text(blocked)).contains("Synthetic import")
	assert_str(HistoryPanel.refusal_text({"code": "E_BUSY", "message": "E_HISTORY_BLOCKED", "args": {"label": "y"}})).is_equal("E_HISTORY_BLOCKED")


# --- paging and refresh ----------------------------------------------------------------------------------------------

## Acceptance 3: the tab loads the latest 200 entries; "Show earlier changes" loads the page before them, above.
func test_the_tab_loads_the_latest_page_and_the_earlier_row_loads_the_page_before() -> void:
	_replies["history.list"] = _journal(300, 300)
	var panel := await _make_panel()
	await panel.refresh()
	assert_int(int(_asked("history.list")[0]["limit"])).is_equal(Session.HISTORY_PAGE)
	assert_bool(_asked("history.list")[0].has("before_seq")).is_false()
	assert_int(panel.entries().size()).is_equal(200)
	assert_int(int(panel.entries()[0]["seq"])).is_equal(101)
	var earlier := panel.earlier_item()
	assert_object(earlier).is_not_null()
	assert_int(panel.tree().get_root().get_child(1).get_index()).is_equal(earlier.get_index())
	panel.tree().grab_focus()
	earlier.select(0)
	_press(KEY_ENTER)
	await _settle()
	assert_int(int(_asked("history.list")[1]["before_seq"])).is_equal(101)
	assert_int(panel.entries().size()).is_equal(300)
	assert_int(int(panel.entries()[0]["seq"])).is_equal(1)
	assert_object(panel.earlier_item()).is_null()
	assert_array(_asked("history.goto")).is_empty()


## Acceptance 3: while the tab is hidden a document change reads nothing; it marks the tab stale, and showing it reads once.
func test_a_hidden_tab_does_not_read_on_document_changed_and_reads_once_when_shown() -> void:
	_replies["history.list"] = _journal(6, 3)
	var panel := await _make_panel()
	await panel.refresh()
	var listings := _asked("history.list").size()
	panel.visible = false
	await _settle()
	for _i in 3:
		Backend.document_changed.emit({"revision": 9, "full": false})
	await _settle()
	assert_int(_asked("history.list").size()).append_failure_message("the hidden tab read the journal").is_equal(listings)
	assert_bool(panel.is_stale()).is_true()
	panel.visible = true
	await _settle()
	await _settle()
	assert_int(_asked("history.list").size()).is_equal(listings + 1)
	assert_bool(panel.is_stale()).is_false()


## While the tab is visible, each document change reads the journal again.
func test_a_visible_tab_reads_again_on_document_changed() -> void:
	_replies["history.list"] = _journal(6, 3)
	var panel := await _make_panel()
	await panel.refresh()
	var listings := _asked("history.list").size()
	Backend.document_changed.emit({"revision": 9, "full": false})
	await _settle()
	assert_int(_asked("history.list").size()).is_equal(listings + 1)


# --- the tab in the shell ------------------------------------------------------------------------------------------------

## Acceptance 3 and 5: the History tab is the bottom dock's third tab after Timeline and Profile; it is not read until it is shown,
## then reads once. F6 reaches the bottom dock's tab bar, and Tab moves into the list.
func test_the_history_tab_is_third_reads_when_shown_and_f6_then_tab_reach_the_list() -> void:
	_replies["history.list"] = _journal(6, 3)
	var shell := await _make_shell()
	var tabs := shell.history_panel().get_parent() as TabContainer
	assert_int(shell.history_panel().get_index()).is_equal(2)
	assert_str(tabs.get_tab_title(0)).is_equal(tr("Ride", "bottom tab"))
	assert_str(tabs.get_tab_title(1)).is_equal(tr("Profile"))
	assert_str(tabs.get_tab_title(2)).is_equal(tr("History"))
	Backend.document_changed.emit({"revision": 9, "full": false})
	await _settle()
	assert_array(_asked("history.list")).is_empty()
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_HISTORY)
	await _settle()
	await _settle()
	assert_int(_asked("history.list").size()).is_equal(1)
	assert_str(String(shell.bottom_tab())).is_equal("history")
	var steps := 0
	while String(shell.focus_regions().current()) != "bottom" and steps < 4:
		_press(KEY_F6)
		await _settle()
		steps += 1
	assert_str(String(shell.focus_regions().current())).is_equal("bottom")
	assert_object(get_viewport().gui_get_focus_owner()).is_same(tabs.get_tab_bar())
	_press(KEY_TAB)
	await _settle()
	assert_object(get_viewport().gui_get_focus_owner()).is_same(shell.history_panel().tree())
	shell.close_dialogs()


## Acceptance: the History tab draws its first page of 200 entries within 200 ms of being shown, in ten shells.
func test_the_first_page_draws_within_the_budget() -> void:
	_replies["history.list"] = _journal(10000, 10000)
	var times: Array[float] = []
	for attempt in _FIRST_PAGES:
		var shell := await _make_shell()
		var started := Time.get_ticks_usec()
		shell.select_bottom_tab(UiShell.BOTTOM_TAB_HISTORY)
		var panel := shell.history_panel()
		while panel.is_loading() or panel.entries().is_empty():
			await get_tree().process_frame
		times.append(float(Time.get_ticks_usec() - started) / 1000.0)
		assert_int(panel.rows().size()).is_equal(1 + 1 + 200)
		shell.get_parent().free()
	TimingBudget.assert_within_budget(self, times, _FIRST_PAGE_BUDGET_MS, "the History tab's first page", false)

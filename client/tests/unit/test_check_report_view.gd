extends GdUnitTestSuite
## The check report in the checks dock (T-293, criterion 2): its rows and totals from a fake `checks.report`, the filters, the sorting,
## the place a click goes to, the old result with its Run button, and the export dialog with its job, its Cancel and its overwrite.

const DESIGN := "design-a"
const HASH := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

var _sent: Array[Dictionary] = []
var _replies := {}
var _gone: Array[Dictionary] = []
var _saved_alignments: Array[Dictionary] = []
var _hold := false


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_gone.clear()
	_hold = false
	_saved_alignments = Session._alignments.duplicate()
	Session._alignments = [{"alignment_id": DESIGN, "name": "Alpha", "mode": "heavy_rail"}] as Array[Dictionary]


func after_test() -> void:
	Session._alignments = _saved_alignments


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params})
	await get_tree().process_frame
	while _hold and method == "checks.export_report":
		await get_tree().process_frame
	var reply: Variant = _replies.get(method)
	return reply if reply is IpcEnvelope else ChecksFakes.envelope("res", {})


static func _row(check: String, result: String, fields := {}) -> Dictionary:
	var row := {
		"check": check, "family": "alignment", "result": result, "mode": "heavy_rail", "limit_name": check, "rule": check, "v_max_kmh": null,
		"category": "", "valid_from": "", "limit": 300.0, "unit": "m", "source": "Handbook 1", "typical": false, "source_note": "",
		"reason": "", "missing": "", "issues": 0, "severity": "", "issue_id": "", "value": null, "design_id": "", "design_name": "",
		"s_from": null, "s_to": null, "left_out": [], "left_out_reason": "",
	}
	row.merge(fields, true)
	return row


## Two bands of one check, an issue and a rule the pack lacks: three checks, four rows.
static func _rows() -> Array:
	return [
		_row("radius.min", "not_checked", {"rule": "bands.80.radius.min", "v_max_kmh": 80.0, "limit": 200.0, "reason": "other_speed"}),
		_row("radius.min", "passed", {"rule": "bands.160.radius.min", "v_max_kmh": 160.0, "value": 512.0, "design_id": DESIGN,
			"design_name": "Alpha", "s_from": 100.0, "s_to": 250.0}),
		_row("gradient.max", "issue", {"limit": 12.0, "unit": "‰", "value": 15.0, "issues": 2, "severity": "error", "issue_id": "i1",
			"design_id": DESIGN, "design_name": "Alpha", "s_from": 900.0, "s_to": 950.0, "typical": true}),
		_row("cant.max", "not_checked", {"rule": "", "limit": null, "unit": "", "source": "", "reason": "no_limit", "missing": "cant.max"}),
	]


static func _report(rows: Array, stale := false, revision: Variant = 7) -> Dictionary:
	var count := func(result: String) -> int: return rows.filter(func(row: Dictionary) -> bool: return row["result"] == result).size()
	return {
		"rows": rows, "passed": count.call("passed"), "with_issues": count.call("issue"), "not_checked": count.call("not_checked"),
		"issue_count": 2, "revision": revision, "stale": stale, "rules_date": "2026-01-01",
		"packs": [{"mode": "heavy_rail", "name": "Pack A", "hash": HASH}], "modes_without_pack": [],
	}


func _checks() -> ChecksSession:
	var checks := ChecksSession.new()
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(_fake)
	add_child(checks)
	auto_free(checks)
	checks.go_requested.connect(func(item: Dictionary) -> void: _gone.append(item))
	checks.apply_issues({"issues": [ChecksFakes.issue("i1", DESIGN, 900.0, 950.0, "error", "gradient.max")], "not_checked": [],
		"revision": 7, "stale": false, "packs": []})
	return checks


## The view beside an issue list in a panel, shown, with `report` read.
func _view(report: Dictionary) -> CheckReportView:
	_replies["checks.report"] = ChecksFakes.envelope("res", report)
	var body := VBoxContainer.new()
	body.size = Vector2(300.0, 420.0)
	add_child(body)
	auto_free(body)
	var checks := _checks()
	var list := IssueList.new()
	body.add_child(list)
	list.setup(checks)
	var view := CheckReportView.beside(list, checks)
	view.set_request_override(_fake)
	view.show_report(true)
	await get_tree().process_frame
	await get_tree().process_frame
	return view


func _items(parent: TreeItem) -> Array[TreeItem]:
	return parent.get_children()


func _titles(view: CheckReportView) -> Array:
	return _items(view.tree().get_root()).map(func(item: TreeItem) -> String: return item.get_text(0))


# --- the views and the rows ---------------------------------------------------------------------------------------------

func test_the_tabs_show_the_list_or_the_report() -> void:
	var view := await _view(_report(_rows()))
	assert_bool(view.visible).is_true()
	assert_bool(view._list.visible).is_false()
	assert_bool(view.close_button().visible).is_true()
	assert_bool(view.report_tab().button_pressed).is_true()
	view.list_tab().pressed.emit()
	assert_bool(view.visible).is_false()
	assert_bool(view._list.visible).is_true()
	assert_bool(view.close_button().visible).is_false()


func test_the_dock_gives_the_report_more_height_than_the_list() -> void:
	var shell: UiShell = (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate()
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1280.0, 800.0)
	add_child(host)
	auto_free(host)
	host.add_child(shell)
	await get_tree().process_frame
	shell.show_issue_list(true)
	var list_height := shell.issues_panel().size.y
	shell.check_report().show_report(true)
	assert_float(shell.issues_panel().size.y).is_greater(list_height * 1.1)
	shell.check_report().show_report(false)
	assert_float(shell.issues_panel().size.y).is_equal(list_height)


func test_the_totals_and_the_rows_are_the_reports_grouped_by_check() -> void:
	var view := await _view(_report(_rows()))
	assert_str(view.totals_text()).is_equal("Passed: 1 · With issues: 1 · Not checked: 2")
	assert_array(_titles(view)).is_equal(["Minimum radius", "Maximum grade", "Maximum cant"])
	var groups := _items(view.tree().get_root())
	var bands := _items(groups[0])
	assert_array(bands.map(func(item: TreeItem) -> String: return item.get_text(0))) \
		.is_equal(["Minimum radius (up to 80 km/h)", "Minimum radius (up to 160 km/h)"])
	assert_str(bands[1].get_text(CheckReportView.COLUMN_LIMIT)).is_equal("300 m")
	assert_str(bands[1].get_text(CheckReportView.COLUMN_VALUE)).is_equal("512.0 m")
	assert_int(groups[1].get_child_count()).is_equal(0)
	assert_str(groups[1].get_text(CheckReportView.COLUMN_ISSUES)).is_equal("2")
	assert_str(groups[2].get_text(CheckReportView.COLUMN_LIMIT)).is_equal("–")


func test_the_filters_keep_one_result_and_one_pack() -> void:
	var rows := _rows()
	rows.append(_row("alignment.heading_kink", "passed", {"mode": "", "rule": "", "limit_name": ""}))
	var view := await _view(_report(rows))
	view.set_filter("result", "not_checked")
	assert_int(view.shown_rows().size()).is_equal(2)
	view.set_filter("result", "")
	view.set_filter("pack", "Pack A")
	assert_int(view.shown_rows().size()).is_equal(4)
	view.set_filter("result", "issue")
	assert_array(_titles(view)).is_equal(["Maximum grade"])
	assert_int(view.result_filter().item_count).is_equal(4)
	assert_int(view.pack_filter().item_count).is_equal(2)


func test_a_filter_with_no_rule_says_so() -> void:
	var view := await _view(_report([_row("radius.min", "passed")]))
	view.set_filter("result", "issue")
	assert_str(view.empty_text()).is_equal("No rule matches the filters.")
	assert_bool(view.tree().visible).is_false()
	assert_bool(view.result_filter().is_visible_in_tree()).is_true()


## Mutant: a rule without a value taken as 0 comes first when the values rise.
func test_a_columns_title_sorts_turns_round_and_gives_the_order_back() -> void:
	var view := await _view(_report(_rows()))
	view.tree().column_title_clicked.emit(CheckReportView.COLUMN_RULE, MOUSE_BUTTON_LEFT)
	assert_array(_titles(view)).is_equal(["Maximum cant", "Maximum grade", "Minimum radius"])
	view.sort_by(CheckReportView.COLUMN_RULE)
	assert_array(_titles(view)).is_equal(["Minimum radius", "Maximum grade", "Maximum cant"])
	view.sort_by(CheckReportView.COLUMN_RULE)
	assert_array(_titles(view)).is_equal(["Minimum radius", "Maximum grade", "Maximum cant"])
	assert_int(view._sort_column).is_equal(-1)
	view.sort_by(CheckReportView.COLUMN_VALUE)
	view.sort_by(CheckReportView.COLUMN_VALUE)
	assert_array(_titles(view)).is_equal(["Maximum grade", "Minimum radius", "Maximum cant"])
	view.sort_by(CheckReportView.COLUMN_ISSUES)
	assert_str(_titles(view)[0]).is_equal("Maximum grade")


# --- the place ----------------------------------------------------------------------------------------------------------

func test_a_click_goes_to_the_place_of_the_worst_value() -> void:
	var view := await _view(_report(_rows()))
	var groups := _items(view.tree().get_root())
	_items(groups[0])[1].select(0)
	view.tree().item_mouse_selected.emit(Vector2.ZERO, MOUSE_BUTTON_LEFT)
	assert_int(_gone.size()).is_equal(1)
	assert_str(ChecksSession.issue_design(_gone[0])).is_equal(DESIGN)
	assert_array([_gone[0]["s_from"], _gone[0]["s_to"]]).is_equal([100.0, 250.0])
	groups[1].select(0)
	view.go_to_selected()
	assert_str(_gone[1]["id"]).is_equal("i1")


func test_a_rule_with_no_place_and_a_heading_go_nowhere() -> void:
	var view := await _view(_report(_rows()))
	var groups := _items(view.tree().get_root())
	groups[2].select(0)
	view.go_to_selected()
	groups[0].select(0)
	view.go_to_selected()
	assert_array(_gone).is_empty()


func test_the_text_under_the_table_gives_the_result_the_place_and_the_source() -> void:
	var view := await _view(_report(_rows()))
	_items(view.tree().get_root())[1].select(0)
	await get_tree().process_frame
	var text := view.detail_text()
	for part: String in ["With issues", "Alpha", Fmt.station(900.0), "Pack A", "Maximum grade", "Handbook 1", "typical value"]:
		assert_str(text).contains(part)


func test_the_text_says_what_was_left_out_and_why_a_rule_was_not_checked() -> void:
	var left := _row("junction.spacing", "passed", {"left_out": [DESIGN], "left_out_reason": "junction_geometry"})
	assert_str(CheckReportView.detail_of(left, "")).contains("Not checked for Alpha: set by the junction's own geometry")
	assert_str(CheckReportView.detail_of(_rows()[3], "")).contains("the pack has no limit cant.max")


func test_a_slope_is_written_as_one_to_n() -> void:
	var row := _row("earthworks.cut_slope", "passed", {"limit_name": "cut_slope.max", "limit": 0.8, "unit": ""})
	assert_str(CheckReportView.parameter_text(row)).is_equal("Maximum cut slope")
	assert_str(CheckReportView.parameter_text(_row("radius.at_platform.min", "passed"))).is_equal("Radius along a platform")
	assert_str(CheckReportView.parameter_text(_row("radius.at_platform.min", "passed", {"limit_name": "radius.at_short_platform.min"}))) \
		.is_equal("Minimum radius along a short platform")
	assert_str(CheckReportView.quantity_text(row, 0.8)).is_equal("1:%s" % Fmt.number(1.25, 2))


func test_a_rule_not_checked_takes_the_muted_text_of_the_style_shown() -> void:
	var view := await _view(_report(_rows()))
	for path: String in ["engineering_theme", "sandbox_theme", "engineering_theme"]:
		var theme: Theme = load("res://addons/coypu_shell/ui/theme/%s.tres" % path)
		(view.get_parent() as Control).theme = theme
		await get_tree().process_frame
		var seen := 0
		for parent in _items(view.tree().get_root()):
			var rows: Array[TreeItem] = [parent]
			rows.append_array(_items(parent))
			for item in rows:
				var row: Variant = item.get_metadata(0)
				if row is Dictionary and String((row as Dictionary)["result"]) == "not_checked":
					seen += 1
					assert_object(item.get_custom_color(0)).is_equal(theme.get_color(&"font_color", &"MutedLabel"))
		assert_int(seen).is_greater(0)


func test_each_result_has_its_own_icon() -> void:
	var icons := {}
	for row: Dictionary in _rows():
		icons[CheckReportView.result_icon(row)] = true
	assert_int(icons.size()).is_equal(3)


# --- an old result ------------------------------------------------------------------------------------------------------

func test_a_result_older_than_the_design_says_so_and_runs_the_checks() -> void:
	var view := await _view(_report(_rows(), true))
	assert_str(view.stale_text()).is_equal("The model has changed since the last check.")
	assert_str(view.tree().theme_type_variation).append_failure_message("the old numbers stand in grey").is_equal("OutdatedTree")
	_replies["checks.run"] = ChecksFakes.envelope("res", {"revision": 7})
	_replies["checks.report"] = ChecksFakes.envelope("res", _report(_rows(), false))
	_replies["checks.issues"] = ChecksFakes.envelope("res", {"issues": [], "not_checked": [], "revision": 7, "stale": false, "packs": []})
	view.run_button().pressed.emit()
	for _frame in 12:
		await get_tree().process_frame
	assert_bool(_sent.any(func(item: Dictionary) -> bool: return item["method"] == "checks.run")).is_true()
	assert_str(view.stale_text()).is_empty()


func test_without_a_run_nothing_can_be_exported() -> void:
	var view := await _view(_report([], true, null))
	assert_str(view.stale_text()).is_equal("The checks have not run yet.")
	assert_str(view.empty_text()).append_failure_message("said once").is_empty()
	assert_bool(view.run_button().is_visible_in_tree()).is_true()
	assert_bool(view.export_button().disabled).is_true()
	assert_str(view.totals_text()).contains("0")


# --- the export ---------------------------------------------------------------------------------------------------------

func _export_calls() -> Array:
	return _sent.filter(func(item: Dictionary) -> bool: return item["method"] == "checks.export_report")


func test_the_export_sends_the_format_and_the_language_and_names_the_file() -> void:
	var view := await _view(_report(_rows()))
	var dialog := view.export_dialog()
	dialog.format_choice().select(1)
	dialog._on_format_selected(1)
	dialog.path_field().text = "/no/such/folder/report.pdf"
	_replies["checks.export_report"] = ChecksFakes.envelope("res", {"path": "/no/such/folder/report.pdf", "bytes": 10,
		"warning_refs": [{"key": "check_report.stale", "args": {}, "message": "It is old."}]})
	await dialog.submit()
	var params: Dictionary = _export_calls()[0]["params"]
	assert_str(params["format"]).is_equal("pdf")
	assert_str(params["language"]).is_equal("en")
	assert_bool(params["overwrite"]).is_false()
	assert_str(dialog.status_label().text).contains("/no/such/folder/report.pdf").contains("It is old.")
	assert_bool(dialog.open_folder_button().visible).is_true()


func test_the_export_shows_its_progress_and_cancel_ends_it() -> void:
	var view := await _view(_report(_rows()))
	var dialog := view.export_dialog()
	dialog.path_field().text = "/no/such/folder/report.xlsx"
	_replies["checks.export_report"] = ChecksFakes.envelope("err", {}, {"code": Backend.CANCELLED_CODE, "message": "cancelled"})
	_hold = true
	dialog.submit()
	await get_tree().process_frame
	assert_bool(dialog.is_busy()).is_true()
	assert_bool(dialog.cancel_export_button().visible).is_true()
	assert_bool(dialog.get_ok_button().disabled).is_true()
	Backend.job_progress.emit(String(_export_calls()[0]["params"]["job_id"]), {"phase": "build", "done": 1, "total": 1})
	assert_float(dialog.progress_bar().value).is_equal(50.0)
	dialog.cancel_export()
	await get_tree().process_frame
	assert_str(_sent[-1]["method"]).is_equal("job.cancel")
	_hold = false
	for _frame in 4:
		await get_tree().process_frame
	assert_bool(dialog.is_busy()).is_false()
	assert_str(dialog.status_label().text).is_equal("The export was cancelled; no file was written.")


func test_an_existing_file_is_replaced_only_when_confirmed() -> void:
	var view := await _view(_report(_rows()))
	var dialog := view.export_dialog()
	dialog.path_field().text = "/no/such/folder/report.xlsx"
	_replies["checks.export_report"] = ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "key": "report.overwrite_refused", "message": "exists"})
	await dialog.submit()
	assert_str(dialog.overwrite_dialog().dialog_text).contains("report.xlsx")
	_replies["checks.export_report"] = ChecksFakes.envelope("res", {"path": "/no/such/folder/report.xlsx"})
	await dialog.confirm_overwrite()
	assert_bool(_export_calls()[-1]["params"]["overwrite"]).is_true()


func test_a_path_that_is_not_absolute_is_not_sent() -> void:
	var view := await _view(_report(_rows()))
	view.export_dialog().path_field().text = "report.xlsx"
	await view.export_dialog().submit()
	assert_array(_export_calls()).is_empty()
	assert_bool(view.export_dialog().status_label().visible).is_true()


func test_the_path_follows_the_format() -> void:
	var view := await _view(_report(_rows()))
	var dialog := view.export_dialog()
	dialog.path_field().text = "/a/report.xlsx"
	dialog.format_choice().select(1)
	dialog.format_choice().item_selected.emit(1)
	assert_str(dialog.path_field().text).is_equal("/a/report.pdf")

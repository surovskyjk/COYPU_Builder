extends GdUnitTestSuite
## The issue list (T-190, contract items 1 and 6, acceptance criteria 4, 5 and 6) on fake results: its rows, order, filters and notes,
## its header and footer, the state with no pack active, and its keys in the shell's focus cycle.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const DESIGN_A := "design-a"
const DESIGN_B := "design-b"
const HASH := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

var _sent: Array[Dictionary] = []
var _replies := {}
var _saved_alignments: Array[Dictionary] = []
var _gone: Array[Dictionary] = []


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_gone.clear()
	_saved_alignments = Session._alignments.duplicate()
	var alignments: Array[Dictionary] = [
		{"alignment_id": DESIGN_A, "name": "Alpha", "mode": "heavy_rail"},
		{"alignment_id": DESIGN_B, "name": "Bravo", "mode": "light_rail_tram"},
	]
	Session._alignments = alignments


func after_test() -> void:
	Session._alignments = _saved_alignments


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params})
	await get_tree().process_frame
	var reply: Variant = _replies.get(method)
	if reply is IpcEnvelope:
		return reply
	return ChecksFakes.envelope("res", {})


func _session() -> ChecksSession:
	var checks := ChecksSession.new()
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(_fake)
	add_child(checks)
	auto_free(checks)
	return checks


func _list(checks: ChecksSession) -> IssueList:
	var list := IssueList.new()
	list.size = Vector2(320.0, 600.0)
	add_child(list)
	auto_free(list)
	list.setup(checks)
	return list


func _with_pack(checks: ChecksSession) -> void:
	checks._active = [{"mode": "heavy_rail", "hash": HASH, "name": "Example heavy rail"}]


func _result(checks: ChecksSession, issues: Array, revision := 7, stale := false, not_checked: Array = []) -> void:
	checks.apply_issues({
		"issues": issues, "not_checked": not_checked, "revision": revision, "stale": stale,
		"packs": [{"mode": "heavy_rail", "hash": HASH, "name": "Example heavy rail"}],
	})


func _ids(list: IssueList) -> Array:
	return list.shown().map(func(item: Dictionary) -> String: return String(item["id"]))


# --- rows ---------------------------------------------------------------------------------------------------------------------------

## A row shows the sentence, the station it starts at and its severity's icon; the details of the selected one give the object, the
## stations in km and the value against the limit with units (T-289).
func test_a_row_shows_the_sentence_object_stations_and_value_against_limit() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	_result(checks, [ChecksFakes.issue("r", DESIGN_A, 3530.0, 3740.0)])
	assert_str(list.row_text(0)).is_equal("The radius at PI 2 is below the minimum")
	assert_str(list.row_text(0, IssueList.COLUMN_PLACE)).is_equal("km 3.530")
	assert_str(list.details_text()).is_equal("Select an issue to see its details.")
	list.select_row(0)
	assert_str(list.details_text()).is_equal(
		"Error: The radius at PI 2 is below the minimum\nAlpha · km 3.530 – km 3.740 · 200.0 m, limit 250 m")
	var icon := list.tree().get_root().get_child(0).get_icon(0)
	assert_object(icon).is_same(IssueList.severity_icon("error", list))
	var centre := icon.get_image().get_pixel(2, 8)  # the octagon's side, left of the cross cut out of it
	var expected := CoypuLook.of(list, &"error")
	for channel in 3:
		assert_float(centre[channel]).is_equal_approx(expected[channel], 1.0 / 255.0)


## An issue of the drainage or of a cable says the element's name before the track's, and only its own off every track, which is then no
## choice of the filter by object.
func test_an_issue_of_the_drainage_or_a_cable_names_its_element() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	var make := func(id: String, check: String, design: String, args: Dictionary) -> Dictionary:
		return ChecksFakes.issue(id, design, null if design.is_empty() else 5.0, null if design.is_empty() else 5.0, "error", check).merged(
			{"args": args.merged({"design": design}), "value": null, "limit": null}, true)
	_result(checks, [make.call("off", "drainage.no_outlet", "", {"name": "P7"}), make.call("on", "drainage.loop", DESIGN_A, {"name": "P8"}),
		make.call("cable", "cable.missing_end", "", {"route": "R1", "cable": "W1"}), make.call("route", "cable.missing_track", "", {"route": "R2", "piece": 1})])
	var second := {}
	for row in list.shown().size():
		list.select_row(row)
		second[String(list.selected_issue()["id"])] = list.details_text().get_slice("\n", 1)
	assert_dict(second).is_equal({"off": "P7", "on": "P8 · Alpha · km 0.005", "cable": "W1", "route": "R2"})
	var choice := list._object_filter
	assert_int(choice.item_count).override_failure_message("an empty name in the filter").is_equal(2)


## An accepted issue is grey, sorted last, and shows its note; an open issue with a note shows it too.
func test_an_accepted_issue_is_grey_last_and_shows_its_note() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	var accepted := ChecksFakes.issue("accepted", DESIGN_A, 1.0, 2.0)
	accepted["accepted"] = true
	accepted["note"] = "agreed"
	var noted := ChecksFakes.issue("noted", DESIGN_B, 5.0, 6.0, "warning")
	noted["note"] = "look again"
	_result(checks, [accepted, noted, ChecksFakes.issue("open", DESIGN_B, 9.0, 10.0)])
	assert_array(_ids(list)).is_equal(["open", "noted", "accepted"])
	list.select_row(2)
	assert_str(list.details_text()).ends_with("\nAccepted: agreed")
	list.select_row(1)
	assert_str(list.details_text()).ends_with("\nNote: look again")
	assert_object(list.row_colour(2)).is_equal(ThemeText.colour(list.tree(), ThemeText.MUTED))


## T-266, T-289: the details and the tooltip of an issue of a pack limit hold the rule, the whole reference and the entry's note. An issue of
## no limit shows no such line. The line cut to one row's length serves a short text elsewhere.
func test_a_sourced_issue_shows_its_rule_and_source_whole_in_the_details_and_the_tooltip() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	var sourced := ChecksFakes.issue("sourced", DESIGN_A, 3530.0, 3740.0)
	var reference := "Document 7 (2020) art. 4.2, table 3, the row of a radius in a curve of a main line beside a platform edge"
	sourced["rule"] = "bands.120.radius.min"
	sourced["source"] = reference
	sourced["source_note"] = "the row for an existing line"
	_result(checks, [sourced, ChecksFakes.issue("bare", DESIGN_B, 9.0, 10.0)])
	for i in 3:
		await get_tree().process_frame
	var whole := IssueList.source_line(sourced)
	assert_str(whole).starts_with("bands.120.radius.min · Document 7 (2020) art. 4.2")
	assert_str(whole).ends_with(IssueList.ELLIPSIS)
	assert_int(whole.length()).is_less_equal(IssueList.SOURCE_LINE_CHARS)
	assert_int(whole.length()).is_greater(IssueList.SOURCE_LINE_CHARS - 4)  # cut at the limit, its space before the ellipsis dropped
	list.select_row(0)
	var tip := list.tree().get_root().get_child(0).get_tooltip_text(0)
	assert_str(tip).contains("Rule: bands.120.radius.min")
	assert_str(tip).contains("Source: " + reference)
	assert_str(tip).contains("the row for an existing line")
	assert_str(tip).not_contains(IssueList.ELLIPSIS)
	assert_str(list.details_text()).is_equal(tip)
	list.select_row(1)
	assert_int(list.details_text().split("\n").size()).is_equal(2)
	assert_str(list.tree().get_root().get_child(1).get_tooltip_text(0)).not_contains("Rule:")


## T-266: a value no cited source gives reads "typical value" in the row and the tooltip; a short source is not cut.
func test_a_typical_value_reads_typical_value() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	var typical := ChecksFakes.issue("typical", DESIGN_A, 1.0, 2.0)
	typical["rule"] = "clearance.min"
	typical["typical"] = true
	_result(checks, [typical])
	assert_str(IssueList.source_line(typical)).is_equal("clearance.min · typical value")
	list.select_row(0)
	assert_str(list.details_text()).contains("Source: typical value")
	assert_str(list.tree().get_root().get_child(0).get_tooltip_text(0)).contains("Source: typical value")
	assert_str(IssueList.elided("short", 10)).is_equal("short")


## The filter controls narrow the rows by mode, family, severity and object.
func test_the_filter_controls_narrow_the_rows() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	_result(checks, [
		ChecksFakes.issue("a", DESIGN_A, 1.0, 2.0), ChecksFakes.issue("b", DESIGN_B, 1.0, 2.0, "warning"),
	])
	var severity := list.filter_controls()[2]
	for index in severity.item_count:
		if String(severity.get_item_metadata(index)) == "warning":
			severity.select(index)
			severity.item_selected.emit(index)
	assert_array(_ids(list)).is_equal(["b"])
	assert_bool(severity.is_visible_in_tree()).is_false()
	assert_str(list.filter_toggle().text).is_equal("Filter (1)")
	list.filter_toggle().button_pressed = true
	assert_bool(severity.is_visible_in_tree()).is_true()
	list.set_filter("severity", "")
	assert_str(list.filter_toggle().text).is_equal("Filter")
	list.set_filter("mode", "heavy_rail")
	assert_array(_ids(list)).is_equal(["a"])
	list.set_filter("mode", "")
	list.set_filter("object", DESIGN_B)
	assert_array(_ids(list)).is_equal(["b"])


# --- header, footer, no pack ---------------------------------------------------------------------------------------------------

## The header names the pack with the first 8 hex of its hash and the revision, and the list says "stale" until the run of the
## current revision is read.
func test_the_header_names_the_pack_hash_and_revision_and_stale_clears() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	_result(checks, [], 7, true)
	assert_str(list.header_text()).is_equal("Example heavy rail (01234567) · revision 7")
	assert_str(list.state_text()).contains("Out of date")
	_result(checks, [], 7, false)
	assert_str(list.state_text()).not_contains("Out of date")
	assert_str(list.tree().theme_type_variation).is_empty()
	checks.apply_reply("entity.set_status", {"revision": 8})
	assert_str(list.state_text()).contains("Out of date")
	assert_str(list.tree().theme_type_variation).append_failure_message("old rows stand in grey").is_equal("OutdatedTree")


## Acceptance criterion 5: a pack without `vertical_radius.min` lists it in the footer, never as a pass.
func test_a_check_the_pack_lacks_is_listed_as_not_checked() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	_result(checks, [], 7, false, [{"check": "vertical_radius.min", "limit": "vertical_radius.min"}])
	assert_bool(list.footer_toggle().visible).is_true()
	assert_str(list.footer_toggle().text).is_equal("▸ Not checked")
	assert_str(list.footer_toggle().tooltip_text).ends_with("Not checked: 1")
	list.size.x = 236.0  # T-315: in a panel too narrow for the words the number stands for them, not a cut word
	assert_str(list.footer_toggle().text).is_equal("▸ 1")
	list.size.x = 320.0
	assert_str(list.footer_toggle().text).is_equal("▸ Not checked")
	list.footer_toggle().pressed.emit()
	assert_str(list.footer_text()).is_equal("Minimum vertical radius: the pack sets no limit")
	assert_array(list.shown()).is_empty()


## T-297: a mode with no pack of its own is one line that names the mode; the pack's own gaps stay as they were.
func test_a_mode_without_a_pack_is_one_line_that_names_it() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	_result(checks, [], 7, false, [
		{"check": "cant.max", "limit": "cant.max", "reason": "no_pack", "mode": "road_service"},
		{"check": "radius.min", "limit": "radius.min", "reason": "no_pack", "mode": "road_service"},
		{"check": "vertical_radius.min", "limit": "vertical_radius.min", "reason": "no_limit"}])
	list.footer_toggle().pressed.emit()
	assert_str(list.footer_text()).is_equal(
		"Minimum vertical radius: the pack sets no limit\n%s: no rule pack is active for this mode (checks not run: 2)"
		% ChecksSession.mode_title("road_service"))


## T-252: a check that left out a junction's generated legs says so in the footer, not that the pack lacks a limit.
func test_a_check_that_left_out_a_junctions_legs_says_so() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	var entry := {"check": "vertical_radius.min", "limit": "vertical_radius.min", "reason": "junction_geometry", "objects": ["leg"]}
	_result(checks, [], 7, false, [entry])
	list.footer_toggle().pressed.emit()
	assert_str(list.footer_text()).is_equal("Minimum vertical radius: a junction's legs, whose geometry is the family's")


## T-254: a check that reads a corridor no design has built yet says so in the footer, not that the pack lacks a limit.
func test_a_check_without_a_corridor_build_says_so() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	var entry := {"check": "earthworks.cut_slope", "limit": "checks.corridor_not_built", "reason": "corridor_not_built", "objects": []}
	_result(checks, [], 7, false, [entry])
	list.footer_toggle().pressed.emit()
	assert_str(list.footer_text()).is_equal("Maximum cut slope: no corridor of the design is built yet")


## T-261: an entry that names the design without a build, such as the owner of a double track's other track, names it in the footer.
func test_a_check_without_a_corridor_build_names_its_design() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	var entry := {"check": "earthworks.cut_slope", "limit": "checks.corridor_not_built", "reason": "corridor_not_built", "objects": [DESIGN_A]}
	_result(checks, [], 7, false, [entry])
	list.footer_toggle().pressed.emit()
	assert_str(list.footer_text()).is_equal("Maximum cut slope: no corridor of Alpha is built yet")


## T-317: a corridor that is out of date and a terrain that is not available are their own reasons, not a missing build.
func test_a_check_says_why_its_corridor_is_not_read() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	list.footer_toggle().pressed.emit()
	for said: Array in [["corridor_stale", [DESIGN_A], "Maximum cut slope: the corridor of Alpha is out of date"],
			["corridor_stale", [], "Maximum cut slope: the corridor is out of date; build it again"],
			["no_terrain", [DESIGN_A], "Maximum cut slope: a terrain of the project is not available; see Data sources"]]:
		_result(checks, [], 7, false, [{"check": "earthworks.cut_slope", "limit": "checks." + String(said[0]), "reason": said[0], "objects": said[1]}])
		assert_str(list.footer_text()).is_equal(said[2])
		assert_str(CheckReportView.reason_text(said[0])).is_not_equal(said[0])


## With no pack active the list says so, offers the four example packs, says they carry made-up values and that the project's own pack
## governs; pressing one sends one `rules.set_active` of its hash.
func test_with_no_pack_the_list_offers_the_four_example_packs() -> void:
	var checks := _session()
	var packs: Array[Dictionary] = []
	for mode: String in ChecksSession.MODES:
		packs.append({"name": "example " + mode, "modes": [mode], "hash": mode + "-hash", "source": "builtin", "active_for": [], "error": null})
	packs.append({"name": "own", "modes": ["heavy_rail"], "hash": "own-hash", "source": "project", "active_for": [], "error": null})
	checks._rule_packs = packs
	var list := _list(checks)
	assert_bool(list.no_pack_box().visible).is_true()
	assert_bool(list.tree().is_visible_in_tree()).is_false()
	var text := ""
	for child: Node in list.no_pack_box().get_children():
		if child is Label:
			text += (child as Label).text + "\n"
	assert_str(text).contains("No rule pack is active")
	assert_str(text).contains("examples with made-up values")
	assert_str(text).contains("the project's own rule pack governs")
	assert_str(list.header_text()).append_failure_message("the header repeats the box").is_empty()
	var buttons := list.example_buttons()
	assert_int(buttons.size()).is_equal(4)
	_replies["rules.list"] = ChecksFakes.envelope("res", {"packs": packs, "active": [{"mode": "heavy_rail", "hash": "heavy_rail-hash", "name": "x"}]})
	buttons[0].pressed.emit()
	for frame in 60:
		if checks.has_active_pack():
			break
		await get_tree().process_frame
	var sets := _sent.filter(func(sent: Dictionary) -> bool: return sent["method"] == "rules.set_active")
	assert_array(sets.map(func(sent: Dictionary) -> Dictionary: return sent["params"])).is_equal([{"mode": "heavy_rail", "hash": "heavy_rail-hash"}])
	assert_bool(list.no_pack_box().visible).is_false()


## A result older than the project is "stale" whether or not a pack is still active: a pack switched off does not make the last
## run's issues current.
func test_an_old_result_is_stale_after_its_pack_is_switched_off() -> void:
	var checks := _session()
	var list := _list(checks)
	_result(checks, [ChecksFakes.issue("e", DESIGN_A, 5.0, 6.0)], 7)
	checks._known_revision = 8
	checks.changed.emit()
	assert_bool(checks.has_active_pack()).is_false()
	assert_str(list.state_text()).contains("Out of date")
	assert_str(list.header_text()).ends_with("· revision 7")


# --- notes (contract item 6) ---------------------------------------------------------------------------------------------------

## "Accept…" asks for a note and sends `checks.note`; the row takes the note from the reply and moves last, grey.
func test_accept_asks_for_a_note_and_the_row_updates_from_the_reply() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	_result(checks, [ChecksFakes.issue("x", DESIGN_A, 1.0, 2.0), ChecksFakes.issue("y", DESIGN_B, 1.0, 2.0)])
	list.select_row(0)
	assert_str(list.accept_button().text).is_equal("Accept…")
	list.accept_button().pressed.emit()
	assert_bool(list.note_dialog().visible).is_true()
	list.note_field().text = "kept by agreement"
	_replies["checks.note"] = ChecksFakes.envelope("res", {"issue_id": "x", "revision": 8, "removed": false})
	list.note_dialog().get_ok_button().pressed.emit()
	await await_millis(100)
	assert_dict(_sent[-1]).is_equal({"method": "checks.note", "params": {"issue_id": "x", "text": "kept by agreement", "accepted": true}})
	assert_array(_ids(list)).is_equal(["y", "x"])
	list.select_row(1)
	assert_str(list.details_text()).ends_with("Accepted: kept by agreement")


# --- keys (acceptance criterion 6) -----------------------------------------------------------------------------------------------

func _make_shell(shell_size := Vector2(1600.0, 900.0)) -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = shell_size
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	return shell


func _press(keycode: Key, shift := false) -> void:
	var key := InputEventKey.new()
	key.keycode = keycode
	key.physical_keycode = keycode
	key.pressed = true
	key.shift_pressed = shift
	Input.parse_input_event(key)
	await get_tree().process_frame
	var release := key.duplicate() as InputEventKey
	release.pressed = false
	Input.parse_input_event(release)
	await get_tree().process_frame
	await get_tree().process_frame


## F6 reaches the list's rows; Down moves to the next row, Enter goes to its issue, Esc gives the keys back to the view. The arrows in
## the list never reach the transport.
func test_f6_reaches_the_list_and_arrows_enter_and_esc_work_there() -> void:
	var shell := await _make_shell()
	var checks := shell.checks()
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(_fake)
	_with_pack(checks)
	_result(checks, [ChecksFakes.issue("first", DESIGN_A, 1.0, 2.0), ChecksFakes.issue("second", DESIGN_A, 5.0, 6.0)])
	checks.go_requested.connect(func(item: Dictionary) -> void: _gone.append(item))
	shell.show_issue_list(true)
	await get_tree().process_frame
	shell.focus_regions().focus(UiShell.REGION_VIEW)
	await get_tree().process_frame
	var regions: Array[StringName] = []
	for step in 6:
		await _press(KEY_F6)
		regions.append(shell.focus_regions().current())
		if regions[-1] == UiShell.REGION_ISSUES:
			break
	assert_array(regions).contains([UiShell.REGION_ISSUES])
	assert_object(get_viewport().gui_get_focus_owner()).is_same(shell.issue_list().tree())
	await _press(KEY_RIGHT)
	await _press(KEY_LEFT)
	assert_str(String(shell.focus_regions().current())).is_equal(String(UiShell.REGION_ISSUES))
	shell.issue_list().select_row(0)
	await _press(KEY_DOWN)
	assert_str(String(shell.issue_list().selected_issue().get("id", ""))).is_equal("second")
	await _press(KEY_ENTER)
	assert_array(_gone.map(func(item: Dictionary) -> String: return String(item["id"]))).is_equal(["second"])
	await _press(KEY_ESCAPE)
	assert_str(String(shell.focus_regions().current())).is_equal(String(UiShell.REGION_VIEW))


## The Checks group's count button opens and closes the list; the list, shown, takes the lower part of the Inspector's column in both
## styles, and its details wrap rather than cut their sentence.
func test_the_count_button_opens_the_list_under_the_inspector() -> void:
	var shell := await _make_shell()
	var checks := shell.checks()
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(_fake)
	_with_pack(checks)
	var accepted := ChecksFakes.issue("a", DESIGN_A, 1.0, 2.0)
	accepted["accepted"] = true
	_result(checks, [ChecksFakes.issue("e", DESIGN_A, 5.0, 6.0), ChecksFakes.issue("w", DESIGN_A, 5.0, 6.0, "warning"), accepted])
	var group := shell.ribbon().checks_group()
	assert_str(group.count_button().text).contains("2")
	assert_bool(shell.is_issue_list_open()).is_false()
	group.count_button().pressed.emit()
	await get_tree().process_frame
	assert_bool(shell.is_issue_list_open()).is_true()
	var panel := shell.issues_panel().get_global_rect()
	var inspector := (shell._panels[UiShell.PANEL_INSPECTOR] as Control).get_global_rect()
	assert_float(panel.position.x).is_equal_approx(inspector.position.x, 0.5)
	assert_float(panel.position.y).is_greater_equal(inspector.end.y - 0.5)
	var details := shell.issue_list().details_pane().get_child(0) as Label
	assert_int(details.autowrap_mode).is_equal(TextServer.AUTOWRAP_WORD_SMART)
	shell.apply_preset(&"sandbox")
	await get_tree().process_frame
	panel = shell.issues_panel().get_global_rect()
	inspector = (shell._panels[UiShell.PANEL_INSPECTOR] as Control).get_global_rect()
	assert_float(panel.position.x).is_equal_approx(inspector.position.x, 0.5)
	assert_float(panel.size.x).is_equal_approx(inspector.size.x, 0.5)
	assert_float(panel.position.y).is_greater(inspector.end.y)
	assert_float(panel.size.y).is_greater(200.0)
	group.count_button().pressed.emit()
	await get_tree().process_frame
	assert_bool(shell.is_issue_list_open()).is_false()


## T-301: a mode of the project's designs without a pack is named first in the list, with the bundled packs that would serve it, and
## "The checks found nothing" is never said when no design was checked.
func test_a_mode_without_a_pack_is_named_first_with_its_bundled_packs() -> void:
	var checks := _session()
	var tram := {"name": "Tram pack", "modes": ["light_rail_tram"], "hash": "tram-hash", "source": "bundled", "active_for": [], "error": null}
	var rail := {"name": "Rail pack", "modes": ["heavy_rail"], "hash": "rail-hash", "source": "bundled", "active_for": [], "error": null}
	checks._rule_packs = [tram, rail] as Array[Dictionary]
	var list := _list(checks)
	assert_str(list.unserved_text()).is_equal(
		"Not checked: no active rule pack for Heavy rail\nNot checked: no active rule pack for Tram")
	_with_pack(checks)
	_result(checks, [])
	assert_str(list.unserved_text()).is_equal("Not checked: no active rule pack for Tram")
	assert_int((list.find_child("Unserved", true, false) as Control).get_index()).is_less(list.split().get_index())
	assert_str(list.empty_text()).append_failure_message("the heavy rail design was checked").is_equal("The checks found nothing.")
	Session._alignments = Session._alignments.slice(1)
	list.refresh()
	assert_str(list.empty_text()).append_failure_message("only a tram design, and no pack for it").is_empty()
	var buttons := list.bundled_buttons()
	assert_array(buttons.map(func(button: Button) -> String: return button.text)).is_equal(["Use Tram pack"])
	buttons[0].pressed.emit()
	await get_tree().process_frame
	var sets := _sent.filter(func(sent: Dictionary) -> bool: return sent["method"] == "rules.set_active")
	assert_array(sets.map(func(sent: Dictionary) -> Dictionary: return sent["params"])).is_equal([{"mode": "light_rail_tram", "hash": "tram-hash"}])
	Session._alignments = [] as Array[Dictionary]
	list.refresh()
	assert_bool((list.find_child("Unserved", true, false) as Control).visible).is_false()


## T-264 contract 6: an empty list says the checks found nothing once they ran with nothing to report; before a run it says they have
## not run, and with issues that the filters hide it says so. With no pack active the no-pack box speaks instead.
func test_an_empty_list_says_the_checks_found_nothing() -> void:
	var checks := _session()
	var list := _list(checks)
	assert_str(list.empty_text()).append_failure_message("the no-pack box speaks").is_empty()
	_with_pack(checks)
	list.refresh()
	assert_str(list.empty_text()).is_equal("The checks have not run yet.")
	_result(checks, [])
	assert_str(list.empty_text()).is_equal("The checks found nothing.")
	_result(checks, [ChecksFakes.issue("r", DESIGN_A, 1.0, 2.0)])
	assert_str(list.empty_text()).is_empty()
	list.set_filter("severity", "info")
	assert_str(list.empty_text()).is_equal("No issue matches the filters.")
	list.set_filter("severity", IssueList.ANY)
	assert_str(list.empty_text()).is_empty()


# --- the details under the divider (T-289, F412) ---------------------------------------------------------------------------------

## The rows whose whole height shows in the tree.
func _rows_in_view(list: IssueList) -> Array[int]:
	var tree := list.tree()
	var top := float(tree.get_theme_stylebox(&"panel").get_margin(SIDE_TOP))
	var bottom := tree.size.y - tree.get_theme_stylebox(&"panel").get_margin(SIDE_BOTTOM)
	var shown: Array[int] = []
	for index in tree.get_root().get_child_count():
		var area := tree.get_item_area_rect(tree.get_root().get_child(index), 0)  # the scroll is in it already
		if area.position.y >= top - 1.0 and area.end.y <= bottom + 1.0:
			shown.append(index)
	return shown


func _many(count: int) -> Array:
	var issues: Array = []
	for index in count:
		issues.append(ChecksFakes.issue("i%02d" % index, DESIGN_A, 100.0 * index, 100.0 * index + 20.0))
	return issues


## At 1280 x 800, in both presets, the list shows at least six whole rows beside the details, a selected row shows whole wherever it
## is, and the dock needs no scroll bar of its own.
func test_at_1280_the_list_shows_six_issues_and_a_selected_row_whole() -> void:
	var shell := await _make_shell(Vector2(1280.0, 800.0))
	var checks := shell.checks()
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(_fake)
	_with_pack(checks)
	_result(checks, _many(30), 7, false, [{"check": "vertical_radius.min", "limit": "vertical_radius.min"}])
	shell.show_issue_list(true)
	var list := shell.issue_list()
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		for frame in 4:
			await get_tree().process_frame
		assert_int(_rows_in_view(list).size()).append_failure_message("%s: list %s, tree %s, details %s" % [
			preset, list.size, list.tree().size, list.details_pane().size]).is_greater_equal(6)
		assert_float(list.get_combined_minimum_size().y).is_less_equal(list.size.y + 0.5)
		assert_bool(list.split().vertical).is_true()
		for index: int in [17, 29, 5, 0]:
			list.select_row(index)
			await get_tree().process_frame
			await get_tree().process_frame
			assert_array(_rows_in_view(list)).append_failure_message("%s: row %d is not whole in view" % [preset, index]).contains([index])


## The divider moves the details' height, the settings keep it, and a list made later starts with it; a wide list puts the details beside
## the rows with a size of its own.
func test_the_divider_keeps_its_place_and_a_wide_list_puts_the_details_beside_the_rows() -> void:
	var checks := _session()
	_with_pack(checks)
	var list := _list(checks)
	_result(checks, _many(30))
	await get_tree().process_frame
	await get_tree().process_frame
	assert_float(list.details_pane().size.y).is_equal_approx(IssueList.DETAILS_PX.y, 1.0)
	var kept: Array[Vector2] = []
	list.details_resized.connect(func(sizes: Vector2) -> void: kept.append(sizes))
	list.select_row(20)
	list.split().split_offset -= 90
	await get_tree().process_frame
	list.split().drag_ended.emit()
	await get_tree().process_frame
	assert_float(kept[-1].y).is_equal_approx(IssueList.DETAILS_PX.y + 90.0, 1.0)
	assert_float(kept[-1].x).is_equal(0.0)
	assert_array(_rows_in_view(list)).contains([20])
	list.size = Vector2(900.0, 400.0)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(list.split().vertical).is_false()
	assert_float(list.details_pane().size.x).is_equal_approx(IssueList.DETAILS_PX.x, 1.0)
	assert_float(list.details_pane().global_position.x).is_greater(list.tree().get_global_rect().end.x - 1.0)
	list.size = Vector2(320.0, 600.0)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_float(list.details_pane().size.y).is_equal_approx(IssueList.DETAILS_PX.y + 90.0, 1.0)
	var path := "user://t289_details_%d.cfg" % Time.get_ticks_usec()
	var settings := UserSettings.new(path)
	settings.set_issue_details_size(Vector2(NAN, 10.0))
	settings.set_issue_details_size(Vector2(-1.0, 10.0))
	assert_vector(settings.issue_details_size()).is_equal(Vector2.ZERO)
	settings.set_issue_details_size(kept[-1])
	settings.save()
	assert_vector(UserSettings.new(path).issue_details_size()).is_equal_approx(kept[-1], Vector2.ONE * 0.01)
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))

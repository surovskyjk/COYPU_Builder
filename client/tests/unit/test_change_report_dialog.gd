extends GdUnitTestSuite
## The change report of a re-import (T-156 B1): the summary line and its thousands, the three tabs and their counts, each item's text, the
## "· your change" marker, the cut key and its tooltip, the truncation line, the orphaned overrides, the item without an anchor, and the
## fly-to of a double-click or Enter. The dialog is a plain window here; no backend is involved.

const _ADDED_ITEM := {"key": "b-new", "id": "g-added-0001", "subclass": "building", "anchor": [1.0, 2.0, -3.0]}
const _CHANGED_ITEM := {"key": "b-changed", "id": "g-changed-0002", "subclass": "building", "anchor": [4.0, 5.0, -6.0]}
const _REMOVED_ITEM := {"key": "b-old", "id": "g-removed-0003", "subclass": "building", "anchor": [7.0, 8.0, -9.0]}
const _ANCHORLESS_ITEM := {"key": "b-lost", "id": "g-lost-0004", "subclass": "building", "anchor": null}
const _NOT_KNOWN_SENTENCE := "Its position is not known: it was found removed when the project was opened."

var _targets: Array[Dictionary] = []
var _dialog: ChangeReportDialog


func before_test() -> void:
	_targets = []
	_dialog = ChangeReportDialog.new()
	add_child(_dialog)
	auto_free(_dialog)
	_dialog.fly_to_requested.connect(_record_target)


func _record_target(target: Dictionary) -> void:
	_targets.append(target)


func _report(extra: Dictionary = {}) -> Dictionary:
	var report := {
		"added": [_ADDED_ITEM],
		"changed": [_CHANGED_ITEM],
		"removed": [_REMOVED_ITEM],
		"added_count": 1,
		"changed_count": 1,
		"removed_count": 1,
		"unchanged_count": 2140,
		"orphaned_count": 0,
		"orphaned_overrides": [],
		"truncated": false,
	}
	report.merge(extra, true)
	return report


func _override(object_id: String, hidden: bool, height: Variant, note: String) -> Dictionary:
	return {"object_id": object_id, "source_id": "s-buildings", "hidden": hidden, "height_m": height, "note": note}


func test_the_summary_line_groups_thousands_with_a_space() -> void:
	assert_str(ChangeReportDialog.summary_line(_report())).is_equal("1 added, 1 changed, 1 removed, 2 140 unchanged")


func test_grouped_counts_use_a_space_every_three_digits() -> void:
	assert_str(ChangeReportDialog.grouped(0)).is_equal("0")
	assert_str(ChangeReportDialog.grouped(999)).is_equal("999")
	assert_str(ChangeReportDialog.grouped(1000)).is_equal("1 000")
	assert_str(ChangeReportDialog.grouped(2001)).is_equal("2 001")
	assert_str(ChangeReportDialog.grouped(1234567)).is_equal("1 234 567")
	assert_str(ChangeReportDialog.grouped(-2140)).is_equal("-2 140")


func test_a_key_of_forty_characters_is_kept_and_a_longer_one_is_cut_with_an_ellipsis() -> void:
	var exact := "k".repeat(40)
	assert_str(ChangeReportDialog.cut_key(exact)).is_equal(exact)
	assert_str(ChangeReportDialog.cut_key("x".repeat(41))).is_equal("x".repeat(40) + "…")


func test_an_item_reads_subclass_then_key_and_the_key_alone_without_a_subclass() -> void:
	assert_str(ChangeReportDialog.item_label({"key": "b-1", "subclass": "building"}, false)).is_equal("building · b-1")
	assert_str(ChangeReportDialog.item_label({"key": "b-1", "subclass": null}, false)).is_equal("b-1")
	assert_str(ChangeReportDialog.item_label({"key": "b-1", "subclass": ""}, false)).is_equal("b-1")


func test_a_changed_object_the_user_overrode_ends_with_your_change() -> void:
	assert_str(ChangeReportDialog.item_label({"key": "b-1", "subclass": "building"}, true)).is_equal("building · b-1 · your change")


func test_the_tabs_carry_their_counts_and_the_window_its_source_name() -> void:
	_dialog.show_report("Harbour", _report({"added": [_ADDED_ITEM, _ADDED_ITEM], "added_count": 2}), [], true)
	assert_str(_dialog.tab_title(0)).is_equal("Added (2)")
	assert_str(_dialog.tab_title(1)).is_equal("Changed (1)")
	assert_str(_dialog.tab_title(2)).is_equal("Removed (1)")
	assert_int(_dialog.item_count(0)).is_equal(2)
	assert_str(_dialog.window_title()).is_equal("Changes in “Harbour”")


func test_the_summary_and_the_items_are_drawn() -> void:
	_dialog.show_report("Harbour", _report(), [], true)
	assert_str(_dialog.summary_text()).is_equal("1 added, 1 changed, 1 removed, 2 140 unchanged")
	assert_str(_dialog.item_text(0, 0)).is_equal("building · b-new")
	assert_str(_dialog.item_text(1, 0)).is_equal("building · b-changed")
	assert_str(_dialog.item_text(2, 0)).is_equal("building · b-old")
	assert_str(_dialog.item_tooltip(0, 0)).is_equal("b-new")


func test_a_long_key_is_cut_in_its_row_and_the_full_key_is_in_the_tooltip() -> void:
	var long_key := "q".repeat(50)
	_dialog.show_report("Harbour", _report({"added": [{"key": long_key, "id": "g-long", "subclass": "building", "anchor": [0.0, 0.0, 0.0]}]}), [], true)
	assert_str(_dialog.item_text(0, 0)).is_equal("building · " + "q".repeat(40) + "…")
	assert_str(_dialog.item_tooltip(0, 0)).is_equal(long_key)


func test_a_changed_object_with_an_override_carries_your_change_and_the_others_do_not() -> void:
	var overrides: Array[Dictionary] = [_override("g-changed-0002", true, null, "")]
	_dialog.show_report("Harbour", _report(), overrides, true)
	assert_str(_dialog.item_text(1, 0)).is_equal("building · b-changed · your change")
	assert_str(_dialog.item_text(0, 0)).is_equal("building · b-new")


func test_the_truncation_line_shows_only_when_a_list_was_cut() -> void:
	_dialog.show_report("Harbour", _report(), [], true)
	assert_bool(_dialog.truncated_shown()).is_false()
	# The wire's flag names no list: the count of a tab against the rows it lists says which one was cut (T-156 B1, fix round 6).
	_dialog.show_report("Harbour", _report({"truncated": true}), [], true)
	assert_bool(_dialog.truncated_shown()).is_false()


## One cut tab and one whole tab: the line is drawn while the cut tab is in front and not while the whole one is (T-156 B1, fix round 6).
func test_the_truncation_line_follows_the_tab_in_front_one_cut_and_one_whole() -> void:
	var tabs := _dialog.find_child("Tabs", true, false) as TabContainer
	_dialog.show_report("Harbour", _report({"changed_count": 2993}), [], true)
	tabs.current_tab = 0
	assert_bool(_dialog.truncated_shown()).is_false()
	tabs.current_tab = 1
	assert_bool(_dialog.truncated_shown()).is_true()
	tabs.current_tab = 2
	assert_bool(_dialog.truncated_shown()).is_false()
	tabs.current_tab = 1
	assert_bool(_dialog.truncated_shown()).is_true()


func test_the_orphaned_overrides_are_listed_with_what_they_were() -> void:
	var report := _report({"orphaned_count": 2, "orphaned_overrides": ["g-gone-0001", "g-gone-0002"]})
	var overrides: Array[Dictionary] = [_override("g-gone-0001", true, null, "to demolish"), _override("g-gone-0002", false, 15.0, "")]
	_dialog.show_report("Harbour", report, overrides, true)
	assert_array(Array(_dialog.orphan_lines())).contains_exactly(["hidden · to demolish", "height 15.0 m · Object g-gone-0"])


func test_orphans_missing_from_the_detail_are_counted_after_the_listed_ones() -> void:
	var report := _report({"orphaned_count": 3, "orphaned_overrides": ["g-gone-0001"]})
	var overrides: Array[Dictionary] = [_override("g-gone-0001", true, null, "")]
	_dialog.show_report("Harbour", report, overrides, true)
	assert_array(Array(_dialog.orphan_lines())).contains_exactly(
		["hidden · Object g-gone-0", "2 more of your changes were on removed objects and were dropped with them."]
	)


func test_a_report_read_later_says_only_how_many_overrides_were_dropped() -> void:
	_dialog.show_report("Harbour", _report({"orphaned_count": 3}), [], false)
	assert_array(Array(_dialog.orphan_lines())).contains_exactly(
		["3 of your changes were on removed objects and were dropped with them."]
	)


func test_without_orphans_the_section_is_not_drawn() -> void:
	_dialog.show_report("Harbour", _report(), [], true)
	assert_bool(_dialog.orphan_lines().is_empty()).is_true()


func test_an_object_whose_position_is_not_known_says_so_and_does_not_fly() -> void:
	_dialog.show_report("Harbour", _report({"removed": [_ANCHORLESS_ITEM], "removed_count": 1}), [], true)
	assert_str(_dialog.item_tooltip(2, 0)).contains(_NOT_KNOWN_SENTENCE)
	_dialog.activate_item(2, 0)
	assert_int(_targets.size()).is_equal(0)


func test_activating_an_item_flies_to_its_anchor_with_its_id_and_mode() -> void:
	_dialog.show_report("Harbour", _report(), [], true)
	_dialog.activate_item(0, 0)
	assert_int(_targets.size()).is_equal(1)
	assert_str(String(_targets[0]["id"])).is_equal("g-added-0001")
	assert_str(String(_targets[0]["mode"])).is_equal("added")
	assert_str(String(_targets[0]["key"])).is_equal("b-new")
	assert_vector(_targets[0]["anchor"]).is_equal(Vector3(1.0, 2.0, -3.0))


func test_a_removed_item_flies_to_where_it_was_as_removed() -> void:
	_dialog.show_report("Harbour", _report(), [], true)
	_dialog.activate_item(2, 0)
	assert_str(String(_targets[0]["mode"])).is_equal("removed")
	assert_vector(_targets[0]["anchor"]).is_equal(Vector3(7.0, 8.0, -9.0))


func test_the_list_activation_signal_is_the_double_click_and_enter() -> void:
	_dialog.show_report("Harbour", _report(), [], true)
	_dialog.list_of(1).item_activated.emit(0)
	assert_int(_targets.size()).is_equal(1)
	assert_str(String(_targets[0]["mode"])).is_equal("changed")


func test_the_window_does_not_block_the_application() -> void:
	_dialog.show_report("Harbour", _report(), [], true)
	assert_bool(_dialog.exclusive).is_false()
	assert_bool(_dialog.visible).is_true()


func test_a_new_report_window_starts_hidden_so_it_takes_no_input() -> void:
	assert_bool(_dialog.visible).is_false()


func test_a_new_hidden_objects_window_starts_hidden_so_it_takes_no_input() -> void:
	var hidden := HiddenObjectsDialog.new()
	add_child(hidden)
	auto_free(hidden)
	assert_bool(hidden.visible).is_false()


func test_a_long_report_is_capped_at_60_percent_of_the_view_height_and_420_wide() -> void:
	var rect := ChangeReportDialog.placement_for(Rect2(0.0, 0.0, 1600.0, 900.0), 5000.0)
	assert_int(rect.size.x).is_equal(420)
	assert_int(rect.size.y).is_equal(540)

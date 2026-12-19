extends GdUnitTestSuite
## The comparison and the station ranges (T-214 B, contracts 7 and 8, acceptance criterion 6 and the breakpoints mutant): **Compare
## with…** lists the other variants and reads `quantities.compare` with the shown variant as A; the Compare tab shows the backend's A, B
## and difference through Fmt, ΔAmount unchanged, and marks a row in B only as the Compare dialog marks an added object; the breakpoints
## bar appears with the station-range key, sends `breakpoints` with each read, adds a station typed or at the station cursor, and keeps
## the breakpoints per project in the user settings, never in the document.

const VARIANT_A := "0b1c2d3e-0000-4000-8000-000000000001"
const VARIANT_B := "0b1c2d3e-0000-4000-8000-000000000002"
const TRACK_A := "1a2b3c4d-0000-4000-8000-00000000000a"
const PROJECT := "7f000000-0000-4000-8000-000000000001"
const TURNOUT := "9a000000-0000-4000-8000-000000000001"
const MAST := "5e000000-0000-4000-8000-000000000001"
const LIST := "aa11000000000000000000000000000000000000000000000000000000000000"

var _sent: Array[Dictionary] = []
var _active: Variant = null
var _saved := {}


func before_test() -> void:
	_sent.clear()
	_active = null
	_saved = {"_variants": Session.get("_variants"), "_alignments": Session.get("_alignments"), "_active_variant": Session.get("_active_variant"),
		"_project_id": Session.get("_project_id")}
	var variants: Array[Dictionary] = [{"id": VARIANT_A, "name": "Base"}, {"id": VARIANT_B, "name": "With turnout"}]
	Session.set("_variants", variants)
	Session.set("_active_variant", VARIANT_A)
	var alignments: Array[Dictionary] = [{"alignment_id": TRACK_A, "name": "Main line", "mode": "heavy_rail", "station_start": 0.0,
		"station_end": 4318.26, "length": 4318.26, "design": true}]
	Session.set("_alignments", alignments)
	Session.set("_project_id", PROJECT)


func after_test() -> void:
	for key: String in _saved:
		Session.set(key, _saved[key])


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"quantities.get":
			return ChecksFakes.envelope("res", _quantities(params))
		"quantities.compare":
			return ChecksFakes.envelope("res", _compare(params))
		"pricelist.list":
			return ChecksFakes.envelope("res", {"lists": [], "builtin": [{"hash": LIST, "name": "Example prices (synthetic, EUR)"}], "active": _active})
		"estimate.get":
			return ChecksFakes.envelope("res", {"variant_id": VARIANT_A, "currency": "EUR", "keys": params.get("group_by", []), "lines": [],
				"subtotals": [], "priced_total": "0.00", "adjustments": [], "total": "0.00", "unpriced": []})
	return ChecksFakes.envelope("res", {})


static func _quantities(params: Dictionary) -> Dictionary:
	var keys: Array = params.get("group_by", [])
	var total := [{"code": "track.length", "dimension": "length", "value": 4318.264719083126, "count": 3}]
	var groups: Array = [{"labels": [], "count": 1, "sums": total}]
	if keys == ["range"]:
		var split: Variant = params.get("breakpoints")
		groups = [{"labels": ["0 to 1500"], "count": 1, "sums": [{"code": "track.length", "dimension": "length", "value": 1500.0, "count": 1}]},
			{"labels": ["1500 to 3000"], "count": 1, "sums": [{"code": "track.length", "dimension": "length", "value": 1500.0, "count": 1}]},
			{"labels": ["3000 to 4318.26"], "count": 1, "sums": [{"code": "track.length", "dimension": "length", "value": 1318.264719083126,
				"count": 1}]}] if split != null else [{"labels": ["0 to 4318.26"], "count": 1, "sums": total}]
	return {"variant_id": VARIANT_A, "history_position": 3, "stale": false, "keys": keys, "count": 3, "groups": groups, "total": total,
		"not_measured": []}


## The backend's comparison of the base and the variant with a turnout: the turnout is in B only; one mast moved, the track grew.
static func _compare(params: Dictionary) -> Dictionary:
	var priced := bool(params.get("with_amounts", false))
	var sums := [
		{"code": "item.catenary_mast_h.count", "dimension": "count", "a": 50.0, "b": 50.0, "difference": 0.0},
		{"code": "junction.turnout.count", "dimension": "count", "a": 0.0, "b": 1.0, "difference": 1.0},
		{"code": "track.length", "dimension": "length", "a": 4318.264719083126, "b": 4351.507000000001, "difference": 33.24228091687502},
	]
	var rows := [
		{"lineage": TURNOUT, "code": "junction.turnout.count", "dimension": "count", "a": 0.0, "b": 1.0, "difference": 1.0},
		{"lineage": MAST, "code": "item.catenary_mast_h.count", "dimension": "count", "a": 1.0, "b": 1.0, "difference": 0.0},
	]
	var answer := {"variant_a": params["variant_a"], "variant_b": params["variant_b"], "history_position_a": 3, "history_position_b": 5,
		"stale": false, "keys": params.get("group_by", []), "groups": [{"labels": [], "sums": sums, "rows": rows}], "total": sums}
	if priced:
		answer["amounts"] = [{"labels": [], "code": "TO-R300", "name": "Turnout R300 1:9", "unit": "pcs", "quantity_a": "0.000000",
			"quantity_b": "1.000000", "amount_a": "0.00", "amount_b": "185000.00", "difference": "185000.00"}]
		answer["pricelist_hash"] = LIST
		answer["currency"] = "EUR"
		answer["amount_total_a"] = "2165922.18"
		answer["amount_total_b"] = "2380922.18"
		answer["amount_total_difference"] = "215000.00"
	return answer


func _editor() -> QuantitiesEditor:
	var editor := QuantitiesEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, null)
	editor.set_request_override(_fake)
	return editor


func _sent_of(method: String) -> Array:
	return _sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == method)


# --- the comparison (contract 8) ------------------------------------------------------------------------------------

func test_the_marks_follow_the_backend_s_values_as_the_compare_dialog_names_them() -> void:
	assert_str(QuantitiesCompareView.state_of(0.0, 1.0, 1.0)).is_equal(CompareDialog.STATE_ADDED)
	assert_str(QuantitiesCompareView.state_of(2.0, 0.0, -2.0)).is_equal(CompareDialog.STATE_REMOVED)
	assert_str(QuantitiesCompareView.state_of(2.0, 2.0, 0.0)).is_equal(CompareDialog.STATE_SAME)
	assert_str(QuantitiesCompareView.state_of(2.0, 3.0, 1.0)).is_equal(CompareDialog.STATE_CHANGED)
	assert_str(QuantitiesCompareView.difference_text(33.24228091687502, "length")).is_equal("+" + Fmt.number(33.24228091687502, 2))
	assert_str(QuantitiesCompareView.difference_text(-2.0, "count")).is_equal(QuantitiesSession.quantity_text(-2.0, "count"))


## Criterion 6, the comparison: the dropdown lists the other variant, choosing it reads `quantities.compare` with A the shown variant;
## the added turnout's row and its pair are marked as in B only; every number is the backend's through Fmt.
func test_compare_with_marks_an_added_turnout_as_only_in_b() -> void:
	var editor := _editor()
	var panel := editor.panel()
	await editor.session().refresh_pricelists()
	await editor.session().refresh()
	var choice := panel.compare_choice()
	assert_int(choice.item_count).is_equal(2)
	assert_str(choice.get_item_text(1)).is_equal("With turnout")
	assert_str(String(choice.get_item_metadata(1))).is_equal(VARIANT_B)
	await panel.choose_compare(VARIANT_B)
	assert_int(panel.tabs().current_tab).is_equal(QuantitiesPanel.TAB_COMPARE)
	var asked := _sent_of("quantities.compare")
	assert_int(asked.size()).is_equal(1)
	assert_dict(asked[0]["params"]).is_equal({"variant_a": VARIANT_A, "variant_b": VARIANT_B, "group_by": [], "filters": [],
		"with_amounts": false})
	var view := panel.compare_view()
	assert_bool(view.tree().visible).is_true()
	assert_str(view.caption_label().text).is_equal("A: Base · B: With turnout")
	var turnout := view.find_row("code", PackedStringArray(), "junction.turnout.count")
	assert_object(turnout).is_not_null()
	assert_str(String(turnout.get_metadata(QuantitiesCompareView.COL_CHANGE))).is_equal(CompareDialog.STATE_ADDED)
	assert_str(turnout.get_text(QuantitiesCompareView.COL_CHANGE)).is_equal(CompareDialog.filter_text(CompareDialog.STATE_ADDED))
	assert_str(turnout.get_text(QuantitiesCompareView.COL_A)).is_equal(QuantitiesSession.quantity_text(0.0, "count"))
	assert_str(turnout.get_text(QuantitiesCompareView.COL_B)).is_equal(QuantitiesSession.quantity_text(1.0, "count"))
	var pair := view.find_row("pair", PackedStringArray(), "junction.turnout.count", TURNOUT)
	assert_object(pair).is_not_null()
	assert_str(String(pair.get_metadata(QuantitiesCompareView.COL_CHANGE))).is_equal(CompareDialog.STATE_ADDED)
	var track := view.find_row("code", PackedStringArray(), "track.length")
	assert_str(track.get_text(QuantitiesCompareView.COL_DIFFERENCE)).is_equal("+" + QuantitiesSession.quantity_text(33.24228091687502, "length"))
	assert_str(String(track.get_metadata(QuantitiesCompareView.COL_CHANGE))).is_equal(CompareDialog.STATE_CHANGED)
	var masts := view.find_row("code", PackedStringArray(), "item.catenary_mast_h.count")
	assert_str(String(masts.get_metadata(QuantitiesCompareView.COL_CHANGE))).is_equal(CompareDialog.STATE_SAME)
	assert_int(view.rows_marked(CompareDialog.STATE_ADDED).size()).is_equal(2)
	assert_int(view.rows_marked(CompareDialog.STATE_REMOVED).size()).is_equal(0)
	assert_int(view.tree().columns).is_equal(QuantitiesCompareView.PLAIN_COLUMNS)
	# None ends the comparison.
	await panel.choose_compare("")
	assert_bool(view.empty_label().visible).is_true()
	assert_bool(editor.session().comparison().is_empty()).is_true()


## With a price list active, ΔAmount is the backend's text, unchanged, and the Total row carries its difference.
func test_with_a_price_list_the_amount_difference_is_the_backend_s_text() -> void:
	_active = LIST
	var editor := _editor()
	await editor.session().refresh_pricelists()
	await editor.session().refresh()
	await editor.panel().choose_compare(VARIANT_B)
	assert_bool(bool(_sent_of("quantities.compare")[-1]["params"]["with_amounts"])).is_true()
	var view := editor.panel().compare_view()
	assert_int(view.tree().columns).is_equal(QuantitiesCompareView.PRICED_COLUMNS)
	var line := view.find_row("amount", PackedStringArray(), "TO-R300")
	assert_str(line.get_text(QuantitiesCompareView.COL_AMOUNT)).is_equal("185000.00")
	assert_str(line.get_tooltip_text(QuantitiesCompareView.COL_AMOUNT)).is_equal("A: 0.00 EUR · B: 185000.00 EUR")
	var total := view.find_row("total", PackedStringArray())
	assert_str(total.get_text(QuantitiesCompareView.COL_AMOUNT)).is_equal("215000.00")
	assert_str(view.tree().get_column_title(QuantitiesCompareView.COL_AMOUNT)).is_equal("ΔAmount (EUR)")


func test_a_refused_comparison_is_shown_through_messages() -> void:
	var editor := _editor()
	var refusing := func(method: String, params: Dictionary) -> IpcEnvelope:
		if method == "quantities.compare":
			await get_tree().process_frame
			return ChecksFakes.envelope("err", {}, {"code": "E_NOT_FOUND", "key": "quantities.compare_missing", "args": {"variant": VARIANT_B},
				"message": "No quantities of variant %s: compute them first" % VARIANT_B})
		return await _fake(method, params)
	editor.set_request_override(refusing)
	await editor.session().refresh()
	await editor.panel().choose_compare(VARIANT_B)
	var view := editor.panel().compare_view()
	assert_bool(view.empty_label().visible).is_true()
	assert_str(view.empty_label().text).is_equal(Messages.of_error(editor.session().compare_error()))


# --- the station ranges (contract 7) --------------------------------------------------------------------------------

## The bar shows only with the station-range key; its stations go with each read, the records' read included, and split the corridor
## into three rows whose backend sums are shown as they are.
func test_the_breakpoints_go_with_every_read_and_split_the_ranges() -> void:
	var editor := _editor()
	var panel := editor.panel()
	await editor.session().refresh()
	assert_bool(panel.breakpoints_bar().visible).is_false()
	await editor.session().set_grouping(PackedStringArray(["range"]))
	assert_bool(panel.breakpoints_bar().visible).is_true()
	assert_object(_sent_of("quantities.get")[-1]["params"].get("breakpoints")).is_null()
	await editor.set_breakpoints(TRACK_A, PackedFloat64Array([3000.0, 1500.0, 1500.0]))
	var sent: Dictionary = _sent_of("quantities.get")[-1]["params"]
	assert_dict(sent["breakpoints"]).is_equal({"track": TRACK_A, "stations": [1500.0, 3000.0]})
	# The backend's labels, as `quantities.get` writes them with `{lo:g} to {hi:g}`.
	var rows := panel.table().get_root().get_children()
	assert_int(rows.size()).is_equal(4)  # three ranges and the Total
	assert_str(rows[0].get_text(QuantitiesPanel.COL_CODE)).is_equal("%s – %s" % [Fmt.station(0.0), Fmt.station(1500.0)])
	assert_str(rows[2].get_child(0).get_text(QuantitiesPanel.COL_QUANTITY)).is_equal(QuantitiesSession.quantity_text(1318.264719083126, "length"))
	var bar := panel.breakpoints_bar()
	assert_int(bar.chips().size()).is_equal(2)
	assert_str(bar.chips()[0].text).contains(Fmt.station(1500.0))
	# The records' read carries them too.
	editor.session().set("_records", {})
	await editor.session().records()
	assert_dict(_sent_of("quantities.get")[-1]["params"]["breakpoints"]).is_equal({"track": TRACK_A, "stations": [1500.0, 3000.0]})
	assert_bool(bool(_sent_of("quantities.get")[-1]["params"]["include_records"])).is_true()
	# Another key: no breakpoints are sent, and the bar hides.
	await editor.session().set_grouping(PackedStringArray(["code"]))
	assert_object(_sent_of("quantities.get")[-1]["params"].get("breakpoints")).is_null()
	assert_bool(bar.visible).is_false()


func test_a_station_is_added_typed_or_at_the_cursor_and_a_chip_removes_it() -> void:
	var editor := _editor()
	await editor.session().set_grouping(PackedStringArray(["range"]))
	var bar := editor.panel().breakpoints_bar()
	assert_bool(bar.cursor_button().disabled).is_true()
	bar.station_field().text = "1250.5"
	bar.station_field().text_changed.emit("1250.5")
	assert_bool(bar.add_typed()).is_true()
	await await_millis(40)
	assert_array(Array(editor.session().breakpoint_stations())).is_equal([1250.5])
	assert_str(editor.session().breakpoint_track()).is_equal(TRACK_A)
	assert_str(bar.station_field().text).is_equal("")
	EventBus.station_hovered.emit(TRACK_A, 2400.0, &"profile")
	assert_bool(bar.cursor_button().disabled).is_false()
	assert_bool(bar.add_at_cursor()).is_true()
	await await_millis(40)
	assert_array(Array(editor.session().breakpoint_stations())).is_equal([1250.5, 2400.0])
	# A NaN hover ends the hover but keeps the last station.
	EventBus.station_hovered.emit(TRACK_A, NAN, &"profile")
	assert_float(bar.cursor_station()).is_equal(2400.0)
	bar.chip(1250.5).pressed.emit()
	await await_millis(40)
	assert_array(Array(editor.session().breakpoint_stations())).is_equal([2400.0])


## Mutant: breakpoints stored in the document. Setting them sends no command; they are kept per project in the user settings, read back
## from its file, and restored when the project opens.
func test_the_breakpoints_are_kept_in_the_user_settings_never_in_the_document() -> void:
	var path := "user://t214b_breakpoints.cfg"
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	var settings := UserSettings.new(path)
	var editor := _editor()
	editor.set_settings(settings)
	await editor.session().set_grouping(PackedStringArray(["range"]))
	await editor.set_breakpoints(TRACK_A, PackedFloat64Array([1500.0, 3000.0]))
	var commands := _sent.filter(func(entry: Dictionary) -> bool:
		return not ["quantities.get", "estimate.get", "pricelist.list", "quantities.compare"].has(String(entry["method"])))
	assert_array(commands).is_empty()
	assert_dict(settings.quantity_breakpoints(PROJECT)).is_equal({"track": TRACK_A, "stations": PackedFloat64Array([1500.0, 3000.0])})
	var text := FileAccess.get_file_as_string(path)
	assert_str(text).contains("[quantities]")
	assert_str(text).contains("breakpoints_" + PROJECT)
	var again := UserSettings.new(path)
	assert_dict(again.quantity_breakpoints(PROJECT)).is_equal({"track": TRACK_A, "stations": PackedFloat64Array([1500.0, 3000.0])})
	assert_dict(again.quantity_breakpoints("another-project")).is_empty()
	# A project opened again gets its own breakpoints back; another project has none.
	editor.session().set_breakpoints("", PackedFloat64Array())
	editor.call("_restore_breakpoints")
	assert_array(Array(editor.session().breakpoint_stations())).is_equal([1500.0, 3000.0])
	Session.set("_project_id", "8f000000-0000-4000-8000-000000000002")
	editor.call("_restore_breakpoints")
	assert_array(Array(editor.session().breakpoint_stations())).is_empty()
	# Clearing them forgets them.
	Session.set("_project_id", PROJECT)
	await editor.set_breakpoints(TRACK_A, PackedFloat64Array())
	assert_dict(UserSettings.new(path).quantity_breakpoints(PROJECT)).is_empty()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


func test_the_settings_refuse_a_key_that_is_not_a_project_id() -> void:
	var settings := UserSettings.new("")
	settings.set_quantity_breakpoints("../x", TRACK_A, PackedFloat64Array([1.0]))
	settings.set_quantity_breakpoints(PROJECT, TRACK_A, PackedFloat64Array([1.0, NAN, INF]))
	assert_dict(settings.quantity_breakpoints("../x")).is_empty()
	assert_dict(settings.quantity_breakpoints(PROJECT)).is_equal({"track": TRACK_A, "stations": PackedFloat64Array([1.0])})

extends GdUnitTestSuite
## The Quantities panel, its group and its editor (T-214 A, contracts 2 to 5, acceptance criteria 1, 3, 8 and the mutants): every number
## shown is the backend's, through Fmt for a quantity and unchanged for money; the total rows are the backend's; the estimate's total and
## its unpriced count; the empty states; the grouping and filter bars; the group's Compute, Cancel and stale marker; the keyboard; the
## selection both ways; where the panel docks; and the ribbon's fit. The replies are a recorded Kralupy answer, as the backend wrote it,
## replayed by a fake.

const VARIANT := "0b1c2d3e-0000-4000-8000-000000000001"
const TRACK_A := "1a2b3c4d-0000-4000-8000-00000000000a"
const MAST_1 := "5e000000-0000-4000-8000-000000000001"
const MAST_2 := "5e000000-0000-4000-8000-000000000002"
const LIST := "aa11000000000000000000000000000000000000000000000000000000000000"
const KEYS: Array[String] = ["wbs:1", "track"]
const ADDON := "res://addons/coypu_quantities"

var _sent: Array[Dictionary] = []
var _replies := {}
var _active: Variant = LIST


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_active = LIST
	_replies["quantities.get"] = func(params: Dictionary) -> IpcEnvelope:
		var answer := _recorded()
		answer["keys"] = params.get("group_by", [])
		if (params.get("group_by", []) as Array).is_empty():
			answer["groups"] = [{"labels": [], "count": answer["count"], "sums": answer["total"]}]
		if bool(params.get("include_records", false)):
			answer["records"] = _records()
		return ChecksFakes.envelope("res", answer)
	_replies["estimate.get"] = func(params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", _estimate(PackedStringArray(params.get("group_by", []))))
	_replies["pricelist.list"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"lists": [], "active": _active,
			"builtin": [{"hash": LIST, "name": "Example prices (synthetic, EUR)", "currency": "EUR", "decimals": 2, "items": 30, "adjustments": 2,
			"source": "builtin", "active": _active != null, "description": ""}]})
	_replies["stage.list"] = ChecksFakes.envelope("res", {"stages": [{"id": "st-1", "name": "Stage 1", "order": 0, "planned_start": null,
		"planned_end": null, "note": "", "objects": 0}]})
	_replies["wbs.list"] = ChecksFakes.envelope("res", {"nodes": [{"id": "w2", "parent_id": null, "code": "2", "name": "Track", "explicit": 0},
		{"id": "w5", "parent_id": null, "code": "5", "name": "Overhead line", "explicit": 0}], "template_name": "Example", "template_hash": "x"})


func after_test() -> void:
	Session.selection().clear()


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params})
	var reply: Variant = _replies.get(method)
	if reply is Callable:
		reply = (reply as Callable).call(params)
	await get_tree().process_frame
	if reply is IpcEnvelope:
		return reply
	return ChecksFakes.envelope("res", {})


## A `quantities.get` answer of the Kralupy design grouped by WBS level 1 and track, recorded from the backend: the floats are its fsums.
static func _recorded() -> Dictionary:
	return {
		"variant_id": VARIANT, "history_position": 7, "stale": false, "keys": KEYS, "count": 1789,
		"groups": [
			{"labels": ["2", TRACK_A], "count": 1727, "sums": [
				{"code": "earthworks.cut", "dimension": "volume", "value": 18233.407251981023, "count": 863},
				{"code": "earthworks.fill", "dimension": "volume", "value": 9921.774360002007, "count": 863},
				{"code": "track.length", "dimension": "length", "value": 4318.264719083126, "count": 1}]},
			{"labels": ["5", TRACK_A], "count": 50, "sums": [
				{"code": "item.catenary_mast_h.count", "dimension": "count", "value": 50.0, "count": 50}]},
			{"labels": ["unassigned", "no station"], "count": 12, "sums": [
				{"code": "surface.slope.area", "dimension": "area", "value": 5120.904999999999, "count": 12}]},
		],
		"total": [
			{"code": "earthworks.cut", "dimension": "volume", "value": 18233.407251981023, "count": 863},
			{"code": "earthworks.fill", "dimension": "volume", "value": 9921.774360002007, "count": 863},
			{"code": "item.catenary_mast_h.count", "dimension": "count", "value": 50.0, "count": 50},
			{"code": "surface.slope.area", "dimension": "area", "value": 5120.904999999999, "count": 12},
			{"code": "track.length", "dimension": "length", "value": 4318.264719083126, "count": 1},
		],
		"not_measured": [{"key": "bench-1", "entity_id": "bench-1", "kind": "object", "reason": "no_measure"}],
	}


static func _line(labels: Array, code: String, name: String, unit: String, quantity: String, price: String, amount: String, count: int) -> Dictionary:
	return {"labels": labels, "code": code, "name": name, "unit": unit, "quantity": quantity, "unit_price": price, "amount": amount, "count": count}


## The `estimate.get` answers of the same result with the example list, for the three groupings the panel asks.
static func _estimate(keys: PackedStringArray) -> Dictionary:
	var by_group := {
		"cut": ["EW-CUT", "Excavation", "m3", "18233.407252", "12.00", "218800.89", 863],
		"fill": ["EW-FILL", "Embankment fill", "m3", "9921.774360", "15.00", "148826.62", 863],
		"track": ["TR-TRACK", "Track", "m", "4318.264719", "350.00", "1511392.65", 1],
		"mast": ["OL-MAST", "Catenary mast", "pcs", "50.000000", "1800.00", "90000.00", 50],
	}
	var where := {"cut": ["2", TRACK_A, "earthworks.cut"], "fill": ["2", TRACK_A, "earthworks.fill"], "track": ["2", TRACK_A, "track.length"],
		"mast": ["5", TRACK_A, "item.catenary_mast_h.count"]}
	var lines: Array = []
	var subtotals: Array = []
	for name: String in ["cut", "fill", "track", "mast"]:
		var row: Array = by_group[name]
		var place: Array = where[name]
		var labels: Array
		if keys == PackedStringArray(["code"]):
			labels = [place[2]]
		elif keys.has("code"):
			labels = place
		else:
			labels = place.slice(0, 2)
		lines.append(_line(labels, row[0], row[1], row[2], row[3], row[4], row[5], row[6]))
	if keys == PackedStringArray(KEYS):
		subtotals = [{"labels": ["2", TRACK_A], "amount": "1879020.16"}, {"labels": ["5", TRACK_A], "amount": "90000.00"}]
	return {
		"variant_id": VARIANT, "history_position": 7, "stale": false, "pricelist_hash": LIST, "pricelist_name": "Example prices (synthetic, EUR)",
		"currency": "EUR", "decimals": 2, "keys": Array(keys), "lines": lines, "subtotals": subtotals, "priced_total": "1969020.16",
		"adjustments": [{"code": "CONT", "name": "Contingency", "percent": "10.00", "applies_to": "subtotal", "base": "1969020.16",
			"amount": "196902.02"}],
		"total": "2165922.18",
		"unpriced": [{"code": "surface.slope.area", "dimension": "area", "value": "5120.905000", "count": 12},
			{"code": "item.bench.count", "dimension": "count", "value": "3.000000", "count": 3}],
		"unpriced_counts": [{"status": "new", "count": 15}], "skipped": [],
	}


static func _records() -> Array:
	var out: Array = []
	for entity: String in [MAST_1, MAST_2]:
		out.append({"entity_id": entity, "lineage": entity, "code": "item.catenary_mast_h.count", "dimension": "count", "value": 1.0,
			"track_id": TRACK_A, "s_from": 1250.0, "s_to": 1250.0, "status": "new", "stage_id": null, "wbs_code": "5", "mode": "heavy_rail",
			"source": "item:catenary_mast_h.count"})
	out.append({"entity_id": TRACK_A, "lineage": TRACK_A, "code": "track.length", "dimension": "length", "value": 4318.264719083126,
		"track_id": TRACK_A, "s_from": 0.0, "s_to": 4318.264719083126, "status": "new", "stage_id": null, "wbs_code": "2", "mode": "heavy_rail",
		"source": "track.length"})
	return out


func _editor(shell: UiShell = null) -> QuantitiesEditor:
	var editor := QuantitiesEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, shell)
	editor.set_request_override(_fake)
	editor.set_component_source(func(entity_id: String) -> Dictionary:
		if entity_id == MAST_1:
			return {"kind": SelectionState.KIND_OBJECT, "name": "Mast 1", "position": PackedFloat64Array([10.0, 2.0, -30.0])}
		if entity_id == MAST_2:
			return {"kind": SelectionState.KIND_OBJECT, "name": "Mast 2", "position": PackedFloat64Array([60.0, 1.0, -20.0])}
		return {})
	return editor


func _grouped_editor() -> QuantitiesEditor:
	var editor := _editor()
	await editor.session().refresh_pricelists()
	await editor.session().refresh_names()
	await editor.session().set_grouping(PackedStringArray(KEYS))
	return editor


func _code_rows(item: TreeItem, found: Array[TreeItem]) -> void:
	for child: TreeItem in item.get_children():
		var meta: Variant = child.get_metadata(QuantitiesPanel.COL_CODE)
		if meta is Dictionary and not String(meta.get("code", "")).is_empty() and child.get_parent().get_metadata(QuantitiesPanel.COL_CODE) is Dictionary \
				and String((child.get_parent().get_metadata(QuantitiesPanel.COL_CODE) as Dictionary).get("code", "")).is_empty():
			found.append(child)
		_code_rows(child, found)


## Starts the coroutine `run` without waiting for it; the returned Dictionary gets `envelope` and `over` when it ends.
func _start(run: Callable) -> Dictionary:
	var state := {"over": false, "envelope": null}
	var body := func() -> void:
		state["envelope"] = await run.call()
		state["over"] = true
	body.call()
	return state


func _finished(state: Dictionary) -> IpcEnvelope:
	while not state["over"]:
		await get_tree().process_frame
	return state["envelope"]


func _key(keycode: Key, shift := false) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = true
	event.shift_pressed = shift
	return event


# --- acceptance criterion 1: no client arithmetic -------------------------------------------------------------------

## Every quantity shown equals the backend's value through Fmt with its unit's decimals, every amount the backend's text, and each group
## sits under its levels.
func test_every_number_shown_is_the_backend_s_value_through_fmt() -> void:
	var editor := await _grouped_editor()
	var panel := editor.panel()
	var answer := _recorded()
	var rows: Array[TreeItem] = []
	_code_rows(panel.table().get_root(), rows)
	var checked := 0
	for group: Dictionary in answer["groups"]:
		for item: Dictionary in group["sums"]:
			var row := panel.find_row(PackedStringArray(group["labels"]), String(item["code"]))
			assert_object(row).append_failure_message("%s %s" % [group["labels"], item["code"]]).is_not_null()
			assert_str(row.get_text(QuantitiesPanel.COL_QUANTITY)).is_equal(
				Fmt.number(float(item["value"]), QuantitiesSession.decimals_of(String(item["dimension"]))))
			assert_str(row.get_text(QuantitiesPanel.COL_UNIT)).is_equal(QuantitiesSession.unit_text(String(item["dimension"])))
			checked += 1
	for item: Dictionary in answer["total"]:
		var row := panel.find_row(PackedStringArray(), String(item["code"]), true)
		assert_str(row.get_text(QuantitiesPanel.COL_QUANTITY)).is_equal(
			Fmt.number(float(item["value"]), QuantitiesSession.decimals_of(String(item["dimension"]))))
		checked += 1
	assert_int(rows.size()).is_equal(checked)
	# The amounts: a code's line, a group's subtotal and the total row's priced total, each the backend's text.
	var cut := panel.find_row(PackedStringArray(["2", TRACK_A]), "earthworks.cut")
	assert_str(cut.get_text(QuantitiesPanel.COL_UNIT_PRICE)).is_equal("12.00")
	assert_str(cut.get_text(QuantitiesPanel.COL_AMOUNT)).is_equal("218800.89")
	assert_str(panel.find_row(PackedStringArray(), "track.length", true).get_text(QuantitiesPanel.COL_AMOUNT)).is_equal("1511392.65")
	assert_str(panel.find_row(PackedStringArray(["2", TRACK_A]), "").get_text(QuantitiesPanel.COL_AMOUNT)).is_equal("1879020.16")
	assert_str(panel.total_row().get_text(QuantitiesPanel.COL_AMOUNT)).is_equal("1969020.16")
	# The levels: WBS 2 holds the track's group, with the node's name and the design's id shortened.
	var level := panel.find_row(PackedStringArray(["2"]), "")
	assert_str(level.get_text(QuantitiesPanel.COL_CODE)).is_equal("2 Track")
	assert_str(panel.find_row(PackedStringArray(["unassigned"]), "").get_text(QuantitiesPanel.COL_CODE)).is_equal("Unassigned")
	assert_str(panel.find_row(PackedStringArray(["unassigned", "no station"]), "").get_text(QuantitiesPanel.COL_CODE)).is_equal("No station")
	assert_str(panel.footer_label().text).contains("1 ")
	assert_bool(panel.footer_label().visible).is_true()


## Mutant "the total row computed in GDScript": the Total row shows the backend's `total`, even where it is not the sum of the groups.
func test_the_total_row_is_the_backend_s_total_never_a_sum_of_the_groups() -> void:
	var recorded := _replies["quantities.get"] as Callable
	_replies["quantities.get"] = func(params: Dictionary) -> IpcEnvelope:
		var envelope := recorded.call(params) as IpcEnvelope
		for item: Dictionary in envelope.result["total"]:
			if item["code"] == "earthworks.cut":
				item["value"] = 77.5
		return envelope
	var editor := await _grouped_editor()
	var row := editor.panel().find_row(PackedStringArray(), "earthworks.cut", true)
	assert_str(row.get_text(QuantitiesPanel.COL_QUANTITY)).is_equal(Fmt.number(77.5, 2))
	assert_str(editor.panel().total_row().get_text(QuantitiesPanel.COL_CODE)).is_equal("Total")


## The static check of T-190's kind: no script of the addon accumulates a value with `+=` or `x = x + …` on a quantity, an amount, a
## total, a sum or a price, and none parses an amount to a number.
func test_the_addon_adds_no_quantity_or_amount() -> void:
	var accumulates := RegEx.create_from_string("\\+=|\\b(\\w+)\\s*=\\s*\\1\\s*\\+")
	var money_words := RegEx.create_from_string("(?i)value|amount|total|quantit|sum|price|subtotal")
	var parses := RegEx.create_from_string("(?i)(float\\(|to_float\\(\\)|str_to_var)[^\\n]*(amount|price|total|money)|(amount|price|total)[^\\n]*\\.to_float\\(")
	var hits := PackedStringArray()
	var scripts := 0
	for file in DirAccess.get_files_at(ADDON):
		if not file.ends_with(".gd"):
			continue
		scripts += 1
		var lines := FileAccess.get_file_as_string(ADDON.path_join(file)).split("\n")
		for number in lines.size():
			var line := lines[number]
			if line.strip_edges().begins_with("#"):
				continue
			if (accumulates.search(line) != null and money_words.search(line) != null) or parses.search(line) != null:
				hits.append("%s:%d: %s" % [file, number + 1, line.strip_edges()])
	# Part A's four and Part B's five: the WBS editor, the breakpoints bar, the comparison, the export dialog and the Inspector row; T-322's
	# four: the measuring rules' words, their dialog and its drawing, and the Inspector's Volumes.
	assert_int(scripts).append_failure_message("the addon's scripts were not found").is_equal(13)
	assert_array(Array(hits)).append_failure_message("arithmetic on a quantity or an amount: %s" % ", ".join(hits)).is_empty()


# --- acceptance criterion 3: the estimate -----------------------------------------------------------------------------

func test_the_estimate_tab_shows_the_backend_s_lines_total_and_unpriced_count() -> void:
	var editor := await _grouped_editor()
	var panel := editor.panel()
	var found := editor.session().estimate()
	assert_str(panel.estimate_row("total").get_text(QuantitiesPanel.COL_AMOUNT)).is_equal(String(found["total"]))
	assert_str(panel.estimate_row("priced_total").get_text(QuantitiesPanel.COL_AMOUNT)).is_equal("1969020.16")
	assert_str(panel.estimate_row("adjustment", "CONT").get_text(QuantitiesPanel.COL_AMOUNT)).is_equal("196902.02")
	assert_str(panel.estimate_row("line", "EW-FILL").get_text(QuantitiesPanel.COL_QUANTITY)).is_equal(Fmt.number(9921.77436, 2))
	assert_str(panel.estimate_row("subtotal").get_text(QuantitiesPanel.COL_AMOUNT)).is_equal("1879020.16")
	var unpriced: Array = found["unpriced"]
	assert_str(panel.tabs().get_tab_title(QuantitiesPanel.TAB_ESTIMATE)).is_equal("Estimate · %s unpriced" % Fmt.count(unpriced.size()))
	assert_int(panel.estimate_row("unpriced").get_child_count()).is_equal(unpriced.size())
	assert_str(panel.estimate_row("unpriced_code", "surface.slope.area").get_text(QuantitiesPanel.COL_QUANTITY)).is_equal(Fmt.number(5120.905, 2))


## Mutant "money parsed to float and formatted": an amount no float holds is shown exactly as the backend wrote it.
func test_money_is_never_parsed_to_a_float() -> void:
	var priced := _replies["estimate.get"] as Callable
	_replies["estimate.get"] = func(params: Dictionary) -> IpcEnvelope:
		var envelope := priced.call(params) as IpcEnvelope
		envelope.result["total"] = "98765432109876543.21"
		envelope.result["priced_total"] = "0.10"
		for line: Dictionary in envelope.result["lines"]:
			if line["code"] == "EW-CUT":
				line["amount"] = "12345678901234567.89"
				line["unit_price"] = "12.0000"
		return envelope
	var editor := await _grouped_editor()
	var panel := editor.panel()
	assert_str(panel.estimate_row("total").get_text(QuantitiesPanel.COL_AMOUNT)).is_equal("98765432109876543.21")
	assert_str(panel.total_row().get_text(QuantitiesPanel.COL_AMOUNT)).is_equal("0.10")
	var cut := panel.find_row(PackedStringArray(["2", TRACK_A]), "earthworks.cut")
	assert_str(cut.get_text(QuantitiesPanel.COL_AMOUNT)).is_equal("12345678901234567.89")
	assert_str(cut.get_text(QuantitiesPanel.COL_UNIT_PRICE)).is_equal("12.0000")


# --- empty states ---------------------------------------------------------------------------------------------------

func test_the_empty_states_say_what_to_do() -> void:
	_replies["quantities.get"] = ChecksFakes.envelope("err", {}, {"code": "E_NO_PROJECT", "message": "no project"})
	var editor := _editor()
	var panel := editor.panel()
	await editor.session().refresh()
	assert_str(panel.table_empty_label().text).is_equal("Open a project to see its quantities")
	assert_bool(panel.table().visible).is_false()
	_replies["quantities.get"] = ChecksFakes.envelope("res", {"variant_id": VARIANT, "history_position": null, "stale": true, "keys": [],
		"groups": [], "total": [], "count": 0})
	await editor.session().refresh()
	assert_str(panel.table_empty_label().text).is_equal("Compute quantities to see them")
	assert_bool(panel.select_button().disabled).is_true()
	before_test()
	_active = null
	await editor.session().refresh_pricelists()
	await editor.session().refresh()
	assert_bool(panel.table().visible).is_true()
	assert_int(panel.table().columns).is_equal(QuantitiesPanel.PLAIN_COLUMNS)
	assert_str(panel.estimate_empty_label().text).is_equal("Choose a price list to see costs")
	assert_int(_sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == "estimate.get").size()).is_equal(0)


func test_a_stale_result_shows_the_marker_on_the_group_and_the_panel() -> void:
	var recorded := _replies["quantities.get"] as Callable
	var stale := {"on": false}
	_replies["quantities.get"] = func(params: Dictionary) -> IpcEnvelope:
		var envelope := recorded.call(params) as IpcEnvelope
		envelope.result["stale"] = stale["on"]
		return envelope
	var editor := await _grouped_editor()
	assert_bool(editor.group().stale_marker().visible).is_false()
	stale["on"] = true
	await editor.session().refresh()
	assert_bool(editor.group().stale_marker().visible).is_true()
	assert_str(editor.group().stale_marker().tooltip_text).is_equal("Quantities are out of date: compute again")
	assert_bool(editor.panel().stale_label().visible).is_true()


# --- the bars -------------------------------------------------------------------------------------------------------

func test_the_grouping_bar_and_the_chips_send_the_keys_and_filters() -> void:
	var editor := await _grouped_editor()
	var panel := editor.panel()
	assert_array(Array(panel.chosen_keys())).is_equal(KEYS)
	assert_str(panel.key_choices()[0].text).is_equal("WBS 1")
	assert_str(panel.key_choices()[0].tooltip_text).contains("WBS, level 1")
	panel.choose_key(2, "status")
	await await_millis(50)
	assert_array(_sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == "quantities.get")[-1]["params"]["group_by"]).is_equal(
		["wbs:1", "track", "status"])
	panel.toggle_chip("status", "new", true)
	panel.toggle_chip("stage", "st-1", true)
	await await_millis(50)
	var last: Dictionary = _sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == "quantities.get")[-1]["params"]
	assert_array(last["filters"]).is_equal([{"key": "status", "values": ["new"]}, {"key": "stage", "values": ["st-1"]}])
	assert_int(panel.key_choices().size()).is_equal(3)
	assert_object(panel.chip("status", "to_be_removed")).is_not_null()
	assert_str(panel.chip("stage", "st-1").text).is_equal("Stage 1")


# --- the group ------------------------------------------------------------------------------------------------------

func test_the_group_lists_the_lists_runs_compute_with_cancel_and_takes_no_focus() -> void:
	var editor := await _grouped_editor()
	var group := editor.group()
	var choice := group.pricelist_choice()
	var texts: Array = []
	for index in choice.item_count:
		texts.append(choice.get_item_text(index))
	assert_array(texts).contains(["No price list", "Example prices (synthetic, EUR)", "Import price list…"])
	assert_str(choice.get_item_text(choice.selected)).is_equal("Example prices (synthetic, EUR)")
	for control: Control in [choice, group.compute_button(), group.table_button()]:
		assert_int(control.focus_mode).is_equal(Control.FOCUS_NONE)
	var release := {"go": false}
	_replies["quantities.compute"] = ChecksFakes.envelope("err", {}, {"code": "E_CANCELLED", "message": "cancelled"})
	editor.set_request_override(func(method: String, params: Dictionary) -> IpcEnvelope:
		if method == "quantities.compute":
			while not release["go"]:
				await get_tree().process_frame
		return await _fake(method, params))
	var running := _start(editor.compute)
	await get_tree().process_frame
	assert_str(group.compute_button().text).is_equal("Cancel")
	Backend.job_progress.emit(editor.session()._job_id, {"job_id": editor.session()._job_id, "done": 2, "total": 7})
	assert_str(group.compute_button().text).is_equal("Cancel %s/%s" % [Fmt.count(2), Fmt.count(7)])
	assert_bool(editor.is_panel_shown()).is_true()
	await editor.compute()
	assert_array(_sent.map(func(entry: Dictionary) -> String: return entry["method"])).contains(["job.cancel"])
	release["go"] = true
	await _finished(running)
	assert_str(group.compute_button().text).is_equal("Compute quantities")
	assert_str(editor.last_message()).is_equal("The computation was cancelled; the previous quantities stay")


func test_choosing_a_list_and_none_sends_set_active() -> void:
	var editor := await _grouped_editor()
	await editor.choose_pricelist("")
	await editor.choose_pricelist(LIST)
	var sent := _sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == "pricelist.set_active").map(
		func(entry: Dictionary) -> Variant: return entry["params"]["hash"])
	assert_array(sent).is_equal([null, LIST])
	var choice := editor.group().pricelist_choice()
	assert_str(String(editor.group().hash_at(0))).is_equal("")
	assert_object(editor.group().hash_at(choice.item_count - 1)).is_null()


# --- selection both ways (contract A4) ------------------------------------------------------------------------------

func test_a_row_selects_its_entities_and_a_view_selection_highlights_its_rows() -> void:
	var editor := await _grouped_editor()
	editor.show_panel(true)
	await await_millis(50)
	var panel := editor.panel()
	assert_bool(panel.select_row(PackedStringArray(["5", TRACK_A]), "item.catenary_mast_h.count")).is_true()
	await await_millis(50)
	assert_array(Array(editor.selected_entities())).is_equal([MAST_1, MAST_2])
	assert_str(Session.selection().id()).is_equal(MAST_1)
	assert_int(panel.highlighted_items().size()).is_equal(0)
	# Select in view frames both masts, corner to corner.
	await editor.select_in_view()
	var framed := editor.last_framed()
	assert_int(framed.size()).is_equal(2)
	assert_array(Array(framed[0])).is_equal([10.0, 1.0, -30.0])
	assert_array(Array(framed[1])).is_equal([60.0, 2.0, -20.0])
	# A selection in the view highlights the rows that hold it, and keeps the grouping.
	Session.selection().select(SelectionState.KIND_OBJECT, MAST_2)
	await await_millis(50)
	var lit := panel.highlighted_items()
	assert_int(lit.size()).is_equal(2)
	for item: TreeItem in lit:
		assert_str(String(item.get_metadata(QuantitiesPanel.COL_CODE)["code"])).is_equal("item.catenary_mast_h.count")
	assert_array(Array(editor.session().group_by())).is_equal(KEYS)
	assert_array(Array(editor.selected_entities())).is_equal([MAST_2])
	var reads := _sent.filter(func(entry: Dictionary) -> bool: return bool(entry["params"].get("include_records", false)))
	assert_int(reads.size()).is_equal(1)
	Session.selection().clear()
	await await_millis(20)
	assert_int(panel.highlighted_items().size()).is_equal(0)


# --- the dock, the keys and the ribbon ------------------------------------------------------------------------------

func _shell_host(width: float, height: float) -> Array:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(width, height)
	add_child(host)
	auto_free(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	return [host, shell]


## The panel docks under the Layers panel in the docked style and is a card right of the Layers card in the floating one; shown, it is a
## focus region whose Tab order runs from the grouping bar over the filters to the table, Enter on a row selects in view, and Escape
## returns the focus.
func test_the_panel_docks_under_the_layers_and_is_a_focus_region() -> void:
	var made := await _shell_host(1600.0, 900.0)
	var host: Control = made[0]
	var shell: UiShell = made[1]
	var before := Button.new()
	host.add_child(before)
	var editor := _editor(shell)
	await editor.session().refresh_pricelists()
	await editor.session().set_grouping(PackedStringArray(KEYS))
	shell.apply_preset(&"engineering")
	before.grab_focus()
	editor.show_panel(true)
	for frame in 6:
		await get_tree().process_frame
	var layers := shell.panel(UiShell.PANEL_LAYERS)
	var dock := editor.dock()
	assert_object(dock.get_parent()).is_same(layers.get_parent())
	assert_bool(dock.is_visible_in_tree()).is_true()
	assert_float(layers.anchor_bottom).is_equal_approx(QuantitiesEditor.DOCK_SPLIT, 1e-6)
	# The panel fits the docked column: nothing of it is cut at the column's edge.
	var panel_rect := editor.panel().get_global_rect()
	assert_bool(dock.get_global_rect().grow(0.5).encloses(panel_rect)).append_failure_message(
		"panel %s in dock %s, minimum %s" % [panel_rect, dock.get_global_rect(), editor.panel().get_combined_minimum_size()]).is_true()
	# Each grouping dropdown shows its choice whole in the docked column.
	for button: OptionButton in editor.panel().key_choices():
		var whole := button.duplicate() as OptionButton
		whole.clip_text = false
		whole.custom_minimum_size = Vector2.ZERO
		host.add_child(whole)
		assert_float(button.size.x).append_failure_message("'%s' is cut" % button.text).is_greater_equal(whole.get_combined_minimum_size().x)
		whole.free()
	assert_float(dock.get_global_rect().position.y).is_greater_equal(layers.get_global_rect().end.y - 1.0)
	assert_bool(dock.get_global_rect().intersects(shell.panel(UiShell.PANEL_INSPECTOR).get_global_rect())).is_false()
	assert_array(shell.focus_regions().names()).contains([QuantitiesEditor.REGION])
	var order := shell.focus_regions().focusables(QuantitiesEditor.REGION)
	var panel := editor.panel()
	var first_key := order.find(panel.key_choices()[0])
	var first_chip := order.find(panel.chip("status", "new"))
	var table := order.find(panel.table())
	assert_int(first_key).is_greater_equal(0)
	assert_int(first_chip).is_greater(first_key)
	assert_int(table).is_greater(first_chip)
	# Enter on a row selects its entities in the view.
	panel.select_row(PackedStringArray(["5", TRACK_A]), "item.catenary_mast_h.count")
	panel.table().grab_focus()
	await get_tree().process_frame
	get_viewport().push_input(_key(KEY_ENTER))
	await await_millis(60)
	assert_int(editor.last_framed().size()).is_equal(2)
	get_viewport().push_input(_key(KEY_ESCAPE))
	await get_tree().process_frame
	assert_object(get_viewport().gui_get_focus_owner()).is_same(before)
	shell.apply_preset(&"sandbox")
	for frame in 6:
		await get_tree().process_frame
	assert_float(dock.get_global_rect().position.x).is_greater_equal(layers.get_global_rect().end.x)
	assert_bool(dock.get_global_rect().intersects(layers.get_global_rect())).is_false()
	assert_bool(Rect2(Vector2.ZERO, host.size).encloses(dock.get_global_rect())).is_true()
	# The card stays left of the Inspector's card.
	var inspector := shell.panel(UiShell.PANEL_INSPECTOR)
	assert_float(dock.get_global_rect().end.x).is_less_equal(inspector.get_global_rect().position.x - SideCards.GAP_PX + 0.5)
	# Another card shown beside the Inspector, as the review panel's is: the placer narrows both columns, so they stay clear.
	var other := DockPanel.create(&"other_card", "Other", "")
	shell.side_cards().add(&"other_card", other, SideCards.Column.RIGHT, {"size": Vector2(600.0, 400.0), "min_size": Vector2(300.0, 160.0)})
	shell.side_cards().set_shown(&"other_card", true)
	await get_tree().process_frame
	assert_bool(dock.get_global_rect().intersects(other.get_global_rect())).is_false()
	assert_float(dock.size.x).is_greater_equal(QuantitiesEditor.FLOATING_MIN_WIDTH_PX)
	shell.side_cards().remove(&"other_card")
	other.queue_free()
	editor.show_panel(false)
	await get_tree().process_frame
	assert_bool(dock.visible).is_false()
	shell.apply_preset(&"engineering")
	await get_tree().process_frame
	assert_float(layers.anchor_bottom).is_equal_approx(1.0, 1e-6)


## The Quantities group is on the Review tab after the Topics group, and nothing goes on Home; with Topics and Quantities both added every
## tab fits both presets at 1280 and 1920 px: Engineering within 24 px of the window, Sandbox inside it. The widths are printed.
func test_the_group_follows_topics_on_review_and_every_tab_fits_at_1280_and_1920_px() -> void:
	var window_size := get_window().size
	for window_px: float in [1280.0, 1920.0]:
		get_window().size = Vector2i(int(window_px), 720)
		var made := await _shell_host(window_px, 720.0)
		var host: Control = made[0]
		var shell: UiShell = made[1]
		var ribbon := shell.ribbon()
		var topics := ReviewGroup.new()
		topics.set_open_count(1234)
		ribbon.add_group(Ribbon.REVIEW_TOPICS_GROUP, Ribbon.TAB_REVIEW, topics)
		var editor := _editor()
		await editor.session().refresh_pricelists()
		var group := editor.group()
		ribbon.add_group(Ribbon.QUANTITIES_GROUP, Ribbon.TAB_REVIEW, group)
		assert_array(ribbon.groups_of(Ribbon.TAB_REVIEW)).is_equal(
			[Ribbon.CHECKS_GROUP, Ribbon.REVIEW_TOPICS_GROUP, Ribbon.QUANTITIES_GROUP, Ribbon.MEASURE_GROUP])
		assert_array(ribbon.groups_of(Ribbon.TAB_HOME)).not_contains([Ribbon.QUANTITIES_GROUP])
		for preset: StringName in [&"engineering", &"sandbox"]:
			shell.apply_preset(preset)
			await get_tree().process_frame
			assert_bool(group.is_compact()).is_equal(preset == &"sandbox")
			var limit := window_px - 24.0 if preset == &"engineering" else window_px
			for tab: StringName in ribbon.tab_ids():
				ribbon.set_active_tab(tab)
				await get_tree().process_frame
				await get_tree().process_frame
				var width := ribbon.get_combined_minimum_size().x
				print("T-214 A ribbon tab %s in %s at %d px: %.1f px (limit %.1f)" % [tab, preset, int(window_px), width, limit])
				assert_float(width).append_failure_message("the %s tab in %s at %d px" % [tab, preset, int(window_px)]).is_less_equal(limit)
			ribbon.set_active_tab(Ribbon.TAB_REVIEW)
			await get_tree().process_frame
			assert_bool(group.is_visible_in_tree()).is_true()
		host.queue_free()
		await get_tree().process_frame
	get_window().size = window_size


# --- the capture scenarios (acceptance criterion 8) -----------------------------------------------------------------

func test_the_quantities_capture_scenarios_parse_at_both_sizes() -> void:
	var sizes := {"quantities": Vector2i(1280, 800), "quantities_1600": Vector2i(1600, 900)}
	for name: String in sizes:
		var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/%s.json" % name))
		assert_array(Array(scenario.errors())).append_failure_message(name).is_empty()
		assert_bool(scenario.has_quantities()).is_true()
		assert_that(scenario.resolution).is_equal(sizes[name])
		assert_array(scenario.quantities["presets"]).is_equal(["engineering", "sandbox"])
	var bad := Scenario.parse(JSON.stringify({"project": "p.coypu", "shots": [], "quantities": {"presets": ["dark"], "mast_count": -1,
		"zoom": 2}}))
	assert_int(bad.errors().size()).is_greater_equal(3)


## T-302: the designs whose earthworks wait for a terrain stand on a line of their own, apart from the rows with no measure.
func test_the_footer_tells_the_earthworks_that_wait_for_a_terrain() -> void:
	var waiting := {"key": "a/earthworks", "entity_id": "a", "kind": "alignment_design", "reason": "no_terrain"}
	var other := {"key": "bench-1", "entity_id": "bench-1", "kind": "object", "reason": "no_measure"}
	assert_str(QuantitiesPanel.footer_text([waiting])).starts_with("The layers and earthworks of 1 design are not measured: a terrain")
	assert_str(QuantitiesPanel.footer_text([other])).is_equal(QuantitiesPanel.not_measured_text(1))
	assert_int(QuantitiesPanel.footer_text([waiting, other]).split("\n").size()).is_equal(2)


## T-317 (F470): a design with a section and no corridor has a row of its own above the groups, with its reason, and a line in the footer.
func test_a_design_whose_corridor_is_not_built_has_its_own_row() -> void:
	var reasons := {"corridor_not_built": "Not measured: the corridor is not built", "corridor_stale": "Not measured: the corridor is out of date",
		"no_terrain": "Not measured: a terrain is not available"}
	var recorded := _replies["quantities.get"] as Callable
	for reason: String in reasons:
		_replies["quantities.get"] = func(params: Dictionary) -> IpcEnvelope:
			var envelope := recorded.call(params) as IpcEnvelope
			envelope.result["not_measured"].append({"key": TRACK_A + "/corridor", "entity_id": TRACK_A, "kind": "alignment_design", "reason": reason})
			return envelope
		var editor := await _grouped_editor()
		var panel := editor.panel()
		var row := panel.table().get_root().get_first_child()
		assert_str(row.get_text(QuantitiesPanel.COL_DESCRIPTION)).is_equal(reasons[reason])
		assert_str(row.get_text(QuantitiesPanel.COL_CODE)).is_equal(TRACK_A)
		assert_str(row.get_text(QuantitiesPanel.COL_QUANTITY)).is_equal("–")
		assert_str(row.get_tooltip_text(QuantitiesPanel.COL_DESCRIPTION)).contains(QuantitiesPanel.corridor_missing_text(reason, 1))
		assert_str(panel.footer_label().text).is_equal(
			QuantitiesPanel.corridor_missing_text(reason, 1) + "\n" + QuantitiesPanel.not_measured_text(1))
		assert_object(panel.find_row(PackedStringArray(["2", TRACK_A]), "track.length")).is_not_null()
		editor.queue_free()


## T-317: what is to be known of the second tracks stands below the quantities, each with its design.
func test_the_footer_tells_where_a_second_track_is_missing_or_elsewhere() -> void:
	var recorded := _replies["quantities.get"] as Callable
	_replies["quantities.get"] = func(params: Dictionary) -> IpcEnvelope:
		var envelope := recorded.call(params) as IpcEnvelope
		envelope.result["not_measured"] = []
		envelope.result["notes"] = [{"entity_id": TRACK_A, "key": "", "args": {}, "message": "region 1: the second track is missing"}]
		return envelope
	var editor := await _grouped_editor()
	var footer := editor.panel().footer_label()
	assert_str(footer.text).is_equal(TRACK_A + ": region 1: the second track is missing")
	assert_bool(footer.visible).is_true()

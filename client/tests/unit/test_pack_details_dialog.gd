extends GdUnitTestSuite
## "Pack details…" (T-266, contract 3, criterion 4) against a fake backend: the Checks group's pack menu offers it only with a pack
## active and reads the active pack with one `rules.details`; the dialog lists each limit with its value as written and its source and
## each gauge by name with its source, a typical value reading "typical value"; a row's tooltip holds the whole reference and the
## note; Copy puts the rows on the clipboard seam, tab-separated, with a header line; a refusal is shown instead of the rows.

const HASH := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
const REFERENCE := "Document 7 (2020) art. 4.2, table 3"

var _sent: Array[Dictionary] = []
var _refusal: Dictionary = {}
var _copied: Array[String] = []
var _saved_alignments: Array[Dictionary] = []


func before_test() -> void:
	_sent.clear()
	_copied.clear()
	_refusal = {}
	_saved_alignments = Session._alignments.duplicate()
	var alignments: Array[Dictionary] = [{"alignment_id": "rail-1", "name": "Main line", "mode": "heavy_rail"}]
	Session._alignments = alignments


func after_test() -> void:
	Session._alignments = _saved_alignments


static func details() -> Dictionary:
	return {
		"hash": HASH, "name": "Sourced pack", "description": "A pack whose values cite their documents.", "modes": ["heavy_rail"],
		"source": "project",
		"limits": [
			{"key": "radius.min", "name": "radius.min", "text": "250 m", "value": 250.0, "unit": "m", "v_max_kmh": null,
				"source": {"ref": REFERENCE, "typical": false, "note": "the row for a main line"}},
			{"key": "bands.120.cant.max", "name": "cant.max", "text": "150 mm", "value": 0.15, "unit": "m", "v_max_kmh": 120.0,
				"source": {"ref": "", "typical": true, "note": ""}},
			{"key": "grade.max", "name": "grade.max", "text": "0.012", "value": 0.012, "unit": "", "v_max_kmh": null, "source": null},
		],
		"gauges": [{"name": "outline_a", "points": 10, "default": true, "source": {"ref": "Document 9 annex A", "typical": false, "note": ""}}],
	}


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if method == "rules.details":
		if not _refusal.is_empty():
			return ChecksFakes.envelope("err", {}, _refusal)
		return ChecksFakes.envelope("res", details())
	return ChecksFakes.envelope("res", {})


func _session() -> ChecksSession:
	var checks := ChecksSession.new()
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(_fake)
	add_child(checks)
	auto_free(checks)
	return checks


func _group(checks: ChecksSession) -> ChecksGroup:
	var group: ChecksGroup = auto_free(ChecksGroup.new())
	add_child(group)
	group.setup(checks)
	group.details_dialog().copier = func(text: String) -> void: _copied.append(text)
	return group


func _item_index(choice: OptionButton, text: String) -> int:
	for index in choice.item_count:
		if choice.get_item_text(index) == text:
			return index
	return -1


func _row_texts(dialog: PackDetailsDialog) -> Array:
	var out: Array = []
	for item: TreeItem in dialog.tree().get_root().get_children():
		out.append([item.get_text(0), item.get_text(1), item.get_text(2)])
	return out


func test_the_menu_offers_pack_details_only_with_a_pack_active_and_reads_that_pack() -> void:
	var checks := _session()
	var group := _group(checks)
	assert_int(_item_index(group.pack_choice(), "Pack details…")).append_failure_message("no pack is active").is_equal(-1)
	checks._active = [{"mode": "heavy_rail", "hash": HASH, "name": "Sourced pack"}]
	group.refresh()
	var at := _item_index(group.pack_choice(), "Pack details…")
	assert_int(at).is_greater(_item_index(group.pack_choice(), "Import rule pack…"))
	group.pack_choice().item_selected.emit(at)
	for i in 4:
		await get_tree().process_frame
	var calls := _sent.filter(func(call: Dictionary) -> bool: return call["method"] == "rules.details")
	assert_array(calls).is_equal([{"method": "rules.details", "params": {"hash": HASH}}])
	var dialog := group.details_dialog()
	assert_bool(dialog.visible).is_true()
	assert_bool(group.windows().has(dialog)).is_true()
	assert_str(dialog.description_text()).is_equal("A pack whose values cite their documents.")
	assert_array(_row_texts(dialog)).is_equal([
		["radius.min", "250 m", REFERENCE],
		["bands.120.cant.max", "150 mm", "typical value"],
		["grade.max", "0.012", ""],
		["gauges.outline_a", "10 points · default", "Document 9 annex A"],
	])
	dialog.hide()


func test_a_rows_tooltip_holds_the_whole_reference_and_the_note() -> void:
	var dialog: PackDetailsDialog = auto_free(PackDetailsDialog.new())
	add_child(dialog)
	dialog.show_details(details())
	var rows := dialog.tree().get_root().get_children()
	assert_str(rows[0].get_tooltip_text(2)).is_equal("radius.min\nSource: %s\nthe row for a main line" % REFERENCE)
	assert_str(rows[1].get_tooltip_text(0)).contains("Source: typical value")
	assert_str(rows[2].get_tooltip_text(1)).contains("The pack names no source for it")


func test_copy_puts_the_rows_on_the_clipboard_tab_separated() -> void:
	var checks := _session()
	var group := _group(checks)
	var dialog := group.details_dialog()
	dialog.show_details(details())
	assert_bool(dialog.copy_button().disabled).is_false()
	dialog.copy_button().pressed.emit()
	assert_int(_copied.size()).is_equal(1)
	var lines := _copied[0].split("\n", false)
	assert_array(Array(lines)).is_equal([
		"Entry\tValue\tSource\tNote",
		"radius.min\t250 m\t%s\tthe row for a main line" % REFERENCE,
		"bands.120.cant.max\t150 mm\ttypical value\t",
		"grade.max\t0.012\t\t",
		"gauges.outline_a\t10 points · default\tDocument 9 annex A\t",
	])
	assert_str(PackDetailsDialog.clipboard_text({})).is_equal("Entry\tValue\tSource\tNote\n")


func test_a_refusal_is_shown_instead_of_the_rows() -> void:
	_refusal = {"code": "E_NOT_FOUND", "message": "no such pack", "key": "", "args": {}}
	var checks := _session()
	checks._active = [{"mode": "heavy_rail", "hash": HASH, "name": "Sourced pack"}]
	var group := _group(checks)
	await group.open_pack_details()
	var dialog := group.details_dialog()
	assert_bool(dialog.visible).is_true()
	assert_object(dialog.tree().get_root()).is_null()
	assert_bool(dialog.copy_button().disabled).is_true()
	assert_str((dialog.find_child("Error", true, false) as Label).text).is_equal("no such pack")
	dialog.hide()

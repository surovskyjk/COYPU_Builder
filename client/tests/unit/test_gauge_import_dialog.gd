extends GdUnitTestSuite
## "Import gauge…" (T-264, contract 3) against a fake backend: the Checks group's pack menu offers it only with a pack active, and
## opens the dialog on the active pack; Import sends one `rules.import_gauge` with the pack, the name, the path, the layer when one is
## named, and whether the gauge becomes the pack's default; the packs are read again after it; a refusal is shown from its key and
## the dialog stays open.

const HASH := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
const COPY := "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210"
const PATH := "/projects/gauges/wide_box.dxf"

var _sent: Array[Dictionary] = []
var _refusal: Dictionary = {}
var _saved_alignments: Array[Dictionary] = []


func before_test() -> void:
	_sent.clear()
	_refusal = {}
	_saved_alignments = Session._alignments.duplicate()
	var alignments: Array[Dictionary] = [{"alignment_id": "rail-1", "name": "Main line", "mode": "heavy_rail"}]
	Session._alignments = alignments


func after_test() -> void:
	Session._alignments = _saved_alignments


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if method == "rules.import_gauge" and not _refusal.is_empty():
		return ChecksFakes.envelope("err", {}, _refusal)
	match method:
		"rules.import_gauge":
			return ChecksFakes.envelope("res", {"name": String(params["name"]), "hash": COPY, "pack_name": "Example heavy rail (project copy)",
				"replaced": HASH, "points": 8, "revision": 5, "active_for": ["heavy_rail"], "default": bool(params["default"])})
		"rules.list":
			return ChecksFakes.envelope("res", {"packs": [], "active": [{"mode": "heavy_rail", "hash": COPY, "name": "Example heavy rail (project copy)"}]})
	return ChecksFakes.envelope("res", {})


func _methods() -> Array:
	return _sent.map(func(call: Dictionary) -> String: return String(call["method"]))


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
	return group


func _item_index(choice: OptionButton, text: String) -> int:
	for index in choice.item_count:
		if choice.get_item_text(index) == text:
			return index
	return -1


func test_the_pack_menu_offers_import_gauge_only_with_a_pack_active_and_opens_it_on_that_pack() -> void:
	var checks := _session()
	var group := _group(checks)
	assert_int(_item_index(group.pack_choice(), "Import gauge…")).append_failure_message("no pack is active").is_equal(-1)
	checks._active = [{"mode": "heavy_rail", "hash": HASH, "name": "Example heavy rail"}]
	group.refresh()
	var at := _item_index(group.pack_choice(), "Import gauge…")
	assert_int(at).is_greater(_item_index(group.pack_choice(), "Import rule pack…"))
	group.pack_choice().item_selected.emit(at)
	await get_tree().process_frame
	assert_bool(group.gauge_dialog().visible).is_true()
	assert_str(group.gauge_dialog().pack_hash()).is_equal(HASH)
	assert_bool(group.windows().has(group.gauge_dialog())).is_true()
	group.gauge_dialog().hide()


func test_import_sends_one_rules_import_gauge_and_reads_the_packs_again() -> void:
	var checks := _session()
	var group := _group(checks)
	checks._active = [{"mode": "heavy_rail", "hash": HASH, "name": "Example heavy rail"}]
	group.open_gauge_import()
	var dialog := group.gauge_dialog()
	var imported: Array = []
	dialog.imported.connect(func(result: Dictionary) -> void: imported.append(result))
	dialog.path_edit().text = PATH
	dialog.name_edit().text = "wide_box"
	dialog.layer_edit().text = " GAUGE "
	_sent.clear()
	assert_bool(await dialog.import_gauge()).is_true()
	assert_array(_methods()).is_equal(["rules.import_gauge", "rules.list"])
	assert_dict(_sent[0]["params"]).is_equal({"pack": HASH, "name": "wide_box", "path": PATH, "layer": "GAUGE", "default": true})
	assert_str(checks.active_hash("heavy_rail")).append_failure_message("the project copy takes the pack's place").is_equal(COPY)
	assert_int(imported.size()).is_equal(1)
	assert_bool(dialog.visible).is_false()
	# By its name only, and with no layer named: the drawing's only closed polyline.
	group.open_gauge_import()
	dialog.layer_edit().text = ""
	dialog.default_box().button_pressed = false
	_sent.clear()
	await dialog.import_gauge()
	assert_dict(_sent[0]["params"]).is_equal({"pack": COPY, "name": "wide_box", "path": PATH, "default": false})
	dialog.hide()


func test_a_refusal_is_shown_from_its_key_and_the_dialog_stays_open() -> void:
	var checks := _session()
	var group := _group(checks)
	checks._active = [{"mode": "heavy_rail", "hash": HASH, "name": "Example heavy rail"}]
	group.open_gauge_import()
	var dialog := group.gauge_dialog()
	dialog.path_edit().text = PATH
	dialog.name_edit().text = "wide_box"
	_refusal = {"code": "E_BAD_PARAMS", "key": "gauge.open", "args": {"name": "wide_box.dxf", "layer": "GAUGE"},
		"message": "the polyline on layer 'GAUGE' of 'wide_box.dxf' is open: a gauge outline is a closed polyline"}
	assert_bool(await dialog.import_gauge()).is_false()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.error_text()).is_equal(Messages.of_error(_refusal))
	assert_str(dialog.error_text()).contains("open")
	# Nothing is sent without a file or a name.
	_sent.clear()
	dialog.name_edit().text = ""
	assert_bool(await dialog.import_gauge()).is_false()
	assert_array(_sent).is_empty()
	assert_str(dialog.error_text()).is_not_empty()
	dialog.hide()


func test_a_chosen_file_suggests_a_gauge_name() -> void:
	assert_str(GaugeImportDialog.suggested_name("/x/Wide Box-2.dxf")).is_equal("wide_box_2")
	assert_str(GaugeImportDialog.suggested_name("/x/2024.csv")).is_equal("gauge_2024")

extends GdUnitTestSuite
## The user's object overrides on the client (T-156 B1): the height and note checks of the override dialog, the hidden-objects list, the
## Inspector's sentence for a height the user set, and the Session's requests: the whole override is always sent, the cache takes the
## answer, a refusal comes back as a message, and a source's overrides are replaced by a listing of that source.

const _OVERRIDE_CHANGED := {"object_id": "g-building-0001", "source_id": "s-buildings", "hidden": true, "height_m": null, "note": "demolish"}
const _OVERRIDE_HEIGHT := {"object_id": "g-building-0002", "source_id": "s-buildings", "hidden": false, "height_m": 15.0, "note": ""}

var _params: Dictionary = {}
var _replies: Dictionary = {}
var _sources_changed: PackedStringArray = PackedStringArray()
var _confirmed: Array = []


func before_test() -> void:
	_params = {}
	_replies = {}
	_sources_changed = PackedStringArray()
	Session.set_context_request_override(_seam)
	EventBus.sources_changed.connect(_record_sources_changed)


func after_test() -> void:
	EventBus.sources_changed.disconnect(_record_sources_changed)
	_replies = {"context.overrides": _res({"overrides": []})}
	Session.fetch_overrides()
	Session.set_context_request_override(Callable())


func _in_tree(node: Node) -> Node:
	add_child(node)
	auto_free(node)
	return node


func _record_sources_changed(kind: String) -> void:
	_sources_changed.append(kind)


func _record_confirmed(object_id: String, height: float, note: String) -> void:
	_confirmed.append([object_id, height, note])


func _seam(method: String, params: Dictionary) -> Variant:
	_params[method] = params
	var reply: Variant = _replies.get(method)
	if reply is Callable:
		return await (reply as Callable).call(params)
	return reply


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _err(code: String, message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": code, "message": message}
	envelope.blobs = {}
	return envelope


func test_a_height_is_a_number_from_two_to_four_hundred_metres() -> void:
	assert_str(ObjectHeightDialog.height_error("2")).is_equal("")
	assert_str(ObjectHeightDialog.height_error("400")).is_equal("")
	assert_str(ObjectHeightDialog.height_error(" 15 ")).is_equal("")
	assert_str(ObjectHeightDialog.height_error("1.9")).is_equal("A height is from 2.0 to 400.0 m.")
	assert_str(ObjectHeightDialog.height_error("400.5")).is_equal("A height is from 2.0 to 400.0 m.")
	assert_str(ObjectHeightDialog.height_error("abc")).is_equal("Enter the height in metres, as a number.")
	assert_str(ObjectHeightDialog.height_error("")).is_equal("Enter the height in metres, as a number.")


func test_a_note_is_at_most_two_hundred_characters() -> void:
	assert_str(ObjectHeightDialog.note_error("n".repeat(200))).is_equal("")
	assert_str(ObjectHeightDialog.note_error("n".repeat(201))).is_equal("A note is at most 200 characters.")


func test_a_note_refuses_control_line_and_bidi_characters_and_keeps_plain_text() -> void:
	assert_str(ObjectHeightDialog.note_error("Čeština, ok")).is_equal("")
	assert_str(ObjectHeightDialog.note_error("line\nbreak")).contains("control, a line break")
	assert_str(ObjectHeightDialog.note_error("tab\there")).contains("control, a line break")
	assert_str(ObjectHeightDialog.note_error("a" + String.chr(0x2028) + "b")).contains("control, a line break")
	assert_str(ObjectHeightDialog.note_error("a" + String.chr(0x202E) + "b")).contains("control, a line break")
	assert_str(ObjectHeightDialog.note_error("a" + String.chr(0x2066) + "b")).contains("control, a line break")


func test_the_refused_characters_are_the_backend_s_set() -> void:
	for code: int in [0x00, 0x1F, 0x7F, 0x9F, 0x2028, 0x2029, 0x202A, 0x202E, 0x2066, 0x2069]:
		assert_bool(ObjectHeightDialog.refused_character(code)).is_true()
	for code: int in [0x20, 0x7E, 0xA0, 0x202F, 0x2065, 0x206A, 0x010C]:
		assert_bool(ObjectHeightDialog.refused_character(code)).is_false()


func test_the_height_dialog_stays_open_on_a_bad_height_and_confirms_a_good_one() -> void:
	var dialog: ObjectHeightDialog = _in_tree(ObjectHeightDialog.new()) as ObjectHeightDialog
	_confirmed = []
	dialog.height_confirmed.connect(_record_confirmed)
	dialog.show_for("g-building-0002", 12.0, "stays")
	assert_str(dialog.height_field().text).is_equal("12.0")
	dialog.height_field().text = "500"
	dialog.confirmed.emit()
	assert_str(dialog.error_text()).is_equal("A height is from 2.0 to 400.0 m.")
	assert_int(_confirmed.size()).is_equal(0)
	dialog.height_field().text = "15"
	dialog.confirmed.emit()
	dialog.height_confirmed.disconnect(_record_confirmed)
	assert_int(_confirmed.size()).is_equal(1)
	assert_str(String(_confirmed[0][0])).is_equal("g-building-0002")
	assert_float(float(_confirmed[0][1])).is_equal(15.0)
	assert_str(String(_confirmed[0][2])).is_equal("stays")


func test_the_hidden_list_names_the_hidden_objects_by_note_or_short_id() -> void:
	var hidden := HiddenObjectsDialog.hidden_only([_OVERRIDE_CHANGED, _OVERRIDE_HEIGHT])
	assert_int(hidden.size()).is_equal(1)
	assert_str(HiddenObjectsDialog.entry_text(_OVERRIDE_CHANGED)).is_equal("demolish")
	var no_note := {"object_id": "g-building-0009", "hidden": true, "height_m": null, "note": ""}
	assert_str(HiddenObjectsDialog.entry_text(no_note)).is_equal("Object g-buildi")


func test_a_refreshed_card_of_the_selected_object_is_announced_and_an_identical_one_is_not() -> void:
	Session.select_context_object({"id": "g-building-0002", "height_m": 6.0})
	var announced := [0]
	var listener := func() -> void: announced[0] += 1
	EventBus.selection_changed.connect(listener)
	Session.select_context_object({"id": "g-building-0002", "height_m": 15.0})
	assert_int(announced[0]).is_equal(1)
	assert_float(float(Session.context_object()["height_m"])).is_equal(15.0)
	Session.select_context_object({"id": "g-building-0002", "height_m": 15.0})
	assert_int(announced[0]).is_equal(1)
	EventBus.selection_changed.disconnect(listener)
	Session.selection().clear()


func test_the_card_says_a_height_set_by_the_user_with_the_computed_one() -> void:
	var info := {"height_m": 15.0, "height_rule": "user", "computed_height_m": 12.0, "computed_rule": "floors"}
	assert_str(InspectorPanel.height_text(info)).is_equal("Height 15.0 m: set by you (computed 12.0 m from the number of floors)")
	var by_default := {"height_m": 15.0, "height_rule": "user", "computed_height_m": 8.0, "computed_rule": "default"}
	assert_str(InspectorPanel.height_text(by_default)).is_equal("Height 15.0 m: set by you (computed 8.0 m, a default)")


func test_the_override_request_sends_all_three_fields_and_the_cache_takes_the_answer() -> void:
	_replies["context.override"] = _res({"override": _OVERRIDE_HEIGHT})
	var reply := await Session.set_context_override("g-building-0002", "buildings", false, 15.0, "")
	assert_str(String(_params["context.override"]["object_id"])).is_equal("g-building-0002")
	assert_bool(_params["context.override"].has("hidden")).is_true()
	assert_bool(_params["context.override"].has("height_m")).is_true()
	assert_bool(_params["context.override"].has("note")).is_true()
	assert_float(float(_params["context.override"]["height_m"])).is_equal(15.0)
	assert_float(float(reply["override"]["height_m"])).is_equal(15.0)
	assert_float(float(Session.override_of("g-building-0002")["height_m"])).is_equal(15.0)
	assert_array(Array(_sources_changed)).contains_exactly(["buildings"])


func test_clearing_an_override_sends_a_null_height_and_empties_the_cache() -> void:
	Session.set_context_request_override(_seam)
	_replies["context.override"] = _res({"override": null})
	await Session.fetch_overrides()
	_replies["context.overrides"] = _res({"overrides": [_OVERRIDE_HEIGHT]})
	await Session.fetch_overrides()
	_replies["context.override"] = _res({"override": null})
	var reply := await Session.set_context_override("g-building-0002", "buildings", false, null, "")
	assert_bool(_params["context.override"].has("height_m")).is_true()
	assert_bool(_params["context.override"]["height_m"] == null).is_true()
	assert_bool(reply["override"] == null).is_true()
	assert_bool(Session.override_of("g-building-0002").is_empty()).is_true()


func test_a_refused_override_comes_back_as_its_message() -> void:
	_replies["context.override"] = _err("E_BAD_PARAMS", "height_m must be between 2 and 400")
	var reply := await Session.set_context_override("g-building-0002", "buildings", false, 900.0, "")
	assert_str(String(reply["error"])).is_equal("E_BAD_PARAMS")
	assert_str(String(reply["message"])).is_equal("height_m must be between 2 and 400")
	assert_bool(Session.override_of("g-building-0002").is_empty()).is_true()


func test_a_listing_of_one_source_replaces_only_that_source() -> void:
	_replies["context.overrides"] = _res({"overrides": [_OVERRIDE_CHANGED, _OVERRIDE_HEIGHT]})
	await Session.fetch_overrides()
	assert_int(Session.overrides_of_source("s-buildings").size()).is_equal(2)
	var other := {"object_id": "g-tree-0001", "source_id": "s-vegetation", "hidden": true, "height_m": null, "note": ""}
	_replies["context.overrides"] = _res({"overrides": [other]})
	await Session.fetch_overrides("s-vegetation")
	assert_int(Session.overrides_of_source("s-buildings").size()).is_equal(2)
	assert_int(Session.overrides_of_source("s-vegetation").size()).is_equal(1)
	assert_str(String(_params["context.overrides"]["source_id"])).is_equal("s-vegetation")

extends GdUnitTestSuite
## The selection (T-142): [SelectionState] on its own, then [Session]'s `source.list`, `source.update` and `source.remove`, the
## signals they emit, and the selection they clear. No backend runs: every request goes through the source seam, which answers
## from the replies a test sets. A reply that is a Callable is called, and may be a coroutine that holds its answer.

## The seam's answers by method: an IpcEnvelope, or a Callable that is called with the params and may await.
var _replies: Dictionary = {}
## The methods the seam was asked for, in order, and the params of each method's last request.
var _requests := PackedStringArray()
var _params: Dictionary = {}
## The signals a test records, in the order they fire: `list`, `sources:<kind>`, `error:<code>`, `selection`.
var _log := PackedStringArray()
var _changes := 0
## A box a held reply waits on: a Callable reads `_gate[0]`, and the test sets it (a lambda would capture the value, not the box).
var _gate := [false]


func before_test() -> void:
	_replies = {}
	_requests = PackedStringArray()
	_params = {}
	_log = PackedStringArray()
	_changes = 0
	_gate = [false]
	Session.set_source_request_override(_seam)
	EventBus.source_list_changed.connect(_on_source_list_changed)
	EventBus.sources_changed.connect(_on_sources_changed)
	EventBus.backend_error.connect(_on_backend_error)
	EventBus.selection_changed.connect(_on_selection_changed)


func after_test() -> void:
	EventBus.source_list_changed.disconnect(_on_source_list_changed)
	EventBus.sources_changed.disconnect(_on_sources_changed)
	EventBus.backend_error.disconnect(_on_backend_error)
	EventBus.selection_changed.disconnect(_on_selection_changed)
	# Empty the mirror and the selection, so the next test starts from nothing: the listing is answered by the seam, which is cleared after.
	_replies = {"source.list": _res({"sources": []})}
	Session.fetch_sources()
	Session.set_source_request_override(Callable())
	Session.selection().clear()
	Session.set_import_coypu_result({})


func _on_source_list_changed() -> void:
	_log.append("list")


func _on_sources_changed(kind: String) -> void:
	_log.append("sources:" + kind)


func _on_backend_error(code: String, _message: String) -> void:
	_log.append("error:" + code)


func _on_selection_changed() -> void:
	_log.append("selection")


func _count_change() -> void:
	_changes += 1


## The seam: answers `method` from `_replies`, calling it when it is a Callable. Records the request.
func _seam(method: String, params: Dictionary) -> Variant:
	_requests.append(method)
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


## A `SourceSummary` as `source.list` gives it, with the fields a test does not set at their defaults.
func _source(source_id: String, kind: String, source_name: String, extra: Dictionary = {}) -> Dictionary:
	var source := {
		"id": source_id, "kind": kind, "name": source_name, "format_id": "test", "object_count": 0,
		"imported_at": "", "attribution": "", "licence": "", "surface_model": false, "available": true,
		"shown": true, "resolution_m": null, "read_only": [],
	}
	source.merge(extra, true)
	return source


## Sets the mirror to `sources` through the seam, as a fetch does. Clears the log, so a test counts only what it does.
func _seed(sources: Array) -> void:
	_replies["source.list"] = _res({"sources": sources})
	Session.fetch_sources()
	_log = PackedStringArray()


# --- SelectionState on its own --------------------------------------------------------------------------------------

func test_select_sets_the_kind_and_the_id() -> void:
	var selection := SelectionState.new()
	selection.select(SelectionState.KIND_SOURCE, "src-1")
	assert_bool(selection.is_selected(SelectionState.KIND_SOURCE, "src-1")).is_true()
	assert_str(String(selection.kind())).is_equal("source")
	assert_str(selection.id()).is_equal("src-1")
	assert_bool(selection.is_selected(SelectionState.KIND_ALIGNMENT, "src-1")).is_false()


func test_changed_fires_once_per_real_change() -> void:
	var selection := SelectionState.new()
	selection.changed.connect(_count_change)
	selection.select(SelectionState.KIND_ALIGNMENT, "al-1")
	selection.select(SelectionState.KIND_ALIGNMENT, "al-1")
	assert_int(_changes).is_equal(1)
	selection.select(SelectionState.KIND_SOURCE, "al-1")
	assert_int(_changes).is_equal(2)
	selection.select(SelectionState.KIND_SOURCE, "al-2")
	assert_int(_changes).is_equal(3)


func test_selecting_an_empty_id_clears_the_selection() -> void:
	var selection := SelectionState.new()
	selection.select(SelectionState.KIND_SOURCE, "src-1")
	selection.select(SelectionState.KIND_SOURCE, "")
	assert_str(String(selection.kind())).is_equal("")
	assert_str(selection.id()).is_equal("")
	assert_bool(selection.is_selected(SelectionState.KIND_SOURCE, "src-1")).is_false()


func test_clear_fires_only_when_something_was_selected() -> void:
	var selection := SelectionState.new()
	selection.changed.connect(_count_change)
	selection.clear()
	assert_int(_changes).is_equal(0)
	selection.select(SelectionState.KIND_ALIGNMENT, "al-1")
	selection.clear()
	selection.clear()
	assert_int(_changes).is_equal(2)
	assert_str(selection.id()).is_equal("")


# --- Session with the source seam -----------------------------------------------------------------------------------

func test_fetch_sources_fills_them_in_reply_order_and_emits_once() -> void:
	_replies["source.list"] = _res({"sources": [
		_source("t-1", "terrain", "Synthetic coarse surface"),
		_source("i-1", "imagery", "Synthetic orthophoto"),
	]})
	var answered := await Session.fetch_sources()
	assert_bool(answered).is_true()
	var ids := PackedStringArray()
	for source: Dictionary in Session.sources():
		ids.append(String(source["id"]))
	assert_array(Array(ids)).is_equal(["t-1", "i-1"])
	assert_int(_log.count("list")).is_equal(1)
	assert_array(Array(_requests)).is_equal(["source.list"])


func test_update_source_with_shown_patches_the_entry_then_emits_both_signals() -> void:
	_seed([_source("t-1", "terrain", "Synthetic cutting"), _source("t-2", "terrain", "Synthetic coarse surface")])
	var summary := _source("t-1", "terrain", "Synthetic cutting", {"shown": false})
	_replies["source.update"] = _res(summary)
	_replies["source.list"] = _res({"sources": [summary, _source("t-2", "terrain", "Synthetic coarse surface")]})
	var returned: Variant = await Session.update_source("t-1", {"shown": false})
	assert_bool(returned is Dictionary).is_true()
	assert_bool(Session.sources()[0]["shown"]).is_false()
	assert_str(String(_params["source.update"]["source_id"])).is_equal("t-1")
	assert_bool(_params["source.update"]["shown"]).is_false()
	# The list changes first, then the terrain's sources changed; the fetch that the sources signal starts comes after both.
	assert_int(_log.find("list")).is_equal(0)
	assert_int(_log.find("sources:terrain")).is_greater(0)


func test_update_source_with_only_a_name_emits_no_sources_changed() -> void:
	_seed([_source("t-1", "terrain", "Synthetic cutting")])
	_replies["source.update"] = _res(_source("t-1", "terrain", "Renamed cutting"))
	_replies["source.list"] = _res({"sources": [_source("t-1", "terrain", "Renamed cutting")]})
	var returned: Variant = await Session.update_source("t-1", {"name": "Renamed cutting"})
	assert_bool(returned is Dictionary).is_true()
	assert_str(String(Session.sources()[0]["name"])).is_equal("Renamed cutting")
	assert_int(_log.count("sources:terrain")).is_equal(0)
	assert_int(_log.count("list")).is_greater(0)


func test_an_error_reply_to_update_returns_null_changes_nothing_and_reports() -> void:
	_seed([_source("t-1", "terrain", "Synthetic cutting")])
	_replies["source.update"] = _err("E_BAD_PARAMS", "'Synthetic cutting': its surface-model flag cannot be changed")
	var returned: Variant = await Session.update_source("t-1", {"surface_model": true})
	assert_object(returned).is_null()
	assert_str(String(Session.sources()[0]["name"])).is_equal("Synthetic cutting")
	assert_bool(Session.sources()[0]["surface_model"]).is_false()
	assert_int(_log.count("list")).is_equal(0)
	assert_int(_log.count("sources:terrain")).is_equal(0)
	assert_array(Array(_log)).contains(["error:E_BAD_PARAMS"])


func test_remove_source_drops_it_clears_its_selection_and_emits_both_signals() -> void:
	_seed([_source("t-1", "terrain", "Synthetic cutting"), _source("i-1", "imagery", "Synthetic orthophoto")])
	Session.selection().select(SelectionState.KIND_SOURCE, "t-1")
	_log = PackedStringArray()
	_replies["source.remove"] = _res({"source_id": "t-1", "kind": "terrain"})
	_replies["source.list"] = _res({"sources": [_source("i-1", "imagery", "Synthetic orthophoto")]})
	var removed := await Session.remove_source("t-1")
	assert_bool(removed).is_true()
	assert_str(String(_params["source.remove"]["source_id"])).is_equal("t-1")
	assert_int(Session.sources().size()).is_equal(1)
	assert_str(String(Session.sources()[0]["id"])).is_equal("i-1")
	assert_str(Session.selection().id()).is_equal("")
	assert_bool(_log.has("list")).is_true()
	assert_array(Array(_log)).contains(["sources:terrain"])


func test_a_stale_fetch_reply_is_dropped() -> void:
	# The first fetch's reply is held; a second fetch is answered at once and starts afterwards, so the first reply arrives stale.
	var first_called := [0]
	_replies["source.list"] = func(_params: Dictionary) -> IpcEnvelope:
		first_called[0] += 1
		if first_called[0] == 1:
			while not _gate[0]:
				await get_tree().process_frame
			return _res({"sources": [_source("old", "terrain", "Old listing")]})
		return _res({"sources": [_source("new", "terrain", "New listing")]})
	Session.fetch_sources()
	await Session.fetch_sources()
	assert_str(String(Session.sources()[0]["id"])).is_equal("new")
	_gate[0] = true
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(Session.sources().size()).is_equal(1)
	assert_str(String(Session.sources()[0]["id"])).is_equal("new")


func test_a_fetch_with_no_project_is_an_empty_list_and_not_an_error() -> void:
	_seed([_source("t-1", "terrain", "Synthetic cutting")])
	_replies["source.list"] = _err("E_NO_PROJECT", "no project is open")
	var answered := await Session.fetch_sources()
	assert_bool(answered).is_true()
	assert_int(Session.sources().size()).is_equal(0)
	assert_int(_log.count("error:E_NO_PROJECT")).is_equal(0)


func test_project_changed_clears_the_selection() -> void:
	Session.selection().select(SelectionState.KIND_SOURCE, "t-1")
	EventBus.project_changed.emit()
	assert_str(Session.selection().id()).is_equal("")
	assert_str(String(Session.selection().kind())).is_equal("")


func test_alignments_changed_clears_an_alignment_selection_that_is_gone() -> void:
	var alignment := {"alignment_id": "al-1", "name": "Kralupy line", "mode": "heavy_rail", "station_start": 0.0,
		"station_end": 1000.0, "length": 1000.0, "warnings": [], "profile_idealised": false}
	Session.set_import_coypu_result({"alignments": [alignment], "runs": []})
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	Session.set_import_coypu_result({"alignments": [alignment], "runs": []})
	assert_str(Session.selection().id()).is_equal("al-1")
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "gone")
	Session.set_import_coypu_result({"alignments": [alignment], "runs": []})
	assert_str(Session.selection().id()).is_equal("")


func test_the_selection_forwards_its_change_to_the_event_bus() -> void:
	Session.selection().select(SelectionState.KIND_SOURCE, "t-1")
	assert_int(_log.count("selection")).is_equal(1)
	Session.selection().select(SelectionState.KIND_SOURCE, "t-1")
	assert_int(_log.count("selection")).is_equal(1)

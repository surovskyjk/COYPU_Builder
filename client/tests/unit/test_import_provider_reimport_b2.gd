extends GdUnitTestSuite
## The import dialog's re-import of an online source (T-156 B2): the stored request is sent back unchanged, only Overpass adds its endpoint
## from Settings, the clip, the download limit and the provider kind are locked, a service error goes to the Result step and leaves the
## source as it was, and the lock is lifted when the dialog is next used. The backend answers through a fake requester and the source seam.

## Every JSON number reads back as a float, so the stored numbers are written as floats too.
const _STORED := {"clip": {"type": "corridor", "buffer_m": 250.0}, "max_total": 500.0, "kind": "buildings"}
const _ENDPOINT := "https://overpass.test/api/interpreter"

var _replies: Dictionary = {}
var _calls: Array = []
var _sources: Dictionary = {}
var _list_reads := 0
var _watched: ImportDialog
var _step_during_overrides := -1


func before_test() -> void:
	_replies = {}
	_calls = []
	_sources = {}
	_list_reads = 0
	_watched = null
	_step_during_overrides = -1
	# Session keeps each source's detail until the source list changes: a detail cached by another test must not answer this one.
	EventBus.source_list_changed.emit()
	Session.set_source_request_override(_source_seam)
	Session.set_context_request_override(_context_seam)


func after_test() -> void:
	Session.set_source_request_override(Callable())
	Session.set_context_request_override(Callable())
	EventBus.source_list_changed.emit()
	Session.set_data_sources([] as Array[Dictionary])


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _err(code: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": code, "message": "The backend refused."}
	envelope.blobs = {}
	return envelope


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	if _replies.has(method):
		return _replies[method] as IpcEnvelope
	return _res({"readers": [], "providers": [_provider_entry()]}) if method == "import.formats" else _res({})


func _provider_entry() -> Dictionary:
	return {"provider_id": "osm-overpass", "title": "OpenStreetMap", "kinds": ["buildings"], "server": "",
		"default_query": _STORED, "description": "", "licence": "", "notices": [], "suffixes": []}


func _source_seam(method: String, params: Dictionary) -> Variant:
	if method == "source.get":
		return _res(_sources.get(String(params["source_id"]), {}))
	if method == "source.list":
		_list_reads += 1
	return _res({"sources": []})


func _context_seam(_method: String, _params: Dictionary) -> IpcEnvelope:
	if _watched != null:
		_step_during_overrides = int(_watched.get("_step"))
	return _res({"overrides": []})


func _provider_source(provider_id: String, query_text: String) -> Dictionary:
	return {"id": "b-osm", "kind": "buildings", "name": "OpenStreetMap", "format_id": "overpass", "settings": {},
		"origin": {"type": "provider", "provider_id": provider_id, "query": query_text, "sha256": []}}


func _dialog() -> ImportDialog:
	var dialog := ImportDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.requester = _request
	dialog.wait = func(_seconds: float) -> void: pass
	return dialog


func _query_text() -> String:
	return JSON.stringify(_STORED)


func _labels_text(box: Node) -> String:
	var texts := PackedStringArray()
	for label: Node in box.find_children("*", "Label", true, false):
		texts.append((label as Label).text)
	return "\n".join(texts)


func _calls_of(method: String) -> Array:
	var found: Array = []
	for call: Dictionary in _calls:
		if call["method"] == method:
			found.append(call["params"])
	return found


func test_a_stored_request_is_read_only_when_it_is_a_json_object_of_bounded_size() -> void:
	assert_bool(ImportDialog.stored_query("").is_empty()).is_true()
	assert_bool(ImportDialog.stored_query("{bad").is_empty()).is_true()
	assert_bool(ImportDialog.stored_query("[1, 2]").is_empty()).is_true()
	assert_bool(ImportDialog.stored_query("\"text\"").is_empty()).is_true()
	assert_bool(ImportDialog.stored_query("{\"pad\": \"" + "x".repeat(ImportDialog.STORED_QUERY_LIMIT) + "\"}").is_empty()).is_true()
	assert_dict(ImportDialog.stored_query(_query_text())).is_equal(_STORED)


func test_a_re_import_locks_the_clip_the_download_limit_and_the_kind_and_keeps_the_stored_request() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	var dialog := _dialog()
	await dialog.begin_provider_fetch("b-osm", [])
	assert_bool(bool(dialog.get("_reimport_locked"))).is_true()
	assert_bool((dialog.get("_clip") as OptionButton).disabled).is_true()
	assert_bool((dialog.get("_max_total") as NumberField).editable).is_false()
	assert_bool((dialog.get("_provider_kind") as OptionButton).disabled).is_true()
	assert_str(String(dialog.get("_provider_id"))).is_equal("osm-overpass")


## Only Overpass adds an endpoint, and it is the one Settings hold; every other field of the stored request goes back as it was stored.
func test_the_run_sends_the_stored_request_and_only_overpass_adds_its_endpoint() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	var dialog := _dialog()
	dialog.overpass_endpoint = _ENDPOINT
	await dialog.begin_provider_fetch("b-osm", [])
	var expected := _STORED.duplicate(true)
	expected["endpoint"] = _ENDPOINT
	assert_dict(dialog._run_query()).is_equal(expected)
	var params: Dictionary = dialog._import_params()
	assert_str(String(params["provider"])).is_equal("osm-overpass")
	assert_dict(params["query"] as Dictionary).is_equal(expected)
	assert_bool(params.has("paths")).is_false()


func test_another_provider_sends_its_stored_request_unchanged_without_an_endpoint() -> void:
	_sources["b-osm"] = _provider_source("copernicus-glo30", _query_text())
	_replies["import.formats"] = _res({"readers": [], "providers": [{"provider_id": "copernicus-glo30", "title": "Copernicus",
		"kinds": ["terrain"], "server": "https://provider.test", "default_query": {}, "description": "", "licence": "", "notices": [],
		"suffixes": []}]})
	var dialog := _dialog()
	dialog.overpass_endpoint = _ENDPOINT
	await dialog.begin_provider_fetch("b-osm", [])
	assert_dict(dialog._run_query()).is_equal(_STORED)


func test_a_stored_request_that_cannot_be_read_does_not_open_a_re_import() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", "{not json")
	var dialog := _dialog()
	await dialog.begin_provider_fetch("b-osm", [])
	assert_bool(bool(dialog.get("_reimport_locked"))).is_false()
	assert_bool(dialog.visible).is_false()


## A service error (the backend refuses the run) goes to the Result step, which says the source was not changed; it is not shown on the
## Settings step, and the import is not announced as a re-import.
func test_a_service_error_shows_the_result_step_and_leaves_the_source_as_it_was() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	_replies["import.run"] = _err("E_NOT_FOUND")
	var dialog := _dialog()
	dialog.overpass_endpoint = _ENDPOINT
	var announced: Array = []
	dialog.reimported.connect(func(result: Dictionary, _overrides: Array) -> void: announced.append(result))
	await dialog.begin_provider_fetch("b-osm", [])
	var runs := _calls_of("import.run")
	assert_int(runs.size()).is_equal(1)
	assert_str(String(runs[0]["reimport_of"])).is_equal("b-osm")
	assert_int(int(dialog.get("_step"))).is_equal(ImportDialog.STEP_RESULT)
	var text := _labels_text(dialog.get("_result_box"))
	assert_str(text).contains("was not re-imported").contains("Nothing was changed")
	assert_array(announced).is_empty()


func test_the_lock_is_lifted_when_the_dialog_is_next_used_for_a_plain_import() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	var dialog := _dialog()
	await dialog.begin_provider_fetch("b-osm", [])
	dialog._unlock_reimport()
	assert_bool(bool(dialog.get("_reimport_locked"))).is_false()
	assert_str(String(dialog.get("_provider_id"))).is_empty()
	assert_bool((dialog.get("_clip") as OptionButton).disabled).is_false()
	assert_bool((dialog.get("_max_total") as NumberField).editable).is_true()
	assert_bool((dialog.get("_provider_kind") as OptionButton).disabled).is_false()


## A confirmed fetch runs at once (T-156 B2, fix round 1, item 9): no wizard step is shown, no file is chosen, and the run carries the stored
## request with the Overpass endpoint. The Result step is the one shown at the end.
func test_a_confirmed_fetch_runs_at_once_with_no_wizard_step_and_no_file_to_attach() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	var dialog := _dialog()
	dialog.overpass_endpoint = _ENDPOINT
	assert_bool(await dialog.begin_provider_fetch("b-osm", [])).is_true()
	var runs := _calls_of("import.run")
	assert_int(runs.size()).is_equal(1)
	assert_int(int(dialog.get("_step"))).is_equal(ImportDialog.STEP_RESULT)
	assert_bool(runs[0].has("paths")).is_false()
	assert_bool((dialog.get("_files") as PackedStringArray).is_empty()).is_true()
	assert_bool((dialog.get("_file_dialog") as FileDialog).visible).is_false()
	assert_dict(runs[0]["query"] as Dictionary).is_equal(_STORED.merged({"endpoint": _ENDPOINT}))


## A stored box is fetched as it was stored, with no alignment in the project: the fetch does not wait for an alignment check.
func test_a_stored_box_is_fetched_without_any_alignment() -> void:
	var clip := {"type": "bbox", "min_e": 1.0, "min_n": 2.0, "max_e": 30.0, "max_n": 40.0}
	_sources["b-osm"] = _provider_source("osm-overpass", JSON.stringify({"clip": clip}))
	var dialog := _dialog()
	dialog.overpass_endpoint = _ENDPOINT
	assert_bool(await dialog.begin_provider_fetch("b-osm", [])).is_true()
	var runs := _calls_of("import.run")
	assert_int(runs.size()).is_equal(1)
	assert_dict(runs[0]["query"]["clip"] as Dictionary).is_equal(clip)


## The window opens on the progress step: the step is already the Import step while the run reads the overrides, and the Source page, where
## a file could be chosen, is hidden for the whole run (T-156 B2, fix round 1, item 9).
func test_the_run_is_shown_on_its_progress_step_and_the_source_page_is_hidden() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	var dialog := _dialog()
	_watched = dialog
	await dialog.begin_provider_fetch("b-osm", [])
	assert_int(_step_during_overrides).is_equal(ImportDialog.STEP_IMPORT)
	var pages: Array[Control] = dialog.get("_pages")
	assert_bool(pages[ImportDialog.STEP_SOURCE - 1].visible).is_false()
	# No step names are listed for an online re-import: its run and its result are all it shows (fix round 1, item 9).
	assert_bool((dialog.get("_steps_row") as Control).visible).is_false()
	assert_bool((dialog.get("_files") as PackedStringArray).is_empty()).is_true()
	_watched = null


## An import already running is not interrupted: the fetch says so on the status line and sends nothing (fix round 1, item 3).
func test_a_fetch_asked_while_an_import_runs_says_so_and_sends_nothing() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	var dialog := _dialog()
	var messages: Array = []
	var listener := func(text: String) -> void: messages.append(text)
	EventBus.status_message.connect(listener)
	dialog.set("_import_running", true)
	var started := await dialog.begin_provider_fetch("b-osm", [])
	EventBus.status_message.disconnect(listener)
	assert_bool(started).is_false()
	assert_array(_calls_of("import.run")).is_empty()
	assert_array(messages).contains_exactly(["The import is running"])


## After a time-out or a lost connection the Result step says the import may still finish, and never that nothing was changed (item 4). A
## connection lost after the request went out carries the request's id (fix round 2, S11), as a time-out does.
func test_a_time_out_or_a_lost_connection_never_says_nothing_was_changed() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	var sent_timeout := _err("E_TIMEOUT")
	sent_timeout.id = "req-1"
	var lost_after_send := _err("E_DISCONNECTED")
	lost_after_send.id = "req-2"
	var replies: Dictionary = {"E_TIMEOUT": sent_timeout, "E_DISCONNECTED": lost_after_send}
	for code: String in ["E_TIMEOUT", "E_DISCONNECTED"]:
		_replies["import.run"] = replies[code]
		# Each failure gets its own dialog, hidden and freed before the next: two open windows of one parent are an engine error.
		var dialog := ImportDialog.new()
		add_child(dialog)
		dialog.requester = _request
		dialog.wait = func(_seconds: float) -> void: pass
		await dialog.begin_provider_fetch("b-osm", [])
		var text := _labels_text(dialog.get("_result_box"))
		assert_str(text).append_failure_message(code).contains("may still finish").not_contains("Nothing was changed")
		dialog.hide()
		remove_child(dialog)
		dialog.free()
		await get_tree().process_frame


## A request the client could not send (the backend was not connected) changed nothing, so the Result step says nothing was sent and the project
## is unchanged, and never that the import may still finish (fix round 2, S11).
func test_a_request_that_was_never_sent_says_nothing_was_sent_and_may_not_finish() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	# The backend's request answers an unsent request with an E_DISCONNECTED envelope that has no id (Backend.request).
	_replies["import.run"] = _err("E_DISCONNECTED")
	var dialog := _dialog()
	await dialog.begin_provider_fetch("b-osm", [])
	var text := _labels_text(dialog.get("_result_box"))
	assert_str(text).contains("Nothing was sent to the backend, so the project is unchanged.").not_contains("may still finish")


## The progress view of a direct fetch (fix round 2, S10): while the run is in flight, Back and the primary button are hidden, Cancel stays,
## and the running line and the timer use the same text colour, not the error colour. After the run the Result step has its Close button.
func test_the_direct_fetch_progress_view_hides_back_and_the_primary_button_and_keeps_cancel() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	var dialog := _dialog()
	# The preset's theme decides the colours: without it the error variation is not defined and the test would prove nothing.
	var theme := load("res://addons/coypu_shell/ui/theme/engineering_theme.tres") as Theme
	dialog.theme = theme
	var snap: Dictionary = {}
	dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		if method == "import.run":
			snap["ok"] = dialog.get_ok_button().visible
			snap["back"] = (dialog.get("_back") as Button).visible
			snap["cancel"] = dialog.get_cancel_button().visible
			snap["hint_visible"] = (dialog.get("_hint") as Label).visible
			snap["hint_text"] = (dialog.get("_hint") as Label).text
			snap["hint_colour"] = (dialog.get("_hint") as Label).get_theme_color(&"font_color")
			snap["timer_visible"] = (dialog.get("_import_busy") as Label).visible
			snap["timer_colour"] = (dialog.get("_import_busy") as Label).get_theme_color(&"font_color")
			snap["timer_text"] = (dialog.get("_import_busy") as Label).text
			return _err("E_NOT_FOUND")
		return _request(method, params)
	await dialog.begin_provider_fetch("b-osm", [])
	assert_bool(snap.get("ok", true)).append_failure_message("Fetch is shown while the direct fetch runs").is_false()
	assert_bool(snap.get("back", true)).append_failure_message("Back is shown while the direct fetch runs").is_false()
	assert_bool(snap.get("cancel", false)).append_failure_message("Cancel is hidden while the direct fetch runs").is_true()
	assert_bool(snap.get("hint_visible", false)).is_true()
	assert_str(String(snap.get("hint_text", ""))).is_equal("The import is running")
	assert_bool(snap.get("timer_visible", false)).is_true()
	assert_str(String(snap.get("timer_text", ""))).starts_with("Importing…")
	# The running line and the timer are drawn in the ordinary text colour, not the error colour (the preset's Label and ErrorLabel colours).
	var ordinary := theme.get_color(&"font_color", &"Label")
	var error := theme.get_color(&"font_color", &"ErrorLabel")
	assert_that(error).is_not_equal(ordinary)
	assert_that(snap.get("hint_colour")).append_failure_message("the running line is not the ordinary text colour").is_equal(ordinary)
	assert_that(snap.get("timer_colour")).append_failure_message("the timer is not the ordinary text colour").is_equal(ordinary)
	# The run ended with an error, so the Result step is shown with its one button back.
	assert_bool(dialog.get_ok_button().visible).is_true()
	assert_str(dialog.get_ok_button().text).is_equal("Close")


## A file re-import asked while an import runs says so on the status line, as a provider re-import does, and sends nothing (fix round 2, S13).
func test_a_file_re_import_asked_while_an_import_runs_says_so_and_sends_nothing() -> void:
	var dialog := _dialog()
	var messages: Array = []
	var listener := func(text: String) -> void: messages.append(text)
	EventBus.status_message.connect(listener)
	dialog.set("_import_running", true)
	await dialog.begin_reimport("b-file", [])
	EventBus.status_message.disconnect(listener)
	assert_array(_calls).is_empty()
	assert_array(messages).contains_exactly(["The import is running"])
	assert_bool(dialog.visible).is_false()


## After an uncertain failure the source list is read again at the next project change, not before (fix round 1, item 4).
func test_after_a_time_out_the_source_list_is_read_again_at_the_next_project_change() -> void:
	_sources["b-osm"] = _provider_source("osm-overpass", _query_text())
	_replies["import.run"] = _err("E_TIMEOUT")
	# Session also re-lists on a project change, so its own handler is set aside: only the dialog's re-read can answer here.
	var session_handler := Callable(Session, "_on_project_changed_selection")
	var session_listens := EventBus.project_changed.is_connected(session_handler)
	if session_listens:
		EventBus.project_changed.disconnect(session_handler)
	var dialog := _dialog()
	await dialog.begin_provider_fetch("b-osm", [])
	var before := _list_reads
	await get_tree().process_frame
	assert_int(_list_reads).is_equal(before)
	EventBus.project_changed.emit()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(_list_reads).is_greater(before)
	# The one-shot connection is spent by the first change.
	assert_bool(EventBus.project_changed.is_connected(Callable(dialog, "_on_project_changed_after_uncertain_import"))).is_false()
	if session_listens:
		EventBus.project_changed.connect(session_handler)

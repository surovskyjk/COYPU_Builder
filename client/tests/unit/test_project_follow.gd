extends GdUnitTestSuite
## F70: the app follows a joined connection's change. An event with `by_you` false refreshes the mirror once per frame when the
## project is the same, and asks the shell to switch when it is another. An event of this app's own changes only the title and
## the flag. The backend is a seam: no process is started.

var _tallies := {}
var _hooks: Array = []
var _project_gets := 0
var _project_result: Dictionary = {}
var _run_entries: Array = []
var _source_entries: Array = []
var _reloads := 0
var _statuses: Array[String] = []
var _errors: Array[String] = []
var _mirror_error := ""  # a `project.get` that fails with this code
var _replace_on_runs := false  # the project is replaced while `run.list` is read
var _replace_on_get := false  # the project is replaced while `project.get` is read
var _replace_on_sources := false  # the project is replaced while `source.list` is read
var _switch_extra: Dictionary = {}  # merged into the project `project.get` gives for a switch
var _switch_error := ""  # a `project.get` of a switch that fails with this code


func before_test() -> void:
	_tallies = {}
	_project_gets = 0
	_reloads = 0
	_project_result = {}
	_run_entries = []
	_source_entries = []
	_statuses = []
	_errors = []
	_mirror_error = ""
	_replace_on_runs = false
	_replace_on_get = false
	_replace_on_sources = false
	_switch_extra = {}
	_switch_error = ""
	_hook(EventBus.alignments_changed, "alignments")
	_hook(EventBus.runs_changed, "runs")
	_hook(EventBus.source_list_changed, "sources")
	_hook(EventBus.project_switched_elsewhere, "switched")
	EventBus.status_message.connect(_record_status)
	EventBus.backend_error.connect(_record_error)
	Session.set_mirror_request_override(Callable(self, "_answer_mirror"))
	Session.set_source_request_override(Callable(self, "_answer_sources"))
	Session.set_project_info(_project("p-1", ["a1"]))
	_tallies = {}
	_project_gets = 0


func after_test() -> void:
	for pair: Array in _hooks:
		(pair[0] as Signal).disconnect(pair[1])
	_hooks.clear()
	if EventBus.status_message.is_connected(_record_status):
		EventBus.status_message.disconnect(_record_status)
	if EventBus.backend_error.is_connected(_record_error):
		EventBus.backend_error.disconnect(_record_error)
	Session.take_pending_status()
	Session.take_pending_message()
	Session.replace_project({}, PackedStringArray())
	Session.set_mirror_request_override(Callable())
	Session.set_source_request_override(Callable())
	Session.selection().clear()


func _record_status(text: String) -> void:
	_statuses.append(text)


func _record_error(code: String, _message: String) -> void:
	_errors.append(code)


func _hook(sig: Signal, key: String) -> void:
	var callable := _tally.bind(key)
	sig.connect(callable)
	_hooks.append([sig, callable])


func _tally(key: String) -> void:
	_tallies[key] = int(_tallies.get(key, 0)) + 1


func _count(key: String) -> int:
	return int(_tallies.get(key, 0))


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _answer_mirror(method: String, _params: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.method = method
	envelope.blobs = {}
	if method == "project.get":
		_project_gets += 1
		if not _mirror_error.is_empty():
			return _failed(method, _mirror_error)
		if _replace_on_get:
			Session.replace_project(_project("p-7", ["z1"]), PackedStringArray())
		envelope.result = _project_result
	else:
		if _replace_on_runs:
			Session.replace_project(_project("p-7", ["z1"]), PackedStringArray())
		envelope.result = {"runs": _run_entries}
	return envelope


func _failed(method: String, code: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.method = method
	envelope.result = {}
	envelope.error = {"code": code, "message": "refused by the seam"}
	envelope.blobs = {}
	return envelope


func _answer_sources(method: String, _params: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.method = method
	envelope.blobs = {}
	if _replace_on_sources:
		_replace_on_sources = false  # the replacement asks for the sources again, which must not replace again
		Session.replace_project(_project("p-7", ["z1"]), PackedStringArray())
	envelope.result = {"sources": _source_entries}
	return envelope


func _answer_switch(method: String, _params: Dictionary, _timeout: float) -> IpcEnvelope:
	if not _switch_error.is_empty():
		return _failed(method, _switch_error)
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.method = method
	envelope.blobs = {}
	envelope.result = _project("p-9", ["n1"])
	envelope.result.merge(_switch_extra, true)
	return envelope


func _count_reload() -> void:
	_reloads += 1


func _project(project_id: String, alignment_ids: Array) -> Dictionary:
	var alignments: Array = []
	for alignment_id: String in alignment_ids:
		alignments.append({"alignment_id": alignment_id, "name": alignment_id.to_upper()})
	return {"project_id": project_id, "name": "Kralupy", "path": null, "dirty": true, "crs": "EPSG:5514", "alignments": alignments}


func _event(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "evt"
	envelope.method = "project.state"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _state(project_id: String, by_you: bool, revision: int) -> Dictionary:
	return {"project_id": project_id, "name": "Kralupy", "path": null, "dirty": true, "session_revision": revision, "by_you": by_you}


func test_a_change_of_this_app_moves_only_the_title_and_the_flag() -> void:
	Session.set_project_state({"project_id": "p-1", "name": "Kralupy", "path": null, "dirty": false})
	_tallies = {}
	Backend.event_received.emit(_event(_state("p-1", true, 2)))
	await _settle()
	assert_bool(Session.project_state()["dirty"]).is_true()
	assert_int(_project_gets).is_equal(0)
	assert_int(_count("alignments")).is_equal(0)
	assert_int(_count("sources")).is_equal(0)
	assert_int(_count("switched")).is_equal(0)


func test_an_event_without_by_you_is_taken_as_this_apps_own() -> void:
	var result := _state("p-1", true, 2)
	result.erase("by_you")
	Backend.event_received.emit(_event(result))
	await _settle()
	assert_int(_project_gets).is_equal(0)
	assert_int(_count("switched")).is_equal(0)


func test_three_events_of_one_frame_refresh_the_panes_once() -> void:
	_project_result = _project("p-1", ["a1", "a2"])
	_run_entries = [{"run_id": "r1", "name": "Run"}]
	_source_entries = [{"id": "s1", "kind": "terrain", "name": "Terrain"}]
	Backend.event_received.emit(_event(_state("p-1", false, 2)))
	Backend.event_received.emit(_event(_state("p-1", false, 3)))
	Backend.event_received.emit(_event(_state("p-1", false, 4)))
	await _settle()
	assert_int(_project_gets).is_equal(1)
	assert_int(_count("alignments")).is_equal(1)
	assert_int(_count("runs")).is_equal(1)
	assert_int(_count("sources")).is_equal(1)
	assert_int(Session.alignments().size()).is_equal(2)
	assert_int(Session.sources().size()).is_equal(1)
	assert_int(_count("switched")).is_equal(0)


func test_a_refresh_tells_a_pane_only_of_a_list_that_changed() -> void:
	_project_result = _project("p-1", ["a1", "a2"])
	_source_entries = [{"id": "s1", "kind": "terrain", "name": "Terrain"}]
	Backend.event_received.emit(_event(_state("p-1", false, 2)))
	await _settle()
	assert_int(_count("alignments")).is_equal(1)
	assert_int(_count("sources")).is_equal(1)
	Backend.event_received.emit(_event(_state("p-1", false, 3)))
	await _settle()
	assert_int(_project_gets).is_equal(2)
	assert_int(_count("alignments")).is_equal(1)
	assert_int(_count("sources")).is_equal(1)


func test_a_refresh_keeps_a_selected_alignment_while_it_is_listed() -> void:
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "a1")
	_project_result = _project("p-1", ["a1", "a2"])
	Backend.event_received.emit(_event(_state("p-1", false, 2)))
	await _settle()
	assert_bool(Session.selection().is_selected(SelectionState.KIND_ALIGNMENT, "a1")).is_true()
	_project_result = _project("p-1", ["a2"])
	Backend.event_received.emit(_event(_state("p-1", false, 3)))
	await _settle()
	assert_bool(Session.selection().is_selected(SelectionState.KIND_ALIGNMENT, "a1")).is_false()


func test_another_project_id_asks_the_shell_to_switch_and_refreshes_nothing() -> void:
	Backend.event_received.emit(_event(_state("p-9", false, 2)))
	await _settle()
	assert_int(_count("switched")).is_equal(1)
	assert_int(_project_gets).is_equal(0)
	assert_int(_count("alignments")).is_equal(0)


func test_the_switch_reads_the_project_and_reloads_the_shell() -> void:
	var files := ProjectFiles.new()
	files.set_request_override(Callable(self, "_answer_switch"))
	files.set_reload_override(Callable(self, "_count_reload"))
	await files.follow_switch()
	assert_int(_reloads).is_equal(1)
	assert_str(Session.project_id()).is_equal("p-9")


func test_a_switch_waits_for_the_command_in_flight_and_then_reloads() -> void:
	var files := ProjectFiles.new()
	files.set_request_override(Callable(self, "_answer_switch"))
	files.set_reload_override(Callable(self, "_count_reload"))
	assert_bool(files._begin()).is_true()
	await files.follow_switch()
	assert_int(_reloads).is_equal(0)
	files._end()
	await _settle()
	assert_int(_reloads).is_equal(1)
	assert_str(Session.project_id()).is_equal("p-9")


# --- the fix round (F70): a switch, the base point, the notes, the guards and the wiring --------------------------


func _built_shell() -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	return shell


func test_a_refresh_that_brings_a_new_base_point_asks_for_a_switch_and_refreshes_nothing() -> void:
	_project_result = _project("p-1", ["a1", "a2"])
	_project_result["base_point"] = {"easting": 1.0, "northing": 2.0, "height": 3.0}
	Backend.event_received.emit(_event(_state("p-1", false, 2)))
	await _settle()
	assert_int(_count("switched")).is_equal(1)
	assert_int(_count("alignments")).is_equal(0)
	assert_int(Session.alignments().size()).is_equal(1)


func test_the_same_id_at_another_path_is_a_switch_as_a_copy_opened_is() -> void:
	var state := _state("p-1", false, 2)
	state["path"] = "Kralupy copy.coypub"
	Backend.event_received.emit(_event(state))
	await _settle()
	assert_int(_count("switched")).is_equal(1)
	assert_int(_project_gets).is_equal(0)


func test_the_same_id_at_the_same_path_is_a_refresh() -> void:
	Session.set_project_state({"project_id": "p-1", "name": "Kralupy", "path": "Kralupy.coypub", "dirty": true})
	var state := _state("p-1", false, 2)
	state["path"] = "Kralupy.coypub"
	Backend.event_received.emit(_event(state))
	await _settle()
	assert_int(_project_gets).is_equal(1)
	assert_int(_count("switched")).is_equal(0)


func test_three_events_naming_another_project_in_one_frame_announce_one_switch() -> void:
	Backend.event_received.emit(_event(_state("p-9", false, 2)))
	Backend.event_received.emit(_event(_state("p-9", false, 3)))
	Backend.event_received.emit(_event(_state("p-9", false, 4)))
	await _settle()
	assert_int(_count("switched")).is_equal(1)
	assert_int(_project_gets).is_equal(0)


func test_a_refresh_says_once_what_the_assistant_changed() -> void:
	_project_result = _project("p-1", ["a1", "a2"])
	Backend.event_received.emit(_event(_state("p-1", false, 2)))
	Backend.event_received.emit(_event(_state("p-1", false, 3)))
	Backend.event_received.emit(_event(_state("p-1", false, 4)))
	await _settle()
	assert_int(_statuses.size()).is_equal(1)
	assert_str(_statuses[0]).is_equal("An assistant changed the project.")


func test_a_change_of_this_app_says_nothing_in_the_status_bar() -> void:
	Backend.event_received.emit(_event(_state("p-1", true, 2)))
	await _settle()
	assert_int(_statuses.size()).is_equal(0)


func test_a_refresh_whose_read_fails_reports_the_error_and_changes_nothing() -> void:
	_mirror_error = "E_INTERNAL"
	Backend.event_received.emit(_event(_state("p-1", false, 2)))
	await _settle()
	assert_int(_errors.size()).is_equal(1)
	assert_str(_errors[0]).is_equal("E_INTERNAL")
	assert_int(_count("alignments")).is_equal(0)
	assert_int(_statuses.size()).is_equal(0)


func test_a_refresh_that_finds_no_project_reports_nothing() -> void:
	_mirror_error = "E_NO_PROJECT"
	Backend.event_received.emit(_event(_state("p-1", false, 2)))
	await _settle()
	assert_int(_errors.size()).is_equal(0)
	assert_int(Session.alignments().size()).is_equal(1)


func test_a_refresh_whose_project_is_replaced_while_the_run_list_is_read_writes_nothing() -> void:
	_project_result = _project("p-1", ["a1", "a2"])
	_run_entries = [{"run_id": "r1", "name": "Run"}]
	_replace_on_runs = true
	Backend.event_received.emit(_event(_state("p-1", false, 2)))
	await _settle()
	assert_str(Session.project_id()).is_equal("p-7")
	assert_bool(Session.runs().is_empty()).is_true()
	assert_int(Session.alignments().size()).is_equal(1)
	assert_int(_count("runs")).is_equal(0)
	assert_int(_statuses.size()).is_equal(0)  # no note of a change that went to another project


func test_a_refresh_whose_project_is_replaced_while_the_source_list_is_read_says_nothing() -> void:
	_project_result = _project("p-1", ["a1", "a2"])
	_source_entries = [{"id": "s1", "kind": "terrain", "name": "Terrain"}]
	_replace_on_sources = true
	Backend.event_received.emit(_event(_state("p-1", false, 2)))
	await _settle()
	assert_str(Session.project_id()).is_equal("p-7")
	assert_int(Session.alignments().size()).is_equal(1)
	assert_int(_statuses.size()).is_equal(0)


func test_a_refresh_whose_project_is_replaced_while_the_project_is_read_writes_nothing() -> void:
	_project_result = _project("p-1", ["a1", "a2"])
	_replace_on_get = true
	Backend.event_received.emit(_event(_state("p-1", false, 2)))
	await _settle()
	assert_str(Session.project_id()).is_equal("p-7")
	assert_int(Session.alignments().size()).is_equal(1)
	assert_int(_statuses.size()).is_equal(0)


func test_runs_changed_only_when_the_runs_changed() -> void:
	_run_entries = [{"run_id": "r1", "name": "Run"}]
	await Session.fetch_runs()
	assert_int(_count("runs")).is_equal(1)
	await Session.fetch_runs()
	assert_int(_count("runs")).is_equal(1)
	assert_int(Session.runs().size()).is_equal(1)


func test_a_switch_to_an_opened_file_stages_its_warnings_and_names_the_open_for_the_reloaded_shell() -> void:
	_switch_extra = {"path": "Kralupy.coypub", "name": "Kralupy", "warnings": ["it is read-only"],
		"warning_refs": [{"key": "open.read_only_folder", "args": {"name": "Kralupy.coypub"}, "message": "it is read-only"}]}
	var files := ProjectFiles.new()
	files.set_request_override(Callable(self, "_answer_switch"))
	files.set_reload_override(Callable(self, "_count_reload"))
	var locale := TranslationServer.get_locale()
	TranslationServer.set_locale("cs")
	await files.follow_switch()
	TranslationServer.set_locale(locale)
	assert_int(_reloads).is_equal(1)
	assert_int(Session.project_warnings().size()).is_equal(1)
	assert_str(Session.project_warnings()[0]).contains("„Kralupy.coypub“ otevřen jen pro čtení")
	assert_str(Session.take_pending_status()).is_equal("Asistent otevřel Kralupy.")


func test_a_switch_to_a_project_without_a_file_says_an_assistant_created_it() -> void:
	var files := ProjectFiles.new()
	files.set_request_override(Callable(self, "_answer_switch"))
	files.set_reload_override(Callable(self, "_count_reload"))
	await files.follow_switch()
	assert_int(_reloads).is_equal(1)
	assert_str(Session.take_pending_status()).is_equal("An assistant created a new project.")


func test_a_failed_switch_read_keeps_the_scene_and_shows_the_sentence() -> void:
	_switch_error = "E_BAD_PARAMS"
	var files := ProjectFiles.new()
	files.set_request_override(Callable(self, "_answer_switch"))
	files.set_reload_override(Callable(self, "_count_reload"))
	await files.follow_switch()
	assert_int(_reloads).is_equal(0)
	assert_int(_statuses.size()).is_equal(1)
	assert_str(_statuses[0]).is_equal("refused by the seam")
	assert_bool(Session.take_pending_status().is_empty()).is_true()
	assert_bool(files.is_busy()).is_false()


func test_the_reloaded_shell_shows_the_assistants_note_after_the_warnings_once() -> void:
	Session.stage_project_switch(_project("p-9", ["n1"]), PackedStringArray(["w1"]))
	Session.set_pending_status("An assistant opened Kralupy.")
	var shell := await _built_shell()
	assert_str(shell.status_message_text()).is_equal("An assistant opened Kralupy.")
	assert_bool(shell.project_files().failure_dialog().visible).is_false()
	assert_str(Session.take_pending_status()).is_empty()
	shell.show_message("")
	shell.show_switch_notices()
	assert_str(shell.status_message_text()).is_equal(UiShell.open_warnings_text(1))  # the note is not shown again


func test_the_shell_reloads_once_when_joined_changes_name_another_project() -> void:
	var shell := await _built_shell()
	var files := shell.project_files()
	files.set_request_override(Callable(self, "_answer_switch"))
	files.set_reload_override(Callable(self, "_count_reload"))
	Backend.event_received.emit(_event(_state("p-9", false, 2)))
	Backend.event_received.emit(_event(_state("p-9", false, 3)))
	Backend.event_received.emit(_event(_state("p-9", false, 4)))
	await _settle()
	assert_int(_reloads).is_equal(1)
	assert_str(Session.project_id()).is_equal("p-9")


# --- F72: a save is not a replacement; the epoch tells a replacement from a save ---------------------------------


## T-166 B1: a `document.changed` event moves the revision and reads the mirror again, quietly: an undo or redo has its own note.
func test_a_document_changed_event_moves_the_revision_and_reads_the_mirror_without_a_note() -> void:
	var gets := _project_gets
	Backend.document_changed.emit({"revision": 7, "added": [], "changed": ["a1"], "removed": [], "sources": [], "full": false})
	await _settle()
	assert_int(Session.document_revision()).is_equal(7)
	assert_int(_project_gets).is_equal(gets + 1)
	assert_bool(_statuses.has("An assistant changed the project.")).is_false()


## T-166 B1: a change another connection made still says so: the assistant's note follows its `document.changed` event.
func test_a_change_of_another_connection_keeps_its_note_after_the_document_changed_event() -> void:
	_project_result = _project("p-1", ["a1"])  # the mirror's read answers for the project the session holds
	Backend.document_changed.emit({"revision": 8, "added": [], "changed": ["a1"], "removed": [], "sources": ["s1"], "full": false})
	Backend.event_received.emit(_event(_state("p-1", false, 8)))
	await _settle()
	assert_int(Session.document_revision()).is_equal(8)
	assert_bool(_statuses.has("An assistant changed the project.")).is_true()


## T-166 B1 (decision 1): this connection's own change that moves the base point does not switch the project: its reply updated the scene.
func test_an_own_change_that_moves_the_base_point_does_not_switch_the_project() -> void:
	_project_result = _moved_base_point_project()
	Backend.document_changed.emit({"revision": 9, "added": [], "changed": ["a1"], "removed": [], "sources": [], "full": false, "own": true})
	await _settle()
	assert_int(_count("switched")).is_equal(0)
	assert_int(Session.document_revision()).is_equal(9)


## T-166 B1 (decision 1): a change another connection made that moves the base point is a switch to the project, as before.
func test_another_connections_change_that_moves_the_base_point_switches_the_project() -> void:
	_project_result = _moved_base_point_project()
	Backend.document_changed.emit({"revision": 9, "added": [], "changed": ["a1"], "removed": [], "sources": [], "full": false, "own": false})
	await _settle()
	assert_int(_count("switched")).is_equal(1)


## T-166 B2: an own undo of the first import, which set the base point, re-places the scene without a switch. The base point
## goes (the scene is placed against (0, 0, 0), as the backend places it), [signal Origin.base_point_changed] fires once, and the
## tables cached against the old base point are dropped; the redo places the scene against the base point again.
func test_an_own_undo_and_redo_of_the_first_import_re_place_the_scene_without_a_switch() -> void:
	_project_result = _moved_base_point_project()
	Backend.document_changed.emit({"revision": 1, "added": ["a1"], "changed": [], "removed": [], "sources": [], "full": true, "own": true})
	await _settle()
	assert_bool(Origin.is_at(1000.0, 2000.0, 0.0)).is_true()
	var moves: Array = []
	var record := func(easting: float, northing: float, height: float) -> void: moves.append(Vector3(easting, northing, height))
	Origin.base_point_changed.connect(record)
	Session._alignment_tables["a1"] = {"spacing_m": 1.0, "table": null}  # a table placed against the old base point
	_project_result = _project("p-1", [])  # the undo: no alignment, no base point
	Backend.document_changed.emit({"revision": 2, "added": [], "changed": [], "removed": ["a1"], "sources": [], "full": true, "own": true})
	await _settle()
	assert_int(_count("switched")).is_equal(0)
	assert_bool(Origin.has_base_point()).is_false()
	assert_array(moves).is_equal([Vector3.ZERO])
	assert_bool(Session._alignment_tables.has("a1")).is_false()
	_project_result = _moved_base_point_project()  # the redo
	Backend.document_changed.emit({"revision": 3, "added": ["a1"], "changed": [], "removed": [], "sources": [], "full": true, "own": true})
	await _settle()
	Origin.base_point_changed.disconnect(record)
	assert_int(_count("switched")).is_equal(0)
	assert_bool(Origin.is_at(1000.0, 2000.0, 0.0)).is_true()
	assert_array(moves).is_equal([Vector3.ZERO, Vector3(1000.0, 2000.0, 0.0)])


## T-166 B2: a refresh that leaves the base point where it is does not place the scene again.
func test_a_refresh_with_the_same_base_point_does_not_re_place_the_scene() -> void:
	_project_result = _moved_base_point_project()
	Backend.document_changed.emit({"revision": 1, "added": [], "changed": ["a1"], "removed": [], "sources": [], "full": false, "own": true})
	await _settle()
	var moves := [0]
	var record := func(_easting: float, _northing: float, _height: float) -> void: moves[0] += 1
	Origin.base_point_changed.connect(record)
	Backend.document_changed.emit({"revision": 2, "added": [], "changed": ["a1"], "removed": [], "sources": [], "full": false, "own": true})
	await _settle()
	Origin.base_point_changed.disconnect(record)
	assert_int(moves[0]).is_equal(0)
	assert_bool(Origin.is_at(1000.0, 2000.0, 0.0)).is_true()


func _moved_base_point_project() -> Dictionary:
	var moved := _project("p-1", ["a1"])
	moved["base_point"] = {"easting": 1000.0, "northing": 2000.0, "height": 0.0}
	return moved


func _project_at(project_id: String, epoch: int, alignment_ids: Array, path: Variant = null) -> Dictionary:
	var result := _project(project_id, alignment_ids)
	result["epoch"] = epoch
	result["path"] = path
	return result


func _epoch_state(project_id: String, by_you: bool, revision: int, epoch: int, path: Variant) -> Dictionary:
	var state := _state(project_id, by_you, revision)
	state["epoch"] = epoch
	state["path"] = path
	return state


func test_a_save_to_a_new_path_at_the_same_epoch_moves_the_title_and_path_and_reloads_nothing() -> void:
	var project := _project_at("p-1", 1, ["a1"])
	project["name"] = "Untitled"
	Session.set_project_info(project)
	_tallies = {}
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 2, 1, "Kralupy.coypub")))
	await _settle()
	assert_str(String(Session.project_state()["path"])).is_equal("Kralupy.coypub")
	assert_str(String(Session.project_state()["name"])).is_equal("Kralupy")
	assert_int(_project_gets).is_equal(0)
	assert_int(_count("alignments")).is_equal(0)
	assert_int(_count("sources")).is_equal(0)
	assert_int(_count("switched")).is_equal(0)
	assert_int(_statuses.size()).is_equal(1)
	assert_str(_statuses[0]).is_equal("An assistant saved the project.")


func test_a_save_says_only_the_save_note_when_a_refresh_runs_in_the_same_frame() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"]))
	_project_result = _project_at("p-1", 1, ["a1", "a2"], "Kralupy.coypub")
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 2, 1, null)))
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 3, 1, "Kralupy.coypub")))
	await _settle()
	assert_int(_project_gets).is_equal(1)
	assert_bool(_statuses.has("An assistant changed the project.")).is_false()
	assert_str(_statuses.back()).is_equal("An assistant saved the project.")


func test_a_change_after_a_save_says_it_changed_the_project() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"]))
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 2, 1, "Kralupy.coypub")))
	await _settle()
	_project_result = _project_at("p-1", 1, ["a1", "a2"], "Kralupy.coypub")
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 3, 1, "Kralupy.coypub")))
	await _settle()
	assert_int(_project_gets).is_equal(1)
	assert_int(_statuses.size()).is_equal(2)
	assert_str(_statuses.back()).is_equal("An assistant changed the project.")


func test_the_same_id_and_epoch_at_the_same_path_is_a_refresh_not_a_save() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"], "Kralupy.coypub"))
	_project_result = _project_at("p-1", 1, ["a1", "a2"], "Kralupy.coypub")
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 2, 1, "Kralupy.coypub")))
	await _settle()
	assert_int(_project_gets).is_equal(1)
	assert_int(_count("switched")).is_equal(0)
	assert_str(_statuses.back()).is_equal("An assistant changed the project.")


func test_a_new_epoch_of_the_same_id_is_a_replacement_even_at_the_same_path() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"]))
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 2, 2, null)))
	await _settle()
	assert_int(_count("switched")).is_equal(1)
	assert_int(_project_gets).is_equal(0)
	assert_int(_statuses.size()).is_equal(0)


func test_a_new_epoch_at_a_new_path_is_a_replacement_and_not_a_save() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"]))
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 2, 2, "Kralupy copy.coypub")))
	await _settle()
	assert_int(_count("switched")).is_equal(1)
	assert_int(_project_gets).is_equal(0)
	assert_int(_statuses.size()).is_equal(0)


func test_another_id_at_the_same_epoch_and_a_new_path_is_a_replacement_and_not_a_save() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"]))
	Backend.event_received.emit(_event(_epoch_state("p-9", false, 2, 1, "Kralupy.coypub")))
	await _settle()
	assert_int(_count("switched")).is_equal(1)
	assert_int(_statuses.size()).is_equal(0)


func test_an_event_without_epoch_keeps_the_path_rule_over_a_mirror_with_an_epoch() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"]))
	var state := _state("p-1", false, 2)
	state["path"] = "Kralupy copy.coypub"
	Backend.event_received.emit(_event(state))
	await _settle()
	assert_int(_count("switched")).is_equal(1)
	assert_int(_project_gets).is_equal(0)
	assert_int(_statuses.size()).is_equal(0)


func test_the_mirror_takes_the_epoch_from_project_get() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"]))
	_project_result = _project_at("p-1", 4, ["a1", "a2"])
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 2, 1, null)))
	await _settle()
	assert_int(_project_gets).is_equal(1)
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 3, 4, "Kralupy.coypub")))
	await _settle()
	assert_int(_count("switched")).is_equal(0)
	assert_str(_statuses.back()).is_equal("An assistant saved the project.")


func test_the_mirror_takes_the_epoch_from_each_event_even_of_this_app() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"]))
	Backend.event_received.emit(_event(_epoch_state("p-1", true, 2, 5, null)))
	await _settle()
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 3, 5, "Kralupy.coypub")))
	await _settle()
	assert_int(_count("switched")).is_equal(0)
	assert_int(_project_gets).is_equal(0)
	assert_str(_statuses.back()).is_equal("An assistant saved the project.")


func test_a_change_of_this_app_at_a_new_epoch_and_path_moves_only_the_title_and_the_flag() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"]))
	Backend.event_received.emit(_event(_epoch_state("p-1", true, 2, 2, "Kralupy.coypub")))
	await _settle()
	assert_int(_count("switched")).is_equal(0)
	assert_int(_project_gets).is_equal(0)
	assert_int(_statuses.size()).is_equal(0)
	assert_str(String(Session.project_state()["path"])).is_equal("Kralupy.coypub")


func test_the_shell_shows_the_save_note_and_reloads_nothing_when_an_assistant_saves() -> void:
	Session.set_project_info(_project_at("p-1", 1, ["a1"]))
	var shell := await _built_shell()
	var files := shell.project_files()
	files.set_request_override(Callable(self, "_answer_switch"))
	files.set_reload_override(Callable(self, "_count_reload"))
	Backend.event_received.emit(_event(_epoch_state("p-1", false, 2, 1, "Kralupy.coypub")))
	await _settle()
	assert_int(_reloads).is_equal(0)
	assert_str(shell.status_message_text()).is_equal("An assistant saved the project.")
	assert_str(Session.project_id()).is_equal("p-1")


func test_a_save_to_its_own_path_that_clears_the_flag_is_a_save_and_reloads_nothing() -> void:
	var project := _project_at("p-1", 1, ["a1"], "Kralupy.coypub")
	project["name"] = "Untitled"
	Session.set_project_info(project)
	_tallies = {}
	var state := _epoch_state("p-1", false, 2, 1, "Kralupy.coypub")
	state["dirty"] = false
	Backend.event_received.emit(_event(state))
	await _settle()
	assert_str(String(Session.project_state()["name"])).is_equal("Kralupy")
	assert_bool(bool(Session.project_state()["dirty"])).is_false()
	assert_int(_project_gets).is_equal(0)
	assert_int(_count("alignments")).is_equal(0)
	assert_int(_count("sources")).is_equal(0)
	assert_int(_count("switched")).is_equal(0)
	assert_int(_statuses.size()).is_equal(1)
	assert_str(_statuses[0]).is_equal("An assistant saved the project.")

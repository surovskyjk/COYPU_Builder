extends GdUnitTestSuite
## The Sheets page against the real backend (T-221 A, acceptance criterion 4). The Kralupy LandXML is imported into a new project and
## its longest alignment derived into a design in this suite. The Sheets editor on the real shell generates the built-in example drawing
## set over the design through its dialog and shows the first plan sheet; showing another sheet during a compose cancels the first; an
## export of the whole set cancelled at its first `job.progress` answers `E_CANCELLED` and leaves no file; and the whole set is written as
## SVG and PDF into a folder under user:// (outside the repository). The composition and export times are printed against ADR 0023 §11.
## Title block of the set… fills the set's title block once, and the shown sheet is composed again with it (T-263).
## The tests run in order and share the set. `after()` shuts the backend down and drops the Session's caches (F189).

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _WAIT_SEC := 120.0
const _SET_WAIT_SEC := 600.0
const _FOLDER := "user://t221_sheets_live"
## ADR 0023 §11's budgets: a sheet composed, and an export cancelled.
const _COMPOSE_LIMIT_MS := 2000.0
const _COMPOSES := 10
const _CANCEL_LIMIT_MS := 500.0
const _CANCELS := 10
## The whole set's export takes 1.5 to 3 s: this is a guard against one that hangs, so it is one sample and unscaled.
const _EXPORT_GUARD_MS := 60000.0

var _design_id := ""
var _host: Control
var _shell: UiShell
var _editor: SheetsEditor
var _set_id := ""
var _sheet_ids: Array[String] = []
var _plan_id := ""
var _window_size := Vector2i.ZERO
## Every request the session sent and its real answer, in order: [method, params, envelope, sent ms, answered ms].
var _log: Array = []
var _composes_in_flight := 0
var _most_composes_in_flight := 0


func before() -> void:
	_window_size = get_window().size
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	if (await Backend.request("project.new", {"crs": "EPSG:5514"})).type != "res":
		return
	var fixture := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await Backend.request("import.landxml", {"path": fixture}, _WAIT_SEC)
	if imported.type != "res":
		return
	var alignment_id := ""
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		if float(entry.get("length", 0.0)) > longest and not bool(entry.get("design", false)):
			longest = float(entry.get("length", 0.0))
			alignment_id = String(entry.get("alignment_id", ""))
	var derived := await Backend.request("design.derive", {"alignment_id": alignment_id}, _WAIT_SEC)
	if derived.type != "res":
		return
	var got := await Backend.request("project.get", {})
	Session.set_project_info(got.result)
	_design_id = String(derived.result.get("design_id", ""))
	get_window().size = Vector2i(1600, 900)
	_host = Control.new()
	_host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_host.size = Vector2(1600.0, 900.0)
	add_child(_host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	_host.add_child(_shell)
	await get_tree().process_frame
	_editor = SheetsEditor.new()
	_host.add_child(_editor)
	_editor.setup(null, null, _shell)
	_editor.session().set_request_override(_logged)
	print("T-221 A live: the design %s derived in the test from the Kralupy alignment %s, %.1f m long" % [
		_design_id.left(8), alignment_id.left(8), longest])


func after() -> void:
	_remove_folder()
	if is_instance_valid(_host):
		_host.queue_free()
	Backend.shutdown()
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.clear_base_point()
	Session.selection().clear()
	Session._drop_project_caches()
	get_window().size = _window_size


## The session's requests go to the real backend; each answer is logged, and the composes in flight are counted.
func _logged(method: String, params: Dictionary) -> IpcEnvelope:
	var entry := [method, params.duplicate(true), null, Time.get_ticks_msec(), 0]
	_log.append(entry)
	var timeout := SheetsSession.COMPOSE_TIMEOUT_SEC if method == "drawing.compose" else _SET_WAIT_SEC
	if method == "drawing.compose":
		_composes_in_flight += 1
		_most_composes_in_flight = maxi(_most_composes_in_flight, _composes_in_flight)
	var reply := await Backend.request(method, params, timeout)
	if method == "drawing.compose":
		_composes_in_flight -= 1
	entry[2] = reply
	entry[4] = Time.get_ticks_msec()
	return reply


func _folder() -> String:
	return ProjectSettings.globalize_path(_FOLDER)


func _remove_folder() -> void:
	var folder := _folder()
	if not DirAccess.dir_exists_absolute(folder):
		return
	for file: String in DirAccess.get_files_at(folder):
		DirAccess.remove_absolute(folder.path_join(file))
	DirAccess.remove_absolute(folder)


func _wait_until(condition: Callable, timeout_sec: float = _WAIT_SEC) -> bool:
	var deadline := Time.get_ticks_msec() + int(timeout_sec * 1000.0)
	while not condition.call() and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	return condition.call()


func _require_ready() -> bool:
	if _design_id.is_empty() or _editor == null:
		fail("the Kralupy design could not be derived")
		return false
	return true


## The compose answers of `sheet_id` logged from index `from` on.
func _composes_of(sheet_id: String, from := 0) -> Array:
	var found: Array = []
	for index in range(from, _log.size()):
		var entry: Array = _log[index]
		if entry[0] == "drawing.compose" and String((entry[1] as Dictionary).get("sheet_id", "")) == sheet_id:
			found.append(entry)
	return found


## The first sheet of the set whose title starts with `prefix`, among those not in `skip`.
func _sheet_titled(prefix: String, skip: Array[String] = []) -> String:
	for sheet_id in _sheet_ids:
		if not skip.has(sheet_id) and String(_editor.session().sheet(sheet_id).get("title", "")).begins_with(prefix):
			return sheet_id
	return ""


## Coroutine: shows [constant _COMPOSES] sheets whose titles start with `prefix` one after the other, `first` (already composed) counted
## with its time `first_ms`, and returns the time each compose took. None of the others may have been composed before.
func _compose_times(prefix: String, first: String, first_ms: float) -> Array[float]:
	var times: Array[float] = [first_ms]
	var shown: Array[String] = [first]
	while times.size() < _COMPOSES:
		var sheet_id := _sheet_titled(prefix, shown)
		assert_str(sheet_id).append_failure_message("the set has only %d sheets titled %s" % [shown.size(), prefix]).is_not_empty()
		if sheet_id.is_empty():
			break
		assert_bool(_editor.session().composition(sheet_id).is_empty()).is_true()
		var from := _log.size()
		_editor.show_sheet(sheet_id)
		assert_bool(await _wait_until(func() -> bool: return not _editor.session().composition(sheet_id).is_empty())).is_true()
		var compose: Array = _composes_of(sheet_id, from).back()
		times.append(float(int(compose[4]) - int(compose[3])))
		shown.append(sheet_id)
	return times


func test_the_example_set_is_generated_over_the_design_and_its_first_plan_sheet_shown() -> void:
	if not _require_ready():
		return
	var dialog := _editor.generation_dialog()
	dialog.prepare(Session.alignments(), _design_id)
	assert_bool(await _wait_until(func() -> bool: return dialog.set_choice().item_count > 0)).is_true()
	# The templates have arrived when the request logged for them has its answer.
	assert_bool(await _wait_until(func() -> bool: return _log.any(func(entry: Array) -> bool:
		return entry[0] == "drawing.templates" and entry[2] != null))).is_true()
	var builtin := dialog.builtin_set_index()
	assert_int(builtin).append_failure_message("the built-in example set is not offered").is_greater_equal(0)
	dialog.set_choice().select(builtin)
	assert_str(SetGenerationDialog._metadata(dialog.alignment_choice())).is_equal(_design_id)
	var started := Time.get_ticks_msec()
	var outcome: Dictionary = await dialog.run()
	var generate_ms := Time.get_ticks_msec() - started
	assert_bool(bool(outcome["ok"])).append_failure_message(String(outcome["message"])).is_true()
	_set_id = String(outcome["result"]["sheet_set_id"])
	for sheet_id: Variant in outcome["result"]["sheet_ids"]:
		_sheet_ids.append(String(sheet_id))
	assert_int(_sheet_ids.size()).is_greater(3)
	# The generated signal shows the set's first sheet on the page, and the list holds the set.
	assert_bool(await _wait_until(func() -> bool: return _editor.is_page_shown() and _editor.session().sheet_ids(_set_id).size() == _sheet_ids.size())).is_true()
	assert_str(_editor.page().shown_sheet()).is_equal(_sheet_ids[0])
	_plan_id = _sheet_titled("Plan ")
	assert_str(_plan_id).is_not_empty()
	var from := _log.size()
	_editor.show_sheet(_plan_id)
	assert_bool(await _wait_until(func() -> bool: return not _editor.session().composition(_plan_id).is_empty())).is_true()
	var canvas := _editor.page().canvas()
	assert_bool(await _wait_until(func() -> bool: return canvas.composition() == _editor.session().composition(_plan_id))).is_true()
	var draw_list := canvas.draw_list()
	assert_int((draw_list["order"] as Array).size()).is_greater(0)
	var paths := 0
	for group: Dictionary in (draw_list["groups"] as Dictionary).values():
		paths += (group["paths"] as Array).size()
	assert_int(paths).is_greater(0)
	assert_object(canvas.clip_node(String(draw_list["order"][0]))).is_not_null()
	assert_int(_editor.session().unplaced_count(_plan_id)).is_greater_equal(0)
	assert_str(_editor.page().strip().summary_text()).is_not_empty()
	# The generation's own revision may recompose the shown sheet once more; the last answer is the one shown.
	var composes := _composes_of(_plan_id, from)
	assert_int(composes.size()).is_greater_equal(1)
	composes = [composes.back()]
	assert_str((composes[0][2] as IpcEnvelope).type).is_equal("res")
	var titles := PackedStringArray()
	for sheet_id in _sheet_ids:
		titles.append(String(_editor.session().sheet(sheet_id).get("title", "")))
	print("T-221 A live: the set of %d sheets generated in %d ms: %s" % [_sheet_ids.size(), generate_ms, " | ".join(titles)])
	print("T-221 A live: the first plan sheet composed in %d ms (ADR 0023 §11: an A1 plan sheet within 2 s), %d points, %d unplaced" % [
		int(composes[0][4]) - int(composes[0][3]), int(draw_list["points"]), _editor.session().unplaced_count(_plan_id)])
	# ADR 0023 §11's budgets, on the Kralupy design (no sheet is in the cache: the set was just made).
	var times := await _compose_times("Plan ", _plan_id, float(int(composes[0][4]) - int(composes[0][3])))
	TimingBudget.assert_within_budget(self, times, _COMPOSE_LIMIT_MS, "an A1 plan sheet composed")
	_editor.show_sheet(_plan_id)
	assert_bool(await _wait_until(func() -> bool: return _editor.page().shown_sheet() == _plan_id and not _editor.session().is_composing())).is_true()


func test_showing_another_sheet_during_a_compose_cancels_the_first() -> void:
	if not _require_ready() or _sheet_ids.is_empty():
		fail("no set")
		return
	var session := _editor.session()
	var first := _sheet_titled("Profile ")
	# The example set over a design with no cross-sections, stages or platforms has plans, profiles and the schematic.
	var second := _sheet_titled("Schematic ")
	assert_str(first).is_not_empty()
	assert_str(second).is_not_empty()
	assert_bool(session.composition(first).is_empty()).is_true()
	assert_bool(session.composition(second).is_empty()).is_true()
	# A recompose of the shown sheet after the generation's revision may still run; the switch starts from an idle session.
	assert_bool(await _wait_until(func() -> bool: return not session.is_composing())).is_true()
	var cancels := session.cancel_requests()
	var from := _log.size()
	_most_composes_in_flight = 0
	# The switch comes in the same frame, as a quick move through the list does: the cancel follows the first compose on the one
	# connection, so the backend reads it before that compose can have ended (it is registered on arrival and checks its token first).
	_editor.show_sheet(first)
	assert_str(session.composing_sheet()).is_equal(first)
	_editor.show_sheet(second)
	assert_bool(await _wait_until(func() -> bool: return not session.composition(second).is_empty() and not session.is_composing())).is_true()
	assert_int(session.cancel_requests()).is_equal(cancels + 1)
	var first_composes := _composes_of(first, from)
	var second_composes := _composes_of(second, from)
	assert_int(first_composes.size()).is_equal(1)
	assert_int(second_composes.size()).is_equal(1)
	var cancelled: IpcEnvelope = first_composes[0][2]
	assert_str(cancelled.type).is_equal("err")
	assert_str(String(cancelled.error.get("code", ""))).is_equal("E_CANCELLED")
	assert_bool(session.composition(first).is_empty()).is_true()
	# The second compose was sent after the first had answered: one in flight at a time.
	assert_int(int(second_composes[0][3])).is_greater_equal(int(first_composes[0][4]))
	assert_int(_most_composes_in_flight).is_equal(1)
	assert_str(_editor.page().shown_sheet()).is_equal(second)
	print("T-221 A live: the first compose cancelled after %d ms; the schematic sheet composed in %d ms" % [
		int(first_composes[0][4]) - int(first_composes[0][3]), int(second_composes[0][4]) - int(second_composes[0][3])])
	# The profile sheet, composed on its own for its time.
	var again := _log.size()
	_editor.show_sheet(first)
	assert_bool(await _wait_until(func() -> bool: return not session.composition(first).is_empty())).is_true()
	var profile: Array = _composes_of(first, again)[0]
	var times := await _compose_times("Profile ", first, float(int(profile[4]) - int(profile[3])))
	TimingBudget.assert_within_budget(self, times, _COMPOSE_LIMIT_MS, "a profile sheet composed")


func test_cancelling_the_export_of_the_whole_set_at_its_first_progress_leaves_no_file() -> void:
	if not _require_ready() or _set_id.is_empty():
		fail("no set")
		return
	DirAccess.make_dir_recursive_absolute(_folder())
	var dialog := _editor.export_dialog()
	dialog.prepare(PackedStringArray(), _set_id, "Kralupy")
	dialog.path_field().text = _folder().path_join("cancelled.pdf")
	for format: String in DrawingExportDialog.FORMATS:
		dialog.format_check(format).button_pressed = format == "pdf"
	var stops: Array[float] = []
	for attempt in _CANCELS:
		var seen: Array[Dictionary] = []
		var cancelled_at := [0]
		var on_progress := func(job_id: String, progress: Dictionary) -> void:
			if job_id == dialog.job_id() and seen.is_empty():
				seen.append(progress)
				cancelled_at[0] = Time.get_ticks_msec()
				dialog.cancel_running()
		Backend.job_progress.connect(on_progress)
		var outcome: Dictionary = await dialog.run_export()
		stops.append(float(Time.get_ticks_msec() - int(cancelled_at[0])))
		Backend.job_progress.disconnect(on_progress)
		assert_int(seen.size()).append_failure_message("the export ended before its first progress").is_equal(1)
		assert_bool(bool(outcome["cancelled"])).append_failure_message(String(outcome["message"])).is_true()
		assert_bool(bool(outcome["ok"])).is_false()
		assert_str(dialog.error_text()).is_not_empty()
		assert_bool(FileAccess.file_exists(_folder().path_join("cancelled.pdf"))).is_false()
		assert_array(Array(DirAccess.get_files_at(_folder()))).is_empty()
	print("T-221 A live: the exports cancelled at their first progress stopped %s ms after the cancel" % str(stops))
	# ADR 0023 §11: an export is cancellable within 0.5 s.
	TimingBudget.assert_within_budget(self, stops, _CANCEL_LIMIT_MS, "a cancelled export of the whole set")


func test_the_whole_set_is_written_as_svg_and_pdf_outside_the_repository() -> void:
	if not _require_ready() or _set_id.is_empty():
		fail("no set")
		return
	DirAccess.make_dir_recursive_absolute(_folder())
	var dialog := _editor.export_dialog()
	dialog.prepare(PackedStringArray([_plan_id]), _set_id, "Kralupy")
	dialog.scope_choice().select(1)
	dialog.path_field().text = _folder().path_join("kralupy.svg")
	for format: String in DrawingExportDialog.FORMATS:
		dialog.format_check(format).button_pressed = format in ["svg", "pdf"]
	var opened: Array[String] = []
	dialog.folder_opener = func(folder: String) -> void: opened.append(folder)
	var started := Time.get_ticks_msec()
	var outcome: Dictionary = await dialog.run_export()
	var export_ms := Time.get_ticks_msec() - started
	assert_bool(bool(outcome["ok"])).append_failure_message(String(outcome["message"])).is_true()
	var files: PackedStringArray = outcome["files"]
	var repository := ProjectSettings.globalize_path("res://").path_join("..").simplify_path()
	var svgs := 0
	for file in files:
		assert_bool(file.is_absolute_path()).is_true()
		assert_bool(file.replace("\\", "/").to_lower().begins_with(repository.to_lower() + "/")).append_failure_message(file).is_false()
		assert_bool(FileAccess.file_exists(file)).append_failure_message(file).is_true()
		if file.get_extension() == "svg":
			svgs += 1
	assert_int(svgs).is_equal(_sheet_ids.size())
	assert_bool(FileAccess.file_exists(_folder().path_join("kralupy.pdf"))).is_true()
	assert_int(dialog.files_list().item_count).is_equal(files.size())
	dialog.open_folder()
	assert_int(opened.size()).is_equal(1)
	assert_str(opened[0].replace("\\", "/").to_lower()).is_equal(_folder().to_lower())
	assert_float(float(export_ms)).is_less_equal(_EXPORT_GUARD_MS)
	print("T-221 A live: the whole set of %d sheets written as SVG and PDF in %d ms (ADR 0023 §11: the scenario set within 60 s)" % [
		_sheet_ids.size(), export_ms])


## T-258, acceptance criterion 9: the sheet properties and a notes viewport edited through the page's dialogs persist in the real
## backend, and the recomposed plan sheet shows the notes and no missing approver.
func test_sheet_properties_and_a_notes_viewport_edited_in_the_page_persist() -> void:
	if not _require_ready() or _plan_id.is_empty():
		fail("no plan sheet")
		return
	var page := _editor.page()
	_editor.show_sheet(_plan_id)
	assert_bool(await _wait_until(func() -> bool: return page.shown_sheet() == _plan_id)).is_true()
	await page.open_sheet_properties()
	var properties := page.properties_dialog()
	assert_bool(properties.visible).is_true()
	var edits := properties.field_edits()
	assert_bool(edits.has("approved_by")).is_true()
	(edits["approved_by"] as LineEdit).text = "A. Approver"
	properties.add_revision()
	var applied := await properties.apply()
	assert_str(applied.type).append_failure_message(str(applied.error)).is_equal("res")
	var added := await page.add_notes_viewport()
	assert_str(added.type).append_failure_message(str(added.error)).is_equal("res")
	var options := page.options_dialog()
	assert_bool(options.visible).is_true()
	options.notes_edit().text = "Live notes.\n\n- Persisted by the backend."
	assert_str((await options.apply()).type).is_equal("res")
	var stored := await Backend.request("sheet.get", {"sheet_id": _plan_id})
	assert_str(stored.type).is_equal("res")
	assert_str(String(stored.result["fields"].get("approved_by", ""))).is_equal("A. Approver")
	assert_int((stored.result["revisions"] as Array).size()).is_greater(0)
	var notes: Array = (stored.result["viewports"] as Array).filter(func(viewport: Dictionary) -> bool: return viewport["kind"] == "notes")
	assert_bool(notes.any(func(viewport: Dictionary) -> bool: return String(viewport["options"].get("text", "")).begins_with("Live notes."))).is_true()
	# The edits are steps of the history, so the shown sheet is composed again with them.
	var session := _editor.session()
	var noted := func() -> bool:
		var held := session.composition(_plan_id)
		if held.is_empty():
			return false
		var texts: Array = (held["result"] as Dictionary).get("texts", [])
		return texts.any(func(text: Dictionary) -> bool: return String(text.get("text", "")) == "Live notes.")
	assert_bool(await _wait_until(noted)).is_true()
	for issue: Dictionary in (session.composition(_plan_id)["result"] as Dictionary).get("issues", []):
		assert_bool(String(issue.get("key", "")) == "drawing.titleblock_missing" and issue.get("args", {}).get("field", "") == "approved_by").is_false()


## T-263, contract 1: Title block of the set… fills the set once through the real backend. The set holds the value, the dialog does not
## list the sheet's code, and the shown sheet is composed again with the value and without its missing-field issue.
func test_the_sets_title_block_filled_in_the_page_reaches_the_shown_sheet() -> void:
	if not _require_ready() or _plan_id.is_empty():
		fail("no plan sheet")
		return
	var page := _editor.page()
	_editor.show_sheet(_plan_id)
	assert_bool(await _wait_until(func() -> bool: return page.shown_sheet() == _plan_id)).is_true()
	var session := _editor.session()
	var set_id := session.set_of_sheet(_plan_id)
	await page.open_title_block(set_id)
	var dialog := page.title_block_dialog()
	assert_bool(dialog.visible).is_true()
	var edits := dialog.field_edits()
	assert_bool(edits.has("legal_owner")).is_true()
	assert_bool(edits.has("sheet.code")).is_false()
	assert_str((edits["legal_owner"] as LineEdit).text).is_empty()
	(edits["legal_owner"] as LineEdit).text = "Example owner"
	var applied := await dialog.apply()
	assert_str(applied.type).append_failure_message(str(applied.error)).is_equal("res")
	var listed := await Backend.request("sheet_set.list", {})
	assert_str(listed.type).is_equal("res")
	var held_set: Array = (listed.result["sets"] as Array).filter(func(item: Dictionary) -> bool: return item["id"] == set_id)
	assert_int(held_set.size()).is_equal(1)
	assert_str(String(held_set[0]["fields"].get("legal_owner", ""))).is_equal("Example owner")
	var filled := func() -> bool:
		var held := session.composition(_plan_id)
		if held.is_empty():
			return false
		var texts: Array = (held["result"] as Dictionary).get("texts", [])
		return texts.any(func(text: Dictionary) -> bool: return String(text.get("text", "")) == "Example owner")
	assert_bool(await _wait_until(filled)).is_true()
	for issue: Dictionary in (session.composition(_plan_id)["result"] as Dictionary).get("issues", []):
		assert_bool(String(issue.get("key", "")) == "drawing.titleblock_missing" and issue.get("args", {}).get("field", "") == "legal_owner").is_false()

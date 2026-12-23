extends GdUnitTestSuite
## Sections and the corridor against the real backend (T-180, acceptance criteria 1 to 5). The Kralupy LandXML and the synthetic coarse
## terrain are imported into a new project; the longest alignment is derived into a design, a parallel track is derived 4.0 m to its
## left with a widening row, and the design gets the example double-track section in two regions: the second widens the formation by an
## override, blended over 50 m. A [CorridorEditor] runs as `main.gd` wires it, without the shell: its surfaces in a 3D world, its
## cross-section view and its volumes row read from the backend.
##
## The tests run in file order and share the project: the build, the edits of one section file, the PI drag and its span-local rebuild,
## then the cancelled build. `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _TERRAIN_RELATIVE_PATH := "tests/fixtures/terrain/synthetic_tin_coarse.xml"
const _DOUBLE := "heavy_rail_ballasted_double"
const _SPACING_M := 4.0
const _CANTED_PI := 4
const _WIDER := "4.5 m"
const _TRANSITION_M := 50.0
const _WAIT_SEC := 120.0
const _IMPORT_TIMEOUT_SEC := 300.0
## A section at the cursor answers within this, by the project's timing rule (median within, 90 % within 1.5 times).
const _SECTION_BUDGET_MS := 250.0
const _SECTION_SAMPLES := 10

var _design := ""
var _parallel := ""
var _range := Vector2.ZERO
var _world: SubViewport
var _editor: CorridorEditor
var _ready_failure := ""


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		_ready_failure = "the backend did not start"
		return
	_ready_failure = await _make_project()


func after() -> void:
	if is_instance_valid(_editor):
		var codes := _editor.surfaces().codes().duplicate()
		_editor.surfaces().clear()
		for code: String in codes:
			Session.layers().undefine(CorridorSurfaces.layer_of(code))
		Session.layers().undefine(CorridorSurfaces.LAYER_ID)
		_editor.free()
	if is_instance_valid(_world):
		_world.free()
	Backend.shutdown()


func _ok(method: String, params: Dictionary, timeout_sec := Backend.REQUEST_TIMEOUT_SEC) -> Dictionary:
	var reply := await Backend.request(method, params, timeout_sec)
	if reply.type != "res":
		push_error("%s failed: %s" % [method, reply.error])
		return {}
	return reply.result


## Coroutine. The project of the suite; returns the reason it could not be made, or "".
func _make_project() -> String:
	if (await _ok("project.new", {"crs": "EPSG:5514"})).is_empty():
		return "project.new failed"
	var xml := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await _ok("import.landxml", {"path": xml})
	var alignment := ""
	var longest := 0.0
	for entry: Variant in imported.get("alignments", []):
		if float(entry.get("length", 0.0)) > longest:
			longest = float(entry.get("length", 0.0))
			alignment = String(entry.get("alignment_id", ""))
	if alignment.is_empty():
		return "the Kralupy alignment could not be imported"
	var terrain := ProjectSettings.globalize_path("res://" + _TERRAIN_RELATIVE_PATH)
	var inspected := await _ok("import.inspect", {"path": terrain, "kind": "terrain"}, _IMPORT_TIMEOUT_SEC)
	var settings: Dictionary = (inspected.get("suggested_settings", {}) as Dictionary).duplicate()
	settings["horizontal_crs"] = "EPSG:5514"
	var ran := await _ok("import.run", {"path": terrain, "kind": "terrain", "name": "Synthetic coarse surface", "settings": settings},
		_IMPORT_TIMEOUT_SEC)
	if ran.is_empty():
		return "the synthetic terrain could not be imported"
	_design = String((await _ok("design.derive", {"alignment_id": alignment})).get("design_id", ""))
	# Kralupy carries no cant: PI 4 (R 363.5 m) gets 100 mm, which the parallel track copies.
	var cant := {"kind": "set_cant", "pi_index": _CANTED_PI, "cant_mm": 100.0}
	if (await _ok("design.edit", {"design_id": _design, "edit": cant})).is_empty():
		return "the cant could not be set"
	var rule := {"d": _SPACING_M, "widening": [{"max_radius_m": 320.0, "e_m": 0.0}, {"max_radius_m": 370.0, "e_m": 0.25}]}
	_parallel = String((await _ok("design.add_parallel", {"reference_id": _design, "side": 1, "rule": rule})).get("design_id", ""))
	if _design.is_empty() or _parallel.is_empty():
		return "the design or its parallel track could not be made"
	var project := await _ok("project.get", {})
	Session.set_project_info(project)
	for entry: Dictionary in project.get("alignments", []):
		if String(entry.get("alignment_id", "")) == _design:
			_range = Vector2(float(entry["station_start"]), float(entry["station_end"]))
	var double := ""
	for row: Dictionary in (await _ok("section.list", {})).get("sections", []):
		if String(row.get("name", "")) == _DOUBLE:
			double = String(row.get("section_ref", ""))
	var middle := roundf((_range.x + _range.y) * 0.5)
	var regions := [
		{"station_from": _range.x, "station_to": middle, "section_ref": double, "bindings": {"other_track": _parallel}},
		{"station_from": middle, "station_to": _range.y, "section_ref": double, "bindings": {"other_track": _parallel},
			"parameter_overrides": {"formation_half_width": _WIDER}, "transition_m": _TRANSITION_M},
	]
	if (await _ok("section.assign", {"design_id": _design, "regions": regions})).is_empty():
		return "section.assign failed"
	_world = SubViewport.new()
	_world.own_world_3d = true
	get_tree().root.add_child(_world)
	_editor = CorridorEditor.new()
	get_tree().root.add_child(_editor)
	_editor.setup(null, _world, null)
	_editor.view().size = Vector2(480.0, 360.0)
	return ""


func _require() -> bool:
	if not _ready_failure.is_empty():
		fail(_ready_failure)
		return false
	return true


func _until(condition: Callable) -> bool:
	var started := Time.get_ticks_msec()
	while not bool(condition.call()) and Time.get_ticks_msec() - started < int(_WAIT_SEC * 1000.0):
		await get_tree().process_frame
	return bool(condition.call())


func _section(station: float) -> Dictionary:
	return await _ok("corridor.section", {"design_id": _design, "station": station})


## Acceptance criterion 1: the corridor builds; its finished ground and slopes are drawn in 3D; the volumes row holds the bins; and the
## cross-section in a canted curve shows both tracks' planes tilted, the spacing to the parallel track, and the formation widened past the
## transition.
func test_the_double_track_corridor_builds_and_shows_a_canted_cross_section() -> void:
	if not _require():
		return
	var reply := await _editor.build(_design)
	assert_str(reply.type).append_failure_message(str(reply.error)).is_equal("res")
	var codes: Array = reply.result["codes"]
	assert_array(codes).contains(["top", "slope", "formation"])
	assert_int(_editor.surfaces().chunk_indices("top").size()).is_equal(int(reply.result["chunk_count"]))
	assert_bool(_editor.surfaces().get_node("Code_top").visible).is_true()
	assert_bool(_editor.surfaces().get_node("Code_formation").visible).is_false()
	assert_bool(_editor.is_stale()).is_false()
	var bins: Array = _editor.volumes().get("bins", [])
	assert_int(bins.size()).is_greater(0)
	var cut := 0.0
	for item: Dictionary in bins:
		cut += float(item["cut_m3"])
	assert_float(cut).is_equal_approx(float(_editor.volumes()["volumes"]["cut_m3"]), 1e-3 * maxf(cut, 1.0))
	# The canted curve: the first station, 100 m apart, whose track plane is rolled.
	var canted := NAN
	var station := _range.x + 50.0
	while station < _range.y and is_nan(canted):
		var section := await _section(station)
		if absf(float(section.get("roll", 0.0))) > 0.03:
			canted = station + 50.0
		station += 100.0
	assert_bool(is_nan(canted)).append_failure_message("no canted section on the design").is_false()
	await _editor.set_panel_shown(true)
	_editor.dock().size = Vector2(480.0, 420.0)
	_editor.view().show_design(_design, true, 1.0)
	await _editor.view().request_station(canted)
	_editor.view().fit()
	_editor.view().canvas().queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	var planes := _editor.view().drawn_planes()
	assert_int(planes.size()).is_equal(2)
	for plane: PackedVector2Array in planes:
		assert_float(absf(plane[1].y - plane[0].y)).append_failure_message("a level plane in a canted curve").is_greater(0.5)
	var dimensions := _editor.view().drawn_dimensions()
	assert_int(dimensions.size()).is_equal(1)
	assert_float(absf(float(dimensions[0]["offset"]))).is_greater_equal(_SPACING_M - 1e-6)
	# The second region widens the formation once its transition is over.
	var middle := roundf((_range.x + _range.y) * 0.5)
	var narrow: Dictionary = (await _section(middle - 100.0))["parameters"]
	var wide: Dictionary = (await _section(middle + _TRANSITION_M + 100.0))["parameters"]
	assert_float(float(narrow["formation_half_width"])).is_equal_approx(3.5, 1e-9)
	assert_float(float(wide["formation_half_width"])).is_equal_approx(4.5, 1e-9)
	var halfway: Dictionary = await _section(middle + _TRANSITION_M * 0.5)
	assert_float(float(halfway["transition"])).is_less(1.0)
	# The section at the cursor answers within its budget.
	var times: Array = []
	for i in _SECTION_SAMPLES:
		var started := Time.get_ticks_usec()
		await _editor.view().request_station(canted + float(i))
		times.append(float(Time.get_ticks_usec() - started) / 1000.0)
	print("T-180 live: corridor.section at the cursor, ms: %s" % str(times))
	TimingBudget.assert_within_budget(self, times, _SECTION_BUDGET_MS, "a section at the cursor")


func _text(ref: String) -> String:
	return String((await _ok("section.get_text", {"section_ref": ref})).get("text", ""))


func _first_ref() -> String:
	var got := await _ok("design.get", {"design_id": _design})
	return String((got.get("section_regions", [{}]) as Array)[0].get("section_ref", ""))


## Acceptance criterion 2: the same file through the form and the text: the form changes exactly one line and keeps every comment, the
## text edit shows in the form, and the undo of each restores the previous text byte for byte.
func test_the_form_and_the_text_edit_one_file_and_each_undo_restores_it() -> void:
	if not _require():
		return
	var form := SectionParameterForm.new()
	add_child(form)
	auto_free(form)
	await form.show_section(await _first_ref(), _design)
	assert_bool(form.is_read_only()).is_true()
	assert_str(String((await form.duplicate_section()).type)).is_equal("res")
	assert_bool(form.is_read_only()).is_false()
	var copy := form.section_ref()
	assert_str(await _first_ref()).is_equal(copy)
	var original := await _text(copy)
	assert_str(original).contains("# A synthetic example section")
	var updated := await form.commit("ballast_shoulder", "0.45 m")
	assert_str(updated.type).append_failure_message(str(updated.error)).is_equal("res")
	var after_form := await _text(form.section_ref())
	var before_lines := original.split("\n")
	var after_lines := after_form.split("\n")
	assert_int(after_lines.size()).is_equal(before_lines.size())
	var differing: Array = []
	for i in before_lines.size():
		if before_lines[i] != after_lines[i]:
			differing.append(after_lines[i])
	assert_array(differing).is_equal(["  ballast_shoulder: 0.45 m"])
	var dialog := SectionTextDialog.new()
	add_child(dialog)
	auto_free(dialog)
	form.set_dialog(dialog)
	form.open_text()
	assert_str(dialog.editor().text).is_equal(after_form)
	dialog.editor().text = after_form.replace("  ballast_depth: 0.8 m", "  ballast_depth: 0.7 m")
	var saved := await dialog.save()
	assert_str(saved.type).append_failure_message(str(saved.error)).is_equal("res")
	assert_bool(await _until(func() -> bool: return form.field("ballast_depth") != null and form.field("ballast_depth").text == "0.7 m")) \
		.is_true()
	var after_text := await _text(form.section_ref())
	assert_bool(await Session.undo()).is_true()
	assert_str(await _text(await _first_ref())).is_equal(after_form)
	assert_bool(await Session.undo()).is_true()
	assert_str(await _text(await _first_ref())).is_equal(original)
	assert_bool(await Session.redo()).is_true()
	assert_bool(await Session.redo()).is_true()
	assert_str(await _text(await _first_ref())).is_equal(after_text)


## Acceptance criterion 5: a unit error in the form, a YAML syntax error in the text and a parameter cycle each show their sentence and
## position, and change nothing.
func test_a_unit_error_a_syntax_error_and_a_cycle_change_nothing() -> void:
	if not _require():
		return
	var form := SectionParameterForm.new()
	add_child(form)
	auto_free(form)
	var ref := await _first_ref()
	await form.show_section(ref, _design)
	if form.is_read_only():
		await form.duplicate_section()
		ref = form.section_ref()
	var text := await _text(ref)
	var revision := int((await _ok("project.get", {})).get("revision", -1))
	await form.commit("formation_depth", "0.8 kg")
	assert_str(form.error_of("formation_depth")).contains("dimensions")
	assert_bool(form.error_of("formation_depth").get_slice(":", 0).is_valid_int()).is_true()
	assert_str(form.field("formation_depth").text).is_equal("ballast_depth")
	await form.show_section(ref, _design)
	await form.commit("ballast_depth", "ballast_toe + 0.1 m")
	assert_str(form.error_of("ballast_depth")).contains("cycle")
	assert_bool(form.error_of("ballast_depth").get_slice(":", 0).is_valid_int()).is_true()
	var dialog := SectionTextDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.open(ref, text.replace("parameters:\n", "parameters: [\n"), false, "")
	dialog.editor().text = text.replace("parameters:\n", "parameters: [\n")
	await dialog.save()
	assert_int(dialog.errors().item_count).is_equal(1)
	assert_bool(dialog.errors().get_item_text(0).get_slice(":", 0).is_valid_int()).is_true()
	assert_str(await _text(await _first_ref())).is_equal(text)
	assert_int(int((await _ok("project.get", {})).get("revision", -1))).is_equal(revision)


## Acceptance criterion 3: a PI drag makes the corridor stale; the rebuild refetches only the chunks it names, and the volumes row is read
## again at the new revision.
func test_a_pi_drag_marks_the_corridor_stale_and_the_rebuild_refetches_only_the_named_chunks() -> void:
	if not _require():
		return
	if (await _editor.build(_design)).type != "res":
		fail("the corridor could not be built")
		return
	var revision := int(_editor.volumes().get("revision", -1))
	var pis: Array = (await _ok("design.get", {"design_id": _design})).get("pis", [])
	var pi: Dictionary = pis[pis.size() / 2]
	var edit := {"kind": "move_pi", "index": pis.size() / 2, "e": float(pi["e"]) + 3.0, "n": float(pi["n"])}
	assert_bool((await _ok("design.edit", {"design_id": _design, "edit": edit, "keep_chainage": true})).is_empty()).is_false()
	assert_bool(await _until(func() -> bool: return _editor.is_stale())).append_failure_message("the corridor never went stale").is_true()
	assert_bool(_editor.surfaces().is_stale()).is_true()
	var reply := await _editor.build(_design)
	var named: Array = reply.result.get("changed_chunks", [])
	var codes: Array = reply.result["codes"]
	print("T-180 live: the rebuild after a PI drag named %d of %d chunks; %d surface requests" % [named.size(),
		int(reply.result["chunk_count"]), _editor.surfaces().last_fetched().size()])
	assert_int(named.size()).is_greater(0)
	assert_int(named.size()).is_less(int(reply.result["chunk_count"]))
	var shown := codes.size() - _editor.surfaces().pending_codes().size()
	assert_int(shown).is_greater_equal(2)
	assert_int(_editor.surfaces().last_fetched().size()).is_equal(named.size() * shown)
	var named_ints := named.map(func(index: Variant) -> int: return int(index))
	for pair: Array in _editor.surfaces().last_fetched():
		assert_bool(named_ints.has(int(pair[1]))).append_failure_message("chunk %d was not named" % int(pair[1])).is_true()
	assert_bool(_editor.is_stale()).is_false()
	assert_int(int(_editor.volumes().get("revision", -1))).is_greater(revision)


## Acceptance criterion 4: a cancelled build leaves the previous corridor shown, still stale, and no surface of it is drawn.
func test_a_cancelled_build_leaves_the_previous_corridor_shown_and_stale() -> void:
	if not _require():
		return
	if _editor.surfaces().design_id().is_empty() and (await _editor.build(_design)).type != "res":
		fail("the corridor could not be built")
		return
	var shown: Dictionary = {}
	for index in _editor.surfaces().chunk_indices("top"):
		shown[index] = _editor.surfaces().chunk("top", index)
	# A section edit changes every section of its regions, so the rebuild is a long one.
	var assigned := await _ok("design.get", {"design_id": _design})
	var regions: Array = (assigned.get("section_regions", []) as Array).duplicate(true)
	(regions[0] as Dictionary)["parameter_overrides"] = {"formation_half_width": "3.6 m"}
	assert_bool((await _ok("section.assign", {"design_id": _design, "regions": regions})).is_empty()).is_false()
	assert_bool(await _until(func() -> bool: return _editor.is_stale())).is_true()
	var fetches := _editor.surfaces().fetch_count()
	_editor.build(_design)
	assert_bool(_editor.is_building()).is_true()
	await get_tree().process_frame
	await _editor.cancel()
	assert_bool(await _until(func() -> bool: return not _editor.is_building())).is_true()
	assert_int(_editor.surfaces().fetch_count()).is_equal(fetches)
	for index: int in shown:
		assert_object(_editor.surfaces().chunk("top", index)).is_same(shown[index])
	assert_bool(_editor.surfaces().is_stale()).is_true()
	assert_bool(_editor.is_stale()).is_true()

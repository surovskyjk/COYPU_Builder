extends GdUnitTestSuite
## I11 in the app (T-231 B, acceptance criterion 6). The app's backend, seeded, builds a reduced scenario: the Kralupy
## alignment imported, a design derived from it, a section assigned, a VPI dragged in the Profile panel's edit layer as
## the pointer drags it, a catenary array, a turnout and a bridge, each sent as the app's tools send it. The project is
## saved and its history exported as a recipe; the CLI builds the recipe with the same seed, and the canonical dumps of
## the two projects are byte-identical.
##
## Every file is under user://, outside the repository. The CLI and the comparison each run within a deadline. The two
## projects have one file name in two folders: a save names the document after its file.

const _SEED := "i11-headless-equal"
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _REPLY_TIMEOUT_SEC := 120.0
const _WAIT_SEC := 30.0
const _CLI_DEADLINE_SEC := 600.0
const _FOLDER := "user://i11_headless_equal"
const _TURNOUT := "heavy_rail_turnout_r300_1in9"
const _BRIDGE := "bridge_beam_spans_max30"
## Compares the two dumps; when they differ, writes the lines only one of them has (at most ten of each) to argv[3].
const _COMPARE := (
	"import sys\n" +
	"from coypu_document.canonical import dump\n" +
	"one, two = dump(sys.argv[1]).splitlines(), dump(sys.argv[2]).splitlines()\n" +
	"only = [b'app: ' + line for line in sorted(set(one) - set(two))[:10]]\n" +
	"only += [b'cli: ' + line for line in sorted(set(two) - set(one))[:10]]\n" +
	"open(sys.argv[3], 'wb').write(b'\\n'.join(only))\n" +
	"sys.exit(0 if one == two else 1)\n"
)

var _started := false


func before() -> void:
	_started = await SeededBackend.start(_SEED)
	for folder in ["app", "cli", "recipe"]:
		DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(_FOLDER).path_join(folder))


func after() -> void:
	Backend.shutdown()
	Session._drop_project_caches()
	_remove_tree(ProjectSettings.globalize_path(_FOLDER))


func _path(name: String) -> String:
	return ProjectSettings.globalize_path(_FOLDER).path_join(name)


func _ok(method: String, params: Dictionary = {}) -> Dictionary:
	var reply := await Backend.request(method, params, _REPLY_TIMEOUT_SEC)
	assert_str(reply.type).append_failure_message("%s: %s" % [method, str(reply.error)]).is_equal("res")
	return reply.result if reply.type == "res" else {}


func _until(condition: Callable) -> bool:
	var elapsed := 0.0
	while not bool(condition.call()) and elapsed < _WAIT_SEC:
		await get_tree().process_frame
		elapsed += get_process_delta_time()
	return bool(condition.call())


## Coroutine: VPI `index` dragged up in a Profile panel in edit mode, as the pointer drags it, and the edit committed.
func _drag_vpi(design_id: String, index: int) -> void:
	var panel := ProfilePanel.new()
	panel.custom_minimum_size = Vector2(1400.0, 430.0)
	add_child(panel)
	auto_free(panel)
	panel.size = Vector2(1400.0, 430.0)
	panel.set_settings_path(_FOLDER.path_join("profile.cfg"))
	await panel.enter_design(design_id)
	assert_bool(await _until(func() -> bool: return panel.state() == ProfilePanel.State.READY and not panel.design_bands().is_empty())) \
		.append_failure_message("the profile did not show").is_true()
	panel.set_window_index(0)
	panel.set_cursor(panel.editor().vpi_station(index))
	await get_tree().process_frame
	var layer := panel.editor()
	var start := layer.handle_position(index)
	var before_height := layer.vpi_height(index)
	assert_bool(layer.press(start, false, false)).is_true()
	for step in 20:
		layer.drag_to(start + Vector2(0.0, -1.5 * float(step + 1)), false, false)
		await get_tree().process_frame
	var serial := panel.bands_serial()
	await layer.release_drag()
	assert_bool(await _until(func() -> bool: return panel.bands_serial() > serial and not layer.is_waiting_for_commit())) \
		.append_failure_message("the drag was not committed").is_true()
	assert_float(layer.vpi_height(index)).is_not_equal(before_height)
	panel.leave_design()


func test_the_scenario_the_app_builds_equals_its_recipe_built_by_the_cli() -> void:
	assert_bool(_started).append_failure_message("the seeded backend did not start").is_true()
	if not _started:
		return
	await _ok("project.new", {"crs": "EPSG:5514"})
	var xml := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await _ok("import.landxml", {"path": xml})
	var alignment := String(imported["alignments"][0]["alignment_id"])
	var design := String((await _ok("design.derive", {"alignment_id": alignment}))["design_id"])
	var section := ""
	for item: Dictionary in (await _ok("section.list"))["sections"]:
		if String(item["name"]) == "heavy_rail_ballasted_single":
			section = String(item["section_ref"])
	assert_str(section).is_not_empty()
	var region := {"station_from": 1000.0, "station_to": 9000.0, "section_ref": section, "bindings": {}, "parameter_overrides": {}}
	await _ok("section.assign", {"design_id": design, "regions": [region]})
	await _drag_vpi(design, 2)
	var spec := {"kind": "array", "alignment": design, "s_from": 3900.0, "s_to": 4600.0, "spacing": 50.0}
	await _ok("generator.create", {"kind": "array", "ref": "catenary_mast_h", "spec": spec, "parameters": {}, "name": "catenary"})
	await _ok("junction.place", {"family": _TURNOUT, "placement": {"main": design, "station": 5000.0, "hand": "left", "direction": 1}})
	await _ok("structure.place", {"alignment_id": design, "s_from": 6000.0, "s_to": 6090.0, "family": _BRIDGE})
	await _ok("project.save", {"path": _path("app/scenario.coypub")})
	var exported := await _ok("history.export_recipe", {"path": _path("recipe/scenario.yaml")})
	assert_int(int(exported.get("entries", 0))).is_equal(7)
	assert_int(int(exported.get("literal_ids", -1))).is_equal(0)

	var built := await SeededBackend.run_backend_command(PackedStringArray([
		"coypu-builder-backend", "build", _path("recipe/scenario.yaml"), "-o", _path("cli/scenario.coypub"), "--id-seed", _SEED,
	]), _CLI_DEADLINE_SEC)
	assert_int(built).append_failure_message("the CLI build failed or ran out of time").is_equal(0)
	var compared := await SeededBackend.run_backend_command(PackedStringArray([
		"python", "-X", "utf8", "-c", _COMPARE, _path("app/scenario.coypub"), _path("cli/scenario.coypub"),
		_path("difference.txt"),
	]), _CLI_DEADLINE_SEC)
	var difference := FileAccess.get_file_as_string(_path("difference.txt")).left(4000)
	assert_int(compared).append_failure_message("the canonical dumps differ:\n%s" % difference).is_equal(0)


static func _remove_tree(path: String) -> void:
	var dir := DirAccess.open(path)
	if dir == null:
		return
	for name in dir.get_directories():
		_remove_tree(path.path_join(name))
	for name in dir.get_files():
		dir.remove(name)
	DirAccess.remove_absolute(path)

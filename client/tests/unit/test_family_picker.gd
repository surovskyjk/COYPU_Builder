extends GdUnitTestSuite
## The junction family picker (T-188, contract item 1). It lists the families of one mode, or of every mode, grouped by kind under a
## separator, each item its name, R and 1:n; the choice is kept in the user settings and chosen again; "Import family…" sends the file's
## text and a refusal shows its translated sentence. On the Junctions tab each tool is enabled only for a family of its kind.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const TURNOUT_SHA := "1111111111111111111111111111111111111111111111111111111111111111"
const CROSSOVER_SHA := "2222222222222222222222222222222222222222222222222222222222222222"
const DIAMOND_SHA := "3333333333333333333333333333333333333333333333333333333333333333"
const TRAM_SHA := "4444444444444444444444444444444444444444444444444444444444444444"
const IMPORTED_SHA := "5555555555555555555555555555555555555555555555555555555555555555"

var _calls: Array = []
var _imported := false
var _refuse_import := false


func before_test() -> void:
	_calls.clear()
	_imported = false
	_refuse_import = false


func after_test() -> void:
	Session.selection().clear()


func _families() -> Array:
	var out: Array = [
		{"name": "heavy_rail_diamond_1in9", "kind": "diamond", "mode": "heavy_rail", "sha256": DIAMOND_SHA, "source": "builtin",
			"gauge_m": 1.435, "radius_m": null, "crossing_ratio": 9.0, "a_m": null, "b_m": 16.6},
		{"name": "heavy_rail_turnout_r300_1in9", "kind": "turnout", "mode": "heavy_rail", "sha256": TURNOUT_SHA, "source": "builtin",
			"gauge_m": 1.435, "radius_m": 300.0, "crossing_ratio": 9.0, "a_m": 16.6, "b_m": 16.6},
		{"name": "heavy_rail_crossover_r300_1in9", "kind": "crossover", "mode": "heavy_rail", "sha256": CROSSOVER_SHA, "source": "builtin",
			"gauge_m": 1.435, "radius_m": 300.0, "crossing_ratio": 9.0, "a_m": 16.6, "b_m": 16.6},
		{"name": "tram_turnout_r50", "kind": "turnout", "mode": "light_rail_tram", "sha256": TRAM_SHA, "source": "builtin",
			"gauge_m": 1.435, "radius_m": 50.0, "crossing_ratio": 5.0, "a_m": 4.0, "b_m": 9.0},
	]
	if _imported:
		out.append({"name": "imported_turnout", "kind": "turnout", "mode": "heavy_rail", "sha256": IMPORTED_SHA, "source": "project",
			"gauge_m": 1.435, "radius_m": 760.0, "crossing_ratio": 14.0, "a_m": 25.0, "b_m": 30.0})
	return out


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.blobs = {}
	envelope.error = {}
	match method:
		"junction.families":
			envelope.result = {"families": _families()}
		"junction.family_import":
			if _refuse_import:
				envelope.type = "err"
				envelope.result = {}
				envelope.error = {"code": "E_BAD_PARAMS", "key": "family.unknown_kind", "args": {"kind": "roundabout"},
					"message": "'roundabout' is not a junction kind"}
			else:
				_imported = true
				envelope.result = {"name": "imported_turnout", "kind": "turnout", "sha256": IMPORTED_SHA, "revision": 3, "added": true}
		_:
			envelope.result = {}
	return envelope


func _picker() -> FamilyPicker:
	var picker: FamilyPicker = auto_free(FamilyPicker.new())
	add_child(picker)
	return picker


func test_the_families_of_a_mode_are_grouped_by_kind_with_name_r_and_ratio() -> void:
	var picker := _picker()
	picker.set_families(_families(), "heavy_rail")
	assert_int(picker.shown().size()).is_equal(4)  # T-268: the other modes' follow
	assert_array(Array(picker.shown_kinds())).is_equal(["turnout", "crossover", "diamond", "turnout"])
	assert_bool(picker.is_item_separator(0)).is_true()
	assert_str(picker.get_item_text(0)).is_equal(JunctionMessages.kind_title("turnout"))
	assert_str(picker.get_item_text(1)).contains("heavy_rail_turnout_r300_1in9")
	assert_str(picker.get_item_text(1)).contains(Fmt.length_m(300.0, 0))
	assert_str(picker.get_item_text(1)).contains("1:9")
	assert_str(FamilyPicker.item_text(_families()[0])).is_equal("heavy_rail_diamond_1in9  1:9")
	assert_str(String(picker.chosen().get("sha256", ""))).is_equal(TURNOUT_SHA)


func test_no_mode_lists_every_mode() -> void:
	var picker := _picker()
	picker.set_families(_families(), "")
	assert_int(picker.shown().size()).is_equal(4)
	assert_array(Array(picker.shown_kinds())).is_equal(["turnout", "crossover", "diamond"])
	picker.set_families(_families(), "light_rail_tram")
	assert_int(picker.shown().size()).is_equal(4)
	assert_str(String(picker.chosen().get("name", ""))).is_equal("tram_turnout_r50")


## The names listed, in order, and the separators' texts, each as `[text]`.
static func _listing(picker: FamilyPicker) -> Array[String]:
	var out: Array[String] = []
	for index in picker.item_count:
		var shown := picker.get_item_text(index)
		out.append("[%s]" % shown if picker.is_item_separator(index) else shown.get_slice("  ", 0))
	return out


## T-268 contract 8 (F365): the edited design's mode first, by kind, then every other mode under a separator naming it. A tram design
## lists the tram families first and chooses one, even when the family kept in the settings is a heavy-rail one; a heavy-rail design
## keeps it.
func test_the_edited_designs_mode_comes_first_and_the_others_follow_under_a_separator() -> void:
	var picker := _picker()
	picker.set_families(_families(), "light_rail_tram", TURNOUT_SHA)
	var other := "[%s]" % (tr("Other mode: %s") % JunctionMessages.mode_title("heavy_rail"))
	assert_array(_listing(picker)).is_equal([
		"[%s]" % JunctionMessages.kind_title("turnout"), "tram_turnout_r50",
		other, "heavy_rail_turnout_r300_1in9", "heavy_rail_crossover_r300_1in9", "heavy_rail_diamond_1in9",
	])
	assert_str(String(picker.chosen().get("sha256", ""))).is_equal(TRAM_SHA)
	picker.set_families(_families(), "heavy_rail", TURNOUT_SHA)
	assert_array(_listing(picker)).is_equal([
		"[%s]" % JunctionMessages.kind_title("turnout"), "heavy_rail_turnout_r300_1in9",
		"[%s]" % JunctionMessages.kind_title("crossover"), "heavy_rail_crossover_r300_1in9",
		"[%s]" % JunctionMessages.kind_title("diamond"), "heavy_rail_diamond_1in9",
		"[%s]" % (tr("Other mode: %s") % JunctionMessages.mode_title("light_rail_tram")), "tram_turnout_r50",
	])
	assert_str(String(picker.chosen().get("sha256", ""))).is_equal(TURNOUT_SHA)
	picker.set_families(_families(), "heavy_rail", TRAM_SHA)
	assert_str(String(picker.chosen().get("sha256", ""))).append_failure_message("a tram family in a heavy-rail design").is_equal(TURNOUT_SHA)


## T-268 contract 8: with no track selected, the edited design's mode is the one most of the project's designs have.
func test_the_project_mode_is_the_mode_of_most_designs() -> void:
	assert_str(JunctionEditor.project_mode([])).is_empty()
	assert_str(JunctionEditor.project_mode([{"mode": "light_rail_tram"}])).is_equal("light_rail_tram")
	assert_str(JunctionEditor.project_mode([{"mode": "heavy_rail"}, {"mode": "light_rail_tram"}, {"mode": "light_rail_tram"}])).is_equal("light_rail_tram")
	assert_str(JunctionEditor.project_mode([{"mode": "heavy_rail"}, {"mode": "light_rail_tram"}])).is_equal("heavy_rail")


func test_the_choice_is_kept_and_chosen_again() -> void:
	var picker := _picker()
	var chosen: Array = []
	picker.family_chosen.connect(func(family: Dictionary) -> void: chosen.append(String(family["sha256"])))
	picker.set_families(_families(), "heavy_rail", CROSSOVER_SHA)
	assert_str(String(picker.chosen()["sha256"])).is_equal(CROSSOVER_SHA)
	assert_bool(picker.choose(DIAMOND_SHA)).is_true()
	picker.set_families(_families(), "heavy_rail")
	assert_str(String(picker.chosen()["sha256"])).is_equal(DIAMOND_SHA)
	assert_bool(picker.choose("0000")).is_false()
	assert_str(chosen[-1]).is_equal(DIAMOND_SHA)


func test_the_family_is_kept_in_the_user_settings_file() -> void:
	var path := "user://test_junction_family_settings.cfg"
	if FileAccess.file_exists(path):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	var settings := UserSettings.new(path)
	assert_str(settings.junction_family()).is_empty()
	settings.set_junction_family("not a key")
	assert_str(settings.junction_family()).is_empty()
	settings.set_junction_family(CROSSOVER_SHA)
	assert_bool(settings.save()).is_true()
	var again := UserSettings.new(path)
	assert_str(again.junction_family()).is_equal(CROSSOVER_SHA)
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


func _make_shell() -> UiShell:
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	shell.use_settings(UserSettings.new())
	await get_tree().process_frame
	await get_tree().process_frame
	shell.ribbon().set_project_open(true)  # the tools need a project (T-299), whatever an earlier file left in the session
	return shell


func _editor(shell: UiShell) -> JunctionEditor:
	var editor: JunctionEditor = auto_free(JunctionEditor.new())
	add_child(editor)
	editor.setup(null, shell.world_root() as SubViewport, shell)
	editor.set_request_override(Callable(self, "_fake"))
	return editor


## The picker sits in the ribbon's family slot, the choice goes to the settings, and each tool is enabled once a family of its kind is there; it takes
## the chosen one when that fits, else the first that does (T-347).
func test_each_tool_takes_a_family_of_its_kind() -> void:
	var shell := await _make_shell()
	var editor := _editor(shell)
	var ribbon := shell.ribbon()
	await editor.refresh_families()
	assert_object(ribbon.added_group(Ribbon.JUNCTION_FAMILY_GROUP)).is_same(editor.picker())
	assert_str(String(editor.picker().chosen()["sha256"])).is_equal(TURNOUT_SHA)
	assert_str(shell.settings().junction_family()).is_equal(TURNOUT_SHA)
	for id: StringName in [Ribbon.CMD_JUNCTION_TURNOUT, Ribbon.CMD_JUNCTION_DIAMOND]:
		assert_bool(ribbon.is_command_enabled(id)).append_failure_message(String(id)).is_true()
	assert_bool(ribbon.is_command_enabled(Ribbon.CMD_JUNCTION_SLIP)).is_false()
	editor.picker().choose(DIAMOND_SHA)
	assert_bool(ribbon.is_command_enabled(Ribbon.CMD_JUNCTION_TURNOUT)).is_true()
	assert_str(shell.settings().junction_family()).is_equal(DIAMOND_SHA)
	await editor.refresh_families()
	assert_str(String(editor.picker().chosen()["sha256"])).is_equal(DIAMOND_SHA)
	assert_bool(await editor.start_tool(JunctionTool.TOOL_SLIP)).is_false()
	assert_bool(await editor.start_tool(JunctionTool.TOOL_TURNOUT)).is_true()
	assert_str(String(editor.picker().chosen()["sha256"])).is_equal(TURNOUT_SHA)
	editor.end_tool()
	await get_tree().process_frame


func test_an_import_sends_the_files_text_and_a_refusal_shows_its_sentence() -> void:
	var shell := await _make_shell()
	var editor := _editor(shell)
	await editor.refresh_families()
	var path := "user://test_junction_family.yaml"
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string("schema: junction/1\nkind: roundabout\n")
	file.close()
	_refuse_import = true
	await editor.import_family_file(ProjectSettings.globalize_path(path))
	var imports := _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "junction.family_import")
	assert_int(imports.size()).is_equal(1)
	assert_str(String(imports[0]["params"]["text"])).is_equal("schema: junction/1\nkind: roundabout\n")
	assert_str(editor.import_message()).is_equal(JunctionMessages.text("family.unknown_kind", {"kind": "roundabout"}, ""))
	assert_str(editor.import_message()).contains("roundabout")
	_refuse_import = false
	await editor.import_family_file(ProjectSettings.globalize_path(path))
	assert_str(editor.import_message()).is_empty()
	assert_str(String(editor.picker().chosen()["sha256"])).is_equal(IMPORTED_SHA)
	assert_str(shell.settings().junction_family()).is_equal(IMPORTED_SHA)
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	await get_tree().process_frame

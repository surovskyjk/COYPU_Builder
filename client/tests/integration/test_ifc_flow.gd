extends GdUnitTestSuite
## The IFC flow against the real backend (T-227, acceptance 6): Kralupy imported and a design derived from it, one catenary mast placed
## on it. The Export IFC dialog of the real shell writes the file and validates it, and shows the result; the Inspector's IFC section of
## the mast sets an override, which the next export carries, and the undo takes it back. The ribbon's IFC menu entry Import IFC alignments… sends
## `import.ifc_alignments` for the file; importing it again asks, re-imports, and opens the change report. The file is written into
## user:// (outside the repository) and removed at the end. `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _WAIT_SEC := 120.0
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _FILE := "user://t227_flow.ifc"
const _MAST := "catenary_mast_h"
const _MAST_STATION_M := 400.0  # from the design's start
const _MAST_OFFSET_M := 4.0

var _design_id := ""
var _mast_id := ""
var _shell: UiShell
var _window_size := Vector2i.ZERO


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC


func after() -> void:
	DirAccess.remove_absolute(ProjectSettings.globalize_path(_FILE))
	Origin.clear_base_point()
	Backend.shutdown()


func before_test() -> void:
	_window_size = get_window().size
	Session.selection().clear()


func after_test() -> void:
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	Session.selection().clear()
	get_window().size = _window_size


func _wait_until(condition: Callable, timeout_sec: float = _WAIT_SEC) -> bool:
	var deadline := Time.get_ticks_msec() + int(timeout_sec * 1000.0)
	while not condition.call() and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	return condition.call()


func _file() -> String:
	return ProjectSettings.globalize_path(_FILE)


## Coroutine. A project on Kralupy with a design and a mast on it, made once for the suite. False when the backend did not start.
func _project() -> bool:
	if Backend.state() != Backend.State.READY:
		fail("the backend did not start")
		return false
	if not _mast_id.is_empty():
		return true
	assert_str((await Backend.request("project.new", {"crs": "EPSG:5514"})).type).is_equal("res")
	var fixture := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await Backend.request("import.landxml", {"path": fixture}, 120.0)
	assert_str(imported.type).append_failure_message(str(imported.error)).is_equal("res")
	var alignment: Dictionary = imported.result["alignments"][0]
	var derived := await Backend.request("design.derive", {"alignment_id": String(alignment["alignment_id"])}, 120.0)
	assert_str(derived.type).append_failure_message(str(derived.error)).is_equal("res")
	_design_id = String(derived.result["design_id"])
	var placement := {"kind": "lrs", "alignment_id": _design_id, "s": float(alignment["station_start"]) + _MAST_STATION_M, "y": _MAST_OFFSET_M}
	var placed := await Backend.request("object.place", {"ref": _MAST, "placement": placement})
	assert_str(placed.type).append_failure_message(str(placed.error)).is_equal("res")
	_mast_id = String(placed.result.get("object_id", ""))
	var got := await Backend.request("project.get", {})
	Session.set_project_info(got.result)
	return not _mast_id.is_empty()


func _make_shell() -> UiShell:
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(_shell)
	await get_tree().process_frame
	await get_tree().process_frame
	return _shell


## Coroutine. The export dialog of the shell, run to its end for `_FILE` with the validation on.
func _export(shell: UiShell) -> Dictionary:
	var dialog := shell.ifc_export_dialog()
	shell.open_ifc_export()
	dialog.path_field().text = _file()
	dialog.overwrite_decider = func(_path: String) -> bool: return true
	assert_bool(dialog.validate_check().button_pressed).is_true()
	return await dialog.run_export()


func _ifc_class_in_file(global_id: String) -> String:
	var text := FileAccess.get_file_as_string(_file())
	var at := text.find("('%s'" % global_id)
	if at < 0:
		return ""
	var start := text.rfind("=", at) + 1
	return text.substr(start, at - start)


func test_export_validate_override_and_undo_the_override() -> void:
	if not await _project():
		return
	var shell := await _make_shell()
	var outcome := await _export(shell)
	assert_bool(outcome["ok"]).append_failure_message(str(outcome)).is_true()
	var result: Dictionary = outcome["result"]
	assert_str(String(result["path"]).replace("\\", "/")).is_equal(_file().replace("\\", "/"))
	assert_int(int(result["products"])).is_greater(0)
	assert_array(result["unmapped"]).is_empty()
	var validation: Dictionary = outcome["validation"]
	assert_array(validation["findings"]).append_failure_message(str(validation["findings"]).left(2000)).is_empty()
	var dialog := shell.ifc_export_dialog()
	assert_str(dialog.result_text()).contains(Fmt.count(int(result["products"]), true))
	assert_bool(dialog.unmapped_label().visible).is_true()
	dialog.hide()

	# The Inspector's IFC section of the mast: the class of its item, then an override from the section, then the undo.
	var inspector := shell.inspector_panel()
	Session.selection().select(SelectionState.KIND_OBJECT, _mast_id)
	var section := inspector.ifc_section()
	await _wait_until(func() -> bool: return inspector.subject_id() == _mast_id)
	inspector.set_details_open(true)  # T-350: the section is under "More properties"
	assert_bool(await _wait_until(func() -> bool: return section.is_visible_in_tree() and not section.entries().is_empty())) \
		.append_failure_message("the IFC section of the mast is not shown").is_true()
	assert_array(Array(section.ids())).is_equal([_mast_id])
	var before: Dictionary = section.entries()[0]
	assert_str(String(before["ifc_class"])).is_equal("IfcColumn")
	assert_str(String(before["source"])).is_equal("item")
	var global_id := String(before["global_id"])
	assert_str(section.global_id_text()).is_equal(global_id)
	assert_str(_ifc_class_in_file(global_id)).is_equal("IFCCOLUMN")
	section.choose_class("IfcBuildingElementProxy", "ELEMENT")
	var applied: IpcEnvelope = await section.apply()
	assert_str(applied.type).append_failure_message(str(applied.error)).is_equal("res")
	assert_bool(await _wait_until(func() -> bool: return section.source_label() == IfcSection.source_text("override"))).is_true()
	assert_str(section.class_text()).is_equal("IfcBuildingElementProxy")
	outcome = await _export(shell)
	assert_bool(outcome["ok"]).is_true()
	assert_array((outcome["validation"] as Dictionary)["findings"]).is_empty()
	assert_str(_ifc_class_in_file(global_id)).is_equal("IFCBUILDINGELEMENTPROXY")
	shell.ifc_export_dialog().hide()
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	assert_bool(await _wait_until(func() -> bool: return section.source_label() == IfcSection.source_text("item"))) \
		.append_failure_message("the section still says %s" % section.source_label()).is_true()
	assert_str(section.class_text()).is_equal("IfcColumn")
	assert_str(section.global_id_text()).is_equal(global_id)


func test_the_import_entries_reach_the_import_and_a_reimport_opens_the_change_report() -> void:
	if not await _project():
		return
	var shell := await _make_shell()
	if not FileAccess.file_exists(_file()):
		var written := await Backend.request("ifc.export", {"path": _file(), "overwrite": true}, 600.0)
		assert_str(written.type).append_failure_message(str(written.error)).is_equal("res")
	var importer := shell.ifc_alignment_import()
	var sent: Array[Dictionary] = []
	importer.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		sent.append({"method": method, "params": params.duplicate(true)})
		return await Backend.request(method, params, 600.0)
	importer.path_picker = func() -> String: return _file()
	var asked: Array[PackedStringArray] = []
	importer.reimport_decider = func(names: PackedStringArray) -> bool:
		asked.append(names)
		return true
	var alignments_before := Session.alignments().size()
	shell.open_ifc_menu()
	await get_tree().process_frame
	assert_bool(shell.ifc_menu().visible).is_true()
	shell.ifc_menu().hide()
	assert_bool(FullRibbon.choose(shell.ribbon().menu(&"ifc"), "Import IFC alignments…")).is_true()
	assert_bool(await _wait_until(func() -> bool: return not sent.is_empty() and not importer.is_busy())).is_true()
	assert_str(String(sent[0]["method"])).is_equal("import.ifc_alignments")
	assert_str(String(sent[0]["params"]["path"])).is_equal(_file())
	assert_bool(sent[0]["params"].has("reimport")).is_false()
	assert_bool(await _wait_until(func() -> bool: return Session.alignments().size() > alignments_before)) \
		.append_failure_message("the imported alignments did not reach the session").is_true()
	assert_array(asked).is_empty()

	var report := shell.find_child("ChangeReportDialog", true, false) as ChangeReportDialog
	assert_bool(report.visible).is_false()
	var outcome: Dictionary = await importer.run()
	assert_bool(outcome["ok"]).append_failure_message(str(outcome)).is_true()
	assert_bool(outcome["reimport"]).is_true()
	assert_int(asked.size()).is_equal(1)
	var methods: Array[String] = []
	for entry in sent:
		methods.append(String(entry["method"]))
	assert_array(methods).is_equal(["import.ifc_alignments", "import.ifc_alignments", "import.ifc_alignments"])
	assert_bool(sent[2]["params"]["reimport"]).is_true()
	var result: Dictionary = outcome["result"]
	assert_array(result["changes"]).is_not_empty()
	assert_bool(await _wait_until(func() -> bool: return report.visible, 10.0)).append_failure_message("the change report is not shown").is_true()
	assert_str(report.summary_text()).is_equal(ChangeReportDialog.summary_line(IfcAlignmentImport.change_report(result)))
	report.hide()

extends GdUnitTestSuite
## The report export dialog (T-214 B, contract 9, acceptance criterion 7 with a fake backend): the format, the sections with the default
## two ticked, the panel's grouping and comparison, a typed path; an existing file is replaced only after a confirmation, whether the
## client sees it first or the backend refuses with `report.overwrite_refused`; the paths written are listed with Open folder; and
## `report.xlsx_unavailable` reads as a sentence.

const VARIANT_A := "0b1c2d3e-0000-4000-8000-000000000001"
const VARIANT_B := "0b1c2d3e-0000-4000-8000-000000000002"

var _sent: Array[Dictionary] = []
var _reply := Callable()
var _folder := ""
var _saved := {}


func before_test() -> void:
	_sent.clear()
	_reply = Callable()
	_folder = ProjectSettings.globalize_path("user://t214b_export")
	DirAccess.make_dir_recursive_absolute(_folder)
	for file in DirAccess.get_files_at(_folder):
		DirAccess.remove_absolute(_folder.path_join(file))
	_saved = {"_variants": Session.get("_variants"), "_active_variant": Session.get("_active_variant")}
	var variants: Array[Dictionary] = [{"id": VARIANT_A, "name": "Base"}, {"id": VARIANT_B, "name": "With turnout"}]
	Session.set("_variants", variants)
	Session.set("_active_variant", VARIANT_A)


func after_test() -> void:
	for key: String in _saved:
		Session.set(key, _saved[key])
	for file in DirAccess.get_files_at(_folder):
		DirAccess.remove_absolute(_folder.path_join(file))
	DirAccess.remove_absolute(_folder)


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if method == "report.export":
		if _reply.is_valid():
			return _reply.call(params)
		return _written(params)
	if method == "quantities.get":
		return ChecksFakes.envelope("res", {"variant_id": VARIANT_A, "history_position": 3, "stale": false, "keys": params.get("group_by", []),
			"count": 0, "groups": [], "total": [], "not_measured": []})
	return ChecksFakes.envelope("res", {})


func _written(params: Dictionary) -> IpcEnvelope:
	return ChecksFakes.envelope("res", {"files": [{"path": params["path"], "bytes": 18234, "section": "quantities"}], "format": params["format"],
		"language": params["language"], "sections": params["sections"], "variant_id": VARIANT_A, "history_position": 3, "stale": false,
		"warnings": ["The quantities are out of date"], "warning_refs": [{"key": "report.stale", "args": {},
		"message": "The quantities are out of date: compute them again for a current report"}]})


func _refuse(key: String, message: String) -> IpcEnvelope:
	return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "key": key, "args": {}, "message": message})


func _editor() -> QuantitiesEditor:
	var editor := QuantitiesEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, null)
	editor.set_request_override(_fake)
	return editor


func _exports() -> Array:
	return _sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == "report.export")


func test_the_dialog_takes_the_panel_s_grouping_and_comparison_with_the_default_sections() -> void:
	var editor := _editor()
	await editor.session().set_grouping(PackedStringArray(["wbs:1", "track"]))
	editor.open_export()
	var dialog := editor.export_dialog()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.chosen_format()).is_equal("csv")
	assert_array(Array(dialog.chosen_sections())).is_equal(["quantities", "estimate"])
	assert_bool(dialog.section_box("compare").disabled).is_true()
	assert_str(dialog.group_by_label().text).is_equal("%s › %s" % [QuantitiesSession.key_title("wbs:1"), QuantitiesSession.key_title("track")])
	dialog.hide()
	await editor.session().set_compare_with(VARIANT_B)
	editor.open_export()
	assert_str(dialog.compare_label().text).is_equal("With turnout")
	assert_bool(dialog.section_box("compare").disabled).is_false()
	dialog.section_box("compare").button_pressed = true
	dialog.format_choice().select(1)
	dialog.format_choice().item_selected.emit(1)
	dialog.path_field().text = _folder.path_join("report.xlsx")
	var reply := await dialog.submit()
	assert_str(reply.type).is_equal("res")
	var sent: Dictionary = _exports()[0]["params"]
	assert_str(sent["path"]).is_equal(_folder.path_join("report.xlsx"))
	assert_str(sent["format"]).is_equal("xlsx")
	assert_array(sent["sections"]).is_equal(["quantities", "estimate", "compare"])
	assert_array(sent["group_by"]).is_equal(["wbs:1", "track"])
	assert_str(String(sent["compare_with"])).is_equal(VARIANT_B)
	assert_str(String(sent["variant"])).is_equal(VARIANT_A)
	assert_bool(bool(sent["overwrite"])).is_false()
	assert_str(String(sent["language"])).is_equal(ReportExportDialog.language())
	assert_str(String(sent["job_id"])).is_not_empty()
	dialog.hide()


## The answer lists the paths written with their sizes, offers Open folder, and shows the backend's warnings through Messages.
func test_the_paths_written_are_listed_with_open_folder() -> void:
	var editor := _editor()
	var dialog := editor.export_dialog()
	editor.open_export()
	dialog.path_field().text = _folder.path_join("report.csv")
	await dialog.submit()
	assert_bool(dialog.files_box().visible).is_true()
	var line := dialog.files_box().get_child(0) as Label
	assert_str(line.text).contains(_folder.path_join("report.csv"))
	assert_str(line.text).contains(Fmt.count(18234, true))
	assert_bool(dialog.open_folder_button().visible).is_true()
	assert_str(dialog.written_folder()).is_equal(_folder)
	assert_str(dialog.status_label().text).contains(Messages.ref_text({"key": "report.stale", "args": {},
		"message": "The quantities are out of date: compute them again for a current report"}))
	dialog.hide()


## An existing file: the dialog asks first and sends nothing; Replace sends `overwrite`. The backend's own refusal asks the same way.
func test_an_existing_file_is_replaced_only_after_a_confirmation() -> void:
	var editor := _editor()
	var dialog := editor.export_dialog()
	var path := _folder.path_join("report.csv")
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string("old")
	file.close()
	editor.open_export()
	dialog.path_field().text = path
	assert_object(await dialog.submit()).is_null()
	assert_int(_exports().size()).is_equal(0)
	assert_bool(dialog.overwrite_dialog().visible).is_true()
	assert_str(dialog.overwrite_dialog().dialog_text).contains("report.csv")
	var replaced := await dialog.confirm_overwrite()
	assert_str(replaced.type).is_equal("res")
	assert_bool(bool(_exports()[-1]["params"]["overwrite"])).is_true()
	# The backend refuses (a file written since): the dialog asks, and sends overwrite only once confirmed.
	_reply = func(params: Dictionary) -> IpcEnvelope:
		if bool(params["overwrite"]):
			return _written(params)
		return _refuse("report.overwrite_refused", "%s exists: confirm to replace it" % params["path"])
	dialog.path_field().text = _folder.path_join("other.csv")
	var refused := await dialog.submit()
	assert_str(refused.type).is_equal("err")
	assert_bool(bool(_exports()[-1]["params"]["overwrite"])).is_false()
	assert_bool(dialog.overwrite_dialog().visible).is_true()
	assert_bool(dialog.files_box().visible).is_false()
	var confirmed := await dialog.confirm_overwrite()
	assert_str(confirmed.type).is_equal("res")
	assert_bool(bool(_exports()[-1]["params"]["overwrite"])).is_true()
	assert_int(_exports().size()).is_equal(3)
	dialog.hide()


## Criterion 7, the fake backend's answer: without the XLSX extra the refusal reads as its sentence, not a code.
func test_xlsx_unavailable_reads_as_a_sentence() -> void:
	var editor := _editor()
	var dialog := editor.export_dialog()
	var refusal := {"code": "E_UNSUPPORTED", "key": "report.xlsx_unavailable", "args": {},
		"message": "XLSX export needs the xlsx extra (openpyxl), which this backend does not have"}
	_reply = func(_params: Dictionary) -> IpcEnvelope: return ChecksFakes.envelope("err", {}, refusal)
	editor.open_export()
	dialog.format_choice().select(1)
	dialog.format_choice().item_selected.emit(1)
	dialog.path_field().text = _folder.path_join("report.xlsx")
	var reply := await dialog.submit()
	assert_str(reply.type).is_equal("err")
	assert_str(dialog.status_label().text).is_equal(Messages.of_error(refusal))
	assert_str(dialog.status_label().text).is_not_empty()
	assert_str(dialog.status_label().text).not_contains("report.xlsx_unavailable")
	assert_bool(dialog.status_label().visible).is_true()
	assert_bool(dialog.files_box().visible).is_false()
	dialog.hide()


func test_no_path_or_no_section_sends_nothing() -> void:
	var editor := _editor()
	var dialog := editor.export_dialog()
	editor.open_export()
	dialog.path_field().text = ""
	assert_object(await dialog.submit()).is_null()
	assert_str(dialog.status_label().text).is_not_empty()
	dialog.path_field().text = "relative/report.csv"
	assert_object(await dialog.submit()).is_null()
	dialog.path_field().text = _folder.path_join("report.csv")
	for section: String in ReportExportDialog.SECTIONS:
		dialog.section_box(section).button_pressed = false
	assert_object(await dialog.submit()).is_null()
	assert_int(_exports().size()).is_equal(0)
	# A format chosen moves the typed path's suffix with it.
	dialog.format_choice().select(1)
	dialog.format_choice().item_selected.emit(1)
	assert_str(dialog.path_field().text).is_equal(_folder.path_join("report.xlsx"))
	dialog.hide()


func test_the_group_menu_opens_the_wbs_editor_and_the_export_and_takes_no_focus() -> void:
	var editor := _editor()
	var menu := editor.group().menu_button()
	assert_int(menu.focus_mode).is_equal(Control.FOCUS_NONE)
	assert_int(menu.get_popup().item_count).is_equal(3)  # with Measuring rules… (T-322)
	menu.get_popup().id_pressed.emit(QuantitiesGroup.MENU_EXPORT)
	assert_bool(editor.export_dialog().visible).is_true()
	editor.export_dialog().hide()
	menu.get_popup().id_pressed.emit(QuantitiesGroup.MENU_WBS)
	await await_millis(40)
	assert_bool(editor.wbs_editor().visible).is_true()
	editor.wbs_editor().hide()
	assert_array(editor.windows()).contains([editor.export_dialog(), editor.wbs_editor()])
	editor.panel().export_button().pressed.emit()
	assert_bool(editor.export_dialog().visible).is_true()
	editor.export_dialog().hide()

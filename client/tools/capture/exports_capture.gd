class_name ExportsCapture
extends RefCounted
## The pictures of the exports' issues (T-291, scenario `exports_1280`), driven by [CaptureDriver]: on a design of the scenario's project a
## cable route and a place label are added, which no glTF file holds. Then the pictures: the IFC menu with Export glTF…, the glTF dialog
## with a stretch of the design, its result with the issues and one of their entities selected, and the IFC dialog's result with its own.
## The files are written under user://, outside the repository, and removed at the end.

const CHECK := "exports"
const WINDOW := Rect2(0, 0, 1280, 800)

var _driver: CaptureDriver
var _shell: UiShell


func _init(driver: CaptureDriver, shell: UiShell) -> void:
	_driver = driver
	_shell = shell


## Coroutine. Runs the block `{station, length_m, margin_m}` on the first design the stretch is on.
func run(block: Dictionary) -> void:
	var from := float(block["station"])
	var to := from + float(block["length_m"])
	var design := ""
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)) and float(entry.get("station_start", 0.0)) <= from and float(entry.get("station_end", 0.0)) >= to:
			design = String(entry.get("alignment_id", ""))
			break
	if design.is_empty():
		_driver._errors.append("exports: no design holds the stations %s to %s" % [from, to])
		return
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	var piece := {"kind": "along", "alignment_id": design, "s_from": from + 20.0, "s_to": to - 20.0, "offset": 6.0, "type": "trench_cable"}
	await _request("cable.add_route", {"name": "Main route", "pieces": [piece]})
	await _request("label.add", {"label": {"text": "Old mill", "anchor": {"kind": "lrs", "alignment_id": design, "s": from + 50.0, "y": 0.0}}})
	var folder := ProjectSettings.globalize_path("user://capture_exports")
	DirAccess.make_dir_recursive_absolute(folder)

	_shell.ribbon().button(Ribbon.CMD_IFC_MENU).pressed.emit()
	await _driver._frames(6)
	var menu := _shell.ifc_menu()
	_driver._record_check(CHECK, "exports_menu", menu.visible and menu.get_item_index(UiShell.IFC_MENU_GLTF) >= 0, {"entries": menu.item_count})
	await _driver._shot_png("exports_menu", CHECK)
	menu.hide()
	menu.id_pressed.emit(UiShell.IFC_MENU_GLTF)
	await _gltf(design, from, to, float(block["margin_m"]), folder.path_join("model.glb"))
	await _ifc(folder.path_join("model.ifc"))
	for file in DirAccess.get_files_at(folder):
		DirAccess.remove_absolute(folder.path_join(file))


func _request(method: String, params: Dictionary) -> void:
	var reply := await Backend.request(method, params)
	if reply.type != "res":
		_driver._errors.append("exports: %s was refused: %s" % [method, str(reply.error)])


func _gltf(design: String, from: float, to: float, margin: float, path: String) -> void:
	var dialog := _shell.gltf_export_dialog()
	dialog.path_field().text = path
	var choice := dialog.range_choice()
	for index in choice.item_count:
		if String(choice.get_item_metadata(index)) == design:
			choice.select(index)
			choice.item_selected.emit(index)
	var stations := dialog.stretch_fields()
	stations[0].set_value(from)
	stations[1].set_value(to)
	stations[2].set_value(margin)
	dialog.layer_check(GltfExportDialog.TERRAIN).button_pressed = true
	await _driver._frames(6)
	_check("exports_gltf_dialog", dialog, dialog.stretch_row().visible, {})
	await _driver._shot_png("exports_gltf_dialog", CHECK)
	var outcome: Dictionary = await dialog.run_export()
	await _driver._frames(6)
	var chosen := _choose_entity(dialog.issues_list())
	await _driver._frames(10)
	var issues := dialog.issues_list().issues()
	_check("exports_gltf_issues", dialog, bool(outcome["ok"]) and issues.size() >= 2 and chosen == Session.selection().id(),
		{"message": outcome["message"], "issues": issues.map(ExportIssues.sentence_of), "selected": chosen})
	await _driver._shot_png("exports_gltf_issues", CHECK)
	dialog.hide()


func _ifc(path: String) -> void:
	_shell.open_ifc_export()
	var dialog := _shell.ifc_export_dialog()
	dialog.path_field().text = path
	dialog.validate_check().button_pressed = false
	var outcome: Dictionary = await dialog.run_export()
	await _driver._frames(10)
	_check("exports_ifc_issues", dialog, bool(outcome["ok"]), {"message": outcome["message"],
		"issues": dialog.issues_list().issues().map(ExportIssues.sentence_of)})
	await _driver._shot_png("exports_ifc_issues", CHECK)
	dialog.hide()


## Selects the first entity the list names, as a click does; returns its id.
func _choose_entity(list: ExportIssues) -> String:
	if list.get_root() == null:
		return ""
	for issue: TreeItem in list.get_root().get_children():
		var row := issue.get_child(0) if issue.get_child_count() > 0 else issue
		if row.get_metadata(ExportIssues.COLUMN_MESSAGE) is Dictionary:
			issue.collapsed = false
			row.select(ExportIssues.COLUMN_MESSAGE)
			return String((row.get_metadata(ExportIssues.COLUMN_MESSAGE) as Dictionary)["id"])
	return ""


func _check(shot: String, dialog: Window, good: bool, details: Dictionary) -> void:
	var rect := Rect2(Vector2(dialog.position), Vector2(dialog.size))
	details["dialog"] = [rect.position, rect.size]
	_driver._record_check(CHECK, shot, good and dialog.visible and WINDOW.encloses(rect), details)

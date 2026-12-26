class_name ReferencesCapture
extends RefCounted
## The pictures of the references (T-312, scenarios `references_1280` and `references_1280_cs`), driven by [CaptureDriver]: the
## References window with a source in each state, the details of one, the import dialog's choice, "Pack project…" with its result, and the
## named folders in the settings. The backend's answers are those of [ReferenceFake], so every state is there without gigabytes of files.

const CHECK := "references"
const PROJECT := "/projects/tram/demo.coypub"

var _driver: CaptureDriver
var _shell: UiShell


func _init(driver: CaptureDriver, shell: UiShell) -> void:
	_driver = driver
	_shell = shell


## Coroutine. Runs the block `{suffix}`; the suffix ends the name of every picture.
func run(block: Dictionary) -> void:
	var suffix := String(block["suffix"])
	var ui := _shell.references()
	var store := ui.store()
	var fake := ReferenceFake.team_project()
	var state := Session.project_state()
	state["path"] = PROJECT
	Session.set_project_state(state)
	fake.serve(store)
	var sources: Array[Dictionary] = []
	for entry in fake.references:
		sources.append({"id": entry["source_id"], "name": entry["name"], "kind": entry["kind"], "format_id": "", "shown": true, "available": true, "object_count": 128})
	Session._sources = sources
	EventBus.source_list_changed.emit()
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	await store.refresh()
	Session.selection().select(SelectionState.KIND_SOURCE, "s-2")
	await _driver._frames(20)
	await _driver._shot_png("references_rows" + suffix, CHECK)
	ui.open("s-2")
	await _driver._frames(12)
	var tree := ui.panel().tree()
	_driver._record_check(CHECK, "references_panel" + suffix, tree.get_root().get_child_count() == fake.references.size() and tree.size.x > 900.0,
		{"rows": tree.get_root().get_child_count(), "notice": ui.notice().text, "window": str(ui.panel().size)})
	await _driver._shot_png("references_panel" + suffix, CHECK)
	ui.panel().select("s-3")
	await _driver._frames(6)
	await _driver._shot_png("references_unmapped" + suffix, CHECK)
	ui.panel().select("s-1")
	await ui.panel().act(ReferencesPanel.DETAILS)
	await _driver._frames(12)
	await _driver._shot_png("references_details" + suffix, CHECK)
	ui.panel().info_dialog().hide()
	ui.close()
	ui.open_pack()
	await ui.pack_dialog().run_pack()
	await _driver._frames(12)
	await _driver._shot_png("references_pack" + suffix, CHECK)
	ui.close()
	var dialog := _shell.import_dialog()
	dialog._files = PackedStringArray(["/elsewhere/terrain_north.tif"])
	dialog._format_id = "geotiff"
	dialog._kind = "terrain"
	dialog._report = {"bytes": 640_000_000, "storage": "linked"}
	dialog._settings = ImportDialog.normalised_settings({"horizontal_crs": Session.crs()})
	dialog._auto_name = "terrain_north"
	dialog._populate_settings()
	dialog._enter_step(ImportDialog.STEP_SETTINGS)
	dialog.popup_centered()
	await _driver._frames(12)
	var scroll := dialog._visible_scroll()
	scroll.ensure_control_visible(dialog.storage_box())
	await _driver._frames(12)
	await _driver._shot_png("references_import" + suffix, CHECK)
	dialog.hide()
	_shell.open_settings()
	await _driver._frames(6)
	_shell.settings_dialog().show_roots()
	await _driver._frames(12)
	await _driver._shot_png("references_folders" + suffix, CHECK)
	_shell.settings_dialog().hide()

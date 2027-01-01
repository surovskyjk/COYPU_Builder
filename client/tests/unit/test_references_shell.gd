extends GdUnitTestSuite
## The references in the real shell (T-312): the ways that lead to the References window, and the storage and the state a source shows in
## the Layers panel, the Inspector, the Data sources popover and the status bar.

const _SHELL := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _fake: ReferenceFake
var _shell: UiShell
var _sources_before: Array[Dictionary] = []
var _project_before := ""


func before_test() -> void:
	_sources_before = Session._sources
	_project_before = Session._project_id
	Session._project_id = "p-312"
	Session.set_source_request_override(func(method: String, params: Dictionary) -> IpcEnvelope:
		var envelope := IpcEnvelope.new()
		envelope.type = "res"
		envelope.result = {"changes": null} if method == "source.changes" else {"id": params.get("source_id", ""), "kind": "terrain", "origin": {"type": "file", "paths": ["a.tif"]}}
		return envelope)
	_fake = ReferenceFake.team_project()
	var sources: Array[Dictionary] = []
	for entry in _fake.references:
		sources.append({"id": entry["source_id"], "name": entry["name"], "kind": entry["kind"], "format_id": "", "shown": true, "available": true})
	Session._sources = sources
	var host: Control = auto_free(Control.new())
	host.size = Vector2(1280.0, 800.0)
	add_child(host)
	_shell = (load(_SHELL) as PackedScene).instantiate() as UiShell
	host.add_child(_shell)
	await get_tree().process_frame
	_fake.serve(_shell.references().store())
	await _shell.references().store().refresh()
	await _settle()


func after_test() -> void:
	_shell.close_dialogs()
	Session.selection().clear()
	Session.set_source_request_override(Callable())
	Session.set_data_sources([] as Array[Dictionary])
	Session._sources = _sources_before
	Session._project_id = _project_before
	await _settle()  # what the panels replaced is freed


func _settle() -> void:
	for frame in 4:
		await get_tree().process_frame


func test_the_ribbon_the_popover_and_the_status_bar_lead_to_the_window() -> void:
	var panel := _shell.references().panel()
	for window: Window in _shell.references().windows():
		assert_object(window.get_parent()).append_failure_message("%s has no theme" % window.name).is_same(_shell)
	assert_int(panel.tree().auto_translate_mode).is_equal(Node.AUTO_TRANSLATE_MODE_DISABLED)
	_shell.ribbon().command_invoked.emit(Ribbon.CMD_REFERENCES)
	assert_bool(panel.visible).is_true()
	assert_int(panel.tree().get_root().get_child_count()).is_equal(6)
	_shell.references().close()
	_shell.ribbon().command_invoked.emit(Ribbon.CMD_FILE_PACK)
	assert_bool(_shell.references().pack_dialog().visible).is_true()
	_shell.references().close()
	assert_bool(_shell.references().notice().is_visible_in_tree()).is_true()
	_shell.references().notice().pressed.emit()
	assert_str(panel.selected_id()).is_equal("s-2")
	_shell.references().close()
	_shell.show_data_sources()
	await _settle()
	_shell.references().popover_button().pressed.emit()
	assert_bool(_shell.data_sources_popover().visible).is_false()
	assert_bool(panel.visible).is_true()


func test_the_popover_and_the_inspector_say_how_a_source_is_kept() -> void:
	Session.set_data_sources([{"source_id": "s-1", "name": "Terrain, survey of May", "kind": "terrain", "attribution": "Survey team"}] as Array[Dictionary])
	_shell.show_data_sources()
	await _settle()
	assert_array(Array(_shell.popover_texts())).contains(["Linked · 1.2 GB · Up to date"])
	_shell.close_data_sources()
	Session.selection().select(SelectionState.KIND_SOURCE, "s-2")
	await _settle()
	var storage := _shell.inspector_panel().find_child("Row_storage", true, false).get_node("Line/Value") as Label
	assert_str(storage.text).is_equal("Linked · 18.4 MB · Changed on disk")
	assert_str(String(storage.theme_type_variation)).is_equal(String(ThemeText.WARNING))
	assert_str((_shell.inspector_panel().find_child("Row_revision", true, false).get_node("Line/Value") as Label).text).is_equal("P05 · Work in progress")
	(_shell.inspector_panel().find_child("Row_references", true, false).get_node("Value") as Button).pressed.emit()
	assert_str(_shell.references().panel().selected_id()).is_equal("s-2")


func test_the_layers_row_shows_the_state_and_its_menu_leads_to_the_reference() -> void:
	var layers := _shell.layers_panel()
	assert_str(layers.dxf_files().state("s-4")).is_equal(DxfFiles.MISSING)
	layers._fill_menu(Session.sources()[3], {"id": "s-4"}, {})
	var menu := layers.context_menu()
	var index := menu.get_item_index(LayersPanel.REFERENCE_ID)
	assert_int(index).is_greater_equal(0)
	layers._menu_source_id = "s-4"
	menu.id_pressed.emit(LayersPanel.REFERENCE_ID)
	assert_str(_shell.references().panel().selected_id()).is_equal("s-4")


func test_named_folders_open_the_settings_at_their_place() -> void:
	_shell.references().open()
	_shell.references().panel().folders_requested.emit()
	await _settle()
	assert_bool(_shell.settings_dialog().visible).is_true()
	assert_array(_shell.settings_dialog().roots_box().rows().map(func(row: Node) -> String: return String(row.name))).is_equal(["projectdata", "surveys"])

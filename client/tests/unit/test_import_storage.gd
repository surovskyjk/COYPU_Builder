extends GdUnitTestSuite
## The import dialog's choice of where the files are kept (T-312), and the rows, menu and card that show a reference's state.

var _fake: ReferenceFake
var _store: ReferenceStore
var _box: ImportStorageBox
var _was_state: Dictionary


func before_test() -> void:
	_was_state = Session.project_state()
	_fake = ReferenceFake.team_project()
	_store = auto_free(ReferenceStore.new())
	add_child(_store)
	_fake.serve(_store)
	_box = auto_free(ImportStorageBox.new())
	add_child(_box)
	_box.bind(_store)
	_save_as("/work/line/plan.coypub")
	await _store.check()
	await _store.read_roots()


func after_test() -> void:
	Session.set_source_request_override(Callable())
	Session.set_data_sources([] as Array[Dictionary])
	_was_state["project_id"] = ""
	Session.set_project_state(_was_state)


func _save_as(path: Variant) -> void:
	Session.set_project_state({"project_id": "p-1", "name": "Plan", "path": path, "dirty": false})


func test_the_default_is_marked_with_the_size_and_a_reimport_keeps_its_storage() -> void:
	_box.show_for(PackedStringArray(["/elsewhere/t.tif"]), 640_000_000, "linked", "")
	assert_bool(_box.link_choice().button_pressed).is_true()
	assert_str(_box.link_choice().text).contains("recommended for this size")
	assert_str(_box.embed_choice().text).is_equal("Embed in the project file")
	assert_str(_box.texts()[0]).contains("640 MB")
	_box.show_for(PackedStringArray(["/elsewhere/t.tif"]), 640_000_000, "linked", "embedded")
	assert_bool(_box.embed_choice().button_pressed).is_true()
	assert_dict(_box.choice()).is_equal({"storage": "embedded"})


func test_a_link_says_where_the_file_lies_and_offers_the_copy_only_from_elsewhere() -> void:
	_box.show_for(PackedStringArray(["/work/line/data/t.tif"]), 5, "linked", "")
	assert_str(_box.texts()[2]).contains("data/t.tif")
	assert_bool(_box.beside_check().visible).is_false()
	assert_dict(_box.choice()).is_equal({"storage": "linked", "place": "in_place"})
	_box.show_for(PackedStringArray(["/shared/projectdata/t.tif"]), 5, "linked", "")
	assert_str(_box.texts()[2]).contains("named folder “projectdata”: t.tif")
	# One file from elsewhere decides for all.
	_box.show_for(PackedStringArray(["/work/line/data/t.tif", "/elsewhere/u.tif"]), 5, "linked", "")
	assert_str(_box.texts()[2]).contains("Others have to show where it is")
	assert_str(_box.beside_check().text).contains("“plan_files”")
	_box.beside_check().button_pressed = true
	assert_dict(_box.choice()).is_equal({"storage": "linked", "place": "beside"})
	assert_str(_box.texts()[2]).contains("A copy goes beside the project")


func test_an_unsaved_project_offers_to_save_and_makes_no_copy_beside_nothing() -> void:
	_save_as(null)
	_box.show_for(PackedStringArray(["/elsewhere/t.tif"]), 5, "linked", "")
	assert_bool(_box.save_button().visible).is_true()
	assert_bool(_box.beside_check().disabled).is_true()
	assert_str(_box.texts()[2]).contains("has not been saved yet")
	assert_dict(_box.choice()).is_equal({"storage": "linked", "place": "in_place"})
	_save_as("/work/line/plan.coypub")
	assert_bool(_box.save_button().visible).is_false()
	assert_bool(_box.beside_check().disabled).is_false()
	_box.embed_choice().button_pressed = true
	assert_str(_box.texts()[2]).is_empty()


func test_the_import_sends_the_choice_only_when_the_report_proposes_one() -> void:
	var dialog: ImportDialog = auto_free(ImportDialog.new())
	add_child(dialog)
	dialog.bind_references(_store)
	dialog._files = PackedStringArray(["/elsewhere/t.tif"])
	dialog._settings = ImportDialog.normalised_settings({})
	dialog._report = {}
	dialog._populate_settings()
	assert_bool(dialog._import_params().has("storage")).is_false()
	dialog._report = {"bytes": 640_000_000, "storage": "linked"}
	dialog._populate_settings()
	assert_str(String(dialog._import_params()["storage"])).is_equal("linked")
	assert_str(String(dialog._import_params()["place"])).is_equal("in_place")
	dialog.storage_box().embed_choice().button_pressed = true
	assert_str(String(dialog._import_params()["storage"])).is_equal("embedded")
	assert_bool(dialog._import_params().has("place")).is_false()


func test_a_linked_drawing_takes_its_state_and_its_refresh_from_the_reference() -> void:
	var files: DxfFiles = auto_free(DxfFiles.new())
	var asked: Array[String] = []
	files.requester = func(method: String, _params: Dictionary) -> IpcEnvelope:
		asked.append(method)
		var envelope := IpcEnvelope.new()
		envelope.type = "res"
		envelope.result = {"files": [{"source_id": "s-2", "state": "same", "path": "base_map.dxf"}, {"source_id": "s-9", "state": "changed", "path": "b.dxf"}]}
		return envelope
	add_child(files)
	files.use_references(_store)
	assert_str(files.state("s-2")).is_equal(DxfFiles.CHANGED)
	assert_str(files.state("s-3")).is_equal(DxfFiles.MISSING)
	assert_str(files.state("s-1")).is_equal(DxfFiles.SAME)
	assert_str(files.tooltip_of("s-2")).contains("Reload")
	assert_bool(await files.refresh("s-2")).is_true()
	assert_array(_fake.methods()).contains(["reference.reload"])
	assert_array(asked).is_empty()
	assert_str(files.state("s-2")).is_equal(DxfFiles.SAME)
	# An embedded drawing keeps the older way: `dxf.files` answers for it, and nothing it says touches the linked one.
	files.use_settings(UserSettings.new("user://t312_settings.cfg"))
	var sources := Session._sources
	Session._sources = [{"id": "s-9", "format_id": "dxf"}, {"id": "s-2", "format_id": "dxf"}]
	_fake.held_reference("s-2")["state"] = "missing"
	await _store.check()
	await files.check()
	Session._sources = sources
	assert_array(asked).is_equal(["dxf.files"])
	assert_str(files.state("s-9")).is_equal(DxfFiles.CHANGED)
	assert_str(files.state("s-2")).is_equal(DxfFiles.MISSING)

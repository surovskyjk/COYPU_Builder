extends GdUnitTestSuite
## Import pack… (T-261, criterion 6) with a mock backend that answers `catalogue.inspect_pack` and `catalogue.import_pack` as the
## backend does: the summary shows the counts by kind and the conflicts, each conflict has Keep, Replace and Rename, the import sends
## the chosen one by its id and `activate`, and a refusal of the pack shows its file through the dialog's template. The command is on the
## Model tab and in the library, and the sign materials are the client's own colours, kept by the presentation look.

const PACK_PATH := "/projects/packs/basic"
const CONFLICT_ID := "item/pack_km_post"
const BUNDLED_PATH := "/app/packs/cz_rail"

var _calls: Array = []
var _refusals := {}  # method -> IpcEnvelope
var _conflicts: Array = []
var _imported: Array = []


func before_test() -> void:
	_calls.clear()
	_refusals.clear()
	_imported.clear()
	_conflicts = [{"id": CONFLICT_ID, "kind": "item", "name": "pack_km_post", "held": "a1", "incoming": "b2", "file": "items/pack_km_post.yaml"}]


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.error = {}
	envelope.blobs = {}
	return envelope


func _err(code: String, message: String, key: String, args: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.result = {}
	envelope.error = {"code": code, "message": message, "key": key, "args": args}
	envelope.blobs = {}
	return envelope


func _counts() -> Array:
	return [{"kind": "section", "count": 1}, {"kind": "item", "count": 6}, {"kind": "assembly", "count": 3},
		{"kind": "layout", "count": 7}, {"kind": "rules", "count": 1}]


## The mock backend, a coroutine as `Backend.request` is.
func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if _refusals.has(method):
		return _refusals[method]
	match method:
		"catalogue.bundled_packs":
			return _res({"packs": [{"name": "cz_rail", "title": "CZ heavy rail", "description": "A bundled pack.", "path": BUNDLED_PATH}]})
		"catalogue.inspect_pack":
			return _res({"name": "basic", "counts": _counts(), "conflicts": _conflicts, "held": 17, "ignored": ["README.txt"], "modes": ["heavy_rail"]})
		"catalogue.import_pack":
			var conflicts: Dictionary = params.get("conflicts", {})
			for conflict: Dictionary in _conflicts:
				if not conflicts.has(conflict["id"]):
					return _err("E_BAD_PARAMS", "unresolved", "pack.conflict_unresolved", {"id": conflict["id"], "count": 1})
			return _res({"name": "basic", "counts": _counts(), "revision": 4, "added": ["c3"], "kept": [], "replaced": [], "renamed": [], "active": []})
	return _err("E_BAD_PARAMS", "unknown method", "", {})


func _calls_of(method: String) -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == method).map(
		func(call: Dictionary) -> Dictionary: return call["params"])


func _dialog() -> PackImportDialog:
	var dialog: PackImportDialog = auto_free(PackImportDialog.new())
	add_child(dialog)
	dialog.requester = Callable(self, "_fake")
	dialog.imported.connect(func(result: Dictionary) -> void: _imported.append(result))
	dialog.open()
	await dialog.inspect(PACK_PATH)
	return dialog


## T-268 contract 4 (F382): every count of the summary takes the plural form its number asks for, one and two alike.
func test_every_count_of_the_summary_takes_its_plural_form() -> void:
	var one := "\n".join(PackImportDialog.summary_lines({
		"counts": [{"kind": "section", "count": 1}, {"kind": "item", "count": 1}, {"kind": "assembly", "count": 1},
			{"kind": "layout", "count": 1}, {"kind": "rules", "count": 1}],
		"held": 1, "ignored": ["notes.txt"], "conflicts": [{"id": "item/a"}]}))
	assert_str(one).contains("1 section, 1 item, 1 assembly, 1 layout rule, 1 rule pack")
	assert_str(one).contains("1 definition the project holds already, unchanged")
	assert_str(one).contains("1 file ignored, outside the kind folders")
	assert_str(one).contains("1 conflict: the project holds this one with another text.")
	var two := "\n".join(PackImportDialog.summary_lines({
		"counts": [{"kind": "section", "count": 2}, {"kind": "item", "count": 2}, {"kind": "assembly", "count": 2},
			{"kind": "layout", "count": 2}, {"kind": "rules", "count": 2}],
		"held": 2, "ignored": ["a.txt", "b.txt"], "conflicts": [{"id": "item/a"}, {"id": "item/b"}]}))
	assert_str(two).contains("2 sections, 2 items, 2 assemblies, 2 layout rules, 2 rule packs")
	assert_str(two).contains("2 definitions the project holds already, unchanged")
	assert_str(two).contains("2 files ignored, outside the kind folders")
	assert_str(two).contains("2 conflicts: the project holds these with another text.")


func test_the_summary_shows_the_counts_by_kind_and_the_conflicts() -> void:
	var dialog := await _dialog()
	assert_array(_calls_of("catalogue.inspect_pack")).is_equal([{"path": PACK_PATH}])
	var text := dialog.summary_label().text
	assert_str(text).contains("1 section, 6 items, 3 assemblies, 7 layout rules, 1 rule pack")
	assert_str(text).contains("Rule packs for: heavy_rail")
	assert_str(text).contains("17 definitions the project holds already, unchanged")
	assert_str(text).contains("1 file ignored")
	assert_str(text).contains("1 conflict: the project holds this one")
	var menu := dialog.conflict_menu(CONFLICT_ID)
	assert_object(menu).is_not_null()
	assert_int(menu.item_count).is_equal(3)
	assert_str(menu.get_item_text(0)).is_equal("Keep the project's")
	assert_str(menu.get_item_text(1)).is_equal("Replace with the pack's")
	assert_str(menu.get_item_text(2)).is_equal("Rename the pack's")
	assert_bool(dialog.activate_box().disabled).is_false()
	assert_bool(dialog.get_ok_button().disabled).is_false()


func test_the_import_sends_the_chosen_conflict_by_its_id_and_activate() -> void:
	var dialog := await _dialog()
	dialog.conflict_menu(CONFLICT_ID).select(2)
	dialog.activate_box().button_pressed = true
	await dialog.import_pack()
	var sent: Array = _calls_of("catalogue.import_pack")
	assert_int(sent.size()).is_equal(1)
	assert_dict(sent[0]).is_equal({"path": PACK_PATH, "conflicts": {CONFLICT_ID: "rename"}, "activate": true})
	assert_int(_imported.size()).is_equal(1)
	assert_bool(dialog.visible).is_false()


func test_a_conflict_left_at_its_default_is_kept() -> void:
	var dialog := await _dialog()
	await dialog.import_pack()
	assert_dict(_calls_of("catalogue.import_pack")[0]["conflicts"]).is_equal({CONFLICT_ID: "keep"})


func test_a_pack_without_conflicts_shows_none_and_sends_none() -> void:
	_conflicts = []
	var dialog := await _dialog()
	assert_str(dialog.summary_label().text).contains("No conflicts with the project.")
	assert_object(dialog.conflict_menu(CONFLICT_ID)).is_null()
	await dialog.import_pack()
	assert_dict(_calls_of("catalogue.import_pack")[0]["conflicts"]).is_empty()


func test_an_invalid_file_shows_the_file_and_the_reason_and_imports_nothing() -> void:
	_refusals["catalogue.inspect_pack"] = _err("E_BAD_PARAMS", "the pack's file layouts/pack_posts.yaml does not load", "pack.invalid_file",
		{"file": "layouts/pack_posts.yaml", "reason": "offset: 2.5 is not of type 'string'"})
	var dialog := await _dialog()
	assert_bool(dialog.error_label().visible).is_true()
	assert_str(dialog.error_label().text).is_equal(
		"The pack's file layouts/pack_posts.yaml does not load, so nothing was imported: offset: 2.5 is not of type 'string'")
	assert_bool(dialog.get_ok_button().disabled).is_true()
	await dialog.import_pack()
	assert_array(_calls_of("catalogue.import_pack")).is_empty()


func test_a_refused_import_keeps_the_dialog_open_with_its_sentence() -> void:
	var dialog := await _dialog()
	_refusals["catalogue.import_pack"] = _err("E_BAD_PARAMS", "two packs", "pack.activate_twice", {"mode": "heavy_rail"})
	await dialog.import_pack()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.error_label().text).contains("two rule packs for heavy_rail")
	assert_array(_imported).is_empty()


func test_an_unknown_key_shows_the_backends_sentence() -> void:
	var text := PackImportDialog.refusal_text({"code": "E_BAD_PARAMS", "key": "pack.too_large", "message": "the pack is too large", "args": {}})
	assert_str(text).is_equal("the pack is too large")


## The File group has no room for it at 1280 px, so the command sits beside Import model… on the Model tab, and in the library panel.
func test_import_pack_is_on_the_model_tab_and_in_the_library() -> void:
	var found := {}
	for command: Dictionary in Ribbon.default_commands():
		if command["id"] == Ribbon.CMD_IMPORT_PACK:
			found = command
	assert_str(String(found.get("group", ""))).is_equal(String(Ribbon.LIBRARY_GROUP))
	assert_str(String(found.get("tab", ""))).is_equal(String(Ribbon.TAB_MODEL))
	assert_str(String(found.get("label", ""))).is_equal("Import pack…")
	assert_object(Ribbon.load_icon(String(found.get("icon", "")))).is_not_null()
	var panel: LibraryPanel = auto_free(LibraryPanel.new())
	var pressed := [0]
	panel.import_pack_requested.connect(func() -> void: pressed[0] += 1)
	panel.import_pack_button().pressed.emit()
	assert_int(pressed[0]).is_equal(1)
	assert_str(panel.import_pack_button().text).is_equal("Import pack…")


## T-268 contract 2 (F377): a successful import reads the catalogue again and names what came in on the status bar, and leaves the
## panels as they were: the library hidden stays hidden, and shown stays shown.
func test_an_import_keeps_the_panels_as_they_were_and_says_what_it_imported() -> void:
	var reads := [0]
	var request := func(method: String, _params: Dictionary) -> IpcEnvelope:
		await get_tree().process_frame
		if method == "catalogue.list":
			reads[0] += 1
			return _res({"entries": []})
		if method == "object.instances":
			return _res({"revision": 0, "objects": [], "groups": []})
		return _res({})
	var world: SubViewport = auto_free(SubViewport.new())
	add_child(world)
	var editor: LibraryEditor = auto_free(LibraryEditor.new())
	add_child(editor)
	editor.setup(null, world, null)
	editor.set_request_override(request)
	var said: Array = []
	var listen := func(text: String) -> void: said.append(text)
	EventBus.status_message.connect(listen)
	var result := {"name": "basic", "counts": _counts(), "revision": 4, "added": ["c3"], "kept": [], "replaced": [], "renamed": [],
		"active": []}
	for shown: bool in [false, true]:
		editor.show_panel(shown)
		await get_tree().process_frame
		var before: int = reads[0]
		assert_bool(editor.is_panel_shown()).is_equal(shown)
		editor.pack_dialog().imported.emit(result)
		for _frame in 5:
			await get_tree().process_frame
		assert_bool(editor.is_panel_shown()).append_failure_message("the library was %s" % ("shown" if shown else "hidden")) \
			.is_equal(shown)
		assert_int(reads[0]).is_greater(before)
	EventBus.status_message.disconnect(listen)
	assert_array(said).contains(["Imported the pack basic: 1 section, 6 items, 3 assemblies, 7 layout rules, 1 rule pack"])


## Contract item 5: the four sign materials have their own colours, distinct from the default, and the presentation look keeps them.
func test_the_sign_materials_have_their_colours_and_keep_them_in_the_presentation_look() -> void:
	var colours := {}
	for name: String in ["sign_white", "sign_yellow", "sign_red", "sign_black"]:
		assert_bool(ObjectMeshes.COLOURS.has(name)).override_failure_message(name).is_true()
		var colour: Color = ObjectMeshes.colour_of(name)
		assert_bool(colour.is_equal_approx(ObjectMeshes.DEFAULT_COLOUR)).is_false()
		colours[colour.to_html()] = name
		assert_str(String(PresentationMaterials.family_of(name))).is_empty()
	assert_int(colours.size()).is_equal(4)
	assert_bool(PresentationMaterials.fallback_patterns().has("sign_*")).is_true()
	assert_float(ObjectMeshes.colour_of("sign_white").v).is_greater(0.85)
	assert_float(ObjectMeshes.colour_of("sign_black").v).is_less(0.1)


## T-264 contract 5: the Pack field shows the pack's folder name and its tooltip the full path; the import sends the full path.
func test_the_pack_field_shows_the_folder_name_with_the_full_path_in_its_tooltip() -> void:
	var dialog := await _dialog()
	assert_str(dialog.path_edit().text).is_equal("basic")
	assert_str(dialog.path_edit().tooltip_text).is_equal(PACK_PATH)
	assert_str(dialog.full_path()).is_equal(PACK_PATH)
	dialog.conflict_menu(CONFLICT_ID).select(2)
	await dialog.import_pack()
	assert_str(String(_calls_of("catalogue.import_pack")[0]["path"])).is_equal(PACK_PATH)
	assert_str(PackImportDialog.pack_name_of("\\\\share\\packs\\basic\\")).is_equal("basic")
	assert_str(PackImportDialog.pack_name_of("/packs/basic.zip")).is_equal("basic.zip")
	assert_str(PackImportDialog.pack_name_of("/")).is_equal("/")


## T-264 contract 5: while the field has the focus it shows the full path for editing, and a path typed there is inspected when it
## loses the focus.
func test_the_pack_field_shows_the_full_path_while_it_is_edited() -> void:
	var dialog := await _dialog()
	dialog.path_edit().grab_focus()
	await get_tree().process_frame
	assert_str(dialog.path_edit().text).is_equal(PACK_PATH)
	dialog.path_edit().release_focus()
	await get_tree().process_frame
	assert_str(dialog.path_edit().text).is_equal("basic")
	dialog.path_edit().grab_focus()
	await get_tree().process_frame
	dialog.path_edit().text = "/projects/packs/other"
	dialog.path_edit().release_focus()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_str(dialog.full_path()).is_equal("/projects/packs/other")
	assert_str(dialog.path_edit().text).is_equal("other")
	assert_array(_calls_of("catalogue.inspect_pack")).contains([{"path": "/projects/packs/other"}])


## T-266: Bundled, beside Choose…, lists the packs shipped with the app by title, each with its description as the tooltip; choosing one
## inspects its folder, and Import sends that folder.
func test_the_bundled_packs_are_listed_beside_choose_and_one_is_inspected_and_imported() -> void:
	var dialog := await _dialog()
	await get_tree().process_frame
	assert_int(_calls_of("catalogue.bundled_packs").size()).is_equal(1)
	var bundled := dialog.bundled_button()
	assert_object(bundled.get_parent()).is_same(dialog.path_edit().get_parent())
	assert_int(bundled.get_index()).is_equal(dialog.path_edit().get_parent().get_node("Choose").get_index() + 1)
	assert_bool(bundled.disabled).is_false()
	var popup := bundled.get_popup()
	assert_int(popup.item_count).is_equal(1)
	assert_str(popup.get_item_text(0)).is_equal("CZ heavy rail (cz_rail)")
	assert_str(popup.get_item_tooltip(0)).is_equal("A bundled pack.")
	popup.id_pressed.emit(popup.get_item_id(0))
	for i in 3:
		await get_tree().process_frame
	assert_array(_calls_of("catalogue.inspect_pack")).contains([{"path": BUNDLED_PATH}])
	assert_str(dialog.full_path()).is_equal(BUNDLED_PATH)
	await dialog.import_pack()
	assert_str(String(_calls_of("catalogue.import_pack")[0]["path"])).is_equal(BUNDLED_PATH)


func test_with_no_bundled_pack_the_menu_is_off() -> void:
	_refusals["catalogue.bundled_packs"] = _err("E_NO_SESSION", "hello first", "", {})
	var dialog := await _dialog()
	await get_tree().process_frame
	assert_bool(dialog.bundled_button().disabled).is_true()
	assert_int(dialog.bundled_button().get_popup().item_count).is_equal(0)
	assert_str(PackImportDialog.bundled_label({"name": "x", "title": "x"})).is_equal("x")

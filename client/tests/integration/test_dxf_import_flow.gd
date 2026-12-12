extends GdUnitTestSuite
## The DXF import flow in the dialog (T-183, Part C): a DXF file is inspected, its settings show the DXF options and not the linear
## unit, and the choices made there go out with the import request. The backend is a fake that answers from a queue, as in
## `unit/test_import_dialog.gd`; the live half of the import is `integration/test_import_dialog_live.gd`.

const _FILE_DXF := "/tmp/coypu_test/base_map.dxf"


class FakeBackend extends RefCounted:
	var calls: Array = []
	var replies: Dictionary = {}

	func reply(method: String, envelopes: Array) -> void:
		replies[method] = envelopes

	func request(method: String, params: Dictionary) -> IpcEnvelope:
		calls.append({"method": method, "params": params.duplicate(true)})
		var queue: Array = replies.get(method, [])
		if queue.is_empty():
			var missing := IpcEnvelope.new()
			missing.type = "err"
			missing.error = {"code": "E_INTERNAL", "message": "no fake reply for %s" % method}
			return missing
		if queue.size() == 1:
			return queue[0] as IpcEnvelope
		return queue.pop_front() as IpcEnvelope

	func record_delay(_seconds: float) -> void:
		pass

	func params_of(method: String) -> Array:
		var found: Array = []
		for call: Dictionary in calls:
			if call["method"] == method:
				found.append(call["params"])
		return found


static func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	return envelope


static func _backend() -> FakeBackend:
	var backend := FakeBackend.new()
	backend.reply("import.formats", [_res({
		"readers": [{"format_id": "dxf", "kinds": ["basemap", "terrain"], "suffixes": [".dxf"]}],
		"providers": [],
	})])
	backend.reply("crs.search", [_res({"results": [
		{"code": "EPSG:5514", "name": "S-JTSK / Krovak East North", "kind": "projected", "area": null, "deprecated": false},
	]})])
	var missing := IpcEnvelope.new()
	missing.type = "err"
	missing.error = {"code": "E_NOT_FOUND", "message": "no such source"}
	backend.reply("source.get", [missing])
	backend.reply("import.inspect", [_res({
		"format_id": "dxf", "kind": "basemap", "declared_crs": null, "extent": [0.0, 0.0, 100.0, 100.0],
		"counts": {"entities": 3, "layers": 1, "blocks": 0, "skipped": 0}, "suggested_settings": {}, "licence_hint": null,
		"warnings": [],
	})])
	backend.reply("import.run", [_res({"source_id": "s1", "added": 3, "changed": 0, "unchanged": 0, "removed": 0})])
	return backend


func before_test() -> void:
	Session.set_project_info({"project_id": "p-test", "crs": "EPSG:5514"})


func after_test() -> void:
	Session.set_project_info({})


func _dialog(backend: FakeBackend) -> ImportDialog:
	var dialog := ImportDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.requester = backend.request
	dialog.wait = backend.record_delay
	return dialog


func _to_settings(dialog: ImportDialog) -> void:
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_DXF]))
	await dialog.go_next()


func test_a_dxf_file_shows_its_options_and_hides_the_linear_unit() -> void:
	var backend := _backend()
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	var box := dialog.find_child("DxfOptions", true, false) as Control
	assert_str(String(dialog.get("_format_id"))).is_equal("dxf")
	assert_bool(box.visible).is_true()
	var linear := dialog.find_child("Linearunit", true, false) as Control
	assert_bool(linear.visible).is_false()


func test_the_height_and_label_choices_go_out_with_the_import() -> void:
	var backend := _backend()
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	var heights := dialog.find_child("HeightMode", true, false) as OptionButton
	var flat_row := dialog.find_child("Flatheight", true, false) as Control
	assert_bool(flat_row.visible).is_false()
	heights.select(3)
	heights.item_selected.emit(3)
	assert_bool(flat_row.visible).is_true()
	var label := dialog.find_child("LabelAttribute", true, false) as LineEdit
	label.text = "NAME"
	label.text_changed.emit("NAME")
	await dialog._run_import()
	var params: Dictionary = backend.params_of("import.run")[0]
	var settings: Dictionary = params["settings"]
	assert_str(String(settings["height_mode"])).is_equal("flat")
	assert_str(String(settings["label_attribute"])).is_equal("NAME")


func test_a_blank_label_attribute_is_sent_as_none() -> void:
	var backend := _backend()
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	var label := dialog.find_child("LabelAttribute", true, false) as LineEdit
	label.text = "   "
	label.text_changed.emit("   ")
	await dialog._run_import()
	var settings: Dictionary = backend.params_of("import.run")[0]["settings"]
	assert_bool(settings.get("label_attribute") == null).is_true()

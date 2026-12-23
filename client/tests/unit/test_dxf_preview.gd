extends GdUnitTestSuite
## An attached drawing before and after its import (T-283, contract 1): the preview's picture, colours, counts and ticks, the sentence on
## its place, a reading that follows the settings, and [DxfFiles]: the word of a changed and a missing file, and the refresh that imports
## the source again with its own settings.

const _PATH := "/projects/site.dxf"

var _sent: Array[Dictionary] = []
var _replies := {}


func before_test() -> void:
	_sent.clear()
	_replies = {"dxf.preview": _preview_reply()}


func after_test() -> void:
	Session.set_source_request_override(Callable())
	Session._drop_project_caches()


func _envelope(type: String, result: Variant, blobs := {}, error := {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = error
	return envelope


func _preview_reply(distance: Variant = 0.0) -> IpcEnvelope:
	return _envelope("res", {
		"unit": "metres", "extent": [-743100.0, -1043200.0, -743000.0, -1043150.0], "origin": [-743050.0, -1043175.0], "lines": 5, "lines_drawn": 2,
		"distance_m": distance, "height_from_file": false,
		"layers": [
			{"name": "PLAN", "colour": [255, 0, 0], "entities": 4, "lines": 4, "points": 0, "texts": 0},
			{"name": "NOTES", "colour": [0, 0, 255], "entities": 1200, "lines": 1, "points": 0, "texts": 1199},
		],
	}, {
		"xy": PackedFloat32Array([-50, -25, 50, 25, 0, 0, 10, 0, 10, 5]), "counts": PackedInt32Array([2, 3]), "layer": PackedInt32Array([0, 1]),
		"design_xy": PackedFloat32Array([-50, 100, 50, 100]), "design_counts": PackedInt32Array([2]),
	})


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	return _replies.get(method, _envelope("err", {}, {}, {"code": "E_BAD_PARAMS", "message": "no reply for %s" % method}))


func _preview() -> DxfPreview:
	var preview := DxfPreview.new()
	preview.requester = _stub
	add_child(preview)
	auto_free(preview)
	return preview


func test_the_picture_holds_the_lines_by_layer_and_its_extent() -> void:
	var preview := _preview()
	await preview.show_file(_PATH, {"horizontal_crs": "EPSG:5514", "coordinate_order": "auto", "drawing_unit_m": null, "layers": null})
	assert_dict(_sent[0]["params"]).is_equal({"path": _PATH, "horizontal_crs": "EPSG:5514", "coordinate_order": "auto", "drawing_unit_m": null, "placement": null})
	var picture := preview.picture()
	assert_int(picture.lines.size()).is_equal(2)
	assert_vector(picture.lines[1][2]).is_equal(Vector2(10, 5))
	assert_int(picture.layer_of[1]).is_equal(1)
	assert_object(picture.colours[0]).is_equal(Color8(255, 0, 0))
	assert_vector(picture.extent.position).is_equal(Vector2(-50, -25))
	assert_vector(picture.extent.size).is_equal(Vector2(100, 50))
	picture.size = Vector2(320, 220)
	var to_px := picture.to_pixels()
	# North is up, and one factor serves both axes.
	assert_vector(to_px * Vector2(0, 0)).is_equal_approx(Vector2(160, 110), Vector2.ONE * 0.01)
	assert_vector(to_px * Vector2(50, 25)).is_equal_approx(Vector2(310, 35), Vector2.ONE * 0.01)


func test_a_drawing_near_the_designs_widens_the_picture_to_them() -> void:
	_replies["dxf.preview"] = _preview_reply(75.0)
	var preview := _preview()
	await preview.show_file(_PATH, {})
	assert_vector(preview.picture().extent.end).is_equal(Vector2(50, 100))
	_replies["dxf.preview"] = _preview_reply(90000.0)
	await preview.read()
	assert_vector(preview.picture().extent.end).is_equal(Vector2(50, 25))


func test_the_layers_have_counts_and_their_ticks_choose_what_is_loaded() -> void:
	var preview := _preview()
	var told: Array = []
	preview.layers_changed.connect(func(names: Variant) -> void: told.append(names))
	await preview.show_file(_PATH, {"layers": ["PLAN"]})
	var checks := preview.layer_checks()
	assert_str(checks[1].text).is_equal("NOTES (1 200)")
	assert_bool(checks[0].button_pressed).is_true()
	assert_bool(checks[1].button_pressed).is_false()
	assert_bool(preview.picture().hidden_layers.has(1)).is_true()
	assert_array(preview.ticked()).is_equal(["PLAN"])
	preview.tick_all(true)
	assert_object(preview.ticked()).is_null()
	assert_bool(preview.picture().hidden_layers.is_empty()).is_true()
	preview.tick_all(false)
	assert_array(told).is_equal([null, []])


func test_a_changed_setting_reads_again_and_keeps_the_ticks() -> void:
	var preview := _preview()
	await preview.show_file(_PATH, {"horizontal_crs": "EPSG:5514"})
	preview.layer_checks()[1].button_pressed = false
	preview.follow({"horizontal_crs": "EPSG:5514"})
	await get_tree().create_timer(DxfPreview.RELOAD_DELAY_SEC + 0.2).timeout
	assert_int(_sent.size()).is_equal(1)
	preview.follow({"horizontal_crs": "EPSG:5514", "coordinate_order": "NE", "drawing_unit_m": 0.001})
	await preview.shown
	assert_int(_sent.size()).is_equal(2)
	assert_str(String((_sent[1]["params"] as Dictionary)["coordinate_order"])).is_equal("NE")
	assert_bool(preview.layer_checks()[1].button_pressed).is_false()


func test_a_refused_file_shows_the_backends_sentence() -> void:
	_replies["dxf.preview"] = _envelope("err", {}, {}, {"code": "E_FORMAT", "message": "The file is cut off."})
	var preview := _preview()
	await preview.show_file(_PATH, {})
	assert_str(preview.error_text()).is_equal("The file is cut off.")


func test_the_sentence_says_where_the_drawing_lies() -> void:
	assert_str(DxfPreview.place_text(_preview_reply(0.0).result)).contains("over the project's alignments")
	assert_str(DxfPreview.place_text(_preview_reply(1260.0).result)).contains("1.3 km from")
	assert_str(DxfPreview.place_text(_preview_reply(null).result)).contains("no alignment")
	assert_str(DxfPreview.place_text(_preview_reply(0.0).result)).contains("the 2 longest lines")


func test_a_reimport_keeps_what_only_a_drawing_has() -> void:
	var stored := {"horizontal_crs": "EPSG:5514", "layers": ["PLAN"], "placement": [1.0, 0.0, 5.0, -3.0], "drawing_unit_m": 0.001, "height_mode": null}
	assert_dict(ImportDialog.drawing_settings(stored)).is_equal({"layers": ["PLAN"], "placement": [1.0, 0.0, 5.0, -3.0], "drawing_unit_m": 0.001})


## The project's sources, as `source.list` answers them.
func _project_sources(sources: Array) -> void:
	Session.set_source_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope: return _envelope("res", {"sources": sources}))
	await Session.fetch_sources()


func _files() -> DxfFiles:
	var files := DxfFiles.new()
	files.requester = _stub
	add_child(files)
	auto_free(files)
	return files


func test_a_changed_and_a_missing_file_are_told_and_a_project_without_dxf_asks_nothing() -> void:
	var files := _files()
	await files.check()
	assert_int(_sent.size()).is_equal(0)
	_replies["dxf.files"] = _envelope("res", {"files": [
		{"source_id": "s-1", "path": "/a.dxf", "state": "same"}, {"source_id": "s-1", "path": "/b.dxf", "state": "changed"},
		{"source_id": "s-2", "path": "/c.dxf", "state": "missing"}, {"source_id": "s-3", "path": "c.dxf", "state": "unknown"},
	]})
	await _project_sources([{"id": "s-1", "kind": "basemap", "format_id": "dxf", "name": "Site"}])
	for frame in 6:
		await get_tree().process_frame
	assert_str(files.state("s-1")).is_equal(DxfFiles.CHANGED)
	assert_str(DxfFiles.word(files.state("s-1"))).is_equal("changed on disk")
	assert_bool(files.can_refresh("s-1")).is_true()
	assert_str(files.state("s-2")).is_equal(DxfFiles.MISSING)
	assert_bool(files.can_refresh("s-2")).is_false()
	assert_str(DxfFiles.word(files.state("s-3"))).is_empty()
	assert_bool(files.can_refresh("s-3")).is_false()


## F416: a project opened again knows the drawing's name only; the path kept in the user's settings gives the state and the refresh.
func test_a_project_opened_again_finds_its_drawing_where_it_was() -> void:
	var project := Session.project_id()
	Session._project_id = "p-416"
	var path := ProjectSettings.globalize_path("user://f416.dxf")
	var write := func(text: String) -> void: FileAccess.open(path, FileAccess.WRITE).store_string(text)
	write.call("drawing")
	var sha := FileAccess.get_sha256(path)
	var detail := {"id": "s-1", "kind": "basemap", "name": "Site", "format_id": "dxf",
		"origin": {"type": "file", "paths": ["f416.dxf"], "sha256": [sha]}, "settings": {}}
	Session.set_source_request_override(func(method: String, _params: Dictionary) -> IpcEnvelope:
		return _envelope("res", detail if method == "source.get" else {"sources": [{"id": "s-1", "kind": "basemap", "format_id": "dxf", "name": "Site"}]}))
	await Session.fetch_sources()
	var settings := UserSettings.new()
	var files := _files()
	files.use_settings(settings)
	_replies["dxf.files"] = _envelope("res", {"files": [{"source_id": "s-1", "path": path, "state": "same"}]})
	await files.check()
	assert_array(Array(settings.drawing_paths("p-416", "s-1"))).is_equal([path])
	_replies["dxf.files"] = _envelope("res", {"files": [{"source_id": "s-1", "path": "f416.dxf", "state": "unknown"}]})
	await files.check()
	assert_str(files.state("s-1")).is_equal(DxfFiles.SAME)
	assert_bool(files.can_refresh("s-1")).is_true()
	write.call("drawing, changed")
	await files.check()
	assert_str(files.state("s-1")).is_equal(DxfFiles.CHANGED)
	_replies["import.run"] = _envelope("err", {}, {}, {"code": "E_FORMAT", "message": "The file is cut off."})
	await files.refresh("s-1")
	assert_array((_sent[-1]["params"] as Dictionary)["paths"]).is_equal([path])
	DirAccess.remove_absolute(path)
	await files.check()
	assert_str(files.state("s-1")).is_equal(DxfFiles.MISSING)
	# Another computer keeps no path, and a kept path of another file does not count.
	files.use_settings(UserSettings.new())
	await files.check()
	assert_str(files.state("s-1")).is_equal(DxfFiles.UNKNOWN)
	assert_array(Array(DxfFiles.kept_paths(["a.dxf"], ["/x/b.dxf"]))).is_empty()
	Session._project_id = project


func test_a_refresh_imports_the_source_again_with_its_own_settings() -> void:
	var detail := {
		"id": "s-1", "kind": "basemap", "name": "Site", "format_id": "dxf", "origin": {"type": "file", "paths": [_PATH], "sha256": ["00"]},
		"settings": {"horizontal_crs": "EPSG:5514", "layers": ["PLAN"]},
	}
	Session.set_source_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope: return _envelope("res", detail))
	_replies["import.run"] = _envelope("err", {}, {}, {"code": "E_FORMAT", "message": "The file is cut off."})
	var files := _files()
	assert_bool(await files.refresh("s-1")).is_false()
	assert_dict(_sent[0]["params"]).is_equal({
		"paths": [_PATH], "kind": "basemap", "format_id": "dxf", "settings": {"horizontal_crs": "EPSG:5514", "layers": ["PLAN"]}, "name": "Site",
		"reimport_of": "s-1",
	})
	assert_dict(DxfFiles.refresh_params("s-1", {"origin": {"type": "provider", "provider_id": "x"}})).is_empty()


func test_a_move_goes_with_the_sources_other_settings() -> void:
	var detail := {
		"id": "s-1", "kind": "basemap", "name": "Site", "format_id": "dxf", "origin": {"type": "file", "paths": [_PATH], "sha256": ["00"]},
		"settings": {"horizontal_crs": "EPSG:5514", "placement": null},
	}
	Session.set_source_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope: return _envelope("res", detail))
	var files := _files()
	await files.refresh("s-1", {"placement": [1.0, 0.0, 5.0, -3.0]})
	assert_dict((_sent[0]["params"] as Dictionary)["settings"]).is_equal({"horizontal_crs": "EPSG:5514", "placement": [1.0, 0.0, 5.0, -3.0]})


func test_a_drawings_row_has_its_own_menu_items_and_says_that_its_file_changed() -> void:
	var source := {"id": "s-1", "kind": "basemap", "format_id": "dxf", "name": "Site", "available": true, "shown": true}
	await _project_sources([source])
	_replies["dxf.files"] = _envelope("res", {"files": [{"source_id": "s-1", "path": _PATH, "state": "changed"}]})
	var panel := LayersPanel.new()
	panel.dxf_files().requester = _stub
	add_child(panel)
	auto_free(panel)
	await panel.dxf_files().check()
	assert_str(panel._source_tooltip(source)).contains("The file changed on disk")
	var asked: Array = []
	panel.move_drawing_requested.connect(func(id: String) -> void: asked.append(["move", id]))
	panel.line_design_requested.connect(func(id: String) -> void: asked.append(["line", id]))
	panel._menu_source_id = "s-1"
	panel._fill_menu(source, {"id": "s-1"}, {})
	for id: int in [LayersPanel.REFRESH_ID, LayersPanel.LINE_DESIGN_ID, LayersPanel.MOVE_ID]:
		assert_int(panel._menu.get_item_index(id)).is_greater_equal(0)
		assert_bool(panel._menu.is_item_disabled(panel._menu.get_item_index(id))).is_false()
	panel._on_menu_id_pressed(LayersPanel.MOVE_ID)
	panel._on_menu_id_pressed(LayersPanel.LINE_DESIGN_ID)
	assert_array(asked).is_equal([["move", "s-1"], ["line", "s-1"]])
	panel._fill_menu({"id": "t-1", "kind": "terrain", "format_id": "geotiff"}, {"id": "t-1"}, {})
	assert_int(panel._menu.get_item_index(LayersPanel.REFRESH_ID)).is_equal(-1)

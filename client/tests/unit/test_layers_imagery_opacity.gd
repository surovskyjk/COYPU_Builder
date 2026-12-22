extends GdUnitTestSuite
## The Layers panel's imagery opacity (T-259, contract 5): the selected imagery source's slider shows its stored opacity (an overlay's 80 %
## default with the summary), and a slider that rests sends one `source.update` with `opacity`. The backend is a mock behind the Session's
## seams: its imagery revision is a function of every source's opacity, as the server's imagery fingerprint is, so the terrain field's drape
## lists a new imagery revision after the slider moves and asks for its imagery again. No backend runs.

const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _WAIT_FRAMES := 300

var _requests: Array = []
## The mock backend's sources, by id: what `source.list` lists and `source.update` changes.
var _sources: Dictionary = {}
var _imagery_listings := 0
var _field: TerrainField = null
## The Backend autoload's state before a test that lets the terrain field list: the field lists only from a READY backend, and every
## request it sends goes through the Session's seams, so no backend is started. Restored, without a signal, after the test.
var _backend_state: Variant = null


func before_test() -> void:
	_requests = []
	_imagery_listings = 0
	_sources = {
		"i-ortho": _source("i-ortho", "Synthetic orthophoto", null, false),
		"i-cadastre": _source("i-cadastre", "ČÚZK cadastral map", 0.8, true),
		"t-ground": {"id": "t-ground", "kind": "terrain", "name": "Synthetic ground", "format_id": "test", "object_count": 0,
			"imported_at": "", "attribution": "", "licence": "", "surface_model": false, "available": true, "shown": true,
			"resolution_m": 2.0, "read_only": [], "opacity": null, "overlay": false},
	}
	Session.set_source_request_override(_source_seam)
	Session.set_terrain_request_override(_terrain_seam)
	Session.layers().define("terrain", "Terrain")
	Session.layers().define("imagery", "Imagery")


func after_test() -> void:
	if _backend_state != null:
		Backend.set("_state", _backend_state)
		_backend_state = null
	if is_instance_valid(_field):
		_field.queue_free()
	_field = null
	Session.selection().clear()
	_sources = {}
	Session.fetch_sources()
	Session.set_source_request_override(Callable())
	Session.set_terrain_request_override(Callable())
	Session.set_data_sources([] as Array[Dictionary])


static func _source(source_id: String, source_name: String, opacity: Variant, overlay: bool) -> Dictionary:
	return {
		"id": source_id, "kind": "imagery", "name": source_name, "format_id": "test", "object_count": 1,
		"imported_at": "", "attribution": "", "licence": "", "surface_model": false, "available": true, "shown": true,
		"resolution_m": null, "read_only": [], "opacity": opacity, "overlay": overlay,
	}


static func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _listed() -> Array:
	var listed := []
	for source_id: String in ["t-ground", "i-cadastre", "i-ortho"]:
		if _sources.has(source_id):
			listed.append(_sources[source_id])
	return listed


func _source_seam(method: String, params: Dictionary) -> IpcEnvelope:
	_requests.append({"method": method, "params": params.duplicate(true)})
	match method:
		"source.list":
			return _res({"sources": _listed()})
		"source.update":
			var source: Dictionary = (_sources[String(params["source_id"])] as Dictionary).duplicate(true)
			if params.has("opacity"):
				source["opacity"] = float(params["opacity"])
			_sources[String(params["source_id"])] = source
			return _res(source)
	return null


## The imagery revision of the mock: one number for every source's opacity, so a changed opacity is a new revision.
func _imagery_revision() -> int:
	var revision := 1
	for source_id: String in ["i-ortho", "i-cadastre"]:
		var opacity: Variant = (_sources.get(source_id, {}) as Dictionary).get("opacity")
		revision = revision * 101 + (100 if opacity == null else roundi(float(opacity) * 100.0))
	return revision


func _terrain_seam(method: String, params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	match method:
		"terrain.tiles":
			return _res({"revision": 1, "tiles": [], "source_ids": ["t-ground"]})
		"source.list":
			return _res({"sources": _listed()})
		"imagery.tiles":
			if int(params["level"]) == TerrainLod.MAX_LEVEL:
				_imagery_listings += 1
			return _res({"revision": _imagery_revision(), "terrain_revision": 1, "tiles": [], "attributions": {}, "notices": {},
				"warnings": []})
	var refused := IpcEnvelope.new()
	refused.type = "err"
	refused.error = {"code": "E_NOT_FOUND", "message": "no such request in this test"}
	return refused


func _panel() -> LayersPanel:
	var host := Control.new()
	host.theme = load(_THEME) as Theme
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(300.0, 480.0)
	add_child(host)
	auto_free(host)
	var panel := LayersPanel.new()
	host.add_child(panel)
	panel.position = Vector2.ZERO
	panel.size = host.size
	panel.imagery_opacity_delay_s = 0.05
	return panel


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _updates() -> Array:
	return _requests.filter(func(call: Dictionary) -> bool: return call["method"] == "source.update")


func _wait_until(condition: Callable) -> bool:
	for _frame in _WAIT_FRAMES:
		if condition.call():
			return true
		await get_tree().process_frame
	return bool(condition.call())


func test_the_slider_shows_the_selected_imagery_sources_opacity_and_hides_for_other_rows() -> void:
	Session.fetch_sources()
	var panel := _panel()
	await _settle()
	assert_bool(panel.imagery_opacity_slider().is_visible_in_tree()).is_false()
	panel.select_row(panel.row(LayersPanel.ROW_SOURCE, "i-cadastre"))
	await _settle()
	assert_bool(panel.imagery_opacity_slider().is_visible_in_tree()).is_true()
	assert_str(panel.imagery_opacity_source()).is_equal("i-cadastre")
	assert_float(panel.imagery_opacity_slider().value).is_equal(80.0)
	assert_str((panel.find_child("ImageryOpacityValue", true, false) as Label).text).is_equal("80 %")
	panel.select_row(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"))
	await _settle()
	assert_float(panel.imagery_opacity_slider().value).is_equal(100.0)
	panel.select_row(panel.row(LayersPanel.ROW_SOURCE, "t-ground"))
	await _settle()
	assert_bool(panel.imagery_opacity_slider().is_visible_in_tree()).is_false()
	assert_str(panel.imagery_opacity_source()).is_equal("")
	assert_int(_updates().size()).is_equal(0)


func test_a_slider_that_rests_sends_one_update_with_the_last_value() -> void:
	Session.fetch_sources()
	var panel := _panel()
	await _settle()
	panel.select_row(panel.row(LayersPanel.ROW_SOURCE, "i-cadastre"))
	await _settle()
	for percent: float in [70.0, 55.0, 40.0]:
		panel.imagery_opacity_slider().value = percent
	assert_int(_updates().size()).is_equal(0)
	assert_bool(await _wait_until(func() -> bool: return _updates().size() > 0)).is_true()
	await _settle()
	assert_int(_updates().size()).is_equal(1)
	var params: Dictionary = _updates()[0]["params"]
	assert_str(String(params["source_id"])).is_equal("i-cadastre")
	assert_float(float(params["opacity"])).is_equal_approx(0.4, 1e-9)
	assert_array(params.keys()).contains_exactly_in_any_order(["source_id", "opacity"])
	# The summary the backend answered is the one the panel shows: the slider stays where it was left.
	assert_float(float(Session.sources().filter(func(s: Dictionary) -> bool: return s["id"] == "i-cadastre")[0]["opacity"])).is_equal_approx(0.4, 1e-9)
	assert_float(panel.imagery_opacity_slider().value).is_equal(40.0)


func test_a_value_the_source_already_has_sends_nothing() -> void:
	Session.fetch_sources()
	var panel := _panel()
	await _settle()
	panel.select_row(panel.row(LayersPanel.ROW_SOURCE, "i-cadastre"))
	await _settle()
	panel.imagery_opacity_slider().value = 60.0
	panel.imagery_opacity_slider().value = 80.0
	await get_tree().create_timer(0.3).timeout
	await _settle()
	assert_int(_updates().size()).is_equal(0)


func test_the_opacity_slider_changes_the_drape_through_the_mock_backend() -> void:
	Session.fetch_sources()
	Session.layers().set_visible(TerrainField.IMAGERY_LAYER_ID, true)
	_backend_state = Backend.get("_state")
	Backend.set("_state", Backend.State.READY)
	_field = TerrainField.new()
	get_tree().root.add_child(_field)
	var panel := _panel()
	panel.bind_terrain_field(_field)
	var before := _imagery_revision()
	assert_bool(await _wait_until(func() -> bool: return _field.imagery_revision() == before)).is_true()
	var listings := _imagery_listings
	panel.select_row(panel.row(LayersPanel.ROW_SOURCE, "i-cadastre"))
	await _settle()
	panel.imagery_opacity_slider().value = 25.0
	assert_bool(await _wait_until(func() -> bool: return _updates().size() == 1)).is_true()
	var after := _imagery_revision()
	assert_int(after).is_not_equal(before)
	# The update re-lists the drape: the field asks for the imagery again and drapes the revision of the new opacity.
	assert_bool(await _wait_until(func() -> bool: return _field.imagery_revision() == after)).is_true()
	assert_int(_imagery_listings).is_greater(listings)
	panel.bind_terrain_field(null)

extends GdUnitTestSuite
## The Layers panel's base maps (T-183, Part C): a base-map source has one child row per DXF layer, with its eye and its DXF colour, and
## an eye on a layer sends `source.update` with the source's `hidden_layers` as they then stand. The panel runs against a scripted
## source seam ([method Session.set_source_request_override]), as the Layers panel tests do; no backend runs.

const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"

var _requests: Array = []
var _replies: Dictionary = {}


func before_test() -> void:
	_requests = []
	_replies = {}
	Session.set_source_request_override(_seam)
	Session.layers().define("basemap", "Base map")


func after_test() -> void:
	Session.set_source_request_override(Callable())
	Session.set_data_sources([] as Array[Dictionary])
	Session.layers().undefine("basemap")
	Session._drop_project_caches()  # the base map would stay in the project for the suites after this one


static func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	return envelope


static func _basemap(hidden: Array) -> Dictionary:
	return {
		"id": "b1", "kind": "basemap", "name": "Street grid", "format_id": "dxf", "object_count": 3,
		"imported_at": "", "attribution": "", "licence": "", "surface_model": false, "available": true,
		"shown": true, "resolution_m": null, "read_only": [], "hidden_layers": hidden,
		"layers": [
			{"name": "ROADS", "colour": [255, 0, 0], "count": 2, "hidden": "ROADS" in hidden},
			{"name": "NAMES", "colour": [0, 0, 255], "count": 1, "hidden": "NAMES" in hidden},
		],
	}


func _seam(method: String, params: Dictionary) -> IpcEnvelope:
	_requests.append({"method": method, "params": params.duplicate(true)})
	return _replies.get(method) as IpcEnvelope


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
	return panel


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _children_of(item: TreeItem) -> Array[TreeItem]:
	var found: Array[TreeItem] = []
	var child := item.get_first_child()
	while child != null:
		found.append(child)
		child = child.get_next()
	return found


func test_a_base_map_source_has_one_row_per_dxf_layer_and_its_hidden_layer_is_dimmed() -> void:
	_replies["source.list"] = _res({"sources": [_basemap(["NAMES"])]})
	Session.fetch_sources()
	var panel := _panel()
	await _settle()
	var source_row := panel.row(LayersPanel.ROW_SOURCE, "b1")
	assert_object(source_row).is_not_null()
	var layers := _children_of(source_row)
	assert_int(layers.size()).is_equal(2)
	assert_str(String(layers[0].get_text(0))).starts_with("ROADS")
	assert_str(String(layers[1].get_text(0))).starts_with("NAMES")
	assert_bool(layers[0].get_metadata(0)["kind"] == LayersPanel.ROW_BASEMAP_LAYER).is_true()


func test_the_eye_of_a_layer_sends_the_hidden_layers_with_it_added() -> void:
	_replies["source.list"] = _res({"sources": [_basemap(["NAMES"])]})
	_replies["source.update"] = _res(_basemap(["NAMES", "ROADS"]))
	Session.fetch_sources()
	var panel := _panel()
	await _settle()
	var layers := _children_of(panel.row(LayersPanel.ROW_SOURCE, "b1"))
	await panel.press_eye(layers[0])
	var updates: Array = _requests.filter(func(call: Dictionary) -> bool: return call["method"] == "source.update")
	assert_int(updates.size()).is_equal(1)
	assert_array((updates[0]["params"] as Dictionary)["hidden_layers"]).is_equal(["NAMES", "ROADS"])


func test_the_base_map_group_is_drawn_only_while_a_base_map_is_in_the_project() -> void:
	_replies["source.list"] = _res({"sources": []})
	Session.fetch_sources()
	var panel := _panel()
	await _settle()
	assert_object(panel.row(LayersPanel.ROW_LAYER, "basemap")).is_null()
	_replies["source.list"] = _res({"sources": [_basemap([])]})
	Session.fetch_sources()
	await _settle()
	assert_object(panel.row(LayersPanel.ROW_LAYER, "basemap")).is_not_null()


func test_a_layer_row_shows_a_twelve_pixel_swatch_and_names_in_the_theme_text_colour() -> void:
	_replies["source.list"] = _res({"sources": [_basemap(["NAMES"])]})
	Session.fetch_sources()
	var panel := _panel()
	await _settle()
	var layers := _children_of(panel.row(LayersPanel.ROW_SOURCE, "b1"))
	var roads: TreeItem = layers[0]
	var icon := roads.get_icon(0)
	assert_object(icon).is_not_null()
	assert_int(icon.get_width()).is_equal(LayersPanel.SWATCH_PX)
	assert_int(icon.get_height()).is_equal(LayersPanel.SWATCH_PX)
	var image := icon.get_image()
	assert_bool(image.get_pixel(LayersPanel.SWATCH_PX / 2, LayersPanel.SWATCH_PX / 2).is_equal_approx(Color(1, 0, 0, 1))).is_true()
	assert_bool(roads.get_custom_color(0).is_equal_approx(Color(1, 0, 0, 1))).is_false()
	assert_bool(layers[1].get_custom_color(0).is_equal_approx(Color(0, 0, 1, 1))).is_false()

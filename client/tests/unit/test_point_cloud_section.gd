extends GdUnitTestSuite
## The scan over the cross-section and under the measure tool (T-314): the points asked for are those of the section shown, within the chosen
## distance and without the hidden classes; the overlay draws them where the view draws the same offset and height; one request is in
## flight at a time; and the measure tool takes a scan's point with its own coordinates and does not snap it further.

const _DESIGN := "design-x"

var _asked: Array[Dictionary] = []
var _hold := false
var _clouds: Array = []


func before_test() -> void:
	_asked = []
	_hold = false
	_clouds = [_cloud(2)]


static func _cloud(code: int) -> Dictionary:
	return {
		"id": "cloud", "source_id": "s", "name": "Platform", "key": "k", "points": 10, "classes": [{"code": code, "points": 10}],
		"colour": false, "intensity": [10.0, 200.0], "height": [99.0, 105.0], "bounds": [0, 0, 0, 1, 1, 1], "shown": true, "ready": true,
	}


func _field_request(method: String, _params: Dictionary, _timeout: float) -> IpcEnvelope:
	await get_tree().process_frame
	if method == "pointcloud.list":
		return ChecksFakes.envelope("res", {"clouds": _clouds})
	return ChecksFakes.envelope("err", {}, {"code": "E_NOT_FOUND", "message": ""})


func _section_request(_method: String, params: Dictionary, _timeout: float) -> IpcEnvelope:
	_asked.append(params)
	await get_tree().process_frame
	while _hold:
		await get_tree().process_frame
	var reply := ChecksFakes.envelope("res", {"station": params["station"], "datum": 100.0, "count": 2, "found": 2, "pending": 0})
	reply.blobs = {
		"points": PackedVector3Array([Vector3(0.75, 0.0, 0.1), Vector3(-0.75, 0.05, -0.1)]),
		"colour": PackedByteArray([1, 2, 3, 10, 1, 2, 3, 10]), "intensity": PackedByteArray([1, 0, 0, 0, 1, 0, 0, 0]),
	}
	return reply


func _overlay() -> PointCloudSection:
	var view: CrossSectionView = auto_free(CrossSectionView.new())
	view.size = Vector2(500.0, 300.0)
	add_child(view)
	view.set_request(func(_method: String, params: Dictionary) -> IpcEnvelope:
		await get_tree().process_frame
		return ChecksFakes.envelope("res", load("res://tests/unit/test_cross_section_view.gd").section_at(float(params["station"]))))
	var field: PointCloudField = auto_free(PointCloudField.new())
	field.set_request(_field_request)
	add_child(field)
	var overlay := PointCloudSection.new()
	overlay.set_request(_section_request)
	overlay.setup(view, field)
	view.show_design(_DESIGN, true, 2.0)
	return overlay


func _frames(count: int) -> void:
	for frame in count:
		await get_tree().process_frame


func test_the_points_of_the_section_shown_are_asked_for_and_drawn_at_its_scale() -> void:
	var overlay := _overlay()
	await _frames(20)
	assert_bool(overlay.controls().visible).is_true()
	overlay._view.request_station(40.0)
	await _frames(20)
	var last: Dictionary = _asked[_asked.size() - 1]
	assert_str(last["alignment_id"]).is_equal(_DESIGN)
	assert_float(last["station"]).is_equal(40.0)
	assert_float(last["distance_m"]).is_equal(0.25)
	assert_int(overlay.point_count()).is_equal(2)
	# a point of the scan on the left rail's head is drawn where the view draws that rail head
	var rail := overlay._view.to_canvas(0.75, 100.0)
	assert_vector(overlay.placement() * Vector2(0.75, 0.0)).is_equal_approx(rail, Vector2.ONE * 0.01)
	assert_vector(overlay.placement() * Vector2(-0.75, 0.05)).is_equal_approx(overlay._view.to_canvas(-0.75, 100.05), Vector2.ONE * 0.01)
	overlay.distance_choice().select(4)
	overlay.distance_choice().item_selected.emit(4)
	await _frames(5)
	assert_float(_asked[_asked.size() - 1]["distance_m"]).is_equal(1.0)


func test_one_request_is_in_flight_and_the_newest_section_is_asked_for_next() -> void:
	var overlay := _overlay()
	await _frames(20)
	overlay._view.request_station(10.0)
	await _frames(20)
	_hold = true
	var before := _asked.size()
	for station: float in [20.0, 30.0, 40.0]:
		overlay._view.request_station(station)
		await _frames(6)
	assert_int(_asked.size()).is_equal(before + 1)
	assert_int(overlay.point_count()).is_equal(0)  # the points of station 10 are not drawn over another section
	_hold = false
	await _frames(20)
	assert_int(_asked.size()).is_equal(before + 2)
	assert_float(_asked[_asked.size() - 1]["station"]).is_equal(40.0)
	assert_int(overlay.point_count()).is_equal(2)


func test_a_hidden_class_is_left_out_and_the_switch_takes_the_points_away() -> void:
	_clouds = [_cloud(10)]
	var overlay := _overlay()
	await _frames(20)
	overlay._view.request_station(10.0)
	await _frames(20)
	Session.layers().set_visible("pointcloud.10", false)
	await _frames(10)
	assert_array(_asked[_asked.size() - 1]["hidden_classes"]).is_equal([10])
	Session.layers().set_visible("pointcloud.10", true)
	await _frames(10)
	assert_int(overlay.point_count()).is_equal(2)
	overlay.switch().button_pressed = false
	assert_int(overlay.point_count()).is_equal(0)


func test_without_a_cloud_nothing_is_asked_for_and_no_control_shows() -> void:
	_clouds = []
	var overlay := _overlay()
	await _frames(20)
	overlay._view.request_station(10.0)
	await _frames(20)
	assert_bool(overlay.controls().visible).is_false()
	assert_int(_asked.size()).is_equal(0)


# --- the measure tool -----------------------------------------------------------------------------------------------------------------


func test_a_click_measures_the_scans_point_with_its_own_coordinates() -> void:
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(800, 600)
	add_child(viewport)
	var camera := Camera3D.new()
	viewport.add_child(camera)
	camera.global_position = Vector3(0.0, 40.0, 60.0)
	camera.look_at(Vector3.ZERO)
	var editor: MeasureEditor = auto_free(MeasureEditor.new())
	add_child(editor)
	editor.setup(null, viewport, null)
	var point := PackedFloat64Array([-735999.8765, -1035999.4321, 200.1234])
	var there := [true]
	editor.set_point_source(func(_camera: Camera3D, _screen: Vector2) -> PackedFloat64Array:
		await get_tree().process_frame
		return point if there[0] else PackedFloat64Array(), func() -> bool: return true)
	var tool := editor.tool()
	tool.begin(MeasureText.DISTANCE)
	tool.snap_points = true
	await editor._click_point(Vector2(400.0, 300.0), false)
	assert_array(Array(tool._pointer)).is_equal(Array(point))
	assert_bool(tool.next_input()["snap"]).is_false()
	# where the scan has no point the click measures the drawing plane, which may snap
	there[0] = false
	await editor._click_point(Vector2(400.0, 300.0), false)
	assert_bool(tool.next_input()["snap"]).is_true()
	tool.end()


func test_the_measure_panel_offers_the_scans_points_only_with_a_scan() -> void:
	var editor: MeasureEditor = auto_free(MeasureEditor.new())
	add_child(editor)
	var viewport: SubViewport = auto_free(SubViewport.new())
	add_child(viewport)
	editor.setup(null, viewport, null)
	var row: Control = editor.panel().check(&"points").get_parent()
	assert_bool(row.visible).is_false()
	var shown := [true]
	editor.set_point_source(func(_camera: Camera3D, _screen: Vector2) -> PackedFloat64Array: return PackedFloat64Array(), func() -> bool: return shown[0])
	assert_bool(row.visible).is_true()
	editor.panel().check(&"points").button_pressed = true
	assert_bool(editor.tool().snap_points).is_true()
	shown[0] = false
	editor.refresh_points()
	assert_bool(row.visible).is_false()

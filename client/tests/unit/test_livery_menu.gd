extends GdUnitTestSuite
## The Livery menu of the Animate tab (T-310): what it lists, which livery it marks and what a choice asks for; and a train painted again when
## its trainset is read again.

const _ID := "t310_livery"

var _asked: Array = []


func before_test() -> void:
	_asked.clear()


func after_test() -> void:
	(Session.get("_trainsets") as Dictionary).erase(_ID)


func _dto(livery: String) -> Dictionary:
	return {"trainset_id": _ID, "name": "Unit 7", "mode": "road_service", "gauge_mm": 1435.0, "coupling_gap_m": 0.0, "length_m": 12.0, "cars": [{
		"name": "Bus", "length_m": 12.0, "width_m": 2.55, "height_m": 2.7, "floor_height_m": 0.35, "bogie_pivot_distance_m": 5.9, "bogie_wheelbase_m": 0.5,
		"wheel_diameter_m": 0.96, "mesh": null, "color": "#2f6b8f", "look": "bus", "livery": livery}]}


func _keep(livery: String) -> void:
	(Session.get("_trainsets") as Dictionary)[_ID] = _dto(livery)


func _menu(id: String) -> LiveryMenu:
	var menu: LiveryMenu = auto_free(LiveryMenu.new())
	menu.painter = func(trainset_id: String, livery: String) -> bool:
		_asked.append([trainset_id, livery])
		_keep(livery)
		return true
	add_child(menu)
	menu.setup(func() -> String: return id)
	return menu


func test_the_menu_lists_the_usual_livery_and_the_six_and_marks_the_one_worn() -> void:
	_keep("ribbon")
	var menu := _menu(_ID)
	var popup := menu.get_popup()
	assert_int(popup.item_count).is_equal(VehicleLivery.KEYS.size() + 1)
	for i in popup.item_count:
		assert_bool(popup.is_item_checked(i)).append_failure_message(popup.get_item_text(i)).is_equal(i == VehicleLivery.KEYS.find("ribbon") + 1)
	assert_bool(menu.disabled).is_false()


func test_a_choice_paints_the_bound_train_and_the_worn_livery_is_no_change() -> void:
	_keep("")
	var menu := _menu(_ID)
	await menu.choose(0)
	assert_array(_asked).is_empty()
	await menu.choose(VehicleLivery.LINED + 1)
	assert_array(_asked).is_equal([[_ID, "lined"]])
	assert_str(menu.worn()).is_equal("lined")
	await menu.choose(0)
	assert_array(_asked).is_equal([[_ID, "lined"], [_ID, ""]])


func test_without_a_train_the_menu_is_off() -> void:
	var menu := _menu("")
	assert_bool(menu.disabled).is_true()
	await menu.choose(2)
	assert_array(_asked).is_empty()


func test_a_train_in_the_view_is_painted_again_when_its_trainset_is_read_again() -> void:
	var train: TrainsetNode = auto_free(TrainsetNode.build(_dto("")))
	add_child(train)
	var body := train.car(0).body()
	var mesh := body.mesh
	assert_float((body.get_instance_shader_parameter(&"livery") as Vector4).y).is_equal(float(VehicleLivery.HALVES))
	_keep("slats")
	EventBus.trainset_ready.emit("another")
	assert_float((body.get_instance_shader_parameter(&"livery") as Vector4).y).is_equal(float(VehicleLivery.HALVES))
	EventBus.trainset_ready.emit(_ID)
	assert_float((body.get_instance_shader_parameter(&"livery") as Vector4).y).is_equal(float(VehicleLivery.SLATS))
	assert_object(body.mesh).is_same(mesh)
	remove_child(train)

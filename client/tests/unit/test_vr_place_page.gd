extends GdUnitTestSuite
## The page Place of the panel in VR (T-355): the strip along the line, the place chosen on it with the ray, and the ways to the list and the pad.

const _STOPS := [["Neratovice", 6000.0], ["Úžice", 12000.0], ["Kralupy", 18000.0]]

var _ui: XrPanelUi
var _went: Array[float] = []


func before_test() -> void:
	_ui = auto_free(XrPanelUi.new())
	add_child(_ui)
	_went.clear()
	_ui.station_entered.connect(func(station_m: float) -> void: _went.append(station_m))
	_ui.set_line(6000.0, 18000.0, PackedVector2Array([Vector2(6000, 0), Vector2(9000, 1), Vector2(18000, 0)]), _places())
	await get_tree().process_frame
	await get_tree().process_frame


func _places() -> Array[Dictionary]:
	var out: Array[Dictionary] = [{"name": "Start", "station_m": 6000.0}, {"name": "Bridge 1", "station_m": 9000.0}]
	for stop: Array in _STOPS:
		out.append({"name": stop[0], "station_m": stop[1], "stop": true})
	return out


## A press of the ray at column `x` of the strip, or a move with the trigger held.
func _ray(x: float, press := true, move := false) -> void:
	if move:
		var motion := InputEventMouseMotion.new()
		motion.position = Vector2(x, 60.0)
		motion.button_mask = MOUSE_BUTTON_MASK_LEFT if press else 0
		_ui.strip()._gui_input(motion)
		return
	var button := InputEventMouseButton.new()
	button.button_index = MOUSE_BUTTON_LEFT
	button.pressed = press
	button.position = Vector2(x, 60.0)
	_ui.strip()._gui_input(button)


func test_the_ray_chooses_a_place_and_go_here_goes_to_it() -> void:
	assert_bool(_ui.button("GoHere").disabled).is_true()
	var x := _ui.strip().x_of(9000.0)
	_ray(x)
	assert_float(_ui.place_shown()).is_equal_approx(9000.0, 20.0)
	assert_str(_ui.place_texts()[1]).is_equal("Neratovice – Úžice")
	assert_array(_went).is_empty()
	_ray(_ui.strip().x_of(15000.0), true, true)
	assert_float(_ui.place_shown()).is_equal_approx(15000.0, 20.0)
	_ray(x, false)
	_ray(x, false, true)
	assert_float(_ui.place_shown()).is_equal_approx(15000.0, 20.0)
	_ui.button("GoHere").pressed.emit()
	assert_array(_went).has_size(1)
	assert_float(_went[0]).is_equal_approx(15000.0, 20.0)


func test_a_press_near_a_stop_takes_the_stop() -> void:
	_ray(_ui.strip().x_of(12000.0) + XrLineStrip.SNAP_PX - 2.0)
	assert_float(_ui.place_shown()).is_equal(12000.0)
	assert_array(Array(_ui.place_texts())).contains_exactly([Fmt.station(12000.0), "Úžice"])


## The handle stands with the train until the user points, and follows it again after a ride took them there.
func test_the_handle_follows_the_train_until_a_place_is_chosen() -> void:
	_ui.set_train(8000.0, 15.0)
	assert_float(_ui.place_shown()).is_equal(8000.0)
	assert_bool(_ui.button("GoHere").disabled).is_false()
	_ray(_ui.strip().x_of(12000.0))
	_ui.set_train(8100.0, 15.0)
	assert_float(_ui.place_shown()).is_equal(12000.0)
	_ui.set_viewpoint(XrPanelUi.WALK)
	_ui.button("GoHere").pressed.emit()
	assert_float(_ui.place_shown()).is_equal(12000.0)
	_ui.set_viewpoint(XrPanelUi.CAB)
	_ui.button("GoHere").pressed.emit()
	assert_float(_went[-1]).is_equal(12000.0)
	assert_float(_ui.place_shown()).is_equal(8100.0)


func test_without_a_line_there_is_no_strip_and_nothing_to_go_to() -> void:
	_ray(_ui.strip().x_of(12000.0))
	_ui.set_line(0.0, 0.0, PackedVector2Array(), [])
	assert_bool(_ui.strip().visible).is_false()
	assert_bool(_ui.button("GoHere").disabled).is_true()
	assert_str(_ui.place_texts()[0]).contains("–")
	assert_str(_ui.place_texts()[1]).is_equal("No places: load an alignment on the desktop first.")
	assert_str(_ui.button("GoHere").tooltip_text).is_equal(_ui.place_texts()[1])


## The name at the end of the line stands beside its ring, under another one's: a press on a name takes its own stop.
func test_a_press_on_a_name_takes_its_stop() -> void:
	var places := _places()
	places.append({"name": "Chvatěruby", "station_m": 16800.0, "stop": true})
	places[4]["name"] = "Kralupy nad Vltavou"
	_ui.set_line(6000.0, 18000.0, PackedVector2Array(), places)
	for entry: Dictionary in _ui.strip().names():
		var middle := Vector2(float(entry["x"]) + float(entry["width"]) * 0.5, _ui.strip().size.y - 10.0)
		assert_float(_ui.strip().station_at(middle)).override_failure_message(entry["text"]).is_equal(float(entry["station_m"]))
		assert_float(float(entry["at"])).is_between(float(entry["x"]), float(entry["x"]) + float(entry["width"]))


## A place reached through the list or the pad is the place the page shows.
func test_the_page_shows_a_place_of_the_list_too() -> void:
	_ui.set_places(_places())
	_ui.button("Place1").pressed.emit()
	assert_float(_ui.place_shown()).is_equal(9000.0)
	assert_array(_went).contains_exactly([9000.0])


## The longest pair of stops and the train's figures are read whole.
func test_the_words_of_the_place_fit() -> void:
	var places := _places()
	places[3]["name"] = "Chvatěruby zastávka"
	places[4]["name"] = "Kralupy nad Vltavou předměstí"
	_ui.set_line(6000.0, 18000.0, PackedVector2Array(), places)
	_ui.set_train(15433.0, 44.0)
	await get_tree().process_frame
	var page := _ui.find_child("GoPage", true, false)
	for label_name: String in ["PlaceText", "TrainText", "PlaceName"]:
		var label: Label = page.find_child(label_name, true, false)
		var width := label.get_theme_font(&"font").get_string_size(label.text, HORIZONTAL_ALIGNMENT_LEFT, -1, label.get_theme_font_size(&"font_size")).x
		assert_float(width).override_failure_message(label.text).is_less_equal(label.size.x)
		assert_float(XrPanelStyle.degrees(label.get_theme_font_size(&"font_size"))).is_greater_equal(XrPanelStyle.FULL_TEXT_DEG)
	assert_float((page.find_child("PlaceRow", true, false) as Control).get_combined_minimum_size().x).is_less_equal(988.0)


## The names stand apart and inside the strip, the ends first.
func test_the_names_of_the_stops_stand_apart() -> void:
	var places := _places()
	for k in 20:
		places.append({"name": "Zastávka %d" % k, "station_m": 6500.0 + k * 500.0, "stop": true})
	_ui.set_line(6000.0, 18000.0, PackedVector2Array(), places)
	var names := _ui.strip().names()
	assert_str(names[0]["text"]).is_equal("Neratovice")
	assert_str(names[-1]["text"]).is_equal("Kralupy")
	for k in names.size() - 1:
		assert_float(float(names[k + 1]["x"])).is_greater_equal(float(names[k]["x"]) + float(names[k]["width"]) + XrLineStrip.NAME_GAP_PX)
	assert_float(float(names[-1]["x"]) + float(names[-1]["width"])).is_less_equal(_ui.strip().size.x)


## A button on a page without a tab is reached through the tab first and then through the button that opens the page.
func test_the_hint_leads_to_the_list_of_places() -> void:
	_ui.show_page(XrPanelUi.HELP)
	_ui.set_places(_places())
	_ui.set_hint("Place0")
	assert_str(_ui.hinted()).is_equal("TabGo")
	_ui.show_page(XrPanelUi.GO)
	_ui.set_hint("Place0")
	assert_str(_ui.hinted()).is_equal("PlacesList")
	_ui.show_page(XrPanelUi.PLACES)
	_ui.set_hint("Place0")
	assert_str(_ui.hinted()).is_equal("Place0")
	_ui.set_hint("")


## Every button's caption on the panel's own pages is a full text, not a note (the manual's 1.2°).
func test_the_captions_have_the_size_of_a_text() -> void:
	for button_name: String in ["GoHere", "PlacesList", "Chainage", "Cab", "Play", "TabGo", "TabHelp", "Place0", "Recentre", "LeaveVr"]:
		assert_float(XrPanelStyle.degrees(_ui.button(button_name).get_theme_font_size(&"font_size"))) \
				.override_failure_message(button_name).is_greater_equal(XrPanelStyle.FULL_TEXT_DEG)


## A warning has its triangle beside the words, and no triangle without words.
func test_the_status_line_has_its_sign() -> void:
	var shown: TextureRect = _ui.find_child("StatusSign", true, false)
	assert_bool(shown.visible).is_false()
	_ui.set_status("The right controller is not seen.")
	assert_bool(shown.visible).is_true()
	_ui.set_status("")
	assert_bool(shown.visible).is_false()

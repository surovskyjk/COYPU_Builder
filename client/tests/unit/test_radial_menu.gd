extends GdUnitTestSuite
## The radial menu (T-274, acceptance criterion 1): the ring's layout for one to eight items and near every edge, the walk with the keys,
## the second ring and the way back, items that cannot be chosen, the right click that opens it and the drag that does not, the tools that
## keep the click, and the providers.

const VIEW := Rect2(300.0, 100.0, 900.0, 600.0)

var _menu: RadialMenu
var _done: Array[String] = []


func before_test() -> void:
	_done.clear()
	_menu = auto_free(RadialMenu.new())
	_menu.set_reduced_motion_source(func() -> bool: return true)
	add_child(_menu)


func _item(id: String, order: int, more: Dictionary = {}) -> Dictionary:
	var out := {"id": id, "text": id.capitalize(), "icon": "radial_edit", "order": order, "action": func() -> void: _done.append(id)}
	out.merge(more, true)
	return out


func _provider(items: Array) -> Callable:
	return func(_context: RadialContext) -> Array: return items


func _context() -> RadialContext:
	var out := RadialContext.new()
	out.kind = RadialContext.TRACK
	out.title = "Track 1"
	out.detail = "km 12.345"
	return out


func _open(items: Array, at := Vector2(750.0, 400.0), held := false) -> bool:
	_menu.register(_provider(items))
	return _menu.open_at(at, VIEW, _context(), held)


func _some(count: int) -> Array:
	var out: Array = []
	for i in count:
		out.append(_item("item_%d" % i, i))
	return out


func _ids() -> Array:
	return _menu.items().map(func(item: Dictionary) -> String: return String(item["id"]))


func _key(keycode: Key) -> bool:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.pressed = true
	return _menu.handle_event(event)


func _button(at: Vector2, index := MOUSE_BUTTON_LEFT, pressed := true) -> bool:
	var event := InputEventMouseButton.new()
	event.button_index = index
	event.pressed = pressed
	event.position = at
	return _menu.handle_event(event)


func _motion(at: Vector2) -> bool:
	var event := InputEventMouseMotion.new()
	event.position = at
	return _menu.handle_event(event)


func _at(index: int) -> Vector2:
	return RadialLayout.button_centre(index, _menu.items().size(), _menu.centre(), _menu.ring_scale())


# --- the layout ---------------------------------------------------------------------------------------------------------

func test_the_buttons_of_one_to_eight_items_are_clear_of_each_other_and_of_the_hub() -> void:
	for count in range(1, RadialLayout.MAX_ITEMS + 1):
		assert_vector(RadialLayout.button_centre(0, count, Vector2.ZERO)).is_equal_approx(Vector2(0.0, -RadialLayout.RING_R), Vector2.ONE * 0.001)
		for index in count:
			var at := RadialLayout.button_centre(index, count, Vector2.ZERO)
			assert_int(RadialLayout.item_at(at, Vector2.ZERO, count)).append_failure_message("%d of %d" % [index, count]).is_equal(index)
			assert_float(at.length() - RadialLayout.BUTTON_R).is_greater(RadialLayout.HUB_R)
			assert_float(at.length() + RadialLayout.BUTTON_R).is_less(RadialLayout.PLATE_R)
			for other in index:
				assert_float(at.distance_to(RadialLayout.button_centre(other, count, Vector2.ZERO))).is_greater(2.0 * RadialLayout.BUTTON_R)


func test_the_items_go_clockwise_from_the_top() -> void:
	assert_vector(RadialLayout.button_centre(1, 4, Vector2.ZERO)).is_equal_approx(Vector2(RadialLayout.RING_R, 0.0), Vector2.ONE * 0.001)
	assert_vector(RadialLayout.button_centre(2, 4, Vector2.ZERO)).is_equal_approx(Vector2(0.0, RadialLayout.RING_R), Vector2.ONE * 0.001)


func test_the_ring_and_every_name_stay_inside_the_view_near_each_corner_and_edge() -> void:
	var reach := Vector2.ONE * RadialLayout.PLATE_R
	for x: float in [VIEW.position.x, VIEW.get_center().x, VIEW.end.x]:
		for y: float in [VIEW.position.y, VIEW.get_center().y, VIEW.end.y]:
			var centre := RadialLayout.ring_centre(Vector2(x, y), VIEW)
			assert_bool(VIEW.encloses(Rect2(centre - reach, reach * 2.0))).append_failure_message("ring at %s, %s" % [x, y]).is_true()
			for count in [1, 5, 8]:
				for index in count:
					var pill := RadialLayout.pill_rect(index, count, Vector2(250.0, 60.0), centre, VIEW)
					var disc := Rect2(RadialLayout.button_centre(index, count, centre), Vector2.ZERO).grow(RadialLayout.BUTTON_R * 0.7)
					assert_bool(VIEW.encloses(pill)).append_failure_message("name %d of %d at %s, %s" % [index, count, x, y]).is_true()
					assert_bool(pill.intersects(disc)).append_failure_message("name over %d of %d at %s, %s" % [index, count, x, y]).is_false()


func test_a_pointer_away_from_the_edges_is_the_centre() -> void:
	assert_vector(RadialLayout.ring_centre(VIEW.get_center(), VIEW)).is_equal(VIEW.get_center())


func test_a_small_view_shrinks_the_ring() -> void:
	assert_float(RadialLayout.fit_scale(VIEW.size)).is_equal(1.0)
	var small := RadialLayout.fit_scale(Vector2(400.0, 200.0))
	assert_float(small).is_less(1.0)
	assert_float(small).is_greater_equal(RadialLayout.MIN_SCALE)
	assert_float(small * RadialLayout.PLATE_R * 2.0).is_less_equal(200.0)


# --- the keys -----------------------------------------------------------------------------------------------------------

func test_the_arrows_walk_round_the_ring_and_enter_chooses() -> void:
	_open(_some(3))
	assert_int(_menu.hovered()).is_equal(RadialLayout.HUB)
	_key(KEY_RIGHT)
	assert_int(_menu.hovered()).is_equal(0)
	_key(KEY_LEFT)
	assert_int(_menu.hovered()).is_equal(2)
	_key(KEY_DOWN)
	_key(KEY_DOWN)
	assert_int(_menu.hovered()).is_equal(1)
	assert_bool(_key(KEY_ENTER)).is_true()
	assert_array(_done).is_equal(["item_1"])
	assert_bool(_menu.is_open()).is_false()


func test_a_digit_chooses_and_a_digit_past_the_items_does_nothing() -> void:
	_open(_some(3))
	assert_bool(_key(KEY_7)).is_true()
	assert_bool(_menu.is_open()).is_true()
	_key(KEY_KP_3)
	assert_array(_done).is_equal(["item_2"])


func test_opened_from_the_keyboard_the_first_item_has_the_focus() -> void:
	_menu.register(_provider(_some(3)))
	_menu.open_at(VIEW.get_center(), VIEW, _context(), false, true)
	assert_int(_menu.hovered()).is_equal(0)
	assert_str(_menu.pill_text()).is_equal("Item 0")


func test_escape_shuts_it_and_no_key_reaches_the_app_while_it_is_open() -> void:
	_open(_some(3))
	assert_bool(_key(KEY_DELETE)).is_true()
	assert_bool(_key(KEY_ESCAPE)).is_true()
	assert_bool(_menu.is_open()).is_false()
	assert_bool(_key(KEY_DELETE)).is_false()
	assert_array(_done).is_empty()


# --- the pointer --------------------------------------------------------------------------------------------------------

func test_a_click_on_an_item_runs_it_and_its_release_reaches_nothing() -> void:
	_open(_some(8))
	_motion(_at(5))
	assert_int(_menu.hovered()).is_equal(5)
	assert_bool(_button(_at(5))).is_true()
	assert_array(_done).is_equal(["item_5"])
	assert_bool(_button(VIEW.get_center(), MOUSE_BUTTON_LEFT, false)).is_true()
	assert_bool(_button(VIEW.get_center(), MOUSE_BUTTON_LEFT, false)).is_false()


func test_a_name_at_the_edge_goes_to_the_outer_side_of_its_button() -> void:
	var centre := Vector2(VIEW.end.x - RadialLayout.PLATE_R - RadialLayout.MARGIN, VIEW.get_center().y)
	var size := Vector2(170.0, 32.0)
	assert_float(RadialLayout.pill_rect(1, 6, size, centre, VIEW).end.y).is_less(RadialLayout.button_centre(1, 6, centre).y)
	assert_float(RadialLayout.pill_rect(2, 6, size, centre, VIEW).position.y).is_greater(RadialLayout.button_centre(2, 6, centre).y)


func test_a_release_that_never_came_does_not_take_the_next_clicks() -> void:
	_open(_some(2))
	_button(_at(0))
	assert_bool(_button(VIEW.get_center())).is_false()
	assert_bool(_button(VIEW.get_center(), MOUSE_BUTTON_LEFT, false)).is_false()


func test_a_click_outside_or_a_second_right_click_shuts_it() -> void:
	_open(_some(4))
	assert_bool(_button(VIEW.position + Vector2(5.0, 5.0))).is_true()
	assert_bool(_menu.is_open()).is_false()
	_menu.open_at(VIEW.get_center(), VIEW, _context())
	assert_bool(_button(VIEW.get_center(), MOUSE_BUTTON_RIGHT)).is_true()
	assert_bool(_menu.is_open()).is_false()
	assert_array(_done).is_empty()


func test_the_wheel_shuts_it_and_still_zooms() -> void:
	_open(_some(4))
	assert_bool(_button(VIEW.get_center(), MOUSE_BUTTON_WHEEL_UP)).is_false()
	assert_bool(_menu.is_open()).is_false()


func test_the_release_of_a_held_button_chooses_what_it_points_at_and_is_not_taken() -> void:
	_open(_some(4), VIEW.get_center(), true)
	_motion(VIEW.get_center() + Vector2(260.0, 0.0))
	assert_int(_menu.hovered()).is_equal(1)
	assert_bool(_button(VIEW.get_center() + Vector2(260.0, 0.0), MOUSE_BUTTON_RIGHT, false)).is_false()
	assert_array(_done).is_equal(["item_1"])


func test_the_release_of_a_held_button_that_did_not_move_leaves_it_open() -> void:
	_open(_some(4), VIEW.get_center(), true)
	_button(VIEW.get_center(), MOUSE_BUTTON_RIGHT, false)
	assert_bool(_menu.is_open()).is_true()
	assert_array(_done).is_empty()


# --- the second ring ----------------------------------------------------------------------------------------------------

func test_a_group_opens_its_own_ring_and_the_hub_leads_back() -> void:
	_open([_item("edit", 1), _item("add", 2, {"children": [_item("signal", 1), _item("mast", 2)]})])
	_button(_at(1))
	assert_int(_menu.depth()).is_equal(2)
	assert_array(_ids()).is_equal(["signal", "mast"])
	assert_str(_menu.hub_text()).is_equal("Add")
	_button(_menu.centre())
	assert_int(_menu.depth()).is_equal(1)
	assert_array(_ids()).is_equal(["edit", "add"])
	assert_array(_done).is_empty()
	_button(_at(1), MOUSE_BUTTON_LEFT)
	_button(_at(1), MOUSE_BUTTON_LEFT)
	assert_array(_done).is_equal(["mast"])


func test_backspace_goes_back_and_the_hub_of_the_first_ring_shuts_it() -> void:
	_open([_item("add", 2, {"children": [_item("signal", 1)]})])
	_key(KEY_1)
	assert_int(_menu.depth()).is_equal(2)
	assert_int(_menu.hovered()).is_equal(0)
	_key(KEY_BACKSPACE)
	assert_int(_menu.depth()).is_equal(1)
	_button(_menu.centre())
	assert_bool(_menu.is_open()).is_false()


func test_more_than_eight_items_go_into_a_second_ring() -> void:
	_open(_some(11))
	assert_int(_menu.items().size()).is_equal(RadialLayout.MAX_ITEMS)
	_key(KEY_8)
	assert_array(_ids()).is_equal(["item_7", "item_8", "item_9", "item_10"])


# --- items that cannot be chosen ----------------------------------------------------------------------------------------

func test_a_disabled_item_says_why_and_does_nothing() -> void:
	_open([_item("section", 1, {"enabled": false, "why": "Only a design has cross-sections."}), _item("edit", 2)])
	_motion(_at(0))
	assert_str(_menu.pill_text()).is_equal("Section\nOnly a design has cross-sections.")
	_button(_at(0))
	assert_bool(_menu.is_open()).is_true()
	_key(KEY_1)
	assert_bool(_menu.is_open()).is_true()
	assert_array(_done).is_empty()


func test_the_hub_names_what_was_hit() -> void:
	_open(_some(2))
	assert_str(_menu.hub_text()).is_equal("Track 1 · km 12.345")


func test_the_opening_takes_less_than_120_ms_and_none_with_reduced_motion() -> void:
	assert_float(RadialMenu.OPEN_S).is_less(0.12)
	_open(_some(2))
	assert_bool(_menu.is_processing()).is_false()
	_menu.set_reduced_motion_source(func() -> bool: return false)
	_menu.open_at(VIEW.get_center(), VIEW, _context())
	assert_bool(_menu.is_processing()).is_true()


# --- the right click ----------------------------------------------------------------------------------------------------

func _watched() -> RadialInput:
	var input: RadialInput = auto_free(RadialInput.new())
	input.clicked.connect(func(at: Vector2) -> void: _done.append("click %s" % at))
	input.held.connect(func(at: Vector2) -> void: _done.append("held %s" % at))
	return input


func test_a_right_click_opens_it_where_it_was_pressed() -> void:
	var input := _watched()
	input.press(Vector2(40.0, 50.0), 1000)
	input.move(Vector2(43.0, 52.0))
	input.release(Vector2(43.0, 52.0), 1200)
	assert_array(_done).is_equal(["click %s" % Vector2(40.0, 50.0)])


func test_a_right_drag_opens_nothing_even_when_it_comes_back() -> void:
	var input := _watched()
	input.press(Vector2(40.0, 50.0), 1000)
	input.move(Vector2(46.0, 50.0))
	input.move(Vector2(40.0, 50.0))
	input.release(Vector2(40.0, 50.0), 1100)
	input.press(Vector2(40.0, 50.0), 2000)
	input.release(Vector2(80.0, 50.0), 2100)
	input.tick(2500)
	assert_array(_done).is_empty()


func test_a_button_held_still_opens_it_once() -> void:
	var input := _watched()
	input.press(Vector2(40.0, 50.0), 1000)
	input.tick(1290)
	assert_array(_done).is_empty()
	input.tick(1301)
	input.tick(1400)
	input.release(Vector2(40.0, 50.0), 1500)
	assert_array(_done).is_equal(["held %s" % Vector2(40.0, 50.0)])


func test_a_tool_in_progress_keeps_its_right_click() -> void:
	var busy := [true]
	_menu.add_guard(func() -> bool: return busy[0])
	assert_bool(_open(_some(3))).is_false()
	assert_bool(_menu.is_open()).is_false()
	busy[0] = false
	assert_bool(_menu.open_at(VIEW.get_center(), VIEW, _context())).is_true()


# --- the providers ------------------------------------------------------------------------------------------------------

func test_the_items_of_every_provider_are_sorted_by_their_order_then_by_id() -> void:
	_menu.register(_provider([_item("snapshot", 90), _item("b", 10)]))
	_menu.register(_provider([_item("a", 10), _item("add", 20)]))
	_menu.open_at(VIEW.get_center(), VIEW, _context())
	assert_array(_ids()).is_equal(["a", "b", "add", "snapshot"])


func test_a_provider_that_gives_no_list_does_not_hide_the_others() -> void:
	_menu.register(func(_context: RadialContext) -> Variant: return null)
	_menu.register(_provider(_some(2)))
	await assert_error(func() -> void: _menu.open_at(VIEW.get_center(), VIEW, _context())) \
		.is_push_warning("RadialItems: the provider <anonymous lambda>(lambda) gave no list")
	assert_array(_ids()).is_equal(["item_0", "item_1"])


func test_an_item_without_an_id_does_not_hide_the_others() -> void:
	_menu.register(_provider([{"text": "no id"}, _item("kept", 1)]))
	await assert_error(func() -> void: _menu.open_at(VIEW.get_center(), VIEW, _context())) \
		.is_push_warning("RadialItems: the provider <anonymous lambda>(lambda) gave an item without an id or a text")
	assert_array(_ids()).is_equal(["kept"])


func test_a_provider_that_is_gone_is_dropped() -> void:
	var gone := RadialMenu.new()
	_menu.register(Callable(gone, "items"))
	gone.free()
	_menu.register(_provider([_item("last", 2)]))
	_menu.open_at(VIEW.get_center(), VIEW, _context())
	assert_array(_ids()).is_equal(["last"])


func test_two_features_fill_one_add_ring() -> void:
	var why := {"enabled": false, "why": "none"}
	_menu.register(_provider([_item("add", 20, {"children": [_item("structure", 50)]}.merged(why))]))
	_menu.register(_provider([_item("add", 20, {"children": [_item("signal", 10)]})]))
	_menu.open_at(VIEW.get_center(), VIEW, _context())
	assert_array(_ids()).is_equal(["add"])
	_key(KEY_1)
	assert_array(_ids()).is_equal(["signal", "structure"])


func test_the_provider_gets_what_was_hit() -> void:
	var seen: Array = []
	_menu.register(func(context: RadialContext) -> Array:
		seen.append(context.title)
		return _some(1))
	_menu.open_at(VIEW.get_center(), VIEW, _context())
	assert_array(seen).is_equal(["Track 1"])


# --- the Add ring's library items ---------------------------------------------------------------------------------------

func test_the_librarys_items_are_sorted_onto_the_add_ring_by_their_names() -> void:
	var roles := {}
	for name_of: String in ["signal_post", "cz_signal_main_mast", "catenary_mast_assembly", "trolleybus_pole", "cz_km_post", "speed_sign", "bench"]:
		roles[name_of] = LibraryRadialItems.role_of({"name": name_of, "kind": "equipment"})
	assert_dict(roles).is_equal({"signal_post": &"signal", "cz_signal_main_mast": &"signal", "catenary_mast_assembly": &"mast",
		"trolleybus_pole": &"mast", "cz_km_post": &"sign", "speed_sign": &"sign", "bench": &""})
	assert_str(LibraryRadialItems.role_of({"name": "oak", "kind": "vegetation"})).is_equal("tree")


func test_only_the_items_of_the_tracks_mode_are_offered_assemblies_first() -> void:
	var entries: Array[Dictionary] = [
		{"name": "mast_h", "modes": ["heavy_rail"], "mesh_keys": ["a"]}, {"name": "mast_assembly", "modes": ["heavy_rail"], "mesh_keys": ["a", "b"]},
		{"name": "tram_pole", "modes": ["light_rail_tram"], "mesh_keys": ["a"]},
	]
	var names := LibraryRadialItems.entries_of(&"mast", entries, "heavy_rail").map(func(entry: Dictionary) -> String: return entry["name"])
	assert_array(names).is_equal(["mast_assembly", "mast_h"])


func test_an_item_added_on_a_track_stands_beside_it_and_a_click_farther_out_keeps_its_place() -> void:
	var context := _context()
	context.position = PackedFloat64Array([10.0, 2.0, 0.0])
	context.station = 12345.0
	context.offset = 0.4
	var params := LibraryRadialItems.preview_params({"sha256": "abc"}, LibraryRadialItems.SIGNAL, context)
	assert_float(params["keep_s"]).is_equal(12345.0)
	assert_float(params["keep_y"]).is_equal(-3.1)
	assert_bool(params["snap"]["track"]).is_true()
	context.offset = 3.4
	assert_float(LibraryRadialItems.preview_params({"sha256": "abc"}, LibraryRadialItems.SIGNAL, context)["keep_y"]).is_equal(3.4)
	context.kind = RadialContext.GROUND
	params = LibraryRadialItems.preview_params({"sha256": "abc"}, LibraryRadialItems.TREE, context)
	assert_bool(params.has("keep_s")).is_false()
	assert_bool(params["snap"]["track"]).is_false()


func test_a_copy_goes_along_the_track_or_to_the_east() -> void:
	assert_dict(LibraryRadialItems.shifted_placement({"kind": "lrs", "s": 100.0, "y": 3.0}, 2.0)).is_equal({"kind": "lrs", "s": 102.0, "y": 3.0})
	assert_dict(LibraryRadialItems.shifted_placement({"kind": "world", "e": 5.0, "n": 1.0}, 2.0)).is_equal({"kind": "world", "e": 7.0, "n": 1.0})


# --- the snapshot -------------------------------------------------------------------------------------------------------

func test_a_snapshot_keeps_the_views_shape_and_is_at_least_full_hd_wide() -> void:
	assert_vector(OutputMode.snapshot_size(Vector2i(960, 600))).is_equal(Vector2i(1920, 1200))
	assert_vector(OutputMode.snapshot_size(Vector2i(2560, 1300))).is_equal(Vector2i(2560, 1300))
	assert_vector(OutputMode.snapshot_size(Vector2i.ZERO)).is_equal(OutputMode.SNAPSHOT_SIZE)
	var tall := OutputMode.snapshot_size(Vector2i(600, 6000))
	assert_int(tall.y).is_less_equal(RealtimeStill.MAX_HEIGHT)

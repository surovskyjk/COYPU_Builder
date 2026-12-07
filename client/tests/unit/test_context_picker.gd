extends GdUnitTestSuite
## ContextPicker unit tests (T-155 review, decision 9): a click is a press and a release within the slop; a release always clears the
## press, so a release that a panel consumed cannot leave the picker armed; a drag is not a click. The picker runs with a field that
## has no camera, so a click picks nothing and clears the selection.


func _picker_with_counter() -> Array:
	var field: ContextField = auto_free(ContextField.new())
	var picker: ContextPicker = auto_free(ContextPicker.new())
	picker.setup(field)
	var counter := [0]
	picker.clicked.connect(func(_screen: Vector2) -> void: counter[0] += 1)
	return [picker, counter]


func test_a_press_and_a_release_at_one_point_is_a_click() -> void:
	var pair := _picker_with_counter()
	var picker: ContextPicker = pair[0]
	picker.press(Vector2(100.0, 100.0))
	picker.release(Vector2(100.0, 100.0))
	assert_int(pair[1][0]).is_equal(1)


func test_a_drag_beyond_the_slop_is_not_a_click() -> void:
	var pair := _picker_with_counter()
	var picker: ContextPicker = pair[0]
	picker.press(Vector2(100.0, 100.0))
	picker.release(Vector2(100.0 + ContextPicker.CLICK_SLOP_PX + 1.0, 100.0))
	assert_int(pair[1][0]).is_equal(0)


func test_a_release_with_no_press_is_not_a_click() -> void:
	var pair := _picker_with_counter()
	var picker: ContextPicker = pair[0]
	picker.release(Vector2(100.0, 100.0))
	assert_int(pair[1][0]).is_equal(0)


func test_a_release_always_clears_the_press_so_a_later_release_is_not_a_click() -> void:
	# The first release is one a drag made, or a panel took: it clears the press. The release after it, at the press point, must
	# not be a click, as the press was already spent.
	var pair := _picker_with_counter()
	var picker: ContextPicker = pair[0]
	picker.press(Vector2(100.0, 100.0))
	picker.release(Vector2(300.0, 300.0))
	picker.release(Vector2(100.0, 100.0))
	assert_int(pair[1][0]).is_equal(0)


func test_a_click_on_empty_ground_clears_the_selection() -> void:
	Session.select_context_object({"id": "guid-test", "kind": "buildings"})
	var pair := _picker_with_counter()
	var picker: ContextPicker = pair[0]
	picker.press(Vector2(10.0, 10.0))
	picker.release(Vector2(10.0, 10.0))
	assert_dict(Session.context_object()).is_empty()


func test_the_field_keeps_no_press_of_its_own() -> void:
	# The field's `_unhandled_input` is gone: only the picker observes the mouse, so the field cannot leave a press armed.
	var field: ContextField = auto_free(ContextField.new())
	assert_bool(field.has_method("_unhandled_input")).is_false()

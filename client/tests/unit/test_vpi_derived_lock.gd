extends GdUnitTestSuite
## The VPI handles of a derived track are locked (T-199 item 5): they show the reason as their tooltip, and a press on one is refused.

var _handles: VpiHandles


func before_test() -> void:
	_handles = VpiHandles.new()


func after_test() -> void:
	_handles.free()


func test_locked_vpi_handles_show_the_derived_reason_as_their_tooltip() -> void:
	var reason := "Derived from “Main”; detach it to edit."
	_handles.set_locked(reason)
	assert_bool(_handles.is_locked()).is_true()
	assert_str(_handles.lock_reason()).is_equal(reason)
	assert_str(_handles.tooltip_text).is_equal(reason)


func test_unlocking_the_vpi_handles_clears_the_tooltip() -> void:
	_handles.set_locked("Derived from “Main”; detach it to edit.")
	_handles.set_locked("")
	assert_bool(_handles.is_locked()).is_false()
	assert_str(_handles.tooltip_text).is_empty()

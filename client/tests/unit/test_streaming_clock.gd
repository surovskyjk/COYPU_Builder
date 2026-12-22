extends GdUnitTestSuite
## The streaming clock (T-240, ADR 0026 §5): the charges of one process frame add up, the frame after reads their total and a frame
## without a charge reads 0. VR's pointing collision takes what the frame's other streaming charged before its step from its budget.


func test_the_charges_of_a_frame_add_up_and_the_next_frame_reads_them() -> void:
	await get_tree().process_frame
	StreamingClock.charge(300)
	StreamingClock.charge(200)
	StreamingClock.charge(-50)
	assert_int(StreamingClock.frame_usec()).is_equal(500)
	await get_tree().process_frame
	assert_int(StreamingClock.last_frame_usec()).is_equal(500)
	assert_int(StreamingClock.frame_usec()).is_equal(0)
	await get_tree().process_frame
	assert_int(StreamingClock.last_frame_usec()).is_equal(0)
	# A charge read two frames later, with no call to the clock in between, is not the frame before's.
	StreamingClock.charge(700)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(StreamingClock.last_frame_usec()).is_equal(0)


## With 1 ms already charged in the frame, a step predicted at 1 ms no longer fits the pointing collision's 2 ms (less its margin), and
## one of 0.1 ms still does; in a frame with nothing charged before it, the 1 ms step fits.
func test_the_pointing_collision_fits_its_work_in_what_the_frame_has_left() -> void:
	var collision: XrPointingCollision = auto_free(XrPointingCollision.new())
	add_child(collision)
	await get_tree().process_frame
	StreamingClock.charge(1000)
	collision.step(Vector3.ZERO)
	collision._worked = true
	var too_much := collision._fits(Time.get_ticks_usec(), 1000.0)
	var little := collision._fits(Time.get_ticks_usec(), 100.0)
	assert_bool(too_much).is_false()
	assert_bool(little).is_true()
	await get_tree().process_frame
	collision.step(Vector3.ZERO)
	collision._worked = true
	assert_bool(collision._fits(Time.get_ticks_usec(), 1000.0)).is_true()

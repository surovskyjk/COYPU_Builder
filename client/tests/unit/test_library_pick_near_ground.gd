extends GdUnitTestSuite
## The Library placement's object pick near the ground (T-199 item 11): an object is picked only when it stands within PICK_NEAR_M
## metres of the ground point under the pointer. A pick past that range is dropped, so the placement lands on the ground.

func test_an_object_100_metres_from_the_ground_point_under_the_pointer_is_not_picked() -> void:
	var ground := Vector3(0.0, 0.0, 0.0)
	var far := {"point": Vector3(100.0, 0.0, 0.0), "object_id": "far"}
	assert_dict(LibraryEditor._near_ground(far, ground)).is_empty()


func test_an_object_within_10_metres_of_the_ground_point_is_picked() -> void:
	var ground := Vector3(0.0, 0.0, 0.0)
	var near := {"point": Vector3(6.0, 2.0, 8.0), "object_id": "near"}
	var picked: Dictionary = LibraryEditor._near_ground(near, ground)
	assert_dict(picked).is_equal(near)


func test_no_pick_or_no_ground_point_picks_nothing() -> void:
	assert_dict(LibraryEditor._near_ground({}, Vector3.ZERO)).is_empty()
	assert_dict(LibraryEditor._near_ground({"point": Vector3.ZERO}, null)).is_empty()

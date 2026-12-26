extends GdUnitTestSuite
## T-318 (F410): the ground cut away for the view under a track the bare ground stands over: the stretches found in a ground profile, the
## tiles they reach, the lowered heights, and the message.

const EDGE_M := 512.0


static func _heights(level: float) -> PackedFloat32Array:
	var heights := PackedFloat32Array()
	heights.resize(HeightfieldMesh.SAMPLES)
	heights.fill(level)
	return heights


## A track along the tile's column at x = 256 m, its rails at 10 m.
static func _track() -> PackedVector3Array:
	var places := PackedVector3Array()
	for k in 129:
		places.append(Vector3(256.0, 10.0, -4.0 * k))
	return places


func test_the_ground_over_the_sleepers_makes_a_stretch_and_a_tunnels_depth_does_not() -> void:
	var stations := PackedFloat64Array([0.0, 10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0])
	var rail := PackedFloat64Array([5.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0])
	var ground := PackedFloat64Array([4.0, 4.7, 5.5, 6.5, NAN, 30.0, 4.9, 4.9])
	var spans := TrackCut.spans_of(stations, rail, ground)
	assert_int(spans.size()).is_equal(2)
	assert_float(spans[0]["from"]).is_equal(15.0)
	assert_float(spans[0]["to"]).is_equal(35.0)
	assert_float(spans[0]["above"]).is_equal_approx(1.5, 1e-9)
	assert_float(spans[1]["from"]).is_equal(55.0)
	assert_float(spans[1]["to"]).is_equal(70.0)


func test_the_slot_frees_the_ballast_and_leaves_the_ground_beside_it() -> void:
	var track := _track()
	var out := TrackCut.lowered(_heights(12.0), EDGE_M, track)
	var row := 64 * HeightfieldMesh.SIDE
	assert_float(out[row + 64]).is_equal_approx(10.0 - TrackCut.FLOOR_M, 1e-4)
	assert_float(out[row + 65]).is_equal_approx(10.0 - TrackCut.FLOOR_M, 1e-4)
	assert_float(out[row + 67]).is_equal(12.0)
	assert_float(out[row + 20]).is_equal(12.0)


func test_ground_that_lies_lower_and_ground_without_data_stay() -> void:
	var heights := _heights(3.0)
	heights[64 * HeightfieldMesh.SIDE + 64] = NAN
	var out := TrackCut.lowered(heights, EDGE_M, _track())
	assert_float(out[64 * HeightfieldMesh.SIDE + 65]).is_equal(3.0)
	assert_bool(is_nan(out[64 * HeightfieldMesh.SIDE + 64])).is_true()


func test_a_tile_takes_the_places_that_reach_it_and_a_coarse_tile_none() -> void:
	var places := PackedVector3Array([Vector3(1000.0, 20.0, -300.0), Vector3(1514.0, 20.0, -300.0), Vector3(1600.0, 20.0, -300.0)])
	var near := TrackCut.near(places, PackedFloat64Array([1000.0, 5.0, 0.0]), EDGE_M)
	assert_int(near.size()).is_equal(2)
	assert_vector(near[1]).is_equal_approx(Vector3(514.0, 15.0, -300.0), Vector3.ONE * 1e-4)
	assert_int(TrackCut.near(places, PackedFloat64Array([1000.0, 5.0, 0.0]), 4096.0).size()).is_equal(0)


func test_two_neighbour_tiles_agree_along_their_edge() -> void:
	var places := PackedVector3Array()
	for k in 129:
		places.append(Vector3(510.0, 10.0, -4.0 * k))
	var west := TrackCut.lowered(_heights(12.0), EDGE_M, TrackCut.near(places, PackedFloat64Array([0.0, 0.0, 0.0]), EDGE_M))
	var east := TrackCut.lowered(_heights(12.0), EDGE_M, TrackCut.near(places, PackedFloat64Array([512.0, 0.0, 0.0]), EDGE_M))
	for r in HeightfieldMesh.SIDE:
		assert_float(west[r * HeightfieldMesh.SIDE + 128]).is_equal_approx(east[r * HeightfieldMesh.SIDE], 1e-4)

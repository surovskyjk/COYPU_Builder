extends GdUnitTestSuite
## The track's sleepers, fastenings and rails by type (T-279): the stations of each range against `shared/golden/sleepers.json`, the
## meshes' sizes, heights and triangle limits, and the fastenings near the camera, also with the render origin kilometres away.

const TYPES: Array[String] = ["concrete_mono", "concrete_twin", "timber", "steel_trough", "steel_y", "slab_block"]
const FASTENINGS: Array[String] = ["elastic_clip", "tension_clamp", "rigid_plate"]
const SIZES := {  # length, width, height, spacing
	"concrete_mono": [2.6, 0.3, 0.22, 0.6], "concrete_twin": [2.4, 0.3, 0.22, 0.6], "timber": [2.6, 0.26, 0.16, 0.6],
	"steel_trough": [2.5, 0.26, 0.1, 0.6], "steel_y": [2.4, 0.6, 0.1, 1.2], "slab_block": [2.3, 0.3, 0.15, 0.65],
}


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


func _entry(sleeper: String, fastening: String, from := 0.0, to := 100.0) -> Dictionary:
	var size: Array = SIZES[sleeper] if SIZES.has(sleeper) else [0.0, 0.0, 0.0, 0.0]
	return {
		"station_from": from, "station_to": to, "sleeper_type": sleeper, "sleeper_length_m": size[0], "sleeper_width_m": size[1],
		"sleeper_height_m": size[2], "spacing_m": size[3], "grid_start": from, "fastening_type": fastening,
		"fastening_height_m": 0.03 if fastening == "rigid_plate" else (0.0 if fastening == "none" else 0.01), "rail_profile": "rail_heavy",
		"rail_height_m": 0.172, "rail_head_width_m": 0.072, "rail_foot_width_m": 0.15, "rail_centre_m": 0.7535,
	}


func _track(sleeper: String, fastening: String) -> TrackRange:
	return TrackRange.from_wire(_entry(sleeper, fastening))


## A straight, level track along x at `east`, a row every metre.
func _table(length_m: int, east := 0.0) -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotations := PackedFloat32Array()
	var turn := Quaternion(Vector3.UP, -PI / 2.0)
	for i in length_m + 1:
		stations.append(float(i))
		positions.append(Vector3(east + float(i), 0.0, 0.0))
		rotations.append_array(PackedFloat32Array([turn.x, turn.y, turn.z, turn.w]))
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "detail", "row_count": length_m + 1, "station_start": 0.0, "station_end": float(length_m)}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations}
	return AlignmentTable.from_envelope(envelope)


## A corridor with one drawn chunk per 50 m of `table`, whose replies list `ranges`.
func _corridor(table: AlignmentTable, ranges: Array, length_m: float, east := 0.0) -> TrackCorridor:
	var corridor: TrackCorridor = auto_free(TrackCorridor.new())
	add_child(corridor)
	corridor._alignment_id = "detail"
	corridor._table = table
	for index in int(length_m / 50.0):
		var suffix := "%d_ballast" % index
		var envelope := IpcEnvelope.new()
		envelope.result = {"ranges": ranges, "excluded": [], "chunks": [{
			"chunk_index": index, "surface": "ballast", "station_start": 50.0 * index, "station_end": 50.0 * (index + 1),
			"tile_origin": [east + 50.0 * index + 25.0, 0.0, 0.0],
		}]}
		envelope.blobs = {
			"vertices_" + suffix: PackedVector3Array([Vector3.ZERO, Vector3.RIGHT, Vector3.BACK]),
			"normals_" + suffix: PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP]),
			"uvs_" + suffix: PackedFloat32Array([0.0, 0.0, 0.0, 1.0, 1.0, 0.0]),
			"indices_" + suffix: PackedInt32Array([0, 1, 2]),
		}
		corridor._build_chunk_group(envelope, table)
	return corridor


func test_the_stations_of_every_golden_range_case_are_the_golden_stations() -> void:
	var cases: Array = GoldenLoader.load_golden("sleepers")["range_cases"]
	assert_int(cases.size()).is_greater(3)
	for item: Dictionary in cases:
		for entry: Dictionary in item["ranges"]:
			var track := _track("timber", "none")
			track.station_from = float(entry["station_from"])
			track.station_to = float(entry["station_to"])
			track.spacing_m = float(entry["spacing_m"])
			track.grid_start = float(entry["grid_start"])
			var got: Array[float] = []
			# in two chunks, so that the cut between them neither doubles nor drops a sleeper
			var cut := track.station_from + 7.2
			for window: Vector2 in [Vector2(-INF, cut), Vector2(cut, INF)]:
				var span := track.indices_in(window.x, window.y, bool(entry["last"]))
				for k in range(span.x, span.y):
					if not SleeperField.is_excluded(track.station_of(k), item["excluded"]):
						got.append(track.station_of(k))
			var want: Array = entry["stations"]
			var label := "%s from %s" % [item["name"], entry["station_from"]]
			assert_int(got.size()).append_failure_message(label).is_equal(want.size())
			for i in mini(got.size(), want.size()):
				assert_float(got[i]).append_failure_message(label).is_equal_approx(float(want[i]), 1e-9)


## A sleeper is as long, as wide and as deep as its range says, its top stays near the seat, and it is within the middle distance's limit.
func test_every_sleeper_body_has_its_size_and_stays_within_sixty_triangles() -> void:
	for sleeper in TYPES:
		var track := _track(sleeper, "tension_clamp")
		var parts := SleeperMeshes.parts_of(track)
		var box := SleeperMeshes.body(track).get_aabb()
		print("sleeper %s: %d triangles, %s" % [sleeper, parts.triangle_count(), box.size])
		assert_int(parts.triangle_count()).append_failure_message(sleeper).is_between(10, SleeperMeshes.MAX_TRIANGLES)
		assert_float(box.size.x).append_failure_message(sleeper).is_equal_approx(track.length_m, 1e-3)
		assert_float(box.position.y).append_failure_message(sleeper).is_equal_approx(-track.height_m, 1e-3)
		assert_float(box.end.y).append_failure_message(sleeper).is_between(0.005, 0.025)
		if sleeper == "steel_y":
			assert_float(box.size.z).is_equal_approx(2.0 * track.spacing_m / 3.0 + 0.14, 1e-3)
		else:
			assert_float(box.size.z).append_failure_message(sleeper).is_equal_approx(track.width_m, 1e-3)


## Every face looks away from the mesh's inside: a box's six normals, and a concrete sleeper's top and ends.
func test_a_face_is_wound_clockwise_from_its_outside() -> void:
	var parts := MeshParts.new()
	parts.box(Vector3(-1.0, -1.0, -1.0), Vector3(1.0, 1.0, 1.0), Color.WHITE, Vector2.ZERO, true)
	assert_int(parts.triangle_count()).is_equal(12)
	for i in range(0, parts._vertices.size(), 3):
		var a := parts._vertices[i]
		var b := parts._vertices[i + 1]
		var c := parts._vertices[i + 2]
		var out := (a + b + c) / 3.0
		assert_float(parts._normals[i].dot(out)).is_greater(0.0)
		assert_float((b - a).cross(c - a).dot(out)).is_less(0.0)


## The near mesh: at most 700 triangles for a sleeper with all its fastenings, a pad whose top is the rail's foot within a millimetre
## (the sleeper's frame lies the seat's depth below the track plane), under both rails, and nothing in the rail's way.
func test_the_fastenings_hold_the_rail_foot_and_stay_within_seven_hundred_triangles() -> void:
	for fastening in FASTENINGS:
		for sleeper in TYPES:
			var track := _track(sleeper, fastening)
			var label := "%s on %s" % [fastening, sleeper]
			var parts := FasteningMeshes.parts_of(track)
			var total := parts.triangle_count() + SleeperMeshes.parts_of(track).triangle_count()
			if sleeper in ["concrete_mono", "steel_y"]:
				print("%s: %d triangles with its sleeper" % [label, total])
			assert_int(total).append_failure_message(label).is_less_equal(FasteningMeshes.MAX_TRIANGLES)
			for seat in track.seats():
				var pad_top := -INF
				var in_the_way := 0
				for i in parts._vertices.size():
					var vertex := parts._vertices[i]
					var off := absf(vertex.x - seat.x)
					if absf(vertex.z - seat.y) > 0.2 or off > 0.076:
						continue
					if parts._colours[i] == FasteningMeshes.PAD:
						pad_top = maxf(pad_top, vertex.y)
					elif off < 0.07 and vertex.y > track.fastening_height_m + 0.0005 and vertex.y < track.fastening_height_m + 0.012:
						in_the_way += 1
				var foot := track.seat_depth_m() - track.rail_height_m
				assert_float(pad_top).append_failure_message(label).is_equal_approx(foot, 1e-3)
				assert_int(in_the_way).append_failure_message("%s: vertices inside the rail's foot" % label).is_equal(0)


func test_no_fastening_and_no_sleeper_draw_nothing() -> void:
	assert_int(FasteningMeshes.parts_of(_track("timber", "none")).triangle_count()).is_equal(0)
	assert_bool(TrackRange.from_wire(_entry("none", "none")).has_sleepers()).is_false()


## Every other Y sleeper is turned round, so each rail rests at even steps: its stem's seat, then the next sleeper's two arms.
func test_the_seats_of_the_y_sleepers_are_evenly_spaced_under_each_rail() -> void:
	var track := _track("steel_y", "elastic_clip")
	var frames := SleeperField.range_transforms(_table(100), track, Vector2i(0, 20), PackedFloat64Array([0.0, 0.0, 0.0]), [])
	for rail: float in [-1.0, 1.0]:
		var along: Array[float] = []
		for frame in frames:
			for seat in track.seats():
				var at := frame * Vector3(seat.x, 0.0, seat.y)
				if signf(at.z) == rail:
					along.append(at.x)
		along.sort()
		assert_int(along.size()).is_equal(30)
		for i in range(1, along.size()):
			assert_float(along[i] - along[i - 1]).is_equal_approx(0.8, 1e-3)


## A chunk over a change of sleeper has one field for each range, and the corridor's sleepers are the ranges' stations, none doubled.
func test_a_chunk_across_a_change_of_type_has_a_field_for_each_range() -> void:
	var first := _entry("concrete_mono", "tension_clamp", 0.0, 60.3)
	var second := _entry("timber", "rigid_plate", 60.3, 100.0)
	second["grid_start"] = 60.6
	var corridor := _corridor(_table(100), [first, second], 100.0)
	assert_int((corridor._sleeper_fields[0] as Array).size()).is_equal(1)
	assert_int((corridor._sleeper_fields[1] as Array).size()).is_equal(2)
	assert_int(corridor.sleeper_instance_count()).is_equal(101 + 66)
	var timber: SleeperField = corridor._sleeper_fields[1][1]
	assert_object(timber.material_override).is_same(SleeperField.fade_material())
	assert_object((corridor._sleeper_fields[0][0] as SleeperField).material_override).is_not_same(SleeperField.fade_material())


## The fastenings stand on the sleepers within sixty metres of the camera, as one more draw call for each type in sight, wherever the
## render origin is, and follow the camera.
func test_the_fastenings_follow_the_camera_with_the_origin_far_away() -> void:
	var east := 12000.0
	Origin.shift_to(east, 0.0, 0.0)
	var ranges := [_entry("concrete_mono", "tension_clamp", 0.0, 300.0), _entry("timber", "rigid_plate", 300.0, 500.0)]
	var corridor := _corridor(_table(500, east), ranges, 500.0, east)
	corridor.update_lod(Vector3(100.0, 0.0, 0.0))
	var field := corridor._fastenings
	assert_int(field.instance_count()).is_between(199, 201)
	assert_int(field._nodes.size()).is_equal(1)
	var node: MultiMeshInstance3D = field._nodes.values()[0]
	assert_vector(node.position).is_equal_approx(Vector3(100.0, 0.0, 0.0), Vector3.ONE * 1e-3)
	corridor.update_lod(Vector3(103.0, 0.0, 0.0))
	assert_vector(node.position).is_equal_approx(Vector3(100.0, 0.0, 0.0), Vector3.ONE * 1e-3)
	corridor.update_lod(Vector3(300.0, 0.0, 0.0))
	assert_int(field._nodes.size()).is_equal(2)
	assert_int(field.instance_count()).is_between(198, 202)
	corridor.update_lod(Vector3(300.0, 200.0, 0.0))
	assert_int(field.instance_count()).is_equal(0)


func test_two_lists_of_ranges_are_the_same_track_only_with_the_same_types_and_stations() -> void:
	var one: Array[TrackRange] = [_track("concrete_mono", "tension_clamp"), _track("timber", "rigid_plate")]
	var same: Array[TrackRange] = [_track("concrete_mono", "tension_clamp"), _track("timber", "rigid_plate")]
	assert_bool(TrackCorridor.same_track(one, same)).is_true()
	same[1].rail_profile = "rail_light"
	assert_bool(TrackCorridor.same_track(one, same)).is_false()
	same[1] = _track("timber", "rigid_plate")
	same[1].station_from = 5.0
	assert_bool(TrackCorridor.same_track(one, same)).is_false()


## A change of the sections builds the track again only when its ranges differ, and a change that lists spans is left to its editor.
func test_a_corridor_that_follows_its_sections_is_built_again_only_for_other_ranges() -> void:
	var corridor := _corridor(_table(100), [_entry("concrete_mono", "tension_clamp")], 100.0)
	var answer := {"ranges": [_entry("concrete_mono", "tension_clamp")], "asked": 0}
	corridor.set_ranges_source(func(_id: String, _length: float, _spacing: float) -> Array:
		answer["asked"] += 1
		return answer["ranges"])
	corridor.set_sources(func(_id: String, _length: float, _spacing: float) -> Array: return [], Callable())
	var generation := corridor._build_generation
	var change := {"changed": ["detail"], "spans": [], "full": false}
	await corridor._on_document_changed(change)
	assert_int(answer["asked"]).is_equal(1)
	assert_int(corridor._build_generation).is_equal(generation)
	answer["ranges"] = [_entry("timber", "rigid_plate")]
	await corridor._on_document_changed({"changed": ["other"], "spans": [], "full": false})
	await corridor._on_document_changed({"changed": ["detail"], "spans": [{"alignment_id": "detail"}], "full": false})
	assert_int(answer["asked"]).is_equal(1)
	await corridor._on_document_changed(change)
	assert_int(answer["asked"]).is_equal(2)
	assert_int(corridor._build_generation).is_equal(generation + 1)
	await get_tree().process_frame


## T-290: another design's section may carry this track as its second one, so a change that names another alignment asks for the ranges
## again, also after that design is gone; one that names something else does not.
func test_a_change_of_another_alignment_asks_for_the_ranges_again() -> void:
	var saved := Session._alignments
	Session._alignments = [{"alignment_id": "carrier"}] as Array[Dictionary]
	var corridor := _corridor(_table(100), [_entry("concrete_mono", "tension_clamp")], 100.0)
	var answer := {"asked": 0}
	corridor.set_ranges_source(func(_id: String, _length: float, _spacing: float) -> Array:
		answer["asked"] += 1
		return [_entry("concrete_mono", "tension_clamp")])
	await corridor._on_document_changed({"changed": ["carrier"], "spans": [], "full": false})
	assert_int(answer["asked"]).is_equal(1)
	Session._alignments = [] as Array[Dictionary]
	await corridor._on_document_changed({"changed": [], "removed": ["carrier"], "spans": [], "full": false})
	assert_int(answer["asked"]).is_equal(2)
	await corridor._on_document_changed({"changed": ["an-item"], "removed": ["another"], "spans": [], "full": false})
	await corridor._on_document_changed({"changed": ["carrier"], "spans": [{"alignment_id": "carrier"}], "full": false})
	assert_int(answer["asked"]).is_equal(2)
	Session._alignments = saved


## T-320: a table along the track changes no size of a range, only the text that names what the sections' beds are made from.
func test_another_bed_of_the_sections_is_another_track() -> void:
	var bedded := _entry("concrete_mono", "tension_clamp")
	bedded["beds_key"] = "one"
	var tabled := bedded.duplicate()
	tabled["beds_key"] = "two"
	var one: Array[TrackRange] = [TrackRange.from_wire(bedded)]
	var same: Array[TrackRange] = [TrackRange.from_wire(bedded)]
	var other: Array[TrackRange] = [TrackRange.from_wire(tabled)]
	assert_bool(TrackCorridor.same_track(one, same)).is_true()
	assert_bool(TrackCorridor.same_track(one, other)).is_false()
	assert_str(one[0].key()).is_equal(other[0].key())


## T-290: the ballast's width is in the ranges, so a section with another shoulder builds the track again.
func test_another_ballast_width_is_another_track() -> void:
	var wide := _entry("concrete_mono", "tension_clamp")
	wide["ballast_half_width_m"] = 1.7
	var one: Array[TrackRange] = [_track("concrete_mono", "tension_clamp")]
	var other: Array[TrackRange] = [TrackRange.from_wire(wide)]
	assert_bool(TrackCorridor.same_track(one, other)).is_false()


## T-290: a turnout's bearer has the fastening of one seat, on both sides of the rail, or on the side of +x alone, clear of the other rail.
func test_a_single_seat_has_its_fastening_on_both_sides_or_on_one() -> void:
	for fastening: String in ["elastic_clip", "tension_clamp", "rigid_plate"]:
		var track := _track("timber", fastening)
		var both := FasteningMeshes.single(track, true).get_aabb()
		var one := FasteningMeshes.single(track, false).get_aabb()
		var foot := track.rail_foot_width_m / 2.0
		assert_float(both.position.x).append_failure_message(fastening).is_less(-foot - 0.05)
		assert_float(one.position.x).append_failure_message(fastening).is_greater_equal(-foot - 1e-4)
		assert_float(one.end.x).is_equal_approx(both.end.x, 1e-5)
		assert_int(FasteningMeshes.single_parts(track, false).triangle_count()).is_less(FasteningMeshes.single_parts(track, true).triangle_count())
	assert_int(FasteningMeshes.single_parts(_track("timber", "none"), true).triangle_count()).is_equal(0)


## The designs drawn beside the corridor follow their sections too.
func test_a_track_drawn_beside_the_corridor_follows_its_sections() -> void:
	var tracks: ParallelTracks = auto_free(ParallelTracks.new())
	add_child(tracks)
	var corridor: TrackCorridor = tracks._new_corridor("beside")
	assert_bool(Backend.document_changed.is_connected(corridor._on_document_changed)).is_true()


## The rail's band: the running surface, the first centimetres of the texture coordinate, is brighter than the rest of the rail. The shader
## also draws the head's top at least a pixel wide (T-290), and the project's own rail material still finds it by its name.
func test_the_running_band_is_brighter_than_the_web() -> void:
	var made := TrackMaterials.running_rail_material()
	assert_float(float(made.get_shader_parameter("band_m"))).is_equal(TrackMaterials.RUNNING_BAND_M)
	assert_float(float(made.get_shader_parameter("band_albedo"))).is_greater(1.5)
	assert_float(float(made.get_shader_parameter("min_width_px"))).is_greater_equal(1.0)
	assert_array(TexturedMaterials.names_of(made)).is_equal(PackedStringArray(["rail"]))
	assert_int(TexturedMaterials.mapping_for(made, "surface")).is_equal(TexturedMaterials.SURFACE)
	assert_int(TexturedMaterials.mapping_for(made, "item")).is_equal(TexturedMaterials.WORLD)
	assert_object(TrackMaterials.for_surface("rail_left")).is_same(TrackMaterials.running_rail_material())

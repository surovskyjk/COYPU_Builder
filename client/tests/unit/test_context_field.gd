extends GdUnitTestSuite
## ContextField unit tests (T-155, Part A and the review's decisions): the pure selection, the LRU order, the backoff, the refusal
## wording, the attach rules (a job of an older revision or digest is dropped; at most two attach a frame) and the height wording of
## the Inspector card. No backend: the field's streaming is covered by the live suite (tests/integration/test_context_field.gd).


## A listing entry: the origin, the edge of the tile and its digest.
static func _entry(origin: Vector3, digest: String = "d", edge: float = 512.0) -> Dictionary:
	return {"origin": origin, "edge_m": edge, "digest": digest}


static func _job(key: Vector3i, revision: int, digest: String) -> Dictionary:
	return {
		"key": key, "revision": revision, "digest": digest,
		"anchor": PackedFloat64Array([0.0, 0.0, 0.0]),
		"objects": [], "surfaces": [], "built": [],
	}  # fmt: skip


func test_select_tiles_keeps_the_tiles_in_range_nearest_first() -> void:
	var inside := ContextField.key_of("buildings", 0, 0)
	var near := ContextField.key_of("buildings", 1, 0)
	var far := ContextField.key_of("buildings", 10, 0)
	var listed := {
		inside: _entry(Vector3(0.0, 0.0, 0.0)),
		near: _entry(Vector3(600.0, 0.0, 0.0)),
		far: _entry(Vector3(5000.0, 0.0, 0.0)),
	}
	# The camera stands inside the first tile, 500 m short of the second and 4 900 m short of the third.
	var selected := ContextField.select_tiles(Vector3(100.0, 0.0, -100.0), listed, ContextField.CONTEXT_RANGE_M)
	assert_array(Array(selected)).is_equal([inside, near])


func test_select_tiles_range_is_the_limit_of_the_selection() -> void:
	var key := ContextField.key_of("water", 0, 0)
	var listed := {key: _entry(Vector3(600.0, 0.0, 0.0))}
	assert_array(Array(ContextField.select_tiles(Vector3.ZERO, listed, 500.0))).is_empty()
	assert_array(Array(ContextField.select_tiles(Vector3.ZERO, listed, 600.0))).is_equal([key])


func test_select_tiles_measures_to_the_edge_the_listing_gives() -> void:
	# The tile spans z from -edge to 0, so a camera at z = -300 is 44 m from a 256 m tile and inside a 512 m one.
	var key := ContextField.key_of("buildings", 0, 0)
	var camera := Vector3(0.0, 0.0, -300.0)
	var small := {key: _entry(Vector3.ZERO, "d", 256.0)}
	var large := {key: _entry(Vector3.ZERO, "d", 512.0)}
	assert_array(Array(ContextField.select_tiles(camera, small, 30.0))).is_empty()
	assert_array(Array(ContextField.select_tiles(camera, large, 30.0))).is_equal([key])


func test_key_of_and_kind_of_round_trip_for_every_kind() -> void:
	for kind: String in ContextField.KINDS:
		var key := ContextField.key_of(kind, -3, 7)
		assert_str(ContextField.kind_of(key)).is_equal(kind)
		assert_int(key.y).is_equal(-3)
		assert_int(key.z).is_equal(7)


func test_lru_victims_are_the_least_recently_used_tiles_not_kept() -> void:
	var a := ContextField.key_of("buildings", 0, 0)
	var b := ContextField.key_of("buildings", 1, 0)
	var c := ContextField.key_of("buildings", 2, 0)
	var d := ContextField.key_of("buildings", 3, 0)
	var last_used := {a: 1, b: 5, c: 3, d: 2}
	var keep := {a: true}
	# `a` is the oldest, but it is kept; the two oldest of the rest are d (frame 2) and c (frame 3).
	assert_array(Array(ContextField.lru_victims(last_used, keep, 2))).is_equal([d, c])
	assert_array(Array(ContextField.lru_victims(last_used, keep, 0))).is_empty()
	assert_array(Array(ContextField.lru_victims(last_used, keep, 10))).is_equal([d, c, b])


func test_busy_backoff_doubles_from_a_tenth_of_a_second_and_stops_at_two() -> void:
	assert_float(ContextField.busy_backoff_sec(0)).is_equal_approx(0.1, 1e-9)
	assert_float(ContextField.busy_backoff_sec(1)).is_equal_approx(0.2, 1e-9)
	assert_float(ContextField.busy_backoff_sec(4)).is_equal_approx(1.6, 1e-9)
	assert_float(ContextField.busy_backoff_sec(5)).is_equal_approx(2.0, 1e-9)
	assert_float(ContextField.busy_backoff_sec(30)).is_equal_approx(2.0, 1e-9)


func test_the_refusal_message_counts_the_refused_tiles_in_words() -> void:
	assert_str(ContextField.refusal_message(1)).is_equal(
		"Some buildings could not be shown: 1 tile is too dense or took too long to build. "
		+ "Import a smaller area or fewer sources."
	)
	assert_str(ContextField.refusal_message(3)).is_equal(
		"Some buildings could not be shown: 3 tiles are too dense or took too long to build. "
		+ "Import a smaller area or fewer sources."
	)


## A field with its camera at (100, 0, -100) and a cap of one tile per kind, with the base point at the origin.
var _saved_base := Vector3.ZERO
var _had_base := false


func _field_at_camera(max_tiles: int) -> ContextField:
	_had_base = Origin.has_base_point()
	_saved_base = Origin.base_point()
	Origin.set_base_point(0.0, 0.0, 0.0)
	var camera: Camera3D = auto_free(Camera3D.new())
	add_child(camera)
	camera.position = Vector3(100.0, 0.0, -100.0)
	var field: ContextField = auto_free(ContextField.new())
	field.max_tiles = max_tiles
	field.set_camera(camera)
	return field


func after_test() -> void:
	if _had_base:
		Origin.set_base_point(_saved_base.x, _saved_base.y, _saved_base.z)
	Session.set_context_data_sources([] as Array[Dictionary])


## Leaving the tree withdraws the field's sources from the Session, so a freed field credits nothing.
func test_leaving_the_tree_withdraws_the_context_sources_from_the_session() -> void:
	var field: ContextField = ContextField.new()
	add_child(field)
	var entry := {"source_id": "withdrawn", "kind": "water", "name": "Withdrawn", "attribution": "", "notices": PackedStringArray(), "licence": "", "overlay_index": -1}
	Session.set_context_data_sources([entry] as Array[Dictionary])
	assert_int(Session.data_sources().size()).is_equal(1)
	remove_child(field)
	field.free()
	assert_array(Session.data_sources()).is_empty()


## The cap counts each kind alone: one building and one water tile are both selected at a cap of one per kind.
func test_the_cap_counts_each_kind_alone() -> void:
	var field := _field_at_camera(1)
	var building_near := ContextField.key_of("buildings", 0, 0)
	var building_far := ContextField.key_of("buildings", 1, 0)
	var water_near := ContextField.key_of("water", 0, 0)
	var water_far := ContextField.key_of("water", 1, 0)
	field._listed = {
		building_near: _entry(Vector3(0, 0, 0)),
		building_far: _entry(Vector3(600, 0, 0)),
		water_near: _entry(Vector3(0, 0, 0)),
		water_far: _entry(Vector3(600, 0, 0)),
	}
	field._select()
	assert_int(field._selected.size()).is_equal(2)
	assert_bool(field._selected.has(building_near)).is_true()
	assert_bool(field._selected.has(water_near)).is_true()


## T-340: a tile the view no longer reaches stays while it is within what is kept, as at the table, and goes beyond it.
func test_a_tile_beyond_the_reach_stays_while_it_is_kept() -> void:
	var field := _field_at_camera(10)
	var key := ContextField.key_of("buildings", 0, 0)
	field._listed = {key: {"origin": Vector3(500.0, 0.0, 0.0), "edge_m": 100.0, "digest": "a", "extent": []}}
	var tile := ContextTile.new()
	field.add_child(tile)
	field._tiles = {key: tile}
	field._last_used = {key: 1}
	DrawDistance.set_reach(361.0, Vector3.ZERO, 0.0, 23000.0)
	field._frame = ContextField.LEVEL_EVERY_FRAMES
	field._select()
	assert_bool(field._selected.has(key)).is_false()
	assert_bool(field._tiles.has(key)).append_failure_message("the next pull of the hand would fetch it again").is_true()
	DrawDistance.set_reach(361.0, Vector3.ZERO)
	field._select()
	assert_bool(field._tiles.has(key)).is_false()
	DrawDistance.reset()


## A hidden kind is selected in range but never requested: its tiles wait until the kind is shown (T-155 Part B).
func test_a_hidden_kind_is_selected_but_not_requested() -> void:
	Session.layers().define("buildings", "Buildings")
	Session.layers().define("vegetation", "Vegetation")
	Session.layers().set_visible("buildings", true)
	Session.layers().set_visible("vegetation", false)
	var field := _field_at_camera(1)
	var wood := ContextField.key_of("vegetation", 0, 0)
	var house := ContextField.key_of("buildings", 0, 0)
	field._listed = {wood: _entry(Vector3(0, 0, 0)), house: _entry(Vector3(0, 0, 0))}
	field._select()
	assert_bool(field._selected.has(wood)).is_true()
	assert_bool(field._request_queue.has(wood)).is_false()
	assert_bool(field._request_queue.has(house)).is_true()
	Session.layers().set_visible("vegetation", true)


## Eviction counts each kind alone: a cached tile of one kind is kept when another kind is at its cap.
func test_a_cached_tile_of_one_kind_is_not_evicted_for_the_cap_of_another() -> void:
	var field := _field_at_camera(1)
	var building := ContextField.key_of("buildings", 0, 0)
	var water := ContextField.key_of("water", 0, 0)
	field._listed = {building: _entry(Vector3(0, 0, 0))}
	var tile_building: ContextTile = auto_free(ContextTile.new())
	var tile_water: ContextTile = auto_free(ContextTile.new())
	field._tiles[building] = tile_building
	field._tiles[water] = tile_water
	field._select()
	assert_bool(field._tiles.has(building)).is_true()
	assert_bool(field._tiles.has(water)).is_true()


## A tile attached with a digest the listing no longer gives is wanted again, and not once its digest matches.
func test_an_attached_tile_whose_listed_digest_changed_is_wanted_again() -> void:
	var field := _field_at_camera(1)
	var building := ContextField.key_of("buildings", 0, 0)
	field._listed = {building: _entry(Vector3.ZERO, "new")}
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.digest = "old"
	field._tiles[building] = tile
	assert_bool(field._needs_fetch(building)).is_true()
	tile.digest = "new"
	assert_bool(field._needs_fetch(building)).is_false()


func test_a_job_of_an_older_revision_is_dropped_even_for_a_tile_still_listed() -> void:
	var field: ContextField = auto_free(ContextField.new())
	var key := ContextField.key_of("buildings", 0, 0)
	field._listed = {key: _entry(Vector3.ZERO, "d")}
	field._revision = 2
	field._ready_queue.append(_job(key, 1, "d"))
	field._attach_ready()
	assert_int(field.attached_count()).is_equal(0)
	field._ready_queue.append(_job(key, 2, "d"))
	field._attach_ready()
	assert_int(field.attached_count()).is_equal(1)


func test_a_job_whose_digest_the_listing_no_longer_gives_is_dropped() -> void:
	var field: ContextField = auto_free(ContextField.new())
	var key := ContextField.key_of("buildings", 0, 0)
	field._listed = {key: _entry(Vector3.ZERO, "new")}
	field._revision = 1
	field._ready_queue.append(_job(key, 1, "old"))
	field._attach_ready()
	assert_int(field.attached_count()).is_equal(0)


func test_at_most_two_finished_jobs_attach_in_one_frame() -> void:
	var field: ContextField = auto_free(ContextField.new())
	field._revision = 1
	for x in 5:
		var key := ContextField.key_of("buildings", x, 0)
		field._listed[key] = _entry(Vector3(512.0 * x, 0.0, 0.0))
		field._ready_queue.append(_job(key, 1, "d"))
	field._attach_ready()
	assert_int(field.attached_count()).is_equal(ContextField.ATTACH_PER_FRAME)
	field._attach_ready()
	assert_int(field.attached_count()).is_equal(ContextField.ATTACH_PER_FRAME * 2)


func test_the_attribute_rule_names_the_attribute_and_its_value() -> void:
	var info := {"height_m": 12.0, "height_rule": "attribute", "inputs": {"attribute": "height", "value": 12.0}}
	assert_str(InspectorPanel.height_text(info)).is_equal("Height 12.0 m: from the source's height attribute (height = 12)")


func test_the_surface_rule_gives_the_valid_samples_of_all() -> void:
	var info := {"height_m": 15.0, "height_rule": "surface", "inputs": {"samples": 81, "valid_samples": 81}}
	assert_str(InspectorPanel.height_text(info)).is_equal("Height 15.0 m: measured from the surface model (81 of 81 samples)")


func test_the_floors_rule_gives_the_count_and_the_storey_height() -> void:
	var info := {"height_m": 12.0, "height_rule": "floors", "inputs": {"floors": 4, "storey_m": 3.0, "attribute": "building:levels", "value": "4"}}
	assert_str(InspectorPanel.height_text(info)).is_equal("Height 12.0 m: from the number of floors (4 × 3 m)")


func test_the_default_rule_says_the_source_gives_no_height() -> void:
	var info := {"height_m": 9.0, "height_rule": "default", "inputs": {}}
	assert_str(InspectorPanel.height_text(info)).is_equal("Height 9.0 m: a default; the source gives no height")


func test_a_height_rule_value_keeps_a_fraction_and_drops_the_zeros() -> void:
	var info := {"height_m": 7.5, "height_rule": "attribute", "inputs": {"attribute": "height", "value": 7.5}}
	assert_str(InspectorPanel.height_text(info)).is_equal("Height 7.5 m: from the source's height attribute (height = 7.5)")
	var text_value := {"height_m": 6.0, "height_rule": "attribute", "inputs": {"attribute": "height", "value": "6 m"}}
	assert_str(InspectorPanel.height_text(text_value)).is_equal("Height 6.0 m: from the source's height attribute (height = 6 m)")


# --- Part B: the extent of a tile, the refetch of a vegetation listing and the thinned notice ----------------------

## A listing entry with the extent of its members, as `context.tiles` gives it: min x, min z, max x, max z.
static func _extended(origin: Vector3, extent: Array, digest: String = "d") -> Dictionary:
	return {"origin": origin, "edge_m": 512.0, "digest": digest, "extent": extent}


func test_a_wood_anchored_far_away_is_selected_by_its_extent_not_by_its_anchor_square() -> void:
	# The wood's anchor tile lies 3 km east of the camera, but its members reach to 200 m from it.
	var near_wood := ContextField.key_of("vegetation", 6, 0)
	var far_wood := ContextField.key_of("vegetation", 20, 0)
	var listed := {
		near_wood: _extended(Vector3(3000.0, 0.0, 0.0), [200.0, -300.0, 700.0, -100.0]),
		far_wood: _extended(Vector3(10240.0, 0.0, 0.0), [10240.0, -512.0, 10752.0, 0.0]),
	}
	assert_array(ContextField.select_tiles(Vector3.ZERO, listed, 2500.0)).contains_exactly([near_wood])


func test_the_distance_to_an_extent_is_zero_inside_it_and_a_listing_without_one_keeps_the_tile_square() -> void:
	assert_float(ContextField.distance_to_extent(Vector3(10.0, 0.0, -10.0), [0.0, -50.0, 50.0, 0.0])).is_equal(0.0)
	var square := {"origin": Vector3(1000.0, 0.0, 0.0), "edge_m": 512.0, "digest": "d", "extent": []}
	assert_float(ContextField.distance_of(Vector3.ZERO, square)).is_equal_approx(1000.0, 0.001)


func test_a_listing_where_only_the_vegetation_digests_changed_refetches_only_the_vegetation_tiles() -> void:
	var field: ContextField = auto_free(ContextField.new())
	var buildings := ContextField.key_of("buildings", 1, 1)
	var wood := ContextField.key_of("vegetation", 1, 1)
	var water := ContextField.key_of("water", 1, 1)
	field._apply_listing({
		buildings: _extended(Vector3.ZERO, [], "b1"),
		wood: _extended(Vector3.ZERO, [], "v1"),
		water: _extended(Vector3.ZERO, [], "w1"),
	})
	for key: Vector3i in [buildings, wood, water]:
		var attached: ContextTile = auto_free(ContextTile.new())
		attached.digest = String(field._listed[key]["digest"])
		field._tiles[key] = attached
	field._apply_listing({
		buildings: _extended(Vector3.ZERO, [], "b1"),
		wood: _extended(Vector3.ZERO, [], "v2"),
		water: _extended(Vector3.ZERO, [], "w1"),
	})
	assert_bool(field._needs_fetch(wood)).is_true()
	assert_bool(field._needs_fetch(buildings)).is_false()
	assert_bool(field._needs_fetch(water)).is_false()


func test_a_thinned_woodland_shows_the_notice_until_vegetation_is_hidden_and_a_refused_building_outranks_it() -> void:
	var messages: Array[String] = []
	var capture := func(text: String) -> void: messages.append(text)
	EventBus.status_message.connect(capture)
	Session.layers().define("buildings", "Buildings")
	Session.layers().define("vegetation", "Vegetation")
	Session.layers().set_visible("buildings", true)
	Session.layers().set_visible("vegetation", true)
	var field: ContextField = auto_free(ContextField.new())
	var wood: ContextTile = auto_free(ContextTile.new())
	wood.thinned = true
	field._tiles[ContextField.key_of("vegetation", 0, 0)] = wood
	field._report_status()
	assert_str(messages[messages.size() - 1]).is_equal(ContextField.thinned_message())
	field._refused[ContextField.key_of("buildings", 0, 0)] = true
	field._report_status()
	assert_str(messages[messages.size() - 1]).is_equal(ContextField.refusal_message(1))
	field._refused.clear()
	Session.layers().set_visible("vegetation", false)
	field._report_status()
	assert_str(messages[messages.size() - 1]).is_equal("")
	Session.layers().set_visible("vegetation", true)
	EventBus.status_message.disconnect(capture)


func test_a_woodland_names_its_canopy_height_and_rule_in_words() -> void:
	var info := {"height_m": 9.0, "height_rule": "default", "trees": 14}
	assert_str(InspectorPanel.height_text(info, "Canopy height")).is_equal(
		"Canopy height 9.0 m: a default; the source gives no height")
	assert_bool(InspectorPanel.budget_refused(info)).is_false()


func test_a_lake_names_its_level_and_rule_in_words_for_each_rule_and_terrain() -> void:
	assert_str(InspectorPanel.level_text({"level_y": 201.3, "level_rule": "shore", "inputs": {"terrain": "bare"}}, 0.0)).is_equal(
		"Level 201.3 m: from its shore on the bare ground")
	assert_str(InspectorPanel.level_text({"level_y": 201.3, "level_rule": "shore", "inputs": {"terrain": "surface"}}, 0.0)).is_equal(
		"Level 201.3 m: from its shore on the surface model")
	assert_str(InspectorPanel.level_text({"level_y": 201.3, "level_rule": "anchor", "inputs": {}}, 0.0)).is_equal(
		"Level 201.3 m: from the terrain at its anchor point")
	assert_str(InspectorPanel.level_text({"level_y": 0.0, "level_rule": "none", "inputs": {}}, 201.3)).is_equal(
		"Level 201.3 m: at the project's base height: no terrain lies under it")


func test_a_lake_card_handles_missing_or_null_inputs() -> void:
	assert_str(InspectorPanel.level_text({"level_y": 201.3, "level_rule": "shore"}, 0.0)).is_equal("Level 201.3 m: from its shore")
	assert_str(InspectorPanel.level_text({"level_y": 201.3, "level_rule": "shore", "inputs": null}, 0.0)).is_equal(
		"Level 201.3 m: from its shore")


func test_a_watercourse_names_its_width_rule_in_words() -> void:
	assert_str(InspectorPanel.width_text({"width_m": 3.0, "width_rule": "attribute"})).is_equal(
		"Width 3.0 m: from the source's width attribute")
	assert_str(InspectorPanel.width_text({"width_m": 1.5, "width_rule": "default"})).is_equal(
		"Width 1.5 m: the default for its subclass")


func test_a_point_or_row_the_tree_budget_refused_says_so_and_a_tree_or_a_woodland_with_none_does_not() -> void:
	assert_bool(InspectorPanel.budget_refused({"crown_m": 0.0, "height_rule": "", "trees": 0})).is_true()
	assert_bool(InspectorPanel.budget_refused({"length_m": 40.0, "trees": 0})).is_true()
	assert_bool(InspectorPanel.budget_refused({"crown_m": 4.0, "height_rule": "default", "trees": 1})).is_false()
	assert_bool(InspectorPanel.budget_refused({"length_m": 40.0, "trees": 12})).is_false()
	var budget := InspectorPanel.vegetation_rows({"crown_m": 0.0, "height_rule": "", "trees": 0})
	assert_str(String(budget[0]["text"])).is_equal("Not drawn: this tile's tree budget is full.")


# --- Part B fix round 1: the extent's axes, the listing's extent, the thinned path and the tree card --------------------

func test_the_distance_to_an_extent_counts_the_z_axis_on_both_sides() -> void:
	# A box wider than it is deep, so the x and z maxima differ and a swapped term shows.
	var extent := [0.0, 0.0, 20.0, 10.0]
	# North of the box (z past its max of 10), inside it on x: five metres.
	assert_float(ContextField.distance_to_extent(Vector3(5.0, 0.0, 15.0), extent)).is_equal_approx(5.0, 0.0001)
	# South of the box (z before its min), inside it on x: four metres.
	assert_float(ContextField.distance_to_extent(Vector3(5.0, 0.0, -4.0), extent)).is_equal_approx(4.0, 0.0001)
	# Past the north-east corner (x past 20, z past 10): a 3-4-5 triangle.
	assert_float(ContextField.distance_to_extent(Vector3(23.0, 0.0, 14.0), extent)).is_equal_approx(5.0, 0.0001)


func test_the_listing_reads_the_extent_each_tile_gives() -> void:
	var listed := ContextField.listing_of({"tiles": [
		{"kind": "vegetation", "tx": 1, "ty": 2, "edge_m": 512.0, "origin": [0.0, 0.0, 0.0], "digest": "d", "extent": [1.0, 2.0, 3.0, 4.0]},
		{"kind": "water", "tx": 1, "ty": 2, "edge_m": 512.0, "origin": [0.0, 0.0, 0.0], "digest": "w"},
	]})
	assert_array(listed[ContextField.key_of("vegetation", 1, 2)]["extent"]).is_equal([1.0, 2.0, 3.0, 4.0])
	assert_array(listed[ContextField.key_of("water", 1, 2)]["extent"]).is_empty()


func test_the_thinned_notice_wording_is_the_one_the_task_gives() -> void:
	assert_str(ContextField.thinned_message()).is_equal(
		"Some trees are not drawn: a tile's tree budget is full. A wider tree spacing at import uses fewer trees, so all of them fit.")


func test_an_unthinned_vegetation_tile_shows_no_notice() -> void:
	var messages: Array[String] = []
	var capture := func(text: String) -> void: messages.append(text)
	EventBus.status_message.connect(capture)
	Session.layers().define("vegetation", "Vegetation")
	Session.layers().set_visible("vegetation", true)
	var field: ContextField = auto_free(ContextField.new())
	field._tiles[ContextField.key_of("vegetation", 0, 0)] = auto_free(ContextTile.new())
	field._report_status()
	assert_array(messages).is_empty()
	EventBus.status_message.disconnect(capture)


func test_a_reply_that_says_thinned_reaches_the_tile_and_its_notice_without_a_hand_set_flag() -> void:
	var messages: Array[String] = []
	var capture := func(text: String) -> void: messages.append(text)
	EventBus.status_message.connect(capture)
	Session.layers().define("vegetation", "Vegetation")
	Session.layers().set_visible("vegetation", true)
	var field := _field_at_camera(1)
	var key := ContextField.key_of("vegetation", 0, 0)
	field._listed = {key: _entry(Vector3.ZERO)}
	var envelope := IpcEnvelope.new()
	envelope.result = {"origin": [0.0, 0.0, 0.0], "objects": [], "surfaces": [], "instances": [], "thinned": true}
	field._start_job(key, envelope, 1)
	var task_id: int = field._jobs.keys()[0]
	WorkerThreadPool.wait_for_task_completion(task_id)
	var job: Dictionary = field._jobs[task_id]
	field._jobs.erase(task_id)
	field._install(job)
	var tile := field.tile_at(key)
	assert_bool(tile.thinned).is_true()
	field._report_status()
	assert_str(messages[messages.size() - 1]).is_equal(ContextField.thinned_message())
	EventBus.status_message.disconnect(capture)


func test_a_tree_card_names_its_height_rule_in_words_with_no_brackets_and_its_count() -> void:
	# A tree's summary has no `inputs` (ipc.md, context.mesh): its rule is named alone, never with "( = )" or "0 of 0".
	var tree := {"height_m": 9.0, "height_rule": "attribute", "crown_m": 2.0, "trees": 1}
	var rows := InspectorPanel.vegetation_rows(tree)
	assert_int(rows.size()).is_equal(2)
	assert_str(rows[0]["text"]).is_equal("Height 9.0 m: from the source's height attribute")
	assert_str(rows[0]["caption"]).is_equal("")
	assert_str(rows[1]["text"]).is_equal("1")
	assert_str(rows[1]["caption"]).is_equal("Trees")
	var surfaced := {"height_m": 6.5, "height_rule": "surface", "crown_m": 1.5, "trees": 1}
	assert_str(InspectorPanel.vegetation_rows(surfaced)[0]["text"]).is_equal("Height 6.5 m: measured from the surface model")


func test_a_woodland_card_keeps_its_canopy_caption_and_its_inputs_and_a_null_inputs_does_not_raise() -> void:
	var wood := {"height_m": 22.0, "height_rule": "attribute", "inputs": {"attribute": "height", "value": "22 m"}, "trees": 783}
	var rows := InspectorPanel.vegetation_rows(wood)
	assert_str(rows[0]["text"]).is_equal("Canopy height 22.0 m: from the source's height attribute (height = 22 m)")
	assert_str(InspectorPanel.height_text({"height_m": 3.0, "height_rule": "attribute", "inputs": null})).is_equal(
		"Height 3.0 m: from the source's height attribute")


## Review fix 2 (F8): a scrub card counts "Shrubs"; every other vegetation subclass keeps "Trees".
func test_a_scrub_card_counts_shrubs_and_every_other_subclass_counts_trees() -> void:
	var scrub := {"subclass": "scrub", "height_m": 3.0, "height_rule": "default", "inputs": {}, "trees": 40}
	var scrub_rows := InspectorPanel.vegetation_rows(scrub)
	assert_str(String(scrub_rows[scrub_rows.size() - 1]["caption"])).is_equal("Shrubs")
	assert_str(scrub_rows[scrub_rows.size() - 1]["text"]).is_equal("40")
	for subclass: String in ["wood", "tree", ""]:
		var other := {"subclass": subclass, "height_m": 18.0, "height_rule": "default", "inputs": {}, "trees": 40}
		var other_rows := InspectorPanel.vegetation_rows(other)
		assert_str(String(other_rows[other_rows.size() - 1]["caption"])).is_equal("Trees")


func test_a_tree_the_budget_refused_says_so_in_place_of_its_height_and_count() -> void:
	var refused := {"height_m": 0.0, "height_rule": "", "crown_m": 1.0, "trees": 0}
	var rows := InspectorPanel.vegetation_rows(refused)
	assert_int(rows.size()).is_equal(1)
	assert_str(String(rows[0]["key"])).is_equal("budget")
	assert_str(rows[0]["text"]).is_equal("Not drawn: this tile's tree budget is full.")


# --- Part C: the attribution entries, the attached sources, the statistics and the settled state ----------------------------------

static func _source(id: String, kind: String, format: String, licence: String = "", attribution: String = "") -> Dictionary:
	return {"id": id, "kind": kind, "name": "Source " + id, "format_id": format, "attribution": attribution, "licence": licence}


func test_the_entry_of_an_osm_source_carries_the_client_copyright_link_and_no_other_source_does() -> void:
	var sources: Array[Dictionary] = [
		_source("osm", "buildings", "osm-xml", "ODbL", "Synthetic sample"),
		_source("zab", "vegetation", "geojson", "CC BY 4.0", "ČÚZK"),
	]
	var entries := ContextField.source_entries(["osm", "zab"], sources)
	assert_int(entries.size()).is_equal(2)
	assert_str(String(entries[0]["link"])).is_equal("https://www.openstreetmap.org/copyright")
	assert_str(String(entries[0]["name"])).is_equal("Source osm")
	assert_str(String(entries[0]["licence"])).is_equal("ODbL")
	assert_bool(entries[1].has("link")).is_false()


func test_a_source_that_is_not_osm_has_no_link_even_when_its_licence_or_attribution_names_a_url() -> void:
	var sources: Array[Dictionary] = [_source("other", "water", "geojson", "see https://www.openstreetmap.org/copyright", "https://example.invalid/credit")]
	var entries := ContextField.source_entries(["other"], sources)
	assert_int(entries.size()).is_equal(1)
	assert_bool(entries[0].has("link")).is_false()
	assert_int(int(entries[0]["overlay_index"])).is_equal(-1)


func test_a_terrain_or_imagery_source_is_not_a_context_entry_and_an_unattached_one_is_left_out() -> void:
	var sources: Array[Dictionary] = [_source("t", "terrain", "landxml-surface"), _source("i", "imagery", "geotiff"), _source("b", "buildings", "geojson")]
	var entries := ContextField.source_entries(["t", "i", "b"], sources)
	assert_int(entries.size()).is_equal(1)
	assert_str(String(entries[0]["source_id"])).is_equal("b")
	assert_array(ContextField.source_entries([], sources)).is_empty()


func test_the_attached_source_ids_are_those_of_the_attached_tiles_each_once() -> void:
	var field := _field_at_camera(4)
	var one: ContextTile = auto_free(ContextTile.new())
	one.setup("buildings", 0, 0, 1, PackedFloat64Array([0.0, 0.0, 0.0]), [{"source_id": "a"}, {"source_id": "b"}])
	var two: ContextTile = auto_free(ContextTile.new())
	two.setup("water", 1, 0, 1, PackedFloat64Array([0.0, 0.0, 0.0]), [{"source_id": "b"}, {"source_id": "w"}])
	field._tiles[ContextField.key_of("buildings", 0, 0)] = one
	field._tiles[ContextField.key_of("water", 1, 0)] = two
	assert_array(field.attached_source_ids()).is_equal(["a", "b", "w"])


func test_the_statistics_count_the_tiles_their_cells_and_their_long_surfaces() -> void:
	var field := _field_at_camera(4)
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.long_surfaces = 2
	field._tiles[ContextField.key_of("vegetation", 0, 0)] = tile
	var stats := field.statistics()
	assert_int(int(stats["tiles"])).is_equal(1)
	assert_int(int(stats["cells"])).is_equal(0)
	assert_int(int(stats["long_surfaces"])).is_equal(2)


func test_a_field_not_yet_listed_is_not_settled_and_one_with_nothing_wanted_is_settled() -> void:
	var field := _field_at_camera(4)
	assert_bool(field.settled()).is_false()
	field._relist_wanted = false
	assert_bool(field.settled()).is_true()
	var key := ContextField.key_of("buildings", 0, 0)
	field._listed = {key: _entry(Vector3(0, 0, 0))}
	field._selected = {key: true}
	assert_bool(field.settled()).is_false()
	field._pending[key] = true
	assert_bool(field.settled()).is_false()
	field._pending = {}
	var attached: ContextTile = auto_free(ContextTile.new())
	attached.digest = "d"
	field._tiles[key] = attached
	assert_bool(field.settled()).is_true()
	attached.digest = "old"
	assert_bool(field.settled()).is_false()


static func _named_source(id: String, name: String) -> Dictionary:
	return {"id": id, "name": name, "kind": "buildings", "attribution": "", "licence": "", "format_id": ""}


## F04: a source renamed while its tiles are attached is credited under its new name on the next publish of the source list change.
func test_a_source_renamed_while_its_tiles_are_attached_is_credited_under_its_new_name() -> void:
	var field: ContextField = auto_free(ContextField.new())
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("buildings", 0, 0, 1, PackedFloat64Array([0.0, 0.0, 0.0]), [{"source_id": "src-a"}])
	field._tiles[ContextField.key_of("buildings", 0, 0)] = tile
	# The field is not in the tree, so its _ready does not connect it: the test connects the handler and emits the bus signal.
	EventBus.source_list_changed.connect(field._on_source_list_changed)
	Session._sources.assign([_named_source("src-a", "Old name")])
	EventBus.source_list_changed.emit()
	assert_bool(field._sources_dirty).is_true()
	field._publish_sources()
	assert_str(String(Session.data_sources()[0]["name"])).is_equal("Old name")
	Session._sources.assign([_named_source("src-a", "New name")])
	EventBus.source_list_changed.emit()
	field._publish_sources()
	assert_str(String(Session.data_sources()[0]["name"])).is_equal("New name")
	EventBus.source_list_changed.disconnect(field._on_source_list_changed)
	Session._sources.clear()

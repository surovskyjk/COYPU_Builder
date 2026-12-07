extends GdUnitTestSuite
## ContextField unit tests (T-155, Part A and the review's decisions): the pure selection, the LRU order, the backoff, the refusal
## wording, the attach rules (a job of an older revision or digest is dropped; at most two attach a frame) and the height wording of
## the Inspector card. No backend: the field's streaming is covered by the live suite (tests/integration/test_context_field.gd).


## A listing entry: the origin, the edge of the tile and its digest.
static func _entry(origin: Vector3, digest: String = "d", edge: float = 512.0) -> Dictionary:
	return {"origin": origin, "edge_m": edge, "digest": digest}


static func _job(key: Vector3i, revision: int, digest: String) -> Dictionary:
	return {
		"key": key, "revision": revision, "digest": digest, "origin": Vector3.ZERO,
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

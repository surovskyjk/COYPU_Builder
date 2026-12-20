extends GdUnitTestSuite
## T-250 contract 6 (F218): a capture shot's terrain wait reads [method TerrainField.settled_where_loadable], as the view's settling
## does. A field whose selection holds tiles with nothing to load is never [method TerrainField.settled], so a wait on that never ends.


## A terrain field whose selection holds a tile with nothing to load: settled where loadable, not settled.
class GapsField extends TerrainField:
	func settled() -> bool:
		return false

	func settled_where_loadable() -> bool:
		return true


## A terrain field with a tile still loading: neither.
class LoadingField extends TerrainField:
	func settled() -> bool:
		return false

	func settled_where_loadable() -> bool:
		return false


func test_a_field_with_tiles_that_have_nothing_to_load_ends_the_wait() -> void:
	var field: TerrainField = auto_free(GapsField.new())
	assert_bool(CaptureDriver.terrain_done(field)).is_true()


func test_a_field_with_a_tile_loading_keeps_the_wait() -> void:
	var field: TerrainField = auto_free(LoadingField.new())
	assert_bool(CaptureDriver.terrain_done(field)).is_false()


# --- T-251 contract 2: a wait that follows progress -----------------------------------------------------------------

## A terrain field that drapes one more tile every `every_ms` of the fake clock, and is done once `done_after` drapes are in. With
## `every_ms` 0 it never progresses.
class DrapingField extends TerrainField:
	var drapes := 0
	var done_after := -1

	func settled() -> bool:
		return false

	func settled_where_loadable() -> bool:
		return done_after >= 0 and drapes >= done_after

	func imagery_drapes() -> int:
		return drapes


## The fake clock and frame of a wait: each step is one second, and the field drapes a tile every `every_ms`.
class FakeWait extends RefCounted:
	var field: DrapingField
	var every_ms := 0
	var now := 0
	var steps := 0

	func _init(drawn: DrapingField, every: int) -> void:
		field = drawn
		every_ms = every

	func now_ms() -> int:
		return now

	func step() -> void:
		now += 1000
		steps += 1
		if every_ms > 0 and now % every_ms == 0:
			field.drapes += 1


func test_a_wait_that_progresses_past_60_s_succeeds() -> void:
	var field: DrapingField = auto_free(DrapingField.new())
	field.done_after = 9  # a tile every 10 s: done at 90 s, past the old fixed 60 s
	var wait := FakeWait.new(field, 10000)
	var failed := await CaptureDriver.await_terrain(field, wait.now_ms, wait.step)
	assert_str(failed).is_empty()
	assert_int(wait.now).is_equal(90000)


func test_a_wait_with_no_progress_for_30_s_fails_with_what_it_waits_for() -> void:
	var field: DrapingField = auto_free(DrapingField.new())
	var wait := FakeWait.new(field, 0)
	var failed := await CaptureDriver.await_terrain(field, wait.now_ms, wait.step)
	assert_str(failed).contains("no tile listed, attached or draped for 30 s")
	assert_str(failed).contains("imagery 0 queued 0 in flight")
	assert_int(wait.now).is_between(30000, 32000)


func test_a_stall_is_counted_from_the_last_progress() -> void:
	var field: DrapingField = auto_free(DrapingField.new())
	var wait := FakeWait.new(field, 0)
	var first := func() -> void:
		wait.step()
		if wait.now == 20000:
			field.drapes += 1  # one drape at 20 s, then nothing
	var failed := await CaptureDriver.await_terrain(field, wait.now_ms, first)
	assert_str(failed).contains("for 30 s")
	assert_int(wait.now).is_between(50000, 52000)


func test_a_wait_that_keeps_progressing_ends_at_its_hang_guard() -> void:
	var field: DrapingField = auto_free(DrapingField.new())
	var wait := FakeWait.new(field, 10000)  # never done
	var failed := await CaptureDriver.await_terrain(field, wait.now_ms, wait.step)
	assert_str(failed).contains("within 300 s in all")
	assert_int(wait.now).is_between(300000, 302000)


func test_the_hang_guard_and_the_stall_limit_are_fixed_and_unscaled() -> void:
	assert_float(CaptureDriver.TERRAIN_STALL_S).is_equal(30.0)
	assert_float(CaptureDriver.TERRAIN_WAIT_GUARD_S).is_equal(300.0)


func test_a_field_already_done_ends_the_wait_without_a_step() -> void:
	var field: DrapingField = auto_free(DrapingField.new())
	field.done_after = 0
	var wait := FakeWait.new(field, 0)
	var failed := await CaptureDriver.await_terrain(field, wait.now_ms, wait.step)
	assert_str(failed).is_empty()
	assert_int(wait.steps).is_equal(0)

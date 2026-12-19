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

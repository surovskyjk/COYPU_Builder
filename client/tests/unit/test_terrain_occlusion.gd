extends GdUnitTestSuite
## The terrain hides a pick (T-262, contract 4; acceptance criterion 6). Real [TerrainTile]s, 128 m on an edge, are placed through
## [Origin] with the render origin moved kilometres from the base point; a scripted pick source stands for the corridor's surfaces.
## The references are closed forms: a ray on a plane of known heights meets it where the plane's equation says.

const ORIGIN := Vector3(4200.0, 0.0, -3100.0)
## The tile's anchor, base-relative in Godot axes, near the origin.
const ANCHOR := Vector3(4100.0, 180.0, -3000.0)
const EDGE_M := 128.0
const LEVEL_M := 10.0  # the flat tile's height above its anchor
const TOL := 1e-3

var _defined := false


func before_test() -> void:
	Origin.shift_to(ORIGIN.x, ORIGIN.y, ORIGIN.z)
	_defined = Session.layers().layers().any(func(layer: Dictionary) -> bool: return String(layer.get("layer_id", "")) == TerrainField.LAYER_ID)
	if not _defined:
		Session.layers().define(TerrainField.LAYER_ID, "Terrain")
	Session.layers().set_visible(TerrainField.LAYER_ID, true)
	Session.layers().set_opacity(TerrainField.LAYER_ID, 1.0)


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.selection().clear()
	if not _defined:
		Session.layers().undefine(TerrainField.LAYER_ID)
	else:
		Session.layers().set_visible(TerrainField.LAYER_ID, true)
		Session.layers().set_opacity(TerrainField.LAYER_ID, 1.0)


## A tile at `anchor` whose height at column c and row r is `height.call(c, r)`.
func _tile(height: Callable, anchor: Vector3 = ANCHOR) -> TerrainTile:
	var heights := PackedFloat32Array()
	heights.resize(HeightfieldMesh.SAMPLES)
	for r in HeightfieldMesh.SIDE:
		for c in HeightfieldMesh.SIDE:
			heights[r * HeightfieldMesh.SIDE + c] = float(height.call(c, r))
	var tile := TerrainTile.new()
	add_child(tile)
	auto_free(tile)
	tile.setup(Vector3i(0, 0, 0), PackedFloat64Array([anchor.x, anchor.y, anchor.z]), EDGE_M, 1, heights)
	return tile


func _flat() -> TerrainTile:
	return _tile(func(_c: int, _r: int) -> float: return LEVEL_M)


## The render point of a tile-local point of the tile at `anchor`: base-relative, then through [Origin].
static func _render(local: Vector3, anchor: Vector3 = ANCHOR) -> Vector3:
	return Origin.local_of(PackedFloat64Array([anchor.x + local.x, anchor.y + local.y, anchor.z + local.z]))


func test_a_vertical_ray_meets_a_flat_tile_at_its_height_with_the_origin_kilometres_away() -> void:
	var tile := _flat()
	var above := _render(Vector3(30.3, 50.0, -70.7))
	assert_float(TerrainOcclusion.tile_hit_t(tile, above, Vector3.DOWN)).is_equal_approx(40.0, TOL)
	# outside the tile's footprint, and short of the ground, nothing
	assert_float(TerrainOcclusion.tile_hit_t(tile, _render(Vector3(-5.0, 50.0, -10.0)), Vector3.DOWN)).is_equal(INF)
	assert_float(TerrainOcclusion.tile_hit_t(tile, above, Vector3.DOWN, 39.0)).is_equal(INF)
	assert_float(TerrainOcclusion.tile_hit_t(tile, above, Vector3.UP)).is_equal(INF)
	# the origin moves a kilometre: the tile follows, and the ray from the same base point meets it at the same distance
	Origin.shift_to(ORIGIN.x + 1000.0, ORIGIN.y, ORIGIN.z - 1000.0)
	assert_float(TerrainOcclusion.tile_hit_t(tile, _render(Vector3(30.3, 50.0, -70.7)), Vector3.DOWN)).is_equal_approx(40.0, TOL)


func test_an_oblique_ray_meets_a_sloping_tile_where_the_plane_says() -> void:
	# heights rise 0.25 m per metre east (x) and 0.1 m per metre north (-z): h = 2 + 0.25 x + 0.1 n, with n = -z
	var step := EDGE_M / HeightfieldMesh.CELLS
	var tile := _tile(func(c: int, r: int) -> float: return 2.0 + 0.25 * c * step + 0.1 * r * step)
	var from_local := Vector3(5.0, 60.0, -5.0)
	var direction := Vector3(0.6, -0.5, -0.62).normalized()
	# o + t d on the plane: (o.y + t d.y) = 2 + 0.25 (o.x + t d.x) + 0.1 (-(o.z + t d.z))
	var t := (2.0 + 0.25 * from_local.x - 0.1 * from_local.z - from_local.y) / (direction.y - 0.25 * direction.x + 0.1 * direction.z)
	assert_float(TerrainOcclusion.tile_hit_t(tile, _render(from_local), direction)).is_equal_approx(t, TOL)


func test_a_cell_without_heights_lets_the_ray_through_as_the_mesh_has_no_triangle_there() -> void:
	var tile := _tile(func(c: int, r: int) -> float: return NAN if c >= 10 and c <= 20 and r >= 10 and r <= 20 else LEVEL_M)
	assert_float(TerrainOcclusion.tile_hit_t(tile, _render(Vector3(15.5, 50.0, -15.5)), Vector3.DOWN)).is_equal(INF)
	assert_float(TerrainOcclusion.tile_hit_t(tile, _render(Vector3(25.5, 50.0, -15.5)), Vector3.DOWN)).is_equal_approx(40.0, TOL)


func test_the_terrain_hides_only_when_its_layer_is_shown_at_half_opacity_or_more() -> void:
	var tile := _flat()
	var occlusion := TerrainOcclusion.new(func() -> Array: return [tile])
	var above := _render(Vector3(64.0, 50.0, -64.0))
	assert_float(occlusion.hit_t(above, Vector3.DOWN)).is_equal_approx(40.0, TOL)
	Session.layers().set_opacity(TerrainField.LAYER_ID, 0.49)
	assert_float(occlusion.hit_t(above, Vector3.DOWN)).is_equal(INF)
	Session.layers().set_opacity(TerrainField.LAYER_ID, 0.5)
	assert_float(occlusion.hit_t(above, Vector3.DOWN)).is_equal_approx(40.0, TOL)
	Session.layers().set_visible(TerrainField.LAYER_ID, false)
	assert_float(occlusion.hit_t(above, Vector3.DOWN)).is_equal(INF)
	Session.layers().set_visible(TerrainField.LAYER_ID, true)
	tile.visible = false
	assert_float(occlusion.hit_t(above, Vector3.DOWN)).is_equal(INF)


## A picker whose one source is a surface `depth` metres under the flat tile's top (a negative depth: above it), on the ray from 40 m
## above the ground; and the occlusion of that tile.
func _picker(depth: float) -> Array:
	var tile := _flat()
	var occlusion := TerrainOcclusion.new(func() -> Array: return [tile])
	var field: ContextField = auto_free(ContextField.new())
	var picker: ContextPicker = auto_free(ContextPicker.new())
	picker.setup(field)
	picker.set_occluder(occlusion.hit_t)
	picker.add_source(func(_from: Vector3, _direction: Vector3) -> Dictionary:
		return {"t": 40.0 + depth, "select": func() -> void: Session.selection().select(SelectionState.KIND_STRUCTURE, "buried")})
	return [picker, occlusion]


## Acceptance criterion 6: a ray over a corridor surface buried under the terrain selects nothing, and a selection made before is
## cleared, as on empty ground; with the terrain hidden, or below half opacity, the same ray selects the surface.
func test_a_buried_surface_is_not_selected_until_the_terrain_is_hidden() -> void:
	var made := _picker(3.0)
	var picker: ContextPicker = made[0]
	var above := _render(Vector3(64.0, 50.0, -64.0))
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "before")
	picker.click_ray(above, Vector3.DOWN)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_NONE))
	Session.layers().set_visible(TerrainField.LAYER_ID, false)
	picker.click_ray(above, Vector3.DOWN)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_STRUCTURE))
	assert_str(Session.selection().id()).is_equal("buried")
	Session.selection().clear()
	Session.layers().set_visible(TerrainField.LAYER_ID, true)
	Session.layers().set_opacity(TerrainField.LAYER_ID, 0.35)
	picker.click_ray(above, Vector3.DOWN)
	assert_str(Session.selection().id()).is_equal("buried")


func test_a_surface_above_the_terrain_or_on_it_is_selected() -> void:
	for depth: float in [-2.0, 0.0, TerrainOcclusion.BEHIND_SLACK_M * 0.5]:
		Session.selection().clear()
		var made := _picker(depth)
		(made[0] as ContextPicker).click_ray(_render(Vector3(64.0, 50.0, -64.0)), Vector3.DOWN)
		assert_str(Session.selection().id()).append_failure_message("depth %s" % depth).is_equal("buried")


## The pick's cost per click: an oblique ray, low over nine tiles, walked until it meets the ground 470 m on. The median must stay
## within 2 ms.
func test_the_occlusion_of_a_long_oblique_ray_over_nine_tiles_costs_little() -> void:
	var tiles: Array = []
	for i in 3:
		for j in 3:
			# one plane over the nine tiles: 0.02 m per metre east and per metre north
			var anchor := ANCHOR + Vector3(EDGE_M * i, 0.0, -EDGE_M * j)
			var first := HeightfieldMesh.CELLS * (i + j)
			tiles.append(_tile(func(c: int, r: int) -> float: return 0.02 * float(first + c + r), anchor))
	var occlusion := TerrainOcclusion.new(func() -> Array: return tiles)
	var from := _render(Vector3(1.0, 30.0, -1.0))
	var direction := Vector3(1.0, -0.05, -1.0).normalized()
	var times: Array = []
	var t := INF
	for k in 15:
		var started := Time.get_ticks_usec()
		t = occlusion.hit_t(from, direction, 600.0)
		times.append(float(Time.get_ticks_usec() - started) / 1000.0)
	assert_float(t).is_less(600.0)
	TimingBudget.assert_within_budget(self, times, 2.0, "the terrain's occlusion of one click")

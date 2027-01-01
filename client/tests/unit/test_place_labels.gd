extends GdUnitTestSuite
## The names in the 3D view (T-275, acceptance criterion 2): the labels' places with the render origin shifted by kilometres, the overlap
## rule and its hysteresis, the limit, the categories' switches, the terrain, the tracks' names and kilometres, adding, picking and editing.

const SIZE := Vector2i(1280, 720)
const FAR := [152340.25, 12.5, -98765.5]  # base-relative: 180 km from the base point
const FRAME_S := 1.0 / 60.0
const FRAME_BUDGET_MS := 0.5

var _world: SubViewport
var _camera: Camera3D
var _calls: Array[Dictionary] = []
var _replies := {}  # method -> result


## A terrain that hides the points named.
class _Hill:
	extends TerrainOcclusion

	var hidden := {}
	var rays := 0

	func hit_t(from: Vector3, direction: Vector3, max_t: float = INF) -> float:
		rays += 1
		for point: Vector3 in hidden:
			var way := point - from
			if way.normalized().dot(direction) > 0.99999:
				return minf(max_t, way.length()) * 0.5
		return INF


## A tool of another editor.
class _OtherTool:
	extends RefCounted

	var on := true

	func is_active() -> bool:
		return on


func before_test() -> void:
	_calls.clear()
	_replies.clear()
	Session.selection().clear()
	_world = auto_free(SubViewport.new())
	_world.size = SIZE
	add_child(_world)
	_camera = Camera3D.new()
	_camera.far = 100000.0
	_world.add_child(_camera)


func after_test() -> void:
	Session.selection().clear()
	Origin.shift_to(0.0, 0.0, 0.0)


func _layer() -> LabelLayer:
	var layer := LabelLayer.new()
	layer.setup(func() -> Camera3D: return _camera)
	_world.add_child(layer)
	layer.set_process(false)
	await get_tree().process_frame
	assert_vector(layer.size).is_equal(Vector2(SIZE))
	return layer


func _item(key: String, at: Array, category := LabelItem.PLACE, importance := 2) -> LabelItem:
	var item := LabelItem.new()
	item.key = key
	item.text = key
	item.category = category
	item.position = PackedFloat64Array(at)
	item.importance = importance
	item.height_m = 8.0
	return item


## Runs the layer until nothing changes.
func _settle(layer: LabelLayer) -> void:
	for i in 600:
		layer.step(FRAME_S, _camera)
		if layer.is_settled():
			return
	fail("the layer did not settle in 600 frames")


func _look(from: Vector3, at: Vector3) -> void:
	_camera.position = from
	_camera.look_at(at)


func _assert_none_overlap(layer: LabelLayer) -> void:
	var rects: Array = layer.shown_rects().values()
	for i in rects.size():
		for j in range(i + 1, rects.size()):
			assert_bool((rects[i] as Rect2).intersects(rects[j])).override_failure_message("two cards overlap: %s, %s" % [rects[i], rects[j]]).is_false()


# --- the place ------------------------------------------------------------------------------------------------------

func test_a_label_stands_on_its_place_with_the_origin_shifted_by_kilometres() -> void:
	var layer := await _layer()
	Origin.shift_to(FAR[0] - 300.0, 0.0, FAR[2] + 200.0)
	var place := Origin.local_of(PackedFloat64Array(FAR))
	assert_float(place.length()).is_less(400.0)
	_look(place + Vector3(60.0, 40.0, 90.0), place + Vector3(3.0, 0.0, 2.0))
	layer.set_items([_item("far", FAR)] as Array[LabelItem])
	_settle(layer)
	var expected := _camera.unproject_position(place)
	assert_vector(layer.anchor_of("far")).is_equal_approx(expected, Vector2(0.05, 0.05))
	var rect: Rect2 = layer.shown_rects()["far"]
	assert_float(rect.position.x).is_greater(expected.x - LabelLayer.MEET_PX)  # to the right of its place
	assert_float(rect.end.y).is_less(expected.y - LabelLayer.LEADER_MIN_PX + 1.0)
	# The origin moves on: the camera and the label move with it, and the label stays where it was on the screen.
	var before := Origin.render_origin()
	Origin.shift_to(FAR[0] + 1500.0, 0.0, FAR[2] - 900.0)
	var after := Origin.render_origin()
	_camera.position -= Vector3(after[0] - before[0], after[1] - before[1], after[2] - before[2])
	_settle(layer)
	assert_vector(layer.anchor_of("far")).is_equal_approx(expected, Vector2(0.2, 0.2))


func test_the_leader_ends_above_the_place_and_keeps_its_length_within_limits() -> void:
	var layer := await _layer()
	var item := _item("a", [0.0, 0.0, 0.0])
	_look(Vector3(0.0, 5.0, 12.0), Vector3(0.0, 4.0, 0.0))
	layer.set_items([item] as Array[LabelItem])
	_settle(layer)
	var rect: Rect2 = layer.shown_rects().get("a", Rect2())
	assert_float((layer.anchor_of("a") as Vector2).y - rect.end.y).is_equal_approx(LabelLayer.LEADER_MAX_PX, 1.0)
	_look(Vector3(0.0, 300.0, 1500.0), Vector3.ZERO)
	_settle(layer)
	rect = layer.shown_rects()["a"]
	assert_float((layer.anchor_of("a") as Vector2).y - rect.end.y).is_equal_approx(LabelLayer.LEADER_MIN_PX, 1.0)


# --- which labels show ----------------------------------------------------------------------------------------------

func test_the_more_important_label_stays_and_then_the_nearer() -> void:
	var layer := await _layer()
	_look(Vector3(0.0, 20.0, 200.0), Vector3.ZERO)
	layer.set_items([_item("minor", [0.0, 0.0, 10.0], LabelItem.KM, 1), _item("major", [0.0, 0.0, -10.0], LabelItem.KM, 3)] as Array[LabelItem])
	_settle(layer)
	assert_array(Array(layer.shown_keys())).is_equal(["major"])
	layer.set_items([_item("back", [0.0, 0.0, -60.0], LabelItem.KM), _item("front", [0.0, 0.0, 60.0], LabelItem.KM)] as Array[LabelItem])
	_settle(layer)
	assert_array(Array(layer.shown_keys())).is_equal(["front"])


## T-301: a kilometre under a track's name was crossed by the name's leader, which stands on the same place.
func test_no_leader_crosses_another_card() -> void:
	var layer := await _layer()
	_look(Vector3(0.0, 40.0, 120.0), Vector3.ZERO)
	var name_above := _item("name", [0.0, 0.0, 0.0], LabelItem.KM, 3)
	name_above.height_m = 30.0
	var chip := _item("chip", [0.0, 0.0, 0.0], LabelItem.KM, 1)
	chip.height_m = 1.0
	var beside := _item("beside", [60.0, 0.0, 0.0], LabelItem.PLACE, 2)
	layer.set_items([chip, beside, name_above] as Array[LabelItem])
	_settle(layer)
	var rects := layer.shown_rects()
	assert_array(rects.keys()).contains(["name", "beside"])
	for key: String in rects:
		var rect: Rect2 = rects[key]
		var foot: Vector2 = layer.anchor_of(key)
		var leader := LabelLayer.leader_of(foot, rect)
		for other: String in rects:
			if other != key:
				assert_bool(LabelLayer.crosses(leader, rects[other])).append_failure_message("%s's leader crosses %s" % [key, other]).is_false()
	assert_array(rects.keys()).not_contains(["chip"])


func test_a_shown_label_holds_its_place_against_one_of_the_same_rank() -> void:
	var layer := await _layer()
	var a := _item("a", [0.0, 0.0, 20.0], LabelItem.KM)
	var b := _item("b", [0.0, 0.0, -20.0], LabelItem.KM)
	_look(Vector3(0.0, 60.0, 400.0), Vector3.ZERO)
	layer.set_items([a, b] as Array[LabelItem])
	_settle(layer)
	assert_array(Array(layer.shown_keys())).is_equal(["a"])
	# From the other side `b` is the nearer one. It would win if neither were shown, but `a` is.
	_look(Vector3(0.0, 60.0, -400.0), Vector3.ZERO)
	_settle(layer)
	assert_array(Array(layer.shown_keys())).is_equal(["a"])
	var fresh := await _layer()
	fresh.set_items([a, b] as Array[LabelItem])
	_settle(fresh)
	assert_array(Array(fresh.shown_keys())).is_equal(["b"])


func test_no_two_cards_overlap_and_at_most_sixty_show() -> void:
	var layer := await _layer()
	var random := RandomNumberGenerator.new()
	random.seed = 275
	var many: Array[LabelItem] = []
	for i in 500:
		many.append(_item("n%d" % i, [random.randf_range(-900.0, 900.0), random.randf_range(0.0, 40.0), random.randf_range(-900.0, 900.0)],
			LabelItem.CATEGORIES[i % LabelItem.CATEGORIES.size()], 1 + i % 3))
	_look(Vector3(0.0, 700.0, 900.0), Vector3.ZERO)
	layer.set_items(many)
	_settle(layer)
	assert_int(layer.shown_keys().size()).is_between(30, LabelLayer.LIMIT)
	_assert_none_overlap(layer)
	# Room for all of them: the limit is what holds them back.
	var apart: Array[LabelItem] = []
	for i in 100:
		apart.append(_item("%d" % i, [(i % 10 - 4.5) * 120.0, 0.0, (i / 10 - 4.5) * 90.0]))
	_camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	_camera.size = 1000.0
	_camera.position = Vector3(0.0, 500.0, 0.0)
	_camera.rotation = Vector3(-PI / 2.0, 0.0, 0.0)
	layer.set_items(apart)
	_settle(layer)
	assert_int(layer.shown_keys().size()).is_equal(LabelLayer.LIMIT)
	_assert_none_overlap(layer)


func test_a_label_fades_beyond_the_distance_of_its_importance() -> void:
	var layer := await _layer()
	var minor := _item("minor", [0.0, 0.0, 0.0], LabelItem.PLACE, 1)
	var major := _item("major", [400.0, 0.0, 0.0], LabelItem.PLACE, 3)
	layer.set_items([minor, major] as Array[LabelItem])
	_look(Vector3(0.0, 100.0, 500.0), Vector3.ZERO)
	_settle(layer)
	assert_array(Array(layer.shown_keys())).contains_exactly_in_any_order(["minor", "major"])
	assert_float(layer.alpha_of("minor")).is_equal(1.0)
	_look(Vector3(0.0, 100.0, 2.0 * LabelLayer.DISTANCE_M[0]), Vector3.ZERO)
	_settle(layer)
	assert_array(Array(layer.shown_keys())).is_equal(["major"])
	assert_float(layer.alpha_of("minor")).is_equal(0.0)


func test_a_label_behind_the_terrain_is_hidden_and_the_selected_one_is_not() -> void:
	var layer := await _layer()
	var hill := _Hill.new()
	layer.set_occlusion(hill)
	var open := _item("open", [-100.0, 0.0, 0.0])
	var behind := _item("behind", [100.0, 0.0, 0.0])
	hill.hidden[Vector3(100.0, 8.0, 0.0)] = true
	_look(Vector3(0.0, 60.0, 300.0), Vector3.ZERO)
	layer.set_items([open, behind] as Array[LabelItem])
	_settle(layer)
	assert_array(Array(layer.shown_keys())).is_equal(["open"])
	assert_int(hill.rays).is_equal(2)  # each sight line is cast once while the camera stands
	layer.set_selected("behind")
	_settle(layer)
	assert_array(Array(layer.shown_keys())).contains_exactly_in_any_order(["open", "behind"])


func test_a_category_and_the_group_hide_their_labels() -> void:
	var editor := _editor()
	var layer := editor.layer()
	layer.set_process(false)
	editor.set_process(false)
	await get_tree().process_frame
	_look(Vector3(0.0, 100.0, 400.0), Vector3.ZERO)
	layer.set_items([_item("p", [-100.0, 0.0, 0.0], LabelItem.PLACE), _item("w", [100.0, 0.0, 0.0], LabelItem.WATER)] as Array[LabelItem])
	_settle(layer)
	assert_array(Array(layer.shown_keys())).contains_exactly_in_any_order(["p", "w"])
	Session.layers().set_visible("labels.water", false)
	EventBus.layers_changed.emit()
	_settle(layer)
	assert_array(Array(layer.shown_keys())).is_equal(["p"])
	Session.layers().set_visible("labels", false)
	EventBus.layers_changed.emit()
	_settle(layer)
	assert_array(Array(layer.shown_keys())).is_empty()


func test_five_hundred_labels_cost_less_than_half_a_millisecond_a_frame() -> void:
	var layer := await _layer()
	var random := RandomNumberGenerator.new()
	random.seed = 500
	var many: Array[LabelItem] = []
	for i in 500:
		many.append(_item("label %d" % i, [random.randf_range(-900.0, 900.0), 0.0, random.randf_range(-900.0, 900.0)], LabelItem.PLACE, 1 + i % 3))
	_look(Vector3(0.0, 700.0, 900.0), Vector3.ZERO)
	layer.set_items(many)
	_settle(layer)
	assert_int(layer.shown_keys().size()).is_greater(30)
	var times: Array = []
	for i in 240:  # the camera turns all the while, so every frame moves every card and the cycle never rests
		_look(Vector3(900.0 * sin(i * 0.004), 700.0, 900.0 * cos(i * 0.004)), Vector3.ZERO)
		var from := Time.get_ticks_usec()
		layer.step(FRAME_S, _camera)
		times.append(float(Time.get_ticks_usec() - from) / 1000.0)
	TimingBudget.assert_within_budget(self, times, FRAME_BUDGET_MS, "label layer frame, 500 labels")


## T-353: the card stands at the right of its place, at the left where the right is taken, and then straight above; a kilometre only above.
func test_a_card_takes_the_side_that_is_free_and_keeps_it() -> void:
	var layer := await _layer()
	_look(Vector3(0.0, 60.0, 300.0), Vector3.ZERO)
	var first := _item("first", [0.0, 0.0, 0.0], LabelItem.PLACE, 3)
	var second := _item("second", [0.0, 0.0, 0.0])
	layer.set_items([first, second, _item("km", [60.0, 0.0, 0.0], LabelItem.KM)] as Array[LabelItem])
	_settle(layer)
	var foot: Vector2 = layer.anchor_of("first")
	var rects := layer.shown_rects()
	assert_float((rects["first"] as Rect2).position.x).is_greater(foot.x)
	assert_float((rects["second"] as Rect2).end.x).is_less(foot.x)
	assert_float((rects["km"] as Rect2).get_center().x).is_equal_approx((layer.anchor_of("km") as Vector2).x, 1.5)
	layer.set_items([second] as Array[LabelItem])
	_settle(layer)
	assert_float((layer.shown_rects()["second"] as Rect2).end.x).append_failure_message("it jumped to the free side").is_less(foot.x)


## The name and the chainage of what the model names stand in one line; the second line of a label the user made stands under the first.
func test_the_chainage_stands_beside_the_name_and_a_users_second_line_under_it() -> void:
	var layer := await _layer()
	_look(Vector3(0.0, 60.0, 300.0), Vector3.ZERO)
	var plain := _item("plain", [-100.0, 0.0, 0.0])
	var model := _item("model", [0.0, 0.0, 0.0])
	model.detail = "km 15.749"
	var own := _item("own", [100.0, 0.0, 0.0])
	own.detail = "km 15.749"
	own.select_kind = SelectionState.KIND_LABEL
	layer.set_items([plain, model, own] as Array[LabelItem])
	_settle(layer)
	var rects := layer.shown_rects()
	assert_float((rects["model"] as Rect2).size.y).is_equal((rects["plain"] as Rect2).size.y)
	assert_float((rects["model"] as Rect2).size.x).is_greater((rects["plain"] as Rect2).size.x + 40.0)
	assert_float((rects["own"] as Rect2).size.y).is_greater((rects["plain"] as Rect2).size.y + 8.0)


## The ink on the card, in every look of the manual.
func test_the_text_of_a_card_reads_in_every_theme() -> void:
	for theme: StringName in CoypuLook.THEMES:
		var c := CoypuTokens.colours(theme)
		assert_float(BackgroundGradient.contrast(c[&"ink"], c[&"surface"])).append_failure_message(String(theme)).is_greater_equal(4.5)
		assert_float(BackgroundGradient.contrast(c[&"ink_soft"], c[&"surface"])).append_failure_message(String(theme)).is_greater_equal(4.5)
	var art := LabelArt.image(Color.WHITE, Color.BLACK, Color.BLUE)
	assert_that(art.get_pixel(8, 8)).is_equal(Color.WHITE)
	assert_float(art.get_pixel(0, 0).a).append_failure_message("the corner is round").is_less(0.5)


## T-353: the train's label moves with it, without a new set, and its card does not shrink with the digits.
func test_the_trains_label_moves_with_it() -> void:
	var layer := await _layer()
	_look(Vector3(0.0, 60.0, 300.0), Vector3.ZERO)
	layer.set_items([_item("other", [-120.0, 0.0, 0.0]), _item("train", [0.0, 0.0, 0.0], LabelItem.TRAIN, 3)] as Array[LabelItem])
	_settle(layer)
	assert_bool(layer.move("train", PackedFloat64Array([40.0, 0.0, 0.0]), "Train, km 888.888")).is_true()
	_settle(layer)
	assert_vector(layer.anchor_of("train")).is_equal_approx(_camera.unproject_position(Vector3(40.0, 0.0, 0.0)), Vector2(0.05, 0.05))
	var wide := (layer.shown_rects()["train"] as Rect2).size.x
	layer.move("train", PackedFloat64Array([41.0, 0.0, 0.0]), "Train, km 11.111")
	_settle(layer)
	assert_float((layer.shown_rects()["train"] as Rect2).size.x).is_equal(wide)
	assert_bool(layer.move("gone", PackedFloat64Array([0.0, 0.0, 0.0]), "")).is_false()


## The sight line follows what moves: the train keeps its side while it is seen, and goes where the terrain hides it.
func test_a_moving_label_keeps_its_side_and_goes_behind_the_terrain() -> void:
	var layer := await _layer()
	var hill := _Hill.new()
	layer.set_occlusion(hill)
	_look(Vector3(0.0, 60.0, 300.0), Vector3.ZERO)
	var other := _item("other", [0.0, 0.0, 0.0], LabelItem.PLACE, 3)
	layer.set_items([other, _item("train", [0.0, 0.0, 0.0], LabelItem.TRAIN)] as Array[LabelItem])
	_settle(layer)
	assert_float((layer.shown_rects()["train"] as Rect2).end.x).append_failure_message("the other has the right").is_less((layer.anchor_of("train") as Vector2).x)
	# The view's centre moves with the train, so the labels are given again and again, now with the right side free.
	for step in 40:
		layer.set_items([_item("train", [step * 1.0, 0.0, 0.0], LabelItem.TRAIN)] as Array[LabelItem])
		for frame in 6:
			layer.step(FRAME_S, _camera)
			assert_array(Array(layer.shown_keys())).append_failure_message("it went at step %d" % step).contains(["train"])
	assert_float((layer.shown_rects()["train"] as Rect2).end.x).is_less((layer.anchor_of("train") as Vector2).x)
	hill.hidden[Vector3(100.0, 8.0, 0.0)] = true
	layer.move("train", PackedFloat64Array([100.0, 0.0, 0.0]), "train")
	_settle(layer)
	assert_array(Array(layer.shown_keys())).is_empty()


func test_no_slanted_leader_crosses_another_card() -> void:
	var layer := await _layer()
	var random := RandomNumberGenerator.new()
	random.seed = 353
	var many: Array[LabelItem] = []
	for i in 200:
		many.append(_item("name %d" % i, [random.randf_range(-400.0, 400.0), 0.0, random.randf_range(-400.0, 400.0)]))
	_look(Vector3(0.0, 200.0, 500.0), Vector3.ZERO)
	layer.set_items(many)
	_settle(layer)
	var rects := layer.shown_rects()
	assert_int(rects.size()).is_greater(20)
	for key: String in rects:
		var leader := LabelLayer.leader_of(layer.anchor_of(key), rects[key])
		for other: String in rects:
			if other != key:
				assert_bool(LabelLayer.crosses(leader, rects[other])).append_failure_message("%s's leader crosses %s" % [key, other]).is_false()
				assert_bool(LabelLayer.tangled(leader, LabelLayer.leader_of(layer.anchor_of(other), rects[other]))).append_failure_message("%s and %s" % [key, other]).is_false()
	assert_bool(LabelLayer.crosses(PackedVector2Array([Vector2(0, 0), Vector2(100, -100)]), Rect2(40, -60, 20, 20))).is_true()
	assert_bool(LabelLayer.crosses(PackedVector2Array([Vector2(0, 0), Vector2(100, -100)]), Rect2(70, -30, 20, 20))).is_false()


## A change of the style reaches the layer, which no themed control is above.
func test_the_cards_follow_the_style() -> void:
	var layer := await _layer()
	var inks: Array[Color] = []
	for id: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX]:
		layer.theme = UiPreset.builtin(id).theme
		inks.append(layer.get("_ink"))
		assert_that(inks[-1]).is_equal(CoypuLook.of(layer, &"ink"))
	assert_that(inks[0]).is_not_equal(inks[1])


func test_the_train_of_the_ride_is_named_with_its_chainage() -> void:
	var editor := _editor()
	editor.set_process(false)
	assert_object(editor.train_item()).is_null()
	var dto := PlanFixture.trainset()
	Session.get("_trainsets")[dto["trainset_id"]] = dto
	var node: TrainsetNode = auto_free(TrainsetNode.build(dto))
	add_child(node)
	var ride: PlaybackController = auto_free(PlaybackController.new())
	add_child(ride)
	editor.train = func() -> PlaybackController: return ride
	assert_object(editor.train_item()).append_failure_message("no run is bound").is_null()
	var table := PlanFixture.table("a1")
	ride.bind(table, PlanFixture.run("r1", 1, 150.0), node, TimelineState.new())
	var item := editor.train_item()
	assert_str(item.text).is_equal("Train, " + Fmt.station(ride.lead_station()))
	var rail := table.position64_at(ride.lead_station())
	assert_float(item.position[0]).is_equal(rail[0])
	assert_float(item.position[1]).is_equal_approx(rail[1] + LabelEditor.TRAIN_ROOF_M, 1e-9)
	node.visible = false
	assert_object(editor.train_item()).append_failure_message("the plan has hidden the train").is_null()
	ride.unbind()
	Session.get("_trainsets").erase(dto["trainset_id"])


# --- what the model names -------------------------------------------------------------------------------------------

## Two tracks: a design 5 km along x, and one 500 m beside it; with the imported alignment the first was derived from.
func _model(store: LabelStore) -> void:
	var stations := PackedFloat64Array()
	var points := PackedFloat64Array()
	for track in 3:
		for i in 51:
			stations.append(1000.0 + 100.0 * i)
			points.append_array(PackedFloat64Array([100.0 * i, 0.0, 500.0 if track == 1 else 0.0]))
	store.set_model({"tracks": [
		{"id": "d1", "name": "Main line", "first": 0, "count": 51, "design": true},
		{"id": "d2", "name": "Siding", "first": 51, "count": 51, "design": true},
		{"id": "a1", "name": "Main line", "first": 102, "count": 51, "design": false},
	], "places": [
		{"id": "s1", "kind": "structure", "name": "Mill bridge", "alignment_id": "d1", "station": 1450.0, "position": [450, 0, 0]},
	]}, stations, points)


## T-349: the platforms, the structures and the crossings are rows of the Layers panel, the platforms first, by chainage; a junction has its own.
func test_the_places_are_rows_of_the_layers_panel() -> void:
	var store := LabelStore.new()
	var place := func(id: String, kind: String, name: String, station: float) -> Dictionary:
		return {"id": id, "kind": kind, "name": name, "alignment_id": "d1", "station": station, "position": [0, 0, 0], "structure_kind": "bridge"}
	store.set_model({"tracks": [], "places": [place.call("s2", "structure", "", 2000.0), place.call("s1", "structure", "Mill bridge", 1450.0),
		place.call("j1", "junction", "", 100.0), place.call("p1", "platform", "Platform 1", 3000.0)]}, PackedFloat64Array(), PackedFloat64Array())
	var rows := store.place_rows()
	assert_array(rows.map(func(row: Dictionary) -> String: return row["id"])).is_equal(["p1", "s1", "s2"])
	assert_array(rows.map(func(row: Dictionary) -> String: return row["text"])).is_equal(
		["Platform 1", "Mill bridge, " + Fmt.station(1450.0), "Bridge, " + Fmt.station(2000.0)])
	assert_array(rows.map(func(row: Dictionary) -> StringName: return row["select"])).is_equal(
		[SelectionState.KIND_OBJECT, SelectionState.KIND_STRUCTURE, SelectionState.KIND_STRUCTURE])


func test_the_tracks_are_named_near_the_views_centre_with_the_kilometres_of_the_nearest() -> void:
	var store := LabelStore.new()
	_model(store)
	var items := store.track_items(PackedFloat64Array([2240.0, 0.0, 100.0]), 500.0)
	var names := items.filter(func(item: LabelItem) -> bool: return item.category == LabelItem.DESIGN)
	assert_array(names.map(func(item: LabelItem) -> String: return item.key)).is_equal(["design:d1", "design:d2"])  # not the import's too
	assert_array(Array((names[0] as LabelItem).position)).is_equal([2200.0, 0.0, 0.0])
	var km := items.filter(func(item: LabelItem) -> bool: return item.category == LabelItem.KM)
	assert_int(km.size()).is_equal(11)  # 1.0 to 6.0 every 500 m, the main line's only
	assert_str((km[0] as LabelItem).text).is_equal(Fmt.station(1000.0, 1))
	assert_array(Array((km[1] as LabelItem).position)).is_equal([500.0, 0.0, 0.0])
	assert_float((km[2] as LabelItem).bias).is_greater((km[1] as LabelItem).bias)  # km 2.0 keeps its place before km 1.5
	assert_float((km[2] as LabelItem).bias).is_less(0.0)
	var aside := store.track_items(PackedFloat64Array([2240.0, 0.0, 100.0]), 500.0, 400.0)
	assert_array(Array(aside[0].position)).is_equal([2600.0, 0.0, 0.0])
	assert_str((store.placed_items()[0] as LabelItem).text).is_equal("Mill bridge")
	assert_bool(store.placed_items()[0].select_kind == SelectionState.KIND_STRUCTURE).is_true()


func test_the_kilometres_thin_out_with_the_distance_and_do_not_flicker_at_a_limit() -> void:
	assert_float(LabelEditor.km_step(200.0, 0.0)).is_equal(100.0)
	assert_float(LabelEditor.km_step(1200.0, 0.0)).is_equal(500.0)
	assert_float(LabelEditor.km_step(9000.0, 0.0)).is_equal(1000.0)
	assert_float(LabelEditor.km_step(LabelEditor.KM_500_FROM_M * 1.05, 100.0)).is_equal(100.0)
	assert_float(LabelEditor.km_step(LabelEditor.KM_500_FROM_M * 1.05, 500.0)).is_equal(500.0)


# --- using them -----------------------------------------------------------------------------------------------------

func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	var reply := IpcEnvelope.new()
	reply.type = "res"
	reply.result = _replies.get(method, {})
	return reply


func _editor(framer := Callable()) -> LabelEditor:
	var editor: LabelEditor = auto_free(LabelEditor.new())
	add_child(editor)
	editor.setup(null, _world, null, _world, framer)
	editor.set_request_override(Callable(self, "_fake"))
	return editor


func _press(at: Vector2, double := false, alt := false) -> InputEventMouseButton:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	press.double_click = double
	press.alt_pressed = alt
	return press


func _called(method: String) -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == method)


func test_a_click_selects_what_the_label_names_and_a_double_click_frames_it() -> void:
	var framed: Array = []
	var editor := _editor(func(at: PackedFloat64Array, _size: float) -> void: framed.append(at))
	editor.set_process(false)
	editor.layer().set_process(false)
	await get_tree().process_frame
	_look(Vector3(0.0, 100.0, 400.0), Vector3.ZERO)
	var item := _item("structure:s1", [0.0, 0.0, 0.0], LabelItem.STRUCTURE)
	item.select_kind = SelectionState.KIND_STRUCTURE
	item.select_id = "s1"
	editor.layer().set_items([item] as Array[LabelItem])
	_settle(editor.layer())
	var at := (editor.layer().shown_rects()["structure:s1"] as Rect2).get_center()
	assert_bool(editor.handle_world_event(_press(Vector2(20.0, 20.0)))).is_false()
	# While another editor's tool is on the click is the tool's.
	var other := _OtherTool.new()
	EventBus.tool_started.emit(other)
	assert_bool(editor.handle_world_event(_press(at))).is_false()
	other.on = false
	assert_bool(editor.handle_world_event(_press(at))).is_true()
	assert_bool(Session.selection().is_selected(SelectionState.KIND_STRUCTURE, "s1")).is_true()
	assert_array(framed).is_empty()
	assert_bool(editor.handle_world_event(_press(at, true))).is_true()
	assert_array(framed).is_equal([item.position])


func test_add_label_takes_the_place_asks_the_text_and_puts_it_on_the_design() -> void:
	var saved: Variant = Session.get("_alignments")
	Session.set("_alignments", [{"alignment_id": "d1", "design": true, "name": "Main line"}] as Array[Dictionary])
	var editor := _editor()
	_look(Vector3(0.0, 100.0, 100.0), Vector3.ZERO)
	_replies = {
		"measure.points": {"points": [{"e": 0.0, "n": 0.0, "h": 0.0, "design_id": "d1", "s": 1250.5, "y": 1.2, "outside": false}]},
		"label.add": {"id": "new", "revision": 7},
		"label.list": {"revision": 7, "labels": [{"id": "new", "position": [0, 0, 0], "flags": [], "label": {"text": "Halt", "category": "stop"}}]},
		"label.model": {},
	}
	editor.on_command(Ribbon.CMD_ADD_LABEL)
	assert_bool(editor.is_active()).is_true()
	assert_bool(editor.handle_world_event(_press(Vector2(640.0, 360.0)))).is_true()
	assert_bool(editor.card().visible).is_true()
	editor.card().submit()
	assert_str((editor.card().find_child("Message", true, false) as Label).text).is_not_empty()  # a label needs a text
	assert_array(_called("label.add")).is_empty()
	await get_tree().process_frame
	await get_tree().process_frame
	editor.card().text_field().text = " Halt "
	editor.card().choose_category(LabelItem.STOP)
	editor.card().submit()
	for i in 6:
		await get_tree().process_frame
	var added: Dictionary = _called("label.add")[0]["params"]["label"]
	assert_str(added["text"]).is_equal("Halt")
	assert_str(added["category"]).is_equal("stop")
	assert_dict(added["anchor"]).is_equal({"kind": "lrs", "alignment_id": "d1", "s": 1250.5, "y": 0.0, "z": 0.0})
	assert_bool(editor.is_active()).is_false()
	assert_bool(editor.card().visible).is_false()
	assert_bool(Session.selection().is_selected(SelectionState.KIND_LABEL, "new")).is_true()
	Session.set("_alignments", saved)


func test_with_alt_and_away_from_a_track_the_label_stands_on_the_ground() -> void:
	var editor := _editor()
	Origin.shift_to(2000.0, 0.0, -3000.0)
	_look(Vector3(0.0, 100.0, 100.0), Vector3.ZERO)
	_replies = {"label.add": {"id": "new", "revision": 7}}
	editor.start()
	editor.handle_world_event(_press(Vector2(640.0, 360.0), false, true))
	assert_array(_called("measure.points")).is_empty()
	editor.card().text_field().text = "Meadow"
	editor.card().submit()
	await get_tree().process_frame
	var anchor: Dictionary = _called("label.add")[0]["params"]["label"]["anchor"]
	assert_str(anchor["kind"]).is_equal("world")
	assert_str(anchor["height_ref"]).is_equal("ground")
	var expected := Origin.from_render(Vector3.ZERO)
	assert_float(anchor["e"]).is_equal_approx(expected[0], 0.05)
	assert_float(anchor["n"]).is_equal_approx(expected[1], 0.05)


## A stand-in for the view's right-click ring, which another addon brings.
class _RingContext:
	extends RefCounted

	var kind := &"ground"
	var position := PackedFloat64Array()


func test_label_here_of_the_views_ring_asks_the_text_at_the_place_the_ring_was_opened_on() -> void:
	var editor := _editor()
	Origin.shift_to(2000.0, 0.0, -3000.0)
	_look(Vector3(0.0, 100.0, 100.0), Vector3.ZERO)
	assert_bool(editor.register_in_ring(_world)).is_false()  # no ring in this scene
	var context := _RingContext.new()
	assert_array(editor.ring_items(context)).is_empty()
	context.position = PackedFloat64Array([2010.0, 0.0, -3000.0])
	context.kind = RadialContext.OBJECT
	assert_array(editor.ring_items(context)).is_empty()
	context.kind = RadialContext.GROUND
	var group: Dictionary = editor.ring_items(context)[0]
	assert_str(group["id"]).is_equal("add")
	(group["children"][0]["action"] as Callable).call()
	assert_bool(editor.card().visible).is_true()
	var asked: Dictionary = _called("measure.points")[0]["params"]["points"][0]
	var expected := Origin.from_render(Vector3(10.0, 0.0, 0.0))
	assert_float(asked["e"]).is_equal_approx(expected[0], 0.001)
	assert_float(asked["n"]).is_equal_approx(expected[1], 0.001)
	await get_tree().process_frame


func test_another_tool_ends_add_label() -> void:
	var editor := _editor()
	editor.start()
	EventBus.tool_started.emit(_OtherTool.new())
	assert_bool(editor.is_active()).is_false()


func test_the_inspectors_edit_sends_the_whole_label_with_the_one_value_changed() -> void:
	var section: LabelInspectorSection = auto_free(LabelInspectorSection.new())
	add_child(section)
	section.bind(Callable(self, "_fake"))
	var label := {"text": "Halt", "detail": "", "category": "stop", "importance": 2, "height_m": 8.0, "colour": null, "layer": "",
		"anchor": {"kind": "lrs", "alignment_id": "d1", "s": 10.0, "y": 0.0, "z": 0.0}}
	section.show_label({"id": "l1", "label": label, "flags": ["placement.alignment_missing"]})
	assert_str((section.find_child("Flags", true, false) as Label).text).is_equal(LabelInspectorSection.flag_sentence("placement.alignment_missing"))
	(section.control("text") as LineEdit).text_submitted.emit("Halt north")
	(section.control("importance") as OptionButton).item_selected.emit(2)
	(section.control("delete") as Button).pressed.emit()
	var renamed := label.duplicate(true)
	renamed["text"] = "Halt north"
	var farther := label.duplicate(true)
	farther["importance"] = 3
	assert_array(_calls).is_equal([
		{"method": "label.set", "params": {"id": "l1", "label": renamed}},
		{"method": "label.set", "params": {"id": "l1", "label": farther}},
		{"method": "label.delete", "params": {"id": "l1"}},
	])
	await get_tree().process_frame


## F407: the view cannot show a label whose design was deleted, so the Layers panel lists it; a click selects it, for its Delete button.
func test_a_label_without_its_design_is_listed_in_the_layers_panel() -> void:
	var store := LabelStore.new()
	var placed := {"id": "l1", "label": {"text": "Weir"}, "position": [0.0, 0.0, 0.0], "flags": []}
	var lost := {"id": "l2", "label": {"text": "Old halt"}, "position": null, "flags": ["placement.alignment_missing"]}
	store.set_labels([placed, lost])
	assert_int(store.stored_items().size()).is_equal(1)
	_editor()
	var panel: LayersPanel = auto_free(LayersPanel.new())
	add_child(panel)
	panel.set_label_rows(store.unplaced_rows())
	await get_tree().process_frame
	await get_tree().process_frame
	assert_object(panel.row(LayersPanel.ROW_LABEL, "l1")).is_null()
	var item := panel.row(LayersPanel.ROW_LABEL, "l2")
	assert_str(item.get_text(0)).is_equal("Old halt")
	assert_str(item.get_tooltip_text(0)).is_equal("Its design was deleted, so the view does not show it.")
	item.select(0)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_LABEL))
	assert_str(Session.selection().id()).is_equal("l2")
	store.set_labels([placed])
	panel.set_label_rows(store.unplaced_rows())
	await get_tree().process_frame
	await get_tree().process_frame
	assert_object(panel.row(LayersPanel.ROW_LABEL, "l2")).is_null()


func test_the_layers_panel_has_a_labels_group_with_a_row_for_every_category() -> void:
	var editor := _editor()
	var panel: LayersPanel = auto_free(LayersPanel.new())
	add_child(panel)
	await get_tree().process_frame
	await get_tree().process_frame
	var tree := panel.find_children("*", "Tree", true, false)[0] as Tree
	var rows: Array[String] = []
	var group := tree.get_root().get_first_child()
	while group != null:
		if String((group.get_metadata(0) as Dictionary).get("id", "")) == "labels":
			for row: TreeItem in group.get_children():
				rows.append(String((row.get_metadata(0) as Dictionary)["id"]))
				assert_str(row.get_text(0)).is_not_equal(rows[-1].trim_prefix("labels."))
		group = group.get_next()
	assert_array(rows).is_equal(LabelItem.CATEGORIES.map(LabelItem.layer_id))
	assert_bool(editor.is_active()).is_false()


## T-352: an object chosen in the command field is shown at its label's place, and one without a label moves nothing.
func test_an_object_chosen_in_the_command_field_is_framed() -> void:
	var editor := await _editor()
	var item := LabelItem.new()
	item.select_kind = SelectionState.KIND_OBJECT
	item.select_id = "asked-1"
	item.position = PackedFloat64Array([10.0, 20.0, 3.0])
	editor.store()._model.append(item)
	var framed: Array = []
	editor._framer = func(at: PackedFloat64Array, _size_m: float) -> void: framed.append(at)
	editor._on_place_asked(SelectionState.KIND_OBJECT, "nothing")
	editor._on_place_asked(SelectionState.KIND_OBJECT, "asked-1")
	assert_array(framed).is_equal([item.position])

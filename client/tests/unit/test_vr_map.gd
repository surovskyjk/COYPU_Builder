extends GdUnitTestSuite
## The map on the panel in VR (T-328), through [MockXRInterface]: where a point on it takes the user on foot, in the cab and at the table, the
## ground that comes later, the figures and the page. The bound track runs north for 2 km, and another one lies 300 m east of it.

const LENGTH_M := 2000.0
const DT := 1.0 / 90.0
const HEAD := Vector3(0.0, 1.7, 0.0)
const NEAR := 0.02
const CAR := {
	"name": "Car", "length_m": 20.0, "width_m": 2.9, "height_m": 4.0, "floor_height_m": 1.1, "bogie_pivot_distance_m": 14.0,
	"bogie_wheelbase_m": 2.5, "wheel_diameter_m": 0.9, "mesh": null, "color": "#a0a0a0",
}


## Ground at one height, or none yet.
class Ground extends XrPointingCollision:
	var y := 0.0
	var there := true
	## A deck over everything, or none.
	var deck := INF

	func cast(from: Vector3, to: Vector3) -> Dictionary:
		var top := Origin.local(0.0, deck if Origin.render_to_base(from)[1] >= deck else y, 0.0).y
		if not there or from.y < top or to.y > top:
			return {}
		var at := from.lerp(to, (from.y - top) / (from.y - to.y))
		return {"position": at, "normal": Vector3.UP, "kind": "terrain", "distance": from.distance_to(at)}


class Playback extends PlaybackController:
	var station := 500.0

	func is_bound() -> bool:
		return true

	func lead_station() -> float:
		return station

	func seek_station(s: float) -> void:
		station = s


var _viewport: SubViewport
var _world: Node3D
var _session: XrSession
var _mock: MockXRInterface
var _ground: Ground
var _playback: Playback
var _trainset: TrainsetNode
var _navigation: Navigation


func before_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	_world = Node3D.new()
	_viewport.add_child(_world)
	Origin.bind_world(_world)
	var cameras := CameraManager.new()
	_world.add_child(cameras)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(cameras, _viewport, _world, UserSettings.new())
	_session.set_args_seam(PackedStringArray())
	_session.set_process(false)
	_mock = MockXRInterface.register(true)
	_ground = Ground.new()
	add_child(_ground)
	_rig().set_collision(_ground)
	_trainset = TrainsetNode.build({"trainset_id": "t", "cars": [CAR.duplicate()]})
	_world.add_child(_trainset)
	var pose := Transform3D(Basis(), Vector3(0.0, 0.0, -490.0))
	_trainset.car(0).apply_pose(pose, pose, pose)
	_playback = Playback.new()
	add_child(_playback)
	var line := _north("line", 0.0)
	var other := _north("other", 300.0)
	_session.bind_subject(_trainset, _playback, line)
	_mock.set_head(Transform3D(Basis(), HEAD))
	_navigation = Navigation.new()
	add_child(_navigation)
	_navigation.setup(UserSettings.new(), null, {"lines": func() -> Array: return [
			{"id": "line", "name": "Line", "road": false, "table": line}, {"id": "other", "name": "Other", "road": false, "table": other}],
		"structures": func() -> Array: return [], "playback": func() -> PlaybackController: return null, "view": func() -> NavPlace: return _rig().nav_place()})
	_navigation.model.refresh()
	_rig().set_navigation(_navigation)
	_session.welcome_on_enter = false
	assert_bool(_session.enter()).is_true()
	_rig().set_process(false)
	_frames(1)


func after_test() -> void:
	for node: Node in [_navigation, _session, _viewport, _playback, _ground]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Origin.bind_world(null)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func _north(id: String, east: float) -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotations := PackedFloat32Array()
	var zeros := PackedFloat32Array()
	for row in 21:
		stations.append(100.0 * row)
		positions.append(Vector3(east, 0.0, -100.0 * row))
		rotations.append_array([0.0, 0.0, 0.0, 1.0])
		zeros.append(0.0)
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": id, "row_count": 21, "station_start": 0.0, "station_end": LENGTH_M}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations, "roll": zeros, "pitch": zeros, "cant_mm": zeros,
		"curvature": zeros, "gradient": zeros, "elevation": zeros, "segment_index": PackedInt32Array()}
	return AlignmentTable.from_envelope(envelope)


func _rig() -> XrRig:
	return _session.rig()


func _page() -> XrMapPage:
	return _rig().panel().ui().map_page()


func _frames(count: int, delta := DT) -> void:
	for i in count:
		_rig().advance(delta)


func _stands(east: float, up: float, south: float) -> void:
	var head := _rig().head_position64()
	assert_float(head[0]).is_equal_approx(east, NEAR)
	assert_float(head[1]).is_equal_approx(up + HEAD.y, NEAR)
	assert_float(head[2]).is_equal_approx(south, NEAR)


## Before a mode is chosen the walk begins there: beside the bound track, beside another one, and on open ground.
func test_a_point_on_the_map_takes_the_walker_there() -> void:
	_page().place_chosen.emit(Vector2(4.0, -700.0), 20.0)
	assert_int(_rig().mode).is_equal(XrRig.Mode.WALK)
	_stands(XrWalkMode.SIDE_M, 0.0, -700.0)
	_page().place_chosen.emit(Vector2(296.0, -900.0), 20.0)
	_stands(300.0 + XrWalkMode.SIDE_M, 0.0, -900.0)
	_ground.y = 12.0
	_page().place_chosen.emit(Vector2(120.0, -400.0), 20.0)
	_stands(120.0, 12.0, -400.0)
	assert_bool(_rig().map_jump().is_waiting()).is_false()


## The ground of a far place comes later: the user stands at the track's height until then, and then on it.
func test_the_ground_that_comes_later_is_stepped_on() -> void:
	_rig().set_mode(XrRig.Mode.WALK)
	_ground.there = false
	_page().place_chosen.emit(Vector2(120.0, -400.0), 20.0)
	_stands(120.0, 0.0, -400.0)
	_frames(5, 0.1)
	assert_bool(_rig().map_jump().is_waiting()).is_true()
	_ground.y = -7.0
	_ground.there = true
	_frames(5, 0.1)
	_stands(120.0, -7.0, -400.0)
	assert_bool(_rig().map_jump().is_waiting()).is_false()


## Under a bridge or in a tunnel the user comes to stand beside the track, not on what lies over it.
func test_beside_another_track_one_stands_under_the_bridge() -> void:
	_ground.y = -0.5
	_ground.deck = 6.0
	_page().place_chosen.emit(Vector2(296.0, -900.0), 20.0)
	_stands(300.0 + XrWalkMode.SIDE_M, -0.5, -900.0)


## A user who has moved on is not taken back.
func test_a_user_who_moves_on_is_left_alone() -> void:
	_rig().set_mode(XrRig.Mode.WALK)
	_ground.there = false
	_page().place_chosen.emit(Vector2(120.0, -400.0), 20.0)
	_rig().walk().teleport_to(_rig(), PackedFloat64Array([50.0, 0.0, -100.0]))
	_ground.y = -7.0
	_ground.there = true
	_frames(8, 0.1)
	_stands(50.0, 0.0, -100.0)
	assert_bool(_rig().map_jump().is_waiting()).is_false()


## Who has walked on over the floor of the room meanwhile stays where they are: only the height changes.
func test_a_user_who_walks_on_is_not_pulled_back() -> void:
	_rig().set_mode(XrRig.Mode.WALK)
	_ground.there = false
	_page().place_chosen.emit(Vector2(120.0, -400.0), 20.0)
	_mock.set_head(Transform3D(Basis(), HEAD + Vector3(1.5, 0.0, -2.0)))
	_frames(1)
	var walked := _rig().head_position64()
	assert_float(Vector2(walked[0], walked[2]).distance_to(Vector2(120.0, -400.0))).is_equal_approx(2.5, NEAR)
	_ground.y = -7.0
	_ground.there = true
	_frames(5, 0.1)
	_stands(walked[0], -7.0, walked[2])
	assert_bool(_rig().map_jump().is_waiting()).is_false()


func test_in_the_cab_the_train_goes_there_and_off_its_track_one_walks() -> void:
	assert_bool(_rig().set_mode(XrRig.Mode.CAB)).is_true()
	assert_bool(_rig().nav_place().rides).is_true()
	assert_bool(_rig().set_mode(XrRig.Mode.FRONT)).is_true()
	assert_bool(_rig().nav_place().rides).is_true()
	assert_bool(_rig().set_mode(XrRig.Mode.CAB)).is_true()
	_page().place_chosen.emit(Vector2(-5.0, -1200.0), 20.0)
	assert_int(_rig().mode).is_equal(XrRig.Mode.CAB)
	assert_float(_playback.station).is_equal_approx(1200.0, NEAR)
	_page().place_chosen.emit(Vector2(150.0, -1200.0), 20.0)
	assert_int(_rig().mode).is_equal(XrRig.Mode.WALK)
	_stands(150.0, 0.0, -1200.0)
	assert_bool(_rig().nav_place().rides).is_false()


func test_at_the_table_the_model_moves() -> void:
	_rig().set_mode(XrRig.Mode.TABLE)
	_page().place_chosen.emit(Vector2(300.0, -1500.0), 20.0)
	assert_int(_rig().mode).is_equal(XrRig.Mode.TABLE)
	var about := _rig().nav_place().about
	assert_vector(Vector2(about[0], about[2])).is_equal_approx(Vector2(300.0, -1500.0), Vector2.ONE * NEAR)


## The page follows the head's direction, and does nothing while the panel is not seen.
func test_the_page_shows_the_place_and_its_figures() -> void:
	_rig().set_mode(XrRig.Mode.WALK)
	_page().place_chosen.emit(Vector2(0.0, -700.0), 20.0)
	_mock.set_head(Transform3D(Basis(Vector3.UP, deg_to_rad(90.0)), HEAD))
	_frames(1)
	var ui := _rig().panel().ui()
	ui.show_page(XrPanelUi.MAP)
	_page().refresh()
	assert_str(_page().title_text()).is_equal("On the track")
	assert_str(_page().figures_view().value_text(FigureText.CHAINAGE)).is_equal(Fmt.station(700.0))
	assert_str(_page().figures_view().value_text(FigureText.SPEED)).is_equal(FigureText.DASH)
	assert_vector(NavPlace.direction_of(_rig().nav_place().yaw)).is_equal_approx(Vector2(-1.0, 0.0), Vector2.ONE * 1e-3)
	ui.button("MapTurning").pressed.emit()
	assert_bool(_navigation.is_turning()).is_true()
	assert_bool(_page().map().turning).is_true()


class Credited extends MapImagery:
	var text := "Aerial survey 2026"

	func tiles_about(_centre: Vector2, _half_m: float, _metres_per_px: float) -> Array[Vector3i]:
		return []

	func attribution(_keys: Array[Vector3i]) -> String:
		return text


## With every figure chosen the page still ends above the panel's foot, whose imagery it shows can be read, and a choice made here is the desktop's too.
func test_every_figure_fits_on_the_page() -> void:
	var ui := _rig().panel().ui()
	ui.show_page(XrPanelUi.FIGURES)
	for id in FigureText.ALL:
		if not _navigation.chosen().has(id):
			ui.button("Map" + String(id).to_pascal_case()).pressed.emit()
	assert_array(_navigation.chosen()).is_equal(FigureText.ALL)
	ui.button("MapWhose%d" % LiveFigures.Whose.PLACE).pressed.emit()
	assert_int(_navigation.whose()).is_equal(LiveFigures.Whose.PLACE)
	ui.button("MapDone").pressed.emit()
	assert_str(String(ui.page())).is_equal(String(XrPanelUi.MAP))
	var credited: Credited = auto_free(Credited.new())
	add_child(credited)
	_page().map()._imagery = credited
	var foot := ui.button("Recentre").get_global_rect().position.y
	# A short credit, and one of several sources, which takes more lines: all of either can be read, and the map's buttons stay on the map.
	for text: String in ["Aerial survey 2026", "© ČÚZK, INSPIRE Cadastral Parcels, CC BY 4.0 · © ČÚZK – on-line · Aerial survey of the town 2026"]:
		credited.text = text
		_page().map()._redraw()
		await get_tree().process_frame
		await get_tree().process_frame
		_page().refresh()
		await get_tree().process_frame
		await get_tree().process_frame
		var source := _page().find_child("MapSource", true, false) as Label
		assert_str(source.text).is_equal(text)
		assert_bool(source.is_visible_in_tree()).is_true()
		assert_int(source.text_overrun_behavior).is_equal(TextServer.OVERRUN_NO_TRIMMING)
		assert_int(source.get_visible_line_count()).is_equal(source.get_line_count())
		var wide := source.get_theme_font(&"font").get_multiline_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, source.get_theme_font_size(&"font_size")).x
		assert_float(source.size.x * source.get_line_count()).append_failure_message("%s lines of %s for %s" % [source.get_line_count(), source.size.x, wide]).is_greater_equal(wide)
		assert_float(source.get_global_rect().end.y).is_less_equal(_page().get_global_rect().end.y + 0.5)
		assert_float(_page().get_global_rect().end.y).is_less_equal(foot)
		var tools := _page().find_child("MapTools", true, false) as Control
		var frame := _page().find_child("MapFrame", true, false) as Control
		assert_bool(frame.get_global_rect().encloses(tools.get_global_rect())).append_failure_message("%s in %s" % [tools.get_global_rect(), frame.get_global_rect()]).is_true()


## The words that say which cant the deficiency is with, and that the run is stale, are whole on the page in every language, with every figure shown.
func test_the_marks_fit_the_page() -> void:
	var before := TranslationServer.get_locale()
	var ui := _rig().panel().ui()
	ui.show_page(XrPanelUi.MAP)
	_page().set_process(false)
	for id in FigureText.ALL:
		_navigation.set_chosen(id, true)
	for locale: String in ["en", "cs", "de"]:
		TranslationServer.set_locale(locale)
		for state: String in ["design", "excess", "without"]:
			var figures := FigureMarks.marked(state)
			_page().figures_view().show_figures(figures)
			_page()._title.text = FigureText.title(figures)
			await get_tree().process_frame
			await get_tree().process_frame
			var view := _page().figures_view()
			for label: Label in [_page()._title, view._captions[FigureText.CANT], view._values[FigureText.CANT], view._captions[FigureText.DEFICIENCY], view._values[FigureText.DEFICIENCY]]:
				assert_bool(label.is_visible_in_tree()).is_true()
				assert_bool(FigureMarks.fits(label)).append_failure_message("%s: '%s' in %s" % [locale, label.text, label.size.x]).is_true()
			assert_float(_page().get_global_rect().end.y).is_less_equal(ui.button("Recentre").get_global_rect().position.y)
			assert_float(view.get_global_rect().end.y).is_less_equal(_page().get_global_rect().end.y + 0.5)
	TranslationServer.set_locale(before)

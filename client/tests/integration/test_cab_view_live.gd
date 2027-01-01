extends GdUnitTestSuite
## Where the features meet in the driver's cab (T-327, T-328, T-323, T-275), in the real scene on the Kralupy project with its run: the map's card, the
## desk, the floating panels, the names in the view, the tutorial's card, and one gradient on the desk and on the card.

const FIXTURE := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const MAIN := "res://scene/main.tscn"
const WAIT_S := 30.0

var _ready_s := IpcProcessSupervisor.startup_timeout_sec()
var _main: Node
var _window := Vector2i.ZERO


func before() -> void:
	Backend.start()
	await _until(func() -> bool: return Backend.state() == Backend.State.READY, _ready_s)


func after() -> void:
	if is_instance_valid(_main):
		_main.navigation().navigation().set_pin(NavigationCard.Pin.NO)
		_main.queue_free()
	if _window != Vector2i.ZERO:
		get_window().size = _window
	Session._drop_project_caches()
	Backend.shutdown()


func after_test() -> void:
	if is_instance_valid(_main):
		_main.camera_manager().set_mode(CameraManager.Mode.ORBIT)
		_main.navigation().navigation().set_pin(NavigationCard.Pin.HERE)
	TourLessons._lessons.clear()  # a test points the first lesson at a target of its own, and every later suite reads the same lessons


func _until(condition: Callable, timeout_s := WAIT_S) -> bool:
	var started := Time.get_ticks_msec()
	while not bool(condition.call()) and Time.get_ticks_msec() - started < timeout_s * 1000.0:
		await get_tree().process_frame
	return bool(condition.call())


func _frames(count := 6) -> void:
	for _i in count:
		await get_tree().process_frame


func _scene() -> bool:
	if is_instance_valid(_main):
		return true
	if Backend.state() != Backend.State.READY:
		fail("the backend did not start")
		return false
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	_window = get_window().size
	get_window().size = Vector2i(1280, 800)
	_main = (load(MAIN) as PackedScene).instantiate()
	get_tree().root.add_child(_main)
	assert_bool(await Session.import_coypu(ProjectSettings.globalize_path("res://").path_join(FIXTURE))).is_true()
	assert_bool(await _until(func() -> bool: return _main.is_scene_ready(), _ready_s * 4.0)).is_true()
	assert_bool(await _until(func() -> bool: return _main.playback() != null and _main.playback().is_bound())).is_true()
	_main.playback().pause()
	_main.playback().seek(_main.playback().duration() * 0.75)
	_main.navigation().navigation().set_pin(NavigationCard.Pin.HERE)
	assert_bool(await _until(func() -> bool: return _card().is_open())).append_failure_message("the map did not come").is_true()
	return true


func _card() -> NavigationCard:
	return _main.navigation().card()


## The app in the style `preset` in a window of `size`, looked at from the driver's seat.
func _sit_down(preset: StringName, size: Vector2i) -> void:
	_main.camera_manager().set_mode(CameraManager.Mode.ORBIT)
	get_window().size = size
	_main.shell().apply_preset(preset)
	await _frames()
	_main.camera_manager().set_mode(CameraManager.Mode.CAB)
	await _frames()
	assert_object(_main.cab_ride().cab()).is_not_null()


func _press_n() -> void:
	_main.shell().focus_regions().focus(UiShell.REGION_VIEW)
	var key := InputEventKey.new()
	key.keycode = KEY_N
	key.pressed = true
	get_viewport().push_input(key)
	await _frames(3)


## The card's lower edge stands over every place of the desk in the card's width, by the pixels the camera itself gives them.
func _is_over_the_desk(rect: Rect2) -> bool:
	var view: Rect2 = _main.shell().view_rect()
	var camera := _main.camera_manager().active_camera() as Camera3D
	var lead: CabInterior = _main.cab_ride().cab()
	for line in lead.model().top_lines:
		for i in line.size() - 1:
			for part in 11:
				var at := lead.global_transform * line[i].lerp(line[i + 1], part / 10.0)
				if camera.is_position_behind(at):
					continue
				var px := view.position + camera.unproject_position(at)
				if px.x >= rect.position.x and px.x <= rect.end.x and px.y <= rect.end.y:
					return false
	return true


func test_in_the_cab_the_map_keeps_off_the_desk_and_the_middle_of_the_view() -> void:
	if not await _scene():
		return
	var shell: UiShell = _main.shell()
	for case: Array in [[&"engineering", Vector2i(1280, 800), false, 0.75], [&"sandbox", Vector2i(1280, 800), false, 0.65],
			[&"engineering", Vector2i(1920, 1080), true, 0.75]]:
		await _sit_down(case[0], case[1])
		var card := _card()
		var told := "%s %s: %s" % [case[0], case[1], card.get_global_rect()]
		assert_bool(card.is_open()).append_failure_message(told).is_equal(case[2])
		assert_bool(card.lacks_room()).append_failure_message(told).is_false()
		var view := shell.view_rect()
		assert_bool(card.visible).is_true()
		assert_bool(card.is_closed()).append_failure_message(told).is_equal(not case[2])
		assert_float(card.get_global_rect().position.x).append_failure_message(told).is_greater_equal(view.position.x + view.size.x * case[3] - 1.0)  # a floating panel of Sandbox takes the side
		assert_bool(_is_over_the_desk(card.get_global_rect())).append_failure_message(told).is_true()
		_main.camera_manager().set_mode(CameraManager.Mode.ORBIT)
		await _frames()
		assert_bool(card.is_open()).append_failure_message(told).is_true()
		assert_float(card.get_global_rect().end.y).append_failure_message(told).is_equal_approx(shell.corner_room().end.y + view.position.y, 1.5)


## The small map opens over the desk while the pointer is on it, and the choice of the user holds again outside the cab.
func test_the_small_map_opens_in_the_cab_and_leaving_it_brings_the_kept_card_back() -> void:
	if not await _scene():
		return
	var card := _card()
	await _sit_down(&"engineering", Vector2i(1280, 800))
	assert_bool(card.is_closed()).is_true()
	card.set_process(false)
	card.watch(true, NavigationCard.OPEN_AFTER_S + 0.1)
	assert_bool(card.is_open()).is_true()
	assert_float(card.get_global_rect().position.y).is_less(_main.shell().view_rect().get_center().y)
	await _frames(3)
	assert_bool(card.is_open()).is_true()
	card.watch(false, NavigationCard.CLOSE_AFTER_S + 0.1)
	assert_bool(card.is_closed()).is_true()
	card.set_process(true)
	_main.camera_manager().set_mode(CameraManager.Mode.ORBIT)
	await _frames()
	assert_bool(card.is_open()).is_true()
	# Hidden by the key in the cab, it is hidden outside as well, and the key brings it back.
	await _sit_down(&"engineering", Vector2i(1280, 800))
	await _press_n()
	assert_bool(card.is_closed() or card.is_open()).is_false()
	await _press_n()
	assert_bool(card.is_closed()).is_true()


## Where the timeline floats over the view the driver looks further down, and the desk's keys stand over it.
func test_the_keys_stand_over_the_floating_timeline() -> void:
	if not await _scene():
		return
	for preset: StringName in [&"engineering", &"sandbox"]:
		for size: Vector2i in [Vector2i(1280, 800), Vector2i(1920, 1080)]:
			await _sit_down(preset, size)
			var view: Rect2 = _main.shell().view_rect()
			var camera := _main.camera_manager().active_camera() as Camera3D
			var lead: CabInterior = _main.cab_ride().cab()
			var free := Rect2(Vector2.ZERO, view.size)
			for id in lead.model().keys:
				for side: float in [-0.5, 0.5]:
					var at: Vector3 = lead.global_transform * (lead.model().keys[id] * Vector3(CabModel.KEY_SIZE.x * side, 0, CabModel.KEY_SIZE.z * 0.5))
					var px := camera.unproject_position(at)
					var told := "%s %s: %s at %s" % [preset, size, id, px]
					assert_bool(free.has_point(px)).append_failure_message(told).is_true()
					assert_bool(ViewClearance.point_clear(px, ViewClearance.panels(_main.shell()))).append_failure_message(told).is_true()
			assert_float(rad_to_deg(-camera.rotation.x)).is_between(8.9, 20.1)


## On the way past a name beside the track none of them, nor its leader, lies over the desk or a wall.
func test_no_name_is_written_over_the_desk() -> void:
	if not await _scene():
		return
	await _sit_down(&"engineering", Vector2i(1280, 800))
	var layer: LabelLayer = _main.label_editor()._layer
	var playback: PlaybackController = _main.playback()
	var view: Rect2 = _main.shell().view_rect()
	var camera := _main.camera_manager().active_camera() as Camera3D
	var lead: CabInterior = _main.cab_ride().cab()
	assert_bool(await _until(func() -> bool: return not layer._slot_of.is_empty())).append_failure_message("no name shows").is_true()
	# The way ahead stays free.
	for at: Vector2 in [Vector2(0.5, 0.45), Vector2(0.3, 0.3)]:
		assert_bool(ViewClearance.point_clear(view.size * at, ViewClearance.before_view(layer))).append_failure_message(str(at)).is_true()
	var seen := 0
	# Up to a kilometre's name and past it: it comes down the windscreen and would go on over the desk.
	var kilometre := ceilf(playback.lead_station() / 100.0) * 100.0
	var way := playback.run_table().direction()
	for step in 40:
		playback.seek_station(kilometre - way * (80.0 - step * 2.0))
		await _frames(2)
		await _until(func() -> bool: return layer.is_settled(), 1.0)
		var tops := PackedVector2Array()
		for p in lead.model().top_lines[0]:
			var at := lead.global_transform * p
			if not camera.is_position_behind(at):
				tops.append(camera.unproject_position(at))
		for slot: LabelLayer.Slot in layer._slot_of.values():
			if slot.alpha <= 0.0:
				continue
			seen += 1
			for p in tops:
				if p.x > slot.rect.position.x and p.x < slot.rect.end.x:
					assert_float(slot.rect.end.y).append_failure_message("%s over the desk" % slot.item.key).is_less(p.y)
			for i in tops.size() - 1:
				if slot.anchor.x >= tops[i].x and slot.anchor.x < tops[i + 1].x:
					assert_float(slot.anchor.y).append_failure_message("%s stands on the desk" % slot.item.key).is_less(lerpf(tops[i].y, tops[i + 1].y, inverse_lerp(tops[i].x, tops[i + 1].x, slot.anchor.x)))
	assert_int(seen).is_greater(50)


## The tutorial's card goes beside the map while there is a place; where there is none the map folds, and comes back after.
func test_the_tutorials_card_and_the_map_do_not_cover_each_other() -> void:
	if not await _scene():
		return
	get_window().size = Vector2i(1280, 800)
	var shell: UiShell = _main.shell()
	var tour: GuidedTour = _main.tour().tour()
	var card := _card()
	var taken: Array[Rect2] = []
	tour._registry.add_clear(func() -> Array[Rect2]: return taken)
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		await _frames()
		var map := card.get_global_rect()
		# Beside the map, over it, and with everything on both sides of it taken.
		for target: Rect2 in [Rect2(map.position - Vector2(60, 0), Vector2(50, 40)), Rect2(map.get_center(), Vector2(40, 30)), Rect2(0, 0, map.position.x, 800)]:
			var alone := target.position == Vector2.ZERO
			taken.assign([Rect2(map.end.x, 0, 1280.0 - map.end.x, 800)] if alone else [])
			tour._registry.add_target("probe", func() -> Variant: return target)
			tour._run = {"lesson": TourLessons.all()[0]["id"], "step": 0, "base": null, "armed": false, "project": "", "done": false, "hidden": false}
			TourLessons.steps(tour.lesson_id())[0]["targets"] = ["probe"]
			tour.set_process(true)
			await _frames()
			var folded := not card.is_open()
			var told := "%s %s: %s and %s" % [preset, target, tour.card().get_global_rect(), card.get_global_rect()]
			assert_bool(tour.card().is_visible_in_tree()).append_failure_message(told).is_true()
			if not folded:
				assert_bool(tour.card().get_global_rect().intersects(card.get_global_rect())).append_failure_message(told).is_false()
			assert_bool(folded).append_failure_message(told).is_equal(alone)
			var changed := 0
			for _frame in 10:
				await get_tree().process_frame
				changed += int(card.is_open() == folded)
			assert_int(changed).append_failure_message(told + " takes turns").is_equal(0)
			tour.end()
			await _frames(3)
			assert_bool(card.is_open()).append_failure_message(told).is_true()


## The tutorial's small button stands in the corner that the map takes in the cab.
func test_the_tutorials_small_button_stands_over_the_map_in_the_cab() -> void:
	if not await _scene():
		return
	await _sit_down(&"engineering", Vector2i(1920, 1080))
	var tour: GuidedTour = _main.tour().tour()
	tour._run = {"lesson": TourLessons.all()[0]["id"], "step": 0, "base": null, "armed": false, "project": "", "done": false, "hidden": true}
	tour.set_process(true)
	await _frames()
	assert_bool(tour.pill().visible).is_true()
	assert_bool(_card().is_open()).is_true()
	assert_bool(tour.pill().get_global_rect().intersects(_card().get_global_rect())).is_false()
	tour.end()
	await _frames(3)


func test_the_desk_and_the_map_tell_one_gradient_after_an_edit() -> void:
	if not await _scene():
		return
	await _sit_down(&"engineering", Vector2i(1280, 800))
	var ride: CabRide = _main.cab_ride()
	var playback: PlaybackController = _main.playback()
	var figures: LiveFigures = _main.navigation().navigation().figures
	var id := playback.alignment_id()
	var table := Session.alignment_table(id)
	assert_object(table).is_not_null()
	assert_str(CabSheet.stale_text(ride.readings())).is_empty()
	var kept: Dictionary = Session._alignment_tables[id]
	var edited := _with_gradient(table, 0.0123)
	Session._alignment_tables[id] = {"spacing_m": kept["spacing_m"], "table": edited}
	ride._refresh(ride.cab())
	var on_card := figures.of_train(playback)
	var way := playback.run_table().direction()
	assert_float(on_card.gradient).is_equal_approx(0.0123 * way, 1e-6)
	assert_float(ride.readings()["gradient"]).is_equal_approx(on_card.gradient * 1000.0, 1e-6)
	assert_str(CabSheet.place_text(ride.readings())).contains(FigureText.value(FigureText.GRADIENT, on_card))
	assert_str(FigureText.title(on_card)).is_equal("The train (run out of date)")
	assert_str(CabSheet.stale_text(ride.readings())).is_equal("Run out of date")
	assert_float(ride.readings()["speed_ms"]).is_equal_approx(on_card.speed_ms, 1e-6)
	assert_float(ride.readings()["stop_m"]).is_equal_approx(on_card.next_stop_m, 1e-3)
	var said := Fmt.distance(on_card.next_stop_m)
	assert_str(FigureText.value(FigureText.NEXT_STOP, on_card)).starts_with(said)
	# While the new table is on its way neither knows a gradient, and the desk keeps the run's own figures.
	Session._alignment_tables.erase(id)
	ride._refresh(ride.cab())
	assert_bool(is_nan(ride.readings()["gradient"])).is_true()
	assert_bool(is_nan(figures.of_train(playback).gradient)).is_true()
	assert_bool(ride.readings()["bound"]).is_true()
	Session._alignment_tables[id] = kept
	ride._refresh(ride.cab())
	assert_str(CabSheet.stale_text(ride.readings())).is_empty()


func _with_gradient(table: AlignmentTable, gradient: float) -> AlignmentTable:
	var rows := table.row_count()
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": table.alignment_id(), "row_count": rows, "station_start": table.station_start(), "station_end": table.station_end()}
	var rotations := PackedFloat32Array()
	var zeros := PackedFloat32Array()
	zeros.resize(rows)
	for _i in rows:
		rotations.append_array([0.0, 0.0, 0.0, 1.0])
	var gradients := zeros.duplicate()
	gradients.fill(gradient)
	envelope.blobs = {"station": PackedFloat32Array(Array(table.stations())), "position": table.positions(), "rotation": rotations, "roll": zeros, "pitch": zeros,
		"cant_mm": table.cant_mm_column(), "curvature": table.curvature_column(), "gradient": gradients, "elevation": zeros, "segment_index": PackedInt32Array()}
	return AlignmentTable.from_envelope(envelope)

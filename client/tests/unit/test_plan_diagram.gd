extends GdUnitTestSuite
## The time-distance diagram (T-295, criterion 2): its points and bands by formula, two trains that meet, the headway, and the view's axes,
## clock and clicks. The runs go at 10 m/s on a straight track, so a line's point at `t` is `10 (t - departure)`.

const EPS := PlanFixture.GOLDEN

var _table := PlanFixture.table("root")
var _beside := PlanFixture.table("beside")


## The root from 0 m to 2000 m, and a second track beside 500..1500 m whose stations begin at 0.
static func _diagram() -> PlanDiagram:
	return PlanDiagram.of({"root_id": "root", "name": "Line", "tracks": [
		{"alignment_id": "root", "name": "Line", "stations": [0.0, 2000.0], "root_stations": [0.0, 2000.0]},
		{"alignment_id": "beside", "name": "Second", "stations": [0.0, 500.0, 1000.0], "root_stations": [500.0, 1010.0, 1500.0]}]})


func test_a_lines_points_follow_the_formula_on_both_tracks() -> void:
	var diagram := _diagram()
	var line := diagram.line(PlanFixture.train(PlanFixture.run("r", 1, 100.0, 800.0, 400.0, 30.0), _table, 60.0, 400.0))
	assert_float(line[0].x).is_equal_approx(60.0, EPS)
	assert_float(line[-1].x).is_equal_approx(170.0, EPS)
	for point: Vector2 in line:
		var gone := 10.0 * (point.x - 60.0)
		var expected := 100.0 + (gone if gone <= 400.0 else maxf(400.0, gone - 300.0))
		assert_float(point.y).is_equal_approx(expected, 0.01)
	assert_bool(line.has(Vector2(100.0, 500.0)) and line.has(Vector2(130.0, 500.0))).is_true()  # the stop's own corners
	assert_float(diagram.distance_of("beside", 250.0)).is_equal_approx(755.0, EPS)
	var second := diagram.line(PlanFixture.train(PlanFixture.run("s", -1, 1000.0), _beside, 0.0, 400.0))
	assert_float(second[0].y).is_equal_approx(1500.0, EPS)
	assert_float(second[-1].y).is_equal_approx(500.0, EPS)
	assert_bool(diagram.has_track("elsewhere")).is_false()


func test_the_stops_of_both_directions_make_one_band_of_a_name() -> void:
	var trains: Array[PlanTrain] = [
		PlanFixture.train(PlanFixture.run("r", 1, 0.0, 1000.0, 400.0, 20.0, "Bridge"), _table, 0.0, 400.0),
		PlanFixture.train(PlanFixture.run("r", 1, 0.0, 1000.0, 400.0, 20.0, "Bridge"), _table, 200.0, 400.0),
		PlanFixture.train(PlanFixture.run("b", -1, 1000.0, 1000.0, 610.0, 20.0, "Bridge"), _table, 0.0, 400.0),
		PlanFixture.train(PlanFixture.run("c", 1, 0.0, 1000.0, 700.0, 20.0, "Mill"), _table, 0.0, 400.0)]
	var bands := _diagram().stop_bands(trains)
	assert_int(bands.size()).is_equal(2)
	assert_str(bands[0]["name"]).is_equal("Bridge")
	assert_float(bands[0]["from"]).is_equal_approx(380.0, EPS)
	assert_float(bands[0]["to"]).is_equal_approx(410.0, EPS)
	assert_str(bands[1]["name"]).is_equal("Mill")


## Head on: 10 m/s from 0 m and from 1000 m, so they meet in the middle after 50 s.
func test_two_trains_that_meet_on_one_track_are_marked_and_on_two_tracks_not() -> void:
	var forward := PlanFixture.train(PlanFixture.run("f", 1, 0.0, 400.0), _table, 0.0, 400.0)
	var reverse := PlanFixture.train(PlanFixture.run("b", -1, 500.0, 500.0), _table, 0.0, 400.0)
	var trains: Array[PlanTrain] = [forward, reverse]
	var marks := _diagram().marks(trains, 120.0)
	assert_int(marks.size()).is_equal(1)
	assert_str(marks[0]["kind"]).is_equal(PlanDiagram.MEET)
	assert_float(marks[0]["t"]).is_equal_approx(25.0, 0.01)
	assert_float(marks[0]["distance"]).is_equal_approx(250.0, 0.1)
	# In the middle of the line the second track lies beside, so the same meeting is no conflict there.
	trains = [PlanFixture.train(PlanFixture.run("f", 1, 600.0, 400.0), _table, 0.0, 400.0),
		PlanFixture.train(PlanFixture.run("b", -1, 1000.0, 400.0), _table, 0.0, 400.0)]
	assert_array(_diagram().marks(trains, 120.0)).is_empty()
	# On tracks of their own, and when one has arrived before the other starts, they do not meet.
	trains = [forward, PlanFixture.train(PlanFixture.run("b", -1, 500.0, 500.0), _beside, 0.0, 400.0)]
	assert_array(_diagram().marks(trains, 120.0)).is_empty()
	assert_dict(PlanDiagram.meeting(forward.run, PlanFixture.run("b", -1, 500.0, 500.0).shifted(100.0, 400.0))).is_empty()


func test_a_follower_under_the_headway_is_marked_at_its_closest() -> void:
	var run := PlanFixture.run("r")
	var trains: Array[PlanTrain] = []
	for start: float in [0.0, 120.0, 210.0]:
		trains.append(PlanFixture.train(run, _table, start, 400.0))
	var marks := _diagram().marks(trains, 120.0)
	assert_int(marks.size()).is_equal(1)
	assert_str(marks[0]["kind"]).is_equal(PlanDiagram.FOLLOW)
	assert_array([marks[0]["a"], marks[0]["b"]]).is_equal([1, 2])
	assert_float(marks[0]["gap_s"]).is_equal_approx(90.0, EPS)
	assert_array(_diagram().marks(trains, 90.0)).is_empty()
	# The one ahead stands 30 s at 400 m: 100 s behind at the start, 70 s after its stop.
	var stopping := PlanFixture.run("s", 1, 0.0, 1000.0, 400.0, 30.0)
	var least := PlanDiagram.least_gap(stopping.shifted(0.0, 400.0), run.shifted(100.0, 400.0))
	assert_float(least["gap_s"]).is_equal_approx(70.0, 0.1)
	assert_int(least["ahead"]).is_equal(0)
	# A faster start behind it: the follower that catches up is 0 s apart.
	assert_float(PlanDiagram.least_gap(stopping.shifted(0.0, 400.0), run.shifted(20.0, 400.0))["gap_s"]).is_equal(0.0)
	assert_float(PlanDiagram.least_gap(PlanFixture.run("d", -1, 1000.0).shifted(50.0, 400.0), PlanFixture.run("d", -1, 1000.0))["gap_s"]) \
		.is_equal_approx(50.0, EPS)


# --- the view ----------------------------------------------------------------------------------------------------------------------------

func _view() -> PlanDiagramView:
	var view: PlanDiagramView = auto_free(PlanDiagramView.new())
	add_child(view)
	view.size = Vector2(600.0, 240.0)
	var trains: Array[PlanTrain] = [PlanFixture.train(PlanFixture.run("r"), _table, 0.0, 400.0), PlanFixture.train(PlanFixture.run("r"), _table, 200.0, 400.0)]
	var none: Array[Dictionary] = []
	view.show_diagram(_diagram(), trains, none, 400.0)
	return view


func test_the_axes_and_the_turned_axes() -> void:
	var view := _view()
	var plot := view.plot_rect()
	assert_vector(view.place_of(0.0, 0.0)).is_equal_approx(Vector2(plot.position.x, plot.end.y), Vector2.ONE * 0.01)
	assert_vector(view.place_of(400.0, 1000.0)).is_equal_approx(Vector2(plot.end.x, plot.position.y), Vector2.ONE * 0.01)
	assert_vector(view.values_at(view.place_of(123.0, 456.0))).is_equal_approx(Vector2(123.0, 456.0), Vector2.ONE * 0.01)
	view.set_turned(true)
	plot = view.plot_rect()
	assert_vector(view.place_of(0.0, 0.0)).is_equal_approx(plot.position, Vector2.ONE * 0.01)
	assert_vector(view.place_of(400.0, 1000.0)).is_equal_approx(plot.end, Vector2.ONE * 0.01)
	assert_vector(view.values_at(view.place_of(123.0, 456.0))).is_equal_approx(Vector2(123.0, 456.0), Vector2.ONE * 0.01)


func test_a_press_on_a_line_chooses_its_train_and_beside_them_moves_the_clock() -> void:
	var view := _view()
	var chosen: Array = []
	var moved: Array = []
	view.train_chosen.connect(func(index: int) -> void: chosen.append(index))
	view.scrubbed.connect(func(seconds: float) -> void: moved.append(seconds))
	view.press_at(view.place_of(250.0, 500.0))
	assert_array(chosen).is_equal([1])
	assert_array(moved).is_empty()
	view.press_at(view.place_of(150.0, 200.0))
	assert_array(chosen).is_equal([1])
	assert_float(moved[0]).is_equal_approx(150.0, 0.01)
	# The clock is taken before a line under it.
	view.set_time(250.0)
	view.press_at(view.place_of(250.0, 500.0))
	assert_int(moved.size()).is_equal(2)


func test_the_moving_clock_repaints_nothing() -> void:
	var view := _view()
	await get_tree().process_frame
	await get_tree().process_frame
	var drawn := view.draw_count()
	for k in 20:
		view.set_time(10.0 * k)
		await get_tree().process_frame
	assert_int(view.draw_count()).is_equal(drawn)
	assert_float(view.time()).is_equal(190.0)


# --- the panel and the dialog ------------------------------------------------------------------------------------------------------------

func test_the_panel_lists_the_marks_and_a_choice_moves_the_clock_there() -> void:
	var panel: RunPlansPanel = auto_free(RunPlansPanel.new())
	add_child(panel)
	assert_bool(panel.make_button().disabled).is_true()
	var plans: Array[Dictionary] = [{"id": "p", "name": "Morning"}]
	panel.show_plans(plans, "p", true)
	var trains: Array[PlanTrain] = [PlanFixture.train(PlanFixture.run("r"), _table, 0.0, 400.0), PlanFixture.train(PlanFixture.run("r"), _table, 60.0, 400.0)]
	var diagrams: Array[PlanDiagram] = [_diagram()]
	panel.show_trains(trains, diagrams, 120.0, 400.0)
	assert_int(panel.marks().size()).is_equal(1)
	assert_int(panel.view().line_count()).is_equal(2)
	assert_str(PlanText.mark_words(panel.marks()[0])).contains("60")
	assert_str(PlanText.mark_tip(panel.marks()[0], trains)).contains(trains[1].name).contains(trains[0].name)
	assert_str(panel.hint_text()).is_empty()
	var moved: Array = []
	panel.scrubbed.connect(func(seconds: float) -> void: moved.append(seconds))
	panel._on_mark_chosen(0)
	assert_float(moved[0]).is_equal_approx(float(panel.marks()[0]["t"]), EPS)
	panel.show_plans([] as Array[Dictionary], "", true)
	assert_int(panel.view().line_count()).is_equal(0)
	assert_str(panel.hint_text()).is_not_empty()


## Trains `gap_s` apart, one after the other, so that each but the first is a place to look at.
func _followers(amount: int, gap_s := 60.0) -> Array[PlanTrain]:
	var trains: Array[PlanTrain] = []
	for k in amount:
		var train := PlanFixture.train(PlanFixture.run("r"), _table, gap_s * k, 800.0)
		train.service = 0
		train.service_name = "Forward"
		trains.append(train)
	return trains


func _panel_of(trains: Array[PlanTrain]) -> RunPlansPanel:
	var panel: RunPlansPanel = auto_free(RunPlansPanel.new())
	add_child(panel)
	panel.size = Vector2(900.0, 240.0)
	var plans: Array[Dictionary] = [{"id": "p", "name": "Morning"}]
	panel.show_plans(plans, "p", true)
	var diagrams: Array[PlanDiagram] = [_diagram()]
	panel.show_trains(trains, diagrams, 120.0, 800.0)
	return panel


func test_three_places_are_listed_until_all_are_asked_for() -> void:
	var panel := _panel_of(_followers(6))
	assert_int(panel.marks().size()).is_equal(5)
	assert_int(panel.marks_box().get_child_count()).is_equal(3)
	assert_bool(panel.all_button().visible).is_true()
	panel.all_button().pressed.emit()
	assert_int(panel.marks_box().get_child_count()).is_equal(5)
	panel.all_button().pressed.emit()
	assert_int(panel.marks_box().get_child_count()).is_equal(3)
	# Each place is a link to its time, which the keyboard reaches.
	var moved: Array = []
	panel.scrubbed.connect(func(seconds: float) -> void: moved.append(seconds))
	var link: LinkButton = panel.marks_box().get_child(1).get_child(1)
	assert_int(link.focus_mode).is_equal(Control.FOCUS_ALL)
	link.pressed.emit()
	assert_float(moved[0]).is_equal_approx(float(panel.marks()[1]["t"]), EPS)
	panel.show_trains(_followers(2), [_diagram()] as Array[PlanDiagram], 120.0, 800.0)
	assert_bool(panel.all_button().visible).is_false()


func test_the_controls_of_a_plan_and_the_way_to_the_first_one() -> void:
	var panel := _panel_of(_followers(2))
	assert_object(panel.tab_head()).is_same(panel.edit_button().get_parent())
	assert_bool(panel.make_button().is_visible_in_tree()).is_false()
	panel._fill_menu()
	var menu := panel.more_button().get_popup()
	for command: int in [RunPlansPanel.Command.MAKE, RunPlansPanel.Command.TURN, RunPlansPanel.Command.DELETE]:
		assert_int(menu.get_item_index(command)).is_greater_equal(0)
	menu.id_pressed.emit(RunPlansPanel.Command.TURN)
	assert_bool(panel.view().is_turned()).is_true()
	panel._fill_menu()
	assert_bool(menu.is_item_checked(menu.get_item_index(RunPlansPanel.Command.TURN))).is_true()
	var asked: Array = []
	panel.delete_requested.connect(func() -> void: asked.append("delete"))
	panel.make_requested.connect(func() -> void: asked.append("make"))
	menu.id_pressed.emit(RunPlansPanel.Command.DELETE)
	menu.id_pressed.emit(RunPlansPanel.Command.MAKE)
	assert_array(asked).is_equal(["delete", "make"])
	panel.show_plans([] as Array[Dictionary], "", true)
	assert_bool(panel.make_button().is_visible_in_tree()).is_true()
	assert_bool(panel.edit_button().visible or panel.more_button().visible).is_false()


func test_a_menu_entry_changes_the_track_of_the_diagram() -> void:
	var panel := _panel_of(_followers(3))
	var other := PlanDiagram.of({"name": "Other", "tracks": []})
	panel.show_trains(_followers(3), [_diagram(), other] as Array[PlanDiagram], 120.0, 800.0)
	assert_int(panel.view().line_count()).is_equal(3)
	panel._fill_menu()
	assert_int(panel.more_button().get_popup().get_item_index(RunPlansPanel.Command.TRACK + 1)).is_greater_equal(0)
	panel.more_button().get_popup().id_pressed.emit(RunPlansPanel.Command.TRACK + 1)
	assert_int(panel.view().line_count()).is_equal(0)


func test_the_time_stands_beside_the_diagram() -> void:
	var panel := _panel_of(_followers(2))
	panel.set_time(127.4)
	assert_str(panel.clock_text()).is_equal("2:07")
	panel.show_trains(_followers(2), [_diagram()] as Array[PlanDiagram], 120.0, 5000.0)
	panel.set_time(127.4)
	assert_str(panel.clock_text()).is_equal("0:02:07")
	panel.set_time(4000.0)
	assert_str(panel.clock_text()).is_equal("1:06:40")


func test_the_services_of_the_diagram_are_named_and_past_four_counted() -> void:
	var trains := _followers(6)
	for k in trains.size():
		trains[k].service = k
		trains[k].service_name = "Line %s" % k
	var panel := _panel_of(trains)
	assert_int(panel.services_box().get_child_count()).is_equal(5)
	var rest: Label = panel.services_box().get_child(4)
	assert_str(rest.text).contains("2")
	assert_str(rest.tooltip_text).is_equal("Line 4\nLine 5")
	panel.show_trains(trains.slice(0, 2), [_diagram()] as Array[PlanDiagram], 120.0, 800.0)
	assert_int(panel.services_box().get_child_count()).is_equal(2)


func test_directions_differ_without_their_colours() -> void:
	var there := PlanFixture.train(PlanFixture.run("a"), _table, 0.0, 400.0)
	var back := PlanFixture.train(PlanFixture.run("b", -1, 1000.0), _table, 0.0, 400.0)
	assert_bool(PlanDiagramView.is_dashed(there)).is_false()
	assert_bool(PlanDiagramView.is_dashed(back)).is_true()
	var view := _view()
	assert_object(PlanDiagramView.colour_of(view, Color("#1f77b4"))).is_equal(CoypuLook.of(view, &"accent"))
	assert_object(PlanDiagramView.colour_of(view, Color("#d1495b"))).is_equal(CoypuLook.of(view, &"ink"))
	assert_object(PlanDiagramView.colour_of(view, Color("#d62728"))).is_equal(Color("#d62728"))


func test_a_quick_plan_runs_both_ways_and_one_train_has_no_repeat() -> void:
	assert_array(PlanDialog.quick_services("f", "b", 600.0, 4)).is_equal([
		{"run_id": "f", "departure_s": 0.0, "trains": 4, "name": "Forward", "repeat_s": 600.0},
		{"run_id": "b", "departure_s": 0.0, "trains": 4, "name": "Reverse", "repeat_s": 600.0}])
	assert_array(PlanDialog.quick_services("f", "", 600.0, 1)).is_equal([{"run_id": "f", "departure_s": 0.0, "trains": 1, "name": "Forward"}])
	assert_str(PlanDialog.free_name(PackedStringArray(["Plan 1", "Plan 3"]))).is_equal("Plan 2")


func test_the_dialog_sends_what_it_shows_and_keeps_a_refusal() -> void:
	var dialog: PlanDialog = auto_free(PlanDialog.new())
	add_child(dialog)
	var sent: Array = []
	var refuse := [true]
	dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		await get_tree().process_frame
		sent.append([method, params])
		var reply := IpcEnvelope.new()
		reply.type = "err" if refuse[0] else "res"
		reply.error = {"code": "conflict", "message": "No."} if refuse[0] else {}
		reply.result = {"id": "p", "revision": 3}
		return reply
	var runs := [{"run_id": "f", "name": "Local", "alignment_id": "root", "trainset_id": "t", "direction": 1},
		{"run_id": "b", "name": "Back", "alignment_id": "root", "trainset_id": "t", "direction": -1},
		{"run_id": "x", "name": "No track", "alignment_id": null, "trainset_id": "t", "direction": 1}]
	dialog.make_plan(runs, PackedStringArray())
	assert_bool(await dialog.submit()).is_false()
	assert_str(dialog.error_text()).is_not_empty()
	assert_array(sent[0][1]["plan"]["services"].map(func(service: Dictionary) -> String: return service["run_id"])).is_equal(["f", "b"])
	refuse[0] = false
	var entry := {"id": "p", "plan": {"name": "Morning", "headway_s": 90.0, "services": [
		{"run_id": "old", "departure_s": 30.0, "repeat_s": 300.0, "trains": 2, "colour": "#d62728", "name": "Local"},
		{"run_id": "gone", "departure_s": 0.0, "repeat_s": null, "trains": 1, "colour": "#1f77b4", "name": ""}]},
		"runs": [{"run_id": "f"}, {"run_id": null}]}
	dialog.edit_plan(entry, runs)
	assert_int(dialog.row_count()).is_equal(2)
	assert_bool(await dialog.submit()).is_true()
	assert_dict(sent[1][1]).is_equal({"id": "p", "plan": {"name": "Morning", "headway_s": 90.0, "services": [
		{"run_id": "f", "departure_s": 30.0, "trains": 2, "colour": "#d62728", "name": "Local", "repeat_s": 300.0},
		{"run_id": "gone", "departure_s": 0.0, "trains": 1, "colour": "#1f77b4", "name": ""}]}})

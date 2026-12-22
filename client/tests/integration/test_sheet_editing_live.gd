extends GdUnitTestSuite
## Editing a sheet on paper against the real backend (T-221 B, acceptance criteria 6, 8 and 9). The Kralupy LandXML is imported into a
## new project and its longest alignment derived into a design. A sheet is made with one plan over the stretch between one curve's end
## and the next curve's start. On the Sheets page, Arrange mode then works through mouse events only:
## - it moves the frame;
## - it places an aligned dimension between the two key points, whose value equals the distance between them within 0.001 m. On that
##   straight the distance is the stations' difference, from `design.get`;
## - it drags a chainage label, which is drawn with its origin at the drop point, and hides it.
## Each of these is one step of the history: Undo brings back the composition before it (the same digest), and Redo the one after. A
## design edit that moves the track moves the dimension with it. A label's override survives a recompose and an Undo/Redo, and a hidden
## label is neither drawn nor counted as unplaced. The tests run in order and share the sheet. `after()` shuts the backend down and
## drops the Session's caches (F189).

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _WAIT_SEC := 120.0
const _PLAN_RECT := [40.0, 150.0, 640.0, 380.0]
## North up at 1:2000: a view along the alignment turns and moves with the track, so a design edit would hardly move the dimension on
## paper; a fixed orientation cannot follow the straight's turn.
const _PLAN_SCALE := 2000
## The plan's stretch reaches this far before the first key point and after the second.
const _MARGIN_M := 40.0
const _DISTANCE_TOLERANCE_M := 0.001
const _PI_MOVE_M := 8.0
## The dragged label's drop, in paper mm. An override wins (the composer never moves a dropped label), so one drop is enough.
const _LABEL_DROP := Vector2(0.0, -25.0)
## The dragged label is a chainage's: the composer justifies those `ml` or `mr`, never `bl`, so the drop proves the override's offset
## runs to the baseline start whatever the candidate justified.
const _LABEL_PREFIX := "chainage:"
## A dropped label's drawn origin against the drop point, in paper mm.
const _DROP_TOLERANCE_MM := 0.01
## A paper point read back through the float32 Vector2 of the client.
const _PAPER_TOLERANCE_MM := 1e-4

var _design_id := ""
var _sheet_id := ""
var _plan_id := ""
var _first := NAN  # the ST of a curve, a station in metres
var _second := NAN  # the TS of the next curve
var _pi_moved := -1
var _host: Control
var _session: SheetsSession
var _page: SheetsPage
var _window_size := Vector2i.ZERO
var _log: Array[Dictionary] = []


func before() -> void:
	_window_size = get_window().size
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	if (await Backend.request("project.new", {"crs": "EPSG:5514"})).type != "res":
		return
	var fixture := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await Backend.request("import.landxml", {"path": fixture}, _WAIT_SEC)
	if imported.type != "res":
		return
	var alignment_id := ""
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		if float(entry.get("length", 0.0)) > longest and not bool(entry.get("design", false)):
			longest = float(entry.get("length", 0.0))
			alignment_id = String(entry.get("alignment_id", ""))
	var derived := await Backend.request("design.derive", {"alignment_id": alignment_id}, _WAIT_SEC)
	if derived.type != "res":
		return
	Session.set_project_info((await Backend.request("project.get", {})).result)
	_design_id = String(derived.result.get("design_id", ""))
	if not await _choose_straight():
		return
	var made := await Backend.request("sheet_set.create", {"name": "Editing on paper"})
	var sheet := await Backend.request("sheet.create", {"sheet_set_id": String(made.result.get("sheet_set_id", "")), "title": "Plan",
		"template": "a1_landscape", "style": "neutral"})
	_sheet_id = String(sheet.result.get("sheet_id", ""))
	var added := await Backend.request("viewport.add", {"sheet_id": _sheet_id, "viewport": {"kind": "plan", "rect": _PLAN_RECT,
		"scale_n": _PLAN_SCALE, "orientation": "north_up", "options": {}, "target": {"kind": "alignment_range", "alignment_id": _design_id,
		"s_from": _first - _MARGIN_M, "s_to": _second + _MARGIN_M}}})
	if added.type != "res":
		return
	_plan_id = String(added.result.get("viewport_id", ""))
	get_window().size = Vector2i(1280, 800)
	_host = Control.new()
	_host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_host.size = Vector2(1280.0, 800.0)
	add_child(_host)
	_session = SheetsSession.new()
	_session.set_request_override(_logged)
	_host.add_child(_session)
	_page = SheetsPage.new()
	_page.size = Vector2(1280.0, 800.0)
	_host.add_child(_page)
	_page.setup(_session)
	await _session.refresh_list()
	await _session.refresh_templates()
	_session.show_sheet(_sheet_id, false)
	_page.show_sheet(_sheet_id)
	_session.set_page_shown(true)
	await _wait_until(func() -> bool: return _page.canvas().has_sheet() and not _session.is_composing())
	print("T-221 B live: the design %s, a plan of %.3f to %.3f m on the sheet %s" % [_design_id.left(8), _first - _MARGIN_M,
		_second + _MARGIN_M, _sheet_id.left(8)])


func after() -> void:
	if is_instance_valid(_host):
		_host.queue_free()
	Backend.shutdown()
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.clear_base_point()
	Session.selection().clear()
	Session._drop_project_caches()
	get_window().size = _window_size


func _logged(method: String, params: Dictionary) -> IpcEnvelope:
	var reply := await Backend.request(method, params, SheetsSession.COMPOSE_TIMEOUT_SEC if method == "drawing.compose" else _WAIT_SEC)
	_log.append({"method": method, "params": params.duplicate(true), "reply": reply})
	return reply


## Chooses the straight between the end (ST) of one curve and the start (TS) of the next, 60 to 400 m long, from `design.get`.
func _choose_straight() -> bool:
	var design := await Backend.request("design.get", {"design_id": _design_id})
	if design.type != "res":
		return false
	var info: Array = design.result.get("pi_info", [])
	for index in range(info.size() - 1):
		var end := float(info[index]["st_m"])
		var start := float(info[index + 1]["ts_m"])
		var curves := float(info[index]["cs_m"]) < end and float(info[index + 1]["st_m"]) > start
		if curves and start - end >= 60.0 and start - end <= 400.0:
			_first = end
			_second = start
			_pi_moved = int(info[index + 1]["index"])
			return true
	return false


func _wait_until(condition: Callable, timeout_sec: float = _WAIT_SEC) -> bool:
	var deadline := Time.get_ticks_msec() + int(timeout_sec * 1000.0)
	while not condition.call() and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	return condition.call()


## Whether the sheet was made; each test then starts with Arrange mode off, so one test's leftovers do not reach the next.
func _require_ready() -> bool:
	if _plan_id.is_empty() or _page == null or not _page.canvas().has_sheet():
		fail("the Kralupy design and its plan sheet could not be made")
		return false
	_page.set_arranging(false)
	return true


func _composition() -> Dictionary:
	return _session.composition(_sheet_id)


func _digest() -> String:
	return String((_composition().get("result", {}) as Dictionary).get("digest", ""))


## Waits for the shown sheet to be composed again after `before` (a digest) and for no compose to be in flight.
func _recomposed(before: String) -> bool:
	return await _wait_until(func() -> bool: return _digest() != before and not _session.is_composing())


## Undo, then Redo, each one step: the digest goes back to `earlier` and on to `later`.
func _check_one_step(earlier: String, later: String, what: String) -> void:
	assert_bool(await Session.undo()).append_failure_message("undo " + what).is_true()
	assert_bool(await _recomposed(later)).append_failure_message("recomposed after the undo of " + what).is_true()
	assert_str(_digest()).append_failure_message("the undo of %s brings the earlier composition back" % what).is_equal(earlier)
	assert_bool(await Session.redo()).append_failure_message("redo " + what).is_true()
	assert_bool(await _recomposed(earlier)).is_true()
	assert_str(_digest()).append_failure_message("the redo of %s" % what).is_equal(later)


func _pixel(paper: Vector2) -> Vector2:
	var canvas := _page.canvas()
	return ViewportTool.paper_to_canvas(paper, canvas.paper_size().y, canvas.zoom(), canvas.pan())


func _button(paper: Vector2, pressed: bool) -> InputEventMouseButton:
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.pressed = pressed
	event.position = _pixel(paper)
	event.alt_pressed = true
	return event


func _motion(paper: Vector2) -> InputEventMouseMotion:
	var event := InputEventMouseMotion.new()
	event.position = _pixel(paper)
	event.alt_pressed = true
	return event


## A drag with the left button from `from` to `to` (paper mm), Alt held so nothing snaps.
func _drag(from: Vector2, to: Vector2) -> void:
	var tool := _page.viewport_tool()
	tool.handle_event(_button(from, true))
	for step in range(1, 9):
		tool.handle_event(_motion(from.lerp(to, step / 8.0)))
	tool.handle_event(_button(to, false))


## The middle of the key-point tick of `station` in the plan, on paper: the composer's own item, read from the composition.
func _key_point(station: float) -> Vector2:
	var key := "key_point:%s:%d" % [_plan_id, roundi(station * 1000.0)]
	for path: Dictionary in ViewportTool.paper_paths(_composition(), [], key):
		if String(path["key"]) == key:
			var points: PackedVector2Array = path["points"]
			return (points[0] + points[points.size() - 1]) * 0.5
	return Vector2(NAN, NAN)


func _texts_keyed(key: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for text: Variant in (_composition().get("result", {}) as Dictionary).get("texts", []):
		if (text as Dictionary).get("key") == key:
			found.append(text)
	return found


func _dimension_paths(key: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for path: Dictionary in ViewportTool.paper_paths(_composition(), [], key):
		if String(path["key"]) == key:
			found.append(path)
	return found


func _plan_record() -> Dictionary:
	var got := await Backend.request("sheet.get", {"sheet_id": _sheet_id})
	for viewport: Variant in got.result.get("viewports", []):
		if String((viewport as Dictionary).get("id", "")) == _plan_id:
			return viewport
	return {}


func test_moving_the_frame_is_one_step_of_the_history() -> void:
	if not _require_ready():
		return
	_page.set_arranging(true)
	var tool := _page.viewport_tool()
	var frame := ViewportTool.frame_of(ViewportTool.frames_of(_composition()), _plan_id)
	var rect: Rect2 = frame["rect"]
	var start := Vector2.ZERO
	for corner: Vector2 in [Vector2(3.0, 3.0), Vector2(rect.size.x - 3.0, 3.0), Vector2(3.0, rect.size.y - 3.0), rect.size * 0.5]:
		tool.handle_event(_button(rect.position + corner, true))
		tool.handle_event(_button(rect.position + corner, false))
		if tool.selection().get("kind", "") == "frame":
			start = rect.position + corner
			break
	assert_dict(tool.selection()).is_equal({"kind": "frame", "id": _plan_id})
	var before := _digest()
	_drag(start, start + Vector2(10.0, 5.0))
	assert_bool(await _recomposed(before)).is_true()
	var moved := ViewportTool.frame_of(ViewportTool.frames_of(_composition()), _plan_id)
	assert_vector((moved["rect"] as Rect2).position).is_equal_approx(rect.position + Vector2(10.0, 5.0), Vector2(1e-3, 1e-3))
	var sets := _log.filter(func(entry: Dictionary) -> bool: return entry["method"] == "viewport.set")
	assert_int(sets.size()).is_equal(1)
	await _check_one_step(before, _digest(), "the frame's move")
	tool.clear_selection()


func test_an_aligned_dimension_between_two_key_points_shows_their_distance_and_follows_the_track() -> void:
	if not _require_ready():
		return
	var tool := _page.viewport_tool()
	var p1 := _key_point(_first)
	var p2 := _key_point(_second)
	assert_bool(is_finite(p1.x) and is_finite(p2.x)).append_failure_message("both key points are drawn in the plan").is_true()
	if not (is_finite(p1.x) and is_finite(p2.x)):
		return
	_page.start_dimension("linear_aligned")
	var picks_before := _log.filter(func(entry: Dictionary) -> bool: return entry["method"] == "drawing.pick").size()
	# Half a millimetre off each tick: the backend snaps to the key point.
	for point: Vector2 in [p1 + Vector2(0.4, 0.3), p2 + Vector2(-0.3, 0.4)]:
		var event := _button(point, true)
		event.alt_pressed = false
		tool.handle_event(event)
		var count := tool.dimension_tool().picked_anchors().size()
		assert_bool(await _wait_until(func() -> bool: return tool.dimension_tool().picked_anchors().size() > count or tool.dimension_tool().needs_offset())).is_true()
		tool.handle_event(_button(point, false))
	var picks := _log.filter(func(entry: Dictionary) -> bool: return entry["method"] == "drawing.pick").slice(picks_before)
	assert_int(picks.size()).is_equal(2)
	for pick: Dictionary in picks:
		assert_str(String((pick["reply"] as IpcEnvelope).result.get("snapped", ""))).is_equal("key_point")
	var before := _digest()
	var middle := (p1 + p2) * 0.5 + Vector2(0.0, 12.0)
	tool.handle_event(_motion(middle))
	tool.handle_event(_button(middle, true))
	tool.handle_event(_button(middle, false))
	assert_bool(await _recomposed(before)).is_true()
	var record := await _plan_record()
	var dimensions: Array = record.get("dimensions", [])
	assert_int(dimensions.size()).is_equal(1)
	# The anchors stored are the ones `drawing.pick` answered, unchanged.
	assert_array(dimensions[0]["points"]).is_equal([(picks[0]["reply"] as IpcEnvelope).result["anchor"], (picks[1]["reply"] as IpcEnvelope).result["anchor"]])
	var key := "dim:%s:%s" % [_plan_id, String(dimensions[0]["id"])]
	var texts := _texts_keyed(key)
	assert_int(texts.size()).is_equal(1)
	var number := RegEx.create_from_string("-?[0-9]+(\\.[0-9]+)?").search(String(texts[0]["text"]))
	assert_object(number).append_failure_message("a number in %s" % texts[0]["text"]).is_not_null()
	var shown := float(number.get_string()) if number != null else NAN
	print("T-221 B live: the aligned dimension shows %s; the straight's stations give %.6f m" % [texts[0]["text"], _second - _first])
	assert_float(shown).is_equal_approx(_second - _first, _DISTANCE_TOLERANCE_M)
	await _check_one_step(before, _digest(), "the dimension's addition")
	tool.handle_key(_escape())
	# A design edit that moves the next curve's vertex moves the dimension's second end with the track.
	var lines_before := _dimension_paths(key)
	var design := await Backend.request("design.get", {"design_id": _design_id})
	var pi: Dictionary = design.result["pis"][_pi_moved]
	var previous: Dictionary = design.result["pis"][_pi_moved - 1]
	# Across the straight, so the track the dimension's ends sit on turns.
	var along := Vector2(float(pi["e"]) - float(previous["e"]), float(pi["n"]) - float(previous["n"])).normalized()
	var composed := _digest()
	var edited := await Backend.request("design.edit", {"design_id": _design_id, "edit": {"kind": "move_pi", "index": _pi_moved,
		"e": float(pi["e"]) - along.y * _PI_MOVE_M, "n": float(pi["n"]) + along.x * _PI_MOVE_M}})
	assert_str(edited.type).append_failure_message(str(edited.error)).is_equal("res")
	assert_bool(await _recomposed(composed)).is_true()
	var lines_after := _dimension_paths(key)
	assert_int(lines_after.size()).is_equal(lines_before.size())
	var moved := 0.0
	for index in lines_after.size():
		var a: PackedVector2Array = lines_before[index]["points"]
		var b: PackedVector2Array = lines_after[index]["points"]
		for at in mini(a.size(), b.size()):
			moved = maxf(moved, a[at].distance_to(b[at]))
	print("T-221 B live: after the vertex moved %.1f m across the straight, the dimension moved up to %.2f mm on paper" % [_PI_MOVE_M, moved])
	assert_float(moved).append_failure_message("the dimension moved with the track").is_greater(0.5)
	assert_int(_texts_keyed(key).size()).is_equal(1)
	for issue: Variant in (_composition()["result"] as Dictionary).get("issues", []):
		assert_str(String((issue as Dictionary).get("key", ""))).is_not_equal("drawing.dimension_anchor_lost")
	assert_bool(await Session.undo()).is_true()
	assert_bool(await _recomposed(_digest())).is_true()
	assert_str(_digest()).is_equal(composed)


func test_a_dragged_label_keeps_its_override_across_a_recompose_and_undo_redo_and_a_hidden_one_is_not_drawn() -> void:
	if not _require_ready():
		return
	_page.set_arranging(true)
	var tool := _page.viewport_tool()
	var label := {}
	for candidate: Dictionary in LabelTool.labels_of(_composition()):
		if String(candidate["viewport"]) != _plan_id or not String(candidate["key"]).begins_with(_LABEL_PREFIX):
			continue
		var along := Vector2(cos(float(candidate["rotation"])), sin(float(candidate["rotation"])))
		var at: Vector2 = candidate["origin"] + (along + Vector2(-along.y, along.x)) * 0.3 * float(candidate["em_mm"])
		tool.handle_event(_button(at, true))
		tool.handle_event(_button(at, false))
		if String(tool.selection().get("kind", "")) == "label":
			label = tool.selection()["label"]
			break
	assert_dict(label).append_failure_message("a chainage label of the plan can be selected").is_not_empty()
	if label.is_empty():
		return
	var key := String(label["key"])
	var along := Vector2(cos(float(label["rotation"])), sin(float(label["rotation"])))
	var grab: Vector2 = label["origin"] + (along + Vector2(-along.y, along.x)) * 0.3 * float(label["em_mm"])
	var before := _digest()
	var composes := _session.compose_requests()
	_drag(grab, grab + _LABEL_DROP)
	assert_bool(await _wait_until(func() -> bool: return _session.compose_requests() > composes and not _session.is_composing())).is_true()
	var expected := LabelTool.drop_offset(label, _LABEL_DROP)
	var override: Dictionary = ((await _plan_record()).get("label_overrides", {}) as Dictionary).get(key, {})
	assert_float(float(override["offset_mm"][0])).is_equal_approx(expected.x, _PAPER_TOLERANCE_MM)
	assert_float(float(override["offset_mm"][1])).is_equal_approx(expected.y, _PAPER_TOLERANCE_MM)
	# Drawn exactly where it was dropped: its origin is the drop point, in the rotation it had.
	var texts := _texts_keyed(key)
	assert_int(texts.size()).is_equal(1)
	if texts.size() != 1:
		return
	var drop_point: Vector2 = (label["origin"] as Vector2) + _LABEL_DROP
	var drawn := Vector2(float(texts[0]["origin"][0]), float(texts[0]["origin"][1]))
	print("T-221 B live: the label %s dropped %s is drawn %.4f mm from the drop point" % [key, _LABEL_DROP, drawn.distance_to(drop_point)])
	assert_float(drawn.distance_to(drop_point)).is_less_equal(_DROP_TOLERANCE_MM)
	assert_float(float(texts[0]["rotation"])).is_equal_approx(float(label["rotation"]), 1e-6)
	var after_drag := _digest()
	await _check_one_step(before, after_drag, "the label's drag")
	assert_float(float((await _plan_record())["label_overrides"][key]["offset_mm"][0])).is_equal_approx(expected.x, _PAPER_TOLERANCE_MM)
	# Hidden, it is neither drawn nor unplaced; shown again from the options, it is drawn where it was moved to.
	await tool.hide_label(_plan_id, key)
	assert_bool(await _recomposed(after_drag)).is_true()
	assert_int(_texts_keyed(key).size()).is_equal(0)
	for unplaced: Variant in (_composition()["result"] as Dictionary).get("unplaced", []):
		assert_bool((unplaced as Dictionary).get("key") == key).append_failure_message("the hidden label is not unplaced").is_false()
	var hidden := _digest()
	await _check_one_step(after_drag, hidden, "the label's hiding")
	await _page.open_viewport_options(_plan_id)
	var rows := _page.options_dialog().hidden_rows()
	assert_int(rows.size()).is_equal(1)
	(rows[0]["button"] as Button).pressed.emit()
	assert_bool(await _recomposed(hidden)).is_true()
	assert_str(_digest()).is_equal(after_drag)
	_page.options_dialog().hide()


func test_the_page_hiding_ends_the_mode() -> void:
	if not _require_ready():
		return
	_page.set_arranging(true)
	_page.visible = false
	await get_tree().process_frame
	assert_bool(_page.is_arranging()).is_false()
	_page.visible = true


func _escape() -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = KEY_ESCAPE
	event.pressed = true
	return event

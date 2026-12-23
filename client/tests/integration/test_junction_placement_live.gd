extends GdUnitTestSuite
## Placing junctions against the real backend (T-188, acceptance criteria 1, 2, 3, 5 and 6). The Kralupy LandXML is imported into a
## new project and its longest alignment is derived into a design; T-178's parallel track is added 4.0 m to its left, and a synthetic
## straight design crosses the design at 1:9 on its long straight. A [JunctionEditor] runs with the shell in a 1280 x 720 view, and
## every tool is driven by scripted pointer and key events through the editor's own input paths, its requests recorded on the way.
##
## 1. Every built-in heavy-rail family, so every built-in kind, is placed through its tool: each placement is one history entry, it is
##    drawn, and undo and redo take it away and bring it back.
## 2. A 2 s hover updates the ghost at least 30 times a second with one preview in flight; the frame times are printed. Ten commits,
##    each a turnout placed at its own station and undone, draw with a median within 300 ms and nine in ten within 450 ms; the samples
##    are printed.
## 3. The same placement in the plan view (a top-down orthographic camera, as the plan view's) and in 3D sends the same
##    `junction.place` params.
## 5. A main-track edit that runs a transition into a turnout flags it: the marker, the Layers row's warning and the Inspector's reason
##    appear, and undo clears them.
## 6. The Inspector's station, flip hand and delete each send exactly one command, and the view follows.
##
## `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
## A station on Kralupy's long straight (about 1088 to 3471), clear of the crossing design.
const _TURNOUT_STATION := 2500.0
## The station the crossing design crosses the design at, on the same straight.
const _CROSSING_STATION := 2000.0
const _SPACING_M := 4.0
const _CROSSING_RATIO := 9.0
const _CROSSING_HALF_M := 300.0
## A turnout here is flagged when the transition into PI 4's curve is lengthened to 150 m (T-187's regeneration test).
const _FLAG_STATION := 3400.0
const _FLAG_PI := 4
const _FLAG_TRANSITION_M := 150.0
const _POINTER_OFFSET_M := 1.0
const _GHOST_RATE_MIN := 30.0
const _HOVER_SEC := 2.0
## The commit timing rule ([TimingBudget]): the median of the samples within the limit, and nine in ten within 1.5 times it.
const _COMMIT_MEDIAN_LIMIT_MS := 300.0
## The commits timed: one turnout at each station, on the long straight and clear of the crossing design. Ten, so the nine-in-ten
## rule leaves room for one slow commit.
const _COMMIT_STATIONS: Array[float] = [2420.0, 2440.0, 2460.0, 2480.0, 2500.0, 2520.0, 2540.0, 2560.0, 2580.0, 2600.0]
## How long a junction's mesh may take to be drawn on a loaded machine: a scissors' mesh is the largest, about 1.5 s of backend work.
const _MESH_LIMIT_SEC := 30.0

var _design_id := ""
var _parallel_id := ""
var _crossing_id := ""
var _families: Array = []
var _host: Control
var _shell: UiShell
var _viewport: SubViewport
var _camera: Camera3D
var _editor: JunctionEditor
var _sent: Array = []  # [method, params] of every request the editor sent
var _placed: Array = []  # the ids the tool placed
var _waited_ms := 0.0
var _timings := {}  # the waits of the placement now, in ms


## T-250 (F186): a refused request (a frame table among them) shows its error in the run's log, so the cause of a refusal
## between two commits shows in the next full run.
func _print_refusal(code: String, message: String) -> void:
	print("T-250 F186: a request was refused: %s: %s" % [code, message])


func before() -> void:
	EventBus.backend_error.connect(_print_refusal)
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	var created := await Backend.request("project.new", {})
	if created.type != "res":
		return
	var xml := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await Backend.request("import.landxml", {"path": xml})
	if imported.type != "res":
		return
	var alignment_id := ""
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		if float(entry.get("length", 0.0)) > longest and not bool(entry.get("design", false)):
			longest = float(entry.get("length", 0.0))
			alignment_id = String(entry.get("alignment_id", ""))
	var project := await Backend.request("project.get", {})
	Session.set_project_info(project.result)
	var derived := await Backend.request("design.derive", {"alignment_id": alignment_id})
	if derived.type != "res" or not bool(derived.result.get("stored", false)):
		return
	_design_id = String(derived.result.get("design_id", ""))
	var parallel := await Backend.request("design.add_parallel",
		{"reference_id": _design_id, "side": 1, "rule": {"d": _SPACING_M}, "name": "Parallel"})
	if parallel.type != "res":
		return
	_parallel_id = String(parallel.result.get("design_id", ""))
	# The crossing: a straight, level design through the design's centre at the crossing station, at 1:9 to it.
	var table := await Session.fetch_alignment_table(_design_id)
	var sample := table.sample(_CROSSING_STATION)
	var tangent := -Basis(sample.rotation).z
	var heading := atan2(-tangent.z, tangent.x) + atan(1.0 / _CROSSING_RATIO)
	var at := Origin.from_godot(sample.position)
	var de := _CROSSING_HALF_M * cos(heading)
	var dn := _CROSSING_HALF_M * sin(heading)
	var crossing := await Backend.request("design.create", {
		"name": "Crossing", "mode": "heavy_rail",
		"pis": [{"e": at.x - de, "n": at.y - dn}, {"e": at.x + de, "n": at.y + dn}],
		"vpis": [{"station": 0.0, "height": at.z}, {"station": 2.0 * _CROSSING_HALF_M, "height": at.z}],
	})
	if crossing.type != "res":
		return
	_crossing_id = String(crossing.result.get("design_id", ""))
	var families := await Backend.request("junction.families", {})
	_families = families.result.get("families", [])
	await Session.refresh_mirror()


func after() -> void:
	if EventBus.backend_error.is_connected(_print_refusal):
		EventBus.backend_error.disconnect(_print_refusal)
	Backend.shutdown()
	Origin.clear_base_point()
	Session.selection().clear()


func before_test() -> void:
	_sent.clear()
	_placed.clear()
	_host = Control.new()
	_host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_host.size = Vector2(1280.0, 720.0)
	add_child(_host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	_host.add_child(_shell)
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(1280, 720)
	add_child(_viewport)
	_camera = Camera3D.new()
	_camera.far = 20000.0
	_viewport.add_child(_camera)
	_camera.make_current()
	_editor = JunctionEditor.new()
	add_child(_editor)
	_editor.setup(null, _viewport, _shell)
	_editor.set_request_override(func(method: String, params: Dictionary) -> IpcEnvelope:
		_sent.append([method, params.duplicate(true)])
		return await Backend.request(method, params))
	_editor.tool().placed.connect(func(id: String, _envelope: IpcEnvelope) -> void: _placed.append(id))
	await _editor.refresh()


func after_test() -> void:
	_editor.end_tool()
	Session.selection().clear()
	_editor.queue_free()
	_viewport.queue_free()
	_host.queue_free()
	await get_tree().process_frame


func _require_ready() -> bool:
	if _design_id.is_empty() or _parallel_id.is_empty() or _crossing_id.is_empty() or _families.is_empty():
		fail("the Kralupy tracks could not be made")
		return false
	return true


func _family(family_name: String) -> Dictionary:
	for family: Dictionary in _families:
		if String(family.get("name", "")) == family_name:
			return family
	return {}


func _table(design_id: String) -> AlignmentTable:
	return Session.alignment_table(design_id) if Session.alignment_table(design_id) != null else await Session.fetch_alignment_table(design_id)


## The point `offset` metres left of `design_id`'s centre at `station` (Godot axes).
func _beside(design_id: String, station: float, offset: float) -> Vector3:
	var table: AlignmentTable = await _table(design_id)
	var sample := table.sample(station)
	var tangent := -Basis(sample.rotation).z
	var left := Vector3(tangent.z, 0.0, -tangent.x).normalized()
	return sample.position + left * offset


## A 3D view: the camera stands above and behind `target`, looking down at it.
func _look_at(target: Vector3, distance: float = 60.0) -> void:
	_camera.projection = Camera3D.PROJECTION_PERSPECTIVE
	_camera.look_at_from_position(target + Vector3(0.0, distance, distance * 0.35), target)


## The plan view's camera: orthographic, straight down, north up, as [PlanViewMode]'s.
func _plan_at(target: Vector3, size_m: float = 80.0) -> void:
	_camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	_camera.keep_aspect = Camera3D.KEEP_HEIGHT
	_camera.size = size_m
	_camera.look_at_from_position(target + Vector3(0.0, 400.0, 0.0), target, Vector3.FORWARD)


func _move(at: Vector3) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = _camera.unproject_position(at)
	_editor.handle_world_event(motion)


func _click(at: Vector3) -> void:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = _camera.unproject_position(at)
	_editor.handle_world_event(press)
	var release := press.duplicate() as InputEventMouseButton
	release.pressed = false
	_editor.handle_world_event(release)


## Moves the pointer to `at` and waits until the newest preview's reply is drawn.
func _hover(at: Vector3) -> void:
	_move(at)
	var waited := 0.0
	while _editor.tool().in_flight() > 0 and waited < 5.0:
		await get_tree().process_frame
		waited += get_process_delta_time()
	await get_tree().process_frame


## Waits until `condition` holds, at most `limit_sec`; [member _waited_ms] is how long it took.
func _wait_until(condition: Callable, limit_sec: float = 20.0) -> bool:
	var started := Time.get_ticks_usec()
	while not bool(condition.call()) and Time.get_ticks_usec() - started < int(limit_sec * 1e6):
		await get_tree().process_frame
	_waited_ms = float(Time.get_ticks_usec() - started) / 1000.0
	return bool(condition.call())


func _history_cursor() -> int:
	var listed := await Backend.request("history.list", {})
	return int(listed.result.get("cursor", -1))


func _sent_of(method: String) -> Array:
	return _sent.filter(func(entry: Array) -> bool: return entry[0] == method)


## The pointer path of one placement of `family`: a list of [point, click] steps.
func _steps_of(family: Dictionary) -> Array:
	var kind := String(family.get("kind", ""))
	match kind:
		"symmetrical_turnout":
			var table: AlignmentTable = await _table(_design_id)
			return [[await _beside(_design_id, table.station_end() - 10.0, _POINTER_OFFSET_M), true]]
		"crossover", "scissors":
			return [[await _beside(_design_id, _TURNOUT_STATION, _POINTER_OFFSET_M), true],
				[await _beside(_design_id, _TURNOUT_STATION, _SPACING_M), true]]
		"diamond", "single_slip", "double_slip":
			return [[await _beside(_design_id, _CROSSING_STATION, 0.0), true]]
	return [[await _beside(_design_id, _TURNOUT_STATION, _POINTER_OFFSET_M), true]]


## Places `family` through its tool along `steps`; returns the placed junction's id, or "" when nothing was placed.
func _place(family: Dictionary, steps: Array) -> String:
	_editor.picker().choose(String(family.get("sha256", "")))
	var started: bool = await _editor.start_tool(JunctionTool.tool_of(String(family.get("kind", ""))))
	assert_bool(started).append_failure_message(String(family.get("name", ""))).is_true()
	var placed_before := _placed.size()
	for step: Array in steps:
		_look_at(step[0])
		await _hover(step[0])
		if bool(step[1]):
			_click(step[0])
			await get_tree().process_frame
	await _wait_until(func() -> bool: return _placed.size() > placed_before or not _editor.tool().refusal().is_empty())
	if _placed.size() == placed_before:
		print("T-188 live: %s was not placed: %s (last preview %s)" % [family.get("name"), _editor.tool().refusal(), str(_editor.tool().last_reply().get("key"))])
		_editor.end_tool()
		return ""
	var id: String = _placed[-1]
	await _wait_until(func() -> bool: return not _editor.layer().junction(id).is_empty() and (_editor.layer().mesh_node(id) != null or _editor.layer().is_flagged(id)),
		_MESH_LIMIT_SEC)
	_timings["drawn"] = _waited_ms
	return id


## Criterion 1.
func test_every_builtin_kind_places_through_its_tool_as_one_history_entry_and_undo_and_redo_work() -> void:
	if not _require_ready():
		return
	var kinds := {}
	for family: Dictionary in _families:
		if String(family.get("mode", "")) != "heavy_rail":
			continue
		var family_name := String(family.get("name", ""))
		var cursor := await _history_cursor()
		var places_before := _sent_of("junction.place").size()
		var id := await _place(family, await _steps_of(family))
		assert_str(id).append_failure_message("%s was not placed" % family_name).is_not_empty()
		if id.is_empty():
			continue
		assert_int(_sent_of("junction.place").size() - places_before).append_failure_message(family_name).is_equal(1)
		assert_int(await _history_cursor()).append_failure_message(family_name).is_equal(cursor + 1)
		var record := _editor.layer().junction(id)
		assert_str(String(record.get("status", ""))).append_failure_message(family_name).is_equal("ok")
		assert_object(_editor.layer().mesh_node(id)).append_failure_message(family_name).is_not_null()
		for leg_id: Variant in (record.get("legs", {}) as Dictionary).values():
			assert_bool(await _wait_until(func() -> bool: return _editor.layer().leg_corridor(String(leg_id)) != null)) \
				.append_failure_message("%s: the leg %s is not drawn" % [family_name, leg_id]).is_true()
			_timings["leg"] = _waited_ms
		assert_str(String(Session.selection().id())).append_failure_message("the placed junction is not selected").is_equal(id)
		assert_bool(_editor.tool().is_active()).is_false()
		# Undo takes it away, redo brings it back, and undo again leaves the project as it was.
		assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
		assert_bool(await _wait_until(func() -> bool: return _editor.layer().junction(id).is_empty())) \
			.append_failure_message("%s: undo left it drawn" % family_name).is_true()
		_timings["undo"] = _waited_ms
		assert_object(_editor.layer().mesh_node(id)).is_null()
		assert_str((await Backend.request("history.redo", {})).type).is_equal("res")
		assert_bool(await _wait_until(func() -> bool: return _editor.layer().mesh_node(id) != null, _MESH_LIMIT_SEC)) \
			.append_failure_message("%s: redo did not draw it" % family_name).is_true()
		_timings["redo"] = _waited_ms
		assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
		assert_bool(await _wait_until(func() -> bool: return _editor.layer().junction(id).is_empty())).is_true()
		assert_int(await _history_cursor()).is_equal(cursor)
		kinds[String(family.get("kind", ""))] = true
		print("T-188 live: %s (%s) placed, %d legs, undone and redone; waited (ms) %s" % [
			family_name, family.get("kind"), (record.get("legs", {}) as Dictionary).size(), JSON.stringify(_timings)])
	assert_array(kinds.keys()).contains_exactly_in_any_order(
		["turnout", "symmetrical_turnout", "crossover", "scissors", "diamond", "single_slip", "double_slip"])


## Criterion 3.
func test_the_same_placement_in_plan_and_in_3d_sends_the_same_params() -> void:
	if not _require_ready():
		return
	var params: Array = []
	for plan: bool in [false, true]:
		for family_name: String in ["heavy_rail_turnout_r300_1in9", "heavy_rail_crossover_r300_1in9"]:
			var family := _family(family_name)
			var steps := await _steps_of(family)
			_editor.picker().choose(String(family.get("sha256", "")))
			assert_bool(await _editor.start_tool(JunctionTool.tool_of(String(family.get("kind", ""))))).is_true()
			var placed_before := _placed.size()
			for step: Array in steps:
				if plan:
					_plan_at(step[0])
				else:
					_look_at(step[0])
				await _hover(step[0])
				_click(step[0])
				await get_tree().process_frame
			await _wait_until(func() -> bool: return _placed.size() > placed_before)
			assert_int(_placed.size()).append_failure_message("%s in %s" % [family_name, "plan" if plan else "3D"]).is_equal(placed_before + 1)
			params.append((_sent_of("junction.place")[-1] as Array)[1])
			await _wait_until(func() -> bool: return _editor.layer().mesh_node(_placed[-1]) != null, _MESH_LIMIT_SEC)
			await Backend.request("history.undo", {})
			await _wait_until(func() -> bool: return _editor.layer().junctions().is_empty())
	print("T-188 live: junction.place in 3D %s" % JSON.stringify(params.slice(0, 2)))
	print("T-188 live: junction.place in plan %s" % JSON.stringify(params.slice(2, 4)))
	assert_int(params.size()).is_equal(4)
	assert_dict(params[2]).is_equal(params[0])
	assert_dict(params[3]).is_equal(params[1])
	assert_str(String(params[0]["placement"]["hand"])).is_equal("left")
	assert_str(String(params[1]["placement"]["second"])).is_equal(_parallel_id)


static func _percentile(samples: Array, fraction: float) -> float:
	var sorted := samples.duplicate()
	sorted.sort()
	return float(sorted[clampi(int(ceil(fraction * sorted.size())) - 1, 0, sorted.size() - 1)])


## Criterion 2, the ghost.
func test_the_ghost_keeps_30_updates_a_second_with_one_preview_in_flight() -> void:
	if not _require_ready():
		return
	var family := _family("heavy_rail_turnout_r300_1in9")
	_editor.picker().choose(String(family.get("sha256", "")))
	assert_bool(await _editor.start_tool(JunctionTool.TOOL_TURNOUT)).is_true()
	var centre := await _beside(_design_id, _TURNOUT_STATION, _POINTER_OFFSET_M)
	_look_at(centre, 120.0)
	await _hover(centre)
	var path := PackedVector3Array()
	for step in 200:
		path.append(await _beside(_design_id, _TURNOUT_STATION - 50.0 + 0.5 * float(step), _POINTER_OFFSET_M))
	var updates := _editor.ghost().updates()
	var previews := _editor.tool().previews_sent()
	var frames: Array = []
	var started := Time.get_ticks_usec()
	var last := started
	var step := 0
	while Time.get_ticks_usec() - started < int(_HOVER_SEC * 1e6):
		_move(path[step % path.size()])
		step += 1
		await get_tree().process_frame
		var now := Time.get_ticks_usec()
		frames.append(float(now - last) / 1000.0)
		last = now
	var seconds := float(Time.get_ticks_usec() - started) / 1e6
	var rate := float(_editor.ghost().updates() - updates) / seconds
	print("T-188 live: ghost %.1f updates/s over %.2f s, %d previews sent, %d pointer moves, frame p50 %.2f ms, p95 %.2f ms" % [
		rate, seconds, _editor.tool().previews_sent() - previews, step, _percentile(frames, 0.5), _percentile(frames, 0.95)])
	assert_float(seconds).is_greater_equal(_HOVER_SEC)
	assert_float(rate).is_greater_equal(TimingBudget.min_rate(self, _GHOST_RATE_MIN))
	assert_int(_editor.tool().max_in_flight()).is_equal(1)
	_editor.end_tool()


## Criterion 2, the commits: each from the click to the junction drawn, a turnout at its own station, undone before the next. The
## median is within 300 ms and nine in ten are within 450 ms.
func test_the_commits_draw_with_a_median_within_300_ms_and_nine_in_ten_within_450_ms() -> void:
	if not _require_ready():
		return
	var family := _family("heavy_rail_turnout_r300_1in9")
	var commit_ms: Array = []
	_editor.commit_drawn.connect(func(ms: float) -> void: commit_ms.append(ms))
	for station: float in _COMMIT_STATIONS:
		_editor.picker().choose(String(family.get("sha256", "")))
		assert_bool(await _editor.start_tool(JunctionTool.TOOL_TURNOUT)).is_true()
		var at := await _beside(_design_id, station, _POINTER_OFFSET_M)
		_look_at(at)
		await _hover(at)
		var before := commit_ms.size()
		_click(at)
		await _wait_until(func() -> bool: return commit_ms.size() > before)
		assert_int(commit_ms.size()).append_failure_message("no commit drawn at %s" % station).is_equal(before + 1)
		await Backend.request("history.undo", {})
		await _wait_until(func() -> bool: return _editor.layer().junctions().is_empty())
	var samples := PackedStringArray()
	for ms: float in commit_ms:
		samples.append("%.1f" % ms)
	print("T-188 live: %d commits drawn in [%s] ms" % [commit_ms.size(), ", ".join(samples)])
	assert_int(commit_ms.size()).is_equal(_COMMIT_STATIONS.size())
	# the project's one timing rule ([TimingBudget]): the median within 300 ms, nine in ten within 450 ms, both scaled
	TimingBudget.assert_within_budget(self, commit_ms, _COMMIT_MEDIAN_LIMIT_MS, "junction commit drawn")


## Criterion 5.
func test_a_main_track_edit_flags_the_turnout_and_undo_clears_it() -> void:
	if not _require_ready():
		return
	var family := _family("heavy_rail_turnout_r500_1in12")
	var id := await _place(family, [[await _beside(_design_id, _FLAG_STATION, _POINTER_OFFSET_M), true]])
	assert_str(id).is_not_empty()
	if id.is_empty():
		return
	assert_str(String(_editor.layer().junction(id).get("status", ""))).is_equal("ok")
	await _wait_until(func() -> bool: return _editor.section() != null and is_instance_valid(_editor.section()))
	assert_object(_editor.section()).append_failure_message("the Inspector shows no junction section").is_not_null()
	assert_str(_editor.section().status_text()).is_equal(tr("Sound"))
	var design := await Backend.request("design.get", {"design_id": _design_id})
	var pi: Dictionary = (design.result.get("pis", []) as Array)[_FLAG_PI]
	var entry: Dictionary = pi.get("entry", {}) if pi.get("entry") is Dictionary else {"kind": "clothoid"}
	var edited := await Backend.request("design.edit", {"design_id": _design_id,
		"edit": {"kind": "set_transition", "index": _FLAG_PI, "entry": {"kind": entry.get("kind", "clothoid"), "length": _FLAG_TRANSITION_M}}})
	assert_str(edited.type).append_failure_message(str(edited.error)).is_equal("res")
	assert_bool(await _wait_until(func() -> bool: return _editor.layer().is_flagged(id) and _editor.layer().marker(id) != null)) \
		.append_failure_message("not flagged").is_true()
	await _wait_until(func() -> bool:
		var shown := _editor.section()
		return shown != null and is_instance_valid(shown) and shown.status_text() != tr("Sound"))
	var record := _editor.layer().junction(id)
	var reason := JunctionMessages.text_of(record.get("reason", {}))
	print("T-188 live: flagged, the reason: %s" % reason)
	assert_str(reason).is_not_empty()
	var marker := _editor.layer().marker(id)
	assert_object(marker).is_not_null()
	assert_bool(marker.is_visible_in_tree()).is_true()
	assert_str(String(marker.get_meta("reason", ""))).is_equal(reason)
	assert_object(_editor.layer().mesh_node(id)).is_null()
	var rows := _shell.layers_panel().junction_rows()
	assert_int(rows.size()).is_equal(1)
	assert_bool(bool(rows[0]["flagged"])).is_true()
	assert_str(String(rows[0]["tooltip"])).contains(reason)
	assert_str(_editor.section().status_text()).contains(reason)
	# Undo: the turnout is sound again, and the marker, the warning and the reason go.
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	assert_bool(await _wait_until(func() -> bool: return not _editor.layer().is_flagged(id) and _editor.layer().mesh_node(id) != null)) \
		.append_failure_message("undo left it flagged").is_true()
	# The layer reports its refresh a frame after the nodes it freed are gone (T-205 E), and the Layers panel follows that report.
	assert_bool(await _wait_until(func() -> bool: return not bool(_shell.layers_panel().junction_rows()[0]["flagged"]))) \
		.append_failure_message("the Layers row stayed flagged after undo").is_true()
	assert_object(_editor.layer().marker(id)).is_null()
	rows = _shell.layers_panel().junction_rows()
	assert_bool(bool(rows[0]["flagged"])).is_false()
	assert_str(_editor.section().status_text()).is_equal(tr("Sound"))
	await Backend.request("history.undo", {})
	await _wait_until(func() -> bool: return _editor.layer().junctions().is_empty())


## Criterion 6.
func test_the_inspector_station_flip_hand_and_delete_each_send_one_command_and_the_view_follows() -> void:
	if not _require_ready():
		return
	var id := await _place(_family("heavy_rail_turnout_r300_1in9"), [[await _beside(_design_id, _TURNOUT_STATION, _POINTER_OFFSET_M), true]])
	assert_str(id).is_not_empty()
	if id.is_empty():
		return
	await _wait_until(func() -> bool: return _editor.section() != null and is_instance_valid(_editor.section()))
	var section := _editor.section()
	assert_object(section).is_not_null()
	var cursor := await _history_cursor()
	var revision := _editor.layer().revision()
	# The station.
	var sets_before := _sent_of("junction.set").size()
	section.station_field().set_value(_TURNOUT_STATION + 20.0)
	section.station_field().text_submitted.emit(section.station_field().text)
	await _wait_until(func() -> bool:
		var placement: Dictionary = _editor.layer().junction(id).get("placement", {})
		return _editor.layer().revision() > revision and is_equal_approx(float(placement.get("station", 0.0)), _TURNOUT_STATION + 20.0))
	assert_int(_sent_of("junction.set").size() - sets_before).is_equal(1)
	assert_float(float(_editor.layer().junction(id)["placement"]["station"])).is_equal_approx(_TURNOUT_STATION + 20.0, 1e-6)
	assert_int(await _history_cursor()).is_equal(cursor + 1)
	assert_object(_editor.layer().mesh_node(id)).is_not_null()
	# The hand.
	revision = _editor.layer().revision()
	sets_before = _sent_of("junction.set").size()
	_editor.section().flip_hand_button().pressed.emit()
	await _wait_until(func() -> bool: return String(_editor.layer().junction(id).get("placement", {}).get("hand", "")) == "right")
	assert_int(_sent_of("junction.set").size() - sets_before).is_equal(1)
	assert_str(String(_editor.layer().junction(id)["placement"]["hand"])).is_equal("right")
	assert_int(await _history_cursor()).is_equal(cursor + 2)
	await _wait_until(func() -> bool: return _editor.section() != null and is_instance_valid(_editor.section()))
	assert_str(_editor.section().message_text()).is_empty()
	# Delete.
	var deletes_before := _sent_of("junction.delete").size()
	_editor.section().delete_button().pressed.emit()
	await _wait_until(func() -> bool: return _editor.layer().junction(id).is_empty())
	assert_int(_sent_of("junction.delete").size() - deletes_before).is_equal(1)
	assert_object(_editor.layer().mesh_node(id)).is_null()
	assert_int(await _history_cursor()).is_equal(cursor + 3)
	assert_bool(await _wait_until(func() -> bool: return Session.selection().kind() != SelectionState.KIND_JUNCTION)).is_true()
	for undo in 4:
		await Backend.request("history.undo", {})
	await _wait_until(func() -> bool: return _editor.layer().junctions().is_empty())

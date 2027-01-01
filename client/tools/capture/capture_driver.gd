class_name CaptureDriver
extends Node
## Runs a capture [Scenario] inside the live app (T-125): positions the cameras and timeline through their
## public API, saves one PNG per shot, optionally records frame times with vsync off, writes
## `manifest.json` and quits. `scene/main.gd` adds it when `--capture <scenario.json>` is on the command
## line; `tools/capture.ps1` is the normal way to launch it. Needs a desktop GPU -- CI's dummy renderer
## produces no pixels.
##
## Observes and drives only: it adds no behaviour to cameras, timeline or corridor. No RPC from `_process`
## (invariant): `_process` only samples the frame clock, everything else is a coroutine started from
## [method start]. The app always leaves through [method Backend.shutdown] so no backend process outlives
## the capture, and its exit code is 0 only when every shot was written and looked like a real scene.
##
## Per shot: seek and pause the timeline, wait two frames so [PlaybackController] poses the cars there,
## focus the station, then re-activate the camera mode (switching to another mode and back when it is
## already active) so damped rigs snap to the new subject instead of easing in from the previous shot's
## position, apply the optional orbit adjustments as the mouse input a user would give, and render
## `settle_frames` frames. The orbit rig keeps its distance and pitch between shots, so a shot's
## `orbit_zoom_notches` and `orbit_drag_px` are relative to the previous orbit shot.
##
## T-140: before every shot (and the perf run) the driver poses the UI shell through [UiShell]'s public API:
## `"ui": "hidden"` (the default) hides all chrome so the PNG shows only the 3D render, exactly as T-125 captured
## it; `"ui": "visible"` applies the shot's `preset` and `panel_opacity` (neither is saved to the user's
## settings) and optionally opens a `dialog`. For a visible shot the frame statistics are taken over the 3D view
## area only, so "the scene is not empty" keeps its meaning with panels around it. A `perf` block with
## `"baseline": true` is recorded twice in one run, hidden first, and the manifest holds both.

## A picture with a smaller share of pixels that are not black shows nothing (T-325, [method lit_share]).
const LIT_SHARE := 0.25
const _OVER_60HZ_MS := 16.7
const _OVER_30HZ_MS := 33.3
## A shot waits this long at most for the context, a source's change or the ground profile (T-135 Part B).
const TERRAIN_SETTLE_TIMEOUT_S := 60.0
## A shot's terrain wait fails when no tile was listed, attached or draped for this long (T-251, F218): the imagery lane drapes one
## tile at a time, so a far orbit settles only as fast as it, often past a fixed limit.
const TERRAIN_STALL_S := 30.0
## The hang guard of a shot's terrain wait, however it progresses (T-251). `COYPU_TIMING_SCALE` does not scale it.
const TERRAIN_WAIT_GUARD_S := 300.0
## The MultiMesh readback compares this many instances of each cell node with the tile's data, exactly (T-155 Part C).
const READBACK_SAMPLES := 50
## The selection check passes when the selected pixel is at least this much nearer the selection colour, in RGB distance (0..1 units).
const TINT_MARGIN := 0.05
## The grid, in pixels, on which the selection check looks for the objects of a target.
const TINT_STEP_PX := 24
## A target tries at most this many candidate pixels, nearest the picture's centre first, before it fails.
const TINT_CANDIDATES := 8
## The camera of a target's pose is still when its global transform has not changed for this many frames ...
const TINT_STILL_FRAMES := 10
## ... and the wait for that is at most this long, in seconds, before it is an error.
const TINT_STILL_TIMEOUT_S := 10.0
## The context field must settle for a check camera within this many seconds, or the check fails.
const TINT_SETTLE_TIMEOUT_S := 20.0
## The objects the selection check selects, by what the picker reports for them: the tile kind and, where the source gives one, the subclass
## (a GeoJSON source has none, so a woodland is named by its source). `instance` true is a tree, never a surface (S1). Each target's free
## check-camera pose is its shot's `tint_poses` entry. Names match the scenario's imports (T-155 Part C).
const TINT_TARGETS: Array[Dictionary] = [
	{"label": "wood_tree", "kind": "vegetation", "source_name": "Synthetic woods", "instance": true},
	{"label": "building", "kind": "buildings", "source_name": "Synthetic buildings"},
	{"label": "row_tree", "kind": "vegetation", "subclass": "tree_row"},
	{"label": "lake", "kind": "water", "subclass": "lake"},
	{"label": "river", "kind": "water", "subclass": "river"},
]
## The water checks whose passing frame is saved beside the shot as `<shot>_check_<label>.png` (T-155 C fix 4).
const WATER_CHECK_FRAMES: Array[String] = ["lake", "river"]
const _MAIN := preload("res://scene/main.gd")
## T-174 round 3: the orbit view of the alignment drag. Yaw 0 looks north, so the screen's right is east; the pitch and the distance
## show the PI and the 300 m of the drag's path at once.
const _DRAG_VIEW_YAW := 0.0
## T-198: the example heavy-rail pack, the base of the pack without the stagger.
const _SYSTEMS_PACK_RELATIVE_PATH := "../backend/packages/design/src/coypu_design/rules/catalogue/example_heavy_rail.yaml"
const _DRAG_VIEW_PITCH := 1.2
## T-195: the structures are pictured from their side, this far above the horizontal (radians).
const _STRUCTURE_VIEW_PITCH := 0.45
const _DRAG_VIEW_DISTANCE_M := 900.0
const _DRAG_STILL_FRAMES := 10
const _DRAG_STILL_TIMEOUT_S := 30.0
const _DRAG_COMMIT_TIMEOUT_S := 30.0
const _PARALLEL_COMMIT_TIMEOUT_S := 120.0

var _main: Node
var _scenario: Scenario
var _out_dir := ""
## The scenario's mast, placed once for the run (T-234); null until the first block that needs it.
var _mast: MeshInstance3D = null
## The shadow probe's mast: its offset east of the orbit focus, and its height (T-234, criterion 5(a)).
const PROBE_OFFSET_E_M := 15.0
const PROBE_MAST_HEIGHT_M := 12.0
## T-235 A: how far before the camera the mast stands for the output block's edge pair, on the line of sight.
const OUTPUT_MAST_DISTANCE_M := 40.0
var _scene_is_ready := false
var _shell: UiShell
var _background := Color.BLACK
## The frame the last [method _colour_at] read came from (T-155 C fix 4), kept for the water checks' PNGs.
var _last_frame: Image = null
## T-145 B: the absolute path of the temporary `.coypub` a `round_trip` saves to and reopens (under `user://`, outside the
## repository), removed when the run ends.
var _round_trip_file := ""

var _manifest_shots: Array[Dictionary] = []
var _manifest_perf: Variant = null
var _manifest_perf_baseline: Variant = null
## T-235 A: one entry per real-time output of the scenario's `output` block, and its checks' measures.
var _manifest_output: Array[Dictionary] = []
## The PASS or FAIL lines of the context checks (T-155 Part C), one per check and context shot.
var _manifest_checks: Array[Dictionary] = []
var _errors: Array[String] = []
## Things the run recovered from, which do not fail it (T-155 C fix 4): printed as `capture: WARNING` and listed in the manifest.
var _warnings: Array[String] = []
## Reasons the run did not do something it was asked for, without failing: an unset variable, or an import whose
## provider could not be reached (T-135 Part C). Printed as `skipped: ...` and listed in the manifest.
var _skipped: Array[String] = []

var _recording_frames := false
var _frame_ms := PackedFloat64Array()
var _last_frame_usec := 0


## `main` is the scene that owns the camera manager, timeline and corridor (`scene/main.gd`);
## `scenario_path` is a `res://` or absolute path to the scenario JSON; `out_dir` is where PNGs and the
## manifest go (empty -> `captures/<timestamp>-<scenario>` at the repository root). Starts the run as a
## coroutine and returns immediately.
func start(main: Node, scenario_path: String, out_dir: String) -> void:
	_main = main
	_out_dir = out_dir
	_main.scene_ready.connect(_on_scene_ready)
	_run(scenario_path)


func _on_scene_ready() -> void:
	_scene_is_ready = true


func _process(_delta: float) -> void:
	if not _recording_frames:
		return
	var now := Time.get_ticks_usec()
	if _last_frame_usec != 0:
		_frame_ms.append(float(now - _last_frame_usec) / 1000.0)
	_last_frame_usec = now


func _run(scenario_path: String) -> void:
	await get_tree().process_frame

	var text := FileAccess.get_file_as_string(scenario_path)
	var read_error := FileAccess.get_open_error()
	if read_error != OK:
		_errors.append("cannot read scenario '%s' (%s)" % [scenario_path, error_string(read_error)])
		_scenario = Scenario.new()
	elif text.strip_edges().is_empty():
		_errors.append("scenario '%s' is empty" % scenario_path)
		_scenario = Scenario.new()
	else:
		_scenario = Scenario.parse(text)
	_scenario.scenario_name = scenario_path.get_file().get_basename()
	for problem in _scenario.errors():
		_errors.append(problem)

	if _out_dir.is_empty():
		_out_dir = _default_out_dir(_scenario.scenario_name)
	var made := DirAccess.make_dir_recursive_absolute(_out_dir)
	if made != OK:
		_errors.append("cannot create output folder '%s' (%s)" % [_out_dir, error_string(made)])
		_finish()
		return

	if _errors.is_empty():
		# T-184 B: a `locale` scenario installs its catalogue before any scene is built, so every keyed sentence shows through its key.
		if _scenario.locale == CaptureLocale.LOCALE:
			CaptureLocale.install()
		else:
			TranslationServer.set_locale("en" if _scenario.locale.is_empty() else _scenario.locale)  # T-307: a capture's texts do not follow the machine's language
		# T-135 Part C: a variable an import path names is read here, so a scenario run without tools/capture.ps1 still
		# expands it. An unset one skips the whole scenario, which exits 0 with its reason.
		var values := {}
		for name in _scenario.path_variables():
			values[name] = OS.get_environment(name).replace("\\", "/") if OS.has_environment(name) else ""
		var unset := _scenario.unset_variables(values)
		if not unset.is_empty():
			for name in unset:
				_skip("%s is not set" % name)
		else:
			_scenario.expand_import_paths(values)
			await _capture_all()
	_finish()


func _capture_all() -> void:
	if not await _run_imports():
		return
	if not await _wait_for_scene():
		return
	# The Layers panel and the shot-level source keys read the project's sources, so they are listed once before the shots (T-142).
	if _scenario.project != Scenario.NO_PROJECT:
		await Session.fetch_sources()

	var timeline: TimelineState = _main.timeline()
	if timeline == null and not Session.runs().is_empty():
		_errors.append("playback failed to wire although the project has a run (see the app log)")
		return
	var duration_s: float = timeline.duration() if timeline != null else 0.0
	for problem in _scenario.check_against_run(timeline != null, duration_s):
		_errors.append(problem)
	if not _errors.is_empty():
		return

	var environment_node := _main.find_children("*", "WorldEnvironment", true, false)
	if environment_node.is_empty() or (environment_node[0] as WorldEnvironment).environment == null:
		_errors.append("no WorldEnvironment with an environment on the main scene, so no background colour")
		return
	_background = (environment_node[0] as WorldEnvironment).environment.background_color
	_shell = _main.shell()
	_shell.set_chrome_visible(false)
	await _frames(2)
	if _scenario.has_round_trip() and not await _save_round_trip():
		return

	# A perf block marked "first" runs before the shots: a shot that frames a whole terrain loads every tile it
	# shows, and the perf block then has nothing left to stream (T-135 Part B).
	var perf_first: bool = _scenario.has_perf() and bool(_scenario.perf.get("first", false))
	if perf_first:
		await _record_perf(_scenario.perf, _main.playback())
	for shot in _scenario.shots:
		if _scenario.round_trip_reopens_before(String(shot["name"])) and not await _reopen_round_trip():
			return
		await _capture_shot(shot)
	if _scenario.has_alignment_drag():
		await _capture_alignment_drag()
	if _scenario.has_design_start():
		await _capture_design_start()
	if _scenario.has_first_hour():
		await _capture_first_hour()
	if _scenario.has_profile_vpi_drag():
		await _capture_profile_vpi_drag()
	if _scenario.has_plan_view():
		await _capture_plan_view()
	if _scenario.has_parallel_track():
		await _capture_parallel_track()
	if _scenario.has_checks():
		await _capture_checks()
	if _scenario.has_cross_section_gauge():
		await _capture_cross_section_gauge()
	if _scenario.has_library_placement():
		await _capture_library_placement()
	if _scenario.has_structures():
		await _capture_structures()
	if _scenario.has_structures_authoring():
		await _capture_structures_authoring()
	if _scenario.has_systems():
		await _capture_systems()
	if _scenario.has_level_crossing():
		await _capture_level_crossing()
	if _scenario.has_packs():
		await _capture_packs()
	if _scenario.has_track_detail():
		await _capture_track_detail()
	if not _scenario.exports.is_empty():  # T-291
		await ExportsCapture.new(self, _shell).run(_scenario.exports)
	if not _scenario.surroundings.is_empty():  # T-318
		await SurroundingsCapture.new(self, _main, _shell).run(_scenario.surroundings)
	if not _scenario.cables.is_empty():  # T-282
		await CablesCapture.new(self, _main, _shell).run(_scenario.cables)
	if not _scenario.drainage.is_empty():  # T-330
		await DrainageCapture.new(self, _main, _shell).run(_scenario.drainage)
	if not _scenario.point_clouds.is_empty():  # T-314
		await PointCloudsCapture.new(self, _main, _shell).run(_scenario.point_clouds)
	if not _scenario.reality_meshes.is_empty():  # T-319
		await RealityMeshesCapture.new(self, _main, _shell).run(_scenario.reality_meshes)
	if _scenario.has_czech_pack():
		await _capture_czech_pack()
	if _scenario.has_materials():
		await _capture_materials()
	if _scenario.has_signs_signals():
		await _capture_signs_signals()
	if _scenario.has_equipment():
		await _capture_equipment()
	if _scenario.has_assembly_editor():
		await _capture_assembly_editor()
	if _scenario.has_junction_place():
		await _capture_junction_place()
	if _scenario.has_double_track_section():
		await _capture_double_track_section()
	if _scenario.has_measure():
		await _capture_measure()
	if _scenario.has_radial_menu():
		await _capture_radial_menu()
	if _scenario.has_output():
		await _capture_output()
	if _scenario.has_review_topics():
		await _capture_review_topics()
	# T-354
	if _scenario.has_states():
		await _capture_states()
	# T-214 A
	if _scenario.has_quantities():
		await _capture_quantities()
	# T-227
	if _scenario.has_ifc_export():
		await _capture_ifc_export()
	# T-283
	if _scenario.has_dxf_attach():
		await _capture_dxf_attach()
	# T-221 A
	if _scenario.has_sheets():
		await _capture_sheets()
	# T-275
	if not _scenario.place_labels.is_empty():
		await PlaceLabelsCapture.new(self, _main, _shell).run(_scenario.place_labels)
	# T-328
	if not _scenario.navigation.is_empty():
		await NavigationCapture.new(self, _main, _shell).run(_scenario.navigation)
	# T-322
	if not _scenario.measure_rules.is_empty():
		await MeasureRulesCapture.new(self, _main, _shell).run(_scenario.measure_rules)
	# T-289
	if not _scenario.library_docks.is_empty():
		await LibraryDocksCapture.new(self, _main, _shell).run(_scenario.library_docks)
	if not _scenario.run_plans.is_empty():  # T-295
		await RunPlansCapture.new(self, _main, _shell).run(_scenario.run_plans)
	if not _scenario.timetable.is_empty():  # T-311
		await TimetableCapture.new(self, _main, _shell).run(_scenario.timetable)
	if not _scenario.tour.is_empty():  # T-323
		await TourCapture.new(self).run(_scenario.tour)
	if not _scenario.section_tables.is_empty():  # T-321
		await SectionTablesCapture.new(self, _main, _shell).run(_scenario.section_tables)
	if not (_scenario.vr_first_use.get("table", PackedStringArray()) as PackedStringArray).is_empty():  # T-340
		await TableDistanceCapture.new(self, _main, _shell).run(_scenario.vr_first_use)
	elif bool(_scenario.vr_first_use.get("tour", false)):  # T-325
		await VrTourCapture.new(self, _main, _shell).run(_scenario.vr_first_use)
	elif not _scenario.vr_first_use.is_empty():  # T-313
		await VrFirstUseCapture.new(self, _main, _shell).run(_scenario.vr_first_use)
	if not _scenario.headset_helper.is_empty():  # T-324
		await HeadsetHelperCapture.new(self, _main, _shell).run(_scenario.headset_helper)
	if not _scenario.references.is_empty():  # T-312
		await ReferencesCapture.new(self, _shell).run(_scenario.references)
	if _scenario.has_perf() and not perf_first:
		await _record_perf(_scenario.perf, _main.playback())


## T-145 B: saves the project to a temporary `.coypub` through the File group (no prompt, no picker), so the shots before
## the reopen show the project that the reopen loads. Records a failure and returns false.
func _save_round_trip() -> bool:
	_round_trip_file = ProjectSettings.globalize_path("user://capture_round_trip/roundtrip.coypub")
	DirAccess.make_dir_recursive_absolute(_round_trip_file.get_base_dir())
	if not await _shell.project_files().save_to(_round_trip_file):
		_errors.append("round trip: the project could not be saved before the reopen")
		return false
	# The save's "Saved <name>" line is not part of the project and does not survive the reopen, so the status bar is cleared here:
	# the shots before and after the reopen then show the same chrome (review item 7).
	_shell.show_message("")
	return true


## T-145 B: reopens the saved project the way a user does, New and then Open, each a switch that reloads the scene. The
## driver waits for each reloaded scene before the next step, and the shots after it run on the new scene. Records a
## failure and returns false.
func _reopen_round_trip() -> bool:
	var old := _main
	await _shell.project_files().start_project({"start": ProjectFiles.START_EMPTY})
	if not await _await_reloaded_main(old):
		return false
	old = _main
	await _shell.project_files().open_file(_round_trip_file)
	return await _await_reloaded_main(old)


## Waits until the scene that replaced `old` has shown its project (T-145 B), then makes it the scene the driver drives.
## Records a failure after the scenario's ready timeout.
func _await_reloaded_main(old: Node) -> bool:
	var deadline_msec := Time.get_ticks_msec() + int(_scenario.ready_timeout_s * 1000.0)
	while true:
		var current := get_tree().current_scene
		if current != null and current != old and current.has_method("is_scene_ready") and bool(current.call("is_scene_ready")):
			_main = current
			_shell = _main.shell()
			return true
		if Backend.state() == Backend.State.FAILED or Time.get_ticks_msec() > deadline_msec:
			_errors.append("the reloaded scene did not show its project within ready_timeout_s")
			return false
		await get_tree().process_frame
	return false


## T-135 Part B: the scenario's `imports`, each run through the calls the app itself makes: `import.inspect` for the
## suggested settings, then `import.run` with the scenario's own `settings` laid over them. Paths are relative to the
## repository and resolved here, so no scenario file carries an absolute path. Afterwards the project is read again,
## as the app reads it after an import. Records the first failure and returns false; true when there is nothing to do.
func _run_imports() -> bool:
	if _scenario.imports.is_empty():
		return true
	var deadline := Time.get_ticks_msec() + int(_scenario.ready_timeout_s * 1000.0)
	while Session.project_id().is_empty():
		if Backend.state() == Backend.State.FAILED or Time.get_ticks_msec() > deadline:
			_errors.append("no project was open when the imports were due")
			return false
		await get_tree().process_frame
	for entry in _scenario.imports:
		var params: Dictionary = entry.duplicate(true)
		if params.has("path"):
			params["path"] = _resolve_path(String(params["path"]))
		if params.has("paths"):
			var resolved: Array = []
			for path: Variant in params["paths"]:
				resolved.append(_resolve_path(String(path)))
			params["paths"] = resolved
		var inspect_params := {}
		for key: String in ["path", "paths", "kind", "format_id", "provider", "query"]:
			if params.has(key):
				inspect_params[key] = params[key]
		var inspected := await Backend.request("import.inspect", inspect_params, ImportDialog.request_timeout_sec("import.inspect"))
		if inspected.type != "res":
			var reason := Messages.of_error(inspected.error)
			if _skip_unreachable_provider(params, reason, String(inspected.error.get("code", ""))):
				continue
			_errors.append("import of %s: import.inspect failed: %s" % [str(params.get("kind", "?")), reason])
			return false
		var settings: Dictionary = (inspected.result.get("suggested_settings", {}) as Dictionary).duplicate()
		settings.merge(params.get("settings", {}), true)
		params["settings"] = settings
		var ran := await Backend.request("import.run", params, ImportDialog.request_timeout_sec("import.run"))
		if ran.type != "res":
			var run_reason := Messages.of_error(ran.error)
			if _skip_unreachable_provider(params, run_reason, String(ran.error.get("code", ""))):
				continue
			_errors.append("import of %s: import.run failed: %s" % [str(params.get("kind", "?")), run_reason])
			return false
		print("capture: imported %s as %s" % [str(params.get("kind", "?")), str(ran.result.get("name", ""))])
	var got := await Backend.request("project.get", {})
	if got.type == "res":
		Session.set_project_info(got.result)
	return true


## T-135 Part C: a provider import that failed because its service or the network could not be reached is a skip, not
## an error, so the remaining imports and shots still run. True when the failure was such a skip.
func _skip_unreachable_provider(params: Dictionary, reason: String, code: String) -> bool:
	if not params.has("provider") or not Scenario.is_unreachable(reason, code):
		return false
	_skip("%s could not be reached: %s" % [str(params["provider"]), reason])
	return true


## Prints a skip and records it for the manifest. A skip is not an error: the exit code stays 0.
func _skip(reason: String) -> void:
	print("skipped: %s" % reason)
	_skipped.append(reason)


## A repository-relative path made absolute under the repository root; an absolute path stays as it is.
func _resolve_path(path: String) -> String:
	if path.is_absolute_path():
		return path
	return _repository_root().path_join(path).simplify_path()


## True once `scene_ready` has fired; records why not otherwise (timeout, or the backend gave up).
func _wait_for_scene() -> bool:
	var deadline_msec := Time.get_ticks_msec() + int(_scenario.ready_timeout_s * 1000.0)
	while not (_scene_is_ready or (_scenario.project == Scenario.NO_PROJECT and _main.shell().start_page().visible)):
		if Backend.state() == Backend.State.FAILED:
			_errors.append("the backend failed to start, so the scene never became ready")
			return false
		if Time.get_ticks_msec() > deadline_msec:
			_errors.append("the scene was not ready within ready_timeout_s (%.0f s)" % _scenario.ready_timeout_s)
			return false
		await get_tree().process_frame
	return true


func _capture_shot(shot: Dictionary) -> void:
	_main.set_first_look(shot["first_look"])
	if shot.has("compute_dialog"):
		await _pose_compute_dialog(shot)  # T-255: first, since it may reopen the project
	if shot.has("vehicle"):
		var problem := await VehicleShowcase.put_on(_main, String(shot["vehicle"]["set"]))  # T-276
		if not problem.is_empty():
			_errors.append("shot '%s': %s" % [shot["name"], problem])
	var timeline: TimelineState = _main.timeline()
	var playback: PlaybackController = _main.playback()
	var camera_manager: CameraManager = _main.camera_manager()
	await _pose_ui(shot, String(shot["name"]))
	await _drive_runs(shot, String(shot["name"]))
	# T-144 A: an `msaa` shot draws with its own count, and the settled count is put back once the picture is taken.
	var viewport: SubViewport = _main.world_viewport()
	var msaa_before := viewport.msaa_3d
	if shot.has("msaa"):
		viewport.msaa_3d = UserSettings.msaa_mode(int(shot["msaa"]))
		# The see-through flavour follows the shot's own anti-aliasing (T-144 B review item 3), and the settled one is put back below.
		_MAIN.sync_coverage(viewport)
	var hidden: Array = shot.get("hidden_sources", [])
	await _set_sources_shown(hidden, false, String(shot["name"]))
	if shot.has("time_s"):
		playback.pause()
		playback.seek(shot["time_s"])
		await _frames(2)
	if shot.has("between_stops"):
		playback.pause()
		playback.seek(_between_stops_time(int(shot["between_stops"]), String(shot["name"])))
		await _frames(2)
	if shot.has("focus_station_m"):
		camera_manager.focus_station(shot["focus_station_m"])
	_activate_afresh(camera_manager, _mode_of(shot["camera"]))
	# T-155 C fix 4: an orbit shot may name its view (yaw, pitch, distance) through the rig's own setter, before any drag is applied.
	if shot.has("orbit_view"):
		var view: Dictionary = shot["orbit_view"]
		var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
		rig.set_view(float(view["yaw"]), float(view["pitch"]), float(view["distance_m"]))
	if shot.has("vehicle"):
		VehicleShowcase.aim(_main, shot["vehicle"], camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera)
	if shot.has("orbit_zoom_notches") or shot.has("orbit_drag_px"):
		await _drive_orbit(shot.get("orbit_zoom_notches", 0), shot.get("orbit_drag_px", Vector2.ZERO))
	if shot.has("focus_design"):
		await _focus_design_for_shot(shot["focus_design"], String(shot["name"]))
	var probe: bool = shot.get("mast_at_focus", false)
	var probe_offset := float(shot.get("mast_offset_e_m", PROBE_OFFSET_E_M))
	if probe:
		_place_probe_mast(probe_offset, bool(shot.get("mast_present", true)))
	await _frames(shot["settle_frames"])
	if probe:
		_report_probe(String(shot["name"]), probe_offset)
	await _wait_for_terrain(shot["name"])
	await _wait_for_context(String(shot["name"]))
	var settled := {}
	if shot.get("wait_settled", false):
		settled = await _wait_settled(String(shot["name"]))
	var picked := {}
	if shot.has("pick_context"):
		picked = await _pick_context(String(shot["pick_context"]), String(shot["name"]))
	if shot.get("bottom_tab", "timeline") == "profile":
		await _wait_for_profile(String(shot["name"]))
	if shot.has("pointer"):
		await _point_at(shot["pointer"])
	# T-155 C fix 5: the settle frames and the waits after the pose can close the popover, so it is checked again just before the grab.
	if shot.get("dialog", "") == "data_sources":
		await _ensure_data_sources_popover(String(shot["name"]), Vector2i(shot.get("dialog_offset_px", Vector2.ZERO)))
	await _start_compute_for_shot(shot, String(shot["name"]))
	if shot.has("panel"):
		await _show_panel_for_shot(String(shot["panel"]), String(shot["name"]))
	if shot.has("panel_issue"):
		await _select_issue_for_shot(String(shot["panel_issue"]), String(shot["name"]))
	if shot.has("panel_report"):
		await _select_rule_for_shot(String(shot["panel_report"]), String(shot["name"]))
	if shot.has("sheet_structures"):
		await _place_structures_for_shot(shot["sheet_structures"], String(shot["name"]))
	if shot.has("sheet"):
		await _show_sheet_for_shot(String(shot["sheet"]), String(shot["name"]), shot.get("sheet_zoom", Vector3.ZERO))
	var picker := _shell.timeline_bar().run_picker()
	if shot.get("run_picker", "") == "open":
		_shell.timeline_bar().toggle_options()
		await _frames(3)
		picker.show_popup()
		await _frames(3)
	if shot.has("settings_page"):
		_shell.open_settings()
		_shell.settings_dialog().show_page(shot["settings_page"])
		await _frames(3)
	elif _shell.settings_dialog().visible and not shot.has("dialog"):
		_shell.settings_dialog().hide()
	if shot.get("look_menu", false) != _shell.ribbon().look_menu().is_open():
		_shell.ribbon().look_menu().toggle()
		await _frames(3)
	if shot.has("command_text"):
		_shell.command_field().close(false)
		_shell.open_command_field()
		_shell.command_field().text_field().text = String(shot["command_text"])
		_shell.command_field().refresh()
		await _frames(3)
	if shot.has("output_tab"):
		await _open_output_tab(String(shot["output_tab"]), String(shot["name"]))
	await RenderingServer.frame_post_draw

	var entry := {
		"name": shot["name"],
		"file": "%s.png" % shot["name"],
		"camera": shot["camera"],
		"time_s": timeline.time() if timeline != null else null,
		"lead_station_m": playback.lead_station() if playback != null else null,
		"ui": shot["ui"],
		"source_boundaries": _shell.source_boundaries(),
		"attribution": _shell.attribution_text(),
	}
	if shot.get("bottom_tab", "timeline") == "profile":
		entry["bottom_tab"] = "profile"
		entry["profile"] = _shell.profile_panel().summary()
	if shot.has("pick_context"):
		entry["picked"] = picked
	if not settled.is_empty():
		entry["settled"] = settled
	entry["memory"] = _memory_stats()
	# T-144 A, B: the manifest says what the picture shows. `view_mode` is the view's mode, X-ray included (T-144 B review item 5, which
	# T-146's screenshot tool reads); `drawn_mode` is what the viewport's debug draw shows (wireframe or realistic). The samples come too.
	entry["view_mode"] = String(Session.view().mode())
	entry["drawn_mode"] = String(_MAIN.drawn_mode(viewport))
	entry["msaa_samples"] = UserSettings.msaa_samples(viewport.msaa_3d)
	entry["terrain_opacity"] = roundi(Session.layers().opacity(TerrainField.LAYER_ID) * 100.0)
	# T-144 C: the Diagnostics quantity and scale the view holds, whatever mode it is in.
	entry["diagnostics_quantity"] = String(Session.view().quantity())
	entry["diagnostics_scale"] = String(Session.view().scale())
	var image := get_viewport().get_texture().get_image()
	picker.get_popup().hide()
	if shot.has("output_tab"):
		await _close_output()
	if shot.has("runs"):
		entry["runs"] = _run_marks()
		entry["status"] = _shell.status_message_text()
		entry["compute_busy"] = _shell.run_compute().is_busy()
	viewport.msaa_3d = msaa_before
	_MAIN.sync_coverage(viewport)
	await _set_sources_shown(hidden, true, String(shot["name"]))
	var saved: int = ERR_CANT_CREATE if image == null else image.save_png(_out_dir.path_join(entry["file"]))
	if saved != OK:
		_errors.append("shot '%s': could not save %s (%s)" % [shot["name"], entry["file"], error_string(saved)])
		_manifest_shots.append(entry)
		return

	var measured := image
	if shot["ui"] == "visible":
		var view := _view_region(image)
		measured = _without_chrome(image, view)
		entry["preset"] = shot["preset"]
		entry["panel_opacity"] = _shell.panel_opacity()
		entry["view_rect"] = [view.position.x, view.position.y, view.size.x, view.size.y]
		if shot.has("dialog"):
			entry["dialog"] = shot["dialog"]
		if shot.has("focus"):
			entry["focus"] = shot["focus"]
		if shot.has("overlay_text"):
			entry["overlay_text"] = shot["overlay_text"]
		if shot["preset"] == "sandbox":
			entry["card_luma"] = _card_luma(image)
	var stats := luma_stats(measured)
	var fraction := scene_fraction(measured, _background, Scenario.BACKGROUND_TOLERANCE)
	entry["luma_mean"] = stats.x
	entry["luma_std"] = stats.y
	entry["scene_fraction"] = fraction
	entry["image_size"] = [image.get_width(), image.get_height()]
	if shot["camera"] == "orbit":
		var orbit := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
		entry["orbit_yaw"] = orbit.yaw()
		entry["orbit_pitch"] = orbit.pitch()
		entry["orbit_distance_m"] = orbit.distance()
		# The camera looks at the focus, so it is above it when its view direction points downward.
		entry["camera_above_focus"] = -orbit.camera().global_transform.basis.z.y < 0.0
	# T-245: the context-shadow check reads the shot's own picture and moves nothing.
	if shot.get("context_shadow", false):
		await _check_context_shadow(String(shot["name"]), image)
	# The checks move the camera to each target's pose and back, so they run before the frame timing, which then times the shot's own pose.
	if shot.get("context_checks", false):
		await _run_context_checks(shot, viewport)
	if shot.has("frame_s"):
		entry["frame_stats"] = await _time_frames(float(shot["frame_s"]), String(shot["name"]))
	_manifest_shots.append(entry)
	var problem := Scenario.frame_problem(stats.x, stats.y, fraction)
	if not problem.is_empty():
		_errors.append("shot '%s': %s" % [shot["name"], problem])
	if shot.has("scene_fraction_max"):
		entry["scene_fraction_max"] = shot["scene_fraction_max"]
		var too_full := Scenario.scene_fraction_problem(fraction, float(shot["scene_fraction_max"]))
		if not too_full.is_empty():
			_errors.append("shot '%s': %s" % [shot["name"], too_full])
	print(
		"capture: %s  scene_fraction=%.4f luma_mean=%.3f luma_std=%.3f"
		% [entry["file"], fraction, stats.x, stats.y]
	)


## The longest a `runs` step waits for the compute or the client's refresh (T-170 B2).
const RUNS_WAIT_S := 120.0


## T-170 B2: a shot's `runs` block drives Compute runs through the ribbon command, as a click does, before the shot is posed further. Its
## steps, in this order: `cancel` stops a compute in flight and waits for it to end; `await` waits for a compute in flight to end;
## `play: "computed"` binds the first computed run, as a choice on the run picker does; `edit` renames the shot's alignment, which makes
## the computed runs stale, and waits until the picker's runs say so; `compute: "done"` presses Compute runs and waits for it to end.
## `compute: "in_progress"` is pressed later, just before the picture ([method _start_compute_for_shot]).
func _drive_runs(shot: Dictionary, shot_name: String) -> void:
	if not shot.has("runs"):
		return
	var block: Dictionary = shot["runs"]
	var compute := _shell.run_compute()
	if bool(block.get("cancel", false)) and compute.is_busy():
		await compute.cancel()
		await _until(func() -> bool: return not compute.is_busy(), "%s: the compute did not stop" % shot_name)
	if bool(block.get("await", false)):
		await _until(func() -> bool: return not compute.is_busy(), "%s: the compute did not end" % shot_name)
	if String(block.get("play", "")) == "computed":
		var chosen := ""
		for summary: Dictionary in Session.runs():
			if String(summary.get("origin", "")) == "computed":
				chosen = String(summary["run_id"])
				break
		if chosen.is_empty():
			_errors.append("%s: no computed run to play" % shot_name)
		else:
			_shell.run_chosen.emit(chosen)
			await _until(func() -> bool: return _shell.timeline_bar().bound_controller() != null \
				and _shell.timeline_bar().bound_controller().run_table().run_id() == chosen, "%s: the computed run was not bound" % shot_name)
	if block.has("edit"):
		var alignment_id := RunCompute.target_alignment()
		if await Session.update_alignment(alignment_id, {"name": String(block["edit"])}) == null:
			_errors.append("%s: the alignment could not be renamed" % shot_name)
		await _until(func() -> bool: return _computed_all_stale(), "%s: the computed runs did not turn stale" % shot_name)
	if String(block.get("compute", "")) == "done":
		await _press_compute_runs()
		await _frames(1)
		await _until(func() -> bool: return not compute.is_busy(), "%s: the compute did not end" % shot_name)


## T-170 B2: a `runs` block's `"compute": "in_progress"` presses Compute runs just before the picture is taken, after the shot has
## settled, and waits until the engines run: the compute takes seconds, so the picture shows it under way.
func _start_compute_for_shot(shot: Dictionary, shot_name: String) -> void:
	if not shot.has("runs") or String((shot["runs"] as Dictionary).get("compute", "")) != "in_progress":
		return
	await _press_compute_runs()
	var running := RunCompute.progress_text({"phase": "computing", "done": 0, "total": 1})
	await _until(func() -> bool: return _shell.status_message_text() == running, "%s: the engines never started" % shot_name)
	await _frames(2)


func _until(condition: Callable, failure: String) -> void:
	var waited := 0.0
	while not bool(condition.call()):
		if waited >= RUNS_WAIT_S:
			_errors.append(failure)
			return
		await get_tree().create_timer(0.05).timeout
		waited += 0.05


func _computed_all_stale() -> bool:
	var found := false
	for summary: Dictionary in Session.runs():
		if String(summary.get("origin", "")) == "computed":
			found = true
			if not bool(summary.get("stale", false)):
				return false
	return found


## Each run of the picker with its mark, for the manifest: "name [mark]".
func _run_marks() -> Array:
	var marks: Array = []
	for summary: Dictionary in Session.runs():
		marks.append("%s [%s]" % [summary.get("name", ""), TimelineBar.run_mark(summary)])
	return marks


## T-155 Part C: a shot of a scene that imports sources waits until the context field has settled: every tile the selection wants is
## attached or refused, and nothing is in flight. Records a failure after [constant TERRAIN_SETTLE_TIMEOUT_S].
func _wait_for_context(shot_name: String) -> void:
	if _scenario.imports.is_empty():
		return
	var field: ContextField = _main.context_field()
	var deadline := Time.get_ticks_msec() + int(TERRAIN_SETTLE_TIMEOUT_S * 1000.0)
	while not field.settled():
		if Time.get_ticks_msec() > deadline:
			_errors.append("shot '%s': the context did not settle within %.0f s" % [shot_name, TERRAIN_SETTLE_TIMEOUT_S])
			return
		await get_tree().process_frame
	await _frames(3)


## T-155 Part C: plays the timeline for `seconds` and returns the frame-time statistics of those frames, timed with vsync off as a perf
## block is. Taken after a shot's picture is saved, so each camera reports its own frame times beside its PNG.
func _time_frames(seconds: float, shot_name: String) -> Dictionary:
	var playback: PlaybackController = _main.playback()
	playback.set_rate(Scenario.DEFAULT_PERF_RATE)
	playback.play()
	var vsync_before := DisplayServer.window_get_vsync_mode()
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	await _frames(10)
	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	var end_msec := Time.get_ticks_msec() + int(seconds * 1000.0)
	while Time.get_ticks_msec() < end_msec:
		await get_tree().process_frame
	_recording_frames = false
	playback.pause()
	DisplayServer.window_set_vsync_mode(vsync_before)
	var stats := frame_stats(_frame_ms)
	print(
		"capture: %s frames %d  p50=%.2f p95=%.2f p99=%.2f max=%.2f ms"
		% [shot_name, stats["frames"], stats["p50_ms"], stats["p95_ms"], stats["p99_ms"], stats["max_ms"]]
	)
	if int(stats["frames"]) == 0:
		_errors.append("shot '%s': no frames were timed" % shot_name)
	return stats


## T-155 Part C: the two permanent checks of a context shot, taken after its picture is saved so the selection they make does not reach
## the picture: the MultiMesh readback, then the selection tint. Each writes a PASS or FAIL line into the manifest.
func _run_context_checks(shot: Dictionary, viewport: SubViewport) -> void:
	var shot_name := String(shot["name"])
	var field: ContextField = _main.context_field()
	var playback: PlaybackController = _main.playback()
	var time_before := playback.time()
	var readback := field.readback_check(READBACK_SAMPLES)
	_record_check("multimesh_readback", shot_name, int(readback["checked"]) > 0 and int(readback["mismatches"]) == 0, readback)
	var tint: Dictionary = await _check_tint(shot, field, viewport)
	_record_check("selection_tint", shot_name, bool(tint["passed"]), {"targets": tint["targets"]})
	# Back to the shot's own time, so the frame timing that follows times the shot's pose.
	playback.pause()
	playback.seek(time_before)
	await _wait_for_still(field, shot_name)


## Writes one check into the manifest and prints it. A failed check is an error, so the capture exits 1.
## One manifest entry per check and shot: a picture's save (`_shot_png`) already holds an entry with its file, and the
## caller's check of the same picture merges its details into that entry, so the status is FAIL when either failed.
func _record_check(check: String, shot_name: String, passed: bool, details: Dictionary) -> void:
	var entry: Dictionary = {}
	for held: Dictionary in _manifest_checks:
		if String(held.get("name", "")) == check and String(held.get("shot", "")) == shot_name:
			entry = held
			break
	if entry.is_empty():
		entry = {"name": check, "shot": shot_name, "status": "PASS"}
		_manifest_checks.append(entry)
	for key: String in details.keys():
		entry[key] = details[key]
	entry["status"] = "PASS" if String(entry["status"]) == "PASS" and passed else "FAIL"
	print("capture: check %s %s %s" % [check, entry["status"], JSON.stringify(details)])
	if not passed:
		_errors.append("shot '%s': check %s failed" % [shot_name, check])


## T-155 Part C, the selection tint: for each target, the first pixel on the grid whose pick is that object is read unselected, then with the
## object selected as the Inspector selects it. Returns `{passed, targets}`; a target no pixel of the grid picks fails.
func _check_tint(shot: Dictionary, field: ContextField, viewport: SubViewport) -> Dictionary:
	var shot_name := String(shot["name"])
	var poses: Dictionary = shot.get("tint_poses", {})
	var table: AlignmentTable = await Session.fetch_alignment_table(_main.playback().alignment_id())
	var shot_camera := field.pick_camera()
	var targets: Array[Dictionary] = []
	var passed := true
	for target: Dictionary in TINT_TARGETS:
		var label := String(target["label"])
		if not poses.has(label) or table == null or shot_camera == null:
			var missing := "a tint pose for %s (poses named: %s)" % [label, str(poses.keys())]
			if table == null:
				missing = "frame table for alignment %s" % _main.playback().alignment_id()
			elif shot_camera == null:
				missing = "the shot camera"
			_errors.append("shot '%s': no %s" % [shot_name, missing])
			targets.append({"label": label, "passed": false, "error": missing})
			passed = false
			continue
		var pose: Dictionary = poses[label]
		var check := _check_camera(pose, table, viewport)
		field.set_camera(check)
		check.make_current()
		# The field must be settled for this camera, and the camera still, before the grid is read.
		var still: bool = await _wait_for_still(field, shot_name)
		var settled := false
		if still:
			settled = await _wait_for_settled(field, shot_name)
		var result := {"label": label, "pose": pose.duplicate(), "settled": settled}
		if settled:
			result.merge(await _select_target(target, field, viewport))
			if bool(result["passed"]) and WATER_CHECK_FRAMES.has(label):
				_save_check_frame(shot_name, label)
		else:
			result["passed"] = false
		field.set_camera(shot_camera)
		shot_camera.make_current()
		check.queue_free()
		targets.append(result)
		passed = passed and bool(result["passed"])
	return {"passed": passed, "targets": targets}


## A dedicated check camera for `pose`, placed in the viewport's world with the shot camera's lens. Its transform comes from the
## frame table alone ([method tint_pose_points]), so it does not follow the train and is not damped. The points are base-relative, and
## the camera is drawn under the render origin like every other node (T-233, F172).
func _check_camera(pose: Dictionary, table: AlignmentTable, viewport: SubViewport) -> Camera3D:
	var camera := Camera3D.new()
	camera.fov = _main.context_field().pick_camera().fov
	viewport.add_child(camera)
	var points := tint_pose_points(table, pose)
	camera.global_position = Origin.local(points[0].x, points[0].y, points[0].z)
	camera.look_at(Origin.local(points[1].x, points[1].y, points[1].z), Vector3.UP)
	return camera


## The eye and the aim point of a check pose, base-relative in Godot axes (not yet under the render origin): the eye at the pose's station, `lateral_m` to the
## left of travel and `height_m` above the track; the aim at the target station, `target_lateral_m` and `target_height_m`. The
## track's own frame (position and rotation, from the frame table) gives the left and up directions.
static func tint_pose_points(table: AlignmentTable, pose: Dictionary) -> Array[Vector3]:
	var eye := _frame_point(table, float(pose["station_m"]), float(pose["lateral_m"]), float(pose["height_m"]))
	var aim := _frame_point(table, float(pose["target_station_m"]), float(pose["target_lateral_m"]), float(pose["target_height_m"]))
	return [eye, aim]


## A point at `station`, `lateral` metres to the left of the track's travel and `height` metres above it, from the frame's rotation
## (the body's X is to the right, Y up).
static func _frame_point(table: AlignmentTable, station: float, lateral: float, height: float) -> Vector3:
	var sample := table.sample(station)
	var left := sample.rotation * Vector3(-1.0, 0.0, 0.0)
	var up := sample.rotation * Vector3.UP
	return sample.position + left * lateral + up * height


## Waits until the context field has nothing in flight for the camera it is set to: no listing, no tile request, no job, no ready
## tile, and every tile the selection wants attached or refused. True when it settles; false after TINT_SETTLE_TIMEOUT_S, which
## records an error.
func _wait_for_settled(field: ContextField, shot_name: String) -> bool:
	var deadline := Time.get_ticks_msec() + int(TINT_SETTLE_TIMEOUT_S * 1000.0)
	while not field.settled():
		if Time.get_ticks_msec() > deadline:
			_errors.append("shot '%s': the context field did not settle within %.0f s" % [shot_name, TINT_SETTLE_TIMEOUT_S])
			return false
		await get_tree().process_frame
	return true


## One target's selection at the current pose: its candidate pixels nearest the picture's centre first, each read unselected and
## selected, up to TINT_CANDIDATES that are not the clear colour. The target passes at the first candidate whose margin is at least
## TINT_MARGIN. Returns `{passed, candidates, tried, found, margins, margin, screen, plain, selected}`: `margins` is the margin of each
## candidate tried, and the last four are only there when it passes.
func _select_target(target: Dictionary, field: ContextField, viewport: SubViewport) -> Dictionary:
	var candidates := _tint_candidates(target, field, viewport.size)
	var result := {"candidates": candidates.size(), "tried": 0, "found": not candidates.is_empty(), "passed": false, "margins": []}
	for spot: Dictionary in candidates:
		if int(result["tried"]) >= TINT_CANDIDATES or bool(result["passed"]):
			break
		var point: Vector2 = spot["screen"]
		var plain: Color = await _colour_at(viewport, point)
		if _is_clear(plain):
			continue
		result["tried"] = int(result["tried"]) + 1
		Session.select_context_object(spot["info"])
		field.set_highlight(spot["key"], String(spot["info"].get("id", "")))
		var selected: Color = await _colour_at(viewport, point)
		field.clear_highlight()
		Session.selection().clear()
		var margin := tint_margin(plain, selected)
		result["margins"].append(snappedf(margin, 0.001))
		if margin >= TINT_MARGIN:
			# Overwrite: `passed` is already false here, and merge keeps existing keys unless told otherwise.
			result.merge({
				"passed": true, "margin": margin, "screen": [point.x, point.y],
				"plain": [plain.r, plain.g, plain.b], "selected": [selected.r, selected.g, selected.b],
			}, true)
	return result


## T-226: picks the context object of `kind` nearest the centre of the 3D view, on the grid of the tint check, and selects it as a click
## on it does: the Inspector shows its card and its tile is tinted. Returns the picked summary (its id, kind, and for a model product its
## GlobalId, class, name and containers) for the manifest, or an empty dictionary, with an error, when no point of the grid picks one.
func _pick_context(kind: String, shot_name: String) -> Dictionary:
	var field: ContextField = _main.context_field()
	var hits := _tint_candidates({"kind": kind}, field, _main.world_viewport().size)
	if hits.is_empty():
		_errors.append("shot '%s': no %s object under the 3D view to pick" % [shot_name, kind])
		return {}
	var info: Dictionary = hits[0]["info"]
	Session.select_context_object(info)
	field.set_highlight(hits[0]["key"], String(info.get("id", "")))
	await _frames(3)
	var picked := {}
	for key: String in ["id", "kind", "global_id", "ifc_class", "name", "container", "source_name"]:
		if info.has(key):
			picked[key] = info[key]
	return picked


## The grid points (every TINT_STEP_PX pixels) whose pick is the target's object, nearest the picture's centre first. Each is
## `{screen, key, object, info, distance}`. A target that names an instance takes only a tree (S1).
func _tint_candidates(target: Dictionary, field: ContextField, size: Vector2i) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var centre := Vector2(size) * 0.5
	var y := TINT_STEP_PX
	while y < size.y:
		var x := TINT_STEP_PX
		while x < size.x:
			var hit := field.pick_at(Vector2(x, y))
			if not hit.is_empty() and _hit_is_target(hit, target):
				var point := Vector2(x, y)
				found.append({
					"screen": point, "key": hit["key"], "object": hit["object"], "info": hit["info"],
					"distance": point.distance_to(centre),
				})
			x += TINT_STEP_PX
		y += TINT_STEP_PX
	found.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["distance"]) < float(b["distance"]))
	return found


## Whether a pick `hit` is the target's object: its summary matches, and an instance target takes a tree only.
static func _hit_is_target(hit: Dictionary, target: Dictionary) -> bool:
	if bool(target.get("instance", false)) and not bool(hit.get("instance", false)):
		return false
	return matches_target(hit["info"], target)


## Whether a pixel is the clear colour of the scene (the background of its environment).
func _is_clear(colour: Color) -> bool:
	return absf(colour.r - _background.r) + absf(colour.g - _background.g) + absf(colour.b - _background.b) < 0.01


## Waits until the camera's global transform has not changed for TINT_STILL_FRAMES frames: true when it has, false after
## TINT_STILL_TIMEOUT_S, which records an error.
func _wait_for_still(field: ContextField, shot_name: String) -> bool:
	var camera := field.pick_camera()
	if camera == null or not is_instance_valid(camera):
		_errors.append("shot '%s': no camera to wait on for the selection check" % shot_name)
		return false
	var deadline := Time.get_ticks_msec() + int(TINT_STILL_TIMEOUT_S * 1000.0)
	var last := camera.global_transform
	var still := 0
	while still < TINT_STILL_FRAMES:
		if Time.get_ticks_msec() > deadline:
			_errors.append("shot '%s': the camera did not settle within %.0f s" % [shot_name, TINT_STILL_TIMEOUT_S])
			return false
		await get_tree().process_frame
		var now := camera.global_transform
		still = still + 1 if now.is_equal_approx(last) else 0
		last = now
	return true


## The colour of the rendered pixel at `point` in the world viewport, after two frames so a selection has been drawn.
func _colour_at(viewport: SubViewport, point: Vector2) -> Color:
	await _frames(2)
	await RenderingServer.frame_post_draw
	var image := viewport.get_texture().get_image()
	_last_frame = image
	if image == null:
		return Color.BLACK
	return image.get_pixelv(Vector2i(point))


## T-155 C fix 4: writes the frame the last pixel read came from, as `<shot>_check_<label>.png` beside the shot. A water check's passing
## frame is the one its selected pixel was read from, so the picture shows the selected water.
func _save_check_frame(shot_name: String, label: String) -> void:
	var path := _out_dir.path_join("%s_check_%s.png" % [shot_name, label])
	if _last_frame == null or _last_frame.save_png(path) != OK:
		_errors.append("shot '%s': could not save the %s check frame to %s" % [shot_name, label, path])


## True when a picked object's `info` (the picker's summary, with `kind` and `source_name`) is the kind, subclass or source a target names.
## A key the target does not name is not checked.
static func matches_target(info: Dictionary, target: Dictionary) -> bool:
	for key: String in ["kind", "subclass", "source_name"]:
		if target.has(key) and String(info.get(key, "")) != String(target[key]):
			return false
	return true


## How much nearer `selected` is to the selection colour than `plain`, in RGB distance (0..1 units): positive when the selection moves the
## pixel toward [constant ContextMaterials.SELECT_COLOUR].
static func tint_margin(plain: Color, selected: Color) -> float:
	var target := Vector3(ContextMaterials.SELECT_COLOUR.r, ContextMaterials.SELECT_COLOUR.g, ContextMaterials.SELECT_COLOUR.b)
	var before := Vector3(plain.r, plain.g, plain.b).distance_to(target)
	var after := Vector3(selected.r, selected.g, selected.b).distance_to(target)
	return before - after


func _record_perf(block: Dictionary, playback: PlaybackController) -> void:
	if block["baseline"]:
		await _pose_ui({"ui": "hidden"})
		_manifest_perf_baseline = await _measure_perf(block, playback, "perf baseline (ui hidden)")
	await _pose_ui(block)
	# T-137 B: a perf block on the Profile tab is timed once the panel has its profile, so the frames show the drawn profile.
	var profile_tab: bool = block.get("bottom_tab", UiShell.BOTTOM_TAB_TIMELINE) == UiShell.BOTTOM_TAB_PROFILE
	if profile_tab:
		await _wait_for_profile("perf")
	_manifest_perf = await _measure_perf(block, playback, "perf")
	if block["ui"] == "visible":
		_manifest_perf["ui"] = "visible"
		_manifest_perf["preset"] = block["preset"]
		_manifest_perf["panel_opacity"] = _shell.panel_opacity()
	if profile_tab:
		_manifest_perf["bottom_tab"] = "profile"
		_manifest_perf["profile_window_m"] = _shell.profile_panel().window_width_m()


## Whether the scenario imports terrain or imagery, the sources a terrain field shows. A scenario that imports only context sources
## (buildings, vegetation, water) has no terrain field to settle, so its shots do not wait on one (B1).
func _imports_terrain() -> bool:
	for item: Dictionary in _scenario.imports:
		if String(item.get("kind", "")) in ["terrain", "imagery"]:
			return true
	return false


## T-135 Part B: a shot of a scene that imports terrain waits until the terrain field has settled, every selected tile
## attached and draped with the current imagery, or with nothing to load ([method terrain_done]). T-251: the wait follows progress
## ([method await_terrain]), and its failure is recorded with what it still waits for.
func _wait_for_terrain(shot_name: String) -> void:
	if not _imports_terrain():
		return
	var field := _terrain_field()
	if field == null:
		_errors.append("shot '%s': the scene has no terrain field to wait for" % shot_name)
		return
	var failed := await await_terrain(field, Time.get_ticks_msec, func() -> void: await get_tree().process_frame)
	if not failed.is_empty():
		_errors.append("shot '%s': %s" % [shot_name, failed])
		return
	await _frames(3)


## Coroutine (T-251, F218). Waits until [method terrain_done], calling `step` (a coroutine: one frame in the capture) between looks,
## with `now_ms` as the clock. Returns "" once done, else why the wait failed, with [method terrain_wait_state]: no tile listed,
## attached or draped for [constant TERRAIN_STALL_S], or [constant TERRAIN_WAIT_GUARD_S] in all.
static func await_terrain(field: TerrainField, now_ms: Callable, step: Callable) -> String:
	var started := int(now_ms.call())
	var progressed := started
	var progress := terrain_progress(field)
	while not terrain_done(field):
		var now := int(now_ms.call())
		var seen := terrain_progress(field)
		if seen != progress:
			progress = seen
			progressed = now
		if now - started > int(TERRAIN_WAIT_GUARD_S * 1000.0):
			return "the terrain did not settle within %.0f s in all (%s)" % [TERRAIN_WAIT_GUARD_S, terrain_wait_state(field)]
		if now - progressed > int(TERRAIN_STALL_S * 1000.0):
			return "the terrain did not settle: no tile listed, attached or draped for %.0f s (%s)" % [TERRAIN_STALL_S,
				terrain_wait_state(field)]
		await step.call()
	return ""


## What a terrain wait counts as progress (T-251): the terrain and imagery listings' revisions, the tiles built and attached, and the
## imagery drapes. Any change of them is progress.
static func terrain_progress(field: TerrainField) -> Array:
	return [field.revision(), field.imagery_revision(), int(field.build_stats().get("count", 0)), field.attached_count(),
		field.imagery_drapes()]


## T-142: selects the source a shot names (`select_source`), or clears the selection. The Layers panel shows the row it selects.
## T-143: `select_alignment` selects the alignment at that index, which the Inspector shows; T-207 D: or the alignment with that name.
func _select_for_shot(block: Dictionary, shot_name: String) -> void:
	if block.has("select_alignment"):
		var id := _alignment_selected_by(block["select_alignment"], shot_name)
		if not id.is_empty():
			Session.selection().select(SelectionState.KIND_ALIGNMENT, id)
		return
	if block.has("select_row"):
		if not _shell.layers_panel().select_place(String(block["select_row"])):
			_errors.append("shot '%s': no row named '%s' in the Layers panel" % [shot_name, String(block["select_row"])])
		return
	if not block.has("select_source"):
		Session.selection().clear()
		return
	var id := _source_id_named(String(block["select_source"]))
	if id.is_empty():
		_errors.append("shot '%s': no source named '%s' in the project" % [shot_name, String(block["select_source"])])
		return
	Session.selection().select(SelectionState.KIND_SOURCE, id)


## T-207 D: the id of the alignment a `select_alignment` value names: an index (the order `project.get` lists them in), or a
## name. A name selects the first alignment that has it in that order: the imports, then the designs by id, so a sample written
## again selects the same one. "" when none has the name; the error names the shot.
func _alignment_selected_by(value: Variant, shot_name: String) -> String:
	var alignments := Session.alignments()
	if value is String:
		for alignment: Dictionary in alignments:
			if String(alignment.get("name", "")) == String(value):
				return String(alignment.get("alignment_id", ""))
		_errors.append("shot '%s': the project has no alignment named '%s'" % [shot_name, String(value)])
		return ""
	var index := int(value)
	if index >= alignments.size():
		_errors.append("shot '%s': the project has no alignment %d" % [shot_name, index])
		return ""
	return String(alignments[index].get("alignment_id", ""))


## T-142: the id of the project's source named `source_name`, or "" when no source has that name.
func _source_id_named(source_name: String) -> String:
	for source: Dictionary in Session.sources():
		if String(source.get("name", "")) == source_name:
			return String(source.get("id", ""))
	return ""


## T-142: shows or hides the named sources of a shot (`hidden_sources`) by pressing each row's eye in the Layers panel, as a user does,
## and waits until the panel has settled the change (its terrain or imagery listed the new revision) and the terrain is settled, so the
## shot shows it. A source already in the wanted state is left alone. An unknown name is an error that names the source.
func _set_sources_shown(names: Array, shown: bool, shot_name: String) -> void:
	var panel := _shell.layers_panel()
	for source_name: Variant in names:
		var id := _source_id_named(String(source_name))
		if id.is_empty():
			_errors.append("shot '%s': no source named '%s' in the project" % [shot_name, String(source_name)])
			continue
		var row := panel.row(LayersPanel.ROW_SOURCE, id)
		if row == null:
			_errors.append("shot '%s': the Layers panel has no row for '%s'" % [shot_name, String(source_name)])
			continue
		if bool(_source_by_id(id).get("shown", true)) == shown:
			continue
		await panel.press_eye(row)
		var deadline := Time.get_ticks_msec() + int(TERRAIN_SETTLE_TIMEOUT_S * 1000.0)
		while panel.is_pending(id):
			if Time.get_ticks_msec() > deadline:
				_errors.append("shot '%s': the terrain did not list the change of '%s' within %.0f s" % [shot_name, String(source_name), TERRAIN_SETTLE_TIMEOUT_S])
				break
			await get_tree().process_frame
		if bool(_source_by_id(id).get("shown", true)) != shown:
			_errors.append("shot '%s': the source '%s' did not change to shown=%s" % [shot_name, String(source_name), str(shown)])
		await _frames(3)
	await _frames(1)


## The project's source with `source_id` as `source.list` last gave it, or {} when there is none (T-142).
func _source_by_id(source_id: String) -> Dictionary:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			return source
	return {}


## T-137 B: a shot of the Profile tab waits until the panel has its profile, or has failed to get one (a failure is recorded). At
## most the terrain's settle timeout.
func _wait_for_profile(shot_name: String) -> void:
	var panel := _shell.profile_panel()
	var deadline := Time.get_ticks_msec() + int(TERRAIN_SETTLE_TIMEOUT_S * 1000.0)
	while not panel.settled():
		if Time.get_ticks_msec() > deadline:
			_errors.append("shot '%s': the ground profile did not arrive within %.0f s" % [shot_name, TERRAIN_SETTLE_TIMEOUT_S])
			return
		await get_tree().process_frame
	if panel.state() == ProfilePanel.State.FAILED:
		_errors.append("shot '%s': the ground profile could not be computed: %s" % [shot_name, panel.error_text()])
	await _frames(3)


## Whether a shot's terrain wait is over (T-250, F218): [method TerrainField.settled_where_loadable], as the view's settling reads it. A
## selected tile with nothing to load (no valid height, or refused) counts as done: a far orbit selects such tiles beyond the terrain's
## extent, and [method TerrainField.settled] waits for them for ever.
static func terrain_done(field: TerrainField) -> bool:
	return field.settled_where_loadable()


## What a terrain wait still waits for (T-250, F218), for the error of a wait that timed out: the listing, the tile and imagery requests
## queued and in flight, the selected tiles not attached and those attached without the current imagery.
static func terrain_wait_state(field: TerrainField) -> String:
	var selected: Array = field.get("_selected")
	var tiles: Dictionary = field.get("_tiles")
	var failed: Dictionary = field.get("_imagery_failed")
	var missing := 0
	var undraped := 0
	for key: Vector3i in selected:
		if not tiles.has(key):
			missing += 1
		elif not ((tiles[key] as TerrainTile).has_imagery() and (tiles[key] as TerrainTile).imagery_revision == field.imagery_revision()):
			if not failed.has(key):
				undraped += 1
	return "listing %s, requests %d queued %d in flight, imagery %d queued %d in flight, jobs %d, selected %d: %d not attached (%d empty), %d undraped" % [
		str(bool(field.get("_listing")) or bool(field.get("_relist_wanted")) or bool(field.get("_imagery_relist_wanted"))),
		(field.get("_request_queue") as Array).size(), field.pending_count(), (field.get("_imagery_queue") as Array).size(),
		(field.get("_imagery_pending") as Dictionary).size(), (field.get("_jobs") as Dictionary).size() + (field.get("_ready_queue") as Array).size(),
		selected.size(), missing, field.empty_selected().size(), undraped]


func _terrain_field() -> TerrainField:
	for node: Node in _main.find_children("*", "Node3D", true, false):
		if node is TerrainField:
			return node as TerrainField
	return null


## T-135 Part C (F48): the video memory in use and, per level, the attached terrain tiles and those with imagery drape.
## Read through the field's public accessors only; the counts are of attached tiles, shown or not.
func _memory_stats() -> Dictionary:
	var tiles := {}
	var draped := {}
	var field := _terrain_field()
	if field != null:
		for key: Vector3i in field.attached_keys():
			var level := str(key.x)
			tiles[level] = int(tiles.get(level, 0)) + 1
			if field.tile_at(key).has_imagery():
				draped[level] = int(draped.get(level, 0)) + 1
	return {
		"texture_mem_bytes": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED),
		"buffer_mem_bytes": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_BUFFER_MEM_USED),
		"video_mem_bytes": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED),
		"tiles_per_level": tiles,
		"draped_per_level": draped,
	}


## T-141: the time halfway between stop `index`'s departure and the arrival at the next stop, so a shot is paused between two stops. An
## index with no next stop is an error and the shot keeps the clock where it is. The scenario check has already required a run (see
## [method Scenario.check_against_run]), so a playback is bound here.
func _between_stops_time(index: int, shot_name: String) -> float:
	var playback: PlaybackController = _main.playback()
	var stops := playback.stop_times()
	if index < 0 or index + 1 >= stops.size():
		_errors.append("shot '%s': there is no pair of stops at %d to sit between" % [shot_name, index])
		return playback.time()
	var departure := float(stops[index]["depart_s"])
	var arrival := float(stops[index + 1]["arrive_s"])
	return (departure + arrival) * 0.5


## T-141: points the pointer at a control of the timeline bar or the Profile tab, so the shot shows its hover tooltip or readout. The
## key is one of `scrub_s` (a time on the scrub row), `stop_index` (a stop's marker) or `profile_fraction` (a share of the Profile
## plot's width). A tooltip takes its delay to appear, so the frames wait for it.
func _point_at(pointer: Dictionary) -> void:
	if pointer.has("profile_fraction"):
		var panel := _shell.profile_panel()
		var plot := panel.plot_rect()
		panel.pointer_hover(Vector2(plot.position.x + plot.size.x * float(pointer["profile_fraction"]), plot.position.y + plot.size.y * 0.5))
		await _frames(2)
		return
	var scrub := _shell.timeline_bar().scrub()
	var plot := scrub.plot_rect()
	var seconds := float(pointer.get("scrub_s", 0.0))
	if pointer.has("stop_index"):
		var index := int(pointer["stop_index"])
		if index >= scrub.stop_count():
			_errors.append("pointer: the run has %d stops, so stop_index %d is not one of them" % [scrub.stop_count(), index])
			return
		seconds = scrub.arrival_s(index)
	var local := Vector2(scrub.x_for_time(seconds), plot.position.y + plot.size.y * 0.5)
	var at := scrub.get_global_rect().position + local
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	get_viewport().push_input(motion)
	await _frames(40)


## Plays the perf block once and returns its frame-time statistics.
func _measure_perf(block: Dictionary, playback: PlaybackController, label: String) -> Dictionary:
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.set_mode(_mode_of(block["camera"]))
	playback.pause()
	playback.seek(block["time_s"])
	playback.set_rate(block["rate"])
	await _frames(30)
	var field := _terrain_field()
	var builds_before := int(field.build_stats()["count"]) if field != null else 0
	var drapes_before := field.imagery_drapes() if field != null else 0

	var vsync_before := DisplayServer.window_get_vsync_mode()
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	await _frames(10)

	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	playback.play()
	var end_msec := Time.get_ticks_msec() + int(float(block["duration_s"]) * 1000.0)
	while Time.get_ticks_msec() < end_msec:
		await get_tree().process_frame
	_recording_frames = false
	playback.pause()
	DisplayServer.window_set_vsync_mode(vsync_before)

	var stats := frame_stats(_frame_ms)
	# T-135 Part B: the terrain tiles the field built while the frames were timed, so a figure says whether tiles streamed.
	stats["terrain_builds"] = (int(field.build_stats()["count"]) - builds_before) if field != null else 0
	stats["imagery_drapes"] = (field.imagery_drapes() - drapes_before) if field != null else 0
	print(
		"capture: %s %d frames  p50=%.2f p95=%.2f p99=%.2f max=%.2f ms  terrain builds %d  imagery drapes %d"
		% [label, stats["frames"], stats["p50_ms"], stats["p95_ms"], stats["p99_ms"], stats["max_ms"], stats["terrain_builds"], stats["imagery_drapes"]]
	)
	if int(stats["frames"]) == 0:
		_errors.append("%s recorded no frames" % label)
	return stats


## Sets the project's sun time (T-234, the `sun.utc` project setting) and asks the sun for its pose. A refused setting or sun
## request is an error of the capture.
func _set_sun_time(utc: String) -> void:
	var set := await Backend.request("project.set_setting", {"key": "sun.utc", "value": utc})
	if set.type != "res":
		_errors.append("sun time %s: project.set_setting failed: %s" % [utc, Messages.of_error(set.error)])
		return
	if not await _main.sun_light().refresh():
		_errors.append("sun time %s: scene.sun was not answered" % utc)


## The shadow probe (T-234, criterion 5(a)): a vertical mast PROBE_OFFSET_E_M metres east of the orbit focus, 12 m tall with its foot at
## the focus height, placed through Origin. It is placed once the shot's pose and time are set, and [method _report_probe] reads the foot
## once the shot has settled, so the pixel matches the picture. A shot with `mast_present` false hides the mast (the probe, not an
## overlay), so the picture without it differs from the one with it only by the mast and its shadow.
func _place_probe_mast(offset_e_m: float, present: bool) -> void:
	var rig := _main.camera_manager().camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var focus := rig.focus_point64()
	if _mast == null:
		_mast = MeshInstance3D.new()
		_mast.name = "CaptureMast"
		_mast.mesh = _mast_mesh()
		_main.world_node().add_child(_mast)
	Origin.place(_mast, Origin.offset64(focus, Vector3(offset_e_m, PROBE_MAST_HEIGHT_M / 2.0, 0.0)))
	_mast.visible = present


## Prints the probe's line for a settled shot (T-234): the foot's pixel in the picture, and the sun's grid azimuth and elevation.
func _report_probe(shot_name: String, offset_e_m: float) -> void:
	var rig := _main.camera_manager().camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var foot := Origin.offset64(rig.focus_point64(), Vector3(offset_e_m, 0.0, 0.0))
	var pixel: Vector2 = _main.camera_manager().active_camera().unproject_position(Origin.local_of(foot))
	var answer: Dictionary = _main.sun_light().answer()
	print("capture: shadow probe %s foot_px=%.2f,%.2f grid_azimuth_deg=%.6f elevation_deg=%.6f" % [shot_name, pixel.x, pixel.y,
		float(answer.get("grid_azimuth_deg", -1.0)), float(answer.get("elevation_deg", -1.0))])


## Places the scenario's mast (T-234): one vertical cylinder, 12 m tall, its foot at the project base point. The Kralupy fixture has no
## vertical object of known height, so the shadow check measures on this one. It is placed through Origin, so a shift keeps it put.
func _ensure_mast() -> void:
	if _mast != null or not _scenario.mast:
		return
	_mast = MeshInstance3D.new()
	_mast.name = "CaptureMast"
	_mast.mesh = _mast_mesh()
	_main.world_node().add_child(_mast)
	Origin.place(_mast, PackedFloat64Array([0.0, 6.0, 0.0]))


## The mast's mesh: a red cylinder, 12 m tall, 0.25 m radius (T-234).
func _mast_mesh() -> CylinderMesh:
	var cylinder := CylinderMesh.new()
	cylinder.top_radius = 0.25
	cylinder.bottom_radius = 0.25
	cylinder.height = PROBE_MAST_HEIGHT_M
	var material := StandardMaterial3D.new()
	material.albedo_color = Color(0.85, 0.1, 0.1)
	cylinder.material = material
	return cylinder


# --- T-245: the context-shadow check ---------------------------------------------------------------------------------------------

## The context-shadow check (T-245, criterion 1): the ground's mean luma on a chosen building's shadow side is at most this share of
## the luma on its sun side.
const CONTEXT_SHADOW_RATIO_MAX := 0.6
## The ground windows' half side, in pixels of the picture (an 11 x 11 window).
const CONTEXT_SHADOW_WINDOW_PX := 5
## The least distance of a ground sample from the footprint's box, and from the far end of the shadow (m).
const CONTEXT_SHADOW_GAP_M := 2.0
## Where the shadow samples are tried, nearest the middle of the shadow first: shares of the shadow's length beyond the footprint.
const CONTEXT_SHADOW_DEPTHS: Array[float] = [0.5, 0.35, 0.65, 0.2, 0.8]
## Where the sun samples are tried: metres beyond the footprint, in each of [constant CONTEXT_SHADOW_SUN_DIRECTIONS] directions around it,
## the sun side first.
const CONTEXT_SHADOW_SUN_DEPTHS_M: Array[float] = [3.0, 6.0, 10.0, 15.0, 25.0]
const CONTEXT_SHADOW_SUN_DIRECTIONS := 8
## The lateral offsets tried at each depth: shares of the footprint's width across the sun's direction.
const CONTEXT_SHADOW_LATERAL: Array[float] = [0.0, -0.25, 0.25]
## A sample's rays start this far above the ground, so the ground itself is not hit.
const CONTEXT_SHADOW_LIFT_M := 0.2
## How far above and below a building's foot the ground under a sample is looked for on the terrain (m).
const CONTEXT_SHADOW_GROUND_SPAN_M := 150.0
## How many of the nearest buildings a failed check traces point by point in its details.
const CONTEXT_SHADOW_TRACED := 6
## The buildings tried, nearest the camera first, and how many are tried between two frames, so the app keeps serving its connection.
const CONTEXT_SHADOW_MAX_BUILDINGS := 150
const CONTEXT_SHADOW_BUILDINGS_PER_FRAME := 8
## The height the downward ray over a sample starts from: a sample under a roof, a crown or on water is not chosen.
const CONTEXT_SHADOW_PROBE_M := 80.0
## The sun's least elevation for the check, in degrees: a lower sun casts shadows past the frame.
const CONTEXT_SHADOW_MIN_ELEVATION_DEG := 3.0


## The context-shadow check (T-245, criterion 1). Of the buildings of the attached building tiles in front of the camera, nearest first,
## it chooses the first with a usable ground sample on each side: one inside its shadow, one in the sun near it. A sample stands on the
## displayed terrain, found by a vertical ray through its tiles' height grids ([method XrPointingCollision.heightfield_hit]); it is usable
## when it lies on the picture, the camera sees it with no context object in front, no roof, crown or water covers it, and the ray from it
## towards the sun meets a building first (the shadow sample: in a block, a neighbour's shadow may overlap this one's) or nothing (the
## sun sample); the rays go through the context picker, which sees the drawn buildings and trees. The shadow sample is tried at several
## depths into the building's shadow and lateral offsets, the sun sample at several distances around the footprint, the sun side first. The check then compares the
## picture's mean luma in a window at each sample. The rays are render-space, in the field's frame; the pixels come from the camera's
## own projection. A failure lists how many buildings each reason turned away.
func _check_context_shadow(shot_name: String, image: Image) -> void:
	var field: ContextField = _main.context_field()
	var camera: Camera3D = _main.camera_manager().active_camera()
	var light := _main.world_viewport().get_node_or_null("DirectionalLight3D") as DirectionalLight3D
	if field == null or camera == null or light == null:
		_record_check("context_shadow", shot_name, false, {"error": "no context field, camera or sun light"})
		return
	var to_field := field.global_transform.basis.inverse()
	var sun := (to_field * light.global_transform.basis.z).normalized()
	var elevation := rad_to_deg(asin(clampf(sun.y, -1.0, 1.0)))
	var away := Vector3(-sun.x, 0.0, -sun.z)
	if elevation < CONTEXT_SHADOW_MIN_ELEVATION_DEG or away.length() < 1e-6:
		_record_check("context_shadow", shot_name, false, {"error": "the sun is too low or overhead", "elevation_deg": elevation})
		return
	away = away.normalized()
	var terrain: Array = []
	var terrain_field := _terrain_field()
	if terrain_field != null:
		for key: Vector3i in terrain_field.attached_keys():
			var terrain_tile := terrain_field.tile_at(key)
			if terrain_tile != null and terrain_tile.is_visible_in_tree():
				terrain.append(terrain_tile)
	var probe := {"field": field, "camera": camera, "view": Rect2(_view_region(image)), "viewport_size": Vector2(_main.world_viewport().size),
		"eye": field.to_local(camera.global_position), "sun": sun, "away": away, "elevation_deg": elevation, "terrain": terrain}  # fmt: skip
	var candidates: Array = []
	for key: Vector3i in field.attached_keys():
		var tile := field.tile_at(key)
		if tile == null or tile.kind != "buildings" or not tile.visible:
			continue
		for box: Dictionary in building_boxes(tile.surface_named("walls")):
			var centre := tile.position + (box["centre"] as Vector3)
			if camera.is_position_behind(field.to_global(centre)):
				continue
			candidates.append({"key": key, "tile": tile, "box": box, "centre": centre, "distance": centre.distance_to(probe["eye"])})
	candidates.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["distance"]) < float(b["distance"]))
	var rejected := {}
	var traced: Array = []
	var tries := mini(candidates.size(), CONTEXT_SHADOW_MAX_BUILDINGS)
	for tried: int in tries:
		if tried > 0 and tried % CONTEXT_SHADOW_BUILDINGS_PER_FRAME == 0:
			await get_tree().process_frame
		var candidate: Dictionary = candidates[tried]
		var trace: Array = []
		var sampled := _shadow_samples(candidate, probe, trace)
		if sampled.has("rejected"):
			rejected[sampled["rejected"]] = int(rejected.get(sampled["rejected"], 0)) + 1
			if traced.size() < CONTEXT_SHADOW_TRACED:
				var box: Dictionary = candidate["box"]
				traced.append({"building": String((candidate["tile"] as ContextTile).object_summary(int(box["object"])).get("id", "")),
					"distance_m": candidate["distance"], "height_m": box["height"], "points": trace})  # fmt: skip
			continue
		var shadow_luma := window_luma(image, sampled["shadow_px"], CONTEXT_SHADOW_WINDOW_PX)
		var sun_luma := window_luma(image, sampled["sun_px"], CONTEXT_SHADOW_WINDOW_PX)
		var ratio := shadow_luma / sun_luma if sun_luma > 0.0 else INF
		var tile: ContextTile = candidate["tile"]
		var box: Dictionary = candidate["box"]
		_record_check("context_shadow", shot_name, ratio <= CONTEXT_SHADOW_RATIO_MAX, {
			"building": String(tile.object_summary(int(box["object"])).get("id", "")), "distance_m": candidate["distance"],
			"height_m": box["height"], "elevation_deg": elevation, "shadow_depth_m": sampled["shadow_depth_m"],
			"sun_depth_m": sampled["sun_depth_m"], "caster": sampled.get("caster", ""),
			"shadow_px": [sampled["shadow_px"].x, sampled["shadow_px"].y], "sun_px": [sampled["sun_px"].x, sampled["sun_px"].y],
			"shadow_luma": shadow_luma, "sun_luma": sun_luma, "ratio": ratio, "ratio_max": CONTEXT_SHADOW_RATIO_MAX,
			"buildings_tried": tried + 1, "rejected": rejected,
		})  # fmt: skip
		return
	_record_check("context_shadow", shot_name, false, {"error": "no building with usable ground samples",
		"buildings_tried": tries, "rejected": rejected, "elevation_deg": elevation, "away": [away.x, away.z],
		"view": [-camera.global_basis.z.x, -camera.global_basis.z.z], "traced": traced})  # fmt: skip


## The two ground samples of `candidate` (see [method _check_context_shadow]): `{shadow_px, sun_px, shadow_depth_m, sun_depth_m, caster}`,
## the pixels in the picture, the depths beyond the footprint and the building whose shadow the first lies in, or `{rejected}`, the
## reason the last sample tried on the failing side was not usable. `trace` gets one line per sample turned away.
func _shadow_samples(candidate: Dictionary, probe: Dictionary, trace: Array) -> Dictionary:
	var box: Dictionary = candidate["box"]
	var shadow_m := float(box["height"]) / tan(deg_to_rad(float(probe["elevation_deg"])))
	if shadow_m < 3.0 * CONTEXT_SHADOW_GAP_M:
		return {"rejected": "short shadow"}
	var away: Vector3 = probe["away"]
	var across := Vector3(-away.z, 0.0, away.x)
	var size: Vector3 = box["size"]
	var width := absf(across.x) * size.x + absf(across.z) * size.z
	var centre: Vector3 = candidate["centre"]
	var out := {}
	for side: String in ["shadow", "sun"]:
		var tries: Array[Vector3] = []  # (depth, lateral share, direction angle from the shadow's direction)
		if side == "shadow":
			for share: float in CONTEXT_SHADOW_DEPTHS:
				var depth := clampf(share * shadow_m, CONTEXT_SHADOW_GAP_M, shadow_m - CONTEXT_SHADOW_GAP_M)
				for lateral: float in CONTEXT_SHADOW_LATERAL:
					tries.append(Vector3(depth, lateral, 0.0))
		else:
			for depth: float in CONTEXT_SHADOW_SUN_DEPTHS_M:
				for k: int in CONTEXT_SHADOW_SUN_DIRECTIONS:
					var turn := floorf((k + 1) / 2.0) * (1.0 if k % 2 == 1 else -1.0)
					tries.append(Vector3(depth, 0.0, PI + turn * TAU / CONTEXT_SHADOW_SUN_DIRECTIONS))
		var reason := ""
		for attempt: Vector3 in tries:
			var depth := attempt.x
			var lateral := attempt.y
			var direction := away.rotated(Vector3.UP, attempt.z)
			var reach := 0.5 * (absf(direction.x) * size.x + absf(direction.z) * size.z) + depth
			var plan := centre + direction * reach + across * (lateral * width)
			var ground := ground_under(plan, probe["terrain"], probe["field"])
			if is_nan(ground.y):
				reason = "no terrain"
				continue
			var tested := _ground_sample(ground, side == "shadow", candidate, probe)
			if tested.has("rejected"):
				reason = tested["rejected"]
				trace.append("%s %.0f/%.1f/%.0f %s" % [side, depth, lateral, rad_to_deg(attempt.z), tested.get("trace", reason)])
				continue
			out["%s_px" % side] = tested["pixel"]
			out["%s_depth_m" % side] = depth
			if tested.has("caster"):
				out["caster"] = tested["caster"]
			break
		if not out.has("%s_px" % side):
			return {"rejected": "%s side: %s" % [side, reason]}
	return out


## The point of the displayed terrain under (or over) `plan`, in the frame of `field` (the context field): `plan` with the terrain's height,
## found by a vertical segment through the shown terrain tiles' height grids; its y is NaN where no tile has ground.
static func ground_under(plan: Vector3, terrain: Array, field: Node3D) -> Vector3:
	for item: Variant in terrain:
		var tile := item as TerrainTile
		if tile == null or not is_instance_valid(tile):
			continue
		var at := field.to_local(tile.global_position)
		var top := plan + Vector3.UP * CONTEXT_SHADOW_GROUND_SPAN_M - at
		var bottom := plan + Vector3.DOWN * CONTEXT_SHADOW_GROUND_SPAN_M - at
		var hit := XrPointingCollision.heightfield_hit(tile.heights, tile.edge_m, top, bottom)
		if not hit.is_empty():
			return (hit["position"] as Vector3) + at
	return Vector3(plan.x, NAN, plan.z)


## One ground sample of the context-shadow check: `{pixel}` when it is usable, or `{rejected}` with the reason.
func _ground_sample(ground: Vector3, in_shadow: bool, candidate: Dictionary, probe: Dictionary) -> Dictionary:
	var field: ContextField = probe["field"]
	var camera: Camera3D = probe["camera"]
	var view: Rect2 = probe["view"]
	var seen := field.to_global(ground)
	if camera.is_position_behind(seen):
		return {"rejected": "behind the camera"}
	var pixel := view.position + camera.unproject_position(seen) * view.size / (probe["viewport_size"] as Vector2)
	if not view.grow(-float(CONTEXT_SHADOW_WINDOW_PX + 1)).has_point(pixel):
		return {"rejected": "off the picture"}
	var eye: Vector3 = probe["eye"]
	var to_ground := ground - eye
	var in_front := field.pick_ray(eye, to_ground.normalized())
	if not in_front.is_empty() and float(in_front["t"]) < to_ground.length() - 0.5:
		var blocker: Dictionary = in_front.get("info", {})
		return {"rejected": "hidden", "trace": "hidden px %d,%d by %s %s at %.1f of %.1f m" % [roundi(pixel.x), roundi(pixel.y),
			blocker.get("kind", ""), String(blocker.get("id", "")).left(8), float(in_front["t"]), to_ground.length()]}  # fmt: skip
	if not field.pick_ray(ground + Vector3.UP * CONTEXT_SHADOW_PROBE_M, Vector3.DOWN).is_empty():
		return {"rejected": "covered"}
	var towards_sun := field.pick_ray(ground + Vector3.UP * CONTEXT_SHADOW_LIFT_M, probe["sun"])
	if not in_shadow:
		return {"rejected": "shaded"} if not towards_sun.is_empty() else {"pixel": Vector2i(roundi(pixel.x), roundi(pixel.y))}
	if towards_sun.is_empty():
		return {"rejected": "unshaded"}
	var caster: Dictionary = towards_sun.get("info", {})
	if String(caster.get("kind", "")) != "buildings":
		return {"rejected": "shaded by %s" % caster.get("kind", "")}
	return {"pixel": Vector2i(roundi(pixel.x), roundi(pixel.y)), "caster": String(caster.get("id", ""))}


## The boxes of the buildings of a tile's `walls` surface (T-245), tile-local: per building with walls, `{object, centre, size, height}`,
## where the centre is the middle of its plan box at its lowest wall vertex (its foot) and the height is its walls' span.
static func building_boxes(walls: Dictionary) -> Array[Dictionary]:
	var boxes: Array[Dictionary] = []
	if walls.is_empty():
		return boxes
	var positions: PackedVector3Array = walls["positions"]
	var indices: PackedInt32Array = walls["indices"]
	var ranges: PackedInt32Array = walls["object_ranges"]
	for object: int in maxi(ranges.size() - 1, 0):
		if ranges[object + 1] <= ranges[object]:
			continue
		var low := positions[indices[ranges[object]]]
		var high := low
		for corner: int in range(ranges[object], ranges[object + 1]):
			low = low.min(positions[indices[corner]])
			high = high.max(positions[indices[corner]])
		var size := high - low
		boxes.append({"object": object, "centre": Vector3((low.x + high.x) * 0.5, low.y, (low.z + high.z) * 0.5), "size": size,
			"height": size.y})  # fmt: skip
	return boxes


## The mean Rec. 709 luma (0..1, of the 8-bit gamma-encoded values, as [method luma_stats]) of the square window of half side `half` around
## `centre`, clipped to the image; 0 for a window wholly outside it.
static func window_luma(image: Image, centre: Vector2i, half: int) -> float:
	var sum := 0.0
	var count := 0
	for y in range(maxi(centre.y - half, 0), mini(centre.y + half + 1, image.get_height())):
		for x in range(maxi(centre.x - half, 0), mini(centre.x + half + 1, image.get_width())):
			var colour := image.get_pixel(x, y)
			sum += 0.2126 * colour.r8 / 255.0 + 0.7152 * colour.g8 / 255.0 + 0.0722 * colour.b8 / 255.0
			count += 1
	return sum / count if count > 0 else 0.0


## Poses the shell for a shot or perf block: `ui` "hidden" hides the chrome; "visible" applies `preset` and
## `panel_opacity` (the preset's own default when absent) and opens or closes the named `dialog`. The terrain's
## source boundaries are set for every block: off unless its `source_boundaries` is true.
func _pose_ui(block: Dictionary, shot_name := "") -> void:
	_shell.close_dialogs()
	_select_for_shot(block, shot_name)
	_shell.show_capture_text("")
	_shell.set_source_boundaries(bool(block.get("source_boundaries", false)))
	# T-144 A: every block states its view mode, so a shot never inherits the wireframe of the one before it.
	Session.view().set_mode(StringName(block.get("view_mode", ViewState.REALISTIC)))
	# T-144 C: a block states its Diagnostics quantity and scale, as the Mode menu's radio items do; one that omits them gets Curvature and Ramp,
	# so a shot never inherits the quantity of the one before it (review item 8).
	Session.view().set_quantity(StringName(block.get("diagnostics_quantity", ViewState.CURVATURE)))
	Session.view().set_scale(StringName(block.get("diagnostics_scale", ViewState.RAMP)))
	# T-234: a block states its look and its editing overlays, and its project sun time when it has one.
	Session.view().set_look(StringName(block.get("look", ViewState.ENGINEERING)))
	Session.view().set_show_overlays(bool(block.get("overlays", false)))
	if block.has("sun_utc"):
		await _set_sun_time(String(block["sun_utc"]))
	_ensure_mast()
	# T-144 B: every block states the terrain's opacity too, so a shot never inherits the transparency of the one before it.
	Session.layers().set_opacity(TerrainField.LAYER_ID, float(block.get("terrain_opacity", 100)) / 100.0)
	# T-137 B: every block states its bottom tab, so the Timeline is selected unless the block asks for the Profile.
	_shell.select_bottom_tab(StringName(block.get("bottom_tab", UiShell.BOTTOM_TAB_TIMELINE)))
	var colours: PackedStringArray = block.get("colours", PackedStringArray(["", "blue", "calm"]))
	_shell.apply_colours(StringName(colours[0]), StringName(colours[1]), StringName(colours[2]))
	if block["ui"] != "visible":
		_shell.set_chrome_visible(false)
		await _frames(2)
		return
	var preset_id := StringName(block["preset"])
	_shell.apply_preset(preset_id, block.get("panel_opacity", UiPreset.builtin(preset_id).panel_opacity))
	_shell.set_chrome_visible(true)
	if block.has("ribbon_tab"):
		_shell.ribbon().set_active_tab(StringName(block["ribbon_tab"]))
	await _pose_inspector(block, shot_name)
	# The Recent menu opens one frame after the preset change, once the ribbon has laid out, so it sits under its button (T-145 B).
	if block.get("dialog", "") in ["recent_menu", "view_mode_menu"]:
		await _frames(1)
	if block.has("dialog"):
		var offset := Vector2i(block.get("dialog_offset_px", Vector2.ZERO))
		_shell.setting_out_dialog().path_field().text = "/projects/drawings/setting_out.xlsx"  # a fictional folder: the dialog is only shown
		if not _shell.show_dialog(StringName(block["dialog"]), offset):
			_errors.append("unknown dialog '%s'" % block["dialog"])
	if block.has("import_dialog"):
		await _drive_import_dialog(shot_name, block["import_dialog"])
	_shell.show_capture_text(block.get("overlay_text", ""))
	await _frames(3)
	# T-162: a `focus` block puts the keyboard focus in its region, so the picture shows the focus outline and the region's keys.
	if block.has("focus"):
		if not _shell.focus_regions().focus(StringName(block["focus"])):
			_errors.append("%s: no focus region '%s'" % [shot_name, block["focus"]])
		await _frames(2)
	if block.get("dialog", "") == "data_sources":
		await _ensure_data_sources_popover(shot_name, Vector2i(block.get("dialog_offset_px", Vector2.ZERO)))


## T-155 C fix 4: a `data_sources` block is the Data sources popover, so its picture needs the popover visible after its frames. When it is
## not, it is opened once more, and that is a warning; when it is still not visible, the block is an error.
func _ensure_data_sources_popover(shot_name: String, offset: Vector2i) -> void:
	if _shell.data_sources_popover().visible:
		return
	_warnings.append("shot '%s': the Data sources popover was not visible after its frames; it was opened again" % shot_name)
	_shell.show_dialog(&"data_sources", offset)
	await _frames(3)
	if not _shell.data_sources_popover().visible:
		_errors.append("shot '%s': the Data sources popover is not visible" % shot_name)


## T-143: the Details of the Inspector for a shot. They are open when the block asks for them, and closed otherwise, so a shot does not
## inherit the Details of the one before it. The panel takes the selection at the end of a frame, so the pose waits two frames first;
## an open Details is waited for until its reply has come.
func _pose_inspector(block: Dictionary, shot_name: String) -> void:
	await _frames(2)
	var panel := _shell.inspector_panel()
	var open := bool(block.get("inspector_details", false))
	panel.set_details_open(open)
	if not open:
		return
	var deadline := Time.get_ticks_msec() + int(TERRAIN_SETTLE_TIMEOUT_S * 1000.0)
	while panel.is_loading_details():
		if Time.get_ticks_msec() > deadline:
			_errors.append("shot '%s': the source's details did not arrive within %.0f s" % [shot_name, TERRAIN_SETTLE_TIMEOUT_S])
			return
		await get_tree().process_frame


## T-136 Part C2: poses the import dialog of a shot the way a user reaches it. The online step only lists the sources. The
## other steps choose the files, press Next (and wait for the inspection), and for the result press Import (and wait for the
## import). `settings` sets the horizontal CRS and the clip, and `crs_query` types a search into the CRS field and opens its
## list. `provider` chooses an online source on the online step. Only the dialog's public seams are used; each wait ends when the dialog is no longer busy, or at the request's own
## timeout.
func _drive_import_dialog(shot_name: String, block: Dictionary) -> void:
	var dialog := _shell.import_dialog()
	if String(block["step"]) == "online":
		dialog.show_online_sources()
		await _wait_for_providers(dialog)
		if block.get("provider") != null:
			var provider := String(block["provider"])
			dialog.choose_provider(provider)
			if dialog.provider_id() != provider:
				_errors.append("shot '%s': the online source '%s' is not listed" % [shot_name, provider])
		await _frames(2)
		if dialog.provider_count() == 0:
			_errors.append("shot '%s': the online source list is empty" % shot_name)
		return
	var files := PackedStringArray()
	for path: Variant in block["files"]:
		files.append(_dialog_file(String(path)))
	dialog.set_files(files)
	await _advance_dialog(shot_name, dialog, ImportDialog.STEP_INSPECT, "import.inspect")
	if String(block["step"]) == "report":
		if not dialog.error_text().is_empty():
			_errors.append("shot '%s': the inspection failed: %s" % [shot_name, dialog.error_text()])
		return
	await _advance_dialog(shot_name, dialog, ImportDialog.STEP_SETTINGS, "import.inspect")
	var settings: Dictionary = block.get("settings", {})
	if settings.has("horizontal_crs"):
		dialog.horizontal_picker().set_code(String(settings["horizontal_crs"]))
	if settings.has("clip"):
		dialog.choose_clip(ImportDialog.CLIP_NONE)
	_type_insertion(dialog, settings)
	if block.get("crs_query") != null:
		var field := dialog.horizontal_picker().line_edit()
		field.text = String(block["crs_query"])
		field.text_changed.emit(field.text)
		await _wait_for_crs_results(shot_name, dialog.horizontal_picker())
		dialog.horizontal_picker().results_choice().show_popup()
		await _frames(2)
	if String(block["step"]) == "result":
		await _advance_dialog(shot_name, dialog, ImportDialog.STEP_RESULT, "import.run")


# T-246: a repository file in an import dialog block, and the placement of an IFC model typed into the dialog.
## A dialog file as the dialog is given it: a repository-relative path (a test fixture) made absolute, a variable's path as it is.
func _dialog_file(path: String) -> String:
	return _resolve_path(path)


## Types the insertion point and the rotation of `settings` into the dialog's fields, as a user does.
func _type_insertion(dialog: ImportDialog, settings: Dictionary) -> void:
	if settings.has("insertion_point"):
		var point: Array = settings["insertion_point"]
		var fields := dialog.insertion_fields()
		for index in mini(fields.size(), 3):
			fields[index].text = NumberField.exact_text(float(point[index]))
			fields[index].text_changed.emit(fields[index].text)
	if settings.has("insertion_rotation_deg"):
		var rotation := dialog.rotation_field()
		rotation.text = NumberField.exact_text(float(settings["insertion_rotation_deg"]))
		rotation.text_changed.emit(rotation.text)


## Presses the dialog's primary button once and waits while it is busy, at most the timeout of `method`. Records a problem
## when the dialog is not on `expected_step` afterwards.
func _advance_dialog(shot_name: String, dialog: ImportDialog, expected_step: int, method: String) -> void:
	dialog.go_next()
	var deadline := Time.get_ticks_msec() + int(ImportDialog.request_timeout_sec(method) * 1000.0)
	while dialog.is_busy() and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	if dialog.is_busy():
		_errors.append("shot '%s': the import dialog was still busy after %s's timeout" % [shot_name, method])
	await _frames(2)
	if dialog.step() != expected_step:
		_errors.append("shot '%s': the import dialog is on step %d, expected %d" % [shot_name, dialog.step(), expected_step])


## Waits until the dialog has listed the online sources: it asks the backend for them as it opens, so a choice made before the
## answer would be dropped. Gives up at the request timeout; an empty list is then recorded by the driver.
func _wait_for_providers(dialog: ImportDialog) -> void:
	var deadline := Time.get_ticks_msec() + int(Backend.REQUEST_TIMEOUT_SEC * 1000.0)
	while dialog.provider_count() == 0 and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame


## Waits for the CRS search of a typed query to list its results (the picker debounces the typing first).
func _wait_for_crs_results(shot_name: String, picker: CrsPicker) -> void:
	var deadline := Time.get_ticks_msec() + int(ImportDialog.request_timeout_sec("crs.search") * 1000.0)
	while picker.result_codes().is_empty() and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	if picker.result_codes().is_empty():
		_errors.append("shot '%s': the CRS search listed no result" % shot_name)


## The 3D view area of `image` with every chrome rectangle (cards, bars, open dialogs, overlay text) painted in
## the background colour, so the statistics see only the 3D render: an empty scene cannot pass because panels
## happen to differ from the background.
func _without_chrome(image: Image, view: Rect2i) -> Image:
	var region := image.get_region(view)
	var clear := Color(_background.r, _background.g, _background.b, 1.0)
	for rect in _shell.chrome_rects():
		var local := Rect2i(Vector2i(rect.position) - view.position, Vector2i(rect.size.ceil()) + Vector2i(1, 1))
		region.fill_rect(local.intersection(Rect2i(Vector2i.ZERO, region.get_size())), clear)
	return region


## Mean luma (0..1) of a strip of the Layers card (where the track passes behind it) as captured, i.e. the scene seen through the card. A
## lower opacity must make it brighter, which the manifest of the opacity shots shows.
func _card_luma(image: Image) -> float:
	var card := _shell.panel(UiShell.PANEL_LAYERS).get_global_rect()
	var region := image.get_region(Rect2i(Vector2i(card.position) + Vector2i(40, 540), Vector2i(220, 200)).intersection(Rect2i(Vector2i.ZERO, image.get_size())))
	return luma_stats(region).x


## The shell's 3D view area in image pixels, clipped to the image.
func _view_region(image: Image) -> Rect2i:
	var region := Rect2i(_shell.view_rect().position, _shell.view_rect().size)
	return region.intersection(Rect2i(Vector2i.ZERO, image.get_size()))


## Makes `mode` the active camera and runs its `activated()` snap even when it was already active.
func _activate_afresh(camera_manager: CameraManager, mode: CameraManager.Mode) -> void:
	if camera_manager.mode() == mode:
		camera_manager.set_mode(CameraManager.Mode.CAB if mode == CameraManager.Mode.ORBIT else CameraManager.Mode.ORBIT)
	camera_manager.set_mode(mode)


## Wheel notches (positive zooms out) and one left-button drag, sent through `Input` so they take the same
## route as a user's mouse: `CameraManager._unhandled_input` -> the orbit rig's `handle_input`.
func _drive_orbit(zoom_notches: int, drag_px: Vector2) -> void:
	var centre := _shell.view_rect().get_center()
	var wheel := MOUSE_BUTTON_WHEEL_DOWN if zoom_notches > 0 else MOUSE_BUTTON_WHEEL_UP
	for i in absi(zoom_notches):
		_send_button(wheel, true, centre)
		_send_button(wheel, false, centre)
	if drag_px != Vector2.ZERO:
		_send_button(MOUSE_BUTTON_LEFT, true, centre)
		var motion := InputEventMouseMotion.new()
		motion.position = centre + drag_px
		motion.global_position = motion.position
		motion.relative = drag_px
		motion.button_mask = MOUSE_BUTTON_MASK_LEFT
		Input.parse_input_event(motion)
		_send_button(MOUSE_BUTTON_LEFT, false, centre + drag_px)
	await _frames(2)


## T-174 round 2: the alignment drag of the capture (scenario `alignment_drag`). The design of the first imported alignment is made and
## opened in the alignment editor. In each preset a PI is dragged along the scripted path with real pointer events, and four pictures are
## taken: the rest, the normal mid-drag, the warning mid-drag at the first refusal, and the picture after the commit. The drag's rate of
## distinct ghost updates, its frame times, the most previews in flight and the commit latency are recorded as checks.
func _capture_alignment_drag() -> void:
	var block: Dictionary = _scenario.alignment_drag
	var editor: AlignmentEditor = _main.alignment_editor()
	var design_id := await _derive_first_import(editor)
	if design_id.is_empty():
		_errors.append("alignment_drag: no imported alignment could be derived into a design")
		return
	_shell.set_chrome_visible(true)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
	if not await editor.enter(design_id):
		_errors.append("alignment_drag: the design could not be opened in the editor")
		return
	for preset in block["presets"]:
		await _drag_in_preset(String(preset), editor, block)


## The design a project holds already: the first derived from an imported alignment, else the first of all (a template's or a drawn
## design, whose source is null); "" when the project holds none.
func _held_design() -> String:
	var first := ""
	for entry: Dictionary in Session.alignments():
		if not bool(entry.get("design", false)):
			continue
		var source: Variant = entry.get("source_alignment_id")
		if source is String and not (source as String).is_empty():
			return String(entry.get("alignment_id", ""))
		if first.is_empty():
			first = String(entry.get("alignment_id", ""))
	return first


## Coroutine. Derives a design from the first imported alignment through the editor's own command path; "" when none can be derived.
func _derive_first_import(editor: AlignmentEditor) -> String:
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)):
			continue
		var import_id := String(entry.get("alignment_id", ""))
		Session.selection().select(SelectionState.KIND_ALIGNMENT, import_id)
		await editor.derive_selected()
		# A stored derive selects the new design; a refused one leaves the import selected.
		var selected := Session.selection().id()
		if Session.selection().kind() == SelectionState.KIND_ALIGNMENT and not selected.is_empty() and selected != import_id:
			return selected
	return ""


## Coroutine. One preset's drag: the pictures, the pointer's path and the measurements of that drag.
func _drag_in_preset(preset: String, editor: AlignmentEditor, block: Dictionary) -> void:
	_shell.apply_preset(StringName(preset))
	var index := int(block["pi_index"])
	var camera_manager: CameraManager = _main.camera_manager()
	# T-174 round 3: the orbit camera is held over the PI, looking down steeply from the south, so east is to the right as `path_m` needs,
	# and the camera stands still through the drag. The wayside camera did neither: it re-seats every frame towards the paused train,
	# 300 m at a time, and so stood kilometres away with the PI behind it, where the press met the PI's mirror image.
	camera_manager.fly_to(editor.session().world_position64(index))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(_DRAG_VIEW_YAW, _DRAG_VIEW_PITCH, _DRAG_VIEW_DISTANCE_M)
	var handles := editor.handles()
	var camera := handles.camera()
	if camera == null or camera != camera_manager.active_camera():
		_errors.append("alignment_drag %s: the handles have no camera, or not the active one" % preset)
		return
	if not await _await_still_camera(camera):
		_errors.append("alignment_drag %s: the camera did not come to rest within %.0f s" % [preset, _DRAG_STILL_TIMEOUT_S])
		return
	await _shot_png("alignment_drag_%s_rest" % preset)
	if not handles.in_view(index):
		_errors.append("alignment_drag %s: PI %d is not in view at %s" % [preset, index, str(handles.screen_position(index))])
		return
	# Integration 7: edit mode opens the Profile tab at its edit height (T-175), which in a preset with floating panels covers the PI,
	# so the press met the panel. The Timeline tab leaves it free, as in `_parallel_view`.
	if _under_a_panel(_window_point(handles.screen_position(index))):
		_shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
		await _frames(4)
		if _under_a_panel(_window_point(handles.screen_position(index))):
			_errors.append("alignment_drag %s: PI %d is under a panel" % [preset, index])
			return
	# The 3D viewport is a container's child: a window event maps into it through the container's own global rect, which is measured
	# here, after the preset's layout has settled, rather than the shell's view rect.
	var world_size := Vector2(_main.world_viewport().size)
	var container := _main.world_viewport().get_parent() as Control
	var rect := container.get_global_rect() if container != null else Rect2(Vector2.ZERO, get_viewport().get_visible_rect().size)
	var scale := rect.size / world_size
	var press := rect.position + handles.screen_position(index) * scale
	print("capture: alignment_drag %s press at %s, container rect %s, world viewport %s, handle at %s"
		% [preset, str(press), str(rect), str(world_size), str(handles.screen_position(index))])
	var metres_per_px := handles.metres_per_pixel(camera, Origin.local_of(editor.session().world_position64(index)))
	var path: Array = block["path_m"]
	var duration_ms := int(float(block["duration_s"]) * 1000.0)
	var ghost_before := editor.ghost_updates()
	var sent_before := editor.tool().previews_sent()
	var commit_before := editor.last_commit_ms()
	var start_e := editor.session().plan_e(index)
	_send_button(MOUSE_BUTTON_LEFT, true, press)
	await _frames(2)
	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	var max_ahead := 0
	var replies_before := editor.tool().replies_received()
	var normal_ms := 0
	var last_tick := Time.get_ticks_msec()
	var normal_shot := false
	var warning_shot := false
	var last := press
	var started := Time.get_ticks_msec()
	while Time.get_ticks_msec() - started < duration_ms:
		var seconds := float(Time.get_ticks_msec() - started) / 1000.0
		var target := press + Vector2(_east_at(path, seconds) / metres_per_px, 0.0) * scale
		_move_pointer(target, last)
		last = target
		max_ahead = maxi(max_ahead, editor.tool().previews_sent() - editor.tool().replies_received())
		if not normal_shot and seconds >= float(block["normal_s"]):
			normal_shot = true
			await _shot_png("alignment_drag_%s_normal" % preset)
		if not warning_shot and editor.ghost().is_warning():
			warning_shot = true
			await _shot_png("alignment_drag_%s_warning" % preset)
		await get_tree().process_frame
		# The time the ghost stood in its normal colour: the part of the drag whose previews were feasible.
		var tick := Time.get_ticks_msec()
		if editor.ghost().visible and not editor.ghost().is_warning():
			normal_ms += tick - last_tick
		last_tick = tick
	_recording_frames = false
	var replies := editor.tool().replies_received() - replies_before
	var stats := frame_stats(_frame_ms)
	var updates := editor.ghost_updates() - ghost_before
	var previews := editor.tool().previews_sent() - sent_before
	_send_button(MOUSE_BUTTON_LEFT, false, last)
	# T-174 round 3: the wait is a time, not a frame count, so a slow patch is measured rather than missed, and the next preset does not
	# start while it is still running.
	var commit_deadline := Time.get_ticks_msec() + int(_DRAG_COMMIT_TIMEOUT_S * 1000.0)
	while editor.last_commit_ms() == commit_before and Time.get_ticks_msec() < commit_deadline:
		await get_tree().process_frame
	# T-185 round 3: the tail refresh after the commit, and the frame times while it runs.
	var tail_before := editor.last_tail_ms()
	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	var tail_deadline := Time.get_ticks_msec() + int(_DRAG_COMMIT_TIMEOUT_S * 1000.0)
	while editor.is_refreshing_tail() and Time.get_ticks_msec() < tail_deadline:
		await get_tree().process_frame
	_recording_frames = false
	var tail_stats := frame_stats(_frame_ms)
	var tail_ran := editor.last_tail_ms() != tail_before
	await _frames(20)
	var committed := editor.last_commit_ms() != commit_before
	await _shot_png("alignment_drag_%s_after_commit" % preset)
	var rate := float(updates) / float(block["duration_s"])
	var normal_rate := float(updates) / (float(normal_ms) / 1000.0) if normal_ms > 0 else 0.0
	var details := {
		"ghost_updates": updates, "ghost_updates_per_s": rate, "previews_sent": previews,
		"preview_replies_per_s": float(replies) / float(block["duration_s"]), "normal_ghost_s": float(normal_ms) / 1000.0,
		"ghost_updates_per_normal_s": normal_rate,
		"max_previews_ahead": max_ahead, "frames": stats["frames"], "frame_p50_ms": stats["p50_ms"],
		"frame_p95_ms": stats["p95_ms"], "commit_ms": editor.last_commit_ms() if committed else -1.0,
		"warning_seen": warning_shot, "tool_max_in_flight": editor.tool().max_in_flight(),
		"commit_stages_ms": editor.last_commit_stages() if committed else {},
		"tail_ms": editor.last_tail_ms() if tail_ran else -1.0, "tail_chunks": editor.last_tail_chunks() if tail_ran else 0,
		"tail_frames": tail_stats["frames"], "tail_frame_p95_ms": tail_stats["p95_ms"], "tail_frame_max_ms": tail_stats["max_ms"],
	}
	_record_check("alignment_drag", "alignment_drag_%s_after_commit" % preset, committed and warning_shot, details)
	print("capture: alignment_drag %s  %d distinct ghost updates (%.1f/s over the drag, %.1f/s over the %.2f s the ghost was normal)  %d replies"
		% [preset, updates, rate, normal_rate, float(normal_ms) / 1000.0, replies])
	print("capture: alignment_drag %s  %d distinct ghost updates (%.1f/s)  %d previews, at most %d ahead  p50=%.2f p95=%.2f ms  commit %s ms  warning %s"
		% [preset, updates, rate, previews, max_ahead, stats["p50_ms"], stats["p95_ms"], str(details["commit_ms"]), str(warning_shot)])
	print("capture: alignment_drag %s  commit stages (ms from the release) %s" % [preset, JSON.stringify(details["commit_stages_ms"])])
	print("capture: alignment_drag %s  tail refresh: %d chunks, ended %s ms from the release, %d frames, p95=%.2f max=%.2f ms"
		% [preset, details["tail_chunks"], str(details["tail_ms"]), tail_stats["frames"], tail_stats["p95_ms"], tail_stats["max_ms"]])
	if not warning_shot:
		_errors.append("alignment_drag %s: the drag met no refusal" % preset)
	if not committed:
		_errors.append("alignment_drag %s: the release made no commit" % preset)
		return
	# T-174 round 3: the commit is undone (Ctrl+Z's own call), so the next preset drags the same PI of the same design.
	await Session.undo()
	var undo_deadline := Time.get_ticks_msec() + int(_DRAG_COMMIT_TIMEOUT_S * 1000.0)
	while (editor.session().plan_e(index) != start_e or editor.is_patching()) and Time.get_ticks_msec() < undo_deadline:
		await get_tree().process_frame
	if editor.session().plan_e(index) != start_e:
		_errors.append("alignment_drag %s: the undo did not bring PI %d back" % [preset, index])


const _VPI_DRAG_MIN_RATE := 30.0
const _VPI_COMMIT_LIMIT_MS := 300.0
const _PLAN_SETTLE_FRAMES := 30


## T-175: the VPI drag of the capture (scenario `profile_vpi_drag`). The design of the first imported alignment is opened in the
## alignment editor, which puts the Profile panel in edit mode. In each preset the VPI is dragged by real pointer events on the panel,
## and three pictures are taken: the rest, mid-drag with the ghost and the readout, and after the commit. The rate of ghost updates and
## the commit's time are checked against acceptance criterion 2; the commit is undone so the next preset drags the same VPI.
func _capture_profile_vpi_drag() -> void:
	var block: Dictionary = _scenario.profile_vpi_drag
	var editor: AlignmentEditor = _main.alignment_editor()
	if (await _open_first_design(editor, "profile_vpi_drag")).is_empty():
		return
	var panel := _shell.profile_panel()
	var shown := func() -> bool:
		return panel.is_editing() and panel.state() == ProfilePanel.State.READY and not panel.design_bands().is_empty()
	if not await _wait_until(shown, _DRAG_COMMIT_TIMEOUT_S):
		_errors.append("profile_vpi_drag: the Profile panel did not show the design's profile and bands")
		return
	# T-170 B2b: the design's speeds are computed from the Speeds row, so the pictures show its lines; each drag then marks them stale
	# and its undo makes them current again.
	var speeds := panel.speed_band()
	await speeds.compute()
	if speeds.status() != SpeedBand.Status.READY:
		_errors.append("profile_vpi_drag: the Speeds row did not compute the design's speeds: %s" % speeds.message())
	for preset in block["presets"]:
		await _vpi_drag_in_preset(String(preset), panel, block)
	editor.leave()
	await _frames(10)


## Coroutine. Opens a design in the editor, with the shell visible: the one a saved project holds already (the T-204 exit projects), or
## one derived now from the first imported alignment; "" on failure.
func _open_first_design(editor: AlignmentEditor, label: String) -> String:
	var design_id := _held_design()
	if design_id.is_empty():
		design_id = await _derive_first_import(editor)
	if design_id.is_empty():
		_errors.append("%s: no imported alignment could be derived into a design" % label)
		return ""
	_shell.set_chrome_visible(true)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
	if not await editor.enter(design_id):
		_errors.append("%s: the design could not be opened in the editor" % label)
		return ""
	return design_id


## Puts the Profile panel's cursor at `station`. With a run loaded the panel follows the train's lead, so the paused playback is sought
## to the station; without one the cursor is set directly.
func _put_cursor_at(panel: ProfilePanel, station: float) -> void:
	var playback: PlaybackController = _main.playback()
	if playback != null and is_instance_valid(playback):
		playback.pause()
		playback.seek_station(station)
	panel.set_cursor(station)


## Coroutine. Waits until `condition` holds, for at most `seconds`; returns whether it holds.
func _wait_until(condition: Callable, seconds: float) -> bool:
	var deadline := Time.get_ticks_msec() + int(seconds * 1000.0)
	while not bool(condition.call()) and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	return bool(condition.call())


## Coroutine. One preset's VPI drag: the pictures, the pointer's path and the measurements of that drag.
func _vpi_drag_in_preset(preset: String, panel: ProfilePanel, block: Dictionary) -> void:
	_shell.apply_preset(StringName(preset))
	var layer := panel.editor()
	var index := int(block["vpi_index"])
	if index >= layer.vpi_count() - 1:
		_errors.append("profile_vpi_drag %s: VPI %d is not an inner VPI of the %d" % [preset, index, layer.vpi_count()])
		return
	panel.set_window_index(0)
	_put_cursor_at(panel, layer.vpi_station(index))
	await _frames(20)
	await _shot_png("profile_vpi_drag_%s_rest" % preset, "profile_vpi_drag")
	var start_height := layer.vpi_height(index)
	var press := layer.get_global_transform_with_canvas() * layer.handle_position(index)
	var ghost_before := layer.ghost_updates()
	var sent_before := layer.tool().previews_sent()
	var serial := panel.bands_serial()
	_send_button(MOUSE_BUTTON_LEFT, true, press)
	await _frames(2)
	if not layer.tool().is_active():
		_errors.append("profile_vpi_drag %s: the press at %s on VPI %d started no drag" % [preset, str(press), index])
		_send_button(MOUSE_BUTTON_LEFT, false, press)
		return
	var path: Array = block["path_px"]
	var duration_ms := int(float(block["duration_s"]) * 1000.0)
	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	var normal_shot := false
	var last := press
	var started := Time.get_ticks_msec()
	while Time.get_ticks_msec() - started < duration_ms:
		var seconds := float(Time.get_ticks_msec() - started) / 1000.0
		var target := press + Vector2(0.0, -_east_at(path, seconds))
		_move_pointer(target, last)
		last = target
		if not normal_shot and seconds >= float(block["normal_s"]):
			normal_shot = true
			await _shot_png("profile_vpi_drag_%s_normal" % preset, "profile_vpi_drag")
		await get_tree().process_frame
	_recording_frames = false
	var stats := frame_stats(_frame_ms)
	var updates := layer.ghost_updates() - ghost_before
	var previews := layer.tool().previews_sent() - sent_before
	var readout := layer.readout_text()
	_send_button(MOUSE_BUTTON_LEFT, false, last)
	var applied := func() -> bool: return panel.bands_serial() > serial and not layer.is_waiting_for_commit()
	var committed: bool = await _wait_until(applied, _DRAG_COMMIT_TIMEOUT_S)
	await _frames(20)
	await _shot_png("profile_vpi_drag_%s_after_commit" % preset, "profile_vpi_drag")
	var rate := float(updates) / float(block["duration_s"])
	var commit_ms := layer.last_commit_ms() if committed else -1.0
	var details := {
		"ghost_updates": updates, "ghost_updates_per_s": rate, "previews_sent": previews, "readout": readout,
		"tool_max_in_flight": layer.tool().max_in_flight(), "frames": stats["frames"], "frame_p50_ms": stats["p50_ms"],
		"frame_p95_ms": stats["p95_ms"], "commit_ms": commit_ms, "height_before": start_height,
		"height_after": layer.vpi_height(index), "refusal": layer.refusal_text(), "previews_refused_at_end": layer.ghost_refused(),
	}
	var passed := committed and rate >= _VPI_DRAG_MIN_RATE and commit_ms >= 0.0 and commit_ms < _VPI_COMMIT_LIMIT_MS \
		and layer.tool().max_in_flight() == 1
	_record_check("profile_vpi_drag", "profile_vpi_drag_%s_after_commit" % preset, passed, details)
	print("capture: profile_vpi_drag %s  %d ghost updates (%.1f/s)  %d previews  p50=%.2f p95=%.2f ms  commit %.1f ms  readout '%s'"
		% [preset, updates, rate, previews, stats["p50_ms"], stats["p95_ms"], commit_ms, readout])
	if not committed:
		_errors.append("profile_vpi_drag %s: the release made no commit" % preset)
		return
	serial = panel.bands_serial()
	await Session.undo()
	var undone := func() -> bool: return panel.bands_serial() > serial and layer.vpi_height(index) == start_height
	if not await _wait_until(undone, _DRAG_COMMIT_TIMEOUT_S):
		_errors.append("profile_vpi_drag %s: the undo did not bring VPI %d back" % [preset, index])


## T-175: the plan view (scenario `plan_view`). The view is switched to plan through the ribbon's command; a picture is taken at each
## view size, centred on the focus station, and checked: north up, labels drawn and none overlapping. Then the design is opened in the
## editor for a picture of T-174's handles in plan, and the view goes back to 3D, which keeps the selection and the profile's cursor.
const _EXAMPLE_PACK_PATH := "../backend/packages/design/src/coypu_design/rules/catalogue/example_heavy_rail.yaml"


func _capture_plan_view() -> void:
	var block: Dictionary = _scenario.plan_view
	_shell.set_chrome_visible(true)
	_shell.apply_preset(StringName(block["preset"]))
	var ribbon := _shell.ribbon()
	ribbon.set_active_tab(Ribbon.TAB_CONSTRUCT)
	var camera_manager: CameraManager = _main.camera_manager()
	ribbon.button(Ribbon.CMD_CAMERA_PLAN).set_pressed(true)
	await _frames(5)
	if camera_manager.mode() != CameraManager.Mode.PLAN:
		_errors.append("plan_view: the ribbon's plan command did not switch the view to plan")
		return
	var rig: PlanViewMode = _main.plan_view()
	var annotations: PlanAnnotations = _main.plan_annotations()
	if not await _wait_until(func() -> bool: return annotations.table() != null and not annotations.bands().is_empty(), _DRAG_COMMIT_TIMEOUT_S):
		_errors.append("plan_view: the overlay has no alignment or no bands")
		return
	var table := annotations.table()
	var station: float = block["focus_station_m"] if block["focus_station_m"] != null \
		else 0.5 * (table.station_start() + table.station_end())
	for metres: float in block["view_sizes_m"]:
		rig.set_view_size(metres)
		rig.focus_station(station)
		await _frames(_PLAN_SETTLE_FRAMES)
		await _plan_shot("plan_view_%dm" % int(metres), rig, annotations)
	var editor: AlignmentEditor = _main.alignment_editor()
	if (await _open_first_design(editor, "plan_view")).is_empty():
		return
	await _wait_until(func() -> bool: return annotations.alignment_id() == editor.design_id() and not annotations.bands().is_empty(), _DRAG_COMMIT_TIMEOUT_S)
	rig.set_view_size(float(block["edit_view_size_m"]))
	rig.focus_station(station)
	await _frames(_PLAN_SETTLE_FRAMES)
	var handles := editor.handles()
	var in_view := 0
	for index in handles.marker_count():
		if handles.in_view(index):
			in_view += 1
	await _plan_shot("plan_view_edit", rig, annotations, {"handles_in_view": in_view, "handles_camera_is_plan": handles.camera() == rig.camera()})
	var panel := _shell.profile_panel()
	_put_cursor_at(panel, station)
	await _frames(5)
	var selection := Session.selection().id()
	var cursor := panel.cursor_station()
	ribbon.button(Ribbon.CMD_CAMERA_ORBIT).set_pressed(true)
	await _frames(_PLAN_SETTLE_FRAMES)
	var kept := camera_manager.mode() == CameraManager.Mode.ORBIT and Session.selection().id() == selection and panel.cursor_station() == cursor
	await _shot_png("plan_view_back_to_3d", "plan_view")
	_record_check("plan_view", "plan_view_back_to_3d", kept, {"selection": selection, "cursor": cursor, "mode": camera_manager.mode()})
	if not kept:
		_errors.append("plan_view: going back to 3D lost the selection or the cursor")
	editor.leave()
	await _frames(10)


## T-190: the checks (scenario `checks`). See [method CaptureScenario._read_checks]. The full run is started by the shot itself, so
## each picture shows a finished result.
func _capture_checks() -> void:
	var block: Dictionary = _scenario.checks
	var checks := _shell.checks()
	checks.set_auto_run_delay(-1.0)
	var editor: AlignmentEditor = _main.alignment_editor()
	var design_id := await _open_first_design(editor, "checks")
	if design_id.is_empty():
		return
	# A saved project may hold packs of its own (the T-204 exit projects), so the picture without a pack is taken only when it holds none.
	var held_packs := checks.has_active_pack()
	var camera_manager: CameraManager = _main.camera_manager()
	for preset: String in block["presets"]:
		_shell.apply_preset(StringName(preset))
		_shell.ribbon().set_active_tab(Ribbon.TAB_REVIEW)
		Session.view().set_mode(ViewState.REALISTIC)
		camera_manager.set_mode(CameraManager.Mode.ORBIT)
		await checks.set_active_pack(ChecksSession.DEFAULT_MODE, "")
		if not held_packs:
			await checks.run_checks()
			await _wait_until(func() -> bool: return not checks.is_stale(), _DRAG_COMMIT_TIMEOUT_S)
			_shell.show_issue_list(true)
			await _frames(10)
			await _shot_png("checks_%s_no_pack" % preset, "checks")
			_record_check("checks", "checks_%s_no_pack" % preset, _shell.issue_list().no_pack_box().visible,
				{"example_packs": _shell.issue_list().example_buttons().size()})
		var text := FileAccess.get_file_as_string(ProjectSettings.globalize_path("res://").path_join(_EXAMPLE_PACK_PATH).simplify_path())
		text = text.replace("name: example heavy rail", "name: capture raised radius")
		for radius: String in ["radius.min: 250 m", "radius.min: 500 m", "radius.min: 1000 m"]:
			text = text.replace(radius, "radius.min: %d m" % int(round(float(block["radius_min_m"]))))
		var imported := await checks.import_pack(text, ChecksSession.DEFAULT_MODE)
		if imported == null or imported.type != "res":
			_errors.append("checks: the raised pack was refused: %s" % (str(imported.error) if imported != null else "no reply"))
			return
		var run := await checks.run_checks()
		if run == null or run.type != "res":
			_errors.append("checks: the run failed: %s" % (str(run.error) if run != null else "no reply"))
			return
		await _wait_until(func() -> bool: return not checks.is_stale(), _DRAG_COMMIT_TIMEOUT_S)
		var list := _shell.issue_list()
		_shell.show_issue_list(true)
		await _frames(5)
		var first := -1
		for index in list.shown().size():
			if String(list.shown()[index].get("check", "")) == "radius.min":
				first = index
				break
		if first < 0:
			_errors.append("checks: the run found no radius issue")
			return
		list.select_row(first)
		list.go_to_selected()
		var item := list.selected_issue()
		var target: Vector3 = (_main.checked_table(design_id) as AlignmentTable).position_at(0.5 * (float(item["s_from"]) + float(item["s_to"])))
		await _wait_until(func() -> bool: return camera_manager.focus_point().distance_to(target) < 1.0, _DRAG_STILL_TIMEOUT_S)
		await _frames(20)
		var overlay: IssueOverlay = _main.issue_overlay()
		var details := {"issues": checks.issues().size(), "open": checks.open_counts(), "header": list.header_text(),
			"overlay_items": overlay.drawn_items().size(), "band_spans": _main.limit_bands().drawn_spans().size()}
		await _shot_png("checks_%s_list_3d" % preset, "checks")
		_record_check("checks", "checks_%s_list_3d" % preset, overlay.drawn_items().size() > 0 and not checks.is_stale(), details)
		camera_manager.set_mode(CameraManager.Mode.PLAN)
		list.go_to_selected()
		await _frames(_PLAN_SETTLE_FRAMES)
		await _shot_png("checks_%s_plan" % preset, "checks")
		_record_check("checks", "checks_%s_plan" % preset, overlay.drawn_items().size() > 0, {"overlay_items": overlay.drawn_items().size()})
		camera_manager.set_mode(CameraManager.Mode.ORBIT)
		Session.view().set_mode(ViewState.CHECKS)
		await _frames(20)
		await _shot_png("checks_%s_view_mode" % preset, "checks")
		var markers := overlay.drawn_items().filter(func(drawn: Dictionary) -> bool: return drawn["kind"] == "marker").size()
		_record_check("checks", "checks_%s_view_mode" % preset, markers == overlay.drawn_items().size() and markers > 0, {"markers": markers})
		Session.view().set_mode(ViewState.REALISTIC)
		print("capture: checks %s %s" % [preset, JSON.stringify(details)])
	_shell.show_issue_list(false)
	editor.leave()
	await _frames(10)


## Coroutine. A plan picture and its check: north is up, the overlay drew labels, and no two of them overlap.
func _plan_shot(name: String, rig: PlanViewMode, annotations: PlanAnnotations, extra: Dictionary = {}) -> void:
	await _shot_png(name, "plan_view")
	var north := PlanAnnotations.north_on_screen(rig.camera())
	var rects := annotations.drawn_label_rects()
	var overlaps := 0
	for i in rects.size():
		for j in range(i + 1, rects.size()):
			if rects[i].intersects(rects[j]):
				overlaps += 1
	var details := extra.duplicate()
	details.merge({"view_size_m": rig.view_size(), "metres_per_px": rig.metres_per_pixel(), "north_on_screen": str(north),
		"labels": Array(annotations.drawn_label_texts()), "overlaps": overlaps})
	var passed := north.distance_to(Vector2(0.0, -1.0)) < 1e-3 and not rects.is_empty() and overlaps == 0
	if extra.has("handles_in_view"):
		passed = passed and int(extra["handles_in_view"]) > 0 and bool(extra["handles_camera_is_plan"])
	_record_check("plan_view", name, passed, details)
	print("capture: plan_view %s  %.0f m across, %.2f m/px, north %s, %d labels, %d overlaps %s" % [name, rig.view_size(),
		rig.metres_per_pixel(), str(north), rects.size(), overlaps, JSON.stringify(extra)])


## Coroutine. Waits until `camera` has stood still, within a millimetre and a microradian, for [constant _DRAG_STILL_FRAMES] frames in a
## row; false when it has not within [constant _DRAG_STILL_TIMEOUT_S].
func _await_still_camera(camera: Camera3D) -> bool:
	var deadline := Time.get_ticks_msec() + int(_DRAG_STILL_TIMEOUT_S * 1000.0)
	var last := camera.global_transform
	var still := 0
	while Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
		var now := camera.global_transform
		var turned := (now.basis.x - last.basis.x).length() + (now.basis.z - last.basis.z).length()
		still = still + 1 if now.origin.distance_to(last.origin) < 1e-3 and turned < 1e-6 else 0
		last = now
		if still >= _DRAG_STILL_FRAMES:
			return true
	return false


## The east offset in metres of the scripted path at `seconds`: linear between the [time, east] waypoints, held at the ends.
static func _east_at(path: Array, seconds: float) -> float:
	var previous: Array = path[0]
	for point: Array in path:
		if seconds <= float(point[0]):
			var span := float(point[0]) - float(previous[0])
			if span <= 0.0:
				return float(point[1])
			return lerpf(float(previous[1]), float(point[1]), (seconds - float(previous[0])) / span)
		previous = point
	return float(previous[1])


func _move_pointer(at: Vector2, from: Vector2) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	motion.relative = at - from
	motion.button_mask = MOUSE_BUTTON_MASK_LEFT
	Input.parse_input_event(motion)


## Coroutine. Saves the viewport as `name`.png in the output folder and records the saving as a check named `check`.
func _shot_png(name: String, check: String = "alignment_drag") -> void:
	await RenderingServer.frame_post_draw
	var image := get_viewport().get_texture().get_image()
	var file := "%s.png" % name
	var saved: int = ERR_CANT_CREATE if image == null else image.save_png(_out_dir.path_join(file))
	if saved != OK:
		_errors.append("%s: could not save %s (%s)" % [name, file, error_string(saved)])
	_manifest_shots.append({"name": name, "file": file, "camera": "wayside", "ui": "visible", "source_boundaries": false, "attribution": ""})
	var lit := lit_share(_view_of(image))
	_record_check(check, name, saved == OK and lit >= LIT_SHARE, {"file": file, "lit": snappedf(lit, 0.001)})


## The 3D view's part of a picture of the window, or the whole picture while another page is in its place.
func _view_of(image: Image) -> Image:
	var container := _main.world_viewport().get_parent() as Control if _main != null else null
	if image == null or container == null or not container.is_visible_in_tree():
		return image
	var view := Rect2i(container.get_global_rect()).intersection(Rect2i(Vector2i.ZERO, image.get_size()))
	return image.get_region(view) if view.has_area() else image


## The share of a picture's pixels that are not black, 0 to 1 (T-325). A picture under [constant LIT_SHARE] shows nothing: it fails.
static func lit_share(image: Image) -> float:
	if image == null or image.is_empty():
		return 0.0
	var small := image.duplicate() as Image
	if small.is_compressed():
		small.decompress()
	small.convert(Image.FORMAT_RGB8)
	small.resize(64, 64, Image.INTERPOLATE_NEAREST)
	var bytes := small.get_data()
	var lit := 0
	for at in range(0, bytes.size(), 3):
		if maxi(bytes[at], maxi(bytes[at + 1], bytes[at + 2])) > 12:
			lit += 1
	return lit / (64.0 * 64.0)


## T-274: the right-click ring (see [method CaptureScenario._read_radial_menu]), opened by the pointer through the app's own input: on the
## design's track, its Add ring, on a signal placed from it, on the ground beside, and on an imported track, whose cross-section item says
## why it cannot be chosen.
func _capture_radial_menu() -> void:
	var block: Dictionary = _scenario.radial_menu
	var design_id := await _derive_first_import(_main.alignment_editor())
	if design_id.is_empty():
		_errors.append("radial_menu: no imported alignment could be derived into a design")
		return
	var table: AlignmentTable = await Session.fetch_alignment_table(design_id)
	var station := table.station_start() + float(block["station_m"])
	_shell.set_chrome_visible(true)
	await _main.library_editor().refresh()
	var presets: Array = block["presets"]
	for preset: String in presets:
		_shell.apply_preset(StringName(preset))
		var signal_id := await _radial_shots(preset, table, station, float(block["distance_m"]))
		if not signal_id.is_empty():
			await Backend.request("object.delete", {"ids": [signal_id]})
		await _frames(10)
	# The tool that keeps the right click for itself.
	_main.measure_editor().start()
	await _right_click(_view_point(_main.view_camera(), table.position_at(station)))
	_record_check("radial_menu_tool_keeps_click", "radial_menu_ground_%s" % presets[-1], not _main.radial_menu().menu().is_open(), {})
	_main.measure_editor().end_tool()


## Coroutine. The pictures of one preset; returns the id of the signal placed for them.
func _radial_shots(preset: String, table: AlignmentTable, station: float, distance: float) -> String:
	var menu: RadialMenu = _main.radial_menu().menu()
	var at := table.position_at(station)
	var camera := await _radial_view(at, distance)
	if camera == null:
		return ""
	await _right_click(_view_point(camera, at))
	await _hover_item(menu, "cross_section_here")
	_record_check("radial_menu_track", "radial_menu_track_%s" % preset, menu.is_open() and menu.context().kind == RadialContext.TRACK
		and absf(menu.context().station - station) < 1.0, {"hub": menu.hub_text(), "items": menu.items().size(), "scale": menu.ring_scale()})
	await _shot_png("radial_menu_track_%s" % preset, "radial_menu")
	menu.choose(menu.index_of("add"))
	await _hover_item(menu, "add_signal")
	await _shot_png("radial_menu_add_%s" % preset, "radial_menu")
	Session.selection().clear()
	menu.choose(menu.index_of("add_signal"))
	if menu.is_open():
		await _wait_s(1.5)  # the thumbnails render the first time the ring asks for them
		menu.back()
		menu.choose(menu.index_of("add_signal"))
		await _hover_item(menu, String(menu.items()[0]["id"]))
		await _shot_png("radial_menu_signals_%s" % preset, "radial_menu")
		menu.choose(0)
	await _wait_until(func() -> bool: return Session.selection().kind() == SelectionState.KIND_OBJECT, 10.0)
	var signal_id := Session.selection().id()
	var layer: ObjectLayer = _main.library_editor().layer()
	await _wait_until(func() -> bool: return layer.centre_of(signal_id) != null and layer.size_of(signal_id) > 0.0, 10.0)
	var centre: Variant = layer.centre_of(signal_id)
	if not centre is PackedFloat64Array:
		_errors.append("radial_menu: the signal placed from the ring is not drawn")
		return ""
	camera = await _radial_view(Origin.vector_of(centre), distance * 0.4)
	await _right_click(_view_point(camera, Origin.vector_of(centre)))
	await _hover_item(menu, "delete_object")
	_record_check("radial_menu_object", "radial_menu_object_%s" % preset, menu.is_open() and menu.context().kind == RadialContext.OBJECT,
		{"hub": menu.hub_text()})
	await _shot_png("radial_menu_object_%s" % preset, "radial_menu")
	menu.close()
	camera = await _radial_view(at, distance)
	var ahead := table.position_at(station + 1.0) - at
	await _right_click(_view_point(camera, at + Vector3(ahead.z, 0.0, -ahead.x).normalized() * 11.0))
	await _hover_item(menu, "measure_from_here")
	_record_check("radial_menu_ground", "radial_menu_ground_%s" % preset, menu.is_open() and menu.context().on_ground(), {"hub": menu.hub_text()})
	await _shot_png("radial_menu_ground_%s" % preset, "radial_menu")
	menu.close()
	# Near the view's corner, on an item that cannot be chosen.
	var corner := _shell.view_rect().end - Vector2(30.0, 30.0)
	await _right_click(corner)
	menu.choose(menu.index_of("view"))
	await _hover_item(menu, "hide_layer")
	await _shot_png("radial_menu_corner_%s" % preset, "radial_menu")
	menu.close()
	return signal_id


func _radial_view(at: Vector3, distance: float) -> Camera3D:
	var manager: CameraManager = _main.camera_manager()
	manager.fly_to(_f64(at))
	(manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera).set_view(_DRAG_VIEW_YAW, 0.5, distance)
	var camera := manager.active_camera()
	if not await _await_still_camera(camera):
		_errors.append("radial_menu: the camera did not come to rest")
		return null
	await _wait_settled("radial_menu")
	return camera


func _right_click(at: Vector2) -> void:
	_move_pointer_free(at, at)
	for pressed: bool in [true, false]:
		var button := InputEventMouseButton.new()
		button.button_index = MOUSE_BUTTON_RIGHT
		button.pressed = pressed
		button.position = at
		button.global_position = at
		Input.parse_input_event(button)
		await get_tree().process_frame
	await _wait_s(0.3)


## Coroutine. Points at the item `id` of the ring shown, and lets the ring come to rest.
func _hover_item(menu: RadialMenu, id: String) -> void:
	var index := menu.index_of(id)
	if index < 0:
		_errors.append("radial_menu: the ring has no item '%s'" % id)
		return
	var at := RadialLayout.button_centre(index, menu.items().size(), menu.centre(), menu.ring_scale())
	_move_pointer_free(at, menu.centre())
	await _wait_s(0.3)


## T-193: the library and placement pictures (see [method CaptureScenario._read_library_placement]). The tools are driven by pointer and
## key events through the app's own input, on the sharpest curve of a design derived from the first import.
func _capture_library_placement() -> void:
	var block: Dictionary = _scenario.library_placement
	var library: LibraryEditor = _main.library_editor()
	var design_id := await _derive_first_import(_main.alignment_editor())
	if design_id.is_empty():
		_errors.append("library_placement: no imported alignment could be derived into a design")
		return
	Session.selection().clear()
	_shell.set_chrome_visible(true)
	var table := await Backend.request("alignment.frame_table", {"alignment_id": design_id, "spacing_m": 5.0})
	var stations: PackedFloat32Array = table.blobs.get("station", PackedFloat32Array())
	var positions: PackedVector3Array = table.blobs.get("position", PackedVector3Array())
	var curvature: PackedFloat32Array = table.blobs.get("curvature", PackedFloat32Array())
	if positions.size() < 3:
		_errors.append("library_placement: the design has no frame table")
		return
	var curve := 0
	for row in curvature.size():
		if absf(curvature[row]) > absf(curvature[curve]):
			curve = row
	var presets: Array = block["presets"]
	_shell.apply_preset(StringName(String(presets[0])))
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	await library.refresh()
	library.show_panel(true)
	library.choose(_entry_sha(library, "catenary_mast_assembly"))
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.fly_to(_f64(positions[curve]))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(_DRAG_VIEW_YAW, 0.6, 35.0)
	var camera := camera_manager.active_camera()
	if not await _await_still_camera(camera):
		_errors.append("library_placement: the camera did not come to rest")
		return
	library.set_pick_height(positions[curve].y)
	await _frames(30)
	await _shot_png("library_panel_%s" % presets[0], "library_placement")
	# The Place tool's ghost: a signal post 4 m left of the curve.
	library.choose(_entry_sha(library, "signal_post"))
	library.start_tool(LibraryEditor.PLACE)
	var hover := _beside(positions, curve, 4.0)
	var frames_before := library.place_tool().ghost_updates()
	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	var started := Time.get_ticks_msec()
	var last := _view_point(camera, hover)
	var step := 0
	while Time.get_ticks_msec() - started < 2000:
		# A new pointer position every frame: 6 rows (30 m) along the curve in the 2 s.
		var along := float(curve - 3) + 6.0 * float(Time.get_ticks_msec() - started) / 2000.0
		var at := _view_point(camera, _beside_at(positions, along, 4.0))
		_move_pointer_free(at, last)
		last = at
		step += 1
		await get_tree().process_frame
	_recording_frames = false
	var hover_stats := frame_stats(_frame_ms)
	var rate := float(library.place_tool().ghost_updates() - frames_before) / 2.0
	_move_pointer_free(_view_point(camera, hover), last)
	await _frames(20)
	await _shot_png("library_place_ghost", "library_placement")
	_record_check("library_ghost_rate", "library_place_ghost", rate >= 30.0,
		{"ghost_updates_per_s": rate, "frame_p50_ms": hover_stats["p50_ms"], "frame_p95_ms": hover_stats["p95_ms"],
		"max_in_flight": library.place_tool().loop().max_in_flight(), "pointer_moves": step})
	_send_key(KEY_ESCAPE)
	await _frames(2)
	# The Array tool's ghost along the curve.
	library.choose(_entry_sha(library, "catenary_mast_assembly"))
	library.start_tool(LibraryEditor.ARRAY)
	rig.set_view(_DRAG_VIEW_YAW, 0.7, 170.0)
	if not await _await_still_camera(camera):
		_errors.append("library_placement: the camera did not come to rest")
		return
	var half := float(block["array_half_length_m"])
	var offset := float(block["offset_m"])
	var first := _row_near(stations, stations[curve] - half)
	var end := _row_near(stations, stations[curve] + half)
	for row: int in [first, end]:
		var point := _view_point(camera, _beside(positions, row, offset))
		_move_pointer_free(point, last)
		last = point
		await _wait_s(0.4)
		_send_button(MOUSE_BUTTON_LEFT, true, point)
		_send_button(MOUSE_BUTTON_LEFT, false, point)
		await _frames(2)
	var side := _view_point(camera, _beside(positions, curve, offset))
	_move_pointer_free(side, last)
	last = side
	library.card().spacing_submitted.emit(String(block["spacing"]))
	await _wait_s(1.0)
	await _shot_png("library_array_ghost", "library_placement")
	var revision := library.layer().revision()
	var commit_before := library.last_commit_ms()
	_send_key(KEY_ENTER)
	var deadline := Time.get_ticks_msec() + 10000
	while library.layer().revision() <= revision and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	await _frames(30)
	await _shot_png("library_masts_placed", "library_placement")
	_record_check("library_array_commit", "library_masts_placed", library.last_commit_ms() != commit_before,
		{"commit_ms": library.last_commit_ms(), "objects": library.layer().object_ids().size(), "draws": library.layer().draw_count()})
	# A PI drag: the nearest PI moved 2 m, and the masts follow.
	var masts_before := {}
	for object_id: String in library.layer().object_ids():
		masts_before[object_id] = library.layer().rows_of(object_id)
	var design := await Backend.request("design.get", {"design_id": design_id})
	var pis: Array = design.result.get("pis", [])
	var plan := Origin.plan_of(positions[curve].x, positions[curve].z)
	var order: Array = range(1, pis.size() - 1)
	order.sort_custom(func(i: int, j: int) -> bool:
		return Vector2(float(pis[i]["e"]) - plan[0], float(pis[i]["n"]) - plan[1]).length() \
			< Vector2(float(pis[j]["e"]) - plan[0], float(pis[j]["n"]) - plan[1]).length())
	revision = library.layer().revision()
	var moved := false
	for index: int in order.slice(0, 4):
		for shift: Vector2 in [Vector2(-2.0, 0.0), Vector2(2.0, 0.0), Vector2(0.0, -2.0), Vector2(0.0, 2.0)]:
			var edit := {"kind": "move_pi", "index": index, "e": float(pis[index]["e"]) + shift.x, "n": float(pis[index]["n"]) + shift.y}
			var reply := await Backend.request("design.edit", {"design_id": design_id, "edit": edit, "keep_chainage": true})
			if reply.type == "res":
				moved = true
				break
		if moved:
			break
	deadline = Time.get_ticks_msec() + 10000
	while library.layer().revision() <= revision and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	await _frames(30)
	var followed := 0
	for object_id: String in masts_before:
		if library.layer().object_ids().has(object_id) and library.layer().rows_of(object_id) != masts_before[object_id]:
			followed += 1
	await _shot_png("library_masts_followed", "library_placement")
	_record_check("library_follow", "library_masts_followed", moved and followed > 0, {"followed": followed})
	# The gizmo of one mast, and its Inspector section.
	var chosen_mast := ""
	for object_id: String in library.layer().object_ids():
		if library.layer().object(object_id).get("generator") != null:
			chosen_mast = object_id
			break
	var mast_base: Transform3D = library.layer().transforms_of(chosen_mast)[0]
	camera_manager.fly_to(_f64(mast_base.origin))
	rig.set_view(_DRAG_VIEW_YAW, 0.6, 45.0)
	await _await_still_camera(camera)
	Session.selection().select(SelectionState.KIND_OBJECT, chosen_mast)
	await _frames(30)
	await _shot_png("library_gizmo", "library_placement")
	_record_check("library_gizmo", "library_gizmo", library.gizmo().visible and library.section() != null,
		{"handles": library.gizmo().handle_names().size()})
	Session.selection().clear()
	# The imported model, before the trees: the pointer picks a placed object first, and a tree under the curve's view would take the hit.
	if not String(block["model"]).is_empty():
		await _capture_model_import(library, String(block["model"]), positions, curve)
	# The trees: scattered beside the curve, and the frame cost of drawing them.
	var trees := int(block["trees"])
	if trees > 0:
		library.choose(_entry_sha(library, "tree_simple"))
		library.start_tool(LibraryEditor.SCATTER)
		var centre := _beside(positions, curve, -160.0)
		var size := 400.0
		var scatter := library.scatter_tool()
		for corner: Vector2 in [Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1), Vector2(-1, 1)]:
			var at := Origin.plan_of(centre.x + corner.x * size * 0.5, centre.z + corner.y * size * 0.5)
			scatter.add_corner(at[0], at[1])
		_send_key(KEY_ENTER)
		scatter.set_min_distance(2.0)
		scatter.set_density(float(trees) / (size * size / 10000.0))
		await _wait_s(3.0)
		revision = library.layer().revision()
		_send_key(KEY_ENTER)
		deadline = Time.get_ticks_msec() + 20000
		while library.layer().revision() <= revision and Time.get_ticks_msec() < deadline:
			await get_tree().process_frame
		rig.set_view(_DRAG_VIEW_YAW, 0.9, 700.0)
		await _await_still_camera(camera)
		await _frames(30)
		var shown := await _frame_stats_for(120)
		library.layer().visible = false
		var hidden := await _frame_stats_for(120)
		library.layer().visible = true
		await _frames(10)
		await _shot_png("library_trees", "library_placement")
		var cost := float(shown["p95_ms"]) - float(hidden["p95_ms"])
		_record_check("library_tree_cost", "library_trees", cost <= 4.0,
			{"trees": library.layer().object_ids().size(), "draws": library.layer().draw_count(), "shown_p50_ms": shown["p50_ms"],
			"shown_p95_ms": shown["p95_ms"], "hidden_p50_ms": hidden["p50_ms"], "hidden_p95_ms": hidden["p95_ms"], "cost_p95_ms": cost})
	# The library panel in the other presets: a pop-over under the ribbon in Sandbox.
	for preset: Variant in presets.slice(1):
		_shell.apply_preset(StringName(String(preset)))
		_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
		library.show_panel(true)
		await _frames(30)
		await _shot_png("library_panel_%s" % preset, "library_placement")


## T-194: the assembly editor in each preset (see [method CaptureScenario._read_assembly_editor]). The library with New assembly… and
## Edit assembly…; the editor opened by New assembly… and the starter's parts brought in by drops at the preview's pixels 0.3 m beside
## their points; the last drag before it lands, its candidate highlighted; the cantilever chosen and turned 15°, highlighted with its
## grid; the frame times while the preview orbits; and a refused expression marked at its line in the Text tab.
func _capture_assembly_editor() -> void:
	var block: Dictionary = _scenario.assembly_editor
	var library: LibraryEditor = _main.library_editor()
	Session.selection().clear()
	_shell.set_chrome_visible(true)
	for preset: Variant in block["presets"]:
		var tag := String(preset)
		_shell.apply_preset(StringName(tag))
		_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
		await library.refresh()
		library.show_panel(true)
		library.choose(_entry_sha(library, "catenary_mast_assembly"))
		await _frames(30)
		await _shot_png("assembly_library_%s" % tag, "assembly_editor")
		var panel := library.panel()
		_record_check("assembly_library_buttons", "assembly_library_%s" % tag,
			panel.new_assembly_button().is_visible_in_tree() and not panel.edit_assembly_button().disabled,
			{"new_rect": var_to_str(panel.new_assembly_button().get_global_rect()), "edit_rect": var_to_str(panel.edit_assembly_button().get_global_rect())})
		var editor := await library.open_assembly_editor("")
		var drops: Array = []
		var dropped := true
		for step: Array in [["foundation_block", ""], ["catenary_mast_h", "foundation_block.top"], ["cantilever_simple", "catenary_mast_h.bracket"],
				["insulator_simple", "cantilever_simple.a"]]:
			dropped = await _assembly_drop(editor, library, String(step[0]), String(step[1])) and dropped
			drops.append(editor.last_drop_ms())
		# The last drag, before it lands: the points marked and the candidate highlighted.
		var at := _assembly_pointer(editor, "cantilever_simple.b")
		var hover := editor.hover_at(_entry_sha(library, "insulator_simple"), at)
		await _frames(20)
		await _shot_png("assembly_editor_drag_%s" % tag, "assembly_editor")
		_record_check("assembly_drag", "assembly_editor_drag_%s" % tag, String(hover.get("name", "")) == "cantilever_simple.b",
			{"candidate": str(hover)})
		dropped = await editor.drop_at(_entry_sha(library, "insulator_simple"), at) and dropped
		drops.append(editor.last_drop_ms())
		editor.select_part("cantilever_simple")
		await editor.rotate_selected(1)
		await _frames(30)
		await _shot_png("assembly_editor_%s" % tag, "assembly_editor")
		var slowest := 0.0
		for milliseconds: float in drops:
			slowest = maxf(slowest, milliseconds)
		_record_check("assembly_drops", "assembly_editor_%s" % tag, dropped and editor.parts().size() == 5 and slowest <= 100.0,
			{"drops_ms": drops, "parts": editor.parts().size(), "rotation_deg": editor.part("cantilever_simple").get("rotation_deg", 0.0)})
		_frame_ms.clear()
		_last_frame_usec = 0
		_recording_frames = true
		var started := Time.get_ticks_msec()
		while Time.get_ticks_msec() - started < int(float(block["orbit_s"]) * 1000.0):
			editor.orbit(0.02, 0.0)
			await get_tree().process_frame
		_recording_frames = false
		var stats := frame_stats(_frame_ms)
		_record_check("assembly_orbit", "assembly_editor_%s" % tag, float(stats["p95_ms"]) <= _OVER_60HZ_MS, stats)
		# A refused expression: the text and the field keep their values, the sentence shows, the line is marked in the Text tab.
		editor.select_part("catenary_mast_h")
		var before := editor.text()
		var taken := await editor.set_parameter("catenary_mast_h", "height", "mast_height +")
		editor.tabs().current_tab = 1
		await _frames(30)
		await _shot_png("assembly_editor_refusal_%s" % tag, "assembly_editor")
		_record_check("assembly_refusal", "assembly_editor_refusal_%s" % tag,
			not taken and editor.text() == before and editor.text_view().marked_line() >= 0 and not editor.status_text().is_empty(),
			{"status": editor.status_text(), "line": editor.text_view().marked_line() + 1})
		editor.tabs().current_tab = 0
		editor.hide()
		library.show_panel(false)
		await _frames(5)


## The preview's pixel 0.3 m beside the attach point `point` across the view, or its centre for "".
static func _assembly_pointer(editor: AssemblyEditor, point: String) -> Vector2:
	var camera := editor.preview_camera()
	var target: Variant = editor.snap().position_of(point) if not point.is_empty() else null
	if target == null:
		return Vector2(editor.preview_viewport().size) * 0.5
	return camera.unproject_position((target as Vector3) + camera.global_basis.x * 0.3)


func _assembly_drop(editor: AssemblyEditor, library: LibraryEditor, entry_name: String, point: String) -> bool:
	var taken := await editor.drop_at(_entry_sha(library, entry_name), _assembly_pointer(editor, point))
	if not taken:
		_errors.append("assembly_editor: %s did not attach to %s: %s" % [entry_name, point, editor.status_text()])
	await _frames(5)
	return taken


## T-193 Part B: the Import model dialog with the scenario's synthetic `model` (repository-relative): its fields, the backend's refusal of
## an empty licence beside the licence field, then the import with a licence, the new item chosen in the library, and the item placed
## on the curve's centre line at its height, clear of the scattered trees beside it.
func _capture_model_import(library: LibraryEditor, model: String, positions: PackedVector3Array, curve: int) -> void:
	var camera_manager: CameraManager = _main.camera_manager()
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var camera := camera_manager.active_camera()
	camera_manager.fly_to(_f64(positions[curve]))
	rig.set_view(_DRAG_VIEW_YAW, 0.6, 20.0)
	if not await _await_still_camera(camera):
		_errors.append("library_placement: the camera did not come to rest")
		return
	library.set_pick_height(positions[curve].y)
	library.on_command(Ribbon.CMD_IMPORT_MODEL)
	var dialog := library.import_dialog()
	dialog.set_file(_repository_root().path_join(model).simplify_path())
	dialog.attribution_field().text = "COYPU Builder synthetic test model"
	await _frames(20)
	await _shot_png("library_import_dialog", "library_placement")
	var refused := not await dialog.submit()
	await _frames(20)
	await _shot_png("library_import_refused", "library_placement")
	_record_check("library_import_refused", "library_import_refused", refused and dialog.flagged_field() == dialog.licence_field(),
		{"message": dialog.error_text()})
	dialog.licence_field().text = "CC0-1.0"
	dialog.licence_field().text_changed.emit(dialog.licence_field().text)
	var entries_before := library.catalogue().entries().size()
	var imported := await dialog.submit()
	var deadline := Time.get_ticks_msec() + 10000
	while library.catalogue().entries().size() <= entries_before and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	await _frames(30)
	var item := library.catalogue().entry(library.chosen())
	await _shot_png("library_imported", "library_placement")
	_record_check("library_imported", "library_imported",
		imported and library.catalogue().entries().size() == entries_before + 1 and library.panel().chosen() == library.chosen(),
		{"item": item.get("name", ""), "licence": item.get("licence", ""), "error": dialog.error_text()})
	if not imported:
		return
	library.set_snap_track(false)
	library.start_tool(LibraryEditor.PLACE)
	library.place_tool().set_height_ref("absolute")
	var at := _view_point(camera, positions[curve])
	_move_pointer_free(at, at + Vector2(40.0, 0.0))
	await _wait_s(0.5)
	var revision := library.layer().revision()
	var objects_before := library.layer().object_ids()
	_send_button(MOUSE_BUTTON_LEFT, true, at)
	_send_button(MOUSE_BUTTON_LEFT, false, at)
	deadline = Time.get_ticks_msec() + 10000
	while library.layer().revision() <= revision and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	_send_key(KEY_ESCAPE)
	library.set_snap_track(true)
	await _frames(30)
	var placed: Array = library.layer().object_ids().filter(func(object_id: String) -> bool: return not objects_before.has(object_id))
	await _shot_png("library_imported_placed", "library_placement")
	var drawn: Array = []
	for object_id: Variant in placed:
		for transform: Transform3D in library.layer().transforms_of(String(object_id)):
			drawn.append({"at": var_to_str(transform.origin), "screen": var_to_str(camera.unproject_position(Origin.local(transform.origin.x, transform.origin.y, transform.origin.z)))})
	_record_check("library_imported_placed", "library_imported_placed",
		placed.size() == 1 and String(library.layer().object(String(placed[0])).get("ref", "")) == library.chosen(),
		{"placed": placed.size(), "drawn": drawn, "curve": var_to_str(positions[curve])})


## T-198: the systems by rule pictures (see [method CaptureScenario._read_systems]). The example heavy-rail pack is made active; a catenary
## range is picked with two clicks either side of the sharpest curve through the app's own input, its ghost shot while the end follows the
## pointer, then committed; a platform on that curve, with cant, is drawn swept; a mast's Inspector shows the flag of a pack lacking the
## stagger; and the ribbon's Systems group is shot in each preset.
## T-261: the catalogue pack's pictures (see [method CaptureScenario._read_packs]). Import pack… is opened from the Model tab's command
## on the repository's synthetic pack, its summary is shot, and the pack is imported with its rule packs active. Its posts rule then
## runs over the start of a design derived from the first import, and the first kilometre and hectometre posts are shot close up without the
## panels, their boards in the sign materials with their station written on them (T-264).
func _capture_packs() -> void:
	var block: Dictionary = _scenario.packs
	var library: LibraryEditor = _main.library_editor()
	var design_id := await _open_first_design(_main.alignment_editor(), "packs")
	if design_id.is_empty():
		return
	Session.selection().clear()
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	library.on_command(Ribbon.CMD_IMPORT_PACK)
	var dialog := library.pack_dialog()
	await dialog.inspect(_repository_root().path_join(String(block["pack"])).simplify_path())
	dialog.activate_box().button_pressed = true
	await _frames(20)
	await _shot_png("tutorial_33_pack_summary", "packs")
	var summary := dialog.summary_label().text
	_record_check("packs_summary", "tutorial_33_pack_summary", not summary.is_empty() and not dialog.error_label().visible,
		{"summary": summary, "error": dialog.error_label().text})
	var reply := [{}]
	var on_imported := func(result: Dictionary) -> void: reply[0] = result
	dialog.imported.connect(on_imported)
	await dialog.import_pack()
	dialog.imported.disconnect(on_imported)
	if (reply[0] as Dictionary).is_empty():
		_errors.append("packs: the pack was not imported: %s" % dialog.error_label().text)
		dialog.hide()
		return
	var table := await Backend.request("alignment.frame_table", {"alignment_id": design_id, "spacing_m": 5.0})
	var stations: PackedFloat32Array = table.blobs.get("station", PackedFloat32Array())
	var positions: PackedVector3Array = table.blobs.get("position", PackedVector3Array())
	if positions.size() < 3:
		_errors.append("packs: the design has no frame table")
		return
	var s_from := float(stations[0])
	var s_to := minf(float(stations[stations.size() - 1]), s_from + float(block["posts_length_m"]))
	var spec := {"kind": "rule", "rule": "pack_posts", "inputs": {"tracks": [{"design": design_id, "s_from": s_from, "s_to": s_to}], "side": 1}}
	var made := await Backend.request("generator.create", {"kind": "rule", "ref": "", "spec": spec, "name": "Posts"})
	if made == null or made.type != "res":
		_errors.append("packs: the posts rule could not be placed: %s" % (str(made.error) if made != null else "no reply"))
		return
	await _wait_until(func() -> bool: return library.layer().text_count() > 0, 20.0)
	var kilometre := floorf(s_from / 1000.0) * 1000.0 + 1000.0  # past the start, so its board reads more than 0
	var hectometre := kilometre + 100.0 if kilometre + 100.0 <= s_to else ceilf(s_from / 100.0) * 100.0
	var camera_manager: CameraManager = _main.camera_manager()
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var camera := camera_manager.active_camera()
	_shell.set_chrome_visible(false)  # the posts take the whole window
	for shot: Array in [["tutorial_33_post_kilometre", kilometre], ["tutorial_33_post_hectometre", hectometre]]:
		var row := _row_near(stations, float(shot[1]))
		var tangent := (positions[mini(row + 1, positions.size() - 1)] - positions[maxi(row - 1, 0)]).normalized()
		var left := Vector3(tangent.z, 0.0, -tangent.x)
		var board := _beside(positions, row, 2.5) + Vector3.UP * 1.8
		var forward := (tangent + left * 0.3 + Vector3.DOWN * 0.12).normalized()
		camera_manager.fly_to(_f64(board))
		rig.set_view(0.0, 0.1, float(block["post_view_m"]))
		rig.look_from(_f64(board - forward * float(block["post_view_m"])), forward)
		if not await _await_still_camera(camera):
			_errors.append("packs: the camera did not come to rest")
			return
		await _frames(30)
		await _shot_png(String(shot[0]), "packs")
	_shell.set_chrome_visible(true)
	_record_check("packs_posts", "tutorial_33_post_kilometre", library.layer().text_count() > 0,
		{"texts": library.layer().text_count(), "kilometre": kilometre, "hectometre": hectometre})


## T-278: the materials' pictures (see [method CaptureScenario._read_materials]), from the camera of the last shot. The bundled pack is
## imported; the library's Materials page is shot with one of its materials chosen, then the import dialog with an image of the pack on
## its preview, and last the 3D view with the pack's materials in place of the surfaces the block names.
func _capture_materials() -> void:
	var block: Dictionary = _scenario.materials
	var library: LibraryEditor = _main.library_editor()
	var bundled := await Backend.request("catalogue.bundled_packs", {})
	var folder := ""
	for pack: Dictionary in bundled.result.get("packs", []):
		if String(pack.get("name", "")) == String(block["pack"]):
			folder = String(pack["path"])
	var reply := await Backend.request("catalogue.import_pack", {"path": folder})
	if reply.type != "res":
		_errors.append("materials: the pack was not imported: %s" % str(reply.error))
		return
	await library.materials().refresh()
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	library.show_panel(true)
	library.pages().show_page(LibraryPages.MATERIALS)
	var by_name := {}
	for item: Dictionary in library.materials().definitions():
		by_name[String(item["name"])] = String(item["sha256"])
	for surface: String in block["use"]:
		library.materials_page().choose(String(by_name.get(block["use"][surface], "")))
		var used := await library.materials_page().use_for(surface, true)
		if used == null or used.type != "res":
			_errors.append("materials: %s could not be used for %s: %s" % [block["use"][surface], surface, library.materials_page().message_text()])
	await _frames(90)
	var page := library.materials_page()
	await _shot_png("%s_page" % block["name"], "materials")
	_record_check("materials_page", "%s_page" % block["name"], page.grid().get_child_count() == by_name.size()
		and page.get_combined_minimum_size().x <= 310.0, {"tiles": page.grid().get_child_count(), "min_width": page.get_combined_minimum_size().x,
		"shared": library.materials().material_count(), "texture_bytes": library.materials().store().used_bytes()})
	var dialog := library.material_dialog()
	await dialog.open_import(folder.path_join("materials/images").path_join(String(block["image"])))
	dialog.mapping_option().select(1)
	dialog.mapping_option().item_selected.emit(1)
	dialog.licence_field().text = "CC0-1.0"
	dialog.source_field().text = "COYPU Builder"
	await _frames(30)
	await _shot_png("%s_import" % block["name"], "materials")
	_record_check("materials_import", "%s_import" % block["name"], not dialog.textures().is_empty() and dialog.error_text().is_empty(),
		{"found": dialog.found_text(), "error": dialog.error_text(), "size": dialog.size})
	dialog.hide()
	library.show_panel(false)
	await _frames(30)
	await _shot_png("%s_crossing" % block["name"], "materials")
	Session.view().set_look(ViewState.PRESENTATION)
	await _frames(60)
	await _shot_png("%s_presentation" % block["name"], "materials")
	Session.view().set_look(ViewState.ENGINEERING)


## T-281: the signs and the signals (see [method CaptureScenario._read_signs_signals]): the library's groups, each view's row of items, and
## a run whose train has just passed a main signal, which shows stop, with the next one clear.
func _capture_signs_signals() -> void:
	var block: Dictionary = _scenario.signs_signals
	var library: LibraryEditor = _main.library_editor()
	var design_id := await _open_first_design(_main.alignment_editor(), "signs_signals")
	if design_id.is_empty() or not await _play_computed_run("signs_signals"):
		return
	_main.alignment_editor().leave()
	Session.selection().clear()
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	library.on_command(Ribbon.CMD_IMPORT_PACK)
	var dialog := library.pack_dialog()
	await dialog.refresh_bundled()
	for index in dialog.bundled_packs().size():
		if String((dialog.bundled_packs()[index] as Dictionary).get("name", "")) == String(block["pack"]):
			await dialog.choose_bundled(index)
	await dialog.import_pack()
	dialog.hide()
	await library.refresh_catalogue()
	library.show_panel(true)
	await _frames(5)
	# The library takes the whole left column, over Layers, so that the pictures hold more than three rows.
	var card: Node = library.panel()
	while card != null and not card is DockPanel:
		card = card.get_parent()
	if card != null:
		(card as DockPanel).anchor_top = 0.0
	for shot: Array in block["library"]:
		library.catalogue().set_group(String(shot[1]))
		library.catalogue().set_search(String(shot[2]))
		await _wait_until(func() -> bool: return library.catalogue().filtered().all(func(entry: Dictionary) -> bool:
			return library.thumbnails().cached(entry) != null), 60.0)
		await _frames(20)
		await _shot_png(String(shot[0]), "signs_signals")
		_record_check("signs_signals_library", String(shot[0]), not library.catalogue().filtered().is_empty(), {"entries": library.catalogue().filtered().size()})
	library.catalogue().set_group("")
	library.catalogue().set_search("")
	library.show_panel(false)
	var playback: PlaybackController = _main.playback()
	var alignment_id := playback.alignment_id()
	var table := await Backend.request("alignment.frame_table", {"alignment_id": alignment_id, "spacing_m": 5.0})
	var stations: PackedFloat32Array = table.blobs.get("station", PackedFloat32Array())
	var positions: PackedVector3Array = table.blobs.get("position", PackedVector3Array())
	if positions.size() < 3:
		_errors.append("signs_signals: the track has no frame table")
		return
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.set_mode(CameraManager.Mode.ORBIT)
	_shell.set_chrome_visible(false)
	for view: Dictionary in block["views"]:
		var station := float(stations[0]) + float(view.get("station", 0.0))
		var items: Array = view["items"]
		var spacing := float(view.get("spacing_m", 1.0))
		for index in items.size():
			var spec: Dictionary = items[index]
			var y := float(spec.get("y", float(view["target"][1]) + spacing * (0.5 * (items.size() - 1) - index)))
			if not await _place_on_track(library, String(spec["item"]), spec.get("parameters", {}), alignment_id, station + float(spec.get("ds", 0.0)), y,
					float(spec.get("z", 0.0)), deg_to_rad(float(spec.get("heading_deg", 0.0)))):
				return
		await library.refresh()
		Session.layers().set_visible(PlaybackSignals.LAYER_ID, false)  # the rows show the aspects they were placed with
		if not await _look_on_track(stations, positions, station, view["eye"], view["target"]):
			return
		await _shot_png(String(view["name"]), "signs_signals")
	# A signal's aspects in the Inspector.
	for object_id: String in library.layer().object_ids():
		if library.layer().object(object_id).get("parameters", {}).get("aspect", "") == "speed_40_caution":
			Session.selection().select(SelectionState.KIND_OBJECT, object_id)
	_shell.set_chrome_visible(true)
	await _frames(20)
	var section := library.section()
	var choices := section.choices_of("parameter.aspect") if section != null else null
	if choices != null:
		choices.show_popup()
	await _frames(20)
	await _shot_png("signs_signals_inspector", "signs_signals")
	_record_check("signs_signals_inspector", "signs_signals_inspector", choices != null and choices.get_popup().item_count == 7, {})
	if choices != null:
		choices.get_popup().hide()
	Session.selection().clear()
	_shell.set_chrome_visible(false)
	# The run: the front has passed the first signal by 4 m, the second is still ahead.
	var lead := playback.lead_station()
	var sense := playback.run_table().direction()
	for ahead: float in [-4.0, 14.0]:
		if not await _place_on_track(library, String(block["playback_item"]), {}, alignment_id, lead + sense * ahead, -3.0 * sense, 0.0,
				0.0 if sense > 0 else PI):
			return
	await library.refresh()
	Session.layers().set_visible(PlaybackSignals.LAYER_ID, true)
	if not await _look_on_track(stations, positions, lead, [-11.0 * sense, -5.0 * sense, 4.7], [14.0 * sense, -2.8 * sense, 3.9]):
		return
	await _shot_png("signs_signals_playback", "signs_signals")
	var shown := []
	for object_id: String in library.layer().object_ids():
		var aspect := library.playback_signals().shown_aspect(object_id)
		if not aspect.is_empty() and absf(float(library.layer().object(object_id)["placement"]["s"]) - lead) < 30.0:
			shown.append(aspect)
	shown.sort()
	_record_check("signs_signals_playback", "signs_signals_playback", shown == ["clear", "stop"], {"shown": shown})
	_shell.set_chrome_visible(true)


## Computes the selected design's runs for its first vehicle and binds the first of them, in the middle of the run. False with an error.
func _play_computed_run(label: String) -> bool:
	var dialog := _shell.run_compute().dialog()
	_shell.ribbon().button(Ribbon.CMD_RUNS_COMPUTE).pressed.emit()
	await _until(func() -> bool: return dialog.visible and not dialog.vehicle_boxes().is_empty(), "%s: the compute dialog did not list the vehicles" % label)
	for index in dialog.vehicle_boxes().size():
		dialog.vehicle_boxes()[index].button_pressed = index == 0
	var reply := await dialog.run_compute()
	if reply == null or reply.type != "res":
		_errors.append("%s: the runs were not computed: %s" % [label, dialog.error_text()])
		return false
	await _until(func() -> bool: return not _shell.run_compute().is_busy() and _computed_runs_listed() > 0, "%s: no computed run reached the picker" % label)
	dialog.hide()
	var chosen := ""
	for summary: Dictionary in Session.runs():
		if chosen.is_empty() and String(summary.get("origin", "")) == "computed":
			chosen = String(summary["run_id"])
	_shell.run_chosen.emit(chosen)
	await _until(func() -> bool: return _main.playback() != null and _main.playback().is_bound() \
		and _main.playback().run_table().run_id() == chosen, "%s: the computed run was not bound" % label)
	var playback: PlaybackController = _main.playback()
	playback.seek(0.5 * playback.duration())
	await _frames(5)
	return true


## Places one catalogue item on a track, for a picture. False with the refusal among the errors.
func _place_on_track(library: LibraryEditor, item: String, parameters: Dictionary, alignment_id: String, s: float, y: float, z: float, heading: float) -> bool:
	var sha := _entry_sha(library, item)
	var placement := {"kind": "lrs", "alignment_id": alignment_id, "s": s, "y": y, "z": z, "heading_offset": heading}
	var reply := await Backend.request("object.place", {"ref": sha, "placement": placement, "parameters": parameters})
	if reply == null or reply.type != "res":
		_errors.append("signs_signals: %s could not be placed: %s" % [item, str(reply.error) if reply != null else "no reply"])
		return false
	return true


## Looks from `eye` to `target`, both `[ds, y, z]` from the track's point at `station`, and waits for the view to settle.
func _look_on_track(stations: PackedFloat32Array, positions: PackedVector3Array, station: float, eye: Array, target: Array) -> bool:
	var row := _row_near(stations, station)
	var tangent := (positions[mini(row + 1, positions.size() - 1)] - positions[maxi(row - 1, 0)]).normalized()
	var next := mini(row + 1, positions.size() - 1)
	var base := positions[row] + tangent * (station - float(stations[row])) if next != row else positions[row]
	var left := Vector3(tangent.z, 0.0, -tangent.x).normalized()
	var from := base + tangent * float(eye[0]) + left * float(eye[1]) + Vector3.UP * float(eye[2])
	var to := base + tangent * float(target[0]) + left * float(target[1]) + Vector3.UP * float(target[2])
	var camera_manager: CameraManager = _main.camera_manager()
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(0.0, 0.1, from.distance_to(to))
	rig.look_from(_f64(from), (to - from).normalized())
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("signs_signals: the camera did not come to rest")
		return false
	await _wait_until(func() -> bool: return _main.library_editor().layer().settled(), 60.0)
	await _frames(30)
	return true


## T-286: scenes furnished with library equipment (see [method CaptureScenario._read_equipment]), on a design derived from the first import:
## a platform and its furniture by rule, the scene's items, then the picture without the panels; last the Library panel on one group.
func _capture_equipment() -> void:
	var library: LibraryEditor = _main.library_editor()
	var checks := _shell.checks()
	var design_id := await _open_first_design(_main.alignment_editor(), "equipment")
	if design_id.is_empty():
		return
	await checks.refresh_packs()
	for pack: Dictionary in checks.example_packs():
		if (pack.get("modes", []) as Array).has("heavy_rail"):
			await checks.set_active_pack("heavy_rail", String(pack.get("hash", "")))
	var table := await Backend.request("alignment.frame_table", {"alignment_id": design_id, "spacing_m": 1.0})
	var stations: PackedFloat32Array = table.blobs.get("station", PackedFloat32Array())
	var positions: PackedVector3Array = table.blobs.get("position", PackedVector3Array())
	var curvature: PackedFloat32Array = table.blobs.get("curvature", PackedFloat32Array())
	if positions.size() < 3:
		_errors.append("equipment: the design has no frame table")
		return
	var camera_manager: CameraManager = _main.camera_manager()
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	_main.issue_overlay().visible = false  # the pictures show the items; the issues they raise are in the checks' details
	for scene: Dictionary in _scenario.equipment["scenes"]:
		var label := String(scene["name"])
		var s0 := float(stations[stations.size() - 1]) if scene["at"] == "end" else _longest_straight(stations, curvature)
		s0 += float(scene.get("along", 0.0))
		var requests := _equipment_requests(scene, design_id, s0, stations, positions)
		var placed := 0
		for request: Array in requests:
			var reply := await Backend.request(String(request[0]), request[1])
			if reply != null and reply.type == "res":
				placed += 1
				for missed: Dictionary in reply.result.get("not_placed", []):
					_errors.append("equipment: %s in %s: %s" % [missed.get("slot"), label, missed.get("message")])
			else:
				_errors.append("equipment: %s in %s: %s" % [str(request[1]).left(120), label, str(reply.error) if reply != null else "no reply"])
		var points: Array[Vector3] = []
		for key: String in ["eye", "look"]:
			var at: Array = scene[key]
			var row := _row_near(stations, s0 + float(at[0]))
			var tangent := (positions[mini(row + 1, positions.size() - 1)] - positions[maxi(row - 1, 0)]).normalized()
			var past := s0 + float(at[0]) - float(stations[row])  # an eye beyond the end of the track
			points.append(_beside(positions, row, float(at[1])) + tangent * past + Vector3.UP * float(at[2]))
		Session.selection().clear()
		_main.alignment_editor().handles().visible = false
		_shell.set_chrome_visible(false)
		var forward := points[1] - points[0]
		camera_manager.fly_to(_f64(points[1]))
		rig.set_view(0.0, 0.1, forward.length())
		rig.look_from(_f64(points[0]), forward.normalized())
		if not await _await_still_camera(camera_manager.active_camera()):
			_errors.append("equipment: the camera did not come to rest")
			return
		await _wait_s(3.0)  # the meshes of what was placed
		await _shot_png(label, "equipment")
		var issues := {}
		for issue: Dictionary in checks.issues():
			if String(issue.get("severity", "")) == "error":
				issues[String(issue.get("message", issue.get("key", "")))] = int(issues.get(String(issue.get("message", issue.get("key", ""))), 0)) + 1
		_record_check("equipment_placed", label, placed == requests.size(),
			{"placed": placed, "objects": library.layer().object_ids().size(), "issues": issues})
	_shell.set_chrome_visible(true)
	if String(_scenario.equipment["library_shot"]).is_empty():
		return
	_shell.apply_preset(&"engineering")
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	await library.refresh()
	library.show_panel(true)
	library.catalogue().set_group(String(_scenario.equipment["library_group"]))
	library.choose(_entry_sha(library, "platform_shelter"))
	await _wait_s(8.0)  # the thumbnails render one after another
	await _shot_png(String(_scenario.equipment["library_shot"]), "equipment")


## The station in the middle of the longest run of rows with no curvature.
static func _longest_straight(stations: PackedFloat32Array, curvature: PackedFloat32Array) -> float:
	var best := [0.0, 0.0]
	var first := 0
	for row in curvature.size():
		if absf(curvature[row]) > 1e-7:
			first = row + 1
		elif stations[row] - stations[first] > float(best[1]) - float(best[0]):
			best = [stations[first], stations[row]]
	return 0.5 * (float(best[0]) + float(best[1]))


## The commands of a scene, `[method, params]`: its platform and furniture by rule, then its items, each on the track or in the world as
## its definition stands, at `s0` plus its `along`.
func _equipment_requests(scene: Dictionary, design_id: String, s0: float, stations: PackedFloat32Array, positions: PackedVector3Array) -> Array:
	var requests := []
	var platform: Dictionary = scene.get("platform", {})
	if not platform.is_empty():
		var tracks := [{"design": design_id, "s_from": s0 + float(platform["from"]), "s_to": s0 + float(platform["to"])}]
		var rules := [["example_platform", {"width": float(platform["width"]), "height_above_rail": float(platform["height"])}]]
		if bool(platform.get("furniture", false)):
			rules.append(["example_platform_furniture", {}])
		for rule: Array in rules:
			requests.append(["generator.create", {"kind": "rule", "ref": "", "parameters": rule[1],
				"spec": {"kind": "rule", "rule": rule[0], "inputs": {"tracks": tracks, "side": 1}}}])
	for item: Array in scene.get("items", []):
		var turn := deg_to_rad(float(item[4]))
		var placement := {"kind": "lrs", "alignment_id": design_id, "s": s0 + float(item[1]), "y": float(item[2]), "z": float(item[3]), "heading_offset": turn}
		if String(_main.library_editor().catalogue().entry_named(String(item[0])).get("anchoring", "")) == "world":
			var row := clampi(_row_near(stations, float(placement["s"])), 1, positions.size() - 2)
			var tangent := (positions[row + 1] - positions[row - 1]).normalized()
			var at := _beside(positions, row, float(item[2])) + tangent * (float(placement["s"]) - float(stations[row]))
			var plan := Origin.plan_of(at.x, at.z)
			placement = {"kind": "world", "e": plan[0], "n": plan[1], "h": Origin.base_point().z + at.y + float(item[3]), "yaw": atan2(-tangent.z, tangent.x) + turn}
		requests.append(["object.place", {"ref": String(item[0]), "placement": placement, "parameters": item[5] if item.size() > 5 else {}}])
	return requests


## T-266: the bundled Czech pack's pictures (see [method CaptureScenario._read_czech_pack]). Import pack… is opened from the Model tab's
## command, its Bundled menu shot open, the pack chosen from it and its summary shot, and the pack imported with its rule pack active. A
## section of the pack is assigned to the first design with one parameter overridden, and the region's overrides are shot with their
## sources. A curve is given more cant than the pack allows, the checks run, and the cant issue is shot in the Issues panel with its rule
## and source. Last, Pack details… of the Checks group is shot on the active pack.
func _capture_czech_pack() -> void:
	var block: Dictionary = _scenario.czech_pack
	var library: LibraryEditor = _main.library_editor()
	var checks := _shell.checks()
	checks.set_auto_run_delay(-1.0)
	var design_id := await _open_first_design(_main.alignment_editor(), "czech_pack")
	if design_id.is_empty():
		return
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	library.on_command(Ribbon.CMD_IMPORT_PACK)
	var dialog := library.pack_dialog()
	await dialog.refresh_bundled()
	var chosen := -1
	for index in dialog.bundled_packs().size():
		if String((dialog.bundled_packs()[index] as Dictionary).get("name", "")) == String(block["pack"]):
			chosen = index
	if chosen < 0:
		_errors.append("czech_pack: Import pack… lists no bundled pack %s" % block["pack"])
		dialog.hide()
		return
	var menu := dialog.bundled_button()
	menu.show_popup()
	await _frames(20)
	await _shot_png("tutorial_35_bundled_menu", "czech_pack")
	menu.get_popup().hide()
	await dialog.choose_bundled(chosen)
	dialog.activate_box().button_pressed = true
	await _frames(20)
	await _shot_png("tutorial_35_bundled_summary", "czech_pack")
	_record_check("czech_pack_summary", "tutorial_35_bundled_summary", not dialog.summary_label().text.is_empty()
		and not dialog.error_label().visible, {"summary": dialog.summary_label().text, "error": dialog.error_label().text})
	var reply := [{}]
	var on_imported := func(result: Dictionary) -> void: reply[0] = result
	dialog.imported.connect(on_imported)
	await dialog.import_pack()
	dialog.imported.disconnect(on_imported)
	if (reply[0] as Dictionary).is_empty():
		_errors.append("czech_pack: the pack was not imported: %s" % dialog.error_label().text)
		dialog.hide()
		return
	await checks.refresh_packs()
	library.show_panel(false)
	# The section, with one parameter overridden, over the whole design.
	var listed := await Backend.request("section.list", {})
	var section_ref := ""
	for row: Dictionary in (listed.result if listed.type == "res" else {}).get("sections", []):
		if String(row.get("name", "")) == String(block["section"]):
			section_ref = String(row.get("section_ref", ""))
	if section_ref.is_empty():
		_errors.append("czech_pack: no section is named %s" % block["section"])
		return
	await _wait_until(func() -> bool: return CorridorEditor.station_range(design_id).y > 0.0, 20.0)
	var range_m := CorridorEditor.station_range(design_id)
	var regions := [{"station_from": range_m.x, "station_to": range_m.y, "section_ref": section_ref, "bindings": {},
		"parameter_overrides": {String(block["override_parameter"]): String(block["override_value"])}}]
	var assigned := await Backend.request("section.assign", {"design_id": design_id, "regions": regions})
	if assigned.type != "res":
		_errors.append("czech_pack: the section could not be assigned: %s" % str(assigned.error))
		return
	var corridor: CorridorEditor = _main.corridor_editor()
	Session.selection().clear()
	await _frames(5)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
	await _wait_until(func() -> bool: return corridor.regions_panel() != null and not corridor.regions_panel().regions().is_empty(), 20.0)
	var panel := corridor.regions_panel()
	if panel == null:
		_errors.append("czech_pack: the Inspector shows no section regions")
		return
	panel.set_overrides_open(0, true)
	await _frames(5)
	var field := panel.override_field(0, String(block["override_parameter"]))
	if field == null:
		_errors.append("czech_pack: the region has no override of %s" % block["override_parameter"])
		return
	var scroll := field.get_parent()
	while scroll != null and not scroll is ScrollContainer:
		scroll = scroll.get_parent()
	if scroll != null:
		(scroll as ScrollContainer).ensure_control_visible(field)
		await _frames(2)
		(scroll as ScrollContainer).scroll_horizontal = 0
	await _frames(20)
	await _shot_png("tutorial_35_section_sources", "czech_pack")
	var row := panel.parameters_node(0).row(String(block["override_parameter"]))
	_record_check("czech_pack_section", "tutorial_35_section_sources", row.get_node_or_null("State/Overridden") != null,
		{"tooltip": (row.get_node("Row/Caption") as Label).tooltip_text})
	# A curve with more cant than the pack allows, and its issue.
	var cant := {"kind": "set_cant", "pi_index": int(block["cant_pi"]), "cant_mm": float(block["cant_mm"])}
	var canted := await Backend.request("design.edit", {"design_id": design_id, "edit": cant, "keep_chainage": true})
	if canted.type != "res":
		_errors.append("czech_pack: the cant could not be set: %s" % str(canted.error))
		return
	_shell.ribbon().set_active_tab(Ribbon.TAB_REVIEW)
	var run := await checks.run_checks()
	if run == null or run.type != "res":
		_errors.append("czech_pack: the run failed: %s" % (str(run.error) if run != null else "no reply"))
		return
	await _wait_until(func() -> bool: return not checks.is_stale(), _DRAG_COMMIT_TIMEOUT_S)
	var list := _shell.issue_list()
	_shell.show_issue_list(true)
	await _frames(5)
	var first := -1
	for index in list.shown().size():
		if String(list.shown()[index].get("rule", "")) == "cant.max":
			first = index
			break
	if first < 0:
		_errors.append("czech_pack: the run found no issue of cant.max")
		return
	list.select_row(first)
	await _frames(20)
	await _shot_png("tutorial_35_issue_source", "czech_pack")
	_record_check("czech_pack_issue", "tutorial_35_issue_source", not IssueList.source_line(list.shown()[first]).is_empty(),
		{"line": IssueList.source_line(list.shown()[first]), "issues": list.shown().size()})
	_shell.show_issue_list(false)
	var group := _shell.ribbon().checks_group()
	await group.open_pack_details()
	await _frames(20)
	await _shot_png("tutorial_35_pack_details", "czech_pack")
	var details := group.details_dialog()
	_record_check("czech_pack_details", "tutorial_35_pack_details", details.tree().get_root() != null
		and details.tree().get_root().get_child_count() > 0, {"rows": details.tree().get_root().get_child_count()
		if details.tree().get_root() != null else 0})
	details.hide()


func _capture_systems() -> void:
	var block: Dictionary = _scenario.systems
	var systems: SystemsEditor = _main.systems_editor()
	var library: LibraryEditor = _main.library_editor()
	var checks := _shell.checks()
	var design_id := await _derive_first_import(_main.alignment_editor())
	if design_id.is_empty():
		_errors.append("systems: no imported alignment could be derived into a design")
		return
	Session.selection().clear()
	_shell.set_chrome_visible(true)
	await checks.refresh_packs()
	var example := ""
	for pack: Dictionary in checks.example_packs():
		if (pack.get("modes", []) as Array).has("heavy_rail"):
			example = String(pack.get("hash", ""))
	await checks.set_active_pack("heavy_rail", example)
	var table := await Backend.request("alignment.frame_table", {"alignment_id": design_id, "spacing_m": 5.0})
	var stations: PackedFloat32Array = table.blobs.get("station", PackedFloat32Array())
	var positions: PackedVector3Array = table.blobs.get("position", PackedVector3Array())
	var curvature: PackedFloat32Array = table.blobs.get("curvature", PackedFloat32Array())
	if positions.size() < 3:
		_errors.append("systems: the design has no frame table")
		return
	var curve := 0
	for row in curvature.size():
		if absf(curvature[row]) > absf(curvature[curve]):
			curve = row
	var presets: Array = block["presets"]
	_shell.apply_preset(StringName(String(presets[0])))
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	await systems.refresh()
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.fly_to(_f64(positions[curve]))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(_DRAG_VIEW_YAW, 0.9, 520.0)
	var camera := camera_manager.active_camera()
	if not await _await_still_camera(camera):
		_errors.append("systems: the camera did not come to rest")
		return
	systems.set_pick_height(positions[curve].y)
	await _frames(20)
	await _shot_png("systems_ribbon_%s" % presets[0], "systems")
	# The catenary dialog, then the two clicks of its range with the ghost following the pointer.
	await systems.open_dialog(SystemsText.CATENARY)
	await _frames(20)
	await _shot_png("systems_dialog", "systems")
	_record_check("systems_dialog", "systems_dialog", systems.dialog().visible and not systems.dialog().rule().is_empty(),
		{"rule": String(systems.dialog().rule().get("name", ""))})
	systems.start_pick()
	var half := float(block["catenary_half_length_m"])
	var first := _row_near(stations, stations[curve] - half)
	var end := _row_near(stations, stations[curve] + half)
	var last := _view_point(camera, positions[first])
	_move_pointer_free(last, last)
	await _wait_s(0.4)
	_send_button(MOUSE_BUTTON_LEFT, true, last)
	_send_button(MOUSE_BUTTON_LEFT, false, last)
	await _frames(2)
	# The end follows the pointer past the curve, a new position every frame, seen close enough for the masts to show.
	var from_row := float(_row_near(stations, stations[curve] + 0.5 * half))
	camera_manager.fly_to(_f64(positions[(int(from_row) + end) / 2]))
	rig.set_view(_DRAG_VIEW_YAW, 0.8, 190.0)
	await _await_still_camera(camera)
	last = _view_point(camera, positions[int(from_row)])
	var updates := systems.ghost().updates()
	var refusals := [0]
	var count_refusal := func(_error: Dictionary) -> void: refusals[0] += 1
	systems.ghost().refused.connect(count_refusal)
	var rule_sent := systems.ghost().rule_loop().previews_sent()
	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	var started := Time.get_ticks_msec()
	var moves := 0
	while Time.get_ticks_msec() - started < 2000:
		var along := lerpf(from_row, float(end), float(Time.get_ticks_msec() - started) / 2000.0)
		var at := _view_point(camera, _beside_at(positions, along, 0.0))
		_move_pointer_free(at, last)
		last = at
		moves += 1
		await get_tree().process_frame
	_recording_frames = false
	systems.ghost().refused.disconnect(count_refusal)
	var hover_stats := frame_stats(_frame_ms)
	var rate := float(systems.ghost().updates() - updates) / 2.0
	await _wait_s(0.3)
	await _shot_png("systems_ghost", "systems")
	_record_check("systems_ghost_rate", "systems_ghost", rate >= 30.0 and systems.ghost().rule_loop().max_in_flight() == 1,
		{"ghost_updates_per_s": rate, "max_in_flight": systems.ghost().rule_loop().max_in_flight(),
		"instances": systems.ghost().ghost().instance_count(), "pointer_moves": moves, "frame_p50_ms": hover_stats["p50_ms"],
		"frame_p95_ms": hover_stats["p95_ms"], "previews_sent": systems.ghost().rule_loop().previews_sent() - rule_sent,
		"refused": refusals[0]})
	camera_manager.fly_to(_f64(positions[curve]))
	rig.set_view(_DRAG_VIEW_YAW, 0.9, 520.0)
	await _await_still_camera(camera)
	var end_point := _view_point(camera, positions[end])
	_move_pointer_free(end_point, last)
	await _wait_s(0.4)
	_send_button(MOUSE_BUTTON_LEFT, true, end_point)
	_send_button(MOUSE_BUTTON_LEFT, false, end_point)
	await _wait_s(0.6)
	await _shot_png("systems_dialog_range", "systems")
	var revision := library.layer().revision()
	var created := await systems.dialog().submit()
	var deadline := Time.get_ticks_msec() + 10000
	while library.layer().revision() <= revision and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	camera_manager.fly_to(_f64(positions[curve]))
	rig.set_view(_DRAG_VIEW_YAW + 0.4, 0.55, 140.0)
	await _await_still_camera(camera)
	await _frames(30)
	var catenary := ""
	for generator_id: String in library.layer().generator_ids():
		if systems.rule_kind(SystemsText.rule_sha(library.layer().generator(generator_id))) == SystemsText.CATENARY:
			catenary = generator_id
	var objects := library.layer().object_ids().filter(func(object_id: String) -> bool:
		return String(library.layer().object(object_id).get("generator", "")) == catenary)
	await _shot_png("systems_catenary_committed", "systems")
	_record_check("systems_catenary_commit", "systems_catenary_committed", created and objects.size() > 0, {"objects": objects.size()})
	# A platform on the curve, canted: drawn from its swept mesh.
	var design := await Backend.request("design.get", {"design_id": design_id})
	var pis: Array = design.result.get("pis", [])
	var plan := Origin.plan_of(positions[curve].x, positions[curve].z)
	var nearest := 1
	for index in range(1, pis.size() - 1):
		if Vector2(float(pis[index]["e"]) - plan[0], float(pis[index]["n"]) - plan[1]).length() \
				< Vector2(float(pis[nearest]["e"]) - plan[0], float(pis[nearest]["n"]) - plan[1]).length():
			nearest = index
	await Backend.request("design.edit", {"design_id": design_id, "edit": {"kind": "set_cant", "pi_index": nearest,
		"cant_mm": float(block["cant_mm"])}})
	await _wait_s(0.5)
	var platform_half := float(block["platform_half_length_m"])
	await systems.open_dialog(SystemsText.PLATFORM)
	systems.dialog().add_range(design_id, stations[curve] - platform_half, stations[curve] + platform_half)
	systems.dialog().set_side(-1 if curvature[curve] > 0.0 else 1)
	revision = library.layer().revision()
	await systems.dialog().submit()
	deadline = Time.get_ticks_msec() + 10000
	while (library.layer().revision() <= revision or systems.swept().chunk_count() == 0) and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	camera_manager.fly_to(_f64(_beside(positions, curve, 0.0)))
	rig.set_view(_DRAG_VIEW_YAW + 0.6, 0.45, 70.0)
	await _await_still_camera(camera)
	await _frames(30)
	await _shot_png("systems_platform_swept", "systems")
	_record_check("systems_platform_swept", "systems_platform_swept", systems.swept().chunk_count() > 0,
		{"swept": systems.swept().chunk_count()})
	# A pack without the stagger made active: the catenary is flagged, and a mast's Inspector says what is missing.
	var path := ProjectSettings.globalize_path("res://").path_join(_SYSTEMS_PACK_RELATIVE_PATH).simplify_path()
	var text := FileAccess.get_file_as_string(path).replace("name: example heavy rail", "name: no stagger") \
		.replace("  catenary.stagger_m: 0.2 m\n", "")
	revision = library.layer().revision()
	var imported := await checks.import_pack(text, "heavy_rail")
	deadline = Time.get_ticks_msec() + 10000
	while library.layer().revision() <= revision and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	var mast := ""
	var mast_station := INF
	var design_table := _main.checked_table(design_id) as AlignmentTable
	for object_id: String in objects:
		if String(library.layer().object(object_id).get("slot", "")).begins_with("mast@"):
			var station := _nearest_station(design_table, library.layer().transforms_of(object_id)[0].origin)
			if station < mast_station:
				mast = object_id
				mast_station = station
	if not mast.is_empty():
		var base: Transform3D = library.layer().transforms_of(mast)[0]
		camera_manager.fly_to(_f64(base.origin))
		rig.set_view(_DRAG_VIEW_YAW, 0.6, 45.0)
		await _await_still_camera(camera)
		Session.selection().select(SelectionState.KIND_OBJECT, mast)
	await _wait_s(1.0)
	await _frames(20)
	await _shot_png("systems_inspector_flag", "systems")
	var flag := systems.section().flag_text() if systems.section() != null else ""
	_record_check("systems_inspector_flag", "systems_inspector_flag", imported.type == "res" and not flag.is_empty(), {"flag": flag})
	Session.selection().clear()
	await checks.set_active_pack("heavy_rail", example)
	await _wait_s(0.5)
	# The Systems group in each preset, and the dialog in the other presets.
	for preset: Variant in presets:
		_shell.apply_preset(StringName(String(preset)))
		_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
		await _frames(20)
		await _shot_png("systems_ribbon_%s" % preset, "systems")
		var width := _shell.ribbon().get_combined_minimum_size().x
		var limit := float(get_window().size.x) - (24.0 if String(preset) == "engineering" else 0.0)
		_record_check("systems_ribbon_width", "systems_ribbon_%s" % preset, width <= limit, {"equip_tab_px": width, "limit_px": limit})
	for preset: Variant in presets.slice(1):
		_shell.apply_preset(StringName(String(preset)))
		await systems.open_dialog(SystemsText.CROSSING)
		await _frames(20)
		await _shot_png("systems_dialog_%s" % preset, "systems")
		systems.dialog().hide()


## T-280: the level crossing pictures (see [method CaptureScenario._read_level_crossing]). The dialog with the candidates marked in the
## view, a whole crossing placed from it, the road user's view, the plan with the sight triangles of the selected crossing, and a computed
## run played up to the crossing: the arms on their way down, then the train on the deck, from the road and from the cab. Last, the Czech
## pack's crossing in its place.
func _capture_level_crossing() -> void:
	var block: Dictionary = _scenario.level_crossing
	var systems: SystemsEditor = _main.systems_editor()
	var library: LibraryEditor = _main.library_editor()
	var checks := _shell.checks()
	checks.set_auto_run_delay(-1.0)
	var rail := await _derive_first_import(_main.alignment_editor())
	if rail.is_empty():
		_errors.append("level_crossing: no imported alignment could be derived into a design")
		return
	var parallel := await Backend.request("design.add_parallel", {"reference_id": rail, "side": 1, "rule": {"d": float(block["spacing_m"])}, "name": "Track 2"})
	if parallel.type != "res":
		_errors.append("level_crossing: the parallel track could not be added: %s" % str(parallel.error))
		return
	Session.selection().clear()
	_shell.set_chrome_visible(true)
	await checks.refresh_packs()
	for pack: Dictionary in checks.example_packs():
		if (pack.get("modes", []) as Array).has("heavy_rail"):
			await checks.set_active_pack("heavy_rail", String(pack.get("hash", "")))
	var speed := await Backend.request("design.set_line_speed", {"design_id": rail, "line_speed_kmh": float(block["line_speed_kmh"])})
	if speed.type != "res":
		_errors.append("level_crossing: the line speed could not be set: %s" % str(speed.error))
	var table := await Backend.request("alignment.frame_table", {"alignment_id": rail, "spacing_m": 5.0})
	var positions: PackedVector3Array = table.blobs.get("position", PackedVector3Array())
	var stations: PackedFloat32Array = table.blobs.get("station", PackedFloat32Array())
	var curvature: PackedFloat32Array = table.blobs.get("curvature", PackedFloat32Array())
	var row := _straightest_row(curvature, 60)
	if row < 1:
		_errors.append("level_crossing: the design has no straight stretch")
		return
	var at := positions[row]
	var along := Vector3(positions[row + 1].x - at.x, 0.0, positions[row + 1].z - at.z).normalized()
	var road_way := along.rotated(Vector3.UP, deg_to_rad(float(block["angle_deg"])))
	var half := float(block["road_half_length_m"])
	var pis: Array = []
	for end: float in [-half, half]:
		var plan := Origin.plan_of(at.x + road_way.x * end, at.z + road_way.z * end)
		pis.append({"e": plan[0], "n": plan[1], "radius": null})
	var height := Origin.base_point().z + at.y
	var road := await Backend.request("design.create", {"name": "Field road", "mode": "road_service", "pis": pis,
		"vpis": [{"station": 0.0, "height": height}, {"station": half, "height": height}]})
	if road.type != "res":
		_errors.append("level_crossing: the road could not be made: %s" % str(road.error))
		return
	_shell.apply_preset(&"engineering")
	_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
	await _wait_s(1.0)
	await systems.refresh()
	var camera_manager: CameraManager = _main.camera_manager()
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var camera := camera_manager.active_camera()
	rig.set_view(_DRAG_VIEW_YAW, 0.6, 70.0)
	camera_manager.fly_to(_f64(at), Vector2(-150.0, 0.0))  # left of the dialog
	await _await_still_camera(camera)
	await systems.open_dialog(SystemsText.CROSSING)
	await _wait_until(func() -> bool: return systems.marks().ring_count() > 0, 20.0)
	systems.dialog().choose_place(0)
	await _wait_s(1.0)
	systems.dialog().position = Vector2i(get_window().size.x - systems.dialog().size.x - 8, systems.dialog().position.y)  # beside the crossing
	await _frames(20)
	await _shot_png("level_crossing_dialog", "level_crossing")
	_record_check("level_crossing_dialog", "level_crossing_dialog", systems.marks().ring_count() == 1 and systems.dialog().tracks().size() == 2,
		{"places": systems.marks().ring_count(), "tracks": systems.dialog().tracks().size(), "ghost": systems.ghost().ghost().instance_count()})
	var revision := library.layer().revision()
	if not await systems.dialog().submit():
		_errors.append("level_crossing: the dialog could not place the crossing")
		return
	await _wait_until(func() -> bool: return library.layer().revision() > revision, 20.0)
	library.show_panel(false)
	var generator := String(library.layer().generator_ids()[0])
	# The road user's view, 18 m before the crossing in the right-hand lane, 1.5 m over the road.
	var right := Vector3(-road_way.z, 0.0, road_way.x)
	var eye := at - road_way * 18.0 + right * 1.5 + Vector3.UP * 1.5
	_shell.set_chrome_visible(false)
	await _look(rig, camera_manager, eye, (road_way + Vector3.DOWN * 0.02).normalized(), 18.0)
	await _shot_png("level_crossing_road_user", "level_crossing")
	_record_check("level_crossing_placed", "level_crossing_road_user", library.layer().object_ids().size() > 20,
		{"objects": library.layer().object_ids().size()})
	# The plan with the sight triangles of the selected crossing.
	_shell.set_chrome_visible(true)
	Session.selection().select(SelectionState.KIND_OBJECT, String(library.layer().object_ids()[0]))
	await _wait_until(func() -> bool: return systems.section() != null and not systems.section().sight_text().is_empty(), 20.0)
	camera_manager.fly_to(_f64(at))
	camera_manager.set_mode(CameraManager.Mode.PLAN)
	var plan_view: PlanViewMode = _main.plan_view()
	plan_view.set_view_size(420.0)
	plan_view.take_focus(_f64(at))
	await _frames(_PLAN_SETTLE_FRAMES)
	await _shot_png("level_crossing_plan_sight", "level_crossing")
	var sight := systems.section().sight_text() if systems.section() != null else ""
	_record_check("level_crossing_sight", "level_crossing_plan_sight", not sight.is_empty(), {"sight": sight})
	camera_manager.set_mode(CameraManager.Mode.ORBIT)
	# A computed run closes it.
	Session.selection().select(SelectionState.KIND_ALIGNMENT, rail)
	var known := {}
	for summary: Dictionary in Session.runs():
		known[String(summary.get("run_id", ""))] = true
	var computed := await _shell.run_compute().compute({}, rail)
	await _until(func() -> bool: return not _shell.run_compute().is_busy(), "level_crossing: the compute did not end")
	var chosen := ""
	for summary: Dictionary in Session.runs():
		if not known.has(String(summary.get("run_id", ""))) and int(summary.get("direction", 1)) > 0:
			chosen = String(summary["run_id"])
			break
	if chosen.is_empty():
		_errors.append("level_crossing: no run was computed: %s" % (str(computed.error) if computed != null else "nothing sent"))
		return
	_shell.run_chosen.emit(chosen)
	await _until(func() -> bool: return _shell.timeline_bar().bound_controller() != null \
		and _shell.timeline_bar().bound_controller().run_table().run_id() == chosen, "level_crossing: the computed run was not bound")
	Session.selection().clear()
	var playback: PlaybackController = _main.playback()
	playback.pause()
	await _wait_until(func() -> bool: return not systems.crossing_playback().crossings().is_empty(), 20.0)
	if systems.crossing_playback().crossings().is_empty():
		_errors.append("level_crossing: the run meets no crossing")
		return
	var crossing: Dictionary = systems.crossing_playback().crossings()[0]
	var times: Dictionary = crossing["times"]
	var arrive := float((crossing["windows"][0] as Dictionary)["arrive"])
	_shell.set_chrome_visible(false)
	var side_eye := at - road_way * 19.0 + right * 4.0 + Vector3.UP * 3.0
	for shot: Array in [["level_crossing_closing", arrive - float(times["warning_time"]) + float(times["arm_delay"]) + 0.5 * float(times["arm_time"])],
			["level_crossing_train", arrive + 1.5]]:
		playback.seek(float(shot[1]))
		await _look(rig, camera_manager, side_eye, (at + Vector3.UP * 1.0 - side_eye).normalized(), 19.0)
		await _shot_png(String(shot[0]), "level_crossing")
	var arm := systems.crossing_playback().arm_node(String((crossing["arms"] as Array)[0]["id"]))
	_record_check("level_crossing_closed", "level_crossing_train", arm != null and arm.is_visible_in_tree() and arm.mesh != null, {"arrive_s": arrive, "times": times})
	playback.seek(arrive - 2.5)
	camera_manager.set_mode(CameraManager.Mode.CAB)
	await _frames(60)
	await _shot_png("level_crossing_driver", "level_crossing")
	camera_manager.set_mode(CameraManager.Mode.ORBIT)
	# The Czech pack's crossing in the same place.
	await Backend.request("generator.delete", {"id": generator})
	var dialog := library.pack_dialog()
	library.on_command(Ribbon.CMD_IMPORT_PACK)
	await dialog.refresh_bundled()
	for index in dialog.bundled_packs().size():
		if String((dialog.bundled_packs()[index] as Dictionary).get("name", "")) == "cz_rail":
			await dialog.choose_bundled(index)
	dialog.activate_box().button_pressed = true
	await dialog.import_pack()
	dialog.hide()
	library.show_panel(false)
	await systems.refresh()
	await systems.open_dialog(SystemsText.CROSSING)
	await _wait_until(func() -> bool: return systems.marks().ring_count() > 0, 20.0)
	systems.dialog().choose_place(0)
	revision = library.layer().revision()
	var placed := await systems.dialog().submit()
	await _wait_until(func() -> bool: return library.layer().revision() > revision, 20.0)
	playback.seek(arrive - float(times["warning_time"]) + 2.0)
	_shell.set_chrome_visible(false)
	await _look(rig, camera_manager, at - road_way * 17.0 + right * 2.0 + Vector3.UP * 1.7, (road_way + right * 0.12).normalized(), 17.0)
	await _shot_png("level_crossing_czech", "level_crossing")
	_record_check("level_crossing_czech", "level_crossing_czech", placed and String(systems.dialog().rule().get("name", "")) == "cz_level_crossing",
		{"rule": String(systems.dialog().rule().get("name", ""))})
	_shell.set_chrome_visible(true)


## Coroutine. Puts the orbit view's eye at `eye`, looking along `forward`, and waits until it rests and the picture has settled.
func _look(rig: OrbitCamera, camera_manager: CameraManager, eye: Vector3, forward: Vector3, distance_m: float) -> void:
	camera_manager.fly_to(_f64(eye + forward * distance_m))
	rig.set_view(0.0, 0.1, distance_m)
	rig.look_from(_f64(eye), forward)
	await _await_still_camera(camera_manager.active_camera())
	await _frames(30)


## The row about which `half_rows` either way turn the least, away from the design's ends; -1 in a design too short.
static func _straightest_row(curvature: PackedFloat32Array, half_rows: int) -> int:
	var best := -1
	var least := INF
	for row in range(2 * half_rows, curvature.size() - 2 * half_rows, 10):
		var most := 0.0
		for other in range(row - half_rows, row + half_rows + 1, 5):
			most = maxf(most, absf(curvature[other]))
		if most < least:
			least = most
			best = row
	return best


## T-188: the junction pictures (see [method CaptureScenario._read_junction_place]). The tools are driven by pointer and key events
## through the app's own input, on a design derived from the longest import and a parallel track to its left.
func _capture_junction_place() -> void:
	var block: Dictionary = _scenario.junction_place
	var junctions: JunctionEditor = _main.junction_editor()
	var design_id := await _derive_longest_import(_main.alignment_editor())
	if design_id.is_empty():
		_errors.append("junction_place: no imported alignment could be derived into a design")
		return
	var parallel := await Backend.request("design.add_parallel",
		{"reference_id": design_id, "side": 1, "rule": {"d": float(block["spacing_m"])}, "name": "Parallel"})
	if parallel.type != "res":
		_errors.append("junction_place: the parallel track could not be added: %s" % str(parallel.error))
		return
	Session.selection().clear()
	_shell.set_chrome_visible(true)
	var table := await Session.fetch_alignment_table(design_id)
	if table == null or table.row_count() < 2:
		_errors.append("junction_place: the design has no frame table")
		return
	await junctions.refresh()
	for preset: String in block["presets"]:
		if not await _junctions_in_preset(preset, junctions, design_id, table, block):
			return
	Session.selection().clear()


## Coroutine. One preset's junction pictures; every change is undone at the end. False when a step failed (the error is recorded).
func _junctions_in_preset(preset: String, junctions: JunctionEditor, design_id: String, table: AlignmentTable, block: Dictionary) -> bool:
	_shell.apply_preset(StringName(preset))
	_shell.ribbon().set_active_tab(Ribbon.TAB_CONSTRUCT)
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.set_mode(CameraManager.Mode.ORBIT)
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var station := float(block["station_m"])
	var undo := 0
	# The turnout tool's ghost and card, 1 m left of the design at the station.
	camera_manager.fly_to(table.position64_at(station))
	rig.set_view(_DRAG_VIEW_YAW, 0.75, 70.0)
	var camera := camera_manager.active_camera()
	if not await _await_still_camera(camera):
		_errors.append("junction_place %s: the camera did not come to rest" % preset)
		return false
	junctions.picker().choose(_family_sha(junctions, "heavy_rail_turnout_r300_1in9"))
	await junctions.start_tool(JunctionTool.TOOL_TURNOUT)
	var at := _view_point(camera, _beside_station(table, station, 1.0))
	_move_pointer_free(at, at)
	await _wait_until(func() -> bool: return junctions.tool().in_flight() == 0 and not junctions.tool().last_reply().is_empty(), 10.0)
	await _frames(20)
	var reply := junctions.tool().last_reply()
	await _shot_png("junction_%s_turnout_ghost" % preset, "junction_place")
	_record_check("junction_ghost", "junction_%s_turnout_ghost" % preset, bool(reply.get("feasible", false)) and junctions.card().visible,
		{"points": junctions.ghost().drawn_points().size(), "card": "\n".join(junctions.readout_lines()), "hand": junctions.tool().hand()})
	# The click places it; it is drawn, selected, with its Inspector section.
	var commit_before := junctions.last_commit_ms()
	_send_button(MOUSE_BUTTON_LEFT, true, at)
	_send_button(MOUSE_BUTTON_LEFT, false, at)
	await _wait_until(func() -> bool: return junctions.last_commit_ms() != commit_before, 30.0)
	await _wait_until(func() -> bool: return junctions.section() != null and is_instance_valid(junctions.section()), 5.0)
	undo += 1
	await _frames(30)
	await _shot_png("junction_%s_turnout_placed" % preset, "junction_place")
	_record_check("junction_commit", "junction_%s_turnout_placed" % preset, junctions.last_commit_ms() != commit_before,
		{"commit_ms": junctions.last_commit_ms(), "junctions": junctions.layer().junctions().size(), "inspector": junctions.section() != null})
	# The crossover tool: the first click fixes the design at a station behind the turnout, the pointer then rests on the parallel track.
	var crossover_station := station - 150.0
	camera_manager.fly_to(table.position64_at(crossover_station))
	rig.set_view(_DRAG_VIEW_YAW, 0.75, 70.0)
	await _await_still_camera(camera)
	junctions.picker().choose(_family_sha(junctions, "heavy_rail_crossover_r300_1in9"))
	await junctions.start_tool(JunctionTool.TOOL_CROSSOVER)
	var main_at := _view_point(camera, _beside_station(table, crossover_station, 1.0))
	_move_pointer_free(main_at, at)
	await _frames(5)
	_send_button(MOUSE_BUTTON_LEFT, true, main_at)
	_send_button(MOUSE_BUTTON_LEFT, false, main_at)
	await _frames(2)
	var second_at := _view_point(camera, _beside_station(table, crossover_station + 20.0, float(block["spacing_m"])))
	_move_pointer_free(second_at, main_at)
	await _wait_until(func() -> bool: return junctions.tool().in_flight() == 0 and not junctions.tool().last_reply().is_empty(), 15.0)
	await _frames(20)
	await _shot_png("junction_%s_crossover_ghost" % preset, "junction_place")
	_record_check("junction_crossover_ghost", "junction_%s_crossover_ghost" % preset,
		bool(junctions.tool().last_reply().get("feasible", false)), {"card": "\n".join(junctions.readout_lines())})
	_send_key(KEY_ESCAPE)
	await _frames(2)
	# The plan view: the turnout's symbol, name and station.
	camera_manager.fly_to(table.position64_at(station))
	camera_manager.set_mode(CameraManager.Mode.PLAN)
	var plan: PlanViewMode = _main.plan_view()
	plan.set_view_size(250.0)
	plan.take_focus(table.position64_at(station))
	await _frames(_PLAN_SETTLE_FRAMES)
	await _shot_png("junction_%s_plan" % preset, "junction_place")
	_record_check("junction_plan", "junction_%s_plan" % preset, not junctions.plan_marks().drawn_symbols().is_empty(),
		{"symbols": junctions.plan_marks().drawn_symbols().size(), "labels": junctions.plan_marks().drawn_label_texts()})
	camera_manager.set_mode(CameraManager.Mode.ORBIT)
	# A turnout the main track's edit flags: its marker, the Layers warning, the Inspector's reason, then the topology dialog.
	var flag_station := float(block["flag_station_m"])
	camera_manager.fly_to(table.position64_at(flag_station))
	rig.set_view(_DRAG_VIEW_YAW, 0.75, 90.0)
	await _await_still_camera(camera)
	junctions.picker().choose(_family_sha(junctions, "heavy_rail_turnout_r500_1in12"))
	await junctions.start_tool(JunctionTool.TOOL_TURNOUT)
	var flag_at := _view_point(camera, _beside_station(table, flag_station, 1.0))
	_move_pointer_free(flag_at, second_at)
	await _wait_until(func() -> bool: return junctions.tool().in_flight() == 0 and not junctions.tool().last_reply().is_empty(), 10.0)
	commit_before = junctions.last_commit_ms()
	_send_button(MOUSE_BUTTON_LEFT, true, flag_at)
	_send_button(MOUSE_BUTTON_LEFT, false, flag_at)
	await _wait_until(func() -> bool: return junctions.last_commit_ms() != commit_before, 30.0)
	undo += 1
	var flagged_id := Session.selection().id()
	var design := await Backend.request("design.get", {"design_id": design_id})
	var pis: Array = design.result.get("pis", [])
	var index := int(block["flag_pi"])
	var entry: Variant = (pis[index] as Dictionary).get("entry") if index < pis.size() else null
	var kind := String((entry as Dictionary).get("kind", "clothoid")) if entry is Dictionary else "clothoid"
	var edited := await Backend.request("design.edit", {"design_id": design_id,
		"edit": {"kind": "set_transition", "index": index, "entry": {"kind": kind, "length": float(block["flag_transition_m"])}}})
	if edited.type == "res":
		undo += 1
	await _wait_until(func() -> bool: return junctions.layer().is_flagged(flagged_id), 30.0)
	Session.selection().clear()
	Session.selection().select(SelectionState.KIND_JUNCTION, flagged_id)
	await _wait_until(func() -> bool: return junctions.section() != null and is_instance_valid(junctions.section()), 5.0)
	await _frames(30)
	var rows := _shell.layers_panel().junction_rows()
	var flagged_rows := rows.filter(func(row: Dictionary) -> bool: return bool(row.get("flagged", false)))
	var marker := junctions.layer().marker(flagged_id)
	await _shot_png("junction_%s_flagged" % preset, "junction_place")
	_record_check("junction_flagged", "junction_%s_flagged" % preset,
		edited.type == "res" and marker != null and marker.visible and flagged_rows.size() == 1 and junctions.section() != null,
		{"reason": String(marker.get_meta("reason", "")) if marker != null else "", "rows": rows.size(),
		"inspector": junctions.section().status_text() if junctions.section() != null else "", "edit": str(edited.error)})
	await junctions.validate_topology()
	await _frames(20)
	await _shot_png("junction_%s_topology" % preset, "junction_place")
	_record_check("junction_topology", "junction_%s_topology" % preset, junctions.topology_dialog().visible
		and not junctions.topology_warnings().is_empty(), {"warnings": junctions.topology_dialog().row_texts()})
	junctions.topology_dialog().hide()
	Session.selection().clear()
	for step in undo:
		await Backend.request("history.undo", {})
	await _wait_until(func() -> bool: return junctions.layer().junctions().is_empty(), 30.0)
	await _frames(10)
	print("capture: junction_place %s: %d changes undone" % [preset, undo])
	return true


## Coroutine. Derives the longest imported alignment into a design and returns the design's id, or "" (T-188: the junctions sit on
## the long straight of the longest one, as the backend's junction tests place them).
func _derive_longest_import(editor: AlignmentEditor) -> String:
	var longest := ""
	var length := 0.0
	for entry: Dictionary in Session.alignments():
		if not bool(entry.get("design", false)) and float(entry.get("length", 0.0)) > length:
			length = float(entry.get("length", 0.0))
			longest = String(entry.get("alignment_id", ""))
	if longest.is_empty():
		return ""
	Session.selection().select(SelectionState.KIND_ALIGNMENT, longest)
	await editor.derive_selected()
	var selected := Session.selection().id()
	if Session.selection().kind() == SelectionState.KIND_ALIGNMENT and not selected.is_empty() and selected != longest:
		return selected
	return ""


static func _family_sha(junctions: JunctionEditor, family_name: String) -> String:
	for family: Dictionary in junctions.picker().shown():
		if String(family.get("name", "")) == family_name:
			return String(family.get("sha256", ""))
	return ""


## The point `offset` metres left of the track of `table` at `station`, in Godot axes.
static func _beside_station(table: AlignmentTable, station: float, offset: float) -> Vector3:
	var sample := table.sample(station)
	var tangent := -Basis(sample.rotation).z
	return sample.position + Vector3(tangent.z, 0.0, -tangent.x).normalized() * offset


static func _entry_sha(library: LibraryEditor, entry_name: String) -> String:
	return String(library.catalogue().entry_named(entry_name).get("sha256", ""))


static func _row_near(stations: PackedFloat32Array, s: float) -> int:
	var best := 0
	for row in stations.size():
		if absf(stations[row] - s) < absf(stations[best] - s):
			best = row
	return best


## The point `offset` metres left of the design's centre at `row`, in Godot axes.
## A position as the float64 point the camera calls take (T-233, Part B): widened, nothing rounded.
static func _f64(v: Vector3) -> PackedFloat64Array:
	return PackedFloat64Array([v.x, v.y, v.z])


static func _beside(positions: PackedVector3Array, row: int, offset: float) -> Vector3:
	var tangent := (positions[mini(row + 1, positions.size() - 1)] - positions[maxi(row - 1, 0)]).normalized()
	return positions[row] + Vector3(tangent.z, 0.0, -tangent.x) * offset


## [method _beside] at a fractional row, between the two rows around it.
static func _beside_at(positions: PackedVector3Array, along: float, offset: float) -> Vector3:
	var row := clampi(floori(along), 1, positions.size() - 3)
	return _beside(positions, row, offset).lerp(_beside(positions, row + 1, offset), clampf(along - float(row), 0.0, 1.0))


## The station of the table row nearest to the base-relative point `at`: the object order of `object.list` is not defined, so the
## driver picks by station instead.
static func _nearest_station(table: AlignmentTable, at: Vector3) -> float:
	var positions := table.positions()
	var stations := table.stations()
	var best := 0
	for i in positions.size():
		if positions[i].distance_squared_to(at) < positions[best].distance_squared_to(at):
			best = i
	return float(stations[best])


## The window position of the 3D point `at`: the camera's view position mapped through the view container's rect.
func _view_point(camera: Camera3D, at: Vector3) -> Vector2:
	var world_size := Vector2(_main.world_viewport().size)
	var container := _main.world_viewport().get_parent() as Control
	var rect := container.get_global_rect() if container != null else Rect2(Vector2.ZERO, world_size)
	return rect.position + camera.unproject_position(Origin.local(at.x, at.y, at.z)) * (rect.size / world_size)


func _move_pointer_free(at: Vector2, from: Vector2) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	motion.relative = at - from
	Input.parse_input_event(motion)


func _send_key(keycode: Key) -> void:
	for pressed: bool in [true, false]:
		var key := InputEventKey.new()
		key.keycode = keycode
		key.physical_keycode = keycode
		key.pressed = pressed
		Input.parse_input_event(key)


func _wait_s(seconds: float) -> void:
	await get_tree().create_timer(seconds).timeout


func _frame_stats_for(count: int) -> Dictionary:
	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	await _frames(count)
	_recording_frames = false
	return frame_stats(_frame_ms)


## T-299: the first hour. The sample as it opens, the window with nothing open, a tram line half drawn with the pointer's read-out (one PI
## has no room for its radius), and the Compute runs dialog of that line with the catalogue's vehicles.
func _capture_first_hour() -> void:
	var block: Dictionary = _scenario.first_hour
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	await _frames(60)
	await _shot_png("first_hour_sample", "first_hour")
	var old := _main
	# a backend that has just started has no project, as when the application starts
	Backend.shutdown()
	Session._drop_project_caches()
	Session.set_project_info({"project_id": "", "alignments": []})
	Backend.start()
	await _until(func() -> bool: return Backend.state() == Backend.State.READY, "first_hour: the backend did not start again")
	var old_id := old.get_instance_id()  # a lambda must not hold the scene, which is freed meanwhile
	get_tree().reload_current_scene()
	# with no project nothing is built, so the scene never says that it is ready
	await _until(func() -> bool: return get_tree().current_scene != null and get_tree().current_scene.get_instance_id() != old_id,
		"first_hour: no empty window")
	_main = get_tree().current_scene
	await _frames(10)
	_shell = _main.shell()
	_shell.apply_preset(&"engineering")
	_shell.ribbon().set_active_tab(Ribbon.TAB_CONSTRUCT)
	await _frames(60)
	await _shot_png("first_hour_empty", "first_hour")
	old = _main
	await _shell.project_files().start_project(
		{"start": NewProjectDialog.START_TEMPLATE, "template": "tram", "crs": "EPSG:5514", "place": block["place"]})
	if not await _await_reloaded_main(old):
		return
	_shell.ribbon().set_active_tab(Ribbon.TAB_CONSTRUCT)
	var editor: AlignmentEditor = _main.alignment_editor()
	var tool := editor.draw_tool()
	await _until(func() -> bool: return tool.is_active(), "first_hour: the drawing did not start")
	await _frames(30)
	if not await _await_still_camera((_main.camera_manager() as CameraManager).active_camera()):
		_errors.append("first_hour: the camera did not come to rest")
		return
	var world_size := Vector2(_main.world_viewport().size)
	var points: Array = block["draw_points"]
	for index in points.size():
		var at := Vector2(float(points[index][0]) * world_size.x, float(points[index][1]) * world_size.y)
		if index < points.size() - 1:
			tool.place_at(at)
		else:
			tool.pointer_moved.emit(at)
	var card := editor.draw_readout().card()
	await _until(func() -> bool: return card.visible and card.readout_text().contains("PI "), "first_hour: no read-out came")
	await _frames(20)
	await _shot_png("first_hour_drawing", "first_hour")
	tool.remove_last()
	await tool.finish()
	await _until(func() -> bool: return editor.is_active(), "first_hour: the design was not made")
	var dialog := _shell.run_compute().dialog()
	_shell.ribbon().set_active_tab(Ribbon.TAB_ANIMATE)
	_shell.ribbon().button(Ribbon.CMD_RUNS_COMPUTE).pressed.emit()
	await _until(func() -> bool: return dialog.visible and not dialog.add_vehicle_button().disabled, "first_hour: no vehicle is offered")
	await _frames(10)
	dialog.add_vehicle_button().show_popup()
	await _frames(10)
	await _shot_png("first_hour_compute", "first_hour")
	dialog.add_vehicle_button().get_popup().hide()
	dialog.hide()


## T-176: the design starts in each preset: the New project dialog with the templates `template.list` gives and the template start
## chosen, the Draw design tool part-way through a drawing, and the CSV dialog for an import into the derived design and an export of it.
## Nothing is created: the dialogs are dismissed and the drawing is cancelled.
func _capture_design_start() -> void:
	var block: Dictionary = _scenario.design_start
	var editor: AlignmentEditor = _main.alignment_editor()
	var design_id := await _derive_first_import(editor)
	if design_id.is_empty():
		_errors.append("design_start: no imported alignment could be derived into a design")
		return
	_shell.set_chrome_visible(true)
	var listed := await Backend.request("template.list", {})
	if listed.type != "res":
		_errors.append("design_start: template.list was refused")
		return
	var templates: Array = listed.result.get("templates", [])
	var files := _shell.project_files()
	var camera_manager: CameraManager = _main.camera_manager()
	for preset: String in block["presets"]:
		_shell.apply_preset(StringName(preset))
		Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
		await _frames(10)
		var dialog := files.new_project_dialog()
		dialog.set_templates(templates)
		dialog.select_start(NewProjectDialog.START_TEMPLATE)
		dialog.show_dialog()
		await _frames(10)
		await _shot_png("design_start_%s_new_project" % preset, "design_start")
		dialog.dismiss()
		await _frames(2)
		camera_manager.fly_to(PackedFloat64Array([0.0, 0.0, 0.0]))
		var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
		rig.set_view(_DRAG_VIEW_YAW, _DRAG_VIEW_PITCH, _DRAG_VIEW_DISTANCE_M)
		if not await _await_still_camera(camera_manager.active_camera()):
			_errors.append("design_start %s: the camera did not come to rest within %.0f s" % [preset, _DRAG_STILL_TIMEOUT_S])
			return
		editor.start_drawing()
		var tool := editor.draw_tool()
		var world_size := Vector2(_main.world_viewport().size)
		for pair: Array in block["draw_points"]:
			if not tool.place_at(Vector2(float(pair[0]) * world_size.x, float(pair[1]) * world_size.y)):
				_errors.append("design_start %s: the point %s missed the drawing plane" % [preset, str(pair)])
		await _frames(10)
		_record_check("design_start", "design_start_%s_drawing" % preset, tool.point_count() == (block["draw_points"] as Array).size(),
			{"points": tool.point_count(), "params": tool.request_params()})
		await _shot_png("design_start_%s_drawing" % preset, "design_start")
		tool.cancel()
		await _frames(2)
		var csv := editor.csv_dialog()
		csv.open_import(design_id)
		await _frames(10)
		await _shot_png("design_start_%s_csv_import" % preset, "design_start")
		csv.hide()
		csv.open_export(design_id)
		await _frames(10)
		await _shot_png("design_start_%s_csv_export" % preset, "design_start")
		csv.hide()
		await _frames(2)


## T-178: the parallel track of the capture (scenario `parallel_track`). A design is derived from the first imported alignment and a
## parallel track is added to it through the Add parallel track dialog. In each preset four pictures are taken: the double track with
## the reference in edit mode, the derived track's Inspector, the tooltip of a locked handle of the derived track, and a drag of the
## reference's PI with the derived track following it, mid-drag and after the commit. The commit is undone after each preset.
func _capture_parallel_track() -> void:
	var block: Dictionary = _scenario.parallel_track
	var editor: AlignmentEditor = _main.alignment_editor()
	var reference := await _derive_first_import(editor)
	if reference.is_empty():
		_errors.append("parallel_track: no imported alignment could be derived into a design")
		return
	_shell.set_chrome_visible(true)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, reference)
	await _frames(2)
	var dialog := editor.parallel_dialog()
	await dialog.open_for(reference)
	dialog.side_choice().select(0 if int(block["side"]) > 0 else 1)
	dialog.spacing_field().set_value(float(block["spacing_m"]))
	if not await dialog.submit():
		_errors.append("parallel_track: the track was refused: %s" % dialog.error_text())
		dialog.hide()
		return
	var derived := ""
	var deadline := Time.get_ticks_msec() + int(_DRAG_COMMIT_TIMEOUT_S * 1000.0) * 4
	while Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
		if editor.is_active() and editor.design_id() != reference and editor.parallel_tracks().has_track(reference):
			derived = editor.design_id()
			break
	_record_check("parallel_track", "parallel_track_added", not derived.is_empty(), {"reference": reference, "derived": derived})
	if derived.is_empty():
		_errors.append("parallel_track: the added track was not opened in edit mode beside its reference")
		return
	for preset: String in block["presets"]:
		await _parallel_in_preset(preset, editor, block, reference, derived)


## Coroutine. One preset of the parallel track: the four pictures and the drag.
func _parallel_in_preset(preset: String, editor: AlignmentEditor, block: Dictionary, reference: String, derived: String) -> void:
	_shell.apply_preset(StringName(preset))
	var index := int(block["pi_index"])
	# The double track, with the reference in edit mode and the derived track drawn beside it. Both tracks load through the pipelined
	# build, whose frames are timed (T-196).
	Session.selection().select(SelectionState.KIND_ALIGNMENT, reference)
	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	var entered := await editor.enter(reference)
	_recording_frames = false
	if not entered:
		_errors.append("parallel_track %s: the reference could not be opened in the editor" % preset)
		return
	var load_stats := frame_stats(_frame_ms)
	_record_check("parallel_track", "parallel_track_%s_load_frames" % preset, true, {
		"frames": load_stats["frames"], "frame_p95_ms": load_stats["p95_ms"], "frame_max_ms": load_stats["max_ms"]})
	print("capture: parallel_track %s  load: %d frames, p95=%.2f max=%.2f ms" % [preset, load_stats["frames"], load_stats["p95_ms"], load_stats["max_ms"]])
	if not await _parallel_view(editor, index, float(block["distance_m"]), preset):
		return
	_record_check("parallel_track", "parallel_track_%s_double_track_corridors" % preset, true, {"corridors": _corridor_census()})
	await _shot_png("parallel_track_%s_double_track" % preset, "parallel_track")
	# The derived track: its Inspector, and the tooltip of its locked handle.
	Session.selection().select(SelectionState.KIND_ALIGNMENT, derived)
	if not await editor.enter(derived):
		_errors.append("parallel_track %s: the derived track could not be opened in the editor" % preset)
		return
	if not await _parallel_view(editor, index, float(block["distance_m"]), preset):
		return
	await _frames(10)
	var section := editor.derived_section()
	var shown := section != null and section.is_visible_in_tree()
	_record_check("parallel_track", "parallel_track_%s_inspector" % preset, shown, {"source": section.source_text() if section != null else ""})
	await _shot_png("parallel_track_%s_inspector" % preset, "parallel_track")
	var handles := editor.handles()
	var at := _window_point(handles.screen_position(index))
	_move_pointer(at, at - Vector2(30.0, 0.0))
	# The backend answers `design.reference_station` after any track chunks it is still sending, so the wait is the commit's.
	var hover_deadline := Time.get_ticks_msec() + int(_PARALLEL_COMMIT_TIMEOUT_S * 1000.0)
	while editor.cross_reference().get("index", -1) != index and Time.get_ticks_msec() < hover_deadline:
		await get_tree().process_frame
	await _frames(4)
	var tip := editor.card().readout_text()
	var mapped: bool = int(editor.cross_reference().get("index", -1)) == index
	_record_check("parallel_track", "parallel_track_%s_tooltip" % preset, handles.is_locked() and tip.contains(handles.lock_reason()) and mapped,
		{"card": tip, "cross_reference": editor.cross_reference()})
	await _shot_png("parallel_track_%s_tooltip" % preset, "parallel_track")
	_move_pointer(at + Vector2(200.0, 120.0), at)
	await _frames(2)
	# A drag of the reference's PI, with the derived track following on the commit.
	Session.selection().select(SelectionState.KIND_ALIGNMENT, reference)
	if not await editor.enter(reference):
		_errors.append("parallel_track %s: the reference could not be opened again" % preset)
		return
	if not await _parallel_view(editor, index, float(block["distance_m"]) * 2.0, preset):
		return
	var camera := handles.camera()
	var start_e := editor.session().plan_e(index)
	var patches_before := editor.parallel_tracks().patch_count()
	var loads_before := editor.parallel_tracks().load_count()
	var commit_before := editor.last_commit_ms()
	var press := _window_point(handles.screen_position(index))
	var metres_per_px := handles.metres_per_pixel(camera, Origin.local_of(editor.session().world_position64(index)))
	var scale := _view_scale()
	var target := press + Vector2(float(block["drag_east_m"]) / metres_per_px, 0.0) * scale
	_send_button(MOUSE_BUTTON_LEFT, true, press)
	await _frames(2)
	var last := press
	for step in 20:
		var point := press.lerp(target, float(step + 1) / 20.0)
		_move_pointer(point, last)
		last = point
		await _frames(2)
	await _frames(20)
	await _shot_png("parallel_track_%s_drag" % preset, "parallel_track")
	_send_button(MOUSE_BUTTON_LEFT, false, last)
	# The commit waits for the derived track's span too; the chunks after it follow in the background (T-196).
	var commit_deadline := Time.get_ticks_msec() + int(_PARALLEL_COMMIT_TIMEOUT_S * 1000.0)
	while (editor.last_commit_ms() == commit_before or editor.is_patching()) and Time.get_ticks_msec() < commit_deadline:
		await get_tree().process_frame
	# The derived track's chunks after its span, and the design's tail, are read again after the commit (T-196): their frames are timed.
	var refresh_started := Time.get_ticks_msec()
	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	while (editor.parallel_tracks().is_refreshing_any() or editor.is_refreshing_tail()) and Time.get_ticks_msec() < commit_deadline:
		await get_tree().process_frame
	_recording_frames = false
	var refresh_stats := frame_stats(_frame_ms)
	var refresh_ms := Time.get_ticks_msec() - refresh_started
	await _frames(20)
	# The same view at rest, to tell the drawing's own frame time from the refresh's.
	_frame_ms.clear()
	_last_frame_usec = 0
	_recording_frames = true
	await _frames(60)
	_recording_frames = false
	var rest_stats := frame_stats(_frame_ms)
	var followed := editor.parallel_tracks().patch_count() + editor.parallel_tracks().load_count() > patches_before + loads_before
	_record_check("parallel_track", "parallel_track_%s_follow" % preset, editor.last_commit_ms() != commit_before and followed, {
		"commit_ms": editor.last_commit_ms(), "commit_stages": editor.last_commit_stages(),
		"derived_patches": editor.parallel_tracks().patch_count() - patches_before,
		"derived_deferred": editor.parallel_tracks().deferred_count(), "derived_loads": editor.parallel_tracks().load_count() - loads_before,
		"refresh_ms": refresh_ms, "refresh_frames": refresh_stats["frames"], "refresh_frame_p95_ms": refresh_stats["p95_ms"],
		"refresh_frame_max_ms": refresh_stats["max_ms"], "rest_frame_p50_ms": rest_stats["p50_ms"], "rest_frame_p95_ms": rest_stats["p95_ms"],
		"corridors": _corridor_census()})
	print("capture: parallel_track %s  commit %.1f ms; refresh after it %d ms, %d frames, p95=%.2f max=%.2f ms; at rest p50=%.2f p95=%.2f ms" % [
		preset, editor.last_commit_ms(), refresh_ms, refresh_stats["frames"], refresh_stats["p95_ms"], refresh_stats["max_ms"],
		rest_stats["p50_ms"], rest_stats["p95_ms"]])
	await _shot_png("parallel_track_%s_follow" % preset, "parallel_track")
	if editor.last_commit_ms() == commit_before:
		_errors.append("parallel_track %s: the release made no commit" % preset)
		return
	await Session.undo()
	var undo_deadline := Time.get_ticks_msec() + int(_PARALLEL_COMMIT_TIMEOUT_S * 1000.0)
	while (editor.session().plan_e(index) != start_e or editor.is_patching()) and Time.get_ticks_msec() < undo_deadline:
		await get_tree().process_frame
	# The undo's companion reload ends after the reference's own patch; the next preset waits for it.
	await _frames(10)
	if editor.session().plan_e(index) != start_e:
		_errors.append("parallel_track %s: the undo did not bring PI %d back" % [preset, index])


## T-195: a structure placed with the Structure tool (scenario `structures`). A design is derived from the first import; the range is
## the first stretch of `range_m` with ground under all of it. In each preset: the ghost between the two clicks, the placed structure
## in 3D, the profile in edit mode with its structure and the Structures band, and the Inspector's Structures section. The placement is
## undone after each preset.
func _capture_structures() -> void:
	var block: Dictionary = _scenario.structures
	var design := await _derive_first_import(_main.alignment_editor())
	if design.is_empty():
		_errors.append("structures: no imported alignment could be derived into a design")
		return
	var table: AlignmentTable = await Session.fetch_alignment_table(design, 1.0)
	if table == null:
		_errors.append("structures: the design's track could not be read")
		return
	var range_m := float(block["range_m"])
	var s_from := await _structure_start(design, table, range_m, float(block["fallback_offset_m"]))
	_record_check("structures", "structures_range", true, {"design": design, "s_from": s_from, "s_to": s_from + range_m})
	for preset: String in block["presets"]:
		await _structures_in_preset(preset, block, design, table, s_from, s_from + range_m)


## Coroutine. The whole-10-m station that starts the stretch of `range_m` where the track stands highest above the ground: of the
## stretches with ground under all of it, the one whose lowest clearance (rail minus ground) is the largest. The design's start plus
## `fallback_m` when no stretch has ground under all of it.
func _structure_start(design: String, table: AlignmentTable, range_m: float, fallback_m: float) -> float:
	var profile: Dictionary = await Session.fetch_ground_profile(design, 10.0)
	var stations: PackedFloat64Array = profile.get("station", PackedFloat64Array())
	var ground: PackedFloat64Array = profile.get("ground_h", PackedFloat64Array())
	var rail: PackedFloat64Array = profile.get("rail_h", PackedFloat64Array())
	var best := NAN
	var best_clearance := -INF
	for i in stations.size():
		var start := ceilf(stations[i] / 10.0) * 10.0
		var lowest := INF
		var covered := false
		for j in range(i, stations.size()):
			if is_nan(ground[j]):
				break
			lowest = minf(lowest, rail[j] - ground[j])
			if stations[j] >= start + range_m:
				covered = true
				break
		if covered and lowest > best_clearance:
			best_clearance = lowest
			best = start
	return best if not is_nan(best) else ceilf(table.station_start() / 10.0) * 10.0 + fallback_m


## Coroutine. One preset of the structures: the four pictures, then the undo.
func _structures_in_preset(preset: String, block: Dictionary, design: String, table: AlignmentTable, s_from: float, s_to: float) -> void:
	var editor: StructureEditor = _main.structure_editor()
	_shell.apply_preset(StringName(preset))
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_CONSTRUCT)
	_shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design)
	var opacity := Session.layers().opacity(TerrainField.LAYER_ID)
	Session.layers().set_opacity(TerrainField.LAYER_ID, float(block["terrain_opacity"]) / 100.0)
	await _frames(2)
	# The view: from the side of the range, a little above it, so the deck, the piers and the ground under them show.
	var middle := (s_from + s_to) * 0.5
	var along := table.position_at(s_to) - table.position_at(s_from)
	var side := Vector3(-along.z, 0.0, along.x).normalized()
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.fly_to(table.position64_at(middle))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(atan2(side.x, side.z), _STRUCTURE_VIEW_PITCH, float(block["distance_m"]))
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("structures %s: the camera did not come to rest within %.0f s" % [preset, _DRAG_STILL_TIMEOUT_S])
		return
	# The ghost: the first click, then the pointer along the track to the end.
	if not await editor.start(String(block["family"]), design):
		_errors.append("structures %s: the Structure tool could not start on the design" % preset)
		return
	var tool := editor.tool()
	await tool.click_station(s_from)
	for step in 20:
		tool.hover_station(roundf(lerpf(s_from + 50.0, s_to, float(step + 1) / 20.0)))
		await _frames(2)
	await _wait_until(func() -> bool: return float((tool.last_preview().get("layout", {}) as Dictionary).get("s_to", 0.0)) == s_to, 10.0)
	await _frames(6)
	var layout: Dictionary = tool.last_preview().get("layout", {})
	_record_check("structures", "structures_%s_ghost" % preset, tool.ghost().visible and float(layout.get("s_to", 0.0)) == s_to, {
		"ghost_updates": tool.ghost_update_count(), "spans": layout.get("spans", []), "warnings": layout.get("warnings", []),
		"prompt": tool.prompt()})
	await _shot_png("structures_%s_ghost" % preset, "structures")
	# The second click places it.
	var placed: IpcEnvelope = await tool.click_station(s_to)
	if placed == null or placed.type != "res":
		_errors.append("structures %s: the structure was refused: %s" % [preset, tool.last_sentence()])
		tool.cancel()
		return
	await _wait_until(func() -> bool: return editor.meshes().structure_ids().size() == 1, 20.0)
	await _frames(10)
	_record_check("structures", "structures_%s_placed" % preset, editor.meshes().structure_ids().size() == 1, {
		"rows": editor.rows(), "mesh_fetches": editor.meshes().fetch_count()})
	await _shot_png("structures_%s_placed" % preset, "structures")
	Session.layers().set_opacity(TerrainField.LAYER_ID, opacity)
	# The profile in edit mode: the deck, the piers and the Structures band.
	var alignment_editor: AlignmentEditor = _main.alignment_editor()
	if not await alignment_editor.enter(design):
		_errors.append("structures %s: the design could not be opened in the editor" % preset)
		return
	_shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
	var profile := _shell.profile_panel()
	await _wait_until(func() -> bool: return (profile.profile().get("structures", []) as Array).size() == 1 \
		and (profile.design_bands().get("structures", []) as Array).size() == 1, 20.0)
	profile.set_window_index(0)
	_put_cursor_at(profile, middle)
	await _frames(20)
	var piers := 0
	for row: Dictionary in profile.profile().get("structures", []):
		piers += (row.get("piers", []) as Array).size()
	_record_check("structures", "structures_%s_profile" % preset,
		profile.drawn_structure_lines() > 0 and profile.strip().structure_bars().size() == 1, {
			"structure_lines": profile.drawn_structure_lines(), "band_bars": profile.strip().structure_bars().size(), "piers": piers})
	await _shot_png("structures_%s_profile" % preset, "structures")
	# The Inspector's Structures section, under the design's rows.
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design)
	await _frames(10)
	var section := editor.section()
	if section != null:
		var scroll: Node = section.get_parent()
		while scroll != null and not (scroll is ScrollContainer):
			scroll = scroll.get_parent()
		if scroll != null:
			(scroll as ScrollContainer).ensure_control_visible(section)
		await _frames(4)
	_record_check("structures", "structures_%s_inspector" % preset, section != null and section.rows().size() == 1, {
		"shown": section != null and section.is_visible_in_tree()})
	await _shot_png("structures_%s_inspector" % preset, "structures")
	alignment_editor.leave()
	await Session.undo()
	await _wait_until(func() -> bool: return editor.rows().is_empty() and editor.meshes().structure_ids().is_empty(), 20.0)
	if not editor.rows().is_empty():
		_errors.append("structures %s: the undo did not remove the structure" % preset)



## T-257: structures placed with the Structure tool and their parameters on a built project (scenario `structures_authoring`): each
## placement's two clicks, the first on its side of the track, then one picture of each from its own view, with its layout's
## headwalls, posts and backfill recorded; then the Inspector's edit form of one of them beside the tool's parameter card. Every
## placement is undone at the end.
func _capture_structures_authoring() -> void:
	var block: Dictionary = _scenario.structures_authoring
	var editor: StructureEditor = _main.structure_editor()
	_shell.apply_preset(StringName(String(block["preset"])))
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_CONSTRUCT)
	_shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
	await editor.refresh()
	var design := ""
	for row: Dictionary in editor.rows():
		if String(row.get("name", "")) == String(block["design_of"]):
			design = String(row.get("alignment_id", ""))
	if design.is_empty():
		_errors.append("structures_authoring: no structure named '%s' to find the design by" % String(block["design_of"]))
		return
	var table: AlignmentTable = await Session.fetch_alignment_table(design, 1.0)
	if table == null:
		_errors.append("structures_authoring: the design's track could not be read")
		return
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design)
	var opacity := Session.layers().opacity(TerrainField.LAYER_ID)
	Session.layers().set_opacity(TerrainField.LAYER_ID, float(block["terrain_opacity"]) / 100.0)
	var before := editor.rows().size()
	var meshes_before := editor.meshes().structure_ids().size()
	var placed_ids: Array[String] = []
	for placement: Dictionary in block["placements"]:
		var shot := String(placement["shot"])
		if not await editor.start(String(placement["family"]), design):
			_errors.append("structures_authoring %s: the Structure tool could not start with %s" % [shot, placement["family"]])
			placed_ids.append("")
			continue
		var tool := editor.tool()
		await tool.click_station(float(placement["s_from"]), float(placement["click_side"]))
		await tool.hover_station(float(placement["s_to"]))
		var sent := tool.parameters()
		var placed: IpcEnvelope = await tool.click_station(float(placement["s_to"]))
		if placed == null or placed.type != "res":
			_errors.append("structures_authoring %s: the structure was refused: %s" % [shot, tool.last_sentence()])
			tool.cancel()
			placed_ids.append("")
			continue
		placed_ids.append(String(placed.result.get("structure_id", "")))
		_record_check("structures_authoring", "%s_placed" % shot, true, {"family": placement["family"], "parameters": sent})
	var placed_count := placed_ids.size() - placed_ids.count("")
	await _wait_until(func() -> bool: return editor.meshes().structure_ids().size() >= meshes_before + placed_count, 30.0)
	await _frames(10)
	for index in placed_ids.size():
		var placement: Dictionary = block["placements"][index]
		var id := placed_ids[index]
		if id.is_empty():
			continue
		var shot := String(placement["shot"])
		var got: IpcEnvelope = await Backend.request("structure.get", {"id": id})
		var layout: Dictionary = got.result.get("layout", {}) if got != null and got.type == "res" and got.result.get("layout") is Dictionary else {}
		await _view_placement(table, placement)
		await _frames(20)
		_record_check("structures_authoring", shot, editor.meshes().structure_ids().has(id), {
			"headwalls": layout.get("headwalls", []), "posts": (layout.get("posts", []) as Array).size(),
			"backfill_m3": layout.get("backfill_m3"), "warnings": layout.get("warnings", []), "s_from": layout.get("s_from"),
			"s_to": layout.get("s_to")})
		await _shot_png(shot, "structures_authoring")
	if not (block["section_shots"] as Array).is_empty():
		await _structures_section_pictures(design, block["section_shots"])
	var edit := int(block["edit"])
	if edit >= 0 and edit < placed_ids.size() and not placed_ids[edit].is_empty():
		await _view_placement(table, block["placements"][edit])
		await _structures_edit_picture(editor, design, block["placements"][edit], placed_ids[edit])
	Session.layers().set_opacity(TerrainField.LAYER_ID, opacity)
	for id: String in placed_ids:
		if not id.is_empty():
			await Session.undo()
	await _wait_until(func() -> bool: return editor.rows().size() == before, 20.0)
	if editor.rows().size() != before:
		_errors.append("structures_authoring: the undos did not remove the placed structures")


## Coroutine. T-262: the design's corridor built, then the cross-section panel at each section shot's station, with the parts of the
## structures the section cuts filled by material and named in the legend; one picture each, and the panel hidden again after.
func _structures_section_pictures(design: String, shots: Array) -> void:
	var corridor: CorridorEditor = _main.corridor_editor()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design)
	var built: IpcEnvelope = await corridor.build(design)
	if built == null or built.type != "res":
		_errors.append("structures_authoring: the corridor could not be built: %s" % (str(built.error) if built != null else "nothing sent"))
		return
	await corridor.set_panel_shown(true)
	var view := corridor.view()
	for entry: Dictionary in shots:
		var station := float(entry["station"])
		var shot := String(entry["shot"])
		await view.request_station(station)
		var shown := func() -> bool: return absf(view.station() - station) < 0.5 and not view.drawn_structures().is_empty()
		await _wait_until(shown, 20.0)
		view.fit()
		await _frames(30)
		var parts := view.drawn_structures().map(func(part: Dictionary) -> String: return "%s %s" % [part["part"], part["material"]])
		var legend := view.legend_rows().map(func(row: Dictionary) -> String: return String(row["shown"]))
		_record_check("structures_authoring", shot, not parts.is_empty() and not legend.is_empty(),
			{"station": station, "parts": parts, "legend": legend})
		await _shot_png(shot, "structures_authoring")
	await corridor.set_panel_shown(false)


## Coroutine. The orbit camera on a placement's view: its station on `table` (the track's rows, base-relative), seen from its side,
## turned towards the track's direction, at its pitch and distance.
func _view_placement(table: AlignmentTable, placement: Dictionary) -> void:
	var station := float(placement["view_station"])
	var ahead := table.position_at(minf(station + 1.0, table.station_end()))
	var along := (ahead - table.position_at(maxf(station - 1.0, table.station_start()))).normalized()
	var left := Vector3(along.z, 0.0, -along.x)
	var angle := deg_to_rad(float(placement["view_angle_deg"]))
	var looking := left * float(placement["view_side"]) * cos(angle) + along * sin(angle)
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.fly_to(table.position64_at(station))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(atan2(looking.x, looking.z), float(placement["pitch"]), float(placement["distance_m"]))
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("structures_authoring %s: the camera did not come to rest within %.0f s" % [String(placement["shot"]),
			_DRAG_STILL_TIMEOUT_S])


## Coroutine. The Inspector's edit form of the structure `id` with its ghost, beside the tool's card of the same family: the end moved
## 20 m on, then the edit cancelled.
func _structures_edit_picture(editor: StructureEditor, design: String, placement: Dictionary, id: String) -> void:
	var shot := "%s_edit" % String(placement["shot"])
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design)
	await _wait_until(func() -> bool: return editor.section() != null and editor.section().edit_button(id) != null, 10.0)
	var section := editor.section()
	if section == null or section.edit_button(id) == null:
		_errors.append("structures_authoring %s: the Inspector has no Edit for the structure" % shot)
		return
	section.edit_button(id).pressed.emit()
	await _wait_until(func() -> bool: return editor.editing() == id, 10.0)
	var form := section.edit_form()
	form.to_field().set_value(form.s_to() + 20.0)
	form.to_field().value_edited.emit(form.s_to())
	await _wait_until(func() -> bool: return editor.tool().ghost().visible, 10.0)
	var scroll: Node = section.get_parent()
	while scroll != null and not (scroll is ScrollContainer):
		scroll = scroll.get_parent()
	if scroll != null:
		(scroll as ScrollContainer).ensure_control_visible(form)
	await _frames(20)
	_record_check("structures_authoring", shot, editor.editing() == id and form.is_visible_in_tree() and editor.tool().ghost().visible, {
		"s_from": form.s_from(), "s_to": form.s_to(), "parameters": form.parameters().values(), "prompt": editor.tool().prompt()})
	await _shot_png(shot, "structures_authoring")
	form.cancelled.emit()
	await _frames(4)
	if not await editor.start(String(placement["family"]), design):
		return
	await _frames(20)
	_record_check("structures_authoring", "%s_card" % String(placement["shot"]), editor.card_shown(), {
		"specs": editor.parameter_form().specs().size(), "side_from_click": editor.parameter_form().side_from_click()})
	await _shot_png("%s_card" % String(placement["shot"]), "structures_authoring")
	editor.tool().cancel()


## T-203 Part B: the cross-section's gauge outline and an infringing object's cut, in each preset. The example heavy-rail
## pack is imported with its outline widened to `half_width_m` (round values made up for the picture, as the checks capture
## raises a radius), catenary and a platform are placed over `range_m` on `side`, a single-track section is built over the
## design, the checks are run, and the cross-section panel is opened at the first gauge issue in the range. The panel's
## outline and cuts are read and recorded with each picture.
func _capture_cross_section_gauge() -> void:
	var block: Dictionary = _scenario.cross_section_gauge
	var checks := _shell.checks()
	checks.set_auto_run_delay(-1.0)
	var editor: AlignmentEditor = _main.alignment_editor()
	var design := await _open_first_design(editor, "cross_section_gauge")
	if design.is_empty():
		return
	var text := FileAccess.get_file_as_string(ProjectSettings.globalize_path("res://").path_join(_EXAMPLE_PACK_PATH).simplify_path())
	var imported := await checks.import_pack(_widened_outline(text, float(block["half_width_m"])), ChecksSession.DEFAULT_MODE)
	if imported == null or imported.type != "res":
		_errors.append("cross_section_gauge: the widened pack was refused: %s" % (str(imported.error) if imported != null else "no reply"))
		return
	var range_m: Array = block["range_m"]
	var side := int(block["side"])
	for rule: String in ["example_catenary", "example_platform"]:
		var spec := {"kind": "rule", "rule": rule, "inputs": {"tracks": [{"design": design, "s_from": float(range_m[0]), "s_to": float(range_m[1])}], "side": side}}
		var made := await Backend.request("generator.create", {"kind": "rule", "ref": "", "spec": spec})
		if made == null or made.type != "res":
			_errors.append("cross_section_gauge: %s could not be placed: %s" % [rule, str(made.error) if made != null else "no reply"])
			return
	await _wait_until(func() -> bool: return CorridorEditor.station_range(design).y > 0.0, 20.0)
	var corridor: CorridorEditor = _main.corridor_editor()
	var section_ref := ""
	var listed := await Backend.request("section.list", {})
	for row: Dictionary in (listed.result if listed.type == "res" else {}).get("sections", []):
		if String(row.get("name", "")) == "heavy_rail_ballasted_single":
			section_ref = String(row.get("section_ref", ""))
	if section_ref.is_empty():
		_errors.append("cross_section_gauge: no section is named heavy_rail_ballasted_single")
		return
	var whole := CorridorEditor.station_range(design)
	var assigned := await Backend.request("section.assign", {"design_id": design, "regions": [{"station_from": whole.x, "station_to": whole.y, "section_ref": section_ref, "bindings": {}}]})
	if assigned.type != "res":
		_errors.append("cross_section_gauge: the section could not be assigned: %s" % str(assigned.error))
		return
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design)
	var built: IpcEnvelope = await corridor.build(design)
	if built == null or built.type != "res":
		_errors.append("cross_section_gauge: the corridor could not be built: %s" % (str(built.error) if built != null else "nothing sent"))
		return
	await checks.run_checks()
	await _wait_until(func() -> bool: return not checks.is_stale(), _DRAG_COMMIT_TIMEOUT_S)
	var station := NAN
	for item: Dictionary in checks.issues():
		var at := 0.5 * (float(item.get("s_from", 0.0)) + float(item.get("s_to", 0.0)))
		if String(item.get("check", "")) == "clearance.gauge" and at >= float(range_m[0]) and at <= float(range_m[1]):
			station = at
			break
	if is_nan(station):
		_errors.append("cross_section_gauge: the checks found no gauge issue in the range")
		return
	for preset: String in block["presets"]:
		_shell.apply_preset(StringName(preset))
		_shell.set_chrome_visible(true)
		_shell.ribbon().set_active_tab(Ribbon.TAB_CONSTRUCT)
		await corridor.set_panel_shown(true)
		var view := corridor.view()
		await view.request_station(station)
		view.fit()
		await _frames(30)
		var outline := view.drawn_gauge()
		var cuts := view.drawn_cuts()
		var infringing := 0
		for cut: Dictionary in cuts:
			if bool(cut.get("infringes", false)):
				infringing += 1
		await _shot_png("cross_section_gauge_%s" % preset, "cross_section_gauge")
		_record_check("cross_section_gauge", "cross_section_gauge_%s" % preset, outline.size() >= 3 and infringing > 0, {
			"station": station, "outline": outline.size(), "cuts": cuts.size(), "infringing": infringing})
	corridor.set_panel_shown(false)


## The pack's text with its example outline widened: `half` at the points that bound the track's clearance, and
## `half - 0.3` at the two upper shoulders. The text is unchanged when it has no example outline.
static func _widened_outline(text: String, half: float) -> String:
	var start := text.find("example_outline:")
	var closing := "[-1.5, 0.6]"
	var end := text.find(closing)
	if start < 0 or end < 0:
		return text
	end += closing.length()
	var wide := "%.2f" % half
	var narrow := "%.2f" % (half - 0.3)
	var outline := "\n".join([
		"example_outline:",
		"    - [-%s, 0.1]" % wide,
		"    - [%s, 0.1]" % wide,
		"    - [%s, 0.6]" % wide,
		"    - [%s, 1.1]" % wide,
		"    - [%s, 3.6]" % wide,
		"    - [%s, 4.6]" % narrow,
		"    - [-%s, 4.6]" % narrow,
		"    - [-%s, 3.6]" % wide,
		"    - [-%s, 1.1]" % wide,
		"    - [-%s, 0.6]" % wide,
	])
	return text.substr(0, start) + outline + text.substr(end)


## T-279: the sleepers, fastenings and rails of each type close up (scenario `track_detail`), on one design whose section regions choose
## them, and a view along the track. The corridor follows the section change by itself, so the pictures also show that it does.
func _capture_track_detail() -> void:
	var block: Dictionary = _scenario.track_detail
	Session.view().set_look(StringName(block["look"]))
	var design := await _derive_longest_import(_main.alignment_editor())
	if design.is_empty():
		_errors.append("track_detail: no imported alignment could be derived into a design")
		return
	var tracks: ParallelTracks = _main.drawn_tracks()
	await _wait_until(func() -> bool: return tracks.has_track(design) and tracks.corridor(design).settled(), 60.0)
	if not tracks.has_track(design):
		_errors.append("track_detail: the design is not drawn")
		return
	var corridor: TrackCorridor = tracks.corridor(design)
	_main.corridor().visible = false  # the import lies in the design's place
	var section_ref := ""
	var listed := await Backend.request("section.list", {})
	for row: Dictionary in (listed.result if listed.type == "res" else {}).get("sections", []):
		if String(row.get("name", "")) == String(block["section"]):
			section_ref = String(row.get("section_ref", ""))
	var types: Array = block["types"]
	var start := float(block["start_m"])
	var length := float(block["length_m"])
	var regions := []
	for i in types.size():
		regions.append({"station_from": start + i * length, "station_to": start + (i + 1) * length, "section_ref": section_ref,
			"parameter_overrides": types[i]["overrides"]})
	var assigned := await Backend.request("section.assign", {"design_id": design, "regions": regions})
	if assigned.type != "res":
		_errors.append("track_detail: the regions could not be assigned: %s" % str(assigned.error))
		return
	await _wait_until(func() -> bool: return corridor.ranges().size() >= types.size() and corridor.settled(), 60.0)
	var table: AlignmentTable = await Session.fetch_alignment_table(design, 1.0)
	if table == null:
		_errors.append("track_detail: the design's track could not be read")
		return
	for i in types.size():
		await _track_detail_picture(corridor, String(types[i]["shot"]), table, start + (i + 0.5) * length, float(block["distance_m"]), float(block["pitch"]), 0.5)
	await _track_detail_picture(corridor, "track_detail_along", table, start + 1.5 * length, 14.0, 0.16, 1.4)


## Coroutine. One picture of the track at `station` from `distance_m`, `turn` radians round from beside it towards along it.
func _track_detail_picture(corridor: TrackCorridor, shot: String, table: AlignmentTable, station: float, distance_m: float, pitch: float, turn: float) -> void:
	_shell.set_chrome_visible(false)
	var along := (table.position_at(station + 1.0) - table.position_at(station - 1.0)).normalized()
	var looking := Vector3(along.z, 0.0, -along.x) * cos(turn) - along * sin(turn)
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.set_mode(CameraManager.Mode.ORBIT)
	camera_manager.fly_to(table.position64_at(station))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(atan2(looking.x, looking.z), pitch, distance_m)
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("track_detail %s: the camera did not come to rest within %.0f s" % [shot, _DRAG_STILL_TIMEOUT_S])
		return
	await _frames(30)
	_record_check("track_detail", shot, corridor.ranges().size() > 1, {
		"station": station, "ranges": corridor.ranges().size(), "sleepers": corridor.sleeper_instance_count(),
		"fastenings": corridor.fastening_count(),
		"draw_calls": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
		"primitives": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME)})
	await _shot_png(shot, "track_detail")


## T-180: the double-track corridor (scenario `double_track_section`). A design is derived from the longest import, PI `cant_pi` gets
## `cant_mm` of cant, a parallel track is added `spacing_m` to its left with a widening row, and the design gets the double-track
## section in two regions meeting at `boundary_m`, the second with a wider formation blended in over `transition_m`. The corridor is built once with Build
## corridor; then, in each preset: the corridor in 3D with the cross-section panel at the most canted station, the profile's Volumes
## row, and the corridor made stale by an edit (grey surfaces, the Layers badge), which is undone.
func _capture_double_track_section() -> void:
	var block: Dictionary = _scenario.double_track_section
	var corridor: CorridorEditor = _main.corridor_editor()
	var design := await _derive_longest_import(_main.alignment_editor())
	if design.is_empty():
		_errors.append("double_track_section: no imported alignment could be derived into a design")
		return
	var cant := {"kind": "set_cant", "pi_index": int(block["cant_pi"]), "cant_mm": float(block["cant_mm"])}
	var canted := await Backend.request("design.edit", {"design_id": design, "edit": cant, "keep_chainage": true})
	if canted.type != "res":
		_errors.append("double_track_section: the cant could not be set: %s" % str(canted.error))
		return
	var rule := {"d": float(block["spacing_m"]), "widening": [{"max_radius_m": 320.0, "e_m": 0.0}, {"max_radius_m": 370.0, "e_m": 0.25}]}
	var parallel := await Backend.request("design.add_parallel", {"reference_id": design, "side": 1, "rule": rule, "name": "Parallel"})
	if parallel.type != "res":
		_errors.append("double_track_section: the parallel track could not be added: %s" % str(parallel.error))
		return
	var other := String(parallel.result.get("design_id", ""))
	await _wait_until(func() -> bool: return CorridorEditor.station_range(design).y > 0.0, 20.0)
	var range_m := CorridorEditor.station_range(design)
	var section_ref := ""
	var listed := await Backend.request("section.list", {})
	for row: Dictionary in (listed.result if listed.type == "res" else {}).get("sections", []):
		if String(row.get("name", "")) == String(block["section"]):
			section_ref = String(row.get("section_ref", ""))
	if section_ref.is_empty():
		_errors.append("double_track_section: no section is named %s" % block["section"])
		return
	var middle := float(block["boundary_m"])
	if not (middle > range_m.x and middle < range_m.y):
		middle = roundf((range_m.x + range_m.y) * 0.5)
	var regions := [
		{"station_from": range_m.x, "station_to": middle, "section_ref": section_ref, "bindings": {"other_track": other}},
		{"station_from": middle, "station_to": range_m.y, "section_ref": section_ref, "bindings": {"other_track": other},
			"parameter_overrides": {"formation_half_width": String(block["formation_half_width"])},
			"transition_m": float(block["transition_m"])},
	]
	var assigned := await Backend.request("section.assign", {"design_id": design, "regions": regions})
	if assigned.type != "res":
		_errors.append("double_track_section: the regions could not be assigned: %s" % str(assigned.error))
		return
	# The build, as Build corridor runs it: the job, its progress, its surfaces and its volumes.
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design)
	_shell.set_chrome_visible(true)
	var started := Time.get_ticks_msec()
	var built: IpcEnvelope = await corridor.build(design)
	var build_ms := Time.get_ticks_msec() - started
	if built == null or built.type != "res":
		_errors.append("double_track_section: the corridor could not be built: %s" % (str(built.error) if built != null else "nothing sent"))
		return
	_record_check("double_track_section", "double_track_section_build", corridor.surfaces().chunk_indices("top").size() > 0, {
		"build_ms": build_ms, "sections": built.result.get("section_count", 0), "chunks": built.result.get("chunk_count", 0),
		"codes": built.result.get("codes", []), "surface_requests": corridor.surfaces().fetch_count(),
		"volume_bins": (corridor.volumes().get("bins", []) as Array).size()})
	print("capture: double_track_section built in %d ms, %d surface requests" % [build_ms, corridor.surfaces().fetch_count()])
	var station := await _most_canted_station(design, int(block["cant_pi"]), range_m)
	var table: AlignmentTable = await Session.fetch_alignment_table(design, 1.0)
	if table == null:
		_errors.append("double_track_section: the design's track could not be read")
		return
	for preset: String in block["presets"]:
		await _double_track_in_preset(preset, block, corridor, design, table, station)
	if bool(block.get("pick_slope", false)):
		await _pick_fill_slope(corridor, design, section_ref, table, range_m, float(block["distance_m"]), float(block["terrain_opacity"]))
	corridor.set_panel_shown(false)


## Coroutine. T-260: the section is copied into the project with its slopes the parameters `fill_slope` and `cut_slope` (a
## built-in names them since T-257; an older text's literal 1:1.5 is made the parameter), the corridor is built again, and a slope, in fill where one has ground, else in cut, is picked in 3D by a ray from above at the slope
## link's middle: the Inspector shows the place and its slope parameter, and the cross-section panel the link. Picture
## `corridor_pick_slope`.
func _pick_fill_slope(corridor: CorridorEditor, design: String, section_ref: String, table: AlignmentTable, range_m: Vector2,
		distance_m: float, terrain_opacity: float) -> void:
	var copied := await Backend.request("section.duplicate", {"section_ref": section_ref, "design_id": design})
	var copy := String(copied.result.get("section_ref", "")) if copied.type == "res" else ""
	var text_reply := await Backend.request("section.get_text", {"section_ref": copy})
	var text := String(text_reply.result.get("text", "")) if text_reply.type == "res" else ""
	var original := text
	for kind: String in ["fill", "cut"]:
		if text.contains("  %s:\n    slope: %s_slope\n" % [kind, kind]):
			continue
		var rule := "  %s:\n    slope: \"1:1.5\"\n" % kind
		if not text.contains(rule) or not text.contains("\nparameters:\n"):
			_errors.append("corridor_pick: the section copy has no %s slope of 1:1.5 to make a parameter" % kind)
			return
		text = text.replace(rule, "  %s:\n    slope: %s_slope\n" % [kind, kind])
		text = text.replace("\nparameters:\n", "\nparameters:\n  %s_slope: \"1:1.5\"\n" % kind)
	if text != original:
		var replaced := await Backend.request("section.replace_text", {"section_ref": copy, "text": text})
		if replaced.type != "res":
			_errors.append("corridor_pick: the section copy could not be changed: %s" % str(replaced.error))
			return
	var built: IpcEnvelope = await corridor.build(design)
	if built == null or built.type != "res":
		_errors.append("corridor_pick: the corridor could not be built again")
		return
	# A station with earthworks and a side in fill, else in cut, and that side's slope link's middle offset (left positive).
	var station := NAN
	var offset := 0.0
	var driver := ""
	var cut := {}
	var seen := {"probes": 0, "earthworks": 0, "fill_sides": 0, "slope_links": 0, "sample": []}
	var probe := ceilf(range_m.x / 50.0) * 50.0 + 100.0
	while probe < range_m.y - 100.0 and is_nan(station) and int(seen["probes"]) < 300:
		seen["probes"] = int(seen["probes"]) + 1
		var reply := await Backend.request("corridor.section", {"design_id": design, "station": probe})
		probe += 50.0
		if reply.type != "res" or (int(reply.result.get("flags", 0)) & (CrossSectionView.FLAG_NO_GROUND | CrossSectionView.FLAG_STRUCTURE)) != 0:
			continue
		seen["earthworks"] = int(seen["earthworks"]) + 1
		var kinds: Array = reply.result.get("daylight_kind", ["", ""])
		for k in 2:
			var kind := String(kinds[k])
			if kind != "fill" and kind != "cut":
				continue
			if kind == "fill":
				seen["fill_sides"] = int(seen["fill_sides"]) + 1
			var index := CrossSectionView.link_for(reply.result, "slope", 1 if k == 0 else -1, NAN)
			if index < 0:
				continue
			seen["slope_links"] = int(seen["slope_links"]) + 1
			var link_drivers: Array = (reply.result.get("link_parameters", []) as Array)[index]
			if (seen["sample"] as Array).is_empty():
				seen["sample"] = link_drivers
			var place := {"station": probe - 50.0, "offset": float(CrossSectionView.link_of(reply.result, index)["offset"]),
				"driver": "%s_slope" % kind}
			if not link_drivers.has(String(place["driver"])):
				continue
			if kind == "fill":
				station = float(place["station"])
				offset = float(place["offset"])
				driver = String(place["driver"])
				break
			if cut.is_empty():
				cut = place
	if is_nan(station) and not cut.is_empty():
		station = float(cut["station"])
		offset = float(cut["offset"])
		driver = String(cut["driver"])
	if is_nan(station):
		_errors.append("corridor_pick: no station has a slope driven by its slope parameter: %s" % JSON.stringify(seen))
		return
	_shell.apply_preset(UiPreset.ENGINEERING)
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_CONSTRUCT)
	await corridor.set_panel_shown(true)
	var along := table.position_at(station + 1.0) - table.position_at(station - 1.0)
	along = Vector3(along.x, 0.0, along.z).normalized()
	var left := Vector3(along.z, 0.0, -along.x)
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.set_mode(CameraManager.Mode.ORBIT)
	var centre := table.position64_at(station)
	var opacity := Session.layers().opacity(TerrainField.LAYER_ID)
	Session.layers().set_opacity(TerrainField.LAYER_ID, terrain_opacity / 100.0)
	# Above the picked slope and steep, so the slope shows over the terrain beside it.
	camera_manager.fly_to(PackedFloat64Array([centre[0] + left.x * offset, centre[1], centre[2] + left.z * offset]))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var looking := (-left * signf(offset) + along * 0.6).normalized()
	rig.set_view(atan2(looking.x, looking.z), 1.0, distance_m)
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("corridor_pick: the camera did not come to rest within %.0f s" % _DRAG_STILL_TIMEOUT_S)
		return
	# The table is base-relative: the ray starts in render space, the origin subtracted.
	var above := Origin.local_of(table.position64_at(station)) + left * offset + Vector3(0.0, 300.0, 0.0)
	var picked := corridor.pick(above, Vector3.DOWN)
	if picked.is_empty():
		_errors.append("corridor_pick: the ray at %.1f m, %.2f m left met no corridor surface" % [station, offset])
		return
	(picked["select"] as Callable).call()
	var loaded := func() -> bool: return corridor.corridor_section() != null and corridor.corridor_section().load_count() > 0
	await _wait_until(loaded, 20.0)
	await _frames(30)
	var detail := Session.selection().detail()
	var shown := corridor.corridor_section()
	var drivers: Array = Array(shown.drivers()) if shown != null else []
	_record_check("corridor_pick", "corridor_pick_slope", String(detail.get("link_code", "")) == "slope" and drivers.has(driver)
		and corridor.surfaces().strip_triangle_count(CorridorSurfaces.SELECTED_STRIP) > 0 and corridor.view().selected_link() >= 0, {
			"station": station, "offset": offset, "detail": detail, "drivers": drivers, "driver": driver, "seen": seen,
			"strip_triangles": corridor.surfaces().strip_triangle_count(CorridorSurfaces.SELECTED_STRIP),
			"view_link": corridor.view().selected_link()})
	await _shot_png("corridor_pick_slope", "corridor_pick")
	Session.layers().set_opacity(TerrainField.LAYER_ID, opacity)
	Session.selection().clear()


## Coroutine. The station of PI `pi_index`'s curve (`design.get`'s `pi_info`, from TS to ST), on a 10 m grid, where the track plane is
## tilted the most and the section has earthworks: ground under it and no structure. The middle of `range_m` when none has.
func _most_canted_station(design: String, pi_index: int, range_m: Vector2) -> float:
	var best := (range_m.x + range_m.y) * 0.5
	var got := await Backend.request("design.get", {"design_id": design})
	if got.type != "res":
		return best
	var info: Array = got.result.get("pi_info", [])
	if pi_index >= info.size():
		return best
	var curve := Vector2(float(info[pi_index].get("ts_m", 0.0)), float(info[pi_index].get("st_m", 0.0)))
	var best_roll := 0.0
	var station := ceilf(curve.x / 10.0) * 10.0
	while station <= curve.y:
		var reply := await Backend.request("corridor.section", {"design_id": design, "station": station})
		var earthworks := reply.type == "res" and (int(reply.result.get("flags", 0)) & (CrossSectionView.FLAG_NO_GROUND | CrossSectionView.FLAG_STRUCTURE)) == 0
		var roll := absf(float(reply.result.get("roll", 0.0))) if earthworks else 0.0
		if roll > best_roll:
			best_roll = roll
			best = station
		station += 10.0
	return best


## Coroutine. One preset of the double-track corridor: three pictures, and the stale corridor's edit undone.
func _double_track_in_preset(preset: String, block: Dictionary, corridor: CorridorEditor, design: String, table: AlignmentTable,
		station: float) -> void:
	_shell.apply_preset(StringName(preset))
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_CONSTRUCT)
	_shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design)
	var opacity := Session.layers().opacity(TerrainField.LAYER_ID)
	Session.layers().set_opacity(TerrainField.LAYER_ID, float(block["terrain_opacity"]) / 100.0)
	await corridor.set_panel_shown(true)
	var view := corridor.view()
	await view.request_station(station)
	view.fit()
	# The view: from the curve's inside, a little ahead along the track and above it, so both tracks' slopes and the cutting show.
	var along := (table.position_at(station + 20.0) - table.position_at(station - 20.0)).normalized()
	var side := Vector3(-along.z, 0.0, along.x).normalized()
	var looking := (side + along * 0.7).normalized()
	var camera_manager: CameraManager = _main.camera_manager()
	var playback: PlaybackController = _main.playback()
	if playback != null and is_instance_valid(playback):
		playback.pause()
		playback.seek_station(station)
	camera_manager.set_mode(CameraManager.Mode.ORBIT)
	camera_manager.fly_to(table.position64_at(station))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(atan2(looking.x, looking.z), _STRUCTURE_VIEW_PITCH, float(block["distance_m"]))
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("double_track_section %s: the camera did not come to rest within %.0f s" % [preset, _DRAG_STILL_TIMEOUT_S])
		return
	await _frames(20)
	var section := view.section()
	var dimensions := view.drawn_dimensions()
	var tilted := 0
	for line: PackedVector2Array in view.drawn_planes():
		if line.size() == 2 and absf(line[1].y - line[0].y) > 0.5:
			tilted += 1
	_record_check("double_track_section", "double_track_section_%s_3d" % preset,
		tilted >= 2 and not dimensions.is_empty() and float(section.get("roll", 0.0)) != 0.0, {
			"station": station, "roll": section.get("roll", 0.0), "planes": view.drawn_planes().size(), "tilted": tilted,
			"dimensions": dimensions.map(func(d: Dictionary) -> String: return String(d.get("text", ""))),
			"footer": view.footer().text, "points": view.drawn_points().size()})
	await _shot_png("double_track_section_%s_3d" % preset, "double_track_section")
	# The profile in edit mode, with the Volumes row at the bottom of the bands.
	var alignment_editor: AlignmentEditor = _main.alignment_editor()
	if not await alignment_editor.enter(design):
		_errors.append("double_track_section %s: the design could not be opened in the editor" % preset)
		return
	_shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
	var profile := _shell.profile_panel()
	profile.set_window_index(0)
	_put_cursor_at(profile, station)
	await _wait_until(func() -> bool: return not corridor.band().drawn_bars().is_empty(), 20.0)
	await _frames(20)
	# T-199's rule: every text of the row is drawn whole, inside the plot.
	var band := corridor.band()
	var plot_right := profile.plot_rect().end.x
	var texts := band.drawn_text()
	var inside := texts.all(func(item: Dictionary) -> bool: return (item["rect"] as Rect2).end.x <= plot_right + 0.5)
	_record_check("double_track_section", "double_track_section_%s_volumes" % preset,
		not band.drawn_bars().is_empty() and texts.size() >= 2 and inside and band.dropped_text().is_empty(), {
		"bars": band.drawn_bars().size(), "haul_points": band.drawn_haul().size(), "bar_scale_m3": band.drawn_scale(),
		"texts": texts.map(func(item: Dictionary) -> String: return "%s (%.0f px)" % [item["text"], (item["rect"] as Rect2).size.x]),
		"dropped": Array(band.dropped_text()), "plot_width": profile.plot_rect().size.x})
	await _shot_png("double_track_section_%s_volumes" % preset, "double_track_section")
	# T-199 item 6: the floating Cross-section card, folded to its header with its control to open it again. At this window the card is
	# taller than the fold threshold (corridor_editor FLOATING_COLLAPSE_BELOW_PX), so the card's own Fold control is pressed, as a user would.
	if bool(block.get("expect_collapsed", false)):
		var card := corridor.dock()
		var fold := card.find_child("Collapse", true, false) as Button
		if fold != null and not card.is_collapsed():
			fold.pressed.emit()
		await _frames(_PLAN_SETTLE_FRAMES)
		var folded := card.is_collapsed() and not card.scroll().visible and card.size.y <= card.header_height() + 0.5
		_record_check("cross_section_collapsed", "cross_section_collapsed_%s" % preset, folded, {
			"card_height": card.size.y, "header_height": card.header_height(), "view": _shell.view_rect().size})
		if not folded:
			_errors.append("cross_section_collapsed %s: the card is %.1f px high, not its %.1f px header" % [preset, card.size.y, card.header_height()])
		await _shot_png("cross_section_collapsed_%s" % preset, "cross_section_collapsed")
	alignment_editor.leave()
	_shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
	camera_manager.fly_to(table.position64_at(station))
	rig.set_view(atan2(looking.x, looking.z), _STRUCTURE_VIEW_PITCH, float(block["distance_m"]))
	await _await_still_camera(camera_manager.active_camera())
	# A design edit makes the corridor stale: grey surfaces and the Layers badge; the undo makes it current again.
	var cant := {"kind": "set_cant", "pi_index": int(block["cant_pi"]), "cant_mm": float(block["cant_mm"]) + 20.0}
	var edited := await Backend.request("design.edit", {"design_id": design, "edit": cant, "keep_chainage": true})
	if edited.type != "res":
		_errors.append("double_track_section %s: the stale edit was refused: %s" % [preset, str(edited.error)])
		return
	await _wait_until(func() -> bool: return corridor.is_stale(), 20.0)
	await _frames(20)
	_record_check("double_track_section", "double_track_section_%s_stale" % preset,
		corridor.is_stale() and corridor.surfaces().is_stale() and not _shell.layers_panel().corridor_stale().is_empty(), {
			"badge": _shell.layers_panel().corridor_stale()})
	await _shot_png("double_track_section_%s_stale" % preset, "double_track_section")
	Session.layers().set_opacity(TerrainField.LAYER_ID, opacity)
	await Session.undo()
	await _wait_until(func() -> bool: return not corridor.is_stale(), 20.0)
	if corridor.is_stale():
		_errors.append("double_track_section %s: the undo did not make the corridor current again" % preset)


## T-202: the measure tool (scenario `measure`). See [method CaptureScenario._read_measure]. A bridge is placed with the Structure
## tool, so a point can snap to its start; the measurements change nothing, and one undo removes the bridge at the end.
func _capture_measure() -> void:
	var block: Dictionary = _scenario.measure
	var design := await _derive_first_import(_main.alignment_editor())
	if design.is_empty():
		_errors.append("measure: no imported alignment could be derived into a design")
		return
	var table: AlignmentTable = await Session.fetch_alignment_table(design, 1.0)
	if table == null:
		_errors.append("measure: the design's track could not be read")
		return
	var s_from := ceilf(table.station_start() / 10.0) * 10.0 + float(block["bridge_offset_m"])
	var s_to := s_from + float(block["range_m"])
	var structures: StructureEditor = _main.structure_editor()
	if not await structures.start("bridge_beam_spans_max30", design):
		_errors.append("measure: the Structure tool could not start on the design")
		return
	await structures.tool().click_station(s_from)
	var placed: IpcEnvelope = await structures.tool().click_station(s_to)
	if placed == null or placed.type != "res":
		_errors.append("measure: the bridge was refused: %s" % structures.tool().last_sentence())
		structures.tool().cancel()
		return
	await _wait_until(func() -> bool: return structures.meshes().structure_ids().size() == 1, 20.0)
	for preset: String in block["presets"]:
		await _measure_in_preset(preset, block, design, table, s_from)
	await Session.undo()
	await _wait_until(func() -> bool: return structures.rows().is_empty(), 20.0)


## The view's pixel of the point `side` metres left of the axis at `station`, at the track's height; the pick plane is put there.
func _measure_screen(editor: MeasureEditor, table: AlignmentTable, station: float, side: float) -> Vector2:
	var at := table.position64_at(station)
	var ahead := Origin.diff64(table.position64_at(station + 1.0), table.position64_at(station - 1.0))
	var left := Vector3.UP.cross(Vector3(ahead[0], 0.0, ahead[2]).normalized())
	editor.set_pick_height(at[1])
	return editor.active_camera().unproject_position(Origin.local_of(Origin.offset64(at, left, side)))


## Coroutine. The pointer moves to `screen` and, with `click`, presses there; waits until the ghost has a reply for it.
func _measure_pointer(editor: MeasureEditor, screen: Vector2, click: bool) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = screen
	var before := editor.tool().ghost_updates()
	editor.handle_world_event(motion)
	await _wait_until(func() -> bool: return editor.tool().ghost_updates() > before and editor.tool().loop().in_flight() == 0, 5.0)
	if not click:
		return
	var points := editor.tool().point_count()
	var results := editor.panel().result_count()
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = screen
	editor.handle_world_event(press)
	await _wait_until(func() -> bool: return (editor.tool().point_count() != points or editor.panel().result_count() != results) \
		and not editor.tool().is_busy(), 5.0)


## Coroutine. One preset of the measure tool: the distance in 3D, then the results in the plan view.
func _measure_in_preset(preset: String, block: Dictionary, design: String, table: AlignmentTable, s_from: float) -> void:
	var editor: MeasureEditor = _main.measure_editor()
	var ribbon := _shell.ribbon()
	_shell.apply_preset(StringName(preset))
	_shell.set_chrome_visible(true)
	ribbon.set_active_tab(Ribbon.TAB_REVIEW)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design)
	var revision := int((await Backend.request("project.get", {})).result.get("revision", -1))
	# The 3D view: from the side of the stretch before the bridge, a little above it.
	ribbon.button(Ribbon.CMD_CAMERA_ORBIT).set_pressed(true)
	var first := s_from - 120.0
	var middle := (first + s_from) * 0.5
	var along := table.position_at(s_from) - table.position_at(first)
	var side := Vector3(-along.z, 0.0, along.x).normalized()
	var camera_manager: CameraManager = _main.camera_manager()
	# The focus a little towards the camera, so the track stands above the middle and the running value's card fits under it.
	camera_manager.fly_to(Origin.offset64(table.position64_at(middle), side, 25.0))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(atan2(side.x, side.z), _STRUCTURE_VIEW_PITCH, float(block["distance_m"]))
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("measure %s: the camera did not come to rest within %.0f s" % [preset, _DRAG_STILL_TIMEOUT_S])
		return
	# The Review tab's Measure command starts the tool, as M does.
	ribbon.button(Ribbon.CMD_MEASURE).button_pressed = true
	await _frames(2)
	if not editor.is_active():
		_errors.append("measure %s: the Measure command did not start the tool" % preset)
		return
	var tool := editor.tool()
	editor.panel().clear_results()
	editor.set_mode(MeasureText.DISTANCE)
	tool.snap_axis = true
	tool.station_step = 1.0
	editor.panel().sync_from_tool()
	await _measure_pointer(editor, _measure_screen(editor, table, first, 1.5), true)
	await _measure_pointer(editor, _measure_screen(editor, table, s_from + 1.0, 1.5), false)
	await _frames(6)
	var reply := tool.reply()
	var replied: Array = reply.get("points", [])
	var snapped := replied.size() == 2 and String(replied[1].get("snap_kind", "")) == "structure_end"
	_record_check("measure", "measure_%s_distance_3d" % preset, tool.point_count() == 1 and snapped and editor.ghost().visible, {
		"first": Array(tool.points()[0]) if tool.point_count() > 0 else [], "reply": reply, "card": editor.card().lines_text()})
	await _shot_png("measure_%s_distance_3d" % preset, "measure")
	await _measure_pointer(editor, _measure_screen(editor, table, s_from + 1.0, 1.5), true)
	# The plan view: an offset and a path, then an area's ghost beside the track, clear of the panel at the top left.
	ribbon.button(Ribbon.CMD_CAMERA_PLAN).set_pressed(true)
	await _frames(5)
	var plan: PlanViewMode = _main.plan_view()
	plan.set_view_size(float(block["plan_view_size_m"]))
	# The middle of the measured stretch goes to the middle of the view's part right of the panel, so no click lands on it.
	var at_middle := table.position64_at(middle)
	plan.set_centre(at_middle)
	await _frames(_PLAN_SETTLE_FRAMES)
	var camera := editor.active_camera()
	var view_px := Vector2(camera.get_viewport().get_visible_rect().size)
	var panel_rect := editor.panel().get_global_rect()
	var target := Vector2((panel_rect.end.x + view_px.x) * 0.5, view_px.y * 0.55)
	var down := Vector3.UP.cross(plan.screen_right())
	var at_render := Origin.local_of(at_middle)
	var at_screen := camera.unproject_position(at_render)
	var px_per_m := (camera.unproject_position(at_render + plan.screen_right()) - at_screen).length()
	if (camera.unproject_position(at_render + down) - at_screen).y < 0.0:
		down = -down
	var shift := (target - at_screen) / maxf(px_per_m, 1e-6)
	plan.set_centre(Origin.offset64(Origin.offset64(at_middle, plan.screen_right(), -shift.x), down, -shift.y))
	await _frames(_PLAN_SETTLE_FRAMES)
	tool.snap_axis = false
	tool.station_step = 0.0
	var key := InputEventKey.new()
	key.keycode = KEY_ENTER
	key.pressed = true
	editor.set_mode(MeasureText.OFFSET)
	editor.panel().sync_from_tool()
	await _measure_pointer(editor, _measure_screen(editor, table, middle, -3.0), true)
	editor.set_mode(MeasureText.PATH)
	editor.panel().sync_from_tool()
	var on_panel := 0
	for corner: Vector2 in [Vector2(middle - 30.0, -8.0), Vector2(middle, -14.0), Vector2(middle + 30.0, -8.0)]:
		var screen := _measure_screen(editor, table, corner.x, corner.y)
		on_panel += int(editor.panel().get_global_rect().has_point(screen))
		await _measure_pointer(editor, screen, true)
	var results := editor.panel().result_count()
	editor.handle_key(key)
	await _wait_until(func() -> bool: return editor.panel().result_count() > results, 5.0)
	editor.set_mode(MeasureText.AREA)
	editor.panel().sync_from_tool()
	# The corner under the pointer is the last along the track and the farthest from it, so the card below it leaves the area clear.
	for corner: Vector2 in [Vector2(middle - 25.0, 30.0), Vector2(middle - 25.0, 8.0), Vector2(middle + 25.0, 8.0)]:
		var screen := _measure_screen(editor, table, corner.x, corner.y)
		on_panel += int(editor.panel().get_global_rect().has_point(screen))
		await _measure_pointer(editor, screen, true)
	await _measure_pointer(editor, _measure_screen(editor, table, middle + 25.0, 30.0), false)
	await _frames(6)
	var texts: Array[String] = []
	for index in editor.panel().result_count():
		texts.append(editor.panel().result_text(index))
	var after := int((await Backend.request("project.get", {})).result.get("revision", -1))
	var area: Variant = tool.reply().get("area")
	_record_check("measure", "measure_%s_plan_results" % preset, editor.panel().result_count() == 3 and after == revision \
		and area != null and editor.ghost().is_closed() and on_panel == 0, {
		"results": texts, "revision_before": revision, "revision_after": after, "card": editor.card().lines_text(),
		"clicks_on_panel": on_panel})
	await _shot_png("measure_%s_plan_results" % preset, "measure")
	# Esc cancels the area, a second Esc leaves the tool.
	key.keycode = KEY_ESCAPE
	editor.handle_key(key)
	editor.handle_key(key)
	await _frames(2)
	if editor.is_active():
		_errors.append("measure %s: two Esc did not leave the tool" % preset)
	ribbon.button(Ribbon.CMD_CAMERA_ORBIT).set_pressed(true)
	await _frames(5)


## T-230: the review topics (scenario `review_topics`). See [method CaptureScenario._read_review_topics]. The masts are a catenary array
## placed by `generator.create`; the topics are added through the editor from the real 3D view, so their pictures are the view's.
func _capture_review_topics() -> void:
	var block: Dictionary = _scenario.review_topics
	var design := await _derive_first_import(_main.alignment_editor())
	if design.is_empty():
		_errors.append("review_topics: no imported alignment could be derived into a design")
		return
	var table: AlignmentTable = await Session.fetch_alignment_table(design, 1.0)
	if table == null:
		_errors.append("review_topics: the design's track could not be read")
		return
	var s_from := ceilf(table.station_start() / 10.0) * 10.0 + float(block["mast_offset_m"])
	var spec := {"kind": "array", "alignment": design, "s_from": s_from, "s_to": s_from + 200.0, "spacing": 50.0, "offset_y": 3.5}
	var placed := await Backend.request("generator.create", {"kind": "array", "ref": "catenary_mast_h", "spec": spec, "name": "Catenary"})
	if placed.type != "res":
		_errors.append("review_topics: the mast array was refused: %s" % str(placed.error))
		return
	var masts: Array[String] = []
	for item: Variant in (await Backend.request("object.list", {})).result.get("objects", []):
		masts.append(String(item.get("id", "")))
	if masts.size() < 2 or not await _wait_until(func() -> bool:
			return _main.review_component(masts[0]).get("position") != null and _main.review_component(masts[1]).get("position") != null, 20.0):
		_errors.append("review_topics: the masts did not reach the view (%d listed)" % masts.size())
		return
	var editor: ReviewEditor = _main.review_editor()
	var camera_manager: CameraManager = _main.camera_manager()
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var along := table.position_at(s_from + 50.0) - table.position_at(s_from)
	var side := Vector3(-along.z, 0.0, along.x).normalized()
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	_shell.ribbon().button(Ribbon.CMD_CAMERA_ORBIT).set_pressed(true)
	camera_manager.fly_to(Origin.offset64(table.position64_at(s_from + 25.0), Vector3.UP, 4.0))
	rig.set_view(atan2(side.x, side.z) + 0.5, 0.3, float(block["distance_m"]))
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("review_topics: the camera did not come to rest within %.0f s" % _DRAG_STILL_TIMEOUT_S)
		return
	# A closed topic first, so the list shows two statuses, then the topic the pictures are about.
	await editor.take_view(PackedStringArray())
	await editor.create_topic({"title": "Drainage under the access road", "topic_type": "Request", "status": "Closed",
		"priority": "Normal", "labels": ["drainage"]}, false)
	Session.selection().select(SelectionState.KIND_OBJECT, masts[0])
	await editor.take_view(PackedStringArray([masts[0], masts[1]]))
	var created := await editor.create_topic({"title": "Masts 1 and 2: clearance to the access road", "topic_type": "Issue",
		"priority": "High", "labels": ["catenary", "clearance"], "assignee": "Track team", "due_date": "2027-03-31",
		"description": "Check the clearance of the first two masts to the access road."})
	if created == null or created.type != "res":
		_errors.append("review_topics: the topic was refused: %s" % (str(created.error) if created != null else "no view"))
		return
	await editor.add_comment("Mast 2 stands 0.4 m too close to the road edge.
Move it along the track to the next span.", false)
	rig.set_view(atan2(side.x, side.z) - 0.4, 0.35, float(block["distance_m"]) * 1.4)
	await _await_still_camera(camera_manager.active_camera())
	await editor.add_comment("Seen from the road side: the foundation needs the same move.", true)
	var topic_id := String(created.result.get("id", ""))
	for preset: String in block["presets"]:
		await _review_topics_in_preset(preset, editor, topic_id, rig, side, float(block["distance_m"]))


## Coroutine. One preset of the review topics: the panel with the topic open, then Go to viewpoint with the picture beside the view.
func _review_topics_in_preset(preset: String, editor: ReviewEditor, topic_id: String, rig: OrbitCamera, side: Vector3,
		distance_m: float) -> void:
	var camera_manager: CameraManager = _main.camera_manager()
	_shell.apply_preset(StringName(preset))
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_REVIEW)
	editor.show_panel(true)
	await editor.session().open_topic(topic_id)
	var panel := editor.panel()
	await _wait_until(func() -> bool:
		var loaded := panel.viewpoints_box().get_child_count() == 2
		for child: Node in panel.viewpoints_box().get_children():
			loaded = loaded and ReviewPanel.thumbnail_of(child as Button) != null
		return loaded, 15.0)
	await _frames(2)
	panel.reveal_viewpoints()
	await _frames(6)
	var window := Rect2(Vector2.ZERO, get_viewport().get_visible_rect().size)
	var fits := panel.get_combined_minimum_size().x <= panel.size.x + 0.5 and editor.dock().get_global_rect().encloses(panel.get_global_rect())
	var dock := editor.dock().get_global_rect()
	var inspector := _shell.panel(UiShell.PANEL_INSPECTOR).get_global_rect()
	var thumbs := 0
	for child: Node in panel.viewpoints_box().get_children():
		thumbs += int(ReviewPanel.thumbnail_of(child as Button) != null)
	_record_check("review_topics", "review_topics_%s_panel" % preset, editor.dock().is_visible_in_tree() and window.encloses(dock) \
		and not dock.intersects(inspector.grow(-1.0)) and editor.group().is_visible_in_tree() and thumbs == 2 \
		and panel.shown().size() == 2 and editor.session().open_id() == topic_id and fits \
		and panel.selected_ids() == PackedStringArray([topic_id]), {
		"dock": [dock.position, dock.size], "inspector": [inspector.position, inspector.size], "thumbnails": thumbs,
		"panel_min_width": panel.get_combined_minimum_size().x, "panel": [panel.get_global_rect().position, panel.get_global_rect().size], "selected": panel.selected_ids(),
		"rows": panel.shown().size(), "topics_button": editor.group().topics_button().text})
	await _shot_png("review_topics_%s_panel" % preset, "review_topics")
	# Go to viewpoint from another camera: the topic's camera comes back and its picture shows beside the view.
	rig.set_view(atan2(side.x, side.z) + 2.4, 0.6, distance_m * 3.0)
	await _await_still_camera(camera_manager.active_camera())
	var viewpoint: Dictionary = (editor.session().topic().get("viewpoints", []) as Array)[0]
	await editor.go_to_viewpoint(String(viewpoint["guid"]))
	await _await_still_camera(camera_manager.active_camera())
	await _frames(4)
	var shown := ReviewCamera.from_godot(camera_manager.active_camera())
	var wanted := ReviewCamera.from_wire(viewpoint["camera"])
	var off := Vector3(shown["position"][0] - wanted["position"][0], shown["position"][1] - wanted["position"][1],
		shown["position"][2] - wanted["position"][2]).length()
	var compare := editor.compare_panel().get_global_rect()
	_record_check("review_topics", "review_topics_%s_viewpoint" % preset, off < 1e-3 and editor.compare_panel().visible \
		and window.encloses(compare) and not compare.intersects(dock), {"camera_off_m": off, "compare": [compare.position, compare.size]})
	await _shot_png("review_topics_%s_viewpoint" % preset, "review_topics")
	editor.return_from_viewpoint()
	await _frames(2)


# --- T-214 A ---

## T-354: the states empty, out of date and failed (scenario `states`). See [method CaptureScenario._read_states].
func _capture_states() -> void:
	var checks := _shell.checks()
	checks.set_auto_run_delay(-1.0)
	var quantities: QuantitiesEditor = _main.quantities_editor()
	_shell.ribbon().set_active_tab(Ribbon.TAB_REVIEW)
	for preset: String in _scenario.states["presets"]:
		_shell.apply_preset(StringName(preset))
		_shell.set_chrome_visible(true)
		_main.review_editor().show_panel(true)
		quantities.show_panel(true)
		_shell.show_issue_list(true)
		_shell.select_bottom_tab(UiShell.BOTTOM_TAB_HISTORY)
		await _frames(20)
		await _shot_png("states_%s_empty" % preset, "states")
	var design := await _derive_first_import(_main.alignment_editor())
	var text := FileAccess.get_file_as_string(ProjectSettings.globalize_path("res://").path_join(_EXAMPLE_PACK_PATH).simplify_path())
	var imported := await checks.import_pack(text, ChecksSession.DEFAULT_MODE)
	var run := await checks.run_checks()
	var computed := await quantities.compute()
	for reply: IpcEnvelope in [imported, run, computed]:
		if design.is_empty() or reply == null or reply.type != "res":
			_errors.append("states: the results could not be made: %s" % (str(reply.error) if reply != null else "no reply"))
			return
	var edited := await Backend.request("design.edit", {"design_id": design, "edit": {"kind": "set_cant", "pi_index": 1, "cant_mm": 35.0}, "keep_chainage": true})
	if edited.type != "res":
		_errors.append("states: the edit was refused: %s" % str(edited.error))
		return
	await _wait_until(func() -> bool: return checks.is_stale() and quantities.session().is_stale(), 20.0)
	_main.review_editor().show_panel(false)
	for preset: String in _scenario.states["presets"]:
		_shell.apply_preset(StringName(preset))
		quantities.show_panel(true)
		_shell.show_issue_list(true)
		for report: bool in [false, true]:
			_shell.check_report().show_report(report)
			await _frames(20)
			await _shot_png("states_%s_%s" % [preset, "report" if report else "out_of_date"], "states")
		_record_check("states", "states_%s_out_of_date" % preset, quantities.panel().stale_note().is_visible_in_tree(), {})
		_shell.check_report().show_report(false)
		quantities.show_panel(false)
		_shell.show_issue_list(false)
		_shell.project_files().show_save_failure_preview("Disk je plný.")
		await _frames(10)
		await _shot_png("states_%s_save_failed" % preset, "states")
		_record_check("states", "states_%s_save_failed" % preset, _shell.save_notice().is_visible_in_tree(), {})
		_shell.project_files().show_save_failure_preview("")


## T-214 A: the quantities (scenario `quantities`). See [method CaptureScenario._read_quantities]. The masts are a catenary array placed by
## `generator.create`; the WBS template and the price list are the shipped examples, read from the backend's package data.
func _capture_quantities() -> void:
	var block: Dictionary = _scenario.quantities
	var design := await _derive_first_import(_main.alignment_editor())
	if design.is_empty():
		_errors.append("quantities: no imported alignment could be derived into a design")
		return
	var table: AlignmentTable = await Session.fetch_alignment_table(design, 1.0)
	if table == null:
		_errors.append("quantities: the design's track could not be read")
		return
	var spacing := float(block["spacing_m"])
	var s_from := ceilf(table.station_start() / 10.0) * 10.0 + float(block["mast_offset_m"])
	var s_to := s_from + spacing * (float(block["mast_count"]) - 1.0)
	var spec := {"kind": "array", "alignment": design, "s_from": s_from, "s_to": s_to, "spacing": spacing, "offset_y": 3.5}
	var placed := await Backend.request("generator.create", {"kind": "array", "ref": "catenary_mast_h", "spec": spec, "name": "Catenary"})
	if placed.type != "res":
		_errors.append("quantities: the mast array was refused: %s" % str(placed.error))
		return
	var applied := await Backend.request("wbs.apply_template", {"builtin": QuantitiesSession.EXAMPLE_WBS})
	if applied.type != "res":
		_errors.append("quantities: the example WBS template was refused: %s" % str(applied.error))
		return
	var editor: QuantitiesEditor = _main.quantities_editor()
	await editor.session().refresh_pricelists()
	var builtin: Array = editor.session().pricelists().get("builtin", [])
	var chosen: IpcEnvelope = null
	if not builtin.is_empty():
		chosen = await editor.choose_pricelist(String((builtin[0] as Dictionary).get("hash", "")))
	if chosen == null or chosen.type != "res":
		_errors.append("quantities: the example price list could not be made active")
		return
	var computed := await editor.compute()
	if computed == null or computed.type != "res":
		_errors.append("quantities: the computation failed: %s" % (str(computed.error) if computed != null else "no reply"))
		return
	await editor.session().set_grouping(PackedStringArray(["wbs:1", "track"]))
	await editor.session().refresh_names()
	var camera_manager: CameraManager = _main.camera_manager()
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	var along := table.position_at(s_from + spacing) - table.position_at(s_from)
	var side := Vector3(-along.z, 0.0, along.x).normalized()
	_shell.ribbon().button(Ribbon.CMD_CAMERA_ORBIT).set_pressed(true)
	camera_manager.fly_to(Origin.offset64(table.position64_at((s_from + s_to) * 0.5), Vector3.UP, 4.0))
	rig.set_view(atan2(side.x, side.z) + 0.6, 0.45, float(block["distance_m"]))
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("quantities: the camera did not come to rest within %.0f s" % _DRAG_STILL_TIMEOUT_S)
		return
	for preset: String in block["presets"]:
		await _quantities_in_preset(preset, editor, int(block["mast_count"]))
	await _quantities_part_b(editor, design, table)
	editor.show_panel(false)
	_main.review_editor().show_panel(false)
	_main.library_editor().show_panel(false)
	await _frames(2)


## Coroutine. One preset of the quantities: the panel beside the review panel with the masts' row selected, then the library dock opened
## as well (T-214 B, criterion 9: the three side cards placed together), then the Estimate tab.
func _quantities_in_preset(preset: String, editor: QuantitiesEditor, masts: int) -> void:
	_shell.apply_preset(StringName(preset))
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_REVIEW)
	_main.review_editor().show_panel(true)
	editor.show_panel(true)
	var panel := editor.panel()
	panel.tabs().current_tab = QuantitiesPanel.TAB_QUANTITIES
	await _wait_until(func() -> bool: return editor.session().has_result() and not editor.session().estimate().is_empty(), 15.0)
	var row := _first_row_with_code(panel.table().get_root(), "item.catenary_mast_h.count")
	var labels := PackedStringArray()
	if row != null:
		labels = PackedStringArray((row.get_metadata(QuantitiesPanel.COL_CODE) as Dictionary).get("labels", []))
		panel.select_row(labels, "item.catenary_mast_h.count")
		panel.table().scroll_to_item(row)
	await _wait_until(func() -> bool: return editor.selected_entities().size() == masts, 15.0)
	await _frames(6)
	var window := Rect2(Vector2.ZERO, get_viewport().get_visible_rect().size)
	var dock := editor.dock().get_global_rect()
	var review: Rect2 = _main.review_editor().dock().get_global_rect()
	var inspector := _shell.panel(UiShell.PANEL_INSPECTOR).get_global_rect()
	var fits := editor.dock().get_global_rect().encloses(panel.get_global_rect().grow(-0.5))
	var total := panel.total_row()
	var details := {"dock": [dock.position, dock.size], "review": [review.position, review.size], "inspector": [inspector.position, inspector.size],
		"panel_min_width": panel.get_combined_minimum_size().x, "selected": editor.selected_entities().size(), "marks": (editor.marks().call(&"drawn") as PackedVector2Array).size(),
		"total_codes": total.get_child_count() if total != null else 0, "stale": editor.session().is_stale(), "group": editor.group().get_global_rect().size}
	_record_check("quantities", "quantities_%s_table" % preset, editor.dock().is_visible_in_tree() and window.encloses(dock) \
		and not dock.intersects(review.grow(-1.0)) and not dock.intersects(inspector.grow(-1.0)) and editor.group().is_visible_in_tree() \
		and fits and row != null and editor.selected_entities().size() == masts and total != null and total.get_child_count() > 0 \
		and not editor.session().is_stale(), details)
	await _shot_png("quantities_%s_table" % preset, "quantities")
	_main.library_editor().show_panel(true)
	await _frames(6)
	var cards := {"quantities": editor.dock().get_global_rect(), "library": _main.library_editor().dock().get_global_rect(),
		"review": _main.review_editor().dock().get_global_rect()}
	var apart := true
	var names: Array = cards.keys()
	for index in names.size():
		var rect: Rect2 = cards[names[index]]
		apart = apart and rect.has_area() and window.grow(0.5).encloses(rect) and _main.library_editor().dock().is_visible_in_tree()
		for other_index in range(index + 1, names.size()):
			apart = apart and not rect.grow(-0.5).intersects((cards[names[other_index]] as Rect2).grow(-0.5))
	var card_details := {}
	for name: String in names:
		card_details[name] = [(cards[name] as Rect2).position, (cards[name] as Rect2).size]
	_record_check("quantities", "quantities_%s_side_cards" % preset, apart, card_details)
	await _shot_png("quantities_%s_side_cards" % preset, "quantities")
	_main.library_editor().show_panel(false)
	await _frames(2)
	panel.tabs().current_tab = QuantitiesPanel.TAB_ESTIMATE
	await _frames(6)
	var estimate_total := panel.estimate_row("total")
	_record_check("quantities", "quantities_%s_estimate" % preset, estimate_total != null \
		and estimate_total.get_text(QuantitiesPanel.COL_AMOUNT) == String(editor.session().estimate().get("total", "")) \
		and panel.estimate_tree().is_visible_in_tree(), {"total": estimate_total.get_text(QuantitiesPanel.COL_AMOUNT) if estimate_total != null else "",
		"tab": panel.tabs().get_tab_title(QuantitiesPanel.TAB_ESTIMATE)})
	await _shot_png("quantities_%s_estimate" % preset, "quantities")
	panel.tabs().current_tab = QuantitiesPanel.TAB_QUANTITIES


## Coroutine. T-214 B in the last preset: the station ranges with two breakpoints (the bar above the table), then the WBS editor and the
## export dialog, each a shot.
func _quantities_part_b(editor: QuantitiesEditor, design: String, table: AlignmentTable) -> void:
	var panel := editor.panel()
	var preset := String(_shell.preset().id)
	var span := table.station_end() - table.station_start()
	var stations := PackedFloat64Array([roundf(table.station_start() + span / 3.0), roundf(table.station_start() + 2.0 * span / 3.0)])
	await editor.session().set_grouping(PackedStringArray(["code", "range"]))
	await editor.set_breakpoints(design, stations)
	await _frames(6)
	var level := panel.find_row(PackedStringArray(["track.length"]), "")
	_record_check("quantities", "quantities_%s_ranges" % preset, panel.breakpoints_bar().is_visible_in_tree() \
		and panel.breakpoints_bar().chips().size() == 2 and level != null and level.get_child_count() == 3,
		{"chips": panel.breakpoints_bar().chips().size(), "ranges": level.get_child_count() if level != null else -1})
	await _shot_png("quantities_%s_ranges" % preset, "quantities")
	await editor.set_breakpoints(design, PackedFloat64Array())
	await editor.session().set_grouping(PackedStringArray(["wbs:1", "track"]))
	await editor.open_wbs_editor()
	await _frames(6)
	var dialog := editor.wbs_editor()
	_record_check("quantities", "quantities_%s_wbs_editor" % preset, dialog.visible and dialog.codes().size() > 0,
		{"nodes": dialog.codes().size(), "size": dialog.size})
	await _shot_png("quantities_%s_wbs_editor" % preset, "quantities")
	dialog.hide()
	editor.open_export()
	await _frames(6)
	var report := editor.export_dialog()
	_record_check("quantities", "quantities_%s_export" % preset, report.visible and report.chosen_sections().size() == 2,
		{"sections": Array(report.chosen_sections()), "size": report.size})
	await _shot_png("quantities_%s_export" % preset, "quantities")
	report.hide()
	await _frames(2)


## The first row under `item` whose code is `code`.
func _first_row_with_code(item: TreeItem, code: String) -> TreeItem:
	if item == null:
		return null
	for child: TreeItem in item.get_children():
		var meta: Variant = child.get_metadata(QuantitiesPanel.COL_CODE)
		if meta is Dictionary and String(meta.get("code", "")) == code and not bool(meta.get("total", false)):
			return child
		var deeper := _first_row_with_code(child, code)
		if deeper != null:
			return deeper
	return null

# --- end T-214 A ---


# --- T-227: the IFC export ---

## T-227: the IFC export (scenario `ifc_export`, see [method CaptureScenario._read_ifc_export]). One catenary mast is placed on the design
## derived from the first import, and its IFC class is overridden through the Inspector's IFC section. In each preset: the Export IFC dialog
## with its options, its result after the export and the validation, and the IFC section of the mast with its override. The file is written
## under user://, outside the repository, and removed at the end.
func _capture_ifc_export() -> void:
	var block: Dictionary = _scenario.ifc_export
	var design := await _derive_first_import(_main.alignment_editor())
	if design.is_empty():
		_errors.append("ifc_export: no imported alignment could be derived into a design")
		return
	var table: AlignmentTable = await Session.fetch_alignment_table(design, 1.0)
	if table == null:
		_errors.append("ifc_export: the design's track could not be read")
		return
	var station := table.station_start() + float(block["mast_station_m"])
	var placement := {"kind": "lrs", "alignment_id": design, "s": station, "y": float(block["mast_offset_m"])}
	var placed := await Backend.request("object.place", {"ref": "catenary_mast_h", "placement": placement})
	if placed.type != "res":
		_errors.append("ifc_export: the mast was refused: %s" % str(placed.error))
		return
	var mast := String(placed.result.get("object_id", ""))
	var file := ProjectSettings.globalize_path("user://capture_ifc/ifc_export.ifc")
	DirAccess.make_dir_recursive_absolute(file.get_base_dir())
	var camera_manager: CameraManager = _main.camera_manager()
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	_shell.ribbon().button(Ribbon.CMD_CAMERA_ORBIT).set_pressed(true)
	var target := table.position64_at(station)
	target[1] += 3.0
	camera_manager.fly_to(target)
	var along := table.position_at(station + 1.0) - table.position_at(station)
	rig.set_view(atan2(-along.z, along.x) + 0.8, 0.35, float(block["distance_m"]))
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("ifc_export: the camera did not come to rest within %.0f s" % _DRAG_STILL_TIMEOUT_S)
	var overridden := false
	for preset: String in block["presets"]:
		_shell.apply_preset(StringName(preset))
		_shell.set_chrome_visible(true)
		_shell.ribbon().set_active_tab(Ribbon.TAB_MODEL)
		Session.selection().clear()
		await _frames(3)
		await _ifc_dialog_in_preset(preset, file)
		Session.selection().select(SelectionState.KIND_OBJECT, mast)
		var section := _shell.inspector_panel().ifc_section()
		await _frames(3)
		_shell.inspector_panel().set_details_open(true)
		await _wait_until(func() -> bool: return section.is_visible_in_tree() and not section.entries().is_empty(), 20.0)
		if not overridden:
			section.choose_class("IfcColumn", "STANDCOLUMN")
			var applied: IpcEnvelope = await section.apply()
			overridden = applied != null and applied.type == "res"
			if not overridden:
				_errors.append("ifc_export: the override was refused: %s" % (str(applied.error) if applied != null else "no reply"))
		await _wait_until(func() -> bool: return section.source_label() == IfcSection.source_text("override"), 20.0)
		var inspector: DockPanel = _shell.panel(UiShell.PANEL_INSPECTOR)
		# The WBS row above the section fills on its own reply and pushes the section down, so the scroll waits for it.
		var quantities: QuantitiesEditor = _main.quantities_editor()
		await _wait_until(func() -> bool: return quantities.wbs_section() == null or quantities.wbs_section().entity_id() == mast, 20.0)
		var in_view := func() -> bool:
			inspector.scroll().ensure_control_visible(section.apply_button())
			return inspector.get_global_rect().encloses(section.apply_button().get_global_rect())
		await _wait_until(in_view, 5.0)
		await _frames(6)
		var shown := inspector.get_global_rect()
		var details := {"class": section.class_text(), "type": section.type_text(), "source": section.source_label(),
			"global_id": section.global_id_text(), "inspector": [shown.position, shown.size]}
		_record_check("ifc_export", "ifc_export_%s_section" % preset, section.is_visible_in_tree() and section.class_text() == "IfcColumn" \
			and section.type_text() == "STANDCOLUMN" and section.source_label() == IfcSection.source_text("override") \
			and shown.encloses(section.apply_button().get_global_rect()), details)
		await _shot_png("ifc_export_%s_section" % preset, "ifc_export")
	Session.selection().clear()
	DirAccess.remove_absolute(file)


## Coroutine. One preset of the export: the IFC menu opened under its Model tab button, then Export IFC… chosen from it, the dialog
## with its options at their defaults, then its result after the export and the validation.
func _ifc_dialog_in_preset(preset: String, file: String) -> void:
	_shell.open_ifc_menu()
	var menu_button := _shell.ribbon().menu(&"ifc")
	await _frames(4)
	var menu := _shell.ifc_menu()
	var under := Rect2(Vector2(menu.position), Vector2(menu.size))
	var anchor := menu_button.get_global_rect()
	_record_check("ifc_export", "ifc_export_%s_menu" % preset, menu.visible and menu.item_count == 4 and under.position.y >= anchor.end.y - 1.0
		and absf(under.position.x - anchor.position.x) <= 1.0 and menu_button.text == "IFC" + Ribbon.MENU_MARK, {"menu": [under.position, under.size], "button": [anchor.position, anchor.size],
		"entries": range(menu.item_count).map(menu.get_item_text), "caption": menu_button.text})
	await _shot_png("ifc_export_%s_menu" % preset, "ifc_export")
	menu.hide()
	_shell.ribbon().command_invoked.emit(Ribbon.CMD_IFC_EXPORT)
	var dialog := _shell.ifc_export_dialog()
	dialog.path_field().text = file
	dialog.terrain_check().button_pressed = false
	dialog.overwrite_decider = func(_path: String) -> bool: return true
	await _frames(4)
	var window := Rect2(Vector2.ZERO, get_viewport().get_visible_rect().size)
	var rect := Rect2(Vector2(dialog.position), Vector2(dialog.size))
	_record_check("ifc_export", "ifc_export_%s_dialog" % preset, dialog.visible and window.encloses(rect) and dialog.validate_check().button_pressed \
		and dialog.sleepers_choice().selected == 0, {"dialog": [rect.position, rect.size], "variant": dialog.variant_choice().text})
	await _shot_png("ifc_export_%s_dialog" % preset, "ifc_export")
	var outcome: Dictionary = await dialog.run_export()
	await _frames(4)
	rect = Rect2(Vector2(dialog.position), Vector2(dialog.size))
	var validation: Variant = outcome.get("validation")
	var findings := ((validation as Dictionary).get("findings", []) as Array).size() if validation is Dictionary else -1
	_record_check("ifc_export", "ifc_export_%s_result" % preset, bool(outcome.get("ok", false)) and findings == 0 and dialog.visible \
		and window.encloses(rect) and not dialog.result_text().is_empty(), {"message": String(outcome.get("message", "")), "findings": findings,
		"products": int((outcome.get("result", {}) as Dictionary).get("products", 0)), "dialog": [rect.position, rect.size]})
	await _shot_png("ifc_export_%s_result" % preset, "ifc_export")
	dialog.hide()
	await _frames(2)

# --- end T-227 ---


# --- T-221 A: the Sheets page ---

## T-221 A: the Sheets page (scenario `sheets`, see [method CaptureScenario._read_sheets]). A design is derived from the first import and
## the built-in example drawing set generated over it through the Generate set dialog. In each preset the set's first plan sheet and its
## profile sheet are pictured on the page, each with its composition time; in the first preset the Generate set and Export dialogs too.
## Nothing is written: the Export dialog is only shown.
func _capture_sheets() -> void:
	var block: Dictionary = _scenario.sheets
	var wait_s := float(block["wait_s"])
	var design := await _derive_first_import(_main.alignment_editor())
	if design.is_empty():
		_errors.append("sheets: no imported alignment could be derived into a design")
		return
	Session.selection().clear()
	var editor: SheetsEditor = _main.sheets_editor()
	var presets: Array = block["presets"]
	_shell.apply_preset(StringName(presets[0]))
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_DRAWINGS)
	var dialog := editor.generation_dialog()
	editor.on_command(Ribbon.CMD_SHEETS_GENERATE)
	# The derived design reaches Session.alignments() with the project info that follows the derive; the open dialog takes it then.
	await _wait_until(func() -> bool: return SetGenerationDialog.designs_of(Session.alignments()).any(
		func(entry: Dictionary) -> bool: return String(entry.get("alignment_id", "")) == design), wait_s)
	dialog.prepare(Session.alignments(), design)
	await _wait_until(func() -> bool: return dialog.set_choice().item_count > 0, wait_s)
	await _frames(10)
	if dialog.builtin_set_index() >= 0:
		dialog.set_choice().select(dialog.builtin_set_index())
	dialog.index_sheet_box().button_pressed = bool(block["index"])
	await _frames(4)
	var window := Rect2(Vector2.ZERO, get_viewport().get_visible_rect().size)
	var rect := Rect2(Vector2(dialog.position), Vector2(dialog.size))
	_record_check("sheets", "sheets_generate_dialog", dialog.visible and window.encloses(rect) and dialog.set_choice().selected >= 0 \
		and dialog.alignment_choice().item_count > 0, {"dialog": [rect.position, rect.size], "set": dialog.set_choice().text,
		"from": dialog.from_field().text, "to": dialog.to_field().text})
	await _shot_png("sheets_generate_dialog", "sheets")
	var started := Time.get_ticks_msec()
	var outcome: Dictionary = await dialog.run()
	var generate_ms := Time.get_ticks_msec() - started
	await _frames(4)
	_record_check("sheets", "sheets_generated", bool(outcome.get("ok", false)), {"message": String(outcome.get("message", "")),
		"sheets": ((outcome.get("result", {}) as Dictionary).get("sheet_ids", []) as Array).size(), "ms": generate_ms})
	await _shot_png("sheets_generated", "sheets")
	dialog.hide()
	if not bool(outcome.get("ok", false)):
		_errors.append("sheets: the set was refused: %s" % String(outcome.get("message", "")))
		return
	var set_id := String(outcome["result"]["sheet_set_id"])
	var plan := ""
	var profile := ""
	var sections := ""
	for sheet_id: Variant in outcome["result"]["sheet_ids"]:
		var title := String(editor.session().sheet(String(sheet_id)).get("title", ""))
		if plan.is_empty() and (title.begins_with("Plan ") or title.begins_with("Situace ")):
			plan = String(sheet_id)
		if profile.is_empty() and (title.begins_with("Profile ") or title.begins_with("Podélný profil ")):
			profile = String(sheet_id)
		if sections.is_empty() and title.begins_with("Sections "):
			sections = String(sheet_id)
	if plan.is_empty() or profile.is_empty():
		_errors.append("sheets: the set holds no plan sheet or no profile sheet")
		return
	if bool(block["index"]):
		await _index_shots(editor, outcome["result"]["sheet_ids"], plan, wait_s)
		return
	for preset: String in presets:
		_shell.apply_preset(StringName(preset))
		_shell.set_chrome_visible(true)
		_shell.ribbon().set_active_tab(Ribbon.TAB_DRAWINGS)
		var pairs: Array = [["plan", plan], ["profile", profile]]
		# T-258: a section sheet's hatches, its legend and its notes.
		if not sections.is_empty():
			pairs.append(["sections", sections])
		for pair: Array in pairs:
			await _sheet_shot(editor, preset, String(pair[0]), String(pair[1]), wait_s)
		if preset == presets[0]:
			await _sheet_editing_shots(editor, plan, wait_s)
			var export := editor.export_dialog()
			editor.on_command(Ribbon.CMD_SHEETS_EXPORT)
			export.prepare(PackedStringArray([plan]), set_id, editor.session().sheet_set(set_id).get("name", ""))
			# A fictional folder: the dialog is only shown, and the picture names no folder of this machine.
			export.path_field().text = "/projects/drawings/kralupy.pdf"
			export.format_check("svg").button_pressed = true
			await _frames(4)
			rect = Rect2(Vector2(export.position), Vector2(export.size))
			_record_check("sheets", "sheets_export_dialog", export.visible and window.encloses(rect) and not export.note_text().is_empty(),
				{"dialog": [rect.position, rect.size], "note": export.note_text()})
			await _shot_png("sheets_export_dialog", "sheets")
			export.hide()
			await _frames(2)
	editor.show_page(false)
	await _frames(4)
	_record_check("sheets", "sheets_world_back", _shell.view_container().is_visible_in_tree() and not editor.page().visible, {})


## Coroutine. One sheet on the page in one preset: shown, waited for until its composition is drawn with the fonts, then pictured. The
## check holds the composition time, what the page hides, and that the paper lies inside the free part of the view.
func _sheet_shot(editor: SheetsEditor, preset: String, kind: String, sheet_id: String, wait_s: float) -> void:
	var session := editor.session()
	var canvas := editor.page().canvas()
	var started := Time.get_ticks_msec()
	editor.show_sheet(sheet_id)
	var drawn := await _wait_until(func() -> bool: return session.fonts_loaded() and not session.composition(sheet_id).is_empty() \
		and canvas.composition() == session.composition(sheet_id), wait_s)
	var compose_ms := Time.get_ticks_msec() - started
	canvas.fit()
	await _frames(6)
	var view := _shell.view_rect()
	var free := Rect2(_shell.free_view_rect().position + view.position, _shell.free_view_rect().size)
	var paper := Rect2(canvas.get_global_rect().position + canvas.pan(), canvas.paper_size() * canvas.zoom())
	var world: SubViewport = null
	for child: Node in _shell.view_container().get_children():
		if child is SubViewport:
			world = child
	var details := {"sheet": String(session.sheet(sheet_id).get("title", "")), "compose_ms": compose_ms, "unplaced": session.unplaced_count(sheet_id),
		"paper": [paper.position, paper.size], "free": [free.position, free.size], "list_w": editor.page().side_panel().size.x,
		"fit_area": editor.page().canvas_fit_area().size, "issues": editor.page().strip().issue_lines().size()}
	_record_check("sheets", "sheets_%s_%s" % [preset, kind], drawn and editor.is_page_shown() and not _shell.view_container().visible \
		and world != null and world.render_target_update_mode == SubViewport.UPDATE_DISABLED and free.grow(0.5).encloses(paper), details)
	await _shot_png("sheets_%s_%s" % [preset, kind], "sheets")

# --- end T-221 A ---


## T-283: an attached drawing (scenario `dxf_attach`, see [method Scenario._read_dxf_attach]): the preview after a drop, the base map in
## the view with a drawn line read as a design, a plan sheet over the drawing, and the Model as DXF dialog.
func _capture_dxf_attach() -> void:
	const CHECK := "dxf_attach"
	var block: Dictionary = _scenario.dxf_attach
	var wait_s := float(block["wait_s"])
	var window := Rect2(Vector2.ZERO, get_viewport().get_visible_rect().size)
	var file: String = Scenario.expand_variables(String(block["file"]), {"COYPU_CAPTURE_SAMPLES": OS.get_environment("COYPU_CAPTURE_SAMPLES").replace("\\", "/")})
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	var dialog := _shell.import_dialog()
	var preview := dialog.dxf_preview()
	_shell.open_dropped_files(PackedStringArray([file]))
	var previewed := await _wait_until(func() -> bool: return dialog.step() == ImportDialog.STEP_SETTINGS and not preview.picture().lines.is_empty(), wait_s)
	await _frames(10)
	var rect := Rect2(Vector2(dialog.position), Vector2(dialog.size))
	_record_check(CHECK, "dxf_attach_preview", previewed and window.encloses(rect) and preview.error_text().is_empty(),
		{"dialog": [rect.position, rect.size], "place": preview.place_label().text, "layers": preview.layer_checks().size()})
	await _shot_png("dxf_attach_preview", CHECK)
	await dialog.go_next()
	var imported := await _wait_until(func() -> bool: return dialog.step() == ImportDialog.STEP_RESULT, wait_s)
	var drawings := func() -> Array: return Session.sources().filter(func(entry: Dictionary) -> bool: return String(entry.get("format_id", "")) == "dxf")
	await _wait_until(func() -> bool: return not (drawings.call() as Array).is_empty(), wait_s)
	var source := "" if (drawings.call() as Array).is_empty() else String(((drawings.call() as Array)[0] as Dictionary)["id"])
	dialog.hide()
	_record_check(CHECK, "dxf_attach_imported", imported and not source.is_empty(), {"source": source})

	var at: Array = block["line_at"]
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.fly_to(Origin.to_base64(float(at[0]), float(at[1]), Origin.base_point().z))
	(camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera).set_view(0.0, 0.9, 260.0)
	_shell.ribbon().set_active_tab(Ribbon.TAB_CONSTRUCT)
	await get_tree().create_timer(3.0).timeout
	await _wait_until(func() -> bool: return camera_manager.mode() == CameraManager.Mode.ORBIT, wait_s)
	await _shot_png("dxf_attach_view", CHECK)
	var editor: AlignmentEditor = _main.alignment_editor()
	editor.start_line_design(source)
	var found := await editor.line_design_tool().pick_plan(float(at[0]), float(at[1]), 5.0)
	await _frames(10)
	var report := editor.line_design_tool().dialog()
	_record_check(CHECK, "dxf_attach_line", found and report.visible and report.error_text().is_empty() and editor.line_design_tool().ghost().vertex_count() > 2,
		{"ghost": editor.line_design_tool().ghost().vertex_count()})
	await _shot_png("dxf_attach_line", CHECK)
	editor.line_design_tool().cancel()

	var design := await _derive_first_import(editor)
	Session.selection().clear()
	var sheets: SheetsEditor = _main.sheets_editor()
	_shell.ribbon().set_active_tab(Ribbon.TAB_DRAWINGS)
	var generation := sheets.generation_dialog()
	sheets.on_command(Ribbon.CMD_SHEETS_GENERATE)
	await _wait_until(func() -> bool: return SetGenerationDialog.designs_of(Session.alignments()).any(
		func(entry: Dictionary) -> bool: return String(entry.get("alignment_id", "")) == design), wait_s)
	generation.prepare(Session.alignments(), design)
	await _wait_until(func() -> bool: return generation.set_choice().item_count > 0, wait_s)
	if generation.builtin_set_index() >= 0:
		generation.set_choice().select(generation.builtin_set_index())
	generation.from_field().set_value(float(block["range"][0]))
	generation.to_field().set_value(float(block["range"][1]))
	var outcome: Dictionary = await generation.run()
	generation.hide()
	var plan := ""
	for sheet_id: Variant in (outcome.get("result", {}) as Dictionary).get("sheet_ids", []):
		if plan.is_empty() and String(sheets.session().sheet(String(sheet_id)).get("title", "")).begins_with("Plan "):
			plan = String(sheet_id)
	if plan.is_empty():
		_errors.append("dxf_attach: no plan sheet was generated: %s" % String(outcome.get("message", "")))
		return
	sheets.show_sheet(plan)
	var session := sheets.session()
	var canvas := sheets.page().canvas()
	await _wait_until(func() -> bool: return session.fonts_loaded() and canvas.composition() == session.composition(plan) and canvas.has_sheet(), wait_s)
	var options := sheets.page().options_dialog()
	var viewport_id := ""
	for frame: Dictionary in ViewportTool.frames_of(canvas.composition()):
		if String(frame["kind"]) == "plan" and viewport_id.is_empty():
			viewport_id = String(frame["id"])
	await options.open(plan, viewport_id)
	var underlay := options.underlay_block()
	if underlay.source_check(source) != null:
		underlay.source_check(source).button_pressed = true
		underlay.colours_choice().select(1)
		underlay.layer_check(source, "FENCE").button_pressed = false
	await _frames(6)
	rect = Rect2(Vector2(options.position), Vector2(options.size))
	_record_check(CHECK, "dxf_attach_options", options.visible and window.encloses(rect) and underlay.source_check(source) != null and underlay.source_check(source).button_pressed, {"dialog": [rect.position, rect.size]})
	await _shot_png("dxf_attach_options", CHECK)
	var applied := await options.apply()
	options.hide()
	await _wait_until(func() -> bool: return not session.is_composing() and canvas.composition() == session.composition(plan), wait_s)
	canvas.fit()
	# The middle of the plan, close up, where the drawing lies under the design.
	var close := canvas.zoom() * 3.0
	canvas.set_view(close, canvas.fit_area().get_center() - Vector2(canvas.paper_size().x * 0.5, canvas.paper_size().y * 0.38) * close)
	await _frames(6)
	var layers := {}
	for path: Dictionary in (canvas.composition().get("result", {}) as Dictionary).get("paths", []):
		if String(path.get("layer", "")).begins_with("basemap.dxf."):
			layers[String(path["layer"])] = true
	_record_check(CHECK, "dxf_attach_sheet", applied != null and applied.type == "res" and layers.has("basemap.dxf.kerb") and not layers.has("basemap.dxf.fence"),
		{"layers": layers.keys()})
	await _shot_png("dxf_attach_sheet", CHECK)

	var export := sheets.model_dxf_dialog()
	await sheets.on_command(Ribbon.CMD_MODEL_DXF)
	await _wait_until(func() -> bool: return not export.layer_keys().is_empty(), wait_s)
	# A fictional folder: the dialog is only shown, and the picture names no folder of this machine.
	export.path_field().text = "/projects/drawings/kralupy.dxf"
	await _frames(6)
	rect = Rect2(Vector2(export.position), Vector2(export.size))
	_record_check(CHECK, "dxf_attach_export", export.visible and window.encloses(rect) and export.error_text().is_empty(), {"dialog": [rect.position, rect.size]})
	await _shot_png("dxf_attach_export", CHECK)
	export.hide()
	sheets.show_page(false)
	await _frames(4)


## T-284: the index sheet of the set, whole and close up; then a plan sheet with a table of its elements under a shortened plan, a revision
## cloud, a callout to the next sheet and a note, drawn through the tool by mouse events; the table's options; and the Export dialog.
func _index_shots(editor: SheetsEditor, sheet_ids: Array, plan: String, wait_s: float) -> void:
	var page := editor.page()
	var session := editor.session()
	var canvas := page.canvas()
	var tool := page.viewport_tool()
	var window := Rect2(Vector2.ZERO, Vector2(get_window().size))
	var composed := func(sheet_id: String) -> bool:
		return not session.is_composing() and not session.composition(sheet_id).is_empty() and canvas.composition() == session.composition(sheet_id)
	var has := func(sheet_id: String, prefix: String) -> bool:
		return composed.call(sheet_id) and not ViewportTool.paper_paths(session.composition(sheet_id), [], prefix).is_empty()
	var index := String(sheet_ids[1])  # after the cover
	editor.show_sheet(index)
	var drawn := await _wait_until(func() -> bool: return session.fonts_loaded() and composed.call(index), wait_s)
	canvas.fit()
	await _frames(6)
	var kinds := ViewportTool.frames_of(canvas.composition()).map(func(frame: Dictionary) -> String: return String(frame["kind"]))
	_record_check("sheets", "sheets_index", drawn and kinds.has("table") and kinds.has("key_plan"), {"kinds": kinds,
		"issues": page.strip().issue_lines()})
	await _shot_png("sheets_index", "sheets")
	var fitted := canvas.zoom()
	var paper := canvas.paper_size()
	for part: Array in [["sheets_index_list", Vector2(0.25, 0.2)], ["sheets_index_key_plan", Vector2(0.75, 0.5)]]:
		canvas.set_view(fitted * 2.6, canvas.fit_area().get_center() - paper * (part[1] as Vector2) * fitted * 2.6)
		await _frames(6)
		await _shot_png(String(part[0]), "sheets")
	editor.show_sheet(plan)
	await _wait_until(composed.bind(plan), wait_s)
	var frame := {}
	for candidate: Dictionary in ViewportTool.frames_of(canvas.composition()):
		if String(candidate["kind"]) == "plan":
			frame = candidate
			break
	var rect: Rect2 = frame["rect"]
	var band := rect.size.y * 0.36
	await session.send("sheet.set", {"sheet_id": plan, "revisions": [
		{"rev": "A", "date": "2026-11-02", "description": "First issue", "by": "A. Drafter"},
		{"rev": "B", "date": "2026-12-01", "description": "Curve moved", "by": "A. Drafter"}]})
	await session.send("viewport.set", {"sheet_id": plan, "viewport_id": frame["id"], "rect": [rect.position.x, rect.position.y + band,
		rect.size.x, rect.size.y - band]})
	var design := Session.alignments().filter(func(entry: Dictionary) -> bool: return bool(entry.get("design", false)))[0] as Dictionary
	var held: Dictionary = (await session.send("sheet.get", {"sheet_id": plan})).result
	var table := ViewportTool.new_viewport("table", Rect2(rect.position.x + 5.0, rect.position.y + 2.0, rect.size.x - 10.0, band - 7.0), held, design)
	for viewport: Dictionary in held["viewports"]:
		if viewport["id"] == frame["id"]:
			table["target"] = viewport["target"]
	var added := await session.send("viewport.add", {"sheet_id": plan, "viewport": table})
	var upper := Rect2(rect.position + Vector2(0.0, band), rect.size - Vector2(0.0, band))
	await _wait_until(func() -> bool: return composed.call(plan) and ViewportTool.frames_of(canvas.composition()).any(
		func(candidate: Dictionary) -> bool: return String(candidate["kind"]) == "table"), wait_s)
	canvas.fit()
	await _frames(2)
	fitted = canvas.zoom()
	paper = canvas.paper_size()
	var drag := func(kind: String, from: Vector2, to: Vector2) -> void:
		page.start_mark(kind)
		tool.handle_event(_paper_button(canvas, from, true))
		for step in range(1, 7):
			var motion := InputEventMouseMotion.new()
			motion.position = ViewportTool.paper_to_canvas(from.lerp(to, step / 6.0), paper.y, canvas.zoom(), canvas.pan())
			tool.handle_event(motion)
		tool.handle_event(_paper_button(canvas, to, false))
	var at := func(x: float, y: float) -> Vector2: return upper.position + upper.size * Vector2(x, y)
	drag.call("cloud", at.call(0.28, 0.4), at.call(0.42, 0.62))
	await _wait_until(has.bind(plan, "mark:m1:"), wait_s)
	drag.call("callout_circle", at.call(0.6, 0.42), at.call(0.68, 0.6))
	var dialog := page.mark_dialog()
	await _wait_until(func() -> bool: return dialog.visible, wait_s)
	var next := sheet_ids.find(plan) + 1
	for item in dialog.sheet_choice().item_count:
		if String(dialog.sheet_choice().get_item_metadata(item)) == String(sheet_ids[next]):
			dialog.sheet_choice().select(item)
			dialog.sheet_choice().item_selected.emit(item)
	await _wait_until(func() -> bool: return dialog.viewport_choice().item_count > 1, wait_s)
	dialog.viewport_choice().select(1)
	await _frames(6)
	var box := Rect2(Vector2(dialog.position), Vector2(dialog.size))
	_record_check("sheets", "sheets_callout_dialog", dialog.visible and window.encloses(box), {"dialog": [box.position, box.size]})
	await _shot_png("sheets_callout_dialog", "sheets")
	dialog.confirmed.emit()
	dialog.hide()
	await _wait_until(has.bind(plan, "mark:m2:"), wait_s)
	drag.call("note", at.call(0.8, 0.5), at.call(0.84, 0.78))
	await _wait_until(func() -> bool: return dialog.visible, wait_s)
	dialog.note_edit().text = "Keep the existing\ndrain until stage 2"
	dialog.confirmed.emit()
	dialog.hide()
	drawn = await _wait_until(has.bind(plan, "mark:m3:"), wait_s)
	await _frames(6)
	_record_check("sheets", "sheets_table_marks", drawn and added != null and added.type == "res", {"selection": tool.selection(),
		"issues": page.strip().issue_lines()})
	await _shot_png("sheets_table_marks", "sheets")
	page.set_arranging(false)
	for part: Array in [["sheets_marks_close", upper.position + upper.size * Vector2(0.38, 0.55), 3.2],
			["sheets_callout_close", upper.position + upper.size * Vector2(0.72, 0.6), 3.2],
			["sheets_table_close", Vector2(rect.position.x + 104.0, rect.position.y + band - 50.0), 4.2]]:
		var zoom := fitted * float(part[2])
		var centre: Vector2 = part[1]
		canvas.set_view(zoom, canvas.fit_area().get_center() - Vector2(centre.x, paper.y - centre.y) * zoom)
		await _frames(6)
		await _shot_png(String(part[0]), "sheets")
	# The sheet with the panels hidden, its plan and its table across the whole window.
	_shell.set_chrome_visible(false)
	await _frames(6)
	var wide := canvas.fit_area().size.x / (rect.size.x * 0.62)
	var centre := Vector2(rect.position.x + rect.size.x * 0.31, rect.position.y + band + 10.0)
	canvas.set_view(wide, canvas.fit_area().get_center() - Vector2(centre.x, paper.y - centre.y) * wide)
	await _frames(6)
	await _shot_png("sheets_table_marks_wide", "sheets")
	_shell.set_chrome_visible(true)
	await _frames(6)
	canvas.fit()
	await page.open_viewport_options(String(added.result.get("viewport_id", "")))
	await _frames(6)
	var options := page.options_dialog()
	box = Rect2(Vector2(options.position), Vector2(options.size))
	_record_check("sheets", "sheets_table_options", options.table_options().is_visible_in_tree() and window.encloses(box),
		{"dialog": [box.position, box.size]})
	await _shot_png("sheets_table_options", "sheets")
	options.hide()
	var export := editor.export_dialog()
	editor.on_command(Ribbon.CMD_SHEETS_EXPORT)
	export.prepare(PackedStringArray([index, plan]), session.set_of_sheet(plan), "")
	export.path_field().text = "/projects/drawings/plans.pdf"  # a fictional folder: the dialog is only shown
	export.format_check("png").button_pressed = true
	await _frames(4)
	_record_check("sheets", "sheets_export_png", export.visible and not export.resolution_choice().disabled, {"note": export.note_text()})
	await _shot_png("sheets_export_png", "sheets")
	export.hide()
	editor.show_page(false)
	await _frames(4)


## T-258: the plan sheet's notes and legend close up, its Sheet properties dialog, then New viewport → Notes with its options.
func _sheet_editing_shots(editor: SheetsEditor, plan: String, wait_s: float) -> void:
	var page := editor.page()
	var session := editor.session()
	editor.show_sheet(plan)
	await _wait_until(func() -> bool: return not session.composition(plan).is_empty() and page.canvas().composition() == session.composition(plan), wait_s)
	var canvas := page.canvas()
	canvas.fit()
	await _frames(4)
	# The band above the title block, close up: the notes (its left half on the A1 plan) and the legend (its right half),
	# each centred in the fit area at eight times the fitted zoom.
	var paper := canvas.paper_size()
	var close := canvas.zoom() * 8.0
	for part: Array in [["sheets_plan_notes", Vector2(0.40, 0.815)], ["sheets_plan_legend", Vector2(0.637, 0.815)]]:
		var at := Vector2(paper.x * (part[1] as Vector2).x, paper.y * (part[1] as Vector2).y)
		canvas.set_view(close, canvas.fit_area().get_center() - at * close)
		await _frames(6)
		_record_check("sheets", String(part[0]), canvas.has_sheet(), {"zoom": canvas.zoom()})
		await _shot_png(String(part[0]), "sheets")
	canvas.fit()
	var window := Rect2(Vector2.ZERO, Vector2(get_window().size))
	await page.open_sheet_properties()
	await _frames(4)
	var properties := page.properties_dialog()
	properties.add_revision()
	await _frames(2)
	var rect := Rect2(Vector2(properties.position), Vector2(properties.size))
	_record_check("sheets", "sheets_properties_dialog", properties.visible and window.encloses(rect) and not properties.field_edits().is_empty(),
		{"dialog": [rect.position, rect.size], "fields": properties.field_edits().size(), "revisions": properties.revision_rows().size()})
	await _shot_png("sheets_properties_dialog", "sheets")
	properties.hide()
	await _frames(2)
	# New viewport → Notes: the notes viewport is added and its options open, where a note is typed.
	var added := await page.add_notes_viewport()
	await _frames(4)
	var options := page.options_dialog()
	options.notes_edit().text = "Notes added on the sheet.\n\n- Wrapped to the viewport's width.\n- Kept with the sheet."
	options.notes_edit().text_changed.emit()
	await _frames(2)
	rect = Rect2(Vector2(options.position), Vector2(options.size))
	_record_check("sheets", "sheets_viewport_options_notes", added != null and added.type == "res" and options.visible \
		and window.encloses(rect) and options.notes_edit().visible, {"dialog": [rect.position, rect.size],
		"viewport": String(options.chosen_viewport().get("id", ""))})
	await _shot_png("sheets_viewport_options_notes", "sheets")
	options.hide()
	await _frames(2)
	await _arrange_shots(editor, plan, wait_s)


## T-221 B: Arrange mode on the plan sheet, by mouse events on its tool: the plan viewport selected with its handles, then its options;
## an aligned dimension being placed between two key points, its line following the pointer; and a label being dragged. The plan is shown
## close up at four times the fitted zoom around what is pictured. Each check records what the tool holds.
func _arrange_shots(editor: SheetsEditor, plan: String, wait_s: float) -> void:
	var page := editor.page()
	var session := editor.session()
	var canvas := page.canvas()
	var tool := page.viewport_tool()
	var window := Rect2(Vector2.ZERO, Vector2(get_window().size))
	await _wait_until(func() -> bool: return not session.is_composing() and canvas.composition() == session.composition(plan), wait_s)
	var composition := canvas.composition()
	var frame := {}
	for candidate: Dictionary in ViewportTool.frames_of(composition):
		if String(candidate["kind"]) == "plan":
			frame = candidate
			break
	if frame.is_empty():
		_errors.append("sheets: the plan sheet has no plan viewport")
		return
	var rect: Rect2 = frame["rect"]
	page.set_arranging(true)
	canvas.fit()
	await _frames(2)
	var inside := rect.position + Vector2(4.0, 4.0)
	tool.handle_event(_paper_button(canvas, inside, true))
	tool.handle_event(_paper_button(canvas, inside, false))
	await _frames(4)
	_record_check("sheets", "sheets_arrange_selected", tool.selection().get("id", "") == frame["id"] and page.arrange_hint().is_visible_in_tree(),
		{"selection": tool.selection(), "hint": page.arrange_hint().text})
	await _shot_png("sheets_arrange_selected", "sheets")
	tool.handle_event(_paper_button(canvas, inside, true, true))
	await _wait_until(func() -> bool: return page.options_dialog().visible, wait_s)
	await _frames(4)
	var options := page.options_dialog()
	var dialog := Rect2(Vector2(options.position), Vector2(options.size))
	_record_check("sheets", "sheets_arrange_options", options.visible and window.encloses(dialog) \
		and String(options.chosen_viewport().get("id", "")) == frame["id"], {"dialog": [dialog.position, dialog.size]})
	await _shot_png("sheets_arrange_options", "sheets")
	options.hide()
	await _frames(2)
	# Two key points of the plan, from the composer's own ticks: the first two in the frame, sorted by station.
	var ticks: Array = []
	for path: Dictionary in ViewportTool.paper_paths(composition, [], "key_point:%s:" % frame["id"]):
		var points: PackedVector2Array = path["points"]
		ticks.append({"station": String(path["key"]).get_slice(":", 2).to_int(), "at": (points[0] + points[points.size() - 1]) * 0.5})
	ticks.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return int(a["station"]) < int(b["station"]))
	var pair: Array[Vector2] = []
	for index in ticks.size():
		for other in range(index + 1, ticks.size()):
			var apart := (ticks[index]["at"] as Vector2).distance_to(ticks[other]["at"])
			if pair.is_empty() and apart >= 30.0 and apart <= 120.0:
				pair = [ticks[index]["at"], ticks[other]["at"]]
	if pair.is_empty() and ticks.size() >= 2:
		pair = [ticks[0]["at"], ticks[1]["at"]]
	if pair.size() == 2:
		var first := pair[0]
		var second := pair[1]
		var middle := (first + second) * 0.5
		canvas.set_view(canvas.zoom() * 4.0, canvas.fit_area().get_center() - Vector2(middle.x, canvas.paper_size().y - middle.y) * canvas.zoom() * 4.0)
		await _frames(2)
		page.start_dimension("linear_aligned")
		for point: Vector2 in [first, second]:
			var count := tool.dimension_tool().picked_anchors().size()
			tool.handle_event(_paper_button(canvas, point, true))
			tool.handle_event(_paper_button(canvas, point, false))
			await _wait_until(func() -> bool: return tool.dimension_tool().picked_anchors().size() > count, wait_s)
		var along := (second - first).normalized()
		var pointer := middle + Vector2(-along.y, along.x) * 10.0
		var motion := InputEventMouseMotion.new()
		motion.position = ViewportTool.paper_to_canvas(pointer, canvas.paper_size().y, canvas.zoom(), canvas.pan())
		tool.handle_event(motion)
		await _frames(4)
		_record_check("sheets", "sheets_dimension_placing", tool.dimension_tool().needs_offset(), {"anchors": tool.dimension_tool().picked_anchors(),
			"offset_mm": tool.dimension_tool().picked_offset(), "hint": page.arrange_hint().text})
		await _shot_png("sheets_dimension_placing", "sheets")
		tool.cancel()
	else:
		_errors.append("sheets: the plan viewport shows fewer than two key points")
	# A label of the plan, dragged and held before the release, close up.
	canvas.fit()
	await _frames(2)
	var fitted := canvas.zoom()
	var label := {}
	# A level label near the frame's middle reads best: the candidates are tried in that order.
	var centre := rect.get_center()
	var labels := LabelTool.labels_of(composition).filter(func(candidate: Dictionary) -> bool:
		return String(candidate["viewport"]) == String(frame["id"]) and absf(float(candidate["rotation"])) < 0.2)
	labels.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return (a["anchor"] as Vector2).distance_to(centre) < (b["anchor"] as Vector2).distance_to(centre))
	for candidate: Dictionary in labels:
		var turn := Vector2(cos(float(candidate["rotation"])), sin(float(candidate["rotation"])))
		var grab: Vector2 = candidate["origin"] + (turn + Vector2(-turn.y, turn.x)) * 0.3 * float(candidate["em_mm"])
		tool.handle_event(_paper_button(canvas, grab, true))
		if String(tool.selection().get("kind", "")) == "label":
			label = candidate
			var close := fitted * 4.0
			canvas.set_view(close, canvas.fit_area().get_center() - Vector2(grab.x, canvas.paper_size().y - grab.y) * close)
			var drop := grab + Vector2(9.0, 7.0)
			for step in range(1, 7):
				var drag := InputEventMouseMotion.new()
				drag.position = ViewportTool.paper_to_canvas(grab.lerp(drop, step / 6.0), canvas.paper_size().y, canvas.zoom(), canvas.pan())
				tool.handle_event(drag)
			break
		tool.handle_event(_paper_button(canvas, grab, false))
	await _frames(4)
	_record_check("sheets", "sheets_label_drag", not label.is_empty() and tool.is_dragging(), {"label": String(label.get("key", ""))})
	await _shot_png("sheets_label_drag", "sheets")
	tool.cancel()
	page.set_arranging(false)
	canvas.fit()
	await _frames(2)


## A left-button event at the paper point `paper` (mm) of `canvas`, through the canvas's own mapping.
func _paper_button(canvas: SheetCanvas, paper: Vector2, pressed: bool, double := false) -> InputEventMouseButton:
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.pressed = pressed
	event.double_click = double
	event.position = ViewportTool.paper_to_canvas(paper, canvas.paper_size().y, canvas.zoom(), canvas.pan())
	return event


## Every track corridor in the scene: its alignment, the chunks it keeps and the nodes under it, so a chunk left behind by an edit shows
## as nodes the corridor does not keep.
func _corridor_census() -> Array:
	var found: Array = []
	var pending: Array[Node] = [get_tree().root]
	while not pending.is_empty():
		var node: Node = pending.pop_back()
		if node is TrackCorridor:
			var corridor := node as TrackCorridor
			found.append({"alignment": corridor.alignment_id().left(8), "kept": corridor.chunk_count(), "nodes": corridor.get_child_count(),
				"visible": corridor.is_visible_in_tree()})
		pending.append_array(node.get_children())
	return found


## Coroutine. Holds the orbit camera over PI `index` of the design in edit mode, looking down from the south at `distance_m`, and waits
## until it stands still with the PI in view. False, with the reason recorded, otherwise.
func _parallel_view(editor: AlignmentEditor, index: int, distance_m: float, preset: String) -> bool:
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.fly_to(editor.session().world_position64(index))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(_DRAG_VIEW_YAW, _DRAG_VIEW_PITCH, distance_m)
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("parallel_track %s: the camera did not come to rest within %.0f s" % [preset, _DRAG_STILL_TIMEOUT_S])
		return false
	if not editor.handles().in_view(index):
		_errors.append("parallel_track %s: PI %d is not in view" % [preset, index])
		return false
	# Integration 6: edit mode opens the Profile tab at its edit height (T-175), which in a preset with floating panels covers the middle
	# of the 3D view, where the PI stands. The Timeline tab leaves it free, as it did when this scenario was written (T-178).
	if _under_a_panel(_window_point(editor.handles().screen_position(index))):
		_shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
		await _frames(4)
		if _under_a_panel(_window_point(editor.handles().screen_position(index))):
			_errors.append("parallel_track %s: PI %d is under a panel" % [preset, index])
			return false
	return true


## Whether a window point lies under a dock or floating panel that covers part of the 3D view.
func _under_a_panel(window_point: Vector2) -> bool:
	var origin := _shell.view_rect().position
	for rect: Rect2 in _shell.view_exclusions():
		if Rect2(rect.position + origin, rect.size).has_point(window_point):
			return true
	return false


## The window point of a point of the 3D view: the view is a container's child, so its events map through the container's rect.
func _window_point(view_point: Vector2) -> Vector2:
	var container := _main.world_viewport().get_parent() as Control
	var rect := container.get_global_rect() if container != null else Rect2(Vector2.ZERO, get_viewport().get_visible_rect().size)
	return rect.position + view_point * _view_scale()


func _view_scale() -> Vector2:
	var world_size := Vector2(_main.world_viewport().size)
	var container := _main.world_viewport().get_parent() as Control
	var rect := container.get_global_rect() if container != null else Rect2(Vector2.ZERO, get_viewport().get_visible_rect().size)
	return rect.size / world_size


func _send_button(button: MouseButton, pressed: bool, position: Vector2) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = button
	event.pressed = pressed
	event.position = position
	event.global_position = position
	event.button_mask = MOUSE_BUTTON_MASK_LEFT if button == MOUSE_BUTTON_LEFT and pressed else 0
	Input.parse_input_event(event)


func _frames(count: int) -> void:
	for i in count:
		await get_tree().process_frame


func _finish() -> void:
	if _shell != null and is_instance_valid(_shell):
		_shell.close_dialogs()
		_shell.set_chrome_visible(true)
	for problem in _errors:
		printerr("capture: ERROR %s" % problem)
	for warning in _warnings:
		print("capture: WARNING %s" % warning)
	var manifest := {
		"scenario": _scenario.scenario_name if _scenario != null else "",
		"godot": _godot_version(),
		"adapter": RenderingServer.get_video_adapter_name(),
		"resolution": [_scenario.resolution.x, _scenario.resolution.y] if _scenario != null else [],
		"git_commit": OS.get_environment("COYPU_CAPTURE_COMMIT"),
		"shots": _manifest_shots,
		"perf": _manifest_perf,
		"perf_baseline": _manifest_perf_baseline,
		"output": _manifest_output,
		"checks": _manifest_checks,
		"skipped": _skipped,
		"warnings": _warnings,
		"errors": _errors,
	}
	if not _round_trip_file.is_empty():
		if FileAccess.file_exists(_round_trip_file):
			DirAccess.remove_absolute(_round_trip_file)
		var folder := _round_trip_file.get_base_dir()
		if DirAccess.dir_exists_absolute(folder):
			DirAccess.remove_absolute(folder)
	var path := _out_dir.path_join("manifest.json")
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		printerr("capture: ERROR cannot write %s (%s)" % [path, error_string(FileAccess.get_open_error())])
		_errors.append("manifest not written")
	else:
		file.store_string(JSON.stringify(manifest, "\t"))
		file.close()
		print("capture: manifest %s" % path)

	var exit_code := 0 if _errors.is_empty() else 1
	Backend.shutdown()
	get_tree().quit(exit_code)


static func _mode_of(camera: String) -> CameraManager.Mode:
	match camera:
		"wayside":
			return CameraManager.Mode.WAYSIDE
		"cab":
			return CameraManager.Mode.CAB
		"front":
			return CameraManager.Mode.FRONT
		_:
			return CameraManager.Mode.ORBIT


static func _godot_version() -> String:
	var info := Engine.get_version_info()
	return "%d.%d.%d" % [info["major"], info["minor"], info["patch"]]


static func _default_out_dir(scenario_name: String) -> String:
	var now := Time.get_datetime_dict_from_system()
	var stamp := "%04d%02d%02d-%02d%02d%02d" % [now["year"], now["month"], now["day"], now["hour"], now["minute"], now["second"]]
	return _repository_root().path_join("captures").path_join("%s-%s" % [stamp, scenario_name])


## The repository root: the folder above `client/`, as an absolute path with forward slashes.
static func _repository_root() -> String:
	return ProjectSettings.globalize_path("res://").path_join("..").simplify_path()


## Mean and standard deviation of the Rec. 709 luma of the image's (gamma-encoded) 8-bit values, scaled to
## 0..1, as a [Vector2] (x = mean, y = std). An empty image is (0, 0), which [method Scenario.frame_problem]
## calls blank.
static func luma_stats(image: Image) -> Vector2:
	var rgb := image.duplicate() as Image
	rgb.convert(Image.FORMAT_RGB8)
	var data := rgb.get_data()
	var pixel_count := data.size() / 3
	if pixel_count == 0:
		return Vector2.ZERO
	var sum := 0.0
	var sum_squares := 0.0
	var i := 0
	while i < data.size():
		var luma := (0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2]) / 255.0
		sum += luma
		sum_squares += luma * luma
		i += 3
	var mean := sum / pixel_count
	var variance := maxf(sum_squares / pixel_count - mean * mean, 0.0)
	return Vector2(mean, sqrt(variance))


## Fraction (0..1) of the image's pixels whose colour differs from `background` by more than `tolerance` in
## any channel (colour components 0..1). 0 for an image that is all background, or empty.
static func scene_fraction(image: Image, background: Color, tolerance: float) -> float:
	var rgb := image.duplicate() as Image
	rgb.convert(Image.FORMAT_RGB8)
	var data := rgb.get_data()
	var pixel_count := data.size() / 3
	if pixel_count == 0:
		return 0.0
	var limit := tolerance * 255.0
	var bg_r := background.r * 255.0
	var bg_g := background.g * 255.0
	var bg_b := background.b * 255.0
	var differing := 0
	var i := 0
	while i < data.size():
		if absf(data[i] - bg_r) > limit or absf(data[i + 1] - bg_g) > limit or absf(data[i + 2] - bg_b) > limit:
			differing += 1
		i += 3
	return float(differing) / pixel_count


## Frame-time statistics over `frame_ms` (one entry per rendered frame, milliseconds). Percentiles are
## nearest-rank on the sorted samples. Empty input gives all zeros.
static func frame_stats(frame_ms: PackedFloat64Array) -> Dictionary:
	var stats := {
		"frames": frame_ms.size(), "mean_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "max_ms": 0.0,
		"over_16_7_ms": 0, "over_33_3_ms": 0,
	}
	if frame_ms.is_empty():
		return stats
	var sorted := frame_ms.duplicate()
	sorted.sort()
	var total := 0.0
	for ms in frame_ms:
		total += ms
		if ms > _OVER_60HZ_MS:
			stats["over_16_7_ms"] += 1
		if ms > _OVER_30HZ_MS:
			stats["over_33_3_ms"] += 1
	stats["mean_ms"] = total / frame_ms.size()
	stats["p50_ms"] = _percentile(sorted, 0.50)
	stats["p95_ms"] = _percentile(sorted, 0.95)
	stats["p99_ms"] = _percentile(sorted, 0.99)
	stats["max_ms"] = sorted[sorted.size() - 1]
	return stats


static func _percentile(sorted: PackedFloat64Array, fraction: float) -> float:
	var rank := clampi(ceili(fraction * sorted.size()), 1, sorted.size())
	return sorted[rank - 1]


## T-235 A: a shot's `wait_settled` waits through the scene's [ViewSettle] (10 s), after the shot's own waits. Returns `{ok, settle_s}` and
## the sources still loading when it failed, which is an error.
func _wait_settled(shot_name: String) -> Dictionary:
	var settle: ViewSettle = _main.view_settle()
	var started := Time.get_ticks_usec()
	var result: Dictionary = await settle.wait_settled(ViewSettle.DEFAULT_TIMEOUT_S)
	var entry := {"ok": bool(result.get("ok", false)), "settle_s": (Time.get_ticks_usec() - started) / 1e6}
	if not entry["ok"]:
		entry["pending"] = result.get("pending", [])
		_errors.append("shot '%s': the view did not settle: %s" % [shot_name, ", ".join(PackedStringArray(entry["pending"]))])
	print("capture: settled %s %s" % [shot_name, JSON.stringify(entry)])
	return entry


## The multiplier of every time budget (COYPU_TIMING_SCALE, default 1).
static func _timing_scale() -> float:
	var text := OS.get_environment("COYPU_TIMING_SCALE")
	return text.to_float() if text.is_valid_float() and text.to_float() > 0.0 else 1.0


## T-235 A: the `output` block, from the view the last shot left. Each still and panorama is made by the Output mode's own [RealtimeStill]
## and [Panorama360] into the capture folder, then the edge pair and the colour cube are checked.
func _capture_output() -> void:
	var block: Dictionary = _scenario.output
	var mode: OutputMode = _main.output_mode()
	var results := {}
	if not (block["edge_pair"] as Array).is_empty() and _mast != null:
		# The edge pair compares the mast's silhouette: it stands on the camera's line of sight, wherever the last shot left the camera.
		var camera: Camera3D = _main.view_camera()
		Origin.place(_mast, Origin.render_to_base(camera.global_position - camera.global_transform.basis.z * OUTPUT_MAST_DISTANCE_M))
		await _frames(3)
	for still: Dictionary in block["stills"]:
		var still_name := String(still["name"])
		var spec := {
			"width": int(still["width"]), "height": int(still["height"]), "supersample": int(still.get("supersample", 1)),
			"look": String(still.get("look", "presentation")), "path": _out_dir.path_join(still_name + ".png"),
		}
		var result: Dictionary = await mode.still().capture(spec)
		results[still_name] = result
		var entry := {"name": still_name, "kind": "still", "spec": spec.duplicate(), "result": result.duplicate()}
		entry["spec"].erase("path")
		entry["result"].erase("path")
		_manifest_output.append(entry)
		var refused_too_large := String(result.get("key", "")) == RealtimeStill.TOO_LARGE_KEY
		var passed := bool(result.get("ok", false)) or (refused_too_large and bool(still.get("may_refuse", false)))
		var details := {"outcome": "rendered" if result.get("ok", false) else String(result.get("key", "")),
			"render_s": result.get("render_s"), "settle_s": result.get("settle_s")}
		if result.get("ok", false) and still.has("max_render_s"):
			var bound := float(still["max_render_s"]) * _timing_scale()
			details["max_render_s"] = bound
			passed = passed and float(result["render_s"]) <= bound
		if result.get("ok", false):
			var image := Image.load_from_file(spec["path"])
			details["image_size"] = [image.get_width(), image.get_height()] if image != null else []
			passed = passed and image != null and image.get_size() == Vector2i(int(still["width"]), int(still["height"]))
		_record_check("output_still", still_name, passed, details)
	for panorama: Dictionary in block["panoramas"]:
		var panorama_name := String(panorama["name"])
		var spec := {"width": int(panorama["width"]), "look": String(panorama.get("look", "presentation")),
			"path": _out_dir.path_join(panorama_name + ".png")}
		var result: Dictionary = await mode.panorama().capture(spec)
		results[panorama_name] = result
		var entry := {"name": panorama_name, "kind": "panorama", "width": spec["width"], "result": result.duplicate()}
		entry["result"].erase("path")
		_manifest_output.append(entry)
		var image := Image.load_from_file(spec["path"]) if result.get("ok", false) else null
		var good := image != null and image.get_size() == Vector2i(int(spec["width"]), int(spec["width"]) / 2)
		_record_check("output_panorama", panorama_name, good,
				{"render_s": result.get("render_s"), "settle_s": result.get("settle_s"), "outcome": "rendered" if good else String(result.get("key", ""))})
	if not (block["edge_pair"] as Array).is_empty():
		_check_edge_pair(block["edge_pair"], results)
	if not (block["colour_cube"] as Dictionary).is_empty():
		await _check_colour_cube(block["colour_cube"], mode.panorama())
	await _capture_videos(block, mode)


## T-235 B: the output block's videos and its panel check. Each video is a camera path made for the capture through `camera_path.create`
## and written by the Output mode's [VideoWriter] into `<name>/` in the capture folder; a second write of it must resume with nothing
## left to write. The check `output_video` records the frame count, the rate and the sizes; `output_panels` the two panels' rectangles.
func _capture_videos(block: Dictionary, mode: OutputMode) -> void:
	for video: Dictionary in block.get("videos", []):
		var video_name := String(video["name"])
		var path_id := await _make_capture_path(video)
		if path_id.is_empty():
			_record_check("output_video", video_name, false, {"outcome": "no camera path"})
			continue
		var fps := int(video["fps"])
		var spec := {
			"path_id": path_id, "fps": fps, "width": int(video["width"]), "height": int(video["height"]),
			"look": String(video.get("look", "presentation")), "folder": _out_dir.path_join(video_name),
		}
		var clearance := await _clearance_watch(video, path_id, fps, mode.video())
		var result: Dictionary = await mode.video().write(spec)
		if not clearance.is_empty():
			mode.video().frame_done.disconnect(clearance["watch"])
		var expected := floori(float(video["duration_s"]) * fps + 1e-9) + 1
		var details := {"outcome": "written" if result.get("ok", false) else String(result.get("key", "")),
			"message": String(result.get("message", "")), "frame_count": result.get("frame_count"), "expected_frames": expected,
			"frames_per_s": result.get("frames_per_s"), "render_s": result.get("render_s")}
		var passed := bool(result.get("ok", false)) and int(result.get("frame_count", -1)) == expected
		if passed:
			for k: int in [0, expected - 1]:
				var image := Image.load_from_file(String(spec["folder"]).path_join(VideoWriter.frame_name(k)))
				passed = passed and image != null and image.get_size() == Vector2i(int(spec["width"]), int(spec["height"]))
			var bound := float(video.get("min_frames_per_s", 0.0)) / _timing_scale()
			details["min_frames_per_s"] = bound
			passed = passed and float(result.get("frames_per_s", 0.0)) >= bound
			var again: Dictionary = await mode.video().write(spec)
			details["resumed"] = {"written": again.get("written"), "skipped": again.get("skipped")}
			passed = passed and bool(again.get("ok", false)) and int(again.get("written", -1)) == 0 and int(again.get("skipped", -1)) == expected
		if not clearance.is_empty():
			var heights: Dictionary = clearance["heights"]
			var bound := float(video["min_clearance_m"])
			details["clearance_m"] = {"first": heights.get(0), "last": heights.get(expected - 1), "min_m": bound}
			for k: int in [0, expected - 1]:
				passed = passed and heights.has(k) and not is_nan(float(heights[k])) and float(heights[k]) >= bound
		_manifest_output.append({"name": video_name, "kind": "video", "spec": spec.duplicate(), "result": result.duplicate()})
		(_manifest_output.back()["spec"] as Dictionary).erase("folder")
		(_manifest_output.back()["result"] as Dictionary).erase("folder")
		(_manifest_output.back()["result"] as Dictionary).erase("path")
		_record_check("output_video", video_name, passed, details)
	if bool(block.get("panels_disjoint", false)):
		await _check_output_panels(mode)


## Coroutine: a camera path for the capture's `video` entry, its id or "".
func _make_capture_path(video: Dictionary) -> String:
	var duration := float(video["duration_s"])
	var spec := {"name": "Capture %s" % String(video["name"]), "kind": String(video["kind"])}
	var playback: PlaybackController = _main.get("_playback")
	if spec["kind"] == "follow_run":
		if playback == null or not playback.is_bound():
			return ""
		var t_from := float(video["t_from_s"]) if video.has("t_from_s") else playback.time()
		t_from = minf(t_from, maxf(0.0, playback.duration() - duration))
		spec["follow_run"] = {"run_id": playback.run_table().run_id(), "view": "cab", "t_from": t_from, "t_to": t_from + duration}
	else:
		if Session.alignments().is_empty():
			return ""
		var alignment: Dictionary = Session.alignments()[0]
		var speed := 20.0
		var start := float(alignment["station_start"]) + 100.0
		if playback != null and playback.is_bound() and playback.alignment_id() == String(alignment["alignment_id"]):
			start = playback.lead_station()
		start = minf(start, float(alignment["station_end"]) - speed * duration - 60.0)
		spec["along_track"] = {"alignment_id": String(alignment["alignment_id"]), "s_from": start, "s_to": start + speed * duration,
			"speed_mps": speed}
	var created := await Backend.request("camera_path.create", {"spec": spec}, 60.0)
	if created.type != "res":
		_errors.append("output %s: camera_path.create failed: %s" % [String(video["name"]), Messages.of_error(created.error)])
		return ""
	return String(created.result.get("id", ""))


## T-250 (F219): with `min_clearance_m`, the camera's height above the shown terrain at each frame the writer finishes, by frame, read
## while the view still shows that frame. Returns `{watch, heights}` (the connected handler and the heights it fills), or {} when the
## video asks for no clearance or its path cannot be baked (an error is recorded). The camera's place comes from the same bake the writer
## makes.
func _clearance_watch(video: Dictionary, path_id: String, fps: int, writer: VideoWriter) -> Dictionary:
	if not video.has("min_clearance_m"):
		return {}
	var baked := await Backend.request("camera_path.bake", {"id": path_id, "fps": fps}, 60.0)
	if baked.type != "res":
		_errors.append("output %s: camera_path.bake failed: %s" % [String(video["name"]), Messages.of_error(baked.error)])
		return {}
	var table := VideoWriter.PathTable.from_envelope(baked)
	var heights := {}
	var watch := func(k: int, _count: int) -> void:
		if k < table.frame_count:
			heights[k] = camera_clearance(Origin.local_of(table.position_of(k)), _terrain_field())
	writer.frame_done.connect(watch)
	return {"watch": watch, "heights": heights}


## The height in metres of the render-space point `eye` above the terrain `field` shows under it, or NaN where no shown tile has ground
## (or there is no field).
static func camera_clearance(eye: Vector3, field: TerrainField) -> float:
	if field == null:
		return NAN
	var tiles: Array = []
	for key: Vector3i in field.attached_keys():
		var tile := field.tile_at(key)
		if tile != null and tile.is_visible_in_tree():
			tiles.append(tile)
	var plan := field.to_local(eye)
	var ground := ground_under(plan, tiles, field)
	return plan.y - ground.y if not is_nan(ground.y) else NAN


## T-235 B, contract 9: the Output mode and the Measure panel open together, in both orders, do not overlap and lie inside the view.
func _check_output_panels(mode: OutputMode) -> void:
	var measure: MeasureEditor = _main.measure_editor()
	var view := Rect2(Vector2.ZERO, Vector2((_main.world_viewport() as SubViewport).size))
	var ribbon: Ribbon = (_main.get("_shell") as UiShell).ribbon()
	var was_open := mode.is_open()
	var details := {"view": [view.size.x, view.size.y]}
	var passed := true
	for output_first: bool in [true, false]:
		if was_open or mode.is_open():
			ribbon.button(Ribbon.CMD_OUTPUT).button_pressed = false
			await _frames(2)
		if output_first:
			ribbon.button(Ribbon.CMD_OUTPUT).button_pressed = true
			await _frames(2)
			measure.start()
		else:
			measure.start()
			await _frames(2)
			ribbon.button(Ribbon.CMD_OUTPUT).button_pressed = true
		await _frames(3)
		var output_rect := mode.get_global_rect()
		var measure_rect := measure.panel().get_global_rect()
		var key := "output_first" if output_first else "measure_first"
		details[key] = {"output": [output_rect.position.x, output_rect.position.y, output_rect.size.x, output_rect.size.y],
			"measure": [measure_rect.position.x, measure_rect.position.y, measure_rect.size.x, measure_rect.size.y]}
		passed = passed and not output_rect.intersects(measure_rect) and view.encloses(output_rect) and view.encloses(measure_rect)
		measure.end_tool()
		ribbon.button(Ribbon.CMD_OUTPUT).button_pressed = false
		await _frames(2)
	_record_check("output_panels", "output_measure", passed, details)


## T-235 A, criterion 2: the edge energy along the mast's silhouette in a plain and a supersampled still of one size, the camera that took
## both being the view's. The supersampled one must have less.
func _check_edge_pair(pair: Array, results: Dictionary) -> void:
	var energies := []
	for still_name: Variant in pair:
		var result: Dictionary = results.get(String(still_name), {})
		var image := Image.load_from_file(String(_out_dir.path_join(String(still_name) + ".png"))) if result.get("ok", false) else null
		energies.append(_mast_edge_energy(image) if image != null else -1.0)
	var passed: bool = energies[0] > 0.0 and energies[1] >= 0.0 and energies[1] < energies[0]
	_record_check("output_supersample_edges", "%s/%s" % pair, passed, {"plain": energies[0], "supersampled": energies[1]})


## The edge energy of the mast in `image`: the sum of the squared differences of neighbouring pixels across its silhouette, over the
## middle 80 % of its height and 12 px either side of its axis (scaled to the picture), per row. -1 when the mast is not in the picture.
func _mast_edge_energy(image: Image) -> float:
	if _mast == null:
		return -1.0
	var camera: Camera3D = _main.view_camera()
	var view_size := Vector2(_main.world_viewport().size)
	var picture := Vector2(image.get_size())
	var scale := picture.y / view_size.y  # the vertical field is kept; the width follows the aspect
	var centre := _mast.global_position
	var top := (camera.unproject_position(centre + Vector3(0.0, PROBE_MAST_HEIGHT_M * 0.4, 0.0)) - view_size * 0.5) * scale + picture * 0.5
	var foot := (camera.unproject_position(centre - Vector3(0.0, PROBE_MAST_HEIGHT_M * 0.4, 0.0)) - view_size * 0.5) * scale + picture * 0.5
	var half := roundi(12.0 * picture.x / 1920.0)
	var rows := 0
	var energy := 0.0
	for y in range(maxi(0, roundi(minf(top.y, foot.y))), mini(image.get_height(), roundi(maxf(top.y, foot.y)))):
		var x_axis := roundi(lerpf(top.x, foot.x, inverse_lerp(top.y, foot.y, y)))
		if x_axis - half < 0 or x_axis + half + 1 >= image.get_width():
			continue
		rows += 1
		for x in range(x_axis - half, x_axis + half):
			var a := image.get_pixel(x, y)
			var b := image.get_pixel(x + 1, y)
			energy += (a.r - b.r) * (a.r - b.r) + (a.g - b.g) * (a.g - b.g) + (a.b - b.b) * (a.b - b.b)
	return energy / rows if rows > 0 else -1.0


## T-235 A, criterion 3: the panorama of a colour cube (six unlit quads round the camera, one colour each) is read at 26 directions whose
## face is known, and the panorama of a smooth sky has no seam: neighbouring pixels across a face border differ by at most `seam_max`.
## Both run through [method Panorama360.render_faces] and `cube_to_equirect.gdshader`, in a world of their own.
func _check_colour_cube(cube: Dictionary, panorama: Panorama360) -> void:
	var width := int(cube["width"])
	var world := SubViewport.new()
	world.name = "ColourCubeWorld"
	world.own_world_3d = true
	world.render_target_update_mode = SubViewport.UPDATE_DISABLED
	var environment := WorldEnvironment.new()
	environment.environment = Environment.new()
	environment.environment.background_mode = Environment.BG_COLOR
	environment.environment.background_color = Color.BLACK
	environment.environment.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	world.add_child(environment)
	var colours := [Color(1, 0, 0), Color(0, 1, 1), Color(0, 1, 0), Color(1, 0, 1), Color(0, 0, 1), Color(1, 1, 0)]
	var quads := Node3D.new()
	world.add_child(quads)
	for face in CubeToEquirect.FACE_COUNT:
		var quad := MeshInstance3D.new()
		var mesh := QuadMesh.new()
		mesh.size = Vector2(4.0, 4.0)
		quad.mesh = mesh
		var material := StandardMaterial3D.new()
		material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		material.cull_mode = BaseMaterial3D.CULL_DISABLED
		material.albedo_color = colours[face]
		quad.material_override = material
		var forward: Vector3 = CubeToEquirect.FACE_FORWARD[face]
		quad.transform = Transform3D(Basis.looking_at(-forward, CubeToEquirect.FACE_UP[face]), forward)
		quads.add_child(quad)
	add_child(world)
	var faces: Array[Image] = await panorama.render_faces(world, null, Vector3.ZERO, Basis(), Panorama360.face_size(width))
	var image: Image = null
	if faces.size() == CubeToEquirect.FACE_COUNT:
		image = await panorama.to_equirect(faces, width)
	var misses: Array = []
	if image != null:
		image.save_png(_out_dir.path_join("colour_cube.png"))
		for a in [-1, 0, 1]:
			for b in [-1, 0, 1]:
				for c in [-1, 0, 1]:
					if a == 0 and b == 0 and c == 0:
						continue
					var direction := Vector3(a * 1.0, b * 0.8, c * 0.6)
					var expected: Color = colours[int(CubeToEquirect.face_of(direction)["face"])]
					var uv := CubeToEquirect.uv_of(direction)
					var got := image.get_pixel(clampi(int(uv.x * image.get_width()), 0, image.get_width() - 1),
							clampi(int(uv.y * image.get_height()), 0, image.get_height() - 1))
					if absf(got.r - expected.r) > float(cube["tolerance"]) or absf(got.g - expected.g) > float(cube["tolerance"]) \
							or absf(got.b - expected.b) > float(cube["tolerance"]):
						misses.append({"direction": [direction.x, direction.y, direction.z], "got": got.to_html(false), "expected": expected.to_html(false)})
	_record_check("output_colour_cube", "colour_cube", image != null and misses.is_empty(), {"directions": 26, "misses": misses})
	# The smooth sky: the quads go, and the sky is a gradient of the view direction.
	quads.visible = false
	var sky_shader := Shader.new()
	sky_shader.code = "shader_type sky;\nvoid sky() {\n\tCOLOR = vec3(0.5) + 0.4 * EYEDIR;\n}\n"
	var sky_material := ShaderMaterial.new()
	sky_material.shader = sky_shader
	var sky := Sky.new()
	sky.sky_material = sky_material
	environment.environment.background_mode = Environment.BG_SKY
	environment.environment.sky = sky
	faces = await panorama.render_faces(world, null, Vector3.ZERO, Basis(), Panorama360.face_size(width))
	image = null
	if faces.size() == CubeToEquirect.FACE_COUNT:
		image = await panorama.to_equirect(faces, width)
	var seam := -1.0
	var inside := 0.0
	if image != null:
		image.save_png(_out_dir.path_join("sky_gradient.png"))
		var measured := _seam_differences(image)
		seam = measured.x
		inside = measured.y
	# A smooth sky changes from pixel to pixel: the seam is the step across a face border beyond the largest step inside a face.
	_record_check("output_panorama_seam", "sky_gradient", image != null and seam >= 0.0 and seam - inside <= float(cube["seam_max"]) + 1e-6,
			{"across_max_diff": seam, "inside_max_diff": inside, "seam": seam - inside, "limit": cube["seam_max"]})
	remove_child(world)
	world.free()


## The largest difference of one channel between neighbouring pixels (right and below) that lie on different faces, and the largest between
## neighbours on the same face, of an equirectangular `image`.
static func _seam_differences(image: Image) -> Vector2:
	var width := image.get_width()
	var height := image.get_height()
	var faces := PackedInt32Array()
	faces.resize(width * height)
	for y in height:
		for x in width:
			faces[y * width + x] = int(CubeToEquirect.face_of(CubeToEquirect.direction_of((x + 0.5) / width, (y + 0.5) / height))["face"])
	var across := 0.0
	var inside := 0.0
	for y in height:
		for x in width:
			var here := image.get_pixel(x, y)
			for step: Vector2i in [Vector2i(1, 0), Vector2i(0, 1)]:
				var nx := (x + step.x) % width
				var ny := y + step.y
				if ny >= height:
					continue
				var there := image.get_pixel(nx, ny)
				var diff := maxf(absf(here.r - there.r), maxf(absf(here.g - there.g), absf(here.b - there.b)))
				if faces[y * width + x] != faces[ny * width + nx]:
					across = maxf(across, diff)
				else:
					inside = maxf(inside, diff)
	return Vector2(across, inside)


# --- T-254: the Output panel on one of its tabs ---

## The longest the capture waits for the Offline tab's `render.status` answer: the tab's own timeout, and a little more.
const OUTPUT_STATUS_WAIT_S := OfflineSection.STATUS_TIMEOUT_S + 5.0


## Coroutine. A shot's `output_tab`: the Output panel opened through the ribbon, as a click does, on the named tab. On the Offline tab the
## capture waits for the backend's `render.status` answer, which says what Blender and FFmpeg this machine has, and records it in the
## check `output_tab`; nothing is rendered.
func _open_output_tab(tab: String, shot_name: String) -> void:
	var mode: OutputMode = _main.output_mode()
	var ribbon: Ribbon = _shell.ribbon()
	if not mode.is_open():
		ribbon.button(Ribbon.CMD_OUTPUT).button_pressed = true
		await _frames(2)
	mode.show_tab(Scenario.OUTPUT_TABS.find(tab))
	var details := {"tab": tab}
	var passed := mode.is_open()
	if tab == "offline":
		var offline := mode.offline()
		var deadline := Time.get_ticks_msec() + int(OUTPUT_STATUS_WAIT_S * 1000.0)
		while not offline.has_status() and Time.get_ticks_msec() < deadline:
			await _frames(1)
		var status := offline.status()
		details["status_received"] = offline.has_status()
		details["status_refused"] = status.has("error")
		details["blender_usable"] = OfflineSection.blender_usable(status)
		details["ffmpeg_usable"] = OfflineSection.ffmpeg_usable(status)
		passed = passed and offline.visible and offline.has_status() and not status.has("error")
	await _frames(4)
	var rect := mode.get_global_rect()
	details["panel"] = [rect.position.x, rect.position.y, rect.size.x, rect.size.y]
	_record_check("output_tab", shot_name, passed, details)


## Coroutine. Puts the Output panel back on its first tab and closes it through the ribbon, so what comes after this shot sees the panel
## as before.
func _close_output() -> void:
	var mode: OutputMode = _main.output_mode()
	mode.show_tab(OutputMode.TAB_PICTURES)
	if mode.is_open():
		_shell.ribbon().button(Ribbon.CMD_OUTPUT).button_pressed = false
		await _frames(2)


# --- T-255: the compute dialog and the grouped run picker ------------------------------------------------------------------

## The archive a `compute_dialog` shot with `archive_matrix` opens: the scenario's own COYPU archive with a scenario matrix written in.
const COMPUTE_DIALOG_ARCHIVE := "user://capture_compute_dialog/archive_with_matrix.coypu"
## COYPU's `batch_metrics.STOP_MATCH_TOLERANCE_M`.
const COMPUTE_DIALOG_STOP_TOLERANCE_M := 2.0


## T-255: a shot's `compute_dialog` block poses the compute dialog before the rest of the shot. Its steps, in this order: `archive_matrix`
## reopens the scenario's COYPU archive with a scenario matrix written in ([method _write_matrix_archive]) the way Open COYPU run does;
## the dialog is opened through the ribbon's Compute runs and waits for its vehicles; `preset` presses "The archive's scenarios"; `form`
## sets the choice (`vehicle_ids` is not taken: the vehicles are the project's); `compute` presses Compute and waits until the compute
## has ended and the dialog has closed; `close` closes a dialog left open by an earlier shot.
func _pose_compute_dialog(shot: Dictionary) -> void:
	var shot_name := String(shot["name"])
	var block: Dictionary = shot["compute_dialog"]
	if bool(block.get("archive_matrix", false)) and not await _open_matrix_archive(shot_name):
		return
	var dialog := _shell.run_compute().dialog()
	if bool(block.get("close", false)):
		dialog.hide()
		await _frames(2)
		return
	if not dialog.visible:
		_shell.ribbon().button(Ribbon.CMD_RUNS_COMPUTE).pressed.emit()
		await _until(func() -> bool: return dialog.visible and not dialog.vehicle_boxes().is_empty(), "%s: the compute dialog did not list the vehicles" % shot_name)
	if bool(block.get("preset", false)):
		if not dialog.preset_button().visible:
			_errors.append("%s: the compute dialog offers no preset: the project has no scenario matrix" % shot_name)
		dialog.apply_preset()
	if block.has("form"):
		var form: Dictionary = (block["form"] as Dictionary).duplicate(true)
		form.erase("vehicle_ids")
		if form.has("directions"):
			var directions: Array[int] = []
			for direction: Variant in form["directions"]:
				directions.append(int(direction))
			form["directions"] = directions
		dialog.set_form(form)
	if bool(block.get("compute", false)):
		var reply := await dialog.run_compute()
		if reply == null or reply.type != "res":
			_errors.append("%s: the compute through the dialog failed: %s" % [shot_name, dialog.error_text()])
		await _until(func() -> bool: return not _shell.run_compute().is_busy() and not dialog.visible, "%s: the compute did not end" % shot_name)
		await _until(func() -> bool: return _computed_runs_listed() > 0, "%s: no computed run reached the picker" % shot_name)
	await _frames(3)


func _computed_runs_listed() -> int:
	var count := 0
	for summary: Dictionary in Session.runs():
		if String(summary.get("origin", "")) == "computed":
			count += 1
	return count


## Writes [constant COMPUTE_DIALOG_ARCHIVE] and opens it as a new project, as Open COYPU run does; the shots after it run on the reloaded
## scene. Records a failure and returns false.
func _open_matrix_archive(shot_name: String) -> bool:
	var path := ProjectSettings.globalize_path(COMPUTE_DIALOG_ARCHIVE)
	var problem := _write_matrix_archive(_resolve_path(_scenario.project), path)
	if not problem.is_empty():
		_errors.append("%s: %s" % [shot_name, problem])
		return false
	var files := _shell.project_files()
	files.set_pick_override(func(_kind: StringName) -> String: return path)
	# the scenario's project was imported and never saved, so the open asks about it: the capture discards it
	files.set_prompt_override(func(_name: String) -> StringName: return UnsavedChangesDialog.CHOICE_DISCARD)
	var old := _main
	await files.open_coypu_run()
	files.set_pick_override(Callable())
	files.set_prompt_override(Callable())
	return await _await_reloaded_main(old)


## The COYPU archive at `source` rewritten to `target` (T-255): format 2 stop records, every stop in Os, and a scenario matrix of one
## forward Os cell per vehicle on the 150 tier, each with COYPU's own times of the run the archive saved for it (`summarizeCell`). The
## archive saved no reverse run, so the matrix has no reverse cell. Only the text of `project.json` around the new keys changes. Returns
## "" or what went wrong.
static func _write_matrix_archive(source: String, target: String) -> String:
	var reader := ZIPReader.new()
	if reader.open(source) != OK:
		return "cannot read the archive %s" % source
	var text := reader.read_file("project.json").get_string_from_utf8()
	var assets := {}
	for name in reader.get_files():
		if name != "project.json":
			assets[name] = reader.read_file(name)
	reader.close()
	# COYPU writes Python's JSON, whose non-finite numbers Godot's parser refuses; they are read as null here and written back unchanged.
	var payload: Variant = JSON.parse_string(text.replace("-Infinity", "null").replace("Infinity", "null").replace("NaN", "null"))
	if not payload is Dictionary:
		return "the archive's project.json is not an object"
	var storage: Dictionary = (payload as Dictionary)["calculationCache"]["dataStorage"]
	var train_stops: Array = (payload as Dictionary)["stopsData"]["trainStops"]
	var vehicles: Array = (payload as Dictionary)["vehicleConfiguration"]["settingsData"]["vehicles"]
	var records: Array = []
	for index in train_stops.size():
		var row: Array = train_stops[index]
		records.append({"stopId": "s%d" % (index + 1), "stopName": String(row[2]), "stationingKm": float(row[0]), "dwellTimeS": float(row[1]),
			"stopInOs": true, "stopInSp": index in [0, 2, train_stops.size() - 1], "stopInEx": index in [0, train_stops.size() - 1]})
	var cells: Array = []
	for index in int(storage["num_vehicles"]):
		var stations: Array = storage["kinematicsStationM_%d" % index]["values"]
		var times: Array = storage["kinematicsTimeS_%d" % index]["values"]
		var reached: Array = []
		for record: Dictionary in records:
			var at: Variant = _time_at_station(stations, times, float(record["stationingKm"]) * 1000.0)
			if at != null:
				reached.append([record, float(at)])
		if reached.size() < 2:
			return "vehicle %d's saved run reaches fewer than two stops" % index
		var first: Array = reached[0]
		var last: Array = reached[reached.size() - 1]
		var arrival := maxf(0.0, float(last[1]) - float((last[0] as Dictionary)["dwellTimeS"]))
		cells.append({"profileKey": "150", "vehicleIndex": index, "vehicleName": String(vehicles[index]["trainParam"][0][0]), "patternKey": "Os",
			"direction": "forward", "status": "ok", "rawTotalRunS": float(times[times.size() - 1]), "rawOriginDestS": arrival - float(first[1]),
			"originStopId": String((first[0] as Dictionary)["stopId"]), "destinationStopId": String((last[0] as Dictionary)["stopId"]), "sections": []})
	var replaced := text
	for step: Array in [
		["\"formatVersion\": 1,", "\"formatVersion\": 2,"],
		["\"stopsData\": {", "\"stopsData\": {\"activeStopPattern\": \"Os\", \"stopRecords\": %s," % JSON.stringify(records, "", false, true)],
		["\"dataStorage\": {", "\"dataStorage\": {\"scenarioMatrix\": {\"cells\": %s}," % JSON.stringify(cells, "", false, true)],
	]:
		if replaced.count(String(step[0])) != 1:
			return "the archive's project.json does not hold %s once" % String(step[0])
		replaced = replaced.replace(String(step[0]), String(step[1]))
	DirAccess.make_dir_recursive_absolute(target.get_base_dir())
	var packer := ZIPPacker.new()
	if packer.open(target) != OK:
		return "cannot write %s" % target
	packer.start_file("project.json")
	packer.write_file(replaced.to_utf8_buffer())
	packer.close_file()
	for name: String in assets:
		packer.start_file(name)
		packer.write_file(assets[name])
		packer.close_file()
	packer.close()
	return ""


## The time of the sample nearest `station_m`, or null when no sample is within [constant COMPUTE_DIALOG_STOP_TOLERANCE_M] of it.
static func _time_at_station(stations: Array, times: Array, station_m: float) -> Variant:
	var best := -1
	var best_gap := INF
	for i in stations.size():
		var gap := absf(float(stations[i]) - station_m)
		if gap < best_gap:
			best_gap = gap
			best = i
	if best < 0 or best_gap > COMPUTE_DIALOG_STOP_TOLERANCE_M:
		return null
	return times[best]


## T-255: Compute runs opens the compute dialog, so a `runs` block that presses it then presses the dialog's Compute with its first choice,
## and closes the dialog with its title bar's close, as a user who watches the view while the engines run does: the compute goes on, and the
## ribbon's Stop computing still cancels it.
func _press_compute_runs() -> void:
	var dialog := _shell.run_compute().dialog()
	_shell.ribbon().button(Ribbon.CMD_RUNS_COMPUTE).pressed.emit()
	await _until(func() -> bool: return dialog.visible and not dialog.vehicle_boxes().is_empty(), "Compute runs: the dialog did not list the vehicles")
	dialog.run_compute()
	await _frames(1)
	dialog.hide()


# --- T-242: the tutorial of chapter 32 ---

## The longest a T-242 shot waits for the Sheets page's list and its sheet's composition.
const _TUTORIAL_SHEET_WAIT_S := 120.0


## T-242: a shot's `focus_design` holds the orbit camera over a station of a design the project names: `name`, `station_m`, and the view's
## `yaw`, `pitch` (radians) and `distance_m`. The point is the design's own frame table's, base-relative and float64 (T-233), so the
## shot does not depend on the alignment the camera follows. It runs after the shot's camera mode is set, which would release the hold.
func _focus_design_for_shot(block: Dictionary, shot_name: String) -> void:
	var id := _alignment_selected_by(String(block["name"]), shot_name)
	if id.is_empty():
		return
	var table: AlignmentTable = await Session.fetch_alignment_table(id, 1.0)
	if table == null:
		_errors.append("shot '%s': the design '%s' has no frame table" % [shot_name, String(block["name"])])
		return
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.fly_to(table.position64_at(float(block["station_m"])))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(float(block["yaw"]), float(block["pitch"]), float(block["distance_m"]))
	if not await _await_still_camera(camera_manager.active_camera()):
		_errors.append("shot '%s': the camera did not come to rest over '%s'" % [shot_name, String(block["name"])])


## T-285: a shot's `panel_issue`: the issue list's first issue of that check, selected as a press on its row selects it.
func _select_issue_for_shot(check: String, shot_name: String) -> void:
	var list := _shell.issue_list()
	var shown := list.shown()
	for index in shown.size():
		if String(shown[index].get("check", "")) == check:
			list.select_row(index)
			await _frames(20)
			_record_check("panel_issue", shot_name, not list.selected_issue().is_empty(), {"check": check, "issues": shown.size()})
			return
	_errors.append("shot '%s': the checks found no issue of %s" % [shot_name, check])


## T-293: a shot's `panel_report`: the check report shown in the checks panel, with the first rule of that check that has issues, or
## else its first, selected.
func _select_rule_for_shot(check: String, shot_name: String) -> void:
	var view := _shell.check_report()
	view.show_report(true)
	if not await _wait_until(func() -> bool: return not view.shown_rows().is_empty(), 20.0):
		_errors.append("shot '%s': the check report has no rows" % shot_name)
		return
	var chosen: TreeItem = null
	var item := view.tree().get_root().get_next_in_tree()
	while item != null:
		if item.get_metadata(0) is Dictionary and String(item.get_metadata(0)["check"]) == check:
			if chosen == null or int(item.get_metadata(0)["issues"]) > int(chosen.get_metadata(0)["issues"]):
				chosen = item
		item = item.get_next_in_tree()
	if chosen == null:
		_errors.append("shot '%s': the check report has no rule of %s" % [shot_name, check])
		return
	chosen.select(0)
	await _frames(20)
	for _pass in 4:
		view.tree().scroll_to_item(chosen, true)
		await _frames(5)
	_record_check("panel_report", shot_name, not view.selected_row().is_empty(), {"check": check, "rules": view.shown_rows().size(),
		"totals": view.totals_text(), "stale": view.stale_text()})


## T-263: a sheet shot's `sheet_structures`, each placed on its design (by name) through `structure.place`, so the sheet shown next
## draws their outlines. A refusal is an error of the run; the placements are recorded as a check.
func _place_structures_for_shot(placements: Array, shot_name: String) -> void:
	var placed: Array = []
	for placement: Dictionary in placements:
		var design := _alignment_selected_by(String(placement["design"]), shot_name)
		if design.is_empty():
			return
		var params := {"alignment_id": design, "s_from": placement["s_from"], "s_to": placement["s_to"], "family": placement["family"]}
		if placement.has("parameters"):
			params["parameters"] = placement["parameters"]
		var reply := await Backend.request("structure.place", params)
		if reply == null or reply.type != "res":
			_errors.append("shot '%s': %s was refused: %s" % [shot_name, placement["family"], str(reply.error) if reply != null else "no reply"])
			return
		placed.append(placement["family"])
	_record_check("sheet_structures", shot_name, placed.size() == placements.size(), {"placed": placed})


## T-242: a shot's `sheet` shows the Sheets page with the first sheet of the project's sets whose title begins with it, composed and fitted
## as [method _sheet_shot] shows one. The page stays shown, so such a shot is its scenario's last.
func _show_sheet_for_shot(prefix: String, shot_name: String, zoom := Vector3.ZERO) -> void:
	var editor: SheetsEditor = _main.sheets_editor()
	var session := editor.session()
	editor.show_page(true)
	if not await _wait_until(func() -> bool: return not session.sets().is_empty(), _TUTORIAL_SHEET_WAIT_S):
		_errors.append("shot '%s': the Sheets page lists no set" % shot_name)
		return
	var found := ""
	for entry: Dictionary in session.sets():
		for sheet_id: String in session.sheet_ids(String(entry.get("id", ""))):
			if found.is_empty() and String(session.sheet(sheet_id).get("title", "")).begins_with(prefix):
				found = sheet_id
	if found.is_empty():
		_errors.append("shot '%s': no sheet's title begins with '%s'" % [shot_name, prefix])
		return
	var canvas := editor.page().canvas()
	editor.show_sheet(found)
	var drawn := await _wait_until(func() -> bool: return session.fonts_loaded() and not session.composition(found).is_empty() \
		and canvas.composition() == session.composition(found), _TUTORIAL_SHEET_WAIT_S)
	if not drawn:
		_errors.append("shot '%s': the sheet '%s' was not composed" % [shot_name, String(session.sheet(found).get("title", ""))])
		return
	canvas.fit()
	# T-258: `sheet_zoom` centres a point of the paper in the fit area, closer.
	if zoom.z >= 1.0:
		var at := Vector2(canvas.paper_size().x * zoom.x, canvas.paper_size().y * zoom.y)
		var close := canvas.zoom() * zoom.z
		canvas.set_view(close, canvas.fit_area().get_center() - at * close)
	await _frames(6)


## T-242: a shot's `panel`: `checks` runs the checks and opens the issue list; `findings` (T-350) runs them and leaves it closed; `quantities` and `estimate` open the quantities panel on
## that tab, grouped by stage and then by WBS, computing first when the project holds no result.
func _show_panel_for_shot(panel_name: String, shot_name: String) -> void:
	if panel_name in ["checks", "findings"]:
		var checks := _shell.checks()
		var run := await checks.run_checks()
		if run == null or run.type != "res":
			_errors.append("shot '%s': the checks failed: %s" % [shot_name, str(run.error) if run != null else "no reply"])
			return
		await _wait_until(func() -> bool: return not checks.is_stale(), _TUTORIAL_SHEET_WAIT_S)
		_shell.show_issue_list(panel_name == "checks")
		await _frames(10)
		return
	var editor: QuantitiesEditor = _main.quantities_editor()
	editor.show_panel(true)
	if not editor.session().has_result():
		var computed := await editor.compute()
		if computed == null or computed.type != "res":
			_errors.append("shot '%s': the quantities failed: %s" % [shot_name, str(computed.error) if computed != null else "no reply"])
			return
	await editor.session().set_grouping(PackedStringArray(["stage", "wbs:1"]))
	await editor.session().refresh_names()
	if not await _wait_until(func() -> bool: return editor.session().has_result() and not editor.session().estimate().is_empty(), \
			_TUTORIAL_SHEET_WAIT_S):
		_errors.append("shot '%s': the quantities panel shows no estimate" % shot_name)
		return
	editor.panel().tabs().current_tab = QuantitiesPanel.TAB_ESTIMATE if panel_name == "estimate" else QuantitiesPanel.TAB_QUANTITIES
	await _frames(10)

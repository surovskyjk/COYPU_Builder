extends Node
## The application root. Started as T-103's deliberately temporary bootstrap scene (a status overlay showing
## backend/session state); T-140 replaced the overlay with the UI shell ([UiShell]: ribbon, dock slots, status
## bar), which hosts the 3D world in its view area. The 3D content below is added to [method UiShell.world_root]
## instead of to this node; everything else this file does is unchanged. Do not grow its scope.
##
## T-121 adds exactly one thing on top of that: building [TrackCorridor] for the first alignment Session
## knows about, once one exists.
##
## T-123 adds one more: once a kinematics run is available (the `.coypu` import path -- a bare LandXML
## import carries no run), it fetches the run's trainset, builds a [TrainsetNode] and drives it with a
## [PlaybackController] from a paused [TimelineState]. Temporary keyboard bindings stand in for the
## timeline UI (T-141): Space toggles play/pause, Home/End seek to the run's start/end, `[`/`]` halve or
## double the rate.
##
## T-124 replaces T-103's temporary free-look `Camera3D` with [CameraManager] -- three deliberate ways to
## watch the railway (orbit/wayside/cab) instead of the throwaway fly-cam. It is built here in code exactly
## like [TrackCorridor] (no `.tscn` node of its own), wired to the corridor/table and trainset/controller
## as soon as each becomes available, and owns both the one `Camera3D.current` and the one
## `TrackCorridor.update_lod` call per frame from here on -- this scene no longer drives either itself.
##
## T-125 adds the seam scripted screenshots need and nothing more: read-only accessors for the camera
## manager, timeline, playback controller, corridor and status overlay; [signal scene_ready]; and, only when `--capture` is
## on the command line, a [CaptureDriver] child. A launch without `--capture` behaves exactly as before.
##
## T-140: [method status_overlay] now returns the shell's status bar (the overlay's content moved there), and
## [method shell] gives the capture driver the style and chrome switches. A capture run uses memory-only
## [UserSettings], so it neither reads nor changes the user's preferences.
##
## T-135 adds [TerrainField] under the world root, on the "terrain" layer, fed the active camera (it follows the
## camera mode switch). Nothing else changes here.
##
## T-137 B: `--profile-idealised` marks the project's vertical profile as idealised when it is imported (the import
## params take it), and the playback is handed to the shell's Profile tab, so the cursor follows playback there too.
##
## T-145 B: a project switch (New, Open, Open COYPU run, a recent file) reloads this scene. The reloaded scene bootstraps from
## the backend's project and never re-applies `--project`; the capture driver lives under the tree root and survives the
## reload. This node also owns the window's close request: `auto_accept_quit` is off, and a confirmed close is the only thing
## that shuts the backend down.

## Emitted once, when the corridor is built and -- if the project has a run -- playback is wired.
signal scene_ready()

@onready var _shell: UiShell = $UiShell

var _profile_idealised := false
var _world: Node

var _corridor: TrackCorridor
var _corridor_alignment_id := ""

var _camera_manager: CameraManager
var _terrain: TerrainField

var _timeline: TimelineState
var _playback: PlaybackController
var _trainset_node: TrainsetNode
var _playback_wired := false

var _corridor_built := false
var _playback_settled := false
var _scene_ready_emitted := false

## The smallest window the interface fits in (T-145 B, review item 5): 1280 × 680, the client area of a 1366 × 768 laptop screen with
## the taskbar. The Engineering ribbon fits its width with its File group, and Settings… stays on the screen.
const MIN_WINDOW_SIZE := Vector2i(1280, 680)
## Test seam (T-145 B): replaces the quit, so a test sees that a Cancel does not quit. Empty in the application.
var _quit_seam := Callable()


func _ready() -> void:
	var args := CliArgs.from_cmdline()
	_profile_idealised = args.get("profile_idealised", false)

	# The window's close request is this node's alone (T-145 B): it asks about unsaved changes first.
	get_tree().auto_accept_quit = false
	get_window().min_size = MIN_WINDOW_SIZE

	var capture_scenario: String = args.get("capture", "")
	_shell.use_settings(UserSettings.shared_memory() if not capture_scenario.is_empty() else UserSettings.for_user())
	_world = _shell.world_root()

	Backend.state_changed.connect(_on_backend_state_changed)
	EventBus.alignments_changed.connect(_on_alignments_changed)
	EventBus.runs_changed.connect(_on_runs_changed)

	_corridor = TrackCorridor.new()
	_world.add_child(_corridor)
	Session.layers().define(TrackCorridor.LAYER_ID, "Track")

	_camera_manager = CameraManager.new()
	_world.add_child(_camera_manager)
	_shell.bind_camera_manager(_camera_manager)

	_terrain = TerrainField.new()
	_world.add_child(_terrain)
	Session.layers().define(TerrainField.LAYER_ID, "Terrain")
	_terrain.set_camera(_camera_manager.active_camera())
	_camera_manager.mode_changed.connect(_on_camera_mode_changed)

	# A scene reload (T-145 B) finds the backend up already: it starts nothing, and bootstraps from the backend's project.
	if Backend.state() == Backend.State.DISCONNECTED:
		Backend.start()
	elif Backend.state() == Backend.State.READY:
		_bootstrap_session()

	# The capture driver lives under the tree root, so it survives the scene reloads of a project switch (T-145 B).
	if not capture_scenario.is_empty() and get_tree().root.find_child("CaptureDriver", false, false) == null:
		var driver := CaptureDriver.new()
		driver.name = "CaptureDriver"
		get_tree().root.add_child.call_deferred(driver)
		driver.start.call_deferred(self, capture_scenario, args.get("capture_out", ""))


func camera_manager() -> CameraManager:
	return _camera_manager


## Null until a run is wired (a bare LandXML import has none).
func timeline() -> TimelineState:
	return _timeline


## Null until a run is wired.
func playback() -> PlaybackController:
	return _playback


func corridor() -> TrackCorridor:
	return _corridor


## The shell's status bar, which took over the T-103 overlay's content (T-140).
func status_overlay() -> CanvasItem:
	return _shell.status_bar()


## The UI shell (T-140): the capture driver switches its style and chrome through it.
func shell() -> UiShell:
	return _shell


## The close request (T-145 B): the unsaved-changes prompt comes first, and only a confirmed close shuts the backend down and
## quits. A Cancel keeps the window and the backend as they were.
func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_CLOSE_REQUEST:
		_close_requested()


func _close_requested() -> void:
	if not await _shell.project_files().confirm_close():
		return
	if _quit_seam.is_valid():
		_quit_seam.call()
		return
	Backend.shutdown()
	get_tree().quit()


## Test seam (T-145 B, decision 9): what a confirmed close calls instead of quitting.
func set_quit_seam(seam: Callable) -> void:
	_quit_seam = seam


## Whether the scene has shown its project: the corridor is built and the run, if any, is wired. The capture driver waits
## for it after a project switch.
func is_scene_ready() -> bool:
	return _scene_ready_emitted


func _on_camera_mode_changed(_mode: CameraManager.Mode) -> void:
	_terrain.set_camera(_camera_manager.active_camera())


func _on_backend_state_changed(state: Backend.State) -> void:
	if state == Backend.State.READY:
		_bootstrap_session()


## Only feature work this bootstrap scene is allowed: when `--project` names a `.xml` file, open a new
## project and import it so the status bar has real alignment summaries to show; a `.coypu` archive additionally
## carries kinematics runs (T-123 needs one to wire playback), so it goes through `Session.import_coypu`
## instead. Otherwise just mirror whatever project the backend already has open (there may be none yet).
## Runs on every READY of a fresh scene, and once on a reload that finds the backend up (T-145 B). The command-line project
## is taken once per process ([method Session.take_startup_project]), so a reload or a reconnection never opens it again; what
## follows mirrors the backend's open project, its runs included.
func _bootstrap_session() -> void:
	var startup := Session.take_startup_project()
	match CliArgs.project_kind(startup):
		"xml":
			await Backend.request("project.new", {})
			var landxml_params := {"path": startup}
			if _profile_idealised:
				landxml_params["profile_idealised"] = true
			var imported := await Backend.request("import.landxml", landxml_params)
			if imported.type != "res":
				push_error("main: import.landxml failed: %s" % str(imported.error))
		"coypu":
			await Backend.request("project.new", {})
			var imported := await Session.import_coypu(startup, {"profile_idealised": true} if _profile_idealised else {})
			if not imported:
				push_error("main: import.coypu failed for '%s'" % startup)
		"coypub":
			await _shell.project_files().open_at_startup(startup)
	var got := await Backend.request("project.get", {})
	if got.type == "res":
		Session.set_project_info(got.result)
	elif ProjectFiles.restart_detected(got, Session.project_id()):
		# The backend came back without the project the client still shows (T-145 B, decision 7): the scene reloads.
		_shell.project_files().backend_restarted()
		return
	await Session.fetch_runs()


## Builds [TrackCorridor] for the first alignment Session knows about, once (T-121). A later
## `alignments_changed` naming a different first alignment replaces it; the same id is a no-op, since
## `Session.alignments_changed` can fire for reasons unrelated to the corridor (e.g. a rename).
func _on_alignments_changed() -> void:
	var alignments := Session.alignments()
	if alignments.is_empty():
		# Nothing to build: an empty project (a New one, for instance) is shown as soon as it is mirrored (T-145 B).
		_corridor_built = true
		_check_scene_ready()
		return
	var alignment_id: String = alignments[0].get("alignment_id", "")
	if alignment_id.is_empty() or alignment_id == _corridor_alignment_id:
		return
	_corridor_alignment_id = alignment_id
	_build_track_corridor(alignment_id)


func _build_track_corridor(alignment_id: String) -> void:
	var table := await Session.fetch_alignment_table(alignment_id)
	if table == null or not is_inside_tree():
		return
	await _corridor.build(alignment_id, table)
	if not is_inside_tree():
		return
	_camera_manager.bind_corridor(_corridor, table)
	_corridor_built = true
	_check_scene_ready()


## Wires the first run Session knows about, once (T-123) -- `import_coypu`'s `RunSummary` carries the
## `trainset_id` `handle_import_coypu` created for it, so no separate `trainset.create` call is needed.
func _on_runs_changed() -> void:
	if _playback_wired:
		return
	var runs := Session.runs()
	if runs.is_empty():
		return
	_playback_wired = true
	await _wire_playback(runs[0])
	_playback_settled = true
	_check_scene_ready()


## A run's trainset is only wired after `Session.runs()` is populated, which happens before the corridor
## build finishes, so "the project has a run" is already known when the corridor completes.
func _check_scene_ready() -> void:
	if _scene_ready_emitted or not _corridor_built:
		return
	if not Session.runs().is_empty() and not _playback_settled:
		return
	_scene_ready_emitted = true
	scene_ready.emit()


func _wire_playback(run_summary: Dictionary) -> void:
	var alignment_id: String = run_summary.get("alignment_id", "")
	var run_id: String = run_summary.get("run_id", "")
	var trainset_id: String = run_summary.get("trainset_id", "")
	if alignment_id.is_empty() or run_id.is_empty() or trainset_id.is_empty():
		return

	var table := await Session.fetch_alignment_table(alignment_id)
	var run := await Session.fetch_run_table(run_id)
	var trainset_dto: Variant = await Session.fetch_trainset(trainset_id)
	if table == null or run == null or trainset_dto == null or not is_inside_tree():
		return

	_trainset_node = TrainsetNode.build(trainset_dto as Dictionary)
	_world.add_child(_trainset_node)

	_timeline = TimelineState.new()
	_playback = PlaybackController.new()
	_world.add_child(_playback)
	_playback.bind(table, run, _trainset_node, _timeline)
	_timeline.pause()

	_camera_manager.bind_subject(_trainset_node, _playback)
	_shell.profile_panel().bind_playback(_playback)


func _handle_playback_key(keycode: Key) -> void:
	if _timeline == null:
		return
	match keycode:
		KEY_SPACE:
			if _timeline.is_playing():
				_timeline.pause()
			else:
				_timeline.play()
		KEY_HOME:
			_timeline.seek(0.0)
		KEY_END:
			_timeline.seek(_timeline.duration())
		KEY_BRACKETLEFT:
			_timeline.set_rate(_timeline.rate() * 0.5)
		KEY_BRACKETRIGHT:
			_timeline.set_rate(_timeline.rate() * 2.0)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		_handle_playback_key(event.keycode)

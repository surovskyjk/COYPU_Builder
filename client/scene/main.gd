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
## timeline UI (T-141). The transport keys and the timeline bar drive that playback through [PlaybackController] (ADR 0011), and the
## shell hands it to them ([method UiShell.bind_playback]); the temporary keys of T-123 are gone.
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
## T-144 A: the view mode and the render settings apply to the 3D viewport only, never to the root window ([method wire_view]).
## Wireframe generation is switched on in [method _enter_tree], before this scene's own nodes run and before any mesh is built;
## it matters only to the Compatibility renderer and is insurance for such a build (Forward+ ignores it).
##
## T-145 B: a project switch (New, Open, Open COYPU run, a recent file) reloads this scene. The reloaded scene bootstraps from
## the backend's project and never re-applies `--project`; the capture driver lives under the tree root and survives the
## reload. This node also owns the window's close request: `auto_accept_quit` is off, and a confirmed close is the only thing
## that shuts the backend down.
##
## T-237 adds VR ([method wire_xr]): the session, its rig under the world node and Enter VR at the right end of the ribbon. `--xr-mock`
## registers the scripted XR interface first, and the scene removes it again when it leaves.
##
## T-235 A adds real-time output ([method wire_output]): the view's settling over every streaming source, and the Output mode behind the
## Run tab's Output entry.
##
## T-238 A adds VR's review ([method wire_xr_review]): the pointing collision's sources, and the pick dispatcher [method pick_ray], which
## resolves a ray to an entity the way the desktop's picks do. The bound run is handed to the session for the cab.
##
## T-230 adds the review topics ([method wire_review]): the editor, its group on the Review tab and its components' places.
##
## T-238 B adds VR's table-top ([method wire_xr_table]): the world node ([method world_node]) is the one node it transforms, the sun turns
## with the model, and the streaming layers follow [method stream_camera].
##
## T-214 A adds the quantities ([method wire_quantities]): the editor, its group on the Review tab after the Topics group, and the
## places of the entities a row selects.

## Emitted once, when the corridor is built and -- if the project has a run -- playback is wired.
signal scene_ready()

## The x-ray zone's global shader parameters (T-144 B), registered once per process by [method register_view_globals]. The terrain's
## opacity is set on a change of its layer; the other three every frame, from the active rig and the view mode.
const XRAY_ON_PARAM := &"xray_on"
const XRAY_FOCUS_PARAM := &"xray_focus"
const XRAY_RADIUS_PARAM := &"xray_radius"
const TERRAIN_OPACITY_PARAM := &"terrain_opacity"
## Diagnostics (T-144 C): true only in the Diagnostics mode, which greys the terrain. Set every frame, from the view state.
const DIAGNOSTICS_ON_PARAM := &"diagnostics_on"
## The zone's radius is this fraction of the camera's distance to its focus, clamped to these metres (the architect's decision, T-144 B).
const XRAY_RADIUS_FACTOR := 0.6
const XRAY_RADIUS_MIN_M := 40.0
const XRAY_RADIUS_MAX_M := 1500.0
## Going to an issue (T-190): the view shows its range this many times over, and the plan view at least this many metres.
const ISSUE_FRAME_MARGIN := 1.4
const ISSUE_FRAME_MIN_M := 80.0
## The view an object check's issue is framed in (T-203): an object is small, so the 3D view comes closer than for a station range.
const OBJECT_FRAME_M := 30.0

@onready var _shell: UiShell = $UiShell

var _profile_idealised := false
var _world: Node
## The node the placed layers sit under (T-233, ADR 0026 §3): one Node3D under the SubViewport, with an identity transform. Every layer
## [Origin] places is its child; the layers it holds are added to it, not to the SubViewport.
var _world_node: Node3D

var _corridor: TrackCorridor
var _corridor_alignment_id := ""

var _camera_manager: CameraManager
var _view_capture: ViewCapture  # answers the backend's screenshot requests (T-146, Part B)
var _terrain: TerrainField
var _context: ContextField
var _point_clouds: PointCloudField  # T-314: the scans
var _reality_meshes: RealityMeshField  # T-319: the photogrammetric meshes
var _alignment_editor: AlignmentEditor  # the design editing of the Alignment addon (T-174)
var _structure_editor: StructureEditor  # the structures of the Structures addon (T-195)
var _cable_editor: CableEditor  # the cable routes and the cables of the Cables addon (T-282)
var _drainage_editor: DrainageEditor  # the ditches, pipes and manholes of the Drainage addon (T-330)
var _corridor_editor: CorridorEditor  # the sections, the corridor and the cross-section of the Cross-section addon (T-180)
var _plan_view: PlanViewMode  # the plan view's camera (T-175)
var _plan_annotations: PlanAnnotations  # the plan view's overlay and the shared cursor on the track (T-175)
var _issue_overlay: IssueOverlay  # the checks' bands and markers in the 3D and the plan view (T-190)
var _limit_bands: LimitBands  # the checks' row of the bands under the profile (T-190)
var _corridor_table: AlignmentTable  # the frame table the corridor was last built from
var _drawn_tracks: ParallelTracks  # the rail designs beside the corridor, each a track mesh of its own (T-207 B)
var _road_strips: RoadStrips  # the trolleybus and road alignments, each a carriageway strip (T-265)
var _design_tables: Dictionary = {}  # alignment id -> its AlignmentTable, for the plan overlay's muted centrelines (T-207 B)
var _design_refresh_busy := false
var _design_refresh_again := false
## The base map layers (T-183, Part C) by source id, and the camera position the labels were last chosen for.
var _basemaps: Dictionary = {}
var _basemap_label_camera := Transform3D(Basis(), Vector3(INF, INF, INF))
var _basemap_exclusions: Array[Rect2] = []
const BASEMAP_LABEL_MOVE_M := 5.0
## The Layers panel's group of base maps: its eye shows or hides every base map.
const BASEMAP_LAYER_ID := "basemap"
var _library_editor: LibraryEditor  # the library and the placement tools of the Library addon (T-193)
var _systems_editor: SystemsEditor  # the systems by rule of the Systems addon (T-198)
var _junction_editor: JunctionEditor  # the junctions of the Junctions addon (T-188)
var _measure_editor: MeasureEditor  # the measure tool of the Measure addon (T-202)
var _sun_light: SunLight  # the presentation look's sun, posed from scene.sun (T-234)
var _ground_grid: GroundGrid  # T-306
var _xr: XrSession  # VR (T-237)
var _xr_mock := false  # this scene registered the scripted XR interface (`--xr-mock`)
var _view_settle: ViewSettle  # whether the view has settled, over every streaming source (T-235 A)
var _output_mode: OutputMode  # the Output mode: stills and panoramas (T-235 A)
var _review_editor: ReviewEditor  # the review topics (T-230)
var _quantities_editor: QuantitiesEditor  # the quantities and the estimate (T-214 A)
var _sheets_editor: SheetsEditor  # the Sheets page and the Drawings tab (T-221 A)
var _label_editor: LabelEditor  # the names in the 3D view (T-275)

var _timeline: TimelineState
var _playback: PlaybackController
var _trainset_node: TrainsetNode
var _requested_run_id := ""  # the run the playback is bound to, or is being bound to (T-146 D)
var _run_choice := ""  # the run the user picked on the run picker, while the project is the same (T-146 D)
var _run_choice_project := ""
var _refused_key := ""  # the key of the run the playback refused last; it is tried again only when the key changes (T-146 D review)
var _backend_failure := ""  # the message of the last backend error, read when a run's fetches fail (T-146 D)

var _corridor_built := false
var _playback_settled := false
var _scene_ready_emitted := false

## Test seam (T-144 A): what the wireframe switch calls instead of the renderer, given `true`, so a test sees when it runs.
## Empty in the application.
var _wireframe_seam := Callable()

## The smallest window the interface fits in (T-145 B, review item 5): 1280 × 680, the client area of a 1366 × 768 laptop screen with
## the taskbar. The Engineering ribbon fits its width with its longest tab, and Settings… stays on the screen.
const MIN_WINDOW_SIZE := Vector2i(1280, 680)
## The Profile tab's height while a design is edited (T-175): the plot keeps about the height it has at 260 px, and the bands go under it.
const PROFILE_EDIT_H := 480.0
## The Profile tab's edit height in a window shorter than [constant SMALL_WINDOW_H] (T-199 item 14): the 3D view keeps its room.
const PROFILE_EDIT_SMALL_H := 330.0
const SMALL_WINDOW_H := 800
## Test seam (T-145 B): replaces the quit, so a test sees that a Cancel does not quit. Empty in the application.
## Whether this process has taken over from the app that was in VR: a scene that is reloaded does not do it again.
static var _took_over := false
var _hand_over_seam := Callable()
var _quit_seam := Callable()


## Before any child's `_ready` and before any mesh exists (T-144 A): Godot builds the wireframe index buffers only for meshes created
## after the call, and the scene builds its meshes from `_ready` on. The call does nothing under Forward+ and costs nothing there; it is
## insurance for a Compatibility build, the only renderer it affects.
func _enter_tree() -> void:
	if String(CliArgs.from_cmdline().get("capture", "")).is_empty():
		UserSettings.for_user().apply_language()
	register_view_globals()
	if _wireframe_seam.is_valid():
		_wireframe_seam.call(true)
	else:
		RenderingServer.set_debug_generate_wireframes(true)


## Whether the four global shader parameters are registered in this process (T-144 B review item 2). A static flag, not a query: the query
## `RenderingServer.global_shader_parameter_get_list` logs an engine error outside the editor, and a scene reload keeps the flag.
static var _globals_registered := false


## Registers the global shader parameters of the x-ray zone and the terrain's opacity (T-144 B), once per process, at runtime (the project
## file is not touched). A second call, and a scene reload, do nothing.
static func register_view_globals() -> void:
	if _globals_registered:
		return
	_globals_registered = true
	RenderingServer.global_shader_parameter_add(XRAY_ON_PARAM, RenderingServer.GLOBAL_VAR_TYPE_BOOL, false)
	RenderingServer.global_shader_parameter_add(XRAY_FOCUS_PARAM, RenderingServer.GLOBAL_VAR_TYPE_VEC3, Vector3.ZERO)
	RenderingServer.global_shader_parameter_add(XRAY_RADIUS_PARAM, RenderingServer.GLOBAL_VAR_TYPE_FLOAT, XRAY_RADIUS_MIN_M)
	RenderingServer.global_shader_parameter_add(TERRAIN_OPACITY_PARAM, RenderingServer.GLOBAL_VAR_TYPE_FLOAT, 1.0)
	RenderingServer.global_shader_parameter_add(DIAGNOSTICS_ON_PARAM, RenderingServer.GLOBAL_VAR_TYPE_BOOL, false)
	ViewLook.register_ground_global()


## Test seam (T-144 B review item 4): what the global shader writes call instead of the renderer, given `(name, value)`, so a test reads what
## a frame sets. The headless renderer keeps no globals (its `global_shader_parameter_get` returns null), so the read-back is this one. Empty
## in the application.
static var _global_seam := Callable()


## Test seam (T-144 B review item 4): see [member _global_seam].
static func set_global_seam(seam: Callable) -> void:
	_global_seam = seam


static func _set_global(param: StringName, value: Variant) -> void:
	if _global_seam.is_valid():
		_global_seam.call(param, value)
	else:
		RenderingServer.global_shader_parameter_set(param, value)


## Sets the x-ray globals for one frame (T-144 B): on only in X-ray, the active rig's focus, and the zone's radius for the camera's distance.
static func apply_xray_globals(view: ViewState, camera_manager: CameraManager) -> void:
	var camera := camera_manager.active_camera()
	var globals := xray_globals(view, camera.global_position, camera_manager.focus_point())
	for param: StringName in globals:
		_set_global(param, globals[param])


## Sets the terrain's opacity global from the Terrain layer (T-144 B): the one write per change, not per frame.
static func apply_terrain_opacity(layers: LayerState) -> void:
	_set_global(TERRAIN_OPACITY_PARAM, layers.opacity(TerrainField.LAYER_ID))


## Sets the Diagnostics global from the view (T-144 C): on only in the Diagnostics mode, so the terrain is drawn in greyscale there.
static func apply_diagnostics_global(view: ViewState) -> void:
	_set_global(DIAGNOSTICS_ON_PARAM, view.mode() == ViewState.DIAGNOSTICS)


## Defines the Terrain layer at the opacity the user saved (T-144 B), and sets the global to it, so a start or a scene reload restores it.
static func define_terrain_layer(settings: UserSettings) -> void:
	Session.layers().define(TerrainField.LAYER_ID, "Terrain", true, settings.terrain_opacity())
	apply_terrain_opacity(Session.layers())


## The values of the x-ray globals for one frame (T-144 B): on only in X-ray, the focus of the active rig, and the radius for the camera's
## distance to that focus. Pure, so a test can run it for each rig with a camera of its own.
static func xray_globals(view: ViewState, camera_position: Vector3, focus: Vector3) -> Dictionary:
	return {
		XRAY_ON_PARAM: view.mode() == ViewState.XRAY,
		XRAY_FOCUS_PARAM: focus,
		XRAY_RADIUS_PARAM: xray_radius(camera_position.distance_to(focus)),
	}


## Where X-ray draws the terrain see-through now (T-268, [method TerrainOcclusion.set_xray_zone]): `{focus, radius}` in render space while
## the view is in X-ray, as [method xray_globals] sets them for the shaders, else empty.
func xray_zone() -> Dictionary:
	return xray_zone_of(Session.view(), _camera_manager)


## [method xray_zone] for `view` and the active rig of `camera_manager` (null: none).
static func xray_zone_of(view: ViewState, camera_manager: CameraManager) -> Dictionary:
	if view.mode() != ViewState.XRAY or camera_manager == null or camera_manager.active_camera() == null:
		return {}
	var globals := xray_globals(view, camera_manager.active_camera().global_position, camera_manager.focus_point())
	return {"focus": globals[XRAY_FOCUS_PARAM], "radius": globals[XRAY_RADIUS_PARAM]}


## The zone's radius for a camera `distance_m` from its focus (T-144 B): 0.6 of it, clamped to 40 m .. 1500 m.
static func xray_radius(distance_m: float) -> float:
	return clampf(XRAY_RADIUS_FACTOR * distance_m, XRAY_RADIUS_MIN_M, XRAY_RADIUS_MAX_M)


## Test seam (T-144 A): see [member _wireframe_seam].
func set_wireframe_seam(seam: Callable) -> void:
	_wireframe_seam = seam


func _ready() -> void:
	var args := CliArgs.from_cmdline()
	_profile_idealised = args.get("profile_idealised", false)

	# The window's close request is this node's alone (T-145 B): it asks about unsaved changes first.
	get_tree().auto_accept_quit = false
	get_window().min_size = MIN_WINDOW_SIZE

	var capture_scenario: String = args.get("capture", "")
	_shell.use_settings(UserSettings.shared_memory() if not capture_scenario.is_empty() else UserSettings.for_user())
	EventBus.layers_changed.connect(_on_layers_opacity_changed)
	_world = _shell.world_root()
	_world_node = Node3D.new()
	_world_node.name = "World"
	_world.add_child(_world_node)
	Origin.bind_world(_world_node)
	wire_view(_world as SubViewport, _shell)
	_view_capture = ViewCapture.new()
	add_child(_view_capture)
	_view_capture.setup(_world as SubViewport)

	Backend.state_changed.connect(_on_backend_state_changed)
	EventBus.alignments_changed.connect(_on_alignments_changed)
	Origin.base_point_changed.connect(_on_base_point_changed)
	EventBus.runs_changed.connect(_on_runs_changed)
	EventBus.backend_error.connect(_on_backend_error)
	_shell.run_chosen.connect(_on_run_chosen)

	_corridor = TrackCorridor.new()
	_world_node.add_child(_corridor)
	_corridor.follow_sections()
	_drawn_tracks = ParallelTracks.new()
	_world_node.add_child(_drawn_tracks)
	_drawn_tracks.set_request(Callable(Backend, "request"))
	Session.layers().define(TrackCorridor.LAYER_ID, "Track")
	_road_strips = RoadStrips.new()
	_world_node.add_child(_road_strips)
	_road_strips.set_request(Callable(Backend, "request"))
	Session.layers().define(RoadStrips.LAYER_ID, "Road")
	Backend.document_changed.connect(_on_document_changed_roads)

	_camera_manager = CameraManager.new()
	_world_node.add_child(_camera_manager)
	Origin.auto_shift = true
	_shell.bind_camera_manager(_camera_manager)
	# T-238 A: the drawn tracks' level of detail follows the view's camera, the headset's while in VR (T-238 B: mapped into the world in
	# the table-top).
	_drawn_tracks.set_camera_source(stream_camera)

	_terrain = TerrainField.new()
	_world_node.add_child(_terrain)
	define_terrain_layer(_shell.settings())
	_terrain.set_camera(_camera_manager.active_camera())
	_shell.bind_terrain_field(_terrain)
	_context = ContextField.new()
	_world_node.add_child(_context)
	_context.set_camera(_camera_manager.active_camera())
	_shell.bind_context_field(_context)
	Session.layers().define(BASEMAP_LAYER_ID, tr("Base map"))
	EventBus.source_list_changed.connect(_on_basemaps_changed)
	_on_basemaps_changed()
	_camera_manager.mode_changed.connect(_on_camera_mode_changed)
	wire_cab_ride()
	wire_diagnostics(_corridor, _shell)
	_alignment_editor = AlignmentEditor.new()
	add_child(_alignment_editor)
	_alignment_editor.setup(self, _world as SubViewport, _shell)
	_shell.ribbon().command_invoked.connect(_alignment_editor.on_command)
	_structure_editor = StructureEditor.new()
	add_child(_structure_editor)
	_structure_editor.setup(self, _world as SubViewport, _shell)
	_shell.ribbon().command_invoked.connect(_structure_editor.on_command)
	_corridor_editor = CorridorEditor.new()
	add_child(_corridor_editor)
	_corridor_editor.setup(self, _world as SubViewport, _shell)
	_shell.ribbon().command_invoked.connect(_corridor_editor.on_command)
	var cut := TrackCut.new()  # T-318: the ground cut away over a track without a built corridor
	add_child(cut)
	cut.follow_terrain(_terrain)
	cut.follow_corridor(_corridor_editor.surfaces())
	# T-265: a road's built corridor replaces its strip.
	_corridor_editor.surfaces().surfaces_shown.connect(_on_surfaces_shown)
	# T-260: a click on the corridor's surfaces or on a structure selects it, the nearest along the ray with the context objects.
	_context.add_pick_source(_corridor_editor.pick)
	_context.add_pick_source(_structure_editor.pick)
	var occlusion := TerrainOcclusion.of_field(_terrain)  # T-262: the terrain hides what lies under it
	occlusion.set_xray_zone(xray_zone)  # T-268: but not where X-ray draws it see-through
	_context.set_terrain_occlusion(occlusion)
	_alignment_editor.set_ground(occlusion)  # T-283
	_corridor_editor.set_structure_selector(_structure_editor.select_structure)  # T-262: a structure clicked in the cross-section
	wire_plan_and_profile()
	wire_checks()
	_library_editor = LibraryEditor.new()
	add_child(_library_editor)
	_library_editor.setup(self, _world as SubViewport, _shell)
	_shell.ribbon().command_invoked.connect(_library_editor.on_command)
	_systems_editor = SystemsEditor.new()
	add_child(_systems_editor)
	_systems_editor.setup(self, _world as SubViewport, _shell, _library_editor)
	_systems_editor.go_requested.connect(frame_station)
	_shell.command_field().station_asked.connect(frame_station)
	_shell.shown_track = annotated_alignment_id
	_cable_editor = CableEditor.new()  # T-282
	add_child(_cable_editor)
	_cable_editor.setup(self, _world as SubViewport, _shell)
	_context.add_pick_source(_cable_editor.pick)
	_drainage_editor = DrainageEditor.new()  # T-330
	add_child(_drainage_editor)
	_drainage_editor.setup(self, _world as SubViewport, _shell)
	_context.add_pick_source(_drainage_editor.pick)
	var buried := BuriedWiring.new()
	add_child(buried)
	buried.setup(is_inside_train, [_drainage_editor, _cable_editor])
	_systems_editor.set_playback(func() -> PlaybackController: return _playback)
	_shell.timeline_bar().crossings_toggled.connect(_systems_editor.crossing_playback().set_enabled)
	_systems_editor.crossing_playback().crossings_found.connect(_shell.timeline_bar().set_crossings_shown)
	_junction_editor = JunctionEditor.new()
	add_child(_junction_editor)
	_junction_editor.setup(self, _world as SubViewport, _shell)
	_shell.ribbon().command_invoked.connect(_junction_editor.on_command)
	_measure_editor = MeasureEditor.new()
	add_child(_measure_editor)
	_measure_editor.setup(self, _world as SubViewport, _shell)
	_shell.ribbon().command_invoked.connect(_measure_editor.on_command)
	wire_point_clouds()
	wire_reality_meshes()
	wire_look()
	wire_xr(bool(args.get("xr_mock", false)))
	wire_output()
	wire_camera_paths()
	wire_review()
	wire_quantities()
	wire_sheets()
	wire_labels(occlusion)
	wire_run_plans()
	wire_livery()
	wire_radial_menu()
	wire_navigation()
	wire_tour()
	wire_draw_distance()

	# A scene reload (T-145 B) finds the backend up already: it starts nothing, and bootstraps from the backend's project.
	if Backend.state() == Backend.State.DISCONNECTED:
		if args.has("read_only") and CliArgs.project_kind(String(args.get("project", ""))) != "coypub":  # T-343
			push_warning("main: --read-only has no effect without a .coypub in --project")
		Backend.start()
	elif Backend.state() == Backend.State.READY:
		_bootstrap_session()

	# The capture driver lives under the tree root, so it survives the scene reloads of a project switch (T-145 B).
	if not capture_scenario.is_empty() and get_tree().root.find_child("CaptureDriver", false, false) == null:
		var driver := CaptureDriver.new()
		driver.name = "CaptureDriver"
		get_tree().root.add_child.call_deferred(driver)
		driver.start.call_deferred(self, capture_scenario, args.get("capture_out", ""))

	# T-240: a VR route plays once the project is shown; it lives under the tree root too, so it survives a reload.
	var route_path: String = args.get("xr_route", "")
	if not route_path.is_empty() and get_tree().root.find_child("XrRoutePlayer", false, false) == null:
		var route := XrRoute.new()
		route.name = "XrRoutePlayer"
		get_tree().root.add_child.call_deferred(route)
		route.run_cli.call_deferred(self, route_path, bool(args.get("xr_mock", false)))


func camera_manager() -> CameraManager:
	return _camera_manager


## Shows or hides the engineering look's gradient and ground grid (T-306): a scenario for captures asks for what a user sees.
func set_first_look(on: bool) -> void:
	ViewLook.set_plain_background(not on)
	_ground_grid.set_suppressed(not on)
	_apply_look()


## The presentation look (T-234, ADR 0025 §2 and §3): the sun, and the look applied to the 3D view on every view change. The look's
## choice is in the menu View over the 3D view, which the shell wires. The look changes how the scene is drawn, so this only
## wires them; it never changes the scene's content.
func wire_look() -> void:
	_sun_light = SunLight.new()
	add_child(_sun_light)
	_sun_light.setup(_world.get_node("DirectionalLight3D") as DirectionalLight3D, Callable(Backend, "request"))
	_sun_light.posed.connect(_on_sun_posed)
	_sun_light.answered.connect(_shell.show_sun_answer)
	_sun_light.refused.connect(_shell.show_sun_refusal)
	_shell.sun_time_chosen.connect(_sun_light.set_time)
	EventBus.view_changed.connect(_on_look_changed)
	EventBus.alignments_changed.connect(_on_sun_place_changed)
	Origin.base_point_changed.connect(_on_sun_base_point_changed)
	# T-306: the background follows the interface style, and a level grid stands in for a terrain.
	_shell.preset_changed.connect(func(_id: StringName) -> void:
		BackgroundGradient.set_light(not _shell.is_dark())
		_apply_look())  # the haze has the background's colour (T-340)
	BackgroundGradient.set_light(not _shell.is_dark())
	_ground_grid = GroundGrid.new()
	_world_node.add_child(_ground_grid)
	_ground_grid.setup(_terrain.covers, func() -> Variant:
		return _camera_manager.focus_point() if _camera_manager.active_camera().is_inside_tree() else null)
	_ground_grid.set_suppressed(ViewLook.plain_background())
	_on_look_changed()


func _on_look_changed() -> void:
	var view := Session.view()
	_apply_look()
	ViewLook.apply_finished_ground(view.look())
	_corridor.set_lod_scale(ViewLook.lod_scale())
	_context.range_m = ContextField.CONTEXT_RANGE_M * ViewLook.context_lod_scale()
	ViewLook.apply_overlays(_world, view.overlays_shown())
	_sun_light.pose(view.look())


## Applies the look to the 3D view (T-234). Run again when the sun is posed: the presentation exposure reads the sun's elevation, which the
## look does not have until the backend answers.
func _apply_look() -> void:
	ViewLook.apply(Session.view().look(), _world.get_node("WorldEnvironment") as WorldEnvironment,
			_world.get_node("DirectionalLight3D") as DirectionalLight3D, _world as SubViewport)
	# The VR look sets the 3D view's MSAA (T-237), and the see-through flavour follows it.
	sync_coverage(_world as SubViewport)


var _cab_ride: CabRide


## The driver's cab and the cars' insides (T-327): drawn while the view's camera is in the train. The mouse works the desk except in VR and while a
## camera path is previewed or written.
func wire_cab_ride() -> void:
	var in_path := func() -> bool: return is_instance_valid(_path_camera)
	_cab_ride = CabRide.new()
	_world_node.add_child(_cab_ride)
	_cab_ride.setup(func() -> Camera3D: return _path_camera if in_path.call() else view_camera(),
		func() -> bool:
			if in_path.call():
				return false
			return _xr.rig().mode == XrRig.Mode.CAB if _xr != null and _xr.is_in_vr() else _camera_manager.mode() == CameraManager.Mode.CAB,
		func() -> bool: return _xr == null or not _xr.is_in_vr(),
		Callable(Backend, "request"))


func cab_ride() -> CabRide:
	return _cab_ride


## Whether the view is taken inside the train, in the cab or in a car behind it, on the desktop or in VR: the inside of a car is drawn.
func is_inside_train() -> bool:
	if not is_instance_valid(_trainset_node):
		return false
	for index in _trainset_node.car_count():
		if _trainset_node.car(index).is_inside_shown():
			return true
	return false


## VR (T-237, ADR 0026 §2): the session and its rig, and Enter VR and Leave VR at the right end of the ribbon. With `mock`
## (`--xr-mock`), the scripted XR interface is registered first, with its session running, so VR renders without a headset. While in
## VR the terrain and the context choose their tiles from the headset's camera.
func wire_xr(mock: bool) -> void:
	if mock:
		MockXRInterface.register(true)
		_xr_mock = true
	_xr = XrSession.new()
	_xr.name = "XrSession"
	add_child(_xr)
	_xr.setup(_camera_manager, _world as SubViewport, _world_node, _shell.settings(), _shell.view_container())
	_xr.rig().set_desk(_cab_ride)
	_xr.entered.connect(_follow_view_camera)
	_xr.left.connect(_follow_view_camera)
	var group := XrRibbonGroup.new()
	group.setup(_xr)
	_shell.ribbon().add_group(Ribbon.XR_GROUP, group)
	wire_xr_review()
	wire_xr_table()
	wire_xr_markup()
	_xr.rig().tour().setup(_xr_markup, review_session, _xr_tour_objects, _xr_tour_rails)
	wire_xr_first_use(group)
	var guard := XrTableGuard.new()
	add_child(guard)
	guard.setup(_xr)
	guard.refused.connect(_shell.show_message)


## VR's first use (T-313): the welcome on entering, the places the panel goes to, the choices in the settings, and Enter VR from a normal
## start, which starts the app again in VR mode with the project and the view.
func wire_xr_first_use(group: XrRibbonGroup) -> void:
	var args := CliArgs.from_cmdline()
	_xr.welcome_on_enter = not args.has("xr_route")
	_xr.rig().set_places(func() -> Array[Dictionary]:
		var line := _xr.rig().table()
		if line == null or line.row_count() < 2:
			return [] as Array[Dictionary]
		var run: RunTable = _playback.run_table() if _playback != null and _playback.is_bound() else null
		return XrPlaces.gather(line.alignment_id(), line.station_start(), line.station_end(), run.stops() if run != null else [],
				_structure_editor.meshes().rows(), _junction_editor.layer().junctions()), func() -> AlignmentTable: return _corridor_table)
	_shell.settings_dialog().bind_vr(_shell.settings())
	var desktop := XrDesktop.new()
	add_child(desktop)
	var project_path := func() -> String:
		var path: Variant = Session.project_state().get("path")
		return path if path is String else ""
	desktop.setup(_xr, _shell.view_container(), {
		"confirm_close": func() -> bool: return await _shell.project_files().confirm_close(),
		"project_path": project_path,
		"view_state": func() -> Dictionary: return XrRestart.view_of(_camera_manager, _playback),
		"show_view": func(view: Dictionary) -> void: XrRestart.show_view(view, _camera_manager, _playback),
		"ready": is_scene_ready,
		"restart": func(restart_args: PackedStringArray) -> void:
			await _shell.project_files().leave_project()
			OS.set_restart_on_exit(true, restart_args)
			Backend.shutdown()
			get_tree().quit(),
		"hand_over": hand_over})
	group.set_starter(desktop.request_enter)
	var helper := XrHeadsetHelper.new()  # T-324
	add_child(helper)
	helper.setup(_xr, desktop.request_enter, _shell)
	_shell.ribbon().command_invoked.connect(helper.on_command)
	group.set_helper(helper.open)
	desktop.set_helper(helper.open)
	if args.has("vr_resume"):
		desktop.resume(XrRestart.take())
	elif args.has("vr_left"):
		desktop.resume(XrRestart.take(), false)


## How long the backend gets to keep the unsaved work when the VR software ends, which ends this process about 5 s after it said so. A
## backend that takes longer is stopped, and the next start keeps the work from its store.
const HAND_OVER_CLOSE_S := 2.0


## The VR software ends, and with it this process (T-326): the project goes to a new one, started with `next_args`. It is a process of its
## own rather than the engine's restart on exit, which a killed process does not reach.
func hand_over(next_args: PackedStringArray) -> void:
	var left := await _shell.project_files().close_project(true, HAND_OVER_CLOSE_S)
	if not left.is_empty():
		next_args = next_args + PackedStringArray(["--vr-left-work", left])
	if _hand_over_seam.is_valid():
		_hand_over_seam.call(next_args)
		return
	Backend.shutdown()
	OS.create_instance(next_args)
	get_tree().quit()


## Test seam: what is called with the arguments of the next start, in place of starting it and quitting.
func set_hand_over_seam(seam: Callable) -> void:
	_hand_over_seam = seam


func xr_session() -> XrSession:
	return _xr


## The scans (T-314): their points in the 3D view and over the cross-section, their controls in the Layers panel, and the points the
## measure tool snaps to. The number of points drawn is kept in the settings.
func wire_point_clouds() -> void:
	var style := PointCloudStyle.new()
	if _shell.settings().point_budget() > 0:
		style.set_budget(_shell.settings().point_budget())
	_point_clouds = PointCloudField.new(style)
	_world_node.add_child(_point_clouds)
	_point_clouds.set_camera(_camera_manager.active_camera())
	var controls := PointCloudControls.new(style)
	controls.budget_chosen.connect(_shell.settings().set_point_budget)
	_shell.layers_panel().add_controls(controls)
	PointCloudSection.new().setup(_corridor_editor.view(), _point_clouds)
	_measure_editor.set_point_source(_point_clouds.pick, _point_clouds.has_shown)
	_point_clouds.clouds_changed.connect(func() -> void:
		controls.visible = not _point_clouds.clouds().is_empty()
		_measure_editor.refresh_points())


func point_clouds() -> PointCloudField:
	return _point_clouds


## The photogrammetric meshes (T-319). The measure tool snaps to the scans and to them: to what is nearer to the eye.
func wire_reality_meshes() -> void:
	var style := RealityMeshStyle.new()
	if _shell.settings().mesh_detail() >= 0:
		style.set_detail(_shell.settings().mesh_detail())
	_reality_meshes = RealityMeshField.new(style)
	_world_node.add_child(_reality_meshes)
	_reality_meshes.set_camera(_camera_manager.active_camera())
	var controls := RealityMeshControls.new(style)
	controls.detail_chosen.connect(_shell.settings().set_mesh_detail)
	_shell.layers_panel().add_controls(controls)
	_measure_editor.set_point_source(_pick_context, func() -> bool: return _point_clouds.has_shown() or _reality_meshes.has_shown())
	_reality_meshes.meshes_changed.connect(func() -> void:
		controls.visible = not _reality_meshes.meshes().is_empty()
		_measure_editor.refresh_points())


func reality_meshes() -> RealityMeshField:
	return _reality_meshes


func _pick_context(camera: Camera3D, screen: Vector2) -> PackedFloat64Array:
	var scan: PackedFloat64Array = await _point_clouds.pick(camera, screen)
	var surface: PackedFloat64Array = await _reality_meshes.pick(camera, screen)
	if scan.is_empty() or surface.is_empty():
		return surface if scan.is_empty() else scan
	var eye := Origin.from_render(camera.project_ray_origin(screen))
	var away := func(at: PackedFloat64Array) -> float: return Vector3(at[0] - eye[0], at[1] - eye[1], at[2] - eye[2]).length_squared()
	return scan if away.call(scan) <= away.call(surface) else surface


## Real-time output (T-235 A, ADR 0025 §5). [ViewSettle] gets every streaming source of the view: the terrain, the context, the track,
## the corridor's surfaces, the placed objects, the structures, the junctions and the swept platform sections, and every source that
## enters the scene later (a base map with its source, the corridor of a drawn track or of a junction's leg). The Output mode sits over
## the 3D view, opened and closed by the Run tab's Output entry.
func wire_output() -> void:
	_view_settle = ViewSettle.new()
	_view_settle.name = "ViewSettle"
	add_child(_view_settle)
	for source: Object in [_terrain, _context, _corridor, _corridor_editor.surfaces(), _library_editor.layer(), _structure_editor.meshes(),
			_junction_editor.layer(), _systems_editor.swept(), _cable_editor.meshes(), _drainage_editor.meshes()]:
		_view_settle.register(source)
	_register_settle_sources(self)
	get_tree().node_added.connect(_on_node_added_for_settle)
	_output_mode = OutputMode.new()
	_world.add_child(_output_mode)
	_output_mode.setup(_world as SubViewport, Callable(self, "view_camera"), _view_settle, _shell.settings(), _shell)
	_shell.ribbon().command_invoked.connect(_on_output_command)


## Registers every streaming source under `root` (a node with `settled()` and `settle_name()`).
func _register_settle_sources(root: Node) -> void:
	for node in root.find_children("*", "", true, false):
		if node.has_method("settled") and node.has_method("settle_name"):
			_view_settle.register(node)


func _on_node_added_for_settle(node: Node) -> void:
	if node.has_method("settled") and node.has_method("settle_name") and is_ancestor_of(node):
		_view_settle.register(node)


func _on_output_command(id: StringName) -> void:
	if id != Ribbon.CMD_OUTPUT:
		return
	_output_mode.set_open(not _output_mode.is_open())
	_shell.ribbon().set_checked(Ribbon.CMD_OUTPUT, _output_mode.is_open())


func view_settle() -> ViewSettle:
	return _view_settle


func output_mode() -> OutputMode:
	return _output_mode


# --- T-235 B: camera paths and video, and Part A's open ends (contract 9). ---

var _path_camera: Camera3D  # the camera the view shows and streams around while a path is previewed or written
var _path_camera_follow := true  # the camera manager's own follow, put back afterwards


## The Output mode's video and camera paths get the playback, the binding of a path's run and the hand-over of the view's camera; the
## Output mode and the Measure panel keep clear of each other, the one opened later beside the other (contract 9).
func wire_camera_paths() -> void:
	_output_mode.setup_video(_world as SubViewport, Callable(self, "view_camera"), _view_settle, func() -> PlaybackController: return _playback,
			_bind_run_for_path, use_path_camera)
	_output_mode.set_blocked_source(_output_blocked)
	_measure_editor.set_extra_blocked(_measure_extra_blocked)


## How far each mode of looking draws (T-340).
func wire_draw_distance() -> void:
	var wiring := DistanceWiring.new()
	add_child(wiring)
	wiring.setup(self, _world as SubViewport, _shell.settings(), _world.get_node("WorldEnvironment") as WorldEnvironment)


## The view shows `camera` and its terrain, context and track stream around it (a path's preview or a video's capture camera); null gives
## the view its own camera back. The render origin follows the path camera alone meanwhile ([method VideoWriter.PathTable.pose_camera]).
func use_path_camera(camera: Camera3D) -> void:
	if camera != null:
		if _path_camera == null:
			_path_camera_follow = _camera_manager.follow_enabled
		_path_camera = camera
		_camera_manager.follow_enabled = false
		_camera_manager.lod_viewpoint = func() -> Vector3:
			return _path_camera.global_position if is_instance_valid(_path_camera) else view_camera().global_position
		_terrain.set_camera(camera)
		_context.set_camera(camera)
		_point_clouds.set_camera(camera)
		_reality_meshes.set_camera(camera)
		if camera.get_viewport() == _world:
			camera.current = true
		return
	if _path_camera == null:
		return
	_path_camera = null
	_camera_manager.follow_enabled = _path_camera_follow
	_camera_manager.lod_viewpoint = Callable()
	view_camera().current = true
	_follow_view_camera()


func path_camera() -> Camera3D:
	return _path_camera


## Coroutine: binds the run `run_id` to the playback as the run picker does, and answers whether it is bound.
func _bind_run_for_path(run_id: String) -> bool:
	if not _bound_run_is(run_id):
		await _on_run_chosen(run_id)
	return _bound_run_is(run_id)


func _bound_run_is(run_id: String) -> bool:
	return _playback != null and _playback.is_bound() and _playback.plan() == null and _playback.run_table() != null \
		and _playback.run_table().run_id() == run_id


## What the Output mode keeps clear of: the panels and the ribbon over the view, and the Measure panel while it shows.
func _output_blocked() -> Array[Rect2]:
	var blocked: Array[Rect2] = []
	blocked.append_array(_shell.view_exclusions())
	var view := _shell.view_rect()
	var ribbon := _shell.ribbon().get_global_rect().intersection(view)
	if ribbon.has_area():
		blocked.append(Rect2(ribbon.position - view.position, ribbon.size))
	var panel := _measure_editor.panel()
	if panel.is_visible_in_tree():
		blocked.append(Rect2(panel.position, panel.size))
	return blocked


## What the Measure panel keeps clear of besides the shell's panels: the Output mode while it is open.
func _measure_extra_blocked() -> Array[Rect2]:
	var blocked: Array[Rect2] = []
	if _output_mode.is_open():
		blocked.append(Rect2(_output_mode.position, _output_mode.size))
	return blocked


# --- T-238 B: VR's table-top. ---

## The table-top's wiring (T-238 B, contract 6): the sun the model's yaw turns, and the streaming layers' camera, which in the table-top
## is the head mapped into the world frame, switched with the rig's mode.
func wire_xr_table() -> void:
	_xr.rig().set_sun(_world.get_node("DirectionalLight3D") as DirectionalLight3D)
	_xr.rig().mode_changed.connect(func(_mode: XrRig.Mode) -> void: _follow_view_camera())
	_xr.rig().table_mode().sides().set_sources(_shown_terrain_tiles, _corridor_surface_meshes, _all_track_meshes)  # T-340


## The camera the terrain, the context and the drawn tracks choose their tiles from: the view camera, except in VR's table-top, where it
## is the head mapped into the world frame ([method XrRig.stream_camera]).
func stream_camera() -> Camera3D:
	if _xr != null and _xr.is_in_vr():
		return _xr.rig().stream_camera()
	return _camera_manager.active_camera()


# --- T-239: VR markups. ---

var _xr_markup: XrMarkupTool
var _xr_topics: XrTopicMarkers


## VR's markups (T-239, ADR 0026 §4): the markup tool and the topics' markers under the world node, the left eye's picture from the 3D
## view (the mirror when its layer cannot be read), the review topics' session, and the names of what a markup is made on. The review
## editor is made after VR is wired, so the session is reached when it is needed. The markers follow it while in VR.
func wire_xr_markup() -> void:
	var snapshot := EyeSnapshot.new()
	snapshot.setup(_world as SubViewport, _xr.mirror())
	_xr_markup = XrMarkupTool.new()
	_world_node.add_child(_xr_markup)
	_xr_markup.setup(_xr.rig(), snapshot, review_session, xr_markup_entity)
	_xr_topics = XrTopicMarkers.new()
	_world_node.add_child(_xr_topics)
	_xr_topics.set_rig(_xr.rig())
	_xr_topics.set_component_source(review_component)
	_xr.entered.connect(func() -> void:
		_xr_markup.visible = true
		_xr_topics.bind_session(review_session())
		_xr_topics.set_shown(true))
	_xr.left.connect(func() -> void:
		# A VR that the runtime ended goes on with the markup it had; until then its pin is not seen.
		if _xr.is_suspended():
			_xr_markup.visible = false
		else:
			_xr_markup.set_on(false)
		_xr_topics.set_shown(false))
	_xr.forgotten.connect(func() -> void: _xr_markup.set_on(false))


func xr_markup() -> XrMarkupTool:
	return _xr_markup


func xr_topic_markers() -> XrTopicMarkers:
	return _xr_topics


## The review topics' session (T-230), or null before the review editor is made.
func review_session() -> ReviewSession:
	return _review_editor.session() if _review_editor != null else null


## What a markup names its entity by (T-239): `name`, and `station` (metres) when it is placed on a track, else null; empty for an id
## the project does not hold.
func xr_markup_entity(entity_id: String) -> Dictionary:
	var layer := _library_editor.layer() if _library_editor != null else null
	if layer != null and not layer.object(entity_id).is_empty():
		var entry := layer.object(entity_id)
		var placement: Variant = entry.get("placement")
		var on_track := placement is Dictionary and (placement as Dictionary).get("s") is float
		return {"name": String(entry.get("name", "")), "station": float(placement["s"]) if on_track else null}
	var component := review_component(entity_id)
	if component.is_empty():
		return {}
	return {"name": String(component.get("name", "")), "station": null}

# --- end T-239 ---


# --- T-325: what VR's tour points out. ---

const XR_TOUR_OBJECT_M := 600.0
const XR_TOUR_WIDEST_M := 2.0
const XR_TOUR_LOWEST_M := 1.0
## The mark goes round this much of the object from its foot, at the height of a standing user's eyes.
const XR_TOUR_FOOT_M := 2.6


## The objects VR's tour can have marked, the nearest to `at` first: those that are drawn, upright and slim, as a
## mast or a sign is.
func _xr_tour_objects(at: PackedFloat64Array) -> Array:
	return xr_tour_objects_in(_library_editor.layer(), at)


static func xr_tour_objects_in(layer: ObjectLayer, at: PackedFloat64Array) -> Array:
	var found: Array = []
	for id: String in layer.object_ids():
		var anchor := layer.anchor_of(id)
		if anchor.is_empty() or not layer.shows(layer.kind_of(id)) or absf(anchor[0] - at[0]) + absf(anchor[2] - at[2]) > XR_TOUR_OBJECT_M:
			continue
		var box := layer.box_of(id)
		if box.is_empty() or float(box["height"]) < XR_TOUR_LOWEST_M:
			continue
		var size: Vector3 = box["size"]
		var axes: Basis = box["basis"]
		var up := 0
		for axis in 3:
			if absf(axes[axis].y) > absf(axes[up].y):
				up = axis
		if absf(axes[up].y) < 0.99 or maxf(size[(up + 1) % 3], size[(up + 2) % 3]) > XR_TOUR_WIDEST_M:
			continue
		var foot := minf(size[up], XR_TOUR_FOOT_M)
		box["at"] = Origin.offset64(box["at"], Vector3.DOWN, (size[up] - foot) * 0.5)
		size[up] = foot
		box["size"] = size
		box["away"] = Origin.length64(Origin.diff64(anchor, at))
		box["id"] = id
		found.append(box)
	found.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["away"]) < float(b["away"]))
	return found


## The rails of the track `alignment_id` at `station_m`: `{inner, middle}`, the distance between their inner edges and between their middles
## in metres; empty for a road.
func _xr_tour_rails(alignment_id: String, station_m: float) -> Dictionary:
	return xr_tour_rails_in(_corridor, alignment_id, station_m)


static func xr_tour_rails_in(corridor: TrackCorridor, alignment_id: String, station_m: float) -> Dictionary:
	if not TrackCorridor.has_track_mesh(corridor.mode_of(alignment_id)):
		return {}
	if corridor.alignment_id() == alignment_id:
		for part in corridor.ranges():
			if station_m >= part.station_from and station_m <= part.station_to and part.rail_centre_m > 0.0:
				return {"inner": 2.0 * part.rail_centre_m - part.rail_head_width_m, "middle": 2.0 * part.rail_centre_m}
	return {"inner": XrTourSteps.INNER_M, "middle": XrTourSteps.MIDDLE_M}

# --- end T-325 ---


# --- T-238 A: VR's pointing collision and its pick dispatcher. ---

## The pointing collision's sources (T-238 A, contract 3): the displayed terrain tiles, and the meshes of the track, the corridor's
## surfaces, the structures and the platforms, each with its entity id; and the pick dispatcher for the pointer (contract 2).
func wire_xr_review() -> void:
	_xr.set_pick_ray(pick_ray, true)
	var pointing := _xr.pointing()
	pointing.set_terrain_source(_shown_terrain_tiles)
	pointing.add_source("corridor", _track_meshes)
	pointing.add_source("corridor", _corridor_surface_meshes)
	pointing.add_source("structure", _structure_meshes)
	pointing.add_source("platform", _platform_meshes)


## The scene's pick for a ray from `origin` along `direction`, render space relative to the world node (T-238 A, contract 2): the nearest
## of the pointing collision's hit and the entity picks the desktop uses (the placed objects, the context, the junctions). It answers
## `{position: PackedFloat64Array (base-relative), normal: Vector3, entity_id: String, kind: String, distance: float}`, or empty. The
## picks themselves are unchanged; masts have no pointing collision, so a mast is found by the object pick, as on the desktop. `max_m`
## is the reach: the table-top's pointer asks for its whole reach in one call (T-240). The terrain hides what lies behind it as it does
## for a click (T-268): the context field's occluder.
func pick_ray(origin: Vector3, direction: Vector3, max_m: float = XrPointer.MAX_M) -> Dictionary:
	return pick_ray_in(origin, direction, _xr.pointing() if _xr != null else null,
			_library_editor.layer() if _library_editor != null else null, _context,
			_junction_editor.layer() if _junction_editor != null else null, max_m,
			_context.occluder() if _context != null else Callable())


## [method pick_ray] over the given sources, any of which may be null: what a test runs without the scene. The level ground of a project without terrain answers only where nothing else does (T-326).
##
## With a valid `occluder` (T-268, [method ContextPicker.set_occluder]'s, `(from, direction, max_t) -> float`), the nearest hit that is
## not the terrain's is dropped when it lies behind the occluder's terrain by more than [constant TerrainOcclusion.BEHIND_SLACK_M], as a
## click drops it; one that is kept wins over the pointing collision's terrain hit, since the terrain itself selects nothing. Without
## one, the nearest hit answers, the terrain's included.
static func pick_ray_in(origin: Vector3, direction: Vector3, pointing: XrPointingCollision, objects: ObjectLayer, context: ContextField,
		junctions: JunctionLayer, max_m: float = XrPointer.MAX_M, occluder: Callable = Callable()) -> Dictionary:
	var ray := direction.normalized()
	var hits: Array[Dictionary] = []
	if pointing != null and occluder.is_valid():
		for near: Dictionary in [pointing.body_cast(origin, origin + ray * max_m), pointing.terrain_cast(origin, origin + ray * max_m)]:
			if not near.is_empty():
				hits.append(near)
	elif pointing != null:
		var near := pointing.cast(origin, origin + ray * max_m)
		if not near.is_empty() and near["kind"] != XrLevelGround.KIND:
			hits.append(near)
	if objects != null:
		var object := objects.pick_ray(origin, ray, max_m)
		if not object.is_empty():
			var at: Vector3 = object["point"]
			hits.append({"position": at, "normal": -ray, "entity_id": String(object["id"]), "kind": "object",
				"distance": origin.distance_to(at)})
	if context != null:
		var found := context.pick_ray(origin, ray)
		if not found.is_empty():
			var info: Dictionary = found["info"]
			var t := float(found["t"])
			hits.append({"position": origin + ray * t, "normal": -ray, "entity_id": String(info.get("id", "")),
				"kind": "context_" + String(info.get("kind", "")), "distance": t})
	if junctions != null:
		var junction := junction_on_ray(junctions, origin, ray)
		if not junction.is_empty():
			hits.append(junction)
	var best := {}
	for hit: Dictionary in hits:
		if float(hit["distance"]) <= max_m and (best.is_empty() or float(hit["distance"]) < float(best["distance"])):
			best = hit
	if occluder.is_valid():
		best = _unhidden(origin, ray, hits, max_m, occluder, best)
	if best.is_empty() and pointing != null:
		best = pointing.level_cast(origin, origin + ray * max_m)
	if best.is_empty():
		return {}
	var out := best.duplicate()
	out["position"] = Origin.render_to_base(best["position"])
	return out


## The hit [method pick_ray_in] answers with an occluder: the nearest hit within `max_m` that is not the terrain's, unless the occluder's
## terrain hides it; then the pointing collision's terrain hit, or none. `nearest` is the nearest hit of all, answered when every hit is
## the terrain's.
static func _unhidden(origin: Vector3, ray: Vector3, hits: Array[Dictionary], max_m: float, occluder: Callable, nearest: Dictionary) -> Dictionary:
	var other := {}
	var ground := {}
	for hit: Dictionary in hits:
		if float(hit["distance"]) > max_m:
			continue
		if String(hit.get("kind", "")) == XrPointingCollision.KIND_TERRAIN:
			ground = hit
		elif other.is_empty() or float(hit["distance"]) < float(other["distance"]):
			other = hit
	if other.is_empty():
		return nearest
	var distance := float(other["distance"])
	var terrain_t := float(occluder.call(origin, ray, distance + TerrainOcclusion.BEHIND_SLACK_M))
	return ground if TerrainOcclusion.behind(distance, terrain_t) else other


## The junction whose drawn mesh the ray meets first, by the bounds of each of its chunks, as a hit with kind `junction`, or empty.
static func junction_on_ray(junctions: JunctionLayer, origin: Vector3, ray: Vector3) -> Dictionary:
	var best := {}
	for record: Dictionary in junctions.junctions():
		var id := String(record.get("id", ""))
		var node := junctions.mesh_node(id)
		if node == null or not node.is_visible_in_tree():
			continue
		for child in node.get_children():
			var chunk := child as MeshInstance3D
			if chunk == null or chunk.mesh == null:
				continue
			var placed := XrPointingCollision.world_local(chunk)
			var inverse := placed.affine_inverse()
			var hit: Variant = chunk.mesh.get_aabb().intersects_ray(inverse * origin, inverse.basis * ray)
			if hit == null:
				continue
			var at := placed * (hit as Vector3)
			var distance := origin.distance_to(at)
			if best.is_empty() or distance < float(best["distance"]):
				best = {"position": at, "normal": -ray, "entity_id": id, "kind": "junction", "distance": distance}
	return best


func _shown_terrain_tiles() -> Array:
	var tiles: Array = []
	for key: Vector3i in _terrain.attached_keys():
		var tile := _terrain.tile_at(key)
		if tile != null and tile.visible:
			tiles.append(tile)
	return tiles


func _track_meshes() -> Array:
	var out: Array = []
	for i in _corridor.chunk_count():
		out.append({"node": _corridor.wrapper_at(i), "entity_id": _corridor.alignment_id()})
	return out


## The chunks of every drawn track, the ones beside the corridor's too (T-340).
func _all_track_meshes() -> Array:
	var out := _track_meshes()
	for id in _drawn_tracks.ids():
		var corridor := _drawn_tracks.corridor(id) as TrackCorridor
		if corridor != null:
			for i in corridor.chunk_count():
				out.append({"node": corridor.wrapper_at(i), "entity_id": id})
	return out


func _corridor_surface_meshes() -> Array:
	var out: Array = []
	var surfaces := _corridor_editor.surfaces() if _corridor_editor != null else null
	if surfaces == null:
		return out
	for code: String in surfaces.codes():
		for index: int in surfaces.chunk_indices(code):
			out.append({"node": surfaces.chunk(code, index), "entity_id": surfaces.design_id()})
	return out


func _structure_meshes() -> Array:
	var out: Array = []
	var meshes := _structure_editor.meshes() if _structure_editor != null else null
	if meshes == null:
		return out
	for id: String in meshes.structure_ids():
		out.append({"node": meshes.instance_of(id), "entity_id": id})
	return out


func _platform_meshes() -> Array:
	var out: Array = []
	var swept := _systems_editor.swept() if _systems_editor != null else null
	if swept == null:
		return out
	for id: Variant in swept.object_ids():
		out.append({"node": swept.node_of(String(id)), "entity_id": String(id)})
	return out

# --- end T-238 A ---


## The review topics (T-230, ADR 0028 §5): the editor beside the others, its Topics group on the Review tab after the Checks group, and
## where a topic's component is, read from the object layer and the designs' tables.
func wire_review() -> void:
	_review_editor = ReviewEditor.new()
	add_child(_review_editor)
	_review_editor.setup(self, _world as SubViewport, _shell)
	_review_editor.set_component_source(Callable(self, "review_component"))
	_shell.ribbon().add_group(Ribbon.REVIEW_TOPICS_GROUP, _review_editor.group())


func review_editor() -> ReviewEditor:
	return _review_editor


# --- T-214 A ---

## The quantities (T-214 A, ADR 0027): the editor beside the others, as the systems editor is, its Quantities group on the Review tab
## after the Topics group, and the places of the entities a row selects, which the review topics' components are read from too.
func wire_quantities() -> void:
	_quantities_editor = QuantitiesEditor.new()
	add_child(_quantities_editor)
	_quantities_editor.setup(self, _world as SubViewport, _shell)
	_quantities_editor.set_component_source(Callable(self, "review_component"))
	_shell.ribbon().add_group(Ribbon.QUANTITIES_GROUP, _quantities_editor.group())


func quantities_editor() -> QuantitiesEditor:
	return _quantities_editor

# --- end T-214 A ---

# --- T-221 A ---

## The drawing sheets (T-221 A, ADR 0023 §1): the editor beside the others, its Sheets page in the 3D view's place, and the Drawings
## tab's commands from the ribbon, as the alignment editor takes its own.
func wire_sheets() -> void:
	_sheets_editor = SheetsEditor.new()
	add_child(_sheets_editor)
	_sheets_editor.setup(self, _world as SubViewport, _shell)
	_shell.ribbon().command_invoked.connect(_sheets_editor.on_command)
	_cable_editor.scheme_requested.connect(func() -> void: _sheets_editor.open_wiring_scheme())  # T-282


func sheets_editor() -> SheetsEditor:
	return _sheets_editor

# --- end T-221 A ---

# --- T-274 ---

var _radial_menu: RadialMenuWiring  # the right-click menu


## The radial menu (T-274): the pick under the pointer, every feature's items and the tools that keep the right click. It is wired last, so
## it reads the pointer and the keys before the editors do while it is open.
func wire_radial_menu() -> void:
	_radial_menu = RadialMenuWiring.new()
	add_child(_radial_menu)
	_radial_menu.setup(self, _world as SubViewport, _shell)


func radial_menu() -> RadialMenuWiring:
	return _radial_menu


var _tour: TourWiring


## The tutorial (T-323): first among the scene's children, so it hears a key only after every editor has left it.
func wire_tour() -> void:
	_tour = TourWiring.new()
	add_child(_tour)
	move_child(_tour, 0)
	_tour.setup(self, _shell)


func tour() -> TourWiring:
	return _tour


## The frame table of the track `object_id` as the 3D view draws it. An edit that leaves the geometry alone (a section set, say) drops the
## session's table and nothing asks for it again, so the one kept for the plan overlay stands in for it.
func drawn_table(object_id: String) -> AlignmentTable:
	var table := checked_table(object_id)
	return table if table != null else _design_tables.get(object_id) as AlignmentTable

# --- end T-274 ---


## The names in the 3D view (T-275): the layer lies under the tools' cards, and a double click on a label frames its place in the view shown.
func wire_labels(occlusion: TerrainOcclusion) -> void:
	_label_editor = LabelEditor.new()
	add_child(_label_editor)
	_label_editor.train = func() -> PlaybackController: return _playback
	_label_editor.setup(self, _world as SubViewport, _shell, _world_node, frame_place, occlusion)
	_shell.ribbon().command_invoked.connect(_label_editor.on_command)
	_label_editor.register_in_ring.call_deferred(self)


func label_editor() -> LabelEditor:
	return _label_editor


# --- T-295 ---

var _run_plans: RunPlansEditor


## Several trains at once (T-295): the Trains tab, the plans on the timeline's picker and the trains in the view.
func wire_run_plans() -> void:
	_run_plans = RunPlansEditor.new()
	add_child(_run_plans)
	_run_plans.setup(self, _world as SubViewport, _shell)
	_run_plans.plan_bound.connect(_on_plan_bound)
	_run_plans.plan_ended.connect(_on_run_chosen)


func run_plans() -> RunPlansEditor:
	return _run_plans


## Binds the playback, the cameras and VR to the train a plan follows, on the plan's clock. The plan owns the train's node.
func _on_plan_bound(train: PlanTrain, clock: TimelineState) -> void:
	_run_choice = ""
	_requested_run_id = ""  # any run chosen now is bound again
	var before := _trainset_node
	_trainset_node = null
	_timeline = clock
	_bind_playback(train.table, train.run, train.node, _run_plans.playback())
	if before != null:
		before.queue_free()

# --- end T-295 ---

# --- T-328 ---

var _navigation: NavigationWiring


## The map and the live figures: the card in the 3D view, and the page of the panel in VR.
func wire_navigation() -> void:
	_navigation = NavigationWiring.new()
	add_child(_navigation)
	_navigation.setup(self, _shell, _terrain, func() -> Array: return _structure_editor.meshes().rows() if _structure_editor.meshes() != null else [])
	_navigation.set_tool_check(_radial_menu.is_tool_in_progress)


func navigation() -> NavigationWiring:
	return _navigation

# --- end T-328 ---

# --- T-310 ---

var _livery: LiveryMenu

## The bound train's livery, beside Compute runs on the Run tab.
func wire_livery() -> void:
	_livery = LiveryMenu.new()
	_livery.setup(func() -> String: return _playback.trainset_id() if _playback != null else "")
	_shell.ribbon().add_group(Ribbon.RUNS_GROUP, _livery)

# --- end T-310 ---


## Frames the place `at` (base-relative) with `size_m` around it, in the plan view or the 3D view, whichever is shown.
func frame_place(at: PackedFloat64Array, size_m: float) -> void:
	if _camera_manager.mode() == CameraManager.Mode.PLAN and _plan_view != null:
		_plan_view.frame_point(at, size_m)
		return
	var orbit := _camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	if orbit != null:
		orbit.set_view(orbit.yaw(), orbit.pitch(), size_m)
	_shell.frame_point(at)


## A review topic's component (T-230): its selection kind, its name and its place (base-relative, float64, or null when unknown); empty
## when the project holds no placed object or design of that id.
func review_component(entity_id: String) -> Dictionary:
	var layer := _library_editor.layer() if _library_editor != null else null
	if layer != null and not layer.object(entity_id).is_empty():
		var entry := layer.object(entity_id)
		var name := String(entry.get("name", ""))
		# The objects of one generator share its name: the station tells them apart.
		var placement: Variant = entry.get("placement")
		if entry.get("generator") != null and placement is Dictionary and (placement as Dictionary).get("s") is float:
			name = tr("%s at %s") % [name, Fmt.station(float(placement["s"]))]
		return {"kind": SelectionState.KIND_OBJECT, "name": name, "position": layer.centre_of(entity_id)}
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) != entity_id:
			continue
		var table := checked_table(entity_id)
		var middle: Variant = null
		if table != null and table.row_count() > 0:
			middle = table.position64_at((table.station_start() + table.station_end()) * 0.5)
		return {"kind": SelectionState.KIND_ALIGNMENT, "name": String(entry.get("name", "")), "position": middle}
	return {}


## The camera the 3D view draws from: the headset's in VR, else the active rig's.
func view_camera() -> Camera3D:
	if _xr != null and _xr.is_in_vr():
		return _xr.rig().camera()
	return _camera_manager.active_camera()


## The terrain and the context stream around a previewed or written camera path while one is in use (T-235 B), else around
## [method stream_camera] (T-238 B).
func _follow_view_camera() -> void:
	var camera: Camera3D = _path_camera if is_instance_valid(_path_camera) else stream_camera()
	_terrain.set_camera(camera)
	_context.set_camera(camera)
	if _point_clouds != null:
		_point_clouds.set_camera(camera)
	if _reality_meshes != null:
		_reality_meshes.set_camera(camera)


func _on_sun_posed(below_horizon: bool) -> void:
	_apply_look()
	if below_horizon:
		_shell.show_message(tr("The sun is below the horizon, so the sky alone lights the scene"))


func _on_sun_place_changed() -> void:
	_sun_light.refresh()


func _on_sun_base_point_changed(_easting: float, _northing: float, _height: float) -> void:
	_sun_light.refresh()


## The node the placed layers sit under (T-233), child of the 3D viewport: the parent of every node [Origin] places. Its transform is the
## identity, except in VR's table-top (T-238 B), the one case that transforms it.
func world_node() -> Node3D:
	return _world_node


## Null until a run is wired (a bare LandXML import has none).
func timeline() -> TimelineState:
	return _timeline


## Null until a run is wired.
func playback() -> PlaybackController:
	return _playback


func corridor() -> TrackCorridor:
	return _corridor


## The rail designs drawn beside the corridor (T-207 B).
func drawn_tracks() -> ParallelTracks:
	return _drawn_tracks


## The shell's status bar, which took over the T-103 overlay's content (T-140).
func status_overlay() -> CanvasItem:
	return _shell.status_bar()


## The UI shell (T-140): the capture driver switches its style and chrome through it.
## The alignment editor of the design editing (T-174): the capture driver drags a PI through it.
func alignment_editor() -> AlignmentEditor:
	return _alignment_editor


## The library and placement editor (T-193): the capture driver places and drags objects through it.
func library_editor() -> LibraryEditor:
	return _library_editor


## The systems editor (T-198): the capture driver opens a rule's dialog and commits it through it.
func systems_editor() -> SystemsEditor:
	return _systems_editor


func junction_editor() -> JunctionEditor:
	return _junction_editor


## The measure tool of the Review tab (T-202): the capture driver measures through it.
func measure_editor() -> MeasureEditor:
	return _measure_editor


func shell() -> UiShell:
	return _shell


## The structures of the Model tab (T-195): the capture driver places a bridge through it.
func structure_editor() -> StructureEditor:
	return _structure_editor


func cable_editor() -> CableEditor:
	return _cable_editor


func drainage_editor() -> DrainageEditor:
	return _drainage_editor


## The sections and the corridor (T-180): the capture driver builds a corridor through it.
func corridor_editor() -> CorridorEditor:
	return _corridor_editor


## The presentation look's sun (T-234), for the capture driver to set the sun's time.
func sun_light() -> SunLight:
	return _sun_light


## The 3D viewport the view mode and the render settings apply to (T-144 A): the view area's SubViewport, never the window.
func world_viewport() -> SubViewport:
	return _world as SubViewport


## The context field (T-155 Part C): the capture driver reads its readback and its picks through it.
func context_field() -> ContextField:
	return _context


## Applies the view mode to `viewport` (T-144 A): wireframe draws its wireframe, and every other mode draws the surfaces. The root
## window is never touched.
static func apply_view_to(viewport: SubViewport, view: ViewState) -> void:
	viewport.debug_draw = Viewport.DEBUG_DRAW_WIREFRAME if view.mode() == ViewState.WIREFRAME else Viewport.DEBUG_DRAW_DISABLED


## Applies the render settings to `viewport` (T-144 A): its MSAA and its TAA, at once.
static func apply_render_to(viewport: SubViewport, settings: UserSettings) -> void:
	viewport.msaa_3d = UserSettings.msaa_mode(settings.msaa())
	viewport.use_taa = settings.taa()
	sync_coverage(viewport)


## The see-through flavour follows the 3D viewport's anti-aliasing (T-144 B review item 3): alpha-to-coverage when MSAA is on, alpha hash
## when it is off. The terrain, the sleepers and the context objects recompile once when it changes. The capture driver calls it after a shot's own MSAA.
static func sync_coverage(viewport: SubViewport) -> void:
	var coverage := viewport.msaa_3d != Viewport.MSAA_DISABLED
	TerrainMaterial.use_coverage(coverage)
	SleeperField.use_coverage(coverage)
	ContextMaterials.use_coverage(coverage)


## The view mode `viewport` draws, for the capture manifest (T-144 A): wireframe when its debug draw is the wireframe, else realistic.
## A mode no part has built yet is drawn as realistic, so it is reported as realistic.
static func drawn_mode(viewport: SubViewport) -> StringName:
	return ViewState.WIREFRAME if viewport.debug_draw == Viewport.DEBUG_DRAW_WIREFRAME else ViewState.REALISTIC


## Wires `viewport` to the view state and the render settings of `shell` (T-144 A, review item 1): applies both now, then again on every
## change ([signal EventBus.view_changed] and [signal UiShell.render_changed]). [method _ready] calls it for the scene's own 3D viewport,
## and a test calls it for a viewport of its own. A viewport freed by then is left alone.
static func wire_view(viewport: SubViewport, shell: UiShell) -> void:
	apply_view_to(viewport, Session.view())
	apply_render_to(viewport, shell.settings())
	var wire := ViewWire.new()
	wire.viewport = viewport
	wire.shell = shell
	wire.apply_view = apply_view_to
	wire.apply_render = apply_render_to
	viewport.add_child(wire)


## The node that keeps one viewport in step with the view and the render settings (T-144 A, review item 1). It is a child of the
## viewport, so it is freed with it, and Godot drops a connection whose target object is freed: nothing is left connected to a viewport
## that no longer exists.
class ViewWire extends Node:
	var viewport: SubViewport
	var shell: UiShell
	## The static appliers of the outer script, `(viewport, view)` and `(viewport, settings)`.
	var apply_view := Callable()
	var apply_render := Callable()


	func _ready() -> void:
		EventBus.view_changed.connect(_on_view_changed)
		shell.render_changed.connect(_on_render_changed)


	func _on_view_changed() -> void:
		apply_view.call(viewport, Session.view())


	func _on_render_changed() -> void:
		apply_render.call(viewport, shell.settings())


## The close request (T-145 B): the unsaved-changes prompt comes first, and only a confirmed close shuts the backend down and
## quits. A Cancel keeps the window and the backend as they were.
func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_CLOSE_REQUEST:
		_close_requested()


func _close_requested() -> void:
	_shell.settings_dialog().hide()  # it keeps what is typed in it, and would cover the prompt
	if not await _shell.project_files().confirm_close():
		return
	await _shell.project_files().leave_project()
	if _quit_seam.is_valid():
		_quit_seam.call()
		return
	Backend.shutdown()
	get_tree().quit()


## The scene that turns `auto_shift` on turns it off when it leaves (T-233, F171): the render origin goes back to zero, so a scene or
## a test that comes after starts at the base point.
func _exit_tree() -> void:
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	# A scripted XR interface left registered at exit takes the engine down with it (T-237).
	if _xr_mock:
		MockXRInterface.unregister()
		_xr_mock = false


## Test seam (T-145 B, decision 9): what a confirmed close calls instead of quitting.
func set_quit_seam(seam: Callable) -> void:
	_quit_seam = seam


## Whether the scene has shown its project: the corridor is built and the run, if any, is wired. The capture driver waits
## for it after a project switch.
func is_scene_ready() -> bool:
	return _scene_ready_emitted


func _on_camera_mode_changed(mode: CameraManager.Mode) -> void:
	_follow_view_camera()
	# The plan view draws the track as its centreline and formation outline (T-175), so the corridor's mesh hides there.
	if mode == CameraManager.Mode.PLAN:
		_corridor.set_visible_layer(false)
	else:
		_corridor.set_visible_layer(Session.layers().is_visible(TrackCorridor.LAYER_ID))


## The plan view and the profile's design editing (T-175). The plan view's camera joins the camera manager and its overlay joins the 3D
## view; the profile follows the alignment editor in and out of edit mode, its VPI selection shows in the Inspector, and its VPI drag
## takes Esc first. Nothing here reaches into either addon beyond its public calls and signals.
func wire_plan_and_profile() -> void:
	_plan_view = PlanViewMode.new()
	_plan_view.name = "PlanView"
	_camera_manager.install_rig(CameraManager.Mode.PLAN, _plan_view)
	_plan_annotations = PlanAnnotations.new()
	_world_node.add_child(_plan_annotations)
	_plan_annotations.setup(
		Callable(_camera_manager, "active_camera"),
		func() -> bool: return _camera_manager.mode() == CameraManager.Mode.PLAN,
		Callable(self, "annotated_alignment_id"),
		Callable(self, "annotated_table"),
		_plan_view,
	)
	_plan_annotations.set_other_designs(Callable(self, "_other_design_entries"))
	var profile := _shell.profile_panel()
	_alignment_editor.edit_mode_entered.connect(_on_design_edit_entered)
	_alignment_editor.edit_mode_left.connect(_on_design_edit_left)
	_alignment_editor.set_escape_handler(Callable(profile, "cancel_design_drag"))
	profile.editor().vpi_selected.connect(_alignment_editor.select_vpi)
	profile.editor().edit_refused.connect(func(sentence: String) -> void: EventBus.status_message.emit(sentence))
	# The profile draws the structures from its ground profile and bands (T-195): it reads them again when they change.
	_structure_editor.structures_changed.connect(func(alignment_id: String) -> void: profile.refresh_structures(alignment_id))
	# A junction's generated leg (T-188): its VPIs are locked as its PIs are, with the same sentence.
	_alignment_editor.leg_lock_changed.connect(profile.editor().set_locked)


## The checks (T-190): their overlay joins the 3D view (it draws in the plan view too), their row joins the bands under the profile, and
## going to an issue selects its object, moves the station cursor and frames its range in the view shown.
func wire_checks() -> void:
	var checks := _shell.checks()
	_issue_overlay = IssueOverlay.new()
	_world_node.add_child(_issue_overlay)
	_limit_bands = LimitBands.new()
	add_child(_limit_bands)
	var profile := _shell.profile_panel()
	_limit_bands.setup(profile.strip(), checks, Callable(profile, "design_id"))
	checks.go_requested.connect(go_to_issue)
	_issue_overlay.setup(checks, Callable(_camera_manager, "active_camera"), Callable(self, "checked_table"), Callable(self, "issue_position"))
	ChecksSession.set_object_labels(Callable(self, "object_label"))


func issue_overlay() -> IssueOverlay:
	return _issue_overlay


func limit_bands() -> LimitBands:
	return _limit_bands


## The frame table an issue's stations are on (T-190): the design edited takes its patched table, the corridor's alignment its own,
## any other the session's cached one.
func checked_table(object_id: String) -> AlignmentTable:
	if _alignment_editor != null and _alignment_editor.is_active() and _alignment_editor.design_id() == object_id and _alignment_editor.table() != null:
		return _alignment_editor.table()
	if object_id == _corridor_alignment_id and _corridor_table != null:
		return _corridor_table
	return Session.alignment_table(object_id)


## Goes to `issue` (T-190, contract item 2): its object is selected, the station cursor moves to the start of its range, and the view shown
## frames the range: the plan view centres on it and fits its length, the 3D view flies to its middle and holds there. An object check's
## issue (T-203) selects its first placed object (T-193's selection) and frames that object's position. An issue of the drainage selects
## and frames its node or link; one of a cable selects the cable or its route, and frames its stations or, off every design, the route.
func go_to_issue(issue: Dictionary) -> void:
	var named: Array = issue.get("objects", [])
	var element := _drainage_editor.element_in(named) if _drainage_editor != null else ""
	if not element.is_empty():
		_drainage_editor.select_element(element)
		_frame_place(issue, _drainage_editor.place_of(element))
		return
	var cable := _cable_editor.element_in(named) if _cable_editor != null else ""
	if cable.is_empty() and not ChecksSession.issue_objects(issue).is_empty() and await _go_to_object(issue):
		return
	var object_id := ChecksSession.issue_design(issue)
	if not cable.is_empty():
		_cable_editor.select_cable(cable)
		if object_id.is_empty() or issue.get("s_from") == null:
			_frame_place(issue, _cable_editor.place_of(cable))
			return
	elif object_id.is_empty():
		return
	else:
		Session.selection().select(SelectionState.KIND_ALIGNMENT, object_id)
	var table := checked_table(object_id)
	if table == null:
		table = await Session.fetch_alignment_table(object_id)
	if table == null or table.row_count() == 0:
		return
	var has_range := issue.get("s_from") != null and issue.get("s_to") != null
	var s_from: float = float(issue["s_from"]) if has_range else table.station_start()
	var s_to: float = float(issue["s_to"]) if has_range else s_from
	_frame_range(object_id, table, s_from, s_to)


## Frames `place`, `{at, size_m}` of an element of the drainage or of a cable, and moves the station cursor to the issue's start where it
## has one. An empty place says that nothing can be framed.
func _frame_place(issue: Dictionary, place: Dictionary) -> void:
	var design_id := ChecksSession.issue_design(issue)
	if not design_id.is_empty() and issue.get("s_from") != null:
		EventBus.station_hovered.emit(design_id, float(issue["s_from"]), ChecksSession.CURSOR_SOURCE)
	if place.is_empty():
		EventBus.status_message.emit(tr("Selected. Its place is not known, so the view stays."))
		return
	_frame_at(place["at"], maxf(float(place["size_m"]) * ISSUE_FRAME_MARGIN, OBJECT_FRAME_M))


func _frame_at(at: PackedFloat64Array, size_m: float) -> void:
	if _camera_manager.mode() == CameraManager.Mode.PLAN and _plan_view != null:
		_plan_view.frame_point(at, size_m)
		return
	var orbit := _camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	if orbit != null:
		orbit.set_view(orbit.yaw(), orbit.pitch(), size_m)
	_shell.frame_point(at)


## Coroutine. Selects the first object of an object check's issue that the object layer draws, moves the station cursor to the issue's
## start on its design and frames the object; with no such object (a structure, or a platform the layer does not hold) the issue's design
## is selected and its middle framed. Returns false when there is nowhere to go.
func _go_to_object(issue: Dictionary) -> bool:
	var layer := _library_editor.layer() if _library_editor != null else null
	var chosen := ""
	for object_id: String in ChecksSession.issue_objects(issue):
		if layer != null and not layer.object(object_id).is_empty():
			chosen = object_id
			break
	var design_id := ChecksSession.issue_design(issue)
	var position: Variant = issue_position(issue)
	if chosen.is_empty() and not (position is PackedFloat64Array):
		return false
	if chosen.is_empty():
		Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
	else:
		Session.selection().select(SelectionState.KIND_OBJECT, chosen)
	if not design_id.is_empty() and issue.get("s_from") != null:
		EventBus.station_hovered.emit(design_id, float(issue["s_from"]), ChecksSession.CURSOR_SOURCE)
	_frame_at(position, OBJECT_FRAME_M)
	return true


## Where an object check's issue is in the view (T-203, the overlay's marker and the go-to's frame): the centre of the first of its
## objects the object layer draws, else the middle of its range on its design; null for any other issue, or when neither is known.
func issue_position(issue: Dictionary) -> Variant:
	var layer := _library_editor.layer() if _library_editor != null else null
	for object_id: String in ChecksSession.issue_objects(issue):
		var centre: Variant = layer.centre_of(object_id) if layer != null else null
		if centre is PackedFloat64Array:
			return centre
	var design_id := ChecksSession.issue_design(issue)
	if design_id.is_empty() or issue.get("s_from") == null or issue.get("s_to") == null:
		return null
	var table := checked_table(design_id)
	if table == null or table.row_count() == 0:
		return null
	return table.position64_at((float(issue["s_from"]) + float(issue["s_to"])) * 0.5)


## What an object check's sentence calls a placed object (T-203): its own name or its item's title (T-289), "" when the layer does not
## hold it.
func object_label(object_id: String) -> String:
	var layer := _library_editor.layer() if _library_editor != null else null
	return _library_editor.title_of_object(layer.object(object_id)) if layer != null else ""


## Goes to station `s` on the design `object_id` without selecting it (T-198, a place a rule could not fill): the station cursor moves to
## it, and the plan view and the 3D view both frame it.
func frame_station(object_id: String, s: float) -> void:
	var table := checked_table(object_id)
	if table == null:
		table = await Session.fetch_alignment_table(object_id)
	if table == null or table.row_count() == 0:
		return
	var at := clampf(s, table.station_start(), table.station_end())
	_frame_range(object_id, table, at, at, true)


## Moves the station cursor to `s_from` on `object_id` and frames the range in the view shown. With `both_views` the plan view is framed
## too while the 3D view is shown, so either view shows the range when the user switches to it.
func _frame_range(object_id: String, table: AlignmentTable, s_from: float, s_to: float, both_views := false) -> void:
	EventBus.station_hovered.emit(object_id, s_from, ChecksSession.CURSOR_SOURCE)
	var middle := table.position64_at((s_from + s_to) * 0.5)
	var in_plan := _camera_manager.mode() == CameraManager.Mode.PLAN
	if (in_plan or both_views) and _plan_view != null:
		_plan_view.frame_point(middle, maxf((s_to - s_from) * ISSUE_FRAME_MARGIN, ISSUE_FRAME_MIN_M))
	if not in_plan or _plan_view == null:
		var orbit := _camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
		if orbit != null:
			orbit.set_view(orbit.yaw(), orbit.pitch(), maxf((s_to - s_from) * ISSUE_FRAME_MARGIN, ISSUE_FRAME_MIN_M))
		_shell.frame_point(middle)


func plan_view() -> PlanViewMode:
	return _plan_view


func plan_annotations() -> PlanAnnotations:
	return _plan_annotations


## The alignment the plan view annotates: the design edited, else the one the corridor shows.
func annotated_alignment_id() -> String:
	if _alignment_editor != null and _alignment_editor.is_active():
		return _alignment_editor.design_id()
	return _corridor_alignment_id


func annotated_table() -> AlignmentTable:
	if _alignment_editor != null and _alignment_editor.is_active() and _alignment_editor.table() != null:
		return _alignment_editor.table()
	return _corridor_table


func _on_design_edit_entered(design_id: String) -> void:
	var small := get_window().size.y < SMALL_WINDOW_H
	_shell.set_profile_height(PROFILE_EDIT_SMALL_H if small else PROFILE_EDIT_H)
	_shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
	_refresh_design_views()
	await _shell.profile_panel().enter_design(design_id)


func _on_design_edit_left() -> void:
	_shell.profile_panel().leave_design()
	_shell.set_profile_height(UiShell.PROFILE_H)
	_refresh_design_views()


## Brings the designs beside the corridor to the document (T-207 B). Every rail design but the corridor's and the one edited is a track
## mesh of its own, beside it; the alignment editor draws the companions of an edited design. Every trolleybus and road alignment, the
## corridor's and the edited one among them, is a road strip (T-265). Every alignment's frame table is kept for the plan overlay's muted
## centrelines. A refresh asked while one runs is run once more after it, so the last document state is drawn.
func _refresh_design_views() -> void:
	if _design_refresh_busy:
		_design_refresh_again = true
		return
	_design_refresh_busy = true
	_design_refresh_again = true
	while _design_refresh_again:
		_design_refresh_again = false
		await _refresh_design_views_once()
	_design_refresh_busy = false


func _refresh_design_views_once() -> void:
	if _drawn_tracks == null:
		return
	var edited := annotated_alignment_id()
	var companions: Array[String] = []
	if _alignment_editor != null and _alignment_editor.is_active():
		companions = _alignment_editor.parallel_tracks().ids()
	var drawn := drawn_by_mode(Session.alignments(), [_corridor_alignment_id, edited] + companions)
	await _drawn_tracks.show_only(drawn["tracks"])
	if _road_strips != null:
		_road_strips.set_replaced(_corridor_editor.surfaces().design_id() if _corridor_editor != null else "")
		await _road_strips.show_only(drawn["roads"])
	var known: Dictionary = {}
	for alignment: Dictionary in Session.alignments():
		var id := String(alignment.get("alignment_id", ""))
		known[id] = true
		_design_tables[id] = await Session.fetch_alignment_table(id)
	for id: String in _design_tables.keys():
		if not known.has(id):
			_design_tables.erase(id)


## How each alignment of `alignments` is drawn in 3D by its mode (T-265): `tracks`, the rail alignments drawn as tracks beside the
## corridor, leaving out those of `skip` (the corridor's, the edited design and its companions, which have tracks of their own); and
## `roads`, every trolleybus and road alignment, which is drawn as a road strip whatever else shows it. No alignment is special.
static func drawn_by_mode(alignments: Array, skip: Array) -> Dictionary:
	var tracks: Array[String] = []
	var roads: Array[String] = []
	for alignment: Dictionary in alignments:
		var id := String(alignment.get("alignment_id", ""))
		var mode := String(alignment.get("mode", ""))
		if id.is_empty():
			continue
		if RoadStrips.is_road_mode(mode):
			roads.append(id)
		elif TrackCorridor.has_track_mesh(mode) and not skip.has(id):
			tracks.append(id)
	return {"tracks": tracks, "roads": roads}


## A `document.changed` event: the road strips the change names are built again (T-265).
func _on_document_changed_roads(change: Dictionary) -> void:
	if _road_strips != null:
		await _road_strips.apply_change(change)


## A corridor's surfaces were shown (T-265): a road's built corridor replaces its strip.
func _on_surfaces_shown(design_id: String, _fetched: int) -> void:
	if _road_strips != null:
		_road_strips.set_replaced(design_id)


func road_strips() -> RoadStrips:
	return _road_strips


## The designs for the plan overlay (T-207 B): each alignment's frame table, hidden while its layer is off, as the corridor is: the Track
## layer for a rail alignment, the Road layer for a trolleybus or road one (T-265).
func _other_design_entries() -> Array:
	var track_hidden := not Session.layers().is_visible(TrackCorridor.LAYER_ID)
	var road_hidden := not Session.layers().is_visible(RoadStrips.LAYER_ID)
	var entries: Array = []
	for alignment: Dictionary in Session.alignments():
		var id := String(alignment.get("alignment_id", ""))
		var road := RoadStrips.is_road_mode(String(alignment.get("mode", "")))
		entries.append({"id": id, "table": _design_tables.get(id), "hidden": road_hidden if road else track_hidden})
	return entries


## The terrain's opacity reaches every terrain material through one global (T-144 B), written when its layer changes, not every frame.
func _on_layers_opacity_changed() -> void:
	apply_terrain_opacity(Session.layers())


## The x-ray globals for this frame (T-144 B): the active rig's focus, the zone from its camera's distance, and whether the view is X-ray.
func _process(_delta: float) -> void:
	if _camera_manager != null:
		apply_xray_globals(Session.view(), _camera_manager)
		_update_basemap_labels(_camera_manager.active_camera())
	_apply_basemap_visibility()
	apply_diagnostics_global(Session.view())


## One base map layer (T-183, Part C) per base-map source. A new source loads its pages; a source that is gone is freed; a source
## whose hidden layers changed takes the new set.
func _on_basemaps_changed() -> void:
	var wanted: Dictionary = {}
	for source: Dictionary in Session.sources():
		if String(source.get("kind", "")) == "basemap":
			wanted[String(source.get("id", ""))] = source
	for source_id: String in _basemaps.keys():
		if not wanted.has(source_id):
			(_basemaps[source_id] as BaseMapLayer).queue_free()
			_basemaps.erase(source_id)
	for source_id: String in wanted.keys():
		var hidden := PackedStringArray((wanted[source_id] as Dictionary).get("hidden_layers", []))
		if _basemaps.has(source_id):
			(_basemaps[source_id] as BaseMapLayer).set_hidden_layers(hidden)
			continue
		var layer := BaseMapLayer.new()
		_world_node.add_child(layer)
		_basemaps[source_id] = layer
		layer.set_hidden_layers(hidden)
		layer.load_source(Session, source_id)


## The labels follow the camera, and are chosen again only once the camera has moved or turned (5 m, or a change of heading), or a
## panel has moved over the view, so the choice is not made every frame. A label whose anchor lies under a panel is hidden (T-183).
func _update_basemap_labels(camera: Camera3D) -> void:
	var rects := _shell.view_exclusions()
	var moved := camera.global_position.distance_to(_basemap_label_camera.origin) >= BASEMAP_LABEL_MOVE_M
	var turned := not camera.global_transform.basis.is_equal_approx(_basemap_label_camera.basis)
	if not moved and not turned and rects == _basemap_exclusions:
		return
	_basemap_label_camera = camera.global_transform
	_basemap_exclusions = rects
	var to_pixels := Vector2.ONE
	var view_size := _shell.view_container().size
	if view_size.x > 0.0 and view_size.y > 0.0:
		to_pixels = Vector2((_world as SubViewport).size) / view_size
	var pixels: Array[Rect2] = []
	for rect: Rect2 in rects:
		pixels.append(Rect2(rect.position * to_pixels, rect.size * to_pixels))
	for layer: BaseMapLayer in _basemaps.values():
		layer.set_screen_exclusions(pixels)
		layer.update_labels(camera.global_position, camera)


func _apply_basemap_visibility() -> void:
	var shown := Session.layers().is_visible(BASEMAP_LAYER_ID)
	for layer: BaseMapLayer in _basemaps.values():
		layer.visible = shown


## Wires the Diagnostics state of `corridor` to the view and to the shell's Diagnostics limits (T-144 C review item 5), and applies it
## once. The wire is a child of the corridor, so a freed corridor takes its connections with it.
static func wire_diagnostics(corridor: TrackCorridor, shell: UiShell) -> void:
	var wire := DiagnosticsWire.new()
	wire.corridor = corridor
	wire.shell = shell
	wire.refresh = refresh_diagnostics
	corridor.add_child(wire)
	refresh_diagnostics(corridor, shell)


## The Diagnostics state of the drawn track (T-144 C): the corridor's rails and ballast, its sleepers, and the legend. It follows the view,
## the Diagnostics limits of the drawn alignment's mode, and the corridor's build; it does nothing before the build. The shell is told the
## drawn mode, so Settings marks its row.
static func refresh_diagnostics(corridor: TrackCorridor, shell: UiShell) -> void:
	if corridor == null or shell == null:
		return
	var view := Session.view()
	var on := view.mode() == ViewState.DIAGNOSTICS and corridor.table() != null
	var mode := _alignment_mode(corridor.alignment_id())
	shell.set_drawn_mode(mode)
	var limits := shell.settings().diagnostics_limits(mode)
	corridor.apply_diagnostics(view, limits)
	shell.show_diagnostics_legend(
		on, view.quantity(), view.scale(), corridor.diagnostics_range(view.quantity()), TrackDiagnostics.limit_for(view.quantity(), limits)
	)


## The node that keeps one corridor's Diagnostics state in step with the view and the shell (T-144 C review item 5), as [ViewWire] does for
## the viewport.
class DiagnosticsWire extends Node:
	var corridor: TrackCorridor
	var shell: UiShell
	## The static refresher of the outer script, `(corridor, shell)`.
	var refresh := Callable()


	func _ready() -> void:
		EventBus.view_changed.connect(_on_changed)
		shell.diagnostics_changed.connect(_on_changed)


	func _on_changed() -> void:
		if is_instance_valid(corridor):
			refresh.call(corridor, shell)


## The mode of one alignment as the backend names it (`heavy_rail`, `light_rail_tram`, `trolleybus`, `road_service`); heavy rail when unknown.
static func _alignment_mode(alignment_id: String) -> String:
	for alignment: Dictionary in Session.alignments():
		if String(alignment.get("alignment_id", "")) == alignment_id:
			return String(alignment.get("mode", "heavy_rail"))
	return "heavy_rail"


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
	# The VR software ended (T-326): the project comes with its unsaved work if it had any, and nothing is asked. Only this process's first scene.
	var took_over := not _took_over and CliArgs.from_cmdline().has("vr_left")
	var left := String(CliArgs.from_cmdline().get("vr_left_work", ""))
	var left_opened := false
	if took_over:
		_took_over = true
		left_opened = await _shell.project_files().open_left_work(startup, left)
		if left_opened:
			startup = ""
			_shell.show_switch_notices()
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
			await _shell.project_files().open_at_startup(startup, CliArgs.from_cmdline().has("read_only"))
	var got := await Backend.request("project.get", {})
	if got.type == "res":
		Session.set_project_info(got.result)
	elif ProjectFiles.restart_detected(got, Session.project_id()):
		# The backend came back without the project the client still shows (T-145 B, decision 7): the scene reloads.
		_shell.project_files().backend_restarted()
		return
	_shell.start_page().set_project_known()
	await Session.fetch_runs()
	# The scene before may have read these runs already, and then nothing tells this one of them (T-323).
	if _requested_run_id.is_empty() and not Session.runs().is_empty():
		_on_runs_changed()
	# A reloaded scene finds the sources dropped with its project (T-142), so it lists them itself.
	await Session.fetch_sources()
	if _shell.project_files().is_reloading():  # a project made meanwhile: its first step is for the scene that shows it
		return
	# A New project's start (T-176) asked for its first step: the Draw design tool, or the derived design in edit mode.
	var start := Session.take_pending_start()
	if not start.is_empty() and _alignment_editor != null:
		await _alignment_editor.resume_start(start)
	if took_over:
		_shell.project_files().tell_taken_over(left, left_opened)
	elif is_inside_tree() and _asks_at_start():
		_shell.project_files().offer_recovery()


## Whether somebody is there to answer a question at the start: not in a headless run, a capture, a played VR route or a start that enters VR.
## In that last one the work of a backend that has stopped since is offered all the same.
func _asks_at_start() -> bool:
	return DisplayServer.get_name() != "headless" and asks_with(CliArgs.from_cmdline(), ProjectFiles.has_changes_at_risk())


static func asks_with(args: Dictionary, at_risk: bool) -> bool:
	return not (args.has("capture") or args.has("xr_route") or (args.has("vr_resume") and not at_risk))


## Builds [TrackCorridor] for the first alignment Session knows about, once (T-121). A later
## `alignments_changed` naming a different first alignment replaces it; the same id is a no-op, since
## `Session.alignments_changed` can fire for reasons unrelated to the corridor (e.g. a rename).
func _on_alignments_changed() -> void:
	_refresh_design_views()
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


## The base point moved without a switch (T-166 B2: an own undo or redo of the import that set it). The corridor's tables are
## relative to the old base point, so it is built again from a fresh table; the terrain and the context fields relist on the same
## signal.
func _on_base_point_changed(_easting: float, _northing: float, _height: float) -> void:
	_corridor_alignment_id = ""
	if Session.alignments().is_empty():
		_corridor.clear()
	_on_alignments_changed()


func _build_track_corridor(alignment_id: String) -> void:
	var table := await Session.fetch_alignment_table(alignment_id)
	if table == null or not is_inside_tree():
		return
	await _corridor.build(alignment_id, table)
	if not is_inside_tree():
		return
	_corridor_table = table
	_camera_manager.bind_corridor(_corridor, table)
	refresh_diagnostics(_corridor, _shell)
	_corridor_built = true
	_check_scene_ready()


## Binds the playback to the run the user has chosen, or to the first run that can play (T-123, T-146 D). `import_coypu`'s `RunSummary`
## carries the `trainset_id` `handle_import_coypu` created for it, so no separate `trainset.create` call is needed. A runs change that leaves
## the bound run listed does not rebind, so the clock keeps its place. A run the playback refused is not tried again until its key changes.
func _on_runs_changed() -> void:
	var wanted := _wanted_run()
	if _run_plans != null and _run_plans.is_playing() and _run_choice.is_empty():
		wanted = {}  # a plan plays and no run was chosen since (T-295)
	if not wanted.is_empty():
		var run_id := _text_of(wanted, "run_id")
		var key := _run_key(wanted)
		if run_id != _requested_run_id and key != _refused_key:
			_requested_run_id = run_id
			var reason := await _wire_playback(wanted)
			_refused_key = key if not reason.is_empty() else ""
			if not reason.is_empty():
				_refuse_run(reason)
			elif not _scene_ready_emitted and _run_choice.is_empty() and _bound_run_is(run_id):
				_playback.show_whole_train()
			_playback_settled = true
			_check_scene_ready()
	await _name_trainsets()


## The run picker chose `run_id` (T-146 D): the playback is bound to it at 0, as the first run is. A choice is always tried, even a run
## refused before.
func _on_run_chosen(run_id: String) -> void:
	_run_choice = run_id
	_run_choice_project = Session.project_id()
	_refused_key = ""
	await _on_runs_changed()


## The run the playback should show (T-146 D): the chosen run while the project is the same and the run is still listed. Without a choice it is
## the first run that names an alignment and a trainset (T-146 D review F1), so a first run the app cannot play does not hide the others; only
## when no run can play is the first run taken, so the status bar still says why. A run that has gone drops the choice.
func _wanted_run() -> Dictionary:
	var runs := Session.runs()
	if runs.is_empty():
		return {}
	if _run_choice_project != Session.project_id():
		_run_choice = ""
	for summary: Dictionary in runs:
		if not _run_choice.is_empty() and _text_of(summary, "run_id") == _run_choice:
			return summary
	_run_choice = ""
	for summary: Dictionary in runs:
		if _playable(summary):
			return summary
	return runs[0]


## Whether a run names the alignment and the trainset the playback needs (T-146 D review F1). The picker lists a run that does not as disabled.
static func _playable(summary: Dictionary) -> bool:
	return not _text_of(summary, "alignment_id").is_empty() and not _text_of(summary, "trainset_id").is_empty()


## The identity of a run for the retry rule (T-146 D review F1): the project, the run's id, and the alignment and trainset it names. A refused
## run is tried again only when this key changes, so a runs change that leaves it as it was does not repeat the status line.
static func _run_key(summary: Dictionary) -> String:
	return "%s|%s|%s|%s" % [
		Session.project_id(),
		_text_of(summary, "run_id"),
		_text_of(summary, "alignment_id"),
		_text_of(summary, "trainset_id"),
	]


## A text field of a wire dictionary, or "" when it is absent or null (a `RunSummary`'s `alignment_id` and `trainset_id` may be null).
static func _text_of(dict: Dictionary, key: String) -> String:
	var value: Variant = dict.get(key)
	return String(value) if value is String else ""


## Fetches the trainset of each listed run, so the picker's tooltips can name them (T-146 D). `Session` keeps each one, and
## [signal EventBus.trainset_ready] refreshes the picker.
func _name_trainsets() -> void:
	var started := Session.project_id()
	for summary: Dictionary in Session.runs().duplicate():
		var trainset_id := _text_of(summary, "trainset_id")
		if trainset_id.is_empty() or Session.trainset(trainset_id) != null:
			continue
		await Session.fetch_trainset(trainset_id)
		if not is_inside_tree() or Session.project_id() != started:
			return


## A run's trainset is only wired after `Session.runs()` is populated, which happens before the corridor
## build finishes, so "the project has a run" is already known when the corridor completes.
func _check_scene_ready() -> void:
	if _scene_ready_emitted or not _corridor_built:
		return
	if not Session.runs().is_empty() and not _playback_settled:
		return
	_scene_ready_emitted = true
	scene_ready.emit()


## Fetches one run's tables and trainset, then binds the playback to it (T-123). The first run and every run the picker chooses come through
## here. Returns "" when the playback is bound, or when a later request took it meanwhile; otherwise the reason the run could not be bound.
func _wire_playback(run_summary: Dictionary) -> String:
	var alignment_id := _text_of(run_summary, "alignment_id")
	var run_id := _text_of(run_summary, "run_id")
	var trainset_id := _text_of(run_summary, "trainset_id")
	if alignment_id.is_empty() or run_id.is_empty() or trainset_id.is_empty():
		return tr("the run names no alignment or trainset")

	_backend_failure = ""
	var table := await Session.fetch_alignment_table(alignment_id)
	var run: RunTable = null
	if table != null:
		run = await Session.fetch_run_table(run_id)
	var trainset_dto: Variant = null
	if table != null and run != null:
		trainset_dto = await Session.fetch_trainset(trainset_id)
	if not is_inside_tree() or run_id != _requested_run_id:
		return ""
	if table == null or run == null or trainset_dto == null:
		return _backend_failure if not _backend_failure.is_empty() else tr("the run could not be read")
	_bind_run(table, run, trainset_dto as Dictionary)
	return ""


## A run the playback could not take (T-146 D): the playback keeps the run it has, the picker goes back to that run, and the status bar says
## why.
func _refuse_run(reason: String) -> void:
	_requested_run_id = _bound_run_id()
	if not _requested_run_id.is_empty():
		_run_choice = _requested_run_id
	_shell.refresh_run_picker()
	EventBus.status_message.emit(tr("The run could not be loaded: %s") % reason)


## The run the playback is bound to, or "" when none is (T-146 D).
func _bound_run_id() -> String:
	if _playback == null or not _playback.is_bound():
		return ""
	return _playback.run_table().run_id()


## Keeps the message of the last backend error, which is the reason a run's fetch gives when it fails (T-146 D).
func _on_backend_error(code: String, message: String) -> void:
	_backend_failure = message if not message.is_empty() else code


## The one place the playback is bound to a run (T-146 D): the trainset node of the run before is freed, and the controller takes the new
## run and trainset at 0 and paused. The rate and the loop of the run before carry over; a reload of the project starts them again.
func _bind_run(table: AlignmentTable, run: RunTable, trainset_dto: Dictionary) -> void:
	if _trainset_node != null:
		_trainset_node.queue_free()
	_trainset_node = TrainsetNode.build(trainset_dto)
	_world_node.add_child(_trainset_node)
	var timeline := TimelineState.new()
	if _timeline != null:
		timeline.set_rate(_timeline.rate())
		timeline.set_loop(_timeline.is_looping())
	_timeline = timeline
	_bind_playback(table, run, _trainset_node, null)
	_playback.pause()
	if _run_plans != null:
		_run_plans.leave()


## Binds the controller, the cameras, the shell and VR to the train of `node`; `plan` is the plan it belongs to, or null (T-295).
func _bind_playback(table: AlignmentTable, run: RunTable, node: TrainsetNode, plan: PlanPlayback) -> void:
	if _playback == null:
		_playback = PlaybackController.new()
		_world_node.add_child(_playback)
	_playback.set_plan(plan)
	_playback.bind(table, run, node, _timeline)
	_camera_manager.bind_subject(node, _playback)
	if _cab_ride != null:
		_cab_ride.bind(node, _playback, table)
	_shell.bind_playback(_playback)
	if _xr != null:
		_xr.bind_subject(node, _playback, table)
	if _livery != null:
		_livery.refresh()

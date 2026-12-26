extends GdUnitTestSuite
## Scenario 1 in the app (T-241 B, criterion 13): the project the recipe builds, opened in the client against the real backend and
## reviewed with the app's own parts. `tools/run_client_tests.py` builds it with `tools/write_scenario_1_sample.py` before Godot
## starts, only when the run selects this suite, and names the folder in `COYPU_TEST_SCENARIO_1`; without it the suite is skipped.
##
## - The presentation look (T-234): the sun is asked of the backend for the project's place and time, and the look poses the light
##   along it with the AgX tone mapper; the engineering look puts back the light's rest pose and every switch the look owns.
## - VR (T-237) on [MockXRInterface]: entering takes the VR look and the headset. The platforms are the generated objects whose rule
##   is of the platform kind, drawn swept ([SweptMeshes]); the viewer stands on the second track at the middle of its platform's range
##   and teleports with the right thumbstick onto that platform, landing on the arc's hit within 1 cm.
## - A markup (T-239) on the new bridge, picked through the scene's pick dispatcher ([method Main.pick_ray_in]) over the pointing
##   collision of the structures and the platforms: the topic's component is the new bridge, not the existing one.
## - The BCF export: the topic's viewpoint selects the bridge by an IFC GlobalId, the one the recipe's IFC export gave the bridge.
## - The VR route (T-240, contract 1): the scenario-1 route file, cut to a CI size, played on the project's own run: the segments in
##   order for their durations, the five teleports on their spots beside the track within 1 cm, and the log of every segment.
##
## `after()` shuts the backend down and drops the Session's caches (F189).

const _MAIN := preload("res://scene/main.gd")
const _VARIABLE := "COYPU_TEST_SCENARIO_1"
const _PROJECT := "scenario_1.coypub"
const _IFC := "scenario_1/exports/scenario_1.ifc"
## The names the recipe gives (the scenario's README): the second track, and the bridge on it beside the existing one.
const _NEW_TRACK := "Track 2"
const _NEW_BRIDGE := "New bridge"
const _READY_TIMEOUT_SEC := 60.0
const _OPEN_TIMEOUT_SEC := 300.0
const _WAIT_SEC := 60.0
const _SETTLE_FRAMES := 1800
const _DT := 1.0 / 90.0
const _HEAD := Vector3(0.05, 1.7, 0.1)
const _AIM_AT := Vector3(0.25, 1.3, -0.3)
const _SUN_BASIS_EULER := Vector3(-0.8, 0.5, 0.0)
const _LANDING_TOLERANCE_M := 0.01
## The markup's mark: on the new track's axis this far into the bridge, this far below the axis, seen from this far before the bridge.
const _INTO_BRIDGE_M := 25.0
const _BELOW_AXIS_M := 0.3
const _BEFORE_BRIDGE_M := 15.0
const _AUTHOR := "Scenario reviewer"
## The route (T-240) and its CI size: a short cab ride, the file's five teleports one a second and its turns, and a short table-top.
const _ROUTE := "res://addons/coypu_xr/route/vr_route_scenario1.json"
const _ROUTE_LOG_DIR := "user://t240_scenario_1_route"
const _ROUTE_CAB_S := 4.0
const _ROUTE_WALK_S := 9.0
const _ROUTE_TABLE_S := 5.0

var _ready_ok := false
var _folder := ""
var _track_id := ""
var _bridge := {}  # the new bridge's `structure.list` row
var _existing_id := ""
var _structures: Array = []
var _rule_kinds := {}  # rule sha256 -> kind
var _platform := {}  # the new track's platform generator: {generator, s_from, s_to, middle}
var _table: AlignmentTable
var _left: Image
var _right: Image

var _viewport: SubViewport
var _world: Node3D
var _environment: WorldEnvironment
var _light: DirectionalLight3D
var _sun: SunLight
var _cameras: CameraManager
var _session: XrSession
var _mock: MockXRInterface
var _meshes: ObjectMeshes
var _layer: ObjectLayer
var _swept: SweptMeshes
var _structure_meshes: StructureMeshes
var _review: ReviewSession
var _tool: XrMarkupTool


func before(do_skip := OS.get_environment("COYPU_TEST_SCENARIO_1").is_empty(),
		skip_reason := "COYPU_TEST_SCENARIO_1 is unset: run the suite through tools/run_client_tests.py, which builds scenario 1") -> void:
	var folder := OS.get_environment(_VARIABLE)
	if folder.is_empty() or not FileAccess.file_exists(folder.path_join(_PROJECT)):
		return
	_folder = folder
	Backend.start()
	if not await LiveMarkup.wait_ready(_READY_TIMEOUT_SEC):
		return
	if (await LiveMarkup.open_project(_folder.path_join(_PROJECT), _OPEN_TIMEOUT_SEC)).is_empty():
		return
	var project := await Backend.request("project.get", {})
	for item: Variant in project.result.get("alignments", []):
		if String(item.get("name", "")) == _NEW_TRACK and bool(item.get("design", false)):
			_track_id = String(item["alignment_id"])
	var listed := await Backend.request("structure.list", {})
	_structures = listed.result.get("structures", [])
	for row: Dictionary in _structures:
		if String(row.get("name", "")) == _NEW_BRIDGE:
			_bridge = row
		elif String(row.get("kind", "")) == "bridge":
			_existing_id = String(row["id"])
	var rules := await Backend.request("rule.list", {})
	for rule: Dictionary in rules.result.get("rules", []):
		_rule_kinds[String(rule.get("sha256", ""))] = String(rule.get("kind", ""))
	var objects := await Backend.request("object.list", {})
	_platform = _platform_range_of_new_track(objects.result.get("generators", []))
	if _track_id.is_empty() or _bridge.is_empty() or _existing_id.is_empty() or _platform.is_empty():
		push_warning("T-241 B: the project lacks %s, its platform or its two bridges" % _NEW_TRACK)
		return
	_table = await Session.fetch_alignment_table(_track_id)
	if _table == null:
		return
	_left = LiveMarkup.noise(1280, 720)
	_right = LiveMarkup.noise(1280, 720)
	_ready_ok = true


func after() -> void:
	SnapshotUpload.reset_seams()
	Backend.shutdown()
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.clear_base_point()
	Session.selection().clear()
	Session._drop_project_caches()


func before_test() -> void:
	if not _ready_ok:
		return
	Session.view().set_look(ViewState.ENGINEERING)
	var stop := _table.position64_at(float(_platform["middle"]))
	Origin.shift_to(stop[0], stop[1], stop[2])
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	_world = Node3D.new()
	_world.name = "World"
	_viewport.add_child(_world)
	Origin.bind_world(_world)
	_environment = WorldEnvironment.new()
	_environment.environment = Environment.new()
	_viewport.add_child(_environment)
	_light = DirectionalLight3D.new()
	_light.name = "DirectionalLight3D"
	_light.basis = Basis.from_euler(_SUN_BASIS_EULER)
	_viewport.add_child(_light)
	_sun = SunLight.new()
	add_child(_sun)
	_sun.setup(_light, Callable(Backend, "request"))
	EventBus.view_changed.connect(_on_look_changed)
	_on_look_changed()
	_cameras = CameraManager.new()
	_world.add_child(_cameras)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, _world, UserSettings.new())
	_session.set_args_seam(PackedStringArray())
	_session.set_pick_ray(_pick)
	_session.pointing().add_source("structure", _structure_sources)
	_session.pointing().add_source("platform", _platform_sources)
	_mock = MockXRInterface.register(true)
	_mock.set_head(Transform3D(Basis(), _HEAD))
	var orbit := _cameras.get_node("OrbitCamera") as OrbitCamera
	orbit.set_view(0.4, deg_to_rad(-20.0), 120.0)
	orbit.hold_at(stop)
	orbit.update(1000.0)
	_meshes = ObjectMeshes.new(Callable(Backend, "request"))
	_layer = ObjectLayer.new()
	_world.add_child(_layer)
	_layer.setup(Callable(Backend, "request"), _meshes)
	_swept = SweptMeshes.new()
	_world.add_child(_swept)
	_swept.setup(Callable(Backend, "request"), _layer, _meshes, func(sha: String) -> String: return String(_rule_kinds.get(sha, "")))
	_structure_meshes = StructureMeshes.new()
	_world.add_child(_structure_meshes)
	_structure_meshes.set_request(Callable(Backend, "request"))
	_review = ReviewSession.new()
	add_child(_review)
	_review.set_author(_AUTHOR)
	var snapshot := EyeSnapshot.new()
	snapshot.use_seams(func(layer: int) -> Image: return _left if layer == 0 else _right, func() -> Image: return null)
	_tool = XrMarkupTool.new()
	_world.add_child(_tool)
	_tool.setup(_session.rig(), snapshot, func() -> ReviewSession: return _review, _entity)


func after_test() -> void:
	if not _ready_ok:
		return
	if is_instance_valid(_session) and _session.is_in_vr():
		_session.leave()
	Session.view().set_look(ViewState.ENGINEERING)
	if EventBus.view_changed.is_connected(_on_look_changed):
		EventBus.view_changed.disconnect(_on_look_changed)
	for node: Node in [_session, _viewport, _review, _sun]:
		if is_instance_valid(node):
			node.free()
	_layer = null
	_swept = null
	_structure_meshes = null
	Origin.bind_world(null)
	MockXRInterface.unregister()
	Origin.shift_to(0.0, 0.0, 0.0)
	await LiveMarkup.clear_topics()


func _ready_or_fail() -> bool:
	assert_str(_folder).append_failure_message("%s names no built scenario 1: run the suite through tools/run_client_tests.py"
		% _VARIABLE).is_not_empty()
	assert_bool(_ready_ok).append_failure_message("scenario 1 was not opened with %s, its platform and its two bridges" % _NEW_TRACK) \
			.is_true()
	return _ready_ok


func _rig() -> XrRig:
	return _session.rig()


## What main does on a look change (T-234): the look on the 3D view's environment and light, then the sun's pose for it.
func _on_look_changed() -> void:
	var look := Session.view().look()
	ViewLook.apply(look, _environment, _light, _viewport)
	_sun.pose(look)


## The pick seam: the scene's own dispatcher over the pointing collision and the placed objects.
func _pick(origin: Vector3, direction: Vector3) -> Dictionary:
	return _MAIN.pick_ray_in(origin, direction, _session.pointing(), _layer, null, null)


## The pointing collision's sources, as main registers them: each structure's mesh, and each platform's swept mesh.
func _structure_sources() -> Array:
	var out: Array = []
	for id: String in _structure_meshes.structure_ids():
		out.append({"node": _structure_meshes.instance_of(id), "entity_id": id})
	return out


func _platform_sources() -> Array:
	var out: Array = []
	for id: Variant in _swept.object_ids():
		out.append({"node": _swept.node_of(String(id)), "entity_id": String(id)})
	return out


## What a markup names an entity by: a placed object's name and station, a structure's name.
func _entity(entity_id: String) -> Dictionary:
	var entry := _layer.object(entity_id) if _layer != null else {}
	if not entry.is_empty():
		var placement: Variant = entry.get("placement")
		var station: Variant = (placement as Dictionary).get("s") if placement is Dictionary else null
		return {"name": String(entry.get("name", "")), "station": station}
	for row: Dictionary in _structures:
		if String(row.get("id", "")) == entity_id:
			return {"name": String(row.get("name", "")), "station": null}
	return {}


## The platform generator on the new track, among the `generators` of `object.list`: a rule generator whose rule is of the platform kind
## and whose track range lies on the new track. `{generator, s_from, s_to, middle}`, or empty.
func _platform_range_of_new_track(generators: Array) -> Dictionary:
	for generator: Dictionary in generators:
		if not SystemsText.is_rule_generator(generator):
			continue
		if String(_rule_kinds.get(SystemsText.rule_sha(generator), "")) != SystemsText.PLATFORM:
			continue
		var inputs: Dictionary = (generator["spec"] as Dictionary).get("inputs", {})
		for track: Dictionary in inputs.get("tracks", []):
			if String(track.get("design", "")) == _track_id:
				var s_from := float(track["s_from"])
				var s_to := float(track["s_to"])
				return {"generator": String(generator["id"]), "s_from": s_from, "s_to": s_to, "middle": 0.5 * (s_from + s_to)}
	return {}


## Coroutine. Reads the placed objects and draws the platforms swept, then the structures' meshes.
func _draw_scene() -> void:
	await _layer.refresh()
	var elapsed := 0.0
	while (_swept.is_refreshing() or _swept.object_ids().is_empty()) and elapsed < _WAIT_SEC:
		await get_tree().process_frame
		elapsed += maxf(get_process_delta_time(), 0.001)
	await _structure_meshes.show_structures(_structures)


## Places the viewer on the new track's axis at `station`, facing along increasing stations, as a station jump faces.
func _stand_on_track(station: float) -> void:
	var here := _table.position64_at(station)
	var ahead := _table.position64_at(station + 1.0)
	var behind := _table.position64_at(station - 1.0)
	var forward := Vector3(ahead[0] - behind[0], 0.0, ahead[2] - behind[2]).normalized()
	Origin.shift_to(here[0], here[1], here[2])
	_rig().place_at(here, atan2(-forward.x, -forward.z))


## Coroutine. Runs the pointing collision's upkeep until it has settled and `ready` holds, at most [constant _SETTLE_FRAMES] frames.
func _settle_pointing(ready: Callable) -> bool:
	for frame in _SETTLE_FRAMES:
		_session.pointing().step(_rig().head_render())
		await get_tree().process_frame
		if frame >= 30 and _session.pointing().settled() and bool(ready.call()):
			return true
	return false


## The right hand's aim (tracking space) whose teleport arc lands validly on one of `targets`, searched over turns and pitches of the
## hand, with that hit: `{aim, hit}`, or empty.
func _aim_onto(targets: Array) -> Dictionary:
	var turns := [90, 75, 105, 60, 120, 45, 135, -90, -75, -105, -60, -120, 30, 150, -30, -150, 0, 180]
	for turn_deg: int in turns:
		for pitch_deg in range(-30, 50, 5):
			var aim := Transform3D(Basis(Vector3.UP, deg_to_rad(turn_deg)) * Basis(Vector3.RIGHT, deg_to_rad(pitch_deg)), _AIM_AT)
			var world := _rig().tracking_to_world() * aim
			var arc := TeleportArc.trace(world.origin, -world.basis.z, _rig().cast_callable())
			if bool(arc["valid"]) and targets.has(String((arc["hit"] as Dictionary).get("entity_id", ""))):
				return {"aim": aim, "hit": arc["hit"]}
	return {}


## The `.bcfv` selections of the BCF file at `path`: each viewpoint's selected IFC GlobalIds.
static func _bcf_selections(path: String) -> Array:
	var out: Array = []
	var reader := ZIPReader.new()
	if reader.open(path) != OK:
		return out
	for member: String in reader.get_files():
		if not member.ends_with(".bcfv"):
			continue
		var parser := XMLParser.new()
		parser.open_buffer(reader.read_file(member))
		var guids := PackedStringArray()
		var in_selection := false
		while parser.read() == OK:
			match parser.get_node_type():
				XMLParser.NODE_ELEMENT:
					if parser.get_node_name() == "Selection":
						in_selection = not parser.is_empty()
					elif in_selection and parser.get_node_name() == "Component":
						guids.append(parser.get_named_attribute_value_safe("IfcGuid"))
				XMLParser.NODE_ELEMENT_END:
					if parser.get_node_name() == "Selection":
						in_selection = false
		out.append(guids)
	reader.close()
	return out


## The GlobalId the IFC file at `path` gives the `IfcBridge` named `bridge_name`, or "".
static func _ifc_bridge_global_id(path: String, bridge_name: String) -> String:
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		return ""
	var marker := "IFCBRIDGE('"
	while not file.eof_reached():
		var line := file.get_line()
		var at := line.find(marker)
		if at >= 0 and line.contains(",'%s'," % bridge_name):
			return line.substr(at + marker.length(), 22)
	return ""


# --- the presentation look -------------------------------------------------------------------------------------------

## The presentation look poses the light along the backend's sun for the project and tone-maps with AgX; the engineering look puts
## the rest pose and every switch it owns back.
func test_a_the_presentation_look_and_back() -> void:
	if not _ready_or_fail():
		return
	assert_bool(await _sun.refresh()).append_failure_message("the backend did not answer scene.sun").is_true()
	var answer := _sun.answer()
	assert_bool(bool(answer.get("below_horizon", true))).append_failure_message("the project's sun is below the horizon").is_false()
	var rest := _light.transform
	var engineering := ViewLook.snapshot(_environment, _light, _viewport)
	Session.view().set_look(ViewState.PRESENTATION)
	var posed := SunLight.pose_of(answer["direction"])
	assert_vector(-_light.global_basis.z).is_equal_approx(-posed.basis.z, Vector3.ONE * 1e-5)
	assert_bool(_light.transform.is_equal_approx(rest)).is_false()
	var presentation := ViewLook.snapshot(_environment, _light, _viewport)
	assert_int(int(presentation["tonemap_mode"])).is_equal(Environment.TONE_MAPPER_AGX)
	assert_object(presentation["sky"]).is_not_null()
	print("T-241 B: the presentation sun stands %.2f° high, the light along %s" % [float(answer.get("elevation_deg", 0.0)),
		-_light.global_basis.z])
	Session.view().set_look(ViewState.ENGINEERING)
	assert_bool(_light.transform.is_equal_approx(rest)).append_failure_message("the light kept the sun's pose").is_true()
	var back := ViewLook.snapshot(_environment, _light, _viewport)
	for key: String in ViewLook.owned_keys():
		assert_that(back[key]).append_failure_message("the look's %s was not restored" % key).is_equal(engineering[key])


# --- VR: a teleport onto a platform of the new station ----------------------------------------------------------------

## In VR, on the new track's axis at its platform's middle, the right thumbstick's arc lands on that platform: one teleport, the head's
## floor point on the arc's hit.
func test_b_vr_teleports_onto_a_platform_of_the_new_station() -> void:
	if not _ready_or_fail():
		return
	await _draw_scene()
	var platform := _platform
	var platform_ids: Array = []
	for id: Variant in _swept.object_ids():
		if String(_layer.object(String(id)).get("generator", "")) == String(platform["generator"]):
			platform_ids.append(String(id))
	assert_array(platform_ids).append_failure_message("the platform on %s is not drawn swept" % _NEW_TRACK).is_not_empty()
	assert_bool(_session.enter()).append_failure_message("VR did not start on the simulated headset").is_true()
	assert_str(String(Session.view().look())).is_equal(String(ViewState.VR))
	assert_bool(_viewport.use_xr).is_true()
	_rig().active = false
	assert_bool(_rig().set_mode(XrRig.Mode.WALK)).is_true()
	_mock.set_head(Transform3D(Basis(), _HEAD))
	_stand_on_track(float(platform["middle"]))
	assert_bool(await _settle_pointing(func() -> bool: return _session.pointing().built_count() > 0)).append_failure_message(
		"the platform became no pointing body").is_true()
	var found := _aim_onto(platform_ids)
	assert_dict(found).append_failure_message("no arc from the track lands on the platform").is_not_empty()
	if found.is_empty():
		return
	var aim: Transform3D = found["aim"]
	var truth := Origin.render_to_base((found["hit"] as Dictionary)["position"])
	var teleports := _rig().walk().teleport_count()
	_mock.set_hand(XrInput.RIGHT, aim, aim)
	# The walk has just begun: the stick is first seen at rest, then pushed.
	for frame in 40:
		_mock.set_axis(XrInput.RIGHT, XrInput.STICK, Vector2(0.0, 1.0 if frame > 0 and frame < 30 else 0.0))
		_rig().advance(_DT)
		await get_tree().process_frame
	assert_int(_rig().walk().teleport_count()).append_failure_message("the thumbstick made no teleport").is_equal(teleports + 1)
	var head := _rig().head_position64()
	var floor_point := PackedFloat64Array([head[0], _rig().anchor()[1], head[2]])
	var miss := LiveMarkup.distance(floor_point, truth)
	print("T-241 B: landed on the platform %s at %.3f m above the track, %.6f m from the arc's hit" % [String(platform_ids[0]).left(8),
		truth[1] - _table.position64_at(float(platform["middle"]))[1], miss])
	assert_float(miss).is_less(_LANDING_TOLERANCE_M)
	_mock.set_axis(XrInput.RIGHT, XrInput.STICK, Vector2.ZERO)


# --- the markup on the new bridge and its BCF -------------------------------------------------------------------------

## A markup on the new bridge names the new bridge, not the existing one; exported to BCF, its viewpoint selects the bridge by the
## GlobalId the recipe's IFC export gave it.
func test_c_a_markup_on_the_new_bridge_carries_its_ifc_global_id_to_bcf() -> void:
	if not _ready_or_fail():
		return
	await _draw_scene()
	assert_bool(_session.enter()).is_true()
	_rig().active = false
	_mock.set_head(Transform3D(Basis(), _HEAD))
	var bridge_id := String(_bridge["id"])
	assert_str(String(_bridge["alignment_id"])).append_failure_message("the new bridge is not on %s" % _NEW_TRACK).is_equal(_track_id)
	_stand_on_track(float(_bridge["s_from"]) - _BEFORE_BRIDGE_M)
	var mark := _table.position64_at(float(_bridge["s_from"]) + _INTO_BRIDGE_M)
	mark[1] -= _BELOW_AXIS_M
	var aim := LiveMarkup.aim_pose(_rig(), mark, _AIM_AT)
	var hand := _rig().tracking_to_world() * aim
	assert_bool(await _settle_pointing(func() -> bool: return not _pick(hand.origin, -hand.basis.z).is_empty())).append_failure_message(
		"the ray at the bridge met nothing").is_true()
	LiveMarkup.mark(_rig(), _mock, _tool, mark, _AIM_AT, _DT, XrMarkupTool.ISSUE, "markup.check_clearance")
	assert_int(_tool.state()).append_failure_message("the trigger made no markup").is_equal(XrMarkupTool.State.PENDING)
	var pending := _tool.pending()
	assert_str(String(pending["entity_id"])).append_failure_message("the ray met %s, not the new bridge" % pending["kind"]) \
			.is_equal(bridge_id)
	assert_str(String(pending["entity_id"])).is_not_equal(_existing_id)
	var topic_id := await LiveMarkup.save(_rig(), _tool)
	assert_str(topic_id).append_failure_message("the markup was not saved: %s" % _tool.error_text()).is_not_empty()
	var topic := (await Backend.request("review.get", {"id": topic_id})).result
	assert_array(topic.get("components", [])).contains_exactly([bridge_id])
	assert_str(String(topic.get("title", ""))).contains(_NEW_BRIDGE)
	var path := ProjectSettings.globalize_path("user://").path_join("t241b_markup_%d.bcf" % Time.get_ticks_usec())
	var exported := await _review.export_bcf(path, null, false, true)
	assert_str(exported.type).append_failure_message(str(exported.error)).is_equal("res")
	var selections := _bcf_selections(path)
	DirAccess.remove_absolute(path)
	assert_int(selections.size()).append_failure_message("the BCF holds no single viewpoint").is_equal(1)
	var in_ifc := _ifc_bridge_global_id(_folder.path_join(_IFC), _NEW_BRIDGE)
	assert_str(in_ifc).append_failure_message("the IFC export names no IfcBridge '%s'" % _NEW_BRIDGE).has_length(22)
	if selections.size() == 1:
		print("T-241 B: the BCF topic's component %s, the IFC export's IfcBridge '%s' %s" % [str(selections[0]), _NEW_BRIDGE, in_ifc])
		assert_array(Array(selections[0])).contains_exactly([in_ifc])


# --- the VR route (T-240) --------------------------------------------------------------------------------------------

## The scenario-1 route file at a CI size, played frame by frame on the project's run of the existing track: the cab from the file's start
## time, the walk with the file's five stations and offsets, the file's full turn in snap turns, and the table-top with its sweep and
## presets. Each teleport's floor point is on its spot beside the track within 1 cm, the farthest about 14 km from the base point.
func test_d_the_vr_route_plays_on_the_projects_run() -> void:
	if not _ready_or_fail():
		return
	assert_bool(await Session.fetch_runs()).is_true()
	var summary := {}
	for run: Dictionary in Session.runs():
		if String(run.get("alignment_id", "")) != _track_id:
			summary = run
			break
	assert_dict(summary).append_failure_message("scenario 1 has no run on the existing track").is_not_empty()
	if summary.is_empty():
		return
	var table := await Session.fetch_alignment_table(String(summary["alignment_id"]))
	var run := await Session.fetch_run_table(String(summary["run_id"]))
	var dto: Variant = await Session.fetch_trainset(String(summary["trainset_id"]))
	assert_bool(table != null and run != null and dto != null).is_true()
	if table == null or run == null or dto == null:
		return
	var trainset := TrainsetNode.build(dto as Dictionary)
	_world.add_child(trainset)
	var playback := PlaybackController.new()
	_world.add_child(playback)
	playback.bind(table, run, trainset, TimelineState.new())
	_session.bind_subject(trainset, playback, table)
	var route: XrRoute = auto_free(XrRoute.new())
	add_child(route)
	route.setup(_session, playback)
	route.set_manual(true)
	route.set_log_dir(_ROUTE_LOG_DIR)
	var loaded := XrRoute.load_file(_ROUTE)
	assert_array(Array(loaded["errors"])).is_empty()
	var planned := _ci_route(loaded["route"])
	var kinds: Array[String] = []
	route.segment_started.connect(func(_index: int, kind: String) -> void: kinds.append(kind))
	Origin.auto_shift = true
	_rig().active = false
	assert_bool(route.play(planned)).is_true()
	var limit := int((_ROUTE_CAB_S + _ROUTE_WALK_S + _ROUTE_TABLE_S + 1.0) / _DT)
	var step := 0
	while route.is_playing() and step < limit:
		route.advance(_DT)
		_rig().advance(_DT)
		await get_tree().process_frame
		step += 1
	Origin.auto_shift = false
	assert_bool(route.is_playing()).override_failure_message("the route did not end within its planned time").is_false()
	assert_array(kinds).is_equal(XrRoute.KINDS)
	var written := route.last_log()
	assert_bool(FileAccess.file_exists(String(written.get("path", "")))).is_true()
	var segments: Array = written["segments"]
	assert_int(segments.size()).is_equal(3)
	for segment: Dictionary in segments:
		assert_float(float(segment["played_s"]) - float(segment["duration_s"])).is_between(-1e-6, _DT + 1e-6)
		assert_bool(segment.has("series")).is_true()
	var teleports: Array = []
	for event: Dictionary in segments[1]["events"]:
		if String(event.get("event", "")) == "teleport":
			teleports.append(event)
	assert_int(teleports.size()).is_equal(5)
	var farthest := 0.0
	for event: Dictionary in teleports:
		var spot := _beside(table, float(event["station_m"]), float(event["offset_m"]))
		var landed: Array = event["floor_point"]
		var plan_miss := Vector2(float(landed[0]) - spot[0], float(landed[2]) - spot[2]).length()
		assert_float(plan_miss).append_failure_message("the teleport at %.0f m missed its spot" % float(event["station_m"])) \
				.is_less(_LANDING_TOLERANCE_M)
		assert_float(float(event["error_m"])).is_less(_LANDING_TOLERANCE_M)
		farthest = maxf(farthest, Vector2(spot[0], spot[2]).length())
	print("T-240: the route's farthest teleport is %.0f m from the base point" % farthest)
	assert_float(farthest).is_greater(13000.0)
	_remove_route_logs()


## The route file cut to the CI size: the segments' kinds, start time, rate, stations, offsets, turns, sweep and presets are the file's,
## brought forward in time.
func _ci_route(source: Dictionary) -> Dictionary:
	var route := source.duplicate(true)
	route["warmup_s"] = 0.0
	var segments: Array = route["segments"]
	segments[0]["duration_s"] = _ROUTE_CAB_S
	var walk: Dictionary = segments[1]
	walk["duration_s"] = _ROUTE_WALK_S
	var teleports: Array = walk["teleports"]
	for index in teleports.size():
		teleports[index]["at_s"] = 0.5 + index
	walk["snap_turns"]["at_s"] = 5.6
	walk["snap_turns"]["every_s"] = 0.25
	var table: Dictionary = segments[2]
	table["duration_s"] = _ROUTE_TABLE_S
	table["yaw_sweep"] = {"from_s": 0.5, "to_s": 2.5, "deg": float(table["yaw_sweep"]["deg"])}
	var presets: Array = table["presets"]
	for index in presets.size():
		presets[index]["at_s"] = 3.0 + index
	return route


## The base-relative point `offset_m` to the right of `table`'s axis at `station_m`, in plan: the spot the test expects a teleport on.
static func _beside(table: AlignmentTable, station_m: float, offset_m: float) -> PackedFloat64Array:
	var centre := table.position64_at(station_m)
	var ahead := table.position64_at(station_m + 0.5)
	var behind := table.position64_at(station_m - 0.5)
	var along := Vector2(ahead[0] - behind[0], ahead[2] - behind[2]).normalized()
	return PackedFloat64Array([centre[0] - along.y * offset_m, centre[1], centre[2] + along.x * offset_m])


func _remove_route_logs() -> void:
	var dir := DirAccess.open(_ROUTE_LOG_DIR)
	if dir == null:
		return
	for name in dir.get_files():
		dir.remove(name)
	DirAccess.remove_absolute(ProjectSettings.globalize_path(_ROUTE_LOG_DIR))

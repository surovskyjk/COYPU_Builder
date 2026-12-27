extends GdUnitTestSuite
## One active tool (T-199 item 18, acceptance criterion 9): starting a tool ends the one that is active, as Esc would. Measure and
## Library placement are the named pair; the tools of two editors are never active together. The table test covers every ordered
## pair of the seven tools a unit test can start: Measure, Library placement, Structures, Junctions, Systems, the PI and the VPI drag.

const SHA := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
const TURNOUT_SHA := "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210"
const TURNOUT := {"name": "heavy_rail_turnout_r300_1in9", "kind": "turnout", "mode": "heavy_rail", "sha256": TURNOUT_SHA,
	"radius_m": 300.0, "crossing_ratio": 9.0, "a_m": 16.6, "b_m": 16.6}
const _TOOLS := ["measure", "library", "structures", "junctions", "systems", "pi", "vpi"]
const _DESIGN := "design-1"
const _E0 := -733132.4882
const _N0 := -1024721.526
const _STRUCTURE_TABLE := "structure-track"
const _FAMILY := "bridge_beam_spans_max30"


func _library(world: SubViewport) -> LibraryEditor:
	var library: LibraryEditor = auto_free(LibraryEditor.new())
	add_child(library)
	library.setup(null, world, null)
	var catalogue: LibraryCatalogue = library.get("_catalogue")
	catalogue.set_entries([{
		"name": "catenary_mast_assembly", "kind": "structure_part", "sha256": SHA, "licence": "CC0-1.0",
		"attribution": "", "modes": ["heavy_rail"], "description": "A mast.", "mesh_keys": ["k1"],
		"instance_transforms": [[1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]],
	}])
	library.choose(SHA)
	return library


func _measure(world: SubViewport) -> MeasureEditor:
	var measure: MeasureEditor = auto_free(MeasureEditor.new())
	add_child(measure)
	measure.setup(null, world, null)
	measure.set_request_override(Callable(self, "_fake"))
	return measure


func _junctions(world: SubViewport) -> JunctionEditor:
	var junctions: JunctionEditor = auto_free(JunctionEditor.new())
	add_child(junctions)
	junctions.setup(null, world, null)
	junctions.set_request_override(Callable(self, "_fake"))
	var picker: FamilyPicker = junctions.get("_picker")
	picker.set_families([TURNOUT], "heavy_rail")
	assert_bool(picker.choose(TURNOUT_SHA)).is_true()
	return junctions


func _fake(_method: String, _params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	return IpcEnvelope.new()


func _active_count(measure: MeasureEditor, library: LibraryEditor) -> int:
	return int(measure.is_active()) + int(library.active_tool() != &"")


func test_measure_started_beside_library_placement_leaves_exactly_one_active() -> void:
	var world: SubViewport = auto_free(SubViewport.new())
	add_child(world)
	var library := _library(world)
	var measure := _measure(world)
	assert_bool(library.start_tool(LibraryEditor.PLACE)).is_true()
	assert_int(_active_count(measure, library)).is_equal(1)
	measure.start(MeasureText.DISTANCE)
	assert_bool(measure.is_active()).is_true()
	assert_bool(library.active_tool() == &"").is_true()
	assert_int(_active_count(measure, library)).is_equal(1)


## The gizmo's drag needs no tool of the library's, and ends like the rest: the table of VR (T-325) lets nobody finish it.
func test_a_gizmo_drag_ends_when_another_tool_starts() -> void:
	var world: SubViewport = auto_free(SubViewport.new())
	add_child(world)
	var gizmo := _library(world).gizmo()
	var ended: Array = []
	gizmo.drag_ended.connect(func(handle: StringName, envelope: IpcEnvelope) -> void: ended.append([handle, envelope]))
	gizmo.set("_dragging", ObjectGizmo.MOVE)
	EventBus.tool_started.emit(self)
	assert_bool(gizmo.is_dragging()).is_false()
	assert_array(ended).is_equal([[ObjectGizmo.MOVE, null]])


func test_library_placement_started_beside_measure_leaves_exactly_one_active() -> void:
	var world: SubViewport = auto_free(SubViewport.new())
	add_child(world)
	var library := _library(world)
	var measure := _measure(world)
	measure.start(MeasureText.DISTANCE)
	assert_bool(library.start_tool(LibraryEditor.PLACE)).is_true()
	assert_bool(measure.is_active()).is_false()
	assert_bool(library.active_tool() == LibraryEditor.PLACE).is_true()
	assert_int(_active_count(measure, library)).is_equal(1)


func test_junctions_started_beside_measure_leave_exactly_one_active() -> void:
	var world: SubViewport = auto_free(SubViewport.new())
	add_child(world)
	var library := _library(world)
	var measure := _measure(world)
	var junctions := _junctions(world)
	measure.start(MeasureText.DISTANCE)
	assert_bool(measure.is_active()).is_true()
	assert_bool(await junctions.start_tool(JunctionTool.TOOL_TURNOUT)).is_true()
	assert_bool(junctions.tool().is_active()).is_true()
	assert_bool(measure.is_active()).append_failure_message("Measure stayed active beside a junction").is_false()
	assert_bool(library.active_tool() == &"").is_true()
	assert_int(int(measure.is_active()) + int(library.active_tool() != &"") + int(junctions.tool().is_active())).is_equal(1)


## Every ordered pair (a, b) of the tools a unit test can start: a, then b, leaves exactly one tool active, b, and a is ended as Esc
## would end it, its ghost and card gone. Each pair is built afresh and freed after it.
func test_starting_any_tool_while_another_is_active_leaves_exactly_one_active_for_every_pair() -> void:
	var saved: Variant = Session.get("_alignment_tables")
	Session.set("_alignment_tables", {_STRUCTURE_TABLE: {"spacing_m": StructureEditor.TABLE_SPACING_M, "table": _structure_table()}})
	var failures := PackedStringArray()
	var pairs := 0
	for first: String in _TOOLS:
		for second: String in _TOOLS:
			if first == second:
				continue
			pairs += 1
			var problem := await _start_pair(first, second)
			if not problem.is_empty():
				failures.append("%s then %s: %s" % [first, second, problem])
	Session.set("_alignment_tables", saved)
	assert_int(pairs).is_equal(_TOOLS.size() * (_TOOLS.size() - 1))
	assert_str("\n".join(failures)).append_failure_message("%d of %d pairs failed" % [failures.size(), pairs]).is_empty()


func _start_pair(first: String, second: String) -> String:
	var a := await _fixture(first)
	var b := await _fixture(second)
	var problem := ""
	if not await _start(a):
		problem = "%s did not start" % first
	elif not await _start(b):
		problem = "%s did not start" % second
	elif not _active(b) or _active(a):
		problem = "active after the second start: %s %s, %s %s" % [first, _active(a), second, _active(b)]
	elif not _ended_cleanly(a):
		problem = "%s kept its ghost or card" % first
	_release(a)
	_release(b)
	return problem


## A tool editor built on its own world, the nodes it owns in `nodes` (the world last), with its tool under `tool`.
func _fixture(kind: String) -> Dictionary:
	var world := SubViewport.new()
	add_child(world)
	var fixture := {"kind": kind, "nodes": []}
	var nodes: Array = fixture["nodes"]
	match kind:
		"measure":
			fixture["tool"] = _measure(world)
		"library":
			fixture["tool"] = _library(world)
		"structures":
			var structures: StructureEditor = StructureEditor.new()
			add_child(structures)
			structures.setup(null, world, null)
			structures.set_request_override(Callable(self, "_fake"))
			fixture["tool"] = structures
		"junctions":
			fixture["tool"] = _junctions(world)
		"systems":
			var library := _library(world)
			var systems: SystemsEditor = SystemsEditor.new()
			add_child(systems)
			systems.setup(null, world, null, library)
			systems.set_request_override(Callable(self, "_fake"))
			fixture["tool"] = systems
			fixture["library"] = library
		"pi":
			fixture["tool"] = await _alignment_editor(world, nodes)
		"vpi":
			fixture["tool"] = await _profile_layer(nodes)
	if kind != "pi" and kind != "vpi":
		nodes.append(fixture["tool"])
	if fixture.has("library"):
		nodes.append(fixture["library"])
	nodes.append(world)
	return fixture


## The alignment editor in edit mode on the three-PI design of `_pi_fake`, its camera above PI 1, as the PI drag tests place it.
func _alignment_editor(world: SubViewport, nodes: Array) -> AlignmentEditor:
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.position = Vector3(50.0, 400.0, 0.0)
	camera.look_at(Vector3(50.0, 0.0, 0.0), Vector3(0.0, 0.0, -1.0))
	camera.current = true
	var main := _Main.new()
	main.cameras.camera = camera
	add_child(main)
	var editor := AlignmentEditor.new()
	add_child(editor)
	editor.setup(main, world, null)
	editor.set_request_override(Callable(self, "_pi_fake"))
	assert_bool(await editor.enter(_DESIGN)).is_true()
	await get_tree().process_frame
	nodes.append_array([main, editor])
	return editor


## The profile panel in edit mode on the design of `_profile`, its window on VPI 2, as the VPI drag tests show it.
func _profile_layer(nodes: Array) -> VpiHandles:
	var panel := ProfilePanel.new()
	panel.custom_minimum_size = Vector2(1200.0, 430.0)
	add_child(panel)
	panel.size = Vector2(1200.0, 430.0)
	panel.set_settings_path("user://test_one_active_tool_bands.cfg")
	panel.set_request_override(Callable(self, "_vpi_fake"))
	panel.show_profile(_profile(), _DESIGN)
	panel.set_window_index(2)
	await panel.enter_design(_DESIGN)
	panel.show_profile(_profile(), _DESIGN)
	await _frames(2)
	nodes.append(panel)
	return panel.editor()


func _release(fixture: Dictionary) -> void:
	for node: Node in fixture["nodes"]:
		if node.get_parent() != null:
			node.get_parent().remove_child(node)
		node.free()


## Starts the fixture's tool as its UI does. True when it started.
func _start(fixture: Dictionary) -> bool:
	match String(fixture["kind"]):
		"measure":
			(fixture["tool"] as MeasureEditor).start(MeasureText.DISTANCE)
			return true
		"library":
			return (fixture["tool"] as LibraryEditor).start_tool(LibraryEditor.PLACE)
		"structures":
			return await (fixture["tool"] as StructureEditor).start(_FAMILY, _STRUCTURE_TABLE)
		"junctions":
			return await (fixture["tool"] as JunctionEditor).start_tool(JunctionTool.TOOL_TURNOUT)
		"systems":
			(fixture["tool"] as SystemsEditor).start_pick()
			return true
		"pi":
			var editor: AlignmentEditor = fixture["tool"]
			editor._on_handle_pressed(1, editor.handles().screen_position(1), false, false)
			return editor.tool().is_active()
		"vpi":
			var layer: VpiHandles = fixture["tool"]
			return layer.press(layer.handle_position(1), false, false)
	return false


func _active(fixture: Dictionary) -> bool:
	match String(fixture["kind"]):
		"measure":
			return (fixture["tool"] as MeasureEditor).is_active()
		"library":
			return (fixture["tool"] as LibraryEditor).active_tool() != &""
		"structures":
			return (fixture["tool"] as StructureEditor).tool().is_active()
		"junctions":
			return (fixture["tool"] as JunctionEditor).tool().is_active()
		"systems":
			return (fixture["tool"] as SystemsEditor).pick_stage() != SystemsEditor.Pick.NONE
		"pi":
			return (fixture["tool"] as AlignmentEditor).tool().is_active()
		"vpi":
			var vpi_tool: VpiDragTool = (fixture["tool"] as VpiHandles).get("_tool")
			return vpi_tool.is_active()
	return false


## Esc's end: the tool is idle, and the ghost and the card it showed are hidden.
func _ended_cleanly(fixture: Dictionary) -> bool:
	match String(fixture["kind"]):
		"measure":
			var measure: MeasureEditor = fixture["tool"]
			return not measure.card().visible and measure.ghost().drawn_points().is_empty()
		"library":
			var library: LibraryEditor = fixture["tool"]
			return not library.card().visible and not library.ghost().visible
		"structures":
			var structures: StructureEditor = fixture["tool"]
			return not structures.tool().ghost().visible
		"junctions":
			var junctions: JunctionEditor = fixture["tool"]
			return not junctions.card().visible and not junctions.ghost().visible
		"systems":
			var systems: SystemsEditor = fixture["tool"]
			return not systems.dialog().visible and not systems.ghost().is_active()
		"pi":
			var editor: AlignmentEditor = fixture["tool"]
			return not editor.ghost().visible and not editor.card().visible
		"vpi":
			var layer: VpiHandles = fixture["tool"]
			return layer.ghost().is_empty()
	return false


func _structure_table() -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	for i in 601:
		stations.append(1000.0 + float(i))
		positions.append(Vector3(float(i), 0.0, 0.0))
	return AlignmentTable.from_envelope(_reply({"alignment_id": _STRUCTURE_TABLE, "row_count": 601, "station_start": 1000.0,
		"station_end": 1600.0}, {"station": stations, "position": positions}))


func _pi_fake(method: String, params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	match method:
		"design.get":
			return _reply({
				"design_id": _DESIGN, "revision": 1, "status": "existing", "keep_chainage_default": true,
				"pis": [
					{"e": _E0, "n": _N0, "radius": null, "entry": null, "exit": null, "locks": []},
					{"e": _E0 + 50.0, "n": _N0, "radius": 400.0, "entry": null, "exit": null, "locks": []},
					{"e": _E0 + 100.0, "n": _N0, "radius": null, "entry": null, "exit": null, "locks": []},
				],
				"vpis": [], "cant": [], "pi_info": [], "vpi_info": [], "issues": [],
			}, {"pi_position": PackedVector3Array([Vector3(0, 0, 0), Vector3(50, 0, 0), Vector3(100, 0, 0)])})
		"alignment.frame_table":
			return _pi_table(float(params.get("station_from", 0.0)), float(params.get("station_to", INF)))
	return _failure("unknown method %s" % method)


## The rows of the 101-row fake table from station 0 to 100 whose station lies in [low, high].
func _pi_table(low: float, high: float) -> IpcEnvelope:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotation := PackedFloat32Array()
	var roll := PackedFloat32Array()
	var segment := PackedInt32Array()
	for index in 101:
		var station := float(index)
		if station < low or station > high:
			continue
		stations.append(station)
		positions.append(Vector3(station, 0.1 * station, 0.0))
		rotation.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
		roll.append(0.0)
		segment.append(0)
	var count := stations.size()
	return _reply({"alignment_id": _DESIGN, "row_count": count, "station_start": stations[0] if count > 0 else 0.0,
		"station_end": stations[count - 1] if count > 0 else 0.0}, {"station": stations, "position": positions,
		"rotation": rotation, "roll": roll, "pitch": PackedFloat32Array(stations), "cant_mm": PackedFloat32Array(stations),
		"curvature": PackedFloat32Array(stations), "gradient": PackedFloat32Array(stations),
		"elevation": PackedFloat32Array(stations), "segment_index": segment})


func _vpi_fake(method: String, _params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	if method == "alignment.bands":
		return _reply(_bands())
	return _reply({"seq": 0, "feasible": true, "grade_in": 0.002, "grade_out": -0.004, "vertical_curve_m": 60.0, "delta_m": 0.0},
		{"profile": PackedFloat32Array([1000.0, 200.0, 1500.0, 203.0, 2000.0, 201.0])})


func _bands() -> Dictionary:
	return {
		"vpis": [{"station": 1000.0, "height": 200.0}, {"station": 1500.0, "height": 203.0}, {"station": 2000.0, "height": 201.0}],
		"vertical": [
			{"kind": "grade", "s0": 1000.0, "s1": 1470.0, "grade_permille": 6.0, "radius": null},
			{"kind": "circle", "s0": 1470.0, "s1": 1530.0, "grade_permille": null, "radius": 10000.0},
			{"kind": "grade", "s0": 1530.0, "s1": 2000.0, "grade_permille": -4.0, "radius": null},
		],
		"ticks": [{"station": 1470.0, "design_height": 202.82, "ground_height": null},
			{"station": 1530.0, "design_height": 202.88, "ground_height": null}],
		"horizontal": [], "cant": [], "chainage_breaks": [],
	}


func _profile() -> Dictionary:
	var stations := PackedFloat64Array()
	var rail := PackedFloat64Array()
	var ground := PackedFloat64Array()
	var flags := PackedByteArray()
	var zero := PackedFloat64Array()
	for i in 101:
		stations.append(1000.0 + 10.0 * i)
		rail.append(200.0 + 0.003 * 10.0 * i)
		ground.append(199.0)
		flags.append(0)
		zero.append(0.0)
	return {"station": stations, "rail_h": rail, "ground_h": ground, "flags": flags, "cut_area": zero, "fill_area": zero,
		"source": PackedByteArray(), "station_start": 1000.0, "station_end": 2000.0, "template": {}, "terrain_revision": 1,
		"source_names": []}


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


func _failure(message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": "E_BAD_PARAMS", "message": message}
	return envelope


func _frames(count: int) -> void:
	for i in count:
		await get_tree().process_frame


class _Cameras extends RefCounted:
	var camera: Camera3D

	func bind_corridor(_corridor: Object, _table: AlignmentTable) -> void:
		pass

	func update_table(_table: AlignmentTable) -> void:
		pass

	func active_camera() -> Camera3D:
		return camera


class _Corridor extends RefCounted:
	func build(_alignment_id: String, _table: AlignmentTable, _chunk_length_m: float = 250.0) -> void:
		pass


class _Main extends Node:
	var cameras := _Cameras.new()
	var corridor_stub := _Corridor.new()

	func corridor() -> Object:
		return corridor_stub

	func camera_manager() -> Object:
		return cameras

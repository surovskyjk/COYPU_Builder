extends GdUnitTestSuite
## The junctions layer (T-188, contract items 4 to 6; acceptance criteria 5, 6 and 10). A fake backend answers `junction.list` and
## `junction.mesh`. A sound junction draws its mesh, one surface per material role, the arrays unchanged at the tile origin; a flagged
## one draws no mesh but its extent's outline and a warning marker, its Layers row has the warning icon with the reason as its tooltip,
## and the Inspector says why; when it is sound again they all go. The Inspector's edits each send exactly one command. The plan view
## marks a junction with its symbol and label, and drops a label that would overlap one already drawn. The sleepers skip the
## junctions' excluded ranges.

const THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"

var _calls: Array = []
var _flagged := true
var _list_revision := 4


func before_test() -> void:
	_calls.clear()
	_flagged = true
	_list_revision = 4


func after_test() -> void:
	Session.selection().clear()


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


func _record(id: String, station: float, flagged: bool) -> Dictionary:
	var record := {
		"id": id, "family_hash": "f" + id, "family_name": "heavy_rail_turnout_r300_1in9", "kind": "turnout",
		"placement": {"main": "main", "station": station, "kind": "turnout", "hand": "left", "direction": 1, "second": null},
		"status": "flagged" if flagged else "ok", "legs": {}, "node_ids": [],
		"extent": [{"track": "main", "station_start": station, "station_end": station + 33.2}], "turnout_hash": null,
	}
	if flagged:
		record["reason"] = {"key": "junction.main_radius_too_small", "args": {"radius": 250.0, "minimum": 300.0},
			"message": "the main track's radius 250 m is below the family's 300 m"}
	return record


func _mesh_reply() -> IpcEnvelope:
	var vertices := PackedVector3Array([Vector3(0, 0, 0), Vector3(1, 0, 0), Vector3(0, 0, -1), Vector3(1, 0.25, -1), Vector3(2, 0, 0)])
	var material := PackedByteArray()
	material.resize(6)
	material.encode_u16(0, 0)
	material.encode_u16(2, 7)
	material.encode_u16(4, 0)
	return _reply(
		{"junction_id": "ok-1", "revision": _list_revision, "materials": ["stock", "switch_blade", "closure", "crossing_nose", "wing", "check",
			"through", "bearer"], "chunks": [{"chunk_index": 0, "tile_origin": [100.0, 2.0, -50.0], "vertex_count": 5, "index_count": 9}]},
		{
			"vertices_0": vertices,
			"normals_0": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP]),
			"uvs_0": PackedFloat32Array([0, 1500, 1, 1500, 0, 1501, 1, 1501, 0, 1502]),
			"indices_0": PackedInt32Array([0, 1, 2, 1, 3, 2, 1, 4, 3]),
			"material_0": material,
		})


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"junction.list":
			return _reply({"revision": _list_revision, "junctions": [_record("ok-1", 1200.0, false), _record("flag-1", 1500.0, _flagged)]})
		"junction.mesh":
			return _mesh_reply()
		"topology.validate":
			return _reply({"mode": "heavy_rail", "warnings": [], "warning_refs": [
				{"key": "topology.junction_flagged", "args": {"junction": "flag-1", "reason": "the main track's radius 250 m is below 300 m"},
					"message": "the junction 'flag-1' is flagged", "node_id": null, "link_id": null},
				{"key": "topology.ends_not_joined", "args": {"node": "n-7", "other": "n-9", "gap_m": 0.4}, "message": "not joined",
					"node_id": "n-7", "link_id": null},
			]})
		"network.get":
			return _reply({"mode": "heavy_rail", "nodes": [{"id": "n-7", "junction": null}, {"id": "n-8", "junction": null}],
				"links": [{"id": "l-1", "alignment_id": "main", "start_node": "n-7", "end_node": "n-8", "s_start": 1100.0, "s_end": 1300.0}]})
	return _reply({"revision": _list_revision + 1})


static func _straight(id: String, count: int, station_start: float) -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotations := PackedFloat32Array()
	for i in count:
		stations.append(station_start + float(i))
		positions.append(Vector3(float(i), 0.0, 0.0))
		rotations.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": id, "row_count": count, "station_start": station_start, "station_end": station_start + count - 1}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations}
	return AlignmentTable.from_envelope(envelope)


func _layer() -> JunctionLayer:
	var layer: JunctionLayer = auto_free(JunctionLayer.new())
	add_child(layer)
	layer.setup(Callable(self, "_fake"))
	layer.set_tables_override({"main": _straight("main", 2001, 1000.0)})
	return layer


func test_a_mesh_has_a_surface_per_role_and_its_arrays_unchanged() -> void:
	var node := JunctionLayer.build_mesh(_mesh_reply(), func(role: String) -> Material:
		var material := StandardMaterial3D.new()
		material.resource_name = "Junction_" + role
		return material)
	auto_free(node)
	var chunk := node.get_child(0) as MeshInstance3D
	assert_vector(chunk.position).is_equal(Vector3(100.0, 2.0, -50.0))
	assert_int(chunk.mesh.get_surface_count()).is_equal(2)
	assert_str(chunk.mesh.surface_get_material(0).resource_name).is_equal("Junction_stock")
	assert_str(chunk.mesh.surface_get_material(1).resource_name).is_equal("Junction_bearer")
	var arrays := chunk.mesh.surface_get_arrays(0)
	assert_array(Array(arrays[Mesh.ARRAY_VERTEX])).is_equal(Array(_mesh_reply().blobs["vertices_0"]))
	assert_array(Array(arrays[Mesh.ARRAY_INDEX])).is_equal([0, 1, 2, 1, 4, 3])
	assert_array(Array(chunk.mesh.surface_get_arrays(1)[Mesh.ARRAY_INDEX])).is_equal([1, 3, 2])


## T-290: the seats of the reply are drawn with the fastening of the main track's section: one node for those of both sides of the rail and
## one for those of one side, each instance at its seat with +x across the rail, near the camera only and with no shadow.
func test_the_bearers_carry_the_sections_fastening_at_each_seat() -> void:
	var reply := _mesh_reply()
	reply.result["track"] = _track_entry("tension_clamp")
	reply.blobs["seats_0"] = PackedFloat32Array([
		1.0, -0.18, 0.75, 0.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0,
		1.6, -0.18, 0.75, 0.0, 0.0, -1.0, 0.0, 1.0, 0.0, 0.0,
		2.2, -0.18, 0.75, 0.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0,
	])
	var node: Node3D = auto_free(JunctionLayer.build_mesh(reply, func(_role: String) -> Material: return StandardMaterial3D.new()))
	var found := node.find_children("*", "MultiMeshInstance3D", true, false)
	assert_int(found.size()).is_equal(2)
	var both := found[0] as MultiMeshInstance3D
	var one := found[1] as MultiMeshInstance3D
	assert_int(both.multimesh.instance_count).is_equal(2)
	assert_int(one.multimesh.instance_count).is_equal(1)
	assert_vector(both.position).is_equal(Vector3(100.0, 2.0, -50.0))
	assert_float(both.visibility_range_end).is_greater(JunctionLayer.FASTENINGS_NEAR_M)
	assert_int(both.cast_shadow).is_equal(GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)
	var placed := JunctionLayer.fastening_nodes(reply.blobs["seats_0"], TrackRange.from_wire(reply.result["track"]), AABB())
	for made in placed:
		auto_free(made)
	assert_object(one.multimesh.mesh).is_same(placed[1].multimesh.mesh)
	reply.result["track"] = _track_entry("none")
	var bare: Node3D = auto_free(JunctionLayer.build_mesh(reply, func(_role: String) -> Material: return StandardMaterial3D.new()))
	assert_array(bare.find_children("*", "MultiMeshInstance3D", true, false)).is_empty()


static func _track_entry(fastening: String) -> Dictionary:
	return {"sleeper_type": "timber", "sleeper_length_m": 2.6, "sleeper_width_m": 0.26, "sleeper_height_m": 0.16, "spacing_m": 0.6,
		"fastening_type": fastening, "fastening_height_m": 0.01, "rail_height_m": 0.172, "rail_head_width_m": 0.07,
		"rail_foot_width_m": 0.147, "rail_centre_m": 0.7525}


## T-290: every rail a wheel runs on has the bright band and the least width of the track's own; the check rail and the bearers do not.
func test_a_junctions_running_rails_have_the_bright_band() -> void:
	var layer := _layer()
	for role: String in ["stock", "switch_blade", "closure", "crossing_nose", "wing", "through"]:
		var made := layer.material_for(role) as ShaderMaterial
		assert_object(made).append_failure_message(role).is_not_null()
		assert_object(made.shader).is_same(TrackMaterials.running_rail_material().shader)
		assert_array(TexturedMaterials.names_of(made)).is_equal(PackedStringArray([role]))
	assert_object(layer.material_for("check")).is_instanceof(StandardMaterial3D)
	assert_object(layer.material_for("bearer", "concrete_mono")).is_instanceof(StandardMaterial3D)


## T-290: a change of another design's sections may give the main track other types, so the meshes are read again.
func test_a_change_of_another_alignment_reads_the_meshes_again() -> void:
	var saved := Session._alignments
	Session._alignments = [{"alignment_id": "carrier"}] as Array[Dictionary]
	var layer := _layer()
	_flagged = false
	await layer.refresh({"full": true})
	var fetched := layer.mesh_fetches()
	await layer.refresh({"changed": ["carrier"], "spans": []})
	assert_int(layer.mesh_fetches()).is_equal(2 * fetched)
	await layer.refresh({"changed": ["carrier"], "spans": [{"alignment_id": "carrier"}]})
	assert_int(layer.mesh_fetches()).is_equal(2 * fetched)
	Session._alignments = saved
	await get_tree().process_frame


## Criterion 5 and mutant "the flagged marker hidden": the flagged junction has its marker, the sound one its mesh; once the junction is
## sound again (the undo of the main-track edit) the marker goes and its mesh is drawn.
func test_a_flagged_junction_has_a_marker_and_an_outline_and_no_mesh() -> void:
	var layer := _layer()
	await layer.refresh({"full": true})
	assert_object(layer.mesh_node("ok-1")).is_not_null()
	assert_object(layer.mesh_node("flag-1")).is_null()
	var marker := layer.marker("flag-1")
	assert_object(marker).is_not_null()
	assert_bool(marker.is_visible_in_tree()).is_true()
	assert_vector(marker.position).is_equal_approx(Vector3(500.0, JunctionLayer.MARKER_LIFT_M, 0.0), Vector3(1e-3, 1e-3, 1e-3))
	assert_str(String(marker.get_meta(&"reason"))).contains(Fmt.number(250.0, -1))
	assert_object(layer.marker("ok-1")).is_null()
	var outline := layer.get_node("Outlines") as MeshInstance3D
	assert_int((outline.mesh as ImmediateMesh).get_surface_count()).is_equal(1)
	assert_array(Array(layer.mesh_roles("ok-1"))).is_equal(["stock", "bearer"])
	_flagged = false
	_list_revision = 5
	await layer.refresh({"changed": ["main"], "revision": 5})
	assert_object(layer.marker("flag-1")).is_null()
	assert_object(layer.mesh_node("flag-1")).is_not_null()
	assert_int((outline.mesh as ImmediateMesh).get_surface_count()).is_equal(0)


func test_an_unchanged_junction_is_not_fetched_again() -> void:
	var layer := _layer()
	_flagged = false
	await layer.refresh({"full": true})
	assert_int(layer.mesh_fetches()).is_equal(2)
	await layer.refresh({"changed": ["other"]})
	assert_int(layer.mesh_fetches()).is_equal(2)
	await layer.refresh({"changed": ["main"]})
	assert_int(layer.mesh_fetches()).is_equal(4)
	await get_tree().process_frame  # the replaced meshes are freed at the end of the frame


func test_a_click_on_a_junctions_node_picks_it() -> void:
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(400, 400)
	add_child(viewport)
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.size = 800.0
	viewport.add_child(camera)
	camera.look_at_from_position(Vector3(300.0, 100.0, 0.0), Vector3(300.0, 0.0, 0.0), Vector3(0, 0, -1))
	camera.current = true
	var layer := _layer()
	await layer.refresh({"full": true})
	var at: Vector2 = PlanAnnotations.project(camera, Vector3(200.0, 0.0, 0.0))
	assert_str(layer.junction_at(camera, at + Vector2(5, 3))).is_equal("ok-1")
	assert_str(layer.junction_at(camera, at + Vector2(0, 120))).is_empty()


func _editor(layers: LayersPanel = null) -> JunctionEditor:
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(640, 360)
	add_child(viewport)
	var editor: JunctionEditor = auto_free(JunctionEditor.new())
	add_child(editor)
	editor.setup(null, viewport, null)
	editor.set_request_override(Callable(self, "_fake"))
	editor.layer().set_tables_override({"main": _straight("main", 2001, 1000.0)})
	return editor


## Criterion 5: the Layers row of a flagged junction has the warning icon, and its tooltip is the reason's translated sentence.
func test_a_flagged_junctions_layers_row_has_the_warning_icon_and_the_reason() -> void:
	var editor := _editor()
	await editor.layer().refresh({"full": true})
	var rows := editor.layer_rows()
	assert_int(rows.size()).is_equal(2)
	assert_bool(bool(rows[1]["flagged"])).is_true()
	assert_bool(bool(rows[0]["flagged"])).is_false()
	assert_str(String(rows[1]["tooltip"])).contains(Fmt.number(300.0, -1))
	assert_str(String(rows[1]["tooltip"])).is_equal(JunctionInspectorSection.status_sentence(editor.layer().junction("flag-1")))
	get_window().size = Vector2i(320, 480)
	var host := Control.new()
	host.theme = load(THEME) as Theme
	host.size = Vector2(300.0, 480.0)
	add_child(host)
	auto_free(host)
	var panel := LayersPanel.new()
	host.add_child(panel)
	panel.size = Vector2(300.0, 480.0)
	Session.layers().define(JunctionLayer.LAYER_ID, "Junctions")
	panel.set_junction_rows(rows)
	await get_tree().process_frame
	await get_tree().process_frame
	var flagged := panel.row(LayersPanel.ROW_JUNCTION, "flag-1")
	var sound := panel.row(LayersPanel.ROW_JUNCTION, "ok-1")
	assert_object(flagged).is_not_null()
	assert_int(flagged.get_button_by_id(0, LayersPanel.REASON_BUTTON_ID)).is_greater_equal(0)
	assert_str(flagged.get_tooltip_text(0)).is_equal(String(rows[1]["tooltip"]))
	assert_int(sound.get_button_by_id(0, LayersPanel.REASON_BUTTON_ID)).is_equal(-1)
	assert_str(flagged.get_parent().get_text(0)).is_equal("Junctions")
	panel.select_row(flagged)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_JUNCTION))
	assert_str(Session.selection().id()).is_equal("flag-1")


## Criterion 6 and mutant "an Inspector edit sending two commands": the station, each flip and Delete send one command each.
func test_each_inspector_edit_sends_exactly_one_command() -> void:
	var section: JunctionInspectorSection = auto_free(JunctionInspectorSection.new())
	add_child(section)
	section.bind(Callable(self, "_fake"))
	section.show_junction(_record("flag-1", 1500.0, true))
	assert_str(section.status_text()).contains(Fmt.number(250.0, -1))
	await section.set_station(1510.0)
	assert_int(_calls.size()).is_equal(1)
	assert_dict(_calls[0]["params"]).is_equal({"id": "flag-1", "station": 1510.0})
	await section.flip_hand()
	assert_int(_calls.size()).is_equal(2)
	assert_dict(_calls[1]["params"]).is_equal({"id": "flag-1", "hand": "right"})
	await section.flip_direction()
	assert_int(_calls.size()).is_equal(3)
	assert_dict(_calls[2]["params"]).is_equal({"id": "flag-1", "direction": -1})
	section.delete_button().pressed.emit()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(_calls.size()).is_equal(4)
	assert_str(String(_calls[3]["method"])).is_equal("junction.delete")
	assert_int(section.commands_sent()).is_equal(4)
	section.station_field().set_value(1520.0)
	section.station_field().text_submitted.emit("1520")
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(_calls.size()).is_equal(5)
	assert_float(float(_calls[4]["params"]["station"])).is_equal(1520.0)


func test_the_plan_marks_draw_a_symbol_and_drop_an_overlapping_label() -> void:
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(1600, 400)
	add_child(viewport)
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.size = 800.0
	viewport.add_child(camera)
	camera.look_at_from_position(Vector3(300.0, 100.0, 0.0), Vector3(300.0, 0.0, 0.0), Vector3(0, 0, -1))
	camera.current = true
	var layer := _layer()
	await layer.refresh({"full": true})
	var taken: Array[Rect2] = []
	var marks := JunctionPlanMarks.new()
	viewport.add_child(marks)
	marks.setup(layer, func() -> Camera3D: return camera, func() -> bool: return true, func() -> Array[Rect2]: return taken)
	await get_tree().process_frame
	await get_tree().process_frame
	var symbols := marks.drawn_symbols()
	assert_bool(symbols.has("ok-1")).is_true()
	assert_str(String(symbols["ok-1"][0])).is_equal("fork")
	var label := JunctionPlanMarks.label_of(layer.junction("ok-1"))
	assert_array(Array(marks.drawn_label_texts())).contains([label])
	taken.append(marks.drawn_label_rects()[Array(marks.drawn_label_texts()).find(label)].grow(2.0))
	marks.queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_array(Array(marks.drawn_label_texts())).not_contains([label])
	assert_bool(symbols.has("ok-1")).is_true()
	assert_str(String(JunctionPlanMarks.symbol_of("diamond"))).is_equal("x")
	assert_str(String(JunctionPlanMarks.symbol_of("single_slip"))).is_equal("x")


func test_the_sleepers_skip_the_excluded_ranges() -> void:
	var table := _straight("main", 2001, 1000.0)
	var field: SleeperField = auto_free(SleeperField.new())
	add_child(field)
	field.populate(table, 1000.0, 1100.0, 0.6, PackedFloat64Array([0.0, 0.0, 0.0]))
	var all := field.multimesh.instance_count
	field.populate(table, 1000.0, 1100.0, 0.6, PackedFloat64Array([0.0, 0.0, 0.0]), [[1020.0, 1050.0]])
	var kept := field.multimesh.instance_count
	var inside := 0
	for i in all:
		if SleeperField.is_excluded(1000.0 + 0.6 * i, [[1020.0, 1050.0]]):
			inside += 1
	assert_int(inside).is_greater(40)
	assert_int(kept).is_equal(all - inside)
	assert_bool(SleeperField.is_excluded(1030.0, [[1020.0, 1050.0]])).is_true()
	assert_bool(SleeperField.is_excluded(1019.9, [[1020.0, 1050.0]])).is_false()


## Contract item 7: Validate topology lists the warnings, a flagged junction named by its label with its reason in the client's own
## sentence; a click on a row selects the junction it names, or the link that starts at its node, and moves the station cursor there.
func test_validate_topology_lists_the_warnings_and_a_click_goes_to_the_junction_or_the_link() -> void:
	var viewport: SubViewport = auto_free(SubViewport.new())
	add_child(viewport)
	var editor: JunctionEditor = auto_free(JunctionEditor.new())
	add_child(editor)
	editor.setup(null, viewport, null)
	editor.set_request_override(Callable(self, "_fake"))
	editor.layer().set_tables_override({"main": _straight("main", 2001, 1000.0)})
	await editor.layer().refresh({"full": true})
	await editor.validate_topology()
	var rows := editor.topology_dialog().row_texts()
	assert_int(rows.size()).is_equal(2)
	var flagged := editor.layer().junction("flag-1")
	assert_str(rows[0]).contains(JunctionPlanMarks.label_of(flagged))
	assert_str(rows[0]).contains(JunctionMessages.text_of(flagged["reason"]))
	assert_str(rows[0]).not_contains("flag-1")
	assert_str(rows[1]).is_equal(JunctionMessages.text_of(editor.topology_warnings()[1]))
	var cursor: Array = []
	var follow := func(alignment_id: String, station: float, source: StringName) -> void: cursor.append([alignment_id, station, source])
	EventBus.station_hovered.connect(follow)
	editor.topology_dialog().row_chosen.emit(0)
	await get_tree().process_frame
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_JUNCTION))
	assert_str(Session.selection().id()).is_equal("flag-1")
	assert_array(cursor[-1]).is_equal(["main", 1500.0, JunctionEditor.CURSOR_SOURCE])
	editor.topology_dialog().row_chosen.emit(1)
	for frame in 4:
		await get_tree().process_frame
	EventBus.station_hovered.disconnect(follow)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_ALIGNMENT))
	assert_str(Session.selection().id()).is_equal("main")
	assert_array(cursor[-1]).is_equal(["main", 1100.0, JunctionEditor.CURSOR_SOURCE])


## T-199 item 12 and T-305: the field shows the station in km, its tooltip and the chainage beside it give the millimetre; the
## float the backend sent is kept.
func test_a_junction_station_shows_the_millimetre_and_keeps_the_float() -> void:
	var section: JunctionInspectorSection = auto_free(JunctionInspectorSection.new())
	add_child(section)
	section.bind(Callable(self, "_fake"))
	section.show_junction(_record("station-mm", 3399.9639680445835, false))
	var field := section.station_field()
	assert_str(field.text).is_equal("km 3.400")
	assert_str(field._get_tooltip(Vector2.ZERO)).contains("3399.964 m")
	assert_float(field.value()).is_equal(3399.9639680445835)
	var chainage := section.find_child("StationKm", true, false) as Label
	assert_str(chainage.text).is_equal("km 3.399964")


## Acceptance criterion 7 (T-205 E): six junctions' meshes are fetched four at a time, and the layer shows all six at least 30 % sooner than
## with one fetch at a time. The junctions are synthetic records of a row of six, as a user placing them would make; each mesh request
## takes a few frames, and the test counts the frames of each refresh both ways.
const SIX_LATENCY_FRAMES := 6
const SIX_COUNT := 6
var _in_flight := 0
var _max_in_flight := 0


func _six(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	if method == "junction.mesh":
		_in_flight += 1
		_max_in_flight = maxi(_max_in_flight, _in_flight)
		for i in SIX_LATENCY_FRAMES:
			await get_tree().process_frame
		_in_flight -= 1
		return _mesh_reply()
	if method == "junction.list":
		var records: Array = []
		for i in SIX_COUNT:
			records.append(_record("j-%d" % i, 1000.0 + 200.0 * i, false))
		return _reply({"revision": _list_revision, "junctions": records})
	return _reply({"revision": _list_revision + 1})


func _six_layer(limit: int) -> JunctionLayer:
	var layer: JunctionLayer = auto_free(JunctionLayer.new())
	add_child(layer)
	layer.setup(Callable(self, "_six"))
	layer.set_tables_override({"main": _straight("main", 2001, 1000.0)})
	layer.set_mesh_in_flight(limit)
	return layer


func test_six_junction_meshes_come_four_at_a_time_and_thirty_percent_sooner() -> void:
	_in_flight = 0
	_max_in_flight = 0
	var parallel := _six_layer(JunctionLayer.MESH_IN_FLIGHT)
	var started := Engine.get_process_frames()
	await parallel.refresh({"full": true})
	var parallel_frames := Engine.get_process_frames() - started
	assert_int(_max_in_flight).is_equal(JunctionLayer.MESH_IN_FLIGHT)
	for i in SIX_COUNT:
		assert_object(parallel.mesh_node("j-%d" % i)).is_not_null()
	await get_tree().process_frame
	_in_flight = 0
	_max_in_flight = 0
	var serial := _six_layer(1)
	started = Engine.get_process_frames()
	await serial.refresh({"full": true})
	var serial_frames := Engine.get_process_frames() - started
	assert_int(_max_in_flight).is_equal(1)
	for i in SIX_COUNT:
		assert_object(serial.mesh_node("j-%d" % i)).is_not_null()
	print("six junction meshes: %d frames four at a time, %d one at a time" % [parallel_frames, serial_frames])
	assert_float(float(parallel_frames)).append_failure_message("the meshes are not 30 % sooner").is_less_equal(0.7 * float(serial_frames))
	await get_tree().process_frame

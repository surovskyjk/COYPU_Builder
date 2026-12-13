extends GdUnitTestSuite
## The junction ghost and readout (T-188, contract item 3; acceptance criterion 8). The ghost draws exactly the preview's points: the
## legs, the rails and the bearers' corners, in order and unchanged. A refused preview draws only its extent, in the refusal colour,
## with the sentence on the card; a warning shows in amber; the card gives the family, the station in km, the hand, the direction,
## R and 1:n.

const SHA := "c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3"
const TURNOUT := {"name": "heavy_rail_turnout_r300_1in9", "kind": "turnout", "mode": "heavy_rail", "sha256": SHA,
	"radius_m": 300.0, "crossing_ratio": 9.0, "a_m": 16.6, "b_m": 16.6}


func _preview() -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = {
		"seq": 3, "feasible": true,
		"legs": [{"key": "main", "role": "through", "count": 3}, {"key": "diverging", "role": "diverging", "count": 4}],
		"rails": [{"role": "stock", "track": "main", "count": 2}, {"role": "closure", "track": "diverging", "count": 3}],
		"bearer_count": 2, "extent": [{"track": "main", "station_start": 1500.0, "station_end": 1533.2}],
		"warnings": [], "warning_refs": [],
	}
	envelope.blobs = {
		"leg_points": PackedVector3Array([Vector3(0.5, 1.25, -0.125), Vector3(10.5, 1.25, -0.25), Vector3(20.5, 1.375, -0.5),
			Vector3(0.5, 1.25, -0.125), Vector3(7.25, 1.25, -1.5), Vector3(14.75, 1.25, -3.25), Vector3(22.125, 1.5, -5.0)]),
		"rail_points": PackedVector3Array([Vector3(0.0, 1.4, 0.75), Vector3(20.0, 1.4, 0.75),
			Vector3(3.0, 1.4, -0.75), Vector3(12.0, 1.4, -2.0), Vector3(21.0, 1.4, -4.25)]),
		"bearer_quads": PackedVector3Array([Vector3(1, 1, -1.3), Vector3(1.25, 1, -1.3), Vector3(1.25, 1, 1.3), Vector3(1, 1, 1.3),
			Vector3(1.6, 1, -1.4), Vector3(1.85, 1, -1.4), Vector3(1.85, 1, 1.4), Vector3(1.6, 1, 1.4)]),
	}
	return envelope


func _ghost() -> JunctionGhost:
	var ghost: JunctionGhost = auto_free(JunctionGhost.new())
	add_child(ghost)
	return ghost


## The vertices of the ghost's line surface, as drawn.
static func _vertices(ghost: JunctionGhost) -> PackedVector3Array:
	var mesh := ghost.mesh as ImmediateMesh
	if mesh.get_surface_count() == 0:
		return PackedVector3Array()
	return mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]


## A vertex colour is kept at 8 bits a channel.
static func _near(a: Color, b: Color) -> bool:
	return absf(a.r - b.r) < 0.01 and absf(a.g - b.g) < 0.01 and absf(a.b - b.b) < 0.01 and absf(a.a - b.a) < 0.01


static func _colours(ghost: JunctionGhost) -> PackedColorArray:
	var mesh := ghost.mesh as ImmediateMesh
	return mesh.surface_get_arrays(0)[Mesh.ARRAY_COLOR]


## Criterion 8: every point drawn is a point of the preview's blobs, unchanged, and every blob point is drawn, in the blobs' order.
func test_the_ghost_draws_exactly_the_previews_points() -> void:
	var ghost := _ghost()
	var envelope := _preview()
	ghost.show_preview(envelope.result, envelope)
	var expected := PackedVector3Array()
	expected.append_array(envelope.blobs["leg_points"])
	expected.append_array(envelope.blobs["rail_points"])
	expected.append_array(envelope.blobs["bearer_quads"])
	assert_array(Array(ghost.drawn_points())).is_equal(Array(expected))
	assert_int(ghost.strips().size()).is_equal(2 + 2 + 2)
	assert_array(Array(ghost.strips()[0])).is_equal(Array((envelope.blobs["leg_points"] as PackedVector3Array).slice(0, 3)))
	assert_array(Array(ghost.strips()[3])).is_equal(Array((envelope.blobs["rail_points"] as PackedVector3Array).slice(2, 5)))
	var drawn := _vertices(ghost)
	var allowed := {}
	for point in expected:
		allowed[point] = true
	for vertex in drawn:
		assert_bool(allowed.has(vertex)).override_failure_message("drawn %s is not a preview point" % vertex).is_true()
	var used := {}
	for vertex in drawn:
		used[vertex] = true
	for point in expected:
		assert_bool(used.has(point)).override_failure_message("preview point %s is not drawn" % point).is_true()
	# Segments: legs 2 + 3, rails 1 + 2, bearers closed 4 + 4: 16 segments, two vertices each.
	assert_int(drawn.size()).is_equal(2 * 16)
	assert_bool(ghost.visible).is_true()
	assert_bool(ghost.is_refused()).is_false()
	assert_int(ghost.updates()).is_equal(1)


func test_a_refused_preview_draws_only_its_extent_in_the_refusal_colour() -> void:
	var ghost := _ghost()
	var envelope := _preview()
	ghost.show_preview(envelope.result, envelope)
	var extent := PackedVector3Array([Vector3(0, 0, 2), Vector3(30, 0, 2), Vector3(30, 0, -2), Vector3(0, 0, -2)])
	ghost.show_refused(extent)
	assert_bool(ghost.is_refused()).is_true()
	assert_array(Array(ghost.drawn_points())).is_equal(Array(extent))
	for colour in _colours(ghost):
		assert_bool(_near(colour, JunctionGhost.REFUSAL_COLOUR)).override_failure_message("drawn %s" % colour).is_true()
	assert_int(ghost.updates()).is_equal(2)
	ghost.hide_ghost()
	assert_bool(ghost.visible).is_false()
	assert_int(ghost.drawn_points().size()).is_equal(0)


func test_a_feasible_preview_draws_in_the_ghost_colours() -> void:
	var ghost := _ghost()
	var envelope := _preview()
	ghost.show_preview(envelope.result, envelope)
	var colours := _colours(ghost)
	assert_bool(_near(colours[0], JunctionGhost.GHOST_COLOUR)).is_true()
	assert_bool(_near(colours[colours.size() - 1], JunctionGhost.BEARER_COLOUR)).is_true()
	assert_bool(_near(colours[0], JunctionGhost.REFUSAL_COLOUR)).is_false()


func _editor() -> JunctionEditor:
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(640, 360)
	add_child(viewport)
	var editor: JunctionEditor = auto_free(JunctionEditor.new())
	add_child(editor)
	editor.setup(null, viewport, null)
	return editor


func _never(_method: String, _params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	return null


func test_the_card_reads_the_family_the_station_the_hand_and_the_direction() -> void:
	var editor := _editor()
	editor.set_request_override(Callable(self, "_never"))
	editor.tool().start(TURNOUT)
	editor.tool().hover({"track": "main", "station": 1234.4, "side": -1, "station_start": 1000.0, "station_end": 3000.0})
	var envelope := _preview()
	editor.tool().receive_reply(Time.get_ticks_usec() + 1_000_000_000, envelope)
	var card := editor.card()
	assert_bool(card.visible).is_true()
	assert_str(card.title_text()).contains("heavy_rail_turnout_r300_1in9")
	assert_str(card.readout_text()).contains(Fmt.station(1234.0))
	assert_str(card.readout_text()).contains(JunctionInspectorSection.hand_text("right"))
	assert_str(card.readout_text()).contains(JunctionInspectorSection.direction_text(1))
	assert_str(card.readout_text()).contains(Fmt.length_m(300.0, 0))
	assert_str(card.readout_text()).contains("1:9")
	assert_int(editor.ghost().drawn_points().size()).is_equal(7 + 5 + 8)
	await get_tree().process_frame


func test_a_warning_is_an_amber_line_and_a_refusal_a_red_one() -> void:
	var editor := _editor()
	editor.set_request_override(Callable(self, "_never"))
	editor.tool().start(TURNOUT)
	editor.tool().hover({"track": "main", "station": 1500.0, "side": 1, "station_start": 1000.0, "station_end": 3000.0})
	var envelope := _preview()
	envelope.result["warning_refs"] = [{"key": "junction.reverse_cant", "args": {"leg": "diverging", "cant_mm": 60}, "message": "reverse"}]
	editor.tool().receive_reply(Time.get_ticks_usec() + 1_000_000_000, envelope)
	var mark := editor.card().find_child("Mark", true, false) as ColorRect
	assert_str(editor.card().issue_text()).contains("diverging")
	assert_bool(mark.color.is_equal_approx(ReadoutCard.WARNING_MARK_COLOUR)).is_true()
	var refused := IpcEnvelope.new()
	refused.type = "res"
	refused.error = {}
	refused.blobs = {}
	refused.result = {"seq": 0, "feasible": false, "key": "junction.main_radius_too_small", "args": {"radius": 250.0, "minimum": 300.0},
		"message": "the main track's radius"}
	editor.tool().receive_reply(Time.get_ticks_usec() + 2_000_000_000, refused)
	assert_str(editor.card().issue_text()).contains(Fmt.number(250.0, -1))
	assert_bool(mark.color.is_equal_approx(ReadoutCard.REFUSAL_COLOUR)).is_true()
	assert_bool(editor.ghost().is_refused()).is_true()
	await get_tree().process_frame

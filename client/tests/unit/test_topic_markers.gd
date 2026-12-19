extends GdUnitTestSuite
## The review topics as markers in VR (T-239, contract 4, acceptance 6), over a [ReviewSession] whose requests are a fake: a topic with a
## pin stands at the pin, converted through [Origin] with the render origin shifted a few kilometres; one without stands at its first
## component; one with neither has none. The markers follow the session's list at once, read a topic's detail only when it is new or
## changed, take the colour of its category and its title as their label, and keep their size in the room on the table-top.

const _BASE := [-733000.0, -1024800.0, 200.0]
const _SHIFT := [10600.0, 180.0, -10600.0]
const _COMPONENT := "0a1327c0-cf12-5406-801b-a07cc660577b"
const _COMPONENT_AT := [10612.5, 186.25, -10590.75]

var _world: Node3D
var _session: ReviewSession
var _markers: XrTopicMarkers
var _topics := {}  # id -> the full topic
var _gets: Array[String] = []


func before_test() -> void:
	Origin.set_base_point(_BASE[0], _BASE[1], _BASE[2])
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_topics.clear()
	_gets.clear()
	_world = Node3D.new()
	_world.name = "World"
	add_child(_world)
	Origin.bind_world(_world)
	_session = ReviewSession.new()
	add_child(_session)
	_session.set_request_override(_fake)
	_markers = XrTopicMarkers.new()
	_world.add_child(_markers)
	_markers.set_request_override(_fake)
	_markers.set_component_source(func(entity_id: String) -> Dictionary:
		return {"kind": "object", "name": "Mast", "position": PackedFloat64Array(_COMPONENT_AT)} if entity_id == _COMPONENT else {})
	_markers.bind_session(_session)


func after_test() -> void:
	for node: Node in [_world, _session]:
		if is_instance_valid(node):
			node.free()
	Origin.bind_world(null)
	Origin.clear_base_point()
	Origin.shift_to(0.0, 0.0, 0.0)


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	match method:
		"review.list":
			var summaries: Array = []
			for topic: Dictionary in _topics.values():
				summaries.append({"id": topic["id"], "title": topic["title"], "topic_type": topic["topic_type"], "status": "Open",
					"modified": topic["modified"], "comments": (topic["comments"] as Array).size(), "labels": []})
			return ChecksFakes.envelope("res", {"topics": summaries})
		"review.get":
			_gets.append(String(params["id"]))
			return ChecksFakes.envelope("res", _topics[String(params["id"])])
	return ChecksFakes.envelope("res", {})


func _add(topic_id: String, topic_type: String, pin: Variant, components: Array, comments: int = 0) -> void:
	var listed: Array = []
	for index in comments:
		listed.append({"guid": "c%d" % index, "text": "x"})
	_topics[topic_id] = {"id": topic_id, "title": "Topic %s" % topic_id, "topic_type": topic_type, "pin": pin, "components": components,
		"comments": listed, "modified": "2026-12-19T10:00:00Z"}


## A change of the list, as a `document.changed` gives one: the session reads it, and the markers follow.
func _changed() -> void:
	var done := [false]
	var on_synced := func() -> void: done[0] = true
	_markers.synced.connect(on_synced)
	await _session.refresh()
	while _markers.is_shown() and not done[0]:
		await get_tree().process_frame
	_markers.synced.disconnect(on_synced)


static func _to_base(pin: Array) -> PackedFloat64Array:
	return PackedFloat64Array([pin[0] - _BASE[0], pin[2] - _BASE[2], -(pin[1] - _BASE[1])])


## Contract 4: a topic with a pin stands at the pin, (E, N, H) converted through the render origin; one without stands at its first
## component's position; one with neither has no marker. The colour follows the category and the label is the title.
func test_markers_stand_at_the_pin_else_at_the_first_component() -> void:
	var pin := [-722389.25, -1035389.5, 386.75]
	_add("a", "Issue", pin, [])
	_add("b", "Question", null, [_COMPONENT])
	_add("c", "Comment", null, [])
	await _markers.set_shown(true)
	await _changed()
	assert_int(_markers.marker_count()).is_equal(2)
	var at_pin := _markers.marker("a")
	assert_bool(Origin.is_placed(at_pin)).is_true()
	assert_vector(at_pin.position).is_equal_approx(Origin.local_of(_to_base(pin)), Vector3.ONE * 1e-4)
	assert_vector(_markers.marker("b").position).is_equal_approx(Origin.local_of(PackedFloat64Array(_COMPONENT_AT)), Vector3.ONE * 1e-4)
	assert_object(_markers.marker("c")).is_null()
	var head := at_pin.get_node("Head") as MeshInstance3D
	assert_object((head.material_override as StandardMaterial3D).albedo_color).is_equal(XrTopicMarkers.COLOURS[XrMarkupTool.ISSUE])
	var question := _markers.marker("b").get_node("Head") as MeshInstance3D
	assert_object((question.material_override as StandardMaterial3D).albedo_color).is_equal(
		XrTopicMarkers.COLOURS[XrMarkupTool.QUESTION])
	assert_str((at_pin.get_node("Label") as Label3D).text).is_equal("Topic a")
	# A shift of the render origin re-places the markers.
	Origin.shift_to(_SHIFT[0] + 3000.0, _SHIFT[1], _SHIFT[2] - 2000.0)
	assert_vector(at_pin.position).is_equal_approx(Origin.local_of(_to_base(pin)), Vector3.ONE * 1e-4)


## Acceptance 6: a new topic appears with the change that made it, a deleted one disappears; an unchanged topic is not read again, a
## changed one is.
func test_markers_follow_the_list() -> void:
	_add("a", "Issue", [-722389.25, -1035389.5, 386.75], [])
	await _markers.set_shown(true)
	await _changed()
	assert_array(_markers.marker_ids()).contains_exactly(["a"])
	assert_array(_gets).contains_exactly(["a"])
	_add("b", "Comment", [-722380.0, -1035380.0, 380.0], [], 2)
	await _changed()
	assert_array(_markers.marker_ids()).contains_exactly_in_any_order(["a", "b"])
	assert_array(_gets).contains_exactly(["a", "b"])
	assert_str((_markers.marker("b").get_node("Label") as Label3D).text).contains("Topic b").contains(Fmt.count(2))
	_topics["a"]["modified"] = "2026-12-19T11:00:00Z"
	_topics["a"]["pin"] = [-722300.0, -1035300.0, 390.0]
	await _changed()
	assert_array(_gets).contains_exactly(["a", "b", "a"])
	assert_vector(_markers.marker("a").position).is_equal_approx(Origin.local_of(_to_base([-722300.0, -1035300.0, 390.0])),
		Vector3.ONE * 1e-4)
	_topics.erase("a")
	await _changed()
	assert_array(_markers.marker_ids()).contains_exactly(["b"])


## Hidden (outside VR) the markers read nothing; shown, they sync at once.
func test_hidden_markers_read_nothing_until_shown() -> void:
	_add("a", "Issue", [-722389.25, -1035389.5, 386.75], [])
	await _session.refresh()
	assert_array(_gets).is_empty()
	assert_int(_markers.marker_count()).is_equal(0)
	assert_bool(_markers.visible).is_false()
	await _markers.set_shown(true)
	assert_bool(_markers.visible).is_true()
	assert_int(_markers.marker_count()).is_equal(1)


## On the table-top the markers keep their size in the room: their scale is the denominator.
func test_the_marker_scale_follows_the_table() -> void:
	_add("a", "Issue", [-722389.25, -1035389.5, 386.75], [])
	await _markers.set_shown(true)
	await _changed()
	_markers.set_marker_scale(500.0)
	assert_vector(_markers.marker("a").scale).is_equal(Vector3.ONE * 500.0)
	_add("b", "Issue", [-722380.0, -1035380.0, 380.0], [])
	await _changed()
	assert_vector(_markers.marker("b").scale).is_equal(Vector3.ONE * 500.0)


## The colour of a type that is none of the three categories is the neutral one; a label without comments is the title alone.
func test_other_types_are_neutral() -> void:
	assert_object(XrTopicMarkers.colour_of("Clash")).is_equal(XrTopicMarkers.OTHER_COLOUR)
	assert_object(XrTopicMarkers.colour_of("comment")).is_equal(XrTopicMarkers.COLOURS[XrMarkupTool.COMMENT])
	assert_str(XrTopicMarkers.label_of("A title", 0)).is_equal("A title")

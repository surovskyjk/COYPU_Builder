class_name XrTopicMarkers
extends Node3D
## The project's review topics shown in VR as markers (T-239, contract 4; ADR 0028 §5).
##
## Each topic is a marker at its `pin`, (E, N, H) in the project CRS, converted through [Origin]; a topic without a pin stands at its
## first component's position (the composition root's [method set_component_source]); a topic with neither has no marker. The marker's
## colour follows its category (issue, comment, question, or another type), and its label is its title, with its comment count.
##
## The markers follow T-230's [ReviewSession]: every change of its list (a `document.changed` from the desktop, an import, an undo, or a
## markup) syncs them at once. The list holds no pins, so a topic's detail is read with `review.get` when it is new or its `modified`
## changed; the others keep theirs. A sync a newer one replaced is dropped.
##
## The node sits under the world node with an identity transform; each marker is placed through [Origin], and keeps its size in the
## room on the table-top ([method set_marker_scale]). It shows only while VR is entered ([method set_shown]).

## A sync ended: the markers are those of the list it read.
signal synced()

const RADIUS_M := 0.12
const STEM_M := 1.2
const LABEL_PIXEL := 0.0009
const LABEL_FONT_PX := 48
const LABEL_LIFT_M := 0.35
const COLOURS := {
	XrMarkupTool.ISSUE: Color(0.9, 0.3, 0.25),
	XrMarkupTool.COMMENT: Color(0.3, 0.6, 0.95),
	XrMarkupTool.QUESTION: Color(0.95, 0.75, 0.2),
}
const OTHER_COLOUR := Color(0.7, 0.7, 0.75)

var _session: ReviewSession
var _rig: XrRig
var _components := Callable()  # (entity_id) -> {position: PackedFloat64Array or null, ...}
var _request := Callable()
var _details := {}  # topic id -> {modified, topic}
var _markers := {}  # topic id -> Node3D
var _generation := 0
var _marker_scale := 1.0
var _shown := false
var _materials := {}


func _init() -> void:
	name = "XrTopicMarkers"
	visible = false


## Follows `session`'s list: each change syncs the markers while they are shown. Null unbinds.
func bind_session(session: ReviewSession) -> void:
	if _session == session:
		return
	if _session != null and is_instance_valid(_session) and _session.topics_changed.is_connected(_on_topics_changed):
		_session.topics_changed.disconnect(_on_topics_changed)
	_session = session
	if _session != null:
		_session.topics_changed.connect(_on_topics_changed)


func session() -> ReviewSession:
	return _session


## The rig whose table-top scales the markers (see [method set_marker_scale]).
func set_rig(rig: XrRig) -> void:
	_rig = rig


func _process(_delta: float) -> void:
	if _shown and _rig != null and is_instance_valid(_rig):
		set_marker_scale(_rig.table_mode().denominator() if _rig.mode == XrRig.Mode.TABLE else 1.0)


## `(entity_id) -> Dictionary` with the component's `position` (base-relative float64, or null): where a topic without a pin stands.
func set_component_source(source: Callable) -> void:
	_components = source


## Test seam: the Callable `(method, params) -> IpcEnvelope` the reads go through. Empty restores [method Backend.request].
func set_request_override(override: Callable) -> void:
	_request = override


## Shows the markers (entering VR syncs them first) or hides them.
func set_shown(on: bool) -> void:
	_shown = on
	visible = on
	if on:
		await sync()


func is_shown() -> bool:
	return _shown


## The markers' scale: 1 in the world, the table's denominator on the table-top, so they keep their size in the room.
func set_marker_scale(value: float) -> void:
	if value == _marker_scale:
		return
	_marker_scale = value
	for marker: Node3D in _markers.values():
		marker.scale = Vector3.ONE * value


## The marker of `topic_id`, or null.
func marker(topic_id: String) -> Node3D:
	return _markers.get(topic_id)


func marker_ids() -> PackedStringArray:
	return PackedStringArray(_markers.keys())


func marker_count() -> int:
	return _markers.size()


## Coroutine. Reads the details of the topics that are new or changed, then makes, moves and removes markers to match the list.
func sync() -> void:
	_generation += 1
	var generation := _generation
	if _session == null or not is_instance_valid(_session):
		_clear()
		synced.emit()
		return
	var listed := _session.topics().duplicate()
	var seen := {}
	for summary: Dictionary in listed:
		var topic_id := String(summary.get("id", ""))
		seen[topic_id] = true
		var modified := String(summary.get("modified", ""))
		var known: Dictionary = _details.get(topic_id, {})
		if not known.is_empty() and String(known.get("modified", "")) == modified:
			continue
		var envelope := await _call("review.get", {"id": topic_id})
		if generation != _generation:
			return
		if envelope != null and envelope.type == "res":
			_details[topic_id] = {"modified": modified, "topic": envelope.result}
	for topic_id: String in _details.keys():
		if not seen.has(topic_id):
			_details.erase(topic_id)
	for topic_id: String in _markers.keys():
		if not seen.has(topic_id):
			_remove(topic_id)
	for summary: Dictionary in listed:
		var topic_id := String(summary.get("id", ""))
		if _details.has(topic_id):
			_show_topic(topic_id, summary, (_details[topic_id] as Dictionary)["topic"])
	synced.emit()


## Where `topic` (a `review.get` answer) stands, base-relative float64: its pin, else its first component's position; empty for neither.
func anchor_of(topic: Dictionary) -> PackedFloat64Array:
	var pin: Variant = topic.get("pin")
	if pin is Array and (pin as Array).size() == 3:
		return Origin.to_base64(float(pin[0]), float(pin[1]), float(pin[2]))
	var components: Array = topic.get("components", [])
	if not components.is_empty() and _components.is_valid():
		var component: Dictionary = _components.call(String(components[0]))
		var position: Variant = component.get("position")
		if position is PackedFloat64Array and (position as PackedFloat64Array).size() == 3:
			return (position as PackedFloat64Array).duplicate()
		if position is Array and (position as Array).size() == 3:
			return Origin.anchor_of(position)
	return PackedFloat64Array()


## The colour of a topic type: its category's, or the neutral one.
static func colour_of(topic_type: String) -> Color:
	return COLOURS.get(XrMarkupTool.category_of(topic_type), OTHER_COLOUR)


## A marker's label: the title, and the comment count when there are comments.
static func label_of(title: String, comments: int) -> String:
	if comments <= 0:
		return title
	return title + "\n" + TranslationServer.translate_plural("%s comment", "%s comments", comments) % Fmt.count(comments)


func _show_topic(topic_id: String, summary: Dictionary, topic: Dictionary) -> void:
	var anchor := anchor_of(topic)
	if anchor.is_empty():
		_remove(topic_id)
		return
	var marker: Node3D = _markers.get(topic_id)
	if marker == null:
		marker = _make_marker(topic_id)
	var topic_type := String(topic.get("topic_type", summary.get("topic_type", "")))
	var head := marker.get_node("Head") as MeshInstance3D
	head.material_override = _material(colour_of(topic_type))
	(marker.get_node("Stem") as MeshInstance3D).material_override = head.material_override
	DataText.show_3d(marker.get_node("Label") as Label3D, label_of(String(topic.get("title", summary.get("title", ""))),
		int(summary.get("comments", (topic.get("comments", []) as Array).size()))))
	Origin.place(marker, anchor)


func _make_marker(topic_id: String) -> Node3D:
	var marker := Node3D.new()
	marker.name = "Topic_" + topic_id.replace("-", "")
	marker.scale = Vector3.ONE * _marker_scale
	var stem := MeshInstance3D.new()
	stem.name = "Stem"
	var cylinder := CylinderMesh.new()
	cylinder.top_radius = RADIUS_M * 0.15
	cylinder.bottom_radius = RADIUS_M * 0.15
	cylinder.height = STEM_M
	cylinder.radial_segments = 8
	stem.mesh = cylinder
	stem.position = Vector3(0.0, STEM_M * 0.5, 0.0)
	stem.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	marker.add_child(stem)
	var head := MeshInstance3D.new()
	head.name = "Head"
	var sphere := SphereMesh.new()
	sphere.radius = RADIUS_M
	sphere.height = RADIUS_M * 2.0
	sphere.radial_segments = 16
	sphere.rings = 8
	head.mesh = sphere
	head.position = Vector3(0.0, STEM_M, 0.0)
	head.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	marker.add_child(head)
	var label := Label3D.new()
	label.name = "Label"
	label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	label.fixed_size = true
	label.pixel_size = LABEL_PIXEL
	label.font_size = LABEL_FONT_PX
	label.outline_size = 8
	label.no_depth_test = true
	label.position = Vector3(0.0, STEM_M + LABEL_LIFT_M, 0.0)
	label.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
	marker.add_child(label)
	add_child(marker)
	_markers[topic_id] = marker
	return marker


func _material(colour: Color) -> StandardMaterial3D:
	var key := colour.to_html()
	if not _materials.has(key):
		var material := StandardMaterial3D.new()
		material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		material.albedo_color = colour
		_materials[key] = material
	return _materials[key]


func _remove(topic_id: String) -> void:
	var marker: Node3D = _markers.get(topic_id)
	_markers.erase(topic_id)
	if marker != null and is_instance_valid(marker):
		Origin.unplace(marker)
		marker.queue_free()


func _clear() -> void:
	for topic_id: String in _markers.keys():
		_remove(topic_id)
	_details.clear()


func _on_topics_changed() -> void:
	if _shown:
		await sync()


func _call(method: String, params: Dictionary) -> IpcEnvelope:
	if _request.is_valid():
		var replaced: Variant = await _request.call(method, params)
		return replaced as IpcEnvelope if replaced is IpcEnvelope else null
	return await Backend.request(method, params)

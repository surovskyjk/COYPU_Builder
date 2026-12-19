extends GdUnitTestSuite
## VR markups (T-239, contract 1, acceptance 2 to 4 and 7), through [MockXRInterface] with the scene replaced by seams: the pick dispatcher
## is a mast, a sphere about 15 km from the base point solved in float64; the left eye's picture is a seam that answers a different
## picture for each eye; the backend is a fake that joins the snapshot's parts, hashes them, and answers each part a frame later, so a
## `review.create` sent before the upload has answered is seen. The render origin is shifted a few kilometres, near the viewer, and
## moved again between the trigger and Save.

const _DT := 1.0 / 90.0
const _BASE := [-733000.0, -1024800.0, 200.0]
## The mast's centre, base-relative, about 15 km from the base point, and the radius the pick seam gives it.
const _MAST := [10610.0, 190.0, -10590.0]
const _MAST_RADIUS_M := 1.0
const _MAST_ID := "0a1327c0-cf12-5406-801b-a07cc660577b"
const _MAST_NAME := "catenary"
const _MAST_STATION := 4250.0
## The ground under the viewer: a plane at this height, for the walk's and the table's ground probes.
const _GROUND := [10600.0, 184.0, -10590.0]
const _GROUND_HALF_M := 800.0
const _SHIFT := [10600.0, 180.0, -10600.0]
const _START := [10602.0, 184.0, -10578.0]
const _YAW := 0.4
const _HEAD := Vector3(0.1, 1.65, 0.05)
const _HEAD_TURN_DEG := 20.0
const _AIM_AT := Vector3(0.25, 1.25, -0.3)
const _MM := 0.001
const _DIRECTION_TOLERANCE := 1e-6
const _TABLE_TOLERANCE_M := 0.05
const _AUTHOR := "Reviewer A"

var _mock: MockXRInterface
var _world: Node3D
var _rig: XrRig
var _collision: XrPointingCollision
var _tool: XrMarkupTool
var _snapshot: EyeSnapshot
var _session: ReviewSession
var _left: Image
var _right: Image
var _events: Array[String] = []
var _parts: Array[int] = []
var _received := PackedByteArray()
var _created: Array[Dictionary] = []
var _refuse_upload := false
var _refuse_create := false
var _picture_missing := false
var _entity_hits := true


func before_test() -> void:
	Origin.set_base_point(_BASE[0], _BASE[1], _BASE[2])
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_events.clear()
	_parts.clear()
	_received = PackedByteArray()
	_created.clear()
	_refuse_upload = false
	_refuse_create = false
	_picture_missing = false
	_entity_hits = true
	_left = _noise(2400, 1350)
	_right = _noise(2400, 1350)
	_mock = MockXRInterface.register(true)
	_mock.set_head(_head_pose(_HEAD, _HEAD_TURN_DEG))
	_world = Node3D.new()
	_world.name = "World"
	add_child(_world)
	Origin.bind_world(_world)
	_rig = XrRig.new()
	_world.add_child(_rig)
	_collision = XrPointingCollision.new()
	add_child(_collision)
	_rig.set_collision(_collision)
	_collision.add_static("ground", _ground_faces(), PackedFloat64Array(_GROUND), "", "terrain")
	_rig.set_pick_ray(_pick)
	_rig.place_at(PackedFloat64Array(_START), _YAW)
	_rig.mode = XrRig.Mode.WALK
	_session = ReviewSession.new()
	add_child(_session)
	_session.set_request_override(func(method: String, _params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"topics": []}) if method == "review.list" else ChecksFakes.envelope("res", {}))
	_session.set_author(_AUTHOR)
	_snapshot = EyeSnapshot.new()
	_snapshot.use_seams(func(layer: int) -> Image: return null if _picture_missing else (_left if layer == 0 else _right),
		func() -> Image: return null)
	_tool = XrMarkupTool.new()
	_world.add_child(_tool)
	_tool.setup(_rig, _snapshot, func() -> ReviewSession: return _session, _entity)
	_tool.set_request_override(_fake_request)
	SnapshotUpload.use_seams(Callable(), Callable(), _fake_upload)


func after_test() -> void:
	SnapshotUpload.reset_seams()
	for node: Node in [_world, _collision, _session]:
		if is_instance_valid(node):
			node.free()
	Origin.bind_world(null)
	MockXRInterface.unregister()
	Origin.auto_shift = false
	Origin.clear_base_point()
	Origin.shift_to(0.0, 0.0, 0.0)


static func _noise(width: int, height: int) -> Image:
	return Image.create_from_data(width, height, false, Image.FORMAT_RGB8, Crypto.new().generate_random_bytes(width * height * 3))


static func _head_pose(at: Vector3, turn_deg: float) -> Transform3D:
	return Transform3D(Basis(Vector3.UP, deg_to_rad(turn_deg)) * Basis(Vector3.RIGHT, deg_to_rad(-8.0)), at)


static func _ground_faces() -> PackedVector3Array:
	var h := _GROUND_HALF_M
	return PackedVector3Array([Vector3(-h, 0.0, -h), Vector3(h, 0.0, -h), Vector3(h, 0.0, h), Vector3(-h, 0.0, -h), Vector3(h, 0.0, h),
		Vector3(-h, 0.0, h)])


func _entity(entity_id: String) -> Dictionary:
	return {"name": _MAST_NAME, "station": _MAST_STATION} if entity_id == _MAST_ID else {}


## The pick dispatcher's seam: the ray (render space, world-node frame) against the mast's sphere, solved in float64 from the ray's start
## taken to the base point. A hit answers as `main.pick_ray` does, its position base-relative.
func _pick(origin: Vector3, direction: Vector3) -> Dictionary:
	var start := Origin.render_to_base(origin)
	var ray := direction.normalized()
	var to_centre := Origin.diff64(PackedFloat64Array(_MAST), start)
	var along := to_centre[0] * ray.x + to_centre[1] * ray.y + to_centre[2] * ray.z
	var squared := to_centre[0] * to_centre[0] + to_centre[1] * to_centre[1] + to_centre[2] * to_centre[2] - along * along
	if along <= 0.0 or squared > _MAST_RADIUS_M * _MAST_RADIUS_M:
		return {}
	var t := along - sqrt(_MAST_RADIUS_M * _MAST_RADIUS_M - squared)
	return {"position": Origin.offset64(start, ray, t), "normal": -ray, "entity_id": _MAST_ID if _entity_hits else "",
		"kind": "object" if _entity_hits else "terrain", "distance": t}


func _fake_upload(method: String, params: Dictionary, blobs: Dictionary) -> IpcEnvelope:
	var chunk: PackedByteArray = blobs.get("png", PackedByteArray())
	_events.append("%s part %d sent" % [method, int(params["part"])])
	_parts.append(chunk.size())
	await get_tree().process_frame
	await get_tree().process_frame
	if _refuse_upload:
		_events.append("%s refused" % method)
		return ChecksFakes.envelope("err", {}, {"code": "E_INVALID", "key": "review.upload_part", "args": {}, "message": "refused"})
	_received.append_array(chunk)
	var last := int(params["part"]) == int(params["parts"]) - 1
	_events.append("%s part %d answered" % [method, int(params["part"])])
	if not last:
		return ChecksFakes.envelope("res", {"received": _received.size()})
	return ChecksFakes.envelope("res", {"sha256": _sha256(_received), "bytes": _received.size()})


func _fake_request(method: String, params: Dictionary) -> IpcEnvelope:
	_events.append(method)
	await get_tree().process_frame
	if method != "review.create":
		return ChecksFakes.envelope("res", {})
	if _refuse_create:
		return ChecksFakes.envelope("err", {}, {"code": "E_INVALID", "key": "review.bad_word", "args": {"field": "topic_type"},
			"message": "refused"})
	_created.append(params)
	return ChecksFakes.envelope("res", {"id": "5e0c7a2d-41b8-4f6a-9c3e-7d2a1b0f4e99"})


static func _sha256(bytes: PackedByteArray) -> String:
	var hashing := HashingContext.new()
	hashing.start(HashingContext.HASH_SHA256)
	hashing.update(bytes)
	return hashing.finish().hex_encode()


## Points the right hand's ray at `target` (base-relative, float64): the aim's direction in the tracking space is the world direction
## from the hand to the target, taken back through the rig's basis.
func _aim_at(target: PackedFloat64Array) -> void:
	var hand := _rig.tracking_to_world() * _AIM_AT
	var towards := Origin.local_of(target) - hand
	var local := (_rig.basis.inverse() * towards).normalized()
	var aim := Transform3D(Basis.looking_at(local, Vector3.UP), _AIM_AT)
	_mock.set_hand(XrInput.RIGHT, aim, aim)


func _pull() -> void:
	_mock.set_button(XrInput.RIGHT, &"trigger_click", true)
	_rig.advance(_DT)
	_tool.update()
	_mock.set_button(XrInput.RIGHT, &"trigger_click", false)
	_rig.advance(_DT)
	_tool.update()


## Markup on, the ray at the mast, the trigger.
func _mark_the_mast() -> void:
	_rig.panel().ui().button("Markup").pressed.emit()
	_aim_at(PackedFloat64Array(_MAST))
	_rig.advance(_DT)
	_pull()


func _choose(category: String, text_key: String) -> void:
	var page := _rig.panel().ui().markup_page()
	page.button_of(category).pressed.emit()
	page.button_of(text_key).pressed.emit()


## The world camera of the head now, as its truth: the anchor plus the head's offset turned by the rig's basis, summed in float64 and taken
## to (E, N, H); the view's direction and up turned by the rig's and the head's bases.
func _head_truth() -> Dictionary:
	var head := Origin.offset64(_rig.anchor(), _rig.basis * _rig.camera().position)
	var view := _rig.basis.orthonormalized() * _rig.camera().basis
	return {"position": _to_world(head), "direction": _world_dir(-view.z), "up": _world_dir(view.y)}


## A base-relative point (Godot axes) as (E, N, H): the base point added in float64.
static func _to_world(p: PackedFloat64Array) -> PackedFloat64Array:
	return PackedFloat64Array([p[0] + _BASE[0], _BASE[1] - p[2], p[1] + _BASE[2]])


static func _world_dir(v: Vector3) -> PackedFloat64Array:
	var unit := v.normalized()
	return PackedFloat64Array([unit.x, -unit.z, unit.y])


static func _distance(a: Variant, b: Variant) -> float:
	return sqrt((float(a[0]) - float(b[0])) ** 2 + (float(a[1]) - float(b[1])) ** 2 + (float(a[2]) - float(b[2])) ** 2)


func _assert_camera(camera: Dictionary, truth: Dictionary, tolerance_m: float) -> void:
	print("T-239: camera off by %.9f m, direction by %.9f, up by %.9f" % [_distance(camera["position"], truth["position"]),
		_distance(camera["direction"], truth["direction"]), _distance(camera["up"], truth["up"])])
	assert_float(_distance(camera["position"], truth["position"])).is_less(tolerance_m)
	assert_float(_distance(camera["direction"], truth["direction"])).is_less(_DIRECTION_TOLERANCE)
	assert_float(_distance(camera["up"], truth["up"])).is_less(_DIRECTION_TOLERANCE)


# --- contract 1.1 ---------------------------------------------------------------------------------------------------

## The trigger with Markup on keeps the hit as the pin in (E, N, H), the mast's id and kind, the head's pose and the left eye's picture;
## a pin is placed at the hit through the render origin, and the page asks for the category and the text, naming the mast at its station.
func test_the_trigger_keeps_the_hit_the_entity_the_head_and_the_picture() -> void:
	assert_float(Origin.length64(PackedFloat64Array(_MAST))).is_greater(14900.0)
	_mark_the_mast()
	assert_int(_tool.state()).is_equal(XrMarkupTool.State.PENDING)
	var pending := _tool.pending()
	var hit: PackedFloat64Array = pending["base"]
	assert_float(_distance(hit, _MAST)).is_equal_approx(_MAST_RADIUS_M, _MM)
	assert_float(_distance(pending["pin"], _to_world(hit))).is_less(1e-6)
	assert_str(String(pending["entity_id"])).is_equal(_MAST_ID)
	assert_str(String(pending["kind"])).is_equal("object")
	assert_float(_distance(pending["head"], Origin.offset64(_rig.anchor(), _rig.basis * _HEAD))).is_less(1e-6)
	assert_object(pending["image"]).is_same(_left)
	assert_bool(Origin.is_placed(_tool.pin())).is_true()
	assert_bool(_tool.pin().visible).is_true()
	assert_vector(_tool.pin().position).is_equal_approx(Origin.local_of(hit), Vector3.ONE * 1e-4)
	var page := _rig.panel().ui().markup_page()
	assert_bool(page.visible).is_true()
	assert_str(page.heading_text()).contains(_MAST_NAME).contains(Fmt.station(_MAST_STATION))
	# A second trigger while the markup is pending keeps the first.
	_pull()
	assert_float(_distance(_tool.pending()["base"], hit)).is_equal(0.0)


## With Markup off the trigger pins nothing.
func test_markup_off_pins_nothing() -> void:
	_aim_at(PackedFloat64Array(_MAST))
	_rig.advance(_DT)
	_pull()
	assert_int(_tool.state()).is_equal(XrMarkupTool.State.OFF)
	assert_bool(_tool.pending().is_empty()).is_true()
	assert_bool(_tool.pin().visible).is_false()


## Markup on switches measuring off; Measure on switches markups off and cancels a pending one. The panel marks Markup.
func test_markup_and_measure_exclude_each_other() -> void:
	var ui := _rig.panel().ui()
	ui.measure_pressed.emit()
	assert_bool(_rig.is_measuring()).is_true()
	ui.button("Markup").pressed.emit()
	assert_bool(_tool.is_on()).is_true()
	assert_bool(ui.is_markup_on()).is_true()
	assert_bool(_rig.is_measuring()).is_false()
	_aim_at(PackedFloat64Array(_MAST))
	_rig.advance(_DT)
	_pull()
	assert_bool(_rig.measure().point_a().is_empty()).is_true()
	ui.measure_pressed.emit()
	assert_bool(_rig.is_measuring()).is_true()
	assert_bool(_tool.is_on()).is_false()
	assert_bool(ui.is_markup_on()).is_false()
	assert_bool(_tool.pin().visible).is_false()
	assert_bool(ui.markup_page().visible).is_false()


# --- acceptance 1 (Cancel) ------------------------------------------------------------------------------------------

## Cancel removes the pin and closes the page, and sends nothing; Markup stays on.
func test_cancel_leaves_no_pin_and_sends_nothing() -> void:
	_mark_the_mast()
	_choose(XrMarkupTool.COMMENT, "markup.check_height")
	_rig.panel().ui().markup_page().button("Cancel").pressed.emit()
	await get_tree().process_frame
	assert_bool(_tool.pin().visible).is_false()
	assert_bool(Origin.is_placed(_tool.pin())).is_false()
	assert_bool(_rig.panel().ui().markup_page().visible).is_false()
	assert_bool(_tool.pending().is_empty()).is_true()
	assert_array(_events).is_empty()
	assert_int(_tool.state()).is_equal(XrMarkupTool.State.ARMED)


# --- acceptance 2 and mutants "the viewpoint taken at Save", "the camera's direction reversed" --------------------------

## The viewpoint is the head's pose at the trigger: the head moved 2 m and turned 45° before Save, and the render origin moved a few
## kilometres, change nothing. The position matches within 1 mm about 15 km out, and the directions within 1e-6. The lens is the left
## eye's: the mock's 96° vertical field of view and the aspect of its 104° × 96° frustum.
func test_the_viewpoint_is_the_pose_at_the_trigger() -> void:
	_mark_the_mast()
	var truth := _head_truth()
	_mock.set_head(_head_pose(_HEAD + Vector3(2.0, 0.0, 0.0), _HEAD_TURN_DEG + 45.0))
	_rig.advance(_DT)
	_tool.update()
	Origin.shift_to(_SHIFT[0] - 2600.0, _SHIFT[1] + 40.0, _SHIFT[2] + 3100.0)
	assert_float(_distance(_head_truth()["position"], truth["position"])).is_greater(1.9)
	_choose(XrMarkupTool.ISSUE, "markup.check_clearance")
	var topic_id := await _tool.save()
	assert_str(topic_id).is_not_empty()
	var camera: Dictionary = (_created[0]["viewpoint"] as Dictionary)["camera"]
	assert_str(String(camera["kind"])).is_equal(ReviewCamera.PERSPECTIVE)
	_assert_camera(camera, truth, _MM)
	assert_float(float(camera["field_of_view"])).is_equal_approx(MockXRInterface.FOV_V_DEG, 1e-6)


## [method ReviewCamera.from_pose] takes a base-relative float64 position: a shift of the render origin changes nothing.
func test_from_pose_is_independent_of_the_render_origin() -> void:
	var at := PackedFloat64Array([10601.25, 185.5, -10577.75])
	var basis := Basis(Vector3.UP, 0.7) * Basis(Vector3.RIGHT, -0.2)
	var before := ReviewCamera.from_pose(at, basis, 90.0, 1.2)
	Origin.shift_to(_SHIFT[0] + 4000.0, _SHIFT[1], _SHIFT[2] - 3000.0)
	var after := ReviewCamera.from_pose(at, basis, 90.0, 1.2)
	assert_float(_distance(before["position"], after["position"])).is_less(1e-9)
	assert_float(_distance(before["position"], _to_world(at))).is_less(1e-9)
	assert_float(_distance(before["direction"], _world_dir(-basis.z))).is_less(1e-7)
	assert_float(float(before["fov_deg"])).is_equal(90.0)
	assert_float(float(before["aspect"])).is_equal(1.2)
	assert_bool(ReviewCamera.to_wire(before).has("aspect")).is_false()


## The lens of a projection: an asymmetric frustum's vertical field of view is the sum of its two half-angles.
func test_the_lens_of_an_asymmetric_frustum() -> void:
	var near := 0.1
	var projection := Projection.create_frustum(-near * tan(deg_to_rad(50.0)), near * tan(deg_to_rad(40.0)),
		-near * tan(deg_to_rad(55.0)), near * tan(deg_to_rad(45.0)), near, 1000.0)
	var lens := XrMarkupTool.lens_of(projection)
	assert_float(float(lens["fov_deg"])).is_equal_approx(100.0, 1e-4)
	var aspect := (tan(deg_to_rad(50.0)) + tan(deg_to_rad(40.0))) / (tan(deg_to_rad(55.0)) + tan(deg_to_rad(45.0)))
	assert_float(float(lens["aspect"])).is_equal_approx(aspect, 1e-6)


# --- contract 1.3, acceptance 1 and 3; mutants "the component left out", "origin sent as app", "review.create sent before the upload
# has answered", "a part over 512 KiB", "the snapshot from the right eye" ------------------------------------------------

## Save uploads the picture kept since the trigger, in parts of at most 512 KiB, and only once the last part has answered sends one
## `review.create`: the title, the category, the text, the mast as the component and the viewpoint's selection, the pin, the snapshot's
## SHA-256, `origin: "vr"` and the author. The uploaded PNG is the left eye's picture scaled to 1 920 px wide.
func test_save_uploads_then_creates_the_topic() -> void:
	_mark_the_mast()
	var pin: PackedFloat64Array = _tool.pending()["pin"]
	_choose(XrMarkupTool.QUESTION, "markup.missing_element")
	_rig.panel().ui().markup_page().button("Save").pressed.emit()
	var topic_id: String = await _tool.finished
	assert_str(topic_id).is_not_empty()
	assert_int(_created.size()).is_equal(1)
	var create_at := _events.find("review.create")
	var last_answer := -1
	for index in _events.size():
		if _events[index].ends_with("answered"):
			last_answer = index
	assert_int(last_answer).is_greater_equal(0)
	assert_int(create_at).append_failure_message(str(_events)).is_greater(last_answer)
	assert_int(_events.count("review.create")).is_equal(1)
	# The parts.
	assert_int(_parts.size()).is_greater(1)
	for size in _parts:
		assert_int(size).is_less_equal(512 * 1024)
	assert_int(_received.size()).is_less_equal(SnapshotUpload.MAX_BYTES)
	var decoded := Image.new()
	assert_int(decoded.load_png_from_buffer(_received)).is_equal(OK)
	var expected := _left.duplicate() as Image
	expected.resize(1920, 1080, Image.INTERPOLATE_BILINEAR)
	assert_int(decoded.get_width()).is_equal(1920)
	assert_bool(decoded.get_data() == expected.get_data()).append_failure_message("the PNG is not the left eye's picture").is_true()
	# The command.
	var params := _created[0]
	assert_str(String(params["origin"])).is_equal("vr")
	assert_str(String(params["topic_type"])).is_equal("Question")
	assert_str(String(params["description"])).is_equal(XrMarkupTool.text_of("markup.missing_element"))
	assert_array(params["components"]).contains_exactly([_MAST_ID])
	var viewpoint: Dictionary = params["viewpoint"]
	assert_array(viewpoint["selected"]).contains_exactly([_MAST_ID])
	assert_str(String(viewpoint["snapshot"])).is_equal(_sha256(_received))
	assert_float(_distance(params["pin"], pin)).is_equal(0.0)
	assert_str(String(params["author"])).is_equal(_AUTHOR)
	var title := String(params["title"])
	assert_str(title).contains(XrMarkupTool.category_word(XrMarkupTool.QUESTION)).contains(XrMarkupTool.text_of("markup.missing_element"))
	assert_str(title).contains(_MAST_NAME).contains(Fmt.station(_MAST_STATION))
	# After Save: no pin, the page closed, Markup still on for the next one.
	assert_bool(_tool.pin().visible).is_false()
	assert_bool(_rig.panel().ui().markup_page().visible).is_false()
	assert_int(_tool.state()).is_equal(XrMarkupTool.State.ARMED)


## Contract 3: a hit without an entity (the terrain) makes a topic with no component and no selection; the pin is still kept.
func test_a_hit_without_an_entity_makes_a_topic_without_a_component() -> void:
	_entity_hits = false
	_mark_the_mast()
	var pin: PackedFloat64Array = _tool.pending()["pin"]
	assert_str(_rig.panel().ui().markup_page().heading_text()).is_equal(tr("New markup here"))
	_choose(XrMarkupTool.COMMENT, "markup.note_for_later")
	assert_str(await _tool.save()).is_not_empty()
	var params := _created[0]
	assert_array(params["components"]).is_empty()
	assert_array((params["viewpoint"] as Dictionary)["selected"]).is_empty()
	assert_float(_distance(params["pin"], pin)).is_equal(0.0)
	assert_str(String(params["title"])).is_equal(tr("%s: %s") % [XrMarkupTool.category_word(XrMarkupTool.COMMENT),
		XrMarkupTool.text_of("markup.note_for_later")])


## A context feature's own id, which is not an entity id, is no component.
func test_an_id_that_is_not_an_entity_is_no_component() -> void:
	assert_bool(_tool.is_entity(_MAST_ID)).is_true()
	assert_bool(_tool.is_entity(_MAST_ID.replace("-", ""))).is_true()
	assert_bool(_tool.is_entity("way/123456")).is_false()
	assert_bool(_tool.is_entity("")).is_false()


## A trigger whose picture could not be read makes a topic whose viewpoint has no snapshot; nothing is uploaded.
func test_no_picture_makes_a_viewpoint_without_a_snapshot() -> void:
	_picture_missing = true
	_mark_the_mast()
	_choose(XrMarkupTool.ISSUE, "markup.conflict")
	assert_str(await _tool.save()).is_not_empty()
	assert_array(_parts).is_empty()
	assert_object((_created[0]["viewpoint"] as Dictionary)["snapshot"]).is_null()


# --- acceptance 4 ---------------------------------------------------------------------------------------------------

## A refused upload sends no `review.create`, removes the pin and shows its key's sentence on the page.
func test_a_refused_upload_sends_no_create() -> void:
	_refuse_upload = true
	_mark_the_mast()
	_choose(XrMarkupTool.ISSUE, "markup.looks_wrong")
	assert_str(await _tool.save()).is_empty()
	assert_bool(_events.has("review.create")).is_false()
	assert_array(_created).is_empty()
	assert_str(_tool.error_key()).is_equal(XrMarkupTool.UPLOAD_FAILED)
	assert_bool(_tool.pin().visible).is_false()
	assert_bool(Origin.is_placed(_tool.pin())).is_false()
	var page := _rig.panel().ui().markup_page()
	assert_bool(page.visible).is_true()
	assert_str(page.status_text()).contains(XrMarkupTool.reason_text(XrMarkupTool.UPLOAD_FAILED))
	assert_bool(page.button("Save").disabled).is_true()
	page.button("Cancel").pressed.emit()
	assert_bool(page.visible).is_false()
	assert_int(_tool.state()).is_equal(XrMarkupTool.State.ARMED)


## A refused `review.create` leaves no pin and no topic, and shows the backend's key on the page through [Messages].
func test_a_refused_create_leaves_no_pin_and_no_topic() -> void:
	_refuse_create = true
	_mark_the_mast()
	_choose(XrMarkupTool.ISSUE, "markup.check_position")
	assert_str(await _tool.save()).is_empty()
	assert_array(_created).is_empty()
	assert_str(_tool.error_key()).is_equal("review.bad_word")
	assert_bool(_tool.pin().visible).is_false()
	assert_bool(Origin.is_placed(_tool.pin())).is_false()
	var page := _rig.panel().ui().markup_page()
	assert_str(page.status_text()).is_equal(_tool.error_text()).is_not_empty()
	assert_str(page.status_text()).contains(Messages.of_error({"key": "review.bad_word", "args": {"field": "topic_type"},
		"message": "refused"}))


# --- the table-top --------------------------------------------------------------------------------------------------

## On the table at 1:500 the ray is cast in the scaled world frame: the pin is at the mast within 50 mm, keeps its size in the room, and
## the viewpoint is the head mapped from the room into the world.
func test_on_the_table_the_markup_is_in_the_world_frame() -> void:
	assert_bool(_rig.set_mode(XrRig.Mode.TABLE)).is_true()
	assert_float(_rig.table_mode().denominator()).is_equal(500.0)
	_mark_the_mast()
	assert_int(_tool.state()).append_failure_message("the ray met no mast on the table").is_equal(XrMarkupTool.State.PENDING)
	var hit: PackedFloat64Array = _tool.pending()["base"]
	assert_float(_distance(hit, _MAST)).is_equal_approx(_MAST_RADIUS_M, _TABLE_TOLERANCE_M)
	_tool.update()
	assert_float(_tool.pin().scale.x).is_equal(500.0)
	var table := _rig.table_mode()
	var head_room := table.room() * _rig.camera().transform
	var at := table.gesture().room_to_world64(PackedFloat64Array([head_room.origin.x, head_room.origin.y, head_room.origin.z]))
	var view := Basis(Vector3.UP, -table.yaw()) * head_room.basis
	var truth := {"position": _to_world(at), "direction": _world_dir(-view.z), "up": _world_dir(view.y)}
	_choose(XrMarkupTool.ISSUE, "markup.check_clearance")
	assert_str(await _tool.save()).is_not_empty()
	_assert_camera((_created[0]["viewpoint"] as Dictionary)["camera"], truth, _TABLE_TOLERANCE_M)
	_rig.set_mode(XrRig.Mode.WALK)
	_tool.update()
	assert_float(_tool.pin().scale.x).is_equal(1.0)

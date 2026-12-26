extends GdUnitTestSuite
## VR markups against the real backend (T-239, acceptance 1, 5 and 6; ADR 0026 §6). The fixture is T-231 A's `kralupy_smoke` recipe,
## with its catenary array, built twice by the CLI through `uv run` before Godot starts: `tools/run_client_tests.py` names the folder
## in `COYPU_TEST_SMOKE_PROJECTS`. The first build is opened; a [XrRig] through [MockXRInterface] points at one mast, whose place comes
## from the backend's attach points, through a pick seam (masts have no pointing collision, and a headless run draws no scene); the left
## eye's picture is a seam. The markup tool, the topics' session and the markers are the app's own, over the real backend.
##
## - Acceptance 1: the trigger, a category and a text, Save: `review.list` shows one topic with `origin: "vr"` and the mast as its
##   component; `review.get` shows its viewpoint (the head at the trigger), its pin and its snapshot, the left eye's picture. Cancel
##   leaves no topic and no pin.
## - Acceptance 6: a topic made by another request appears as a marker at its pin after the one `document.changed` it causes, with one
##   read of the list; a deleted one disappears.
## - Acceptance 5, last: the markup is exported to BCF, the second build (the same seeded ids) is opened and the BCF imported there: one
##   topic, whose component is that mast's entity, with its viewpoint and its snapshot.
##
## `after()` shuts the backend down and drops the Session's caches (F189).

const _Main := preload("res://scene/main.gd")
const _PROJECTS_VARIABLE := "COYPU_TEST_SMOKE_PROJECTS"
const _PROJECT_A := "kralupy_smoke_a.coypub"
const _PROJECT_B := "kralupy_smoke_b.coypub"
const _READY_TIMEOUT_SEC := 60.0
const _OPEN_TIMEOUT_SEC := 120.0
const _WAIT_SEC := 30.0
const _DT := 1.0 / 90.0
const _GENERATOR_NAME := "catenary"
const _MAST_RADIUS_M := 1.5
## The viewer stands this far from the mast, on the ground at the mast's foot, and the render origin is shifted next to it.
const _STAND_OFF := Vector3(9.0, 0.0, 12.0)
const _HEAD := Vector3(0.05, 1.7, 0.1)
const _AIM_AT := Vector3(0.25, 1.3, -0.3)
const _MM := 0.001
const _AUTHOR := "VR reviewer"

var _ready_ok := false
var _base := PackedFloat64Array([0.0, 0.0, 0.0])  # the open project's base point (E, N, H)
var _folder := ""
var _mast_id := ""
var _mast_at := PackedFloat64Array()  # base-relative float64
var _foot := PackedFloat64Array()
var _entities := {}  # id -> {name, station}
var _left: Image
var _right: Image
var _mock: MockXRInterface
var _world: Node3D
var _rig: XrRig
var _tool: XrMarkupTool
var _markers: XrTopicMarkers
var _review: ReviewSession


func before() -> void:
	var projects := OS.get_environment(_PROJECTS_VARIABLE)
	if projects.is_empty() or not FileAccess.file_exists(projects.path_join(_PROJECT_A)):
		return
	_folder = projects
	Backend.start()
	if not await LiveMarkup.wait_ready(_READY_TIMEOUT_SEC):
		return
	if not await _open(_PROJECT_A):
		return
	var listed := await Backend.request("object.list", {})
	for item: Variant in listed.result.get("objects", []):
		var entry: Dictionary = item
		var placement: Dictionary = entry.get("placement", {})
		_entities[String(entry["id"])] = {"name": String(entry.get("name", "")), "station": placement.get("s")}
		if _mast_id.is_empty() and String(entry.get("name", "")) == _GENERATOR_NAME and entry.get("generator") != null:
			_mast_id = String(entry["id"])
	if _mast_id.is_empty():
		return
	var got := await Backend.request("object.get", {"id": _mast_id})
	var points: Array = got.result.get("attach_points", [])
	if points.is_empty():
		return
	var lowest := INF
	var sum := PackedFloat64Array([0.0, 0.0, 0.0])
	for point: Dictionary in points:
		var at := Origin.to_base64(float(point["e"]), float(point["n"]), float(point["h"]))
		for axis in 3:
			sum[axis] += at[axis]
		lowest = minf(lowest, at[1])
	var count := float(points.size())
	_mast_at = PackedFloat64Array([sum[0] / count, sum[1] / count, sum[2] / count])
	_foot = PackedFloat64Array([_mast_at[0], lowest, _mast_at[2]])
	_left = LiveMarkup.noise(2400, 1350)
	_right = LiveMarkup.noise(2400, 1350)
	_ready_ok = true
	print("T-239 live: mast %s at %.3f m from the base point, %d attach points" % [_mast_id.left(8), Origin.length64(_mast_at),
		points.size()])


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
	var stand := Origin.offset64(_foot, _STAND_OFF)
	Origin.shift_to(stand[0] + 3.0, stand[1], stand[2] - 2.0)
	_mock = MockXRInterface.register(true)
	_mock.set_head(Transform3D(Basis(Vector3.UP, deg_to_rad(15.0)), _HEAD))
	_world = Node3D.new()
	_world.name = "World"
	add_child(_world)
	Origin.bind_world(_world)
	_rig = XrRig.new()
	_world.add_child(_rig)
	_rig.set_pick_ray(_pick)
	_rig.place_at(stand, atan2(_STAND_OFF.x, _STAND_OFF.z))
	_review = ReviewSession.new()
	add_child(_review)
	_review.set_author(_AUTHOR)
	var snapshot := EyeSnapshot.new()
	snapshot.use_seams(func(layer: int) -> Image: return _left if layer == 0 else _right, func() -> Image: return null)
	_tool = XrMarkupTool.new()
	_world.add_child(_tool)
	_tool.setup(_rig, snapshot, func() -> ReviewSession: return _review, func(entity_id: String) -> Dictionary:
		return _entities.get(entity_id, {}))
	_markers = XrTopicMarkers.new()
	_world.add_child(_markers)
	_markers.set_rig(_rig)
	_markers.bind_session(_review)


func after_test() -> void:
	if not _ready_ok:
		return
	for node: Node in [_world, _review]:
		if is_instance_valid(node):
			node.free()
	Origin.bind_world(null)
	MockXRInterface.unregister()
	Origin.shift_to(0.0, 0.0, 0.0)
	await LiveMarkup.clear_topics()


func _ready_or_fail() -> bool:
	assert_str(_folder).append_failure_message("%s names no built kralupy_smoke projects: run the suite through tools/run_client_tests.py"
		% _PROJECTS_VARIABLE).is_not_empty()
	assert_bool(_ready_ok).append_failure_message("the kralupy_smoke project with its masts was not opened").is_true()
	return _ready_ok


func _open(file_name: String) -> bool:
	var base := await LiveMarkup.open_project(_folder.path_join(file_name), _OPEN_TIMEOUT_SEC)
	if base.is_empty():
		return false
	_base = base
	return true


## The pick seam: the ray (render space, world-node frame) against a sphere about the mast's attach points, solved in float64.
func _pick(origin: Vector3, direction: Vector3) -> Dictionary:
	var start := Origin.render_to_base(origin)
	var ray := direction.normalized()
	var to_centre := Origin.diff64(_mast_at, start)
	var along := to_centre[0] * ray.x + to_centre[1] * ray.y + to_centre[2] * ray.z
	var squared := to_centre[0] * to_centre[0] + to_centre[1] * to_centre[1] + to_centre[2] * to_centre[2] - along * along
	if along <= 0.0 or squared > _MAST_RADIUS_M * _MAST_RADIUS_M:
		return {}
	var t := along - sqrt(_MAST_RADIUS_M * _MAST_RADIUS_M - squared)
	return {"position": Origin.offset64(start, ray, t), "normal": -ray, "entity_id": _mast_id, "kind": "object", "distance": t}


## The world camera of the head now, as its truth: the rig's float64 anchor plus the head turned by the rig's basis, with the project's
## base point added here in float64 (not through Origin), and the view's direction and up in (E, N, H) axes.
func _head_truth() -> Dictionary:
	var head := Origin.offset64(_rig.anchor(), _rig.basis * _rig.camera().position)
	var view := _rig.basis.orthonormalized() * _rig.camera().basis
	var forward := (-view.z).normalized()
	var top := view.y.normalized()
	return {"position": PackedFloat64Array([head[0] + _base[0], _base[1] - head[2], head[1] + _base[2]]),
		"direction": PackedFloat64Array([forward.x, -forward.z, forward.y]), "up": PackedFloat64Array([top.x, -top.z, top.y])}


## Markup on, the ray at the mast, the trigger, a category and a text: the page is ready for Save.
func _mark_the_mast(category: String, text_key: String) -> void:
	LiveMarkup.mark(_rig, _mock, _tool, _mast_at, _AIM_AT, _DT, category, text_key)


func _save() -> String:
	return await LiveMarkup.save(_rig, _tool)


func _until(condition: Callable) -> bool:
	var elapsed := 0.0
	while not bool(condition.call()) and elapsed < _WAIT_SEC:
		await get_tree().process_frame
		elapsed += maxf(get_process_delta_time(), 0.001)
	return bool(condition.call())


# --- acceptance 1 ---------------------------------------------------------------------------------------------------

## A markup on a mast is a review topic: `origin: "vr"`, the mast as its component, the category and the text; its viewpoint is the head
## at the trigger, its pin the hit, and its snapshot the left eye's picture, scaled to 1 920 px wide.
func test_a_markup_on_a_mast_is_a_vr_topic() -> void:
	if not _ready_or_fail():
		return
	_mark_the_mast(XrMarkupTool.ISSUE, "markup.check_clearance")
	assert_int(_tool.state()).append_failure_message("the ray met no mast").is_equal(XrMarkupTool.State.PENDING)
	var pending := _tool.pending()
	var truth := _head_truth()
	var topic_id := await _save()
	assert_str(topic_id).append_failure_message("the markup was not saved: %s" % _tool.error_text()).is_not_empty()
	var listed := await Backend.request("review.list", {})
	var topics: Array = listed.result.get("topics", [])
	assert_int(topics.size()).is_equal(1)
	var summary: Dictionary = topics[0]
	assert_str(String(summary["origin"])).is_equal("vr")
	assert_str(String(summary["topic_type"])).is_equal("Issue")
	assert_str(String(summary["title"])).contains(XrMarkupTool.text_of("markup.check_clearance")).contains(_GENERATOR_NAME)
	var got := await Backend.request("review.get", {"id": String(summary["id"])})
	var topic := got.result
	assert_array(topic["components"]).contains_exactly([_mast_id])
	assert_str(String(topic["description"])).is_equal(XrMarkupTool.text_of("markup.check_clearance"))
	assert_str(String(topic["author"])).is_equal(_AUTHOR)
	assert_float(LiveMarkup.distance(topic["pin"], pending["pin"])).is_less(1e-6)
	var viewpoint: Dictionary = (topic["viewpoints"] as Array)[0]
	assert_array(viewpoint["selected"]).contains_exactly([_mast_id])
	var camera: Dictionary = viewpoint["camera"]
	print("T-239 live: the topic's camera is off the head at the trigger by %.9f m" % LiveMarkup.distance(camera["position"], truth["position"]))
	assert_float(LiveMarkup.distance(camera["position"], truth["position"])).is_less(_MM)
	assert_float(LiveMarkup.distance(camera["direction"], truth["direction"])).is_less(1e-6)
	var sha := String(viewpoint["snapshot"])
	var fetched := await Backend.request("review.snapshot", {"sha256": sha})
	var png: PackedByteArray = fetched.blobs.get("png", PackedByteArray())
	assert_str(LiveMarkup.sha256(png)).is_equal(sha)
	var decoded := Image.new()
	assert_int(decoded.load_png_from_buffer(png)).is_equal(OK)
	var expected := _left.duplicate() as Image
	expected.resize(1920, 1080, Image.INTERPOLATE_BILINEAR)
	assert_bool(decoded.get_data() == expected.get_data()).append_failure_message("the snapshot is not the left eye's").is_true()
	assert_bool(_tool.pin().visible).is_false()


## Cancel leaves no topic and no pin.
func test_cancel_leaves_no_topic_and_no_pin() -> void:
	if not _ready_or_fail():
		return
	_mark_the_mast(XrMarkupTool.COMMENT, "markup.note_for_later")
	assert_bool(_tool.pin().visible).is_true()
	_rig.panel().ui().markup_page().button("Cancel").pressed.emit()
	assert_bool(_tool.pin().visible).is_false()
	assert_bool(Origin.is_placed(_tool.pin())).is_false()
	var listed := await Backend.request("review.list", {})
	assert_array(listed.result.get("topics", [])).is_empty()


# --- acceptance 6 ---------------------------------------------------------------------------------------------------

## A topic made on the desktop (another request) appears as a marker at its pin after the one change it makes, with one read of the
## list; deleted, it disappears.
func test_a_desktop_topic_appears_and_disappears_as_a_marker() -> void:
	if not _ready_or_fail():
		return
	await _markers.set_shown(true)
	await _review.refresh()
	assert_int(_markers.marker_count()).is_equal(0)
	var pin := Origin.from_render64(Origin.diff64(Origin.offset64(_mast_at, Vector3(2.0, 1.0, -3.0)), Origin.render_origin()))
	var reads := _review.reads()
	var created := await Backend.request("review.create", {"title": "Desktop topic", "topic_type": "Comment", "pin": Array(pin)})
	assert_str(created.type).append_failure_message(str(created.error)).is_equal("res")
	var topic_id := String(created.result["id"])
	assert_bool(await _until(func() -> bool: return _markers.marker(topic_id) != null)).append_failure_message(
		"no marker for the desktop topic").is_true()
	assert_int(_review.reads() - reads).is_equal(1)
	var marker := _markers.marker(topic_id)
	assert_vector(marker.position).is_equal_approx(Origin.local_of(Origin.to_base64(pin[0], pin[1], pin[2])), Vector3.ONE * 1e-3)
	var deleted := await Backend.request("review.delete", {"ids": [topic_id]})
	assert_str(deleted.type).is_equal("res")
	assert_bool(await _until(func() -> bool: return _markers.marker(topic_id) == null)).append_failure_message(
		"the deleted topic's marker stayed").is_true()


# --- the tour's chapter (T-325) -----------------------------------------------------------------------------------------

## What the app offers the tour to mark are the project's masts: a frame round the pole's foot, whose middle a ray picks as that mast.
func test_the_app_offers_the_projects_masts_to_the_tour() -> void:
	if not _ready_or_fail():
		return
	var layer: ObjectLayer = auto_free(ObjectLayer.new())
	_world.add_child(layer)
	layer.setup(Backend.request, ObjectMeshes.new(Backend.request), func(_ref: String) -> String: return "structure_part")
	await layer.refresh()
	assert_bool(await _until(func() -> bool: return not layer.box_of(_mast_id).is_empty())).is_true()
	var offered := _Main.xr_tour_objects_in(layer, _mast_at)
	assert_int(offered.size()).is_greater(0)
	if offered.is_empty():
		return
	var middle: PackedFloat64Array = offered[0]["at"]
	var from := Origin.local_of(Origin.offset64(middle, Vector3(6.0, 1.0, 5.0)))
	var hit := layer.pick_ray(from, (Origin.local_of(middle) - from).normalized(), 50.0)
	assert_str(String(hit.get("id", ""))).is_equal(String(offered[0]["id"]))


## The tour's chapter on markups with the user's own hands: the framed mast, a kind and a text, Save. The topic is in the project, its
## marker stands at the mast, and the tour deletes it again.
func test_the_tours_markup_is_a_topic_and_is_deleted_again() -> void:
	if not _ready_or_fail():
		return
	await _markers.set_shown(true)
	var project := await Backend.request("project.get", {})
	var line := await Session.fetch_alignment_table(String((project.result["alignments"] as Array)[0]["alignment_id"]))
	_rig.bind_subject(null, null, line)
	var user := TourUser.new(_rig, _mock, get_tree())
	user.after_frame = _tool.update
	var tour := _rig.tour()
	var height := _mast_at[1] - _foot[1]
	tour.setup(_tool, func() -> ReviewSession: return _review, func(_at: PackedFloat64Array) -> Array:
		return [{"id": _mast_id, "at": _mast_at, "size": Vector3(2.0, 2.0 * height, 2.0), "basis": Basis()}], Callable())
	user.rest()
	user.look(0.0, 0.0)
	tour.start(_rig, XrTourChapters.Chapter.REMARK)
	user.frames(5)
	assert_bool(await user.follow_hint("Markup")).is_true()
	user.go_on()
	assert_int(tour.step()).is_equal(XrTourChapters.Step.MARK)
	user.close_panel()
	user.aim_at(user.tracking_of(_mast_at))
	user.frames(1)
	user.pull()
	user.rest()
	user.go_on()
	assert_int(tour.step()).is_equal(XrTourChapters.Step.FILL)
	var page := _rig.panel().ui().markup_page()
	if not _rig.panel().visible:
		user.hold(user.holding(), &"by_button")
	assert_bool(await user.press_on(_rig.panel(), page.button_of(XrMarkupTool.COMMENT))).is_true()
	assert_bool(await user.press_on(_rig.panel(), page.button_of("markup.note_for_later"))).is_true()
	user.go_on()
	assert_int(tour.step()).is_equal(XrTourChapters.Step.SAVE)
	assert_bool(await user.press_on(_rig.panel(), page.button("Save"))).is_true()
	assert_bool(await _until(func() -> bool: return not tour.steps().remarks().is_empty())).is_true()
	var topic := tour.steps().remarks()[-1]
	user.go_on()
	assert_int(tour.step()).is_equal(XrTourChapters.Step.SEE)
	var listed: Array = (await Backend.request("review.list", {})).result.get("topics", [])
	assert_int(listed.size()).is_equal(1)
	assert_str(String(listed[0]["id"])).is_equal(topic)
	assert_bool(await _until(func() -> bool: return _markers.marker(topic) != null)).is_true()
	assert_bool(await user.press_action(&"delete")).is_true()
	assert_bool(await _until(func() -> bool: return _markers.marker(topic) == null)).is_true()
	assert_array((await Backend.request("review.list", {})).result.get("topics", [])).is_empty()
	user.go_on()
	assert_bool(tour.is_chapter_done()).is_true()
	assert_bool(_tool.is_on()).is_false()


# --- acceptance 5 ---------------------------------------------------------------------------------------------------

## The acceptance of ADR 0026 §6: a VR markup on a mast, exported to BCF, opens in a fresh build of the same recipe as one topic on that
## mast's entity, with its viewpoint and its snapshot.
func test_z_the_markup_opens_as_a_bcf_issue_on_the_mast_in_a_fresh_project() -> void:
	if not _ready_or_fail():
		return
	_mark_the_mast(XrMarkupTool.ISSUE, "markup.conflict")
	var topic_id := await _save()
	assert_str(topic_id).append_failure_message("the markup was not saved: %s" % _tool.error_text()).is_not_empty()
	var made := (await Backend.request("review.get", {"id": topic_id})).result
	var made_viewpoint: Dictionary = (made["viewpoints"] as Array)[0]
	var path := ProjectSettings.globalize_path("user://").path_join("t239_markup_%d.bcf" % Time.get_ticks_usec())
	var exported := await _review.export_bcf(path, null, false, true)
	assert_str(exported.type).append_failure_message(str(exported.error)).is_equal("res")
	assert_int(int(exported.result["topics"])).is_equal(1)
	assert_int(int(exported.result["snapshots"])).is_equal(1)
	assert_bool(await _open(_PROJECT_B)).append_failure_message("the fresh build did not open").is_true()
	assert_array((await Backend.request("review.list", {})).result.get("topics", [])).is_empty()
	var imported := await _review.import_bcf(path)
	assert_str(imported.type).append_failure_message(str(imported.error)).is_equal("res")
	assert_int(int(imported.result["topics_added"])).is_equal(1)
	assert_int(int(imported.result["unresolved_components"])).is_equal(0)
	var listed: Array = (await Backend.request("review.list", {})).result.get("topics", [])
	assert_int(listed.size()).is_equal(1)
	var topic := (await Backend.request("review.get", {"id": String(listed[0]["id"])})).result
	assert_array(topic["components"]).contains_exactly([_mast_id])
	assert_array(topic["unresolved_global_ids"]).is_empty()
	assert_str(String(topic["topic_type"])).is_equal("Issue")
	var viewpoint: Dictionary = (topic["viewpoints"] as Array)[0]
	assert_array(viewpoint["selected"]).contains_exactly([_mast_id])
	assert_str(String(viewpoint["snapshot"])).is_equal(String(made_viewpoint["snapshot"]))
	var camera: Dictionary = viewpoint["camera"]
	assert_float(LiveMarkup.distance(camera["position"], (made_viewpoint["camera"] as Dictionary)["position"])).is_less(_MM)
	print("T-239 live: the BCF topic on mast %s opened in the fresh build, %d unresolved" % [_mast_id.left(8),
		int(imported.result["unresolved_components"])])
	DirAccess.remove_absolute(path)

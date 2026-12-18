extends GdUnitTestSuite
## Review topics against the real backend (T-230, acceptance criteria 2 to 5). The Kralupy LandXML is imported into a new project, its
## longest alignment is derived into a design, a catenary mast array is placed on it and the example rules are active. A [ReviewEditor]
## runs over a [CameraManager] in a SubViewport; the picture is a seam (a headless run draws nothing), the camera, the backend and the
## files are real. `after()` shuts the backend down and drops the Session's caches (F189).

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _MAST := "catenary_mast_h"
const _MODE := "heavy_rail"
const _SPACING_M := 50.0
const _WAIT_SEC := 30.0
const _SIZE := Vector2i(1280, 720)
const _POSITION_TOLERANCE_M := 1e-3
const _ANGLE_TOLERANCE_DEG := 0.01
const _ISO_TIME := "\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(\\.\\d+)?(Z|[+-]\\d{2}:\\d{2})?"

var _design_id := ""
var _masts: Array[String] = []
var _mast_at := PackedFloat64Array()
var _ahead := Vector3.FORWARD
var _picture: Image
var _folder := ""
var _world: SubViewport
var _manager: CameraManager
var _editor: ReviewEditor


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	if (await Backend.request("project.new", {})).type != "res":
		return
	var xml := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await Backend.request("import.landxml", {"path": xml})
	if imported.type != "res":
		return
	var alignment_id := ""
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		if float(entry.get("length", 0.0)) > longest and not bool(entry.get("design", false)):
			longest = float(entry.get("length", 0.0))
			alignment_id = String(entry.get("alignment_id", ""))
	var project := await Backend.request("project.get", {})
	var base: Dictionary = project.result.get("base_point", {}) if project.result.get("base_point") != null else {}
	Origin.set_base_point(float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0)))
	var derived := await Backend.request("design.derive", {"alignment_id": alignment_id})
	if derived.type != "res" or not bool(derived.result.get("stored", false)):
		return
	var design := String(derived.result.get("design_id", ""))
	var table := await Backend.request("alignment.frame_table", {"alignment_id": design, "spacing_m": 5.0})
	var stations: PackedFloat32Array = table.blobs.get("station", PackedFloat32Array())
	var positions: PackedVector3Array = table.blobs.get("position", PackedVector3Array())
	if stations.size() < 4:
		return
	var s_from := ceilf(float(stations[0]) / 10.0) * 10.0 + 500.0
	var row := stations.bsearch(s_from)
	_mast_at = PackedFloat64Array([positions[row].x, positions[row].y, positions[row].z])
	_ahead = (positions[row + 1] - positions[row]).normalized()
	var spec := {"kind": "array", "alignment": design, "s_from": s_from, "s_to": s_from + _SPACING_M * 5.0, "spacing": _SPACING_M,
		"offset_y": 3.5}
	if (await Backend.request("generator.create", {"kind": "array", "ref": _MAST, "spec": spec})).type != "res":
		return
	var listed := await Backend.request("object.list", {})
	for item: Variant in listed.result.get("objects", []):
		_masts.append(String(item.get("id", "")))
	var packs := await Backend.request("rules.list", {})
	for pack: Dictionary in packs.result.get("packs", []):
		if String(pack.get("source", "")) == "builtin" and (pack.get("modes", []) as Array).has(_MODE):
			await Backend.request("rules.set_active", {"mode": _MODE, "hash": String(pack["hash"])})
	_picture = Image.create_from_data(320, 180, false, Image.FORMAT_RGB8, Crypto.new().generate_random_bytes(320 * 180 * 3))
	_folder = ProjectSettings.globalize_path("user://").path_join("t230_review_live_%d" % Time.get_ticks_usec())
	DirAccess.make_dir_recursive_absolute(_folder)
	_design_id = design
	print("T-230 live: design %s, %d masts from %.1f m, base point (%.1f, %.1f, %.1f)" % [design.left(8), _masts.size(), s_from,
		float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0))])


func after() -> void:
	SnapshotUpload.reset_seams()
	Backend.shutdown()
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.clear_base_point()
	Session.selection().clear()
	Session._drop_project_caches()


func before_test() -> void:
	SnapshotUpload.use_seams(func(_viewport: Viewport) -> Image: return _picture, func() -> void: await get_tree().process_frame,
		Callable())
	_world = SubViewport.new()
	_world.size = _SIZE
	_world.own_world_3d = true
	add_child(_world)
	_manager = CameraManager.new()
	_manager.follow_enabled = false
	_world.add_child(_manager)
	_editor = ReviewEditor.new()
	add_child(_editor)
	_editor.setup(null, _world, null)
	_editor.set_camera_manager(_manager)
	_editor.set_component_source(func(entity_id: String) -> Dictionary:
		return {"kind": SelectionState.KIND_OBJECT, "name": "Mast %d" % (_masts.find(entity_id) + 1), "position": null} \
			if _masts.has(entity_id) else {})


func after_test() -> void:
	_editor.queue_free()
	_world.queue_free()
	await get_tree().process_frame
	await _clear_topics()


func _ready_or_skip() -> bool:
	assert_str(_design_id).append_failure_message("the Kralupy project with its masts was not built").is_not_empty()
	assert_int(_masts.size()).is_greater_equal(2)
	return not _design_id.is_empty() and _masts.size() >= 2


func _clear_topics() -> void:
	var listed := await Backend.request("review.list", {})
	var ids: Array = []
	for item: Variant in listed.result.get("topics", []):
		ids.append(String(item.get("id", "")))
	if not ids.is_empty():
		await Backend.request("review.delete", {"ids": ids})


func _until(condition: Callable) -> bool:
	var elapsed := 0.0
	while not bool(condition.call()) and elapsed < _WAIT_SEC:
		await get_tree().process_frame
		elapsed += get_process_delta_time()
	return bool(condition.call())


func _orbit() -> OrbitCamera:
	return _manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera


## Stands the orbit camera `back` metres behind and `up` metres above the first mast, `side` metres to its left, looking at the mast.
func _look_at_masts(back: float, up: float, side: float) -> void:
	var left := Vector3.UP.cross(_ahead).normalized()
	var eye := Origin.offset64(_mast_at, -_ahead * back + Vector3.UP * up + left * side)
	var target := Origin.offset64(_mast_at, Vector3.UP * 4.0)
	_manager.set_mode(CameraManager.Mode.ORBIT)
	_orbit().look_from(eye, Origin.vector_of(Origin.diff64(target, eye)))
	_orbit().update(0.016)


static func _sha256(bytes: PackedByteArray) -> String:
	var hashing := HashingContext.new()
	hashing.start(HashingContext.HASH_SHA256)
	hashing.update(bytes)
	return hashing.finish().hex_encode()


static func _distance(a: PackedFloat64Array, b: PackedFloat64Array) -> float:
	return sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


static func _angle_deg(a: PackedFloat64Array, b: PackedFloat64Array) -> float:
	return rad_to_deg(Vector3(a[0], a[1], a[2]).normalized().angle_to(Vector3(b[0], b[1], b[2]).normalized()))


func _topic_titled(title: String) -> Dictionary:
	for item: Dictionary in _editor.session().topics():
		if String(item.get("title", "")) == title:
			return item
	return {}


## Every entry of a BCF archive, its text with the export's moment of writing taken out.
static func _entries(path: String, without_times: bool) -> Dictionary:
	var reader := ZIPReader.new()
	if reader.open(path) != OK:
		return {}
	var times := RegEx.create_from_string(_ISO_TIME)
	var found := {}
	for name: String in reader.get_files():
		var bytes := reader.read_file(name)
		found[name] = times.sub(bytes.get_string_from_utf8(), "<time>", true) if without_times and name.ends_with(".bcf") else bytes
	reader.close()
	return found


# --- acceptance criteria 2 and 3 ------------------------------------------------------------------------------------

## Add topic with two masts, Go to viewpoint after the camera moved, a comment, the export, the delete and the import: the topic is back
## with its comment, its components resolved and its snapshot byte for byte; the hash the backend answered is the picture's.
func test_a_topic_round_trips_through_a_bcf_file() -> void:
	if not _ready_or_skip():
		return
	_look_at_masts(60.0, 12.0, 8.0)
	var taken := ReviewCamera.from_godot(_manager.active_camera())
	assert_bool(await _editor.take_view(PackedStringArray([_masts[0], _masts[1]]))).is_true()
	var png: PackedByteArray = _editor.taken_view()["png"]
	var created := await _editor.create_topic({"title": "Masts 1 and 2 against the bridge", "topic_type": "Issue", "priority": "High",
		"labels": ["clearance"]})
	assert_str(created.type).append_failure_message(str(created.error)).is_equal("res")
	var topic := _editor.session().topic()
	assert_array(topic["components"]).contains_exactly([_masts[0], _masts[1]])
	var viewpoint: Dictionary = (topic["viewpoints"] as Array)[0]
	assert_str(String(viewpoint["snapshot"])).append_failure_message("acceptance criterion 2: the backend's hash").is_equal(_sha256(png))

	_look_at_masts(400.0, 150.0, -90.0)
	var moved := ReviewCamera.from_godot(_manager.active_camera())
	assert_float(_distance(moved["position"], taken["position"])).is_greater(100.0)
	assert_bool(await _editor.go_to_viewpoint(String(viewpoint["guid"]))).is_true()
	_orbit().update(0.016)
	var shown := ReviewCamera.from_godot(_manager.active_camera())
	print("T-230 live: Go to viewpoint off by %.6f m and %.6f deg" % [_distance(shown["position"], taken["position"]),
		_angle_deg(shown["direction"], taken["direction"])])
	assert_float(_distance(shown["position"], taken["position"])).is_less(_POSITION_TOLERANCE_M)
	assert_float(_angle_deg(shown["direction"], taken["direction"])).is_less(_ANGLE_TOLERANCE_DEG)
	assert_bool(_editor.compare_panel().visible).is_true()
	assert_bool(_editor.return_from_viewpoint()).is_true()

	var commented := await _editor.add_comment("Move mast 2 by half a metre.\nThe cover is too close.", false)
	assert_str(commented.type).append_failure_message(str(commented.error)).is_equal("res")
	var path := _folder.path_join("round_trip.bcf")
	var exported := await _editor.export_to(path, false, false, false)
	assert_str(exported.type).append_failure_message(str(exported.error)).is_equal("res")
	assert_int(int(exported.result["topics"])).is_equal(1)
	assert_int(int(exported.result["snapshots"])).is_equal(1)
	assert_bool(FileAccess.file_exists(path)).is_true()

	var deleted := await _editor.session().delete_topics(PackedStringArray([String(topic["id"])]))
	assert_str(deleted.type).is_equal("res")
	assert_int(_editor.session().topics().size()).is_equal(0)

	var imported := await _editor.import_file(path)
	assert_str(imported.type).append_failure_message(str(imported.error)).is_equal("res")
	assert_int(int(imported.result["topics_added"]) + int(imported.result["topics_updated"])).is_equal(1)
	assert_int(int(imported.result["unresolved_components"])).is_equal(0)
	var back := _topic_titled("Masts 1 and 2 against the bridge")
	assert_bool(back.is_empty()).is_false()
	assert_bool(await _editor.session().open_topic(String(back["id"]))).is_true()
	var full := _editor.session().topic()
	assert_array(full["components"]).contains_exactly_in_any_order([_masts[0], _masts[1]])
	assert_array(full["unresolved_global_ids"]).is_empty()
	var texts: Array = (full["comments"] as Array).map(func(item: Dictionary) -> String: return String(item["text"]))
	assert_array(texts).contains(["Move mast 2 by half a metre.\nThe cover is too close."])
	var sha := String(((full["viewpoints"] as Array)[0] as Dictionary)["snapshot"])
	assert_str(sha).is_equal(_sha256(png))
	var fetched := await Backend.request("review.snapshot", {"sha256": sha})
	assert_bool(fetched.blobs.get("png", PackedByteArray()) == png).append_failure_message("the snapshot is not the one sent").is_true()


# --- acceptance criterion 5 -----------------------------------------------------------------------------------------

## Create, a field edit and a comment each undo with one Ctrl+Z (one `history.undo`); an import undoes as one.
func test_create_edits_comments_and_an_import_each_undo_as_one() -> void:
	if not _ready_or_skip():
		return
	_look_at_masts(60.0, 12.0, 8.0)
	await _editor.take_view(PackedStringArray([_masts[0]]))
	var created := await _editor.create_topic({"title": "One undo each", "labels": []})
	assert_str(created.type).is_equal("res")
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	await _editor.session().refresh()
	assert_bool(_topic_titled("One undo each").is_empty()).is_true()
	assert_str((await Backend.request("history.redo", {})).type).is_equal("res")
	await _editor.session().refresh()
	var topic_id := String(_topic_titled("One undo each")["id"])
	await _editor.session().open_topic(topic_id)

	var panel := _editor.panel()
	panel.title_field().text = "One undo each, edited"
	await panel.commit_field("title")
	panel.assignee_field().text = "Track team"
	await panel.commit_field("assignee")
	assert_str(String(_editor.session().topic()["assignee"])).is_equal("Track team")
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	await _editor.session().refresh()
	assert_that(_editor.session().topic()["assignee"]).is_null()
	assert_str(String(_editor.session().topic()["title"])).is_equal("One undo each, edited")

	await _editor.add_comment("A comment to undo", false)
	assert_int((_editor.session().topic()["comments"] as Array).size()).is_equal(1)
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	await _editor.session().refresh()
	assert_int((_editor.session().topic()["comments"] as Array).size()).is_equal(0)

	# The import brings a topic, its viewpoint and two comments back: one undo takes them all.
	await _editor.add_comment("Kept for the import", false)
	await _editor.add_comment("Kept too", false)
	var path := _folder.path_join("undo.bcf")
	assert_str((await _editor.export_to(path, false, false, false)).type).is_equal("res")
	await _editor.session().delete_topics(PackedStringArray([topic_id]))
	var imported := await _editor.import_file(path)
	assert_str(imported.type).is_equal("res")
	assert_int(_editor.session().topics().size()).is_equal(1)
	await _editor.session().open_topic(String(_editor.session().topics()[0]["id"]))
	assert_int((_editor.session().topic()["comments"] as Array).size()).is_equal(2)
	assert_int((_editor.session().topic()["viewpoints"] as Array).size()).is_equal(1)
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	await _editor.session().refresh()
	assert_int(_editor.session().topics().size()).is_equal(0)


# --- acceptance criterion 4 -----------------------------------------------------------------------------------------

## "Include open check issues" adds one topic per open issue, as many as the issue list counts; a second export of the same state is the
## same archive. A topics-only export is the same bytes; an export with issues carries the moment it was written in each issue topic's
## dates (T-229 B), so the comparison takes that moment out, and the bytes are reported.
func test_open_issues_export_one_topic_each_and_a_second_export_is_the_same() -> void:
	if not _ready_or_skip():
		return
	var checks := ChecksSession.new()
	checks.set_auto_run_delay(-1.0)
	add_child(checks)
	auto_free(checks)
	var run := await checks.run_checks()
	assert_str(run.type).append_failure_message(str(run.error)).is_equal("res")
	var open := checks.open_count()
	assert_int(open).append_failure_message("the example rules found nothing on Kralupy to export").is_greater(0)
	_look_at_masts(60.0, 12.0, 8.0)
	await _editor.take_view(PackedStringArray([_masts[0]]))
	assert_str((await _editor.create_topic({"title": "Beside the issues", "labels": []})).type).is_equal("res")

	var first := _folder.path_join("issues_1.bcf")
	var second := _folder.path_join("issues_2.bcf")
	var exported := await _editor.export_to(first, false, true, false)
	assert_str(exported.type).append_failure_message(str(exported.error)).is_equal("res")
	assert_int(int(exported.result["issue_topics"])).is_equal(open)
	assert_int(int(exported.result["topics"])).is_equal(1)
	assert_str((await _editor.export_to(second, false, true, false)).type).is_equal("res")
	var same_bytes := FileAccess.get_file_as_bytes(first) == FileAccess.get_file_as_bytes(second)
	print("T-230 live: %d open issues exported; the second export with issues is %s" % [open,
		"the same bytes" if same_bytes else "the same archive but for the moment of writing"])
	assert_dict(_entries(second, true)).is_equal(_entries(first, true))

	var topics_a := _folder.path_join("topics_1.bcf")
	var topics_b := _folder.path_join("topics_2.bcf")
	assert_str((await _editor.export_to(topics_a, false, false, false)).type).is_equal("res")
	await get_tree().create_timer(1.1).timeout
	assert_str((await _editor.export_to(topics_b, false, false, false)).type).is_equal("res")
	assert_bool(FileAccess.get_file_as_bytes(topics_a) == FileAccess.get_file_as_bytes(topics_b)).is_true()

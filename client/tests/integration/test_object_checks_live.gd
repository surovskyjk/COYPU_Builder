extends GdUnitTestSuite
## T-203's exit test against the real backend in the real scene (acceptance criterion 9): a rule pack loaded from a file through the
## Checks group gives a radius issue, a gauge infringement and a clash on Kralupy, and each one, picked in the issue list, selects its
## object or design and frames it in the 3D view. The pack is the example heavy-rail pack with every band's `radius.min` raised to 400 m
## (Kralupy's PI 4 is R 363.5 m). One catenary mast stands 1.8 m from the design's axis, inside the outline; two more stand 0.2 m apart,
## clear of the track, so their boxes overlap.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _COYPU_FIXTURE_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _MAIN_SCENE_PATH := "res://scene/main.tscn"
const _EXAMPLE_PACK_RELATIVE_PATH := "../backend/packages/design/src/coypu_design/rules/catalogue/example_heavy_rail.yaml"
const _PACK_NAME := "file pack test"
const _PACK_PATH := "user://t203_file_pack.yaml"
const _MAST := "catenary_mast_h"
const _SHARP_PI := 4
const _GAUGE_OFFSET_M := 1.8
const _CLASH_OFFSET_M := 4.0
const _CLASH_GAP_M := 0.2
const _MAST_STATION_M := 400.0  # from the design's start
const _CLASH_STATION_M := 600.0
const _FRAMED_WITHIN_M := 1.0
const _FLY_WAIT_SEC := 20.0  # the flight to the curve crosses about 3.6 km of Kralupy

var _main: Node
var _design_id := ""
var _gauge_mast := ""
var _clash_masts: Array[String] = []
var _previous_window := Vector2i.ZERO


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC


func after() -> void:
	if is_instance_valid(_main):
		_main.queue_free()
	if _previous_window != Vector2i.ZERO:
		get_window().size = _previous_window
	DirAccess.remove_absolute(ProjectSettings.globalize_path(_PACK_PATH))
	Backend.shutdown()


## The example heavy-rail pack under another name, with every band's `radius.min` raised to 400 m.
static func _raised_pack() -> String:
	var path := ProjectSettings.globalize_path("res://").path_join(_EXAMPLE_PACK_RELATIVE_PATH).simplify_path()
	var text := FileAccess.get_file_as_string(path).replace("name: example heavy rail", "name: " + _PACK_NAME)
	for radius: String in ["radius.min: 250 m", "radius.min: 500 m", "radius.min: 1000 m"]:
		text = text.replace(radius, "radius.min: 400 m")
	return text


func _frames(count: int) -> void:
	for _frame in count:
		await get_tree().process_frame


## Coroutine. Places a mast at `station` (from the design's start) and `y` on the design; returns its id or "".
func _place(station: float, y: float) -> String:
	var table := Session.alignment_table(_design_id)
	if table == null:
		table = await Session.fetch_alignment_table(_design_id)
	var placement := {"kind": "lrs", "alignment_id": _design_id, "s": table.station_start() + station, "y": y}
	var reply := await Backend.request("object.place", {"ref": _MAST, "placement": placement})
	assert_str(reply.type).append_failure_message(str(reply.error)).is_equal("res")
	return String(reply.result.get("object_id", "")) if reply.type == "res" else ""


## Coroutine. The main scene on Kralupy, the design derived, the raised pack imported from a file through the Checks group, the masts
## placed and the full run read. Made once for the suite.
func _scene() -> bool:
	if is_instance_valid(_main):
		return true
	if Backend.state() != Backend.State.READY:
		fail("the backend did not start")
		return false
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	_previous_window = get_window().size
	get_window().size = Vector2i(1600, 900)
	_main = (load(_MAIN_SCENE_PATH) as PackedScene).instantiate()
	get_tree().root.add_child(_main)
	var fixture := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH)
	assert_bool(await Session.import_coypu(fixture)).append_failure_message("Session.import_coypu failed").is_true()
	var elapsed := 0.0
	while not _main.is_scene_ready() and elapsed < _READY_TIMEOUT_SEC * 4.0:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	var shell: UiShell = _main.shell()
	shell.apply_preset(&"engineering")
	var checks := shell.checks()
	checks.set_auto_run_delay(-1.0)
	var editor: AlignmentEditor = _main.alignment_editor()
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)):
			continue
		Session.selection().select(SelectionState.KIND_ALIGNMENT, String(entry["alignment_id"]))
		await editor.derive_selected()
		if Session.selection().id() != String(entry["alignment_id"]):
			_design_id = Session.selection().id()
			break
	if _design_id.is_empty():
		fail("no design could be derived")
		return false
	var file := FileAccess.open(_PACK_PATH, FileAccess.WRITE)
	file.store_string(_raised_pack())
	file.close()
	var group: ChecksGroup = shell.ribbon().checks_group()
	await group.import_file(_PACK_PATH)
	assert_str(checks.active_name("heavy_rail")).is_equal(_PACK_NAME)
	_gauge_mast = await _place(_MAST_STATION_M, _GAUGE_OFFSET_M)
	_clash_masts = [await _place(_CLASH_STATION_M, _CLASH_OFFSET_M), await _place(_CLASH_STATION_M + _CLASH_GAP_M, _CLASH_OFFSET_M)]
	var layer := (_main.library_editor() as LibraryEditor).layer()
	elapsed = 0.0
	while (layer.object(_clash_masts[1]).is_empty() or layer.centre_of(_clash_masts[1]) == null) and elapsed < 10.0:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	# The corridor is built again after the import (its base point moved); the build ends by refocusing the 3D view on the track's start,
	# so the picks wait until the corridor's table is the one the scene keeps, that is, until no build is running.
	elapsed = 0.0
	var corridor: TrackCorridor = _main.corridor()
	while elapsed < _READY_TIMEOUT_SEC * 4.0 and (corridor.table() == null or corridor.table() != _main.annotated_table()):
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	var run := await checks.run_checks()
	assert_str(run.type).append_failure_message(str(run.error)).is_equal("res")
	shell.show_issue_list(true)
	await _frames(4)
	return true


func _issue_of(check: String) -> Dictionary:
	for item: Dictionary in _main.shell().checks().issues():
		if String(item.get("check", "")) != check:
			continue
		if check == "radius.min" and int(item.get("args", {}).get("pi", -1)) != _SHARP_PI:
			continue
		return item
	return {}


## Coroutine. Enter on the row of `issue` in the issue list, as the user picks it.
func _pick(issue: Dictionary) -> void:
	var shell: UiShell = _main.shell()
	var list := shell.issue_list()
	var row := list.shown().map(func(item: Dictionary) -> String: return String(item["id"])).find(String(issue["id"]))
	assert_int(row).append_failure_message("the issue is not in the list").is_greater_equal(0)
	Session.selection().clear()
	shell.focus_regions().focus(UiShell.REGION_ISSUES)
	list.select_row(row)
	var enter := InputEventKey.new()
	enter.keycode = KEY_ENTER
	enter.physical_keycode = KEY_ENTER
	enter.pressed = true
	get_viewport().push_input(enter)
	await _frames(3)


## Coroutine. Waits until the 3D view's focus is within reach of `target`, at most [constant _FLY_WAIT_SEC]; returns the distance left.
func _framed(target: PackedFloat64Array) -> float:
	var camera_manager: CameraManager = _main.camera_manager()
	var started := Time.get_ticks_msec()
	while _distance_to(camera_manager, target) > _FRAMED_WITHIN_M and Time.get_ticks_msec() - started < _FLY_WAIT_SEC * 1000.0:
		await get_tree().process_frame
	return _distance_to(camera_manager, target)


func _distance_to(camera_manager: CameraManager, target: PackedFloat64Array) -> float:
	return Origin.length64(Origin.diff64(camera_manager.focus_point64(), target))


## Acceptance criterion 9: the pack from the file gives the three issues, each linked to its object or design; picking each in the list
## selects it and frames it in 3D, and an object's marker sits at the object.
func test_a_pack_from_a_file_gives_a_radius_a_gauge_and_a_clash_issue_and_each_selects_and_frames_its_object() -> void:
	if not await _scene():
		return
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.set_mode(CameraManager.Mode.ORBIT)
	var layer := (_main.library_editor() as LibraryEditor).layer()
	var radius := _issue_of("radius.min")
	var gauge := _issue_of("clearance.gauge")
	var clash := _issue_of("clash.objects")
	assert_dict(radius).append_failure_message("no radius issue of PI %d" % _SHARP_PI).is_not_empty()
	assert_dict(gauge).append_failure_message("no gauge infringement").is_not_empty()
	assert_dict(clash).append_failure_message("no clash").is_not_empty()
	if radius.is_empty() or gauge.is_empty() or clash.is_empty():
		return
	assert_array(gauge["objects"]).is_equal([_gauge_mast, _design_id])
	assert_array(clash["objects"]).contains_exactly_in_any_order(_clash_masts)

	await _pick(radius)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_ALIGNMENT))
	assert_str(Session.selection().id()).is_equal(_design_id)
	var table: AlignmentTable = _main.checked_table(_design_id)
	var middle := table.position64_at((float(radius["s_from"]) + float(radius["s_to"])) * 0.5)
	assert_float(await _framed(middle)).append_failure_message("the 3D view did not frame the curve").is_less_equal(_FRAMED_WITHIN_M)

	await _pick(gauge)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_OBJECT))
	assert_str(Session.selection().id()).is_equal(_gauge_mast)
	var mast_centre: PackedFloat64Array = layer.centre_of(_gauge_mast)
	assert_float(await _framed(mast_centre)).append_failure_message("the 3D view did not frame the mast").is_less_equal(_FRAMED_WITHIN_M)
	var overlay: IssueOverlay = _main.issue_overlay()
	overlay.queue_redraw()
	await _frames(2)
	var marker: Array = overlay.drawn_items().filter(func(item: Dictionary) -> bool: return item["id"] == gauge["id"])
	assert_int(marker.size()).append_failure_message("the gauge issue has no marker in view").is_equal(1)
	if marker.size() == 1:
		assert_str(String(marker[0]["kind"])).is_equal("marker")
		var pixel: Vector2 = camera_manager.active_camera().unproject_position(Origin.local_of(mast_centre))
		assert_vector((marker[0]["points"] as PackedVector2Array)[0]).is_equal_approx(pixel, Vector2.ONE * 0.5)

	await _pick(clash)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_OBJECT))
	assert_array(_clash_masts).contains([Session.selection().id()])
	var clash_centre: PackedFloat64Array = layer.centre_of(Session.selection().id())
	assert_float(await _framed(clash_centre)).append_failure_message("the 3D view did not frame the clash").is_less_equal(_FRAMED_WITHIN_M)

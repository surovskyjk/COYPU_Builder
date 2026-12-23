extends GdUnitTestSuite
## The checks in the view (T-190, contract item 3, acceptance criterion 8): the overlay draws a band over each issue's own station range
## in its severity's colour, a marker for an issue without a range, only markers over a dimmed scene in the Checks view mode, and the
## sentence of the issue under the pointer.

const DESIGN := "design-a"
const LENGTH_M := 1000.0

var _saved_mode: StringName


func before_test() -> void:
	_saved_mode = Session.view().mode()
	Session.view().set_mode(ViewState.REALISTIC)
	Session.view().set_look(ViewState.ENGINEERING)
	Session.view().set_show_overlays(false)


func after_test() -> void:
	Session.view().set_mode(_saved_mode)
	Session.view().set_look(ViewState.ENGINEERING)
	Session.view().set_show_overlays(false)


static func straight_table() -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": DESIGN, "row_count": 2, "station_start": 0.0, "station_end": LENGTH_M}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, LENGTH_M]),
		"position": PackedVector3Array([Vector3.ZERO, Vector3(0.0, 0.0, -LENGTH_M)]),
		"rotation": PackedFloat32Array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]),
		"roll": PackedFloat32Array([0.0, 0.0]),
		"pitch": PackedFloat32Array([0.0, 0.0]),
		"cant_mm": PackedFloat32Array([0.0, 0.0]),
		"curvature": PackedFloat32Array([0.0, 0.0]),
		"gradient": PackedFloat32Array([0.0, 0.0]),
		"elevation": PackedFloat32Array([0.0, 0.0]),
	}
	return AlignmentTable.from_envelope(envelope)


## A view looking straight down on the whole track, an overlay in it, and a session holding `issues`. `positions` gives an object
## check's object position by the issue's first object (T-203).
func _scene(issues: Array, positions := {}) -> Array:
	var viewport := SubViewport.new()
	viewport.size = Vector2i(800, 800)
	add_child(viewport)
	auto_free(viewport)
	var camera := Camera3D.new()
	viewport.add_child(camera)
	camera.position = Vector3(0.0, 900.0, -LENGTH_M * 0.5)
	camera.rotation = Vector3(-PI * 0.5, 0.0, 0.0)
	camera.far = 4000.0
	camera.current = true
	var checks := ChecksSession.new()
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope: return null)
	add_child(checks)
	auto_free(checks)
	var table := straight_table()
	var overlay := IssueOverlay.new()
	viewport.add_child(overlay)
	var position_of := func(issue: Dictionary) -> Variant:
		var objects := ChecksSession.issue_objects(issue)
		return positions.get(objects[0]) if not objects.is_empty() else null
	overlay.setup(checks, func() -> Camera3D: return camera, func(id: String) -> AlignmentTable: return table if id == DESIGN else null, position_of)
	checks.apply_issues({"issues": issues, "not_checked": [], "revision": 3, "stale": false, "packs": []})
	return [overlay, camera, table]


func _drawn(overlay: IssueOverlay) -> Array[Dictionary]:
	overlay.queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	return overlay.drawn_items()


func _by_id(items: Array[Dictionary], id: String) -> Dictionary:
	for item: Dictionary in items:
		if String(item["id"]) == id:
			return item
	return {}


## Acceptance criterion 8: each band lies over exactly its issue's stations, and each band and marker has its severity's colour.
func test_the_overlay_draws_exactly_the_result_s_stations_and_severities() -> void:
	var no_range := ChecksFakes.issue("whole", DESIGN, null, null, "info")
	var parts := _scene([
		ChecksFakes.issue("err", DESIGN, 100.0, 200.0, "error"), ChecksFakes.issue("warn", DESIGN, 400.0, 450.0, "warning"), no_range,
		ChecksFakes.issue("elsewhere", "design-unknown", 1.0, 2.0),
	])
	var overlay: IssueOverlay = parts[0]
	var camera: Camera3D = parts[1]
	var table: AlignmentTable = parts[2]
	var items := await _drawn(overlay)
	assert_int(items.size()).is_equal(3)
	for id: String in ["err", "warn"]:
		var item := _by_id(items, id)
		var source := overlay._checks.issue(id)
		assert_str(String(item["kind"])).is_equal("band")
		assert_float(float(item["s_from"])).is_equal(float(source["s_from"]))
		assert_float(float(item["s_to"])).is_equal(float(source["s_to"]))
		assert_str(String(item["severity"])).is_equal(String(source["severity"]))
		assert_object(item["colour"]).is_equal(ChecksSession.severity_colour(String(source["severity"])))
		var points: PackedVector2Array = item["points"]
		assert_vector(points[0]).is_equal_approx(camera.unproject_position(table.position_at(float(source["s_from"]))), Vector2.ONE * 0.01)
		assert_vector(points[-1]).is_equal_approx(camera.unproject_position(table.position_at(float(source["s_to"]))), Vector2.ONE * 0.01)
	var marker := _by_id(items, "whole")
	assert_str(String(marker["kind"])).is_equal("marker")
	assert_object(marker["colour"]).is_equal(ChecksSession.severity_colour("info"))
	assert_vector((marker["points"] as PackedVector2Array)[0]).is_equal_approx(
		camera.unproject_position(table.position_at(table.station_start())), Vector2.ONE * 0.01)
	assert_object(_by_id(items, "err")["colour"]).is_equal(TrackDiagnostics.OVER_COLOUR)
	assert_object(_by_id(items, "warn")["colour"]).is_equal(TrackDiagnostics.AMBER_COLOUR)


## T-285: an issue at one station, as a level crossing's, is a marker at that station and not a band without length.
func test_an_issue_at_one_station_is_a_marker_there() -> void:
	var parts := _scene([ChecksFakes.issue("point", DESIGN, 150.0, 150.0, "error")])
	var item := _by_id(await _drawn(parts[0]), "point")
	assert_str(String(item["kind"])).is_equal("marker")
	var camera: Camera3D = parts[1]
	var table: AlignmentTable = parts[2]
	assert_vector((item["points"] as PackedVector2Array)[0]).is_equal_approx(
		camera.unproject_position(table.position_at(150.0)), Vector2.ONE * 0.01)


## In the Checks view mode the scene is dimmed and every issue is a marker at the middle of its range.
func test_the_checks_view_mode_draws_only_markers_over_a_dimmed_scene() -> void:
	var parts := _scene([ChecksFakes.issue("err", DESIGN, 100.0, 200.0), ChecksFakes.issue("warn", DESIGN, 400.0, 450.0, "warning")])
	var overlay: IssueOverlay = parts[0]
	var camera: Camera3D = parts[1]
	var table: AlignmentTable = parts[2]
	Session.view().set_mode(ViewState.CHECKS)
	assert_bool(IssueOverlay.dims()).is_true()
	var items := await _drawn(overlay)
	assert_array(items.map(func(item: Dictionary) -> String: return String(item["kind"]))).is_equal(["marker", "marker"])
	assert_vector((_by_id(items, "err")["points"] as PackedVector2Array)[0]).is_equal_approx(
		camera.unproject_position(table.position_at(150.0)), Vector2.ONE * 0.01)
	Session.view().set_mode(ViewState.REALISTIC)
	assert_bool(IssueOverlay.dims()).is_false()


## The presentation look hides the markers and bands unless the editing overlays are shown: none is drawn with them off, the
## overlay's own `visible` is not written, and they are drawn again when the overlays are shown.
func test_the_presentation_look_draws_no_marker_until_the_overlays_are_shown() -> void:
	var parts := _scene([ChecksFakes.issue("err", DESIGN, 100.0, 200.0), ChecksFakes.issue("warn", DESIGN, 400.0, 450.0, "warning")])
	var overlay: IssueOverlay = parts[0]
	assert_int((await _drawn(overlay)).size()).is_equal(2)
	Session.view().set_look(ViewState.PRESENTATION)
	assert_bool(IssueOverlay.drawn_when_shown()).is_false()
	assert_int((await _drawn(overlay)).size()).is_equal(0)
	assert_bool(overlay.visible).is_true()
	assert_str(overlay.hovered_id()).is_equal("")
	Session.view().set_show_overlays(true)
	assert_bool(IssueOverlay.drawn_when_shown()).is_true()
	assert_int((await _drawn(overlay)).size()).is_equal(2)
	assert_bool(overlay.visible).is_true()


## An accepted issue is drawn faint; hovering a band names its issue.
func test_an_accepted_issue_is_faint_and_hover_picks_the_band_under_the_pointer() -> void:
	var accepted := ChecksFakes.issue("acc", DESIGN, 600.0, 700.0)
	accepted["accepted"] = true
	var parts := _scene([ChecksFakes.issue("err", DESIGN, 100.0, 200.0), accepted])
	var overlay: IssueOverlay = parts[0]
	var camera: Camera3D = parts[1]
	var table: AlignmentTable = parts[2]
	var items := await _drawn(overlay)
	assert_float((_by_id(items, "acc")["colour"] as Color).a).is_equal_approx(IssueOverlay.ACCEPTED_ALPHA, 1e-6)
	overlay.set_pointer(camera.unproject_position(table.position_at(150.0)) + Vector2(3.0, 0.0))
	assert_str(overlay.hovered_id()).is_equal("err")
	overlay.set_pointer(camera.unproject_position(table.position_at(400.0)))
	assert_str(overlay.hovered_id()).is_empty()


## T-203: an object check's issue is a marker at its object's position, in both view modes, and a clash near no design is drawn there
## too; one whose object has no position falls back to its band.
func test_an_object_check_s_marker_sits_at_its_object() -> void:
	var mast := PackedFloat64Array([3.0, 4.0, -250.0])
	var far := PackedFloat64Array([-40.0, 2.0, -700.0])
	var unplaced := ChecksFakes.gauge_issue("unplaced", "gone", DESIGN, 500.0, 501.0)
	var parts := _scene([
		ChecksFakes.gauge_issue("gauge", "mast", DESIGN, 249.0, 251.0), ChecksFakes.clash_issue("loose", "far", "other", "", 0.0, 0.0), unplaced,
	], {"mast": mast, "far": far})
	var overlay: IssueOverlay = parts[0]
	var camera: Camera3D = parts[1]
	for mode: StringName in [ViewState.REALISTIC, ViewState.CHECKS]:
		Session.view().set_mode(mode)
		var items := await _drawn(overlay)
		var gauge := _by_id(items, "gauge")
		assert_str(String(gauge["kind"])).is_equal("marker")
		assert_vector((gauge["points"] as PackedVector2Array)[0]).is_equal_approx(camera.unproject_position(Origin.local_of(mast)), Vector2.ONE * 0.01)
		assert_vector((_by_id(items, "loose")["points"] as PackedVector2Array)[0]).is_equal_approx(camera.unproject_position(Origin.local_of(far)), Vector2.ONE * 0.01)
	Session.view().set_mode(ViewState.REALISTIC)
	assert_str(String(_by_id(await _drawn(overlay), "unplaced")["kind"])).is_equal("band")


## A band is drawn through the stations of its range, both ends kept, at most 64 points.
func test_a_band_s_stations_keep_both_ends_and_stay_bounded() -> void:
	var short := IssueOverlay.band_stations(10.0, 12.0)
	assert_float(short[0]).is_equal(10.0)
	assert_float(short[-1]).is_equal(12.0)
	var long := IssueOverlay.band_stations(0.0, 50000.0)
	assert_int(long.size()).is_equal(IssueOverlay.MAX_BAND_POINTS)
	assert_float(long[-1]).is_equal(50000.0)

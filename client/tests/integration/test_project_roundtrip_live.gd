extends GdUnitTestSuite
## T-145 Part B (acceptance 13): the Kralupy `.coypu` with the synthetic terrain, saved to a temporary `.coypub`, created afresh
## and reopened, through the real `Backend` autoload. After the round trip the alignments, the runs, the data sources, a terrain
## tile's heights and the ground profile are equal to what they were before. The temporary file is under `user://` and is
## removed afterwards. Also: a Cancel on the window's close request keeps the backend READY (decision 1).

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _LONG_TIMEOUT_SEC := 180.0
const _CRS := "EPSG:5514"
const _PROFILE_SPACING_M := 10.0
const _TILE_RETRY_SEC := 1.0
const _KRALUPY_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _SYNTHETIC_RELATIVE_PATH := "tests/fixtures/terrain/synthetic_tin.xml"

var _saved_file := ""


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC


func after() -> void:
	if not _saved_file.is_empty() and FileAccess.file_exists(_saved_file):
		DirAccess.remove_absolute(_saved_file)
	Session.set_project_info({})
	Backend.shutdown()


## Decision 1: a Cancel on the close request keeps the backend READY. The close request is asked of the File group, with a
## dirty project and a prompt that answers Cancel, so nothing is shut down. The real backend stays up.
func test_cancelled_close_request_keeps_the_backend_ready() -> void:
	assert_int(Backend.state()).is_equal(Backend.State.READY)
	var files := ProjectFiles.new()
	var host := Node.new()
	add_child(host)
	files.setup(host)
	files.set_prompt_override(func(_name: String) -> StringName: return &"cancel")
	Session.set_project_info({"project_id": "live-1", "name": "Live", "path": null, "dirty": true, "alignments": []})
	assert_bool(await files.confirm_close()).is_false()
	assert_int(Backend.state()).is_equal(Backend.State.READY)
	host.free()


func test_a_project_round_trip_keeps_alignments_runs_sources_heights_and_profile() -> void:
	assert_bool(await _build_project()).is_true()
	var before := await _snapshot()
	assert_bool(before["alignments"].is_empty()).is_false()
	assert_bool(before["runs"].is_empty()).is_false()
	assert_bool(before["sources"].is_empty()).is_false()
	assert_bool(before["heights"].is_empty()).is_false()
	assert_bool(before["rail_h"].is_empty()).is_false()

	_saved_file = ProjectSettings.globalize_path("user://t145_roundtrip_%d.coypub" % Time.get_ticks_usec())
	var saved := await Backend.request("project.save", {"path": _saved_file}, _LONG_TIMEOUT_SEC)
	assert_str(saved.type).is_equal("res")
	var created := await Backend.request("project.new", {})
	assert_str(created.type).is_equal("res")
	var opened := await Backend.request("project.open", {"path": _saved_file}, _LONG_TIMEOUT_SEC)
	assert_str(opened.type).is_equal("res")

	var after := await _snapshot()
	assert_that(after["alignments"]).is_equal(before["alignments"])
	assert_that(after["runs"]).is_equal(before["runs"])
	assert_that(after["sources"]).is_equal(before["sources"])
	assert_bool(_same_numbers(after["heights"], before["heights"])).is_true()
	assert_bool(_same_numbers(after["rail_h"], before["rail_h"])).is_true()
	assert_bool(_same_numbers(after["ground_h"], before["ground_h"])).is_true()


## The Kralupy run and the synthetic terrain, imported the way the app imports them. Returns false when either fails.
func _build_project() -> bool:
	var created := await Backend.request("project.new", {})
	if created.type != "res":
		return false
	var run := await Backend.request("import.coypu", {"path": _absolute(_KRALUPY_RELATIVE_PATH)}, _LONG_TIMEOUT_SEC)
	if run.type != "res":
		return false
	var terrain := ProjectSettings.globalize_path("res://").path_join(_SYNTHETIC_RELATIVE_PATH).simplify_path()
	var inspected := await Backend.request("import.inspect", {"path": terrain}, _LONG_TIMEOUT_SEC)
	if inspected.type != "res":
		return false
	var settings: Dictionary = (inspected.result.get("suggested_settings", {}) as Dictionary).duplicate()
	settings["horizontal_crs"] = _CRS
	var imported := await Backend.request(
		"import.run", {"kind": "terrain", "path": terrain, "name": "Synthetic cutting", "settings": settings}, _LONG_TIMEOUT_SEC
	)
	return imported.type == "res"


## What must survive the round trip. The project is read as a switch reads it: the Session caches are cleared, so the ground
## profile is computed afresh, and nothing is taken from the caches of the state before.
func _snapshot() -> Dictionary:
	var info := await Backend.request("project.get", {})
	Session.set_project_info(info.result)
	var runs := await Backend.request("run.list", {})
	var sources := await Backend.request("source.list", {})
	var tiles := await _list_terrain_tiles()
	var heights := PackedFloat32Array()
	var listed: Array = tiles.get("tiles", [])
	if not listed.is_empty():
		var first := listed[0] as Dictionary
		var tile := await Backend.request(
			"terrain.tile",
			{"level": 0, "ix": int(first["ix"]), "iy": int(first["iy"]), "revision": int(tiles["revision"])},
			_LONG_TIMEOUT_SEC
		)
		heights = tile.blobs.get("heights", PackedFloat32Array())
	var alignments: Array = info.result.get("alignments", [])
	var profile := {}
	if not alignments.is_empty():
		profile = await _ground_profile(String((alignments[0] as Dictionary)["alignment_id"]))
	return {
		"alignments": alignments,
		"runs": runs.result.get("runs", []),
		"sources": sources.result.get("sources", []),
		"heights": heights,
		"rail_h": profile.get("rail_h", PackedFloat64Array()),
		"ground_h": profile.get("ground_h", PackedFloat64Array()),
	}


## The terrain's tile listing at level 0, read again while the backend answers E_BUSY or has not built its tiles yet (the
## caller backs off and lists again, as the terrain field does). Gives up after the long timeout with what it has.
func _list_terrain_tiles() -> Dictionary:
	var waited := 0.0
	while waited < _LONG_TIMEOUT_SEC:
		var listing := await Backend.request("terrain.tiles", {"level": 0}, _LONG_TIMEOUT_SEC)
		if listing.type == "res" and not (listing.result.get("tiles", []) as Array).is_empty():
			return listing.result
		await get_tree().create_timer(_TILE_RETRY_SEC).timeout
		waited += _TILE_RETRY_SEC
	return {}


## The ground profile of one alignment, asked again while the terrain it reads is still being built (the backend answers
## with an error until then). Gives up after the long timeout with what it has, which is empty.
func _ground_profile(alignment_id: String) -> Dictionary:
	var waited := 0.0
	while waited < _LONG_TIMEOUT_SEC:
		var profile := await Session.fetch_ground_profile(alignment_id, _PROFILE_SPACING_M)
		if not profile.is_empty():
			return profile
		await get_tree().create_timer(_TILE_RETRY_SEC).timeout
		waited += _TILE_RETRY_SEC
	return {}


## Element-wise equality where NaN equals NaN: a ground profile has NaN where there is no ground, and NaN never compares equal.
func _same_numbers(a: Variant, b: Variant) -> bool:
	if a.size() != b.size():
		return false
	for index in a.size():
		var x: float = a[index]
		var y: float = b[index]
		if not (x == y or (is_nan(x) and is_nan(y))):
			return false
	return true


func _absolute(repository_relative: String) -> String:
	return ProjectSettings.globalize_path("res://").path_join(repository_relative).simplify_path()

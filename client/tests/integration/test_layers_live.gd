extends GdUnitTestSuite
## Live backend test for the Layers panel's source seam (T-142): the real backend, with two synthetic terrain files and one synthetic
## image imported as `test_terrain_field.gd` imports its files. The fixtures are copied from client/tests/fixtures/terrain into user://
## (outside the repository) and imported with `import.run`. Hiding the finer terrain source gives a new terrain revision whose
## `source_ids` lack it; showing it again restores it; removing the image leaves two sources and a new imagery revision.
##
## Tests run in declaration order and share the backend. Each one opens its own project with `project.new`.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _REPLY_TIMEOUT_SEC := 90.0
const _POLL_STEP_SEC := 0.05
const _FIXTURE_COARSE := "res://tests/fixtures/terrain/synthetic_tin_coarse.xml"
const _FIXTURE_FINE := "res://tests/fixtures/terrain/synthetic_tin.xml"
const _FIXTURE_IMAGE := "res://tests/fixtures/terrain/synthetic_ortho.png"
const _FIXTURE_IMAGE_WORLD := "res://tests/fixtures/terrain/synthetic_ortho.pgw"
const _FILE_COARSE := "user://coypu_layers_live_coarse.xml"
const _FILE_FINE := "user://coypu_layers_live_fine.xml"
const _FILE_IMAGE := "user://coypu_layers_live_image.png"
const _FILE_IMAGE_WORLD := "user://coypu_layers_live_image.pgw"
const _SETTINGS := {"horizontal_crs": "EPSG:5514"}
const _LEVELS := [4, 3, 2, 1, 0]


func before() -> void:
	_copy_fixture(_FIXTURE_COARSE, _FILE_COARSE)
	_copy_fixture(_FIXTURE_FINE, _FILE_FINE)
	_copy_fixture(_FIXTURE_IMAGE, _FILE_IMAGE)
	_copy_fixture(_FIXTURE_IMAGE_WORLD, _FILE_IMAGE_WORLD)
	Backend.start()
	await _await_state(Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Backend.shutdown()
	for path in [_FILE_COARSE, _FILE_FINE, _FILE_IMAGE, _FILE_IMAGE_WORLD]:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


func after_test() -> void:
	Session.selection().clear()


func test_fetch_sources_lists_them_in_precedence_order() -> void:
	if not _require_ready():
		return
	assert_bool(await _open_project_with_three_sources()).is_true()
	assert_bool(await Session.fetch_sources()).is_true()
	var sources := Session.sources()
	assert_int(sources.size()).is_equal(3)
	# Terrain first, the finer resolution first among terrain, and the imagery after the terrain.
	assert_str(String(sources[0]["kind"])).is_equal("terrain")
	assert_str(String(sources[1]["kind"])).is_equal("terrain")
	assert_str(String(sources[2]["kind"])).is_equal("imagery")
	assert_bool(sources[0]["shown"]).is_true()
	assert_bool(sources[2]["shown"]).is_true()
	var first_m: Variant = sources[0]["resolution_m"]
	var second_m: Variant = sources[1]["resolution_m"]
	assert_bool(first_m is float and second_m is float).is_true()
	assert_float(float(first_m)).is_less_equal(float(second_m))
	assert_object(sources[2]["resolution_m"]).is_null()


func test_hiding_the_finer_terrain_source_gives_a_new_revision_without_it() -> void:
	if not _require_ready():
		return
	assert_bool(await _open_project_with_three_sources()).is_true()
	assert_bool(await Session.fetch_sources()).is_true()
	var fine := _terrain_source_at(0)
	var fine_id := String(fine["id"])
	var before_state := await _terrain_state()
	assert_array(Array(before_state["source_ids"])).contains([fine_id])

	var hidden: Variant = await Session.update_source(fine_id, {"shown": false})
	assert_bool(hidden is Dictionary).append_failure_message("hiding failed").is_true()
	assert_bool(bool(Session.sources()[0]["shown"])).is_false()
	var hidden_state := await _wait_for_revision(before_state["revision"], "terrain")
	assert_int(hidden_state["revision"]).is_not_equal(before_state["revision"])
	assert_array(Array(hidden_state["source_ids"])).not_contains([fine_id])

	var shown: Variant = await Session.update_source(fine_id, {"shown": true})
	assert_bool(shown is Dictionary).is_true()
	var restored := await _wait_for_revision(hidden_state["revision"], "terrain")
	assert_array(Array(restored["source_ids"])).contains([fine_id])


func test_removing_the_image_leaves_two_sources_and_a_new_imagery_revision() -> void:
	if not _require_ready():
		return
	assert_bool(await _open_project_with_three_sources()).is_true()
	assert_bool(await Session.fetch_sources()).is_true()
	var image_id := ""
	for source: Dictionary in Session.sources():
		if String(source["kind"]) == "imagery":
			image_id = String(source["id"])
	assert_str(image_id).is_not_empty()
	var before_revision := await _imagery_revision()
	var terrain_before: int = (await _terrain_state())["revision"]

	assert_bool(await Session.remove_source(image_id)).is_true()
	assert_int(Session.sources().size()).is_equal(2)
	var after_revision := await _wait_for_imagery_revision(before_revision)
	assert_int(after_revision).is_not_equal(before_revision)
	assert_int((await _terrain_state())["revision"]).is_equal(terrain_before)


## Coroutine: a fresh project in EPSG:5514, then the two terrain files and the image imported as the terrain field test imports them.
func _open_project_with_three_sources() -> bool:
	var project := await Backend.request("project.new", {"crs": "EPSG:5514"})
	if project.type != "res":
		fail("project.new failed: %s" % str(project.error))
		return false
	for entry: Array in [
		[_FILE_COARSE, "terrain", "Synthetic coarse surface"],
		[_FILE_FINE, "terrain", "Synthetic cutting"],
		[_FILE_IMAGE, "imagery", "Synthetic orthophoto"],
	]:
		var imported := await Backend.request("import.run", {
			"path": _global(entry[0]), "kind": entry[1], "settings": _SETTINGS, "name": entry[2],
		})
		if imported.type != "res":
			fail("import of %s failed: %s" % [entry[2], str(imported.error)])
			return false
	return true


## The terrain source at position `index` among the terrain sources of the mirror (precedence order).
func _terrain_source_at(index: int) -> Dictionary:
	var terrain: Array[Dictionary] = []
	for source: Dictionary in Session.sources():
		if String(source["kind"]) == "terrain":
			terrain.append(source)
	return terrain[index]


## The terrain revision and its source ids, from the first level that lists.
func _terrain_state() -> Dictionary:
	for level: int in _LEVELS:
		var envelope := await Session.fetch_terrain_tiles(level)
		if envelope.type == "res":
			return {"revision": int(envelope.result.get("revision", -1)), "source_ids": envelope.result.get("source_ids", [])}
	return {"revision": -1, "source_ids": []}


func _imagery_revision() -> int:
	for level: int in _LEVELS:
		var envelope := await Session.fetch_imagery_tiles(level)
		if envelope.type == "res":
			return int(envelope.result.get("revision", -1))
	return -1


## Polls the terrain listing until its revision is not `previous`, and returns that listing.
func _wait_for_revision(previous: int, _kind: String) -> Dictionary:
	var started := Time.get_ticks_msec()
	while true:
		var state := await _terrain_state()
		if int(state["revision"]) != previous:
			return state
		if Time.get_ticks_msec() - started > _REPLY_TIMEOUT_SEC * 1000.0:
			fail("the terrain revision stayed %d" % previous)
			return state
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
	return {}


func _wait_for_imagery_revision(previous: int) -> int:
	var started := Time.get_ticks_msec()
	while true:
		var revision := await _imagery_revision()
		if revision != previous:
			return revision
		if Time.get_ticks_msec() - started > _REPLY_TIMEOUT_SEC * 1000.0:
			fail("the imagery revision stayed %d" % previous)
			return revision
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
	return previous


func _require_ready() -> bool:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return false
	return true


func _await_state(target: Backend.State, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while Backend.state() != target and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return Backend.state() == target


func _copy_fixture(from_path: String, to_path: String) -> void:
	var file := FileAccess.open(to_path, FileAccess.WRITE)
	file.store_buffer(FileAccess.get_file_as_bytes(from_path))
	file.close()


static func _global(path: String) -> String:
	return ProjectSettings.globalize_path(path)
